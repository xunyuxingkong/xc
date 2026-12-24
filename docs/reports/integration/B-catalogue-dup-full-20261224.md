# B catalogue 全量重复扫描与 379 修正批（2026-12-24）

## 结论
正式根 `D:\文档\xc-data-root` 全部 597 个 jsonl 全扫。重复只在 analyses；其余 catalogue 零重复，无需拆 380，无剩余 blocker（本扫描口径内）。

## 分布
| 范围 | 文件 | 行 | 唯一 id | 重复 |
|---|---:|---:|---:|---|
| questions original/imported/unverified | 42 | 7,593 | 7,593 | 0 |
| analyses | 165 | 7,188 | 6,981（唯一键 6,882） | id 组 207、唯一键组 219 |
| asset | 36 | 869 | 869 | 0（378 修正后） |
| group / material | 36 / 36 | 265 / 265 | 265 / 265 | 0 |
| occurrence | 36 | 7,575 | 7,575 | 0（paper_id+ordinal、paper_id+source_number 亦唯一） |
| paper / profile | 36 / 36 | 65 / 65 | 65 / 65 | 0 |
| strategy_links | 174 | 2,873 | 2,873 | 0（唯一键亦 2,873） |
| questions 外（knowledge/data/schemas/drafts） | 0 jsonl | — | — | — |

## analyses 分类与修正（多余行 513）
- identical canonical：0。
- 同唯一键 `(question_id, question_revision, solution_key)` 内容不同：删晚行 **306**，保留最早批次行。触发例 ANA-LR-GRA-01-FAST 属此类重复暴露链。
- 不同题同 id：晚行改名 `-DUP2` **207**，分片内引用 0，无撞名。
- 两类不重叠。修正后 analyses 6,882 行 = 唯一 id 6,882 = 唯一键 6,882，复扫无重复。
- 改动文件 35 个（097/119/125/128/129/136/137/141/142/143/146/147/151/152/153/156/157/160/161/164/165/168/169/176/222/236/244/252/256/272/306/334/336/348/365），伴随件保留原行字节/顺序，仅删行/改 id。逐文件 before/after sha/bytes/rows、removed/renamed 清单在 manifest 机读齐全。

## 批次
- `K6-ZT-379/manifest.json` 118,273 B，SHA256 `d6f7b04f…`，private、G1-D1-R7、files={} 伴随修正件口径。
- 伴随件：`K6-ZT-379/questions/analyses/K6-ZT-<n>.jsonl` ×35，sha 与 manifest after 逐一核对一致。

## G4 落法
importer 会先校验现行根因重复失败，不走 importer。A G4：备份正式根 35 目标文件 → 伴随件字节原地替换 `questions\analyses\` 同名 → 回拉 sha → 全量 validate → 重建索引验 published 18 / 保留 3 零曝光。回滚=还原备份。

## Caveat
306 删行均为同唯一键不同内容、保留最早版；若 A G3 判定应保留最新版，可按 manifest removed 清单 + 备份重切（keep-latest），不影响其余 207 改名与零重复结论。资格 3、links/KPI 不变、扩样暂停、保留题未触碰。
