# P0 可信度修复记录（2026-12-21，基线 81b49a5）

范围：第一阶段 P0-01..06、08（A 负责）。P0-07 数学条件 B 负责，P0-09 资料根隔离不在本轮。
先按复现记录核现状，再修；专项测试通过不等于端到端学习验收，真实题/真实用户仍 NOT_RUN。

| 编号 | 现状核实 | 修复 | 验证 |
|---|---|---|---|
| P0-01 提示/独立统计 | 反馈后作答 session hinted=1，但 attempt_context independent_answer=1；analytics 独立正确率=独立数/提交数 | `training.mark_feedback_seen` 落 attempt_context；submit 尊重既有 0；begin_solve(feedback_seen) 调用；analytics 独立提交/独立答对分列，正确率=独立答对/独立提交，零样本 None；旧 test_analytics 口径 0.5→1.0 同步修正 | test_p0_credibility 反馈后答错：independent 0/hinted 1/正确率 None；无反馈答对 1/1 |
| P0-02 模考锁 | 已开会话开考后仍可提交判分；题库预览锁定回调未调用 | exams 统一锁定判断；method_practice 各入口（提示/结果/辨型/选法/短练/恢复）提交前重查锁；question_bank_panel 预览走锁定 | test_p0_02_exam_lock 全过（含交卷后恢复） |
| P0-03 索引主键 | question_strategy_index 主键 (question,strategy) 冲突 | 主键改 link_id，旧索引原地迁移保行，PROJECTION_VERSION 2→3；查询返回全部关系确定性排序不取首行 | test_p0_03_04 双关系入册/分别回查/迁移 |
| P0-04 判定统一 | 争议拒绝三入口结论不一，未核原卷显示可用 | classify_link 收紧已核且一致；新增 classify_rows 整组判定，冲突对双降 unknown，不同 solution_key 可并存；browse/model_card/method_comparison/structure_comparison 共用 | test_p0_03_04 判定矩阵/冲突双序/各入口 |
| P0-05 计时/延迟反馈 | 选法辨型 elapsed 硬编码 0；连续辨型切页提前揭示；选法必须看反馈才作答 | 单调时钟阶段计时（重启未知记 0=缺测不编造）；deferred 结果 result()/latest_unfinished 不揭示，选法会话辨型事件排除出 latest；面板反馈改为显式查看，新增「不看反馈，直接作答」独立路径 | test_p0_credibility elapsed≥40ms、deferred 不揭示 |
| P0-06 曝光/未见 | 无曝光记录，单题池重复抽为未见 | 新增 question_exposures 表（呈现即记录，跨入口/重启持久）；选法 start、辨型呈现记录；next_session(unseen_only=True) 排除已曝光；普通重练不受影响 | test_p0_credibility 曝光持久+未见排除 |
| P0-08 题面附图 | 独立选法/短练不传 images、缺图仍可提交 | method_panel 共用 render_face(body, assets)，三路径统一加载；缺图禁用提交并说明 | 代码路径统一；桌面 Qt 测试本 VM 缺 libEGL 未验 |

## 测试

- 新增：test_p0_credibility（5 项自有，另继承选法套件）、test_p0_02_exam_lock、test_p0_03_04（17 项）；三文件合计 54 项 OK（skipped=1）。
- 相关回归 165 项 OK：analytics/selection/recognition×3/method_practice/model_card/structure_comparison/method_comparison/browse/s1_lrn_demo/d1_queries/custom_exams/exam_resume/answer_isolation。
- validate 通过：490 分类、165 节点、136 公式、14 方法、12 题。
- 桌面测试（method_panel/paper_browse）本 VM 缺 libEGL 未验，待 CI/Windows。

## 剩余风险

- P0-06 题族分组待 B：当前以 question_id 保守排除，同题异卷靠 ID 一致；近重复/选项重排异 ID 未覆盖，未知题族不升级未见。
- P0-04 method_practice 选法判定仍用自有 _link_status（accepted/rejected/unverified），冲突对在选法入口未整组降 unknown；drills.py 同。待下一轮接入 classify_rows。
- P0-05 阶段计时重启后未知记缺测；暂停区间未分列。
- P0-02 图谱/模型卡缓存等其余入口未全量反查；P0-09 未做。
- 旧 attempt_context 历史记录 independent_answer 可能已误记，不倒推修正，统计按现值。
