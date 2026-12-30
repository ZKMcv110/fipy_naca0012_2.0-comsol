"""历史逐个体即时更新 DE；不同于归档修正模型的按代延迟更新。"""
from __future__ import annotations

import numpy as np


def immediate_de(bounds, objective, pop_size, generations, seed, *, mutation, crossover, report):
    rng = np.random.default_rng(seed)
    dim = len(bounds)
    low = np.asarray([b[0] for b in bounds], dtype=np.float64)
    high = np.asarray([b[1] for b in bounds], dtype=np.float64)
    pop = low + rng.random((pop_size, dim)) * (high - low)
    scores = np.asarray([objective(ind) for ind in pop], dtype=np.float64)
    history = []
    for gen in range(generations):
        for i in range(pop_size):
            choices = [idx for idx in range(pop_size) if idx != i]
            a, b, c = pop[rng.choice(choices, size=3, replace=False)]
            mutant = np.clip(a + mutation * (b - c), low, high)
            cross = rng.random(dim) < crossover
            if not np.any(cross):
                cross[rng.integers(0, dim)] = True
            trial = np.where(cross, mutant, pop[i])
            trial_score = objective(trial)
            if trial_score > scores[i]:
                pop[i], scores[i] = trial, trial_score
        best_idx = int(np.argmax(scores))
        history.append({"generation": gen + 1, "best_eta": float(scores[best_idx])})
        report(gen + 1, scores[best_idx])
    best_idx = int(np.argmax(scores))
    return pop[best_idx], float(scores[best_idx]), history
