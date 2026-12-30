"""Offline fixture derived from Solve{Baseline,Candidate}Repair2027 stdout; no MPH, JVM or solve."""
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "comsol_3d_airfoil_radiator"))
from flow_metrics_si import hydraulic_thermal, outward_energy, same_flow_pec
import saved_flow_metrics as saved


class MetricTests(unittest.TestCase):
    # mdot, chip avg K, measured delta p Pa, outward energy W (native logs).
    rows = ((8.6399999678135e-5, 352.0020511137096, 1.2747095561778112, 0.9995781285248923),
            (8.639999485015878e-5, 335.4118537689166, 2.1179646413234092, 0.9998283817446051))

    def get(self, i=0, **overrides):
        m,t,p,_ = self.rows[i]
        # Constant-density test conversion, not a separately observed volume integral.
        kw = dict(p_in=p+17, p_out=17, q_in=m/1.2, mass_in=m, area=0.012*0.003,
                  dh=0.0048, length=0.012, heat_area=9e-6, k_ref=0.026,
                  power=1, t_in=293.15, t_chip=t)
        kw.update(overrides)
        return dict(hydraulic_thermal(**kw), power_W=kw["power"], t_in_K=kw["t_in"],
                    metrics_convention=saved.CONVENTION, thermal_reference_profile=saved.PROFILE)

    def test_real_pair(self):
        b,c = self.get(),self.get(1)
        self.assertAlmostEqual(b["bulk_velocity_m_s"],2.0,places=6)
        self.assertAlmostEqual(c["bulk_velocity_m_s"],2.0,places=6)
        self.assertAlmostEqual(b["thermal_resistance_K_per_W"],58.85205111370965)
        self.assertAlmostEqual(c["thermal_resistance_K_per_W"],42.26185376891664)
        self.assertAlmostEqual(b["f3D"],0.212451594,places=7)
        self.assertAlmostEqual(c["f3D"],0.352994149,places=7)
        self.assertAlmostEqual(same_flow_pec(c,b), (c["Nu3D"]/b["Nu3D"])/(c["f3D"]/b["f3D"])**(1/3))

    def test_energy_all_walls_net_minus_source(self):
        for row, expected in zip(self.rows,[4.2187147510774903e-4,1.7161825539491193e-4]):
            self.assertAlmostEqual(outward_energy(row[3],1)["energy_balance_error_relative"], expected)
        self.assertEqual(outward_energy(2,2)["energy_balance_residual_W"],0)

    def test_no_epsilon_or_nominal_velocity_fallback(self):
        for change in ({"q_in":0}, {"mass_in":-1}, {"power":0}, {"t_chip":293.15}, {"p_out":math.nan}):
            with self.assertRaises(ValueError): self.get(**change)
        self.assertEqual(self.get(power=2)["thermal_resistance_K_per_W"],self.get()["thermal_resistance_K_per_W"]/2)
        self.assertLess(self.get(p_out=100)["pressure_drop_Pa"],0)
        with self.assertRaises(ValueError): same_flow_pec(self.get(p_out=100), self.get())

    def test_mismatched_pair_rejected(self):
        b=self.get()
        for k,val in (("inlet_mass_flow_kg_s",1e-4),("power_W",2),("thermal_reference_profile","other"),
                      ("t_in_K",300),("reference_k_W_mK",0.03)):
            with self.assertRaises(ValueError): same_flow_pec(dict(b, **{k:val}),b)

    def test_exterior_excludes_internal_interfaces(self):
        g=Mock(); g.getNBoundaries.return_value=3
        g.getAdj.side_effect=lambda a,b,i: {1:[1,0],2:[1,2],3:[2,0]}[i]
        self.assertEqual(saved.external_boundaries(g),[1,3])

    def test_adapter_uses_real_integration_not_nominal_and_uses_outward_sign(self):
        m, t, dp, en = self.rows[0]
        model = Mock()
        model.java.param.return_value.varnames.return_value = ["U0"]
        normal="(u*nx+v*ny+w*nz)"
        def ev(java, ds, tag, kind, sel, exp, order):
            if sel=="sel_chip":
                return 9e-10 if exp=="1" else t
            if isinstance(sel,list): return en
            inlet=sel=="sel_inlet"
            if exp=="p":return dp if inlet else 0
            if exp=="x":return -0.006 if inlet else 0.006
            if exp==normal:return (-1 if inlet else 1)*m/1.2
            if exp=="spf.rho*"+normal:return (-1 if inlet else 1)*m
            return {"T_in":293.15,"P0":1,"1":36e-6,"T":300,"U0":0.05,"ht.nteflux":0.4}[exp]
        with patch.object(saved,"validate_profile_bindings"), patch.object(saved,"solution_dataset", return_value=("dset2","sol2")), \
             patch.object(saved,"external_boundaries",return_value=[1,4,7]),patch.object(saved,"evaluate",side_effect=ev):
            metrics=saved.process(model,"baseline","medium",Path("saved.mph"),profile=saved.PROFILE)
        self.assertEqual(metrics["nominal_velocity_m_s"],0.05)
        self.assertAlmostEqual(metrics["bulk_velocity_m_s"],2.0,places=6)
        self.assertAlmostEqual(metrics["energy_balance_residual_W"],en-1)
        self.assertAlmostEqual(metrics["f3D"],self.get()["f3D"])
        self.assertEqual(metrics["mass_balance_error_relative"],0)

    def test_select_only_solved_stationary_dataset(self):
        java=Mock()
        datasets={"dset2":("Solution","sol2"), "cut":("CutPlane",""), "old":("Solution","sol1")}
        dslist=Mock(); dslist.tags.return_value=datasets.keys()
        def dataset(tag=None):
            if tag is None: return dslist
            d=Mock(); d.getType.return_value, d.getString.return_value = datasets[tag]
            return d
        java.result.return_value.dataset.side_effect=dataset
        sol=Mock(); sol.isEmpty.return_value=False
        empty=Mock(); empty.isEmpty.return_value=True
        java.sol.side_effect=lambda name: sol if name=="sol2" else empty
        featurelist=Mock(); featurelist.tags.return_value=["s1"]
        stat=Mock(); stat.getType.return_value="Stationary"
        sol.feature.side_effect=lambda tag=None: featurelist if tag is None else stat
        sol.getSolutioninfo.return_value.getOuterSolnum.return_value=[1]
        self.assertEqual(saved.solution_dataset(java),("dset2","sol2"))
        with self.assertRaises(ValueError): saved.solution_dataset(java,"cut")
        empty.isEmpty.return_value=False
        with self.assertRaises(ValueError): saved.solution_dataset(java)
        sol.getSolutioninfo.return_value.getOuterSolnum.return_value=[1,2]
        with self.assertRaises(ValueError): saved.solution_dataset(java,"dset2")
        sol.getSolutioninfo.return_value.getOuterSolnum.return_value=[1]
        stat.getType.return_value="Time"
        with self.assertRaises(ValueError): saved.solution_dataset(java,"dset2")

    def test_reject_unbound_heat_source(self):
        j=Mock()
        c=j.component.return_value
        feat=c.physics.return_value.feature.return_value
        feat.isActive.return_value=True
        c.selection.return_value.entities.return_value=[3]
        feat.selection.return_value.entities.return_value=[3]
        feat.getString.side_effect=lambda k: {"heatSourceType":"HeatRate","P0":"2*P0","Tustr":"T_in"}[k]
        with self.assertRaisesRegex(ValueError,"P0"):
            saved.validate_profile_bindings(j)

    def test_explicit_integrated_si_units(self):
        self.assertEqual(saved.result_unit("IntSurface","spf.rho*(u*nx+v*ny+w*nz)"),"kg/s")
        self.assertEqual(saved.result_unit("IntSurface","ht.nteflux"),"W")
        self.assertEqual(saved.result_unit("IntVolume","1"),"m^3")
        self.assertEqual(saved.result_unit("AvSurface","x"),"m")
        self.assertEqual(saved.result_unit("AvSurface","p"),"Pa")

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"metrics.json"
            saved.write_new(p,{"first":1})
            with self.assertRaises(FileExistsError): saved.write_new(p,{"first":2})
            self.assertIn('"first": 1',p.read_text(encoding="utf-8"))

if __name__=="__main__": unittest.main()
