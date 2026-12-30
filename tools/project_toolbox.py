"""项目工具索引。只查入口文件，不导入、不执行目标脚本。"""

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# 每项为相对路径、用途与执行原脚本时的注意事项、参数提示。
GROUPS = {
    "paper": [
        ("tools/check_core_artifacts.py", "只读核对论文核心文件", ""),
        ("tools/工具脚本/生成指标台账.py", "写入指标台账", "[--output 新文件.md]"),
        ("tools/png_to_svg_batch.py", "批量输出 SVG", "[--input-dir 输入目录] [--output-dir 输出目录] [--force-embed]"),
        ("tools/complete_thesis_figures_tables.py", "生成论文图表", ""),
        ("tools/export_thesis_figure_package.py", "导出图包", ""),
        ("tools/refresh_thesis_data_figures.py", "更新数据图", ""),
    ],
    "model": [
        ("workflows/project.py", "工程统一入口与只读完整性核验", "list|doctor|layout|assets|resolve|cases3d"),
        ("workflows/comsol.py", "COMSOL 2027 统一科研工作流", "runtime|cases|benchmark --help"),
        ("tools/comsol_core_benchmark.py", "核心数核验与比较", "plan|compare --help"),
        ("tools/cfd_case_workflow.py", "2027 二维批处理：指纹与断点核验，默认仅计划", "cases.json [--out 独立目录 --execute]"),
        ("tools/comsol_2027_runtime.py", "只读核对 COMSOL 2027 目录和版本", "[--root 安装目录] [--probe-mph] [--mcp-port 服务端口]"),
        ("tools/inspect_comsol_result_groups.py", "查看模型结果组", "模型.mph [--comsol-2027] [--json 输出.json]"),
        ("tools/工具脚本/gputest.py", "GPU 测试", ""),
        ("tools/工具脚本/comsol单次执行脚本.py", "旧六参数单次求解，非七参数主线",
         "--Ta 值 --Twa 值 --Tb 值 --Ts 值 --Tt 值 --Tad 值 --outdir 新目录"),
        ("tools/工具脚本/consol500组参数.py", "旧批量求解，默认 500 组", "[--num-samples 数量]"),
    ],
    "legacy": [
        ("tools/工具脚本/COMSOL模型探查/" + name, "历史模型探查，先核对脚本内路径", "")
        for name in (
            "analyze_mph_with_java.py", "analyze_plate_fin_model.py", "compare_models.py",
            "detailed_mph_analysis.py", "export_mph_to_java.bat", "extract_mph_xml.py",
            "extract_mph_zip.py", "quick_extract.py",
        )
    ] + [
        ("tools/工具脚本/remove_empty_folders.ps1", "会删除目录，非日常入口", ""),
        ("legacy/旧六参数流程/模型脚本/CNN_CBAM_GAP_模型定义.py", "旧六参数 CNN 模型定义", ""),
        ("legacy/旧六参数流程/模型脚本/CNN_CBAM_训练.py", "旧六参数 CNN 训练，会写结果", ""),
        ("legacy/旧六参数流程/模型脚本/CNN_CBAM_预测.py", "旧六参数 CNN 预测，需要历史权重", "--case-id 算例编号"),
        ("cnnstep1.py", "兼容旧模型导入", ""),
        ("cnnstep2.py", "兼容旧训练命令，会写结果", ""),
        ("cnnstep3.py", "兼容旧预测命令，需要历史权重", "--case-id 算例编号"),
    ],
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", choices=GROUPS, help="仅列指定组：论文、模型或历史工具")
    parser.add_argument("--check", action="store_true", help="仅检查入口是否存在，缺失时返回 1")
    args = parser.parse_args(argv)
    total = missing = 0
    print(f"项目根目录：{ROOT}（仅索引，不运行）")
    for group, items in GROUPS.items():
        if args.group and group != args.group:
            continue
        print(f"\n[{group}]")
        for path, note, usage in items:
            total += 1
            if args.check:
                exists = (ROOT / path).is_file()
                missing += int(not exists)
                print("OK" if exists else "MISSING", path)
            else:
                print(f"{note}：{path} {usage}".rstrip())
    if args.check:
        print(f"入口检查：{total - missing}/{total}，缺失 {missing}。不验证运行环境。")
    return int(missing > 0)


if __name__ == "__main__":
    raise SystemExit(main())
