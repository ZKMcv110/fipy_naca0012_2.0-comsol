# 三维已保存解指标提取（当前流程）

**28** 用于一个已求解模型，**29** 用于归档中的六组工况。命令仅打开已保存的解并积分，不运行研究、修改物理输入或覆盖 MPH；输出必须为新文件。默认使用已验证的项目 COMSOL 2027 运行环境。读取保存解仍占许可证及内存，须在其他求解结束后串行执行。2026-12-29 两份细网格保存解已真实只读验收，详见下文。

```powershell
python 28_batch_postprocess_metrics.py --input PATH.mph --output NEW_METRICS.json --case baseline --grid repaired --dataset dset2 --reference-profile hybrid-hotspot-12x3mm-chip3x3
python 29_batch_postprocess_all.py --input-dir SIX_CASE_ROOT --output-dir NEW_RESULTS_DIR --reference-profile hybrid-hotspot-12x3mm-chip3x3
```

显式参考配置仅适用于脚本26的混合热点几何：风道长12 mm、入口12×3 mm、芯片3×3×0.1 mm、参考导热系数0.026 W/(m K)。会核查进出口间距、入口面积与芯片体积。不能将这些参考尺寸用于360 mm风道或其他模板。必须存在命名的进出口及芯片选择，并且只有一个已求解稳态。多数据集、多外层解或多值不会静默合并，需先明确选定单状态解。该流程不计算内部截面最大流量偏差、网格收敛或不确定度。

- 入口体积流量为速度与外法向点积的负积分；实际截面平均速度等于入口体积流量/实际入口面积；有效密度等于入口质量流量/入口体积流量。名义U0单独记录，绝不用于归一化实际结果。质量、体积残差的分母及单位分别处理。
- 静压降为入口表面平均静压减出口表面平均静压（Pa），保留符号。流体功率为Δp×体积流量（W），不是风机电功率。
- 芯片等效热阻为（芯片体积平均温度−指定入口温度）/热源功率（K/W）。等效Nu基于芯片投影面积与相同温升，不是局部壁面Nu平均值。Darcy f=2Δp Dh/(ρ_bulk U_bulk² L)，长度一律为米。
- 对全部外部边界积分ht.nteflux（10阶），能量残差=向外热通量−热源功率（W）；不能将仅进出口热通量当作全域守恒。
- 同工况配对使用flow_metrics_si.same_flow_pec。不同数据结构、参考配置、流量、参考尺寸、功率或入口温度时拒绝计算。该Nu/f综合指标不是实际风机节能量，更不是历史热阻/压降比或二维目标J。
- 脚本05、15、30仅用于复现历史表格和报告，必须添加 `--legacy-replay`，显式接受旧假设和原输出路径，不用于当前结果。28/29的 `--legacy-version 6.3` 仅选择旧运行环境，不恢复旧公式。

离线测试：在项目根目录执行 `python -B -m unittest discover -s tests -p test_saved_flow_metrics.py -v`。2026-12-29基准/候选的温度、压差、质量与能量记录来自原生stdout日志；测试中的恒定密度体积流量转换仅为测试样例，不是重新积分的实测数据。


## 实际保存解验证（2026-12-29）

COMSOL 2027.0.0.305、明确选择 dset2/sol2 的基准和候选细网格保存解，均由新 process() 接口真实只读积分成功。Tavg/Tmax、静压降、入口/出口质量、全外界能量与原生日志一致；另行控制体审计核查了26个内部切面、局部连续性和空气低温体积分数。源、网格及结果文件 SHA256 未变，未重新进行仿真。两例原能量 0.10% 门槛通过、内部 1% 门槛未过，不能称网格无关。见 [工作流验收第七节](../docs/9.0_历史记录/9.2_工作流升级/9.2.2_升级验收_20261229.md) 及实际输出目录 manifest.json / fine_independent_readback.json。

## Engineering layout

The implementations now live under `src/airfoil_cfd/postprocess/`. The legacy filenames 28/29 and regular imports are thin aliases to the same package modules; no physics code is duplicated. From the repository root:

```powershell
$env:PYTHONPATH = "$PWD/src"
python -B -m airfoil_cfd.postprocess.batch_metrics --help
python -B -m airfoil_cfd.postprocess.batch_all --help
```

A separately installed package resolves its project via the absolute `AIRFOIL_CFD_PROJECT_ROOT` when the source checkout is not its installation location. Existing result paths and explicit --reference-profile/--dataset flags remain unchanged. The historical replay scripts are not migrated to current metric conventions.
