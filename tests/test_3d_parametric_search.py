import sys
from importlib import import_module
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = ROOT / "comsol_3d_airfoil_radiator"
sys.path.insert(0, str(SCRIPT_DIR))

search = import_module("04_批量参数搜索")


class ParametricSearchNamingTest(unittest.TestCase):
    def test_case_name_uses_run_prefix_to_avoid_overwriting_old_models(self):
        self.assertEqual(
            search.case_name_for(3, "search_20260529_120000"),
            "search_20260529_120000_003",
        )


    def test_empty_case_prefix_is_rejected(self):
        with self.assertRaises(ValueError):
            search.case_name_for(1, "!!!")


if __name__ == "__main__":
    unittest.main()
