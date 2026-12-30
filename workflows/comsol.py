"""统一 COMSOL 工作入口；默认查询/计划，实际求解须显式 --execute。"""
from pathlib import Path
import argparse
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from airfoil_cfd.cfd2d import case_workflow
from airfoil_cfd.cfd3d import workflow as cfd3d_workflow
from airfoil_cfd.runtime import comsol_2027
from airfoil_cfd.validation import core_benchmark

COMMANDS = {"runtime": comsol_2027.main, "cases": case_workflow.main, "benchmark": core_benchmark.main, "cfd3d": cfd3d_workflow.main}


def main(argv=None):
    args = sys.argv[1:] if argv is None else list(argv)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=COMMANDS, help="安装核验／二维工况／核心数试验")
    if not args or args[0] in ("-h", "--help"):
        parser.print_help()
        return
    command = parser.parse_args(args[:1]).command
    return COMMANDS[command](args[1:])


if __name__ == "__main__":
    raise SystemExit(main())
