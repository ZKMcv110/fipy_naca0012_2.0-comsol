"""项目健康检查的离线回归测试。"""
from pathlib import Path
import runpy
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CHECK = runpy.run_path(str(ROOT / "tools" / "project_healthcheck.py"))["check_document_links"]


class ProjectHealthcheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve() / "project"
        self.root.mkdir()
        (self.root / "docs").mkdir()

    def check(self, text, source_only=False):
        (self.root / "docs" / "demo.md").write_text(text, encoding="utf-8")
        return CHECK(self.root, ("docs/demo.md",), source_only)

    def test_existing_escaped_and_anchor_links(self):
        (self.root / "hello world.txt").touch()
        self.assertEqual(self.check("[x](../hello%20world.txt#tag)\n[here](#anchor)\n[web](https://example.org)"), (1, 0, []))

    def test_reports_missing_and_outside_project(self):
        checked, deferred, errors = self.check("[missing](none.md)\n[escape](../../outside.md)")
        self.assertEqual((checked, deferred), (1, 0))
        self.assertEqual(len(errors), 2)
        self.assertIn("docs/demo.md:1", errors[0])
        self.assertIn("docs/demo.md:2", errors[1])

    def test_reports_machine_local_link(self):
        self.assertEqual(len(self.check("[local](C:/tmp/file.txt)")[2]), 1)

    def test_source_only_does_not_require_saved_experiment(self):
        self.assertEqual(self.check("[results](../outputs/case.csv)", True), (0, 1, []))
        self.assertEqual(len(self.check("[results](../outputs/case.csv)")[2]), 1)

    def test_missing_document_is_an_error(self):
        self.assertEqual(len(CHECK(self.root, ("docs/missing.md",))[2]), 1)


if __name__ == "__main__":
    unittest.main()
