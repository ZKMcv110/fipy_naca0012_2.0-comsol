"""Canonical source/config fingerprint, excluding all scientific artifacts and secrets."""
import hashlib
import json
import os
from pathlib import Path

from airfoil_cfd.paths import project_root
from airfoil_cfd.project.layout import is_reparse

CONFIG_FILES = (
    "pyproject.toml", "requirements.txt", "requirements-dev.txt",
    "configs/cfd2d_baseline.json", "configs/project_layout.json", "configs/relocations.json", "configs/relocation_source_edits.json",
    "data/registry.json", "models/registry.json", "experiments/registry.json",
    "experiments/templates/标准实验模板/README.md",
    "experiments/templates/标准实验模板/metadata.template.json",
    "experiments/templates/标准实验模板/01_计算设置/README.md",
    "experiments/templates/标准实验模板/02_输入数据/README.md",
    "experiments/templates/标准实验模板/03_计算结果/README.md",
    "experiments/templates/标准实验模板/04_图表/README.md",
    "experiments/templates/标准实验模板/05_结果说明/README.md",
)


def source_files(root):
    for name in CONFIG_FILES:
        path = root / name
        if not path.is_file() or is_reparse(path) or not path.resolve().is_relative_to(root):
            raise ValueError(f"missing/unsafe source configuration: {name}")
        yield path
    for folder in ("src", "workflows"):
        base = root / folder
        if is_reparse(base) or not base.is_dir():
            raise ValueError(f"unsafe/missing source directory: {folder}")
        for directory, dirs, files in os.walk(base, followlinks=False):
            d = Path(directory)
            dirs[:] = sorted(n for n in dirs if n != "__pycache__" and not is_reparse(d/n))
            for n in sorted(files):
                p = d/n
                if p.suffix == ".py" and not is_reparse(p) and p.resolve().is_relative_to(root):
                    yield p


def fingerprint(root=None):
    root = (Path(root) if root is not None else project_root()).resolve()
    files = {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files(root)}
    packed = json.dumps(files, ensure_ascii=False, sort_keys=True, separators=(",",":")).encode("utf-8")
    return {"schema":1,"scope":"canonical source + allowlisted configuration only; no model/data/result hashes",
            "file_count":len(files),"files":files,"sha256":hashlib.sha256(packed).hexdigest()}
