# 实验与证据索引

registry.json 是已有实验产物、论文及历史研究的统一路径清单，不含模型原始数据副本。外部 COMSOL 2027 实验路径由检查时显式配置，不将设备盘符写死在登记。参见 [登记检查](../data/README.md)。


## 新实验怎么放

每次真实补算或对照研究使用 [标准实验模板](templates/标准实验模板/)。先明确使用哪一个模型、哪一套输入与求解设置，再执行研究，不复制原先的大型数据。

```powershell
python -B workflows/project.py experiment-new 三维顺流网格检查 --plan
python -B workflows/project.py experiment-new 三维顺流网格检查
python -B workflows/project.py experiment-new 三维顺流网格检查 --date 20261229
```

前一条只读计划，后二条是示例实际创建命令，请任选一种，不连续创建相同日期。创建目录位于 `experiments/runs/实验名称_YYYYMMDD/`，包括：

1. 01_计算设置：记录实际设置、求解版本、计算口径。
2. 02_输入数据：记录已有数据、模型、权重的位置和来源。
3. 03_计算结果：真实结果与日志；失败也保留。
4. 04_图表：从真实结果绘制的图表和数据出处。
5. 05_结果说明：结果核验、解释和下一步。

`metadata.json` 记录实验身份、创建时间、模板/源码指纹。模板不填模拟数值；新实验状态为“已创建，未计算”。**这不是研究结果，也不会自动登记入现有证据 registry.json。** 实算通过核验后才登记有价值的证据。已有同名同日目录不会覆盖。

本机 run 目录的结果和大输入默认不会进入 Git；仅根部 README 与 metadata.json 可作为小型记录纳入版本管理。已保存的真实模型、数据与结果继续保护原样。

[从头到尾看懂项目](../docs/1.0_项目介绍/1.1_研究全过程.md)

## 按研究步骤查找真结果

| 研究 | 正式登记 ID | 证据性质 |
|---|---|---|
| 修正固定功率数据/训练 | corrected_fixed_power_dataset, corrected_e30_train | 修正数据及 30 轮训练配置和指标 |
| 修正代理优化/独立复核 | corrected_de, corrected_de_verification | 代理寻优、独立复算 |
| 七参数敏感性 | corrected_sobol_20261216 | 修正代理计算，不是新增 CFD |
| L16 正交 | l16_tt_20261216 | 16 个实算含日志 |
| 二维网格和候选验证 | two_d_coarse_order2, two_d_candidate_equal_flow | 独立核查 |
| 三维顺流 | streamwise_fixed_mass_20261217, streamwise_fine_campaign | 历史固定流量试算与作业状态 |
| COMSOL 2027 中细网格 | fine_native_manifest, fine_independent_readback, fine_comparison_excel, external_2027_run_state, external_2027_workflow, external_2027_comparison_csv | 保存解及验收证据；不宣称网格无关 |
| 历史六参数及 PINN | legacy_six_parameter, legacy_pinn, legacy_archive | 历史保留 |

通过项目根目录统一命令查看所有资产 ID、位置与存在状态；外部结果根可用参数替换：

```powershell
python -B workflows/project.py assets --external-root D:/COMSOL2027_Remediate_20261229
```

结果目录原地保留，旧脚本大量依赖原路径，现有 output 与历史实验不是本次新建 runs 的复制品。后续新实验优先进入 runs；正式登记后才引用。不要按名称或日期自动判断结果是否可入论文。
