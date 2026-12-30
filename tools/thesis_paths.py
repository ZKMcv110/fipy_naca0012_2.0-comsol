"""论文图表脚本的工作目录与只读预检。"""

from __future__ import annotations

import argparse
import json
import os
from collections.abc import Mapping
from pathlib import Path


def thesis_workdir(
    project_root: Path,
    environ: Mapping[str, str] | None = None,
    legacy: Path = Path("D:/Desktop/大论文初稿"),
) -> Path:
    """显式设置优先；兼容已有桌面工作区；否则使用仓库内的初稿目录。"""
    value = (os.environ if environ is None else environ).get("THESIS_WORKDIR", "").strip()
    if value:
        path = Path(value).expanduser()
        return (project_root / path).resolve()
    if legacy.is_absolute() and legacy.is_dir():
        return legacy.resolve()
    return (project_root / "大论文初稿").resolve()


def wants_path_check(description: str) -> bool:
    """无参数沿用原命令；拒绝拼错的参数，避免误启动正式导出。"""
    parser = argparse.ArgumentParser(description=description, allow_abbrev=False)
    parser.add_argument("--check-paths", action="store_true", help="只检查输入路径，不生成图表")
    return parser.parse_args().check_paths


def print_path_check(workdir: Path, output: Path, required: Mapping[str, Path]) -> int:
    """只检查路径是否存在，不创建目录或读取文件内容。"""
    rows = {name: {"path": str(path), "exists": path.exists()} for name, path in required.items()}
    ok = all(row["exists"] for row in rows.values())
    print(json.dumps({"workdir": str(workdir), "output": str(output), "inputs": rows, "ok": ok}, ensure_ascii=False, indent=2))
    return 0 if ok else 1
