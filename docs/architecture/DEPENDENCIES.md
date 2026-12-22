# 依赖方向（DEPENDENCIES）

> 负责：Agent A。允许和禁止的依赖方向、存量例外。
> 检查方法与例外登记见
> [ARCHITECTURE_RULES](../standards/ARCHITECTURE_RULES.md)（检查器
> `python -m engineering.cli check architecture` 已落地）。

## 允许

- 界面层 → 学习服务层 → 数据层（`repository`/`projections`）→ 源文件。
- 工具脚本（`scripts/`）→ 数据层与源文件；工程层（`engineering/`）
  → 现有脚本与测试的编排接口。
- 学习服务之间经共享判定模块（如关系判定）复用，不复制判定逻辑。

## 禁止

- 服务层反向依赖界面（Qt 页面）；界面直接写学习库或自算权限/结论/统计。
- 模块循环依赖；新增循环须先拆分或登记例外。
- 客户端依赖工程工具、外部模型 API 或浏览器服务才能启动。
- Harness 再实现一份评分、可见性或策略判定逻辑；业务断言放产品测试。
- 跨资料根读取题面、映射、缓存或修订号。

## 存量例外

- 已按实际导入图建立基线（方案 S1.8）：6 个 learning UI 相邻模块用 Qt 为存量例外并分列报告；其余存量问题记录于
  [TECH_DEBT](../governance/TECH_DEBT.md)，不随检查自动刷新基线
  以消除失败。新增违规与存量问题分列报告。
