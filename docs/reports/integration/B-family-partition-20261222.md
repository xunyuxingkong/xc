# B 题族分区（v5.2.1 P0-06 未见筛选配合 A，2026-12-22）

只记 ID/计数，不含题干/选项/答案。依据 B-three-groups-20261221、S1-deepening-20261218、B-p0-06-07-20261221、S1-lrn-b-content-20261221。机器可读版 `family-partition.json`（81 条，字段 family/subfamily/question_id/partition/eligibility/exposure/duplicate_group/note），A 按此筛选；本报告为其人类可读分区表。

**分区口径**：教学集=锚点/演示对照正例；训练集=其余已核 preferred；反例集=已核 rejected（轻重为未建链接的反例候选）；保留未见集=未开题干、未挂链接。四集互斥（增长率混合题对「一般」子族为反例、对「混合」子族为教学，按子族分开记，不算冲突）。**资格**：教学/训练/反例=可展示+可练习（受控预览），不可计独立复测；保留=不可展示/练习，仅可计独立复测，且须未曝光+发布审核后——**现正式资格仍 0**，以下为筛选口径非发布结论。曝光以题干身份计。

## 一、分区表

### 和差倍比（QR-RAT-01-007 sum-diff / STR-K6ZT009-QR；池 62/20 卷，三族混杂）
| 分区 | 数 | ID | 曝光/资格 |
|---|---:|---|---|
| 教学 | 1 | Q-ZT-CNSC-2016-TONGKAO-047（多解双路径） | 已核验；可展示/练习 |
| 训练 | 3 | Q-ZT-CNSC-2023-TONGKAO-051、Q-ZT-CN-2022-FUSHENGJI-063、Q-ZT-CN-2021-DISHIJI-063 | pref 已导入；可展示/练习 |
| 反例 | 2 | Q-ZT-CNSC-2023-TONGKAO-046（效率族误入）、Q-ZT-CNSC-2016-TONGKAO-050（纯比例无锚点） | rej 已导入；可展示/练习 |
| 保留未见 | 2 | Q-ZT-CN-2022-FUSHENGJI-062、Q-ZT-CN-2021-DISHIJI-064 | 未开题干；仅独立复测 |

注：Q-ZT-CNSC-2016-TONGKAO-046 原列本族反例，已剔除以保工程合作保留未见，不在本族任何分区。定解前提独立且相容（倍+差 k≠1、倍+和 k≠-1，P0-07 已纠）。

### 工程合作（QR-RAT-01-007 efficiency / STR-K6ZT004-QR；同池 62，干净正例仅 3）
| 分区 | 数 | ID | 曝光/资格 |
|---|---:|---|---|
| 教学 | 1 | Q-ZT-CNSC-2025-TONGKAO-046（锚点） | 可展示/练习 |
| 训练 | 1 | Q-ZT-CNSC-2018-XIA-BANNIAN-XIA-050（跨卷第二正例） | pref 已导入；可展示/练习 |
| 反例 | 4 | Q-ZT-CNSC-2023-TONGKAO-046、Q-ZT-CN-2024-FUSHENGJI-072、Q-ZT-CNSC-2020-XIA-BANNIAN-XIA-046、Q-ZT-CN-2012-TONGKAO-077（失效四型） | rej；可展示/练习 |
| 保留未见 | 2 | Q-ZT-CNSC-2020-TONGKAO-046、Q-ZT-CNSC-2016-TONGKAO-046（同倍缩放口径未定，复测前先定口径） | 未挂链接；仅独立复测 |

### 承上启下（VR-SEN-02-002 / STR-K6ZT004-VR；池 25 题位/19 卷，独立题干 ≤23）
| 分区 | 数 | ID | 曝光/资格 |
|---|---:|---|---|
| 教学 | 3 | Q-ZT-CNSC-2021-TONGKAO-045、Q-ZT-CN-2021-FUSHENGJI-049、Q-ZT-CNSC-2016-TONGKAO-040（LRN 异题对照） | 已核验；可展示/练习 |
| 训练 | 4 | Q-ZT-CNSC-2022-TONGKAO-036、Q-ZT-CN-2023-FUSHENGJI-050、Q-ZT-CNSC-2021-TONGKAO-043、Q-ZT-CNSC-2022-XIA-BANNIAN-XIA-038 | pref 已导入；可展示/练习 |
| 反例 | 7 | 段首 Q-ZT-CN-2022-FUSHENGJI-036、Q-ZT-CN-2024-FUSHENGJI-037；段尾 Q-ZT-CNSC-2022-TONGKAO-037、Q-ZT-CNSC-2022-XIA-BANNIAN-XIA-037；缺前词 Q-ZT-CN-2021-FUSHENGJI-037、Q-ZT-CN-2023-FUSHENGJI-036、Q-ZT-CN-2021-FUSHENGJI-040 | rej 已导入；可展示/练习 |
| 保留未见 | 3 | Q-ZT-CNSC-2023-TONGKAO-034、Q-ZT-CN-2025-FUSHENGJI-049、Q-ZT-CNSC-2019-XIA-BANNIAN-XIA-037 | 未开题干；仅独立复测 |
| 排除（未知） | 3 | Q-ZT-CNSC-2024-TONGKAO-041（弱字面待第二人核）、Q-ZT-CNSC-2024-TONGKAO-043、Q-ZT-CN-2024-FUSHENGJI-036（标注污染待复核） | 不作已核展示、不计未见 |

### 增长率（DA-RATE-01-001 一般 / -002 混合；新池迁后 -001 49、-002 共 7）
| 分区 | 数 | ID | 曝光/资格 |
|---|---:|---|---|
| 教学（一般） | 3 | Q-ZT-CNSC-2020-TONGKAO-087、Q-ZT-CNSC-2015-TONGKAO-092、Q-ZT-CNSC-2023-TONGKAO-088 | pref 已导入；可展示/练习 |
| 训练（一般） | 2 | Q-ZT-CN-2023-FUSHENGJI-127、Q-ZT-CNSC-2022-XIA-BANNIAN-XIA-094 | pref 已导入；可展示/练习 |
| 教学（混合） | 2 | Q-ZT-CNSC-2024-TONGKAO-093、Q-ZT-CN-2022-FUSHENGJI-118（已迁 -002；对一般策略同时记反例） | 可展示/练习 |
| 反例（对一般策略） | 12 | 混合 4：上 2 + Q-ZT-CNSC-2018-XIA-BANNIAN-XIA-098、Q-ZT-CNSC-2022-XIA-BANNIAN-XIA-088；间隔 4：Q-ZT-CNSC-2024-TONGKAO-086/-091/-094、Q-ZT-CN-2023-FUSHENGJI-131；年均 2：Q-ZT-CNSC-2022-TONGKAO-098、Q-ZT-CN-2023-FUSHENGJI-124；基期陷阱 Q-ZT-CN-2012-TONGKAO-118；粗估失效 Q-ZT-CNSC-2023-TONGKAO-092 | rej 已导入；可展示/练习 |
| 保留未见 | 3 | Q-ZT-CNSC-2021-TONGKAO-092、Q-ZT-CN-2024-FUSHENGJI-127、Q-ZT-CNSC-2021-XIA-BANNIAN-XIA-096（均一般型） | 未作例证；仅独立复测 |

缺口：混合/年均/间隔无保留题，该三子型复测覆盖为 0；年均 2/间隔 4 无节点承接。

### 词义轻重（降级，VR-LEX-01-001，无策略；池 221，真决定估计 5–10%）
| 分区 | 数 | ID | 曝光/资格 |
|---|---:|---|---|
| 教学 | 0 | —（无策略，不建轻重教学正例） | — |
| 训练（节点级） | 3 | Q-ZT-CNSC-2025-TONGKAO-026（旧锚）、Q-ZT-CN-2022-FUSHENGJI-022（近纯轻重）、Q-ZT-CNSC-2020-TONGKAO-025（混合） | 可节点级练习、无推荐；不计独立选法 |
| 反例候选 | 6 | Q-ZT-CN-2022-FUSHENGJI-034、Q-ZT-CN-2023-DISHIJI-029、Q-ZT-CNSC-2019-TONGKAO-023、Q-ZT-CN-2022-FUSHENGJI-024、Q-ZT-CNSC-2020-TONGKAO-016、Q-ZT-CN-2023-DISHIJI-021 | 可作降级说明；未建链接 |
| 保留（盲测） | 3 | STAGE-Q-CNSC-2021-TONGKAO-022、STAGE-Q-CN-2021-FUSHENGJI-021、STAGE-Q-CNSC-2018-TONGKAO-025 | 未开题干；仅盲测，不计独立选法 |
| 排除（未知） | 1 | Q-ZT-CN-2023-DISHIJI-050（疑似错映射非填空） | 不计未见 |

## 二、同题异卷重复组（任一曝光，全组排除；JSON duplicate_group）
- DUP-VR-01：Q-ZT-CN-2021-FUSHENGJI-049 = Q-ZT-CN-2021-DISHIJI-050（教学）
- DUP-VR-02：Q-ZT-CN-2021-FUSHENGJI-040 = Q-ZT-CN-2021-DISHIJI-047（反例）
- DUP-VR-03：Q-ZT-CN-2024-FUSHENGJI-037 = Q-ZT-CN-2024-DISHIJI-041（反例）
- DUP-VR-04：Q-ZT-CN-2024-FUSHENGJI-043 = Q-ZT-CN-2024-DISHIJI-050（段首族，未入分区证据）
- DUP-VR-05：Q-ZT-CN-2024-FUSHENGJI-044 = Q-ZT-CN-2024-DISHIJI-049（段首族，未入分区证据）
- DUP-DA-01：Q-ZT-CN-2023-FUSHENGJI-127 = Q-ZT-CN-2023-DISHIJI-118（训练）
- DUP-DA-02：Q-ZT-CN-2021-FUSHENGJI-121 = Q-ZT-CN-2021-DISHIJI-116（未入分区证据，池内重复）
重复组副题位在 JSON 中 partition=duplicate_mate，只随同源题排除、不单独计证据/未见。未验成员可能再有重复，未断言穷尽。

## 三、保留候选补给与已曝光换族规则
**候选池标准（五族通用）**：同族已核或可核（结构/条件逐题核验）、未开题干、未挂链接、与教学/训练/反例集非同题干（含重复组）、优先不同卷。仅标签命中不算候选（轻重 matched 标签系统性高估、QR-RAT-01-007 三族混杂，均须逐题核）。
**已知未开/未核成员量**（源报告口径，非候选数）：和差+工程共池 62 中未逐题核 50（两族共用池，须先分族核验）；承上启下 002 成员 25 中实读覆盖 13，余 12 含保留 3，未验候选约 9（可能含未发现重复）；增长率 52 中细核 22、余 30 仅标签全扫分类；轻重 221 中核验 15，matched=轻重 30 中未核 24（盲测候选上限，真决定率低）。
**换族规则**：保留题一旦讲解/练习/预览曝光，立即移出保留集转训练集（记录曝光），并从候选池补同族、不同卷、未开题干、非教学同源的题；补入前须 B 逐题核族属。无合格候选时该族未见数记 0、停止该族独立测评并说明原因，不得用已曝光题、未知题族题或异族题充数。轻重保留只作盲测，曝光后不补计独立选法资格。

## 四、未知题族排除（不进未见统计）
- unclassified 54（无考点标注，R5 未猜）；
- 映射待复核：承上启下标注污染 2 + 弱字面待二核 1、轻重疑似错映射 1；
- 无节点承接：年均 2 / 间隔 4（已作一般策略反例展示，但子族未见资格为未知）；
- 未逐题核成员：QR-RAT-01-007 池 50、轻重未分族约 206、增长率未细核 30——族属未核前一律未知，不进未见。
- 正式独立选法资格现 0（真题 exam 草稿），保留集 13（和差2/工程2/承上启下3/增长率3/轻重盲测3）为筛选口径，待发布审核后启用。
