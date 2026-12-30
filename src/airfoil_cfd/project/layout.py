"""工程根目录治理：只读分类、未知项告警和审慎迁移映射。"""
from __future__ import annotations

import json
from pathlib import Path
import stat

from airfoil_cfd.paths import project_root

MANIFEST = "configs/project_layout.json"
KINDS = {"file", "directory"}
DISPOSITIONS = {"canonical", "compatibility", "protected", "generated", "deferred", "relocated"}


def is_reparse(path: Path) -> bool:
    attr = getattr(path.lstat(), "st_file_attributes", 0)
    return path.is_symlink() or bool(attr & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def _simple_name(value) -> bool:
    return isinstance(value, str) and value not in ("", ".", "..") and all(c not in value for c in ("/", "\\", ":"))


def read_layout(root: Path):
    obj = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    if obj.get("schema") != 1 or not isinstance(obj.get("entries"), list):
        raise ValueError("Unsupported layout registry")
    seen = set()
    for row in obj["entries"]:
        if set(row) != {"name", "kind", "disposition", "owner", "target", "reason"}:
            raise ValueError("Invalid layout fields")
        n = row["name"]
        if not _simple_name(n) or n.casefold() in seen:
            raise ValueError("Duplicate or unsafe top-level name")
        seen.add(n.casefold())
        if row["kind"] not in KINDS or row["disposition"] not in DISPOSITIONS:
            raise ValueError("Invalid kind or disposition")
        if not all(isinstance(row[k], str) and row[k] for k in ("owner", "target", "reason")):
            raise ValueError("Missing ownership, mapping or reason")
    return obj["entries"]


def inventory(root=None):
    """只读一级目录元数据；不递归扫描、不跟随链接、不读取资产内容。"""
    root = (Path(root) if root is not None else project_root()).resolve()
    declared = {r["name"].casefold(): r for r in read_layout(root)}
    results = []
    for entry in sorted(root.iterdir(), key=lambda x: x.name.casefold()):
        r = declared.pop(entry.name.casefold(), None)
        if is_reparse(entry):
            status = "reparse-review"
            kind = "reparse"
        else:
            kind = "directory" if entry.is_dir() else "file"
            status = "unknown" if r is None else ("present" if r["kind"] == kind else "wrong_type")
        results.append({**(r or {"name":entry.name,"kind":kind,"disposition":"unregistered","owner":"unknown","target":"","reason":"新增或未登记项"}),
                        "actual_kind":kind,"status":status})
    results.extend({**r,"actual_kind":None,"status":"relocated" if r["disposition"]=="relocated" else "absent"} for r in declared.values())
    return results


def migration_plan(rows):
    """映射只作审批与迁移设计，不执行移动、不自动创建 junction。"""
    return [{"name":r["name"],"logical_target":r["target"],"status":"hold" if r["status"]=="present" else r["status"],
             "reason":r["reason"],"rollback":("verify hashes, restore original location and update registration manually" if r["disposition"]=="relocated" else "keep original location; no change made")}
            for r in rows if r["disposition"] in {"deferred","compatibility","protected","generated","unregistered","relocated"}]


def blockers(rows):
    return [r for r in rows if r["status"] in {"unknown", "wrong_type", "reparse-review"}
            or (r["status"]=="absent" and r["disposition"]=="canonical")
            or (r["disposition"]=="relocated" and r["status"]!="relocated")]
