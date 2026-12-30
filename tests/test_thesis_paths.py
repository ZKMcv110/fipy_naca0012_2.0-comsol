"""用于图表脚本的路径配置回归测试。"""

import contextlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.thesis_paths import print_path_check, thesis_workdir


class ThesisPathsTest(unittest.TestCase):
    def setUp(self):
        self.scratch = TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name).resolve()
        self.legacy = self.root / "legacy"
        self.legacy.mkdir()

    def test_precedence_and_fallback(self):
        self.assertEqual(thesis_workdir(self.root, {"THESIS_WORKDIR": "new"}, self.legacy), self.root / "new")
        self.assertEqual(thesis_workdir(self.root, {}, self.legacy), self.legacy)
        self.assertEqual(thesis_workdir(self.root, {}, self.root / "absent"), self.root / "大论文初稿")

    def test_absolute_override(self):
        candidate = self.root / "absolute"
        self.assertEqual(thesis_workdir(self.root, {"THESIS_WORKDIR": str(candidate)}, self.legacy), candidate)

    def run_cli(self, script, arg):
        project = Path(__file__).resolve().parents[1]
        env = dict(os.environ, THESIS_WORKDIR=str(self.root))
        return subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(project / "tools" / script), arg],
            cwd=self.root, env=env, text=True, capture_output=True, encoding="utf-8", timeout=15,
        )

    def test_help_and_misspelled_flags_do_not_run_export(self):
        for script in ("complete_thesis_figures_tables.py", "export_thesis_figure_package.py"):
            with self.subTest(script=script):
                help_result = self.run_cli(script, "--help")
                self.assertEqual(help_result.returncode, 0, help_result.stderr)
                self.assertIn("--check-paths", help_result.stdout)
                typo = self.run_cli(script, "--check-path")
                self.assertEqual(typo.returncode, 2, typo.stderr)
                self.assertFalse(any(self.root.glob("论文*")))

    def test_complete_preflight_checks_saved_inputs(self):
        result = self.run_cli("complete_thesis_figures_tables.py", "--check-paths")
        self.assertEqual(result.returncode, 1, result.stderr)
        payload = json.loads(result.stdout)
        self.assertFalse(payload["inputs"]["thesis"]["exists"])
        self.assertIn("de_history", payload["inputs"])
        self.assertIn("summary_3d", payload["inputs"])
        self.assertFalse(Path(payload["output"]).exists())

    def test_preflight_does_not_create_output(self):
        output = self.root / "not-written"
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = print_path_check(self.root, output, {"missing": self.root / "no-input"})
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(buffer.getvalue())["ok"])
        self.assertFalse(output.exists())
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(print_path_check(self.root, output, {"existing": self.legacy}), 0)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
