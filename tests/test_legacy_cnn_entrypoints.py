"""核对旧六参数兼容入口，不启动训练或预测。"""

import importlib.util
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "legacy/旧六参数流程" / "模型脚本"


class LegacyCNNEntrypointTests(unittest.TestCase):
    def test_model_wrapper_keeps_model_import(self):
        target = MODELS / "CNN_CBAM_GAP_模型定义.py"
        self.assertTrue(target.is_file())
        model_class = object()
        spec = SimpleNamespace(loader=Mock())
        module = SimpleNamespace(CFDFieldToPerformanceCNN=model_class)
        with patch.object(importlib.util, "spec_from_file_location", return_value=spec) as load:
            with patch.object(importlib.util, "module_from_spec", return_value=module):
                exported = runpy.run_path(str(ROOT / "cnnstep1.py"))
        load.assert_called_once_with("_cnn_cbam_gap_model", target)
        spec.loader.exec_module.assert_called_once_with(module)
        self.assertIs(exported["CFDFieldToPerformanceCNN"], model_class)

    def test_command_wrappers_keep_targets_and_arguments(self):
        run_wrapper = runpy.run_path
        for script, filename, args in (
            ("cnnstep2.py", "CNN_CBAM_训练.py", ["--help"]),
            ("cnnstep3.py", "CNN_CBAM_预测.py", ["--case-id", "1"]),
        ):
            with self.subTest(script=script):
                target = MODELS / filename
                self.assertTrue(target.is_file())

                def check_dispatch(path, *, run_name):
                    self.assertEqual(Path(path), target)
                    self.assertEqual(run_name, "__main__")
                    self.assertEqual(sys.path[0], str(MODELS))
                    self.assertEqual(sys.argv[1:], args)

                with patch.object(sys, "path", sys.path.copy()):
                    with patch.object(sys, "argv", [script, *args]):
                        with patch.object(runpy, "run_path", side_effect=check_dispatch) as dispatch:
                            run_wrapper(str(ROOT / script), run_name="__main__")
                            dispatch.assert_called_once()


if __name__ == "__main__":
    unittest.main()
