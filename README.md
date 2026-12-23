# 行测研习室

**行测研习室帮助学习者把表述不同的题归为可复用的模型，在考场上快速辨型、核条件、选快解，知道什么时候必须换法。** 历年原卷和网友回忆版用于归纳、反例、迁移验证与出处回查。采用独立 Qt 桌面客户端，保留专项练习、整卷模考和 Xournal++ 草稿。

## 当前设计与实施入口

- [v5.2 设计复核与架构增量方案](docs/roadmap/xc_architecture_v5.2.md) 明确核心学习闭环、发现的缺陷、当前改造及后续优先级。
- [v5.2 原生 Qt 界面系统](docs/design/ui-system.md) 统一信息架构、组件、图谱和统计图验收。

- [v5.1 最终架构设计与设计目的](docs/roadmap/xc_architecture_v5.1.md) 确定核心学习目标、数据关系与产品边界。
- [题型归纳与速解知识工程建设规范](docs/roadmap/xc_knowledge_engineering_v5.1.md) 说明如何从一组题提取共同结构、确定模型分界、比较方法并验证反例。
- [平台后续实现与改造步骤](docs/roadmap/xc_implementation_v5.1.md) 按 S0～S4 推进首页入口、模型卡、短练、同法迁移和个人比较，给出 LRN 验收用例。
- [真题数据基础建设](docs/roadmap/xc_exam_data_v5.1.md) 说明批量接入、增量更新、核验和恢复。
- [AGENTS.md](AGENTS.md) 约定 A/B/C 职责与分项验收。设计版本与数据契约分别管理，当前基线为 G1-D1-R7。
- [文档索引](docs/index.md) 为唯一文档索引；[GOALS.md](GOALS.md) 长期目标，[ARCHITECTURE.md](ARCHITECTURE.md) 架构总览，[项目状态](docs/context/PROJECT_STATE.md) 当前状态。

### v5.2.1 执行入口

先看 [2026-12-23 实现审核](docs/reports/stages/xc_implementation_review_20261223.md)，按[后续实施与复验计划](docs/roadmap/xc_followup_20261223.md)推进（用户已拍板暂停扩样先整改，第 0 步已完成，契约 G1-D1-R7）。先核对个人五问的分母、未见题族资格、首页推荐和计时，再分组验收承上启下、工程合作、增长率计算与比较。A 负责服务，B 负责内容证据，C 负责原生界面。软件、正式内容和真实学习结果分别验收，具体判据见[架构](docs/roadmap/xc_architecture_v5.2.md)和[实施清单](docs/roadmap/xc_implementation_v5.1.md)。

**当前设计以 v5.2 增量方案为准，未冲突的 v5.1 细节继续有效。** v5.0 和更早的执行计划仅供追溯，[v4.0.1 架构](docs/roadmap/xc_architecture_v4.0.1_unified.md) 保留为兼容参考。开发 A 侧应用时只读 B 的内容。B 在独立工作区启动任务时应显式加载本仓库规则、此入口和以上当前主文档和界面规范，并注明版本。

## 已有能力和下一步

| 范围 | 已有基础 | 下一阶段重点 |
|---|---|---|
| 学习 | 教材、公式、对比、关系图、演示、回忆、关联练习及辨型与方法服务 | 先打通单模型首学与复测，再用承上启下、工程合作和增长率验证跨模块学习闭环 |
| 方法 | 已有通用方法、具体策略、解析与题目关联 | 修复多解索引和跨入口判定，核实不同策略与具体解法 |
| 真题 | 单批预检与导入、原卷和材料、模考、错题、草稿 | 复验资料根隔离，按模型交接有来源的题族证据 |
| 验收 | 夹具和 UI 回归已有通过记录，跨页面反例仍存在 | 分别报告软件、真实内容及用户学习表现 |

例如合作施工和两管注水都可以先核对“同一总量、同时、效率可加”。把一管改为排水就要改变符号，有人晚加入就要分段。用户应能自己判断这些变化。首轮软件验证可用隔离夹具，无需等待全部试卷导入；但夹具不能证明真实题可用、用户学会或能做未见题迁移。

截至基线 2026-12-21（9c8fd43），公开树结构校验为 **490 个分类、165 个知识节点、136 个公式、14 个通用方法、12 道公开样题**。据 [G4-039 导入报告](docs/reports/integration/G4-039-20261221.md)，本机正式资料根有 28 套真题、3195 个题位；真实题均为草稿，独立选法正式资格仍为 0。该报告口径不等同本轮直接核验私有根，也不等同已完成知识归纳。正式资料与个人记录不随公开树分发。

## 启动桌面客户端

在应用仓库根目录安装桌面依赖。

```powershell
python -m pip install -r requirements-desktop.txt
```

**日常使用。** Windows 可双击 `启动客户端.bat`。脚本先切到仓库根，检测到同级 `..\xc-data-root\questions` 时优先使用该资料根，学习数据仍在应用仓库的 `data/`。未检测到时使用仓库样例。直接执行 `python -m xc` 默认读取当前目录，数据默认写入所选资料根下的 `data/`。如需固定路径，可从下面两种启动方式中选一种。

```powershell
# 正式资料根已就绪时，与批处理的正式路径一致
python -m xc --root "..\xc-data-root" --data-dir ".\data"

# 浏览公开样例，索引和学习记录放在单独目录
python -m xc --root . --data-dir ".\data\sample"
```

`--root` 指定资料根，包含 `knowledge/`、`questions/` 和 `schemas/`。`--data-dir` 指定索引 `index.sqlite3`、个人记录 `user.sqlite3` 和预览缓存所在目录。专项草稿仍在资料根的 `drafts/`，需要写入的集成测试同时隔离资料根和数据目录。将所选资料根的 `knowledge/` 作为 Obsidian Vault 打开即可共用源文件。旧网页导出的作答记录仍可通过“应用 → 导入旧网页答题记录”导入。网页端已移除，未导出的浏览器记录需要从 Git 历史取回旧页面自行导出。

在 Obsidian 或其他编辑器中保存资料后，客户端会自动检测变更并刷新索引。也可点击「刷新资料索引」。资料校验失败时会提示错误，并继续显示上一次有效索引。文件监听不可用时，客户端每 30 秒检查一次作为兜底。

### 预检与维护

- 公开样例按 `python scripts/import_questions.py "$file"` 预检，`$file` 为待导入的题目文件。当前接收 v2 草稿及已存在的知识草稿引用。外部维护先保留草稿，使用 `python scripts/review_content.py stage "$proposal"` 预检提案 JSON，`$proposal` 为提案文件路径。也可在桌面“内容审核”查看已入队提案，再由人工确认。
- 私有真题按[真题数据基础建设](docs/roadmap/xc_exam_data_v5.1.md)使用 `python scripts/import_batch.py "$batch" --private-root "$isolated" --json`。其中 `$batch` 为单批目录，`$isolated` 为仓库外隔离根。省略 `--apply` 只预检。正式写入须另有相应授权。

验证入口为 `python scripts/check_all.py --unit --desktop`。在 Windows 环境安装 PyInstaller 6.12.0 后可运行 `scripts/build_desktop.ps1`，默认构建无控制台的 onedir 目录，诊断构建可加 `-Console`。产物位于 `data/release/dist/xc/`，请保持整个目录一起使用。客户端「应用 → 备份资料与学习记录」可选择本地目录，后台备份并校验当前资料及实际数据目录。备份可用 `python scripts/backup_v2_baseline.py --extract <归档> --destination <新目录>` 解包恢复。

阶段 0 的独立 Qt 预研入口为 `python scripts/desktop_poc.py`。运行环境和结果见[阶段 0 记录](docs/decisions/0003-v2-phase-zero.md)。执行 `python scripts/backup_v2_baseline.py` 会在被 Git 忽略的 `data/backups/v2-baseline/` 中生成带 SHA256 清单的迁移前快照。

## Obsidian 与 Xournal++ 联动

知识笔记通过 `obsidian://open?path=<绝对路径>` 唤起 Obsidian 打开。文件不属于任何已注册 Vault 时 Obsidian 会静默失败，因此客户端先读 Vault 注册表判断，拒绝时提示改用「打开 Vault 文件夹」或「在本地编辑器中打开」。

在 Windows 版的「专项训练」打开一道题后，点击「停靠编辑」。右侧显示 Xournal++ 的原生工具栏和画布，可以边答题边写草稿。用 Xournal++ 的保存按钮或 Ctrl+S 写入本题的 .xopp 文件，再用「显示已保存预览」确认。拖动分隔线可调整草稿区宽度。切题或关闭客户端会把当前编辑器恢复为独立窗口，保留其中尚未保存的内容供继续处理。也可点击「并排打开」或「用 Xournal++ 编辑」。初版实测环境和范围见[验收记录](docs/decisions/0015-v21-acceptance.md)。

实机校验需安装 PySide6 并先启动 Obsidian。请将 `$isolated` 和 `$testData` 分别设置为隔离资料根和临时数据目录。

```powershell
python scripts/obsidian_link_check.py --root "$isolated" --data-dir "$testData" --expect open
python scripts/xournal_link_check.py --root "$isolated" --data-dir "$testData"
```

`xournal_link_check.py` 会向草稿写入模拟笔迹。仅在隔离副本中运行，已有笔迹时保留脚本的默认拒绝保护。

## 当前知识学习工作台

从「知识学习」进入教材手册、公式与规则、知识关系、对比、动态演示、主动回忆和关联练习。先选择模块，再从左侧教材或分类目录选择章节、模型或知识点。速查支持按类型、收藏和关键词筛选，回忆卡可在当前范围和整个模块之间切换。`Ctrl+1` 至 `Ctrl+7` 切换七个视图，`Ctrl+K` 聚焦知识搜索。

数量关系模块可体验和值频数、两人合作、相向运动和容斥演示。资料分析模块可体验连续两期增长演示。移动滑块或使用方向键调整参数，选择「复位参数」恢复题设。操作与验收见 [B4 记录](docs/decisions/0021-v3-learning-views.md)。

现有样例仍待审核，打开「查看待审核内容」后可浏览数量关系教材样例与其余模块笔记。教材声明由 `knowledge/learning/curricula/` 提供。早期工作台的开发与验收记录见 [v3.0 路线图](docs/roadmap/v3.0-learning-workbench.md) 和 [B2 验收记录](docs/decisions/0019-v3-learning-workbench.md)。

## 当前内容

- `knowledge/taxonomy.yaml` 是分类权威来源（当前 490 个分类）。`candidate` 仅表示目录候选，`draft` 表示已有草稿，不代表审核通过。
- `knowledge/` 六模块合计 **165 个知识节点文件**。`knowledge/methods/` 保存 **14 个通用方法草稿**。草稿需要开启「查看待审核内容」才可见，结构校验通过不表示内容已获审核。
- `questions/` 包含 **12 道题目草稿**（1 道来源未核实的整理题和 11 道原创练习）。整理题依据设计文档，题意中的直接返回及双向同耗时是整理假设。
- `schemas/` 定义分类、知识 front matter 和题目格式。`templates/` 提供新增模板。跨模块主节点仅允许「常识判断 → 政治理论」单向白名单，题位模块始终与原卷一致（见决策 0038）。
- `scripts/validate.py` 检查格式、ID、状态、主要引用和题目基本约束。`scripts/report.py` 从源文件输出分类统计和公式索引，不另存权威副本。交互契约版本为 `G1-D1-R7`（见 `snapshots/contracts/`），R6 及更早版本保留为历史，不覆盖。
- `scripts/verify_b_manifest.py` 只读校验 Agent B 的交付清单（节点/题位映射、跨模块标记与摘要），`scripts/verify_learning_chain.py` 在隔离资料根预演真实学习链路。二者都不写正式资料根、不打印题目正文。
- `tests/math/` 独立枚举验证同和值特殊公式。自动测试通过不等于人工审核或证明所有适用条件。

## 环境与命令

Python 3.9 或更新版本。客户端界面需要 `requirements-desktop.txt`，只做数据校验时用 `requirements.txt`。下列命令均从项目根目录运行。

```powershell
python -m pip install -r requirements.txt
python -m pip install -r requirements-desktop.txt
python scripts/validate.py
python -m unittest discover -s tests/data -v
python -m unittest discover -s tests/math -v
python scripts/report.py
```

一键检查用 `python scripts/check_all.py --unit --desktop`，它依次运行结构校验、数据测试、数学测试、桌面单元测试和桌面冒烟测试。加 `--strict` 可使请求的检查因依赖缺失而跳过时返回非零。

## 现有桌面功能与记录

知识中心支持目录、搜索、关联题目、公式显示和复制，以及真实关系图。独立「题库」页按题型、来源、难度和作答进度筛选，预览材料题组并安全隐藏答案。导入预检只校验、不写入。进入「专项训练」可答题、计时、保存草稿并查看 Xournal++ 预览。客户端直接运行，不启动 HTTP 服务，不依赖浏览器，也不需要单独启动任何后台进程。设置页提供主题、Obsidian、Xournal++、索引和备份入口，并记录窗体尺寸。配色、字号、间距与对比度规范见 [UI 系统](docs/design/ui-system.md)。

草稿纸由 Xournal++ 负责书写。每题对应 `drafts/<题目ID>.xopp`，保存后客户端把当前页导出到 所选数据目录的 `desktop-previews/<题目ID>.png` 并自动刷新。草稿按题目隔离，可单独备份与恢复。「重置草稿」会先把原文件移到 `drafts/.backup/` 再重建空白页。`drafts/` 与 `previews/` 属于个人数据，已在 `.gitignore` 中排除，不要提交。

Xournal++ 路径按 `XOURNALPP_EXE` 环境变量、`tools/xournalpp/bin/`、常见安装位置和 `PATH` 依次查找。本机为 `D:\Xournal++\xournalpp-1.3.8-windows-portable-AMD64\bin\xournalpp.exe`。找不到时客户端提示草稿预览与打开不可用，答题仍可继续。

也可以通过「应用 → 设置 Xournal++ 路径」选择程序，客户端检查版本成功后优先使用所选路径。发现 Xournal++ 紧急恢复文件时，客户端会提示在 Xournal++ 中自行处理，不会删除该文件。训练分栏宽度会保存。计算题键入后会自动保存答案。错题页可以筛选到期任务、暂停和恢复复习，并调整复习间隔。默认间隔为 1、3、7、14、30 天。

学习首页可设置每日题量、学习时长、目标日期和六模块比重。建议根据本地到期复习与实际作答统计生成。复习与分析页的「公式与规则记忆卡」直接读取当前可见知识节点，可先主动回忆、再揭示原文，并按复习间隔保存下次日期。卡片进度不复制知识内容。

作答历史可按记录类型、分类/模型、难度、题目来源、知识点和日期筛选，双击打开保存的作答快照与解析。统计显示本地正确率、实测用时、知识覆盖和每日趋势，可将筛选结果导出为 CSV 或 JSON。不同记录来源分别统计，没有有效用时或可用知识节点时不补造数字。

作答、考试和复习记录保存在所选数据目录的 `user.sqlite3`。答案保存失败时客户端提示重试，且阻止切题。

知识正文、练习、模考和公式速查中的 Markdown 支持 `$…$` 行内公式和 `$$…$$` 独立公式，随程序提供离线 KaTeX。渲染不可用时保留 LaTeX，可用右键菜单复制原始 Markdown。知识图片使用 `knowledge/assets/` 内的受控图片，试题图片按附件 ID 登记。KaTeX 和字体许可证位于 `xc/assets/katex/`。

模考默认使用整卷计时。若试卷配置为各模块指定时长，模块倒计时依配置顺序运行，当前模块结束后切换到下一个模块。离开客户端期间倒计时继续。模考界面能打开整卷或本题的 Xournal++ 草稿，文件按模考场次保存。错题列表可按知识点筛选并打开原作答与解析。

可用 `python scripts/report.py > report.txt` 临时保存报告，或运行 `python scripts/report.py --vault-navigation` 从分类重新生成 Obsidian 导航。Windows 终端如遇中文显示异常，可在当前会话设置 `$env:PYTHONUTF8='1'`。

## 公开样例与知识内容维护流程

按职责使用以下流程。B 负责知识与题目，A 负责应用和验收夹具。私有原卷、回忆版、答案、解析和图片在授权的私有区处理，不能按公开样例路径提交。

1. 先检索分类、节点及通用方法，按知识工程规范比较共同结构和最近邻差异，保留已分配 ID。
2. 需要新节点时先在 `knowledge/taxonomy.yaml` 确认所属模块、类别与模型，再按 `templates/knowledge.md` 编写信号、条件、第一步、失效边界、保底方法、例题和证据。初始保持 `draft`，分类状态与知识文件同步。
3. 题目按来源追加到对应 `questions/*/*.jsonl`，每行一个 JSON 对象，参考现有示例。原创题与来源待核实题分开。未经核实不得填写考试来源。题目与节点应双向关联。
4. 方法可参考 `templates/method.md` 编写。标注通用思想、对应模型与具体策略。数学特殊公式需增加独立枚举或推导测试，并覆盖不适用情形。
5. 运行上面的校验、数学测试和报告。检查输出后再人工审核。校验通过不自动发布。

校验核对结构和引用，题目来源与知识发布仍由人工审核。已实现范围与待验收项见[桌面迁移记录](docs/decisions/0004-v2-desktop.md)。后续任务与验收见[平台改造步骤](docs/roadmap/xc_implementation_v5.1.md)。历史 D1–D3 的阶段决策记录见 `docs/decisions/0023` 至 `0029`。
