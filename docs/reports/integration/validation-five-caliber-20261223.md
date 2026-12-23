# validation 五口径调整 + checker 发布后模式（2026-12-23）

基线远端 `6119931`（首批发布后）。用户批准按五口径调整规则，
不补来源核实、不伪造 verified。

## validation（scripts/validation.py）

- published 非原创题来源 unverified：reference 标注整理版/回忆版/
  未认证/非官方即可发布（不宣称官方原卷）；未标注仍报错；
  verification_state=disputed 一律不得发布。
- 已发布题 source_ref、已发布解析 source_ref：来源记录标注
  整理版/回忆版等可 unverified。
- 已发布策略：source_refs 可空、可为标注整理版来源；引用节点
  不要求同步 published（节点 draft 保留），引用 deprecated 节点报错。

## checker 发布后模式（engineering/publication.py、cli.py）

- 新增 `--post-publication`：保留题密封解析经授权导入属预期，
  retained_sealed 改为核保留题三解齐全，不再 FAIL；
  analyses_complete 发布后含保留题。发布前模式行为不变。
- human_review_and_authorization 仍恒 NOT_RUN。

## 测试

- test_engineering_publication + test_d1_contract：63 tests OK
  （新增标注可发布/未标注拒绝/争议拒绝/发布后模式用例）。
- scripts/validate.py 通过（492/167/138/14/12）。

## 正式根复验与对齐修正

checker 发布后模式 8 PASS / 0 FAIL / 1 NOT_RUN（human 恒 NOT_RUN），
retained_sealed 预期 FAIL 已翻转 PASS。validation 最小根复验发现
18 题 source.reference 为路径式引用、无整理版标注，标注在来源
注册表 title；题目级检查已对齐为 reference 或 source_ref 注册表
任一标注即合格。解析 54、策略（source_refs 空、引用 draft 节点）
复验通过。
