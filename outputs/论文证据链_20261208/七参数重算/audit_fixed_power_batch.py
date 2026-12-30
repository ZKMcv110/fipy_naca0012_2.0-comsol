"""审计固定单位深度总功率重算批次的样本完整性与守恒误差。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np


def audit_batch(input_dir: Path, expected_count: int) -> dict:
    checked = []
    unreadable = []
    for field_path in sorted(input_dir.glob("case_*_full.npz")):
        result_path = input_dir / f"{field_path.stem.removesuffix('_full')}.json"
        try:
            result = json.loads(result_path.read_text(encoding="utf-8"))
            corrected = result["corrected"]
            with np.load(field_path) as archive:
                fields = archive["fields"]
                domain = archive["domain"]
                x = archive["x"]
                y = archive["y"]
                shape_ok = fields.shape == (3, 96, 320)
                domain_ok = (
                    domain.shape == fields.shape[1:]
                    and np.isin(domain, (0, 1)).all()
                )
                coordinates_ok = (
                    x.shape == fields.shape[1:]
                    and y.shape == fields.shape[1:]
                    and np.isfinite(x).all()
                    and np.isfinite(y).all()
                )
                finite_ok = np.isfinite(fields).all()
                solid_values_ok = domain_ok and np.all(fields[:2, domain == 1] == 0.0)
            row = {
                "case_id": result["case_id"],
                "field_shape_ok": bool(shape_ok),
                "domain_mask_ok": bool(domain_ok),
                "coordinates_ok": bool(coordinates_ok),
                "field_finite_ok": bool(finite_ok),
                "solid_pressure_speed_zero": bool(solid_values_ok),
                "power_error": float(corrected["power_error_relative"]),
                "flow_error": float(corrected["flow_balance_relative"]),
                "energy_error": float(corrected["energy_error_relative"]),
            }
            row["passed"] = (
                row["field_shape_ok"]
                and row["domain_mask_ok"]
                and row["coordinates_ok"]
                and row["field_finite_ok"]
                and row["solid_pressure_speed_zero"]
                and row["power_error"] <= 1e-6
                and row["flow_error"] <= 1e-6
                and row["energy_error"] <= 1e-2
            )
            checked.append(row)
        except Exception as exc:  # 并发写入或单样本文件损坏时单独记录
            unreadable.append({"file": field_path.name, "error": repr(exc)})

    failures = [row for row in checked if not row["passed"]]
    errors = {
        key: max((row[key] for row in checked), default=None)
        for key in ("power_error", "flow_error", "energy_error")
    }
    return {
        "input_dir": str(input_dir.resolve()),
        "expected_count": expected_count,
        "checked_count": len(checked),
        "unreadable_count": len(unreadable),
        "failed_count": len(failures),
        "complete": len(checked) == expected_count and not unreadable,
        "passed": not failures,
        "max_relative_errors": errors,
        "failures": failures,
        "unreadable": unreadable,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="重算批次目录")
    parser.add_argument("--expected-count", type=int, default=980)
    parser.add_argument("--output", type=Path, help="可选的 JSON 审计报告路径")
    args = parser.parse_args()
    report = audit_batch(args.input, args.expected_count)
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 1 if report["failed_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
