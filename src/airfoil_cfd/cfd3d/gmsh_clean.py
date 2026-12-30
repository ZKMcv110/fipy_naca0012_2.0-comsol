"""用 Gmsh OCC 从 X_T 转出的 STEP 生成空气冷却分区式散热器 STEP。

输入是 X_T 的 COMSOL 导出副本，不修改原始 X_T。输出尺寸单位采用 STEP 的毫米单位。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import gmsh

from .hybrid_geometry import airfoil_points


from airfoil_cfd.paths import project_root

ROOT = project_root() / "comsol_3d_airfoil_radiator"
OUT_ROOT = ROOT / "generated_hybrid_hotspot_air_heat_sink"
CONFIG = OUT_ROOT / "hybrid_hotspot_config.json"
SOURCE_STEP = OUT_ROOT / "converted_step" / "source_imported.step"
OUT_DIR = OUT_ROOT / "converted_step"
AUDIT_DIR = OUT_ROOT / "geometry_audit"




def add_prism(points: list[tuple[float, float]], y0: float, height: float) -> tuple[int, int]:
    point_tags = [gmsh.model.occ.addPoint(x, y0, z) for x, z in points]
    lines = [gmsh.model.occ.addLine(point_tags[i], point_tags[(i + 1) % len(point_tags)]) for i in range(len(point_tags))]
    wire = gmsh.model.occ.addWire(lines)
    face = gmsh.model.occ.addPlaneSurface([wire])
    result = gmsh.model.occ.extrude([(2, face)], 0, height, 0)
    volumes = [tag for dim, tag in result if dim == 3]
    if len(volumes) != 1:
        raise RuntimeError(f"翼型拉伸未生成单一体，结果={result}")
    return 3, volumes[0]


def build(case: str) -> Path:
    config = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    params = config[f"{case}_params"]
    if not SOURCE_STEP.exists():
        raise FileNotFoundError(SOURCE_STEP)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    output = OUT_DIR / f"gmsh_clean_{case}.step"

    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.model.add(f"gmsh_clean_{case}")
        imported = gmsh.model.occ.importShapes(str(SOURCE_STEP))
        mother = [item for item in imported if item[0] == 3]
        if len(mother) != 1:
            raise RuntimeError(f"母型 STEP 应有 1 个体，实际为 {mother}")

        center = gmsh.model.occ.addBox(-1.25, 0.0, -1.25, 2.5, 0.7, 2.5)
        cleared, _ = gmsh.model.occ.cut(mother, [(3, center)], removeObject=True, removeTool=True)
        if len(cleared) != 1:
            raise RuntimeError(f"中心清除后母型不是单一体：{cleared}")

        base = gmsh.model.occ.addBox(-1.25, 0.0, -1.25, 2.5, 0.1, 2.5)
        chord = 0.084
        row_pitch = params["Tt"] * 0.42
        array_len = (7 * (1 + params["Ts"]) * 0.084 + params["Tad"] * 0.084 + 0.084)
        x_origin = -array_len / 2.0
        tools: list[tuple[int, int]] = [(3, base)]
        for row, z_shift in enumerate((-row_pitch, 0.0, row_pitch)):
            for col in range(8):
                stagger = params["Tad"] * chord if row % 2 else 0.0
                x_shift = x_origin + col * (1 + params["Ts"]) * chord + stagger
                points = airfoil_points(params, chord, x_shift, z_shift)
                fin = add_prism(points, 0.10, 0.56)
                root_size = 0.8 * chord
                root = gmsh.model.occ.addBox(x_shift + 0.5 * chord - 0.5 * root_size, 0.0, z_shift - 0.5 * root_size, root_size, 0.15, root_size)
                tools.extend([fin, (3, root)])

        fused, _ = gmsh.model.occ.fuse(cleared, tools, removeObject=True, removeTool=True)
        gmsh.model.occ.synchronize()
        gmsh.model.occ.removeAllDuplicates()
        gmsh.model.occ.synchronize()
        volumes = gmsh.model.getEntities(3)
        if len(volumes) != 1:
            raise RuntimeError(f"布尔合并后应为 1 个实体，实际为 {len(volumes)}")
        gmsh.write(str(output))
        bbox = gmsh.model.getBoundingBox(-1, -1)
        audit = {
            "case": case,
            "source_step": str(SOURCE_STEP),
            "output_step": str(output),
            "source_xt_preserved": True,
            "scale_factor": config["three_d_geometry_scale_factor"],
            "parameters": params,
            "array": {"rows": 3, "columns": 8, "chord_mm": chord, "fin_height_mm": 0.56},
            "domain_count": len(volumes),
            "bbox_mm": bbox,
            "boolean_cleaned": True,
        }
        (AUDIT_DIR / f"{case}_gmsh_clean_audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
        return output
    finally:
        gmsh.finalize()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", choices=("baseline", "optimized", "both"), default="both")
    args = parser.parse_args()
    cases = ("baseline", "optimized") if args.case == "both" else (args.case,)
    for case in cases:
        print(build(case))


if __name__ == "__main__":
    main()
