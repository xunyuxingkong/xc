# 资料分析年均/间隔增长率节点与证据（2026-12-22，Agent B）

只记 ID/计数/条件，无题干/选项/答案。未写 PC；批次 staging 待回写，G4 待授权/A 执行。

## 枚举（28 批 slot_map 2,960 槽位 + 无 slot_map 旧批去重）

- 当前去重池 60：DA-RATE-01-001 = 53（一般 47 + 年均 2 + 间隔 4），DA-RATE-01-002 = 7（混合）。
- 全 slot_map 标签搜「年均/间隔/隔年」命中 14：年均增长率 2、间隔增长率 4（-001 内）+ 1（DA-AVG 标签内）、间隔基期 1、年均增长量 6；隔年 0。
- DA 全池 442 槽位扫描，非 RATE 且标签含「增长率」仅 3 题，已全部逐题核。候选共逐题核 16 题。

## 逐题判定

- 真年均 2：Q-ZT-CNSC-2022-TONGKAO-098（n=3）、Q-ZT-CN-2023-FUSHENGJI-124（n=5）；均 (1+r)^n=Vt/V0、同 n 只比 Vt/V0。
- 真间隔主型 4：Q-ZT-CNSC-2024-TONGKAO-086（直接 r1+r2+r1·r2）、-091/-094（两年平均反推上年）、Q-ZT-CN-2023-FUSHENGJI-131（已知间隔率反推）。
- 间隔复合子步 2（池外漏检，不迁主节点）：Q-ZT-CNSC-2020-TONGKAO-097（平均数增长率+分子分母各做间隔）、Q-ZT-CNSC-2020-XIA-BANNIAN-XIA-086（间隔基期）；作 related/复合证据。
- 年均增长量 6（算术 (Vt−V0)/n，非增长率，不计入年均节点）：含 Q-ZT-CN-2024-FUSHENGJI-131 与 Q-ZT-CN-2024-DISHIJI-116 同题组。
- 单期平均数增长率 2：Q-ZT-CN-2025-FUSHENGJI-134、Q-ZT-CNSC-2021-XIA-BANNIAN-XIA-091。

## 节点（draft，source_refs 空不编造）

- `DA-RATE-01-003` 年均增长率、`DA-RATE-01-004` 间隔增长率，格式同 DA-RATE-01-002（knowledge/data_analysis/DA-RATE/DA-RATE-01/），frontmatter schema 校验 0 错误。待父级回写 PC knowledge/ 并同步 taxonomy（A 机械项）。

## 批次 K6-ZT-046

- manifest SHA256 前缀 `7311ac6b…`，format=xc-staging-batch-v1 / distribution=private。
- question_revisions 6（revision 1→2）：年均 2 迁 -003、间隔 4 迁 -004，旧 -001 降 related 保留回退，原 related 保留。
- 策略 2：STR-K6ZT046-DA-ANN「年均增长率同年数比末初比」、STR-K6ZT046-DA-INT「间隔增长率两期复合与反推」。
- strategy_links 9：preferred 4（年均 1 + 间隔 3）、rejected 5（年均增长量 3 + 单期平均数 2）。
- schema 校验：question 6/6、strategy 2/2、strategy_link 9/9、knowledge 节点 2/2 全 PASS（clone schemas）。

## 分区（13 条，family-partition-da-annual-interval-entries.json，未并入 PC 主分区）

- 年均：teaching 1 / counterexample 3 / reserved 1（Q-ZT-CN-2023-FUSHENGJI-124，未挂链、学习者未曝光、B 已逐题核）。
- 间隔：teaching 1 / training 4（含复合子步 2）/ counterexample 2 / reserved 1（Q-ZT-CNSC-2024-TONGKAO-094，未挂链）。

## 缺口

- 年均真题仅 2、间隔主型仅 4，保留各 1，复测覆盖薄，补候选须等新卷或未导入卷逐题核，不充数。
- 正式独立选法资格仍 0；variation 未建；节点典型例题/来源待补。
- 导入后预期：-001 池 53→47，-003=2，-004=4；strategies +2、links +9，以 A G4 核数为准。
