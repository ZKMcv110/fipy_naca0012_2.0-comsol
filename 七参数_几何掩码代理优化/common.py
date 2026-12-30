#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""七参数参数-几何掩码代理优化公共工具。

本目录是新增流程，不能反向依赖或修改旧的六参数脚本。公共模块集中维护
参数顺序、取值范围、翼型坐标和几何掩码生成逻辑，避免多个脚本各写一套。
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw


# 保持原公共模块名称及 ROOT 路径；新代码直接使用 geometry 包。
_SOURCE = Path(__file__).resolve().parents[1] / "src"
if str(_SOURCE) not in sys.path:
    sys.path.insert(0, str(_SOURCE))

from airfoil_cfd.geometry.parameters import (
    PARAM_COLS, OLD_PARAM_COLS, PARAM_RANGES, DEFAULT_BASELINE, FIXED_MASK_BOUNDS,
    validate_param_row,
)
from airfoil_cfd.geometry.airfoil import naca_airfoil_points, rotate_points, array_polygons
from airfoil_cfd.geometry.masks import render_mask, render_fixed_domain_mask


ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent


TARGET_COLS = ["Nu", "f"]


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"文件不存在: {path}")
    return pd.read_csv(path)


def write_json(path: Path, data: dict) -> None:
    ensure_dir(path.parent)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def lhs_sample(count: int, seed: int = 42) -> pd.DataFrame:
    """生成七参数LHS样本，不依赖scipy。"""
    rng = np.random.default_rng(seed)
    data = {}
    for name in PARAM_COLS:
        low, high = PARAM_RANGES[name]
        bins = (np.arange(count) + rng.random(count)) / count
        rng.shuffle(bins)
        data[name] = low + bins * (high - low)
    df = pd.DataFrame(data)
    df.insert(0, "case_id", np.arange(1, count + 1, dtype=int))
    return df


def eta_value(nu: float, f_value: float, nu0: float = 1.0, f0: float = 1.0) -> float:
    return (float(nu) / max(float(nu0), 1e-12)) / ((float(f_value) / max(float(f0), 1e-12)) ** (1.0 / 3.0))


def baseline_from_labels(labels: pd.DataFrame) -> tuple[float, float]:
    """从现有标签中找最接近默认基准的Nu0/f0。找不到时退化为第一行。"""
    df = labels.copy()
    for name in OLD_PARAM_COLS:
        df[f"dist_{name}"] = (df[name].astype(float) - DEFAULT_BASELINE[name]) ** 2
    dist_cols = [f"dist_{name}" for name in OLD_PARAM_COLS]
    idx = df[dist_cols].sum(axis=1).idxmin()
    return float(df.loc[idx, "Nu"]), float(df.loc[idx, "f"])


def normalize(values: np.ndarray, mean: Iterable[float], std: Iterable[float]) -> np.ndarray:
    return (values - np.asarray(mean, dtype=np.float32)) / (np.asarray(std, dtype=np.float32) + 1e-8)


def denormalize(values: np.ndarray, mean: Iterable[float], std: Iterable[float]) -> np.ndarray:
    return values * (np.asarray(std, dtype=np.float32) + 1e-8) + np.asarray(mean, dtype=np.float32)
