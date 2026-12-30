"""Resumable COMSOL 2027 two-dimensional case runner. Default is read-only planning.

Input: JSON array, one object per case (Ta, Twa, Tb, Ts, Tt, Tad, theta;
optional Q_heat in W/m^3 and mesh_hauto). No legacy outputs are imported.
Every accepted case has a real worker log, verified metrics and saved MPH;
this is an artifact check, NOT a mass/energy or mesh-independence certificate.
"""
import argparse
from contextlib import contextmanager
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import uuid

from airfoil_cfd import paths
from airfoil_cfd.runtime import comsol_2027 as runtime

ROOT = paths.project_root()
WORKER = ROOT / "七参数_几何掩码代理优化" / "02a_七参数COMSOL单工况求解.py"
PARAMS = ("Ta", "Twa", "Tb", "Ts", "Tt", "Tad", "theta")
METRICS = set("mesh Nu f T_in T_out v_in v_out p_in p_out T_wing vol Q_total delta_T".split())
ARTIFACTS = ("model.mph", "worker.log")


def packed(obj):
    return json.dumps(obj, allow_nan=False, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf8")


def digest(file):
    h = hashlib.sha256()
    with file.open("rb") as fd:
        for block in iter(lambda: fd.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def recipe_source_hashes():
    """规范源码标识与实际内容指纹；不对兼容空壳计算哈希。"""
    sources = {"legacy/02a_worker.py": WORKER, "cfd2d/case_workflow.py": Path(__file__),
               "runtime/comsol_2027.py": Path(runtime.__file__), "paths.py": Path(paths.__file__)}
    return {name: digest(path) for name, path in sources.items()}


def unique(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError(f"duplicate JSON key: {k}")
        d[k] = v
    return d


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def save(path, obj):
    tmp = path.with_name("." + uuid.uuid4().hex + ".tmp")
    with tmp.open("xb") as f:
        f.write(packed(obj))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def normal(row):
    if not isinstance(row, dict) or not set(PARAMS) <= row.keys() or row.keys() - {*PARAMS, "Q_heat", "mesh_hauto"}:
        raise ValueError("require seven named parameters; optional Q_heat and mesh_hauto only")
    nums = {k: row[k] for k in PARAMS}
    nums["Q_heat"] = row.get("Q_heat", 1e7)
    if not all(type(x) in (float, int) and math.isfinite(x) for x in nums.values()):
        raise ValueError("parameters must be finite JSON numbers")
    m = row.get("mesh_hauto", 4)
    if type(m) is not int or not 1 <= m <= 9 or nums["Q_heat"] <= 0:
        raise ValueError("require positive heat and integer mesh_hauto 1..9")
    return {**{k: float(v) or 0.0 for k, v in nums.items()}, "mesh_hauto": m}


def fingerprint(descriptor):
    return hashlib.sha256(packed(descriptor)).hexdigest()


def read_metrics(log):
    hits = []
    with log.open(encoding="utf8", errors="replace") as f:
        for line in f:
            if line.startswith("CFD_RESULT_DATA:"):
                hits.append(line.split(":", 1)[1].strip())
    if len(hits) != 1:
        raise ValueError("expected exactly one solver metrics line")
    data = unique([(k.strip(), float(v)) for k, v in
                   (item.strip().split("=", 1) for item in hits[0].split(","))])
    if set(data) != METRICS or not all(map(math.isfinite, data.values())):
        raise ValueError("missing, unknown or nonfinite solver metrics")
    if not data["mesh"].is_integer() or min(data[k] for k in ("mesh", "Nu", "f", "vol", "Q_total", "T_in", "T_out", "T_wing")) <= 0:
        raise ValueError("invalid mesh count, temperature or thermal/hydraulic metrics")
    return data


def evidence(directory):
    for n in ARTIFACTS:
        p = directory / n
        if p.is_symlink() or not p.is_file() or p.stat().st_size <= 0:
            raise ValueError(f"absent or empty artifact: {n}")
    return {"metrics": read_metrics(directory / "worker.log"), "sha256": {n: digest(directory / n) for n in ARTIFACTS}}


@contextmanager
def exclusive(root):
    lock = root / ".batch-running"
    try:
        lock.mkdir()
    except FileExistsError:
        raise RuntimeError(f"batch locked: verify the previous child exited before clearing {lock}") from None
    try:
        save(lock / "owner.json", {"parent_pid": os.getpid()})
        yield
    finally:
        (lock / "owner.json").unlink(missing_ok=True)
        lock.rmdir()


def process(root, descriptor, run_child, retry=False):
    """Called with exclusive(root) held. Interrupts retain running status."""
    key = fingerprint(descriptor)
    case = root / key
    state = case / "state.json"
    if case.exists():
        if not state.is_file():
            raise RuntimeError("missing case state; manual recovery required")
        rec = load(state)
        if rec.get("descriptor") != descriptor or rec.get("fingerprint") != key:
            raise ValueError("case identity mismatch")
        attempt = rec["attempt"]
        if not isinstance(attempt, str) or len(attempt) != 32 or any(c not in "0123456789abcdef" for c in attempt):
            raise ValueError("invalid attempt ID")
        if rec["status"] == "verified_artifacts":
            if evidence(case / attempt) != rec.get("evidence"):
                raise ValueError("cached evidence changed; no reuse")
            return "verified_cache"
        if not (retry and rec["status"] == "failed"):
            raise RuntimeError(f"previous attempt {rec['status']}; refusing duplicate launch")
    else:
        case.mkdir()
    attempt = uuid.uuid4().hex
    work = case / attempt
    work.mkdir()
    rec = {"descriptor": descriptor, "fingerprint": key, "attempt": attempt, "status": "running"}
    save(state, rec)
    try:
        rc = run_child(work)
        if rc:
            raise ValueError(f"worker exit code {rc}")
        report = evidence(work)
    except (ValueError, OSError) as exc:
        save(state, {**rec, "status": "failed", "error": str(exc)})
        raise
    save(state, {**rec, "status": "verified_artifacts", "evidence": report})
    return "new_verified_artifacts"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("manifest", type=Path)
    ap.add_argument("--out", type=Path, help="dedicated batch root (required with --execute)")
    ap.add_argument("--root", help="COMSOL 2027 installation root")
    ap.add_argument("--execute", action="store_true", help="actually start licensed solvers; default prints plan only")
    ap.add_argument("--status", action="store_true", help="read lightweight state only (not evidence verification); requires --out")
    ap.add_argument("--retry-failed", action="store_true", help="new attempt for a previously finished failure")
    args = ap.parse_args(argv)
    rows = load(args.manifest)
    if not isinstance(rows, list) or not rows:
        raise ValueError("expected nonempty JSON case array")
    rows = [normal(r) for r in rows]
    if args.status and (args.out is None or args.execute or args.retry_failed):
        ap.error("--status requires --out and cannot start or retry solvers")
    if args.execute and args.out is None:
        ap.error("--execute requires --out")
    if not args.execute and args.retry_failed:
        ap.error("--retry-failed requires --execute")
    installation = runtime.inspect_install(runtime.root_for(args.root))
    versions = {p: importlib.metadata.version(p) for p in ("MPh", "JPype1")}
    shared = {"schema": 1, "install": installation, "python": sys.version, "packages": versions,
              "source_sha256": recipe_source_hashes()}
    cases = [{**shared, "inputs": r} for r in rows]
    keys = [fingerprint(d) for d in cases]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate case within input; no solves submitted")
    if args.status:
        for i, (key, spec) in enumerate(zip(keys, cases), 1):
            path = args.out / key / "state.json"
            if path.exists():
                rec = load(path)
                if rec.get("fingerprint") != key or rec.get("descriptor") != spec:
                    raise ValueError("case identity mismatch")
                status = rec["status"]
            else:
                status = "missing-state" if path.parent.exists() else "not-started"
            print(f"STATUS {i} {key}: {status} (record only)")
        return
    if not args.execute:
        for i, key in enumerate(keys, 1):
            print(f"PLAN {i}: {key}")
        return
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    with exclusive(output):
        for spec, key in zip(cases, keys):
            def run(work):
                cmd = [sys.executable, "-B", str(WORKER), "--comsol-2027-root", installation["root"], "--outdir", str(work)]
                for name, value in spec["inputs"].items():
                    cmd.extend(["--" + name, str(value)])
                with (work / "worker.log").open("xb") as log:
                    opts = {"stdout": log, "stderr": subprocess.STDOUT, "env": {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}}
                    return subprocess.run(cmd, cwd=WORKER.parent, **opts).returncode
            print(key, process(output, spec, run, args.retry_failed), flush=True)


if __name__ == "__main__":
    main()
