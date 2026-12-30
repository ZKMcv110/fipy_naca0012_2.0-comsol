"""依据已完成的结果生成中文实验报告与论文补充片段，不编造未完成数据。"""

import json
from pathlib import Path

import numpy as np

from preflight import HERE
from summarize import REPORTS, load, main as summarize


def validation_fragment(summary):
    rows = [load(p) for p in sorted((HERE / "validation").glob("point_*.json"))]
    table = "\n".join(f"| {r['point_id']} | {r['params']['Ts']:.2f} | {r['params']['Tt']:.2f} | {r['Nu_label_relative_error']*100:.2f}% | {r['f_label_relative_error']*100:.2f}% | {r['score_label_relative_error']*100:.2f}% |" for r in rows)
    errors = summary["prediction_errors_percent"]
    return f"""**补充实验一：九点独立预测检查**

本次补充实验固定既有模型权重及归一化记录，采用Ts的0.5、1.0、1.5与Tt的0.5、0.85、1.2组成九个检查点，其余五参数按表2-2固定。检查点与1000组数据的七参数逐项核对，在绝对容差 $10^{{-6}}$ 下无重合，未用于本轮重新训练或调参。全部九点均完成新的COMSOL稳态计算，结果见表2-3和图2-8。

**表2-3 九点独立检查的预测相对误差（以CFD标签值为分母）**

| 检查点 | $T_s$ | $T_t$ | Nu标签误差 | f标签误差 | 综合评分误差 |
|---|---:|---:|---:|---:|---:|
{table}

九点Nu标签、f标签和综合评分的平均相对误差分别为{errors['Nu']['mean']:.2f}%、{errors['f']['mean']:.2f}%和{errors['J']['mean']:.2f}%，最大相对误差分别为{errors['Nu']['max']:.2f}%、{errors['f']['max']:.2f}%和{errors['J']['max']:.2f}%。这些结果说明冻结模型在该双参数子空间内能够近似预测所定义的标签，但边界检查点仍有较明显偏差，不能将单点较小误差扩展为全部工况的精度保证。

![图2-8 九点独立预测检查](supplement_20261207/图2-8_九点独立预测检查.png)

**图2-8 九点独立预测与新CFD标签结果对比**

检查中还发现，旧程序的入口统计集合为边界1、2、3，出口统计集合为边界2、3、4，上下边界被同时纳入长度平均，因而旧标签中的入口平均温度、速度及压降不能直接视为真实入口出口读数。单独核查边界1和4时，九点真实入口均满足293.15 K及5 m/s；九点流量守恒相对误差最大为{summary['validation_mass_error_max']:.2e}，外边界总能量通量与单位深度热输入的相对差异最大为{summary['validation_energy_error_max']*100:.3f}%。这些守恒读数来自独立外边界积分，不替代网格敏感性分析。

为保持与冻结代理模型输出的一致性，以下优化对比使用旧Nu、f标签构造的综合评分J，并另存真实边界温度、压降和能量通量。本轮结果用于说明既有标签体系下的方法可行性，不能作为标准无量纲指标已验证或散热器工程性能优越的证据。
"""


def comparison_fragment(summary):
    rows = summary["comparisons"]
    if len(rows) != 3:
        raise RuntimeError("三组配对实验尚未完成，不生成最终论文结论")
    table = "\n".join(f"| {r['seed']} | {r['A_J_cfd']:.6f} | {r['B_J_cfd']:.6f} | {r['B_minus_A_percent']:+.2f}% | {r['A_search_seconds']:.2f} | {r['B_online_seconds']:.2f} | {r['online_speedup']:.2f} |" for r in rows)
    mean = lambda name: float(np.mean([r[name] for r in rows]))
    std = lambda name: float(np.std([r[name] for r in rows], ddof=1))
    a_calls = sum(r["A_unique_cfd"] for r in rows)
    curve_calls = sum(r["B_extra_curve_cfd"] for r in rows)
    return f"""**补充实验二：三随机种子的两方案搜索对比**

方案A和方案B均按表2-2执行8个体、5代的固定预算搜索，种子分别为42、43、44，逐种子的初始种群完全一致。每次运行均使用独立空缓存，重复参数采用相同的十位小数键值去重；A以真实CFD标签评分评价个体，B以冻结模型预测评价个体。B的初代及各代最优候选在搜索结束后另行复算，复算结果不反馈到搜索中，也不据此重新挑选最终结构。

**表2-4 三随机种子下的最终CFD评分与在线耗时对比**

| 种子 | A最终CFD评分 | B最终CFD评分 | B相对A差异 | A在线时间/s | B在线时间/s | 在线加速比 |
|---|---:|---:|---:|---:|---:|---:|
{table}

表中B在线时间为代理搜索加最终候选的一次CFD复核，A在线时间为真实CFD搜索；二者均在已启动的同一COMSOL服务环境下统计，包含各候选几何重建、网格、冷求解和指标提取。公共服务及模型加载开销单列，不含图像渲染、文件保存或本次验证额外的曲线复核。既有数据生成、模型训练的完整离线耗时未留存，故这里仅报告已有模型条件下的在线加速，不报告端到端加速。

三种子A最终CFD评分的均值及样本标准差为{mean('A_J_cfd'):.6f}±{std('A_J_cfd'):.6f}，B为{mean('B_J_cfd'):.6f}±{std('B_J_cfd'):.6f}；逐种子评分差异范围为{min(r['B_minus_A_percent'] for r in rows):+.2f}%至{max(r['B_minus_A_percent'] for r in rows):+.2f}%，在线加速比范围为{min(r['online_speedup'] for r in rows):.2f}至{max(r['online_speedup'] for r in rows):.2f}。该结果应结合评分损失与时间节省共同解释，不能仅按耗时认定综合优越；三次运行仅支持初步波动观察，不作统计显著性或全局最优判断。

A在线时间的均值及样本标准差为{mean('A_search_seconds'):.2f}±{std('A_search_seconds'):.2f}s，B为{mean('B_online_seconds'):.2f}±{std('B_online_seconds'):.2f}s；逐次在线加速比的算术均值及样本标准差为{mean('online_speedup'):.2f}±{std('online_speedup'):.2f}。这些时间依赖本轮硬件及执行次序，不代表不同平台上的固定倍率。

![图2-9 两方案真实评分轨迹与在线耗时](supplement_20261207/图2-9_两方案真实评分与在线耗时.png)

**图2-9 两方案候选轨迹的CFD评分与实测在线耗时**

图中A曲线为实际搜索保留的最优CFD评分，B曲线为各代预测最优候选的事后CFD复核值，并非B搜索时已知的真实性能，亦未作累计择优。时间对比采用各方案最终在线总时间，不将B的预测调用时间直接与A的真实求解时间混比。本轮A合计{a_calls}次唯一候选CFD求解；B最终候选复核合计3次，额外轨迹复核{curve_calls}次，预测独立检查另计9次。五代为预算上限，不据曲线末段平稳即宣称充分收敛。
"""


def write_report(summary, fragment):
    root = load(HERE / "searches/manifest.json")
    frozen = load(HERE / "frozen_predictions.json")
    audit = load(REPORTS / "execution_audit.json")
    scans = [
        ("辛普森悖论", "逐种子报告配对结果，不仅报告汇总均值。"),
        ("生态谬误", "只讨论该二维子空间和三个种子，不推广全部七变量工况。"),
        ("选择偏差", "九点网格事先写入方案，全部保留；不只展示有利点。"),
        ("碰撞变量偏差", "未使用中介或结果变量作回归控制，不适用。"),
        ("基础率忽略", "非分类诊断研究，不适用。"),
        ("均值回归", "没有基于极端实测结果挑选干预对象，采用固定配对预算。"),
        ("幸存者偏差", "预检查异常记录保留，九点及三组搜索全部纳入；未静默删去坏结果。"),
        ("多重搜索择优", "报告所有九点和三种子；不作显著性检验，不挑最优种子。"),
        ("分析路径自由度", "固定权重、候选网格和DE预算；属于补充探索实验，不声称正式预注册。"),
        ("因果归因", "对比不同评价方式，不据此认定CNN相对纯MLP的独立贡献。"),
        ("反向因果", "不涉及人群关联因果推断；既有模型先固定，再进行新增求解。"),
    ]
    table = "\n".join(f"| {name} | {note} |" for name, note in scans)
    text = f"""# 第二章补充实验报告

## Material Passport

- Origin Skill: academic-research-suite / experiment-agent
- Origin Mode: run + validate
- Origin Date: 2026-12-07
- Verification Status: ANALYZED
- Version Label: chapter2_feasibility_v1
- 实际执行状态：三种子两方案搜索及九点预测检查已完成；不是物理模型全面验证。

## 配置与来源

CPU：Intel Core i5-12600KF，10核16线程；COMSOL 6.3，求解进程分配2核；冻结代理在CPU上使用1个PyTorch推理线程。本轮未重新训练。模型SHA-256：`{frozen['model_sha256']}`。完整配置、检查点、预测及代码哈希分别保存在实验目录的`frozen_predictions.json`、`execution_provenance.json`和`searches/manifest.json`。

几何与物理场复用原始单工况程序建立的隔离模板，采用原自动网格档位4；本轮记录的三角形单元数范围为{audit['mesh_triangles_min']}—{audit['mesh_triangles_max']}。每次重建几何、生成网格并清除既有解数据后稳态求解，未开展多档网格比较，因此不以该单元数量范围宣称网格独立性通过。

公共COMSOL服务及模板加载耗时{root['solver_startup_seconds']:.2f}s，代理模型加载耗时{root['predictor_startup_seconds']:.2f}s，均单列。运行次序为A42、B42及事后复核、A43、B43及复核、A44、B44及复核，未随机化运行顺序，计时具有环境依赖性。

## 结果

{fragment}

## 11项方法与统计误读检查

覆盖11/11项；本报告只进行描述性统计，不输出p值，不宣称显著优势。

| 检查项 | 对本实验的处理及限制 |
|---|---|
{table}

## 异常与未解决事项

独立记录审计通过：逐种子两方案初始种群一致，每次搜索48次目标调用，模型权重、归一化文件及原1000组数据哈希未改变。共核查{audit['verified_cfd_records']}条新增有效CFD记录，其流量守恒相对误差最大为{audit['all_records_mass_error_max']:.2e}，外边界能量通量相对热输入的差异最大为{audit['all_records_energy_error_max']*100:.3f}%。原始单工况诊断另计，不计入方法对比预算。预算、原始记录与评分复算见`reports/execution_audit.json`。

原始单工况预检查成功求解，但按旧命名集合提取的入口平均读数不满足设定值；边界审计确认真实入口本身正确，问题来自统计集合包含上下边界。预检查日志、异常标记及`boundary_audit.json`全部保留。正式补充实验同时输出正确边界读数与旧标签，未修改旧训练数据、原模型或原始论文。

原有Nu标签尚缺换热面积归一化，f标签亦非真实进出口压降归一化。因此本轮只能报告旧标签评分下的流程与在线效率，不能替代标准Nu/f修正、实验或文献验证、网格独立性和含浮力计算。五代及三个种子不构成充分收敛或统计显著性证据。仅对中心点做了与独立启动原始程序的数值一致性检查，不声称全部实验已由另一软件或独立研究者复现。

## 输出索引

- `reports/九点独立预测检查.csv`：逐点预测、CFD、误差及真实边界读数。
- `reports/三种子两方案对比.csv`：最终评分、参数、计时、调用次数和真实压降。
- `validation/point_*.json`、`searches/seed_*/`：逐点和逐次评价原始记录。
- `validation/center_case.mph`与`searches/seed_*/B_proxy/final_candidate.mph`：中心点及代理最终候选模型。
- A目录下`last_evaluated_case.mph`只是最后评价的工况，不冒称最终最优模型。
- 本轮不更新Word。
"""
    (REPORTS / "第二章补充实验报告.md").write_text(text, encoding="utf-8")


def main():
    summarize()
    summary = load(REPORTS / "summary.json")
    fragment = validation_fragment(summary) + "\n" + comparison_fragment(summary)
    (REPORTS / "paper_results_fragment.md").write_text(fragment, encoding="utf-8")
    write_report(summary, fragment)
    print("实验报告和论文结果片段已生成")


if __name__ == "__main__":
    main()
