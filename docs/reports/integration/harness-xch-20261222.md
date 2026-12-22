# Harness XC-H 回归矩阵与架构检查（2026-12-22）

基线 `02054a0`。041 未获明确 G4 授权，本轮未导入（仅保留 G3 准备状态）。

## 落地

- `engineering/checks.py`：XC-H01~H10 矩阵映射现有产品测试，
  `python -m engineering.cli check matrix` 逐场景报 PASS/FAIL/NOT_RUN；
  只编排不重实现判定。
- `check architecture`：ast 静态导入图，阻断服务层依赖 Qt/面板、
  工程层导入业务模块、xc 模块循环依赖；6 个 learning UI 相邻模块
  用 Qt 为存量例外分列，不自动刷新基线。
- 文档同步：engineering/README、ARCHITECTURE_RULES、DEPENDENCIES。

## 验证

- `check matrix`：XC-H01~H10 **10 PASS / 0 NOT_RUN**。
- `check architecture`：PASS，存量例外 6 项分列。
- 新增 `tests/data/test_engineering_checks.py` 4 项 OK（含失败样例：
  服务层 Qt、循环依赖、工程层导入业务均被捕获）。
- 实机/真实题/真实用户 NOT_RUN，口径不变。
