# 0025 · D3 题集：冻结、跳过、续做与回学

- 日期：2026-12-11
- 阶段：D3-01（A，P0）
- 基线：D2 完成（`0024-d2-paper-browse.md`）
- 状态：D3-01 数据层与界面已实现并通过真实测试；D3-02 至 D3-05 未开始

## 1. 本次范围

| 交付 | 落点 |
|---|---|
| 按 paper / occurrence / node / strategy 创建题集，创建即冻结成员与题序 | `xc/drills.py` |
| 缺题、不完整、争议题不可计分，创建时即标 `skipped` 并写原因 | 同上 + `xc/training.py` 迁移 v3 |
| 续做、显式跳过、提交回写、回学 | `DrillService.state/skip/record/back_to_study` |
| 题集页（列表 + 题位 + 继续/跳过/回学）与原卷、题库两个创建入口 | `xc/drill_panel.py`、`xc/paper_panel.py`、`xc/question_bank_panel.py`、`xc/desktop.py` |

## 2. 关键决策

1. **题集是成员快照，不是第二份题库。** `drill_sets` 只存来源、标题、索引修订与创建时间；`drill_items` 存 `(position, question_id, question_revision, occurrence_id, gradable, state)`。题干、选项、答案仍只有题库一份，作答仍是 `attempts`，题集只记住某次 attempt 属于哪个题位。
2. **不按 canonical 去重。** 同一逻辑题在同一卷出现两次就是两个题位、两条 items，顺序完全按 `paper_slots` 的 ordinal。原卷题序是原卷训练的意义所在，去重会直接破坏它。
3. **不可计分不是隐藏，而是明确跳过。** 缺题（`question_id=null`）、题位不完整、`answer_status` 非 `provided` 三种情况一律 `gradable=0`，创建时 `state='skipped'` 且 `skip_reason` 写清原因（如「答案状态为 unknown，不可计分」）。`record()` 对这些题位直接抛错，不会因为界面上点错而计分。
4. **整卷与原卷节选分开标。** `paper.completeness == 'complete'` 才记 `source_kind='paper'`，否则记 `paper_excerpt` 且标题追加「（节选）」。整卷模拟仍走既有 `ExamService.start(paper_id)`，题集不冒充模考。
5. **修订漂移要显式报出。** 每条 item 冻结创建时的 `question_revision`；`current()` 比对题库当前 revision，不一致时返回 `revision_drift=True`，由界面提示，而不是静默换成新题或旧快照。
6. **回学不改进度。** `back_to_study()` 只返回主知识点，不写 answered、不生成 attempt；「读一遍」和「做一遍」在事件层保持可区分。
7. **题库迁移到 v3，与训练同库。** 题集表放在 `user.sqlite3`，沿用既有 `backup_before_schema_change`：升级前自动备份，`xc_schema_migrations` 记到 `training` v3。题集与 attempt 同库，提交回写才可能是一个事务。
8. **提交回写走信号，不复制作答逻辑。** `PracticePanel.submitted(question_id, correct)` 发出后由 `MainWindow.record_drill` 回写 `drill_items`，练习面板本身不知道题集的存在，旧的单题训练路径零改动。
9. **套路题集只收已验证适用关系。** `role != rejected`、`verification == verified`、`applicability == applicable` 三者同时满足才入集；反例题位不当作例题。这是 D3-03 的提前落地，避免先建一个会混入反例的入口。

## 3. 真实测试结果

| 项 | 结果 |
|---|---|
| `tests/data/test_d3_drills.py` | **18 PASS**：题序/重复题位/缺题/不完整/争议/节选标记/空卷拒绝/跳过/回写/完成判定/修订漂移/回学/知识点/套路/单题位 |
| `tests/desktop/test_drill_panel.py` | **7 PASS**：题集页位置、原卷建集、继续→提交→回写、跳过、回学打开知识点、题库建集、切页保留 |
| `tests/data` 全量 | **283 PASS** |
| `tests/desktop` 全量 | **71 PASS** |
| `scripts/validate.py` | 通过（题库与知识库未改） |
| 真实窗口冒烟 | `python -m xc --smoke` → 17/17 |

迁移测试同步更新：`training` 组件版本断言从 2 改为 3，备份行为、失败回滚、重复打开不重复备份三项仍通过。

## 4. 未验证项

- 题集规模未压测：7575 题位下单个题集最多 135 个题位（单卷），未做多卷合并题集与超长题集的列表性能测试。
- 套路入口尚未出现在界面上（只有数据层与题库、原卷两个入口）；D3-03 做同法练习时再补 UI。
- 题集作答期间若题库该题被修订，界面只在进入 `current()` 时提示漂移，题库侧没有主动通知。
- 未做 Xournal++ 草稿与题集流程的联合回归（D3-05 范围）。

## 5. 回退方法

- 界面：删除 `题集` 标签页注册即可，`open_drill` 与两个按钮不影响旧路径。
- 数据层：`drill_sets` / `drill_items` 是新增表，删除不影响 `attempts`；`xc/drills.py` 无其他模块依赖（除界面）。
- 迁移：`training` v3 只做 `CREATE TABLE IF NOT EXISTS`，回退到 v2 代码仍在同一库上可运行（多出的表被忽略）。
