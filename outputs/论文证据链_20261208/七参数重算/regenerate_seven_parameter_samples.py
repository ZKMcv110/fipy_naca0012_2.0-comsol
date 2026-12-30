"""按历史七参数设计点重算二维CFD，并输出修正边界、固定总功率PVT样本。"""
import argparse
import csv
import hashlib
import json
import math
import sys
import time
import traceback
from pathlib import Path

import jpype
import numpy as np

HERE = Path(__file__).resolve().parent
WORK = HERE.parent
ROOT = WORK.parents[1]
PARAM_DIR = ROOT / '七参数_几何掩码代理优化'
sys.path.insert(0, str(WORK / '低维实验'))
sys.path.insert(0, str(ROOT / '七参数_MLP_CNN流场重建/experiments/chapter2_feasibility_20261207'))
sys.path.insert(0, str(ROOT / 'legacy/七参数_PDE_PINN尝试'))
sys.path.insert(0, str(PARAM_DIR))

from case_solver import CaseSolver
from common import naca_airfoil_points
from common_pde import make_grid
from generate_samples import geometry_area, solve as solve_fixed_power
from representative_cases import boundary_ids

PARAM_COLUMNS = ('Ta', 'Twa', 'Tb', 'Ts', 'Tt', 'Tad', 'theta')
INPUT_CSV = PARAM_DIR / 'samples' / 'labels_7param_1000.csv'
TARGET_POWER = 1947.8273586036798
GRID_WIDTH = 320
GRID_HEIGHT = 96
BOUNDARY_TOLERANCE_M = 1.2e-5


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    temporary.replace(path)


def read_designs(path):
    with path.open(newline='', encoding='utf-8-sig') as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 1000:
        raise ValueError(f'历史设计表预期1000行，实际{len(rows)}行')
    ids = [int(row['case_id']) for row in rows]
    if len(set(ids)) != len(ids):
        raise ValueError('历史设计表case_id重复')
    result = []
    for row in rows:
        params = {name: float(row[name]) for name in PARAM_COLUMNS}
        if not np.isfinite(list(params.values())).all():
            raise ValueError(f"case_id={row['case_id']}参数包含非有限数")
        result.append({'case_id': int(row['case_id']), 'params': params,
                       'old_labels': {name: row[name] for name in ('Nu', 'f', 'delta_p', 'delta_T', 'Q_total')}})
    return result


def airfoil_polygons(params):
    base = naca_airfoil_points(params, chord=0.01, point_count=1001)
    pitch = (1.0 + params['Ts']) * 0.01
    polygons = []
    for row, y_factor in enumerate((-1, 0, 1)):
        stagger = params['Tad'] * 0.01 if row % 2 else 0.0
        for column in range(8):
            x_shift = column * pitch + stagger
            y_shift = y_factor * params['Tt'] * 0.01
            shifted = base + np.asarray([x_shift, y_shift])
            center = np.asarray([x_shift + 0.005, y_shift])
            angle = math.radians(params['theta'])
            rotation = np.asarray([[math.cos(angle), -math.sin(angle)],
                                   [math.sin(angle), math.cos(angle)]])
            # COMSOL 参数曲线采用标准正角逆时针旋转，掩膜必须使用相同变换。
            polygons.append((shifted - center) @ rotation.T + center)
    return polygons


def geometry_mask(x, y, params):
    xx, yy = x.reshape(GRID_HEIGHT, GRID_WIDTH), y.reshape(GRID_HEIGHT, GRID_WIDTH)
    solid = np.zeros(xx.shape, dtype=bool)
    for polygon in airfoil_polygons(params):
        x0, y0 = polygon.min(axis=0)
        x1, y1 = polygon.max(axis=0)
        col0 = max(0, int(np.searchsorted(xx[0], x0, side='left')) - 1)
        col1 = min(GRID_WIDTH, int(np.searchsorted(xx[0], x1, side='right')) + 1)
        row0 = max(0, int(np.searchsorted(yy[:, 0], y0, side='left')) - 1)
        row1 = min(GRID_HEIGHT, int(np.searchsorted(yy[:, 0], y1, side='right')) + 1)
        local_x, local_y = xx[row0:row1, col0:col1], yy[row0:row1, col0:col1]
        inside = np.zeros(local_x.shape, dtype=bool)
        on_boundary = np.zeros(local_x.shape, dtype=bool)
        previous = polygon[-1]
        for current in polygon:
            crosses = (previous[1] > local_y) != (current[1] > local_y)
            intersection = (current[0] - previous[0]) * (local_y - previous[1]) / (current[1] - previous[1] + 1e-30) + previous[0]
            inside ^= crosses & (local_x < intersection)
            edge = current - previous
            edge_length_squared = float(np.dot(edge, edge))
            if edge_length_squared > 0:
                relative = np.stack([local_x - previous[0], local_y - previous[1]], axis=-1)
                projection = np.clip(np.sum(relative * edge, axis=-1) / edge_length_squared, 0.0, 1.0)
                closest_x = previous[0] + projection * edge[0]
                closest_y = previous[1] + projection * edge[1]
                distance_squared = (local_x - closest_x) ** 2 + (local_y - closest_y) ** 2
                on_boundary |= distance_squared <= BOUNDARY_TOLERANCE_M ** 2
            previous = current
        solid[row0:row1, col0:col1] |= inside | on_boundary
    return solid


def sample_pvt(solver, params):
    x, y = make_grid(params['Ta'], params['Tb'], params['Ts'], params['Tt'],
                     params['Tad'], params['theta'], nx=GRID_WIDTH, ny=GRID_HEIGHT)
    xx, yy = x.reshape(GRID_HEIGHT, GRID_WIDTH), y.reshape(GRID_HEIGHT, GRID_WIDTH)
    # 避免在计算域边界的求值容差带内插值未定义；仅将最外层采样点内移。
    dx = float(xx[0, -1] - xx[0, 0]) * 1e-4
    dy = float(yy[-1, 0] - yy[0, 0]) * 1e-4
    xx[:, 0] += dx
    xx[:, -1] -= dx
    yy[0, :] += dy
    yy[-1, :] -= dy
    x, y = xx.ravel(), yy.ravel()
    solid = geometry_mask(x, y, params)
    datasets = solver.java.result().dataset()
    point_tag = 'corrected_1000_points'
    point_set = datasets.create(point_tag, 'CutPoint2D')
    point_set.set('data', 'dset1')
    array = jpype.JArray(jpype.JDouble)
    point_set.set('pointx', array(x.astype(np.float64).tolist()))
    point_set.set('pointy', array(y.astype(np.float64).tolist()))
    numericals = solver.java.result().numerical()
    values = {}
    try:
        for name in ('p', 'u', 'v', 'T'):
            tag = 'corrected_1000_' + name
            node = numericals.create(tag, 'EvalPoint')
            node.set('data', point_tag)
            node.set('expr', name)
            data = np.asarray(node.computeResult()[0][0], dtype=np.float64).copy()
            if data.size != x.size:
                raise ValueError(f'{name}插值点数={data.size}，预期{x.size}')
            invalid = ~np.isfinite(data)
            if name == 'T' and invalid.any():
                raise ValueError('温度场存在非有限值')
            if name != 'T' and np.any(invalid.reshape(solid.shape) & ~solid):
                bad = np.argwhere(invalid.reshape(solid.shape) & ~solid)
                locations = [(float(x[row * GRID_WIDTH + col]), float(y[row * GRID_WIDTH + col]))
                             for row, col in bad[:8]]
                rows, counts = np.unique(bad[:, 0], return_counts=True)
                row_counts = list(zip(rows.tolist(), counts.tolist()))
                bad_y = [float(y[int(row) * GRID_WIDTH]) for row in rows]
                raise ValueError(f'{name}在几何空气域有{len(bad)}个非有限采样点；'
                                 f'网格y范围=({float(yy[0,0])},{float(yy[-1,0])})，'
                                 f'异常行及数量={row_counts}，对应y={bad_y}，前8个坐标={locations}')
            data[solid.ravel()] = 0.0 if name != 'T' else data[solid.ravel()]
            values[name] = data.astype(np.float32).reshape(solid.shape)
    finally:
        for name in ('p', 'u', 'v', 'T'):
            tag = 'corrected_1000_' + name
            if tag in list(numericals.tags()):
                numericals.remove(tag)
        datasets.remove(point_tag)
    speed = np.hypot(values['u'], values['v']).astype(np.float32)
    pvt = np.stack([values['p'], speed, values['T']]).astype(np.float32)
    if not np.isfinite(pvt).all():
        raise ValueError('PVT数组含非有限值')
    return pvt, solid.astype(np.uint8), x.reshape(solid.shape), y.reshape(solid.shape)


def process_case(solver, row, output, reference_power):
    case_id, params = row['case_id'], row['params']
    started = time.perf_counter()
    metrics = solve_fixed_power(solver, params, reference_power)
    pvt, solid, x, y = sample_pvt(solver, params)
    np.savez_compressed(output / f'case_{case_id}_full.npz', fields=pvt, domain=solid, x=x, y=y)
    legacy_keys = ('Nu_label', 'f_label', 'score_label', 'legacy_Tin_K')
    legacy_values = {key: metrics[key] for key in legacy_keys}
    corrected = {key: value for key, value in metrics.items() if key not in legacy_keys}
    result = {'case_id': case_id, 'params': params, 'old_labels': row['old_labels'],
              'legacy_solver_values': legacy_values, 'corrected': corrected,
              'field_shape': list(pvt.shape),
              'solid_fraction': float(solid.mean()), 'elapsed_seconds': time.perf_counter() - started}
    write_json(output / f'case_{case_id}.json', result)
    print(f"case_id={case_id} 完成 {result['elapsed_seconds']:.1f}s", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, default=INPUT_CSV)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--start', type=int, default=0, help='按历史CSV行序的起始位置')
    parser.add_argument('--stop', type=int, default=1000, help='按历史CSV行序的结束位置，不含')
    args = parser.parse_args()
    designs = read_designs(args.input)
    if not 0 <= args.start < args.stop <= len(designs):
        parser.error('起止范围超出历史样本行数')
    args.output.mkdir(parents=True, exist_ok=False)
    manifest_path = args.output / f'run_{args.start:04d}_{args.stop:04d}.json'
    manifest = {'status': 'starting', 'input_csv': str(args.input), 'input_sha256': sha256(args.input),
                'script_sha256': sha256(Path(__file__)), 'start': args.start, 'stop': args.stop,
                'row_count': args.stop - args.start, 'target_power_W_per_m': TARGET_POWER,
                'field_shape': [3, GRID_HEIGHT, GRID_WIDTH], 'grid': '各参数几何包络内归一规则网格',
                'geometry_mask': '按COMSOL正角逆时针旋转方程；曲线1001点离散，轮廓边界容差1.2e-5 m',
                'outer_grid_inset_fraction': 1e-4,
                'mesh': 'CaseSolver模板hauto=4；当前二维网格敏感性未通过'}
    write_json(manifest_path, manifest)
    started = time.perf_counter()
    solver = CaseSolver((30.36612319946, 0.09299600124359))
    manifest.update(status='running', comsol_startup_seconds=solver.startup_seconds)
    write_json(manifest_path, manifest)
    try:
        for row in designs[args.start:args.stop]:
            process_case(solver, row, args.output, TARGET_POWER)
        manifest['status'] = 'complete'
    except Exception as error:
        manifest.update(status='failed', error=repr(error), traceback=traceback.format_exc())
        raise
    finally:
        solver.close()
        manifest['elapsed_seconds'] = time.perf_counter() - started
        write_json(manifest_path, manifest)


if __name__ == '__main__':
    main()
