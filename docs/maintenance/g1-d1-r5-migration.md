# G1-D1-R5 迁移说明（无考点题位兼容）

## 变更
- `question.primary_node_id` 可为 `null`；新增可选 `classification_status`
  （`classified`/`unclassified`）。缺省视为 `classified`，R4 记录无需迁移。
- `unclassified` 时：`primary_node_id` 必须为 null、`related_node_ids` 必须为空、
  状态不得为 `published`。`primary_node_id` 为 null 时必须显式声明 `unclassified`。
- 用途：来源未给考点标签的原卷题位（如四川 2025 #60/#61）可建题、挂 occurrence，
  试卷不再因整题缺失而 partial；不得为凑分类猜测考点，待原始证据核实后再分类
  （补 primary_node_id 并改回 classified，属内容修订）。
- 导入：`import_batch.py` 跳过 null 主节点；manifest `files.<kind>` 可为文件名数组
  （一批多 strategy/variation 声明），旧单字符串兼容。
- 校验：strategy_link 唯一键改为
  `(question_id, question_revision, strategy_id, solution_key, role)`，
  同一套路 preferred 与 rejected 可并存。

## 回退
- R4 契约包 `snapshots/contracts/g1-d1-r4` 保持不变，可继续校验旧批次。
- 回退到 R4 前须先处理已导入的 unclassified 题目（分类或移除），否则 R4 schema 拒绝。
- 本变更不改任何已有记录、稳定 ID 或 B 侧内容事实。

## B 交付清单（slot_map）配套约定
- 无考点题位在 `slot_map.jsonl` 中显式交付：`classification_status: "unclassified"`、
  `primary_node_id: null`、`basis: "unclassified"`、`cross_module: false`，
  `matched_label` 可为 null；`answer`/`answer_status`/`content_sha256` 仍必填。
- `counts.slot_with_label` 只计已分类行；可选 `counts.unclassified` 须与未分类行数一致；
  `mapped` 含未分类行，`slot_empty_label` 只计未进入 slot_map 的空标签题位。
- `scripts/verify_b_manifest.py` 已按此校验；未声明 unclassified 的空主节点仍拒绝。
