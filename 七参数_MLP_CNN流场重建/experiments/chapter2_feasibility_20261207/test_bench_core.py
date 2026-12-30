"""用可解析目标检查预算、随机性与缓存，不以实际CFD替代单元检查。"""

from pathlib import Path
import tempfile
import unittest

import numpy as np

from bench_core import CachedEvaluator, Recorder, run_de
from case_solver import legacy_score


class BenchmarkTests(unittest.TestCase):
    def test_budget_and_monotone_best(self):
        with tempfile.TemporaryDirectory() as folder:
            record = Recorder(Path(folder))
            evaluate = CachedEvaluator(lambda p: {"score_label": -((p["Ts"] - 1)**2 + (p["Tt"] - .8)**2)}, record)
            result = run_de(evaluate, 42, record)
            self.assertEqual(result["objective_calls"], 48)
            self.assertEqual(len(result["history"]), 6)
            self.assertTrue(np.all(np.diff([h["best_score"] for h in result["history"]]) >= 0))

    def test_cache_is_local_to_each_run(self):
        with tempfile.TemporaryDirectory() as folder:
            record = Recorder(Path(folder))
            a = CachedEvaluator(lambda p: {"score_label": 1}, record)
            b = CachedEvaluator(lambda p: {"score_label": 1}, record)
            a([1, .85]); a([1, .85]); b([1, .85])
            self.assertEqual((a.calls, a.unique_calls, b.unique_calls), (2, 1, 1))

    def test_score_rejects_invalid_tags(self):
        self.assertAlmostEqual(legacy_score(30, .1, (30, .1)), 1)
        with self.assertRaises(ValueError):
            legacy_score(30, -1, (30, .1))


if __name__ == "__main__":
    unittest.main()
