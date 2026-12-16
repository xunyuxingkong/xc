# G1 契约包（G1-D1-R4）

只读快照，供内容 Agent 在隔离工作区适配 staging 批次。**不要**直接写入本仓库；
正式导入由集成者在用户授权后执行。

## 1. 契约范围

| 项 | 结论 |
| --- | --- |
| 题目 `schema_version` | 保持 **2**，新增字段全部可选，旧题零迁移 |
| 新实体 `schema_version` | 统一 **1** |
| 题位建模 | 单一 `occurrence` 实体（不拆 slot + occurrence 两层） |
| 权威关系 | 题位→题目→知识/方法→套路/解析→变式，全部由 validator 统一校验 |
| 反向表 | 由索引派生，不维护第二份真值 |

## 2. 新增实体与落盘位置

| 实体 | Schema | 落盘 | ID 前缀 |
| --- | --- | --- | --- |
| 原卷题位 | `schemas/occurrence.schema.json` | `questions/occurrence/*.jsonl` | `OCC-` |
| 深度解析 | `schemas/analysis.schema.json` | `questions/analyses/*.jsonl` | `ANA-` |
| 速解套路 | `schemas/strategy.schema.json` | `knowledge/learning/strategies/*.yaml` | `STR-` |
| 题目↔套路 | `schemas/strategy_link.schema.json` | `questions/strategy_links/*.jsonl` | `QSL-` |
| 变式与反例组 | `schemas/variation.schema.json` | `knowledge/learning/variations/*.yaml` | `VAR-` |

`paper` 与 `question` 只做可选字段扩展，见 `schemas/paper.schema.json` 与
`schemas/question.schema.json`。

## 3. 关键语义

- **题位**：`question_id` 可为 `null`，此时 `completeness` 必须为 `missing` 且必须写 `reason`；
  缺题题位永远不生成可计分题。`completeness` 与审核 `status` 正交。
- **题号**：`number_basis` 说明 `source_number` 的依据：`original_number`（已核对原卷号）、
  `source_order`（上游来源序号）或 `unknown`（口径待核）。可选字段 `original_number`
  仅在核对原卷后填写；`source_order` 下不得把来源序号抄作 `original_number`，
  `original_number` 依据时若填写须与 `source_number` 一致；未核对保持 `null`，
  界面显示「来源序号 N（原卷题号未知）」，不得由序号推算原卷题号。旧记录可缺省该字段。
- **选项顺序**：`option_key_map` 是「本卷键 → 规范键」的一一映射；`answer_in_paper`
  必须经映射后与规范答案一致。没有映射时不得登记本卷答案。
- **答案状态**：`answer_status` 取 `provided | unknown | disputed | ambiguous`；
  非 `provided` 时 `correct_answer` 可为空数组、必须写 `answer_dispute_reason`、
  且**不得**登记 `grading`。这类题可阅读、可归类，但不进入自动计分。
- **来源核验**：`source.verification_state` 与 `source.verified` 必须一致；
  草稿允许填写考试信息，只有 `published` 才强制 `verified`。
- **解析**：`origin` 区分 `source_analysis`（第三方，必须登记 `source_ref`）与
  `own_analysis`（自研）；一题多解用 `(question_id, question_revision, solution_key)` 唯一。
- **套路关联**：`applicability=applicable` 必须 `verification=verified` 且至少一条
  `matched_conditions`；`role=rejected` 必须 `applicability=inapplicable`。

## 4. ID 命名空间

已占用前缀：`Q-`、`PAPER-`、`PROFILE-`、`GRP-`、`MAT-`、`ASSET-`、`SRC-`、
`M-`（通用方法）、`F-`（公式）、`R-`（规则）、
知识节点 `{模块缩写}-{分类}-{模型}-{序号}`。
新实体前缀见上表，**不要**复用 `M-` 表示具体套路。

现有 ID 清单：`ids/nodes.json`、`ids/methods.json`、`ids/references.json`、`ids/records.json`。

## 5. 样例

- 合法样例：`samples/valid/`
- 拒绝样例与期望错误片段：`samples/rejected/` + `expectations.json`

## 6. 验证命令

```powershell
python scripts/validate.py
python -m unittest tests.data.test_d1_contract
python -m unittest tests.data.test_d1_queries
python -m unittest tests.data.test_d1_answer_isolation
python -m unittest tests.data.test_d1_import_batch
python -m unittest tests.data.test_d1_fixture
```

## 7. 批量导入

```powershell
python scripts/import_batch.py <批次目录> --root <资料根目录>            # dry-run
python scripts/import_batch.py <批次目录> --root <资料根目录> --apply    # 单事务写入
```

批次目录含 `manifest.json`（`format: xc-staging-batch-v1`）与各实体文件。规则：

- 默认 dry-run，输出逐文件 diff 与 SHA256；`--apply` 走既有文件事务，失败整批回滚。
- **整批拒绝**条件：ID 与现有内容冲突、批次内 ID 重复、引用缺失、Schema 不合法、
  路径越界、现有资料本身未通过校验。
- 不自动升 `published`；已是 `published`/`deprecated` 的记录直接拒绝。
- 题目可关联仍有效的草稿、已核验或已发布节点，导入器补齐节点的反向 `question_ids`。
- 附件只能写入 `questions/assets/`，超过 25 MiB 或 SHA256 不符即拒绝。
- 受限批次用 `--private-root <受控资料根> --apply` 写入。确认可公开再分发的
  第三方资料用 `--root <资料根> --public-approved --apply` 写入。
- 批次可在清单中提供 `target_hashes`，以目标相对路径映射每个待写文件的
  dry-run `before`（文件尚不存在时为 `null`），写入范围或字节哈希不符即拒绝。

## 8. 迁移策略

- 现有 12 道题、
  1 张卷、159 个知识节点
  **不需要迁移**：全部新增字段可选，`schema_version` 不变。
- 没有题位记录的旧卷继续按 `sequence` 校验；有题位记录的卷按题位守恒校验。
- 索引投影版本为 `2`，旧索引会在下次刷新时自动重建；
  用户学习库 `data/user.sqlite3` 不受影响。

## 9. 兼容矩阵

| 场景 | 行为 |
| --- | --- |
| 旧题（无 `answer_status`） | 视为 `provided`，可计分 |
| 旧卷（无题位） | 按 `sequence` 校验，`paper_slots` 返回 0 |
| 新卷（有题位） | 题位守恒：题位题目集合 = 卷投影题目集合 |
| 旧题位（无 `original_number`） | 原卷题号未核，按 `number_basis` 显示来源序号或口径待核 |
| 同时登记原卷号与来源序号 | `original_number` 与 `source_number` 分开保存，不互相推算 |
| 缺题题位 | 保留在原卷顺序中，`question` 为 `null` |
| 非 `provided` 答案 | 可阅读、可归类，练习与模考入口拒绝 |
| 未核实来源的草稿 | 允许填写考试信息 |
| 未核实来源的已发布题 | 拒绝 |

## 10. 变更通知

本包冻结后，任何 Schema、ID 命名空间或校验规则的变化都必须先通知内容 Agent，
不得单方面变更后继续导入。版本号与全部文件哈希见 `manifest.json`。

`verify --package <契约包>` 校验包内完整性。加上 `--root <资料根>`
会核对 Schema、分类、来源注册表及 ID 清单，再运行样例。新增来源可以改变来源和
ID 摘要，无需变更 Schema。批次 `target_hashes` 另行核对目标文件的实际字节。
