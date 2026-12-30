"""三维结构迁移与安全派发：全部使用参数、轻量假模型和模拟子进程。"""
import importlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from unittest.mock import Mock, patch, call

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/"comsol_3d_airfoil_radiator"
sys.path[:0]=[str(ROOT/"src"),str(BASE)]
from airfoil_cfd.cfd3d import hybrid_model, hybrid_geometry, hybrid_physics, parameterized_runner, workflow
from airfoil_cfd.cfd3d.hybrid_config import DEFAULT_PARAMS


class ThreeDMigrationTests(unittest.TestCase):
    def test_legacy_modules_share_implementation(self):
        for old, current in (("26_分区热点空气散热器建模",hybrid_model),
                             ("32_parameterized_batch_runner",parameterized_runner)):
            self.assertIs(importlib.import_module(old),current)
        self.assertEqual(hybrid_model.ROOT,BASE)
        self.assertEqual(hybrid_model.CONFIG_PATH,BASE/"generated_hybrid_hotspot_air_heat_sink"/"hybrid_hotspot_config.json")
        self.assertEqual(parameterized_runner.BUILDER,BASE/"26_分区热点空气散热器建模.py")
        self.assertIs(hybrid_model._configure_full_physics,hybrid_physics._configure_full_physics)
        self.assertIs(hybrid_model._scaled_airfoil_points,hybrid_geometry._scaled_airfoil_points)

    def test_pure_geometry_keeps_legacy_point_counts_and_units(self):
        xs,zs=hybrid_geometry._scaled_airfoil_points(DEFAULT_PARAMS,.000084,-.001,0)
        self.assertEqual(len(xs),30)
        self.assertEqual(len(zs),30)
        self.assertTrue(all(q.endswith("[m]") for q in xs+zs))
        self.assertEqual(hybrid_geometry._scale({}),.07)
        self.assertEqual(hybrid_geometry._array_rows({}),3)
        self.assertEqual(hybrid_geometry._array_columns({}),8)
        # Gmsh版是历史另一套毫米折线，不能用26号算法替换。
        pts=hybrid_geometry.airfoil_points(DEFAULT_PARAMS,.084,-1.,0.)
        self.assertEqual(len(pts),24)
        self.assertTrue(all(isinstance(a,float) and isinstance(b,float) for a,b in pts))
        self.assertNotEqual(float(xs[0].split("[")[0])*1000,pts[0][0])

    def test_physics_defaults_and_explicit_custom_input_on_fake_api(self):
        m,c,g,j=Mock(),Mock(),Mock(),Mock()
        g.getNDomains.return_value=3
        c.pair.return_value.tags.return_value=[]
        def boxes(comp,jpype,name,dimension,bounds,condition):
            return {"air_probe":[1],"chip_box":[3],"sel_inlet":[5],"sel_outlet":[10]}[name]
        with patch.object(hybrid_physics,"_box_selection",side_effect=boxes),              patch.object(hybrid_physics,"_explicit_selection") as explicit:
            r=hybrid_physics._configure_full_physics(m,c,g,j,"medium")
            self.assertEqual(r["mesh_hauto"],8)
            self.assertEqual(r["solver_sequence"],"sol1/st1-v1-s1/fc1")
            self.assertFalse(r["thermal_only"])
            self.assertEqual(r["inlet_boundaries"],[5])
            self.assertEqual(r["outlet_boundaries"],[10])
            self.assertEqual(r["fluid_domains"],[1])
            self.assertEqual(r["chip_domains"],[3])
            m.java.param.return_value.set.assert_has_calls(
                [call("T_in","293.15[K]"),call("U0","0.05[m/s]"),call("P0","1.0[W]")])
            c.mesh.return_value.create.return_value.run.assert_called_once_with()
            self.assertEqual(explicit.call_count,4)
            self.assertFalse(any("runAll" in str(v) for v in m.mock_calls))
            r2=hybrid_physics._configure_full_physics(m,c,g,j,"fine",True,"auto",
                       {"physics":{"inlet_temperature_K":300,"inlet_velocity_m_per_s":2,"chip_power_W":3}})
            self.assertEqual(r2["mesh_hauto"],7)
            self.assertTrue(r2["thermal_only"])
            self.assertEqual(r2["solver_sequence"],"COMSOL_auto_sequence")
            m.java.param.return_value.set.assert_has_calls(
                [call("T_in","300.0[K]"),call("U0","2.0[m/s]"),call("P0","3.0[W]")])

    def test_plan_without_subprocess_no_version_substitution(self):
        for arguments in (["plan"],["legacy","model","--runtime","6.3","--","--full-physics"],
                          ["legacy","metrics","--runtime","6.3","--","--help"]):
            with patch.object(workflow.subprocess,"run") as run, redirect_stdout(StringIO()) as out:
                self.assertEqual(workflow.main(arguments),0)
                result=json.loads(out.getvalue())
                run.assert_not_called()
                if isinstance(result,dict):
                    self.assertTrue(result["entry_exists"])
                if arguments[:2]==["legacy","metrics"]:
                    self.assertEqual(result["command"][-2:],["--legacy-version","6.3"])
        with patch.object(workflow.subprocess,"run") as run, redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit):
                workflow.main(["legacy","model","--runtime","2027","--execute","--","--full-physics"])
            run.assert_not_called()

    def test_explicit_dispatch_preserves_child_exit_code(self):
        with patch.object(workflow.subprocess,"run",return_value=Mock(returncode=7)) as run:
            code=workflow.main(["legacy","runner","--execute","--","--mode","validation"])
            self.assertEqual(code,7)
            command=run.call_args.args[0]
            self.assertEqual(command[-2:],["--mode","validation"])
            self.assertEqual(Path(command[2]),parameterized_runner.ROOT/"32_parameterized_batch_runner.py")
            self.assertEqual(run.call_args.kwargs["cwd"],str(ROOT))

if __name__=="__main__": unittest.main()
