"""Offline-only COMSOL core-count experiment planner and result comparator.

No solver is started. Future collectors must supply independent timing and quality
observations with provenance; comparison checks their schema, not raw MPH internals.
"""
import argparse
import importlib.metadata
import json
import math
from pathlib import Path
import platform
from statistics import median
import sys

from airfoil_cfd.cfd2d import case_workflow as w

CORES = (6, 8, 12)
RECIPE = "02a-default-cold-start-full-export-sequential"
# Predeclared numerical repeatability tolerances: (abs, rel), not CFD validation.
TOLERANCES = {
    "mesh": (0, 0), "Nu": (1e-5, 1e-3), "f": (1e-6, 1e-3),
    "T_in": (0.05, 0), "T_out": (0.05, 0), "T_wing": (0.05, 0),
    "v_in": (1e-6, 1e-3), "v_out": (1e-6, 1e-3),
    "p_in": (1e-3, 1e-3), "p_out": (1e-3, 1e-3),
    "vol": (1e-9, 1e-6), "Q_total": (1e-6, 1e-6), "delta_T": (0.05, 0),
    "mesh_quality_min": (1e-4, 1e-3),
    "mass_error_rel": (1e-4, 0), "energy_error_rel": (1e-4, 0),
}
LIMITS = {"mass_error_rel": 0.005, "energy_error_rel": 0.005}
COUNTERS = ("wall_s", "cpu_tree_s", "peak_tree_working_set_mib")


def finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def build_plan(recipe, environment, repeats=3):
    if type(repeats) is not int or repeats < 3 or repeats > 12:
        raise ValueError("use 3..12 independent repeats per core count")
    trials = []
    for i in range(repeats):
        order = CORES[i % 3:] + CORES[:i % 3]
        trials.extend({"trial": f"r{i+1:02d}-c{c}", "repeat": i+1, "cores": c} for c in order)
    payload = {"schema": 1, "recipe": recipe, "recipe_sha256": w.fingerprint(recipe),
               "environment": environment, "tolerances": {k: list(v) for k,v in TOLERANCES.items()},
               "quality_limits": LIMITS.copy(), "trials": trials, "repeats": repeats}
    return {**payload, "plan_id": w.fingerprint(payload)}


def actual_plan(row, host_profile, repeats, install_root):
    installation = w.runtime.inspect_install(w.runtime.root_for(install_root))
    versions = {p: importlib.metadata.version(p) for p in ("MPh", "JPype1")}
    source_hashes = {**w.recipe_source_hashes(), "validation/core_benchmark.py": w.digest(Path(__file__))}
    recipe = {"name": RECIPE, "install": installation, "python": sys.version, "packages": versions,
              "source_sha256": source_hashes, "inputs": w.normal(row)}
    env = {"machine": platform.node(), "platform": platform.platform(), "profile": host_profile,
           "measurement_scope": "fresh child startup-through-exit; CPU sum and sampled working set of worker and descendants",
           "cache": "disabled", "concurrency": "one independent trial at a time"}
    return build_plan(recipe, env, repeats)


def validate_plan(plan):
    # Reject changed plan content, including tolerances, order and recipe.
    canonical = build_plan(plan["recipe"], plan["environment"], plan["repeats"])
    if canonical != plan:
        raise ValueError("plan altered or unsupported")


def require_values(data, keys):
    if not isinstance(data, dict) or set(data) != set(keys) or not all(map(finite, data.values())):
        raise ValueError("missing, unknown or nonfinite measurements")


def check_metrics(m, limits):
    require_values(m, TOLERANCES)
    if int(m["mesh"]) != m["mesh"] or min(m[k] for k in
        ("mesh", "Nu", "f", "T_in", "T_out", "T_wing", "vol", "Q_total", "delta_T")) <= 0:
        raise ValueError("invalid mesh or thermal/hydraulic result")
    if not 0 < m["mesh_quality_min"] <= 1:
        raise ValueError("mesh quality outside (0,1]")
    if any(not 0 <= m[k] <= upper for k, upper in limits.items()):
        raise ValueError("mass/energy gate not met")


def validate_run(plan, trial, result):
    expected = {"plan_id": plan["plan_id"], "recipe_sha256": plan["recipe_sha256"],
                "environment": plan["environment"], "trial": trial["trial"], "cores": trial["cores"],
                "repeat": trial["repeat"], "exit_code": 0, "cached": False, "converged": True}
    if any(type(result.get(k)) is not type(v) or result.get(k) != v for k, v in expected.items()):
        raise ValueError("incomparable, cached, or failed trial")
    # References are supplied by a collector. Comparator does not authenticate logs.
    if not isinstance(result.get("artifact_id"), str) or not result["artifact_id"].strip():
        raise ValueError("require unique independent output provenance")
    if not isinstance(result.get("evidence_ref"), str) or not result["evidence_ref"].strip():
        raise ValueError("require observation log reference")
    require_values(result["timing"], COUNTERS)
    if any(v <= 0 for v in result["timing"].values()):
        raise ValueError("nonpositive resource measurement")
    check_metrics(result["metrics"], plan["quality_limits"])


def comparable(plan, results):
    validate_plan(plan)
    if not isinstance(results, list) or len(results) != len(plan["trials"]):
        raise ValueError("every planned trial must be completed; no cherry-picking")
    artifacts = set()
    references = set()
    for trial, result in zip(plan["trials"], results):
        validate_run(plan, trial, result)
        if result["artifact_id"] in artifacts or result["evidence_ref"] in references:
            raise ValueError("duplicate independent-output or log reference")
        artifacts.add(result["artifact_id"])
        references.add(result["evidence_ref"])
    for k, (atol, rtol) in plan["tolerances"].items():
        values = [r["metrics"][k] for r in results]
        if max(values) - min(values) > atol + rtol * max(map(abs, values)):
            raise ValueError(f"numerical repeatability failed: {k}")


def compare(plan, results):
    comparable(plan, results)
    groups = {c: [r["timing"] for r in results if r["cores"] == c] for c in CORES}
    summary = [{
        "cores": c, "repeats": len(g),
        "median_wall_s": median(t["wall_s"] for t in g),
        "range_wall_s": [min(t["wall_s"] for t in g), max(t["wall_s"] for t in g)],
        "median_cpu_tree_s": median(t["cpu_tree_s"] for t in g),
        "max_peak_tree_working_set_mib": max(t["peak_tree_working_set_mib"] for t in g),
        "max_mass_error_rel": max(r["metrics"]["mass_error_rel"] for r in results if r["cores"] == c),
        "max_energy_error_rel": max(r["metrics"]["energy_error_rel"] for r in results if r["cores"] == c),
        "min_mesh_quality": min(r["metrics"]["mesh_quality_min"] for r in results if r["cores"] == c),
    } for c,g in groups.items()]
    for s in summary:
        s["median_speedup_vs_6"] = summary[0]["median_wall_s"] / s["median_wall_s"]
    return {"plan_id": plan["plan_id"], "comparison": "reported-observations-pass-repeatability-gates",
            "independent_measurements_authenticated": False,
            "fastest_median_cores": min(summary, key=lambda s: s["median_wall_s"])["cores"], "groups": summary}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="command", required=True)
    a = subs.add_parser("plan", help="generate dry-run JSON to stdout")
    a.add_argument("manifest", type=Path)
    a.add_argument("--case", type=int, default=1, help="1-based row")
    a.add_argument("--host-profile", required=True, help="explicit fixed conditions, power and background resources")
    a.add_argument("--repeats", type=int, default=3)
    a.add_argument("--root")
    b = subs.add_parser("compare", help="compare completed observations offline")
    b.add_argument("plan", type=Path)
    b.add_argument("results", type=Path)
    args = p.parse_args(argv)
    if args.command == "plan":
        rows = w.load(args.manifest)
        if not isinstance(rows, list) or not 1 <= args.case <= len(rows):
            p.error("manifest must contain selected case")
        obj = actual_plan(rows[args.case-1], args.host_profile, args.repeats, args.root)
    else:
        obj = compare(w.load(args.plan), w.load(args.results))
    print(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
