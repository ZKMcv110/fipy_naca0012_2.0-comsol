"""二维几何掩码渲染，保留自适应范围与固定物理范围两种语义。"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .airfoil import array_polygons
from .parameters import FIXED_MASK_BOUNDS


def render_mask(
    params: dict[str, float],
    output_path: Path | None = None,
    image_size: int = 128,
    padding_ratio: float = 0.10,
) -> Image.Image:
    """由七参数直接渲染几何掩码图。

    白色为空气域，黑色为翼型管固体域。该图只表达几何，不包含任何CFD云图信息。
    """
    polygons = array_polygons(params, chord=1.0)
    all_points = np.vstack(polygons)
    min_xy = all_points.min(axis=0)
    max_xy = all_points.max(axis=0)
    span = max_xy - min_xy
    span[span == 0] = 1.0
    pad = span.max() * padding_ratio
    min_xy -= pad
    max_xy += pad
    span = max_xy - min_xy

    canvas = Image.new("L", (image_size, image_size), color=255)
    draw = ImageDraw.Draw(canvas)
    for poly in polygons:
        x = (poly[:, 0] - min_xy[0]) / span[0] * (image_size - 1)
        y = (poly[:, 1] - min_xy[1]) / span[1] * (image_size - 1)
        # 图像坐标y轴向下，几何坐标y轴向上。
        points = [(float(px), float(image_size - 1 - py)) for px, py in zip(x, y)]
        draw.polygon(points, fill=0)

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(output_path)
    return canvas


def render_fixed_domain_mask(
    params: dict[str, float],
    output_path: Path | None = None,
    image_size: int = 128,
    bounds: dict[str, float] | None = None,
) -> Image.Image:
    """Render a strict binary geometry mask on a shared physical coordinate domain.

    Pixel value convention in the saved PNG is identical to render_mask():
    white = fluid region, black = solid airfoil region. During training the
    dataset converts it to solid=1 and fluid=0.
    """
    domain = FIXED_MASK_BOUNDS if bounds is None else bounds
    xmin = float(domain["xmin"])
    xmax = float(domain["xmax"])
    ymin = float(domain["ymin"])
    ymax = float(domain["ymax"])
    if not (xmin < xmax and ymin < ymax):
        raise ValueError(f"invalid fixed mask bounds: {domain}")

    canvas = Image.new("L", (image_size, image_size), color=255)
    draw = ImageDraw.Draw(canvas)
    x_span = xmax - xmin
    y_span = ymax - ymin

    for poly in array_polygons(params, chord=1.0):
        x = (poly[:, 0] - xmin) / x_span * (image_size - 1)
        y = (poly[:, 1] - ymin) / y_span * (image_size - 1)
        points = [(float(px), float(image_size - 1 - py)) for px, py in zip(x, y)]
        draw.polygon(points, fill=0)

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(output_path)
    return canvas
