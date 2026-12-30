"""Unified research entrypoints; list/plan by default, explicit new-output execution only."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from airfoil_cfd.paths import project_root

MASK = "七参数_几何掩码代理优化"
FIELD = "七参数_MLP_CNN流场重建"
CORRECTED = "outputs/论文证据链_20261208/七参数重算"
STEPS = {
    "sample": ("01 结构设计与采样", f"{MASK}/01_七参数LHS采样.py", ("--output",), (), ("--num-samples", "--seed", "--output")),
    "cfd2d": ("02 二维求解", "workflows/project.py cases2d", (), (), ()),
    "dataset-corrected": ("03 固定功率修正数据汇总（专用入口）", f"{CORRECTED}/assemble_corrected_dataset.py", (), (), ()),
    "dataset": ("03 历史 Nu/f 训练数据构建", f"{FIELD}/01_构建流场数据集.py", ("--output",), ("--labels", "--field-dir"), ("--labels", "--field-dir", "--output", "--limit", "--field-names", "--case-output-dir")),
    "train": ("04 条件 U-Net 场重建训练", f"{FIELD}/08_UNet高精度流场重建训练.py", ("--output-dir",), ("--dataset", "--field-dir"), ("--dataset", "--field-dir", "--output-dir", "--epochs", "--batch-size", "--lr", "--alpha", "--beta", "--gamma", "--grad-weight", "--field-weights", "--seed", "--limit")),
    "optimize": ("05 固定功率 Conditional U-Net 标量代理 DE", f"{CORRECTED}/optimize_corrected_surrogate.py", ("--output-dir",), ("--model-dir",), ("--model-dir", "--output-dir", "--population", "--generations", "--seed")),
    "optimize-legacy": ("05 历史 ParamToFieldNet DE", f"{FIELD}/03_DE优化eta.py", ("--output-dir",), ("--model-dir",), ("--model-dir", "--output-dir", "--pop-size", "--generations", "--seed")),
    "prepare": ("06 历史 Nu/f 候选复算输入（非固定功率修正版）", f"{FIELD}/04_准备CFD复算输入.py", ("--output-dir", "--validation-dir"), ("--best",), ("--best", "--output-dir", "--validation-dir")),
    "verify2d": ("07 固定功率候选独立复算（专用入口）", f"{CORRECTED}/verify_corrected_candidate.py", (), (), ()),
    "verify2d-2027": ("07 COMSOL 2027 工况复算计划", "workflows/project.py cases2d", (), (), ()),
    "cfd3d": ("08 三维验证", "workflows/project.py cases3d", (), (), ()),
    "paper": ("09 论文图表与证据检查", "tools/check_core_artifacts.py", (), (), ()),
}


def _options(arguments, allowed):
    """Require exact long options; reject aliases and duplicates."""
    result = {}
    i = 0
    while i < len(arguments):
        flag, sep, val = arguments[i].partition("=")
        if flag not in allowed or flag in result:
            raise ValueError(f"未知或重复选项: {flag}")
        if not sep:
            i += 1
            if i == len(arguments) or arguments[i].startswith("--"):
                raise ValueError(f"未设置参数: {flag}")
            val = arguments[i]
        if not val:
            raise ValueError(f"未设置参数: {flag}")
        result[flag] = val
        i += 1
    return result


def _path(root, value):
    p = Path(value)
    return (p if p.is_absolute() else root / p).resolve()


def prepare(root, step, arguments=(), execute=False):
    root = Path(root).resolve()
    title, script, outputs, inputs, allowed = STEPS[step]
    target = script.split(" ", 1)[0]
    exists = (root / target).is_file()
    if execute and not exists:
        raise ValueError(f"入口不存在: {target}；先核对路径或恢复已登记的本地研究文件")
    command = [sys.executable, "-B", *script.split(" ")]
    row = {"step": step, "title": title, "entry": script, "cwd": str(root),
           "mode": "plan", "entry_status": "present" if exists else "missing", "solver_started": False, "requires": list(inputs),
           "output_options": list(outputs), "command": command + list(arguments),
           "note": "仅为入口与计划。不要直接执行未填输出的示例命令；模型、数据与参数须匹配，旧结果不得覆盖"}
    if not execute:
        return row
    if not outputs:
        raise ValueError("此步骤使用现有专用入口（见计划命令），不在此自动启动。")
    values = _options(arguments, allowed)
    for key in (*inputs, *outputs):
        if key not in values:
            raise ValueError(f"明确指定 {key}，不使用旧实验默认路径")
    for key in inputs:
        if not _path(root, values[key]).exists():
            raise ValueError(f"输入不存在: {key}")
    runs = (root / "experiments/runs").resolve()
    if not runs.is_relative_to(root):
        raise ValueError("实验目录不可指向工程之外")
    for key in (*outputs, "--case-output-dir"):
        if key not in values:
            continue
        dest = _path(root, values[key])
        if dest == runs or not dest.is_relative_to(runs) or dest.exists():
            raise ValueError(f"{key} 必须为 experiments/runs 中尚不存在的新输出路径")
        rel = dest.relative_to(runs)
        if len(rel.parts) < 2 or not (runs / rel.parts[0] / "metadata.json").is_file():
            raise ValueError("先通过 experiment-new 建立实验目录")
        if key == "--output" and step == "dataset" and dest.suffix.lower() != ".npz":
            raise ValueError("训练数据输出必须为 .npz")
        if key == "--output" and step == "sample" and dest.suffix.lower() != ".csv":
            raise ValueError("采样输出必须为 .csv")
        values[key] = str(dest)
    if step == "dataset" and (Path(values["--output"]).parent / "dataset_summary.json").exists():
        raise ValueError("当前数据输出目录已有 dataset_summary.json，请另设新目录")
    selected = [Path(values[k]) for k in (*outputs, "--case-output-dir") if k in values]
    if len(selected) != len(set(selected)):
        raise ValueError("输出路径不得相同")
    for key in inputs:
        values[key] = str(_path(root, values[key]))
    row["command"] = command + [part for key, value in values.items() for part in (key, value)]
    row["mode"] = "execute"
    return row


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("step", choices=("list", *STEPS))
    ap.add_argument("--execute", action="store_true",
                    help="仅采样、数据、训练、优化、复算输入，在新建实验目录明确输出时执行；默认只读")
    raw = list(sys.argv[1:] if argv is None else argv)
    if "--" in raw:
        idx = raw.index("--")
        flags, native = raw[:idx], raw[idx + 1:]
    else:
        flags, native = raw, []
    ns = ap.parse_args(flags)
    root = project_root()
    try:
        if ns.step == "list":
            if ns.execute or native:
                ap.error("list 仅显示步骤")
            print(json.dumps([prepare(root, k) for k in STEPS], ensure_ascii=False, indent=2))
            return 0
        row = prepare(root, ns.step, native, ns.execute)
    except (ValueError, OSError) as exc:
        ap.error(str(exc))
    print(json.dumps(row, ensure_ascii=False, indent=2), flush=True)
    if ns.execute:
        return subprocess.run(row["command"], cwd=root).returncode
    return 0

