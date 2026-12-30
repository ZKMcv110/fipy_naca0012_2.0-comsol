"""仅定位工程根；导入与定位不创建文件、不依赖当前目录。"""
import os
from pathlib import Path

ROOT_ENV = "AIRFOIL_CFD_PROJECT_ROOT"


def project_root(explicit=None) -> Path:
    """源码模式自动定位；独立安装时用绝对路径指向实际工程。"""
    supplied = explicit if explicit is not None else os.environ.get(ROOT_ENV)
    if supplied is not None:
        path = Path(supplied)
        if not path.is_absolute():
            raise ValueError(f"{ROOT_ENV} 必须是工程绝对路径")
        candidates = (path.resolve(strict=True),)
    else:
        candidates = Path(__file__).resolve().parents
    for directory in candidates:
        if (directory / "pyproject.toml").is_file() and (directory / "AGENTS.md").is_file() and (directory / "tools" / "project_toolbox.py").is_file():
            return directory
    raise FileNotFoundError(f"找不到翼型柱工程根；用 {ROOT_ENV} 指向实际工程目录")


def resolve_input_path(value) -> Path:
    """Resolve an existing explicit input from the old root layout without changing external paths."""
    from airfoil_cfd.project.relocations import entries, resolve_path
    path = Path(value)
    root = project_root()
    # Resolve absolute former paths under this checkout, or root-relative legacy names.
    try:
        relative = path.resolve().relative_to(root)
    except ValueError:
        relative = path if not path.is_absolute() else None
    aliases = {e["old"].casefold() for e in entries(root)}
    if relative is not None and relative.parts and relative.parts[0].casefold() in aliases:
        return resolve_path(relative.as_posix(), root)
    if not path.is_absolute() and path.parts and path.parts[0].casefold() in aliases:
        return resolve_path(path.as_posix(), root)
    return path
