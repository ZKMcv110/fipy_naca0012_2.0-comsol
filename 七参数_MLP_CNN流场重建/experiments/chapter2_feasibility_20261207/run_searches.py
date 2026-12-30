"""执行三种子配对搜索，并在搜索结束后复核代理最优轨迹。"""

import hashlib
import json
import time

import numpy as np
import torch

from bench_core import CachedEvaluator, Recorder, run_de
from case_solver import CaseSolver
from preflight import HERE, MODEL, import_predictor


class FrozenPredictor:
    def __init__(self):
        started = time.perf_counter()
        self.module = import_predictor()
        self.model, self.stats = self.module.load_model(MODEL, torch.device("cpu"))
        self.startup_seconds = time.perf_counter() - started

    def __call__(self, params):
        vector = np.asarray([params[name] for name in self.module.PARAM_COLS])
        prediction = self.module.predict(self.model, self.stats, vector, torch.device("cpu"))
        if prediction["Nu_pred"] <= 0 or prediction["f_pred"] <= 0:
            raise ValueError("代理预测非正物理标签")
        return {"score_label": prediction["eta_pred"], **prediction}


def verify_history(result, solver, recorder):
    verified = {}
    rows = []
    for state in result["history"]:
        params = state["best_params"]
        key = tuple(round(params[name], 10) for name in ("Ts", "Tt"))
        if key not in verified:
            values = solver.solve(params)
            verified[key] = values
            recorder.event("verification_cases", values)
        rows.append({"generation": state["generation"], "prediction": state["best_score"],
                     "cfd": verified[key]})
    final = rows[-1]["cfd"]
    solver.save(recorder.folder / "final_candidate.mph")
    return {"history": rows, "unique_cfd_checks": len(verified), "final_cfd": final,
            "final_check_seconds": final["wall_seconds"],
            "other_curve_checks_seconds": sum(v["wall_seconds"] for v in verified.values()) - final["wall_seconds"]}


def run_pair(seed, solver, predictor):
    a_record = Recorder(HERE / "searches" / f"seed_{seed}" / "A_direct_cfd")
    b_record = Recorder(HERE / "searches" / f"seed_{seed}" / "B_proxy")
    if (a_record.folder / "evaluations.jsonl").exists():
        raise RuntimeError("搜索已有运行记录，禁止覆盖或不说明的重跑")
    print(f"开始种子{seed}：方案A直接CFD", flush=True)
    direct = run_de(CachedEvaluator(solver.solve, a_record), seed, a_record)
    a_record.document("result", direct)
    solver.save(a_record.folder / "last_evaluated_case.mph")
    print(f"开始种子{seed}：方案B冻结代理", flush=True)
    proxy = run_de(CachedEvaluator(predictor, b_record), seed, b_record)
    b_record.document("search_result", proxy)
    proxy["verification"] = verify_history(proxy, solver, b_record)
    b_record.document("result", proxy)
    return {"seed": seed, "A": direct, "B": proxy}


def main():
    torch.set_num_threads(1)
    frozen = json.loads((HERE / "frozen_predictions.json").read_text(encoding="utf-8"))
    digest = hashlib.sha256((MODEL / "best_model.pth").read_bytes()).hexdigest()
    assert digest == frozen["model_sha256"], "模型权重发生变化"
    predictor = FrozenPredictor()
    solver = CaseSolver((frozen["nu0"], frozen["f0"]))
    metadata = {"status": "running", "seeds": [42, 43, 44], "started_unix": time.time(),
                "solver_startup_seconds": solver.startup_seconds, "predictor_startup_seconds": predictor.startup_seconds,
                "timing_scope": "已启动服务后的几何重建、网格、冷求解及指标提取；公共启动成本单列；原始标签评分与正确外边界读数分别保存"}
    root_record = Recorder(HERE / "searches")
    root_record.document("manifest", metadata)
    try:
        for seed in metadata["seeds"]:
            pair = run_pair(seed, solver, predictor)
            root_record.document(f"pair_{seed}", pair)
    finally:
        solver.close()
    metadata.update(status="complete", finished_unix=time.time())
    root_record.document("manifest", metadata)
    print("三种子两方案搜索与代理轨迹CFD复核全部完成", flush=True)


if __name__ == "__main__":
    main()
