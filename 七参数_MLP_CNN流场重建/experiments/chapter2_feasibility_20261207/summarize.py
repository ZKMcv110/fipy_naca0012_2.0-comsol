"""汇总真实九点检查及配对搜索记录，生成CSV和可直接引用的图表。"""

import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from preflight import HERE

REPORTS = HERE / "reports"
REPORTS.mkdir(exist_ok=True)
plt.rcParams.update({"font.family": ["Times New Roman", "SimSun"], "font.size": 10,
                     "axes.unicode_minus": False, "savefig.bbox": "tight"})


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_csv(name, rows):
    if not rows:
        return
    with (REPORTS / name).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def validation_rows():
    rows = []
    for path in sorted((HERE / "validation").glob("point_*.json")):
        item = load(path)
        rows.append({"point_id": item["point_id"], "Ts": item["params"]["Ts"], "Tt": item["params"]["Tt"],
                     "Nu_cfd": item["Nu_label"], "Nu_pred": item["prediction"]["Nu_pred"],
                     "f_cfd": item["f_label"], "f_pred": item["prediction"]["f_pred"],
                     "J_cfd": item["score_label"], "J_pred": item["prediction"]["eta_pred"],
                     "Nu_error_percent": item["Nu_label_relative_error"] * 100,
                     "f_error_percent": item["f_label_relative_error"] * 100,
                     "J_error_percent": item["score_label_relative_error"] * 100,
                     "true_inlet_K": item["in_T"], "true_inlet_speed": item["in_speed"],
                     "true_pressure_drop_Pa": item["physical_pressure_drop_Pa"],
                     "solid_mean_K": item["solid_mean_temperature_K"],
                     "mass_error_relative": item["flow_balance_relative"],
                     "energy_error_relative": abs(item["outer_energy_flux_W_per_m"] - item["heat_per_depth_W_per_m"]) / item["heat_per_depth_W_per_m"],
                     "cfd_seconds": item["wall_seconds"]})
    return rows


def plot_validation(rows):
    figure, axes = plt.subplots(1, 3, figsize=(11.5, 3.5))
    for axis, key, title in zip(axes, ("Nu", "f", "J"), ("原有 Nu 标签", "原有 f 标签", "标签综合评分 J")):
        x = np.asarray([r[f"{key}_cfd"] for r in rows])
        y = np.asarray([r[f"{key}_pred"] for r in rows])
        limits = [min(x.min(), y.min()) * .94, max(x.max(), y.max()) * 1.06]
        axis.plot(limits, limits, "--", color="0.4", lw=1)
        axis.scatter(x, y, s=34, color="#255D86", edgecolor="white", linewidth=.5)
        for r, xx, yy in zip(rows, x, y):
            offsets = {4: (7, 10), 9: (-13, -10), 5: (5, -12)}
            axis.annotate(str(r["point_id"]), (xx, yy), xytext=offsets.get(r["point_id"], (4, 4)), textcoords="offset points", fontsize=8)
        axis.set(xlabel="独立 CFD 结果", ylabel="冻结代理预测", title=title, xlim=limits, ylim=limits)
        axis.grid(alpha=.18)
    figure.tight_layout()
    figure.savefig(REPORTS / "图2-8_九点独立预测检查.png", dpi=240)
    figure.savefig(REPORTS / "图2-8_九点独立预测检查.svg")
    plt.close(figure)


def direct_final_record(seed, params):
    path = HERE / "searches" / f"seed_{seed}" / "A_direct_cfd/evaluations.jsonl"
    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    matches = [e["value"] for e in entries if all(abs(e["params"][k] - params[k]) < 1e-9 for k in ("Ts", "Tt"))]
    return matches[-1]


def pair_rows(pairs):
    rows = []
    for pair in pairs:
        a, b = pair["A"], pair["B"]
        a_values = direct_final_record(pair["seed"], a["best_params"])
        b_values = b["verification"]["final_cfd"]
        b_online = b["search_wall_seconds"] + b["verification"]["final_check_seconds"]
        rows.append({"seed": pair["seed"], "A_Ts": a["best_params"]["Ts"], "A_Tt": a["best_params"]["Tt"],
                     "B_Ts": b["best_params"]["Ts"], "B_Tt": b["best_params"]["Tt"],
                     "A_J_cfd": a["best_score"], "B_J_pred": b["best_score"], "B_J_cfd": b_values["score_label"],
                     "B_minus_A_percent": (b_values["score_label"] / a["best_score"] - 1) * 100,
                     "A_search_seconds": a["search_wall_seconds"], "B_search_seconds": b["search_wall_seconds"],
                     "B_final_check_seconds": b["verification"]["final_check_seconds"],
                     "B_online_seconds": b_online, "online_speedup": a["search_wall_seconds"] / b_online,
                     "A_unique_cfd": a["unique_evaluations"], "B_online_cfd": 1,
                     "B_extra_curve_cfd": b["verification"]["unique_cfd_checks"] - 1,
                     "B_extra_curve_seconds": b["verification"]["other_curve_checks_seconds"],
                     "A_solid_mean_K": a_values["solid_mean_temperature_K"],
                     "B_solid_mean_K": b_values["solid_mean_temperature_K"],
                     "A_true_pressure_drop_Pa": a_values["physical_pressure_drop_Pa"],
                     "B_true_pressure_drop_Pa": b_values["physical_pressure_drop_Pa"]})
    return rows


def plot_searches(pairs, rows):
    figure, axes = plt.subplots(1, 2, figsize=(11, 3.8))
    colors = ["#255D86", "#A96522", "#467F57"]
    for pair, color in zip(pairs, colors):
        a = pair["A"]["history"]
        b = pair["B"]["verification"]["history"]
        axes[0].plot([r["generation"] for r in a], [r["best_score"] for r in a], "-o", ms=3, color=color, label=f"A，种子 {pair['seed']}")
        axes[0].plot([r["generation"] for r in b], [r["cfd"]["score_label"] for r in b], "--s", ms=3, color=color, label=f"B，种子 {pair['seed']}")
    axes[0].set(xlabel="迭代代数", ylabel="CFD 复核标签评分 J", title="(a) 各代候选结构的 CFD 复核")
    axes[0].legend(fontsize=8, ncol=2)
    indices = np.arange(len(rows))
    axes[1].bar(indices - .18, [r["A_search_seconds"] for r in rows], width=.36, color="#255D86", label="A：直接 CFD 搜索")
    axes[1].bar(indices + .18, [r["B_online_seconds"] for r in rows], width=.36, color="#A96522", label="B：代理搜索及最终复核")
    axes[1].set(xticks=indices, xticklabels=[str(r["seed"]) for r in rows], yscale="log",
                xlabel="随机种子", ylabel="在线时间 / s（对数刻度）", title="(b) 在线耗时（不含离线成本）")
    axes[1].legend(fontsize=8)
    axes[1].set_ylim(top=max(r["A_search_seconds"] for r in rows) * 2.5)
    for axis in axes:
        axis.grid(alpha=.15)
    figure.tight_layout()
    figure.savefig(REPORTS / "图2-9_两方案真实评分与在线耗时.png", dpi=240)
    figure.savefig(REPORTS / "图2-9_两方案真实评分与在线耗时.svg")
    plt.close(figure)


def main():
    rows = validation_rows()
    write_csv("九点独立预测检查.csv", rows)
    if rows:
        plot_validation(rows)
    pairs = [load(p) for p in sorted((HERE / "searches").glob("pair_*.json"))]
    comparisons = pair_rows(pairs)
    write_csv("三种子两方案对比.csv", comparisons)
    if comparisons:
        plot_searches(pairs, comparisons)
    summary = {"validation_cases": len(rows), "completed_pairs": len(pairs),
               "prediction_errors_percent": {k: {"mean": float(np.mean([r[k + "_error_percent"] for r in rows])),
                                                  "max": float(max(r[k + "_error_percent"] for r in rows))} for k in ("Nu", "f", "J")},
               "validation_mass_error_max": max(r["mass_error_relative"] for r in rows),
               "validation_energy_error_max": max(r["energy_error_relative"] for r in rows),
               "comparisons": comparisons}
    (REPORTS / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
