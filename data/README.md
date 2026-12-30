# 数据资产索引

本目录只保存元数据登记，不复制或迁移模型、CFD 原始结果或训练数据。实际文件在既有路径。

- raw：原始 CFD 导出、样本设计；对混合历史目录以记录的备注为准。
- processed：由原始数据生成的标签、数据集划分、掩码和标准化 NPZ。
- 新数据应在明确的原始/处理分区下另存，添加登记；保留原始数据、处理参数、版本和来源，不覆盖旧数据。
- models 与 experiments 分别登记模型和实验产物。论文和历史资产仍由同一 experiments/registry.json 索引。

在工程根运行（无需 COMSOL）：

```powershell
$env:PYTHONPATH = "$PWD/src"
python -B -m airfoil_cfd.data_registry
python -B -m airfoil_cfd.data_registry --external-root 'D:\COMSOL2027_Remediate_20261229'
```

状态 present 只确认路径和文件类型，不证明数据质量、模型正确性或网格无关；missing / wrong_type 使检查退出1；external_root_required 表示外部证据根尚未配置。没有自动磁盘扫描、数据迁移或复制，也不读资产内容。CLIProxyAPI、凭据、密钥、环境配置及独立子仓库均不纳入登记。

## 当前研究按数据版本选择

- 修正固定功率 1000 组数据：`corrected_fixed_power_dataset`、`corrected_dataset_metrics`、`corrected_dataset_manifest`。用于 2026-12-09 修正 30 轮模型及 Sobol；不替换历史论文样本。
- 历史原始 1000 组：`seven_sample_design`、`seven_1000_labels`、`seven_1000_split`、`seven_cfd_exports`、`field_npz_full`。不能与修正数据混用。
- 六参数、500 组及 PDE/PINN：历史记录，按旧工作流查证，不能混入上述数据集。

查找真实路径和状态：`python -B workflows/project.py assets --external-root D:/COMSOL2027_Remediate_20261229`（在项目根运行，外部目录参数按电脑调整）。正式文件只保留一份；新实验记录引用资产 ID，不复制大型历史数据。
