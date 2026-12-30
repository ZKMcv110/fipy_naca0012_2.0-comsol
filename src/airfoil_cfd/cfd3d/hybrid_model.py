#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""分区热点空气冷却三维模型的前置审计和 COMSOL 导入入口。

该脚本不自动猜测中心热点区域。COMSOL 可以直接读取 X_T，因此脚本提供
“原始 X_T 导入/转出检查副本”入口；只有经过中心区域审计和清理的 STEP，
才允许进入最终模型导入阶段，避免把未经核查的几何当作最终模型。
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .hybrid_geometry import (SCALE_FACTOR, HOTSPOT_HALF_SIZE, HOTSPOT_BASE_THICKNESS, FIN_BASE_OVERLAP, _scale, _array_rows, _array_columns, _scaled_airfoil_points, _add_scaled_airfoil_array)
from .hybrid_physics import (_box_selection, _explicit_selection, _try_set, _configure_full_physics)


from airfoil_cfd.paths import project_root

ROOT = project_root() / "comsol_3d_airfoil_radiator"
OUT_ROOT = ROOT / "generated_hybrid_hotspot_air_heat_sink"
CONFIG_PATH = OUT_ROOT / "hybrid_hotspot_config.json"
SOURCE_XT = OUT_ROOT / "source_xt" / "4.1.x_t"
DEFAULT_STEP = OUT_ROOT / "converted_step" / "hybrid_hotspot_clean.step"
DEFAULT_IMPORTED_STEP = OUT_ROOT / "converted_step" / "source_imported.step"



def load_config() -> dict:
    config_path = Path(os.environ.get("HYBRID_CONFIG_PATH", str(CONFIG_PATH)))
    return json.loads(config_path.read_text(encoding="utf-8"))


def _case_params(config: dict, case: str) -> dict:
    """读取固定验证案例或自定义案例参数。"""
    key = f"{case}_params"
    if key not in config:
        raise KeyError(f"配置文件缺少 {key}")
    return config[key]








def source_audit() -> dict:
    if not SOURCE_XT.exists():
        raise FileNotFoundError(f"缺少 X_T 工作副本: {SOURCE_XT}")
    header = SOURCE_XT.read_bytes()[:2048].decode("ascii", errors="ignore")
    checks = {
        "exists": True,
        "size_bytes": SOURCE_XT.stat().st_size,
        "is_parasolid": "PARASOLID" in header,
        "is_text_transmit": "FORMAT=text" in header and "GUISE=transmit" in header,
        "parasolid_version": "Parasolid Version 32.1" in header,
        "solidworks_export": "APPL=SOLIDWORKS 2021-2020273" in header,
    }
    return {"source": str(SOURCE_XT), "checks": checks}


def write_audit() -> Path:
    audit_dir = OUT_ROOT / "geometry_audit"
    audit_dir.mkdir(parents=True, exist_ok=True)
    output = audit_dir / "source_xt_audit.json"
    output.write_text(json.dumps(source_audit(), ensure_ascii=False, indent=2), encoding="utf-8")
    return output


def require_clean_step(step_path: Path) -> None:
    if step_path.suffix.lower() not in {".step", ".stp"}:
        raise ValueError(f"几何文件必须是 STEP/STP，当前为: {step_path}")
    if not step_path.exists():
        raise FileNotFoundError(
            f"缺少已完成 CAD 清理的 STEP: {step_path}\n"
            "请先删除中心圆柱针翅并记录尺寸，再运行 COMSOL 导入。"
        )


def require_source_xt() -> None:
    if not SOURCE_XT.exists():
        raise FileNotFoundError(f"缺少 X_T 工作副本: {SOURCE_XT}")


def import_xt_and_export_step(output_step: Path) -> Path:
    """用 COMSOL 读取 X_T，并导出未经中心区域清理的 STEP 检查副本。"""
    require_source_xt()
    if output_step.suffix.lower() not in {".step", ".stp"}:
        raise ValueError(f"导出文件必须是 STEP/STP，当前为: {output_step}")
    try:
        import mph
    except ImportError as exc:
        raise RuntimeError("当前 Python 环境缺少 MPh，无法启动 COMSOL。") from exc

    output_step.parent.mkdir(parents=True, exist_ok=True)
    model_path = OUT_ROOT / "geometry_audit" / "xt_direct_import_check.mph"
    mph.option("session", "stand-alone")
    client = mph.start(cores=1, version="6.3")
    model = None
    try:
        model = client.create("XTDirectImportCheck")
        java = model.java
        component = java.component().create("comp1", True)
        geometry = component.geom().create("geom1", 3)
        geometry.lengthUnit("m")
        imported = geometry.feature().create("xt_import", "Import")
        imported.set("filename", str(SOURCE_XT.resolve()))
        geometry.run()
        geometry.exportFinal(str(output_step.resolve()))
        model.save(str(model_path.resolve()))
    finally:
        if model is not None:
            try:
                client.remove(model)
            except RuntimeError:
                pass
        client.disconnect()
    return output_step




def build_scaled_preview(case: str) -> Path:
    """建立 X_T 加缩放翼型阵列的几何预览，不宣称已完成针翅替换。"""
    require_source_xt()
    config = load_config()
    params = _case_params(config, case)
    try:
        import jpype
        import mph
    except ImportError as exc:
        raise RuntimeError("当前 Python 环境缺少 MPh/jpype1，无法启动 COMSOL。") from exc

    case_dir = OUT_ROOT / case
    case_dir.mkdir(parents=True, exist_ok=True)
    model_path = case_dir / f"{case}_scaled_array_preview.mph"
    mph.option("session", "stand-alone")
    client = mph.start(cores=1, version="6.3")
    model = None
    try:
        model = client.create(f"HybridHotspotScaledPreview_{case}")
        java = model.java
        mother_component = java.component().create("comp1", True)
        mother_geometry = mother_component.geom().create("geom1", 3)
        mother_geometry.lengthUnit("m")
        imported = mother_geometry.feature().create("xt_mother", "Import")
        imported.set("filename", str(SOURCE_XT.resolve()))
        mother_geometry.run()

        component = java.component().create("comp2", True)
        geometry = component.geom().create("geom2", 3)
        geometry.lengthUnit("m")
        workplane = geometry.feature().create("scaled_airfoil_wp", "WorkPlane")
        workplane.set("quickplane", "xz")
        workplane.set("quicky", "0.00066[m]")
        workplane_geom = workplane.geom()

        scale = _scale(params)
        rows = _array_rows(params)
        columns = _array_columns(params)
        chord = 0.0012 * scale
        row_pitch = params["Tt"] * 0.006 * scale
        array_len = ((columns - 1) * (1 + params["Ts"]) * 0.0012 + params["Tad"] * 0.0012 + 0.0012) * scale
        x_origin = -array_len / 2
        z_origin = -(rows - 1) * row_pitch / 2
        for row in range(rows):
            z_shift = z_origin + row * row_pitch
            for col in range(columns):
                stagger = params["Tad"] * chord if row % 2 else 0.0
                x_shift = x_origin + col * (1 + params["Ts"]) * chord + stagger
                xs, zs = _scaled_airfoil_points(params, chord, x_shift, z_shift)
                polygon = workplane_geom.feature().create(f"foil_{row}_{col}", "Polygon")
                polygon.set("source", "vectors")
                polygon.set("type", "solid")
                polygon.set("x", jpype.JArray(jpype.JString)(xs))
                polygon.set("y", jpype.JArray(jpype.JString)(zs))

        extrusion = geometry.feature().create("scaled_fin_preview", "Extrude")
        extrusion.selection("input").set(jpype.JArray(jpype.JString)(["scaled_airfoil_wp"]))
        extrusion.set("distance", f"{0.008 * scale}[m]")
        geometry.run()
        model.save(str(model_path.resolve()))
    finally:
        try:
            client.disconnect()
        except RuntimeError:
            pass
    return model_path


def build_replacement_geometry(case: str) -> Path:
    """清除 X_T 中心阵列并放入缩放翼型阵列，生成几何替换检查模型。"""
    require_source_xt()
    config = load_config()
    params = _case_params(config, case)
    try:
        import jpype
        import mph
    except ImportError as exc:
        raise RuntimeError("当前 Python 环境缺少 MPh/jpype1，无法启动 COMSOL。") from exc

    case_dir = OUT_ROOT / case
    case_dir.mkdir(parents=True, exist_ok=True)
    model_path = case_dir / f"{case}_replacement_geometry_check.mph"
    step_path = OUT_ROOT / "converted_step" / f"hybrid_hotspot_{case}_replacement.step"
    mph.option("session", "stand-alone")
    client = mph.start(cores=1, version="6.3")
    model = None
    try:
        model = client.create(f"HybridHotspotReplacement_{case}")
        java = model.java
        component = java.component().create("comp1", True)
        geometry = component.geom().create("geom1", 3)
        geometry.lengthUnit("m")
        imported = geometry.feature().create("xt_mother", "Import")
        imported.set("filename", str(SOURCE_XT.resolve()))
        converted = geometry.feature().create("xt_comsol", "ConvertToCOMSOL")
        converted.selection("input").set(jpype.JArray(jpype.JString)(["xt_mother"]))

        center_cut = geometry.feature().create("center_cut", "Block")
        center_cut.set("size", jpype.JArray(jpype.JString)([
            f"{2 * HOTSPOT_HALF_SIZE}[m]", "0.0007[m]", f"{2 * HOTSPOT_HALF_SIZE}[m]"
        ]))
        center_cut.set("pos", jpype.JArray(jpype.JString)([
            f"{-HOTSPOT_HALF_SIZE}[m]", "0[m]", f"{-HOTSPOT_HALF_SIZE}[m]"
        ]))
        difference = geometry.feature().create("center_cleared", "Difference")
        difference.selection("input").set(jpype.JArray(jpype.JString)(["xt_comsol"]))
        difference.selection("input2").set(jpype.JArray(jpype.JString)(["center_cut"]))
        difference.set("keepsubtract", "off")

        base = geometry.feature().create("hotspot_base", "Block")
        base.set("size", jpype.JArray(jpype.JString)([
            f"{2 * HOTSPOT_HALF_SIZE}[m]", f"{HOTSPOT_BASE_THICKNESS}[m]", f"{2 * HOTSPOT_HALF_SIZE}[m]"
        ]))
        base.set("pos", jpype.JArray(jpype.JString)([
            f"{-HOTSPOT_HALF_SIZE}[m]", "0[m]", f"{-HOTSPOT_HALF_SIZE}[m]"
        ]))

        workplane = geometry.feature().create("replacement_airfoil_wp", "WorkPlane")
        workplane.set("quickplane", "xz")
        workplane.set("quicky", "0.00066[m]")
        workplane_geom = workplane.geom()
        scale = _scale(params)
        rows = _array_rows(params)
        columns = _array_columns(params)
        chord = 0.0012 * scale
        row_pitch = params["Tt"] * 0.006 * scale
        array_len = ((columns - 1) * (1 + params["Ts"]) * 0.0012 + params["Tad"] * 0.0012 + 0.0012) * scale
        x_origin = -array_len / 2
        z_origin = -(rows - 1) * row_pitch / 2
        for row in range(rows):
            z_shift = z_origin + row * row_pitch
            for col in range(columns):
                stagger = params["Tad"] * chord if row % 2 else 0.0
                x_shift = x_origin + col * (1 + params["Ts"]) * chord + stagger
                xs, zs = _scaled_airfoil_points(params, chord, x_shift, z_shift)
                polygon = workplane_geom.feature().create(f"foil_{row}_{col}", "Polygon")
                polygon.set("source", "vectors")
                polygon.set("type", "solid")
                polygon.set("x", jpype.JArray(jpype.JString)(xs))
                polygon.set("y", jpype.JArray(jpype.JString)(zs))

        extrusion = geometry.feature().create("replacement_fins", "Extrude")
        extrusion.selection("input").set(jpype.JArray(jpype.JString)(["replacement_airfoil_wp"]))
        extrusion.set("distance", f"{0.008 * scale}[m]")
        geometry.run()
        domain_count = int(geometry.getNDomains())
        boundary_count = int(geometry.getNBoundaries())
        geometry.exportFinal(str(step_path.resolve()))
        model.save(str(model_path.resolve()))
        audit = {
            "case": case,
            "hotspot_clear_box_mm": {"x": 2.5, "y": 0.7, "z": 2.5},
            "hotspot_base_thickness_mm": 0.1,
            "scale_factor": scale,
            "domain_count": domain_count,
            "boundary_count": boundary_count,
            "geometry_run_success": True,
            "exported_step": str(step_path),
        }
        (OUT_ROOT / "geometry_audit" / f"{case}_replacement_audit.json").write_text(
            json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    finally:
        try:
            client.disconnect()
        except RuntimeError:
            pass
    return model_path










def _build_full_geometry(java, params: dict, jpype):
    component = java.component().create("comp1", True)
    geometry = component.geom().create("geom1", 3)
    geometry.lengthUnit("m")
    A = jpype.JArray(jpype.JString)

    imported = geometry.feature().create("xt_mother", "Import")
    imported.set("filename", str(SOURCE_XT.resolve()))
    converted = geometry.feature().create("xt_comsol", "ConvertToCOMSOL")
    converted.selection("input").set(A(["xt_mother"]))

    center_cut = geometry.feature().create("center_cut", "Block")
    center_cut.set("size", A(["0.0025[m]", "0.0007[m]", "0.0025[m]"]))
    center_cut.set("pos", A(["-0.00125[m]", "0[m]", "-0.00125[m]"]))
    cleared = geometry.feature().create("center_cleared", "Difference")
    cleared.selection("input").set(A(["xt_comsol"]))
    cleared.selection("input2").set(A(["center_cut"]))

    base = geometry.feature().create("hotspot_base", "Block")
    base.set("size", A(["0.0025[m]", "0.0001[m]", "0.0025[m]"]))
    base.set("pos", A(["-0.00125[m]", "0[m]", "-0.00125[m]"]))
    root_tags = _add_scaled_airfoil_array(geometry, params, jpype, "scaled")

    chip = geometry.feature().create("chip_source", "Block")
    chip.set("size", A(["0.003[m]", "0.0001[m]", "0.003[m]"]))
    chip.set("pos", A(["-0.0015[m]", "-0.0001[m]", "-0.0015[m]"]))

    rooted_fins = geometry.feature().create("rooted_fins", "Union")
    rooted_fins.selection("input").set(A(["scaled_extrude"] + root_tags))
    # 先把每个翼片和对应根座合并，避免 24 个根座形成额外孤立域。
    rooted_fins.set("intbnd", "off")
    rooted_fins.set("repairtoltype", "absolute")
    rooted_fins.set("absrepairtol", "1e-7[m]")

    fin_union = geometry.feature().create("fin_union", "Union")
    fin_union.selection("input").set(A(["center_cleared", "hotspot_base", "rooted_fins"]))
    # 保留翼片、根座和基底之间的内部界面，交由热传递连续性处理。
    fin_union.set("intbnd", "on")
    fin_union.set("repairtoltype", "absolute")
    fin_union.set("absrepairtol", "1e-7[m]")

    solid_union = geometry.feature().create("solid_union", "Union")
    solid_union.selection("input").set(A(["fin_union", "chip_source"]))
    # 芯片保留独立域，便于施加铜材料和芯片热源。
    solid_union.set("intbnd", "on")
    solid_union.set("repairtoltype", "absolute")
    solid_union.set("absrepairtol", "1e-7[m]")

    air = geometry.feature().create("air_domain", "Block")
    air.set("size", A(["0.012[m]", "0.003[m]", "0.012[m]"]))
    air.set("pos", A(["-0.006[m]", "0[m]", "-0.006[m]"]))
    fluid = geometry.feature().create("fluid_domain", "Difference")
    fluid.selection("input").set(A(["air_domain"]))
    fluid.selection("input2").set(A(["solid_union"]))
    fluid.set("keepsubtract", "on")
    geometry.run()
    return component, geometry


def _build_full_geometry_from_step(java, clean_step: Path, jpype):
    """导入 Gmsh 已完成布尔清理的 STEP，并补充芯片和空气计算域。"""
    require_clean_step(clean_step)
    component = java.component().create("comp1", True)
    geometry = component.geom().create("geom1", 3)
    geometry.lengthUnit("m")
    A = jpype.JArray(jpype.JString)
    cleaned = geometry.feature().create("cleaned_heat_sink", "Import")
    cleaned.set("filename", str(clean_step.resolve()))
    chip = geometry.feature().create("chip_source", "Block")
    chip.set("size", A(["0.003[m]", "0.0001[m]", "0.003[m]"]))
    chip.set("pos", A(["-0.0015[m]", "-0.0001[m]", "-0.0015[m]"]))
    solid_union = geometry.feature().create("solid_union", "Union")
    solid_union.selection("input").set(A(["cleaned_heat_sink", "chip_source"]))
    solid_union.set("intbnd", "on")
    solid_union.set("repairtoltype", "absolute")
    solid_union.set("absrepairtol", "1e-7[m]")
    air = geometry.feature().create("air_domain", "Block")
    air.set("size", A(["0.012[m]", "0.003[m]", "0.012[m]"]))
    air.set("pos", A(["-0.006[m]", "0[m]", "-0.006[m]"]))
    fluid = geometry.feature().create("fluid_domain", "Difference")
    fluid.selection("input").set(A(["air_domain"]))
    fluid.selection("input2").set(A(["solid_union"]))
    fluid.set("keepsubtract", "on")
    geometry.run()
    return component, geometry


def _build_full_geometry_from_cleared_step(java, mother_step: Path, params: dict, jpype):
    """导入 COMSOL 已清除中心针翅的母型，再在 COMSOL 内生成翼型阵列。"""
    require_clean_step(mother_step)
    component = java.component().create("comp1", True)
    geometry = component.geom().create("geom1", 3)
    geometry.lengthUnit("m")
    A = jpype.JArray(jpype.JString)
    mother = geometry.feature().create("mother_center_cleared", "Import")
    mother.set("filename", str(mother_step.resolve()))
    base = geometry.feature().create("hotspot_base", "Block")
    base.set("size", A(["0.0025[m]", "0.0001[m]", "0.0025[m]"]))
    base.set("pos", A(["-0.00125[m]", "0[m]", "-0.00125[m]"]))
    root_tags = _add_scaled_airfoil_array(geometry, params, jpype, "scaled")
    rooted_fins = geometry.feature().create("rooted_fins", "Union")
    rooted_fins.selection("input").set(A(["scaled_extrude"] + root_tags))
    rooted_fins.set("intbnd", "off")
    fin_union = geometry.feature().create("fin_union", "Union")
    fin_union.selection("input").set(A(["mother_center_cleared", "hotspot_base", "rooted_fins"]))
    fin_union.set("intbnd", "on")
    chip = geometry.feature().create("chip_source", "Block")
    chip.set("size", A(["0.003[m]", "0.0001[m]", "0.003[m]"]))
    chip.set("pos", A(["-0.0015[m]", "-0.0001[m]", "-0.0015[m]"]))
    solid_union = geometry.feature().create("solid_union", "Union")
    solid_union.selection("input").set(A(["fin_union", "chip_source"]))
    solid_union.set("intbnd", "on")
    air = geometry.feature().create("air_domain", "Block")
    air.set("size", A(["0.012[m]", "0.003[m]", "0.012[m]"]))
    air.set("pos", A(["-0.006[m]", "0[m]", "-0.006[m]"]))
    fluid = geometry.feature().create("fluid_domain", "Difference")
    fluid.selection("input").set(A(["air_domain"]))
    fluid.selection("input2").set(A(["solid_union"]))
    fluid.set("keepsubtract", "on")
    geometry.run()
    return component, geometry




def _extract_metrics(model, component, case: str, grid_level: str, model_path: Path) -> dict:
    result = model.java.result()
    operators = (("ave_chip", "Average", "sel_chip"), ("max_chip", "Maximum", "sel_chip"), ("min_chip", "Minimum", "sel_chip"), ("ave_in", "Average", "sel_inlet"), ("ave_out", "Average", "sel_outlet"))
    for tag, feature_type, selection in operators:
        op = component.cpl().create(tag, feature_type)
        op.selection().named(selection)
    def evaluate(expression: str) -> float:
        values = model.evaluate(expression)
        if hasattr(values, "__iter__") and not isinstance(values, (str, bytes)):
            values = list(values)[0]
        return float(values)
    metrics = {
        "case": case, "grid": grid_level, "model_path": str(model_path),
        "t_chip_avg_K": evaluate("ave_chip(T)"), "t_chip_max_K": evaluate("max_chip(T)"), "t_chip_min_K": evaluate("min_chip(T)"),
        "p_in_Pa": evaluate("ave_in(p)"), "p_out_Pa": evaluate("ave_out(p)"),
    }
    metrics["pressure_drop_Pa"] = abs(metrics["p_in_Pa"] - metrics["p_out_Pa"])
    metrics["thermal_resistance_K_per_W"] = (metrics["t_chip_avg_K"] - 293.15) / 1.0
    return metrics


def build_full_physics_case(case: str, grid_level: str, solve: bool, thermal_only: bool = False, clean_step: Path | None = None, cleared_step: Path | None = None, solver_mode: str = "manual") -> Path:
    require_source_xt()
    try:
        import jpype
        import mph
    except ImportError as exc:
        raise RuntimeError("当前 Python 环境缺少 MPh/jpype1。") from exc
    config = load_config()
    mph.option("session", "stand-alone")
    client = mph.start(cores=1, version="6.3")
    model = client.create(f"HybridAirPhysics_{case}_{grid_level}")
    try:
        if cleared_step is not None:
            component, geometry = _build_full_geometry_from_cleared_step(model.java, cleared_step, _case_params(config, case), jpype)
        elif clean_step is None:
            component, geometry = _build_full_geometry(model.java, _case_params(config, case), jpype)
        else:
            component, geometry = _build_full_geometry_from_step(model.java, clean_step, jpype)
        audit = _configure_full_physics(model, component, geometry, jpype, grid_level, thermal_only, solver_mode, config)
        suffix_base = "thermal_only" if thermal_only else "air_physics"
        suffix = f"{suffix_base}_{solver_mode}" if solver_mode in {"auto", "continuation"} else suffix_base
        model_name = f"{case}_{grid_level}_{suffix}"
        model_path = OUT_ROOT / case / f"{model_name}.mph"
        model_path.parent.mkdir(parents=True, exist_ok=True)
        solved = False
        error = None
        if solve:
            try:
                model.java.sol("sol1").runAll()
                solved = True
            except Exception as exc:
                error = str(exc)
        model.save(str(model_path.resolve()))
        output = {"case": case, "grid": grid_level, "thermal_only": thermal_only, "solved": solved, "solve_error": error, "geometry": audit}
        if solved:
            output["metrics"] = _extract_metrics(model, component, case, grid_level, model_path)
        run_suffix = "thermal_only" if thermal_only else "run"
        if solver_mode in {"auto", "continuation"}:
            run_suffix = f"{run_suffix}_{solver_mode}"
        (OUT_ROOT / "results" / f"{case}_{grid_level}_{run_suffix}.json").write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
        return model_path
    finally:
        try:
            client.disconnect()
        except RuntimeError:
            pass


def build_staged_replacement(case: str) -> Path:
    """分别导出清除母型和翼型阵列，再重新导入为最终替换几何。"""
    require_source_xt()
    config = load_config()
    params = _case_params(config, case)
    try:
        import jpype
        import mph
    except ImportError as exc:
        raise RuntimeError("当前 Python 环境缺少 MPh/jpype1，无法启动 COMSOL。") from exc

    case_dir = OUT_ROOT / case
    case_dir.mkdir(parents=True, exist_ok=True)
    mother_step = OUT_ROOT / "converted_step" / "mother_center_cleared.step"
    fins_step = OUT_ROOT / "converted_step" / f"airfoil_{case}_scaled.step"
    final_step = OUT_ROOT / "converted_step" / f"hybrid_hotspot_{case}_clean.step"
    final_model = case_dir / f"{case}_hybrid_air_heat_sink.mph"
    client = mph.start(cores=1, version="6.3")
    models = []
    A = jpype.JArray(jpype.JString)
    try:
        mother = client.create(f"MotherClear_{case}")
        models.append(mother)
        comp = mother.java.component().create("comp1", True)
        geom = comp.geom().create("geom1", 3)
        geom.lengthUnit("m")
        imp = geom.feature().create("xt_mother", "Import")
        imp.set("filename", str(SOURCE_XT.resolve()))
        cut = geom.feature().create("center_cut", "Block")
        cut.set("size", A(["0.0025[m]", "0.0007[m]", "0.0025[m]"]))
        cut.set("pos", A(["-0.00125[m]", "0[m]", "-0.00125[m]"]))
        dif = geom.feature().create("center_cleared", "Difference")
        dif.selection("input").set(A(["xt_mother"]))
        dif.selection("input2").set(A(["center_cut"]))
        base = geom.feature().create("hotspot_base", "Block")
        base.set("size", A(["0.0025[m]", "0.0001[m]", "0.0025[m]"]))
        base.set("pos", A(["-0.00125[m]", "0[m]", "-0.00125[m]"]))
        geom.run()
        geom.exportFinal(str(mother_step.resolve()))

        fins = client.create(f"FinsOnly_{case}")
        models.append(fins)
        fins.java.component().create("comp1", True)
        comp = fins.java.component().create("comp2", True)
        geom = comp.geom().create("geom2", 3)
        geom.lengthUnit("m")
        _add_scaled_airfoil_array(geom, params, jpype, "scaled")
        geom.run()
        # 阵列由 24 个独立实体组成，使用当前几何导出接口保留多实体 STEP。
        geom.export(str(fins_step.resolve()))

        combined = client.create(f"HybridClean_{case}")
        models.append(combined)
        comp = combined.java.component().create("comp1", True)
        geom = comp.geom().create("geom1", 3)
        geom.lengthUnit("m")
        mother_imp = geom.feature().create("mother_clean", "Import")
        mother_imp.set("filename", str(mother_step.resolve()))
        fins_imp = geom.feature().create("airfoil_fins", "Import")
        fins_imp.set("filename", str(fins_step.resolve()))
        geom.run()
        geom.export(str(final_step.resolve()))
        combined.save(str(final_model.resolve()))
        audit = {
            "case": case,
            "scale_factor": _scale(params),
            "center_clear_box_mm": {"x": 2.5, "y": 0.7, "z": 2.5},
            "source_mother_step": str(mother_step),
            "airfoil_step": str(fins_step),
            "final_step": str(final_step),
            "final_domain_count": int(geom.getNDomains()),
            "final_boundary_count": int(geom.getNBoundaries()),
            "geometry_run_success": True,
            "center_pinfin_removed_by_center_clear": True,
        }
        (OUT_ROOT / "geometry_audit" / f"{case}_staged_replacement_audit.json").write_text(
            json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    finally:
        try:
            client.disconnect()
        except RuntimeError:
            pass
    return final_model


def write_import_manifest(step_path: Path) -> Path:
    require_clean_step(step_path)
    config = load_config()
    status = config.setdefault("status", {})
    status["xt_converted"] = True
    status["center_pinfin_removed"] = True
    config["converted_step"] = str(step_path)
    output = OUT_ROOT / "geometry_audit" / "import_manifest.json"
    output.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    return output


def build_comsol_import_model(step_path: Path, case: str) -> None:
    """导入干净 STEP 并建立最小 COMSOL 几何骨架。

    该入口只负责导入和保存待检查模型，不自动猜测实体选择、边界选择
    或求解。COMSOL 中的域选择必须在几何尺寸清单确认后人工复核。
    """
    require_clean_step(step_path)
    try:
        import jpype
        import mph
    except ImportError as exc:
        raise RuntimeError("当前 Python 环境缺少 MPh/jpype1，无法启动 COMSOL。") from exc

    case_dir = OUT_ROOT / case
    case_dir.mkdir(parents=True, exist_ok=True)
    model_path = case_dir / f"{case}_geometry_import_check.mph"
    client = mph.start()
    try:
        model = client.create(f"HybridHotspot_{case}")
        java = model.java
        component = java.component().create("comp1", True)
        geometry = component.geom().create("geom1", 3)
        geometry.lengthUnit("m")
        imported = geometry.feature().create("source_heat_sink", "Import")
        imported.set("filename", str(step_path.resolve()))
        geometry.run()
        java.study().create("std1")
        java.study("std1").create("stat", "Stationary")
        model.save(str(model_path))
    finally:
        client.remove(model.name)
        client.disconnect()


def main() -> None:
    parser = argparse.ArgumentParser(description="分区热点空气冷却三维模型前置审计与 STEP 导入入口")
    parser.add_argument("--audit", action="store_true", help="检查 X_T 工作副本并写入审计 JSON")
    parser.add_argument("--step", type=Path, default=DEFAULT_STEP, help="经过 CAD 清理的 STEP 文件")
    parser.add_argument("--register-step", action="store_true", help="登记已清理 STEP，不启动 COMSOL")
    parser.add_argument("--import-comsol", action="store_true", help="导入 STEP 并保存 COMSOL 几何检查模型")
    parser.add_argument("--xt-import-comsol", action="store_true", help="用 COMSOL 直接导入 X_T，并导出未清理 STEP 检查副本")
    parser.add_argument("--xt-output", type=Path, default=DEFAULT_IMPORTED_STEP, help="X_T 导出 STEP 检查副本路径")
    parser.add_argument("--scaled-preview", action="store_true", help="生成 X_T 加缩放翼型阵列的 COMSOL 几何预览")
    parser.add_argument("--replacement-geometry", action="store_true", help="执行中心清除和缩放翼型阵列替换几何检查")
    parser.add_argument("--staged-replacement", action="store_true", help="分阶段导出母型清除、翼型阵列和最终替换 STEP")
    parser.add_argument("--full-physics", action="store_true", help="建立空气流热耦合模型并按网格等级保存")
    parser.add_argument("--grid-level", choices=("coarse", "medium", "fine"), default="coarse")
    parser.add_argument("--solve", action="store_true", help="求解 full-physics 模型")
    parser.add_argument("--thermal-only", action="store_true", help="仅求解固体/流体传热，用于定位流动耦合问题")
    parser.add_argument("--case", choices=("baseline", "optimized", "custom"), default="baseline")
    parser.add_argument("--gmsh-clean", action="store_true", help="使用 Gmsh OCC 清理后的当前 case STEP")
    parser.add_argument("--cleared-step", action="store_true", help="使用 COMSOL 已清除中心区域的母型 STEP，并在 COMSOL 内生成翼型阵列")
    parser.add_argument("--auto-solver", action="store_true", help="使用 COMSOL 自动求解序列，生成独立模型文件")
    parser.add_argument("--continuation", action="store_true", help="采用热源功率参数延续 0→1 W")
    args = parser.parse_args()

    if not any((args.audit, args.register_step, args.import_comsol, args.xt_import_comsol, args.scaled_preview, args.replacement_geometry, args.staged_replacement, args.full_physics)):
        parser.error("至少指定 --audit、--register-step、--import-comsol、--xt-import-comsol、--scaled-preview、--replacement-geometry、--staged-replacement 或 --full-physics")
    if args.audit:
        print(json.dumps(source_audit(), ensure_ascii=False, indent=2))
        print(f"审计文件: {write_audit()}")
    if args.register_step:
        print(f"登记文件: {write_import_manifest(args.step)}")
    if args.import_comsol:
        build_comsol_import_model(args.step, args.case)
        print("已生成 COMSOL 几何导入检查模型；尚未配置物理场、网格或求解。")
    if args.xt_import_comsol:
        output = import_xt_and_export_step(args.xt_output)
        print(f"已完成 X_T 直接导入和 STEP 检查副本导出: {output}")
        print("注意：该 STEP 尚未完成中心针翅删除和热点区域审计，不能登记为最终 clean STEP。")
    if args.scaled_preview:
        output = build_scaled_preview(args.case)
        print(f"已生成缩放阵列几何预览: {output}")
        print(f"三维迁移缩放因子: {SCALE_FACTOR}; 原 X_T 中心针翅仍未删除。")
    if args.replacement_geometry:
        output = build_replacement_geometry(args.case)
        print(f"已生成中心替换几何检查模型: {output}")
    if args.staged_replacement:
        output = build_staged_replacement(args.case)
        print(f"已生成分阶段最终替换几何模型: {output}")
    if args.full_physics:
        clean_step = OUT_ROOT / "converted_step" / f"gmsh_clean_{args.case}.step" if args.gmsh_clean else None
        cleared_step = OUT_ROOT / "converted_step" / "mother_center_cleared.step" if args.cleared_step else None
        solver_mode = "continuation" if args.continuation else ("auto" if args.auto_solver else "manual")
        output = build_full_physics_case(args.case, args.grid_level, args.solve, args.thermal_only, clean_step, cleared_step, solver_mode)
        print(f"已生成空气流热模型: {output}")


if __name__ == "__main__":
    main()
