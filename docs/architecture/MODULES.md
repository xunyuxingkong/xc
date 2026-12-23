# 模块职责（MODULES）

> 负责：Agent A。各模块职责、公开接口、数据所有权。
> 路径与配套测试见 [MODULE_MAP](../context/MODULE_MAP.md)；
> 依赖方向见 [DEPENDENCIES](DEPENDENCIES.md)。

## 界面层（C 主责，A 集成）

`xc/desktop.py` 主窗口与导航装配；各 `xc/*_panel.py` 为页面
（首页、学习、辨型、选法、练习、题库、原卷、模考、图谱、复习、
审核、设置）；`xc/theme.py` 视觉令牌，`xc/nav_rail.py` 导航，
`xc/rich_text.py`/`xc/render.py`/`xc/katex_renderer.py` 题面与公式
渲染，`xc/trend_chart.py` 趋势图。界面只呈现服务判定结果，不自算
权限、结论或统计（见 [BUSINESS_RULES](../specs/BUSINESS_RULES.md)）。

## 学习服务层（A）

| 模块 | 职责 |
|---|---|
| `xc/learning/recognition.py` | 辨型会话与标签判定 |
| `xc/learning/method_practice.py` | 独立选法、同法练习、短练判定 |
| `xc/learning/relationships.py`、`structure_comparison.py`、`comparison.py`、`method_comparison.py` | 策略关系判定与异题对照 |
| `xc/learning/model_card.py`、`handbook.py`、`workbench.py`、`outline.py`、`catalog.py` | 模型卡、教材与知识工作台 |
| `xc/learning/browse.py`、`navigation.py`、`scope.py` | 原卷回查与可见范围 |
| `xc/learning/analytics.py`、`xc/learning_metrics.py` | 独立/提示后统计与个人分析 |
| `xc/learning/progress.py`、`recall.py`、`exercises.py` | 计划、回忆卡、关联练习 |
| `xc/training.py`、`xc/drills.py` | 专项训练与题集 |
| `xc/exams.py` | 模考会话与考试锁定判断 |

## 数据层（A；内容源 B）

| 模块/目录 | 职责与所有权 |
|---|---|
| `xc/repository.py`、`xc/projections.py` | 索引装载、资料根隔离、查询投影；索引可重建 |
| `xc/knowledge_links.py`、`xc/schema_migration.py` | 知识关联索引与结构迁移 |
| `xc/file_transactions.py`、`xc/source_watcher.py`、`xc/obsidian.py` | 文件事务、源变更监听、Obsidian 联动 |
| `knowledge/`、`questions/`、`templates/` | 内容源文件，B 维护；A 只读 |
| `schemas/`、`snapshots/contracts/` | 数据契约（现行 G1-D1-R7） |
| 个人记录 | `--data-dir` 下 `user.sqlite3`，与索引分离，不入库 |

## 工具与工程（A）

`scripts/` 校验（`validate.py`/`validation.py`）、契约
（`contract_package.py`）、导入（`import_batch.py` 等）、证据包
（`g3_evidence_pack.py`）、汇总检查（`check_all.py`）。
`engineering/` 为第一阶段新增的 Context/Harness 编排层（建设中），
只负责编排、覆盖检查、证据收集与放行判定，不实现业务判定逻辑。
