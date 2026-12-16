# 真题题号与来源定位口径

本文约束知识节点、题目、题位和报告中的真题引用。核心只有一句：**上游题库的连续序号不是原卷题号，二者不得互相冒充。**

## 1. 两个字段

| 字段 | 含义 | 允许值 |
| --- | --- | --- |
| `number_basis` | 当前数字依据哪一种编号 | `original_number` / `source_order` / `unknown` |
| `source_number` | 上游来源中印出的序号，原样保存 | 字符串；不得改写成推算题号 |
| `original_number`（A 已确认契约，2026-12-15） | 官方原卷题号；仅在核对原卷后填写 | 字符串（1–32 字符）或空 |

本批 64 套卷的实际情况：

- 45 套进入 63 个节点的引用，164 处引用全部是 `source_order`；
- 原卷题号已核对 **0 处**；
- 163 处来源明确未收录原卷题号，1 处来源未给题号基准，标 `unknown`，不得补猜；
- 因此 `#70`、`来源序号 70` 只表示上游连续序号，不得写成「原卷第 70 题」。

> 契约状态（2026-12-16 同步）：A 侧已确认 `original_number` 为 occurrence 的可选字段（`schemas/occurrence.schema.json`，string|null，1–32 字符），并在校验中规定 `number_basis=original_number` 时 `source_number` 须为字符串；非原卷依据下 `original_number` 若与 `source_number` 相同会报「来源序号不能作为原卷题号」。因此本批两套卷全部 `number_basis=source_order`、不填 `original_number`，知识节点引用行继续写「原卷题号：未收录」，不得为「填满字段」而回填上游序号。

## 2. 引用行格式

知识节点正文的引用行固定为：

```text
> 真题来源：<卷标题，保留选调/行政执法/上下半年等限定> ｜ 来源序号 <N>（`<paper_key>#<N>`，非原卷题号） ｜ 原卷题号：<已核 N|未收录|待核> ｜ 答案 <字母>（<答案可信度>） ｜ 核图：<已核|免核|待核>
```

要求：

- 「来源序号」与「原卷题号」必须同时出现，缺一即视为引用不完整；
- `paper_key#N` 是机器键，`N` 必须与 `source_number` 相同；
- 原卷题号未知时写「未收录」或「待核」，不写「第 N 题」冒充；
- 答案状态不是 `provided` 时写实际状态（未知、争议、不唯一），不写单一字母。

## 3. 结构化定位

知识节点 front matter 同时保存：

```yaml
source_refs:
- SRC-ZT-CNSC-2026-TONGKAO
source_locators:
- source_id: SRC-ZT-CNSC-2026-TONGKAO
  locator: 第 70 题（上游连续序号，非原卷题号）
  note: STAGE-PAPER-CNSC-2026-TONGKAO#70；原卷题号未收录；答案 D（参考答案与解析结论一致）；核图 免核
```

约束：

- `source_id` 必须已在 `knowledge/sources.yaml` 注册；
- `source_refs` 必须包含每个 `source_locators.source_id`；
- 一个节点引用多卷多题时逐条登记，不用一句「见真题」概括；
- 原卷、题位、题目三层落点由 `questions/paper/`、`questions/occurrence/`、`questions/imported/` 承载，Markdown 引用行只作阅读投影，不作为唯一真值。

## 4. 禁止写法

- `第 70 题` 后接 `#70`，但来源未核原卷题号；
- 用卷内序号推原卷题号；
- 只写卷名俗称，漏掉「选调」「行政执法」「上半年/下半年」；
- 只在正文写来源、front matter 留空；
- 把第三方解析结论写成官方答案。

## 5. 验收

```powershell
python scripts/validate.py
```

校验通过只代表结构、引用和状态一致，不代表原卷题号已核对，也不代表人工审核通过。
