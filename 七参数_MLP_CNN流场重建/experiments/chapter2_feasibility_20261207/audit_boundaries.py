"""只读加载预检查模型，在内存中核对入口出口实际选区和各外边界读数。"""

import json
from pathlib import Path

import jpype
import mph

HERE = Path(__file__).resolve().parent


def scalar(value):
    while hasattr(value, "__len__"):
        value = value[0]
    return float(value)


def evaluate(java, tag, kind, edges, expression):
    node = java.result().numerical().create(tag, kind)
    node.selection().set(jpype.JArray(jpype.JInt)(edges))
    node.set("expr", expression)
    node.set("data", "dset1")
    return scalar(node.computeResult())


def main():
    client = mph.start(cores=2, version="6.3")
    model = client.load(str(HERE / "pilot_original_worker/cfd/model.mph"))
    java = model.java
    comp = java.component("comp1")
    output = {"inlet_selection": list(map(int, comp.selection("sel_inlet").entities(1))),
              "outlet_selection": list(map(int, comp.selection("sel_outlet").entities(1))),
              "edges": []}
    print(json.dumps(output, ensure_ascii=True), flush=True)
    for edge in (1, 2, 3, 4):
        values = {"boundary_id": edge}
        for field, expr in (("x", "x"), ("y", "y"), ("temperature_K", "T"),
                            ("speed_m_per_s", "spf.U"), ("pressure_Pa", "p")):
            values[field] = evaluate(java, f"audit_{edge}_{field}", "AvLine", [edge], expr)
        output["edges"].append(values)
    path = HERE / "boundary_audit.json"
    path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(output, ensure_ascii=True), flush=True)
    client.remove(model)
    client.disconnect()


if __name__ == "__main__":
    main()
