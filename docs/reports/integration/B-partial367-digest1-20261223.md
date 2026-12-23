# Partial 消化第一批（Agent B，2026-12-23，K6-ZT-367）

扩样暂停，消化不算扩样新族：不建新策略/新族，只用已建策略挂链或降格登记。
只记 ID/批次/成因/处置/排除数，无题干/选项/答案。逐题只读题面核机制，不改答案语义。
全部 draft，正式独立选法资格仍 0；已曝光题永不计未见资格、不得回填 reserved。

## 选批与判定规则

- 分母：P0 注册表 distinct **454**（455 批次记录，1 题跨批重复只计一次）。
  冻结 15 题全排除，其中分母内冻结 4 题、分母外 11 题（非 partial，不入三态分母）。
- 第一批 45 题：A 双机制 18（247 分述 11 + 260 成语 7）+ C 子型未建 23
  （227 比喻 5 + 228 近义 6 + 229 反义 2 + 233 语法 7 + 234 拆分 3）+ F 标签错位 4
  （275 必要条件 3 + 196 图形间 1）。
- dual-link 判定：两机制均已建策略、双侧各排除 ≥1 项、撤任一侧不唯一、先行→收尾序可写明、
  第二机制非知识事实本身；先行链 role=preferred、收尾链 role=alternative，
  只计一次训练量，次链不作独立选法证据。
- 单链：核查后一侧独决/归入已有子型，另一侧仅冗余验证，不冒充 dual。
- 降格：F 标签错位挂 rejected 标注 + taxonomy 迁移候选登记；第二维无已建策略承接者
  无链降格登记边界例，不挂链、不作选法证据。以「已登记+表述已降格」计消化，不以挂链数计。

## 处置结果（45 题）

- dual-link **24 题 / 48 链**；单链归入已有子型/一侧独决 **11 题 / 11 链**；
  降格 **6 题**（rejected 标注 4 + 无链登记 2）；
  既有挂链确认 **4 题**（268 语义序列策略此前已 preferred 挂链，P0 注册表未计，
  本批确认消化、不重复挂链）。
- 新链接 **63 条**：preferred 35 / alternative 24 / rejected 4，solution_key 全 null，
  question_revision 全 1，正式 ID 口径，无 slot_map ID 残留。
- 批次 `batches/K6-ZT-367/`：manifest.json 1,265 B SHA256 `01dbd440…`，
  format=xc-staging-batch-v1、distribution=private、files 单数键 strategy_link；
  strategy_links.jsonl 41,260 B SHA256 `5f15e88f…`。

## KPI 三态对账（distinct 454 = 已消化 + 待消化 + 冻结）

| 时点 | 已消化（挂链/降格） | 待消化 | 冻结（分母内） | 合计 |
|---|---:|---:|---:|---:|
| 第一批前（修正口径） | 4 | 446 | 4 | 454 |
| 第一批后 | **45** | **405** | **4** | **454** |

注：第一批前 4 题为 268 既有 preferred 挂链，P0 未计（P0 口径为 0/450/4）；
本批新处置 41 题 + 既有确认 4 题 = 已消化 45。冻结总数 15 题全未动，
其中 11 题在分母外。注册表更新：`partial455-registry-20261223-v2.json`（原 P0 文件未改）。

## 逐题处置

| question_id | 原批 | 成因 | 处置 | 策略 | 双侧排除数 |
|---|---|---|---|---|---|
| Q-ZT-CN-2024-DISHIJI-071 | K6-ZT-196 | F标签错位 | downgrade-rejected | STR-K6ZT196-LR | — |
| Q-ZT-CN-2013-TONGKAO-105 | K6-ZT-227 | C子型未建? | downgrade-nolink | — | — |
| Q-ZT-CNSC-2015-TONGKAO-073 | K6-ZT-227 | C子型未建 | dual-link | STR-K6ZT227-LR+STR-K6ZT042-LR | 2/1 |
| Q-ZT-CNSC-2017-TONGKAO-074 | K6-ZT-227 | C子型未建 | dual-link | STR-K6ZT227-LR+STR-K6ZT042-LR | 1/2 |
| Q-ZT-CNSC-2019-XIA-BANNIAN-XIA-073 | K6-ZT-227 | C子型未建 | dual-link | STR-K6ZT227-LR+STR-K6ZT042-LR | 1/2 |
| Q-ZT-CNSC-2026-TONGKAO-074 | K6-ZT-227 | C子型未建 | single-link | STR-K6ZT227-LR | 3 |
| Q-ZT-CN-2024-DISHIJI-096 | K6-ZT-228 | C子型未建 | single-link | STR-K6ZT228-LR | 3 |
| Q-ZT-CNSC-2008-TONGKAO-078 | K6-ZT-228 | C子型未建 | dual-link | STR-K6ZT228-LR+STR-K6ZT149-VR | 2/1 |
| Q-ZT-CNSC-2017-DINGXIANG-XIANGZHEN-071 | K6-ZT-228 | C子型未建 | single-link | STR-K6ZT228-LR | 3 |
| Q-ZT-CNSC-2009-XIA-BANNIAN-XIA-071 | K6-ZT-228 | C子型未建 | already-linked-268 | STR-K6ZT268-LR | — |
| Q-ZT-CN-2017-DISHIJI-093 | K6-ZT-228 | C子型未建 | already-linked-268 | STR-K6ZT268-LR | — |
| Q-ZT-CN-2025-DISHIJI-096 | K6-ZT-228 | C子型未建 | already-linked-268 | STR-K6ZT268-LR | — |
| Q-ZT-CN-2020-DISHIJI-094 | K6-ZT-229 | C子型未建 | dual-link | STR-K6ZT229-LR+STR-K6ZT234-LR | 2/1 |
| Q-ZT-CN-2016-DISHIJI-096 | K6-ZT-229 | C子型未建 | already-linked-268 | STR-K6ZT268-LR | — |
| Q-ZT-CN-2017-DISHIJI-098 | K6-ZT-233 | C子型未建 | dual-link | STR-K6ZT233-LR+STR-K6ZT285-LR | 2/1 |
| Q-ZT-CN-2023-FUSHENGJI-096 | K6-ZT-233 | C子型未建 | single-link | STR-K6ZT233-LR | 3 |
| Q-ZT-CNSC-2010-TONGKAO-073 | K6-ZT-233 | C子型未建 | single-link | STR-K6ZT234-LR | 3 |
| Q-ZT-CNSC-2010-TONGKAO-076 | K6-ZT-233 | C子型未建 | dual-link | STR-K6ZT233-LR+STR-K6ZT285-LR | 1/2 |
| Q-ZT-CNSC-2015-XUANDIAO-071 | K6-ZT-233 | C子型未建 | downgrade-nolink | — | — |
| Q-ZT-CNSC-2018-TONGKAO-070 | K6-ZT-233 | C子型未建 | single-link | STR-K6ZT233-LR | 3 |
| Q-ZT-CNSC-2018-TONGKAO-075 | K6-ZT-233 | C子型未建 | dual-link | STR-K6ZT233-LR+STR-K6ZT234-LR | 2/1 |
| Q-ZT-CN-2016-DISHIJI-095 | K6-ZT-234 | C子型未建 | single-link | STR-K6ZT234-LR | 3 |
| Q-ZT-CN-2025-DISHIJI-097 | K6-ZT-234 | C子型未建 | single-link | STR-K6ZT051-LR | 3 |
| Q-ZT-CNSC-2024-TONGKAO-071 | K6-ZT-234 | C子型未建 | single-link | STR-K6ZT172-LR | 3 |
| Q-ZT-CN-2009-TONGKAO-059 | K6-ZT-247 | A双机制 | dual-link | STR-K6ZT247-VR+STR-K6ZT182-VR | 2/1 |
| Q-ZT-CN-2012-TONGKAO-061 | K6-ZT-247 | A双机制 | dual-link | STR-K6ZT247-VR+STR-K6ZT184-VR | 1/2 |
| Q-ZT-CN-2013-TONGKAO-041 | K6-ZT-247 | A双机制 | dual-link | STR-K6ZT247-VR+STR-K6ZT056-VR | 1/2 |
| Q-ZT-CN-2016-DISHIJI-056 | K6-ZT-247 | A双机制 | dual-link | STR-K6ZT247-VR+STR-K6ZT184-VR | 1/2 |
| Q-ZT-CN-2020-DISHIJI-055 | K6-ZT-247 | A双机制 | dual-link | STR-K6ZT247-VR+STR-K6ZT056-VR | 1/2 |
| Q-ZT-CNSC-2014-TONGKAO-043 | K6-ZT-247 | A双机制 | dual-link | STR-K6ZT247-VR+STR-K6ZT056-VR | 2/1 |
| Q-ZT-CN-2009-TONGKAO-063 | K6-ZT-247 | A双机制 | dual-link | STR-K6ZT247-VR+STR-K6ZT056-VR | 1/2 |
| Q-ZT-CNSC-2022-TONGKAO-035 | K6-ZT-247 | A双机制 | dual-link | STR-K6ZT247-VR+STR-K6ZT183-VR | 1/2 |
| Q-ZT-CNSC-2016-XUANDIAOSHENG-035 | K6-ZT-247 | A双机制 | dual-link | STR-K6ZT247-VR+STR-K6ZT056-VR | 1/2 |
| Q-ZT-CN-2010-TONGKAO-024 | K6-ZT-247 | A双机制 | dual-link | STR-K6ZT247-VR+STR-K6ZT182-VR | 2/1 |
| Q-ZT-CN-2013-TONGKAO-055 | K6-ZT-247 | A双机制 | dual-link | STR-K6ZT247-VR+STR-K6ZT171-VR | 2/1 |
| Q-ZT-CN-2022-DISHIJI-025 | K6-ZT-260 | A双机制 | dual-link | STR-K6ZT260-VR+STR-K6ZT043-VR | 2/1 |
| Q-ZT-CN-2022-XINGZHENG-ZHIFA-021 | K6-ZT-260 | A双机制 | dual-link | STR-K6ZT260-VR+STR-K6ZT154-VR | 2/1 |
| Q-ZT-CNSC-2009-TONGKAO-SHANG-019 | K6-ZT-260 | A双机制 | dual-link | STR-K6ZT260-VR+STR-K6ZT149-VR | 1/2 |
| Q-ZT-CNSC-2009-XIA-BANNIAN-XIA-022 | K6-ZT-260 | A双机制 | dual-link | STR-K6ZT260-VR+STR-K6ZT043-VR | 1/2 |
| Q-ZT-CNSC-2015-XUANDIAO-023 | K6-ZT-260 | A双机制 | dual-link | STR-K6ZT260-VR+STR-K6ZT043-VR | 2/1 |
| Q-ZT-CN-2013-TONGKAO-022 | K6-ZT-260 | A双机制 | single-link | STR-K6ZT260-VR | 3 |
| Q-ZT-CN-2016-DISHIJI-026 | K6-ZT-260 | A双机制 | single-link | STR-K6ZT260-VR | 3 |
| Q-ZT-CN-2008-TONGKAO-089 | K6-ZT-275 | F标签错位 | downgrade-rejected | STR-K6ZT275-LR | — |
| Q-ZT-CN-2024-XINGZHENG-ZHIFA-101 | K6-ZT-275 | F标签错位 | downgrade-rejected | STR-K6ZT275-LR | — |
| Q-ZT-CNSC-2013-TONGKAO-092 | K6-ZT-275 | F标签错位 | downgrade-rejected | STR-K6ZT275-LR | — |

## G3 验证（Agent A 口径）

- Schema strategy_link 63/63 零错误；链接 ID 63 唯一、(题,策略) 63 唯一；
  与既有本地批次链接零重复；策略 22 个均已建（043-VR 经 PC 正式根核实存在，
  strategies 目录实数 168）；冻结题零混入；45 题全在 headline 分母内。
- 隔离 dry-run（公开基线）：仅报 63 条「题目不存在」+ 63 条「套路不存在」
  （正式根题目/策略均有），无 schema/计数/重复错误，与历批 G3 口径一致。
- 结论：G3 PASS，待 B 签署 → G4 导入正式根（links 预计 2,418→2,481，
  strategies 168 不变，analyses 不变，以 G4 核数为准）。

## 遗留

- 待消化 405 题（按成因余量：A 166、B 111、C 50、E 41、D 34、G 5、H 3，合计 410，扣分母内冻结 4 与跨批重复 1 = 405），
  下批建议 A 对应/并列序列（253/261/318）dual-link + C 类比次维（172）拆分判定。
- 降格 6 题的 taxonomy 迁移（必要条件→论证假设、图形间→数量/黑白）待定版，不静默改 primary。
- 366 仍未导入、扩样继续暂停；variation 未建；正式资格仍 0。
