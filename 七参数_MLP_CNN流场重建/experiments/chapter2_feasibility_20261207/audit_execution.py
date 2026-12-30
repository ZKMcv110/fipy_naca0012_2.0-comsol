"""独立复核已完成记录的预算、配对、评分与守恒，不调用求解器。"""

import json
from pathlib import Path

import numpy as np

from preflight import DATA, HERE, MODEL, file_hash
from summarize import load


def read_events(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def check_physics(record, references):
    score = record["Nu_label"] / references[0] / (record["f_label"] / references[1]) ** (1 / 3)
    assert np.isclose(score, record["score_label"], rtol=1e-12)
    assert abs(record["in_T"] - 293.15) < .1
    assert abs(record["in_speed"] - 5) < .05
    assert record["flow_balance_relative"] < 1e-8
    energy_error = abs(record["outer_energy_flux_W_per_m"] / record["heat_per_depth_W_per_m"] - 1)
    return energy_error


def check_pair(pair):
    seed = pair["seed"]
    root = HERE / "searches" / f"seed_{seed}"
    populations = [load(root / scheme / "initial_population.json") for scheme in ("A_direct_cfd", "B_proxy")]
    assert populations[0] == populations[1]
    for name in ("A", "B"):
        result = pair[name]
        assert result["objective_calls"] == 48
        assert len(result["history"]) == 6
        scores = [row["best_score"] for row in result["history"]]
        assert np.all(np.diff(scores) >= 0)
    events = read_events(root / "A_direct_cfd/evaluations.jsonl")
    assert len(events) == 48
    assert sum(not event["cache_hit"] for event in events) == pair["A"]["unique_evaluations"]
    records = [event["value"] for event in events if not event["cache_hit"]]
    records.extend(read_events(root / "B_proxy/verification_cases.jsonl"))
    assert pair["B"]["best_params"] == pair["B"]["verification"]["final_cfd"]["params"]
    return records


def check_sources(frozen):
    files = [(MODEL / "best_model.pth", "model_sha256"),
             (MODEL / "normalization_stats.npz", "normalization_sha256"),
             (DATA, "dataset_sha256")]
    for path, key in files:
        assert file_hash(path) == frozen[key], f"来源改变：{path}"
    provenance = load(HERE / "execution_provenance.json")
    for name, expected in provenance["code_sha256"].items():
        assert file_hash(HERE / name) == expected, f"执行代码改变：{name}"
    pilot = load(HERE / "pilot_original_worker/manifest.json")
    assert file_hash(Path(pilot["command"][2])) == pilot["worker_sha256"]
    with np.load(DATA) as data:
        for row in frozen["rows"]:
            params = row["params"]
            vector = [params[key] for key in ("Ta", "Twa", "Tb", "Ts", "Tt", "Tad", "theta")]
            assert not np.any(np.all(np.isclose(data["params"], vector, atol=1e-6, rtol=0), axis=1))


def main():
    frozen = load(HERE / "frozen_predictions.json")
    assert load(HERE / "searches/manifest.json")["status"] == "complete"
    pairs = [load(path) for path in sorted((HERE / "searches").glob("pair_*.json"))]
    assert [pair["seed"] for pair in pairs] == [42, 43, 44]
    check_sources(frozen)
    records = [load(path) for path in sorted((HERE / "validation").glob("point_*.json"))]
    assert len(records) == 9
    for pair in pairs:
        records.extend(check_pair(pair))
    errors = [check_physics(record, (frozen["nu0"], frozen["f0"])) for record in records]
    result = {"status": "passed", "verified_cfd_records": len(records),
              "identical_paired_initial_populations": True, "calls_per_search": 48,
              "frozen_sources_unchanged": True, "independent_validation_points": 9,
              "all_records_mass_error_max": max(record["flow_balance_relative"] for record in records),
              "all_records_energy_error_max": max(errors),
              "mesh_triangles_min": min(record["mesh_elements"] for record in records),
              "mesh_triangles_max": max(record["mesh_elements"] for record in records),
              "scope": "记录与数值守恒检查，不替代网格独立性和标签物理定义修正"}
    (HERE / "reports/execution_audit.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
