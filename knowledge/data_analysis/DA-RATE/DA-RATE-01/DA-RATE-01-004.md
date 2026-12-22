---
schema_version: 3
id: DA-RATE-01-004
module: data_analysis
category_id: DA-RATE
model_id: DA-RATE-01
title: 间隔增长率
kind: indicator
aliases:
- 隔年增长率
- 两年增长率
keywords:
- 间隔增长率
- 隔年增速
- 两期复合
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
- DA-RATE-01-003
- DA-BASE-01-001
question_ids: []
source_refs: []
formulas:
- id: F-DA-RATE-01-004-01
  name: 间隔增长率两期复合
  latex: 1+r=(1+r_1)(1+r_2),\ r=r_1+r_2+r_1r_2
  conditions:
  - 同一指标连续两期增速 r1（上年）、r2（今年）
  - r 为今年对前年的间隔增长率
  variables:
  - symbol: "r"
    meaning: "间隔增长率（今年对前年）"
  - symbol: "r_1"
    meaning: "上年增长率"
  - symbol: "r_2"
    meaning: "今年增长率"
  exceptions:
  - "三期以上须逐期连乘，不能只取两期"
  - "单期平均数增长率 (a-b)/(1+b) 不属本节点"
rules:
- id: R-DA-RATE-01-004-01
  title: 乘积项不可省
  statement: 间隔率等于两期增速之和加乘积项；增速较大时乘积项决定选项，只加不乘系统性偏小。
  conditions:
  - 两期增速均已知或可推出
  exceptions:
  - 两期增速都很小且选项间距大时乘积项可估算忽略，但须先估量级
- id: R-DA-RATE-01-004-02
  title: 已知间隔率或两年平均可反推一期
  statement: 已知间隔率与一期增速可反解另一期；已知两年平均增速 r_avg 时 (1+r_avg)^2=(1+r1)(1+r2)，同样反推。
  conditions:
  - 问上年增速大小或符号
  exceptions:
  - 平均增速口径须确认为几何平均（复合），算术平均不能这样反推
- id: R-DA-RATE-01-004-03
  title: 复合子步不改主节点
  statement: 间隔率只作子步的题（间隔基期、平均数增长率中分子分母各做间隔）主节点仍属其终问类型，间隔作 related 证据，不整题迁入本节点。
  conditions:
  - 终问为基期量或平均数增长率
  exceptions: []
learning:
  objectives:
  - 能标两期增速并补缺期，写间隔率复合式
  - 能由间隔率或两年平均增速反推一期增速
  signals:
  - 今年对前年比较，或给两年平均增速问上年
  - 材料给今年增速与百分点变化
  section_anchors:
    recognition: 识别信号
    conditions: 必要条件
    shortcut: 第一步
    boundary: 失效反例
---

# 间隔增长率

## 识别信号

跨两期比较（今年对前年），或已知两年平均增速/间隔率反推其中一期。与一般增长率（`DA-RATE-01-001`）区别在于复合两期；与年均增长率（`DA-RATE-01-003`）区别在于期数固定为 2 且常反推单期。

## 必要条件

- 同一指标、同一口径、连续两期；
- 两期增速至少一期可得，另一期可由百分点变化或间隔率推出；
- 平均增速反推时确认几何平均口径。

## 第一步

标 r1、r2，缺期先补；r = r1 + r2 + r1·r2，乘积项不省。

## 失效反例

- 只加两期增速省乘积项——增速大时错选；
- 单期平均数增长率套间隔公式——无两期可复合；
- 间隔子步题整题判间隔型——终问是基期/平均数时主节点不在此。

## 关联

- `DA-RATE-01-001` 一般增长率：单期原则；
- `DA-RATE-01-003` 年均增长率：多期复合；
- 证据题位（draft）：Q-ZT-CNSC-2024-TONGKAO-086/-091/-094、Q-ZT-CN-2023-FUSHENGJI-131，K6-ZT-046 迁入；复合子步 2 题（Q-ZT-CNSC-2020-TONGKAO-097、Q-ZT-CNSC-2020-XIA-BANNIAN-XIA-086）作 related 证据不迁主节点。

## 典型例题

待补（draft，B 内容待完善）。

## 边界

真题主型证据 4 题；复合子步 2 题不计主型覆盖。

## 来源

待补（draft，source_refs 未填，不编造来源）。
