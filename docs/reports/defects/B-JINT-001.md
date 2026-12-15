# B-JINT-001：两份 data_analysis 节点缺 schema v3 必填 source_refs

- 级别：P0（阻断冻结快照校验与批量导入前置校验）
- 归属：Agent B（知识数据）
- 发现用例：INT-KB-003 / INT-KB-005（见 `docs/reports/integration/INT-20261214-172049.md`）
- 被测版本：`cd84af09a1aa45ad40ae5794deeba375b39d430c`（A 软件提交；B 数据基线 `b0ada8c…`）
- 环境：Windows 11 / Python 3.13.14 / SQLite 3.53.1 / PySide6 6.8.3

## 复现

```bash
git checkout cd84af09a1aa45ad40ae5794deeba375b39d430c
python scripts/validate.py
python -m unittest tests.data.test_d1_import_batch -q
```

## 预期

冻结知识快照通过结构校验；批量导入器按自身规则校验批次，不因已有正式数据缺字段而在前置检查中整体失败。

## 实际

`scripts/validate.py` 报 4 项错误：

```text
knowledge/data_analysis/DA-BASE/DA-BASE-03/DA-BASE-03-001.md: 'source_refs' is a required property
knowledge/data_analysis/DA-MAT/DA-MAT-04/DA-MAT-04-001.md: 'source_refs' is a required property
DA-BASE-03-001: 非候选分类缺少知识文件
DA-MAT-04-001: 非候选分类缺少知识文件
```

`schemas/knowledge.schema.json` 对含 `schema_version` 的节点要求 `kind`、`tags`、`source_refs`。
上述两份节点由 B8/B7 数据提交引入，缺 `source_refs`。连带影响：

- `tests/data/test_d1_import_batch.py` 中 25/30 项因 `prepare()` 前置校验失败（修复一次性测试副本后 30/30 通过）；
- `tests/desktop` 中依赖 `repo.refresh()` 的用例报同样错误（基线 `b0ada8c` 上同样失败，非 A 代码回归）；
- 联合测试冻结快照结论为 `FAIL`。

## 处理边界

A 只在「一次性测试副本」和性能基准副本中补 `source_refs: []`，没有修改正式知识文件；
这不是数据修复，正式数据应由 B 按来源核验规则补齐并走审核流程。B 修复后需：

1. 重跑 `python scripts/validate.py`；
2. 重跑 `tests/data`、`tests/desktop`；
3. 用新的 A/B Commit SHA 重新生成 `integration_run_id` 并复跑联合测试。

修复 Commit：`ef813f55d39f9ff4a273e972dcdf253957b06dfa`（B 侧 source_refs 补齐，cherry-pick 后落在本分支；`b-jint-backup` 为原始修复提交 `e1d633e` 的永久备份引用）。
