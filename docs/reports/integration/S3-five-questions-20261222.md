# S3 个人五问分析（2026-12-22，基线 773522d）

## 实现
- `LearningAnalytics.five_questions(module=None, drafts=False)`：认得出（辨型事件）/漏条件（核条件+拒误用短练，附选法被核不适用）/选法（已核判定分母，未核不判错）/时间（三阶段 active 中位，暂停分列，缺测不填零）/未见（unseen=1 已完成会话）。
- 每问独立样本与分母，<5 或无可识别记录 → 状态「待评估」、结论与比率为 None，不用全部正确率代替掌握，不宣称个人最快。
- `selection_sessions.unseen` 可空列（迁移+新建表）：`next_session(unseen_only=True)` 落标记；旧记录 NULL=未知，不倒推为未见。

## 验证
- 新增 `tests/data/test_five_questions.py` 3 项（空库全待评估/足量五问可评估/4 条待评估无比率）；连同 test_analytics、test_p0_credibility 共 50 项 OK。
- `scripts/validate.py` 通过（490/165/136/14/12）。
- 实机/真实题/真实用户 NOT_RUN；面板呈现待 C（未碰 C 面板文件）。

## 文件
xc/learning/analytics.py、xc/learning/method_practice.py、xc/training.py、tests/data/test_five_questions.py、本报告。未 commit/push。
