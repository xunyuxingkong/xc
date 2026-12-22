---
schema_version: 3
id: DA-RATE-01-003
module: data_analysis
category_id: DA-RATE
model_id: DA-RATE-01
title: 年均增长率
kind: indicator
aliases:
- 年均增速
- 平均增长率
keywords:
- 年均增长率
- 复合增长
- 末初比
tags:
- 行测
- 资料分析
- 增长率
difficulty: 3
target_time_seconds: 75
status: draft
version: 1
methods: []
prerequisites:
- DA-RATE-01-001
related_nodes:
- DA-RATE-01-001
- DA-RATE-01-004
- DA-AMT-01-001
question_ids: []
source_refs: []
formulas:
- id: F-DA-RATE-01-003-01
  name: 年均增长率复合关系
  latex: (1+r)^n=\frac{V_t}{V_0}
  conditions:
  - 基期量 V0 与末期量 Vt 同一指标同一口径
  - n 为年份差（末期年份减基期年份），不是年份个数
  variables:
  - symbol: "r"
    meaning: "年均增长率"
  - symbol: "n"
    meaning: "增长年数（年份差）"
  - symbol: "V_0"
    meaning: "基期量"
  - symbol: "V_t"
    meaning: "末期量"
  exceptions:
  - "年均增长量是算术平均 (Vt-V0)/n，无指数，不属本节点"
  - "各比较项 n 不同时不能只比 Vt/V0"
rules:
- id: R-DA-RATE-01-003-01
  title: 同年数比较只比末初比
  statement: 各比较项年数 n 相同时，年均增长率大小与 Vt/V0 大小同序，只比末初比即可，不必开方求 r。
  conditions:
  - 比较多项年均增长率且 n 相同
  exceptions:
  - n 不同时须分别开方或化同幂比较
- id: R-DA-RATE-01-003-02
  title: 年数是年份差不是个数
  statement: 基期为某年、末期为其后第 n 年，指数为 n；把含首尾的年份个数当指数会系统性低估 r。
  conditions:
  - 题干给起止年份
  exceptions:
  - 题干明示基期为上一年末等特殊口径时按题干定 n
- id: R-DA-RATE-01-003-03
  title: 与年均增长量严格区分
  statement: 问「年均增长量」用算术平均，问「年均增长率」用复合模型；两者排序结论可以不同，选项口径先核对。
  conditions:
  - 题干出现年均字样
  exceptions: []
learning:
  objectives:
  - 能定基期、末期与年数 n，写出复合关系
  - 能在同 n 时只比末初比定序，异 n 时化同幂
  signals:
  - 问多年年均增长率或其大小
  - 材料给多年起止量
  section_anchors:
    recognition: 识别信号
    conditions: 必要条件
    shortcut: 第一步
    boundary: 失效反例
---

# 年均增长率

## 识别信号

问跨多年的年均增长率或其大小比较，材料给基期与末期量（或可推出）。与一般增长率（`DA-RATE-01-001`，单期两量比较）的区别在于跨多期复合；与年均增长量（算术平均）的区别在于有无指数。

## 必要条件

- 基期、末期明确，n = 年份差；
- 同一指标、同一统计口径；
- 比较时先核各 n 是否相同。

## 第一步

定 n，写 (1+r)^n = Vt/V0；同 n 只比 Vt/V0 定序，不开方。

## 失效反例

- 年均增长量题套复合模型——算术平均无指数，排序可反转；
- n 取年份个数——指数多 1，r 系统性偏小；
- 异 n 仍只比 Vt/V0——年数长者被高估。

## 关联

- `DA-RATE-01-001` 一般增长率：单期分母基期原则；
- `DA-RATE-01-004` 间隔增长率：两期复合的特例关系；
- 证据题位（draft）：Q-ZT-CNSC-2022-TONGKAO-098（n=3）、Q-ZT-CN-2023-FUSHENGJI-124（n=5，保留未见），K6-ZT-046 迁入。

## 典型例题

待补（draft，B 内容待完善）。

## 边界

真题证据仅 2 题，保留复测覆盖薄；年均增长量 6 题不计入本节点。

## 来源

待补（draft，source_refs 未填，不编造来源）。
