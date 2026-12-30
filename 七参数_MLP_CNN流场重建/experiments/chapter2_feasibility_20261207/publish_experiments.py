"""将已完成实验补充至现有Markdown副本，保护原稿与其他章节。"""

import hashlib
import importlib.util
import json
import shutil
import sys

from preflight import HERE, PROJECT
from summarize import load

PACKAGE = PROJECT / "大论文初稿/论文最终交付包_20260924"
MANUSCRIPT = PACKAGE / "论文正文_第二章补充修订版_20261207.md"


def actual_settings():
    return r"""**双参数两方案对比验证（补充实验）**

表2-1仅对应单个候选结构，不能单独证明搜索效率和重复运行表现。为补充相应证据，本轮在同一二维阵列模型上完成双参数简化实验，保持五个参数及物理条件固定，只改变 $T_s$ 和 $T_t$。本实验为既有模型上的补充验证，不追溯表述为原大规模数据生成前的预实验；结论仅适用于该二维设计子空间。实际设置见表2-2。

**表2-2 双参数两方案补充实验的实际设置**

| 项目 | 实际设置 |
|---|---|
| 优化变量 | $T_s\in[0.5,1.5]$，$T_t\in[0.5,1.2]$ |
| 固定参数 | $T_a=0$，$T_{wa}=0.4$，$T_b=0.12$，$T_{ad}=0$，$\theta=0^\circ$ |
| 物理设置 | 二维 $3\times8$ 阵列；入口5 m/s、293.15 K，固体体积生热率 $10^7\,\mathrm{W/m^3}$；稳态、忽略重力 |
| 方案A | 直接CFD评价候选结构，DE搜索 |
| 方案B | 冻结ParamToFieldNet性能分支评价候选结构，DE搜索；最终候选由同一CFD模型复核 |
| 固定搜索预算 | 每次种群8，迭代5代，$F=0.7$，$CR=0.8$；种子42、43、44；每次48次目标函数调用，重复点缓存规则一致 |
| 公平性条件 | 逐种子初始种群一致；相同参数范围、DE设置、停止规则和CFD配置；每次运行从空缓存开始 |
| 新增执行状态 | 九点预测检查与三组配对搜索均完成；本轮未重新训练模型 |

本节为避免将程序字段误读为标准工程指标，将沿用旧标签构造的目标值记为 $J$：

$$
J=\frac{Nu_{label}/30.366123}{(f_{label}/0.092996)^{1/3}}
$$

其中参考值在程序中按归一化文件的完整精度读取。$J$与原优化代码的 $\eta$ 字段采用同一计算方式，其数值只在相同标签定义内比较。计算稳定性分别以求解输出和守恒读数、预测误差以及三个种子下的最终评分波动描述；五代曲线仅显示固定预算内的搜索进展，不作为充分收敛证明。

"""


def validation_helpers():
    work = PROJECT / "outputs/第二章补充修订_20261207"
    sys.path.insert(0, str(work))
    spec = importlib.util.spec_from_file_location("chapter2_checks", work / "build_markdown.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def revised_text(before, fragment):
    start = before.index("**双参数两方案对比验证设计（待执行）**")
    end = before.index("## 2.9 本章小结", start)
    after = before[:start] + actual_settings() + fragment + "\n\n" + before[end:]
    after = after.replace("再说明拟开展的小规模两方案对比设计，以区分已获得的流程可行性证据与尚待验证的搜索效率和稳定性。", "再给出实际完成的九点预测检查和三种子两方案搜索对比，分别报告流程可行性、在线效率及初步波动。", 1)
    after = after.replace("压降由入口与出口的平均静压之差取绝对值得到：二维按边界长度平均，三维按入口、出口截面面积平均，不采用单点压力代替平均压力。当前二维脚本导出的 f 字段实际为压降系数：", "标准压降应由真实入口与出口的平均静压之差取绝对值得到：二维按边界长度平均，三维按截面面积平均，不以单点值代替。当前二维脚本的 f 字段采用以下归一化形式，但统计集合包含额外上下边界，其数值应称为原有f标签：", 1)
    anchor = "### 2.4.3 综合性能评价因子"
    warning = "本次补充求解审计进一步确认，原二维程序用于统计的入口集合包含边界1、2、3，出口集合包含边界2、3、4，因而上述标签并非只按真实进出口边界统计。真实入口为边界1、出口为边界4。本轮保留旧标签以检验冻结代理的一致性，同时单独记录真实进出口温度、速度和压降；在修正选择集合、换热面积归一化并重处理标签之前，不将旧f字段解释为标准摩擦因子或真实压降系数。具体审计与新增结果见2.8.6节。\n\n"
    assert after.count(anchor) == 1
    after = after.replace(anchor, warning + anchor, 1)
    marker = "为后续复现和补充验证明确了依据。"
    assert after.count(marker) == 1
    addition = "\n\n本章另完成九个独立检查点和三个随机种子的两方案搜索补充实验，分别给出预测误差、最终CFD标签评分、在线耗时及守恒记录。结果用于评价既有标签体系下的流程可行性和在线效率；标签物理定义修正、网格敏感性及含浮力验证仍需另行完成。"
    return after.replace(marker, marker + addition, 1)


def main():
    assert load(HERE / "searches/manifest.json")["status"] == "complete"
    assert load(HERE / "reports/execution_audit.json")["status"] == "passed"
    helper = validation_helpers()
    before = MANUSCRIPT.read_text(encoding="utf-8")
    fragment = (HERE / "reports/paper_results_fragment.md").read_text(encoding="utf-8")
    after = revised_text(before, fragment)
    assets = PACKAGE / "supplement_20261207"
    names = ["九点独立预测检查.csv", "三种子两方案对比.csv"]
    names += [f"{name}.{extension}" for name in ("图2-8_九点独立预测检查", "图2-9_两方案真实评分与在线耗时") for extension in ("png", "svg")]
    for name in names:
        shutil.copy2(HERE / "reports" / name, assets / name)
    checks = helper.validate(helper.SOURCE.read_text(encoding="utf-8-sig"), after)
    backup = HERE / "reports/论文补充实验前副本.md"
    assert not backup.exists(), "禁止覆盖实验前副本或重复发布"
    backup.write_text(before, encoding="utf-8")
    MANUSCRIPT.write_text(after, encoding="utf-8")
    assert MANUSCRIPT.read_text(encoding="utf-8") == after
    checks.update(helper.validate_markdown_ast(MANUSCRIPT))
    checks["source_sha256"] = hashlib.sha256(helper.SOURCE.read_bytes()).hexdigest()
    checks["source_unchanged"] = checks["source_sha256"] == "0bda379c7be9871fa109b2a4244b3647b6e9248340b0c7557aefc174c2b46d8b"
    assert checks["source_unchanged"]
    (helper.WORK / "checks.json").write_text(json.dumps(checks, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.copy2(HERE / "reports/第二章补充实验报告.md", PACKAGE / "第二章补充实验报告_20261207.md")
    print(json.dumps(checks, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
