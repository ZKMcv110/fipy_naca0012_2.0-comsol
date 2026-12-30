"""仅 CPU 单线程、真实 checkpoint。打印标量及完整解码的单样本中位耗时，不写实验结果。
用法：python tests/benchmark_seven_scalar_fastpath.py
"""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from unittest.mock import patch

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
FIELD = ROOT / "七参数_MLP_CNN流场重建"


def load(path):
    spec = spec_from_file_location(path.stem, path)
    obj = module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def compare(label, old, new):
    for _ in range(3):
        old()
        new()
    a, b = [], []
    for i in range(15):
        for fn, record in ((old,a),(new,b)) if i % 2 else ((new,b),(old,a)):
            start = perf_counter_ns()
            fn()
            record.append((perf_counter_ns()-start)/1e6)
    print(f"{label}: {median(a):.4f} -> {median(b):.4f} ms ({median(a)/median(b):.2f}x)")


def main():
    torch.set_num_threads(1)
    cpu = torch.device("cpu")
    legacy = load(FIELD / "03_DE优化eta.py")
    model, stats = legacy.load_model(FIELD / "results" / "mlp_cnn_field_multiloss_e10", cpu)
    baseline = np.array([0,0.4,0.12,1.1,0.85,0,0])
    x = torch.as_tensor(((baseline.astype(np.float32)-stats["param_mean"])/stats["param_std"])[None],dtype=torch.float32)
    with torch.no_grad():
        assert torch.equal(model.predict_scalars(x), model(x)[1])
        compare("legacy field+head vs scalar head (batch=1)", lambda: model(x)[1], lambda: model.predict_scalars(x))
        # 相同 predict 包装器、物理量反归一化与 eta 公式；两边模块均在计时前绑定。
        with patch.object(model, "predict_scalars", new=lambda t: model(t)[1]):
            old_pred = legacy.predict(model,stats,baseline,cpu)
        new_pred = legacy.predict(model,stats,baseline,cpu)
        assert old_pred == new_pred
        print("legacy denormalized baseline:", new_pred)
    corrected = ROOT / "outputs" / "论文证据链_20261208" / "七参数重算"
    opt = load(corrected / "optimize_corrected_surrogate.py")
    unet = load(FIELD / "08_UNet高精度流场重建训练.py")
    model, stats, _, _ = opt.load_model(corrected / "修正全量训练_seed42_20261209", unet, cpu)
    x = torch.as_tensor(((baseline.astype(np.float32)-stats["param_mean"])/stats["param_std"])[None],dtype=torch.float32)
    spatial = torch.zeros(1,4,*model.output_hw)
    with torch.no_grad():
        old = lambda: model.head(model.param_encoder(x))
        new = lambda: model.predict_scalars(x)
        assert torch.equal(old(),new()) and torch.equal(new(), model(x,spatial)[1])
        compare("corrected production head (already scalar) vs new API",old,new)
        print("strict checkpoint loads and baseline equivalence: PASS")


if __name__ == "__main__":
    main()
