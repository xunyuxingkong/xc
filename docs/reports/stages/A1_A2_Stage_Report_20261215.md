# Agent A v4.1 A1/A2 阶段报告（2026-12-15）

- 范围：按 `docs/roadmap/xc_agent_a_execution_plan_v4.1.md` 核实 A1-01、A1-03、A1-05、A1-06，完成 A2-01、A2-02、A2-03 的契约及兼容工作，与 Agent B 协调废弃节点兼容处理，等待 B 修复提交后重跑完整 52 项联合测试。
- 固定版本：A = `83ff890f0377969b5ae132093ce3df61c6e89a81`，B = `92ab1bce05a504ac92d047e537bbd6918409af89`；联合测试报告 `docs/reports/integration/INT-20261215-101436.{md,json}`。
- 开工基线：本地与远端均为 `92ab1bc`（含 B 的 `56829fe` B-JINT-002 修复、`666e22f` 缺陷回填及 4 个知识文档校正提交）；工作区仅有 4 项非 A 未跟踪文件（`agent-a-a8c6024.bundle`、3 份 roadmap 草案）。验证结果：`python scripts/validate.py` 通过（487 分类 / 159 节点 / 134 公式 / 14 方法 / 12 题）。
- 本轮 A 提交：`41bda50` → `eb28c85` → `daa51f6` → `66f3de2` → `83ff890`（均已推送，远端 `main` 与本地一致；报告提交另记）。
- 环境：Windows 11 build 26200；Python 3.13.14；PySide6 6.8.3（Addons + Essentials）；SQLite 3.53.1；Qt 平台 `windows`（1920×1080）；Xournal++ 1.3.8（`D:\Xournal++\xournalpp-1.3.8-windows-portable-AMD64\bin\xournalpp.exe`）。数据与桌面回归均使用 `/tmp/xc-qtvenv/Scripts/python.exe`。

## 1. 任务结果总表

| 任务ID | 状态 | 基线/提交 | 改动文件 | 交付物/哈希 | 测试命令/环境/结果 | 对 B 的接口影响 | 剩余问题 | 回退 |
|---|---|---|---|---|---|---|---|---|
| A1-01 | PASS | 已在 `b927475` 修正；本轮核验 | `requirements-desktop.txt` | 依赖清单保留 `-r requirements.txt`、`PySide6==6.8.3`、`markdown-it-py==3.0.0`、`mdit-py-plugins==0.4.2`；注释说明 Addons 含 WebEngine | `pip index versions PySide6-WebEngine`：仅 `6.12.1.140/6.12.0.140/0.0.1`，无 6.8.3；`PySide6` 有 6.8.3；`/tmp/xc-qtvenv` 元数据 PySide6/PySide6_Addons/PySide6_Essentials/shiboken6 均 6.8.3，导入 QtCore/QtWidgets/QtWebEngineCore/QtWebEngineWidgets 成功，`pip check` 无冲突 | 无（B 仅需按清单安装） | 见 §5 干净 venv 安装记录边界 | 还原依赖文件即可 |
| A1-03 | PASS | 已在 `b927475` 修复；本轮 `66f3de2` 适配 B 迁移 | `tests/desktop/test_practice_autosave.py`（本轮 1 行断言语义更新） | 六模块 fixture 与桌面链路断言：`test_d1_fixture.py` 固定 `MODULE_QUESTIONS` 六模块，`test_six_modules_are_covered` 断言实际模块 == 6 模块；桌面用例断言 `exercised == set(MODULES)` | 固定版本：数据回归 207 项 OK（含 `test_d1_fixture`、`test_d1_six_modules`）；桌面 offscreen `discover -s tests/desktop` 96 项 OK（1 项 skipped，原生类非 windows 跳过）；真实 windows 平台原生 4 项在联合测试中 PASS | 负例断言随 B 修订更新：`Q-ORIGINAL-NA-000007` 主考点为 `GK-SCI-01-002`、`revision=2`；废弃的 `GK-SCI-01-001` 仍不可见 | 无（未删断言、未用 skip 换全绿） | 还原测试文件 |
| A1-05 | PASS | 已在 `b927475` 实现；本轮核验 | `scripts/import_batch.py`（既有）、`tests/data/test_d1_import_batch.py` | 默认 dry-run；私有批次必须显式 `--private-root`（仓库外受控根，含 `.git` 检测）；已确认可公开再分发的第三方资料须 `--root ... --public-approved`；`apply` 前在事务锁内重校验候选与 `target_hashes` | 固定版本数据回归含 `test_d1_import_batch` 全部通过（含受限根、公开批准、已拒绝废弃节点、target_hashes、事务回退等） | 无新增（导入器规则与 R3 README §7/§8 一致） | 无 | 还原导入器与测试 |
| A1-06 | PASS | `b927475` + 本轮 `41bda50` / `daa51f6` | `scripts/contract_package.py`、`snapshots/contracts/g1-d1-r3/`（新增，不改旧包） | 三代包基线差异与 `verify` 能力边界见 §2；R3 `manifest.json` SHA256 `fa5389760a73dbd8c434600cb0f03377d41725700737872b6f59f1e673809c79` | `verify --package snapshots/contracts/g1-d1-r3` 通过；`--root .` 通过；历史包 `g1-d1` 自洽通过、带根报 4 项差异；`g1-d1-r2` 自洽通过、带根报 3 项差异（见 §2） | B 可使用 G1-D1-R3 作为当前兼容契约；R1/R2 保留为不可变历史证据 | B 后续继续提交知识数据后 ids/taxonomy 摘要会再次漂移，需要时新增 R4 | 删除新增 R3 目录即可；旧包与脚本记录不变 |
| A2-01 | PASS | 机制 `b927475`；本轮 `41bda50` 补充校验与负例、`eb28c85` 归属修正、`daa51f6` 冻结 R3 | `scripts/contract_package.py`、`schemas/occurrence.schema.json`、`scripts/validation.py`、`tests/data/test_d1_contract.py`、`snapshots/contracts/g1-d1-r3/` | 快照分项摘要：`schemas` / `taxonomy` / `sources` / `ids`；`manifest.files` 保存包内文件 SHA256；包内自洽与目标根兼容分别校验；重复来源 ID、未知来源引用有校验与负例 | `verify` 不加 `--root` 仅查包内；加 `--root` 比较目标根四类摘要并在隔离副本运行样例；新增测试 `test_duplicate_source_registry_id_rejected`、`test_unknown_source_reference_rejected` 通过 | 新增来源只改变 `sources`/`ids` 摘要，不要求变更 Schema；批次 `target_hashes` 独立核对目标字节 | 无（67 来源与旧 3 条轨迹见 §2） | 回退 R3 目录与相关提交 |
| A2-02 | PASS | 本轮 `41bda50` | `schemas/occurrence.schema.json`、`scripts/validation.py`、`xc/projections.py`、`xc/learning/browse.py`、`scripts/contract_package.py`、`tests/data/test_d1_contract.py`、`tests/data/test_d2_browse.py` | occurrence 新增可选 `original_number`（string/null，1–32 字符、非空白）；`number_basis=original_number` 时 `source_number` 必须为字符串。规则：原卷依据与 `original_number` 不一致报错；非原卷依据下 `original_number == source_number` 报「来源序号不能作为原卷题号」。投影白名单保留 `original_number` 不放答案映射。UI 文案：原卷依据「原卷第 N 题」；两者兼有「来源序号 N · 原卷第 M 题」；仅来源序号「来源序号 N（原卷题号未知）」；口径待核「来源编号 N（编号口径待核）」；缺号「题位 …（原卷题号未知）」 | 固定版本契约测试 48 项 OK；原卷浏览测试 44 项 OK；数据回归 207 项 OK（含新增 7 项题号/来源用例、标签与投影用例） | B 可按维护文档填写 `original_number`；旧记录不填仍合法；R3 兼容矩阵与样例已登记（含 2 条新拒绝样例） | B 的 `docs/maintenance/citation-numbering.md` 仍标「待 A 契约确认」，本报告与 R3 已确认该可选字段，建议 B 更新状态 | Schema 字段可选，回退不迁移旧数据；还原校验与显示逻辑即可 |
| A2-03 | PASS | 已在 `b927475` / `751575a` 实现；本轮核验 | 无新增代码（既有 `xc/exams.py`、`xc/learning/analytics.py`、`xc/learning/browse.py`、`xc/paper_panel.py`） | 完整度与可计分资格独立：`allows_full_exam` 要求 `completeness=complete` 且 `expected_slots` 已知、`observed_slots` 等于预期；节选/未知总数/题位不全禁止开整卷模考；缺题与未登记题位分别显示；未知预期总数或口径不一致时覆盖率返回 `None`，不显示 100% | 固定版本数据回归含 `test_custom_exams`、`test_analytics` 全部通过（`allows_full_exam` 正负表、无题位旧卷兼容、未知总数计数、覆盖率门槛）；桌面原卷浏览缺题摘要断言通过 | 无新增字段；B 只需按现有 `expected_slots`/`observed_slots`/`completeness` 填写 | 完整真实卷的 G5 验收仍待真实资料接入后执行 | 无需回退（本轮未改） |
| 废弃节点协调（关联 A1-04） | PASS（隔离范围） | B `56829fe`；A `66f3de2`、`83ff890` | A 仅改测试断言与联合断言；未改 B 的数据文件 | B：`Q-ORIGINAL-NA-000007` 主考点 `GK-SCI-01-001` → `GK-SCI-01-002`，`revision` 1→2；两节点 `question_ids`、`BOOK-GK-FOUNDATION.yaml` 同步；旧节点保持 `deprecated` 隐藏。A：验证旧 ID 不被自动改写、不设置重定向，导入器仍拒绝新题引用废弃节点 | 联合测试 `INT-PAPER-005`、`INT-OBS-002` 由 FAIL 转为 PASS；`test_rejects_reference_to_deprecated_knowledge`、六模块桌面用例（旧节点不可见）通过 | 原 ID 与旧修订快照保留，不自动批量改挂继任节点；真实旧用户记录/阅读进度不做迁移 | 真实用户库未参与测试（按边界未触碰）；如未来需要重定向需另立契约 | 还原 A 的测试适配即可回退到旧断言（旧断言在 B 修复后会失效） |
| 完整联合测试 | PASS | `83ff890` / `92ab1bc`（干净 worktree `daa51f6...` 之后的 `83ff890`） | 报告 `docs/reports/integration/INT-20261215-101436.{md,json}` | PASS 52 / FAIL 0 / BLOCKED 0 / NOT RUN 0；Qt 真实桌面 4/4 PASS；Xournal++ 真实 5/5 PASS；Vault 快照 `vault-623b01fb5b88`（隔离副本一致）；报告 SHA256：md `2e6046905d4c31672be52c8b805003e6443446756c5846bf17c72a74ee021005`，json `11809d1e4ae55bad79397a24bc5595287718cb500d68e8e22f63949546e3e3f1` | 在固定提交干净工作树运行 `/tmp/xc-qtvenv/Scripts/python.exe scripts/joint_integration_run.py --output-dir ...`，`QT_QPA_PLATFORM=windows`，Xournal++ 真机注入笔画 | A/B 版本分别按路径归属记录：A=`83ff890`（含 `xc/tests/scripts/schemas`），B=`92ab1bc`（`knowledge/questions`） | 无 | 报告回退为删除两个报告文件 |

## 2. G1 契约基线差异与 verify 能力边界（A1-06 / A2-01）

| 契约包 | git_head | 来源数 | 节点 | 公式/规则引用 | 快照摘要 | 包内自洽 | 带当前根 `--root` |
|---|---|---:|---:|---:|---|---|---|
| `g1-d1`（历史） | `516331f` | 3 | 92 | 286 | 无 `snapshots`（未冻来源与摘要） | 通过 | 失败 4 项：历史包未冻结完整来源记录；`schemas`/`taxonomy`/`ids` 与目标根不同 |
| `g1-d1-r2`（历史） | `4ab645e` | 67（旧 3 + 新增 64） | 92 | 286 | ids `c289c152…`、schemas `ba1b2dd8…`、sources `d6204df6…`、taxonomy `46abf84b…` | 通过 | 失败 3 项：`ids`/`schemas`/`taxonomy` 漂移，`sources` 一致 |
| `g1-d1-r3`（本轮新增） | `41bda50` | 67 | 159 | 649 | ids `fc21d3a3…`、schemas `e92e52f2…`、sources `d6204df6…`、taxonomy `bef884fb…` | 通过 | 通过（目标根四类摘要一致、样例在隔离副本校验通过） |

能力边界：
- `verify --package <包>` **只**检查包内 `manifest.files` 的 SHA256、路径越界/未登记文件，属于“包自洽”；
- `verify --package <包> --root <资料根>` 额外比较目标根的 `schemas`（逐文件解析后的值摘要）、`taxonomy`/`sources` 值摘要、`ids` 清单摘要，并在一次性副本运行合法/拒绝样例；属于“当前根兼容检查”，不能把包内自洽当作当前数据根匹配；
- 同一包在不同工作树中文本哈希按 LF 归一化，不因 CRLF 检出产生漂移；
- 批次 `target_hashes` 另行核对目标文件实际字节，不由契约包摘要替代；
- 历史包保留不覆盖：`g1-d1`、`g1-d1-r2` 原样保留，当前基线以新增 `snapshots/contracts/g1-d1-r3/` 冻结。

## 3. A2-02 题号契约确认

- `occurrence` 保留 `slot_key`、`ordinal`、`source_number`、`number_basis`；新增可选字段 `original_number`（官方原卷题号，仅核对原卷后填写；未核对留空或 `null`）。
- 校验：`number_basis=original_number` 时 `source_number` 必须非空且若填写 `original_number` 须与之相等；`number_basis` 为 `source_order`/`unknown` 时 `original_number` 不得等于 `source_number`（错误信息「来源序号不能作为原卷题号」）；旧记录缺少该字段仍合法（含仅 `number_basis=original_number` 无 `original_number` 的历史记录）。
- 展示：原卷/题位/题集/导出使用 `slot_number_label`，来源序号与未核原卷号同时标明；**没有原卷证据时不显示「原卷第 N 题」**。
- 契约样例：R3 `samples/valid/occurrence-present.json` 含 `original_number: null`；新增拒绝样例 `occurrence-source-order-as-original`、`occurrence-original-number-mismatch` 并进入 `expectations.json`。
- 对 B 的确认：`docs/maintenance/citation-numbering.md` 中「`original_number`（待 A 契约确认）」现已确认为可选字段；B 可按需填写，不要求批量改旧 ID 或旧题位。

## 4. 验证记录（固定版本 `83ff890`）

| 验证 | 命令 | 结果 |
|---|---|---|
| 结构校验 | `python scripts/validate.py` | 通过：487 分类 / 159 知识节点 / 134 公式 / 14 方法 / 12 题 |
| 数学测试 | `/tmp/xc-qtvenv/Scripts/python.exe -m unittest discover -s tests/math` | 25 项 OK |
| A1/A2 数据回归 | `... -m unittest tests.data.test_d1_fixture tests.data.test_d1_import_batch tests.data.test_custom_exams tests.data.test_d1_six_modules tests.data.test_d2_export tests.data.test_d2_vault tests.data.test_d1_contract tests.data.test_d2_browse tests.data.test_analytics` | 207 项 OK（589.7 s） |
| 前轮补充定向测试 | `tests.data.test_d1_contract` 48 项 OK；`tests.data.test_d2_browse` 44 项 OK | 通过（提交前工作区同代码） |
| 桌面测试（offscreen） | `QT_QPA_PLATFORM=offscreen ... -m unittest discover -s tests/desktop` | 96 项 OK（skipped=1：原生平台类在非 windows 平台跳过） |
| 真实桌面联合测试 | `... scripts/joint_integration_run.py`（Qt `QT_QPA_PLATFORM=windows` + Xournal++ 1.3.8） | 52/52 PASS；Qt 4/4 PASS；Xournal++ 5/5 PASS；结论 PASS |
| 契约包 | `python scripts/contract_package.py verify --package snapshots/contracts/g1-d1-r3 [--root .]` | 包内完整性通过；目标根快照与样例通过 |
| 依赖一致性 | `/tmp/xc-qtvenv/.../pip check` | No broken requirements found |

## 5. 遗留问题与未验证边界

1. **干净环境安装日志**：本轮发起新建空 venv（`/tmp/xc-qtvenv-a11`）并执行 `pip install -r requirements-desktop.txt`，日志显示已解析 `PySide6==6.8.3`、`shiboken6==6.8.3` 等并开始下载 `PySide6_Essentials` 72.2 MB wheel，但受当前网络/镜像速度限制下载 16 分钟仍未完成，已终止；因此 A1-01 的“干净环境安装日志”以包索引可解析性（`PySide6-WebEngine` 无 6.8.3、`PySide6` 有 6.8.3）+ 既有隔离 venv `/tmp/xc-qtvenv` 的实际安装元数据、导入与 `pip check` 为证据，**未声称完成全新安装**。尝试日志保留于 `/tmp/a11-install.log`（非仓库文件）。
2. **B 侧文档状态**：`docs/maintenance/citation-numbering.md` 仍写「待 A 契约确认」；A 已在 R3 与本报告确认可选字段，建议 B 更新该标注并可按 R3 使用。
3. **真实资料 D4/G4/G5**：私有题库批次不在公开仓库，本轮未执行正式导入、真实用户库操作或 G5 双验收；`B-JINT-002` 的修复数据已由 B 提交，真实卷完整度/计分结论仍待后续批次。
4. **B 持续提交导致摘要漂移**：R3 冻结于 `41bda50`（B 提交 `92ab1bc`）；此后 B 继续提交会改变 `ids`/`taxonomy` 摘要，`verify --root` 将按设计报告差异，需要时由 A 另出 R4；旧包不可覆盖。
5. **废弃节点旧快照**：`GK-SCI-01-001` 保持 `deprecated` 且隐藏，不设置 redirect、不自动把历史快照/旧阅读记录改挂继任节点；新题引用废弃节点仍被导入器拒绝。
6. **真实外部工具**：真实 Qt 与 Xournal++ 操作在合成隔离 fixture 上完成；真实 Obsidian Vault、真实用户数据、Xournal++ 人工手写体验仍属后续 A4/G5 范围。

## 6. 回退方法

- 提交级回退：`41bda50`（Schema/校验/投影/UI/测试）、`eb28c85`（联合路径归属）、`daa51f6`（新增 R3，纯新增目录）、`66f3de2`（桌面断言适配）、`83ff890`（联合断言）均可独立 `git revert`；R3 为新增目录，删除不影响 `g1-d1`、`g1-d1-r2`。
- Schema 变更仅新增可选字段，无数据迁移；若回退校验代码而保留字段，需同时回退 Schema 并清理使用该字段的样例（R3 整体回退即可）。
- 回退不影响 B 数据：本轮 A 只改 `scripts/`、`tests/`、`xc/`、`schemas/`（契约职责）与新增契约快照，未触碰 B 的节点/题库数据；未触碰用户学习数据库。

## 7. 联合测试关键信息（INT-20261215-101436）

- A/B 版本：A=`83ff890f0377969b5ae132093ce3df61c6e89a81`（工作区干净），B=`92ab1bce05a504ac92d047e537bbd6918409af89`（工作区干净）。
- Vault 冻结哈希：`vault-623b01fb5b88` / `623b01fb5b88a71b89ee88353da5ea330e816e7ad8d1cd86e42a2b2a8e2c0e2f`（隔离副本一致：True）；config_sha256 `82806c5c2c85ba136e09a1c528d06bf1bd918c420119429826febd2cd457689a`。
- 52 项全部 PASS；此前 2 项失败（INT-PAPER-005、INT-OBS-002）随 B `56829fe` 修复后通过；另修正 A 侧测试自身两处过时断言（`66f3de2`、`83ff890`）后才达到全绿，未放宽数据校验或修改 B 数据。
