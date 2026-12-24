# B asset 重复登记修正批次 K6-ZT-378（2026-12-24）

只记 ID/计数/哈希，无题干/选项/答案。

## 结论：同图重复登记，非两图撞 ID

- 全量扫描正式根 `questions/asset/` 36 个 jsonl：970 行、唯一 ID 869、重复 ID **101**，每个恰出现 2 次，无文件内重复、无 3 次以上。
- 101 对全部 **id/sha256/path/media_type 完全一致**（同图跨卷共用，如副省级/地市级/行政执法卷共享配图）；alt 93 对不同、8 对相同。无同一 sha/path 对应两个不同 ID。
- 触发例 `ASSET-d43bb9d83d75`：K6-ZT-004:26 与 K6-ZT-110:2，sha256 `d43bb9d83d7536c39e167fe516a591169540675685a2cb10f8ca72dbfa80fc96`，path `ASSET-d43bb9d83d75.png`，仅 alt 不同（材料5配图/材料3配图）。
- 重复对分布：004↔110:18、112↔113:17、025↔110:14、027↔110:11、022↔110:8、026↔110:8、020↔110:7、021↔110:7、019↔111:5、024↔111:5、116↔117:1。110 一批占 73。根因：110–117 纸面批建批时只在批内去重，未对既有正式根 asset 去重；现行 importer 已有同图 asset dedupe（sha/path/media 一致时跳过），但存量重复行已在正式根，索引/catalog 加载按 ID 重复报错。

## 修正口径

保留最早批次文件中的行，删除较晚文件中的重复行；不改 ID/path/sha256，不动 question/material 引用（引用 ID 仍可解析到保留行）。保留 alt 为最早批次 alt，较晚 alt 变体不保留（如需逐卷 alt 须另行契约支持，本批不做）。

| 目标文件 | 行数 before→after | 删除 | before sha256 | after sha256 |
|---|---:|---:|---|---|
| questions/asset/K6-ZT-110.jsonl | 108→35 | 73 | `1eef5f21ce0a…` | `8481fba59482…` |
| questions/asset/K6-ZT-111.jsonl | 73→63 | 10 | `cd2777298481…` | `dc59c129e59f…` |
| questions/asset/K6-ZT-113.jsonl | 75→58 | 17 | `7f9791629c39…` | `1900ef7b28ed…` |
| questions/asset/K6-ZT-117.jsonl | 25→24 | 1 | `cec2e24ee92e…` | `2b32725f01cd…` |

修正后 asset 总行 970→**869**，与唯一 ID 数 869 一致（与既往正式根 assets 869 口径吻合）。

## 批次交付物（PC staging `batches/K6-ZT-378/`）

- `manifest.json` 17,671 B，SHA256 `7f7ae882179004e0d7a38421f276c674a93e78c731ef00476e3da6710db478dd`，format `xc-staging-batch-v1`、distribution `private`、contract G1-D1-R7；`files={}`（伴随修正件非 importer 记录，理由见下），counts 与逐文件 corrections（target/companion/before-after sha/bytes/rows/removed 101 条 id+line+kept_in）机读齐全。
- 伴随修正件 4 个同名 jsonl（完整修正版，逐行保留原行字节、仅删重复行）：110: 9,013 B `8481fba5…`；111: 15,546 B `dc59c129e…`；113: 13,032 B `1900ef7b…`；117: 5,677 B `2b32725f…`。
- 校验：修正件 180 行 asset schema 全 PASS；各文件内 ID 唯一；被删 101 ID 不在对应修正件内、保留行在最早批次文件中（扫描核实）；删除行逐行 id 与 manifest removed 清单断言一致。

## G4 落法（请 A G3 核后执行）

importer `prepare` 先校验现行正式根、因重复 ID 直接失败，故本批**不能走 importer**。G4：备份正式根 4 个目标文件（建议 `staging/g4-378-backup-20261224/`）→ 以伴随件字节原地替换 `questions/asset/K6-ZT-{110,111,113,117}.jsonl` → 核 before/after sha256 与 manifest 一致 → 全量 validate + 重建索引，确认 18 题 published 进索引。回滚 = 还原备份 4 文件。资格 3、扩样暂停不变；links/KPI 不变。
