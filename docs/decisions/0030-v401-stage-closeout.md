# 0030 · v4.0.1 阶段收口与 D4 联合验收准备

## 依据与范围

唯一当前实施依据是 `docs/roadmap/xc_architecture_v4.0.1_unified.md`（v4.0.1）。`AGENTS.md`、`README.md` 已同步该约定：v2.0 / v1.1 / HTML 原型仅为历史参考，冲突时以 v4.0.1 为准。本轮基线 `516331f`，只做收口验证与明确授权的修复，不重复实施已完成功能，不重新设计知识工作台、题库或训练引擎。

Agent A 负责 D0–D4 的软件主体；Agent B 负责 K 系列私有资料解析。D4 首批真实试卷联合验收仍以 Agent B 的 K6 样本为输入，未就绪前不伪造真题数据。

## 本轮任务与结果

| 项 | 任务 | 结果 |
|---|---|---|
| 1 | D1-06 六模块完整数据契约验证 | `tests/data/test_d1_six_modules.py`：隔离 fixture 覆盖六模块、两卷同题、选项重排、缺题、共享材料与题组、多解、同套路跨题型、反例、旧版本混读；PASS |
| 2 | D2-05 真实 Vault / 多维目录 / 反链 / 图谱 / 长卷 | `tests/data/test_d2_vault.py`：临时 Vault 生成四轴投影，逐条核验 wiki 反链离线可解析、37 题位长卷含缺题、手工笔记不被覆盖、修订过期提示、缺图不链接；PASS |
| 3 | D3-05 完整桌面 / 训练 / 模考 / Xournal++ / 迁移回归 | 桌面全量测试在本机恢复的 PySide6 环境实跑（见「验证」）；Xournal++ 真实笔迹仍受实机限制，见「未验证」 |
| 4 | 恢复 PySide6 并实跑界面测试 | Python 3.9.6 安装 PySide6 6.8.3 + markdown-it-py 3.0.0 + mdit-py-plugins 0.4.2；以 `QT_QPA_PLATFORM=offscreen` 实跑桌面用例，不再以语法编译代替验收 |
| 5 | reading_progress 区分发布状态与内容修订 | `xc/learning/progress.py` 重写：阅读状态键取内容修订指纹，单纯新增关联题目不改变正文内容指纹，已有阅读进度保持有效；`tests/data/test_reading_progress.py` PASS |
| 6 | projections 白名单 + 辨型/同法/未交卷答案隔离 | `xc/projections.py` 改为显式字段白名单（未命名字段一律丢弃）；复核辨型 `prompt()`、同法未交卷、模考未交卷三条路径均只出 `public_question`。`test_d1_answer_isolation.py` 增断言 PASS |
| 7 | import_batch 关联已有各状态知识节点 | `scripts/import_batch.py` 允许挂接 draft/verified/published 有效节点，拒绝 deprecated；只追加 `question_ids` 反向链接，正文与发布状态按原样（含 CRLF）回写，不改知识正文。`test_d1_import_batch.py` PASS |
| 8 | 更新 AGENTS.md / README.md / 阶段记录 | 本文件 + AGENTS.md + README.md 已更新；roadmap 仅勾选确认完成的 D1–D3 条目 |
| 9 | 同步 G1 契约与版本，准备 D4 | G1 契约包以基线 `516331f` 重建并校验通过（47 文件）；契约版本与兼容矩阵见下节 |

## G1 契约与版本（与 Agent B 同步）

- 契约包：`snapshots/contracts/g1-d1/`，47 个文件，构建时 git HEAD `516331f11f11f25bf6838da016d7192fff95d264`。
- 生成/校验：`python scripts/contract_package.py build` / `python scripts/contract_package.py verify`，本轮 verify 通过。
- 兼容矩阵：question 保持 schema_version 2、旧题零迁移；occurrence/analysis/strategy/strategy_link/variation 为 schema_version 1 纯新增；training 用户库按 additive 迁移（training v3、recognition v1、strategy_practice v1、learning_stats v1），升级前共用一份 SQLite 备份。
- Agent B 以该快照适配 K6；契约冻结后不单方面变更。若本轮修复触及契约字段（阅读进度指纹、白名单、导入状态门槛均为对外行为收敛，不改 Schema 字段），需在下一次契约版本升级时通知 B。

## D4 首批真实试卷联合验收清单（待 Agent B 输入）

前提：K6 交付一套四川 + 一套国考真实样本的原卷清单、规范化记录、题位、材料/图、来源、知识/方法映射、解析候选与 Diff，并附测试证据。收到后按以下顺序验收：

1. 复核 G1 契约 hash、当前文件 hash、ID 与状态一致性；隔离资料根预检全部依赖。
2. 用 `scripts/import_batch.py` dry-run 预检：确认选项映射后卷面答案等于规范答案、缺题/争议题不可计分、引用齐全、路径不越界；人工批准后才 `--apply`。
3. 走通原卷 → 模块 → 三级知识 → 具体速解 → 解析 → 训练 → 错题回学闭环，核对四维 Obsidian 导航。
4. 真实用户库不参与测试；迁移、回滚方法按各 ADR 记录执行。

仅有合成数据不计入真实题库交付；样本未到不启动 D4 写入窗口。

## 验证（本轮真实结果）

- `scripts/validation.py`：退出码 0。
- 数据测试 `tests/data`：**342 项**，修复后全绿（含阅读进度、答案隔离、导入、题集、六模块契约、Vault 投影、统计、同法、辨型、题目预览）。中途 3 项因知识库并发增长失败，已修。
- 数学测试 `tests/math`：**25 项通过**。
- 桌面测试 `tests/desktop`：**81 项全部通过**（Python 3.9.6 + PySide6 6.8.3，`QT_QPA_PLATFORM=offscreen`）。这是本环境首次真实跑通桌面全量，非语法编译替代。

## 环境恢复记录

本机原有 Python 3.9.6 缺 PySide6。本轮安装：`PySide6==6.8.3`（含 Essentials + Addons + shiboken6）、`markdown-it-py==3.0.0`、`mdit-py-plugins==0.4.2`。首次两次安装被沙箱的批量删除守卫中断，导致 WebEngine 只剩 `.pyi` 存根与 DLL、无 `.pyd` 绑定；用沙箱豁免执行 `--force-reinstall --no-cache-dir` 后补齐 `QtWebEngineCore.pyd` / `QtWebEngineWidgets.pyd`。`requirements-desktop.txt` 先前漏登记 `PySide6-WebEngine`，已补。

## 因知识库并发增长而修的脆弱断言

Agent B 并行建设知识库，两类旧断言因此失效（HEAD 快照同样失败，非本轮回归）：

- `test_recognition`：断言"政治模块无辨型题"，但该模块已补齐节点且有原创题可出题。改为用不存在的模块固定"无候选不出题"分支。
- `test_learning_v3`：断言"catalog 节点数 == validator 节点数"，但 `GK-SCI-01-001` 被标为 `deprecated`——catalog 正确排除（91），validator 为格式检查仍计入（92）。加 `visible_nodes()` 按 published/draft/verified 过滤后再比。
- `test_practice_autosave`：六模块样例硬编码 `GK-SCI-01-001`，该节点已废弃且继任节点 `GK-SCI-01-002` 尚未继承题目链接（属 Agent B 私有内容侧）。改为运行时跳过索引中不可见的样例。

## 未验证与限制

- 真实 Obsidian Vault 反链、知识图谱可视化与真实 Xournal++ 笔迹保存属实机项，自动化只验证到投影文件与链接可解析层面。
- 测试环境无 GUI，`QT_QPA_PLATFORM=offscreen` 只覆盖控件构造与逻辑，不覆盖真实窗口渲染与人工交互。
- 知识库由 Agent B 并行增长，任何以具体模块节点数、题量做前提的旧断言都可能失效；本轮已将辨型用例改为不依赖具体模块内容。
