# Taxonomy 4 题候选定版（Agent B，2026-12-23）

扩样暂停、不建新族/新策略；正式资格 **3**。冻结题全排除、reserved 未打开。
只记 ID/计数/判定，无题干/选项/答案。PC 离线，依据本地已曝光核查记录
（275/196 verify + 367 降格登记）与本地既有完整题记录副本逐题定版，未写 PC。

候选来源：partial 第一批 367 的 F 标签错位 4 题
（275 必要条件 3 + 196 图形间 1），367 已挂 rejected 标注登记迁移候选。

## 逐题定版

| question_id | 现 primary | 决定机制（已曝光核查） | 定版 | 新 primary | related |
|---|---|---|---|---|---|
| Q-ZT-CN-2008-TONGKAO-089 | LR-LOG-01-001 充分条件的逆否 | 假设支持-现状维持必要性；形式标记存在但不决定，隐含前提语义与范围/时效共决，否定代入辅助核查 | **迁 primary** | LR-LOG-02-003 前提假设的否定代入 | LR-LOG-01-001（形式标记溯源+回滚） |
| Q-ZT-CN-2024-XINGZHENG-ZHIFA-101 | LR-LOG-01-001 | 前提-否定代入必要性；无形式标记，隐含前提语义与否定代入共决 | **迁 primary** | LR-LOG-02-003 | LR-LOG-01-001（原标签溯源+回滚） |
| Q-ZT-CNSC-2013-TONGKAO-092 | LR-LOG-01-001 | 假设-因果方向必要性；无形式标记，隐含前提语义与因果方向核查共决 | **迁 primary** | LR-LOG-02-003 | LR-LOG-01-001（原标签溯源+回滚） |
| Q-ZT-CN-2024-DISHIJI-071 | LR-FIG-06-002 黑白块与分组分类 | 线穿圆数量与未穿圆连通分组大小交替共决；图形间相接关系 alone 不决定，标签与图面不符 | **保留 primary + 复合属性** | LR-FIG-06-002（不变） | LR-FIG-01-003 元素种类与部分数（原有，数量/连通）+ LR-FIG-06-001 图形间关系（新增，穿圆关系） |

判定原则：

- 275 三题：「必要条件」是问法属性、不是族名（与 thin-taxonomy 定版 §2.12 一致）。
  三题决定机制均为论证隐含前提，形式必要条件翻译（只有才/除非方向核查）
  不决定选项——089 虽有形式标记亦然。故 primary 迁论证假设 node，
  不保留在命题推理 node 冒充形式族证据；367 的 STR-K6ZT275-LR rejected
  标注与此一致，迁移后该标注仍成立（形式族停用）。
- 196 一题：共决题不硬选单一机制。现 primary 已是黑白/分组 node，
  连通分组是分组判据的一腿，保留；数量腿由既有 related LR-FIG-01-003 承接，
  穿圆关系腿补 related LR-FIG-06-001 登记复合属性。迁 primary 到图形间
  会与 367 rejected 判定（关系 alone 不决定）矛盾，迁到数量 node 则丢分组腿，
  均不定版。STR-K6ZT196-LR rejected 标注保留，不作图形间选法证据。

## Companion revision 草案 K6-ZT-376

- `batches/K6-ZT-376/manifest.json`：916 B，SHA256 `593f8ed9…`，
  format `xc-staging-batch-v1` / distribution `private`，
  files 单数键 `question_revision`，counts question_revisions 4 /
  primary_migrations 3 / primary_retained_attribute 1。
- `question_revisions.jsonl`：13,137 B，SHA256 `3cbd92ac…`，4 条完整记录，
  稳定 ID 不变，revision 1→2，全部 draft；仅改
  primary_node_id / related_node_ids / node_links / revision 四字段，
  node_links reason 写明定版依据。Schema 4/4 PASS（A clone question schema + venv）。
- 构建来源：PC 离线，以本地既有完整记录副本（110/114/116 批次副本、
  026 导入输出副本）为底。**A G3 须与正式根现值逐字段对账**：
  除上述四字段外零差异、现 revision 须为 1，不一致即停批重建，
  不得按草案覆盖正式根较新修订。

## 影响与回滚

- 影响：LR-LOG-01-001 primary −3、LR-LOG-02-003 primary +3；
  LR-FIG-06-001 related +1。links/analyses/分区计数不变
  （367 rejected 标注 4 条继续成立）；已曝光状态不变，永不计未见；
  正式资格 3 不变。
- 回滚：撤销 companion revision、恢复 revision 1 记录
  （旧 primary/related/node_links），分区与 links 无需连带回滚。
- 后续：必要条件池其余样本（275 rejected 4 + reserved 3 密封）不在本批，
  整池迁移仍须逐题核；本定版只覆盖已曝光核查的 3 题，不外推。
