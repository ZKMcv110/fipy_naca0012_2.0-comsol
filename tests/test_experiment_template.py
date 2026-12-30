"""标准实验模板与安全创建入口；所有实际创建仅在临时目录。"""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from airfoil_cfd.project import experiments, integrity


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix="实验测试_")
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        target=self.root/experiments.TEMPLATE
        target.parent.mkdir(parents=True)
        shutil.copytree(ROOT/experiments.TEMPLATE,target)
        (self.root/experiments.RUNS).mkdir(parents=True)

    def test_plan_readonly_and_create(self):
        info,data,meta=experiments.plan("温度复核","20261229",self.root)
        self.assertFalse(Path(info["path"]).exists())
        self.assertEqual(list((self.root/experiments.RUNS).iterdir()),[])
        result=experiments.create("温度复核","20261229",self.root,"a"*64)
        dest=Path(result["path"])
        self.assertTrue(dest.is_dir())
        self.assertEqual(set(p.name for p in dest.iterdir()),{"README.md","metadata.json",*experiments.SECTIONS})
        self.assertTrue(all((dest/s/"README.md").is_file() for s in experiments.SECTIONS))
        saved=json.loads((dest/"metadata.json").read_text(encoding="utf8"))
        self.assertEqual(saved["experiment_id"],"温度复核_20261229")
        self.assertEqual(saved["source_sha256"],"a"*64)
        self.assertEqual(saved["status"],"已创建，未计算")
        self.assertIsNone(saved["actual_results"])
        self.assertFalse(saved["solver_started"])
        for rel,digest in saved["template_sha256"].items():
            self.assertEqual(hashlib.sha256(data[rel]).hexdigest(),digest)

    def test_no_overwrite_case_insensitive(self):
        first=experiments.create("Test","20261229",self.root)
        meta=Path(first["path"])/"metadata.json"
        before=meta.read_bytes()
        for name in ("Test","test"):
            with self.assertRaises(FileExistsError):
                experiments.create(name,"20261229",self.root)
        self.assertEqual(meta.read_bytes(),before)
        self.assertEqual(len(list((self.root/experiments.RUNS).iterdir())),1)

    def test_names_dates_and_path_safety(self):
        for name in ("", " x","x ", ".", "..", ".x","x.","../x","x/y","x\\y","C:foo","x?y","AUX.txt","CON","LPT²","x\n"):
            with self.assertRaises(ValueError,msg=repr(name)):
                experiments.plan(name,"20261229",self.root)
        for day in ("20260230","2026-12-29","2026122","20261301","00000000"):
            with self.assertRaises(ValueError,msg=day):
                experiments.plan("可用",day,self.root)
        self.assertEqual(list((self.root/experiments.RUNS).iterdir()),[])
        with patch.object(experiments,"is_reparse",side_effect=lambda p:p.name=="runs"):
            with self.assertRaises(ValueError):
                experiments.plan("安全","20261229",self.root)

    def test_missing_template_never_creates_run(self):
        (self.root/experiments.TEMPLATE/"03_计算结果/README.md").unlink()
        with self.assertRaises(ValueError):
            experiments.create("失败模板","20261229",self.root)
        self.assertEqual(list((self.root/experiments.RUNS).iterdir()),[])

    def test_real_cli_plan_no_repo_write(self):
        run=ROOT/experiments.RUNS
        before={x.name for x in run.iterdir()}
        registry=ROOT/"experiments/registry.json"
        original=registry.read_bytes()
        result=subprocess.run([sys.executable,"-X","utf8","-B",str(ROOT/"workflows/project.py"),"experiment-new",
                            "仅计划验收","--date","19000101","--plan"],cwd=ROOT,capture_output=True,text=True,encoding="utf8")
        self.assertEqual(result.returncode,0,result.stderr)
        data=json.loads(result.stdout)
        self.assertFalse(data["solver_started"])
        self.assertFalse(Path(data["path"]).exists())
        self.assertEqual({x.name for x in run.iterdir()},before)
        self.assertEqual(registry.read_bytes(),original)
        self.assertIn(experiments.TEMPLATE+"/metadata.template.json",integrity.CONFIG_FILES)


if __name__=="__main__":
    unittest.main()
