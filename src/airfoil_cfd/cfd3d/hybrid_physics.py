"""历史分区热流共轭模型的物理边界、材料、网格和求解器设置。"""
from __future__ import annotations

def _box_selection(comp, jpype, name: str, dimension: int, bounds: dict[str, str], condition: str) -> list[int]:
    selection = comp.selection().create(name, "Box")
    selection.set("entitydim", jpype.JInt(dimension))
    selection.set("condition", condition)
    for key, value in bounds.items():
        selection.set(key, value)
    return [int(item) for item in selection.entities()]


def _explicit_selection(comp, jpype, name: str, dimension: int, entities: list[int]) -> None:
    selection = comp.selection().create(name, "Explicit")
    selection.geom("geom1", jpype.JInt(dimension))
    selection.set(jpype.JArray(jpype.JInt)(entities))


def _try_set(feature, key: str, value: str) -> bool:
    try:
        feature.set(key, value)
        return True
    except Exception:
        return False


def _configure_full_physics(model, component, geometry, jpype, grid_level: str, thermal_only: bool = False, solver_mode: str = "manual", config: dict | None = None) -> dict:
    config = config or {}
    settings = config.get("physics", {})
    inlet_temperature = float(settings.get("inlet_temperature_K", 293.15))
    inlet_velocity = float(settings.get("inlet_velocity_m_per_s", 0.05))
    chip_power = float(settings.get("chip_power_W", 1.0))
    domain_count = int(geometry.getNDomains())
    # 几何顺序经 COMSOL 6.3 实测：fluid_domain 为域 1，chip_source 为域 3。
    fluid_domains = _box_selection(
        component, jpype, "air_probe", 3,
        {"xmin": "-0.000001[m]", "xmax": "0.000001[m]", "ymin": "0.0009[m]", "ymax": "0.0011[m]", "zmin": "-0.000001[m]", "zmax": "0.000001[m]"},
        "intersects",
    )
    if len(fluid_domains) != 1:
        raise RuntimeError(f"空气域探针选择异常: {fluid_domains}")
    chip_domains = _box_selection(
        component, jpype, "chip_box", 3,
        {"xmin": "-0.0016[m]", "xmax": "0.0016[m]", "ymin": "-0.00011[m]", "ymax": "0.00001[m]", "zmin": "-0.0016[m]", "zmax": "0.0016[m]"},
        "inside",
    )
    if len(chip_domains) != 1:
        raise RuntimeError(f"芯片域选择异常: {chip_domains}")
    solid_domains = [index for index in range(1, domain_count + 1) if index not in fluid_domains]
    aluminum_domains = [index for index in solid_domains if index not in chip_domains]
    _explicit_selection(component, jpype, "sel_air", 3, fluid_domains)
    _explicit_selection(component, jpype, "sel_chip", 3, chip_domains)
    _explicit_selection(component, jpype, "sel_solid", 3, solid_domains + chip_domains)
    _explicit_selection(component, jpype, "sel_aluminum", 3, aluminum_domains)

    inlet = _box_selection(component, jpype, "sel_inlet", 2, {"xmin": "-0.006000001[m]", "xmax": "-0.005999999[m]", "ymin": "0.000001[m]", "ymax": "0.002999[m]", "zmin": "-0.005999[m]", "zmax": "0.005999[m]"}, "intersects")
    outlet = _box_selection(component, jpype, "sel_outlet", 2, {"xmin": "0.005999999[m]", "xmax": "0.006000001[m]", "ymin": "0.000001[m]", "ymax": "0.002999[m]", "zmin": "-0.005999[m]", "zmax": "0.005999[m]"}, "intersects")
    if not inlet or not outlet:
        raise RuntimeError(f"入口/出口边界选择为空: inlet={inlet}, outlet={outlet}")

    java = model.java
    java.param().set("T_in", f"{inlet_temperature}[K]")
    java.param().set("U0", f"{inlet_velocity}[m/s]")
    java.param().set("P0", f"{chip_power}[W]")

    mat_air = component.material().create("mat_air", "Common")
    mat_air.label("Air")
    mat_air.materialType("nonSolid")
    mat_air.selection().named("sel_air")
    mat_air.propertyGroup("def").set("density", "1.2[kg/m^3]")
    mat_air.propertyGroup("def").set("dynamicviscosity", "1.8e-5[Pa*s]")
    mat_air.propertyGroup("def").set("heatcapacity", "1005[J/(kg*K)]")
    mat_air.propertyGroup("def").set("thermalconductivity", "0.026[W/(m*K)]")
    mat_air.propertyGroup("def").set("ratioofspecificheat", "1.4")
    mat_air.propertyGroup("def").set("molarmass", "0.02897[kg/mol]")

    mat_al = component.material().create("mat_al", "Common")
    mat_al.label("Aluminum heat sink")
    mat_al.materialType("solid")
    mat_al.selection().named("sel_aluminum")
    mat_al.propertyGroup("def").set("density", "2700[kg/m^3]")
    mat_al.propertyGroup("def").set("heatcapacity", "900[J/(kg*K)]")
    mat_al.propertyGroup("def").set("thermalconductivity", "238[W/(m*K)]")

    mat_chip = component.material().create("mat_chip", "Common")
    mat_chip.label("Chip equivalent solid")
    mat_chip.materialType("solid")
    mat_chip.selection().named("sel_chip")
    mat_chip.propertyGroup("def").set("density", "2200[kg/m^3]")
    mat_chip.propertyGroup("def").set("heatcapacity", "730[J/(kg*K)]")
    mat_chip.propertyGroup("def").set("thermalconductivity", "1.4[W/(m*K)]")

    ht = component.physics().create("ht", "HeatTransferInSolidsAndFluids", "geom1")
    ht.prop("ShapeProperty").set("order_temperature", "1")
    ht.selection().all()
    ht.feature("fluid1").selection().named("sel_air")
    inflow_heat = ht.create("ifl1", "Inflow", jpype.JInt(2))
    inflow_heat.selection().set(jpype.JArray(jpype.JInt)(inlet))
    inflow_heat.set("Tustr", "T_in")
    inflow_heat.set("pustr", "1[atm]")
    ht.create("ofl1", "ConvectiveOutflow", jpype.JInt(2)).selection().set(jpype.JArray(jpype.JInt)(outlet))
    heat = ht.create("hs1", "HeatSource", jpype.JInt(3))
    heat.selection().named("sel_chip")
    heat.set("heatSourceType", "HeatRate")
    heat.set("P0", "P0")

    spf = component.physics().create("spf", "LaminarFlow", "geom1")
    spf.selection().named("sel_air")
    spf.prop("AdvancedSettingProperty").set("UsePseudoTime", "0")
    inlet_feature = spf.create("inl1", "InletBoundary", jpype.JInt(2))
    inlet_feature.selection().set(jpype.JArray(jpype.JInt)(inlet))
    inlet_feature.set("U0in", "U0")
    outlet_feature = spf.create("out1", "OutletBoundary", jpype.JInt(2))
    outlet_feature.selection().set(jpype.JArray(jpype.JInt)(outlet))
    outlet_feature.set("BoundaryCondition", "Pressure")
    outlet_feature.set("p0", "0")

    nitf = component.multiphysics().create("nitf1", "NonIsothermalFlow", jpype.JInt(3))
    nitf.set("Fluid_physics", "spf")
    nitf.set("Heat_physics", "ht")

    # 给耦合稳态问题提供有限的初始场，避免翼型狭窄通道中的温度自由度
    # 在第一次牛顿迭代时出现 NaN/Inf。
    _try_set(ht.feature("init1"), "Tinit", "T_in")
    _try_set(spf.feature("init1"), "u", "U0")
    _try_set(spf.feature("init1"), "v", "0[m/s]")
    _try_set(spf.feature("init1"), "w", "0[m/s]")
    _try_set(spf.feature("init1"), "p", "0[Pa]")

    mesh = component.mesh().create("mesh1", "geom1")
    hauto = {"coarse": 9, "medium": 8, "fine": 7}[grid_level]
    mesh.feature("size").set("hauto", str(hauto))
    mesh_audit = {"global_hauto": hauto, "applied": ["global_auto"], "failed": []}
    mesh.run()

    java.study().create("std1")
    study = java.study("std1")
    if solver_mode == "continuation":
        param = study.create("param", "Parametric")
        param.set("pname", "P0")
        param.set("plistarr", jpype.JArray(jpype.JString)(["0[W]", "0.01[W]", "0.1[W]", "1[W]"]))
    study.create("stat", "Stationary")
    java.study("std1").feature("stat").setSolveFor("/physics/ht", True)
    java.study("std1").feature("stat").setSolveFor("/physics/spf", not thermal_only)
    java.study("std1").feature("stat").setSolveFor("/multiphysics/nitf1", not thermal_only)
    if solver_mode == "auto":
        java.study("std1").createAutoSequences("all")
        solver_sequence = "COMSOL_auto_sequence"
    else:
        solver = java.sol().create("sol1")
        solver.study("std1")
        study_step = solver.create("st1", "StudyStep")
        study_step.set("studystep", "stat")
        variables = solver.create("v1", "Variables")
        variables.set("control", "stat")
        stationary = solver.create("s1", "Stationary")
        stationary.set("control", "stat")
        stationary.set("stol", "1e-4")
        fully_coupled = stationary.create("fc1", "FullyCoupled")
        fully_coupled.set("maxiter", "50")
        fully_coupled.set("minstep", "1e-4")
        solver_sequence = "sol1/st1-v1-s1/fc1"
    return {
        "domains": domain_count,
        "fluid_domains": fluid_domains,
        "chip_domains": chip_domains,
        "solid_domains": solid_domains,
        "aluminum_domains": aluminum_domains,
        "assembly_pairs": [str(tag) for tag in component.pair().tags()],
        "inlet_boundaries": inlet,
        "outlet_boundaries": outlet,
        "mesh_hauto": hauto,
        "mesh_settings": mesh_audit,
        "solver_sequence": solver_sequence,
        "continuation": solver_mode == "continuation",
        "thermal_only": thermal_only,
    }

