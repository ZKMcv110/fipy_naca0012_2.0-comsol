"""将七参数代理候选送回COMSOL，以固定单位深度功率独立复算。"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
WORK = HERE.parent
REPROCESSOR = HERE / "regenerate_seven_parameter_samples.py"
BASELINE = WORK / "代表性二维复算_第二次" / "baseline_corrected_fixed_power.json"
PARAM_NAMES = ("Ta", "Twa", "Tb", "Ts", "Tt", "Tad", "theta")
sys.path.insert(0, str(PROJECT / "七参数_几何掩码代理优化"))
from common import PARAM_RANGES  # noqa: E402


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_reprocessor():
    sys.path.insert(0, str(PROJECT / "七参数_MLP_CNN流场重建" / "experiments" / "chapter2_feasibility_20261207"))
    import importlib.util

    spec = importlib.util.spec_from_file_location("fixed_power_reprocessor", REPROCESSOR)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载固定功率复算程序：{REPROCESSOR}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_inputs(candidate_path: Path, baseline_path: Path):
    candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    params = candidate["best_params"]
    if set(params) != set(PARAM_NAMES):
        raise ValueError("候选必须恰好包含七个设计参数")
    if not np.isfinite([params[name] for name in PARAM_NAMES]).all():
        raise ValueError("候选参数包含非有限值")
    for name in PARAM_NAMES:
        low, high = PARAM_RANGES[name]
        if not low <= float(params[name]) <= high:
            raise ValueError(f"候选参数{name}={params[name]}超出约束[{low}, {high}]")
    nu0 = float(baseline["Nu_chord_inlet_reference"])
    cp0 = float(baseline["pressure_coefficient"])
    target_power = float(baseline["heat_per_depth_W_per_m"])
    if min(nu0, cp0, target_power) <= 0:
        raise ValueError("基准参考量或固定热输入必须为正")
    return candidate, {name: float(params[name]) for name in PARAM_NAMES}, (nu0, cp0), target_power


def compare_prediction(candidate, corrected, references):
    nu0, cp0 = references
    predicted = candidate["prediction"]
    nu_cfd = float(corrected["Nu_chord_inlet_reference"])
    cp_cfd = float(corrected["pressure_coefficient"])
    eta_cfd = (nu_cfd / nu0) / ((cp_cfd / cp0) ** (1.0 / 3.0))
    return {
        "Nu_in_CFD": nu_cfd,
        "Cp_CFD": cp_cfd,
        "eta_Cp_CFD": eta_cfd,
        "Nu_in_relative_error": abs(float(predicted["Nu_in_pred"]) - nu_cfd) / abs(nu_cfd),
        "Cp_relative_error": abs(float(predicted["Cp_pred"]) - cp_cfd) / abs(cp_cfd),
        "eta_Cp_relative_error": abs(float(predicted["eta_Cp_pred"]) - eta_cfd) / abs(eta_cfd),
    }


def run(candidate_path: Path, output: Path, baseline_path: Path):
    candidate, params, references, target_power = read_inputs(candidate_path, baseline_path)
    reprocessor = load_reprocessor()
    output.mkdir(parents=True, exist_ok=False)
    case_id = 900001
    row = {"case_id": case_id, "params": params,
           "old_labels": {"Nu": "", "f": "", "delta_p": "", "delta_T": "", "Q_total": ""}}
    started = time.perf_counter()
    solver = reprocessor.CaseSolver(references)
    manifest = {"status": "running", "case_id": case_id,
                "candidate_json": str(candidate_path.resolve()),
                "candidate_sha256": sha256(candidate_path),
                "target_power_W_per_m": target_power,
                "comsol_startup_seconds": solver.startup_seconds}
    (output / "verification_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        reprocessor.process_case(solver, row, output, target_power)
        solver.save(output / "candidate_verified.mph")
        result = json.loads((output / f"case_{case_id}.json").read_text(encoding="utf-8"))
        comparison = compare_prediction(candidate, result["corrected"], references)
        manifest.update(status="complete", parameters=params, comparison=comparison,
                        elapsed_seconds=time.perf_counter() - started,
                        model_path=str((output / "candidate_verified.mph").resolve()))
    except Exception as error:
        manifest.update(status="failed", error=repr(error), elapsed_seconds=time.perf_counter() - started)
        raise
    finally:
        solver.close()
        (output / "verification_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="独立COMSOL复算修正代理DE候选")
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.candidate, args.output, args.baseline)


if __name__ == "__main__":
    main()
