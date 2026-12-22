# 工程设施（engineering）

> 负责：Agent A。工具依赖、实际命令、退出码、产物与排障。
> 第一阶段 Context/Harness 的编排层；客户端启动不依赖本目录。

## 现状

统一命令入口 `python -m engineering.cli` 为实施目标（方案 4.2），
**当前尚未实现，不能作为已经存在的命令调用**。现阶段复用现有脚本，
不重复跑整套、不再实现业务判定逻辑。

## 现有命令（仓库根目录、隔离副本运行）

| 入口 | 作用 |
|---|---|
| `python scripts/validate.py` | 结构校验 |
| `python scripts/contract_package.py verify --package snapshots/contracts/g1-d1-r6 --root .` | 现行契约快照 |
| `python -m unittest discover -s tests/data -v` | 数据回归 |
| `python -m unittest discover -s tests/math -v` | 数学规则回归 |
| `python -m unittest discover -s tests/desktop -v` | 桌面测试，需桌面依赖 |
| `python scripts/check_all.py --unit --desktop` | 汇总常规验证，审查跳过项 |
| `python scripts/check_all.py --unit --desktop --strict` | 请求的检查被跳过时返回非零 |

退出码：命令非零即失败；`check_all.py --strict` 在请求的检查被跳过
时返回非零。结果口径与门禁见
[QUALITY_GATES](../docs/standards/QUALITY_GATES.md)、
[TESTING](../docs/standards/TESTING.md)。

## 计划接口（待建，方案 S1.6 起）

`doctor`、`context build/check/select`、`check quick/architecture`、
`verify --profile learning/full`、`report`。落地时按实际职责拆分
`config/`、`context/`、`harness/`、`schemas/`、`baselines/`、
`tests/`；禁止提交空目录或无执行逻辑的检查器。本地生成物放
`.ai-runtime/`（已忽略，禁止入库）。

## 排障

- 桌面测试缺 Qt 系统库/PySide6：按 [TESTING](../docs/standards/TESTING.md)
  记录未验，不把跳过写成通过。
- Windows 中文显示异常：当前会话设 `PYTHONUTF8=1`。
- 隔离目标（资料根/数据目录）无法确认时停止写入。
