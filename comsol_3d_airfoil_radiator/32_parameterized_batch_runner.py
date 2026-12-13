#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""双模式参数化运行器。

validation 模式只引用现有 baseline/optimized 结果；custom 模式使用独立配置
生成新模型，默认不覆盖正式验证目录。--solve 才会调用 COMSOL Batch。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
OUT_ROOT = ROOT / "generated_hybrid_hotspot_air_heat_sink"
BASE_CONFIG = OUT_ROOT / "hybrid_hotspot_config.json"
BUILDER = ROOT / "26_分区热点空气散热器建模.py"
COMSOL_BATCH = Path(os.environ.get("COMSOL_BATCH") or r"D:\COMSOL63\Multiphysics\bin\win64\comsolbatch.exe").expanduser().resolve()
DEFAULT_PARAMS = {
    "Ta": 0.0, "Twa": 0.6, "Tb": 0.15, "Ts": 1.5,
    "Tt": 0.960919, "Tad": 1.0, "theta": -2.224429,
}


def validate(params: dict, rows: int, columns: int, scale: float) -> None:
    required = set(DEFAULT_PARAMS)
    missing = required - set(params)
    if missing:
        raise ValueError(f"缺少翼型参数: {sorted(missing)}")
    if rows < 1 or columns < 1:
        raise ValueError("阵列行列数必须为正整数")
    if scale <= 0:
        raise ValueError("缩放因子必须大于 0")
    array_length = ((columns - 1) * (1 + params["Ts"]) * 0.0012 + params["Tad"] * 0.0012 + 0.0012) * scale
    fin_height = 0.008 * scale
    if array_length > 0.0025:
        raise ValueError(f"翼型阵列长度 {array_length:.6g} m 超出中心热点区 0.0025 m")
    if fin_height > 0.0007:
        raise ValueError(f"翼型高度 {fin_height:.6g} m 超出中心区域可用高度 0.0007 m")


def make_config(args: argparse.Namespace) -> Path:
    params = {name: float(getattr(args, name)) for name in DEFAULT_PARAMS}
    validate(params, args.rows, args.columns, args.scale)
    config = json.loads(BASE_CONFIG.read_text(encoding="utf-8"))
    config["custom_params"] = {
        **params,
        "_array_rows": args.rows,
        "_array_columns": args.columns,
        "_scale_factor": args.scale,
    }
    config["physics"] = {
        "inlet_temperature_K": args.inlet_temperature,
        "inlet_velocity_m_per_s": args.inlet_velocity,
        "chip_power_W": args.power,
    }
    config["custom_request"] = {
        "params": params,
        "rows": args.rows,
        "columns": args.columns,
        "scale_factor": args.scale,
    }
    case_dir = OUT_ROOT / "custom_cases" / args.name
    case_dir.mkdir(parents=True, exist_ok=True)
    path = case_dir / "custom_config.json"
    path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def build_case(config_path: Path, name: str, grid: str, solve: bool) -> Path:
    env = os.environ.copy()
    env["HYBRID_CONFIG_PATH"] = str(config_path)
    command = [sys.executable, str(BUILDER), "--full-physics", "--case", "custom", "--grid-level", grid, "--cleared-step"]
    subprocess.run(command, cwd=ROOT.parent, env=env, check=True)
    source = OUT_ROOT / "custom" / f"custom_{grid}_air_physics.mph"
    target_dir = OUT_ROOT / "custom_cases" / name
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{name}_{grid}_air_physics.mph"
    shutil.copy2(source, target)
    if solve:
        if not COMSOL_BATCH.exists():
            raise FileNotFoundError(f"找不到 COMSOL Batch: {COMSOL_BATCH}")
        result = target_dir / f"{name}_{grid}_batch_result.mph"
        log = target_dir / f"{name}_{grid}_batch.log"
        subprocess.run([
            str(COMSOL_BATCH), "-inputfile", str(target), "-outputfile", str(result),
            "-study", "std1", "-batchlog", str(log), "-error", "on",
        ], check=True)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description="空气冷却散热器验证/参数化双模式运行器")
    parser.add_argument("--mode", choices=("validation", "custom"), required=True)
    parser.add_argument("--name", default="custom_case")
    parser.add_argument("--grids", nargs="+", choices=("coarse", "medium", "fine"), default=["medium"])
    parser.add_argument("--solve", action="store_true", help="生成模型后调用 COMSOL Batch 求解")
    parser.add_argument("--dry-run", action="store_true", help="只生成并校验参数配置，不启动 COMSOL")
    for name, default in DEFAULT_PARAMS.items():
        parser.add_argument(f"--{name}", type=float, default=default)
    parser.add_argument("--rows", type=int, default=3)
    parser.add_argument("--columns", type=int, default=8)
    parser.add_argument("--scale", type=float, default=0.07)
    parser.add_argument("--inlet-temperature", type=float, default=293.15)
    parser.add_argument("--inlet-velocity", type=float, default=0.05)
    parser.add_argument("--power", type=float, default=1.0)
    args = parser.parse_args()

    if args.mode == "validation":
        report = OUT_ROOT / "reports" / "three_d_validation_report_2026-09-23.md"
        print(json.dumps({"mode": "validation", "cases": 6, "report": str(report)}, ensure_ascii=False, indent=2))
        return

    config = make_config(args)
    if args.dry_run:
        print(json.dumps({"mode": "custom", "config": str(config), "solved": False}, ensure_ascii=False, indent=2))
        return
    models = [str(build_case(config, args.name, grid, args.solve)) for grid in args.grids]
    print(json.dumps({"mode": "custom", "config": str(config), "models": models, "solved": args.solve}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
