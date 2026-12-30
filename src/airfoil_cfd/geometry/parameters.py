"""七参数翼型阵列参数定义、物理范围和输入验证。"""
from __future__ import annotations

import pandas as pd


PARAM_COLS = ["Ta", "Twa", "Tb", "Ts", "Tt", "Tad", "theta"]

OLD_PARAM_COLS = ["Ta", "Twa", "Tb", "Ts", "Tt", "Tad"]

PARAM_RANGES = {
    "Ta": (0.00, 0.05),
    "Twa": (0.20, 0.60),
    "Tb": (0.08, 0.15),
    "Ts": (0.50, 1.50),
    "Tt": (0.50, 1.20),
    "Tad": (0.00, 1.00),
    "theta": (-10.0, 10.0),
}

DEFAULT_BASELINE = {
    "Ta": 0.0,
    "Twa": 0.40,
    "Tb": 0.12,
    "Ts": 1.10,
    "Tt": 0.85,
    "Tad": 0.0,
    "theta": 0.0,
}

FIXED_MASK_BOUNDS = {
    "xmin": -11.0,
    "xmax": 11.0,
    "ymin": -2.2,
    "ymax": 2.2,
}


def validate_param_row(row: dict | pd.Series) -> dict[str, float]:
    values = {}
    for name in PARAM_COLS:
        if name not in row:
            raise KeyError(f"缺少参数列: {name}")
        value = float(row[name])
        low, high = PARAM_RANGES[name]
        if not low <= value <= high:
            raise ValueError(f"{name}={value} 超出范围 [{low}, {high}]")
        values[name] = value
    return values
