# 整改第3步：首页薄弱项与题面展示计时/曝光（2026-12-23）

基线 7daf267（第2步）。扩样保持暂停。

- 首页薄弱（计划§4-3/R16）：knowledge_statistics 联查 attempt_context，仅已证题族（family:）首次独立作答计独立族/错族；重练、提示错、未知（无上下文/未知题族）分列不触发；五族门槛为临时阈值，第9步复核；pending_reason 给待评估原因。首页文案同步。
- 计时/曝光起点（计划§4-4 前半）：会话/短练创建不曝光不计时；面板渲染后 confirm_presented 确认实际展示才记曝光并起计；缺图=已接触、unavailable 计时、服务层禁判分，补齐后可操作起计；渲染重入幂等不重复曝光/累计；未展示取消无曝光。StageTimer 新增 pending/contact/begin。
- 测试：新增 test_rectify_step3（首页四组对照+未展示取消+缺图流程）；相关模块逐个单跑 OK（rectify_step3/statistics/v521_s1/p0_05/p0_credibility/selection_session/p0_02/s1_lrn_demo/five_questions/unseen_eligibility/analytics），desktop agent_c_ui offscreen 8 OK，validate 通过。注：p0_credibility 与 selection_session 同进程合跑在基线即失败（继承共享测试库名），非本次引入。
- NOT_RUN：全量 data tests、CI（待手动/每日）、Windows 实机、真实题/真实用户；正式资格仍 0。计划第4步其余（模考锁定复验、多解关系）未在本步。
