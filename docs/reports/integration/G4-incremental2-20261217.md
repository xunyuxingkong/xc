# G4 增量导入报告（008+009+010，2026-12-17）

授权：用户 2026-12-17 授权 G4 增量导入 K6-ZT-008+009+010 到正式根 `D:\文档\xc-data-root`。前置 G3 run `INT-20261217-091745` PASS 10/10（B G3-09 签署 PASS）。

## 方法
VM 隔离根 = 公开基线（schemas/questions/knowledge 221 文件）→ 004 主批 + PT/GK/VR/QR/LR → 005 → 007 → 008 → 009 → 010，全部 apply 退出码 0。批次 136 文件自 PC 私有 staging 拷贝，manifest SHA256 核对：008 `8dd4857c…e578`、009 `ee1a33ff…6c18`、010 `54574d82…4c26`，与 B 交付报告一致。

## 计数（正式根）
| 项 | 导入前 | 导入后 |
|---|---|---|
| occurrences | 235 | 370 |
| questions | 247 | 382 |
| analyses | 36 | 54 |
| assets | 48 | 65 |
| unclassified | 2 | 7 |
| strategies / variations / links | 6/6/6 | 12/12/20 |
| materials / groups | 10/10 | 14/14 |

三卷均 complete：国考 2012 统考 135/135、全国 2026 副省级 135/135、四川 2025 统考 100/100。隔离根 validate 0 errors。

## 写回
相对导入前状态变化/新增 101 文件写回正式根：008 记录文件（imported/occurrence/paper/profile/material/group/asset）+ 17 asset 文件、009 策略/变式 YAML 12 + strategy_links、010 analyses、知识节点反向引用更新 64 文件。写回后抽查大小一致。未动 `data/`、`drafts/`、用户 DB。

## 回滚
删除新增的 K6-ZT-008/009/010 记录与 asset/策略文件，并恢复 64 个知识节点文件的导入前版本（或以导入前正式根备份整体恢复）。

VM 批次副本与隔离根已清理。未 commit/push。
