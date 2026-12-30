"""固定预算双参数DE及独立运行缓存，不依赖COMSOL或训练框架。"""

import json
from pathlib import Path
import time

import numpy as np

BOUNDS = np.asarray([[0.5, 1.5], [0.5, 1.2]], dtype=float)
FIXED = {"Ta": 0.0, "Twa": 0.4, "Tb": 0.12, "Tad": 0.0, "theta": 0.0}


def full_params(vector):
    return {**FIXED, "Ts": float(vector[0]), "Tt": float(vector[1])}


class Recorder:
    def __init__(self, folder: Path):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)

    def event(self, name, value):
        with (self.folder / f"{name}.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(value, ensure_ascii=False) + "\n")

    def document(self, name, value):
        (self.folder / f"{name}.json").write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


class CachedEvaluator:
    def __init__(self, provider, recorder):
        self.provider = provider
        self.recorder = recorder
        self.cache = {}
        self.calls = 0
        self.unique_calls = 0

    def __call__(self, vector):
        key = tuple(np.round(vector, 10))
        started = time.perf_counter()
        hit = key in self.cache
        if not hit:
            value = self.provider(full_params(vector))
            if not np.isfinite(value["score_label"]):
                raise ValueError("非有限目标值")
            self.cache[key] = value
            self.unique_calls += 1
        self.calls += 1
        self.recorder.event("evaluations", {"call": self.calls, "cache_hit": hit,
                            "params": full_params(vector), "value": self.cache[key],
                            "evaluation_wall_seconds": time.perf_counter() - started})
        return float(self.cache[key]["score_label"])


def generation_state(population, scores, generation, elapsed):
    index = int(np.argmax(scores))
    return {"generation": generation, "best_score": float(scores[index]),
            "best_params": full_params(population[index]), "elapsed_seconds": elapsed}


def evolve_generation(population, scores, rng, objective):
    for index in range(len(population)):
        choices = [j for j in range(len(population)) if j != index]
        a, b, c = population[rng.choice(choices, 3, replace=False)]
        mutant = np.clip(a + 0.7 * (b - c), BOUNDS[:, 0], BOUNDS[:, 1])
        cross = rng.random(2) < 0.8
        if not np.any(cross):
            cross[rng.integers(0, 2)] = True
        trial = np.where(cross, mutant, population[index])
        score = objective(trial)
        if score > scores[index]:
            population[index], scores[index] = trial, score


def run_de(objective, seed, recorder):
    started = time.perf_counter()
    rng = np.random.default_rng(seed)
    population = BOUNDS[:, 0] + rng.random((8, 2)) * (BOUNDS[:, 1] - BOUNDS[:, 0])
    recorder.document("initial_population", population.tolist())
    scores = np.asarray([objective(vector) for vector in population])
    history = [generation_state(population, scores, 0, time.perf_counter() - started)]
    recorder.event("history", history[-1])
    for generation in range(1, 6):
        evolve_generation(population, scores, rng, objective)
        history.append(generation_state(population, scores, generation, time.perf_counter() - started))
        recorder.event("history", history[-1])
        print(f"seed={seed} generation={generation}/5 score={history[-1]['best_score']:.6f}", flush=True)
    return {"seed": seed, "history": history, "best_params": history[-1]["best_params"],
            "best_score": history[-1]["best_score"], "search_wall_seconds": time.perf_counter() - started,
            "objective_calls": objective.calls, "unique_evaluations": objective.unique_calls}
