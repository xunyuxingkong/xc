# B 全量 validation prescan + 反例题目 ID 修正 — K6-ZT-382（2026-12-24）

结论：全量题目引用扫描仅发现 **2 条悬空引用**，均为策略反例中的 slot_map 形式 ID（四川 2009 下半年 `TONGKAO-XIA`），已建成伴随修正批（files={}，非 importer 记录）改正式 ID `XIA-BANNIAN-XIA`。schema 全量 26,884 个对象零错误；381 prescan 的 95+81 类目除已解释的 published 标注放行假阳性与 381 已修两类外全零；381 留下的未覆盖类目（反例/变式题目存在性与模块、demo 参数、schema）本批全部关闭。预期 382 G4 后 validate 零错误。published 18 / 保留 3 零触碰，正式资格 3、links 2,873 不变。本报告不含题干/解析正文。

- manifest：`batches/K6-ZT-382/manifest.json`，10,040 B，SHA256 `b1d3746fa80e8c3cf9eea18db5e305fd19dfe428001b7480f8f52075f7586e7f`
- format `xc-staging-batch-v1` / distribution `private` / contract_baseline `G1-D1-R7` / files={}（378–381 伴随件口径）
- 伴随件 2 个：`knowledge/learning/strategies/STR-K6ZT197-LR.yaml`、`STR-K6ZT198-GK.yaml`
- 规则基准：PC 现行 `D:\文档\xingce\scripts\validation.py` + `learning_validation.py` + `catalog.py`（2026-12-24 拉取）；正式根为 381 G4 后状态。378（asset 去重）/379（analyses 去重）/380（节点反向引用）/381（source_ref + 变式 original）prescan 在文件未变范围内复用，其未覆盖类目本批关闭。

## 1. 悬空清单全量（2 条）与修正

| 文件 | 字段 | 旧 ID（slot_map） | 新 ID（正式） |
|---|---|---|---|
| STR-K6ZT197-LR.yaml | counterexamples[0].question_id | Q-ZT-CNSC-2009-TONGKAO-XIA-053 | Q-ZT-CNSC-2009-XIA-BANNIAN-XIA-053 |
| STR-K6ZT198-GK.yaml | counterexamples[7].question_id | Q-ZT-CNSC-2009-TONGKAO-XIA-079 | Q-ZT-CNSC-2009-XIA-BANNIAN-XIA-079 |

两正式目标均在 7,593 题正式 ID 集中、均为 draft、不在 published 18 / 保留 3 内。字节级修正：每文件仅替换该 ID token 一处（diff 各 1 行），其余字节不变，不升 version（ID 引用更正、策略语义不变，沿 377/381 伴随件先例）。

不改的同形字符串：节点 frontmatter 中 `SRC-ZT-CNSC-2009-TONGKAO-XIA`（4 处）与 `SRC-ZT-CNSC-2015-UNKNOWN`（6 处）是 `knowledge/sources.yaml` 已登记的 canonical 来源 ID——题目 ID 形式与来源 ID 形式本就不同（2009下题目 XIA-BANNIAN-XIA / 来源 TONGKAO-XIA；2015选调题目 XUANDIAO / 来源 UNKNOWN），validation 的 sources() 查注册表存在性、通过。`STAGE-PAPER-*` 仅出现在 source_locators note 文本中，非引用字段。

## 2. 题目引用全量扫描（对正式 ID 集 7,593）

正式题目：42 文件（imported 37 + original 4 + unverified 1），7,593 条唯一 ID，published 18 / draft 7,575。

| 引用面 | 引用数 | distinct | 悬空 | slot_map/畸形 |
|---|---:|---:|---:|---:|
| strategies counterexamples[].question_id | 846 | 796 | **2**（上表） | 2 |
| variations members kind=question | 21 | 21 | 0 | 0（模块一致 21/21） |
| curricula/comparisons/demos 题目引用 | 0 | 0 | 0 | 0 |
| learning 散文/注释 raw-text token | 0 | — | — | — |
| knowledge frontmatter question_ids | 9,375 | 7,325 | 0（380 已验存在+双向） | 0 |
| analyses question_id | 6,882 | 2,290 | 0 | 0 |
| strategy_links question_id | 2,873 | 2,560 | 0 | 0 |
| group/paper/occurrence 题目引用 | 381 prescan | — | 0 | 0 |

knowledge question_ids 构成：Q-ZT 9,354 + VAR-DRAFT 9 + Q-ORIGINAL/Q-UNVERIFIED 12（12 条逐一在正式 ID 集中）；节点内重复 0；frontmatter 其他字段无题目 token。learning 引用 published 题仅 STR-K6ZT040-VR 反例 2 条（ID 有效、本批不改）；保留 3 的 ID 不出现在任何 learning 声明中（仅 ID 集成员核对，未开题面）。

## 3. Schema 全量 prescan（零错误）

Draft202012Validator + FormatChecker，PC 正式根 schemas：

| 面 | 文件 | 对象 | 错误 |
|---|---:|---:|---:|
| record jsonl（question/material/group/paper/profile/asset/occurrence/analysis/strategy_link） | 597 | 26,452 | 0 |
| learning yaml（strategy 168/variation 15/curriculum 6/comparison 3/demo 5） | 197 | 197 | 0 |
| knowledge 节点 frontmatter | 167 | 167 | 0 |
| taxonomy.yaml（6 模块/45 类/103 模型/344 叶） | 1 | 1 | 0 |
| sources.yaml 条目 | 1 | 67 | 0 |
| 合计 | — | **26,884** | **0** |

附带结构检查全零：learning id==文件名 197/197、owner id 重复 0、反例 id 重复 0（846 唯一）、variation original 成员 15/15 恰一；节点 id 重复 0、id≠stem 0；methods 14/14 id==stem；sources id 重复 0；redirects 0 条。节点文件盘点：六模块目录下 .md 共 167 且全为节点名形式、其他 .md 0；167+14 methods=181，+2 根目录 md +1 Templates md=184，与 380 的 181/184 计数对账一致。

## 4. Validation 规则类目总表

- 381 引用完整性 95 类：全零，仅 published 未核实来源 18×3——PC 现行 validation.py 五口径允许标注过的整理版/回忆版来源（`labeled_unverified_text` + allow_labeled），为假阳性；381 后文件未变（除 source_ref 修正）。
- 381 其他规则 81 类：全零，仅 strategy_published_node_not_published 1、strategy_published_source_empty 1、analysis_published_source_unverified 18（同一标注放行/draft 节点放行假阳性），及 analysis_source_ref_not_in_sources 78、variation_no_original_member 3（381 已修并 G4）。
- 本批关闭 381 未覆盖类目：strategy 反例题目存在性（846 查、2 悬空已修→0）、variation 题目成员存在性 0 / 模块不一致 0、demo `check_parameters` 5/5 通过（PC demo_registry.py 实跑）、全部 schema 0、节点文件盘点对账。
- 预期 382 G4 后 validate 错误 **0**，索引可刷新、published 18 进索引。

残余 PC 侧确认项（B 侧无法廉价全量、且无任何出错证据，A G4 validate 权威确认）：asset 图片 sha256 全量 869（存在/大小 869/869 已列、sha 抽检 13/13）；knowledge/assets 与 learning 声明的 symlink/大小检查（upload 副本不可检）。若 382 后 validate 仍报错，只可能落在这两类或拉取后 validation.py 又有 A 侧规则变更；B 内容类目已全零。

## 5. 伴随件前后对照

| 文件 | bytes 前→后 | sha256 前（前12） | sha256 后（前12） | 替换 |
|---|---:|---|---|---:|
| knowledge/learning/strategies/STR-K6ZT197-LR.yaml | 3,086→3,090 | `bec5e2f4cfd2` | `4a2233c4aa34` | 1 |
| knowledge/learning/strategies/STR-K6ZT198-GK.yaml | 3,447→3,451 | `08674ad70d3e` | `3f476a82e648` | 1 |

## 6. G4 落法

1. 备份正式根 `D:\文档\xc-data-root` 中 2 个目标策略文件到 staging 备份目录，可回滚。
2. 以本批 2 个伴随件按相同正式根相对路径字节原地替换；回拉 sha256/bytes 与 manifest `companion_files` 的 after_* 逐一比对。
3. 全量 validate + 重建索引；验收：Invalid catalogue 零、published 18 进索引、保留 3 零曝光、eligibility 仍 3、links 2,873 不变。
4. 不走 importer（其先校验现行根，会因本批要修的悬空反例 ID 而失败）；回滚 = 还原备份。不发布、扩样暂停、366 不导入。
