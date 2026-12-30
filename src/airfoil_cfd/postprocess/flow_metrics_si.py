"""Single-state 3D steady CHT metrics. All arguments and results are in SI."""
from math import isclose, isfinite


def positive(name, x):
    if not isfinite(x) or x <= 0:
        raise ValueError(f"{name} must be finite and positive, got {x}")
    return x


def hydraulic_thermal(*, p_in, p_out, q_in, mass_in, area, dh, length,
                      heat_area, k_ref, power, t_in, t_chip):
    """q_in/mass_in are inward-positive integrals over the same inlet.
    Nu is chip power/footprint/chip-to-inlet rise, NOT a wall-average Nu.
    f is a Darcy-equivalent for the entire selected pressure-drop length.
    """
    vals = locals().copy()
    if not all(isfinite(v) for v in vals.values()):
        raise ValueError("nonfinite metric input")
    for key in ("q_in", "mass_in", "area", "dh", "length", "heat_area", "k_ref", "power"):
        positive(key, vals[key])
    rise = positive("chip-to-inlet temperature rise", t_chip - t_in)
    dp = p_in - p_out
    u_bulk, rho = q_in / area, mass_in / q_in
    return {"pressure_drop_Pa": dp, "bulk_velocity_m_s": u_bulk,
            "inlet_effective_density_kg_m3": rho, "inlet_area_m2": area,
            "inlet_volume_flow_m3_s": q_in, "inlet_mass_flow_kg_s": mass_in,
            "hydraulic_power_W": dp * q_in,
            "thermal_resistance_K_per_W": rise / power,
            "darcy_reference_length_m": length, "hydraulic_diameter_m": dh,
            "heat_reference_area_m2": heat_area, "reference_k_W_mK": k_ref,
            "f3D": 2 * dp * dh / (rho * u_bulk**2 * length),
            "Nu3D": power * dh / (heat_area * rise * k_ref)}


def outward_energy(net_external_W, power_W):
    positive("power", power_W)
    if not isfinite(net_external_W):
        raise ValueError("nonfinite total external energy flux")
    residual = net_external_W - power_W
    return {"external_energy_flux_W": net_external_W, "energy_balance_residual_W": residual,
            "energy_balance_error_relative": abs(residual) / power_W}


def same_flow_pec(candidate, baseline, *, relative_flow_tolerance=1e-4):
    """Matched-inlet-flow Nu/f PEC, not direct electrical power or a new CFD J."""
    if not 0 <= relative_flow_tolerance < 1:
        raise ValueError("invalid relative flow tolerance")
    for k in ("thermal_reference_profile", "metrics_convention"):
        if not baseline[k] or candidate[k] != baseline[k]:
            raise ValueError(f"unmatched {k}")
    keys = ("inlet_mass_flow_kg_s", "t_in_K", "power_W", "inlet_area_m2",
            "hydraulic_diameter_m", "darcy_reference_length_m",
            "heat_reference_area_m2", "reference_k_W_mK")
    for k in keys:
        b, c = positive(k, baseline[k]), positive(k, candidate[k])
        tol = relative_flow_tolerance if k == "inlet_mass_flow_kg_s" else 1e-6
        if not isclose(c, b, rel_tol=tol, abs_tol=0.0):
            raise ValueError(f"unmatched {k}; do not compare as a same-flow pair")
    nr = positive("candidate Nu", candidate["Nu3D"]) / positive("baseline Nu", baseline["Nu3D"])
    fr = positive("candidate f", candidate["f3D"]) / positive("baseline f", baseline["f3D"])
    return nr / fr**(1.0 / 3.0)
