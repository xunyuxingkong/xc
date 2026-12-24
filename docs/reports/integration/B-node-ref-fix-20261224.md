# 双向节点反向引用全量扫描与 380 修正批（2026-12-24）

## 结论
正式根题目 7,593（42 文件：original/imported/unverified）与知识节点 181（knowledge 184 个 md，3 个无 frontmatter id 跳过：分类导航、行测知识库、Templates/非数学知识）全量双向核对。规则（validation.py `_references`）：节点 `question_ids` 含 qid ⟺ 题目 primary/related 含该节点。

不一致只有一类：**题目 primary 挂载、节点缺反向引用 16 条 / 5 节点**。反向（节点列题、题目未挂载）0；题目引用不存在节点 0；节点引用不存在题目 0；node_links 与 primary/related 不一致 0；节点 question_ids 内重复 0。

## 16 条清单（全部 draft、全部 primary）
| 节点 | 补反向引用题数 | 题目 |
|---|---:|---|
| DA-RATE-01-003（年均增长率，0→2） | 2 | Q-ZT-CNSC-2022-TONGKAO-098、Q-ZT-CN-2023-FUSHENGJI-124 |
| DA-RATE-01-004（间隔增长率，0→4） | 4 | Q-ZT-CNSC-2024-TONGKAO-086/091/094、Q-ZT-CN-2023-FUSHENGJI-131 |
| DA-RATE-01-001（125→128） | 3 | VAR-DRAFT-DA-RATE-01/02/03 |
| QR-ENG-01-002（2→4） | 2 | VAR-DRAFT-QR-ENG-01/02 |
| VR-SEN-02-002（45→50） | 5 | Q-ZT-CNSC-2024-TONGKAO-043、Q-ZT-CN-2024-FUSHENGJI-036、VAR-DRAFT-VR-SEN-01/02/03 |

成因口径：DA-RATE-01-003/004 为后建节点、既有题目 primary 已迁入但节点 question_ids 未补；8 道自编 variation（VAR-DRAFT-*）导入时未补反向（ENG-03 已在 377 补，故 QR-ENG-01-002 现有 2 条含 ENG-03）。

## B 语义裁定
16 题 primary 挂载保留、不改题目挂载；只给 5 个节点文件补 `question_ids` 反向引用。题目/解析记录零改动。published 18 触及 0，保留 3 未触碰（16 题全 draft；其中 Q-ZT-CN-2023-FUSHENGJI-124、Q-ZT-CNSC-2024-TONGKAO-094 为此前已曝光失效保留，仅补节点反向引用、不开题面）。

## 批次
- `K6-ZT-380/manifest.json` 5,059 B，SHA256 `5c5e3d8b…`，private、G1-D1-R7、files={} 伴随修正件口径；逐文件 before/after sha/bytes/question_ids 数与 added 清单机读齐全。
- 伴随件 5 个节点 md（路径同正式根 `knowledge/...`），仅在 question_ids 列表尾部插入新行（空列表 `[]` 改展开式），其余字节不变；before sha 与正式根全扫一致。
- 修正后复扫：forward 0、reverse 0，节点 question_ids 总条目 9,359→9,375。

## G4 落法
不走 importer（先校验现行根必失败）。A G4：备份 5 目标节点文件 → 伴随件字节原地替换正式根同路径 → 回拉 sha → 全量 validate → 重建索引验 published 18 / 保留 3 零曝光。回滚=还原备份。资格 3、links/KPI 不变、扩样暂停。
