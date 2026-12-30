"""运行隔离的单工况预检查，保留真实日志和边界读数。"""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
WORKER = PROJECT / "七参数_几何掩码代理优化/02a_七参数COMSOL单工况求解.py"


def main():
    folder = HERE / "pilot_original_worker"
    folder.mkdir(exist_ok=True)
    if (folder / "status.json").exists():
        raise RuntimeError("预检查已经有记录，禁止覆盖或静默重跑")
    command = [sys.executable, "-u", str(WORKER), "--Ta", "0", "--Twa", "0.4",
               "--Tb", "0.12", "--Ts", "1.0", "--Tt", "0.85", "--Tad", "0",
               "--theta", "0", "--mesh_hauto", "4", "--outdir", str(folder / "cfd")]
    started = time.time()
    manifest = {"command": command, "started_unix": started, "timeout_seconds": 900,
                "worker_sha256": hashlib.sha256(WORKER.read_bytes()).hexdigest()}
    (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    with (folder / "stdout.log").open("w", encoding="utf-8") as out:
        process = subprocess.Popen(command, cwd=PROJECT, stdout=out, stderr=subprocess.STDOUT, env=env)
        print(f"单工况预检查已启动 PID={process.pid}", flush=True)
        try:
            code = process.wait(timeout=900)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            code = -900
    log = (folder / "stdout.log").read_text(encoding="utf-8", errors="replace")
    matches = re.findall(r"CFD_RESULT_DATA:\s*(.+)", log)
    metrics = {}
    if matches:
        metrics = {k.strip(): float(v) for k, v in re.findall(r"([\w]+)=\s*([-+\deE.]+)", matches[-1])}
    status = {"returncode": code, "wall_seconds": time.time() - started, "metrics": metrics,
              "inlet_temperature_check": abs(metrics.get("T_in", -1) - 293.15) < 0.1,
              "inlet_speed_check": abs(metrics.get("v_in", -1) - 5.0) < 0.05}
    (folder / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(status, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
