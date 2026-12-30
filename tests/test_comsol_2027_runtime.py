"""2027 运行时选择离线测试：不调用任何 COMSOL 程序。"""
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import comsol_2027_runtime as rt


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.bin = self.root / "bin" / "win64"
        self.bin.mkdir(parents=True)
        for name in rt.TOOLS:
            (self.bin / (name + ".exe")).touch()

    def test_explicit_wins(self):
        self.assertEqual(rt.root_for(self.root, environ={rt.ROOT_ENV: "bad"}, lookup=Mock(side_effect=AssertionError)), self.root)

    def test_env_and_registry(self):
        self.assertEqual(rt.root_for(environ={rt.ROOT_ENV: str(self.root)}), self.root)
        self.assertEqual(rt.root_for(environ={}, lookup=lambda: self.root), self.root)

    def test_invalid_explicit_does_not_fall_back(self):
        for root, error in [(self.root / "absent", FileNotFoundError), ("relative", ValueError)]:
            with self.subTest(root=root), self.assertRaises(error):
                rt.root_for(root, lookup=lambda: self.root)

    def test_install_version(self):
        report = rt.inspect_install(self.root, lambda _: (2027, 0, 0, 305))
        self.assertEqual(report["version"], "2027.0.0.305")
        self.assertEqual(Path(report["executables"]["comsolbatch"]), self.bin / "comsolbatch.exe")

    def test_wrong_release_and_mixed_build(self):
        for version in [lambda _: (6, 3, 0, 1), lambda p: (2027, 0, 0, 305 + (p.stem == "comsolbatch"))]:
            with self.assertRaises(ValueError):
                rt.inspect_install(self.root, version)

    def test_missing_batch(self):
        (self.bin / "comsolbatch.exe").unlink()
        with self.assertRaises(FileNotFoundError):
            rt.inspect_install(self.root, lambda _: (2027, 0, 0, 305))

    def test_backend_must_match_path_and_build(self):
        report = {"root": str(self.root), "version": "2027.0.0.305"}
        backend = dict(root=self.root, name="2027.0", major=2027, minor=0, patch=0, build=305)
        self.assertEqual(rt.select_backend(report, [backend]), "2027.0")
        for variants in [[], [dict(backend, root=self.root.parent)], [dict(backend, build=300)]]:
            with self.assertRaises(RuntimeError):
                rt.select_backend(report, variants)

    def test_explicit_backend_requires_local_jvm_and_both_jar_trees(self):
        report = rt.inspect_install(self.root, lambda _: (2027, 0, 0, 305))
        (self.bin / "comsol.ini").write_text("-vm\njvm.dll\n", encoding="utf-8")
        (self.bin / "jvm.dll").touch()
        with self.assertRaises(ValueError):
            rt.explicit_backend(report)
        for name in ("plugins", "apiplugins"):
            (self.root / name).mkdir()
            (self.root / name / "example.jar").touch()
        backend = rt.explicit_backend(report)
        self.assertEqual(backend["name"], "2027.0")
        self.assertEqual(backend["jvm"], self.bin / "jvm.dll")
        self.assertEqual(backend["server"], [self.bin / "comsolmphserver.exe"])
        (self.bin / "comsol.ini").write_text("-vm\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            rt.explicit_backend(report)

    def test_fallback_restores_lookup_and_rejects_other_versions(self):
        import mph.discovery as discovery
        report = rt.inspect_install(self.root, lambda _: (2027, 0, 0, 305))
        backend = dict(name="2027.0", root=self.root, major=2027, minor=0, patch=0, build=305)
        original = discovery.backend
        with patch.object(discovery, "find_backends", return_value=[]), \
                patch.object(rt, "explicit_backend", return_value=backend), \
                patch("importlib.metadata.version", return_value="1.3.1"):
            with rt.project_backend(report) as selection:
                self.assertEqual(selection, ("2027.0", "project-explicit"))
                self.assertEqual(discovery.backend("2027.0"), backend)
                with self.assertRaises(LookupError):
                    discovery.backend("6.3")
            self.assertIs(original, discovery.backend)

    def test_mcp_command_requires_explicit_local_endpoint(self):
        report = rt.inspect_install(self.root, lambda _: (2027, 0, 0, 305))
        command = rt.mcp_command(report, 2036)
        self.assertEqual(command, [str(self.bin / "comsolmcpserver.exe"),
                                   "-host", "localhost", "-port", "2036"])
        self.assertEqual(rt.mcp_command(report, 2222)[-1], "2222")
        for port in (0, -1, 65536):
            with self.assertRaises(ValueError):
                rt.mcp_command(report, port)

    def test_path_is_restored_even_on_failure(self):
        with patch.dict(os.environ, {"PATH": "keep"}):
            with self.assertRaises(ZeroDivisionError), rt.scoped_path(self.root):
                self.assertEqual(os.environ["PATH"].split(os.pathsep)[0], str(self.bin))
                raise ZeroDivisionError
            self.assertEqual(os.environ["PATH"], "keep")


if __name__ == "__main__":
    unittest.main()
