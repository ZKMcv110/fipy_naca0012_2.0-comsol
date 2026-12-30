"""Offline parity checks for historical 3D parameter runner configuration only."""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from airfoil_cfd.cfd3d.hybrid_config import DEFAULT_PARAMS, validate, custom_config

LEGACY=ROOT/"comsol_3d_airfoil_radiator"/"32_parameterized_batch_runner.py"
spec=importlib.util.spec_from_file_location("legacy_32_config",LEGACY)
runner=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=runner
spec.loader.exec_module(runner)
runner=sys.modules[spec.name]

class HybridConfigTests(unittest.TestCase):
    def test_exact_default_and_shared_validate(self):
        self.assertEqual(DEFAULT_PARAMS,{"Ta":0.0, "Twa":0.6, "Tb":0.15, "Ts":1.5,
                         "Tt":0.960919, "Tad":1.0, "theta":-2.224429})
        self.assertIs(runner.DEFAULT_PARAMS,DEFAULT_PARAMS)
        self.assertIs(runner.validate,validate)
        self.assertIsNone(validate(DEFAULT_PARAMS,3,8,.07))
        self.assertIsNone(validate(dict(DEFAULT_PARAMS,other=23),3,8,.07))

    def test_preflight_errors_preserved(self):
        for params, rows, cols, scale, expected in (
              ({k:v for k,v in DEFAULT_PARAMS.items() if k!="Ta"},3,8,.07,"缺少翼型参数: ['Ta']"),
              (DEFAULT_PARAMS,0,8,.07,"阵列行列数必须为正整数"),
              (DEFAULT_PARAMS,3,0,.07,"阵列行列数必须为正整数"),
              (DEFAULT_PARAMS,3,8,0,"缩放因子必须大于 0"),
              (DEFAULT_PARAMS,3,100,.07,"翼型阵列长度 .* m 超出中心热点区 0.0025 m"),
              (DEFAULT_PARAMS,1,1,.09,"翼型高度 0.00072 m 超出中心区域可用高度 0.0007 m")):
            with self.subTest(expected=expected):
                # match literal list brackets separately from regex.
                if expected.startswith("缺少"):
                    with self.assertRaises(ValueError) as exc: validate(params,rows,cols,scale)
                    self.assertEqual(str(exc.exception),expected)
                else:
                    with self.assertRaisesRegex(ValueError,expected): validate(params,rows,cols,scale)

    def test_config_fields_and_file_output_preserved(self):
        base={"untouched":{"source":"fixture"}, "physics":{"old":"replace"}, "other":41}
        expected={"untouched":{"source":"fixture"},"other":41,
                  "custom_params":dict(DEFAULT_PARAMS,_array_rows=3,_array_columns=8,_scale_factor=.07),
                  "physics":{"inlet_temperature_K":293.15,"inlet_velocity_m_per_s":.05,"chip_power_W":1},
                  "custom_request":{"params":DEFAULT_PARAMS,"rows":3,"columns":8,"scale_factor":.07}}
        self.assertEqual(custom_config(base,DEFAULT_PARAMS,3,8,.07,293.15,.05,1),expected)
        self.assertEqual(base["physics"],{"old":"replace"})
        with tempfile.TemporaryDirectory() as td:
            temp=Path(td);source=temp/"base.json"
            source.write_text(json.dumps(base),encoding="utf8")
            args=argparse.Namespace(**DEFAULT_PARAMS,rows=3,columns=8,scale=.07,
              inlet_temperature=293.15,inlet_velocity=.05,power=1,name="unit_fixture")
            with patch.object(runner,"BASE_CONFIG",source), patch.object(runner,"OUT_ROOT",temp), patch.object(runner.subprocess,"run") as launch:
                result=runner.make_config(args)
                launch.assert_not_called()
                self.assertEqual(result,temp/"custom_cases"/"unit_fixture"/"custom_config.json")
                self.assertEqual(json.loads(result.read_text(encoding="utf8")),expected)
                self.assertEqual(json.loads(source.read_text(encoding="utf8")),base)
                args.rows=0
                with self.assertRaises(ValueError):
                    runner.make_config(args)
                self.assertEqual(json.loads(result.read_text(encoding="utf8")),expected)

    def test_validation_cli_still_read_only_and_old_defaults(self):
        printed=StringIO()
        with patch.object(sys,"argv",[str(LEGACY),"--mode","validation"]), patch.object(runner.subprocess,"run") as launch, patch.object(runner,"make_config") as make, redirect_stdout(printed):
            runner.main()
            launch.assert_not_called()
            make.assert_not_called()
            result=json.loads(printed.getvalue())
            self.assertEqual(result["cases"],6)
            self.assertEqual(result["report"],str(runner.OUT_ROOT/"reports"/"three_d_validation_report_2026-09-23.md"))
        self.assertEqual(runner.BUILDER,LEGACY.parent/"26_分区热点空气散热器建模.py")

if __name__=="__main__": unittest.main()
