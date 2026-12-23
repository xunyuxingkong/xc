# publication checker 正式根核查（2026-12-23，Agent A）

基线 `aa5e253`。用户恢复 checker（此前明确略过）。只读核查，
不发布、不改正式根、不提升草稿；扩样保持暂停。

## 方法

正式根在 PC（`D:\文档\xc-data-root`），Muse 不能在 PC 跑终端，
故从正式根逐文件拉取三族相关最小文件集到 VM 组装等价根后运行
`python -m engineering.cli publication check --family
engineering/families/<族>.json --data-root <最小根> --json`：

- `questions/imported/K6-ZT-013..037.jsonl`（25 文件，覆盖三族
  非保留题所在卷：国考 2021–2025 副/地、四川 2015–2019 与
  下半年 2018–2022、四川 2020–2024）；
- `questions/analyses/K6-ZT-054/055/057.jsonl`（三族解析补齐批）；
- `questions/strategy_links/K6-ZT-040/042/043.jsonl`（三族策略
  链接批）；
- `knowledge/learning/strategies/STR-K6ZT040-VR.yaml`、
  `STR-K6ZT042-LR.yaml`、`STR-K6ZT043-VR.yaml`。

等价性说明：checker 只按题号/策略号过滤行。解析以
(question_id, solution_key) 唯一，后续批次不重复补同一题三键；
三族策略号只在各自建族批产生链接，后续扩样用新策略号。
最小根外文件不含三族目标行。拉取字节数与 PC 列表一致。

## 结果：三族一致 6 PASS / 0 FAIL / 3 NOT_RUN，exit=3

| 项 | vr-sen 承上启下 | lr-analogy 类比包容 | vr-collocation 搭配 |
|---|---|---|---|
| spec_complete | PASS 非保留15/保留期望3 | PASS 非保留9/保留期望3 | PASS 非保留10/保留期望3 |
| questions_present | NOT_RUN 非保留15齐全，保留ID密封未核 | NOT_RUN 非保留9齐全，保留ID密封未核 | NOT_RUN 非保留10齐全，保留ID密封未核 |
| question_status | PASS draft 15 | PASS draft 9 | PASS draft 10 |
| analyses_complete | PASS 15×3键齐全 | PASS 9×3键齐全 | PASS 10×3键齐全 |
| analyses_status | PASS draft 45 | PASS draft 27 | PASS draft 30 |
| links_present | PASS 9（pref5/rej4） | PASS 9（pref5/rej4） | PASS 10（pref4/rej6） |
| strategy_present | PASS | PASS | PASS |
| retained_sealed | NOT_RUN 保留ID密封未提供 | NOT_RUN 同左 | NOT_RUN 同左 |
| human_review_and_authorization | NOT_RUN 人工七维与发布授权未判定 | NOT_RUN 同左 | NOT_RUN 同左 |

## 结论与遗留

- 机器可核项三族全 PASS、零 FAIL；总体 NOT_RUN（exit 3），
  因保留题 ID 密封（questions_present/retained_sealed）与
  人工七维审核/发布授权恒 NOT_RUN。
- 机器 PASS 不等于可发布。正式资格仍 0，未发布任何内容。
- 后续：B 密封审核提供私有规格补 retained_ids 后重跑核密封；
  发布口径（来源/解析/密封）与人工七维审核、发布授权待用户。
