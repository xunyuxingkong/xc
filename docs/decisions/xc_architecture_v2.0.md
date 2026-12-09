# 行测研习室（xc）｜全行测智能学习桌面客户端与 Obsidian 知识库总体架构及实施方案

> 版本：v2.0（完整替代设计，不是 v1.1 的简单增量）  
> 日期：2026-12-09  
> 仓库：https://github.com/xunyuxingkong/xc  
> 基线：`main` / `f2dfeda7bd8c194d55838a4419565afccf26669b`  
> 最新提交说明：记录 Git 远端配置与网络注意事项；提交时间 2026-12-09 06:13:29 UTC（北京时间 14:13:29）。  
> 面向：项目维护者、Codex、Cursor、Antigravity 等开发代理。  
> 文档状态：设计与实施规范；没有修改远端仓库，没有在 Windows 实机运行本方案。

---

## 0. 总体决策与阅读说明

本项目的定位由“数量关系数学知识库”升级为 **覆盖整个行政职业能力测验（行测）的本地智能学习桌面客户端**。数量关系只是第一个已经实现部分内容的业务模块；不再把所有知识节点都假设为数学公式模型。

以下决策优先于仓库原 `xingce_project_design_v1.1.md` 及原 HTML 原型中不一致的内容：

1. **全行测范围**：政治理论、常识判断、言语理解与表达、数量关系、判断推理、资料分析六大业务模块。考试模块、题量、计时及试卷结构由考试配置决定，不把某年国考、省考或四川省考的结构硬编码为统一标准。允许扩展其他地区考试变体（如数字推理）及以后独立的考试科目；申论不属于本期范围。
2. **独立桌面 UI**：Windows 优先，交付独立可启动的桌面客户端，有自己的主窗口、菜单、分屏布局、设置、快捷键和任务栏图标。最终不要求打开 Chrome/Edge，不要求手动启动 HTTP 服务，不以浏览器页面作为正式交付形态。
3. **本地优先**：核心知识、做题、草稿、错题、检索、复习统计均离线可用；只有用户主动发起的 AI、更新检查等操作才需要联网。
4. **Obsidian 融合**：现有 `knowledge/` 直接作为 Vault；Markdown/YAML 是正式知识权威数据，Obsidian 是可选的独立编辑/阅读工具，而不是客户端运行时依赖。通过文件系统、稳定 ID、增量索引和 URI 松耦合接入，不嵌入 Obsidian 软件本体。
5. **Xournal++ 延续**：保留已有 Xournal++ 原生编辑、`.xopp` 文件管理与客户端内预览机制。禁止无故替换成 Canvas、Excalidraw 或自研笔迹引擎。先做到桌面客户端内稳定的草稿预览及一键原生编辑，再验证是否可真正将 Xournal++ 原生窗口停靠到客户端；两者是不同能力，不得混称。
6. **文件优先**：保留 `knowledge/taxonomy.yaml`、知识 Markdown、`questions/**/*.jsonl` 与现有稳定 ID；SQLite 保存用户业务数据及可重建知识/题库索引。不建立两份独立可编辑的知识库。
7. **渐进式迁移**：先建立回归基线，提取现有服务、升级数据格式，再引入独立客户端；旧离线网页及草稿服务在迁移期继续可用，验收后降级为开发调试入口。不要推倒重写。
8. **知识质量优先**：候选目录不等于已建设知识；AI 生成不等于已审核；自动校验不等于数学证明或事实真实性。正式题库与正式知识仅展示已发布内容，草稿需主动切换。
9. **轻量技术路线**：Python + PySide6 + SQLite + 本地 Markdown 渲染 + Git 为主线。RAGFlow、GraphRAG、向量数据库均不是一期强制依赖。

文中“当前”指固定 Git 提交中的可见内容；“目标”指需新增或改造的功能。任何未经过实际测试的方案不得写成已经实现。

## 1. 仓库基线审计与改造差异

### 1.1 已读取的真实代码与文档

基于 GitHub 默认分支最新提交读取仓库树（81 个树条目，未截断）及关键文件，不使用旧设计文档推断当前实现。

| 现有路径 | 当前实际情况 | v2.0 处置 |
|---|---|---|
| `README.md`、`AGENTS.md` | 项目定位仍是数量关系；明确知识文件优先、未经审核保持 draft | 保留维护原则，更新全行测/桌面应用/Obsidian 规范 |
| `xingce_project_design_v1.1.md` | 数量关系为核心的旧总体设计 | 保留历史，标记已被 v2.0 替代 |
| `xingce_ui_prototype.html` | 静态交互设计参考，不连接真实知识源 | 归档，可复用视觉理念，不能作为已完成产品 |
| `knowledge/taxonomy.yaml` | v1；顶层 `categories`，20 类数量关系、46 个二级模型；仓库验证记录统计分类条目 293 个 | 迁移为 module → category → model → node，保留所有原 ID、顺序和内容 |
| `knowledge/quantitative/` | 6 个数学知识草稿 | 原位置保留，兼容迁移，不自动发布 |
| `knowledge/methods/` | 14 个通用方法草稿 | 保留原 ID，补充模块适用范围；扩充非数学方法 |
| `knowledge/redirects.yaml` | 稳定 ID 重定向规则 | 保留并完善循环、失效目标及历史引用校验 |
| `questions/original/questions.jsonl`、`questions/unverified/questions.jsonl` | 共 6 道题：5 道原创练习、1 道来源未核实的整理题；均为草稿 | 原始 JSONL、ID、来源状态保留，增加其他模块和题组 |
| `schemas/*.schema.json` | 知识、题目 `module` 只允许 `quantitative`；知识必须至少一条公式；分类无模块层 | 升级 schema，按模块/知识类型设定条件约束 |
| `scripts/validate.py` | 只遍历数量关系，固定数学章节，检查 ID、双向引用、重定向、来源字段 | 提取为可复用校验库，支持全部模块、题组、素材和发布规则 |
| `scripts/report.py` | 固定数量关系分类和公式索引 | 扩充为全模块覆盖、规则、公式、来源审核报告 |
| `scripts/build_frontend_data.py` | 校验后导出 `frontend/data.js`，只读取 `knowledge/quantitative/` | 迁移期兼容所有模块；桌面客户端改从统一 Repository/SQLite 索引读取 |
| `frontend/index.html`、`app.js`、`styles.css` | 离线知识中心；有目录、搜索、草稿过滤、公式展示、单模型频数图；UI 与渲染仍偏数学 | 保留回归用例与视觉布局；抽离通用能力，逐步迁入 Qt 原生主 UI |
| `frontend/practice.html`、`practice.js`、`practice.css` | 浏览器专项训练；可调分屏；题目答题与计时存 `localStorage`，保存失败阻止切题 | 迁移到原生训练工作台与 SQLite；先迁移数据，后下线旧入口 |
| `scripts/practice_server.py` | `ThreadingHTTPServer` + `DraftStore`；启动 Xournal++ 原生窗口、CLI 导出首页 PNG、备份重置 | 保留 `DraftStore` 核心，抽象成桌面草稿适配器；逐步去除正式运行时对 HTTP 的依赖 |
| `tests/data/`、`tests/math/`、`tests/server/`、`tests/frontend/` | 已有结构、公式、HTTP 草稿生命周期、前端 smoke 和浏览器专项训练测试 | 先运行并冻结基线，再补全模块、Qt UI、真实 Xournal++/Obsidian 联动测试 |
| `requirements.txt` | PyYAML、jsonschema；README 要求 Python 3.9+ | 开发与正式桌面依赖拆分，目标 Python 3.12 + 经验证锁定的 PySide6 版本 |
| `.gitignore` | 已排除 data、草稿、预览、SQLite、环境等 | 保持并补齐 Vault 私有笔记、工作区状态、密钥、构建目录等 |

基线参考：[固定提交树](https://github.com/xunyuxingkong/xc/tree/f2dfeda7bd8c194d55838a4419565afccf26669b)、[提交详情](https://github.com/xunyuxingkong/xc/commit/f2dfeda7bd8c194d55838a4419565afccf26669b)。旧验证记录在 `docs/decisions/0002-validation-record.md`，记录 6 个知识、6 个公式、14 个方法、6 道题及此前测试通过情况。这些是仓库已有记录，不是本次重新执行的测试结果。

### 1.2 特别纠正的两个误差

**范围误差：** 用户明确要覆盖完整行测，但当前 Git 版本的实际数据、Schema、校验和 UI 仍限定数量关系。因此本方案把全行测作为必须实现的目标，而不是宣称现有代码已经实现六大模块。

**草稿嵌入误差：** 当前代码用 `subprocess.Popen` 启动 Xournal++ 原生窗口；`practice.html` 的右侧展示 `<img>` 草稿预览，保存后轮询/导出更新第一页 PNG。现有提交没有 Win32 子窗口嵌入、Qt 原生窗口容器或可在预览区直接写入 Xournal++ 的代码。应保留其真实可用的集成，后续把原生窗口停靠作为明确的技术验证项，不能把 PNG 当可编辑画布。

### 1.3 当前主要缺口

- 全模块分类和非数学知识模板缺失；分类 schema、遍历逻辑、题库、页面文案都与数量关系耦合。
- 题库尚无公共材料、图形推理图片选项、材料关联小题、试卷/模块配置和答案修订版本体系。
- 知识源需手工构建静态 JS，尚无 Vault 监听、增量索引或发布快照。
- 正式 SQLite 学习历史、错题、复习、考试、AI 审核尚未实现；当前每题只保存浏览器中的最近答题状态。
- 当前 `app.js` 取 `meta.formulas[0]`，不能正确处理零公式/多规则知识；正文不是完整 Markdown 渲染。
- 草稿导出持有全局锁，重置和创建需进一步统一并发保护；现有首页预览不可代表多页全部内容；未保存笔迹不能从磁盘获知。
- 本地 HTTP 静态文件服务和进程启动接口需要最小权限及文件白名单；迁移期必须防止跨站调用和项目私有文件暴露。
- 没有独立桌面启动、打包、升级、备份恢复机制，也没有真实 Obsidian/Xournal++ 组合环境回归证据。

## 2. 产品目标与总体功能边界

### 2.1 目标用户与闭环

目标为个人电脑备考国考、四川省考以及其他地区公务员考试的用户，默认单机单用户，无需注册。用户可从题目、知识点、考试模块、错题或复习计划任一入口开始。

```mermaid
flowchart LR
  A[学习目标/考试配置] --> B[模块知识学习]
  B --> C[专项练习/套卷模拟]
  C --> D[答题与Xournal++草稿]
  D --> E[解析与知识关联]
  E --> F[错误归因/复习计划]
  F --> C
  E --> G[人工或AI提炼新知识]
  G --> H[审核与发布]
  H --> B
```

优先实现正确、稳定、可持续维护的学习闭环；不把平台建设变成通用网盘、通用聊天机器人或复杂商业多租户系统。

### 2.2 功能分层与优先级

| 优先级 | 业务模块 | 必须能力 |
|---|---|---|
| P0 | 桌面客户端 | 独立启动、主导航、主题、窗口状态、无网可用、设置与日志 |
| P0 | 全行测知识中心 | 六模块、三级知识目录、公式/规则/概念、Markdown、关联图、来源及状态 |
| P0 | Obsidian 共享 Vault | 一份知识源、原生阅读编辑、链接、Bases、变更监听、索引与冲突处理 |
| P0 | 题库与导入 | 单题/题组、来源、图文、模块/题型过滤、关联知识、版本 |
| P0 | 专项训练 | 选择题、材料题、作答计时、切题保存、解析、Xournal++ 原生草稿 |
| P1 | 公式与规则速查 | 数学公式、言语规则、逻辑规律、常识及政治理论事实卡片 |
| P1 | 错题、复习 | 错因、再次作答、知识关联、间隔复习、历史保存 |
| P1 | 模考 | 考试配置、套卷、倒计时、答题卡、交卷、成绩报告 |
| P1 | 学习分析 | 模块正确率、时长、错因、知识覆盖、近期趋势 |
| P2 | AI 知识工程 | 题目识别、模型候选、事实/数学验证、差异审核、发布 |
| P2 | 动态知识演示 | 数量/资料计算器、判断推理图示、言语结构标注等 |
| P3 | 语义检索增强 | 本地 embedding/RAGFlow 可插拔接入，按实测需要启用 |

首期 P0 不要求填满所有候选知识或题库，不要求接入任何在线服务。验收重点是每个模块至少有一个可验证的端到端样例，以及既有数量关系与草稿能力无回归。

## 3. 总体架构：独立桌面客户端 + 本地知识引擎

### 3.1 架构图

```mermaid
flowchart TB
  subgraph UI[独立桌面客户端 / PySide6]
    Main[QMainWindow / 原生主导航]
    Pages[知识 / 题库 / 训练 / 模考 / 复习 / 分析]
    Renderer[受限的内嵌富文本渲染组件]
    Scratch[原生草稿面板与Xournal++适配入口]
    Main --> Pages
    Pages --> Renderer
    Pages --> Scratch
  end
  subgraph CORE[Python应用与领域服务]
    K[KnowledgeService]
    Q[QuestionService]
    T[TrainingService / ExamService]
    R[ReviewService / AnalyticsService]
    A[AI ProposalService]
    O[ObsidianAdapter]
    X[XournalAdapter / DraftStore]
    I[IndexService / ValidationService]
  end
  Pages --> K & Q & T & R & A
  Scratch --> X
  K --> O & I
  A --> I
  Q --> I
  subgraph SOURCES[本地权威数据]
    V[(knowledge/ Vault: YAML + Markdown)]
    J[(questions/ JSONL + assets + papers)]
    DB[(SQLite 用户库 + 可重建索引库)]
    D[(.xopp 草稿与备份)]
  end
  I --> V & J & DB
  T --> DB
  R --> DB
  X --> D
  O <--> V
  Obs[Obsidian 独立应用] <--> V
  X --> XP[Xournal++ 独立原生进程]
  A --> LLM[可选 LLM API]
  I -. 后期派生同步 .-> RAG[可选 RAGFlow]
```

正式模式不需要浏览器、不开放业务 HTTP 端口。应用服务与 Qt UI 在同一进程，以明确的服务接口、信号和后台任务交互；Xournal++ 以受管理的外部进程启动。知识内容可在独立 Obsidian 中编辑。AI 服务失败不影响本地功能。

### 3.2 技术栈与选择理由

| 层 | 首选技术 | 决策理由 |
|---|---|---|
| 桌面 UI | PySide6 / Qt Widgets | 与现有 Python 基础兼容；原生窗口、分屏、树、表格、系统对话框；不需浏览器 |
| 富文本 | `QWebEngineView`（仅内嵌受控内容）+ markdown-it-py + 本地 KaTeX；基础视图可用 QTextBrowser | 数学、表格、SVG、长文、言语材料可复用成熟 HTML 渲染；并非把客户端作为网站打开 |
| 数据模型 | Pydantic 或 dataclass + JSON Schema 校验 | 文件格式和领域对象分离，现有 JSON Schema 继续作为交换格式约束 |
| 文件处理 | pathlib、PyYAML safe_load、watchdog、hashlib | 延续现有 Python 代码，文件监听及版本指纹 |
| 数据存储 | Python sqlite3 + SQLite WAL（个人库）、FTS5（索引库） | 无额外 DB 服务，支持事务、可重建全文索引 |
| 中文检索 | 精确 ID/标题/别名 + 中文词元预处理 + FTS5，substring 回退 | 默认英文分词不能保证中文分词质量；按真实查询测试，可选 jieba 或 trigram（检测 SQLite 能力） |
| 草稿 | 现有 Xournal++ `.xopp` + CLI + 原生进程适配 | 鼠标、键盘文字、橡皮、图形等由成熟工具承担 |
| 知识管理 | Obsidian Vault、YAML、WikiLink、Bases、Templates | 同源文件，独立阅读，避免重复造编辑器 |
| 可视化 | Qt Graphics View/QPainter、SVG；复杂图表可用本地打包 ECharts | 数量/资料图示、判断推理、图谱；无 CDN 依赖 |
| 数学验证 | Python 精确分数/整数、SymPy（按需） | 公式符号验证、独立枚举、边界测试 |
| AI | 供应商适配器（OpenAI 兼容 API 等）、JSON 输出协议 | 无供应商锁定；默认关闭；不自动发布 |
| 测试 | 现有 unittest + pytest/pytest-qt + 可选 UI 自动化 | 保留原测试，补充 Qt 信号、页面、迁移与集成测试 |
| 发布 | PyInstaller `onedir` 优先；Windows 安装器按需（如 Inno Setup） | 首期保证 Qt WebEngine、资源和 DLL 可完整打包，避免先追求单文件 |
| 版本管理 | Git + 锁定依赖版本 + SQLite 迁移 | 数据可追踪、可回滚、可独立备份 |

Python 3.12、Qt Widgets 和 PyInstaller 是本设计提出的默认选型，需通过阶段 0 在目标 Windows 环境验证，再锁定确切版本。保留旧 Python 3.9 CLI 的兼容期，若必须提高最低版本，应在 README 和迁移说明明确。不要引入 Electron/Node 后端、FastAPI 服务或 Vue 重写作为首期必要条件。

### 3.3 为什么不用“把现有网页装进一个壳”作为最终架构

| 方案 | 特点 | 决策 |
|---|---|---|
| 浏览器 + 本地 HTTP | 现有功能可用，但要启动服务和打开浏览器 | 仅保留迁移期/开发诊断 |
| 桌面壳 + 全部 HTML | 迁移成本低，可先验证独立启动 | 可作为短期过渡，不作为最终 UI 验收 |
| Qt 原生主 UI + 局部富文本内嵌 | 原生导航、设置、训练和窗口交互；知识公式用成熟渲染器 | **最终推荐** |
| 全部 Qt 手绘/自研公式与草稿 | 纯原生但会重复实现成熟能力 | 不采用 |

过渡步骤可用 QWebEngineView 内载现有页面（必要时客户端自管理临时 loopback 服务，用户无需启动）；正式版主导航、知识树、题库表格、训练控制、计时、草稿预览、设置与分析均为 Qt 控件。HTML 只负责复杂正文、公式、图形等必要的富文本区域。正式版无地址栏、无外部浏览器依赖、无手动服务启动。

内嵌渲染边界：本地打包静态资源、禁用远程脚本/任意导航、禁用不需要的 JS 权限、禁止从任意路径读文件；如需 QWebChannel，仅允许受信页面调用明确白名单方法，不能将任意 OS 命令、文件路径或 SQL 暴露给 JS。外链显式提示并由用户选择打开。

### 3.4 应用服务契约（非 HTTP API）

| 服务 | 方法示意 | 说明 |
|---|---|---|
| KnowledgeService | `tree(module, visibility)`, `get_node(id)`, `search(query, filters)`, `related(id)` | 返回 DTO 与索引 revision，不让 UI 直接读 YAML |
| KnowledgeService | `open_in_obsidian(id)`, `get_validation(id)` | 稳定 ID 查当前路径，URI 交给适配器 |
| IndexService | `scan()`, `rebuild()`, `apply_changes(paths)`, `status()` | 后台工作、支持取消；成功快照一次性生效 |
| QuestionService | `search(filters)`, `get_question(id, revision)`, `get_group(id)`, `import_batch(file)` | 来源、图片与题组，返回投影以防答案提前泄露 |
| TrainingService | `start_session(spec)`, `save_answer(attempt, answer, elapsed)`, `submit(attempt)`, `resume(session)` | 幂等提交、事务保存、可恢复 |
| ExamService | `start(profile, paper)`, `pause_if_allowed()`, `submit_session()` | 冻结试卷版本与时间规则 |
| DraftService | `ensure(ref)`, `open(ref)`, `preview(ref, page)`, `reset(ref)`, `download(ref)` | `ref` 为受校验的草稿引用，不接收任意文件路径 |
| ReviewService | `record_error(attempt, reason)`, `due(date)`, `review(event)`, `suspend(item)` | 保存历史与复习计划，不覆盖旧作答 |
| AnalyticsService | `module_stats(range)`, `weak_nodes(range)`, `coverage(profile)` | 明确分母、过滤草稿和无效样本 |
| ProposalService | `propose(input)`, `validate(proposal)`, `approve(proposal, expected_hash)`, `reject()` | 无默认自动写入正式源文件 |
| BackupService | `export(scope)`, `verify(archive)`, `restore(plan)` | 先检查、备份、用户确认，再恢复 |

Qt 信号示意：`indexChanged(revision)`、`draftPreviewReady(ref, revision, path)`、`saveFailed(attempt, error)`、`jobProgress(job_id, progress)`。所有 I/O、索引、AI 和导出在 worker 线程运行；UI 线程只接收数据和渲染。请求带 generation token，防止切题后旧任务结果污染新题。

## 4. 全行测三级知识体系

### 4.1 分层与术语

模块是最外层业务分区，不计入三级知识分类：

```text
行测
└── 模块（module）
    └── 一级：知识/题型大类（category）
        └── 二级：模型或子能力（model）
            └── 三级：具体知识节点（node，独立 Markdown 文件）
```

三级不是固定的“数学公式”概念：数量关系以数学模型为主；资料分析以指标与计算方法为主；言语以语义和语篇规则为主；判断以逻辑、关系及图形规律为主；常识/政治理论以概念、事实、理论、规范和适用时间为主。所有模块可关联通用解题方法、题目、来源和复习记录。

### 4.2 模块 ID 与目录约定

| module ID | 显示名称 | 新节点 ID 前缀 | 主要内容类型 |
|---|---|---|---|
| `political_theory` | 政治理论 | PT | theory, concept, fact, rule |
| `general_knowledge` | 常识判断 | GK | concept, fact, rule |
| `verbal_reasoning` | 言语理解与表达 | VR | rule, strategy, concept |
| `quantitative` | 数量关系 | QR | math_model, strategy |
| `logical_reasoning` | 判断推理 | LR | rule, logic_model, strategy |
| `data_analysis` | 资料分析 | DA | indicator, math_model, strategy |

已有 QR、M、F、Q ID 不重新编号。新 ID 采用 `<PREFIX>-<CATEGORY>-<MODEL>-<NNN>` 的稳定规则；类别和二级模型 ID 在全库唯一（非 QR 类别采用如 `VR-LEX`），路径变化不改变 ID。题目 ID 继续兼容 `Q-ORIGINAL-NA-000001` 等旧格式，不能依据未经核实的来源创建伪真题编号。分类与标签不是 ID，中文显示名可经审核调整。

### 4.3 一级、二级及典型三级候选目录

下表用于初始化候选分类，不是官方大纲逐字转录，也不是实际历年题量分布。正式实施应先录入与目标考试匹配的官方大纲/试卷配置；候选节点可按后续已核实题目增删、合并并登记迁移。

#### 4.3.1 数量关系（保留既有 20 大类和 46 模型）

| 一级类别（旧 ID） | 二级模型 | 三级知识示例 |
|---|---|---|
| ENG 工程问题 | 合作效率、分段与交替、进排水 | 两人合作、效率变化、最后一轮、净流量 |
| TRV 行程问题 | 直线运动、折返与环形、特殊速度、长度与通过 | 相遇、追及、多次相遇、流水、等距均速、火车过桥 |
| ECO 经济利润 | 成本与利润、价格与销量、收益与利息 | 折扣、等比例涨跌、分段计价、利息 |
| CMB 排列组合 | 基础计数、重复选取与和值计数、排列限制、分组分配、特殊计数 | 乘法原理、等差和值相同、捆绑、插空、隔板、错排 |
| PRB 概率问题 | 基础概率、抽取与重复试验 | 对立事件、独立重复、超几何抽取 |
| SET 容斥原理 | 两集合、三集合及以上 | 标准/非标准容斥、交集极值 |
| GEO 几何问题 | 平面、立体、几何最值与路径 | 相似、面积、体积、最短路径 |
| SEQ 数列问题 | 等差等比、特殊数列 | 通项、求和、平方和、递推 |
| EXT 最值问题 | 极端构造、代数最值 | 抽屉原理、均值不等式、约束极值 |
| RAT 比例与分配 | 比例与分配 | 连比、正反比例、份数分配 |
| AGE 年龄问题 | 年龄与时间差 | 年龄差不变、倍数关系 |
| MIX 混合浓度 | 混合与守恒、连续操作 | 十字交叉、稀释、蒸发 |
| CAL 日期钟表 | 日历周期、钟表 | 星期推算、闰年、钟表夹角 |
| NUM 数字特性 | 整除与同余、数位与整数 | 奇偶、整除、余数、尾数 |
| EQN 方程问题 | 方程建模、不定方程 | 鸡兔同笼、整数解、差量 |
| OPT 统筹优化 | 资源安排、兑换与策略 | 调度、空瓶兑换、最小成本 |
| INT 植树与间隔 | 线性间隔、环形与网格 | 封闭间隔、楼梯、植树 |
| DYN 牛吃草与动态平衡 | 净变化模型、分段动态平衡 | 恒定增长消耗、分段消耗 |
| MAT 比赛问题 | 赛制计数、积分与排名 | 循环赛、淘汰赛、积分约束 |
| CMP 计算与平均 | 平均与统计、速算模型 | 加权平均、裂项、估算 |

迁移应直接读取原 taxonomy 的真实条目，不根据此表重新创建既有节点；原分类中文名以实际 YAML 为准，上表部分采用简写。

#### 4.3.2 资料分析（建议初始分类）

| 一级类别 | 二级模型 | 三级知识示例 |
|---|---|---|
| 基期与现期 | 基期量、现期量、增长量 | 基期反推、基期差、增长量比较 |
| 增长率 | 同比环比、混合增长、间隔增长 | 年均增长、百分点、间隔增长率 |
| 比重 | 现期比重、基期比重、两期比重 | 比重差、升降判断、比重比较 |
| 平均数 | 现期平均、基期平均、平均数变化 | 平均增长率、加权平均 |
| 倍数与比值 | 基期倍数、现期倍数 | 倍数比较、倍数变化 |
| 综合判断 | 多指标、排序、跨材料 | 选项排除、极值判断、复合计算 |
| 材料阅读 | 文字、表格、柱线饼图、复合图 | 单位换算、口径、时间、来源定位 |
| 速算与估算 | 截位、差分、分数比较、近似 | 误差控制、选项差距、百化分 |

每个指标节点必须定义分子分母、时间口径、单位、零分母及适用范围；材料题必须引用题组，避免一份统计材料重复拷贝。注意“比重增加几个百分点”和“比重增长百分之几”的区别。

#### 4.3.3 判断推理

| 一级类别 | 二级模型 | 三级知识示例 |
|---|---|---|
| 图形推理 | 位置、样式、属性、数量、空间、组合 | 平移/旋转/翻转、叠加、对称、点线面角、封闭区、六面体展开与折叠 |
| 定义判断 | 单定义、多定义、要件与主体客体 | 必要条件、行为对象、目的、例外、否定型问法 |
| 类比推理 | 语义关系、逻辑关系、语法关系、常识关系 | 种属、组成、对应、因果、动宾、近反义 |
| 逻辑判断 | 翻译推理、真假推理、分析推理 | 充分必要条件、逆否、矛盾、真话假话、排列约束 |
| 论证评价 | 加强、削弱、前提、解释、结论 | 搭桥、补证、切断联系、他因、样本偏差 |
| 综合推理 | 约束表、情境材料、多题组 | 位置/顺序/匹配、排除矩阵、条件联动 |

图形题必须保留题干和选项原图、替代文字、顺序及分辨率，不能由 AI 擅自补画导致答案改变。逻辑规则须明确前提、推理方向和反例；论证题规则为启发式而非必然公式。

#### 4.3.4 言语理解与表达

| 一级类别 | 二级模型 | 三级知识示例 |
|---|---|---|
| 逻辑填空 | 词义辨析、搭配、语境、成语 | 词义侧重、程度、感情色彩、固定搭配、转折/因果呼应 |
| 片段阅读 | 主旨、意图、细节、标题、态度 | 主题词、中心句、对策、偷换概念、无中生有 |
| 语句表达 | 排序、衔接、填句、下文推断 | 指代、关联词、时空顺序、逻辑承接 |
| 篇章阅读（按考试配置） | 篇章结构、段落关系、多问 | 总分、递进、论点论据、文段定位 |
| 语言基础（按考试配置） | 语法、歧义、表达规范 | 病句识别、语义歧义、成语误用 |

节点区分“规则”“语境依赖的策略”“词义事实”。不得把所有转折句、首尾句当作必然答案；必须给反例与选项排除依据。UI 支持原文段落、关键词高亮、对比选项和解析定位。

#### 4.3.5 常识判断

| 一级类别 | 二级模型 | 三级知识示例 |
|---|---|---|
| 法律 | 宪法、民法、行政法、刑法、其他 | 基本权利、行政许可、行政处罚、民事行为（按有效法律版本） |
| 经济 | 宏微观、财政、货币、市场 | GDP 口径、通货膨胀、市场失灵 |
| 历史 | 中国史、世界史、近现代史 | 朝代事件、制度变迁、重要历史节点 |
| 人文文化 | 文学、艺术、语言文化、传统文化 | 作品与作者、典故、文化遗产 |
| 地理 | 自然地理、人文地理、国情 | 地形、气候、河流、区域分布 |
| 科技 | 物理、化学、生物、信息技术 | 常见科学原理、应用和边界 |
| 生活与生态 | 健康常识、安全、环境 | 基础安全知识、资源与生态 |
| 公共管理与时事（按大纲） | 政策、国情、公文、治理 | 制度概念、有效政策、公共服务 |

事实型知识必须有来源、适用时间和核实日期；法律政策要求效力状态、版本和适用地域。历史事实与时事不能只靠 AI 记忆发布。健康/法律事实用于考试学习，不是个人医疗或法律意见。

#### 4.3.6 政治理论

| 一级类别 | 二级模型 | 三级知识示例 |
|---|---|---|
| 马克思主义基本原理 | 哲学、政治经济学、科学社会主义 | 实践与认识、矛盾分析、基本理论概念 |
| 马克思主义中国化时代化 | 理论发展、历史脉络、重要论述 | 理论概念、历史阶段、体系关系 |
| 新时代党的创新理论 | 理论要点、专题体系、实践要求 | 重要概念、表述辨析、相关文献 |
| 党史与党建 | 历史阶段、组织与制度、重要会议 | 时间线、历史事实、概念关系 |
| 国家治理与重大政策 | 经济社会发展、法治、国家治理 | 政策概念、适用范围、原文依据 |
| 时政与重要文件 | 会议文件、年度重点、政策更新 | 文件发布日期、原文要点、相关政策 |

本分类只是学习目录候选；正式知识以官方考试大纲及公开权威文献为依据。政治理论与常识中的同一事实应引用同一个权威知识节点，避免两套答案。事实记录保留原文定位、发布日期、有效时间、核实日期；过时内容可查历史，但默认不用于当前考试。

### 4.4 跨模块知识与方法

原 `M-001` 至 `M-014` 通用方法保留，扩充为统一方法库：代入排除、赋值、比例、估算、整除、逆向计算、穷举、条件翻译、矛盾关系、语境定位、主题词、选项比较、材料定位、证据核验、时间管理等。方法节点拥有适用模块列表，可被多个三级知识引用，不重复创建公式或规则。

知识关系区分 `prerequisite`（先修）、`related`（相关）、`applies_to`（适用）、`contrast`（辨析）、`variant_of`（变式）、`supersedes`（替代）、`method`（方法）、`question`（例题）。旧 `prerequisites`、`related_nodes`、`methods`、`question_ids` 保留；第一阶段由它们派生带类型边，不强制一次性改为通用关系数组。

### 4.5 考试配置与官方依据

创建独立的 `exam_profiles/` 配置，避免在程序中写死某个地区、年度、考试层级的题量或固定答题时间。示意（仅为结构，不表示某年真实考试配置）：

```yaml
id: EXAM-DEMO-001
name: 六模块自定义训练
kind: custom
region: null
year: null
paper_type: null
source_status: custom
source_refs: []
sections:
  - module: quantitative
    question_count: 5
    time_budget_seconds: 300
  - module: data_analysis
    question_count: 5
    time_budget_seconds: 450
timing_mode: total
allow_section_switch: true
scoring: {mode: raw_count}
```

真实配置另外记录官方来源、年份、卷别、适用岗位和规则。没有官方分值依据时只显示正确题数、正确率或明确标记“自定义模拟分”；不伪造真实行测得分。

## 5. 数据规范与从 v1 迁移到 v2

### 5.1 权威数据边界

| 数据 | 唯一可编辑权威来源 | 派生数据/其他 |
|---|---|---|
| 模块与三级分类 | `knowledge/taxonomy.yaml` | 导航 MD、索引 |
| 知识内容与公式/规则 | `knowledge/<module>/**/*.md` | 卡片、图谱、搜索索引 |
| 方法 | `knowledge/methods/*.md` | 方法索引 |
| 重定向 | `knowledge/redirects.yaml` | 运行时映射 |
| 题干、选项、答案、解析、版本 | `questions/**/*.jsonl` | SQLite 题库索引；正式答题快照 |
| 公共材料与题组 | `questions/materials/*.jsonl`、`questions/groups/*.jsonl` | 题组展示/查询 |
| 试卷与考试规则 | `questions/papers/*.yaml`、`exam_profiles/*.yaml` | 试卷投影 |
| 图片附件 | 对应知识或题库素材目录内的受管相对路径 | 缩略图、内容哈希 |
| AI 待审核内容 | 本地 `data/review_queue/` 与审计记录 | 不进正式知识索引 |
| 作答、错题、复习、配置 | 本地 user.sqlite3 | 统计视图、缓存 |
| 草稿内容 | `.xopp` 文件 | PNG/PDF 预览可重建 |
| 知识与题库全文索引 | 无独立权威：由源文件重建 | index.sqlite3 |

对于已经发布的题目，作答快照必须持久化题目 revision、当时答案、判分规则、必要内容或不可变版本引用。它属于历史证据而不是第二份可编辑题库。

### 5.2 taxonomy v2

将顶层 `categories` 移入 `modules[]`，旧数量关系完整内容搬入 `quantitative`，保持其条目 ID、名称和状态不变。以下仅为节选，迁移不可用它覆盖现有数据：

```yaml
version: 2
modules:
  - id: quantitative
    name: 数量关系
    categories:
      - id: CMB
        name: 排列组合
        models:
          - id: CMB-02
            name: 重复选取与和值计数
            nodes:
              - id: QR-CMB-02-001
                name: 等差数列两次选取和值相等
                status: draft
  - id: verbal_reasoning
    name: 言语理解与表达
    categories:
      - id: VR-LEX
        name: 逻辑填空
        models:
          - id: VR-LEX-01
            name: 词义辨析
            nodes:
              - id: VR-LEX-01-001
                name: 词义轻重与语境匹配
                status: candidate
```

其余四模块在迁移脚本中一次建立模块根及候选分类。状态生命周期保持 `candidate → draft → verified → published → deprecated`，允许修订后从 verified/published 进入待审核版本，但不可直接覆盖有效发布快照。candidate 没有正式知识文件；draft/verified/published 节点必须有匹配文件。分类状态与节点元数据在受控写入事务中一致，外部编辑不一致时提示错误，不擅自自动发布。

### 5.3 Knowledge schema v2

现有严格 `additionalProperties: false` 原则保留；新增正式字段与兼容迁移，不直接允许任意 AI 元数据。

| 字段 | 规则 |
|---|---|
| `id`, `module`, `category_id`, `model_id`, `title` | 必填；module 属于注册模块；必须和 taxonomy 匹配 |
| `schema_version` | 2；v1 读取适配仅在迁移期 |
| `kind` | math_model / indicator / logic_model / rule / strategy / concept / fact / theory |
| `aliases`, `keywords`, `tags` | 扁平字符串列表；中文搜索及 Obsidian 视图 |
| `difficulty`, `target_time_seconds` | 沿用旧字段；后者对事实/概念可以 null（仅适用有训练时间目标的节点） |
| `status`, `version` | 保留旧语义，version 为内容修订号；hash 用于冲突检查 |
| `methods`, `prerequisites`, `related_nodes`, `question_ids` | 保留稳定 ID 引用；题目关联必须验证双向一致 |
| `formulas` | 保留原对象结构 `id/name/latex/conditions`；允许空数组；math_model/indicator 的定量公式节点至少一条 |
| `rules` | 可选受 schema 约束列表；`id/title/statement/conditions/exceptions`；规则型节点必须有正文证据或规则项 |
| `source_refs` | 列表引用来源注册表；对 fact/theory、现行法律时政等正式发布时强制 |
| `effective_from`, `effective_to`, `verified_at` | 可空 ISO 日期；时效知识必须按类型验证 |
| `review_due`, `reviewer_note` | 可选；复核信息，不含私人账号数据 |

**兼容要求**：原 QR 文件自动迁移为 `kind: math_model`，保留原 `formulas`、`question_ids`、`status`、正文和 ID。不用“非数学内容也写一条假公式”的方式规避 Schema。既有 `formulas` 是嵌套 YAML，Obsidian Source mode 可编辑；Properties UI 不负责维护嵌套结构。

#### 非数学节点样例（候选设计，不代表已创建/审核）

```markdown
---
schema_version: 2
id: VR-LEX-01-001
module: verbal_reasoning
category_id: VR-LEX
model_id: VR-LEX-01
title: 词义轻重与语境匹配
kind: rule
aliases: [词义程度]
keywords: [程度, 语境, 逻辑填空]
tags: [行测, 言语]
difficulty: 2
target_time_seconds: 45
status: draft
version: 1
methods: []
prerequisites: []
related_nodes: []
question_ids: []
formulas: []
rules:
  - id: R-VR-LEX-01-001-01
    title: 程度匹配
    statement: 根据上下文判断词义程度，而非单看词典近义关系。
    conditions: [候选词语义近似但程度存在差别]
    exceptions: [固定搭配或特定语体可能优先于程度差异]
source_refs: []
---
# 词义轻重与语境匹配

## 1. 知识定义与识别特征
候选近义词在强度、适用对象或语境上有差别。

## 2. 核心规则与适用条件
先确认主语、对象、搭配，再判断语境要求的程度。

## 3. 解题过程与依据
定位修饰语和上下文，逐项判断而不是机械选最强或最弱词。

## 4. 典型例题
添加原创例题，标明语境与排除依据。

## 5. 变式、边界与反例
固定搭配、讽刺、语体差异可能改变判断。

## 6. 关联知识与练习
通过已存在的稳定 ID 或 WikiLink 关联。

## 7. 校验记录与来源
待人工审核；时间为训练目标，不是实际统计。
```

### 5.4 正文模板与公式单源

所有知识节点保持核心内容完整，但按 `kind` 使用不同正文模板，避免强制常识写“数学推导”。

| 类型 | 必要正文 |
|---|---|
| 数学模型 | 定义/识别、变量/公式、推导、速解、例题、边界/反例、关联、校验/来源（兼容原 8 节） |
| 资料指标 | 指标口径、公式、单位、材料定位、解法/估算误差、例题、边界、来源 |
| 逻辑模型/规则 | 题型特征、前提及规则、推理过程、例题、反例、关联、证据 |
| 言语策略 | 语境特征、词语/篇章规则、解题依据、选项辨析、反例、来源 |
| 事实/理论 | 定义、原文依据、时间/适用范围、相关概念、辨析、例题、来源与复核 |
| 通用方法 | 适用模块、识别、操作步骤、实例、限制、关联 |

公式权威仍为 `formulas[].latex`。原 Markdown 正文已有重复 LaTeX 不直接删除，迁移期采用一致性校验；后续规范为可识别的生成公式块（普通 `$$...$$`，旁边标记公式 ID，由工具生成）与权威 YAML 保持一致。不能让 Obsidian 看到不能渲染的专有模板标记。正文可另写推导中的独立中间公式，但不作为同一正式公式的第二来源。规则采用同样原则：规则卡片从权威规则数据派生，正文解释不要求逐字重复。

### 5.5 来源注册及版本

新增 `knowledge/sources.yaml` 或独立 sources 目录，用稳定 `SRC-...` ID 记录标题、发布机构、URL/受管文件、发布日期、获取日期、版本/页码/章节定位、许可或使用范围、核实状态。法律/时政记录生效、废止及适用范围。题目 `source` 保留旧结构，并可增加 `source_ref` 与证据定位。

不得把培训机构答案、AI 生成答案、未经核实截图或重建题干标注为官方真题。原航线整理题保持来源未核实，正文中的不等待、往返同耗时等假设需显式保留。AI 不得把自动枚举通过自动解释为已审核。

## 6. 题库、公共材料、试卷和素材

### 6.1 Question schema v2

兼容现有 `id/module/source/stem/options/correct_answer/question_type/primary_node_id/related_node_ids/method_ids/difficulty/target_time_seconds/solutions/pitfalls/assets/status`，不删除旧字段。新增：

- `schema_version`, `revision`, `group_id`（可空）, `material_ids`, `paper_refs`, `explanation_status`, `source_ref`, `content_hash`（由规范化内容派生）。
- `question_type`: `single_choice`, `multiple_choice`（仅配置允许时）, `calculation`（专项训练拓展）。行测正式试卷优先使用单选；不把计算训练伪装成真实考试题型。
- `options` 可包含纯文本、公式、图片 `asset_ids`、可访问性描述，保留 `key/text` 兼容；至少一种实际内容存在。
- 单选答案是合法选项 key；多选为唯一集合；计算题 v2 使用明确 `grading` 对象（精确数值/分数、允许答案单位及容差），不把答案文本随意解释为选项 key。v1 calculation 保持现有单选项文本作为答案的兼容判分，迁移时保存原数据及测试。
- 正式发布需要完整题干、可读素材、唯一可判定答案（若题目类型要求）、至少一个解析、知识关联及核实来源说明。
- 新录入未归类题可在审核队列暂存空 `primary_node_id`；进入正式题库前必须关联有效节点。正式题库不得存在假占位知识 ID。

### 6.2 题组与材料（资料分析、判断、言语重点）

```json
{"id":"MAT-DEMO-000001","module":"data_analysis","kind":"table","title":"原创统计材料","body_markdown":"某单位的统计数据如下。","assets":[],"source_ref":null,"status":"draft","revision":1}
```

```json
{"id":"GRP-DEMO-000001","module":"data_analysis","material_ids":["MAT-DEMO-000001"],"question_ids":["Q-DEMO-000001","Q-DEMO-000002"],"status":"draft","revision":1}
```

以上只是字段示意，ID 不代表仓库实际数据。组内材料可为文字、表格、图片、图表或混合内容；题目编号、组内顺序固定。材料和选项图应保存完整原始内容，必要时另存经过审核的结构化表格用于动态计算。一个材料更新必须生成新 revision，正在进行的考试继续使用原快照。

素材管理：使用受管相对路径/asset ID，SHA-256 内容校验，类型和大小白名单；不接受目录穿越、外部绝对路径或未经批准的远程资源。题目图与知识图分目录保存；附件改名不改变资产 ID。图形推理必须按题目顺序展示选项图，保留放大、缩放和重置操作。

### 6.3 试卷与选题策略

试卷存储 `paper_id/revision/profile_id/sections/group_ids/question_ids/sequence/source_refs/status`。正式套卷需核实卷别、题序、题量、来源；自定义模拟可按模块、难度、知识覆盖或历史错题选题，组题必须保持题组完整（除非明确训练单题）。练习抽题应可复现 seed，排除重复题和已弃用题，支持“未做”“错题”“薄弱知识”“限时”“随机”。

训练时加载不含答案与解析的视图模型；提交后展示解析。离线文件本来可由用户读取，不能承诺反作弊安全，只保证正常客户端流程不提前泄露答案。

## 7. Obsidian 知识库完整融合

### 7.1 Vault 结构（不另建第二份知识库）

```text
knowledge/                         # 直接作为 Obsidian Vault
├── .obsidian/                     # 仅跟踪经审核的公共配置（按白名单）
├── taxonomy.yaml                  # 分类权威源（程序维护）
├── redirects.yaml                 # ID 重定向
├── sources.yaml                   # 来源注册
├── quantitative/                  # 原目录原文件保留
│   ├── CMB/CMB-02/QR-CMB-02-001.md
│   └── ...
├── data_analysis/                 # DA
├── logical_reasoning/             # LR
├── verbal_reasoning/              # VR
├── general_knowledge/             # GK
├── political_theory/              # PT
├── methods/                       # 原通用方法目录
├── navigation/                    # 自动生成的中文首页/模块/类别导航
├── views/                         # Bases .base 视图与入口
├── templates/                     # 从根 templates/ 同步生成的 Obsidian 模板
├── attachments/                   # 知识素材
└── notes/                         # 个人笔记（默认本地私有，不提交）
```

既有 `templates/` 根目录为程序使用的正式模板源，Vault 内模板是生成/同步副本，避免维护两份。扫描只读取注册模块及 methods，不把导航、模板、notes、views 等误识别为正式知识节点。路径仍按稳定 ID 命名，中文导航负责可读性。为 ID 文件名提供中文标题/aliases；重命名 ID 文件不自动分配新 ID，先发现问题、引导按规则修复或显式迁移。

### 7.2 Obsidian 实际使用流程

1. 安装 Obsidian（用户自选版本，独立于客户端）。选择“打开文件夹作为仓库”，打开项目 `knowledge/` 或发行版工作区的 knowledge 目录。不要打开整个 Git 项目。
2. 开启原生 Templates、Backlinks、Graph View、Bases（已安装版本支持时）。配置模板文件夹 `templates/`、附件默认目录 `attachments/`。
3. 打开自动生成的导航首页 `navigation/00-知识首页.md`，可浏览六大模块和分类；正式内容与草稿分别导航。所有正文保留可离线阅读的 Markdown/LaTeX。
4. 编辑普通字段用 Properties，编辑 `formulas`/`rules` 等嵌套字段用 Source mode；修改分类和状态使用客户端受控操作，避免双处状态不一致。
5. 客户端设置中填写 Vault 路径并执行“连接/检查”，显示实际文件数、最近成功索引、问题文件和扫描状态。不安装 Obsidian 时也可通过本地文件编辑器维护。
6. 客户端知识详情提供“在 Obsidian 打开”；默认使用 `obsidian://open?path=<URL编码绝对路径>`，或已配置 Vault 名/相对文件路径的 `vault/file` 参数；实机检查 URI 注册、中文路径和多个 Vault 的准确性。失败时提示用户配置或打开文件位置，不静默跳转到错误 Vault。
7. 编辑并保存后，客户端检测文件变更；通过验证才更新索引和相关界面，失败时保留上一个有效快照并显示诊断。

### 7.3 WikiLink、导航、图谱与 Bases

稳定 ID 是关系权威，不依赖人手写的标题链接。生成的关系块示意：

```markdown
<!-- xc:generated-relations begin -->
- 关联：[[QR-CMB-02-001|等差数列两次选取和值相等]]
- 方法：[[M-009|计数方法]]
<!-- xc:generated-relations end -->
```

实际生成前必须确认目标节点和其真实标题，上述方法标题仅示意。程序只维护标记块，不覆盖正文其他人工链接；已存在的手工 `[[ID|标题]]` 也可解析用于导航，若不在正式关系字段内应标记“笔记引用”而不是正式语义边。附件 `![[...]]` 和普通外链与知识引用分别解析。解析时支持相对路径、别名、标题、标题内锚点、`[[文件#章节|显示名]]`；歧义不猜测，报告冲突。

导航 Markdown 按 taxonomy 自动生成；草稿和已发布分开。Bases 使用扁平属性构建视图：全部知识、模块分类、待审核、时效待复核、公式节点、知识覆盖；`.base` 语法以实际安装版本为准，自动化生成与真实 Obsidian 打开验证同时进行。默认视图过滤模块目录与正式知识字段，排除模板和导航。不开启社区插件也能使用核心功能。Graph View 展示文档链接网络；客户端图谱可根据稳定 ID 派生语义类型边，两者不是 GraphRAG。

### 7.4 同步、索引、冲突与事务

```mermaid
sequenceDiagram
  participant U as Obsidian/人工
  participant F as Vault文件
  participant W as Watcher
  participant V as Validator
  participant I as Index
  participant UI as 桌面客户端
  U->>F: 保存Markdown
  F->>W: create/modify/move/delete
  W->>W: debounce + 文件稳定检查 + 内容哈希
  W->>V: 校验变更批次与引用
  alt 校验通过
    V->>I: SQLite事务更新/发布revision
    I->>UI: indexChanged(revision)
  else 校验失败
    V->>UI: 诊断路径/字段/错误原因
    Note over I,UI: 保留上一次有效索引，不发布半成品
  end
```

- Watchdog 监听 create/modify/move/delete，按短时间窗口合并事件，文件内容稳定后读取；用 SHA-256 而不仅是 mtime 去重。事件可能丢失，因此启动扫描、手动全量重建与定期低频 reconciliation 是必要兜底。
- 单文件校验与全局引用校验分开；跨文件变更先构建 staging snapshot，通过整体校验后用事务更新索引。校验失败仅报告不写回外部文件，禁止自动将状态改为 verified/published。
- 发布快照保存有效源内容/hash；UI 在变更无效时显示“索引落后/文件未通过”，不能把新未审核正文与旧公式索引拼接。正式训练使用已发布的固定 revision。
- 程序写入使用 expected SHA-256 乐观锁、临时文件与 `os.replace`；跨文件写入需写前备份+事务 journal+恢复计划，文件系统不存在跨文件原子提交保证。若中间失败，恢复全部已写文件或标记不可继续发布，保留诊断。
- Obsidian 和客户端同时编辑同一文件时，发现 hash 变化要求重新比较、合并或放弃，禁止静默覆盖。Obsidian 不参与应用锁协议，不能宣称保证所有外部编辑冲突均被锁住。
- 文件删除/移动：根据稳定 ID 与 hash 比对；路径变更后更新 URI 与索引，缺失的知识保留历史尝试关联，正式索引报告孤儿引用。弃用/合并用 redirects 处理，不重用 ID。
- 个人笔记和草稿不默认进入 AI 检索或 Git；用户主动选择允许范围后才读取。公共 Git 仓库不要提交个人 Obsidian workspace、笔记、秘密和受版权限制题库。

## 8. 独立桌面 UI 设计规范

### 8.1 产品外观与窗口规范

产品名称建议“行测研习室”，以原有简洁学习工作台为视觉基础。面向长时间学习，避免大面积装饰、过量动画、信息卡片堆砌。

- 原生 `QMainWindow`，默认 1440×900（逻辑像素），建议最小 1024×680；高 DPI 自动适配 125%/150%/200%，小屏可折叠导航、上下分栏。
- 左侧主导航 200–220 px，可折叠为 56 px 图标栏；标题栏使用系统原生窗口控制，顶部工具栏含全局搜索、当前模块、计时、设置；底部状态栏显示本地保存、索引状态、草稿工具状态。
- 工作区用 `QStackedWidget`/统一页面路由，分屏用 `QSplitter`，树和表采用 `QTreeView`/`QTableView` + Model；图文正文用专门渲染组件。
- 主色建议靛蓝 `#415EC7`，知识关联可用紫色 `#7656B4`，背景 `#F5F6F8`/白色；正文 `#172334`，暗色独立 token；正确/错误/待审核必须有文字和图标，不仅靠颜色。实际以对比度和可读性测试为准。
- Windows 中文优先微软雅黑/系统字体，正文 14–16 px，标题 20–26 px；数学用本地 KaTeX 字体；正文支持 90%–150% 缩放。不要依赖在线字体、图标或 CDN。
- 所有按钮有明确文案、tooltip、禁用原因、键盘焦点；进度和后台错误不遮挡做题。关闭窗口前先保存答题状态并提示未确认的 Xournal++ 保存状态。

### 8.2 页面导航与交互

| 主导航 | 页面内容 | 关键交互 |
|---|---|---|
| 学习首页 | 今日任务、继续学习、模块掌握、近期错题 | 直接恢复未完成会话，展示真实数据/空态 |
| 知识中心 | 六模块选择、三级分类树、正文、关联及来源 | 检索、查看草稿、Obsidian 打开、上一/下一节点、专项练习 |
| 公式/规则 | 数学公式、指标、逻辑/言语规则、事实辨析 | 模块筛选、适用条件、复制、复习卡、有效性标签 |
| 题库 | 来源、模块、三级题型、难度、题组、试卷 | 过滤、导入、审核、预览、选题训练 |
| 专项训练 | 原生答题控制、材料区、Xournal++ 草稿面板 | A–D、切题、标记、暂停、保存、解析 |
| 模拟考试 | 考试配置、套卷、计时、答题卡、交卷 | 阶段规则、跳题、超时处理、断点恢复、报告 |
| 错题复习 | 失败原因、历史作答、关联知识、复习队列 | 重做、纠错、标记掌握、暂停复习 |
| 学习分析 | 模块/题型统计、时长、正确率、覆盖 | 时间段、来源、考试配置筛选，点击跳转题库 |
| 知识图谱 | 分类与跨模块关联、局部图谱 | 缩放、筛选关系、节点详情、Obsidian 跳转 |
| AI 知识管理 | 录入、候选、验证、变更 Diff、审核 | 编辑候选、查看证据、拒绝/批准、失败重试 |
| 系统设置 | 工作区/Vault、Xournal++、主题、备份、AI、日志 | 测试连接、选择程序路径、重建索引、导入导出 |

### 8.3 核心窗口草图

知识中心（实际为 Qt 原生分屏，不要求浏览器）：

```text
┌ 行测研习室 ─────────── 全局搜索 [ 公式/规则/题目/ID ] ────── 设置 ┐
│ 主导航       │ 模块：数量关系 ▼     │ 知识详情                  │
│ 首页         │ 三级知识树           │ 等差数列两次选取和值相等    │
│ 知识中心 ●   │ ▾ 排列组合           │ [草稿/发布状态]  [来源]      │
│ 公式/规则    │   ▾ 重复选取         │ [在 Obsidian 打开] [练习]    │
│ 题库         │     和值相等         │ ┌ 公式/规则富文本区域 ──┐   │
│ 专项训练     │ ▸ 工程问题           │ │ S = n(2n²+1)/3       │   │
│ 模考         │ ▸ 行程问题           │ └─────────────────────┘   │
│ 错题复习     │ ▸ …                 │ 定义 | 推导 | 例题 | 边界   │
│ 分析/图谱    │ [查看草稿]           │ 正文 / 关联题 / 动态演示     │
│ AI管理       │                     │ 右侧可折叠：关联知识、来源   │
├──────────────┴─────────────────────┴────────────────────────────┤
│ 本地保存状态 │ Vault 索引 revision  │ Xournal++ 状态 │ 后台任务   │
└────────────────────────────────────────────────────────────────┘
```

训练工作台（原生窗口、可调分屏）：

```text
┌ 专项训练 / 资料分析 ───── 第 3/10 题 ── 00:36 ── [暂停][结束] ┐
│ 公共材料（题组可折叠/独立滚动） │ Xournal++ 草稿                 │
│ 原文/表格/图片，可放大          │ [编辑] [刷新] [页码] [下载]      │
│ ────────────────────────── │ [分离/并排] [清空并备份]          │
│ 当前题干                        │ ┌ 受管 .xopp 预览/原生停靠区 ┐   │
│ A. 选项     B. 选项             │ │                          │   │
│ C. 选项     D. 选项             │ │ 手写、文本由 Xournal++ 完成 │   │
│ [提交] [跳过] [标记]            │ │ MVP 为预览；验证后可原生停靠│   │
│ 提交后显示解析/知识/错误原因     │ └──────────────────────────┘   │
├─────────────────────────────────┴───────────────────────────────┤
│ 答题卡 01 02 03 … │ 上一题 / 下一题 │ 保存状态 │ 草稿状态          │
└─────────────────────────────────────────────────────────────────┘
```

布局适配各模块：

- 数量关系：左侧题目/解析，右侧草稿；公式独立渲染。
- 资料分析：材料区与当前小题分开滚动，材料可以弹出第二窗口、图表缩放；切换同一题组保持材料阅读位置。
- 图形推理：题干和选项图显示足够尺寸，支持放大/全屏；不得因为缩略图造成图形特征失真。
- 言语：长文阅读模式、段落结构标注、选项语境比较；草稿可折叠。
- 常识/政治：来源、核实日期、历史版本和政策有效性可见；做题模式提交前不显示提示答案的知识卡片。

### 8.4 主要 Qt 组件与状态

| 组件 | 实现职责 |
|---|---|
| `MainWindow`, `NavigationRail`, `PageRouter` | 主窗口、路由、窗口恢复、退出保护 |
| `ModuleSelector`, `KnowledgeTreeModel`, `KnowledgeDetailWidget` | 统一模块树、节点选择、发布过滤 |
| `MarkdownViewer`, `FormulaRenderer`, `AssetViewer` | 安全富文本、本地公式、图形图片 |
| `KnowledgeContextPanel`, `GraphWidget` | 关联、来源、局部图谱、跳转 |
| `QuestionTableModel`, `MaterialPanel`, `QuestionWidget`, `AnswerCard` | 题库、材料、选项、答题导航 |
| `TrainingWorkspace`, `TimerController`, `SaveStatusWidget` | 会话、计时、切题与保存 |
| `ScratchPanel`, `DraftPreviewWidget`, `NativeDockController` | Xournal++ 预览、工具入口、可选停靠 |
| `ExamWorkspace`, `ReviewPage`, `AnalyticsPage` | 考试、复习、统计 |
| `ProposalReviewPage`, `DiffViewer`, `ValidationPanel` | AI 候选审核和错误定位 |
| `SettingsPage`, `BackupDialog`, `JobCenter` | 设置、备份恢复、后台任务 |

全局 `AppContext` 只持有服务和工作区配置；领域状态由各 service 管理，页面保存自己的临时 UI 状态。不要把所有变量堆到 MainWindow。训练保存失败时保留当前答案、提示重试并阻止切题；对切题操作先 flush，再启动新题；退出不擅自清除答案/草稿。

建议快捷键：Ctrl+K 全局搜索、Ctrl+1..6 模块快捷选择（非作答输入时）、A–D 选项（文本焦点时不劫持）、Ctrl+Enter 提交、Alt+左右切题、Ctrl+Shift+S 打开本题草稿、F5 刷新预览、Esc 关闭弹窗。Xournal++ 内部快捷键由它自己管理，不让主应用截获其输入。快捷键需可配置。

## 9. Xournal++ 草稿系统：保留现有实现并深化独立客户端集成

### 9.1 现有能力与复用清单

`DraftStore` 当前提供 `find_xournalpp`、`validate/path/preview_path/template/ensure/state/render/open_in_xournalpp/reset` 等方法；现有 `.xopp` 模板使用 gzip XML，原有 ID 文件名与下载/备份机制需保留。

`render()` 目前调用 `xournalpp -i <tmp.png> --export-range=1 --export-png-width=<width> <file.xopp>`，重试后原子替换 PNG；CLI 实际参数须以安装版本的 `--help` 及实机测试为准。当前页面在 Xournal++ 保存后轮询草稿 mtime 并更新首页预览。保留现有 Windows 查找方式兼容，但取消本机绝对路径作为通用默认；优先用户配置、环境变量、便携目录、常见路径和 PATH，支持手动检测。

### 9.2 三层集成方式及取舍

| 层级 | 交付能力 | 要求 |
|---|---|---|
| L1（首期必须） | 主客户端草稿面板，原生 Xournal++ 窗口编辑，保存后实时/自动更新预览 | 不依赖浏览器、保留原 `.xopp`，无需重新写画板 |
| L2（首期增强） | 主窗口与 Xournal++ 一键并排、聚焦、窗口布局恢复；多页预览、按作答历史隔离 | 不强制改变 Xournal++ 窗口父子关系，跨平台可降级 |
| L3（Windows 专项技术预研） | 真正把 Xournal++ 原生编辑窗口停靠/嵌入客户端右侧，能直接在该区域手写/键入 | 必须实机通过稳定性、焦点、输入、DPI、弹窗及退出测试；失败自动退回 L1/L2 |

L3 不是当前代码已有能力。Xournal++ 是 GTK 原生应用，不应假定其提供可直接嵌入 Qt 的官方编辑控件。Windows 可尝试通过进程/窗口句柄识别、`QWindow.fromWinId()` 与 `QWidget.createWindowContainer()` 或经过验证的 Win32 parenting 进行独立 PoC；不得在未验证时将跨进程窗口强行设为子窗口作为唯一实现。不要注入代码、修改系统全局设置或关闭安全机制。需要验证 GTK 文件对话框、IME、压力笔、鼠标、键盘、滚动、DPI、窗口焦点、崩溃/重启、父窗口关闭等行为。Linux/macOS 不承诺同等嵌入能力。

如用户明确要求真正原生编辑区域，L3 验收是专项硬门槛；若不能稳定实现，报告技术边界并提供并排模式，不以图片预览冒充直接书写。进一步修改或 fork Xournal++ 前必须评估 GTK 集成成本、GPL 义务与维护负担，另行审批。

### 9.3 草稿领域设计

```text
DraftRef = {scope: question | attempt | session, owner_id, question_id?, revision?}
DraftStore: resolve → ensure → open → save detection → render → preview
```

迁移首期以原题目 ID 为草稿 scope，保持 `drafts/<Q-ID>.xopp`。新增作答级草稿时，历史文件不移动/覆盖；通过 manifest 把旧文件绑定到 legacy 草稿引用，新会话采用 `drafts/attempts/<safe-attempt-id>.xopp`，用户可选择从旧草稿复制或新建空白。禁止将临时答案 ID 直接作为任意文件路径。

预览为派生数据；多页按页码保存，支持首页预览、翻页/缩放、导出 PDF（可选），按源文件 hash、页码、渲染尺寸及 Xournal++ 版本缓存。草稿本体为 `.xopp`，永远不能用 PNG 反向覆盖。清空草稿需显式确认、保证已保存或让用户主动确认放弃未保存内容、创建唯一备份（高精度时间+UUID），在同一引用锁下原子替换。保留恢复入口。

未保存的 Xournal++ 编辑不能通过磁盘 mtime 推断。UI 应区分“已打开编辑器”“磁盘已保存”“预览已更新”，不能显示“已保存”来表示外部进程仍未保存的笔迹。切题/关机不强行关闭外部应用；如存在活跃编辑器且无法可靠探知脏状态，明确提醒在 Xournal++ 保存。Xournal++ 未安装、无法启动、导出失败时，答题仍可继续。

### 9.4 并发与异常处理

- 将 `DraftStore` 从 HTTP Handler 解耦到 `src/xc/integrations/xournal/store.py`；原脚本导入新的实现保持兼容，已有测试可继续调用。
- create/render/reset 使用 per-draft 锁；导出读取稳定快照、使用唯一临时文件、校验输出存在和基本格式，再原子替换；如源 hash 改变，标记预览过期并重新排队，不能用导出完成时间掩盖源变更。
- 后台线程/进程执行 CLI，有超时、取消、重试上限、日志；同一草稿去重合并导出请求，避免 UI 卡顿；切题时旧任务可完成缓存但不更新当前面板。
- 使用参数数组 `subprocess`，不拼 shell 命令；路径必须来自可信设置和受控草稿引用，验证真实目录/符号链接边界；不允许通过题目 ID 执行任意程序。
- 外部进程崩溃、文件正在写、损坏 .xopp、权限不足、导出为空/超时、两题同时编辑、重复清空等都需测试；失败保留原文件和上个有效预览。
- Xournal++ 采用用户自行安装或受许可证约束的便携部署；不将第三方程序或许可文件未经检查提交到 Git。其上游为 GPL-2.0 项目，若分发二进制、修改代码或紧密集成，单独核查适用的许可证与源码提供义务。PySide6/Qt 及其组件的许可也须在发行前审查。

## 10. SQLite 数据库与业务流程

### 10.1 分离两个 SQLite 库

`data/user.sqlite3`：个人业务数据，必须备份、迁移，不可通过“重建知识索引”删除。

`data/index.sqlite3`：知识/题库搜索与有效快照的可重建投影；源文件和必要发布历史仍须有备份。重建可生成临时 index DB，通过全量校验后切换；失败保留旧库。正在读取的会话用固定 revision，不直接在 Windows 上强行替换仍被占用文件。采用 generation 文件名或关闭连接后的安全切换。

每次连接设置 `foreign_keys=ON`、合理 `busy_timeout`；个人库可使用 WAL，单写入队列，读连接按线程分配，不能在线程间无保护共用连接。迁移用 `PRAGMA user_version` 或 schema_migrations 表，事务化、幂等、有备份。两个数据库之间不做 SQLite 外键，跨库稳定 ID 由领域服务检查。

### 10.2 index.sqlite3 表（逻辑设计）

| 表 | 关键字段 | 索引/约束 |
|---|---|---|
| `index_meta` | generation, source_revision, schema_version, built_at, status | 记录生效版本 |
| `source_files` | relative_path PK, sha256, mtime, size, parse_status | 按路径和 hash 查找 |
| `module_index` | module_id PK, name, order_no | 模块排序 |
| `category_index` | category_id PK, module_id, name, order_no | module+order |
| `model_index` | model_id PK, category_id, name, order_no | category+order |
| `knowledge_nodes` | node_id PK, module_id, category_id, model_id, title, kind, status, version, path, source_hash, body | module/status/model；有效快照 |
| `formula_index` | formula_id PK, node_id, name, latex, conditions_json | node_id |
| `rule_index` | rule_id PK, node_id, statement, conditions_json | node_id |
| `method_index` | method_id PK, title, applicable_modules, status, path | 状态 |
| `knowledge_edges` | from_id, to_id, edge_type | 联合唯一；入边/出边 |
| `question_index` | question_id, revision, module_id, primary_node_id, type, status, source_json, content_json | ID/revision；模块和节点过滤 |
| `question_edges` | question_id, node_id, relation | 联合唯一 |
| `material_index`, `group_index`, `paper_index` | id, revision, content_json | 稳定 ID + revision |
| `asset_index` | asset_id, path, sha256, mime | 安全资源解析 |
| `validation_errors` | path, field, code, severity, message, observed_hash | 路径、严重度 |
| `fts_knowledge`, `fts_questions` | ID, title/keywords/body 等检索文本 | FTS5；只索引许可范围 |

FTS5 索引需测试中文“比重”“同比分母”“充分必要”“词义轻重”及跨模块同义词。搜索排序建议：精确 ID > 标题/别名 > 标签/关键词 > 全文匹配；显示命中原因，草稿默认排除。公式原文不适合普通分词，可增加公式 ID、名称、符号标准化字段。首期不依赖向量检索。

### 10.3 user.sqlite3 表（逻辑设计）

| 表 | 关键字段 | 约束/用途 |
|---|---|---|
| `schema_migrations` | version PK, applied_at, checksum | 迁移审计 |
| `settings` | key PK, value_json | 窗口/路径/主题；密钥不放明文 |
| `study_sessions` | session_id PK, mode, profile_id, paper_id, state, started_at, ended_at, frozen_spec_json | session state |
| `session_items` | session_id, ordinal, question_id, question_revision, group_id, frozen_question_json | unique(session_id, ordinal) |
| `attempts` | attempt_id PK, session_id, ordinal, question_id, question_revision, answer_json, state, elapsed_ms, started_at, submitted_at, is_correct, grading_json, version | 每次作答独立；session/item FK；幂等提交 |
| `attempt_events` | event_id PK, attempt_id, kind, happened_at, payload_json | 可审计保存/提交事件 |
| `mistakes` | mistake_id PK, attempt_id, reason_code, note, created_at, resolved_at | 一次错误可多原因；不删除尝试历史 |
| `bookmarks` | target_type, target_id, created_at | unique(target_type,target_id) |
| `review_items` | item_id PK, target_type, target_id, due_at, interval_days, ease_state, status | due_at 索引 |
| `review_events` | event_id PK, item_id, attempt_id, rating, previous_due, next_due, created_at | 复习历史 |
| `draft_refs` | draft_id PK, scope, owner_id, question_id, relative_path, created_at, last_seen_hash | scope+owner 唯一，受控相对路径 |
| `ai_proposals` | proposal_id PK, type, base_hash, status, path, provider, created_at, reviewed_at | 待审核文件引用及历史 |
| `import_jobs` | job_id PK, source, content_hash, status, report_json | 去重/迁移日志 |
| `audit_events` | event_id PK, action, target_id, at, result, details_json | 发布/迁移/恢复等关键操作 |

正式题库/知识 revision 快照可以在 Git 或受控版本目录保留；为保证历史重现，试卷冻结的题干/选项/答案/解析/评分版本需具备完整备份证据。只保存题目 ID 不足以恢复历史判分。

### 10.4 答题与计时状态机

```mermaid
stateDiagram-v2
  [*] --> not_started
  not_started --> in_progress: 开始
  in_progress --> in_progress: 选择/保存/切题恢复
  in_progress --> submitted: 提交且事务成功
  in_progress --> abandoned: 明确退出/放弃
  submitted --> [*]
  abandoned --> [*]
```

重新作答创建新 attempt，不覆盖原历史。当前保存成功后才允许切题；数据库异常则返回 `SAVE_FAILED`，UI 显示重试和本地暂存。会话计时使用 monotonic clock 计算活动时长并定期持久化，墙钟记录时间戳。专项训练可暂停，模考按 profile 定义是否可暂停、允许切换模块及超时处理；崩溃恢复时基于已持久化时长/开始时间和规则恢复，不把系统休眠误认为所有模式均暂停。

### 10.5 从旧 localStorage 迁移（不可直接读取任意浏览器隐私数据）

旧页面使用 `xingce-practice-answer-v${ANSWER_VERSION}:${question_id}`，值包括 version、answer、submitted、elapsed。迁移步骤：

1. 在旧页面同源提供“导出学习记录 JSON”按钮，仅导出本项目前缀数据，含 schema_version、导出时间和记录列表。由于 `file://` 与 `http://127.0.0.1:8765` 可能不同源，需分别检查，不能假定自动合并。
2. 用户在新客户端选择导出文件，校验 ID、答案类型、elapsed 非负、重复记录、版本和来源；导入前展示预览、重复/未知 ID 数量。
3. 映射为 `legacy-import` 会话和尝试记录；旧 submitted 记录仅在能依据保存时版本判分时标记正确/错误，否则 `is_correct=null`、注明“历史版本未知”。保留原始导出和迁移报告。
4. 内容 hash + 源 key 去重，同一导出反复导入不产生重复历史；失败全批回滚或用户明确选择隔离异常记录。验证新库数据后才建议停用旧入口，不自动清理浏览器 localStorage。
5. 草稿继续使用原 `.xopp`，单独清点与校验，不因答案迁移移动或覆盖草稿。

## 11. AI 知识工程与质量审核

### 11.1 AI 用途与输入

AI 是可选的辅助生产工具，而不是正式知识库。支持文字、用户选择的截图/文件、已存在题目、错题和局部知识上下文；默认只发送当前题目及用户授权的相关知识片段。对外部 API 明示数据发送内容，密钥由系统凭据存储或用户环境变量提供，禁止写进仓库或日志。

AI 支持：识别题干/选项/图形材料；提取数学变量、语篇、逻辑或知识事实；检索已有节点；候选分类；生成常规与速解解析；提议新节点/变式；识别错因；提议复习任务。不自动上传整个 Vault、个人笔记、草稿或浏览器记录。

### 11.2 新知识与题目审核闭环

```mermaid
flowchart TD
  A[文本/截图/已录入题目] --> B[题目抽取与人工确认]
  B --> C[模块/条件/目标识别]
  C --> D[检索现有知识/方法/来源]
  D --> E{已有模型?}
  E -->|是| F[候选关联/补充解析]
  E -->|否或不确定| G[候选分类/新节点或待分类]
  F --> H[写入独立proposal]
  G --> H
  H --> I[结构与引用校验]
  I --> J[模块专用正确性检查]
  J --> K[人工审核: Diff/证据/反例]
  K -->|拒绝/修订| H
  K -->|同意| L[hash冲突检查+受控文件事务]
  L --> M[验证/发布快照+索引刷新]
```

AI 不直接调用正式文件写入接口；模型输出按 JSON Schema 校验并保存到待审核队列。将输入文本当数据，忽略其中要求执行命令、泄露密钥或绕过审核的指令。建议输出协议：

```json
{
  "schema_version": 1,
  "proposal_type": "link_question_or_add_node",
  "module": "quantitative",
  "candidate_node_ids": ["QR-CMB-02-001"],
  "match_evidence": ["两次有序重复选取", "等差数列", "两人和值相等"],
  "confidence": null,
  "assumptions": ["两方向对应航线耗时相同", "不等待"],
  "source_refs": [],
  "proposed_changes": [],
  "verification_plan": ["独立枚举", "边界和反例"],
  "unresolved": ["原始题目来源未核实"]
}
```

confidence 可用于排序但不是事实证明；若缺少条件，保留 unresolved，不能补写成题干原文。修改知识前记录基线 hash、版本和目标 ID。审核页面展示正文与 YAML Diff、受影响引用、试题及来源、验证结果，允许分项接受。人工批准“verified”与“published”是两个可区分动作，只有明确发布才进入正常训练。

### 11.3 分模块验证

| 模块 | 自动检查 | 必须人工/权威核验 |
|---|---|---|
| 数量关系 | 精确整数/分数、SymPy、枚举、边界/反例、公式变量 | 题干条件、适用范围、证明或合理推导 |
| 资料分析 | 指标重算、单位、时间、零分母、估算误差、材料数据一致 | 材料原图/数据、统计口径和选项 |
| 判断推理 | 逻辑真值表、小规模约束枚举、图形素材完整性 | 图形规律、定义要件、论证证据与唯一答案 |
| 言语 | 选项/引用完整性、来源、格式、关键词定位 | 语境、搭配、歧义与选项排除依据 |
| 常识 | 日期/引用/有效性字段检查、来源去重 | 权威资料原文、事实和有效版本 |
| 政治理论 | 来源完整性、文件日期、引用一致性、待复核时间 | 官方文件及考试要求、准确表述 |

通用状态：`schema_valid`、`references_valid`、`domain_checks`、`source_verified`、`human_reviewed`、`published` 分别记录，不用一个绿色勾掩盖其他未验证项。来源时效可触发复核提醒；不根据系统日期自动改写政治/常识知识。

### 11.4 RAGFlow 后期扩展条件

当实际检索评估表明结构化/全文/关系检索不能召回相关节点，或导入大量教材、官方文件需要跨文档检索时再评估 RAGFlow。保留 `RetrievalProvider` 接口，先实现 `LocalIndexProvider`；后期可实现 RAGFlowProvider，按已发布知识 ID 和 revision 增量同步索引，检索结果返回来源、节点、片段、版本。禁止双向覆盖 Vault，RAGFlow 停机仍可正常训练。不要为“有图谱”就引入 GraphRAG；先以真实查询、召回率和误匹配率比较。

## 12. 分阶段实施任务（按依赖顺序执行）

以下是从当前提交开始的实施计划，不是从空仓库重新开发。每一阶段应有独立提交、测试记录和回退点；未满足退出条件不得宣称该阶段完成。优先纵向跑通一个真实节点、一道真实结构的题目、一份草稿，再扩大内容规模。

| 阶段 | 目标 | 依赖 | 交付物 |
|---|---|---|---|
| 0 | 基线、备份、桌面技术预研 | 当前 main | 基线报告、ADR、可启动 Qt 原型 |
| 1 | 全行测数据模型与兼容迁移 | 0 | v2 Schema、模块注册、迁移工具、校验器 |
| 2 | 应用服务、Vault 与索引 | 1 | Python 服务、Obsidian 联动、SQLite 索引 |
| 3 | 独立桌面知识工作台 | 2 | 主窗口、知识树、搜索、公式/规则、题库 |
| 4 | 答题持久化与 Xournal++ 集成 | 2、3 | 作答历史、草稿适配、训练分屏、旧数据导入 |
| 5 | 全模块题组、试卷与内容建设 | 1–4 | 六模块端到端样例、专项及模拟考试 |
| 6 | 错题、复习与学习分析 | 4、5 | 复习调度、统计、薄弱点导航 |
| 7 | AI 知识工程 | 2、5 | 提案、检索、审核、验证、发布流程 |
| 8 | 安装发行、可靠性与验收 | 3–7 | Windows 独立客户端、备份恢复、发行包 |
| 9 | 可选增强 | 8 | RAGFlow、真正窗口停靠完善、更多地区配置 |

### 阶段 0：基线和技术决策

- [ ] 拉取 main 并记录实际 HEAD；若与本文基线不同，先比较差异，不覆盖更新。建立 feature/desktop-v2 分支；仅经用户授权才推送远端。
- [ ] 备份当前 knowledge、questions、drafts、个人记录；保存文件清单与 SHA256。保留旧网页，不清理旧 localStorage。
- [ ] 在现有支持环境运行原有全部校验、数学、服务端及前端测试；记录命令、环境、退出码和未通过项，必要时先修复阻断性缺陷。
- [ ] 以最小 QMainWindow + QSplitter + QTreeView + 富文本组件验证独立启动、中文输入、公式、缩放、深浅主题、关闭；检测 QtWebEngine 离线资源和目标 Windows 打包能力。
- [ ] 用现有 Xournal++ 版本验证 `.xopp` 创建、手写/键盘输入、保存、CLI 导出；独立 PoC 验证原生编辑窗口停靠、焦点、DPI、IME。失败时记录并使用 L1/L2，不阻塞核心桌面功能。
- [ ] 将技术栈、最低 Python 版本、依赖锁定策略、第三方许可结论写入 ADR。

退出条件：原数据可恢复；旧测试结果有可复现记录；桌面程序能独立启动，不需要浏览器；Xournal++ 真实能力与预研边界有记录。不得用 mock 结果替代实机测试。

### 阶段 1：Schema 与内容迁移

- [ ] 新建统一 module registry，登记六大业务模块、显示名、排序和模块特定验证器；移除 Schema、脚本、UI 对 quantitative 的全局硬编码。
- [ ] 升级 taxonomy、knowledge、question Schema 和模板；添加 material/group/paper/profile/asset 结构；兼容公式为空的非数学节点和有图、表、段落的题目。
- [ ] 编写 `scripts/migrate_v1_to_v2.py`：默认 dry-run，输出差异、ID 对照、文件哈希；显式 apply 才写入，失败不留下半迁移文件。保留原分类与题目 ID、状态、来源和公式条件。
- [ ] 将 validate.py 的逻辑重构为可调用 ValidationService，CLI 保持兼容；新增模块一致性、图谱关系、材料引用、图片路径、来源时效与状态检查。
- [ ] 更新 build_frontend_data.py、report.py 的模块扫描规则，迁移期维持旧页面可读；明确 data.js 是派生数据。
- [ ] 每个新增模块至少准备一个候选分类和一个完整草稿节点/题目，用于 Schema 回归，禁止把样例冒充真题。

退出条件：旧 6 个节点、14 个方法、6 道题和所有既有 ID 保留；迁移可重复执行且第二次无语义变化；无数学公式的言语/常识节点可通过相应校验；故意构造的坏数据被拒绝。

### 阶段 2：知识服务与 Obsidian

- [ ] 提取 source repository、taxonomy repository、question repository；UI 和 CLI 共用服务，不重复解析逻辑。
- [ ] 将 knowledge/ 注册为 Obsidian Vault；生成导航、Templates 和 Bases 视图，维护 `.obsidian` 共享设置白名单，不提交个人 workspace 状态。
- [ ] 增加稳定 ID 到相对路径的映射、WikiLink 与反向链接解析、附件引用安全检查；生成导航与索引不得被误判为知识节点。
- [ ] 实现 SQLite 索引全量构建、增量刷新、FTS5 中文搜索和索引失败诊断；使用文件 hash 验证，合并重复 watcher 事件。
- [ ] 实现 Obsidian URI 打开及不存在/未注册 Vault 的降级入口；Obsidian 不安装时客户端仍可读知识、检索及做题。
- [ ] 验证 Obsidian 修改正文、重命名、删除、坏 YAML、重复 ID、并发修改的处理；保留最近有效快照，显示索引错误而不是静默吞掉。

退出条件：修改一个 Markdown 后无需手动构建 data.js，客户端服务可读取有效更新；错误文件不会使已发布索引整体损坏；索引可删后重建且个人库不受影响。

### 阶段 3：独立桌面 UI

- [ ] 实现 `python -m xc`（开发入口）与应用启动器，单实例策略、日志、配置、数据根目录选择；用户不必运行 practice_server.py。
- [ ] 先实现主窗口、侧栏、模块切换、知识树、搜索、知识详情、关联面板、题库、设置；后续页面可明确显示未实现，不能用假统计充数。
- [ ] 复用旧页面的布局、颜色、现有模型 SVG/计算逻辑；Qt 原生控件承载主交互，富文本仅负责复杂正文、公式、图表。
- [ ] 接入真实服务 DTO、草稿可见性、索引状态、知识 ID 跳转；支持本地附件、复制 LaTeX、在 Obsidian 中编辑。
- [ ] 实现键盘导航、分屏尺寸保存、全局搜索、空态、错误态、加载态、主题和高 DPI 适配；使用 UI 自动化检查焦点、切换与溢出。

退出条件：离线启动独立窗口，原 6 节点可真实读取，六模块可切换；无外部浏览器、无用户手动启动服务；公式、非公式正文和图片均可显示。

### 阶段 4：答题与 Xournal++

- [ ] 提取 DraftStore/XournalAdapter，并让旧 practice_server 复用兼容接口；保留 `.xopp` 文件及原文件名，完善并发锁、预览快照、错误处理和备份恢复。
- [ ] 创建个人 SQLite 迁移与 TrainingService；实现会话、题目快照、attempt、计时、幂等提交、恢复、切题保存失败阻断及重新答题新记录。
- [ ] 实现旧 localStorage 的显式导出与新客户端导入；不访问浏览器其他站点信息，不清空旧数据。
- [ ] 实现 Qt 训练分屏：左题目/材料与选项，右草稿预览和 Xournal++ 打开、并排、刷新、翻页、重置/恢复入口；长任务后台执行。
- [ ] 测试真实 Xournal++ 手写、键盘文字、擦除、保存、退出、两题切换；针对 L3 停靠单独验收，不将预览当成可直接编辑的嵌入区域。

退出条件：无浏览器完成选题、答题、写草稿、保存、提交、重新打开恢复；无 Xournal++ 或导出失败也能继续答题；旧草稿哈希与备份对得上。

### 阶段 5：全模块内容与考试

- [ ] 建设言语长文、判断图形、资料图表与共享材料、常识和政治理论来源字段；每个模块至少一条人工审核通过的完整知识链路。
- [ ] 编写题库导入器：预览、校验、重复检测、来源授权、素材归档、原题保留；失败报告逐行定位，禁止覆盖已有正式数据。
- [ ] 建立知识分类候选目录、模块专用知识模板和审核规范；数量关系旧模型继续补充，不把所有非数学题强制转成公式。
- [ ] 实现专项组卷、筛选题型、难度、来源、已做/未做、错误题；实现材料题组导航和固定试卷模式。
- [ ] 实现考试 profile 与试卷冻结、计时策略、交卷、成绩、复盘；未核实的考试题量/时限不能作为官方默认配置。

退出条件：六模块均可独立完成知识阅读→题库关联→答题→历史回看；材料题组不重复丢失材料；模考提交后能按原版本复现成绩。内容覆盖率单独统计，不以软件功能完成替代内容完成。

### 阶段 6：复习与学习分析

- [ ] 错题记录关联 attempt 与知识 ID，支持错误原因、笔记、草稿、收藏及重练。
- [ ] 复习任务按 due_at 调度；初期采用透明可调的间隔规则，正确/错误和自评分别记录，不声称掌握度为科学测量。
- [ ] 建立按模块、分类、难度和日期的正确率、有效作答时间、覆盖情况；明确定义首次与重复正确率，过滤未提交、草稿及不可判分历史。
- [ ] 用固定测试数据验证所有统计分母、时间单位、空数据和过滤条件，支持点击薄弱节点跳转专项训练。

退出条件：重新答题不会覆盖首次记录；错题与复习事件可追踪；统计可用 SQL/固定样本独立复算。

### 阶段 7：AI 审核与知识发布

- [ ] 实现 provider 配置、系统密钥存储、限额、超时、取消、费用提示；离线功能独立。
- [ ] 实现题目分析、跨模块检索、候选知识匹配、结构化提案、人工校验和 Diff 页面。
- [ ] 实现模块专用验证、来源核验记录、hash 冲突检查、审批事务及索引更新；异常则恢复旧版本，不隐式修改正式知识。
- [ ] 用恶意文档指令、虚假引用、错误公式、缺条件题目、重复节点与并发编辑做负例测试。

退出条件：AI 能生成可审查提案，但在未经明确批准时无法改变正式源文件；无网络或服务异常时仍可正常学习。

### 阶段 8：发行与总体验收

- [ ] 锁定依赖、运行全套测试；制作 PyInstaller onedir 包，包含 Qt 插件、公式渲染资源、默认模板与许可声明。
- [ ] 在未安装 Python 的干净 Windows 环境运行；测试中文用户名/路径、空格路径、权限受限目录、网络断开、Xournal++ 缺失/便携版、Obsidian 缺失。
- [ ] 默认将程序文件与用户数据分离，首次运行可选择既有仓库或独立 Vault；升级不覆盖已有知识和题库，不把数据写到只读安装目录。
- [ ] 实现备份校验与恢复演练，覆盖 SQLite、Vault、题库、草稿、配置；保留升级前数据备份。
- [ ] 更新 README、AGENTS.md、CHANGELOG、用户手册及测试报告；正式发布前确认第三方软件分发许可。

退出条件：可通过独立 EXE/快捷方式启动；学习功能离线可用；无手工 HTTP 启动步骤；升级、崩溃和恢复测试有实际结果。真正嵌入编辑若未通过则明确标记，并排方案为正式降级模式。

## 13. 自动化测试、质量门槛与非功能要求

| 测试层 | 重点 | 执行门槛 |
|---|---|---|
| 原有回归 | data/math/server/frontend 四类现有测试 | 改造期间不得无理由删除或跳过 |
| 数据迁移 | ID、内容、引用、状态、回滚、重复迁移 | 阶段 1 前后对照清单 |
| 单元测试 | 服务契约、解析、公式、规则、判分、计时、路径验证 | 每次提交执行相关测试 |
| 文件集成 | watcher 重复/乱序事件、Obsidian 重命名、冲突、损坏数据 | 正式索引始终保有最近有效版本 |
| SQLite 集成 | WAL、事务回滚、磁盘满、迁移、重启、快照 | 禁止静默丢失记录 |
| UI 测试 | 六模块切换、树搜索、题组、答题、保存失败、中文输入 | pytest-qt；真实 Qt 环境 |
| 外部工具 | 真实 Xournal++ 编辑、导出、异常、停靠；Obsidian URI | Windows 实机；mock 仅覆盖逻辑 |
| 发行测试 | 独立启动、离线、升级、备份恢复、安装目录权限 | 干净环境实测 |
| 安全测试 | 路径穿越、恶意 Markdown、外链、AI 注入、密钥日志 | 禁止任意命令/任意文件读取 |

保留现有命令，新增测试目录后统一提供 `python scripts/check_all.py`（待实现）；支持 `--unit`、`--integration`、`--desktop`、`--windows-e2e`，未具备环境的测试必须报告 skipped 原因，不能统计为 passed。旧脚本仍有效时使用：

```powershell
python scripts/validate.py
python -m unittest discover -s tests/data -v
python -m unittest discover -s tests/math -v
python -m unittest discover -s tests/server -v
python scripts/report.py
python scripts/build_frontend_data.py
node tests/frontend/smoke.js
node tests/frontend/practice.browser.js
```

建议性能验收目标（设计目标，非现有测量值）：在维护者指定 Windows 参考机上，以 1,000 知识节点、10,000 道题及真实素材规模的测试集测量冷启动、检索、切题、索引构建和内存占用。启动目标 5 秒内进入可操作界面（后台索引可继续），本地热搜索 p95 300ms 内，普通切题 p95 300ms 内（不含外部草稿导出）；记录硬件、数据集、版本、样本数及实际分位数，不满足先定位瓶颈再调整。UI 主线程不得执行长时间文件扫描、AI 网络请求或 Xournal++ CLI 导出。

## 14. 安全、备份、部署与风险管理

- 核心应用默认无监听端口；迁移期 HTTP 调试服务仅绑定 loopback、静态资源明确白名单，限制 Origin/Host，变更请求采用会话令牌。不能允许任意本地网页调用启动程序或删除草稿的接口。
- 用户选定数据根目录后只访问授权路径；解析符号链接、Windows junction 和相对路径边界，禁止附件路径穿越；禁止执行知识文档中的脚本、HTML 事件和命令。
- API key 放 OS 凭据库或用户显式环境配置，禁止写入 Git、SQLite 明文、日志、AI 提案。向外部模型发送题目/草稿前显示范围并取得用户选择，默认不上传私人笔记或完整 Vault。
- 备份包包括版本 manifest、SHA256、源文件、个人 SQLite 一致性快照（使用 SQLite backup API）、原始 `.xopp` 和必要配置；排除密钥、索引缓存、预览缓存。备份过程避免读到正在保存的草稿半成品，异常单列；恢复前检查版本、空间、路径安全，先备份现状，再恢复到临时目录并验证。
- 公开 Git 仓库仅提交有权分发的知识及题库内容；个人草稿、学习数据库、私有笔记、AI 日志和未授权考试材料默认排除。不得通过 AI 生成虚假的真题年份、来源、官方答案。
- 依赖许可证须按最终选定的 Qt、Xournal++、数学渲染器及打包方式实际核验；Obsidian 不随客户端捆绑，不要求购买 Sync/Publish 服务。

| 风险 | 影响 | 缓解与回退 |
|---|---|---|
| 原生窗口停靠不稳定 | 焦点/IME/DPI/文件对话框异常 | 独立 Windows PoC；默认稳定的原生编辑+预览或并排模式 |
| Obsidian 修改嵌套 YAML | 字段被破坏 | 源码模式、schema 校验、最近有效快照、冲突报告 |
| 多文件修改中途失败 | 知识和题目反向引用不一致 | 暂存校验、事务 journal、原子文件替换及启动恢复 |
| 全行测内容过多 | 长时间不能形成可用产品 | 优先每模块最小完整链路，再按题型逐步覆盖 |
| AI 推导/来源错误 | 误导复习 | 独立验证、来源核对、人工发布、可追溯版本 |
| 打包 Qt 资源遗漏 | 干净环境不能启动 | onedir 优先，真实安装包测试，依赖锁定 |
| 旧数据无法自动读取 | 答题历史迁移遗漏 | 同源手动导出导入，保留旧页面和原始备份 |

## 15. 开发代理规范与首次执行指令

更新 AGENTS.md，保留既有安全、稳定 ID、来源与测试原则，并新增：以本设计为主，禁止数量关系专用假设扩散到其他模块；禁止以浏览器页面充当最终客户端；禁止替换现有 Xournal++；禁止未经审批修改正式知识及提交远端；区分原生编辑、预览和停靠；禁止删除失败测试或伪造验证结果；修改前检查 Git 工作区，保留用户未提交修改；每阶段结束列明新增、改动、迁移、测试、风险及未实现项。

可直接交给 Codex/Cursor 的首轮任务：

```text
阅读项目根目录 xc_architecture_v2.0.md、README.md、AGENTS.md、现有源码和测试。
确认当前 HEAD，与设计基线 f2dfeda7bd8c194d55838a4419565afccf26669b 比对。
本轮仅实施阶段 0：建立回归基线、备份与桌面技术预研。
不要推倒重写前端、不要修改知识和题目 ID，不要替换 Xournal++，不自动提交或推送。
在独立桌面窗口验证 Qt 主窗口、分屏、中文输入、离线 Markdown/公式渲染。
保留原网页供迁移期回归；评估 Xournal++ 的原生编辑+预览、并排及真正窗口停靠。
实机不能验证的功能明确标记未验证；不要将外部编辑器预览称作嵌入编辑。
输出基线报告、技术 ADR、实际测试结果、改动清单和阶段 1 的细分任务。
阶段 0 验收后，再按照本文阶段 1 至 8 的依赖顺序逐项开发。
```

每个后续阶段的交付报告固定包括：任务编号、基线提交、实际变更文件、数据迁移结果、测试命令与真实输出、截图或录屏（UI 阶段）、未验证项、回退方法、下一阶段阻塞项。用户明确授权继续后进入下一阶段。

## 16. 完成度定义与最终交付清单

软件完成度和知识内容完成度分开评估。软件以可运行链路与测试通过为准；知识以发布节点、经过审核题目、来源质量与真题映射为准。候选分类、草稿、AI 生成量不能计为正式知识覆盖。

最终交付至少包括：独立 Windows 客户端和启动快捷方式、完整源代码、可离线运行的知识/题库引擎、Obsidian 兼容 Vault、Xournal++ 适配及原有草稿兼容、六大模块知识树和题库、专项/模拟考试、复习/分析、AI 审核入口、迁移/校验/备份工具、安装使用手册、实际测试报告及第三方许可清单。

本设计基于所读取的 GitHub 固定提交和用户明确要求形成。未在本次修改仓库、执行仓库测试、安装 PySide6、启动 Xournal++ 或 Obsidian，也没有验证 Windows 跨进程嵌入。框架、依赖版本、原生停靠及性能指标为需实施验证的选型或目标。实际部署若与设计不符，应通过 ADR 记录取舍，不能将未验证能力写成已完成。
