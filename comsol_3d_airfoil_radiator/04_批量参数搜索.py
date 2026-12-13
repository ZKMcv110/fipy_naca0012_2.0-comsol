#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""三维翼型柱散热器六参数采样、求解与结果汇总脚本。

默认只生成采样方案；加入 --solve 后才会调用 COMSOL 逐个建模求解。
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import subprocess
import sys
from dataclasses import asdict
from importlib import import_module
from datetime import datetime
from pathlib import Path

postprocess = import_module("05_结果后处理")
CaseResult = postprocess.CaseResult
add_ratios = postprocess.add_ratios
evaluate_case = postprocess.evaluate_case


ROOT = Path(__file__).resolve().parent
BUILD_SCRIPT = ROOT / "build_airfoil_pillar_heat_sink.py"
OUT_ROOT = ROOT / "generated_pillar_heat_sink" / "search_runs"
BASELINE_MODEL = (
    ROOT
    / "generated_pillar_heat_sink"
    / "baseline"
    / "baseline_airfoil_pillar_heat_sink_20260527_160453.mph"
)
PARAM_RANGES = {
    "Ta": (0.00, 0.05),
    "Twa": (0.20, 0.60),
    "Tb": (0.08, 0.15),
    "Ts": (0.50, 1.50),
    "Tt": (0.50, 1.20),
    "Tad": (0.00, 1.00),
}
PARAM_NAMES = tuple(PARAM_RANGES)


def case_name_for(index: int, case_prefix: str) -> str:
    """用搜索批次前缀生成全局唯一工况名，避免覆盖旧的 .mph 结果。"""
    safe_prefix = "".join(char if char.isalnum() or char in "_-" else "_" for char in case_prefix).strip("_")
    if not safe_prefix:
        raise ValueError("case_prefix 不能为空")
    return f"{safe_prefix}_{index:03d}"


def lhs_samples(count: int, seed: int) -> list[dict[str, float]]:
    """生成简化 LHS 样本，避免纯随机采样在小样本下聚集。"""
    rng = random.Random(seed)
    values_by_name: dict[str, list[float]] = {}
    for name, (lower, upper) in PARAM_RANGES.items():
        step = (upper - lower) / count
        values = [lower + (index + rng.random()) * step for index in range(count)]
        rng.shuffle(values)
        values_by_name[name] = values
    return [{name: values_by_name[name][index] for name in PARAM_NAMES} for index in range(count)]


def is_geometry_feasible(params: dict[str, float]) -> tuple[bool, str]:
    chord = 0.0012
    base_l = 0.022
    base_w = 0.018
    array_len = 7 * (1 + params["Ts"]) * chord + params["Tad"] * chord + chord
    row_pitch = params["Tt"] * 0.006
    half_span = row_pitch + params["Tb"] * chord
    if array_len > base_l * 0.98:
        return False, f"阵列长度 {array_len * 1000:.2f} mm 超过基座有效长度"
    if half_span > base_w / 2 * 0.96:
        return False, f"阵列宽度半跨 {half_span * 1000:.2f} mm 超过基座有效宽度"
    return True, "ok"


def feasible_samples(count: int, seed: int) -> list[dict[str, float]]:
    samples: list[dict[str, float]] = []
    attempt = 0
    while len(samples) < count and attempt < count * 30:
        for params in lhs_samples(count, seed + attempt):
            ok, note = is_geometry_feasible(params)
            if ok:
                samples.append(params)
            attempt += 1
            if len(samples) == count:
                break
    if len(samples) < count:
        raise RuntimeError("可行样本不足，请缩小参数范围或放宽几何约束")
    return samples[:count]


def write_rows(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def build_command(case_name: str, params: dict[str, float], mesh_hauto: int, solve: bool) -> list[str]:
    command = [
        sys.executable,
        str(BUILD_SCRIPT),
        "--case",
        "custom",
        "--case-name",
        case_name,
        "--mesh-hauto",
        str(mesh_hauto),
    ]
    for name in PARAM_NAMES:
        command.extend([f"--{name}", f"{params[name]:.10g}"])
    if solve:
        command.append("--solve")
    return command


def run_cases(samples: list[dict[str, float]], args: argparse.Namespace, case_prefix: str) -> list[dict[str, object]]:
    statuses: list[dict[str, object]] = []
    for index, params in enumerate(samples, start=1):
        case_name = case_name_for(index, case_prefix)
        command = build_command(case_name, params, args.mesh_hauto, args.solve)
        if not args.solve:
            statuses.append({"case": case_name, "status": "planned", "command": " ".join(command)})
            continue
        completed = subprocess.run(command, cwd=str(ROOT), text=True, capture_output=True)
        statuses.append(
            {
                "case": case_name,
                "status": "ok" if completed.returncode == 0 else "failed",
                "returncode": completed.returncode,
                "stdout_tail": completed.stdout[-1000:],
                "stderr_tail": completed.stderr[-1000:],
            }
        )
    return statuses


def solved_model_path(case_name: str) -> Path:
    return ROOT / "generated_pillar_heat_sink" / case_name / f"{case_name}_airfoil_pillar_heat_sink.mph"


def evaluate_solved_cases(samples: list[dict[str, float]], case_prefix: str) -> list[CaseResult]:
    import mph

    client = mph.start()
    try:
        results = [evaluate_case(client, "baseline", BASELINE_MODEL)]
        for index, _params in enumerate(samples, start=1):
            case_name = case_name_for(index, case_prefix)
            model_path = solved_model_path(case_name)
            if model_path.exists():
                results.append(evaluate_case(client, case_name, model_path))
        return add_ratios(results)
    finally:
        try:
            client.disconnect()
        except Exception:
            pass


def write_results(out_dir: Path, samples: list[dict[str, float]], results: list[CaseResult], case_prefix: str) -> None:
    by_case = {result.case: result for result in results}
    rows: list[dict[str, object]] = []
    for index, params in enumerate(samples, start=1):
        case_name = case_name_for(index, case_prefix)
        result = by_case.get(case_name)
        if result is not None:
            rows.append({"case": case_name, **params, **asdict(result)})
    if not rows:
        return
    write_rows(out_dir / "results.csv", rows)
    best = max(rows, key=lambda row: float(row["eta_3d"]))
    (out_dir / "best_result.json").write_text(json.dumps(best, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run 3D six-parameter search for airfoil-pillar heat sink.")
    parser.add_argument("--samples", type=int, default=20)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--mesh-hauto", type=int, default=4)
    parser.add_argument("--solve", action="store_true")
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--case-prefix", help="工况目录前缀；默认使用本次搜索输出目录名，避免覆盖旧结果。")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    out_dir = args.out_dir or OUT_ROOT / f"search_{datetime.now():%Y%m%d_%H%M%S}"
    case_prefix = args.case_prefix or out_dir.name
    samples = feasible_samples(args.samples, args.seed)
    sample_rows = [{"case": case_name_for(index, case_prefix), **params} for index, params in enumerate(samples, start=1)]
    write_rows(out_dir / "samples.csv", sample_rows)
    statuses = run_cases(samples, args, case_prefix)
    write_rows(out_dir / "run_status.csv", statuses)
    if args.solve:
        write_results(out_dir, samples, evaluate_solved_cases(samples, case_prefix), case_prefix)
    print(f"[INFO] 输出目录: {out_dir}")
    if not args.solve:
        print("[INFO] 当前为计划模式；加入 --solve 后开始逐个建模求解。")


if __name__ == "__main__":
    main()
