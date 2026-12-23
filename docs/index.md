# 文档索引（唯一索引）

> 负责：A/B/C。本文件登记主题、现行版本、状态、替代关系、实际路径与
> 责任人；正文只维护一份，不另建 `docs/README.md`。新文档覆盖旧文档的
> 冲突内容；历史文档仅供兼容细节与追溯，不得当作当前依据，历史数字
> 不得反向修改断言。

## 根目录入口（四份）

| 文件 | 职责 | 负责 |
|---|---|---|
| [AGENTS.md](../AGENTS.md) | 项目边界、红线摘要、路由与验证入口 | A/B/C |
| [README.md](../README.md) | 安装、启动、资料选择与数据位置 | A |
| [GOALS.md](../GOALS.md) | 长期产品目标 | 项目负责人 |
| [ARCHITECTURE.md](../ARCHITECTURE.md) | 技术边界与分层总览 | A |

## 核心文档（22 项落点）

| 编号 | 路径 | 状态 | 负责 |
|---|---|---|---|
| 01 | [AGENTS.md](../AGENTS.md) | 现行 | A/B/C |
| 02 | [README.md](../README.md) | 现行 | A |
| 03 | [GOALS.md](../GOALS.md) | 现行 | 项目负责人 |
| 04 | [ARCHITECTURE.md](../ARCHITECTURE.md) | 现行 | A |
| 05 | 本文件 | 现行 | A/B/C |
| 06 | [specs/REQUIREMENTS.md](specs/REQUIREMENTS.md) | 现行（引用式） | A/B/C |
| 07 | [specs/ACCEPTANCE.md](specs/ACCEPTANCE.md) | 现行（引用式） | A/B/C |
| 08 | [architecture/MODULES.md](architecture/MODULES.md) | 现行 | A |
| 09 | [architecture/DEPENDENCIES.md](architecture/DEPENDENCIES.md) | 现行 | A |
| 10 | [context/PROJECT_STATE.md](context/PROJECT_STATE.md) | 现行，阶段切换时更新 | A 汇总 |
| 11 | [context/MODULE_MAP.md](context/MODULE_MAP.md) | 现行 | A/C |
| 12 | [context/CONTEXT_ROUTER.md](context/CONTEXT_ROUTER.md) | 现行 | A/B/C |
| 13 | [context/MEMORY_POLICY.md](context/MEMORY_POLICY.md) | 现行 | A/B |
| 14 | [context/TOKEN_BUDGET.md](context/TOKEN_BUDGET.md) | 现行（口径，未实测） | A |
| 15 | [standards/CODING_STANDARDS.md](standards/CODING_STANDARDS.md) | 现行 | A/C |
| 16 | [standards/ARCHITECTURE_RULES.md](standards/ARCHITECTURE_RULES.md) | 现行（检查器待建） | A |
| 17 | [standards/TESTING.md](standards/TESTING.md) | 现行 | A/C |
| 18 | [standards/QUALITY_GATES.md](standards/QUALITY_GATES.md) | 现行 | A |
| 19 | [standards/COLLABORATION.md](standards/COLLABORATION.md) | 现行 | A/B/C |
| 20 | [specs/BUSINESS_RULES.md](specs/BUSINESS_RULES.md) | 现行 | A/B/C |
| 21 | [governance/TECH_DEBT.md](governance/TECH_DEBT.md) | 现行 | 各模块负责人 |
| 22 | [../engineering/README.md](../engineering/README.md) | 现行（命令入口待建） | A |

## 现行专题文档

| 主题 | 路径 | 状态 |
|---|---|---|
| 实现审核与验证账本 | [2026-12-23 实现与设计符合性审核](reports/stages/xc_implementation_review_20261223.md) | 代码 `c24a49d`，批次记录至 G4-365，契约 G1-D1-R7 |
| 后续顺序与验收交接 | [2026-12-23 后续实施与复验计划](roadmap/xc_followup_20261223.md) | 现行，用户已拍板暂停扩样按第 0～9 步整改；第 0 步已完成 |
| 架构增量与执行路线 | [roadmap/xc_architecture_v5.2.md](roadmap/xc_architecture_v5.2.md) | 现行设计，第五节保留旧基线状态 |
| 实施与验收步骤 | [roadmap/xc_implementation_v5.1.md](roadmap/xc_implementation_v5.1.md) | 现行任务、场景及 LRN 判据 |
| 知识工程规范 | [roadmap/xc_knowledge_engineering_v5.1.md](roadmap/xc_knowledge_engineering_v5.1.md) | 现行 |
| 真题数据建设 | [roadmap/xc_exam_data_v5.1.md](roadmap/xc_exam_data_v5.1.md) | 现行 |
| v5.1 架构 | [roadmap/xc_architecture_v5.1.md](roadmap/xc_architecture_v5.1.md) | 未冲突细节现行 |
| Context/Harness 方案 | [roadmap/xc_phase1_context_harness.md](roadmap/xc_phase1_context_harness.md) | 第一阶段实施依据 |
| UI 系统 | [design/ui-system.md](design/ui-system.md) | 现行 |
| 维护手册 | [maintenance/](maintenance/) | 现行（逐份见目录） |
| 决策记录 | [decisions/](decisions/) | 历史决策，追溯用 |
| 阶段证据 | [reports/](reports/) | 已审核脱敏证据，历史口径 |

## 历史/替代关系

- v5.0 及更早执行计划、v4.0.1 架构（`roadmap/xc_architecture_v4.0.1_unified.md`）
  仅供追溯与兼容参考，不作当前依据。
- 根目录历史设计（`xingce_project_design_v1.1.md`）、HTML 原型与 Git
  bundle：先查引用、未合入提交和备份，再单独决定归档或移出（方案
  2.2 第 4 条），本轮未移动。
- 数据契约现行 `G1-D1-R7`；R6 及更早快照保留为历史，不覆盖。
