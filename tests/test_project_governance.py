"""统一项目入口、目录迁移以及源指纹的离线验收。"""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from airfoil_cfd.project import layout, integrity, relocations


class GovernanceTests(unittest.TestCase):
    def test_real_migrations_and_sources(self):
        rows = layout.inventory(ROOT)
        moved = {r["name"]:r for r in rows if r["disposition"]=="relocated"}
        self.assertTrue({"论文图表交付", ".archify_cfd_demo.html"} <= set(moved))
        self.assertTrue(all(r["status"]=="relocated" for r in moved.values()))
        self.assertTrue(all(r["ok"] for r in relocations.verify(ROOT,deep=False)))
        p = relocations.resolve_path("论文图表交付/comsol_native_comparisons_20260710/3d_temperature_comparison.png",ROOT)
        self.assertEqual(p, ROOT/"thesis/deliverables/论文图表交付/comsol_native_comparisons_20260710/3d_temperature_comparison.png")
        self.assertEqual(relocations.resolve_path(".archify_cfd_demo.html",ROOT), ROOT/"docs/assets/.archify_cfd_demo.html")
        self.assertNotIn(".env",integrity.fingerprint(ROOT)["files"])

    def test_unknown_layout_detected(self):
        with tempfile.TemporaryDirectory(prefix="治理_") as tmp:
            root=Path(tmp); (root/"configs").mkdir(); (root/"untracked").mkdir()
            obj={"schema":1,"entries":[{"name":"configs","kind":"directory","disposition":"canonical","owner":"test","target":"configs","reason":"fixture"}]}
            (root/layout.MANIFEST).write_text(json.dumps(obj),encoding="utf8")
            self.assertEqual([r["name"] for r in layout.blockers(layout.inventory(root))],["untracked"])
            obj["entries"].append(dict(obj["entries"][0]))
            (root/layout.MANIFEST).write_text(json.dumps(obj),encoding="utf8")
            with self.assertRaises(ValueError):
                layout.inventory(root)

    def test_mapping_cannot_escape_and_duplicate_rejected(self):
        with tempfile.TemporaryDirectory(prefix="迁移_") as tmp:
            root=Path(tmp); (root/"configs").mkdir();(root/"new").mkdir()
            dest=root/"new"/"file.txt";dest.write_bytes(b"original")
            obj={"schema":1,"entries":[{"old":"old.txt","new":"new/file.txt","kind":"file","status":"verified","files":[
                {"relative":".","bytes":8,"sha256":hashlib.sha256(b"original").hexdigest()}]}]}
            (root/relocations.MANIFEST).write_text(json.dumps(obj),encoding="utf8")
            self.assertEqual(relocations.resolve_path("old.txt",root),dest)
            for bad in ("../escape","C:/escape","/escape","old.txt/sub"):
                with self.assertRaises(ValueError):
                    relocations.resolve_path(bad,root)
            self.assertTrue(relocations.verify(root)[0]["ok"])
            dest.write_bytes(b"changed")
            self.assertFalse(relocations.verify(root)[0]["ok"])
            (root/"old.txt").touch()
            with self.assertRaises(ValueError):
                relocations.resolve_path("old.txt",root)

    def test_source_hash_excludes_assets_and_secret(self):
        with tempfile.TemporaryDirectory(prefix="源码_") as tmp:
            root=Path(tmp)
            for name in integrity.CONFIG_FILES:
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text("test",encoding="utf8")
            for name in ("src","workflows"):
                (root/name).mkdir();(root/name/"script.py").write_text("a=1",encoding="utf8")
            first=integrity.fingerprint(root)
            (root/".env").write_text("fixture",encoding="utf8")
            (root/"models"/"model.mph").write_bytes(b"fixture")
            self.assertEqual(first,integrity.fingerprint(root))
            (root/"src"/"script.py").write_text("a=2",encoding="utf8")
            self.assertNotEqual(first["sha256"],integrity.fingerprint(root)["sha256"])

    def test_new_and_legacy_cfd3d_entry_help(self):
        with tempfile.TemporaryDirectory(prefix="任意工作目录_") as tmp:
            for script,command in (("project.py","cases3d"),("comsol.py","cfd3d")):
                p=subprocess.run([sys.executable,"-X","utf8","-B",str(ROOT/"workflows"/script),command,"--help"],
                                 cwd=tmp,capture_output=True,text=True,encoding="utf8",timeout=20)
                self.assertEqual(p.returncode,0,p.stderr)
                self.assertIn("plan",p.stdout)
            self.assertEqual(list(Path(tmp).iterdir()),[])


if __name__=="__main__":
    unittest.main()
