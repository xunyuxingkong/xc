# 整改第 1 步：数据模型与五问统计对账（2026-12-23）

基线远端 `0d656a5`，用户批准第 0.5 步模型方案并确认运行修改克隆代码。扩样保持暂停，未改 B 内容。

## 迁移（个人学习库，只加可空列/新表，幂等，旧 NULL 不回填）

- 新表 `assessment_cohorts`：cohort_id、learner_id、root_id、family_key、model_id、module、started_at、eligible_total（开始时冻结）、policy_version、status。
- `selection_sessions` 增 `cohort_id`、`outcome`（completed/skipped/exited/unknown）、`exited_at`。
- `question_exposures` 增 `root_id`、`learner_id`、`entry_point`、`shown_scope`（stem/options/analysis/answer）。
- 服务入口：`TrainingService.start_assessment_cohort/finish_assessment_cohort`、`record_exposure` 新维度参数、`IndependentSelectionService.start/next_session(cohort_id=...)`、`abandon_session(skipped/exited)`；提交/只辨型/只选法完成置 `outcome=completed`。

## 五问口径

- Q1 按独立题数判可评估，同题重复事件只作旁证。
- Q2 短练按独立题计；选法被拒单列，不直接记漏核。
- Q3 仅状态与判定自洽（accepted+1 / rejected+0）入分母，矛盾/未核单列不判错。
- Q4 样本为三阶段齐全的可比会话数，阶段观测数不相加；缺测不填零。
- Q5 提示后提交不入独立分母；完整独立成功须辨型、选法、独立答对全过；未完成（跳过/退出）保留冻结分母单列、不记错；最终答对、提示、未完成分列。

## 对账样例验证

- 5 题全提示答对：独立 0/0 待评估，完整独立成功 0/5，最终答对 5、提示后提交 5。
- 2 完整成功+1 独立答错+1 跳过+1 退出：独立 2/3，完整 2/5，未完成 2。
- 选法被拒未换法答案碰巧正确：独立 1/1，完整 0/1。
- 同题辨型 5 次：独立题 1，待评估。
- 服务级复现：未见 cohort 题看提示后答对，独立分母 0、提示后提交 1，修复后不可达独立统计。
- 旧库升级：删新列/新表后重开迁移，旧行新维度全 NULL，重复迁移幂等。

## 测试

- `test_five_questions + test_analytics + test_selection_session + test_schema_migration + test_statistics + test_method_practice + test_p0_credibility + test_p0_remaining + test_v521_s1 + test_s1_lrn_demo`：135 tests OK。
- `tests.desktop.test_analytics_panel`（offscreen）：2 tests OK，非实机。
- `scripts/validate.py`：通过（492 分类、167 节点、138 公式、14 方法、12 题）。

## NOT_RUN

- 全量 data tests、CI（手动触发权限不足，待用户触发或每日定时）、Windows 实机、真实题/真实用户学习闭环、正式资格仍 0。
