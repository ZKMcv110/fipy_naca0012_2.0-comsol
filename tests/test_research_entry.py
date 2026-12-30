from pathlib import Path
import sys
import tempfile
import unittest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from airfoil_cfd.project.research import STEPS, prepare

class ResearchEntryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for _, script, *_ in STEPS.values():
            p = self.root / script.split(" ", 1)[0]
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("pass", encoding="utf8")
        self.run = self.root / "experiments/runs/fixture_20261230"
        self.run.mkdir(parents=True)
        (self.run / "metadata.json").write_text("{}", encoding="utf8")

    def test_all_real_plans_are_readonly(self):
        for stage in STEPS:
            result = prepare(ROOT, stage)
            self.assertEqual(result["mode"], "plan")
            self.assertFalse(result["solver_started"])
        self.assertIn("optimize_corrected_surrogate", prepare(ROOT, "optimize")["entry"])
        self.assertIn("verify_corrected_candidate", prepare(ROOT, "verify2d")["entry"])

    def test_explicit_new_outputs(self):
        out = self.run / "samples.csv"
        row = prepare(self.root, "sample", ["--output", str(out), "--num-samples", "2"], True)
        self.assertEqual(row["mode"], "execute")
        self.assertIn(str(out), row["command"])
        self.assertFalse(out.exists())
        for options in ([], ["--output", str(self.root / "outside.csv")],
                        ["--output", str(self.run / "bad.txt")],
                        ["--output", str(out), "--output", "x.csv"],
                        ["--out", str(out)]):
            with self.assertRaises(ValueError):
                prepare(self.root, "sample", options, True)
        out.touch()
        with self.assertRaises(ValueError):
            prepare(self.root, "sample", ["--output", str(out)], True)

    def test_explicit_model_input_and_solver_guard(self):
        dest = self.run / "new_result"
        with self.assertRaises(ValueError):
            prepare(self.root, "train", ["--output-dir", str(dest)], True)
        for step in ("cfd2d", "verify2d", "verify2d-2027", "cfd3d", "dataset-corrected"):
            with self.assertRaises(ValueError):
                prepare(self.root, step, (), True)

    def test_dataset_sidecar_and_prepare_paths(self):
        labels = self.root / "labels.csv"
        labels.touch()
        fields = self.root / "fields"
        fields.mkdir()
        out = self.run / "dataset.npz"
        (self.run / "dataset_summary.json").touch()
        with self.assertRaises(ValueError):
            prepare(self.root, "dataset", ["--labels", str(labels), "--field-dir", str(fields),
                                            "--output", str(out)], True)
        with self.assertRaises(ValueError):
            prepare(self.root, "prepare", ["--best", str(labels), "--output-dir", str(self.run / "out")], True)

