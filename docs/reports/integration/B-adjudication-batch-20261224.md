# 冻结8+ENG-03 裁定建批 K6-ZT-377（2026-12-24）

用户逐题认可裁定（源：PC staging `adjudication-decisions-20261224.filled.json`，9 项全填）。本批只记 ID/计数/处置，不记题面。

## ENG-03
- `VAR-DRAFT-QR-ENG-03` 修正版答案 **A（12 天）**重判通过，作新题记录导入（draft，`questions.jsonl` 1 条，schema 零错误）。
- 工程 variation 组 `VAR-STEP7-QR-ENG`（draft）v1→v2 伴随替换件：成员工程反例 2→3，variation 总量 8→9。importer 拒既有 ID，故 YAML 不声明于 manifest files，A G4 原地替换正式根同名 YAML（version 2）。
- 试测难度/区分度未做，正式资格未定；正式资格仍 3。

## 冻结8四类处置（manifest `adjudication.classes` 机读）
| 类 | 数 | ID |
|---|---:|---|
| 争议冻结 dispute_frozen | 3 | Q-ZT-CNSC-2010-TONGKAO-057（选项3）、Q-ZT-CNSC-2020-XIA-BANNIAN-XIA-052（选项3）、Q-ZT-CN-2009-TONGKAO-068（选项3 双解） |
| 整题剔除 excluded | 1 | Q-ZT-CNSC-2023-TONGKAO-072（选项4，不入学习/发布池） |
| 冻结待核 pending_verification_frozen | 1 | Q-ZT-CNSC-2016-XIA-BANNIAN-XIA-001（选项2，待核原卷及 2016 当时有效法律；核实前不发布不挂链） |
| 维持 partial 不挂链 maintain_partial_no_link | 3 | Q-ZT-CN-2017-DISHIJI-089（选项1）、Q-ZT-CNSC-2008-TONGKAO-063（选项1）、Q-ZT-CNSC-2021-XIA-BANNIAN-XIA-071（选项1，维持答案 A） |

## KPI 口径同步（registry v11）
- 分母 distinct **454 = 已消化 446 + 争议冻结 3 + 剔除 1 + 待核冻结 1 + 维持 partial 3**；待消化 **0**。
- 原「冻结（分母内）8」拆为上四类，不再单列冻结总数；registry v11 逐题 `disposition_377` 已标注，`frozen` 仅争议/待核 4 题为 true。
- 无新 strategy_link，links 维持 **2,873**；strategies/analyses 不变。扩样暂停。

## 交付物
- `batches/K6-ZT-377/manifest.json`（private，单数键 `question`，含机读四类与 KPI）
- `batches/K6-ZT-377/questions.jsonl`（1 条 ENG-03）
- `batches/K6-ZT-377/VAR-STEP7-QR-ENG.yaml`（v2 伴随替换件，schema 零错误）
- `partial455-registry-20261223-v11.json`

A G3 注意：variation YAML 为原地替换件而非 importer 声明文件；question 为 importer 新记录。G4 后 variation 8→9、工程组 2→3，links 不变。
