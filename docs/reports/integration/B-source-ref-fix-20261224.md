# B source_ref 修正 + 变式 original 修正 — K6-ZT-381（2026-12-24）

结论：真阻塞两类已建成伴随修正批（files={}，非 importer 记录）：① 78 条 draft 解析 `source_ref` 由导入批次号更正为试卷 canonical `SRC-ZT-*`；② 3 个 `VAR-STEP7-*` 变式组节点成员 `relation: variant→original` 并升 version。published 18 / 保留 3 零触碰，不登记任何新来源、不翻任何 `verified`，正式资格 3 不变。本报告不含题干/解析正文。

- manifest：`batches/K6-ZT-381/manifest.json`，60,208 B，SHA256 `8d3af2c2c9778481f834f050eeff717d367b5dd237b4a07caec964b909967252`
- format `xc-staging-batch-v1` / distribution `private` / contract_baseline `G1-D1-R7` / files={}（378/379/380 伴随件口径）
- 伴随件 9 个，按正式根相对路径存放：`questions/analyses/K6-ZT-{071,083,085,091,093,095}.jsonl` ×6 + `knowledge/learning/variations/VAR-STEP7-{DA-RATE,QR-ENG,VR-SEN}.yaml` ×3
- counts：source_ref 替换 78（旧值 26 种→新值 26 种，draft 78；source_analysis 62 + own_analysis 16；涉及题目 62），变式检查 15、修正 3，links_added 0，eligibility 3

## 1. 未登记 source_ref 全量清单（26 值 → canonical）

判定：26 个未登记值全部是试卷导入批次号（K6-ZT-008、K6-ZT-013..037），不是书目来源，**一个都不登记**；逐条更正为该题所属试卷的 canonical `SRC-ZT-*`（已在 67 条来源注册表中），也不置 null。证据：每值与恰一张试卷 1:1 对应、反向亦 1:1（78 refs / 62 题全验）；62 条 source_analysis 的同题 OWN/FAST 在 54 题为 null，而 K6-ZT-095 的 8 道 GEO 题三解同带批次号，与该文件另 4 题三解同带已登记试卷 SRC 的惯例一致，故 78 条全更正为 canonical；全库已登记惯例为 2,232 source_analysis + 1,132 own_analysis 带 SRC-ZT-*、3,440 own_analysis 为 null、source_analysis 为 null 者 0。

| 旧值（批次号） | 条数 | canonical source_ref | 所在解析文件 | origin |
|---|---:|---|---|---|
| K6-ZT-008 | 3 | SRC-ZT-CN-2012-TONGKAO | K6-ZT-085.jsonl, K6-ZT-093.jsonl | source_analysis 3 |
| K6-ZT-013 | 5 | SRC-ZT-CNSC-2020-TONGKAO | K6-ZT-085.jsonl, K6-ZT-093.jsonl, K6-ZT-095.jsonl | own_analysis 2, source_analysis 3 |
| K6-ZT-014 | 6 | SRC-ZT-CNSC-2021-TONGKAO | K6-ZT-085.jsonl, K6-ZT-091.jsonl, K6-ZT-095.jsonl | own_analysis 2, source_analysis 4 |
| K6-ZT-015 | 3 | SRC-ZT-CNSC-2022-TONGKAO | K6-ZT-085.jsonl, K6-ZT-091.jsonl, K6-ZT-093.jsonl | source_analysis 3 |
| K6-ZT-016 | 5 | SRC-ZT-CNSC-2023-TONGKAO | K6-ZT-071.jsonl, K6-ZT-085.jsonl, K6-ZT-091.jsonl, K6-ZT-093.jsonl | source_analysis 5 |
| K6-ZT-017 | 5 | SRC-ZT-CNSC-2024-TONGKAO | K6-ZT-091.jsonl, K6-ZT-095.jsonl | own_analysis 2, source_analysis 3 |
| K6-ZT-018 | 3 | SRC-ZT-CN-2021-FUSHENGJI | K6-ZT-085.jsonl, K6-ZT-091.jsonl, K6-ZT-093.jsonl | source_analysis 3 |
| K6-ZT-019 | 4 | SRC-ZT-CN-2022-FUSHENGJI | K6-ZT-071.jsonl, K6-ZT-085.jsonl, K6-ZT-091.jsonl, K6-ZT-093.jsonl | source_analysis 4 |
| K6-ZT-020 | 5 | SRC-ZT-CN-2023-FUSHENGJI | K6-ZT-085.jsonl, K6-ZT-093.jsonl, K6-ZT-095.jsonl | own_analysis 2, source_analysis 3 |
| K6-ZT-021 | 1 | SRC-ZT-CN-2024-FUSHENGJI | K6-ZT-093.jsonl | source_analysis 1 |
| K6-ZT-022 | 1 | SRC-ZT-CN-2025-FUSHENGJI | K6-ZT-091.jsonl | source_analysis 1 |
| K6-ZT-023 | 1 | SRC-ZT-CN-2021-DISHIJI | K6-ZT-071.jsonl | source_analysis 1 |
| K6-ZT-024 | 2 | SRC-ZT-CN-2022-DISHIJI | K6-ZT-085.jsonl, K6-ZT-093.jsonl | source_analysis 2 |
| K6-ZT-025 | 4 | SRC-ZT-CN-2023-DISHIJI | K6-ZT-085.jsonl, K6-ZT-095.jsonl | own_analysis 2, source_analysis 2 |
| K6-ZT-026 | 2 | SRC-ZT-CN-2024-DISHIJI | K6-ZT-083.jsonl, K6-ZT-093.jsonl | source_analysis 2 |
| K6-ZT-027 | 4 | SRC-ZT-CN-2025-DISHIJI | K6-ZT-093.jsonl, K6-ZT-095.jsonl | own_analysis 2, source_analysis 2 |
| K6-ZT-028 | 1 | SRC-ZT-CNSC-2015-TONGKAO | K6-ZT-093.jsonl | source_analysis 1 |
| K6-ZT-029 | 2 | SRC-ZT-CNSC-2016-TONGKAO | K6-ZT-071.jsonl, K6-ZT-093.jsonl | source_analysis 2 |
| K6-ZT-030 | 7 | SRC-ZT-CNSC-2017-TONGKAO | K6-ZT-083.jsonl, K6-ZT-085.jsonl, K6-ZT-093.jsonl, K6-ZT-095.jsonl | own_analysis 2, source_analysis 5 |
| K6-ZT-031 | 1 | SRC-ZT-CNSC-2018-TONGKAO | K6-ZT-091.jsonl | source_analysis 1 |
| K6-ZT-032 | 3 | SRC-ZT-CNSC-2019-TONGKAO | K6-ZT-083.jsonl, K6-ZT-085.jsonl, K6-ZT-093.jsonl | source_analysis 3 |
| K6-ZT-033 | 1 | SRC-ZT-CNSC-2018-XIA-BANNIAN-XIA | K6-ZT-091.jsonl | source_analysis 1 |
| K6-ZT-034 | 5 | SRC-ZT-CNSC-2019-XIA-BANNIAN-XIA | K6-ZT-083.jsonl, K6-ZT-085.jsonl, K6-ZT-095.jsonl | own_analysis 2, source_analysis 3 |
| K6-ZT-035 | 2 | SRC-ZT-CNSC-2020-XIA-BANNIAN-XIA | K6-ZT-085.jsonl, K6-ZT-091.jsonl | source_analysis 2 |
| K6-ZT-036 | 1 | SRC-ZT-CNSC-2021-XIA-BANNIAN-XIA | K6-ZT-091.jsonl | source_analysis 1 |
| K6-ZT-037 | 1 | SRC-ZT-CNSC-2022-XIA-BANNIAN-XIA | K6-ZT-091.jsonl | source_analysis 1 |

合计 26 值 / 78 条，全部 draft。逐条 id/old/new 清单在 manifest `replacements`（78 条，含 file/question_id/status/origin）。字节级修正：仅替换精确模式 `"source_ref": "K6-ZT-0xx"`（K6-ZT-071.jsonl 为无空格变体 `"source_ref":"…"`，按原样保留间距），行序不变；解析前后逐行比对确认每条变更行仅 source_ref 值不同、其余字段深等。

## 2. ANA-QR-SUM-01-SRC 证据（样例）

- 记录：`ANA-QR-SUM-01-SRC`，题目 `Q-ZT-CNSC-2016-TONGKAO-047`，文件 `questions/analyses/K6-ZT-071.jsonl`，现 `source_ref=K6-ZT-029`，status=draft，origin=source_analysis → 更正为 `SRC-ZT-CNSC-2016-TONGKAO`，不登记 K6-ZT-029。
- B-qr-sumdiff-analyses-20261222.md: batch K6-ZT-071, 01=Q-ZT-CNSC-2016-TONGKAO-047, ANA-QR-SUM-01..06-{SRC,OWN,FAST}
- S1-deepening-20261218.md: Q-ZT-CNSC-2016-TONGKAO-047 listed under batch K6-ZT-029; likewise 02/051 under K6-ZT-016, 03/063 under K6-ZT-019, 04/063 under K6-ZT-023 — exactly the four K6 values used in K6-ZT-071.jsonl
- PC staging D:\文档\xc-private-content\staging\batches\K6-ZT-029\manifest.json: batch_id K6-ZT-029, 2016 Sichuan tongkao paper import batch; papers.jsonl PAPER-ZT-CNSC-2016-TONGKAO source_refs=[SRC-ZT-CNSC-2016-TONGKAO]
- Same file siblings: ANA-QR-SUM-05-SRC (Q-ZT-CNSC-2023-TONGKAO-046, also ex-K6-ZT-016) and ANA-QR-SUM-06-SRC (Q-ZT-CNSC-2016-TONGKAO-050, also ex-K6-ZT-029) already use SRC-ZT-CNSC-2023-TONGKAO / SRC-ZT-CNSC-2016-TONGKAO
- Registry contains SRC-ZT-CNSC-2016-TONGKAO; no K6-ZT-* id is registered

## 3. 变式组无 original 成员修正（B 语义判定）

检查全部 15 个变式文件。另 12 个（VAR-K6ZT004-* ×6、VAR-K6ZT009-* ×6）模式一致：question 成员 `relation: original`（真题原型，note 明示「真题原型」）+ node 成员 `relation: variant`（note：原型的规则/方法沉淀于该节点，变式围绕其边界设计）。
3 个 VAR-STEP7-* 则不同：`origin: original` 的自编反例组，没有真题原型；3 个 question 成员均为 `relation: counterexample`（用户逐题审核通过的自编反例），把任一反例改称 original 会 falsify 其审核身份，也不新造题目成员。node 成员是这组反例围绕其失效条件与换法设计的**基准概念**，即该组的原始锚点。故判定：node 成员 `variant→original`，version +1（377 伴随件先例：YAML 差异仅 members/changed_conditions/version），note 与其余字节不变；逐行 diff 确认每文件恰改 2 行（relation、version）。

| 变式组 | 节点成员（基准概念） | relation | version | counterexample 成员（不变） |
|---|---|---|---|---|
| VAR-STEP7-DA-RATE | DA-RATE-01-001 | variant→original | 1→2 | VAR-DRAFT-DA-RATE-01, VAR-DRAFT-DA-RATE-02, VAR-DRAFT-DA-RATE-03 |
| VAR-STEP7-QR-ENG | QR-ENG-01-002 | variant→original | 2→3 | VAR-DRAFT-QR-ENG-01, VAR-DRAFT-QR-ENG-02, VAR-DRAFT-QR-ENG-03 |
| VAR-STEP7-VR-SEN | VR-SEN-02-002 | variant→original | 1→2 | VAR-DRAFT-VR-SEN-01, VAR-DRAFT-VR-SEN-02, VAR-DRAFT-VR-SEN-03 |

## 4. Prescan 汇总（含零类目与 published 假阳性）

### 4.1 source_ref prescan
- 注册表 `knowledge/sources.yaml` 67 条（verified=true 者 0）；解析 165 文件 / 6,882 条（draft 6,828 + published 54；source_analysis 2,294 + own_analysis 4,588），source_ref 非 null 3,442、null 3,440，非 null distinct 90 = 已登记已用 64 + 未登记 26；已登记未用 3（SRC-QR-GAOZHAO-2025、SRC-QR-PS-NOTES、SRC-BIPM-SI-BASE）。策略 168 / 变式 15 的 source_refs 合计均为 0；comparisons 3、curricula 6、demos 5 无 source_ref 字段。
- 未登记 26 值 / 78 refs（draft 78；source_analysis 62 + own_analysis 16），即第 1 节全量清单。

### 4.2 引用完整性 prescan（validation.py _references 口径）
- 记录量：question 7,593、material 265、group 265、paper 65、profile 65、occurrence 7,575、asset 869、strategy_link 2,873、analysis 6,882；ID 唯一性各型全等（question 7,593 等）；published question 18。引用量抽样：question.node_refs 9,375、question.source_refs 7,572、occurrence.source_refs 7,575、link.strategy_refs 2,873、asset 记录/清单 869/869。
- 零类目 92/95 类（按前缀：analysis 3, asset 6, duplicate_id 9, group 5, link 6, material 3, occurrence 21, paper 13, parse_error 1, profile 2, question 23），全量类目名清单在 manifest `prescan.referential.zero_categories`。即：解析错误 0、各型重复 ID 0、题目选项/答案/挂载/方法/材料/试卷/素材/题组/来源缺失 0、material/group/occurrence/paper/profile 各引用缺失与不一致 0、analysis 题目缺失/修订超前/解法键重复 0、link 缺失/重复/未验证可用 0、asset 路径/后缀/缺失/超限/孤儿/sha 抽检不一致 0。
- 非零仅 3 类 ×18 = 54：{'question.published_unverified_exam_info': 18, 'question.published_nonoriginal_unverified': 18, 'question.source_published_unverified': 18}，为同一批 published 18 题，属假阳性（见 4.4）。

### 4.3 其他校验规则 prescan
- 分母：taxonomy 6 模块/45 类/103 模型/344 叶（draft 160、candidate 177、verified 6、deprecated 1），节点文件 167，methods 14、formulas 138、rules 562、sources 67（verified 0）、strategies 168、variations 15（成员 question 21 + node 15）、curricula 6、comparisons 3、demos 5、解析 165 文件/6,882 条。
- 零类目 76/81 类，全量清单在 manifest `prescan.validation_rules.zero_categories`（taxonomy/节点文件与挂载、node 引用/来源、method、redirect、strategy/variation/curriculum/comparison/demo 引用与模块、analysis 重复/缺来源/reference 宇宙、全局重复 ID、解析/缺字段等均为 0）。
- 非零 {'strategy_published_node_not_published': 1, 'strategy_published_source_empty': 1, 'variation_no_original_member': 3, 'analysis_source_ref_not_in_sources': 78, 'analysis_published_source_unverified': 18}：真阻塞 = analysis_source_ref_not_in_sources 78（第 1 节）+ variation_no_original_member 3（第 3 节）；其余 1+1+18 为假阳性（见 4.4）。

### 4.4 published 未核实来源 = 假阳性（五口径标注放行）
Prescan 按「published 须 verified=true 来源」的严格口径报错；PC 现行 validation.py 五口径允许**标注过的**未核实来源：`labeled_unverified_text` 匹配「整理版/整理版本/回忆版/未认证/非官方」（题目 source.reference 或来源 title/publisher/reference/license）；题目考试信息与非原创两条错误仅在未标注时触发；question/analysis 的 source_ref 走 `sources(..., allow_labeled=True)`，strategy 另加 `allow_empty=True`；published 策略的节点检查仅对 deprecated 节点报错，draft 节点明示放行。故引用 prescan 的 18+18+18（同一 published 18 题）与规则 prescan 的 analysis_published_source_unverified 18、strategy_published_node_not_published 1、strategy_published_source_empty 1 均为假阳性。处置：**不触 published 18 / 保留 3，不翻任何 verified**（67 条来源 verified=false 保持原样；A clone 的 verified-source 结论在现行口径下不成立）。正式资格 eligibility 仍为 3。

## 5. 伴随件前后对照（全量 sha 在 manifest companion_files）

| 文件 | 行/成员 | 替换 | bytes 前→后 | sha256 前（前12） | sha256 后（前12） |
|---|---:|---:|---|---|---|
| questions/analyses/K6-ZT-071.jsonl | 18→18 | 4 | 32,388→32,446 | `fe07291d23cc` | `657daca3fe58` |
| questions/analyses/K6-ZT-083.jsonl | 33→33 | 5 | 46,495→46,576 | `e02fd044805c` | `3526fc245199` |
| questions/analyses/K6-ZT-085.jsonl | 45→45 | 15 | 63,062→63,295 | `4adc74ecb8e7` | `3cea90917292` |
| questions/analyses/K6-ZT-091.jsonl | 45→45 | 15 | 71,729→71,986 | `272d5aec53bf` | `ef909fc5f148` |
| questions/analyses/K6-ZT-093.jsonl | 45→45 | 15 | 60,162→60,379 | `963159adc4b5` | `f08283389eb7` |
| questions/analyses/K6-ZT-095.jsonl | 36→36 | 24 | 56,515→56,887 | `2aec3908c724` | `7df02e0e124f` |
| knowledge/learning/variations/VAR-STEP7-DA-RATE.yaml | 4→4 | 1 | 1,087→1,088 | `a8d7e8354c12` | `e36102a56065` |
| knowledge/learning/variations/VAR-STEP7-QR-ENG.yaml | 4→4 | 1 | 1,215→1,216 | `128612417a9a` | `010b6e71e7d2` |
| knowledge/learning/variations/VAR-STEP7-VR-SEN.yaml | 4→4 | 1 | 1,211→1,212 | `d6d37df612e9` | `a88804c4f30b` |

6 个解析文件全部记录均为 draft（18+33+45+45+45+36=222 行），替换 4+5+15+15+15+24=78；78 条的 question_id 与 published 18 / 保留 3 交集为空（ID 级核对，未打开保留题题面）。

## 6. G4 落法

1. 备份正式根 `D:\文档\xc-data-root` 中 9 个目标文件（6 解析 + 3 变式）到 staging 备份目录，可回滚。
2. 以本批 9 个伴随件按相同正式根相对路径字节原地替换；回拉 sha256/bytes 与 manifest `companion_files` 的 after_* 逐一比对。
3. 全量 validate + 重建索引；验收：analysis source_ref 悬空 78→0、variation_no_original_member 3→0、published 18 进索引、保留 3 零曝光、eligibility 仍 3、links 总量不变。
4. 不走 importer（其先校验现行根，会因本批要修的悬空 source_ref / 无 original 成员而失败）；回滚 = 还原备份。不发布、扩样暂停、366 不导入。
