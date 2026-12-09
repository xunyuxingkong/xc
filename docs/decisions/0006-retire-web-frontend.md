# 废弃网页端，只保留 Qt 客户端

v2.0 架构要求正式交付为独立桌面客户端，「不以浏览器页面作为正式交付形态」，并约定旧离线网页与草稿服务在迁移期继续可用、验收后降级为开发调试入口。桌面客户端已完成阶段 1–8（六模块、专项训练、模考、复习、提案审核、本机构建），本轮按用户要求直接把网页端整体移除，不再保留调试入口。

## 移除了什么

| 路径 | 内容 |
| --- | --- |
| `frontend/` | 知识中心页、专项训练页及其脚本与样式，含派生的 `data.js` |
| `scripts/practice_server.py` | 回环草稿服务，提供 `/api/*`、`/previews/`、`/drafts/` 与静态页 |
| `scripts/build_frontend_data.py` | 把 YAML/JSONL 源文件导出为 `frontend/data.js` |
| `tests/frontend/` | `smoke.js` 前端逻辑检查与 `practice.browser.js` CDP 浏览器回归 |
| `tests/server/` | `test_practice_server.py` 的 HTTP 接口测试 |

## 保留了什么，为什么

- `scripts/draft_store.py` 保留。它是 `xc/practice_panel.py` 正在使用的草稿适配器，与 HTTP 无关；本轮把它的 7 项单测与 1 项真实导出测试从 `tests/server/test_practice_server.py` 迁移到 `tests/data/test_draft_store.py`，避免连带丢失覆盖。
- `scripts/xournal_dock_poc.py` 保留，它是 L3 停靠预研脚本，不对外提供入口。
- `xingce_ui_prototype.html` 与 `xingce_project_design_v1.1.md` 保留，属于历史设计参考，不是可运行的网页端。
- `drafts/`、`data/` 是个人数据，不受影响。

## 连带改动

- `scripts/check_all.py` 去掉 `--integration` 与 Node/浏览器相关命令，现在只剩 `--unit`、`--desktop`、`--windows-e2e`（后者仅打印手工验收提示）。
- `README.md` 删除网页端启动、构建与浏览器测试段落，改为纯客户端说明；`AGENTS.md` 同步写明网页端已废弃，不再新增或恢复浏览器入口。
- `xc_architecture_v2.0.md` 与 ADR 0003/0004 保留原样，它们记录的是当时的决策与实测，属于历史记录，不回改。

## 验证

- `tests/data/test_draft_store.py`：8 项通过（含本机 Xournal++ 真实导出）。
- `scripts/check_all.py --unit --desktop`：结构校验、数据测试、数学测试、桌面冒烟全部通过。
- 服务端口不再被占用：移除前已确认 `127.0.0.1:8765` 无监听进程。

## 影响与回退

- 网页端的「导出作答记录」按钮随页面一起消失。客户端「应用 → 导入旧网页答题记录」仍在，之前已经导出为 JSON 的记录可以照常导入；未导出的浏览器 `localStorage` 数据需要从 Git 历史取回 `frontend/` 单独打开后再导出。
- 回退方式：`git revert` 本次提交即可恢复全部文件；草稿文件与个人数据不受影响。

## 未验证

- 未验证从 Git 历史取回旧页面后，它在当前浏览器里能否正常导出 `localStorage` 记录（页面依赖已删除的 `frontend/data.js`，需要一并取回）。
