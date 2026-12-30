"""七参数二维几何迁移回归：旧入口兼容、几何约束与历史掩码字节。"""
from hashlib import sha256
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
LEGACY = ROOT / "七参数_几何掩码代理优化" / "common.py"
sys.path.insert(0, str(ROOT / "src"))

from airfoil_cfd.geometry.parameters import DEFAULT_BASELINE, PARAM_COLS, PARAM_RANGES, validate_param_row
from airfoil_cfd.geometry.airfoil import naca_airfoil_points, rotate_points, array_polygons
from airfoil_cfd.geometry.masks import render_mask, render_fixed_domain_mask


class GeometryMigrationTests(unittest.TestCase):
    def test_legacy_symbols_identity_and_root(self):
        spec = importlib.util.spec_from_file_location("_legacy_geometry_common", LEGACY)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.ROOT, LEGACY.parent)
        self.assertEqual(module.PROJECT_ROOT, ROOT)
        for name in ("DEFAULT_BASELINE", "PARAM_COLS", "PARAM_RANGES", "validate_param_row",
                     "naca_airfoil_points", "rotate_points", "array_polygons",
                     "render_mask", "render_fixed_domain_mask"):
            self.assertIs(getattr(module, name), globals()[name])

    def test_parameter_bounds_and_coordinate_invariants(self):
        for value in (0, 1):
            row = {name: bounds[value] for name, bounds in PARAM_RANGES.items()}
            self.assertEqual(validate_param_row(row), row)
            polys = array_polygons(row)
            self.assertEqual(len(polys), 24)
            self.assertTrue(all(p.shape == (200, 2) and np.isfinite(p).all() for p in polys))
        base = naca_airfoil_points(DEFAULT_BASELINE, chord=1.0)
        np.testing.assert_allclose(base[0], [0., 0.], atol=1e-15)
        np.testing.assert_allclose(base[100], [1., 0.], atol=1e-15)
        np.testing.assert_allclose(rotate_points(base, 0., (.5, 0.)), base, atol=1e-15)
        with self.assertRaises(KeyError):
            validate_param_row({})
        with self.assertRaises(ValueError):
            validate_param_row(dict(DEFAULT_BASELINE, theta=10.01))
        with self.assertRaises(ValueError):
            render_fixed_domain_mask(DEFAULT_BASELINE, bounds={"xmin":2,"xmax":1,"ymin":0,"ymax":1})

    def test_historical_mask_pixel_hashes(self):
        # 从迁移前原代码直接运行提取，覆盖基准与双边界、两种渲染算法。
        cases = [DEFAULT_BASELINE, {k:v[0] for k,v in PARAM_RANGES.items()},
                 {k:v[1] for k,v in PARAM_RANGES.items()}]
        expected = [
            ("17af8ca7bc7c11ba6a5e9eaa025397d5c00c5f97b53a4d68dab8912b1c91701e",
             "a40efb24805a2d7dc89977780e441a8399f8a2e269449d37326e2d7b6faf7e12"),
            ("238b48ed87ca0b5f53f1e7ff9c7a1b8f397c8ee03a43a29e69a9e70ae23c4245",
             "d64fa2547a870351ee90b434603394cafb36a773567d8d059713e0a6d9e6cc75"),
            ("0b2e16e7a168f4ba034b16a27a07b915777ad19a328caf35ecb54bd26c89bdd5",
             "c01968e26010adac6aa0da0d19c18cf0b26901278c5a2fd2d28a5b5f6928c3d3"),
        ]
        for case, pair in zip(cases, expected):
            for render, digest in zip((render_mask, render_fixed_domain_mask), pair):
                img = render(case, image_size=128)
                self.assertEqual(img.size, (128,128))
                self.assertEqual(img.mode, "L")
                self.assertEqual(set(img.tobytes()), {0,255})
                self.assertEqual(sha256(img.tobytes()).hexdigest(), digest)

    def test_png_export_creates_parent_without_changing_pixels(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nested" / "mask.png"
            img = render_fixed_domain_mask(DEFAULT_BASELINE, output_path=path, image_size=64)
            with Image.open(path) as saved:
                self.assertEqual(img.tobytes(), saved.tobytes())


if __name__ == "__main__":
    unittest.main()

