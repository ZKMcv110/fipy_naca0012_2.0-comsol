"""三维入口计划和受控派发：不带 --execute 永不加载 COMSOL 或 Gmsh 模型。"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import subprocess
import sys

from airfoil_cfd.paths import project_root

# 旧科学模型仍由历史6.3建模逻辑拥有；已迁移2027支持仅适用于已保存解提取。
# 计划只描述入口，不尝试猜测当前安装，也不偷偷更改求解版本。
TARGETS = {
    "model": ("26_分区热点空气散热器建模.py", ("6.3",)),
    "gmsh": ("27_gmsh_clean_hybrid_step.py", ("none",)),
    "runner": ("32_parameterized_batch_runner.py", ("6.3",)),
    "metrics": ("28_batch_postprocess_metrics.py", ("2027", "6.3")),
    "metrics-all": ("29_batch_postprocess_all.py", ("2027", "6.3")),
}
NOTES = {
    "model": "历史几何/物理/网格。主要分支硬编码MPh 6.3；--import-comsol使用环境默认MPh。未验证2027直接建模。",
    "gmsh": "独立Gmsh几何处理，不调用COMSOL。实际执行仍会写STEP和审计文件。",
    "runner": "历史双模式，建模仍调用26号6.3接口，COMSOL_BATCH可指向当地旧安装。没有自动迁移2027。",
    "metrics": "已保存解只读提取，不求解；2027为项目默认运行时，--legacy-version 6.3仅明确选择旧版。",
    "metrics-all": "六个历史保存解批量提取，不求解，只写新结果目录。",
}


def plan(target: str, *, version: str | None = None, arguments=()) -> dict:
    """计划仅检查入口文件、参数与版本边界，不启动外部程序。"""
    if target not in TARGETS:
        raise ValueError(f"未知三维入口：{target}")
    filename, allowed = TARGETS[target]
    root = project_root()
    script = root / "comsol_3d_airfoil_radiator" / filename
    args = list(arguments)
    historical = target in {"model", "runner"}
    if "--legacy-version" in args or any(arg.startswith("--legacy-version=") for arg in args):
        raise ValueError("请使用统一入口的 --runtime 6.3 选择历史提取运行时")
    chosen = version or allowed[0]
    if chosen not in allowed:
        raise ValueError(f"{target} 未验证选择 {chosen}，仅支持计划 {', '.join(allowed)}。")
    if chosen == "6.3" and target in {"metrics", "metrics-all"}:
        args.extend(["--legacy-version", "6.3"])
    return {
        "target": target,
        "entry": str(script),
        "entry_exists": script.is_file(),
        "runtime": chosen,
        "runtime_verified": False if historical else None,
        "scope": NOTES[target],
        "command": [sys.executable, "-B", str(script), *args],
        "cwd": str(root),
        "execution_requires_explicit_flag": True,
        "may_write_existing_output_paths": target in {"model", "gmsh", "runner"},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("plan", help="列出全部三维入口，不运行")
    command = sub.add_parser("legacy", help="查看指定入口计划；显式 --execute 才执行")
    command.add_argument("target", choices=list(TARGETS))
    command.add_argument("--runtime", choices=["6.3", "2027", "none"])
    command.add_argument("--execute", action="store_true")
    # 明确以--分隔转发参数，避免误把 --execute 或 --runtime 转交旧脚本。
    raw = list(sys.argv[1:] if argv is None else argv)
    if "--" in raw:
        i = raw.index("--")
        front, forwarded = raw[:i], raw[i+1:]
    else:
        front, forwarded = raw, []
    # 先分割后对前缀进行严格的选项解析。
    options = parser.parse_args(front)
    if options.mode == "plan":
        if forwarded:
            parser.error("plan 不接受转发参数")
        print(json.dumps([plan(k) for k in TARGETS], ensure_ascii=False, indent=2))
        return 0
    try:
        record = plan(options.target, version=options.runtime, arguments=forwarded)
    except ValueError as exc:
        parser.error(str(exc))
    if not options.execute:
        print(json.dumps(record, ensure_ascii=False, indent=2))
        return 0
    if not record["entry_exists"]:
        parser.error(f"三维入口缺失：{record['entry']}")
    result = subprocess.run(record["command"], cwd=record["cwd"], check=False)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
