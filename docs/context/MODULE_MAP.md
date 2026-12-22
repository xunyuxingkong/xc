# 模块地图（MODULE_MAP）

> 负责：A/C。代码路径、符号和配套测试；文件移动后校验。
> 职责说明见 [MODULES](../architecture/MODULES.md)。

| 任务入口 | 代码 | 配套测试（示例） |
|---|---|---|
| 提示、评分、分析 | `xc/learning_metrics.py`、`xc/learning/analytics.py` | `tests/data/test_analytics.py`、`test_learning_metrics.py`、`test_p0_credibility.py` |
| 模考锁定 | `xc/exams.py`、`xc/training.py`、`xc/exam_panel.py` | `tests/data/test_p0_02_exam_lock.py`、`test_d1_answer_isolation.py`、`test_custom_exams.py`、`test_exam_resume.py` |
| 辨型与多解 | `xc/learning/recognition.py`、`xc/learning/method_practice.py`、`xc/learning/relationships.py`、`xc/learning/structure_comparison.py` | `tests/data/test_recognition*.py`、`test_method_practice.py`、`test_p0_03_04.py`、`test_structure_comparison.py`、`test_selection_session.py` |
| 教材与交互 | `xc/learning/handbook.py`、`xc/learning/model_card.py`、`xc/theme.py`、`xc/*_panel.py` | `tests/data/test_model_card.py`、`tests/desktop/test_learning_workbench.py`、`test_v52_ui.py`、`test_agent_c_ui.py` |
| 索引与资料根 | `xc/repository.py`、`xc/projections.py`、`xc/knowledge_links.py` | `tests/data/test_p0_remaining.py`、`test_knowledge_links.py`、`test_d1_queries.py` |
| 内容与批次 | `docs/maintenance/`、`schemas/`、`scripts/import_batch.py`、`scripts/validate.py` | `tests/data/test_d1_contract.py`、`test_d1_import_batch.py`、`test_g3_evidence_pack.py`、`test_validate.py` |
| 数学规则 | `knowledge/` 公式与节点（B） | `tests/math/` |
| 桌面冒烟 | `python -m xc --smoke --data-dir <临时目录>` | `tests/desktop/`、`scripts/check_all.py` |

索引只记录受控元数据（提交、路径、符号、引用）。工作区有未提交
修改时记录差异指纹；切换分支、移动文件、改变资料根或契约后使旧
结果失效。常规工作不全量加载全部文档、历史报告或题目。
