# 测试规范（TESTING）

> 负责：A/C。夹具、隔离、环境准备、命令与平台限制。
> 本文件是原 AGENTS.md 第 10 节的迁移落点之一。

## 隔离原则

在仓库根目录的隔离工作副本运行，使用公开样例或合成夹具。会修改
状态的测试同时隔离资料根和数据目录，避免草稿、索引与个人库串用。
不得通过会自动发现同级正式资料根的启动脚本运行自动化验收。
测试执行前检查资料根与数据目录的真实路径；隔离目标无法确认时
停止写入。

## 现有命令

| 入口 | 作用 |
|---|---|
| `python scripts/validate.py` | 结构校验 |
| `python scripts/contract_package.py verify --package snapshots/contracts/g1-d1-r6 --root .` | 现行契约快照 |
| `python -m unittest discover -s tests/data -v` | 数据回归 |
| `python -m unittest discover -s tests/math -v` | 数学规则回归 |
| `python -m unittest discover -s tests/desktop -v` | 桌面测试，需桌面依赖 |
| `python scripts/check_all.py --unit --desktop` | 汇总常规验证，审查跳过项 |
| `python scripts/check_all.py --unit --desktop --strict` | 请求的检查被跳过时返回非零 |

CI（`.github/workflows/ci.yml`）覆盖结构校验、契约、数据、数学、
桌面测试及离屏冒烟。严格选项不能证明真实草稿导出、Windows 输入法、
窗口停靠或用户学习效果；实机项按
[Windows 验收清单](../maintenance/windows-acceptance-checklist.md)记录。

## 口径

- 按改动范围运行结构校验与相关测试；阶段集成跑全量数据与桌面测试。
- 已知顺序依赖等既有失败须注明基线复现情况，不掩盖、不误报为本轮引入。
- 测试环境缺系统库等原因导致的未验如实报告，不把跳过写成通过；
  空套件、缺少必测项、仅部分执行或静默跳过不得判定通过。
- 学习功能至少验证一个成功案例和一个失效/易混/降级案例；分别记录
  辨型、核条件、选法、求解与提示，区分首次、重练、预览、提示后。
- 文档改动核链接、命令与版本一致性。
