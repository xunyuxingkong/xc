# A 题族分区合并核验与正式根导入（2026-12-23）

扩样暂停。只记 ID/计数/哈希，不含题干/选项/答案。正式资格仍 0。

## 来源核验

- B 报告 `B-family-partition-merge-20261223.md` 已读；合并文件 155 源、2,887 条、140 族，SHA256 `99ecf102a10e8b487696fed55ef5b3b8c69de6dda0b9fef82aff98e1b59cc9c8`，与 B 报告一致。
- 分区计数复核一致：teaching 315 / training 1,156 / counterexample 927 / reserved 466 / duplicate_mate 16 / excluded_unknown 7；唯一 question_id 2,768；同题跨族 83；有效保留 460。

## 格式兼容（原文件不可直接导入）

- `Repository.family_id_for` 读 `knowledge/family-partition.json` 的 `entries[].family_id`；B 合并文件只有 `family`，直接导入映射为空。
- B 文件顶层 `families` 为整数 140，代码按列表迭代会抛 TypeError；顶层字符串值还会污染映射。
- 处置：A 侧生成注册表格式 `family-partition-registry-v1`，元数据收进 `meta` 对象，条目增 `family_id`（`family::subfamily`，无子族时为 `family`），B 语义字段原样保留。注册表 1,551,047 B，SHA256 `b4b5ba01e51b5ecc6af564e352b5aa3bba00c0bb6bffb87749f48a09511d8836`。

## 冲突处置

- 双角色 3 组（增长率混合/一般 2 题、资料综合类计数/扩样子族 1 题）：子族不同，`family_id` 按子族区分；但代码单题单映射（后写覆盖），跨族 83 题同理，只保留一个族键，属已知限制，建议后续代码支持多族键。
- 053 误开 `Q-ZT-CNSC-2021-TONGKAO-070`（invalid_opened）、已曝光保留 2 题（invalid_exposed_elsewhere）、STAGE 占位 3 条：移入 `excluded_entries`，不进 `entries`。053 与占位无族映射（未知族，不能标未见）；已曝光 2 题仅经其 counterexample 行映射到 `增长率::一般` 做曝光分组。
- excluded_unknown 7（含首批 041，待人工定版）与 duplicate_mate 16：移入 `excluded_entries`，不进未见池。
- 18 个英文族名待映射：其 reserved 46 条移入 `pending_entries`，映射定版前不进未见池；英文族 teaching/training/counterexample 行保留作曝光分组。族名归一须 B 定版，A 未擅自映射。
- 041 分区不一致未改，待人工定版。

## 导入与未见池计数

- 已导入正式根 `D:\文档\xc-data-root\knowledge\family-partition.json`（此前不存在），回读大小 1,551,047 B 与注册表一致。
- `entries` 2,812 条（teaching 315 / training 1,156 / counterexample 927 / reserved 414）；`excluded_entries` 29；`pending_entries` 46；合计 2,887 无删行。
- 按 `family_id_for` 语义模拟：映射 2,695 题；未见池（注册表内有效 reserved）414 题、139 个 family_id 组、118 个族，非空。另 46 条英文族 reserved 待映射后入池，有效保留总计 460。
- 限制：代码未见资格目前只查族已登记 + 学习者曝光记录，不查分区角色；teaching/training/counterexample 题在学习者未曝光时仍可能被抽为未见。分区角色门控需后续整改步在 `unseen_reason/next_session` 落地，在此之前未见池计数为分区口径，正式资格仍 0。
