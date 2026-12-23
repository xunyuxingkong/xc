# 整改第5步：工程检查、面板旧缓存、结果页 scope（2026-12-23）

基线 0055f90（第4步）。扩样保持暂停。

- Windows 临时库清理：根因是测试夹具 `with sqlite3.connect(...) as conn` 只提交事务、不关闭连接，Windows 锁住临时 `user.sqlite3`，`TemporaryDirectory` 清理报 WinError 32。`test_p0_05_timing` 旧库用例与同类 `test_p0_03_04` 改 `closing(sqlite3.connect(...))` 显式关闭持有者再释放目录；旧库迁移加可空列、旧记录不补值、再次打开可读的断言不变。未以忽略清理异常代替修复。Linux 无法复现 Windows 锁文件，实机复跑记 NOT_RUN。
- 契约根比对：第 0 步已闭合（R7），本步不重复改动；CI 确认仍待手动触发或每日定时。
- 面板旧缓存清除（第4步遗留）：选法面板 `show_idle` 全清复盘文本、反例、提示、待揭示反馈、依据、候选、作答控件与未见标记；`reload` 新增选法会话/短练锁定复查，题目进入未交卷模考后缓存复盘立即清除。辨型面板 `show_idle` 清候选/依据/信心，`reload` 新增缓存预览/结果锁定复查，预览候选分类文本不残留。
- 结果页 scope 升级（第4步遗留）：新增 `TrainingService.record_result_exposure`，结果页按实际揭示记 `analysis`/`answer` 曝光，按题+入口+范围幂等，reload/重放不堆重复行，题面曝光不原地改写。覆盖：练习/同法/选法作答结果（`practice_result`，有解析记 analysis、无解析记 answer）、只选第一步复盘（`selection_result`/analysis）、短练解释（`short_result`/analysis，deferred 未揭示不记）、辨型结果与预览（`recognition_result`/analysis，连续训练 deferred 不记、揭示后记）。
- 测试：新增 `test_rectify_step5`（结果 scope 幂等、deferred 不记、锁定查询）与 `test_rectify_step5_ui` 3 tests（面板缓存清除、锁定 reload 清复盘/预览）；计划清单模块逐个单跑全 OK（p0_05 34、five_questions 9、v521_s1 33、p0_02 6、p0_03_04 17、p0_credibility 33、p0_remaining 6、desktop agent_c/method/recognition 15）；`check matrix` 10 PASS/0 NOT_RUN；validate 通过（492/167/138/14/12）。
- 合跑：`check_all --unit --desktop` 中 validate、data 全量、math、smoke 17/17 通过；desktop 全量 120 tests 首跑 3 FAIL+1 ERROR，均为第4步「reload 不自动选中首题」后旧测试仍假设自动选中（基线 0055f90 同样失败，非本步引入）。四处测试改为显式打开预览（搜索本身不打开任何题的断言保留），单跑 4/4 通过，desktop 全量复跑 120 tests OK（skipped=1）。
- NOT_RUN：Windows 实机临时库复跑、check_all --strict（Xournal++ 缺失项）、CI（待手动/每日）、真实题/真实用户；正式资格仍 0。
- 下一步：第 6 步与第 5 步同节（工程检查）已随合跑覆盖；进第 7 步内容九项证据（B 主审，含存量清单处置；variation/发布口径/checker 待用户决策）。
