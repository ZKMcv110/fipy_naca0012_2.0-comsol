"""正式 src 布局、历史入口兼容与离线路径回归。"""
from pathlib import Path
import importlib
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))

from airfoil_cfd import paths
from airfoil_cfd.cfd2d import case_workflow
from airfoil_cfd.runtime import comsol_2027
from airfoil_cfd.validation import core_benchmark


class ProjectLayoutTest(unittest.TestCase):
    def test_legacy_imports_share_real_modules(self):
        for old, new in [
            ("comsol_2027_runtime", comsol_2027),
            ("cfd_case_workflow", case_workflow),
            ("comsol_core_benchmark", core_benchmark),
        ]:
            self.assertIs(importlib.import_module(old), new)
            self.assertIs(importlib.import_module("tools." + old), new)
            self.assertTrue(Path(new.__file__).is_relative_to(ROOT / "src"))
        self.assertIs(case_workflow.runtime, comsol_2027)
        self.assertIs(core_benchmark.w, case_workflow)

    def test_project_root_markers_and_explicit_override(self):
        self.assertEqual(paths.project_root(), ROOT)
        self.assertEqual(paths.project_root(ROOT), ROOT)
        with patch.dict(os.environ, {paths.ROOT_ENV: "relative"}):
            with self.assertRaises(ValueError):
                paths.project_root()
        with tempfile.TemporaryDirectory(prefix="工程目录_") as d:
            with self.assertRaises(FileNotFoundError):
                paths.project_root(d)

    def test_config_and_canonical_recipe(self):
        old = case_workflow.load(ROOT / "tools" / "cfd_case_example.json")
        current = case_workflow.load(ROOT / "configs" / "cfd2d_baseline.json")
        self.assertEqual(list(map(case_workflow.normal, old)), list(map(case_workflow.normal, current)))
        sources = case_workflow.recipe_source_hashes()
        self.assertEqual(sources["cfd2d/case_workflow.py"], case_workflow.digest(Path(case_workflow.__file__)))
        self.assertEqual(sources["runtime/comsol_2027.py"], case_workflow.digest(Path(comsol_2027.__file__)))
        self.assertEqual(sources["legacy/02a_worker.py"], case_workflow.digest(case_workflow.WORKER))
        self.assertEqual(case_workflow.ROOT, ROOT)

    def test_entrypoints_work_from_other_cwd_no_install(self):
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "src")
        with tempfile.TemporaryDirectory(prefix="其他工作目录_") as d:
            for args, expected in [
                ([str(ROOT/"tools"/"comsol_2027_runtime.py"), "--help"], "--probe-mph"),
                ([str(ROOT/"tools"/"cfd_case_workflow.py"), "--help"], "--execute"),
                ([str(ROOT/"tools"/"comsol_core_benchmark.py"), "--help"], "compare"),
                ([str(ROOT/"workflows"/"comsol.py"), "cases", "--help"], "--retry-failed"),
                (["-m", "airfoil_cfd.cfd2d.case_workflow", "--help"], "--status"),
            ]:
                proc = subprocess.run([sys.executable, "-X", "utf8", "-B", *args], cwd=d, env=env,
                                      capture_output=True, text=True, encoding="utf-8", timeout=20)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn(expected, proc.stdout)
            self.assertEqual(list(Path(d).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
