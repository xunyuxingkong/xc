# 架构规则（ARCHITECTURE_RULES）

> 负责：A。依赖检查方法、例外登记、失败样例。
> 依赖方向见 [DEPENDENCIES](../architecture/DEPENDENCIES.md)。

- 按实际导入图建立基线（方案 S1.8，检查器 `check architecture` 已落地）。新增 UI 直接写
  学习库、服务反向依赖界面、模块循环等可确定的违规应阻断。
- 难以静态判断的语义重复（各页面自算判定）交由代码评审与行为回归，
  关联 [BUSINESS_RULES](../specs/BUSINESS_RULES.md) 不变量测试。
- 例外登记：路径、符号、理由、负责人、清除条件，记入
  [TECH_DEBT](../governance/TECH_DEBT.md)；基线更新需独立审查，
  不得随检查自动刷新以消除失败。
- 失败样例（应被发现）：新增循环依赖、提示污染统计、空测试套件、
  跨资料根误用；至少保留一条正常对照（方案 6.2）。
- 检查器覆盖可静态判断的违规并返回非零；语义重复仍以评审与回归为准。
