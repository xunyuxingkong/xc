# 行测研习室 · 架构总览（ARCHITECTURE）

> 负责：Agent A。架构变化时更新。细节以
> [v5.2 架构增量](docs/roadmap/xc_architecture_v5.2.md)与
> [v5.1 架构](docs/roadmap/xc_architecture_v5.1.md)为准，本文件只作总览路由。

## 技术边界

- **离线原生桌面**：原生 Qt（PySide6）客户端、离线公式渲染（KaTeX）、
  Xournal++ 原生草稿编辑、本地知识源文件。不引入 Web 前端、本地 HTTP
  服务或浏览器依赖；客户端不接入模型 API、密钥或自动外部 AI，启动不
  依赖工程工具（`engineering/`）或外部 Agent。
- **源文件为权威**：知识与题目以仓库/资料根中的源文件为准
  （`knowledge/` YAML+Markdown、`questions/` JSONL、`schemas/`）。
  索引 `index.sqlite3` 可重建；个人学习记录 `user.sqlite3` 与资料索引
  分离存放于 `--data-dir`。稳定 ID 不得更改；未审核内容保持草稿。
- **资料根与数据目录分离**：`--root` 指定资料根（含 `knowledge/`、
  `questions/`、`schemas/`），`--data-dir` 指定索引与个人记录。启动方式
  见 [README](README.md)。不同资料根之间不得混用题面、映射、缓存或
  修订号（见 [BUSINESS_RULES](docs/specs/BUSINESS_RULES.md)）。
- **数据契约**：现行 `G1-D1-R6`（`snapshots/contracts/g1-d1-r6`），不因
  版本号或界面改造升级；表达缺口先记录不兼容样本、兼容、迁移与回退。
- **判定同源**：考试锁定、可见性、反馈释放、题目修订、策略关系由
  共享服务判断，页面只收到当前可读字段；禁止各页面自算一套权限、
  结论或统计。

## 分层（现状）

| 层 | 位置 | 职责 |
|---|---|---|
| 界面 | `xc/*_panel.py`、`xc/desktop.py`、`xc/theme.py` | Qt 页面与视觉令牌，只呈现服务判定结果 |
| 学习服务 | `xc/learning/`、`xc/training.py`、`xc/exams.py`、`xc/learning_metrics.py` | 辨型、选法、判定、统计、考试锁定 |
| 数据访问 | `xc/repository.py`、`xc/projections.py` | 索引装载、根隔离、查询投影 |
| 工具脚本 | `scripts/` | 校验、导入、契约、证据包、汇总检查 |
| 内容源 | `knowledge/`、`questions/`、`schemas/`、`templates/` | B 维护的知识与题目源文件 |
| 工程设施 | `engineering/`（建设中） | Context/Harness 编排，不实现业务判定 |

模块职责与依赖方向见
[MODULES](docs/architecture/MODULES.md)、
[DEPENDENCIES](docs/architecture/DEPENDENCIES.md)；
代码路径与配套测试见 [MODULE_MAP](docs/context/MODULE_MAP.md)。
