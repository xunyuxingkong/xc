# Agent A 软件侧并行推进报告（A-N01/N05/N06，2026-12-16）

被测基线：`main` `25268e0`（本地与远端对齐后）。契约 `G1-D1-R4`。
本报告覆盖：A-N01 交付清单校验器边界修复、A-N05 真实学习链路隔离预演、
A-N06 README 统计口径与 CI 工程基建。A 只负责软件、脚本、Schema、契约、索引、导入、
桌面端与自动化测试，不改 B 的真题、答案、知识节点和来源事实。

## 1. A-N01：B 交付清单校验器边界修复（PASS）

- 文件：`scripts/verify_b_manifest.py`、`tests/data/test_b_manifest_verify.py`。
- 背景：`25268e0` 已收录校验器首版；本地工作区留有同文件的修复版（未提交），
  本轮先备份、对齐远端 `25268e0`，再把修复版作为增量提交，避免覆盖与丢失。
- 修复点：
  1. 移除 `question_key` 全批次判重（Paper/Occurrence/Question 三层模型允许规范题
     被多卷、多题位复用）；卷内唯一键为 `(paper_key, number)`。
  2. `manifest.files` 排序前先校验键为非空字符串，混合类型键不再触发未捕获 `TypeError`；
     绝对路径、`..`、符号链接逃逸、文件条目类型、`sha256` 格式均返回统一错误码。
  3. 节点文件读取加 `OSError` 捕获，损坏 JSON/JSONL、缺文件、哈希/大小不符给出可读错误。
- 测试：`python -m unittest tests.data.test_b_manifest_verify` → **16/16 PASS**（首版 12 项）。
- 校验器本身在冻结 HEAD 副本上能正确报出 B 私有工作副本的节点哈希差异，证明负例有效。
  B 的 `int-20261216-001` 清单基于其私有工作副本；B 于 17:14 并行修改 `DA-MAT-03-001.md`
  后，该清单按当前文件校验出现 1 项 `node_file_hash_mismatch`（远端首版校验器同样拒绝，
  非本轮回归）。此项属 B 侧基线对齐，A 未改 B 数据。

## 2. A-N05：真实学习链路隔离预演（PASS）

工具：`scripts/verify_learning_chain.py`（只读隔离资料根；索引与用户库写在资料根外的
独立 user DB；只输出计数、ID、标志、修订，不打印题干、选项、答案或解析正文）。

两条真实批次组合在仓库外隔离根完成导入与链路预演：

| 路径 | 批次组合 | 导入后实体 | 校验 | 链路 |
| --- | --- | --- | --- | --- |
| A | K6-ZT-004 主批 + PT/GK/VR/QR/LR 5 增量包（6 批 apply 全成功，0 ID 冲突） | 18 解析（6 source + 12 own）/ 6 策略 / 6 变式 / 6 关联；233 题位、245 题、46 素材、3 卷 | `ValidationService` 0 errors | 23/23 PASS |
| B | K6-ZT-003 + 同 5 增量包 | 15 解析 / 5 策略 / 5 变式 / 5 关联；233 题位 | `ValidationService` 0 errors | 23/23 PASS |

主批/增量包 manifest 指纹与 B 更正报告一致：PT `5a125401`、GK `832d7c42`、VR `936f8b08`、
QR `f5fa3346`、LR `924b3a90`，确认 B 的「2 关联→1 关联」文案及重算哈希已生效；
实体文件（analyses/links）内容与哈希未变。

23 项链路检查覆盖 A-N05 全部条目：
- 原卷/题位/规范题三层关系与选项键顺序、答案键集合一致（卷 completeness：A 路径含
  complete 135/135 与 partial 100/98 两类样本）。
- 主考点/相关节点/策略/解析/变式双向关联：第三方解析必带 `source_ref`；
  6 条关联均为 `verified + applicable` 且可用；6 个变式组均含 `original` 成员。
- 六模块辨型练习：逐模块 `next_prompt` + `submit` 均成功，`recognition_events` 落库。
- 同法练习：每模块可用策略数达标；逐策略抽题→提示→作答→`result` 返回解析与变式。
- 模考答案隔离：未交卷题面不含答案；作答可保存；题库重建后快照题目序列不变；
  交卷后产生 results。
- 错题回学与统计：wrong/review 计数、正确率/耗时/知识覆盖/方法掌握统计接口可用。

证据（临时隔离根，会话内可复现；JSON 含全部 23 项逐条结果）：
- 路径 A：`n05-a-chain.json` SHA256 `6e44b35eca19954e92d730b84d90f8d842a44116bd8060c83c26dc3e14523c17`
- 路径 B：`n05-b-chain.json` SHA256 `a1aeb1e558a18cd5046d9e794dd9ef6dcd1482ceb97bf28c3353ab088417da8d`

边界：所有导入只在仓库外隔离根进行，未写正式用户资料根；未验证真实跨模块题位样本
（现有真实批次无该形态，合成测试见 `test_cross_module_compat`）；v2 解析/套路/变式为
B 新交付内容，A 未核对其学科结论，只验软件链路。

## 3. A-N06：README 与 CI（PASS）

README（`README.md`）：
- 先解释口径再更新数字：开篇说明「知识节点文件 = `knowledge/` 下全部已建节点；
  题目草稿 = `questions/` 下可校验题目；多为 draft，需开启「查看待审核内容」，
  不代表审核通过」。
- 更正「29 个知识草稿」为准确口径：**487 分类 / 159 知识节点 / 14 方法 / 12 题目草稿**；
  说明 29 仅为早期数量关系样例子集。
- 补充契约 `G1-D1-R4`、跨模块白名单（决策 0038）、两个只读校验脚本用途，
  以及私有/受限资料不随公开树统计、不提交到公开仓库的边界声明。

CI（`.github/workflows/ci.yml`）：
- 触发：push/PR 到 `main` 与手动触发；权限 `contents: read`。
- 作业：安装 `requirements-desktop.txt` → `scripts/validate.py` →
  `contract_package.py verify --package g1-d1-r4 --root .` →
  `unittest discover -s tests/data` → `-s tests/math` →
  `QT_QPA_PLATFORM=offscreen unittest discover -s tests/desktop` →
  `python -m xc --smoke --data-dir <temp>`。
- 明确声明不覆盖 Windows 原生 Qt 交互、Xournal++ 停靠、Obsidian GUI，这些由人工单独记录，
  不把环境缺失写成跳过验收。CI YAML 已通过 `yaml.safe_load` 解析。

## 4. 当前 HEAD 完整回归（被测 `25268e0` + 本轮 A 增量）

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 结构校验 | `python scripts/validate.py` | PASS 487/159/134/14/12 |
| R4 契约（含目标根） | `contract_package.py verify --package g1-d1-r4 --root .` | PASS，引用 676 |
| B 清单校验器 | `unittest tests.data.test_b_manifest_verify` | 16/16 PASS |
| 数据层全量 | `unittest discover -s tests/data` | **434 项 OK**（1129s） |
| 数学 | `unittest discover -s tests/math` | 25 项 OK |
| 桌面（OFFSCREEN） | `QT_QPA_PLATFORM=offscreen unittest discover -s tests/desktop` | **100 项 OK，skip 1**（原生 windows 类；392s） |
| 脚本语法 | `py_compile` verify_b_manifest / verify_learning_chain | PASS |
| A-N05 链路 | `verify_learning_chain.py`（两条隔离路径） | 各 23/23 PASS |

桌面唯一 skip 为 `tests/desktop/test_native_interaction.py` 的非 windows 平台跳过类；
其 Windows 原生用例需实机单独执行，不由 offscreen 结果替代。

## 5. 回退方法

- A-N01：撤销本轮 `scripts/verify_b_manifest.py` / `tests/data/test_b_manifest_verify.py`
  相对 `25268e0` 的差异即回到校验器首版；无需恢复数据库。
- A-N05：删除 `scripts/verify_learning_chain.py` 即可；隔离根与 user DB 均在仓库外临时目录，
  直接丢弃，不影响公开树。
- A-N06：`git revert` 对应提交即可还原 README 与 CI；无数据迁移。

## 6. 任务结论汇总

`任务ID | 状态 | 改动文件 | 测试命令 | 结果 | 剩余问题`

- A-N01 | PASS | verify_b_manifest.py, test_b_manifest_verify.py | unittest tests.data.test_b_manifest_verify | 16/16 | B 私有清单需按 B 目标根重取哈希
- A-N05 | PASS | scripts/verify_learning_chain.py | verify_learning_chain.py（两条隔离路径） | 23/23 × 2 | 真实跨模块题位样本待 B 新批次
- A-N06 | PASS | README.md, .github/workflows/ci.yml | yaml 解析 + 本地命令复核 | PASS | CI 首次运行需在 GitHub 侧确认
- 完整回归 | PASS | 无新增 | validate/contract/data/math/desktop | 434+25+100 OK | 原生 windows 交互需实机
