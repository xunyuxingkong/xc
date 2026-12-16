# 0038 跨模块主考点最小白名单（A2-04）

- 日期：2026-12-16
- 状态：已实施
- 影响范围：`scripts/validation.py`、`xc/learning/recognition.py`、`tests/data/test_cross_module_compat.py`

## 背景

B 的真实题位存在「常识判断题目挂政治理论主节点」的形态：题目与原卷题位属于
`general_knowledge`，但 `primary_node_id` 指向 `PT-*` 节点。既有整库校验要求
`question.primary_node_id` 的模块必须等于 `question.module`，因此这类题位无法通过
校验，也不能进入导入；A2-04 要求与 B 协商后做最小兼容扩展，不能取消模块校验。

## 决定

在 `scripts/validation.py` 增加单向白名单：

```python
CROSS_MODULE_PRIMARY = frozenset({("general_knowledge", "political_theory")})
```

- 仅允许 `question.module == "general_knowledge"` 且主节点模块为 `"political_theory"`；
- 原卷模块保持不变：`question.module`、`occurrence.module` 仍必须是
  `general_knowledge`，题位与题目的模块一致性校验不放松；
- `related_node_ids` 可继续跨模块作为相关链接；
- 其他方向（政治理论题挂常识节点等）和任何其他模块对仍报
  「主知识节点模块不一致」；
- `strategy.node_ids`、`variation.members` 的模块一致性校验保持原样，不纳入白名单。

客户端同步做最小兼容：`xc/learning/recognition.py` 的辨型练习在题目的主节点不属于
题目模块时，按同一白名单取回跨模块主节点并把该节点加入候选池；提交时仅接受同模块
或白名单主节点。题目搜索、统计、原卷题位仍按题目自身模块归属。

## 理由

- 保留严格模块校验，只对 B 已给出的实际例外开一条单向、可审查的口子；
- 不修改 B 的节点数据，`PT-*` 节点不迁移模块；
- 若不补辨型兼容，常识题会因主节点不在 `general_knowledge` 节点集合而被辨型练习静默跳过。

## 边界

- 本决定不是通用跨模块映射表；新增模块对需走新的契约与决策记录；
- 缺少同模块主节点时仍保持待核/待分类，不强行挂政治理论节点；
- 不改 schema，不需要数据迁移；回退时还原两处常量与断言即可。
