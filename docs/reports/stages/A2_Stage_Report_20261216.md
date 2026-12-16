# Agent A 下一轮阶段报告（2026-12-16）：A1-02 收口与 A2-04～A2-07、G3/R4

- 范围：按用户本轮 8 项指令推进——导航状态回滚修复与回归、A1-02 全新环境安装验证、A2-04 跨模块题位兼容、A2-05 素材/材料/附件真实导入、A2-06 解析/套路/变式兼容、A2-07 批次中断/回滚/索引发布、R3→R4 判定、G3 隔离导入。
- 基线：开工时本地与远端 `origin/main` 均为 `e1e0871`（B 提交链 `6130ce4`→`23da16a`→`b740cc7`→`617b8c0`→`67da76e`→`5b61358`→`e1e0871` 已推送）；工作区仅 `knowledge/data_analysis/DA-MAT/DA-MAT-02/DA-MAT-02-001.md` 的行尾差异（`git diff --numstat` 为 0 行实质改动，属 B 工作区状态，未纳入 A 提交）及 4 项未跟踪非 A 文件（bundle、3 份 roadmap 草案）。
- 本轮 A 提交：`7a4c50e`（代码/测试/决策/契约，已含于干净联合测试）；本报告单独提交。
- 环境：Windows 11 build 26200；主测试 venv `/tmp/xc-qtvenv`（Python 3.13.14、PySide6 6.8.3、Qt 平台 `windows` 1920×1080 / `offscreen`）；全新安装 venv `/tmp/xc-qtvenv-a12`（见 §2）；Xournal++ 1.3.8。

## 1. 任务结果总表

| 任务ID | 状态 | 改动/交付物 | 验证 | 遗留/边界 | 回退 |
|---|---|---|---|---|---|
| 导航回滚修复 + 回归 | PASS | `xc/desktop.py`（`sync_nav`、回滚后 `nav.set_current(active_tab)`、保存失败状态栏提示）；`tests/desktop/test_nav_state.py`（4 用例）；`docs/decisions/0039-navigation-rollback-state.md` | 新测试在修复前 `e1e0871` 上 4 项中 3 项失败；修复后 4/4 OK；导航+练习/试卷/辨型桌面回归 47 项 OK；完整 `tests/desktop` 结果见 §4 | 仅修复原生 Qt 导航；未改保存策略/导入/索引 | 回退 `7a4c50e` 中 desktop 与测试文件 |
| A1-02 全新环境安装验证 | PASS | 全新 venv `/tmp/xc-qtvenv-a12`；证据 `/tmp/a12-install.log`（非仓库） | `pip install -r requirements-desktop.txt` 退出 0：13 个包全部安装；`pip check` 无冲突；Qt 6.8.3 / WebEngine 导入成功；干净副本客户端冒烟 18/18、索引修订 1 | 冒烟使用 `QT_QPA_PLATFORM=offscreen`；真实 `windows` 平台交互由联合测试覆盖 | 无需回退（验证类） |
| A2-04 跨模块题位兼容 | PASS | `scripts/validation.py`（`CROSS_MODULE_PRIMARY={("general_knowledge","political_theory")}` 单向白名单）；`xc/learning/recognition.py`（辨型同白名单兼容）；`tests/data/test_cross_module_compat.py`（7 用例）；`docs/decisions/0038-cross-module-whitelist.md` | 7 项全通过：白名单正向、相关链接跨模块、其他模块对拒绝、反向拒绝、题位保持原模块/改模块拒绝、按原模块检索、辨型可出题并提交正确；全套数据回归 185 项 OK | 公开树与 B 三批真实数据（K6-ZT-001/002/003）均无跨模块引用样本，本轮以合成形态验证；真实跨模块题需 B 后续批次回归；`strategy/variation` 模块一致性不放松 | 删除两处常量与对应测试即可（无 schema/数据变更） |
| A2-05 素材/材料/附件导入 | PASS | `tests/data/test_a2_assets_import.py`（3 用例）；未改导入器与校验（既有能力经测试确认） | 批次导入共享材料+图形选项：2 素材、2 材料引用、2 题位同组、`verified_asset`/`asset_path` 路径+sha256 通过、题面 `xc-asset:` 附图；悬空素材引用整批拒绝且不落盘；缺文件/越界路径/后缀不符/哈希不符逐项报错；索引后缺图降级为 `**缺图**` 提示；G3 真实批次 46/46 素材通过 | 真实批次无未用/悬空素材；图片类型仅 PNG（校验器支持 png/jpg/jpeg/webp/gif） | 还原测试文件 |
| A2-06 解析/套路/变式兼容 | PASS | `tests/data/test_a2_analyses_import.py`（4 用例）；未改 schema/校验（既有规则经测试确认） | 导入 `own_analysis` / `source_analysis`（带 `source_ref`）、层裁剪、折叠与 `revealed`、L4 速解选择、旧 `solutions` 题显示暂无解析、`analysis` 搜索不泄漏正文；套路链接查询、变式正反向成员、速解服务 `solutions`/`next_question`；无来源第三方解析拒绝；可用链接未验证拒绝；变式缺原题成员拒绝 | G3 真实批次（K6-ZT-003）无 v2 `analysis`/`strategy`/`variation`/`strategy_link` 记录（0 条），245 题均带旧版内嵌 `solutions`；新结构由合成夹具验证，待 B 真实解析/套路批次再回归 | 还原测试文件 |
| A2-07 中断/回滚/索引发布 | PASS | `tests/data/test_a2_batch_atomic.py`（3 用例）；未改事务/仓库实现（既有能力经测试确认） | 中途磁盘写失败（第 2 次 `os.replace` 抛 OSError）：文件全量还原、无 pending 事务、校验通过、同批可重试；索引发布唯一约束失败：旧 `revision` 与旧查询结果保留、故障解除后递增发布；活跃模考会话题目清单与作答在索引更新后仍冻结、可续答交卷 | 并发锁冲突沿用既有 `test_d1_import_batch` 中断/锁用例；未模拟 kill -9 级断电（事务清单支持重启后检测） | 还原测试文件 |
| G1-R3→R4 判定 | PASS（升级 R4） | `scripts/contract_package.py`（`VERSION = "G1-D1-R4"`）；新增 `snapshots/contracts/g1-d1-r4/`（51 文件含 manifest）；R3 原样保留 | `verify --package g1-d1-r3 --root .` 失败 1 项：`ids` 包内 `fc21d3a3…` vs 目标根 `64527fa6…`；R4 `verify --root .` 通过 | B 继续提交会再次漂移，需要时再出 R5；旧包不可覆盖 | 删除 R4 目录并还原 VERSION（R3 仍为历史） |
| G3 隔离导入（K6-ZT-003） | PASS（隔离根） | 隔离副本 `/tmp/xc-g3-probe`（仓库外，未写入公开树/未提交私有素材） | dry-run 退出 0；`--apply` 退出 0；校验 0 errors；实体计数见 §5；重复 apply 被拒且无事务残留 | 按 B `K6-batch-003-gaps.json`：四川 2025 统考 #60/#61 无考点标签，2 个题位待 B 补标签后重导；真实数据仅落隔离根 | 删除临时隔离根即可（不影响仓库） |

## 2. A1-02 全新环境安装与冒烟

- 安装命令（后台执行，日志 `/tmp/a12-install.log`）：
  `rm -rf /tmp/xc-qtvenv-a12 && python -m venv /tmp/xc-qtvenv-a12 && /tmp/xc-qtvenv-a12/Scripts/python.exe -m pip install --disable-pip-version-check -r requirements-desktop.txt`
- 结果：`Successfully installed PySide6-6.8.3 PySide6-Addons-6.8.3 PySide6-Essentials-6.8.3 PyYAML-6.0.5 attrs-26.1.0 jsonschema-4.26.0 jsonschema-specifications-2025.9.1 markdown-it-py-3.0.0 mdit-py-plugins-0.4.2 mdurl-0.1.2 referencing-0.37.0 rpds-py-2026.9.1 shiboken6-6.8.3`，退出码 0（上一轮 A1-02 未完成的干净 venv 安装本轮完成）。
- 版本与一致性：Python 3.13.14；pip 26.1.2；`pip check` → `No broken requirements found.`；`PySide6==6.8.3`、`PySide6_Addons==6.8.3`、`PySide6_Essentials==6.8.3`、`PySide6-Addons/shiboken6 6.8.3`、`markdown_it_py 3.0.0`、`PyYAML 6.0.5`、`jsonschema 4.26.0`；`QtCore.qVersion() = 6.8.3`；`from PySide6 import QtWebEngineCore, QtWebEngineWidgets` 导入成功。
- 客户端冒烟：以 `git archive HEAD` 导出到隔离目录的干净副本运行
  `/tmp/xc-qtvenv-a12/Scripts/python.exe -m xc --root <clean-base> --data-dir <new-dir> --smoke --screenshot <png>`（`QT_QPA_PLATFORM=offscreen`）→ `desktop smoke：18/18，索引修订 1`，退出码 0，生成截图 21658 字节、`index.sqlite3`/`user.sqlite3` 与数据目录结构。
- 边界：全新环境下未单独执行真实 `windows` 平台原生交互与 Xournal++ 手写；前者由 §4 联合测试（`/tmp/xc-qtvenv`）覆盖，后者由 Xournal++ 5 项覆盖。上一轮详细失败记录见 `docs/reports/stages/A1_A2_Stage_Report_20261215.md` §5。

## 3. 导航回滚缺陷与修复（补充说明）

- 根因：`QTabWidget.currentChanged` 槽参数是用户最初请求的索引；`tab_changed` 发现练习页保存失败或目标页属于未交卷模考时，只把 `tabs` 索引改回 `active_tab`，未同步左侧 `NavRail`，导致按钮高亮停留在被拒绝的目标项；且槽函数继续使用原始索引同步导航。
- 修复：`currentChanged` 改接 `sync_nav`，读取 `tabs.currentIndex()`；回滚分支恢复索引后调用 `self.nav.set_current(self.active_tab)`；保存失败与模考锁定分别显示状态栏提示；`NavRail` 未改动。
- 回归用例（`tests/desktop/test_nav_state.py`）：保存失败回滚、模考未交卷锁定回滚（含 `setCurrentWidget`/`open_training` 的阻断路径）、模考面板保存失败回滚、正常导航点击与程序跳转单高亮。修复前代码（`e1e0871`）运行 4 项中 3 项失败，修复后 4/4 通过。

## 4. 验证记录

| 验证 | 命令/对象 | 结果 |
|---|---|---|
| 结构校验 | `python scripts/validate.py` | 通过：487 分类 / 159 知识节点 / 134 公式 / 14 方法 / 12 题 |
| 数学测试 | `/tmp/xc-qtvenv/Scripts/python.exe -m unittest discover -s tests/math` | 25 项 OK |
| 数据回归（含新增） | `-m unittest tests.data.test_cross_module_compat test_recognition test_method_practice test_d2_browse test_d1_import_batch test_d1_contract test_d1_queries test_atomic_apply test_a2_assets_import test_a2_analyses_import test_a2_batch_atomic` | 185 项 OK（625.4 s） |
| 桌面回归（新增大项） | `QT_QPA_PLATFORM=offscreen ... -m unittest tests.desktop.test_nav_state test_practice_autosave test_paper_browse test_recognition_panel` | 47 项 OK（227.2 s） |
| 完整桌面套件 | `QT_QPA_PLATFORM=offscreen ... -m unittest discover -s tests/desktop` | 100 项 OK（skipped=1：原生 windows 平台类按设计跳过；373.5 s） |
| 干净联合集成 | 在 `7a4c50e` 的干净克隆运行 `scripts/joint_integration_run.py`（A=`7a4c50e`、B=`5b61358`，双方工作区干净=True） | 52/52 PASS，Qt 真实平台 4/4 PASS，Xournal++ 5/5 PASS；报告 `docs/reports/integration/INT-20261216-031507.{md,json}`（md SHA256 `3e363b0c…`，json `40690e23…`） |
| 契约包 | `scripts/contract_package.py verify --package snapshots/contracts/g1-d1-r3 --root .` / `g1-d1-r4 --root .` | R3 失败 1 项（ids 漂移）；R4 通过 |
| 全新环境依赖 | `/tmp/xc-qtvenv-a12` `pip check` + 导入 + 冒烟 | 见 §2 |

## 5. G3 隔离导入证据（K6-ZT-003）

数据源：`D:/文档/xc-private-content/staging/batches/K6-ZT-003`（B 私有区，未复制进仓库）。目标：`/tmp/xc-g3-probe`（仓库外隔离副本）。

- dry-run：`scripts/import_batch.py <batch> --private-root <isolated>` 退出 0；`batch_id=K6-ZT-003`、`format=xc-staging-batch-v1`；批次计数 `asset 46 / group 9 / material 9 / occurrence 233 / paper 2 / profile 2 / question 233`；`needs_distribution_review=true`；134 个目标文件、283 处节点反向引用。
- apply：`--apply --private-root <isolated>` 退出 0；写入后 `ValidationService(root).validate()` **0 errors**；根总计：节点 159、题目 245、题位 233、材料 10、题组 10、素材 46、试卷 3、档案 3。
- 试卷状态：`PAPER-ZT-CNSC-2025-TONGKAO` `partial`（预期 100 / 观测 98）；`PAPER-ZT-CN-2026-FUSHENGJI` `complete`（预期 135 / 观测 135）。未把 partial 卷当作完整卷。
- 素材与材料：46 个素材均为 `image/png` 且 46/46 `verified_asset` 通过（路径 + SHA256）；全部被引用、无悬空、无未用；批次 25 题带素材引用，4 题带图形选项（16 个选项素材键）；5 份材料带图；9 份批次材料全部为共享材料（每份被 5 题引用）；45 个题位携带 `group_id` 与 `material_ids`；无题目多题位。
- 重复 apply：退出 1，报错 `assets.jsonl 第 1 行：ID 与现有内容冲突 ASSET-613d96f9173f`；`pending(data/file-transactions)` 为空（无事务残留）。
- 跨模块：该批次 233 题及题位无跨模块主节点/相关引用/模块不匹配，故 A2-04 只能以合成形态验证。
- 解析/套路/变式：该批次无 v2 `analysis`/`strategy`/`strategy_link`/`variation` 记录；245 题均含旧版内嵌 `solutions`（兼容路径由 A2-06 测试覆盖）。
- 缺口：依 B `reports/K6-batch-003-gaps.json`，四川 2025 统考 #60、#61 缺考点标签（2 题位未入批）；待 B 补标签后重导。

## 6. R3→R4 判定依据

- R3 冻结于 `git_head=41bda50`（B `92ab1bc`），`references=649`。其后 B 提交 7 个改动知识节点的提交（`6130ce4` 词句理解、`23da16a` 资料分析 3 节点、`b740cc7` 逻辑判断、`617b8c0` 数量关系 3 节点、`67da76e` 常识 3 节点、`5b61358` 政治理论、`e1e0871` 维护文档），节点引用变为 `676`，因此 R3 的 `ids` 摘要与当前根不再一致。
- 判定：**需要升级 R4**。`contract_package.py` 版本改为 `G1-D1-R4`，在 `e1e0871` 的干净克隆上构建并以当前根校验通过：
  - 文件：51 个（manifest + 50 个包文件），`manifest.json` SHA256 `f916ace08c72b9b7e82453ac95d42502119df8e2e5285a65a6fdde8cbb146496`；
  - 快照：`ids 64527fa6…`、`schemas e92e52f2…`、`sources d6204df6…`、`taxonomy bef884fb…`；
  - 计数：159 节点 / 12 题 / 14 方法 / 67 来源 / 676 引用（其余同 R3）；`analysis/asset/occurrence/strategy_link` 为 0（公开树无此类记录，样例占位）。
- R3 保留为不可变历史；R4 生效后 `validate.py` 与联合测试均通过。

## 7. 未验证项与遗留

1. **真实跨模块题位**：B 现有三批数据无「常识题挂政治理论主节点」实例；白名单规则与客户端辨型兼容已由合成夹具验证，待 B 后续真实批次（如含 185/186 条跨模块的全库批次）做端到端回归。
2. **真实素材/解析/套路/变式**：素材在 G3 真实批次验证通过；解析/套路/变式暂无真实 v2 记录（G3 只有旧 `solutions`），需 B 真实批次再回归。
3. **G3 缺口**：四川 2025 统考 #60/#61 无考点标签，沿用 B 记录待补；2025 统考卷为 partial（100 预期 / 98 观测），未作完整卷计分结论。
4. **全新环境**：未在全新 venv 重复真实 `windows` Qt / Xournal++ 测试（由本机 venv 联合测试覆盖）。
5. **B 工作区行尾差异**：`knowledge/.../DA-MAT-02-001.md` 未提交内容为行尾差异（`git diff --numstat` 空），未纳入 A 提交、未修改。

## 8. 回退方法

- 代码回退：`git revert 7a4c50e` 即可整体还原校验白名单、辨型兼容、导航同步、新测试、R4 目录与 VERSION；无 schema 改动、无数据迁移。
- 部分回退：仅导航改动回退 `xc/desktop.py` 与 `tests/desktop/test_nav_state.py`；仅跨模块回退 `scripts/validation.py`、`xc/learning/recognition.py` 常量与测试；契约包回退删除 `snapshots/contracts/g1-d1-r4/` 并恢复 VERSION。
- 运行期产物：G3 隔离根为临时目录，未进入仓库；删除即可。
