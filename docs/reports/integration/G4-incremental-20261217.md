# G4 增量导入报告（2026-12-17）

- 授权：用户 2026-12-17 授权 G4 增量导入 K6-ZT-005 + K6-ZT-007 到正式根 `D:\文档\xc-data-root`；K6-ZT-006（跨模块样本，2012 卷 partial 1/135）不进正式根，待整卷批次合并（A/B 一致建议）。
- 前置：G3 run `INT-20261217-081031` PASS 10/10（B G3-09 签署 PASS，证据包 verify --require-pass 退出码 0）。
- 方法：VM 隔离根重建（公开基线 schemas/questions/knowledge 221 文件）→ 004 主批 + PT/GK/VR/QR/LR → 005 → 007（跳过 006），全部 apply 退出码 0；manifest 哈希核对 005 `6789ce9c…e8b8a`、007 `235ac8ed…4ba` 一致；隔离根 validate 0 errors 后，将 005+007 变化文件写回正式根并抽查大小一致。未动 data/、drafts/、用户 DB。

## 计数前后（正式根）

| 项 | 前 | 后 |
|---|---|---|
| occurrences | 233 | 235 |
| questions | 245 | 247 |
| analyses | 18 | 36 |
| assets | 46 | 48 |
| unclassified | 0 | 2 |
| 四川 2025 卷 | rev1 / 98 / partial | rev2 / 100 / complete |
| 11 题 node_links reason | rev1 | rev2 |

## 写回文件（8 个）

新增：
- `questions/imported/K6-ZT-005.jsonl`（3261 B）
- `questions/occurrence/K6-ZT-005.jsonl`（1248 B）
- `questions/asset/K6-ZT-005.jsonl`（542 B）
- `questions/assets/ASSET-016bbc263926.png`（11858 B）
- `questions/assets/ASSET-e7a427c21ea3.png`（39320 B）
- `questions/analyses/K6-ZT-007.jsonl`（22961 B）

修改：
- `questions/paper/K6-ZT-004.jsonl`（12524 → 12642 B，四川卷 paper revision2）
- `questions/imported/K6-ZT-004.jsonl`（662112 → 664185 B，11 题 question revision2）

007 涉及的 knowledge 节点反向引用文件内容哈希不变（引用已存在），未写回。

## 回滚

删除上列 6 个新增文件，并将 2 个修改文件恢复为写回前版本（可由 004 主批重建隔离根再生，或从备份恢复）；正式根其余文件未动。
