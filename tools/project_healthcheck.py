"""离线检查入口、项目文档链接和已归档的实验产物。"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
DOCS = ("README.md", "docs/README.md", "docs/2.0_研究方法/2.2_二维计算.md", "docs/2.0_研究方法/2.3_模型训练.md", "docs/2.0_研究方法/2.4_智能优化.md", "docs/2.0_研究方法/2.5_三维验证.md", "docs/3.0_操作教程/3.2_运行方法.md", "docs/4.0_研究成果/4.3_论文图表来源.md", "docs/5.0_长期维护/5.1_代码维护.md", "docs/9.0_历史记录/9.1_目录整理/9.1.7_项目验收_20261230.md", "thesis/README.md", "legacy/README.md", "docs/9.0_历史记录/9.1_目录整理/9.1.8_实物归并验收_20261230.md", "docs/1.0_项目介绍/1.1_研究全过程.md", "experiments/README.md")
LINK = re.compile(r"\]\((<[^>\r\n]+>|[^)\r\n]+)\)")
LOCAL_RESULT_PREFIXES = (("outputs",), ("legacy", "归档"), ("data", "raw"), ("data", "processed"), ("thesis", "参考文献资料"), ("七参数_MLP_CNN流场重建", "data"), ("七参数_MLP_CNN流场重建", "optimization_results"), ("七参数_MLP_CNN流场重建", "validation_results"))


def check_document_links(root: Path, docs: tuple[str, ...], source_only: bool = False):
    """返回已核对数、仅本机产物链接数和问题列表。"""
    checked = deferred = 0
    errors = []
    for name in docs:
        path = root / name
        try:
            body = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            errors.append(f"{name}: {exc}")
            continue
        for n, line in enumerate(body.splitlines(), 1):
            for match in LINK.finditer(line):
                url = match.group(1).strip().strip("<>")
                parsed = urlsplit(url)
                if parsed.scheme or parsed.netloc or not parsed.path:
                    if parsed.scheme == "file" or re.match(r"^[A-Za-z]:", url):
                        errors.append(f"{name}:{n}: 不可移植的本机链接 {url}")
                    continue
                target = (path.parent / unquote(parsed.path)).resolve()
                if not target.is_relative_to(root):
                    errors.append(f"{name}:{n}: 链接超出项目目录 {url}")
                    continue
                relative = target.relative_to(root)
                if source_only and any(relative.parts[:len(prefix)] == prefix for prefix in LOCAL_RESULT_PREFIXES):
                    deferred += 1
                    continue
                checked += 1
                if not target.exists():
                    errors.append(f"{name}:{n}: 未找到 {url}")
    return checked, deferred, errors


def run_check(script: str, *flags: str) -> bool:
    """复用现有只读检查器，不执行任何被索引的模型脚本。"""
    print(f"\n[检查] {script}", flush=True)
    result = subprocess.run([sys.executable, "-X", "utf8", "-B", str(ROOT / "tools" / script), *flags], check=False)
    return result.returncode == 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-only", action="store_true", help="只验代码入口和文档，不要求有本机实验产物")
    args = parser.parse_args(argv)
    print("[文档] 本地链接检查", flush=True)
    checked, deferred, errors = check_document_links(ROOT, DOCS, args.source_only)
    for error in errors:
        print(f"- {error}")
    print(f"已查链接 {checked}，略过本机产物链接 {deferred}，问题 {len(errors)}。", flush=True)
    tool_ok = run_check("project_toolbox.py", "--check")
    result_ok = True
    if args.source_only:
        print("\n已跳过实验文件位置核查。")
    else:
        result_ok = run_check("check_core_artifacts.py")
    ok = not errors and tool_ok and result_ok
    print("\n通过。未读取模型内容或启动求解。" if ok else "\n未通过。先修上面列出的问题，再迁移或运行模型。")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
