# 0039 导航切换被拒绝时的状态回滚同步

- 日期：2026-12-16
- 状态：已实施
- 影响范围：`xc/desktop.py`（`MainWindow.tab_changed` / `sync_nav`）、`tests/desktop/test_nav_state.py`

## 问题

`QTabWidget.currentChanged` 槽收到的是用户请求切换的原始索引。`tab_changed` 在
以下场景会拒绝切换并回滚标签页：当前练习页有未保存作答、模考面板保存失败，或
目标练习页属于尚未交卷的模考（`can_practice` 为假）。原实现只对 tabs 做了
`blockSignals` + `setCurrentIndex(active_tab)`，没有同步左侧 `NavRail`：

- 标签页回滚到原页；
- 导航按钮仍停在用户点击的目标项，选中态与实际页面不一致；
- 后续信号可能按原始索引再次影响导航状态。

## 决定

- `tabs.currentChanged` 改接 `MainWindow.sync_nav`，始终读取 `tabs.currentIndex()` 同步导航；
- `tab_changed` 回滚分支在恢复索引后调用 `self.nav.set_current(self.active_tab)`；
- 保存失败与模考锁定分别给出状态栏提示，不静默吞掉失败；
- 新增 `tests/desktop/test_nav_state.py` 回归测试：保存失败回滚、模考锁定回滚、
  模考面板保存失败回滚、正常导航点击与程序跳转单高亮；测试在修复前代码上失败、
  修复后通过。

## 边界

- 未改动导入/备份/索引逻辑；`save_before_leaving` 的保存策略不变；
- 仅修复桌面原生 Qt 导航状态，不涉及浏览器端或已废弃网页入口。
