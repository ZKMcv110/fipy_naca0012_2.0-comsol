"""Offline migration, alias and metadata-only registry contracts."""
import importlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
LEGACY = ROOT / "comsol_3d_airfoil_radiator"
sys.path[:0] = [str(LEGACY), str(ROOT / "src")]
from airfoil_cfd.postprocess import flow_metrics_si as metric, saved_flow_metrics as saved
from airfoil_cfd.postprocess import batch_all, batch_metrics
from airfoil_cfd.data_registry.__main__ import inspect_registries, _safe_path


class MigrationContract(unittest.TestCase):
    def test_shared_regular_module_identity_and_mock(self):
        for old, new in (("flow_metrics_si", metric), ("saved_flow_metrics", saved),
                         ("28_batch_postprocess_metrics", batch_metrics), ("29_batch_postprocess_all", batch_all)):
            self.assertIs(importlib.import_module(old), new)
        with patch("saved_flow_metrics.evaluate", return_value=123):
            self.assertEqual(saved.evaluate(), 123)
        with patch.object(importlib.import_module("28_batch_postprocess_metrics"), "process", return_value="patched"):
            self.assertEqual(batch_metrics.process(), "patched")

    def test_direct_file_loading_without_sys_modules_registration(self):
        for old, new in (("flow_metrics_si.py",metric),("saved_flow_metrics.py",saved),
                         ("28_batch_postprocess_metrics.py",batch_metrics),("29_batch_postprocess_all.py",batch_all)):
            spec=importlib.util.spec_from_file_location("direct_legacy_"+new.__name__,LEGACY/old)
            mod=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            key="hydraulic_thermal" if new is metric else ("process" if new is saved else "main")
            self.assertIs(getattr(mod,key),getattr(new,key))

    def test_cli_help_from_unrelated_workdir(self):
        self.assertEqual(batch_all.ROOT, LEGACY / "generated_hybrid_hotspot_air_heat_sink")
        env=os.environ.copy()
        env["PYTHONPATH"]=str(ROOT/"src")
        for old,new in (("28_batch_postprocess_metrics.py","batch_metrics"),
                        ("29_batch_postprocess_all.py","batch_all")):
            for cmd in ([str(LEGACY/old)], ["-m","airfoil_cfd.postprocess."+new]):
                q=subprocess.run([sys.executable,"-B",*cmd,"--help"],cwd=ROOT.parent,
                    env=env,capture_output=True,text=True,timeout=20)
                self.assertEqual(q.returncode,0,q.stderr)
                self.assertIn("--reference-profile",q.stdout)
                self.assertIn("--dataset",q.stdout)

    def test_registry_project_assets_present(self):
        records=inspect_registries(ROOT)
        self.assertGreaterEqual(len(records),28)
        self.assertEqual(len({r["id"] for r in records}),len(records))
        self.assertFalse([r for r in records if r["status"] in {"missing","wrong_type"} and r["location"]!="project"])
        # Some data are deliberately excluded from Git, so only metadata status
        # and correct path resolution are required on a clean clone.
        self.assertTrue(all(r["status"]=="external_root_required" for r in records if r["location"]!="project"))

    def test_registry_rejects_path_traversal(self):
        for rel in ("../escape","C:/absolute","/absolute","dir\\asset",""):
            with self.assertRaises(ValueError): _safe_path(ROOT,rel)

    def test_registry_distinguishes_missing_directory_and_wrong_type(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            for category in ("data","models","experiments"):
                d=root/category;d.mkdir()
                assets=[] if category!="data" else [
                    dict(id="real",path="real.csv",kind="file",stage="raw",source="fixture",location="project"),
                    dict(id="wrong",path="real.csv",kind="directory",stage="raw",source="fixture",location="project"),
                    dict(id="missing",path="absent",kind="file",stage="raw",source="fixture",location="project"),
                    dict(id="external",path="model.mph",kind="file",stage="raw",source="fixture",location="comsol2027_evidence")]
                (d/"registry.json").write_text(json.dumps(dict(schema_version=1,category=category,assets=assets)))
            (root/"real.csv").touch()
            x={r["id"]:r["status"] for r in inspect_registries(root)}
            self.assertEqual(x,{"real":"present","wrong":"wrong_type","missing":"missing","external":"external_root_required"})
            self.assertEqual({r["id"]:r["status"] for r in inspect_registries(root,root)}["external"],"missing")
            self.assertFalse((root/"absent").exists())


if __name__=="__main__": unittest.main()
