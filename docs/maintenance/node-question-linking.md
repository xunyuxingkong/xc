# 知识节点与题目的关联机制

- 结论日期：2026-12-14
- 适用版本：schema v3
- 相关决策：`docs/decisions/0007`（审核状态）、`docs/decisions/0037`（空考点口径）

## 1. 先说结论

题库里同时存在两种"题"，它们的关联方式完全不同，不能用一句话概括：

| | 原创题 | 真题位 |
|---|---|---|
| 数据实体 | `questions/**/*.jsonl` 里的 question 对象 | 原卷里的一个题位（paper occurrence） |
| 有 ID | 有，如 `Q-ORIGINAL-NA-000001` | 有 occurrence ID，但**不一定有 question 对象** |
| 与节点关联 | `question_ids` ↔ `primary_node_id` 双向显式 ID | **无产品侧关联**，只有知识库侧的考点标签映射 |
| 当前数量 | 11 个节点、约 16 条 | 7575 个题位，其中 7192 个有考点标签 |

**所以「覆盖率 94.9%」与「界面上能点开多少练习」是两件不同的事，不能互相换算。**

## 2. `question_ids` 的性质

- **必填**：`schemas/knowledge.schema.json` 的 `required` 含 `question_ids`。
- **可为空**：schema 只要求是字符串数组，不要求非空。所以 `question_ids: []` 是合法值，不是缺字段。
- **填了就必须双向一致**：`scripts/validation.py` 两条互查——

  - 节点的 `question_ids` 里每个 id 必须在题库中存在，且该题的 `primary_node_id` / `related_node_ids` 必须回指本节点；
  - 反过来，题目的每个 `primary_node_id` / `related_node_ids` 也必须在节点的 `question_ids` 里出现。

  任一侧缺一边就报错（"题目未反向引用" / "知识未反向引用题目"）。

- **不得为了好看而填**：真题位没有 question 对象，就没有可填的 id。硬填一个自造的 id 会被上面两条校验拦住；把真题位当题目批量导入属于产品侧决策，不是知识库能单方面做的。

## 3. 节点 → 练习：真实代码路径

```
knowledge/**/*.md (frontmatter question_ids)
        │
        ▼  xc/learning/handbook.py:349
for qid in meta["question_ids"]:
    if self.repo.get("question", qid, drafts=...):   ← 这里有存在性判断
        显示「关联题目 · {qid}」
```

也就是说：**`question_ids` 为空或题目不存在时，界面上不报错、不显示占位，只是这一栏没有内容。** 这解释了为什么 162 个节点里有 151 个在"关联题目"区是空的——不是渲染坏了，是确实没有挂题。

## 4. 题目 → 节点：真实代码路径

题目记录自带 `primary_node_id`（唯一主节点）与 `related_node_ids`（关联节点），学习面板的"主考点 / 关联知识"两栏直接读这两个字段（`xc/learning_panel.py:367`）。

## 5. 真题位的处境

原卷题位存在 `paper_occurrences` 表里，字段含 `question_id`，**允许为 NULL**：

```sql
CREATE TABLE paper_occurrences (
    paper_id, ordinal, slot_key, occurrence_id,
    question_id,          -- 可为 NULL：该题位没有对应题目对象
    question_revision, module, completeness, status, payload
)
```

`xc/learning/analytics.py` 对此有明确处理原则，写在模块注释里：

> Every number comes from an indexed paper slot or a verified strategy relation.
> **A slot without a question is reported as a gap, never filled.**

即：缺题的卷位按"缺口"如实统计，不用估算补齐。这与 `0037` 对空考点题位的处置原则一致——**承认缺口，不猜**。

## 6. 那么「覆盖命中但界面找不到题」成立吗

**成立，而且是当前架构的必然结果，不是 bug。**

- 知识库侧的覆盖统计，是把「考点标签」按规则匹配到「节点」，输入是标签字符串，不要求存在题目对象；
- 产品侧的点开练习，要求存在 question 对象并带 `question_id`。

7575 个真题位目前只有卷位、没有题目对象，所以：**任何真题位都不可能从节点界面点开**，无论覆盖率多高。

这不是本轮引入的，也不是 B3/B4 造成的；B 批次的建节点行为没有改变这一点（新增节点同样 `question_ids: []`）。

## 7. 要打通的话，需要什么

这属于接口/产品变更，按 `docs/roadmap/Agent_B_Next_Step_Plan_20261214.md` §5.2 与 §11，B 不单方面做，需要 A/B 协调：

1. **A 侧**：决定真题位是否升格为 question 对象（或提供"按 occurrence 直出练习"的读取路径）；
2. **B 侧**：提供「考点标签 → 节点」的映射表（现为私有 `tools/kaodian_map.py` 的 RULES），并保证一条题位只映射到一个主节点；
3. **共同**：确定"一条真题位被多个节点命中"时的主归属规则（复合标签取第一个子考点，已是现状）；
4. **校验**：若真题位升格为 question 对象，`validation.py` 的双向一致性校验可直接复用，无需新造字段。

在此之前，B 侧不写任何指向真题位的 `question_ids`。

## 8. 复现方式

```bash
# 节点声明的题目总数（应为 0 或全部可解析）
py -3.9 scripts/validation.py

# 原创题按主节点分布
py -3.9 - <<'EOF'
import glob, json
for f in glob.glob('questions/**/*.jsonl', recursive=True):
    for line in open(f, encoding='utf-8'):
        if line.strip():
            q = json.loads(line)
            print(q.get('primary_node_id'), q.get('id'))
EOF
```
