# 工程设施（engineering）

> 负责：Agent A。工具依赖、实际命令、退出码、产物与排障。
> 第一阶段 Context/Harness 的编排层；客户端启动不依赖本目录。

## 现状

统一命令入口 `python -m engineering.cli` 最小版已实现（方案 4.2）：
`check quick` 与 `doctor`。它只编排现有脚本、报告环境，
不重复实现业务判断逻辑（结构校验、契约、评分仍在 `scripts/` 与
产品测试）。`context build/check/select`、`check architecture`、
`verify --profile learning/full`、`report` 仍为计划接口，尚未实现，
不能作为已经存在的命令调用。

| 入口 | 作用 |
|---|---|
| `python -m engineering.cli check quick` | 依次运行 `scripts/validate.py` 与现行契约快照 verify，逐项打印 PASS/FAIL |
| `python -m engineering.cli check matrix` | XC-H01~H10 专项回归矩阵，逐场景映射现有产品测试并报 PASS/FAIL/NOT_RUN |
| `python -m engineering.cli check architecture` | 静态导入图依赖检查（服务层 Qt/面板反向依赖、工程层导入业务、循环依赖），存量例外分列 |
| `python -m engineering.cli doctor` | 报告解释器、依赖（PyYAML/jsonschema 必需，PySide6 桌面可选）、外部工具（git/xournalpp 可选）与仓库路径 |
| `python -m engineering.cli doctor --strict` | 同上，WARN 也返回非零 |
| `python -m engineering.cli acceptance init --baseline <sha> --date <YYYY-MM-DD> --output <记录.md>` | 按 Windows 清单 24 项生成全 NOT_RUN 实机验收记录模板 |
| `python -m engineering.cli acceptance verify <记录.md>` | 校验记录完整性、状态合法与结论逐项一致（不推断实机结果） |
| `python -m engineering.cli publication check --family engineering/families/<族>.json（vr-sen/lr-analogy/vr-collocation） --data-root <正式根>` | 正式发布资格只读核查：题目/解析齐全、links、保留密封、draft 状态逐项 PASS/FAIL/NOT_RUN；人工七维审核恒 NOT_RUN，退出码 0=PASS、1=FAIL、3=NOT_RUN |
| `python -m engineering.cli --root <隔离副本> check quick` | 对指定仓库根运行（默认本包所在仓库） |

退出码：`0` 通过；`1` 必需检查失败（`check quick` 任一项失败、
`doctor` 出现 FAIL，`--strict` 时 WARN 亦然）；`2` 用法错误。
入口脚本缺失按 FAIL 报告，不抛堆栈。

## 现有命令（仓库根目录、隔离副本运行）

| 入口 | 作用 |
|---|---|
| `python scripts/validate.py` | 结构校验 |
| `python scripts/contract_package.py verify --package snapshots/contracts/g1-d1-r6 --root .` | 现行契约快照 |
| `python -m unittest discover -s tests/data -v` | 数据回归（含 `test_engineering_cli.py`） |
| `python -m unittest discover -s tests/math -v` | 数学规则回归 |
| `python -m unittest discover -s tests/desktop -v` | 桌面测试，需桌面依赖 |
| `python scripts/check_all.py --unit --desktop` | 汇总常规验证，审查跳过项 |
| `python scripts/check_all.py --unit --desktop --strict` | 请求的检查被跳过时返回非零 |

退出码：命令非零即失败；`check_all.py --strict` 在请求的检查被跳过
时返回非零。结果口径与门禁见
[QUALITY_GATES](../docs/standards/QUALITY_GATES.md)、
[TESTING](../docs/standards/TESTING.md)。

## 计划接口（待建）

`context build/check/select`、`check architecture`、
`verify --profile learning/full`、`report`。落地时按实际职责拆分
`config/`、`context/`、`harness/`、`schemas/`、`baselines/`、
`tests/`；禁止提交空目录或无执行逻辑的检查器。本地生成物放
`.ai-runtime/`（已忽略，禁止入库）。

## 排障

- 先跑 `python -m engineering.cli doctor` 看缺项与原因。
- 桌面测试缺 Qt 系统库/PySide6：按 [TESTING](../docs/standards/TESTING.md)
  记录未验，不把跳过写成通过。
- Windows 中文显示异常：当前会话设 `PYTHONUTF8=1`。
- 隔离目标（资料根/数据目录）无法确认时停止写入。

## 结果协议与质量基线

`engineering/results.py` 定义 `xc-engineering-result-v1`（PASS/FAIL/NOT_RUN + 明细 + 汇总，不含题面/答案/用户记录）。`python -m engineering.cli check baseline` 按 `engineering/baselines/quality.json`（审核基线，禁止自动刷新）输出协议 JSON。
