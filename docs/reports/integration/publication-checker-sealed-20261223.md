# publication checker 密封项重跑（2026-12-23，Agent A）

用户恢复 checker 并批准发布五口径后，B 提供私有规格 v2 与保留题
密封三解，A 只读重跑承上启下族核查。不发布、不改正式根、
不提升草稿；扩样保持暂停。保留题 ID 不写入本报告。

## 输入核验

- 私有规格 `publication-first-batch-spec-v2.json`（PC 私有 staging），
  SHA256 `4db52ced…` 与 B 报告一致；18 题 = 教学 3 + 训练 5 +
  反例 7 + 保留 3，七维 126 项全 pending，授权清单为空。
- 密封三解 `sealed-reserved-analyses.json`（PC 私有 staging，
  SHA256 `c3ff6457…`）：保留 3 题 × SOL-SRC/SOL-STD/SOL-FAST
  共 9 份，状态全 draft，题号与规格保留 3 题一致。密封解析只存
  私有 staging，未导入正式根。
- 规格非保留 15 题与公开族规格 `engineering/families/vr-sen.json`
  的 question_ids 完全一致；私有族规格由公开规格补 retained_ids
  （保留 3 题）生成，仅存 VM 私有目录，不进公开仓库。

## 方法

正式根在 PC 且不能跑 PC 终端，从正式根拉取等价最小根到 VM 运行
`python -m engineering.cli publication check --family <私有族规格>
--data-root <最小根> --json`：

- `questions/imported/K6-ZT-013..037.jsonl`（25 文件，覆盖 18 题
  所在卷，含保留 3 题所在卷）；
- `questions/analyses/K6-ZT-054.jsonl`（本族解析补齐批）；
- `questions/strategy_links/K6-ZT-040.jsonl`（本族链接批）；
- `knowledge/learning/strategies/STR-K6ZT040-VR.yaml`。

等价性说明与上轮相同：checker 只按题号/策略号过滤；解析以
(question_id, solution_key) 唯一，后续批次不重复补同一题三键；
本族策略号只在建族批产生链接。拉取字节数与 PC 列表一致。
核查后清理 VM 最小根与私有规格副本。

## 结果：8 PASS / 0 FAIL / 1 NOT_RUN，exit=3

| 项 | 状态 | 说明 |
|---|---|---|
| spec_complete | PASS | 非保留 15 题、保留期望 3 题、策略 1 个 |
| questions_present | PASS | 18/18 题齐全（含保留 3 题） |
| question_status | PASS | 状态计数 draft 18 |
| analyses_complete | PASS | 非保留 15 题 × 3 条解析齐全 |
| analyses_status | PASS | 解析状态计数 draft 45（正式根内） |
| links_present | PASS | links 9（preferred 5 / rejected 4） |
| strategy_present | PASS | 策略文件 1 个齐全 |
| retained_sealed | PASS | 保留 3 题在正式根无解析、无本族链接 |
| human_review_and_authorization | NOT_RUN | 人工七维审核与发布授权未判定 |

与上轮（6 PASS / 3 NOT_RUN）相比，questions_present 与
retained_sealed 两项因补齐 retained_ids 由 NOT_RUN 转 PASS。

## 结论与遗留

- 机器可核 8 项全 PASS、零 FAIL；总体 NOT_RUN（exit 3），仅剩
  人工七维审核与发布授权。机器 PASS 不等于可发布，正式资格仍 0，
  未发布任何内容。
- 保留题密封三解 9 份已备（私有 staging，draft），供审核人密封
  核解析维；正式根内保留题仍无解析、无链接，密封未破。
- 待 B 修正的规格标注两处（不影响本次核查）：spec-v2 的
  `retained_ids` 字段实际含全部 18 题 ID（与 entries 一致），
  命名与 checker 语义（仅保留题）不符；`sealed_reserved_handling.
  analysis_generated` 仍为 false，与密封三解已生成不一致。
- 后续：用户逐题七维审核（126 项）→ 明确授权 ID 清单 →
  仅发布清单内题目；争议题剔除不回填。
