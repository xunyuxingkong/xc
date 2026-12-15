# B-JINT-002：草稿题主考点指向已弃用节点，反查失败且题目笔记悬空链接

- 级别：P2（非核心功能缺陷，但导致本轮联合测试结论为 FAIL）
- 归属：Agent B（题库数据 / 知识数据）
- 发现用例：INT-PAPER-005 / INT-OBS-002（见 `docs/reports/integration/INT-20261215-075703.md`）
- 被测版本：A 软件提交 `8775f4132ed4be5885e775fdf76d6b03353f470a`（main HEAD）；B 数据提交 `7774a553f842b1489f4b7bb8f15e376aa81d3444`；知识 Vault 快照 `vault-73db866be47b`
- 环境：Windows 11 / Python 3.13.14 / PySide6 6.8.3 / SQLite 3.53.1

## 复现

```bash
git checkout 8775f4132ed4be5885e775fdf76d6b03353f470a
# 隔离副本刷新索引后反查 Q-ORIGINAL-NA-000007 的主考点
python - <<'PY'
import json, pathlib, shutil, tempfile
from xc.repository import Repository
src = pathlib.Path('.').resolve()
tmp = pathlib.Path(tempfile.mkdtemp())
for name in ('knowledge', 'questions', 'schemas'):
    shutil.copytree(src / name, tmp / name,
                    ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
(tmp / 'data').mkdir()
repo = Repository(tmp, tmp / 'data/index.sqlite3')
print('refresh errors:', len(repo.refresh().errors))
print('primary node:', repo.get('node', 'GK-SCI-01-001', drafts=True))
PY
```

或直接查看联合测试报告 `INT-20261215-075703` 的 INT-PAPER-005、INT-OBS-002 两项。

## 预期

每道题（含草稿题）的主考点与关联知识点均可经 `Repository.get('node', ...)` 反查解析；
知识投影生成的题目笔记中所有 WikiLink 都能解析到已生成的知识点笔记。

## 实际

- `questions/original/v2-samples.jsonl` 第 2 行 `Q-ORIGINAL-NA-000007`（状态 `draft`）的
  `primary_node_id` 为 `GK-SCI-01-001`，`related_node_ids` 为空。
- `knowledge/general_knowledge/GK-SCI/GK-SCI-01/GK-SCI-01-001.md` 的 front matter `status: deprecated`，
  `knowledge/taxonomy.yaml` 中该节点同样标记为 `status: deprecated`。
- 索引不收录已弃用节点：`Repository.get('node', 'GK-SCI-01-001', drafts=True)` 返回 `None`
  （本轮 339 个已索引节点中无此 ID；其余题目主考点与关联知识全部可反查）。
- 连带结果：
  - INT-PAPER-005：`Q-ORIGINAL-NA-000007 primary=GK-SCI-01-001` 反查失败；
  - INT-OBS-002：知识投影在题目笔记中写出 `[[GK-SCI-01-001]]`，目标笔记不存在，产生 1 条悬空 WikiLink
    （INT-OBS-005 也以「既有悬空链接不扩散」记录了该条）。

## 处理边界

A 未修改 `knowledge/`、`questions/` 下任何正式文件，也未放宽 INT-PAPER-005 / INT-OBS-002 的断言；
仅在测试隔离副本里使用该数据。建议 B 二选一处理：

1. 将 `Q-ORIGINAL-NA-000007` 的主考点迁移到现行节点（如 `GK-SCI-01-002` 或新建「单位与物理量」现行节点），
   同步 `question_revision` 并按审核流程确认；
2. 若 `GK-SCI-01-001` 应继续使用，则按 schema v3 恢复其状态（`draft`/`verified` 并补齐审核字段）并同步 taxonomy。

修复后需：

1. 重跑 `python scripts/validate.py`；
2. 重跑联合测试，确认 INT-PAPER-005、INT-OBS-002 通过且无新增悬空 WikiLink；
3. 用新的 A/B Commit SHA 生成新的 `integration_run_id`。

修复 Commit：`56829fe19695f02015b2f1d4131a0f636f8583ff`（B 侧修复：按方案 1 将 `Q-ORIGINAL-NA-000007` 主考点迁至现行节点 `GK-SCI-01-002`，`revision` 1→2；同步两节点 `question_ids`、`BOOK-GK-FOUNDATION.yaml` 课程引用；`validate.py` 通过 487/159/134/14/12）。
