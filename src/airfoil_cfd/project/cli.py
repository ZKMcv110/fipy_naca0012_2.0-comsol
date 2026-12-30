"""项目入口总线：默认只读发现/核验，求解只经专用显式执行参数。"""
from __future__ import annotations

import argparse
import importlib
import json
from pathlib import Path
import subprocess
import sys

from airfoil_cfd.paths import project_root
from airfoil_cfd.project import layout, integrity, relocations, experiments

DELEGATE = {
    "research": ("airfoil_cfd.project.research", "研究主线分步入口；默认只读计划"),
    "runtime": ("airfoil_cfd.runtime.comsol_2027", "COMSOL 2027 安装与后端检查"),
    "cases2d": ("airfoil_cfd.cfd2d.case_workflow", "二维工况；默认仅计划"),
    "cases3d": ("airfoil_cfd.cfd3d.workflow", "三维流程；默认仅计划"),
    "benchmark": ("airfoil_cfd.validation.core_benchmark", "性能计划与观测比较；不执行求解"),
}
LOCAL = {
    "list": "列出所有入口及用途",
    "layout": "目录治理登记与未知项核对",
    "migration-plan": "历史路径映射；不执行移动",
    "resolve": "查找历史路径的新位置",
    "verify-relocations": "已迁移原件的内容核验",
    "assets": "数据/模型/试验登记；仅存在性检查",
    "source-check": "正式源码与指定配置的SHA256",
    "doctor": "综合只读健康检查",
    "experiment-new": "显式建立新实验文件夹，不启动计算",
}


def assets(root, external):
    from airfoil_cfd.data_registry.__main__ import inspect_registries
    return inspect_registries(root=root, external=external)


def _asset_fail(rows):
    return [r for r in rows if r["status"] in {"missing","wrong_type"}]


def _emit(obj):
    print(json.dumps(obj, ensure_ascii=True, indent=2, allow_nan=False))


def doctor(root, external=None, full=False, strict=False, deep=False):
    rows = layout.inventory(root)
    registered = assets(root, external)
    relocated = relocations.verify(root, deep=deep)
    source = integrity.fingerprint(root)
    cmd = [sys.executable, "-B", str(root/"tools"/"project_healthcheck.py")]
    if not full:
        cmd.append("--source-only")
    health = subprocess.run(cmd, cwd=root).returncode
    unknown = layout.blockers(rows)
    missing = _asset_fail(registered)
    summary = {"layout_entries":len(rows),"layout_current_entries":sum(r["status"] not in {"absent","relocated"} for r in rows),
               "layout_review":unknown,"asset_count":len(registered),"asset_missing":missing,
               "external_unchecked":sum(r["status"]=="external_root_required" for r in registered),
               "relocations":relocated,"relocation_deep_sha":deep,"canonical_source_count":source["file_count"],"canonical_source_sha256":source["sha256"],
               "healthcheck_exit":health,"solver_started":False}
    _emit(summary)
    return int(bool(health or missing or any(not r["ok"] for r in relocated) or (strict and unknown)))


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description=__doc__)
    all_commands = {**{k:v[1] for k,v in DELEGATE.items()},**LOCAL}
    parser.add_argument("command", choices=all_commands)
    if not args or args[0] in ("-h","--help"):
        parser.print_help()
        return 0
    command=parser.parse_args(args[:1]).command
    if command in DELEGATE:
        return importlib.import_module(DELEGATE[command][0]).main(args[1:])
    sub=argparse.ArgumentParser(prog=f"project {command}",description=all_commands[command])
    if command=="experiment-new":
        sub.add_argument("name",help="实验名称，如 三维顺流网格检查")
        sub.add_argument("--date",help="YYYYMMDD，默认当天")
        sub.add_argument("--plan",action="store_true",help="只看计划，不创建目录")
    if command=="resolve":
        sub.add_argument("path",help="工程相对路径（含迁移前路径）")
    if command in {"assets","doctor"}:
        sub.add_argument("--external-root",type=Path,help="显式外部证据根，不指定则不打开外部目录")
    if command=="doctor":
        sub.add_argument("--full",action="store_true",help="同时检查本地已有关键证据路径")
        sub.add_argument("--strict-layout",action="store_true",help="未知或类型异常的目录使核验失败")
        sub.add_argument("--deep-relocations",action="store_true",help="逐项重算已登记的重要文件 SHA256")
    if command=="layout":
        sub.add_argument("--strict",action="store_true",help="存在未知项时非零退出")
    opt=sub.parse_args(args[1:])
    root=project_root()
    if command=="experiment-new":
        try:
            if opt.plan:
                _emit(experiments.plan(opt.name,opt.date,root)[0])
            else:
                _emit(experiments.create(opt.name,opt.date,root,integrity.fingerprint(root)["sha256"]))
        except (ValueError,OSError) as exc:
            sub.error(str(exc))
    elif command=="list":
        _emit([{"command":k,"description":v} for k,v in all_commands.items()])
    elif command=="layout":
        rows=layout.inventory(root)
        _emit(rows)
        return int(bool(opt.strict and layout.blockers(rows)))
    elif command=="migration-plan":
        _emit(layout.migration_plan(layout.inventory(root)))
    elif command=="resolve":
        print(relocations.resolve_path(opt.path,root))
    elif command=="verify-relocations":
        values=relocations.verify(root)
        _emit(values)
        return int(any(not x["ok"] for x in values))
    elif command=="assets":
        values=assets(root,opt.external_root)
        _emit(values)
        return int(bool(_asset_fail(values)))
    elif command=="source-check":
        _emit(integrity.fingerprint(root))
    elif command=="doctor":
        return doctor(root,opt.external_root,opt.full,opt.strict_layout,opt.deep_relocations)
    return 0


if __name__=="__main__":
    raise SystemExit(main())
