# 行测研习室

项目当前以 [v4.0.1 统一架构](docs/roadmap/xc_architecture_v4.0.1_unified.md) 为唯一实施依据，形态为全行测独立桌面客户端。[v2.0 架构](docs/decisions/xc_architecture_v2.0.md)、[v1.1](xingce_project_design_v1.1.md) 和 HTML 原型是历史设计参考，与 v4.0.1 冲突时以 v4.0.1 为准。迁移期的离线网页与草稿服务已按设计废弃并移除，正式形态只有 Qt 客户端。

统计口径见[当前内容](#当前内容)：截至契约 `G1-D1-R4`，公开树为 **487 个分类 / 159 个知识节点文件 / 14 个通用方法 / 12 道题目草稿**。这里的「知识节点文件」指 `knowledge/` 下全部已建节点（含各模块笔记与原创样例），「题目草稿」指 `questions/` 下可经结构校验的题目记录；二者多数仍为 `draft` 状态，需在桌面端开启「查看待审核内容」才可见，均不代表人工审核通过或官方认证。真实真题、答案、机构解析、原图及用户学习记录属于私有或受限资料，不随公开树统计、也不提交到本仓库；隔离导入只在仓库外的私有资料根进行。

## 启动桌面客户端

```powershell
python -m pip install -r requirements-desktop.txt
python -m xc
```

Windows 下也可以直接双击项目根目录的 `启动客户端.bat`：它自行定位项目根目录、设置 `PYTHONPATH` 与 UTF-8，并用 `pythonw` 启动，不弹控制台窗口。缺少 PySide6 或 Python 时会在窗口里给出提示。

程序从资料根目录读取 `knowledge/`、`questions/` 和 `schemas/`，后台更新 `data/index.sqlite3`。作答、考试和复习记录另存于 `data/user.sqlite3`。在 Obsidian 中将 `knowledge/` 作为 Vault 打开即可共用源文件。桌面草稿保留原来的 .xopp 文件，支持翻页预览、调用 Xournal++ 原生编辑和恢复备份。之前从旧网页导出的作答记录仍可用「应用 → 导入旧网页答题记录」导入；网页端本身已移除，未导出过的浏览器记录需要从 Git 历史取回旧页面自行导出。

在 Obsidian 或其他编辑器中保存资料后，客户端会自动检测变更并刷新索引；也可点击「刷新资料索引」。资料校验失败时会提示错误，并继续显示上一次有效索引。文件监听不可用时，客户端每 30 秒检查一次作为兜底。

导入新题目时先运行 `python scripts/import_questions.py <文件>` 预检，确认后加 `--apply`。当前接收 v2 草稿及其已存在的知识草稿引用。外部维护工具可编辑草稿，内容通过 `python scripts/review_content.py` 或桌面端「内容审核」预览差异和校验结果，再由人工确认写入。

验证入口为 `python scripts/check_all.py --unit --desktop`。在 Windows 环境安装 PyInstaller 6.12.0 后可运行 `scripts/build_desktop.ps1`，默认构建无控制台的 onedir 目录，诊断构建可加 `-Console`。产物位于 `data/release/dist/xc/`，请保持整个目录一起使用。客户端「应用 → 备份资料与学习记录」可选择本地目录，后台备份并校验当前资料及实际数据目录。备份可用 `python scripts/backup_v2_baseline.py --extract <归档> --destination <新目录>` 解包恢复。

阶段 0 的独立 Qt 预研入口为 `python scripts/desktop_poc.py`；运行环境和结果见[阶段 0 记录](docs/decisions/0003-v2-phase-zero.md)。执行 `python scripts/backup_v2_baseline.py` 会在被 Git 忽略的 `data/backups/v2-baseline/` 中生成带 SHA256 清单的迁移前快照。

## Obsidian 与 Xournal++ 联动

知识笔记通过 `obsidian://open?path=<绝对路径>` 唤起 Obsidian 打开；文件不属于任何已注册 Vault 时 Obsidian 会静默失败，因此客户端先读 Vault 注册表判断，拒绝时提示改用「打开 Vault 文件夹」或「在本地编辑器中打开」。

在 Windows 版的「专项训练」打开一道题后，点击「停靠编辑」。右侧显示 Xournal++ 的原生工具栏和画布，可以边答题边写草稿。用 Xournal++ 的保存按钮或 Ctrl+S 写入本题的 .xopp 文件，再用「显示已保存预览」确认。拖动分隔线可调整草稿区宽度。切题或关闭客户端会把当前编辑器恢复为独立窗口，保留其中尚未保存的内容供继续处理。也可点击「并排打开」或「用 Xournal++ 编辑」。初版实测环境和范围见[验收记录](docs/decisions/0015-v21-acceptance.md)。

实机校验脚本（需要 PySide6，且 Obsidian 已在运行）：

```powershell
python scripts/obsidian_link_check.py --root <资料根目录> --data-dir <数据目录> --expect open
python scripts/xournal_link_check.py --root <资料根目录> --data-dir <数据目录>
```

`xournal_link_check.py` 会向草稿写入模拟笔迹，请指向集成数据目录；草稿已有内容时脚本会拒绝执行，除非加 `--force`。

## v3.0 知识学习工作台

从「知识学习」进入教材手册、公式与规则、知识关系、对比、动态演示和主动回忆。先选择模块，再从左侧教材或分类目录选择章节、模型或知识点。速查支持按类型、收藏和关键词筛选，回忆卡可在当前范围和整个模块之间切换。快捷键 `Ctrl+1` 至 `Ctrl+6`切换六个视图，`Ctrl+K`聚焦知识搜索。

数量关系模块可体验和值频数、两人合作、相向运动和容斥演示；资料分析模块可体验连续两期增长演示。移动滑块或使用方向键调整参数，选择「复位参数」恢复题设。操作与验收见 [B4 记录](docs/decisions/0021-v3-learning-views.md)。

现有样例仍待审核，打开「查看待审核内容」后可浏览数量关系教材样例与其余模块笔记。教材声明由 `knowledge/learning/curricula/` 提供。学习阶段、验收和运行截图见 [v3.0 路线图](docs/roadmap/v3.0-learning-workbench.md) 和 [B2 验收记录](docs/decisions/0019-v3-learning-workbench.md)。

## 当前内容

- `knowledge/taxonomy.yaml` 是分类权威来源（当前 487 个分类）；`candidate` 仅表示目录候选，`draft` 表示已有草稿，不代表审核通过。
- `knowledge/` 六模块合计 **159 个知识节点文件**（含数量关系中由 PDF 讲义整理的样例与其余模块笔记）；`knowledge/methods/` 保存 **14 个通用方法草稿**。旧文中的「29 个知识草稿」仅指早期数量关系样例子集，不等于全部节点数，已按当前口径更正。
- `questions/` 包含 **12 道题目草稿**（1 道来源未核实的整理题和 11 道原创练习）。整理题依据设计文档，题意中的直接返回及双向同耗时是整理假设。
- `schemas/` 定义分类、知识 front matter 和题目格式；`templates/` 提供新增模板。跨模块主节点仅允许「常识判断 → 政治理论」单向白名单，题位模块始终与原卷一致（见决策 0038）。
- `scripts/validate.py` 检查格式、ID、状态、主要引用和题目基本约束；`scripts/report.py` 从源文件输出分类统计和公式索引，不另存权威副本。交互契约版本为 `G1-D1-R4`（见 `snapshots/contracts/`），R3 及更早版本保留为历史，不覆盖。
- `scripts/verify_b_manifest.py` 只读校验 Agent B 的交付清单（节点/题位映射、跨模块标记与摘要），`scripts/verify_learning_chain.py` 在隔离资料根预演真实学习链路；二者都不写正式资料根、不打印题目正文。
- `tests/math/` 独立枚举验证同和值特殊公式；自动测试通过不等于人工审核或证明所有适用条件。

## 环境与命令

Python 3.9 或更新版本。客户端界面需要 `requirements-desktop.txt`，只做数据校验时用 `requirements.txt`。在项目根目录运行：

```powershell
python -m pip install -r requirements.txt
python -m pip install -r requirements-desktop.txt
python scripts/validate.py
python -m unittest discover -s tests/data -v
python -m unittest discover -s tests/math -v
python scripts/report.py
```

一键检查用 `python scripts/check_all.py --unit --desktop`，它依次运行结构校验、数据测试、数学测试、桌面文件监听测试和桌面冒烟测试。加 `--strict` 可使请求的检查因依赖缺失而跳过时返回非零。

知识中心支持目录、搜索、关联题目、公式显示和复制，以及真实关系图。独立「题库」页按题型、来源、难度和作答进度筛选，预览材料题组并安全隐藏答案；导入预检只校验、不写入。进入「专项训练」可答题、计时、保存草稿并查看 Xournal++ 预览。客户端是唯一入口：不启动 HTTP 服务，不依赖浏览器，也不需要单独启动任何后台进程。设置页提供主题、Obsidian、Xournal++、索引和备份入口，并记录窗体尺寸。配色、字号、间距与对比度规范见 [UI 系统](docs/design/ui-system.md)。

草稿纸由 Xournal++ 负责书写。每题对应 `drafts/<题目ID>.xopp`，保存后客户端把当前页导出到 `data/desktop-previews/<题目ID>.png` 并自动刷新。草稿按题目隔离，可单独备份与恢复；「重置草稿」会先把原文件移到 `drafts/.backup/` 再重建空白页。`drafts/` 与 `previews/` 属于个人数据，已在 `.gitignore` 中排除，不要提交。

Xournal++ 路径按 `XOURNALPP_EXE` 环境变量、`tools/xournalpp/bin/`、常见安装位置和 `PATH` 依次查找；本机为 `D:\Xournal++\xournalpp-1.3.8-windows-portable-AMD64\bin\xournalpp.exe`。找不到时客户端提示草稿预览与打开不可用，答题仍可继续。

也可以通过「应用 → 设置 Xournal++ 路径」选择程序，客户端检查版本成功后优先使用所选路径。发现 Xournal++ 紧急恢复文件时，客户端会提示在 Xournal++ 中自行处理，不会删除该文件。训练分栏宽度会保存；计算题键入后会自动保存答案。错题页可以筛选到期任务、暂停和恢复复习，并调整复习间隔；默认间隔为 1、3、7、14、30 天。

学习首页可设置每日题量、学习时长、目标日期和六模块比重；建议根据本地到期复习与实际作答统计生成。复习与分析页的「公式与规则记忆卡」直接读取当前可见知识节点，可先主动回忆、再揭示原文，并按复习间隔保存下次日期；卡片进度不复制知识内容。

作答历史可按记录类型、分类/模型、难度、题目来源、知识点和日期筛选，双击打开保存的作答快照与解析。统计显示本地正确率、实测用时、知识覆盖和每日趋势，可将筛选结果导出为 CSV 或 JSON；不同记录来源分别统计，没有有效用时或可用知识节点时不补造数字。

作答、考试和复习记录保存在 `data/user.sqlite3`。答案保存失败时客户端提示重试，且阻止切题。当前题目均为草稿，需勾选「查看待审核内容」才可见。

知识正文、练习、模考和公式速查中的 Markdown 支持 `$…$` 行内公式和 `$$…$$` 独立公式，随程序提供离线 KaTeX。渲染不可用时保留 LaTeX，可用右键菜单复制原始 Markdown。知识图片使用 `knowledge/assets/` 内的受控图片，试题图片按附件 ID 登记。KaTeX 和字体许可证位于 `xc/assets/katex/`。

模考默认使用整卷计时。若试卷配置为各模块指定时长，模块倒计时依配置顺序运行，当前模块结束后切换到下一个模块。离开客户端期间倒计时继续。模考界面能打开整卷或本题的 Xournal++ 草稿，文件按模考场次保存。错题列表可按知识点筛选并打开原作答与解析。

可用 `python scripts/report.py > report.txt` 临时保存报告，或运行 `python scripts/report.py --vault-navigation` 从分类重新生成 Obsidian 导航。Windows 终端如遇中文显示异常，可在当前会话设置 `$env:PYTHONUTF8='1'`。

## 维护流程

1. 先检索分类、节点及通用方法，优先复用已有模型；不要更改已经分配的 ID。
2. 新增节点时先在 `taxonomy.yaml` 找到或登记三级节点，再复制 `templates/knowledge.md` 到对应类别和模型目录，填好 ID、条件、推导、例题、边界、方法和题目引用。已有内容初始状态保持 `draft`，分类状态与知识文件同步。
3. 题目按来源追加到对应 `questions/*/*.jsonl`，每行一个 JSON 对象，参考现有示例；原创题与来源待核实题分开。未经核实不得填写考试来源。题目与节点应双向关联。
4. 方法可参考 `templates/method.md` 编写。数学特殊公式需增加独立枚举或推导测试，并覆盖不适用情形。
5. 运行上面的校验、数学测试和报告；检查输出后再人工审核。校验通过不自动发布。

校验核对结构和引用，题目来源与知识发布仍由人工审核。已实现范围与待验收项见[桌面迁移记录](docs/decisions/0004-v2-desktop.md)。当前阶段任务、验收标准与进度以 [v4.0.1 统一架构](docs/roadmap/xc_architecture_v4.0.1_unified.md) 第 14 节（D0–D4）为准；旧的 [v2.1 实施计划](docs/roadmap/v2.1-implementation.md) 仅作历史参考。D1–D3 的阶段决策记录依次见 `docs/decisions/0023` 至 `0029`。
