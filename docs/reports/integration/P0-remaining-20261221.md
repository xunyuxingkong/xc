# P0 剩余旁路与 P0-09 修复记录（2026-12-21，基线 b421d84）

范围：P0-credibility 报告剩余项——P0-02 旁路、P0-09 资料根隔离、
P0-04 classify_rows 接入选法/短练/题集。先写失败断言
（tests/data/test_p0_remaining.py，6 项）再修。专项通过不等于学习验收，
真实题/真实用户仍 NOT_RUN。

| 项 | 现状 | 修复 |
|---|---|---|
| P0-02 workbench 题库 | exercises 实例未传 can_reveal，锁定回调不调用 | desktop.py 最小改动传 can_reveal=self.practice.can_practice（PC 上 agent-C 的 open_catalog 改动保留，单独 files.edit） |
| P0-02 同法提交 | method_panel 直调 training.save_answer/submit，服务层不查锁 | 新增 MethodPracticeService.submit_answer：提交前按 attempt 题重查锁，锁定不落评分；面板改走服务 |
| P0-02 原卷按钮 | paper_panel 锁定时主知识点/组题集按钮仍启用 | 两按钮加 not blocked；open_selected/open_knowledge_of_slot/start_drill 动作入口再查 can_reveal，不只靠按钮状态 |
| P0-09 资料根隔离 | 两根共用索引，B 校验失败仍返回 A 修订与题目 | 索引 metadata 写入 root_id（根路径哈希）；全部读入口（get/search/tree/revision/index_stamp/learning_snapshot/题位/解析/策略关系/变式/计数/知识链接）根不符返回空；刷新失败 revision 按本根计（异根 0）；同根失败保留上次有效修订；指纹一致时认领索引（旧无戳索引）；有指纹无戳的旧索引刷新证明前隐藏 |
| P0-04 classify_rows | method_practice 自有 _link_status、drills 自查 verified+applicable，冲突对在选法/题集入口未降 unknown | 选法/短练改 _statuses=classify_rows 映射（applicable→accepted、rejected→rejected、其余 unverified）；同策略多解判定相反时 unknown；solutions/_by_strategy/_by_question 与 drills.create_from_strategy 只收 classify_rows applicable |

## 验证

- 新增 test_p0_remaining 6 项 OK：根隔离四步（有效 A→无效 B→有效 B→
  再次无效 B）、冲突对 solutions/drills 排除、选法状态 unknown、
  同法锁定提交不落评分、desktop/paper 接线。
- 相关回归逐文件 OK：p0_02 6、p0_03_04 17、p0_credibility 31、
  selection 13、method_practice 12、drills 18、d1_queries 21、
  d2_browse 44、model_card 4、structure_comparison 2、
  method_comparison 3、analytics 16、s1_lrn_demo 3、custom_exams 12、
  exam_resume 9、answer_isolation 11。
- 合并跑 228 项有 4 失败（selection_session 计数），为既有顺序依赖：
  test_p0_credibility 继承选法套件污染共享夹具，基线 81b49a5 同组合
  同样 4 失败，非本轮引入；逐文件均 OK。
- 桌面 test_method_panel+test_paper_browse 24 项 OK（offscreen）。
- validate 通过：490 分类、165 节点、136 公式、14 方法、12 题。

## 剩余

- P0-06 题族分组待 B；P0-05 暂停区间未分列；Windows 全入口实机复测待做。
- 旧索引首次启动需一次成功刷新认领 root_id；刷新失败时界面为空而非
  旧根内容，属预期隔离行为。
