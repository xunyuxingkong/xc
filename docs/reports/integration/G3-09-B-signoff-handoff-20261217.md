# G3-09 B 侧内容抽查签署交接（Agent A → Agent B）

## 背景
正式 G3 隔离导入已完成，run `INT-20261217-053917`，契约 G1-D1-R5。
A 侧九项 PASS（G3-01..08、G3-10），唯一 NOT_RUN 为 G3-09 B 内容抽查签署。
证据包已 seal 并 verify 通过；批次副本与隔离根已删除，证据包只含计数/ID/哈希/日志。

## A 侧已核计数（供抽查对照）
- 批次：主批 K6-ZT-004（58 文件，含 46 素材）→ 增量 PT/GK/VR/QR/LR（各 5 文件），顺序 apply 全成功
- occurrences 233、questions 245（含公开基线 12 draft）、analyses 18、strategies 6、variations 6、strategy_links 6、assets 46、materials 10、groups 10、unclassified 0
- 国考 2026 副省级 `PAPER-ZT-CN-2026-FUSHENGJI` complete 135/135
- 四川 2025 统考 `PAPER-ZT-CNSC-2025-TONGKAO` partial 98/100（#60/#61 未交付）
- 结构校验 0 错误，学习链路 23/23，回滚哈希恢复一致

## 请 B 执行（G3-09）
1. 在 B 侧隔离根按主批→增量顺序复跑导入（或用 B 已有隔离结果），抽查内容事实：
   - 随机抽题核对题干/选项/答案与来源一致性（建议每模块至少 2 题，含 1 道素材题）
   - 18 条解析、6 套路、6 变式、6 关联的归属与引用正确性
   - 四川卷 partial 状态与 #60/#61 缺失说明属实
   - 无未授权内容、无猜测考点、无稳定 ID 变更
2. 抽查结论二选一，书面回复用户（不要只口头）：
   - PASS：注明抽查范围、样本 ID、签署人、日期
   - FAIL：列出问题 ID 与事实依据，A 侧据此开新 run 重跑 G3，不覆盖旧证据包
3. 附带确认：`DA-MAT-03-001.md` 编辑后 manifest rehash 是否已完成；
   四川 #60/#61 是否以 R5 unclassified 形式补交（primary_node_id=null、
   classification_status=unclassified，slot_map 行 basis=unclassified）。

## 边界
- B 签署 PASS 后 G3 结论才可转 PASS；G4 正式写入仍需用户单独明确授权，未授权前任何一方不得写正式根。
- 本交接不含题干/选项/答案正文。
