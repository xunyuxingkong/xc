# G1-D1-R6 迁移说明

- 升级原因：S1 新增 6 个知识节点（159→165），R5 快照 ids/taxonomy 精确比对失效，CI run #12 失败。
- schemas 与 R5 逐字节一致，sources 一致；仅 README、manifest、ids/nodes、ids/references、taxonomy 更新。
- 兼容性：数据格式不变，R5 批次可直接按 R6 验证；新批次 manifest 基线改 R6。R5 包冻结保留不覆盖。
- CI 契约步改指 snapshots/contracts/g1-d1-r6。
