---
schema_version: 3
id: DA-RATE-01-002
module: data_analysis
category_id: DA-RATE
model_id: DA-RATE-01
title: 混合增长率
kind: indicator
aliases:
- 混合增速
- 整体增长率
- 居中偏向
keywords:
- 混合增长率
- 整体增速
- 部分增速
- 线段法
- 十字交叉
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
- DA-BASE-01-001
question_ids: []
source_refs: []
formulas:
- id: F-DA-RATE-01-002-01
  name: 混合增长率加权关系
  latex: g=\frac{g_1V_{01}+g_2V_{02}}{V_{01}+V_{02}}
  conditions:
  - 整体恰由两部分组成且无重叠遗漏
  - 两部分与整体为同一时期、同一口径
  variables:
  - symbol: "g"
    meaning: "整体（混合）增长率"
  - symbol: "g_1"
    meaning: "部分一增长率"
  - symbol: "g_2"
    meaning: "部分二增长率"
  - symbol: "V_{01}"
    meaning: "部分一基期量"
  - symbol: "V_{02}"
    meaning: "部分二基期量"
  exceptions:
  - "整体由三部分以上组成时须逐层两两混合，不能一次套用"
  - "只给现期量时权重须先换算为基期量，不能直接用现期量加权"
rules:
- id: R-DA-RATE-01-002-01
  title: 混合增长率居中且偏向基期量大的一方
  statement: 整体增长率必介于两部分增长率之间（居中），且更靠近基期量较大的那一部分的增长率（偏向）。先用居中排除区间外选项，再用偏向在区间内定侧。
  conditions:
  - 题干或材料呈现整体与两部分的增速关系
  - 已知两部分增长率（或可比较大小）
  exceptions:
  - 两部分增长率相等时整体增速与之相等，偏向判断失效
- id: R-DA-RATE-01-002-02
  title: 线段法距离与基期量成反比
  statement: 整体增速到两部分增速的距离之比，等于两部分基期量之比的倒数。已知三者增速可反推基期量之比，已知基期量之比可定整体增速位置。
  conditions:
  - 已知整体与两部分增速中的任意三量关系
  exceptions:
  - 权重是基期量不是现期量；只给现期量须先除以 (1+g) 换算
- id: R-DA-RATE-01-002-03
  title: 不能把两部分增长率简单平均
  statement: 简单平均只在两部分基期量相等时成立。基期量悬殊时整体增速几乎贴着大基期一方的增速，平均值会明显偏离。
  conditions:
  - 选项中出现两部分增速的算术平均
  exceptions:
  - 基期量确实相等或接近时平均可作估算
learning:
  objectives:
  - 能识别整体-部分增速结构，先居中后偏向排除选项
  - 能用线段法由增速反推基期量之比或定整体增速
  signals:
  - 材料给出整体与组成部分的增速或增量
  - 问整体增速范围、部分增速大小或基期量之比
  section_anchors:
    recognition: 识别信号
    conditions: 必要条件
    shortcut: 第一步
    boundary: 失效反例
---

# 混合增长率

## 识别信号

整体由两部分组成，材料给整体与部分的增速（或可推出），问整体增速范围、某一部分增速与整体的大小关系、或两部分基期量之比。题库标签常标「混合增长率」；与一般增长率（`DA-RATE-01-001`，同一指标两期比较）的区别在于：这里比较的是**同一时期整体与部分**，不是同一指标前后两期。

## 必要条件

- 整体恰由两部分构成，无重叠、无遗漏；
- 三者同一时期、同一统计口径；
- 权重用**基期量**，只给现期量时先换算。

## 第一步

先居中：整体增速必在两部分增速之间，排除区间外选项；再偏向：整体增速靠近基期量大的一方。需要定量时用线段法：距离比 = 基期量反比。

## 失效反例

- 把两部分增速简单平均——基期量不等时失效；
- 用现期量作权重——增速大的一方现期占比被放大，位置偏错；
- 整体含三部分以上仍一次套两部分公式——须逐层混合；
- 一般增长率题（同一指标多年增速比较）误用本法——那是 `DA-RATE-01-001` 的分母基期原则，本节点策略对其 rejected。

## 关联

- `DA-RATE-01-001` 一般增长率：分母基期原则；混合题迁出后该节点余一般增长率题。
- 证据题位（draft）：Q-ZT-CNSC-2025-TONGKAO-087、Q-ZT-CN-2026-FUSHENGJI-117、-132，S1 迁移入本节点。

## 典型例题

待补（draft，B 内容待完善）。

## 边界

待补（draft，B 内容待完善）。

## 来源

待补（draft，B 内容待完善）。
