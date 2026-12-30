"""用修正数据重训的 Conditional U-Net 标量分支进行七参数 DE 搜索。"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
PARAM_DIR = PROJECT / "七参数_几何掩码代理优化"
TRAINER_PATH = PROJECT / "七参数_MLP_CNN流场重建" / "08_UNet高精度流场重建训练.py"
PARAM_NAMES = ("Ta", "Twa", "Tb", "Ts", "Tt", "Tad", "theta")
sys.path.insert(0, str(PARAM_DIR))
from common import PARAM_RANGES  # noqa: E402


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_trainer():
    spec = importlib.util.spec_from_file_location("corrected_field_trainer", TRAINER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载训练模块：{TRAINER_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_model(model_dir: Path, trainer, device: torch.device):
    stats_path = model_dir / "normalization_stats.npz"
    checkpoint = model_dir / "best_model.pth"
    with np.load(stats_path, allow_pickle=False) as archive:
        stats = {key: archive[key].copy() for key in archive.files}
    target_names = tuple(str(name) for name in stats["target_names"])
    if target_names != ("Nu_in", "Cp"):
        raise ValueError(f"代理模型目标应为Nu_in、Cp，实际为{target_names}")
    output_hw = tuple(int(x) for x in stats["output_hw"])
    model = trainer.ConditionalUNet(output_hw, output_channels=3).to(device)
    model.load_state_dict(torch.load(checkpoint, map_location=device))
    model.eval()
    return model, stats, stats_path, checkpoint


def predict_targets(model, stats, params: np.ndarray, device: torch.device) -> tuple[float, float, float]:
    values = np.asarray([params[name] for name in PARAM_NAMES], dtype=np.float32)
    normalized = (values - stats["param_mean"]) / stats["param_std"]
    with torch.no_grad():
        x = torch.as_tensor(normalized[None, :], dtype=torch.float32, device=device)
        # 标量头只依赖参数编码器；DE搜索时无需运行高分辨率场解码器。
        predicted = model.head(model.param_encoder(x)).cpu().numpy()[0]
    targets = predicted * stats["target_std"] + stats["target_mean"]
    nu_in, cp = float(targets[0]), float(targets[1])
    if not np.isfinite([nu_in, cp]).all() or nu_in <= 0 or cp <= 0:
        return nu_in, cp, -1e12
    nu0, cp0 = float(stats["nu0"]), float(stats["f0"])
    eta = (nu_in / nu0) / ((cp / cp0) ** (1.0 / 3.0))
    return nu_in, cp, float(eta)


def run_de(objective, bounds, population_size: int, generations: int, seed: int):
    rng = np.random.default_rng(seed)
    low = np.asarray([bound[0] for bound in bounds], dtype=np.float64)
    high = np.asarray([bound[1] for bound in bounds], dtype=np.float64)
    population = low + rng.random((population_size, len(bounds))) * (high - low)
    scores = np.asarray([objective(candidate) for candidate in population])
    history = [{"generation": 0, "best_eta_pred": float(scores.max()), "objective_calls": len(scores)}]
    for generation in range(1, generations + 1):
        population, scores = evolve_generation(population, scores, low, high, rng, objective)
        history.append({"generation": generation, "best_eta_pred": float(scores.max()),
                        "objective_calls": len(scores) + generation * population_size})
    best_index = int(np.argmax(scores))
    return population[best_index], float(scores[best_index]), history


def evolve_generation(population, scores, low, high, rng, objective):
    updated_population = population.copy()
    updated_scores = scores.copy()
    for index in range(len(population)):
        choices = np.delete(np.arange(len(population)), index)
        a, b, c = population[rng.choice(choices, size=3, replace=False)]
        mutant = np.clip(a + 0.7 * (b - c), low, high)
        crossover = rng.random(population.shape[1]) < 0.8
        crossover[rng.integers(population.shape[1])] = True
        trial = np.where(crossover, mutant, population[index])
        trial_score = objective(trial)
        if trial_score >= scores[index]:
            updated_population[index] = trial
            updated_scores[index] = trial_score
    return updated_population, updated_scores


def save_results(output: Path, args, model_dir: Path, stats_path: Path, checkpoint: Path,
                 best_vector, best_eta, prediction, history, elapsed: float):
    output.mkdir(parents=True, exist_ok=False)
    best_params = {name: float(value) for name, value in zip(PARAM_NAMES, best_vector)}
    result = {
        "best_params": best_params,
        "prediction": {"Nu_in_pred": prediction[0], "Cp_pred": prediction[1],
                       "eta_Cp_pred": prediction[2]},
        "objective_formula": "(Nu_in/Nu_in0)/(Cp/Cp0)^(1/3)",
        "reference_case": "修正数据集基准结构的Nu0、Cp0",
        "de": {"strategy": "DE/rand/1/bin", "population_size": args.population,
               "F": 0.7, "CR": 0.8, "generations": args.generations,
               "seed": args.seed, "objective_calls": args.population * (args.generations + 1)},
        "elapsed_seconds": elapsed,
        "model_dir": str(model_dir.resolve()),
        "checkpoint_sha256": sha256(checkpoint),
        "normalization_stats_sha256": sha256(stats_path),
        "candidate_status": "代理候选；须经独立COMSOL复算后才能作为优化结果",
    }
    (output / "best_params.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    with (output / "de_history.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(history[0]))
        writer.writeheader()
        writer.writerows(history)
    (output / "run_config.json").write_text(json.dumps({
        "bounds": {name: list(PARAM_RANGES[name]) for name in PARAM_NAMES},
        "population": args.population, "generations": args.generations,
        "seed": args.seed, "model_dir": str(model_dir.resolve()),
    }, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="修正数据集上的七参数代理辅助DE搜索")
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--population", type=int, default=40)
    parser.add_argument("--generations", type=int, default=30)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.population < 4 or args.generations < 1:
        parser.error("population至少为4，generations至少为1")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    trainer = load_trainer()
    model, stats, stats_path, checkpoint = load_model(args.model_dir, trainer, device)
    objective = lambda x: predict_targets(model, stats, dict(zip(PARAM_NAMES, x)), device)[2]
    bounds = [PARAM_RANGES[name] for name in PARAM_NAMES]
    started = time.perf_counter()
    best_vector, best_eta, history = run_de(objective, bounds, args.population, args.generations, args.seed)
    elapsed = time.perf_counter() - started
    best_prediction = predict_targets(model, stats, dict(zip(PARAM_NAMES, best_vector)), device)
    save_results(args.output_dir, args, Path(args.model_dir), stats_path, checkpoint,
                 best_vector, best_eta, best_prediction, history, elapsed)
    print(json.dumps({"best_eta_Cp_pred": best_eta, "best_params": dict(zip(PARAM_NAMES, best_vector)),
                      "elapsed_seconds": elapsed}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
