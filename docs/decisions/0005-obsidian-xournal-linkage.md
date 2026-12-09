# Obsidian 与 Xournal++ 实机联动记录

本轮按 [v2.0 架构](xc_architecture_v2.0.md) 开发外部程序联动，AI 相关能力按要求暂不实现。草稿链路分三级记录，结论分别报告，未验证项不写成已实现。

| 级别 | 含义 | 本轮结论 |
| --- | --- | --- |
| L1 | Xournal++ 原生编辑 + 客户端图片预览 | 已实现并实测通过（保存动作为模拟写入，见下） |
| L2 | 客户端与 Xournal++ 并排编辑 | 已实现并实测通过 |
| L3 | 把 Xournal++ 原生窗口停靠进客户端 | **未实现**，客户端不暴露入口 |

## Obsidian

适配器为 `xc/obsidian.py`，客户端入口在 `xc/desktop.py` 的 `KnowledgePanel.open_obsidian()`，另有「应用」菜单的「检查 Obsidian 连接」。

实测环境为 Obsidian 1.15.1 便携版，URI 只使用 `obsidian://open?path=<绝对路径>` 一种形式。

| 场景 | 结果 |
| --- | --- |
| 冷启动、热启动、中文与空格路径 | `path=` 全部准确打开目标笔记 |
| 两个 Vault 同名（都叫 `knowledge`） | `vault=knowledge&file=…` 打开了错误的那个；`path=` 准确落到目标 Vault |
| 目标文件不属于任何已注册 Vault | Obsidian 完全静默，无提示、无窗口 |

因为静默失败无法从客户端察觉，适配器先读 `%APPDATA%\obsidian\obsidian.json` 的 Vault 注册表并做最长前缀匹配，文件不属于任何已注册 Vault 或文件缺失时直接拒绝发起 URI，并提示改用「打开 Vault 文件夹」或「在本地编辑器中打开」。发起后用窗口标题轮询确认（最多 12 次 × 700ms），超时提示未检测到对应窗口。

Bases 语法被 1.15.1 接受，草稿视图渲染出 12 行且工具栏完整；当前真实库中全部为草稿，`已发布知识.base` 因此是 0 行。

## Xournal++

环境为 `D:\Xournal++\xournalpp-1.3.8-windows-portable-AMD64\bin\xournalpp.exe`。

### L1 原生编辑 + 图片预览

- 「用 Xournal++ 编辑」后出现标题为 `<草稿名> - Xournal++` 的独立窗口，实测 `hwnd=726190 矩形=(234, 0, 960, 1032)`。
- 客户端每 3 秒轮询草稿与预览的修改时间，发现预览落后即调用 `xournalpp -i <临时图> --export-range=<页> --export-png-width=1400 <草稿>` 重新导出；导出前后比对草稿 `mtime_ns`，导出期间草稿变化则重试。
- 实测：模拟保存后预览在 20 秒内自动刷新，预览图深色像素由 0 增至 4456，客户端预览区显示网格纸上的两条蓝色笔画和一行文字，状态栏显示「预览来自已保存的文件。」

**保存动作是模拟的。** 本环境无法取得前台焦点（`SetForegroundWindow` 被系统拒绝，前台始终是另一个进程的窗口），鼠标与键盘注入对 Xournal++ 无效，因此校验脚本改为直接向 `.xopp` 追加 `<stroke>` 与 `<text>`（格式取自 Xournal++ 1.3.8 实际写出的文件），等价于一次保存。真实笔迹保存后的预览刷新仍需人工验收。

### L2 并排编辑

「并排打开」用 `xc/windows.py` 的 `NativeWindows.arrange()` 把两个窗口各放到当前显示器工作区的一半，不抢焦点、不改全局层级。实测：

```
客户端矩形=(0, 0, 960, 1032)｜Xournal++ 矩形=(960, 0, 960, 1032)｜屏幕宽=1920
```

### L3 原生窗口停靠（未实现）

停靠尝试使用 `QWindow.fromWinId()` + `QWidget.createWindowContainer()`，PoC 保留在 `scripts/xournal_dock_poc.py`，客户端没有任何停靠入口。实测结论：

- 手工 `SetParent` + 修改窗口样式确实生效（样式位由 `0x16cf0000` 变为 `0x56000000`，无标题栏、带 `WS_CHILD`），嵌入瞬间几何完全对齐。
- 约 1 秒后 GTK 把窗口夺回：位置变成 2 倍父窗口原点，尺寸多出 16×39；Qt 容器的 `sizeHint` 为 `(-1, -1)`，容器高度会塌成 21px，且 Qt 把子窗口定位成「容器坐标 + 父窗口坐标」。
- 输入、焦点、输入法、DPI **均未验证**。诊断中光标移动正确（518,476 对期望 516,476）但没有产生笔迹，原因是注入时窗口拿不到前台焦点，因此「停靠区输入进不去」这一结论不成立，只能记为未验证。

按设计要求，L3 在人工验收前不得当作已实现能力。

## 已知问题

- **紧急保存文件。** 强杀 Xournal++ 会在 `%LOCALAPPDATA%\Xournal++\emergencysave.xopp` 留下文件，下次启动弹出「Recovery file detected」模态对话框并阻塞画布。校验脚本改为启动前清理该文件、结束时用 `WM_CLOSE` 正常退出。客户端尚未对此给出提示。
- **预览轮询只在练习页可见时工作。** `refresh_preview_if_changed()` 会先判断面板可见并跳过进行中的草稿任务，切换到其他标签页时不会重渲染。
- **同名 Vault。** 依赖 `path=` 形式规避，不要改回 `vault=` + `file=`。

## 校验与回退

- `tests/data/test_obsidian_link.py`：10 项，覆盖同名双 Vault、绝对路径 URI、中文与空格编码、未注册与文件缺失拒绝、注册表缺失与损坏、嵌套 Vault 取最长前缀、`status()`、窗口标题匹配。
- `scripts/obsidian_link_check.py --expect open|refuse`：实机正反两条链路，均返回 0。
- `scripts/xournal_link_check.py --root <资料根> --data-dir <数据目录>`：L1 与 L2 实机校验，返回 0。脚本会改写草稿文件，默认拒绝改写已有内容的草稿，需 `--force` 才继续，建议指向集成数据目录。
- 回归：`scripts/check_all.py --unit --desktop` 通过，validate 313 分类 / 11 节点 / 7 公式 / 14 方法 / 11 题，`tests/data` 21 项、`tests/math` 5 项、前端 smoke、桌面冒烟 17/17。
- 回退：Obsidian 侧删除 `xc/obsidian.py` 并把 `KnowledgePanel.open_obsidian()` 换回直接打开文件夹即可；Xournal++ 侧 L1/L2 不涉及窗口嵌入，移除「并排打开」按钮即回到仅原生编辑。`drafts/` 与 `data/user.sqlite3` 是个人数据，回退时保留。

## 待人工验收

1. L3 停靠的输入、焦点、输入法与高 DPI 表现，以及 GTK 夺回窗口能否用稳定的方式固定。
2. 真实笔迹在 Xournal++ 中保存后，客户端预览是否同样自动刷新。
3. 强杀 Xournal++ 后的恢复对话框是否需要在客户端给出提示。
4. 干净系统上 Obsidian 首次启动（无任何 Vault 打开）时 `path=` 的行为；当前通过让 Vault 注册为 `open: true` 规避。
