"""实际目录归并回归：不读取权重、不会求解和训练。"""
from pathlib import Path
import ast
import hashlib
import json
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from airfoil_cfd.paths import resolve_input_path
from airfoil_cfd.project import relocations

MOVED={
    "归档":"legacy/归档","旧六参数流程":"legacy/旧六参数流程","七参数_PDE_PINN尝试":"legacy/七参数_PDE_PINN尝试",
    "参考文献资料":"thesis/参考文献资料","consol_cfddata":"data/raw/consol_cfddata","csv_data":"data/raw/csv_data",
    "工具脚本":"tools/工具脚本"
}


class PhysicalConsolidationTests(unittest.TestCase):
    def test_no_old_root_junctions_or_data_loss(self):
        for old,new in MOVED.items():
            self.assertFalse((ROOT/old).exists(),old)
            self.assertTrue((ROOT/new).is_dir(),new)
            self.assertEqual(relocations.resolve_path(old,ROOT),ROOT/new)
        raw=ROOT/MOVED["consol_cfddata"]
        self.assertEqual(len(list(raw.glob("*/model.mph")))+len(list(raw.glob("*/*/model.mph"))),500)
        self.assertTrue((raw/"labels.csv").is_file())
        pde=ROOT/MOVED["七参数_PDE_PINN尝试"]
        for d in ("field_data","field_data_320x96"):
            self.assertEqual(len(list((pde/d).glob("*.npz"))),1000)

    def test_explicit_field_inputs_from_old_paths(self):
        old=ROOT/"七参数_PDE_PINN尝试/field_data_320x96"
        new=ROOT/"legacy/七参数_PDE_PINN尝试/field_data_320x96"
        self.assertEqual(resolve_input_path(old),new)
        self.assertEqual(resolve_input_path("七参数_PDE_PINN尝试/field_data_320x96"),new)
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(resolve_input_path(d),Path(d))

    def test_deliberate_path_edits_compile_and_provenance(self):
        obj=json.loads((ROOT/"configs/relocation_source_edits.json").read_text(encoding="utf8"))
        for e in obj["entries"]:
            f=ROOT/e["path"]
            # Future intentional code edits are allowed, but all migrated Python remains syntactically valid.
            if f.suffix==".py":
                ast.parse(f.read_text(encoding="utf-8-sig"),filename=str(f))
        all_records=[r for e in relocations.entries(ROOT) for r in e["files"] if "current_sha256" in r]
        self.assertGreater(len(all_records),0)
        self.assertTrue(all(r["sha256"] and r["current_sha256"] and r["post_move_change"] for r in all_records))

    def test_metadata_mode_never_replaces_real_sha_verification(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"fixture.bin";p.write_bytes(b"test")
            st=p.stat()
            record={"bytes":4,"mtime_utc_ticks":st.st_mtime_ns//100+621355968000000000,
                    "sha256":hashlib.sha256(b"test").hexdigest()}
            self.assertTrue(relocations._record_ok(p,record,deep=True))
            p.write_bytes(b"fake")
            self.assertFalse(relocations._record_ok(p,record,deep=True))


if __name__=="__main__":
    unittest.main()
