"""汇总固定总功率七参数重算结果，生成修正后的训练数据集。"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
from pathlib import Path

import numpy as np


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
WORK = HERE.parent
DEFAULT_LABELS = PROJECT / "七参数_几何掩码代理优化" / "samples" / "labels_7param_1000.csv"
DEFAULT_FIELDS = [
    HERE / "固定功率20点_20261208",
    HERE / "固定功率剩余980点_20261208",
]
BASELINE_RESULT = WORK / "代表性二维复算_第二次" / "baseline_corrected_fixed_power.json"
PARAM_NAMES = ("Ta", "Twa", "Tb", "Ts", "Tt", "Tad", "theta")
FIELD_NAMES = ("p", "U", "T")
TARGET_NAMES = ("Nu_in", "Cp")
QUALITY_LIMITS = {
    "power_error_relative": 1e-6,
    "flow_balance_relative": 1e-6,
    "energy_error_relative": 1e-2,
}


def load_labels(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 1000:
        raise ValueError(f"预期1000个设计点，实际读取{len(rows)}个")
    ids = [int(row["case_id"]) for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("历史样本表包含重复case_id")
    return rows


def index_result_files(directories: list[Path]) -> dict[int, tuple[Path, Path]]:
    indexed = {}
    for directory in directories:
        for json_path in directory.glob("case_*.json"):
            case_id = int(json_path.stem.removeprefix("case_"))
            npz_path = directory / f"case_{case_id}_full.npz"
            if case_id in indexed:
                raise ValueError(f"case_id={case_id}在多个重算目录中重复")
            indexed[case_id] = (json_path, npz_path)
    return indexed


def link_field_file(source: Path, destination: Path) -> None:
    try:
        os.link(source, destination)
    except OSError:
        shutil.copy2(source, destination)


def load_case(case_id: int, row: dict, paths: tuple[Path, Path], field_dir: Path):
    json_path, npz_path = paths
    if not json_path.is_file() or not npz_path.is_file():
        raise FileNotFoundError(f"case_id={case_id}缺少JSON或PVT文件")
    result = json.loads(json_path.read_text(encoding="utf-8"))
    source_params = np.asarray([float(row[name]) for name in PARAM_NAMES], dtype=np.float64)
    recorded_params = np.asarray([result["params"][name] for name in PARAM_NAMES], dtype=np.float64)
    if not np.allclose(source_params, recorded_params, rtol=0, atol=1e-9):
        raise ValueError(f"case_id={case_id}参数与原始设计表不一致")
    params = source_params.astype(np.float32)
    corrected = result["corrected"]
    old = result["old_labels"]
    targets = np.asarray([
        corrected["Nu_chord_inlet_reference"],
        corrected["pressure_coefficient"],
    ], dtype=np.float32)
    with np.load(npz_path) as archive:
        fields = archive["fields"].astype(np.float32, copy=True)
        domain = archive["domain"].astype(np.uint8, copy=True)
    if fields.ndim != 3 or fields.shape[0] != 3 or domain.shape != fields.shape[1:]:
        raise ValueError(f"case_id={case_id}场或几何掩膜形状不正确")
    if not np.isfinite(fields).all() or not np.isfinite(targets).all():
        raise ValueError(f"case_id={case_id}包含非有限值")
    destination = field_dir / npz_path.name
    if not destination.exists():
        link_field_file(npz_path, destination)
    metrics = {
        "case_id": case_id,
        "Nu": float(targets[0]),
        "Cp": float(targets[1]),
        "physical_pressure_drop_Pa": float(corrected["physical_pressure_drop_Pa"]),
        "total_power_W_per_m": float(corrected["heat_per_depth_W_per_m"]),
        "power_error_relative": float(corrected["power_error_relative"]),
        "flow_balance_relative": float(corrected["flow_balance_relative"]),
        "energy_error_relative": float(corrected["energy_error_relative"]),
        "mesh_elements": int(corrected["mesh_elements"]),
        "solid_mean_temperature_K": float(corrected["solid_mean_temperature_K"]),
        "old_Nu_label": float(old["Nu"]),
        "old_f_label_as_recorded": float(old["f"]),
        "current_solver_f_label_as_computed": float(result["legacy_solver_values"]["f_label"]),
        "old_delta_p_label_Pa": float(old["delta_p"]),
        "old_delta_T_label_K": float(old["delta_T"]),
        "old_Q_total_label_W_per_m": float(old["Q_total"]),
    }
    return params, fields, domain, targets, metrics


def get_reference(path: Path) -> tuple[float, float]:
    result = json.loads(path.read_text(encoding="utf-8"))
    return (
        float(result["Nu_chord_inlet_reference"]),
        float(result["pressure_coefficient"]),
    )


def collect_cases(selected, indexed, field_dir):
    params_list, fields_list, domains_list, targets_list, metrics_list = [], [], [], [], []
    for row in selected:
        case_id = int(row["case_id"])
        if case_id not in indexed:
            raise FileNotFoundError(f"case_id={case_id}尚无固定总功率重算结果")
        params, fields, domain, targets, metrics = load_case(case_id, row, indexed[case_id], field_dir)
        params_list.append(params)
        fields_list.append(fields)
        domains_list.append(domain)
        targets_list.append(targets)
        metrics_list.append(metrics)
    return params_list, fields_list, domains_list, targets_list, metrics_list


def save_dataset_arrays(output, params, fields, domains, targets, metrics, nu0, cp0):
    fields = np.stack(fields)
    targets = np.stack(targets)
    eta = (targets[:, 0] / nu0) / np.power(targets[:, 1] / cp0, 1.0 / 3.0)
    np.savez_compressed(
        output / "field_reconstruction_dataset.npz",
        case_id=np.asarray([item["case_id"] for item in metrics], dtype=np.int64),
        params=np.stack(params),
        fields=fields,
        domain=np.stack(domains),
        targets=targets,
        eta=eta.astype(np.float32)[:, None],
        param_names=np.asarray(PARAM_NAMES),
        field_names=np.asarray(FIELD_NAMES),
        target_names=np.asarray(TARGET_NAMES),
        nu0=np.float32(nu0),
        f0=np.float32(cp0),
    )
    with (output / "corrected_metrics.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(metrics[0]))
        writer.writeheader()
        writer.writerows(metrics)


def summarize_quality(metrics):
    checks = {}
    for key, threshold in QUALITY_LIMITS.items():
        values = np.asarray([item[key] for item in metrics], dtype=np.float64)
        failed_ids = [
            int(item["case_id"]) for item in metrics if item[key] > threshold
        ]
        checks[key] = {
            "max": float(values.max()),
            "threshold": threshold,
            "failed_case_ids": failed_ids,
        }
    return checks


def summarize_historical_labels(metrics):
    comparisons = {
        "old_f_label_as_recorded_vs_Cp": (
            "old_f_label_as_recorded",
            "Cp",
            "旧f公式为压差系数形式，但代表性保存模型的旧边界选择与真实进出口不一致；差异不能解释为单纯指标变化",
        ),
        "old_delta_p_label_vs_physical_pressure_drop": (
            "old_delta_p_label_Pa",
            "physical_pressure_drop_Pa",
            "旧压差来自旧脚本命名选择；代表性模型核查显示其不等于真实进出口压差",
        ),
        "old_Q_total_label_vs_fixed_power": (
            "old_Q_total_label_W_per_m",
            "total_power_W_per_m",
            "旧数据使用固定体积生热率，结构面积变化会改变总热输入；新数据统一固定单位深度总功率",
        ),
    }
    summary = {}
    for name, (old_key, corrected_key, interpretation) in comparisons.items():
        relative_errors = [
            abs(item[old_key] - item[corrected_key]) / max(abs(item[corrected_key]), 1e-12)
            for item in metrics
        ]
        summary[name] = {
            "mean_absolute_relative_difference": float(np.mean(relative_errors)),
            "max_absolute_relative_difference": float(np.max(relative_errors)),
            "interpretation": interpretation,
        }
    summary["Nu_label_vs_Nu_in"] = {
        "status": "定义不同，不直接比较",
        "reason": "历史Nu标签与入口温度参考Nu_in采用的换热评价定义不同",
    }
    return summary


def write_manifest(output, args, field_shape, metrics, nu0, cp0):
    quality_checks = summarize_quality(metrics)
    conservation_passed = all(not item["failed_case_ids"] for item in quality_checks.values())
    manifest = {
        "sample_count": len(metrics),
        "case_ids": [item["case_id"] for item in metrics],
        "field_shape": [len(metrics), *field_shape],
        "field_names": FIELD_NAMES,
        "target_names": TARGET_NAMES,
        "objective": "(Nu_in/Nu_in0)/(Cp/Cp0)^(1/3)",
        "historical_labels": "retained in corrected_metrics.csv for audit; not used as model targets",
        "historical_f_definition_status": "1000组旧f均与旧result.json中的压差除以入口动压一致；代表性保存模型的旧选择集合与真实进出口不一致，故旧f不能作为有效全域压降系数或标准达西摩擦因子",
        "reference_case": str(args.baseline),
        "Nu0": nu0,
        "Cp0": cp0,
        "heat_input": "单位深度总功率固定",
        "mesh": "COMSOL自动网格档位4；二维网格敏感性未通过",
        "conservation_status": "pass" if conservation_passed else "review_required",
        "mesh_sensitivity_status": "not_passed",
        "quality_limits": QUALITY_LIMITS,
        "quality_checks": quality_checks,
        "historical_label_comparison": summarize_historical_labels(metrics),
        "source_dirs": [str(path) for path in args.field_dirs],
    }
    (output / "dataset_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def write_dataset(args) -> None:
    rows = load_labels(args.labels)
    if args.limit and not 1 <= args.limit <= len(rows):
        raise ValueError("--limit须在1至1000之间")
    selected = rows[:args.limit] if args.limit else rows
    indexed = index_result_files(args.field_dirs)
    nu0, cp0 = get_reference(args.baseline)
    args.output.mkdir(parents=True, exist_ok=False)
    field_dir = args.output / "field_data"
    field_dir.mkdir()
    params, fields, domains, targets, metrics = collect_cases(selected, indexed, field_dir)
    save_dataset_arrays(args.output, params, fields, domains, targets, metrics, nu0, cp0)
    write_manifest(args.output, args, fields[0].shape, metrics, nu0, cp0)


def parse_args():
    parser = argparse.ArgumentParser(description="汇总修正后的固定总功率七参数PVT样本")
    parser.add_argument("--labels", type=Path, default=DEFAULT_LABELS)
    parser.add_argument("--baseline", type=Path, default=BASELINE_RESULT)
    parser.add_argument("--field-dirs", type=Path, nargs="+", default=DEFAULT_FIELDS)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=0, help="仅取原始样本表前N组，供小批次检查")
    return parser.parse_args()


if __name__ == "__main__":
    write_dataset(parse_args())
