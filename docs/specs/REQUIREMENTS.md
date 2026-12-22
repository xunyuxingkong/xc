# 需求（REQUIREMENTS）

> 负责：A/B/C。本文件登记需求编号、范围、非目标与现行设计引用；
> 需求正文以所引文档为准，不在此复制。

## 范围

- 长期目标与学习链：[GOALS](../../GOALS.md)
- 产品执行版 v5.2.1 路线与放行条件：
  [v5.2 架构第五节](../roadmap/xc_architecture_v5.2.md)
- 实施顺序与任务编号（A5/B5、P0、LRN）：
  [实施步骤](../roadmap/xc_implementation_v5.1.md)
- 内容归纳与证据：[知识工程规范](../roadmap/xc_knowledge_engineering_v5.1.md)
- 数据批次、契约与恢复：[真题数据建设](../roadmap/xc_exam_data_v5.1.md)
- 界面信息架构与操作路径：[UI 系统](../design/ui-system.md)
- 工程组织与验证（第一阶段）：
  [Context/Harness 方案](../roadmap/xc_phase1_context_harness.md)

## 非目标

- 不做题库/目录/刷题统计型产品；题量与导入不代替学习验收。
- 不引入 Web 前端、本地 HTTP 服务、浏览器依赖或客户端模型 API。
- 第一阶段工程改造不建任务队列、独立调度器、执行状态库、自动续跑、
  多 Agent 编排（第二阶段再议）；不重排整个 `xc/` 源码目录。
- 不改变稳定 ID、题目修订、知识语义、审核状态、数据契约（G1-D1-R6）
  或个人学习记录。

## 编号约定

| 前缀 | 含义 | 定义处 |
|---|---|---|
| P0-01~09、R15~R17 | 教学可信度问题与工作包 | v5.2 架构第四、五节 |
| A5-xx / B5-xx | A/B 实施任务 | 实施步骤 |
| LRN-xx | 学习验收用例 | 实施步骤第 6 节 |
| XC-H01~H10 | 工程专项验收矩阵 | Context/Harness 方案第 5 节，见 [ACCEPTANCE](ACCEPTANCE.md) |
