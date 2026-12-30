"""按冻结清单执行九点预测检查；逐点保存，失败时停止并保留现场。"""

import json
from pathlib import Path
import time

from case_solver import CaseSolver

HERE = Path(__file__).resolve().parent


def main():
    frozen = json.loads((HERE / "frozen_predictions.json").read_text(encoding="utf-8"))
    folder = HERE / "validation"
    folder.mkdir(exist_ok=True)
    solver = CaseSolver((frozen["nu0"], frozen["f0"]))
    print(f"COMSOL服务及模板加载耗时 {solver.startup_seconds:.3f}s", flush=True)
    try:
        for row in frozen["rows"]:
            path = folder / f"point_{row['point_id']:02d}.json"
            if path.exists():
                raise RuntimeError("已有检查点结果，禁止未说明的重复求解")
            print(f"开始独立检查点 {row['point_id']}/9", flush=True)
            values = solver.solve(row["params"])
            values["prediction"] = row["prediction"]
            values["point_id"] = row["point_id"]
            for name, prediction_key in (("Nu_label", "Nu_pred"), ("f_label", "f_pred"), ("score_label", "eta_pred")):
                values[name + "_relative_error"] = abs(row["prediction"][prediction_key] - values[name]) / abs(values[name])
            values["finished_unix"] = time.time()
            path.write_text(json.dumps(values, ensure_ascii=False, indent=2), encoding="utf-8")
            if row["point_id"] == 5:
                solver.save(folder / "center_case.mph")
            print(json.dumps({k: values[k] for k in ("point_id", "Nu_label", "f_label", "score_label", "wall_seconds", "in_T", "in_speed")}), flush=True)
    finally:
        solver.close()


if __name__ == "__main__":
    main()
