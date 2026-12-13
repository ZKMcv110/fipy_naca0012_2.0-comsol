#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""生成三维翼型管散热器COMSOL建模资产。

本脚本不直接调用COMSOL求解，而是生成可导入COMSOL的STL几何、
模型计划和边界/后处理说明。当前会话中的COMSOL MCP不能新建模型，
因此先把几何和建模定义固定下来，避免手工建模时参数漂移。
"""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class CaseConfig:
    name: str
    ta: float
    twa: float
    tb: float
    ts: float
    tt: float
    tad: float


@dataclass(frozen=True)
class ModelConfig:
    chord: float = 0.01
    depth: float = 0.02
    inlet_extension_chord: float = 5.0
    outlet_extra_chord: float = 15.0
    common_height: float = 0.0271
    qv: float = 1e7
    u_in: float = 5.0
    t_in: float = 293.15
    naca_points: int = 80


def naca_airfoil_points(ta: float, twa: float, tb: float, chord: float, n: int) -> list[tuple[float, float]]:
    """生成闭合NACA四位数翼型点，参数定义与二维COMSOL脚本一致。"""
    upper: list[tuple[float, float]] = []
    lower: list[tuple[float, float]] = []
    for idx in range(n):
        beta = math.pi * idx / (n - 1)
        s = 0.5 * (1.0 - math.cos(beta))
        yt = tb / 0.2 * (
            0.2969 * math.sqrt(max(s, 0.0))
            - 0.1260 * s
            - 0.3516 * s**2
            + 0.2843 * s**3
            - 0.1036 * s**4
        )
        if ta == 0 or twa <= 0 or twa >= 1:
            yc = 0.0
            dyc = 0.0
        elif s < twa:
            yc = ta / twa**2 * (2 * twa * s - s**2)
            dyc = 2 * ta / twa**2 * (twa - s)
        else:
            yc = ta / (1 - twa) ** 2 * ((1 - 2 * twa) + 2 * twa * s - s**2)
            dyc = 2 * ta / (1 - twa) ** 2 * (twa - s)
        theta = math.atan(dyc)
        xu = (s - yt * math.sin(theta)) * chord
        yu = (yc + yt * math.cos(theta)) * chord
        xl = (s + yt * math.sin(theta)) * chord
        yl = (yc - yt * math.cos(theta)) * chord
        upper.append((xu, yu))
        lower.append((xl, yl))
    return upper + list(reversed(lower))


def translated_airfoil(case: CaseConfig, cfg: ModelConfig, row: int, col: int) -> list[tuple[float, float]]:
    base = naca_airfoil_points(case.ta, case.twa, case.tb, cfg.chord, cfg.naca_points)
    y_factors = [-1.0, 0.0, 1.0]
    x_stagger = (case.tad * cfg.chord) if row % 2 == 1 else 0.0
    x0 = col * (1 + case.ts) * cfg.chord + x_stagger
    y0 = y_factors[row] * case.tt * cfg.chord
    return [(x + x0, y + y0) for x, y in base]


def normal(a: tuple[float, float, float], b: tuple[float, float, float], c: tuple[float, float, float]) -> tuple[float, float, float]:
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    length = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    return nx / length, ny / length, nz / length


def facet(a: tuple[float, float, float], b: tuple[float, float, float], c: tuple[float, float, float]) -> str:
    nx, ny, nz = normal(a, b, c)
    return (
        f"  facet normal {nx:.9e} {ny:.9e} {nz:.9e}\n"
        "    outer loop\n"
        f"      vertex {a[0]:.9e} {a[1]:.9e} {a[2]:.9e}\n"
        f"      vertex {b[0]:.9e} {b[1]:.9e} {b[2]:.9e}\n"
        f"      vertex {c[0]:.9e} {c[1]:.9e} {c[2]:.9e}\n"
        "    endloop\n"
        "  endfacet\n"
    )


def extruded_airfoil_facets(points: list[tuple[float, float]], z0: float, z1: float) -> Iterable[str]:
    front = [(x, y, z0) for x, y in points]
    back = [(x, y, z1) for x, y in points]
    center_front = (sum(x for x, _ in points) / len(points), sum(y for _, y in points) / len(points), z0)
    center_back = (center_front[0], center_front[1], z1)

    count = len(points)
    for i in range(count):
        j = (i + 1) % count
        yield facet(front[i], front[j], back[j])
        yield facet(front[i], back[j], back[i])
        yield facet(center_front, front[i], front[j])
        yield facet(center_back, back[j], back[i])


def write_airfoil_array_stl(case: CaseConfig, cfg: ModelConfig, path: Path) -> None:
    z0, z1 = -cfg.depth / 2, cfg.depth / 2
    with path.open("w", encoding="ascii") as handle:
        handle.write(f"solid {case.name}_airfoil_tubes\n")
        for row in range(3):
            for col in range(8):
                points = translated_airfoil(case, cfg, row, col)
                for item in extruded_airfoil_facets(points, z0, z1):
                    handle.write(item)
        handle.write(f"endsolid {case.name}_airfoil_tubes\n")


def case_dimensions(case: CaseConfig, cfg: ModelConfig) -> dict[str, float]:
    lx = (8 * (1 + case.ts) + case.tad + cfg.outlet_extra_chord) * cfg.chord
    return {
        "x_min": -cfg.inlet_extension_chord * cfg.chord,
        "x_max": -cfg.inlet_extension_chord * cfg.chord + lx,
        "y_min": -cfg.common_height / 2,
        "y_max": cfg.common_height / 2,
        "z_min": -cfg.depth / 2,
        "z_max": cfg.depth / 2,
        "lx": lx,
        "ly": cfg.common_height,
        "lz": cfg.depth,
    }


def write_plan(case: CaseConfig, cfg: ModelConfig, out_dir: Path, stl_path: Path) -> None:
    dims = case_dimensions(case, cfg)
    plan = {
        "case": case.__dict__,
        "model": {
            "type": "3D air-side representative airfoil-tube radiator channel",
            "array": "3x8",
            "chord_m": cfg.chord,
            "depth_m": cfg.depth,
            "fluid_domain": dims,
            "solid_stl": str(stl_path.resolve()),
        },
        "physics": {
            "flow": "Laminar Flow, stationary",
            "heat_transfer": "Heat Transfer in Solids and Fluids, stationary",
            "heat_source_W_per_m3": cfg.qv,
            "inlet_velocity_m_per_s": cfg.u_in,
            "inlet_temperature_K": cfg.t_in,
        },
        "boundaries": {
            "inlet": "x = x_min, velocity inlet, T=293.15 K",
            "outlet": "x = x_max, pressure outlet 0 Pa, convective outflow",
            "top_bottom": "symmetry for flow, thermal insulation",
            "front_back": "symmetry for flow, thermal insulation",
            "airfoil_walls": "no slip, conjugate heat transfer",
        },
    }
    (out_dir / "model_plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")


def write_boundary_notes(case: CaseConfig, cfg: ModelConfig, out_dir: Path) -> None:
    dims = case_dimensions(case, cfg)
    text = f"""# {case.name} 三维COMSOL边界与后处理定义

## 流体域

先在COMSOL中建立空气域Block：

- x: `{dims['x_min']:.6f}` 到 `{dims['x_max']:.6f}` m
- y: `{dims['y_min']:.6f}` 到 `{dims['y_max']:.6f}` m
- z: `{dims['z_min']:.6f}` 到 `{dims['z_max']:.6f}` m

然后导入 `airfoil_tubes.stl` 作为翼型管固体域，并从空气Block中差集扣除翼型管实体。

## 边界

- 入口：x = x_min，速度入口 `5 m/s`，入口温度 `293.15 K`
- 出口：x = x_max，压力出口 `0 Pa`，传热为Convective outflow
- 上下边界：对称流动，热绝热
- 前后厚度面：对称流动，热绝热
- 翼型管壁面：无滑移，流固共轭换热

## 后处理

```text
Δp = ave_in(p) - ave_out(p)
f = Δp/(0.5*1.2*5^2)
Q_total = int_wing(qv)
h_eff = Q_total/(ave_wing(T)-293.15)
Nu = h_eff*0.01/0.026
η = (Nu/Nu0)/(f/f0)^(1/3)
```
"""
    (out_dir / "boundary_and_outputs.md").write_text(text, encoding="utf-8")


def build_case(case: CaseConfig, cfg: ModelConfig, root: Path) -> None:
    out_dir = root / case.name
    out_dir.mkdir(parents=True, exist_ok=True)
    stl_path = out_dir / "airfoil_tubes.stl"
    write_airfoil_array_stl(case, cfg, stl_path)
    write_plan(case, cfg, out_dir, stl_path)
    write_boundary_notes(case, cfg, out_dir)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build 3D airfoil radiator STL assets for COMSOL.")
    parser.add_argument("--out-dir", type=Path, default=Path(__file__).resolve().parent / "generated")
    args = parser.parse_args()

    cfg = ModelConfig()
    cases = [
        CaseConfig("baseline", 0.000, 0.40, 0.12, 1.10, 0.85, 0.00),
        CaseConfig("optimal", 0.035, 0.40, 0.12, 1.10, 0.85, 0.50),
    ]
    root = args.out_dir
    root.mkdir(parents=True, exist_ok=True)
    for case in cases:
        build_case(case, cfg, root)

    summary = {
        "generated_cases": [case.name for case in cases],
        "root": str(root.resolve()),
        "next_step": "Import each airfoil_tubes.stl into COMSOL, create the air block, subtract solids, then apply the boundary definitions.",
    }
    (root / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
