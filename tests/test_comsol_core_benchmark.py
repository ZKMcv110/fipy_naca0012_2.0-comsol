from copy import deepcopy
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import comsol_core_benchmark as b


class CoreBenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.plan = b.build_plan({"name":"fixture"}, {"profile":"offline test"})
        self.results = []
        for t in self.plan["trials"]:
            # Synthetic test fixture only: never a claimed observation.
            metrics = {k: 1.0 for k in b.TOLERANCES}
            metrics.update(mass_error_rel=0.001, energy_error_rel=0.001, mesh_quality_min=0.25)
            self.results.append({**t, "plan_id":self.plan["plan_id"], "recipe_sha256":self.plan["recipe_sha256"],
                            "environment":deepcopy(self.plan["environment"]), "exit_code":0,
                            "cached":False, "converged":True, "artifact_id": t["trial"], "evidence_ref":t["trial"]+".log",
                            "timing":{"wall_s":120/t["cores"],"cpu_tree_s":60,"peak_tree_working_set_mib":2048},
                            "metrics":metrics})

    def test_rotated_plan_fingerprint_and_data_gate(self):
        p=self.plan
        self.assertEqual([t["cores"] for t in p["trials"]], [6,8,12,8,12,6,12,6,8])
        s=b.compare(p,self.results)
        self.assertEqual(s["fastest_median_cores"],12)
        self.assertEqual(s["groups"][2]["median_speedup_vs_6"],2)
        self.assertFalse(s["independent_measurements_authenticated"])
        self.assertEqual(s["groups"][0]["max_mass_error_rel"],0.001)

    def test_reject_tampered_plan(self):
        self.plan["tolerances"]["f"]=[1,1]
        with self.assertRaisesRegex(ValueError,"plan altered"):
            b.compare(self.plan,self.results)

    def test_reject_incomparable_runs(self):
        for k,v in [("cached",True),("converged",False),("exit_code",1),("cores",12),
                    ("recipe_sha256","wrong"),("environment",{}),("repeat",True),
                    ("artifact_id",self.results[1]["artifact_id"]), ("evidence_ref",self.results[1]["evidence_ref"])]:
            data=deepcopy(self.results)
            data[0][k]=v
            with self.assertRaises(ValueError, msg=k):
                b.compare(self.plan,data)
        with self.assertRaises(ValueError):
            b.compare(self.plan,self.results[:-1])
        with self.assertRaises(ValueError):
            b.compare(self.plan,list(reversed(self.results)))

    def test_numeric_gates(self):
        for k,v in [("mesh",2),("f",1.1),("mass_error_rel",0.008),("energy_error_rel",float("nan")),("mesh_quality_min",0.0)]:
            data=deepcopy(self.results)
            data[0]["metrics"][k]=v
            with self.assertRaises(ValueError,msg=k):
                b.compare(self.plan,data)
        data=deepcopy(self.results)
        data[0]["timing"]["cpu_tree_s"]=-1
        with self.assertRaises(ValueError):
            b.compare(self.plan,data)
        data=deepcopy(self.results)
        data[0]["timing"].pop("peak_tree_working_set_mib")
        with self.assertRaises(ValueError):
            b.compare(self.plan,data)

    def test_cli_is_readonly_plan_compare(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            f=path/"cases.json"; f.write_text("[{}]",encoding="utf8")
            with patch.object(b,"actual_plan",return_value=self.plan), contextlib.redirect_stdout(io.StringIO()) as stream, patch.object(b.w.subprocess,"run") as run:
                b.main(["plan",str(f),"--host-profile","fixture"])
                self.assertEqual(json.loads(stream.getvalue()),self.plan)
                run.assert_not_called()
            plan=path/"plan.json"; plan.write_text(json.dumps(self.plan),encoding="utf8")
            results=path/"results.json"; results.write_text(json.dumps(self.results),encoding="utf8")
            with contextlib.redirect_stdout(io.StringIO()) as stream:
                b.main(["compare",str(plan),str(results)])
                self.assertEqual(json.loads(stream.getvalue())["fastest_median_cores"],12)


if __name__ == "__main__":
    unittest.main()
