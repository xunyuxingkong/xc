# Agent A 交付清单与中断恢复验证（2026-12-16）

基线为 main 4fa9a3b。此次仅增加只读校验工具及测试。未迁移数据，未更改契约或知识源。

## 交付清单

运行 `python scripts/verify_b_manifest.py --manifest-dir <交付目录> --json`。默认使用仓库根，可用 --root 指定公开副本。通过返回 0，失败返回 1。按 INT-20261216-001 格式要求完整计数，旧清单如缺字段会报错。

实测 INT-20261216-001 校验通过。7 份文件、173 个节点（159 个知识节点和 14 个方法，含 1 个废弃节点）。禁止废弃节点作为题位主节点。64 套卷共申报 7575 个题位，映射 7316 个，空标签 259 个。186 个跨模块映射中 185 个使用政治理论规则，另 1 个来自题位覆盖。验的是文件摘要、元数据和映射一致性，未导入这 64 套卷，也未核对题干原文。

## 本轮验证

- tests.data.test_b_manifest_verify 12 项，test_cross_module_compat 7 项，test_a2_batch_atomic 5 项，test_a2_assets_import 4 项，test_a2_analyses_import 4 项，test_d1_import_batch 33 项，全部通过。
- 文件替换后子进程直接退出，检测到未完成事务，显式回滚后内容恢复，再次导入通过。索引事务写入元数据时直接退出，SQLite 完整性、旧修订和旧查询通过，重试可发布下一修订。未模拟物理掉电。
- 合成 JPG、JPEG、WebP、GIF 样本通过导入、索引和原始字节回读。未验证桌面显示。当前 K6-ZT-001 至 003 无新版解析、套路和变式批次，相关导入使用合成数据。
- python -m unittest discover -s tests/math 通过 25 项。python scripts/validate.py 通过。未重跑完整桌面套件。

回退时仅撤销本轮 A 侧校验脚本与测试的差异，保留接手前已有的未提交内容。无需恢复数据库。
