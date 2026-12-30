import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
import sys

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import cfd_case_workflow as w


class BatchTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.row = {k: 1 for k in w.PARAMS}
        self.spec = {"inputs": w.normal(self.row), "build": "fixture"}

    def write(self, where):
        # Offline contract fixture, not a solver or paper result.
        vals = {n: 1 for n in w.METRICS}
        (where / "worker.log").write_text("CFD_RESULT_DATA: " + ", ".join(f"{k}={v}" for k,v in vals.items()), encoding="utf8")
        (where / "model.mph").write_bytes(b"fixture-only")
        return 0

    def test_normal_fingerprint(self):
        self.assertEqual(w.normal(self.row), w.normal({k: float(v) for k,v in reversed(list(self.row.items()))}))
        f = lambda r: w.fingerprint(w.normal(r))
        self.assertNotEqual(f(self.row), f(dict(self.row, Q_heat=1)))
        self.assertNotEqual(f(self.row), f(dict(self.row, mesh_hauto=2)))

    def test_refuse_ambiguous_or_nonfinite(self):
        for row in [dict(self.row, Ta=True), dict(self.row, Ts=float("inf")), dict(self.row, unknown="x"),
                    dict(self.row, mesh_hauto=3.5), dict(self.row, Q_heat=0), {}]:
            with self.assertRaises(ValueError):
                w.normal(row)
        with self.assertRaises(ValueError):
            w.unique([("Ta", 1), ("Ta", 2)])

    def test_cache_only_after_revalidation(self):
        worker = Mock(side_effect=self.write)
        self.assertEqual(w.process(self.root,self.spec,worker),"new_verified_artifacts")
        self.assertEqual(w.process(self.root,self.spec,worker),"verified_cache")
        worker.assert_called_once()
        next(self.root.rglob("model.mph")).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed"):
            w.process(self.root,self.spec,worker)
        worker.assert_called_once()

    def test_failure_retry_new_directory(self):
        with self.assertRaisesRegex(ValueError, "exit code"):
            w.process(self.root,self.spec,lambda d:7)
        with self.assertRaisesRegex(RuntimeError,"duplicate"):
            w.process(self.root,self.spec,self.write)
        self.assertEqual(w.process(self.root,self.spec,self.write,retry=True),"new_verified_artifacts")
        case = self.root/w.fingerprint(self.spec)
        self.assertEqual(sum(x.is_dir() for x in case.iterdir()), 2)

    def test_active_job_not_relaunched(self):
        with self.assertRaises(KeyboardInterrupt):
            w.process(self.root,self.spec,Mock(side_effect=KeyboardInterrupt))
        with self.assertRaisesRegex(RuntimeError,"running"):
            w.process(self.root,self.spec,self.write,retry=True)
        with w.exclusive(self.root):
            with self.assertRaisesRegex(RuntimeError,"locked"):
                with w.exclusive(self.root):
                    pass

    def test_missing_nan_duplicate_result_never_accepted(self):
        self.write(self.root)
        p = self.root/"worker.log"
        original=p.read_text()
        for bad in [original.replace("Nu=1", "Nu=nan"),original+"\n"+original,"no result",original.replace("p_in=1","other=1")]:
            p.write_text(bad)
            with self.assertRaises(ValueError):
                w.evidence(self.root)
        p.write_text(original)
        (self.root/"model.mph").unlink()
        with self.assertRaisesRegex(ValueError,"artifact"):
            w.evidence(self.root)

    def test_cli_plan_no_job_or_output(self):
        manifest = self.root/"in.json"
        manifest.write_text(json.dumps([self.row]),encoding="utf8")
        out = self.root/"not-created"
        with patch.object(w.runtime,"root_for"), patch.object(w.runtime,"inspect_install",return_value={"version":"fixture"}), patch.object(w.importlib.metadata,"version",return_value="fixture"), patch.object(w.subprocess,"run") as sub:
            w.main([str(manifest),"--out",str(out)])
            sub.assert_not_called()
            self.assertFalse(out.exists())
            w.main([str(manifest),"--out",str(out),"--status"])
            sub.assert_not_called()
            self.assertFalse(out.exists())
            manifest.write_text(json.dumps([self.row,self.row]),encoding="utf8")
            with self.assertRaisesRegex(ValueError, "duplicate case"):
                w.main([str(manifest),"--execute","--out",str(out)])
            sub.assert_not_called()
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
