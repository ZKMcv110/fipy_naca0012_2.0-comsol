"""二维七参数翼型坐标与阵列生成；保持原离散点、旋转中心和排布算法。"""
from __future__ import annotations

import math
import numpy as np

from .parameters import validate_param_row


def naca_airfoil_points(params: dict[str, float], chord: float = 1.0, point_count: int = 101) -> np.ndarray:
    """生成闭合NACA四位数翼型点，参数定义与二维COMSOL脚本一致。"""
    ta = float(params["Ta"])
    twa = float(params["Twa"])
    tb = float(params["Tb"])

    def camber(s: float) -> tuple[float, float]:
        if abs(ta) < 1e-12:
            return 0.0, 0.0
        if s < twa:
            return ta / twa**2 * (2 * twa * s - s**2), 2 * ta / twa**2 * (twa - s)
        return (
            ta / (1 - twa) ** 2 * ((1 - 2 * twa) + 2 * twa * s - s**2),
            2 * ta / (1 - twa) ** 2 * (twa - s),
        )

    upper: list[tuple[float, float]] = []
    lower: list[tuple[float, float]] = []
    for index in range(point_count):
        s = index / (point_count - 1)
        yt = tb / 0.2 * (
            0.2969 * math.sqrt(max(s, 0.0))
            - 0.1260 * s
            - 0.3516 * s**2
            + 0.2843 * s**3
            - 0.1036 * s**4
        )
        yc, dyc = camber(s)
        theta = math.atan(dyc)
        upper.append(((s - yt * math.sin(theta)) * chord, (yc + yt * math.cos(theta)) * chord))
        lower.append(((s + yt * math.sin(theta)) * chord, (yc - yt * math.cos(theta)) * chord))
    return np.asarray(upper + list(reversed(lower[1:-1])), dtype=np.float64)


def rotate_points(points: np.ndarray, theta_deg: float, center: tuple[float, float]) -> np.ndarray:
    """绕自身中心旋转翼型点。theta为度，正值表示逆时针旋转。"""
    angle = math.radians(theta_deg)
    c, s = math.cos(angle), math.sin(angle)
    shifted = points - np.asarray(center, dtype=np.float64)
    matrix = np.asarray([[c, -s], [s, c]], dtype=np.float64)
    return shifted @ matrix.T + np.asarray(center, dtype=np.float64)


def array_polygons(params: dict[str, float], chord: float = 1.0) -> list[np.ndarray]:
    """生成3x8翼型阵列多边形，坐标为无量纲几何坐标。"""
    params = validate_param_row(params)
    base = naca_airfoil_points(params, chord=chord)
    col_pitch = (1.0 + params["Ts"]) * chord
    row_pitch = params["Tt"] * chord
    array_len = 7 * col_pitch + params["Tad"] * chord + chord
    x_origin = -array_len / 2
    y_offsets = [-row_pitch, 0.0, row_pitch]

    polygons = []
    for row_idx, y0 in enumerate(y_offsets):
        for col_idx in range(8):
            stagger = params["Tad"] * chord if row_idx % 2 == 1 else 0.0
            x0 = x_origin + col_idx * col_pitch + stagger
            shifted = base + np.asarray([x0, y0])
            center = (x0 + 0.5 * chord, y0)
            polygons.append(rotate_points(shifted, params["theta"], center))
    return polygons
