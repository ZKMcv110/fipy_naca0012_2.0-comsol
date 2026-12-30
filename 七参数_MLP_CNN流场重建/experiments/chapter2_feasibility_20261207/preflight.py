"""冻结九个独立检查点、模型和数据来源，并在新增CFD结果之前完成预测。"""

import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import sys
import time

import numpy as np
import torch

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
MODEL = PROJECT / "七参数_MLP_CNN流场重建/results/mlp_cnn_field_multiloss_e10"
DATA = PROJECT / "七参数_MLP_CNN流场重建/data/field_reconstruction_dataset_full.npz"


def import_predictor():
    path = PROJECT / "七参数_MLP_CNN流场重建/03_DE优化eta.py"
    spec = importlib.util.spec_from_file_location("frozen_de_predictor", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def unique_points(existing):
    primary = [(s, t) for s in (0.5, 1.0, 1.5) for t in (0.5, 0.85, 1.2)]
    reserve = iter((s, t) for s in (0.6, 0.9, 1.3) for t in (0.6, 0.8, 1.1))
    selected = []
    for s, t in primary:
        vec = np.asarray([0, 0.4, 0.12, s, t, 0, 0], dtype=np.float64)
        while np.any(np.all(np.isclose(existing, vec, rtol=0, atol=1e-6), axis=1)):
            s, t = next(reserve)
            vec[3:5] = s, t
        selected.append(vec)
    return selected


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    output = HERE / "frozen_predictions.json"
    if output.exists():
        raise RuntimeError("已有冻结记录，禁止根据CFD结果覆盖检查点或预测")
    torch.set_num_threads(1)
    predictor = import_predictor()
    model, stats = predictor.load_model(MODEL, torch.device("cpu"))
    with np.load(DATA) as data:
        existing = data["params"]
        points = unique_points(existing)
        case_ids = data["case_id"]
    rows = []
    for index, vec in enumerate(points, 1):
        started = time.perf_counter()
        pred = predictor.predict(model, stats, vec, torch.device("cpu"))
        rows.append({"point_id": index, "params": dict(zip(predictor.PARAM_COLS, vec.tolist())),
                     "prediction": pred, "prediction_seconds": time.perf_counter() - started,
                     "overlap_with_dataset": False})
    manifest = {"status": "predictions_frozen_before_new_case_results", "model_sha256": file_hash(MODEL / "best_model.pth"),
                "normalization_sha256": file_hash(MODEL / "normalization_stats.npz"),
                "dataset_sha256": file_hash(DATA), "dataset_cases": len(case_ids), "rows": rows,
                "created_unix": time.time(), "device": "cpu", "torch_threads": 1,
                "python": sys.version, "torch": torch.__version__, "platform": platform.platform(),
                "nu0": float(stats["nu0"]), "f0": float(stats["f0"]),
                "note": "未重新训练；全部数据集参数用于查重，覆盖训练、验证及测试集合。仅记录一次调用时间，不将其作为正式加速比。"}
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"independent_points": len(rows), "model_sha256": manifest["model_sha256"],
                      "predictions": [r["prediction"] for r in rows]}, ensure_ascii=True))


if __name__ == "__main__":
    main()
