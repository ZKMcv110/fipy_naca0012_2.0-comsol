# 模型资产索引

登记文件 registry.json 指向已有模型/权重目录。不移动、不复制、不自动载入任何 MPH 或权重。参见 [数据资产登记检查](../data/README.md)。2026-12-29 中、细网格修复模型仅是实验保存解，不能据此宣称网格无关。

## 当前研究模型与配套数据

- 修正固定功率模型：`corrected_e30_checkpoint` + `corrected_e30_normalization`，训练输入 `corrected_fixed_power_dataset`，勿与历史模型配套文件混用。
- 论文历史 50 轮：`original_e50_checkpoint`、`field_training_outputs`，保留版本使用证据。
- 独立复算：`corrected_verified_candidate`。
- 2027 中细档：`repaired_baseline` / `repaired_candidate` / `fine_baseline` / `fine_candidate`，同档配对，不宣称网格无关。参见实验登记索引和真实验收记录。
