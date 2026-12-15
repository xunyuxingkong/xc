---
schema_version: 3
id: DA-RATE-01-001
module: data_analysis
category_id: DA-RATE
model_id: DA-RATE-01
title: 用基期量计算增长率
kind: indicator
aliases: []
keywords:
- 用基期量计算增长率
tags:
- 行测
- 增长率
difficulty: 1
target_time_seconds: 35
status: draft
version: 2
methods: []
prerequisites: []
related_nodes: []
question_ids:
- Q-ORIGINAL-NA-000010
formulas:
- id: F-DA-RATE-01-001-01
  name: 用基期量计算增长率
  latex: g=\frac{V_t-V_0}{V_0}
  conditions:
  - 基期量非零
  - 两期统计口径一致
  variables:
  - symbol: "g"
    meaning: "增长率（小数）"
  - symbol: "V_t"
    meaning: "现期量"
  - symbol: "V_0"
    meaning: "基期量"
  exceptions:
  - "V_0=0 时无意义，增长率不可计算"
  - "两期口径不一致（规模以上 vs 全部、不同时期）时不能直接相减后除以基期"
  - "问「是几倍」或「增长几倍」时不能直接把 g 当答案，须看清问法"

source_refs: []
learning:
  objectives:
  - 用同口径的基期量和现期量计算增长量与增长率
  signals:
  - 第一期、第二期、比上期增长百分之几
---
10.2
# 用基期量计算增长率

## 1. 知识定义与适用规则
分子为现期量减基期量，分母为基期量；两期统计范围、单位须相同。

## 2. 典型例题
根据材料，第二期借阅量比第一期增长多少？

## 3. 解题依据
第一期是基期，增长量为 25−20＝5 册，增长率为 5÷20＝25%。

## 4. 边界与反例
基期为零时通常不能使用此增长率；增长率和增长量的单位不同。

## 5. 关联知识与练习
Q-ORIGINAL-NA-000010

## 6. 校验记录与来源
原创练习，等待人工审核。
