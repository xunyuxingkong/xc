# G1-D1-R7 迁移说明

- 升级原因：046 新增 2 个知识节点 DA-RATE-01-003/004（165→167），R6 快照 ids/taxonomy 精确比对失效，CI run #36（schedule，head 98c4172）契约步失败。
- schemas 与 R6 逐字节一致，sources 一致；仅 README、manifest、ids/nodes、ids/references、taxonomy 更新。
- 兼容性：数据格式不变，R6 批次可直接按 R7 验证；新批次 manifest 基线改 R7。R6 包冻结保留不覆盖。
- CI 契约步改指 snapshots/contracts/g1-d1-r7；engineering.cli 与 g3_evidence_pack 默认契约版本同步 R7。
- 已通知 Agent B（内容侧）契约变更。
