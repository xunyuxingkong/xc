# 上下文路由（CONTEXT_ROUTER）

> 负责：A/B/C。按任务选资料、扩展条件和验证入口。
> 先读 [AGENTS.md](../../AGENTS.md) 与任务，按任务选择生效依据、
> 源码与测试；确认行为定义、修改点、影响入口和验证方法后停止
> 无关检索。涉及权限、契约、持久化和跨入口状态时扩大调查。

| 任务 | 先读 | 代码/资料入口 | 扩查条件 | 验证入口 |
|---|---|---|---|---|
| 提示、评分、分析 | BUSINESS_RULES、ACCEPTANCE | `xc/learning_metrics.py`、`xc/learning/analytics.py` | 跨页或重启不一致时查训练事件与持久化 | XC-H01/H02 相关测试 |
| 模考锁定 | BUSINESS_RULES | `xc/exams.py`、`xc/training.py`、`xc/exam_panel.py` | 查已打开会话、图谱、历史、同题异卷 | XC-H03 相关测试 |
| 辨型与多解 | BUSINESS_RULES、知识工程规范 | `xc/learning/recognition.py`、`method_practice.py`、`relationships.py` | 同修订多策略冲突时查关系索引和数据来源 | XC-H04 相关测试 |
| 未见题族 | BUSINESS_RULES | 曝光记录与选法/辨型服务 | 题族分区与 B 证据 | XC-H05/H06 |
| 教材与交互 | UI 系统 | `xc/learning/handbook.py`、`model_card.py`、`xc/theme.py` | 涉及反馈时点、会话延续时查共享服务 | desktop 测试+截图 |
| 内容与批次 | 真题数据建设、维护手册 | `docs/maintenance/`、`schemas/`、`scripts/import_batch.py` | 契约变化时查迁移说明与快照；私有资料先确认授权 | validate、契约校验、隔离验收 |
| 提交审查 | COLLABORATION、QUALITY_GATES | 提交差异、CI | 共享接口变更时补查调用方和兼容性 | 受影响验收编号 |

交接保留任务、基线、已证实事实、已排除假设、未验项和下一条操作；
临时假设不写入长期规则。禁止收录真实用户记录、受限题目正文和凭据。
默认只返回检查摘要、首个相关失败和脱敏证据位置。
