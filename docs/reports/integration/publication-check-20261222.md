# 正式发布资格核查工具（2026-12-22，Agent A）

基线 `f07e18c`。目标：首批发布（承上启下整族 18 题）前，机器可核
条件有统一只读核查入口，不靠人工数文件；不改正式根内容、不提升
草稿、不代替人工审核。

## 交付

- `engineering/publication.py`：按题族规格 JSON 核查，逐项
  PASS/FAIL/NOT_RUN：
  1. `spec_complete` 规格唯一性/保留不重叠/计数与期望一致
  2. `questions_present` 题目齐全（保留 ID 密封未提供时 NOT_RUN）
  3. `question_status` 状态计数，无 deprecated
  4. `analyses_complete` 每道非保留题恰有 SOL-SRC/SOL-STD/SOL-FAST
  5. `analyses_status` 解析无 deprecated
  6. `links_present` preferred/rejected 达下限且
     role 与 applicability 一致
  7. `strategy_present` 策略文件齐全
  8. `retained_sealed` 保留题无解析、无本族链接（防训练污染）
  9. `human_review_and_authorization` 恒 NOT_RUN：人工七维审核与
     发布授权不由工具判定，机器项全 PASS 不等于可发布
- `engineering/families/vr-sen.json`：承上启下族规格。非保留 15 题
  （教学 3+训练 5+反例 7，K6-ZT-054 解析补齐）ID 入规格；保留
  3 题密封，ID 不写公开仓库，密封审核时以私有规格补齐
  `retained_ids` 后重跑。links 下限取 K6-ZT-040 的
  preferred 5 / rejected 4。
- CLI：`python -m engineering.cli publication check --family
  engineering/families/vr-sen.json --data-root <正式根> [--json]`；
  退出码 0=PASS、1=FAIL、3=NOT_RUN。`--json` 输出
  `xc-engineering-result-v1`。结果只含计数与题号，无题干/答案正文。
- 数据根不可用时数据项全 NOT_RUN，不猜测、不抛堆栈。

## 验证

- 新增 `tests/data/test_engineering_publication.py` 7 项全 OK
  （合成数据根：机器项 PASS+人工 NOT_RUN、解析缺失 FAIL、
  保留泄漏 FAIL、密封 ID 缺失 NOT_RUN、数据根缺失 NOT_RUN、
  vr-sen 规格加载、退出码）。
- CLI 实跑（数据根不存在）：结论 NOT_RUN，exit=3，清单完整。
- 对正式根的实跑未执行：正式根在 PC，待同步后在 PC 上以
  `--data-root D:\文档\xc-data-root` 运行；预期机器项中
  questions_present/retained_sealed 为 NOT_RUN（保留 ID 密封），
  其余应 PASS，人工项 NOT_RUN。正式资格仍为 0，未发布任何内容。

## 后续

- B 密封审核时提供私有规格（补 retained_ids）重跑，核保留密封。
- 人工七维审核记录格式与发布授权流程仍待用户拍板口径后落地。
