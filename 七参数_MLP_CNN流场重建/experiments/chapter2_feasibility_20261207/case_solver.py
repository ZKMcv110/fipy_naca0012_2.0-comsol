"""复用隔离模板执行冷启动求解，同时记录旧标签与真实外边界物理读数。"""

from pathlib import Path
import time

import jpype
import mph
import numpy as np

HERE = Path(__file__).resolve().parent


def first_scalar(value):
    while hasattr(value, "__len__"):
        value = value[0]
    return float(value)


def legacy_score(nu, friction, references):
    if not np.isfinite([nu, friction]).all() or nu <= 0 or friction <= 0:
        raise ValueError("非正或非有限标签不能参与有效评分")
    return float((nu / references[0]) / ((friction / references[1]) ** (1 / 3)))


class CaseSolver:
    def __init__(self, references):
        started = time.perf_counter()
        self.references = references
        self.client = mph.start(cores=2, version="6.3")
        self.model = self.client.load(str(HERE / "pilot_original_worker/cfd/model.mph"))
        self.java = self.model.java
        self.comp = self.java.component("comp1")
        self.global_node = self.java.result().numerical().create("bench_global", "EvalGlobal")
        self.global_node.set("data", "dset1")
        self.nodes = {}
        self.startup_seconds = time.perf_counter() - started

    def global_value(self, expression):
        self.global_node.set("expr", expression)
        return first_scalar(self.global_node.computeResult())

    def boundary(self, tag, kind, edges, expression):
        if tag not in self.nodes:
            node = self.java.result().numerical().create(tag, kind)
            node.selection().set(jpype.JArray(jpype.JInt)(edges))
            node.set("data", "dset1")
            self.nodes[tag] = node
        self.nodes[tag].set("expr", expression)
        return first_scalar(self.nodes[tag].computeResult())

    def configure(self, params):
        for key, value in params.items():
            self.model.parameter("theta_deg" if key == "theta" else key, str(value))
        right_x = -0.05 + (8 * (1 + params["Ts"]) + params["Tad"] + 15) * 0.01
        selection = self.comp.selection("sel_outlet")
        selection.set("xmin", right_x - 0.001)
        selection.set("xmax", right_x + 0.001)
        # 只清除解数据，不改变求解设置；每例从相同初值冷求解。
        self.java.sol("sol1").clearSolutionData()
        self.comp.geom("geom1").run()
        self.comp.mesh("mesh1").run()
        return right_x

    def solve(self, params):
        started = time.perf_counter()
        right_x = self.configure(params)
        meshed = time.perf_counter()
        self.model.solve()
        solved = time.perf_counter()
        values = self.collect()
        values.update(self.physical_boundaries(right_x))
        finished = time.perf_counter()
        values.update(params=params, setup_mesh_seconds=meshed - started,
                      solve_seconds=solved - meshed, postprocess_seconds=finished - solved,
                      wall_seconds=finished - started,
                      mesh_elements=int(self.comp.mesh("mesh1").getNumElem("tri")))
        return values

    def collect(self):
        pin = self.global_value("aveop_in(p)")
        pout = self.global_value("aveop_out(p)")
        tin = self.global_value("aveop_in(T)")
        solid_t = self.global_value("aveop_wings(T)")
        area = self.global_value("intop_wings(1)")
        delta = solid_t - tin
        if delta <= 0:
            raise ValueError("旧标签温差非正，不能构造有效换热响应")
        nu = 1e7 * area / delta * 0.01 / 0.026
        friction = abs(pin - pout) / (0.5 * 1.2 * 5**2)
        return {"Nu_label": nu, "f_label": friction,
                "score_label": legacy_score(nu, friction, self.references),
                "legacy_Tin_K": tin, "solid_mean_temperature_K": solid_t,
                "solid_cross_section_area_m2": area, "heat_per_depth_W_per_m": 1e7 * area,
                "legacy_pressure_drop_Pa": abs(pin - pout)}

    def physical_boundaries(self, right_x):
        args = (("in", [1]), ("out", [4]))
        values = {}
        for name, edges in args:
            for field, expr in (("x", "x"), ("T", "T"), ("speed", "spf.U"), ("p", "p")):
                values[f"{name}_{field}"] = self.boundary(f"b_{name}_{field}", "AvLine", edges, expr)
            values[f"{name}_flow"] = self.boundary(f"b_{name}_flow", "IntLine", edges, "u*nx+v*ny")
        if abs(values["in_x"] + 0.05) > 1e-7 or abs(values["out_x"] - right_x) > 1e-7:
            raise ValueError("重建后外边界编号发生变化，不接受统计结果")
        if abs(values["in_T"] - 293.15) > 0.1 or abs(values["in_speed"] - 5) > 0.05:
            raise ValueError("真实入口未满足固定条件")
        values["physical_pressure_drop_Pa"] = abs(values["in_p"] - values["out_p"])
        values["flow_balance_relative"] = abs(values["in_flow"] + values["out_flow"]) / max(abs(values["in_flow"]), 1e-12)
        try:
            values["outer_energy_flux_W_per_m"] = self.boundary("b_outer_energy", "IntLine", [1, 2, 3, 4], "ht.nteflux")
        except Exception as error:
            values["energy_audit_unavailable"] = str(error)
        return values

    def save(self, path: Path):
        self.model.save(str(path))

    def close(self):
        self.client.remove(self.model)
        self.client.disconnect()
