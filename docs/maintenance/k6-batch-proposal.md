# K6 首批真实题库批次提案（隔离预检）

日期：2026-12-14。批次：`K6-ZT-001`。本批次**未写入公开仓库**，只在私有资料根生成，并在隔离副本完成导入与校验。

## 1. 批次规模

| 项 | 数量 |
| --- | ---: |
| 唯一引用题位 | 161 |
| 已生成题目 | 121 |
| 已生成题位 | 121 |
| 覆盖试卷 | 43 |
| 生成考试配置 | 43 |
| 覆盖知识节点 | 45 / 63 |
| 延后题位 | 40 |

延后原因（可重叠）：

- 题图题 19；
- 共享材料题 18；
- 无同模块知识节点 5。

## 2. 关联完整性

- 121 条题目均带 `source_ref`、`paper_refs`、`node_links`；
- 121 条题位均带 `paper_id`、`question_id`、`source_locator`、`source_ref`；
- 43 张试卷均带 `source_refs`、`question_number_basis: source_order`、`expected_slots` 和 `observed_slots`；
- 121 个题位全部按 `source_order` 标记，没有冒充原卷题号；
- 隔离副本应用后：知识节点 92、题目 133（12 旧 + 121 新）、题位 121、校验错误 0；
- 索引查询验证：`Q-ZT-CNSC-2026-TONGKAO-070` 可反查到 `PAPER-ZT-CNSC-2026-TONGKAO` 的题位 `70`，`number_basis=source_order`。

## 3. 身份与状态

- 63 个知识节点仍为 `draft`，ID 未改；
- 121 道新题、121 个题位、43 张试卷、43 份配置全部 `draft`；
- 无 `published` 或 `verified` 提升；
- 没有把第三方答案写成官方答案；`source.verified=false`；
- 没有把题图题或材料题伪造成自包含题，而是整体延后。

## 3.1 本轮验证

| 检查 | 结果 |
| --- | --- |
| 正式库结构校验 | 通过：425 分类、92 节点、74 公式、14 方法、12 题 |
| 引用/来源对账 | 164/164 通过；63/63 节点有 `source_refs` 与 `source_locators` |
| 隔离副本应用 | 通过；133 题（12 旧 + 121 新）、121 题位、0 校验错误 |
| 数学测试 | 25/25 通过 |
| 数据/契约测试 | 341/342；`test_d1_fixture` 仍断言 29 个节点，当前 92，属既有测试常数过期 |

`test_d1_fixture` 的失败不是本批数据造成，但会阻止“全绿”声明；应由 A 把断言改为固定 fixture，或按实际节点数读取。

## 4. 需要 A 确认的接口

1. **新前缀**：批次使用 `Q-ZT-*`、`PAPER-ZT-*`、`OCC-ZT-*`、`PROFILE-ZT-*`、`SRC-ZT-*`。若 A 的 ID 注册表要求 `STAGING-*` 或集中分配，应在正式导入前给映射，不在本批次内改名。
2. **部分试卷**：`expected_slots` 为原卷声明题数，`observed_slots` 为本批实际题位；`completeness=partial`。现有校验已接受，但 UI/覆盖率报告需明确“部分卷”不能当作完整模拟卷。
3. **跨模块引用**：5 个题位的唯一引用节点属于政治理论，而题目来源模块是常识判断。现校验要求主节点模块与题目模块一致，故本批延后；不应为导入强行改节点模块。
4. **来源定位**：知识节点 `source_locators` 已采用 `{source_id, locator, note}`。`paper`/`occurrence` 的 `source_locator` 采用 `{path, line_start, line_end}`。若 A 统一字段名，需给迁移规则。
5. **导入边界**：正式运行只能指向私有资料根；公开根不得执行 `--apply`。建议导入器增加显式 `--private-root` 或根目录白名单，而不是依赖调用者记得。

## 5. 代码修改建议（不直接改 `xc/`、`scripts/`）

### 5.1 `scripts/citation.py`

- 索引每条题位增加 `number_basis`、`source_number`、`original_number=null`；
- `citation_line()` 改为“来源序号 + 原卷题号”双字段；
- 校验器遇到「第 N 题」但 `number_basis != original_number` 时报错；
- 测试增加：来源序号冒充原卷题号、标题漏“选调/行政执法”、答案争议状态。

### 5.2 `scripts/import_batch.py`

- 导入前检查目标根是否为私有根；公开根默认拒绝 `--apply`；
- 对 `question.primary_node_id` 与 `occurrence.module` 的模块一致性给出可操作错误（当前已有校验，但错误只报题 ID）；
- 批次清单增加 `source_registry_digest` 和 `paper_source_map_digest`，防止来源注册与题位脱节；
- 允许 `paper.completeness=partial` 时按 `expected_slots/observed_slots` 生成覆盖率，而不是按 100% 卷展示。

### 5.3 `scripts/validation.py`

- 增加“`source_order` 不得写入 `original_number`”的负向测试；
- 增加“节点 `source_locators` 必须与引用行一一对应”的检查；
- 增加“公开根禁止存在 `exam` 来源题目”的部署级检查，或由启动参数控制。

### 5.4 `xc/`

本轮未发现必须修改的读取接口：隔离副本中 `Repository.paper_slots()`、`question_occurrences()`、搜索投影均可工作。若 UI 要显示“来源序号/原卷题号”，只需读取题位字段，不应在客户端推断原卷题号。

## 6. 回退

- 批次目录：`staging/batches/K6-ZT-001/`（私有）；
- 隔离副本：`staging/test-vault-k6/`（私有，可整体丢弃）；
- 公开树未写入任何 K6 题、题位、试卷或配置；
- 回退公开元数据只需恢复 `knowledge/sources.yaml` 与 63 个节点的源字段/引用行，不影响稳定 ID。

## 7. 后续

1. 补 19 个题图题：将题图登记为 asset，按 `figures.yaml` 的 sha256 与授权状态复制到私有根；
2. 补 18 个共享材料题：建立 `material`/`group`，按材料起始行生成 source locator；
3. 处理 5 个跨模块题：确认是补同模块节点还是仅作相关引用；
4. 人工核对原卷题号：当前 0/164，不得先发布；
5. 人工复核 16 张图：当前仅机器核图；
6. 完成 63 个节点的事实核验与数学复算记录后，再讨论 `verified`。
