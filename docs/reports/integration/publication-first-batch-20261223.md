# 承上启下首批发布执行报告（2026-12-23，Agent A）

用户七维全 PASS 并明确授权 18 题清单后执行。五口径已批准
（来源整理/回忆版标注、保留题密封三解、密封审核、争议剔除、
明确 ID 清单授权）。扩样保持暂停，本次未扩样、未改清单外内容。
保留题 ID 不写入本报告（只记计数）。

## 发布内容（正式根 D:\文档\xc-data-root）

- 题目 18 题 draft→published，revision 1→2：教学 3 + 训练 5 +
  反例 7 + 保留 3。分布于 questions/imported 12 个文件
  （K6-ZT-014/015/016/017/018/019/020/021/022/029/034/037），
  每题仅 status/revision 两字段变更（逐行 diff 核验，
  其余行字节不变）。
- 解析 54 份 published，revision 1→2、question_revision 同步
  1→2：非保留 15 题 × SRC/OWN/FAST 45 份
  （questions/analyses/K6-ZT-054.jsonl 原有），加保留 3 题密封
  三解 9 份（ANA-VR-SEN-16/17/18-{SRC,OWN,FAST}）由 PC 私有
  staging sealed-reserved-analyses.json（SHA256 c3ff6457…）
  导入同一文件追加，现该文件 54 行。密封解析除
  status/revision/question_revision 外与 staging 原件逐字段一致。
- 策略 STR-K6ZT040-VR draft→published，version 1→2
  （无 revision 字段，以 version 递增）。
- strategy_links、occurrence、知识节点、来源注册表未改；
  links 仍 draft（本次授权未含链接发布）。

## 计数与资格

- 正式根题目：imported 36 文件实测回拉 7,572 行
  （published 18 / draft 7,554），published 集合与授权清单
  完全一致；加 original 基线 12 题，总数 7,584
  （published 18 / draft 7,566）。
- 解析：基线 7,179 + 密封导入 9 = 7,188
  （published 54 / draft 7,134）。
- 策略：168 个（published 1 / draft 167）；链接 2,418 未改。
- 正式独立选法资格 0→3：保留 3 题七维 PASS + 已授权发布 +
  分区表 reserved/valid/单族 + 未曝光口径计入；教学/训练/反例
  15 题不计独立复测。资格成立前提是保留题对学习者保持未曝光，
  一旦曝光即按换族规则失效。

## checker 重跑（私有族规格，等价最小根，回拉文件组装）

发布前 8 PASS / 0 FAIL / 1 NOT_RUN（exit 3，报告 2edd6d7）；
发布后 7 PASS / 1 FAIL / 1 NOT_RUN（exit 1）：

| 项 | 状态 | 说明 |
|---|---|---|
| spec_complete | PASS | 非保留 15 题、保留期望 3 题、策略 1 个 |
| questions_present | PASS | 18/18 题齐全 |
| question_status | PASS | 状态计数 published 18 |
| analyses_complete | PASS | 非保留 15 题 × 3 条解析齐全 |
| analyses_status | PASS | 解析状态计数 published 54 |
| links_present | PASS | links 9（preferred 5 / rejected 4） |
| strategy_present | PASS | 策略文件 1 个齐全 |
| retained_sealed | FAIL | 保留 3 题已有解析 9 份、已被链接 0 |
| human_review_and_authorization | NOT_RUN | 工具恒不判定（本次已由用户七维 PASS + 清单授权） |

retained_sealed 语义变化说明：该项是发布前密封门，断言保留题
在正式根无解析、无本族链接。密封三解经授权导入后断言必然
不成立，FAIL 是预期翻转，不是泄漏或误发；保留题仍无本族链接。
checker 目前没有发布后模式，后续应给该项加 post-publication
语义（保留题解析齐全且 published、无训练链接），在此之前
重跑本族 checker 会恒报此 1 FAIL，勿据此回滚。

## 验证与回滚

- 改动 14 文件（题目 12 + 解析 1 + 策略 1）写 PC 后逐文件回拉，
  SHA256 与计划文件全匹配；题目/解析/策略 schema 校验 PASS。
- 原件备份于 PC 私有 staging
  publication-first-batch-backup-20261223/（14 文件），
  回滚即以备份覆盖正式根对应文件。
- 已知校验冲突（未擅自改来源事实）：18 题 source 仍为
  unverified（整理/回忆版标注口径），SRC 解析 source_ref 与
  策略 source_refs/节点 VR-SEN-02-002 亦未 verified/published；
  现行 scripts/validation.py 对 published 记录要求来源已核实，
  全根 validation 会因此报错。是否按五口径调整 validation
  发布规则或补来源核实，待用户/B 定夺，本次未伪造 verified。
