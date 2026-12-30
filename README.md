# 散热器冷却通道优化研究

这个项目研究的是：怎样改变散热器内部翼型柱的形状和排列，让空气带走更多热量，同时不过度增加风阻。

**项目怎么做：** 画结构 → 用 COMSOL 计算风和热 → 用真实模拟样本训练预测模型 → 自动寻找更好的结构 → 回到 COMSOL 重新核对 → 检验三维散热器的效果。

![散热器研究全过程](docs/assets/项目研究全过程.png)

[从头到尾看懂项目（图文说明）](docs/1.0_项目介绍/1.1_研究全过程.md) · [当前项目目录说明](docs/1.0_项目介绍/1.3_文件位置.md)

[按编号浏览全部说明文档](docs/README.md)

## 00～07：按研究顺序读项目

| 顺序 | 看什么 |
|---|---|
| [00 项目总览](docs/1.0_项目介绍/1.1_研究全过程.md#00-项目总览) | [运行入口](workflows/) · [项目实际目录](docs/9.0_历史记录/9.1_目录整理/9.1.8_实物归并验收_20261230.md) |
| [01 结构设计](docs/1.0_项目介绍/1.1_研究全过程.md#01-结构设计) | [几何代码](src/airfoil_cfd/geometry/) · [七参数结构](七参数_几何掩码代理优化/) |
| [02 二维计算](docs/1.0_项目介绍/1.1_研究全过程.md#02-二维计算) | [二维计算](src/airfoil_cfd/cfd2d/) · [主线样本](七参数_MLP_CNN流场重建/data/) |
| [03 模型训练](docs/1.0_项目介绍/1.1_研究全过程.md#03-模型训练) | [网络代码](src/airfoil_cfd/surrogate/) · [训练与权重](七参数_MLP_CNN流场重建/) |
| [04 结构优化与复算](docs/1.0_项目介绍/1.1_研究全过程.md#04-结构优化与复算) | [寻优代码](src/airfoil_cfd/optimization/) · [寻优/复算证据](outputs/论文证据链_20261208/) |
| [05 三维验证](docs/1.0_项目介绍/1.1_研究全过程.md#05-三维验证) | [三维代码](src/airfoil_cfd/cfd3d/) · [三维模型结果](comsol_3d_airfoil_radiator/) |
| [06 论文成果](docs/1.0_项目介绍/1.1_研究全过程.md#06-论文成果) | [论文主稿](大论文初稿/) · [图表与证据](thesis/README.md) |
| [07 历史研究](docs/1.0_项目介绍/1.1_研究全过程.md#07-历史研究) | [旧研究](legacy/) · [历史数据](data/raw/) |

**继续做研究：** [标准实验模板](experiments/templates/标准实验模板/) · [新建实验说明](experiments/README.md)。用 `python -B workflows/project.py experiment-new 实验名称` 建立独立目录，无需手工拼凑文件夹，不会启动计算。

## 一套入口做研究

- 查看研究步骤：`python -X utf8 -B workflows/project.py research list`
- 查看指定步骤的计划（不会启动计算）：`python -X utf8 -B workflows/project.py research optimize`
- 查看计算入口与参数：`python -X utf8 -B workflows/project.py cases2d --help`、`python -X utf8 -B workflows/project.py cases3d --help`
- [登记数据](data/README.md) · [模型权重](models/README.md) · [实验结果](experiments/README.md) · [论文与答辩](thesis/README.md)
- 新实验只写 experiments/runs 下新建目录；历史输出与现有训练数据保留原址，先查登记，不复制或覆盖。固定功率修正模型和历史 Nu/f 模型分别登记，不混用。

## 快速找文件

- `src/`：正式代码，包含画结构、计算、训练、找最优方案、结果处理。
- `workflows/`、`configs/`：运行入口和计算设置。
- `data/`、`models/`、`experiments/`：数据、模型及实验位置说明；当前七参数和三维研究文件保留在各自目录。
- `outputs/`：已完成的实验和论文数据。
- `thesis/`、`大论文初稿/`：参考资料、论文、图表和交付文件。
- `legacy/`、`tools/`：历史尝试、旧结果及辅助工具。
- `tests/`、`docs/`：测试和项目说明。

下面是给需要接着运行和维护本项目的详细说明。

---

## 研究与运行入口
当前论文主线：七参数二维 CFD → MLP-CNN 流热场重建和差分进化 → CFD 复算 → 三维代表性验证。接手时先查现有证据，再决定是否重跑。

| 要做什么 | 去哪里 | 注意 |
|---|---|---|
| 二维 COMSOL | [七参数几何掩码与求解目录](七参数_几何掩码代理优化/) · [运行说明](docs/3.0_操作教程/3.2_运行方法.md) | 此目录保留二维求解入口和历史代理；旧六参数样本不是当前训练集。 |
| 七参数 MLP-CNN | [流热场重建主目录](七参数_MLP_CNN流场重建/) · [环境复现](docs/3.0_操作教程/3.1_环境安装.md) | 这里是当前模型主线。历史 50 轮主模型、消融、修正重算是不同批次。 |
| 三维 COMSOL | [三维模型目录](comsol_3d_airfoil_radiator/) · [运行说明](docs/3.0_操作教程/3.2_运行方法.md) | 三维是代表性迁移核验，不是全局优化。 |
| 填论文表和图 | [论文证据与初稿表号索引](docs/4.0_研究成果/4.3_论文图表来源.md) · [验证输出](outputs/论文证据链_20261208/) | 先按图表用途和工况找数据，不按文件名或其他稿的表号猜。 |

[七参数 PDE/PINN 目录](legacy/七参数_PDE_PINN尝试/) 保留部分 p/U/T 场数据及探索记录，不是论文的默认训练入口。旧六参数脚本和归档结果仅用于追溯。目录迁移参考 [目录说明](docs/1.0_项目介绍/1.3_文件位置.md) 和 [迁移清单](docs/9.0_历史记录/9.1_目录整理/9.1.3_目录迁移清单.md)。

[目录整理 Goal 与回退清单](docs/9.0_历史记录/9.1_目录整理/9.1.4_目录整理目标.md)。

## 工具入口与快速检查

在项目根目录运行 `python -X utf8 -B tools/project_toolbox.py` 列出论文、模型和历史工具。加 `--check` 只查入口文件，加 `--group paper`、`--group model` 或 `--group legacy` 筛选。用 `python -X utf8 -B tools/check_core_artifacts.py` 核对关键模型、结果和证据位置，不启动 COMSOL。

旧答辩材料已合并到[历史答辩归档](legacy/归档/历史答辩材料/答辩PPT_20260917/)，不再占根目录。

[项目详细核查记录](docs/9.0_历史记录/9.1_目录整理/9.1.5_项目核查_20261213.md)

### 长期维护：改路径前后都检查

运行 `python -X utf8 -B tools/project_healthcheck.py`，一次核对文档链接、工具入口和关键产物。只有代码、尚未拷贝原始数据的新电脑可加 `--source-only`。检查不联网、不读模型内容、不启动求解。

### 2027 科研工作流升级

- [长期升级计划与验收标准](docs/9.0_历史记录/9.2_工作流升级/9.2.1_升级计划_20261229.md)
- [COMSOL 2027 二维安全批处理与断点续算](docs/3.0_操作教程/3.4_二维批处理与续算.md)
- [COMSOL 2027 运行环境](docs/3.0_操作教程/3.3_COMSOL2027使用.md)
- [三维保存解后处理说明](comsol_3d_airfoil_radiator/README_saved_flow_metrics.md)
- [6/8/12核性能基准与初值复用](docs/3.0_操作教程/3.5_计算提速方法.md)
- [升级验收结果](docs/9.0_历史记录/9.2_工作流升级/9.2.2_升级验收_20261229.md)

### 2026-12-29 目录工程化后的入口

新功能优先放在 `src/airfoil_cfd/` 下维护；`tools/` 与现有中文目录中的历史脚本仍可直接运行。只有一个实现负责相同网络定义、即时更新 DE、COMSOL 运行环境、批处理与后处理指标，旧入口保留兼容转发。已迁移的图表脚本和旧目录可使用统一路径查询找到新位置。

- [正式源码包与兼容入口](docs/5.0_长期维护/5.1_代码维护.md)
- [目录工程化迁移与验收（最终目录树）](docs/9.0_历史记录/9.1_目录整理/9.1.6_目录迁移验收_20261229.md)
- [统一运行入口](workflows/comsol.py) · [二维基准工况配置](configs/cfd2d_baseline.json)
- [数据登记](data/README.md) · [模型登记](models/README.md) · [实验与证据登记](experiments/README.md)
- [论文资产导览](thesis/README.md) · [历史流程导览](legacy/README.md)

以下为真正只读的日常检查（在项目根目录、使用已配置Python环境）：

```powershell
python -B workflows/comsol.py cases configs/cfd2d_baseline.json
python -B tools/project_healthcheck.py
$env:PYTHONPATH = "$PWD/src"
python -B -m airfoil_cfd.data_registry --external-root 'D:\COMSOL2027_Remediate_20261229'
python -B -m pytest -q -p no:cacheprovider
```

原始及派生数据的新批次可存入 `data/raw/` 与 `data/processed/`；历史实物按登记索引查找，已安全归并的目录见最新实物迁移说明，未搬迁的原件仍保留在原位置。新数据文件默认不进普通Git，索引与说明保留。当前使用的模型、虚拟环境、论文与外部工具保持原位置。完整三维建模入口仍按原任务和已验证环境使用，不能因源码模块迁移而混用模型版本或改动实验设置。


### 保护项目

不随意移动仍在使用的原始 CFD 数据、`.mph`、权重、环境、证据目录或 Word；任何归并先核对路径、占用和备份映射。新补算用独立输出目录，记录参数、网格、实际流量和数据来源。Git 不新增大型模型、仿真原始结果、环境或凭证，已有结果以证据索引定位。

## 许可证

本项目沿用仓库中的 `LICENSE`。

## 统一科研项目入口（最终架构）

使用现有 Python 直接运行 `python -B workflows/project.py list` 与 `python -B workflows/project.py doctor --strict-layout`，不安装依赖、不启动求解。完整结构、真实迁移、数据保护和验收见 [全项目架构终验](docs/9.0_历史记录/9.1_目录整理/9.1.7_项目验收_20261230.md)；历史路径可用 `workflows/project.py resolve` 查询，资产登记及迁移原件 SHA 可用 `assets` 与 `verify-relocations` 核验。

后续实体目录归并已实际完成七个额外根目录，见 [实物目录归并验收](docs/9.0_历史记录/9.1_目录整理/9.1.8_实物归并验收_20261230.md)。此前报告中的原路径/保留范围是当时记录。
