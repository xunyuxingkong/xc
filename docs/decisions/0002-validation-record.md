# 阶段 0 验证记录

2026-12-09，在 Python 3.9.6 环境执行：

- `python scripts/validate.py`：通过。检查到 293 个分类条目、6 个知识节点、6 个公式、14 个方法、6 道题。
- `python -m unittest discover -s tests/math -v`：5 项测试通过，包括 n=1 至 50 的独立枚举、原题及六面骰子计数、非等差数列、不允许重复、不区分顺序和无效输入。
- `python scripts/report.py`：可输出各分类状态统计和由知识文件提取的公式索引。

以上检查不能替代知识内容、题目来源和适用条件的人工审核；所有已编写内容仍为 draft。

同日完善校验后再次执行结构校验及数学测试，结果通过；新增 `python -m unittest discover -s tests/data -v`，6 项通过，覆盖格式损坏、缺少字段、题目反向引用和非法重定向。
