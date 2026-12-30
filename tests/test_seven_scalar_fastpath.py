"""标量预测与完整解码的一致性，不修改实验数据。"""
import importlib.util
from pathlib import Path
from unittest.mock import patch

import numpy as np
import unittest
import torch

ROOT = Path(__file__).resolve().parents[1] / "七参数_MLP_CNN流场重建"


def module(name):
    p = ROOT / name
    spec = importlib.util.spec_from_file_location(p.stem, p)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


legacy = module("03_DE优化eta.py")
trainer = module("02_MLP_CNN流场重建训练.py")
unet = module("08_UNet高精度流场重建训练.py")


class ScalarFastPathTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(torch.set_num_threads, torch.get_num_threads())
        self.addCleanup(torch.set_rng_state, torch.get_rng_state())
        torch.set_num_threads(1)
        torch.manual_seed(7)

    def test_legacy_single(self):
        self._parity("legacy", 1)

    def test_legacy_batch(self):
        self._parity("legacy", 3)

    def test_trainer_single(self):
        self._parity("trainer", 1)

    def test_trainer_batch(self):
        self._parity("trainer", 3)

    def test_unet_single(self):
        self._parity("unet", 1)

    def test_unet_batch(self):
        self._parity("unet", 3)

    def _parity(self, kind, batch):
        if kind == "unet":
            model = unet.ConditionalUNet((10, 16), base_channels=4)
            extra = (torch.randn(batch, 4, 10, 16),)
            branch = model.latent_to_map
        else:
            cls = (legacy if kind == "legacy" else trainer).ParamToFieldNet
            model = cls((10, 16))
            extra = ()
            branch = model.to_seed
        model.eval()
        x = torch.randn(batch, 7, requires_grad=True)
        full = model(x, *extra)[1]
        with patch.object(branch, "forward", side_effect=AssertionError("不应调用场分支")):
            fast = model.predict_scalars(x)
        assert torch.equal(fast, full)
        assert torch.equal(torch.autograd.grad(full.sum(), x)[0],
                           torch.autograd.grad(fast.sum(), x)[0])


    def test_de_targets_and_entire_sequential_trace_are_identical(self):
        model = legacy.ParamToFieldNet((10, 16)).eval()
        model.load_state_dict(trainer.ParamToFieldNet((10, 16)).state_dict(), strict=True)
        stats = {"param_mean": np.zeros(7, dtype="f"), "param_std": np.ones(7, dtype="f"),
                 "target_mean": np.array([10., 1.], dtype="f"), "target_std": np.ones(2, dtype="f"),
                 "nu0": 10., "f0": 1.}
        cpu = torch.device("cpu")
        def run():
            calls = []
            def objective(params):
                pred = legacy.predict(model, stats, params, cpu)
                calls.append((params.copy(), tuple(pred.values())))
                return pred["eta_pred"]
            return legacy.simple_de([(-1, 1)] * 7, objective, 5, 3, 1234), calls
        fast, trace = run()
        with patch.object(model, "predict_scalars", side_effect=lambda x: model(x)[1]):
            old, ref = run()
        assert len(trace) == len(ref) == 20
        for (x, y), (xx, yy) in zip(trace, ref):
            np.testing.assert_array_equal(x, xx)
            assert y == yy
        np.testing.assert_array_equal(fast[0], old[0])
        assert fast[1:] == old[1:]


if __name__ == "__main__":
    unittest.main()

