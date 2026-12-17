# Agent B 下一阶段任务（2026-12-17 派发）

背景：G3 已 PASS（10/10，B 已签署 G3-09），G4 已导入正式根 `D:\文档\xc-data-root`（233 occurrences / 245 questions / 18 analyses，全国 2026 副省级 135/135，四川 2025 98/100），四组改动已推送，CI run #5 全绿。契约现行 `G1-D1-R5`。A、B 同步推进，B 任务如下，按优先级：

## B-1 补交四川 2025 #60/#61（新 G2 批次）
- 两题源材料无考点标注，按 R5 无考点路径交付：`classification_status: unclassified`、`primary_node_id: null`、`related_node_ids: []`、状态保持 draft；manifest slot_map 行用 `basis: unclassified`、`cross_module: false`、`matched_label: null`，答案/answer_status/content_sha256 照常必填。**禁止猜考点。**
- 交付为新批次（不要改已导入批次），附 manifest + 哈希；occurrences 将 233→235。
- 交付后通知 A：A 重跑 G3 隔离导入 + 经用户授权后 G4 增量导入。B 不要自行写正式根。

## B-2 跨模块 occurrence 真实样本
- A 侧长期 BLOCKED 项：提供至少 1 个真实跨模块 occurrence 样本（同一 question 在不同 paper/模块出现，或 occurrence 跨模块归属），走正常批次交付，附来源依据。禁止为凑样本编造出处；若现有材料确无跨模块实例，书面说明并给出候选卷目。

## B-3 扩解析/策略覆盖
- 现状：233 道真题仅 18 条 analyses、6 strategies / 6 variations / 6 strategy_links。按六模块均衡扩充，优先全国 2026 副省级与四川 2025 已导入题。
- 每批交付附 manifest；node_links 的 reason 写完整（G3-09 观察项：11 道全国题 reason 过简，本轮顺带补全或在新批次中修正）。
- 内容保持 draft，稳定 ID 不变，不改已冻结 schema/契约。

## B-4 旧 manifest schema 基线决策（与 A/集成者共同）
- `int-20261216-001` manifest 的 `question.schema.json` 基线既非 R4 也非 R5。请 B 确认该批次实际所用 schema 来源，提出：按 R5 重取基线，或新出 R5 基线 manifest。结论书面记录，不阻塞 B-1~B-3。

## 约束（不变）
- 不改软件/脚本/schema/契约（A 域）；不并发编辑 A 正在改的核心文件。
- 真题/答案/受限材料只进私有 staging，不进公开仓库；不编造来源、答案、考点、完整度。
- 每批交付写清：批次名、文件数、manifest 指纹、计数变化、已知缺口。
