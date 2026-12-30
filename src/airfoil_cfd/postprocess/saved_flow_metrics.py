"""Read-only SI postprocessing of a single saved stationary 3-D hybrid-hotspot solution."""
from contextlib import contextmanager
import json
from math import isclose, isfinite
from pathlib import Path
from uuid import uuid4

from .flow_metrics_si import hydraulic_thermal, outward_energy, positive

PROFILE = "hybrid-hotspot-12x3mm-chip3x3"
CONVENTION = "3d-v2-chip-footprint-Nu_Darcy-inlet-bulk-static-dp"


def solution_dataset(java, requested=None):
    datasets = java.result().dataset()
    eligible = {}
    for raw in datasets.tags():
        tag = str(raw)
        if requested and tag != requested:
            continue
        d = java.result().dataset(tag)
        if str(d.getType()) != "Solution":
            continue
        sol = str(d.getString("solution"))
        if sol and not java.sol(sol).isEmpty():
            eligible[tag] = sol
    if len(eligible) != 1:
        raise ValueError(f"Select a single solved Solution dataset using --dataset; eligible: {eligible}")
    ds, sol = next(iter(eligible.items()))
    sequence = java.sol(sol)
    kinds = {str(sequence.feature(t).getType()) for t in sequence.feature().tags()}
    if "Stationary" not in kinds or {"Time", "Eigenvalue"} & kinds:
        raise ValueError(f"{sol} is not an unambiguous stationary solver sequence: {kinds}")
    outer = sequence.getSolutioninfo().getOuterSolnum()
    if outer is not None and len(outer) > 1:
        raise ValueError(f"{ds} has multiple outer solutions; export one explicit stationary state first")
    return ds, sol


def result_unit(kind, expr):
    """Set numerical result units explicitly, independent of display preferences."""
    if expr=="1":
        return {"IntSurface":"m^2","IntVolume":"m^3"}[kind]
    return {"p":"Pa","x":"m","T":"K","T_in":"K","P0":"W","U0":"m/s",
            "(u*nx+v*ny+w*nz)":"m^3/s","spf.rho*(u*nx+v*ny+w*nz)":"kg/s",
            "ht.nteflux":"W"}[expr]


def evaluate(java, dataset, tag, kind, selection, expr, order=8):
    all_nodes = java.result().numerical()
    tag = f"{tag}_{uuid4().hex[:12]}"
    n = all_nodes.create(tag, kind)
    try:
        n.set("data", dataset)
        if isinstance(selection, str):
            n.selection().named(selection)
        else:
            import jpype
            n.selection().set(jpype.JArray(jpype.JInt)(selection))
        n.set("expr", expr)
        n.set("unit", result_unit(kind, expr))
        if kind.startswith("Int"):
            n.set("intorderactive", True)
            import jpype
            n.set("intorder", jpype.JInt(order))
        result = n.computeResult()[0]
        if len(result) != 1 or len(result[0]) != 1:
            raise ValueError("multiple solution values: export one stationary state explicitly")
        v = float(result[0][0])
        if not isfinite(v):
            raise ValueError(f"nonfinite {expr}")
        return v
    finally:
        all_nodes.remove(tag)


def external_boundaries(geom):
    ids = [i for i in range(1, geom.getNBoundaries()+1)
           if len({int(d) for d in geom.getAdj(2, 3, i) if d > 0}) == 1]
    if not ids:
        raise ValueError("no exterior boundaries for total energy balance")
    return ids


def validate_profile_bindings(java):
    """Never substitute nominal P0/T_in if the physics no longer uses them."""
    c = java.component("comp1")
    ht = c.physics("ht")
    heat, inlet = ht.feature("hs1"), ht.feature("ifl1")
    for phys, group, expected in ((ht,"hs1","sel_chip"), (ht,"ifl1","sel_inlet"),
                                  (ht,"ofl1","sel_outlet"), (c.physics("spf"),"inl1","sel_inlet"),
                                  (c.physics("spf"),"out1","sel_outlet")):
        feature = phys.feature(group)
        ids = set(c.selection(expected).entities())
        if not feature.isActive() or not ids or set(feature.selection().entities()) != ids:
            raise ValueError(f"{group} does not map to the active {expected} selection")
    for feature, prop, ref in ((heat,"heatSourceType","HeatRate"), (heat,"P0","P0"),
                              (inlet,"Tustr","T_in")):
        if str(feature.getString(prop)).strip() != ref:
            raise ValueError(f"{prop} is not the verified {ref} profile definition")


def process(model, case, grid, path, *, profile, dataset=None):
    if profile != PROFILE:
        raise ValueError("Unverified reference geometry; choose the matching geometry profile explicitly")
    java = model.java
    validate_profile_bindings(java)
    ds, sol = solution_dataset(java, dataset)
    def ev(kind, selection, expr, order=8):
        return evaluate(java, ds, "pp", kind, selection, expr, order)
    inlet, outlet, chip = "sel_inlet", "sel_outlet", "sel_chip"
    def vexpr(expr):
        # Evaluate on the saved solution, not on the current editable parameter table.
        return ev("AvSurface", inlet, expr)
    pin, pout = vexpr("p"), ev("AvSurface", outlet, "p")
    tin, power = vexpr("T_in"), vexpr("P0")
    area = ev("IntSurface", inlet, "1")
    length = abs(vexpr("x") - ev("AvSurface", outlet, "x"))
    if not isclose(area, 0.012*0.003, rel_tol=1e-5) or not isclose(length, 0.012, rel_tol=1e-5):
        raise ValueError(f"inlet area {area} or length {length} disagrees with the stated profile")
    chip_volume = ev("IntVolume", chip, "1")
    if not isclose(chip_volume, 0.003**2 * 0.0001, rel_tol=1e-5):
        raise ValueError(f"chip volume {chip_volume} disagrees with the stated profile")
    normal = "(u*nx+v*ny+w*nz)"
    qin = -ev("IntSurface", inlet, normal)
    qout = ev("IntSurface", outlet, normal)
    mass_in = -ev("IntSurface", inlet, "spf.rho*"+normal)
    mass_out = ev("IntSurface", outlet, "spf.rho*"+normal)
    positive("net outlet mass flow", mass_out)
    positive("net outlet volume flow", qout)
    avg = ev("AvVolume", chip, "T")
    props = hydraulic_thermal(p_in=pin, p_out=pout, q_in=qin, mass_in=mass_in,
              area=area, dh=2*0.012*0.003/(0.012+0.003), length=length, heat_area=0.003**2,
              k_ref=0.026, power=power, t_in=tin, t_chip=avg)
    outer = external_boundaries(java.component("comp1").geom("geom1"))
    energy = outward_energy(ev("IntSurface", outer, "ht.nteflux", 10), power)
    nominal = vexpr("U0") if "U0" in [str(n) for n in java.param().varnames()] else None
    return dict(case=case, grid=grid, model_path=str(Path(path).resolve()),
        dataset=ds, solution=sol, metrics_convention=CONVENTION, thermal_reference_profile=profile,
        t_in_K=tin, power_W=power, nominal_velocity_m_s=nominal, t_chip_avg_K=avg,
        t_chip_max_K=ev("MaxVolume",chip,"T"), t_chip_min_K=ev("MinVolume",chip,"T"),
        t_out_avg_K=ev("AvSurface",outlet,"T"), p_in_Pa=pin, p_out_Pa=pout,
        flow_integral_in_m3_per_s=-qin, flow_integral_out_m3_per_s=qout,
        flow_conservation_error_relative=abs(qout-qin)/qin,
        outlet_mass_flow_kg_s=mass_out, mass_balance_error_relative=abs(mass_out-mass_in)/mass_in,
        energy_flux_in_W=ev("IntSurface",inlet,"ht.nteflux",10),
        energy_flux_out_W=ev("IntSurface",outlet,"ht.nteflux",10), exterior_boundary_count=len(outer),
        **props, **energy)


@contextmanager
def postprocess_client(legacy_version=None):
    import mph
    if legacy_version:
        yield mph.start(cores=1, version=legacy_version)
    else:
        from airfoil_cfd.runtime.comsol_2027 import project_backend, inspect_install, root_for
        with project_backend(inspect_install(root_for())) as (name, mode):
            yield mph.start(cores=1, version=name)


def add_common_args(parser):
    parser.add_argument("--reference-profile", required=True, choices=[PROFILE],
                        help="12x3 mm air inlet, x-flow length 12 mm, 3x3x0.1 mm chip, k_ref 0.026 W/(m K)")
    parser.add_argument("--dataset", help="single saved stationary Solution dataset tag; not a cut plane")
    parser.add_argument("--legacy-version", choices=["6.3"], help="explicit historic-only MPh runtime")


def write_new(path, value):
    path = Path(path)
    data = json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(data + "\n")
