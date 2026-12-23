# 整改第4步剩余：模考锁定、多解关系、全入口曝光、分区角色门控（2026-12-23）

基线 38ca60f（第3步）。扩样保持暂停。

- 分区角色门控：注册表 v1（family/subfamily/partition）解析修复，此前解析器只认 family_id、正式根注册表实际不生效。未见池仅全部条目为有效 reserved 且单族者可入；teaching/training/counterexample/excluded/pending/未知角色一律不进池，未曝光的教学/训练/反例题不再可能被抽为未见。多族键 83 题处置：多族成员身份歧义、隔离不可证，整题排除未见池（multi_family），待 B 消解为单族后才可入，不猜族。414 题/118 族有效 reserved 池口径不变，代码侧按角色再过滤。
- 模考锁定复验：题集补锁（组集时锁定题标不可计分、current 不出题面不记曝光、state/sets 隐藏对错、skip/record 拒绝，交卷恢复）；历史列表/导出/复习/旧网页列表过滤锁定题（不泄对错/知识点/答案/错因）；锁定身份扩到题族别名（同族异 ID 异 hash 也锁，多族任一族锁定即锁）；损坏快照 fail-closed 不崩入口。
- 多解关系一致性：solution_key 与 link 修订落库（selection_sessions 初选/实际/推荐、selection_change_events 初选/from/to、attempt_context，迁移只加可空列旧 NULL 未知）；裸 strategy_id 命名多条 link 时判定与身份保持未知，不再绑第一条；同法 solutions/begin 按 link_id 区分、裸多义拒绝；候选第一步同策略多解带解法键可辨；推荐身份确定性排序并存 link/solution。
- 全入口曝光复验：同法题面展示即记曝光（begin 前/缺图已接触、重入幂等）；复习详情记 answer 曝光与历史同口径；模考改逐题展示记曝光，创建整卷不再全记，未打开/分段锁定题位不曝光；题库/专项列表与原卷树标签去掉题干（浏览整页/展开整卷不污染未见集），只打开预览才记；题库/专项 reload 不再自动选中首题烧曝光；题库预览曝光带 entry/scope=options 与题族。
- 测试：新增 test_rectify_step4（分区角色/多族/注册表解析、题集锁定、复习曝光、多解身份全程与裸多义）；相关模块逐个单跑（见提交说明），validate 通过。
- NOT_RUN：全量 data tests、CI（待手动/每日）、Windows 实机、真实题/真实用户；正式资格仍 0。面板旧缓存清除（选法复盘/辨型预览残留）与结果页 scope 升级未在本步，记遗留。
