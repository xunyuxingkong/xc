# Agent B 交付报告（2026-12-17，B-1~B-4）

依据 `docs/reports/integration/agent-b-tasks-20261217.md`。真题/答案只进私有 staging，本报告只记 ID、计数、哈希与结论。契约 G1-D1-R5 未改，正式根未写，G4 未执行（待用户授权）。

## B-1 四川 2025 #60/#61 补交 — 批次 K6-ZT-005

- 位置：`xc-private-content/staging/batches/K6-ZT-005/`，8 个文件；manifest SHA256 `6789ce9c0313c70f908214070b6e7333da2e31c129842d97ebd4e3dbe51e8b8a`。
- 内容：2 条 unclassified question（Q-ZT-CNSC-2025-TONGKAO-060/061）+ 2 occurrence + 2 题图 asset + slot_map 2 行 + paper_revision 伴随文件。`classification_status=unclassified`、`primary_node_id=null`、`related_node_ids=[]`、`node_links=[]`、draft；slot_map `basis=unclassified`、`cross_module=false`、`matched_label=null`；occurrence `number_basis=source_order`。未猜考点；模块归属 logical_reasoning 依据原卷题位区间与相邻题位 overview_table。
- 派生与已导入 #59/#62 同法并逐项复现验证（stem/options/solution/asset 命名）；R5 schema 与 `verify_b_manifest.verify_slots` 均 PASS。
- 计数变化：occurrences 233→235、questions 245→247、assets 46→48、unclassified 0→2。
- **接口缺口（需 A）**：现行 `import_batch` 对已存在 ID 整批拒绝，四川卷 paper 修订（revision 2、observed_slots 98→100、completeness partial→complete，依据 R5 迁移说明「试卷不再因整题缺失而 partial」；2 题未分类不计入节点统计）无法随批导入。伴随文件 `paper_revision.jsonl` 须 A 以 paper 更新机制或重建根时应用，否则整体校验因 observed_slots/题位投影不一致拒绝本批。
- 已知缺口：#60 解析配图沿用既有批次惯例保留源相对路径，未登记 asset（与已导入 16 处解析配图一致）。

## B-2 跨模块 occurrence 样本 — 批次 K6-ZT-006

- 位置：`xc-private-content/staging/batches/K6-ZT-006/`，6 个文件；manifest SHA256 `d16ac353fc6dba878cb5b67e1ac4b3aebce34c31a166f5f469da1aed5adaf0f1`。
- 实测：已导入 233 题中跨模块样本为 0；全量 slot_map 语料 cross_module 行 186，确有真实实例。
- 样本：国考 2012 统考 #2（Q-ZT-CN-2012-TONGKAO-002），卷面模块 general_knowledge（overview_table 1–25），主节点 PT-INS-01-001（political_theory），即校验白名单 `CROSS_MODULE_PRIMARY` 组合；slot_map `basis=slot_override`、`cross_module=true`，补正依据见 slot_map.override_reason 与 question.node_links。schema 与 slot 校验 PASS。
- 试卷记录 partial（expected 135 / observed 1），定位 G3 学习链路样本；是否随 G4 进正式根、或待 2012 整卷批次合并，由 A/集成者决定。source SRC-ZT-CN-2012-TONGKAO 已在 sources.yaml 注册。

## B-3 扩解析首批 + 11 题 reason 补全 — 批次 K6-ZT-007

- 位置：`xc-private-content/staging/batches/K6-ZT-007/`，3 个文件；manifest SHA256 `235ac8edec8b2c266fc8fa89772bd975aa7ce586ffb7469e4676c79263d074ba`。
- 解析：六模块各 1 题 × 3 条（SRC/OWN l1–l8/FAST）共 18 条，analyses 18→36。题位 PT Q-ZT-CNSC-2025-TONGKAO-002、GK Q-ZT-CN-2026-FUSHENGJI-031、VR Q-ZT-CNSC-2025-TONGKAO-033、QR Q-ZT-CN-2026-FUSHENGJI-066、LR Q-ZT-CN-2026-FUSHENGJI-101、DA Q-ZT-CN-2026-FUSHENGJI-116。schema 全 PASS，结论与来源答案一致，draft。
- 缺口如实登记：PT 题 references 为空（节点规则不贴合，宁缺毋滥）；VR 题节点名实差异已在解析注明；本批未新增 strategy/variation/link（现有策略适用条件未逐题核验到新题，不硬挂），策略扩覆盖下一批。
- 11 题 node_links reason 已补全为 revision 2 伴随文件 `question_revisions.jsonl`（国考 2026 #56–65、#76，依据 b-g0-n01-n03-review-20261216 §4）；同 B-1，须 A 以 question 更新机制应用。

## B-4 旧 manifest schema 基线 — 已查清，书面决策

- `int-20261216-001` 清单登记的 `question.schema.json`（99568687…/10288 B）并非 R4/R5 之外的第三版：它正是清单登记的 public_commit `e1e0871` 处 R4 schema 的 **CRLF 版**（LF 版 9784 B、504 行，CRLF 后 10288 B，SHA256 逐字吻合）。清单其余登记文件逐项验证均为该提交的 LF/CRLF 形态。
- 决策：历史清单无误，**不改写为 R5 基线**；后续 B 交付另出 R5 基线清单并注明行尾口径（建议哈希以 LF 规范形为准、bytes 记实际文件），避免跨平台误判。不阻塞 B-1~B-3。

## 待 A/用户

1. A：处理 paper/question 修订记录的更新机制（B-1、B-3 伴随文件），随后重跑 G3 隔离导入（K6-ZT-004 主批+5 增量 → 005 → 006 → 007 顺序建议），新 run 证据包。
2. A/集成者：K6-ZT-006 样本是否进正式根。
3. 用户：G4 增量导入授权（未授权前 B 不写正式根）；本报告与任务清单的提交由用户决定。
