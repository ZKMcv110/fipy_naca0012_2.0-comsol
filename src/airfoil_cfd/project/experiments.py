"""创建独立实验目录；不执行求解、训练或登记虚假的研究结果。"""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import unicodedata

from airfoil_cfd.project.layout import is_reparse
from airfoil_cfd.paths import project_root

TEMPLATE = "experiments/templates/标准实验模板"
RUNS = "experiments/runs"
SECTIONS = ("01_计算设置", "02_输入数据", "03_计算结果", "04_图表", "05_结果说明")
TEMPLATE_FILES = ("README.md", "metadata.template.json", *(f"{s}/README.md" for s in SECTIONS))
RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    f"{p}{n}" for p in ("COM", "LPT") for n in "123456789¹²³"
}


def validate_name(name):
    if not isinstance(name, str) or not 1 <= len(name) <= 80 or name != name.strip():
        raise ValueError("实验名称不能为空、首尾不能空格，最长80个字符")
    if name.startswith(".") or name.endswith(".") or any(c in '<>:"/\\|?*' or ord(c)<32 for c in name):
        raise ValueError("实验名称不可包含路径、点开头、点结尾或Windows非法字符")
    if name.split(".")[0].rstrip(" ").upper() in RESERVED:
        raise ValueError("不能使用Windows保留设备名称")
    if unicodedata.normalize("NFC",name) != name:
        raise ValueError("请使用常规Unicode名称")
    return name


def validate_date(value=None):
    if value is None:
        return date.today().strftime("%Y%m%d")
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{8}",value):
        raise ValueError("日期必须是YYYYMMDD")
    try:
        datetime.strptime(value,"%Y%m%d")
    except ValueError as exc:
        raise ValueError("日期不是有效日历日期") from exc
    return value


def _safe_directory(root, rel):
    current=root
    for part in Path(rel).parts:
        current=current/part
        if not current.is_dir() or is_reparse(current) or not current.resolve().is_relative_to(root):
            raise ValueError(f"实验位置或模板缺失/不安全：{rel}")
    return current


def read_template(root):
    base=_safe_directory(root,TEMPLATE)
    data={}
    for rel in TEMPLATE_FILES:
        path=base/rel
        if path.parent != base:
            _safe_directory(base,str(Path(rel).parent))
        if not path.is_file() or is_reparse(path):
            raise ValueError(f"标准模板缺失/不安全：{rel}")
        data[rel]=path.read_bytes()
    meta=json.loads(data["metadata.template.json"].decode("utf8"))
    if meta.get("schema_version")!=1 or meta.get("status")!="模板，未计算":
        raise ValueError("实验模板元数据状态不正确")
    return data,meta


def plan(name, day=None, root=None):
    root=(Path(root) if root is not None else project_root()).resolve()
    name=validate_name(name)
    day=validate_date(day)
    runs=_safe_directory(root,RUNS)
    dest=runs/f"{name}_{day}"
    if any(p.name.casefold()==dest.name.casefold() for p in runs.iterdir()):
        raise FileExistsError(f"实验目录已存在，不覆盖：{dest}")
    if len(str(dest))>220:
        raise ValueError("实验路径过长，请缩短名称")
    data,meta=read_template(root)
    source_hashes={k:hashlib.sha256(v).hexdigest() for k,v in data.items()}
    return {"experiment_id":dest.name,"display_name":name,"date_yyyymmdd":day,
            "path":str(dest),"relative_path":dest.relative_to(root).as_posix(),
            "directories":list(SECTIONS),"template_sha256":source_hashes,
            "solver_started":False,"status":"计划，未创建"},data,meta


def create(name, day=None, root=None, source_sha256=None):
    info,data,meta=plan(name,day,root)
    destination=Path(info["path"])
    # Atomic reservation. Any failure leaves an identifiable partial folder rather than deleting data.
    destination.mkdir(exist_ok=False)
    for section in SECTIONS:
        (destination/section).mkdir()
    for rel,content in data.items():
        if rel=="metadata.template.json":
            continue
        with (destination/rel).open("xb") as f:
            f.write(content)
    meta.update(experiment_id=info["experiment_id"],display_name=info["display_name"],
                date_yyyymmdd=info["date_yyyymmdd"],created_utc=datetime.now(timezone.utc).isoformat(),
                source_sha256=source_sha256,template_sha256=info["template_sha256"],
                status="已创建，未计算",solver_started=False)
    with (destination/"metadata.json").open("x",encoding="utf8",newline="\n") as f:
        json.dump(meta,f,ensure_ascii=False,indent=2,allow_nan=False)
        f.write("\n")
    return {**info,"status":"已创建，未计算"}
