#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""从已求解的三维翼型柱散热器模型提取论文表格数据。"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "generated_pillar_heat_sink" / "results"
MODEL_PATHS = {
    "baseline": ROOT
    / "generated_pillar_heat_sink"
    / "baseline"
    / "baseline_airfoil_pillar_heat_sink_20260527_160453.mph",
    "optimal": ROOT
    / "generated_pillar_heat_sink"
    / "optimal"
    / "optimal_airfoil_pillar_heat_sink_20260527_160958.mph",
    "optimal_2d": ROOT
    / "generated_pillar_heat_sink"
    / "optimal_2d"
    / "optimal_2d_airfoil_pillar_heat_sink.mph",
}


@dataclass(frozen=True)
class CaseResult:
    case: str
    model_path: str
    t_chip_avg_k: float
    t_chip_max_k: float
    t_chip_min_k: float
    t_out_avg_k: float
    p_in_avg_pa: float
    p_out_avg_pa: float
    delta_p_pa: float
    r_th_k_per_w: float
    delta_t_out_k: float
    r_th_ratio: float | None = None
    delta_p_ratio: float | None = None
    eta_3d: float | None = None
    nu_3d: float | None = None
    f_3d: float | None = None
    nu_ratio: float | None = None
    f_ratio: float | None = None
    eta_nu_f_3d: float | None = None


def first_scalar(value: Any) -> float:
    """COMSOL 返回值经常是多层 Java 数组，这里统一取第一个标量。"""
    while hasattr(value, "__len__") and not isinstance(value, (str, bytes)):
        try:
            length = len(value)
        except TypeError:
            break
        if length == 0:
            raise ValueError("COMSOL 返回空结果")
        value = value[0]
    return float(value)


def safe_evaluate(model: Any, expression: str, default: float) -> float:
    try:
        return first_scalar(model.evaluate(expression))
    except Exception as exc:
        if not globals().get("_LEGACY_REPLAY", False):
            raise ValueError(f"Missing model quantity {expression}; no implicit fallback") from exc
        return default


def equivalent_nu_f(model: Any, heat_power: float, t_chip_avg: float, t_in: float, delta_p: float) -> tuple[float, float]:
    """基于三维芯片热阻和通道压降定义等效 Nu/f，便于与二维指标叙述保持一致。"""
    l_channel = safe_evaluate(model, "L_channel", 0.07)
    w_channel = safe_evaluate(model, "W_channel", 0.03)
    h_channel = safe_evaluate(model, "H_channel", 0.015)
    l_chip = safe_evaluate(model, "L_chip", 0.015)
    w_chip = safe_evaluate(model, "W_chip", l_chip)
    u0 = safe_evaluate(model, "U0", 0.05)
    rho_air = 1.2
    k_air = 0.026
    hydraulic_diameter = 2.0 * w_channel * h_channel / max(w_channel + h_channel, 1e-12)
    chip_area = max(l_chip * w_chip, 1e-12)
    h_eq = heat_power / max(chip_area * (t_chip_avg - t_in), 1e-12)
    nu_3d = h_eq * hydraulic_diameter / k_air
    f_3d = delta_p * hydraulic_diameter / max(0.5 * rho_air * u0**2 * l_channel, 1e-12)
    return nu_3d, f_3d


class Evaluator:
    def __init__(self, java_model: Any) -> None:
        self.result = java_model.result()
        self.index = 0

    def evaluate(self, feature_type: str, selection: str, expression: str) -> float:
        self.index += 1
        tag = f"pp{self.index}"
        numerical = self.result.numerical().create(tag, feature_type)
        numerical.selection().named(selection)
        numerical.set("expr", expression)
        try:
            return first_scalar(numerical.computeResult())
        finally:
            try:
                self.result.numerical().remove(tag)
            except Exception:
                pass


def evaluate_case(client: Any, case: str, model_path: Path) -> CaseResult:
    if not model_path.exists():
        raise FileNotFoundError(model_path)

    model = client.load(str(model_path.resolve()))
    java = model.java
    evaluator = Evaluator(java)
    t_in = first_scalar(model.evaluate("T_in"))
    heat_power = first_scalar(model.evaluate("P0"))

    t_chip_avg = evaluator.evaluate("AvVolume", "sel_chip", "T")
    t_chip_max = evaluator.evaluate("MaxVolume", "sel_chip", "T")
    t_chip_min = evaluator.evaluate("MinVolume", "sel_chip", "T")
    t_out_avg = evaluator.evaluate("AvSurface", "sel_outlet", "T")
    p_in_avg = evaluator.evaluate("AvSurface", "sel_inlet", "p")
    p_out_avg = evaluator.evaluate("AvSurface", "sel_outlet", "p")

    delta_p = abs(p_in_avg - p_out_avg)
    nu_3d, f_3d = equivalent_nu_f(model, heat_power, t_chip_avg, t_in, delta_p)
    return CaseResult(
        case=case,
        model_path=str(model_path.resolve()),
        t_chip_avg_k=t_chip_avg,
        t_chip_max_k=t_chip_max,
        t_chip_min_k=t_chip_min,
        t_out_avg_k=t_out_avg,
        p_in_avg_pa=p_in_avg,
        p_out_avg_pa=p_out_avg,
        delta_p_pa=delta_p,
        r_th_k_per_w=(t_chip_avg - t_in) / heat_power,
        delta_t_out_k=t_out_avg - t_in,
        nu_3d=nu_3d,
        f_3d=f_3d,
    )


def add_ratios(results: list[CaseResult]) -> list[CaseResult]:
    baseline = next(item for item in results if item.case == "baseline")
    updated: list[CaseResult] = []
    for item in results:
        r_th_ratio = item.r_th_k_per_w / baseline.r_th_k_per_w
        delta_p_ratio = item.delta_p_pa / baseline.delta_p_pa
        eta = (baseline.r_th_k_per_w / item.r_th_k_per_w) / (delta_p_ratio ** (1.0 / 3.0))
        nu_ratio = item.nu_3d / baseline.nu_3d
        f_ratio = item.f_3d / baseline.f_3d
        eta_nu_f_3d = nu_ratio / (f_ratio ** (1.0 / 3.0))
        updated.append(
            CaseResult(
                **{
                    **item.__dict__,
                    "r_th_ratio": r_th_ratio,
                    "delta_p_ratio": delta_p_ratio,
                    "eta_3d": eta,
                    "nu_ratio": nu_ratio,
                    "f_ratio": f_ratio,
                    "eta_nu_f_3d": eta_nu_f_3d,
                }
            )
        )
    return updated


def write_outputs(results: list[CaseResult]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = [item.__dict__ for item in results]
    (OUT_DIR / "pillar_heat_sink_summary.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    with (OUT_DIR / "pillar_heat_sink_summary.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    lines = [
        "| 结构 | 芯片平均温度/K | 压降/Pa | 等效热阻/(K/W) | Nu3D | f3D | Nu/Nu0 | f/f0 | η3D(Nu/f) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    names = {"baseline": "基准结构", "optimal": "保守交错结构", "optimal_2d": "二维最优三维化结构"}
    for item in results:
        lines.append(
            "| {name} | {tavg:.3f} | {dp:.6f} | {rth:.3f} | {nu:.3f} | {ff:.6f} | {nur:.3f} | {fr:.3f} | {eta:.3f} |".format(
                name=names.get(item.case, item.case),
                tavg=item.t_chip_avg_k,
                dp=item.delta_p_pa,
                rth=item.r_th_k_per_w,
                nu=item.nu_3d,
                ff=item.f_3d,
                nur=item.nu_ratio,
                fr=item.f_ratio,
                eta=item.eta_nu_f_3d,
            )
        )
    (OUT_DIR / "pillar_heat_sink_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    import mph

    client = mph.start()
    try:
        results = [evaluate_case(client, case, path) for case, path in MODEL_PATHS.items()]
        results = add_ratios(results)
        write_outputs(results)
        print(f"[INFO] 已输出: {OUT_DIR}")
    finally:
        try:
            client.disconnect()
        except Exception:
            pass


if __name__ == "__main__":
    import sys
    if "--legacy-replay" not in sys.argv:
        raise SystemExit("Archive-only definitions. Use 28_batch_postprocess_metrics.py "
                         "for current hybrid-hotspot results; --legacy-replay explicitly "
                         "opts in to historical assumptions and report paths.")
    _LEGACY_REPLAY = True
    sys.argv.remove("--legacy-replay")
    main()
