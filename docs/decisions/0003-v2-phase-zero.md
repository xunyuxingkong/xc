# v2.0 阶段 0 基线与桌面预研

2026-12-09。在 Windows 10.0.26200、Python 3.9.6 x64、Node.js 22.14.0 和 Xournal++ 1.3.8 上验证。工作前本地 `main` 和远端 `refs/heads/main` 均为 `f2dfeda7bd8c194d55838a4419565afccf26669b`。架构文档是工作区原有未跟踪文件，保留原文。后续改动位于本地分支 `feature/desktop-v2`。

## 源数据与回退点

- `scripts/backup_v2_baseline.py` 建立迁移前的离线归档。已有归档包含知识、题库及 Xournal++ 草稿共 25 个文件。已在临时目录解包，并逐个比对原文件和归档中的 SHA256。SQLite WAL 快照和浏览器导出 JSON 另用临时样本验证。
- 真实目录没有 `data/user.sqlite3`，也没有提供旧浏览器作答记录的导出。归档清单明确记录这两项，旧浏览器数据可继续通过原入口使用。
- 归档在 `data/backups/v2-baseline/`。可用 `python scripts/backup_v2_baseline.py --verify <归档路径>` 校验；恢复时先解包到新目录并核对内容。源文件、分类和题目未迁移，旧网页和草稿服务继续可用。代码回退点为原 `main` 提交。

## 既有回归

| 命令 | 结果 |
|---|---|
| `python scripts/validate.py` | 退出码 0。293 个分类、6 个知识节点、6 个公式、14 个方法、6 道题 |
| `python -m unittest discover -s tests/data -v` | 退出码 0，6 项通过 |
| `python -m unittest discover -s tests/math -v` | 退出码 0，5 项通过 |
| `python -m unittest discover -s tests/server -v` | 受限环境中 5 项 HTTP 测试因 WinError 10013 报错。获授权在回环地址重跑后 13 项通过，包括使用真实 Xournal++ 导出 PNG |
| `python scripts/report.py` 和 `python scripts/build_frontend_data.py` | 退出码 0。分类与公式报告可生成，派生数据重建无差异 |
| `node tests/frontend/smoke.js` | 退出码 0，知识中心逻辑检查通过 |
| `node tests/frontend/practice.browser.js` | 受限环境中等待草稿服务超时。获授权以 Edge 重跑退出码 0，覆盖刷新恢复、切题隔离、重置备份及桌面、768 和 480 窄屏布局 |

Xournal++ 的预览已以真实程序导出的 PNG 为证据。该回归只检查文件生成和显示，原生编辑器中的手写、真实中文输入法、跨进程窗口停靠和焦点切换需另行实测。当前沿用原生编辑器与预览分离的方案。

## 桌面技术决策

阶段 0 的入口是 `scripts/desktop_poc.py`。用原生 Qt Widgets 验证主窗口、目录树、分屏和 Markdown；复杂公式的备选渲染路径用本地 Qt WebEngine 和 MathML 验证。Qt 页面默认禁止远程资源和本地文件访问，试验页面使用随程序提供的内容。正式 Python 3.12 环境和依赖锁定还需验收，旧 CLI 继续兼容 Python 3.9。预研使用的 PySide6 6.8.3 与 PyInstaller 6.11.1 安装在项目隔离目录。

```powershell
python -m pip install --target data/desktop-poc-deps PySide6==6.8.3 PyInstaller==6.11.1
$env:PYTHONPATH = (Resolve-Path data/desktop-poc-deps).Path
python scripts/desktop_poc.py --smoke
python scripts/desktop_poc.py --webengine --smoke --screenshot data/desktop-poc.png
```

两项 Qt 检查在实际 Windows 桌面退出码均为 0。窗口可见、分屏尺寸有效、Markdown 文本和程序写入的中文正常显示，MathML 分式经截图确认。程序操作了正文缩放和主题切换。输入法组合、手动拖动、混合 DPI、多显示器均待交互验证。受限环境下 Widgets 检查可渲染，但进程结束时报 `0x80000003`，因此使用获授权的实机结果。

在当前 Windows 主机上运行以下打包验证。生成的 EXE 在清除测试用 `PYTHONPATH` 后通过 WebEngine 启动检查，退出码 0。该结果覆盖本机 onedir 构建，不涵盖未安装 Python 的干净 Windows 环境。

```powershell
python -m PyInstaller --noconfirm --onedir --name xc-desktop-poc --distpath data/desktop-build/dist --workpath data/desktop-build/work --specpath data/desktop-build scripts/desktop_poc.py
Remove-Item Env:PYTHONPATH
& 'data/desktop-build/dist/xc-desktop-poc/xc-desktop-poc.exe' --webengine --smoke
```

PySide6 6.8.3 的安装元数据列出 LGPL-3.0-only / GPL-2.0-only / GPL-3.0-only，PyInstaller 6.11.1 标明 GPLv2-or-later 及打包例外。预研仅本机使用，Xournal++ 由用户自行安装。发行前还需按实际打包的 Qt 插件和 WebEngine 组件核查许可与分发义务。

## 阶段 1 任务

依次建立六模块注册表；新增 v2 Schema 和非数学模板；实现可重复的 dry-run 迁移与校验报告；保留原 ID、状态、引用及来源；让旧报告和网页兼容新的数据结构；最后为新增模块各补一条明确标注的草稿链路并测试坏数据。
