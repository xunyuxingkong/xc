# G3 隔离导入证据包格式（A-N04）

G3 是真实批次进入正式资料根（G4）之前的隔离导入验收。A-N04 要求每次
G3 都留下一份可复核的证据包：固定版本、固定批次、固定隔离根，
十项检查逐项有状态、有命令、有证据文件和哈希，结论不能靠手写。
本文件是格式说明，工具是 `scripts/g3_evidence_pack.py`。

## 边界

- G3 只写**全新隔离根**，`isolated_root.formal_root_touched` 必须为
  `false`；正式写入是 G4，必须有用户明确授权，不在本格式范围内。
- 证据包只记录计数、ID、哈希、命令、退出码和日志摘要，
  **不包含题干、选项、答案或解析正文**，不包含用户学习记录。
  因此证据包可以随公开报告引用；原始批次和私有资料仍留在受控区。
- 状态只允许 `PASS / FAIL / NOT_RUN / BLOCKED`。`NOT_RUN` 和
  `BLOCKED` 也必须在 `summary` 写明原因；合成夹具通过不能替代真实
  批次项，缺真实样本时记 `NOT_RUN` 并注明。
- A 负责软件侧检查与证据包完整性，B 负责内容抽查（G3-09）与
  来源事实；双方签署后才算 G3 通过。

## 目录布局

```text
INT-YYYYMMDD-HHMMSS/
  evidence.json          # 唯一结构化记录，格式见下
  logs/                  # 每项检查的命令输出（脱敏后）
    G3-01-manifest.log
    G3-03-dry-run.json
    ...
  snapshots/             # 导入前后快照清单、diff、索引 revision 记录
    before.sha256
    after.sha256
    diff.txt
```

`integration_run_id` 形如 `INT-20261217-120000`，与既有联合集成
报告命名一致；同一批次重测必须用新的 run id，不覆盖旧证据包。

## evidence.json 字段

| 字段 | 含义 | G3 通过时要求 |
|---|---|---|
| `schema_version` / `kind` | 固定 `1` / `g3_evidence_pack` | 必填 |
| `integration_run_id` | 本次 G3 唯一编号 | `INT-YYYYMMDD-HHMMSS` |
| `baseline.agent_a_commit` / `agent_b_commit` / `common_head` | 固定版本三方提交号 | 7–40 位十六进制 |
| `baseline.contract_version` | G1 契约版本，如 `G1-D1-R4` | 必填 |
| `baseline.*_sha256` / `registry_digest` / `target_root_fingerprint` | 契约包、Schema、注册表、taxonomy、目标根指纹 | 64 位 SHA256 |
| `batches[]` | `batch_id`、`revision`、`manifest_sha256`、`source_commit` | 每批 manifest 哈希必填 |
| `environment` | `os`、`python`、`pyside6`、`sqlite`、`qt_platform`、`machine` | `os`/`python` 必填 |
| `isolated_root` | `path_label`（标签，不写私有绝对路径）、`fresh`、`formal_root_touched`、`user_db` | `fresh=true`，`formal_root_touched=false` |
| `counts` | papers/occurrences/questions/materials/groups/assets/analyses/strategies/strategy_links/variations、expected/observed slots、readable/trainable/scorable | 非负整数；observed ≤ expected |
| `snapshots` | 导入前后快照哈希、索引 revision 前后、`diff_summary` | 哈希与 diff 摘要必填 |
| `rollback` | `performed`、`method`、`restored_sha256`、`verified` | 实际执行并复核 |
| `checks[10]` | G3-01..G3-10，见下表 | 恰好十项 |
| `signoff` | `agent_a` / `agent_b` / `integrator` 的 name/status/signed_at | A、B 均签署 PASS |
| `conclusion` | 由 checks 状态推导，工具校验一致性 | PASS |
| `notes` | 自由备注，如已知缺口、partial 卷说明 | — |

每项 check 包含 `id`、`title`、`status`、`command`（实际执行的命令）、
`started_at`、`finished_at`、`exit_code`、`summary` 和
`evidence[]`（`path` 为包内相对路径，`sha256`/`bytes` 由 `seal`
登记）。`PASS`/`FAIL` 必须至少有一份证据；`PASS` 还必须记录命令。
证据路径不允许绝对路径、`..`、盘符、反斜杠或符号链接。

结论推导规则：任一 `FAIL` → `FAIL`；否则任一 `BLOCKED` →
`BLOCKED`；否则任一 `NOT_RUN` → `NOT_RUN`；十项全 `PASS` →
`PASS`。手写结论与推导不一致时校验失败。

## 十项检查与参考命令

命令以实际执行为准并原样记录；下表是当前工具链的参考入口，
隔离根和批次路径用占位符表示，不写私有绝对路径进公开报告。

| ID | 检查 | 参考命令 / 证据 |
|---|---|---|
| G3-01 | manifest 和文件校验 | `python scripts/verify_b_manifest.py --manifest-dir <交付目录> --json` |
| G3-02 | G1 契约和目标根兼容 | `python scripts/contract_package.py verify --package snapshots/contracts/g1-d1-r4 --root <隔离根>` |
| G3-03 | dry-run 数量可解释 | `python scripts/import_batch.py <批次> --private-root <隔离根> --json`（默认 dry-run） |
| G3-04 | apply 仅写入隔离根 | `python scripts/import_batch.py <批次> --private-root <隔离根> --apply --json`；附源文件哈希不变证明 |
| G3-05 | 完整结构校验 | `python scripts/validate.py`（在隔离根口径下）或等效 ValidationService 报告，0 未解释错误 |
| G3-06 | 索引重建与查询一致 | 索引 revision 前后记录 + 抽查查询计数与源记录对账 |
| G3-07 | 幂等与冲突拒绝 | 对同一批次重复 apply，记录拒绝结果与无半成品/无 pending transaction 证明 |
| G3-08 | 中断和回滚恢复 | 中断注入或删除隔离根后按快照恢复，`restored_sha256` 与导入前一致 |
| G3-09 | 内容抽查一致 | B 抽查原卷/题位/选项/答案/图/材料/解析，记录抽查范围与结论，不贴正文 |
| G3-10 | 答案隔离与私有边界 | `python scripts/verify_learning_chain.py --root <隔离根> --user-db <隔离用户库> --json` 等链路与隔离检查 |

真实跨模块题位样本缺失时，相关子项在 G3-05/G3-09 的 `summary`
中记明 `NOT_RUN` 原因，不用合成夹具结果冒充。

## 使用流程

```powershell
# 1. 生成骨架（全部 NOT_RUN，不预填 PASS）
python scripts/g3_evidence_pack.py init `
  --output docs/reports/integration/INT-20261217-120000 `
  --integration-run-id INT-20261217-120000 `
  --agent-a-commit <A提交> --agent-b-commit <B提交> `
  --common-head <共同HEAD> --contract-version G1-D1-R4 `
  --batch-id K6-ZT-004

# 2. 逐项执行 G3-01..G3-10，日志放进 logs/，快照放进 snapshots/，
#    回填 evidence.json 的状态、命令、计数、快照与回滚字段

# 3. 封存证据哈希
python scripts/g3_evidence_pack.py seal --pack docs/reports/integration/INT-20261217-120000

# 4. 校验结构与一致性；进入 G4 前必须过 --require-pass
python scripts/g3_evidence_pack.py verify --pack docs/reports/integration/INT-20261217-120000
python scripts/g3_evidence_pack.py verify --pack docs/reports/integration/INT-20261217-120000 --require-pass
```

`verify` 退出码：0 通过，1 校验失败（逐项列出），2 参数或读写错误。
`--json` 输出机器可读结果，供 CI 或集成脚本消费；公开 CI 不接触
私有批次，只跑本工具的单元测试。

## 与既有报告的关系

- 联合集成报告（`INT-*.md/json`）记录固定版本软件联合测试；
  G3 证据包记录某个真实批次的隔离导入验收，两者用同一个
  `integration_run_id` 命名习惯但不互相替代。
- A-N05 的 `verify_learning_chain.py` 输出可作为 G3-10 的证据文件；
  A-N01 的清单校验输出可作为 G3-01 的证据文件。
- G3 通过只说明该批次在该基线、该隔离根上可导入；G4 正式写入
  仍需用户授权、正式根基线复核和写入前备份，见联合验收步骤。
