# D1 增量契约、查询投影与批量导入（G1）

基线为 `7bfbe24`（main）。本轮只实施 D1，未提交、未推送；工作区原有的 4 个 knowledge 未提交改动保持不动。

## 契约决策

- **题位采用单一 `occurrence` 实体**，不拆 slot + occurrence 两层。`question_id` 可为 `null`，此时 `completeness` 必须为 `missing` 且必须写 `reason`；缺题题位永不生成可计分题。
- **`question` 保持 `schema_version` 2**，新增字段（`answer_status`、`answer_dispute_reason`、`node_links`、`source.verification_state`）全部可选，现有 12 题零迁移。
- **新实体统一 `schema_version` 1**：`occurrence`（`questions/occurrence/`）、`analysis`（`questions/analyses/`）、`strategy_link`（`questions/strategy_links/`）、`strategy`（`knowledge/learning/strategies/`）、`variation`（`knowledge/learning/variations/`）。
- **答案状态**：`provided | unknown | disputed | ambiguous`。非 `provided` 时 `correct_answer` 可为空、必须写 `answer_dispute_reason`、不得登记 `grading`，且不进入自动计分。
- **来源核验**：`source.verification_state` 与 `source.verified` 必须一致；草稿允许填写考试信息，只有 `published` 才强制 `verified`。这解除了真实题导入的硬阻塞。
- **选项顺序**：`option_key_map` 为「本卷键 → 规范键」一一映射，`answer_in_paper` 经映射后必须等于规范答案；无映射时不得登记本卷答案。

## 代码改动

- `scripts/catalog.py`：登记新记录类型与 learning 类型。
- `scripts/validation.py`：新实体解析与唯一性、题位守恒、选项映射一致性、跨实体引用、解析/套路/变式规则、答案状态与计分资格；素材校验支持待写入字节（供 dry-run 使用）。
- `xc/projections.py`（新增）：`public_question`、`public_occurrence`、`analysis_outline`、`is_gradable` 四个答案安全投影。
- `xc/repository.py`：投影版本升到 2；新增 `paper_occurrences`、`analysis_index`、`question_strategy_index`、`variation_members` 四张派生表，与 `entries` 在同一事务内重写；新增 `paper_slots`（题位 LEFT JOIN，缺题题位保留）、`paper_slot_questions`、`analyses`、`question_strategies`、`strategy_questions`、`variations`、`occurrence_counts`；`get`/`search` 对 `occurrence` 与 `analysis` 一律脱敏。`learning_snapshot` 与 B5/B6 路由未改。
- `xc/training.py` / `xc/exams.py`：非 `provided` 的题在练习入口、模考冻结和 `grade()` 三处被拒绝；自定义组卷的候选池排除这类题。
- `scripts/import_batch.py`（新增）：staging 批次导入器，默认 dry-run 输出逐文件 diff 与 SHA256，`--apply` 走既有文件事务单事务写入；ID 冲突、批次内重复、引用缺失、Schema 不合法、路径越界、现有资料未通过校验时整批拒绝；不自动升 `published`；题目只能关联草稿知识节点并自动补齐反向 `question_ids`。
- `scripts/contract_package.py`（新增）：生成并校验 G1 只读契约包 `snapshots/contracts/g1-d1/`。

## 真实测试结果

| 项 | 结果 |
| --- | --- |
| `scripts/validate.py` | 通过：373 分类、29 节点、29 公式、14 方法、12 题 |
| `tests/data` | 206 PASS（新增 93 项：D1 契约 41、查询 21、答案隔离 10、导入器 22、fixture 19，另有 1 项随既有测试调整） |
| `tests/math` | 25 PASS |
| `tests/desktop` | 46 PASS（需 `PYTHONPATH=data/desktop-poc-deps`；KaTeX 回退日志为预期） |
| 契约包 `verify` | 通过：47 个文件哈希一致，9 个合法样例整库校验通过，14 个拒绝样例全部被拒 |

`data/user.sqlite3` 未被本轮任何测试触碰，全部测试使用临时目录。

## 未验证项

- 真实题库尚未导入；本轮只用合成 fixture 与契约样例验证。
- 未在 Qt 客户端做 D1 新入口的界面验证（原卷树、深度解析阅读属 D2）。
- 导入器的附件分支只用合成 PNG 验证过 SHA256 与路径规则，未跑真实 1663 张图。
- 未做大批量性能基准（7575 题位规模）。

## 回退方法

- 索引：删除 `data/index.sqlite3` 后重启客户端即可重建，投影版本变化会自动触发。
- 代码：撤销本轮涉及的 `scripts/`、`xc/`、`schemas/`、`tests/` 改动即可；旧数据不依赖任何新字段。
- 契约包：`snapshots/contracts/g1-d1/` 为只读快照，可整体删除后用 `scripts/contract_package.py build` 重建。
- 用户库：本轮无数据库迁移，无需回退。
