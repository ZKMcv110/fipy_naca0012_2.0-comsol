"""工程化迁移的入口、算法序列和模型接口回归测试。"""
import contextlib
import importlib.util
from importlib.machinery import SourceFileLoader
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FIELD = ROOT / "七参数_MLP_CNN流场重建"
MASK = ROOT / "七参数_几何掩码代理优化"
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(MASK))

from airfoil_cfd.surrogate.models import ParamToFieldNet, ConditionalUNet, ConvBlock


def execute_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def legacy_dependency(loader, fullname=None):
    # 测试保留旧入口的真实依赖导入，但不调用已弃用的 load_module。
    return execute_module(fullname or loader.name, Path(loader.path))


def load(path):
    # 旧几何模型入口仍动态加载两层真实脚本。替换仅在本次测试导入中生效，
    # 不修改业务脚本，也不将临时模型模块注册到全局 sys.modules。
    with patch.object(SourceFileLoader, "load_module", legacy_dependency, create=True):
        return execute_module(path.stem, path)


def original_de(bounds, objective, pop_size, generations, seed, mutation, crossover):
    # 保留迁移前即时选择、边界裁剪及随机数调用顺序，作为独立参考。
    rng = np.random.default_rng(seed)
    low = np.asarray([b[0] for b in bounds], dtype=np.float64)
    high = np.asarray([b[1] for b in bounds], dtype=np.float64)
    pop = low + rng.random((pop_size, len(bounds))) * (high - low)
    scores = np.asarray([objective(ind) for ind in pop], dtype=np.float64)
    history = []
    for gen in range(1, generations + 1):
        for i in range(pop_size):
            choices = [idx for idx in range(pop_size) if idx != i]
            a, b, c = pop[rng.choice(choices, size=3, replace=False)]
            mutant = np.clip(a + mutation * (b - c), low, high)
            cross = rng.random(len(bounds)) < crossover
            if not cross.any():
                cross[rng.integers(0, len(bounds))] = True
            trial = np.where(cross, mutant, pop[i])
            trial_score = objective(trial)
            if trial_score > scores[i]:
                pop[i], scores[i] = trial, trial_score
        history.append({"generation": gen, "best_eta": float(scores[int(np.argmax(scores))])})
    best = int(np.argmax(scores))
    return pop[best], float(scores[best]), history


class MigrationTests(unittest.TestCase):
    def test_legacy_names_and_data_roots(self):
        train = load(FIELD / "02_MLP_CNN流场重建训练.py")
        predict = load(FIELD / "03_DE优化eta.py")
        conditional = load(FIELD / "08_UNet高精度流场重建训练.py")
        self.assertIs(train.ParamToFieldNet, ParamToFieldNet)
        self.assertIs(predict.ParamToFieldNet, ParamToFieldNet)
        self.assertIs(conditional.ConditionalUNet, ConditionalUNet)
        self.assertIs(conditional.ConvBlock, ConvBlock)
        self.assertEqual(train.ROOT, FIELD)
        self.assertEqual(predict.ROOT, FIELD)
        self.assertEqual(conditional.ROOT, FIELD)

    def test_both_old_de_entrypoints_preserve_every_candidate(self):
        bounds = [(-1., 1.), (0.2, 2.3), (0.9, 0.9)]
        cases = [(FIELD / "03_DE优化eta.py", .7, .8), (MASK / "11_差分进化优化_PI_CNN_CBAM七参数.py", .8, .9)]
        for script, mutation, crossover in cases:
            module = load(script)
            for seed in (2, 42):
                with self.subTest(script=script.name, seed=seed):
                    def run(method):
                        calls = []
                        def objective(ind):
                            calls.append(ind.copy())
                            return -float(np.sum((ind - 0.3) ** 2))
                        with contextlib.redirect_stdout(io.StringIO()) as output:
                            result = method(bounds, objective, 8, 9, seed)
                        return result, calls, output.getvalue()
                    old, old_calls, _ = run(lambda *a: original_de(*a, mutation, crossover))
                    new, new_calls, log = run(module.simple_de)
                    np.testing.assert_array_equal(old_calls, new_calls)
                    np.testing.assert_array_equal(old[0], new[0])
                    self.assertEqual(old[1:], new[1:])
                    self.assertEqual(len(new_calls), 80)
                    self.assertEqual(len(log.splitlines()), 9)


if __name__ == "__main__":
    unittest.main()

