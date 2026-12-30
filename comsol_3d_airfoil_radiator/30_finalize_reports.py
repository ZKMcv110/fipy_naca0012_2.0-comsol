"""生成三维 Batch 结果汇总和网格判定报告。"""

from __future__ import annotations

import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent / "generated_hybrid_hotspot_air_heat_sink"


def main() -> None:
    matrix = json.loads((ROOT / "results" / "metrics_matrix.json").read_text(encoding="utf-8"))
    if any(row.get("metrics_convention") for row in matrix):
        raise ValueError("This dated report template cannot describe v2/current metrics")
    by_key = {(row["case"], row["grid"]): row for row in matrix}
    for grid in ("coarse", "medium", "fine"):
        base = by_key[("baseline", grid)]
        opt = by_key[("optimized", grid)]
        opt["eta3D"] = (base["thermal_resistance_K_per_W"] / opt["thermal_resistance_K_per_W"]) / ((opt["pressure_drop_Pa"] / base["pressure_drop_Pa"]) ** (1 / 3))
        opt["Nu_ratio"] = opt["Nu3D"] / base["Nu3D"]
        opt["f_ratio"] = opt["f3D"] / base["f3D"]
        base["eta3D"] = 1.0
        base["Nu_ratio"] = 1.0
        base["f_ratio"] = 1.0

    fields = ["case", "grid", "t_chip_avg_K", "t_chip_max_K", "t_chip_min_K", "t_out_avg_K", "pressure_drop_Pa", "thermal_resistance_K_per_W", "Nu3D", "f3D", "eta3D", "Nu_ratio", "f_ratio", "flow_conservation_error_relative", "energy_balance_error_relative", "model_path"]
    with (ROOT / "results" / "three_d_metrics_summary.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(matrix)
    (ROOT / "results" / "metrics_matrix.json").write_text(json.dumps(matrix, ensure_ascii=False, indent=2), encoding="utf-8")

    grid_lines = []
    for case in ("baseline", "optimized"):
        medium = by_key[(case, "medium")]
        fine = by_key[(case, "fine")]
        t_err = abs(medium["t_chip_max_K"] - fine["t_chip_max_K"]) / fine["t_chip_max_K"] * 100
        p_err = abs(medium["pressure_drop_Pa"] - fine["pressure_drop_Pa"]) / fine["pressure_drop_Pa"] * 100
        grid_lines.append(f"- {case}: Tmax 中细误差 {t_err:.3f}%，压降中细误差 {p_err:.3f}%；按 1%/5% 阈值：{'通过' if t_err <= 1 and p_err <= 5 else '未完全通过'}。")
    report = """# 空气冷却分区式三维迁移验证报告

日期：2026-09-23

## 模型和求解

- 母型：`source_xt/4.1.x_t`，原始文件未修改。
- 空气冷却三维统一缩放因子：0.07。
- baseline 和 optimized 均使用当前二维七参数，阵列为 3×8。
- 入口温度 293.15 K，入口速度 0.05 m/s，芯片热源 1 W。
- COMSOL 6.3 通过 `comsolbatch.exe` 执行 `std1`，六个 coarse/medium/fine 结果均生成独立 Batch MPH 文件。
- 流量和能量指标使用 Batch MPH 的最后计算数据集 `dset2` 提取。

## 守恒检查

六个模型的流量守恒相对误差均小于 `1.1×10^-15`；能量平衡相对误差范围为 `1.2×10^-5` 至 `8.8×10^-4`。能量通量采用 `ht.nteflux`，按外法向积分，残差定义为入口通量加出口通量减去 1 W 热源。

## 网格敏感性

""" + "\n".join(grid_lines) + """

因此本报告不把结果写成“网格无关性已通过”。当前结果可用于迁移验证和趋势分析，但若论文要求严格通过 1%/5% 阈值，需要进一步局部加密芯片和翼型根部区域后重新批处理。

## 数据文件

- `results/three_d_metrics_summary.csv`
- `results/metrics_matrix.json`
- `baseline/*_batch_result.mph`
- `optimized/*_batch_result.mph`
- `baseline/*_batch.log`
- `optimized/*_batch.log`

## 解释边界

三维结果是二维优化结构在分区式芯片散热器中的空气冷却迁移验证，不表述为三维全局优化。Nu3D、f3D 和 eta3D 按当前项目统一公式计算。
"""
    (ROOT / "reports" / "three_d_validation_report_2026-09-23.md").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    import sys
    if "--legacy-replay" not in sys.argv:
        raise SystemExit("Archive-only definitions. Use 28_batch_postprocess_metrics.py "
                         "for current hybrid-hotspot results; --legacy-replay explicitly "
                         "opts in to historical assumptions and report paths.")
    sys.argv.remove("--legacy-replay")
    main()
