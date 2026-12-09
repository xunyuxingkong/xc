# 行测研习室

项目按 [v2.0 架构](docs/decisions/xc_architecture_v2.0.md) 迁移为全行测独立桌面客户端。目前六模块共有 11 个知识草稿、11 道题目草稿及一份原创模拟样卷。在桌面端开启「查看待审核内容」可体验这些内容。迁移期可继续用旧网页和草稿服务。[v1.1](xingce_project_design_v1.1.md) 和 HTML 原型是历史设计参考。

## 启动桌面客户端

```powershell
python -m pip install -r requirements-desktop.txt
python -m xc
```

程序从资料根目录读取 `knowledge/`、`questions/` 和 `schemas/`，后台更新 `data/index.sqlite3`。作答、考试和复习记录另存于 `data/user.sqlite3`。在 Obsidian 中将 `knowledge/` 作为 Vault 打开即可共用源文件。桌面草稿保留原来的 .xopp 文件，支持翻页预览、调用 Xournal++ 原生编辑和恢复备份。旧版网页作答可在原训练页导出，再通过桌面端「应用」菜单导入。

导入新题目时先运行 `python scripts/import_questions.py <文件>` 预检，确认后加 `--apply`。当前接收 v2 草稿及其已存在的知识草稿引用。AI 功能可通过 `XC_AI_ENDPOINT`、`XC_AI_MODEL`、`XC_AI_API_KEY` 配置，在提案审核页主动发送选定题文。文件提案需预览差异并经人工确认后写入。

验证入口为 `python scripts/check_all.py --unit --desktop`。打包时在 Windows 安装 PyInstaller 后运行 `scripts/build_desktop.ps1`，产物位于 `data/release/dist/xc/`，请保持整个目录一起使用。备份可用 `python scripts/backup_v2_baseline.py --extract <归档> --destination <新目录>` 解包恢复。

阶段 0 的独立 Qt 预研入口为 `python scripts/desktop_poc.py`；运行环境和结果见[阶段 0 记录](docs/decisions/0003-v2-phase-zero.md)。执行 `python scripts/backup_v2_baseline.py` 会在被 Git 忽略的 `data/backups/v2-baseline/` 中生成带 SHA256 清单的迁移前快照。

## Obsidian 与 Xournal++ 联动

知识笔记通过 `obsidian://open?path=<绝对路径>` 唤起 Obsidian 打开；文件不属于任何已注册 Vault 时 Obsidian 会静默失败，因此客户端先读 Vault 注册表判断，拒绝时提示改用「打开 Vault 文件夹」或「在本地编辑器中打开」。草稿由 Xournal++ 原生编辑，客户端只负责 .xopp 文件与预览图，并可把 Xournal++ 窗口与客户端并排；把原生窗口停靠进客户端尚未实现，客户端没有该入口。实测结果、未验证项和回退方法见[联动记录](docs/decisions/0005-obsidian-xournal-linkage.md)。

实机校验脚本（需要 PySide6，且 Obsidian 已在运行）：

```powershell
python scripts/obsidian_link_check.py --root <资料根目录> --data-dir <数据目录> --expect open
python scripts/xournal_link_check.py --root <资料根目录> --data-dir <数据目录>
```

`xournal_link_check.py` 会向草稿写入模拟笔迹，请指向集成数据目录；草稿已有内容时脚本会拒绝执行，除非加 `--force`。

## 当前内容

- `knowledge/taxonomy.yaml` 是分类权威来源；`candidate` 仅表示目录候选，`draft` 表示已有草稿，不代表审核通过。
- `knowledge/quantitative/` 保存 6 个知识草稿；`knowledge/methods/` 保存 14 个通用方法草稿。
- `questions/` 包含 1 道来源未核实的整理题和 10 道原创练习。整理题依据设计文档，题意中的直接返回及双向同耗时是整理假设。
- `schemas/` 定义分类、知识 front matter 和题目格式；`templates/` 提供新增模板。
- `scripts/validate.py` 检查格式、ID、状态、主要引用和题目基本约束；`scripts/report.py` 从源文件输出分类统计和公式索引，不另存权威副本。
- `tests/math/` 独立枚举验证同和值特殊公式；自动测试通过不等于人工审核或证明所有适用条件。

## 环境与命令

Python 3.9 或更新版本，安装 `requirements.txt` 中依赖。在项目根目录运行：

```powershell
python -m pip install -r requirements.txt
python scripts/validate.py
python -m unittest discover -s tests/data -v
python -m unittest discover -s tests/math -v
python -m unittest discover -s tests/server -v
python scripts/report.py
python scripts/build_frontend_data.py
node tests/frontend/smoke.js
node tests/frontend/practice.browser.js
```

运行 `python scripts/build_frontend_data.py` 后，直接用浏览器打开 `frontend/index.html`。知识或题目源文件修改后须重新执行该命令；构建前会校验数据，失败时保留上次导出。`frontend/data.js` 是派生数据，不要直接编辑。当前没有已发布节点，需在页面选择“查看草稿”才能预览未经审核的内容；候选分类不代表已有知识。

知识中心支持目录、搜索、关联题目、公式显示和复制、主题切换，以及示例模型的动态频数图。进入「专项训练」可选择题目，在分屏中答题并查看 Xournal++ 草稿预览。专项训练需要本地草稿服务，不能直接用 `file://` 打开：

```powershell
python scripts/practice_server.py
# 浏览器打开 http://127.0.0.1:8765/frontend/practice.html
```

草稿纸由 Xournal++ 负责书写，本服务只负责文件与预览：每题对应 `drafts/<题目ID>.xopp`，点击「用 Xournal++ 编辑」会在原生窗口中打开该文件，保存后服务把第 1 页导出到 `previews/<题目ID>.png` 供页面显示。草稿文件按题目隔离，可单独下载备份；「清空草稿」会先把原文件移到 `drafts/.backup/` 再重建空白页。`drafts/` 与 `previews/` 属于个人数据，已在 `.gitignore` 中排除，不要提交。

Xournal++ 路径按 `--xournalpp` 参数、`XOURNALPP_EXE` 环境变量、`tools/xournalpp/bin/`、常见安装位置和 `PATH` 依次查找；本机为 `D:\Xournal++\xournalpp-1.3.8-windows-portable-AMD64\bin\xournalpp.exe`。找不到时页面会提示草稿预览与打开不可用，答题仍可继续。

答案与用时按题目保存在浏览器本地存储中，切题或刷新后可恢复；清理站点数据会删除这些记录。答案保存失败时工作台提示重试，且阻止切题。当前题目均为草稿，需在训练入口主动选择预览。


公式采用浏览器原生 MathML，覆盖当前知识库使用的基本公式写法；不支持的表达式会显示 LaTeX 源码。正文当前按知识文件中的标题和段落展示，并非完整 Markdown 渲染器。

可用 `python scripts/report.py > report.txt` 临时保存索引；报告是派生结果，不应作为公式的另一份权威来源。Windows 终端如遇中文显示异常，可在当前会话设置 `$env:PYTHONUTF8='1'`。

## 维护流程

1. 先检索分类、节点及通用方法，优先复用已有模型；不要更改已经分配的 ID。
2. 新增节点时先在 `taxonomy.yaml` 找到或登记三级节点，再复制 `templates/knowledge.md` 到对应类别和模型目录，填好 ID、条件、推导、例题、边界、方法和题目引用。已有内容初始状态保持 `draft`，分类状态与知识文件同步。
3. 题目按来源追加到对应 `questions/*/*.jsonl`，每行一个 JSON 对象，参考现有示例；原创题与来源待核实题分开。未经核实不得填写考试来源。题目与节点应双向关联。
4. 方法可参考 `templates/method.md` 编写。数学特殊公式需增加独立枚举或推导测试，并覆盖不适用情形。
5. 运行上面的校验、数学测试和报告；检查输出后再人工审核。校验通过不自动发布。

校验核对结构和引用，题目来源与知识发布仍由人工审核。已实现范围与待验收项见[桌面迁移记录](docs/decisions/0004-v2-desktop.md)。
