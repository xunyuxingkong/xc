"""Build or verify the read-only G1 contract package for the content agent.

The package freezes everything the second agent needs to adapt its staging
batches without reading the working tree: schema files, the taxonomy, the ID
namespaces already in use, valid and rejected samples, the verification
commands, the migration policy and the compatibility matrix.

    python scripts/contract_package.py build  --output snapshots/contracts/g1-d1-r2
    python scripts/contract_package.py verify --package snapshots/contracts/g1-d1

`verify` checks package integrity. Use `--root` to also compare the target
schema and registries and run the examples on a disposable copy of that root.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

if __package__:
    from .catalog import MODULES, RECORD_TYPES, ROOT, knowledge_paths, markdown, record_schema
    from .validation import ValidationService
else:
    from catalog import MODULES, RECORD_TYPES, ROOT, knowledge_paths, markdown, record_schema
    from validation import ValidationService

VERSION = "G1-D1-R5"
NEW_SCHEMAS = ("occurrence", "analysis", "strategy", "strategy_link", "variation")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git_head():
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


# ---------- 样例 ----------

def sample_paper():
    return {
        "id": "PAPER-SAMPLE-000001", "profile_id": "PROFILE-ORIGINAL-000001", "revision": 1,
        "group_ids": [], "question_ids": ["Q-ORIGINAL-NA-000011"],
        "sequence": ["Q-ORIGINAL-NA-000011"], "source_refs": [], "status": "draft",
        "exam_series": "provincial", "region_code": "CN-SC", "exam_year": 2024,
        "exam_date": None, "session_label": None, "variant_raw": "统考",
        "variant_normalized": "tongkao", "source_nature": "第三方题库整理版本，未认证为原卷",
        "question_number_basis": "source_order", "expected_slots": 2, "observed_slots": 2,
        "completeness": "partial",
    }


def sample_occurrence(**overrides):
    item = {
        "schema_version": 1, "id": "OCC-SAMPLE-000001-001",
        "paper_id": "PAPER-SAMPLE-000001", "slot_key": "S001", "ordinal": 1,
        "source_number": "46", "number_basis": "source_order",
        "original_number": None,
        "module": "quantitative", "module_basis": "overview_table",
        "question_id": "Q-ORIGINAL-NA-000011", "question_revision": 1,
        "completeness": "present", "reason": None,
        "option_key_map": {"A": "A", "B": "B", "C": "C", "D": "D"},
        "answer_in_paper": ["C"], "material_ids": [], "group_id": None,
        "source_locator": {"path": "省考/四川/2024/行测-统考.md", "line_start": 1810, "line_end": 1840},
        "source_ref": None, "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


def sample_missing_slot():
    return sample_occurrence(
        id="OCC-SAMPLE-000001-002", slot_key="S002", ordinal=2, source_number="47",
        question_id=None, question_revision=None, completeness="missing",
        reason="来源未收录本题", option_key_map=None, answer_in_paper=None)


def sample_analysis(**overrides):
    item = {
        "schema_version": 1, "id": "ANA-SAMPLE-000001",
        "question_id": "Q-ORIGINAL-NA-000011", "question_revision": 1,
        "solution_key": "SOL-SAMPLE-STD", "role": "standard", "origin": "own_analysis",
        "layers": {"l3_standard": {"content": "按各和值的有序选取次数相乘后求和。"}},
        "references": ["F-CMB-02-001-01"], "evidence": {"kind": "manual_review"},
        "source_ref": None, "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


def sample_strategy(**overrides):
    item = {
        "schema_version": 1, "id": "STR-SAMPLE-ENG-LCM", "module": "quantitative",
        "title": "工作总量取工期最小公倍数", "method_ids": ["M-001"],
        "node_ids": ["QR-ENG-01-001"], "reference_ids": ["F-ENG-01-001-01"],
        "conditions": ["两人或多人合作同一工作量", "各自效率恒定"],
        "exclusions": ["效率随时间变化时不适用"],
        "steps": ["取各工期最小公倍数为总量", "分别求出各自效率"],
        "counterexamples": [], "source_refs": [], "status": "draft", "version": 1,
    }
    item.update(overrides)
    return item


def sample_strategy_link(**overrides):
    item = {
        "schema_version": 1, "id": "QSL-SAMPLE-000001",
        "question_id": "Q-ORIGINAL-NA-000001", "question_revision": 1,
        "strategy_id": "STR-SAMPLE-ENG-LCM", "solution_key": None, "role": "preferred",
        "applicability": "applicable", "matched_conditions": ["同一工作量", "恒定效率"],
        "evidence": {"kind": "verified_calc"}, "verification": "verified",
        "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


def sample_variation(**overrides):
    item = {
        "schema_version": 1, "id": "VAR-SAMPLE-000001", "module": "quantitative",
        "title": "和值相等模型的变式与反例", "origin": "original",
        "members": [
            {"kind": "question", "id": "Q-ORIGINAL-NA-000011", "relation": "original", "note": None},
            {"kind": "node", "id": "QR-CMB-02-001", "relation": "variant", "note": None},
        ],
        "changed_conditions": ["允许重复选取"], "source_refs": [], "status": "draft", "version": 1,
    }
    item.update(overrides)
    return item


def sample_question_patch():
    """在现有 v2 题目上追加的可选字段，不改变 schema_version。"""
    return {
        "id": "Q-ORIGINAL-NA-000011",
        "add": {
            "answer_status": "provided",
            "answer_dispute_reason": None,
            "node_links": [{"node_id": "QR-CMB-02-001", "relation": "primary",
                            "reason": "题干直接考查和值相等", "status": "draft"}],
        },
        "source": {"type": "exam", "exam": "四川省考", "region": "四川", "year": 2024,
                   "paper": "统考", "number": 55, "reference": "第三方题库整理版本",
                   "verified": False, "verification_state": "unverified"},
    }


def rejected_samples():
    """每条给出必须被拒绝的样例与期望的错误片段。

    拒绝样例一律使用独立的 ID，避免与合法样例互相覆盖而掩盖真正的错误。
    """
    return [
        ("occurrence-unknown-property",
         {"kind": "occurrence", "record": sample_occurrence(id="OCC-REJECT-000001", unknown_field=1)},
         "Additional properties are not allowed"),
        ("occurrence-present-without-question",
         {"kind": "occurrence", "record": sample_occurrence(
             id="OCC-REJECT-000002", question_id=None, question_revision=None,
             completeness="present", option_key_map=None, answer_in_paper=None)},
         "question_id"),
        ("occurrence-missing-without-reason",
         {"kind": "occurrence", "record": sample_occurrence(
             id="OCC-REJECT-000003", question_id=None, question_revision=None,
             completeness="missing", reason=None, option_key_map=None, answer_in_paper=None)},
         "reason"),
        ("occurrence-answer-without-map",
         {"kind": "occurrence", "record": sample_occurrence(id="OCC-REJECT-000004", option_key_map=None)},
         "option_key_map"),
        ("occurrence-answer-mismatch",
         {"kind": "occurrence", "record": sample_occurrence(id="OCC-REJECT-000005", answer_in_paper=["A"])},
         "本卷答案与规范答案不一致"),
        ("occurrence-source-order-as-original",
         {"kind": "occurrence", "record": sample_occurrence(
             id="OCC-REJECT-000006", original_number="46")},
         "来源序号不能作为原卷题号"),
        ("occurrence-original-number-mismatch",
         {"kind": "occurrence", "record": sample_occurrence(
             id="OCC-REJECT-000007", number_basis="original_number", original_number="45")},
         "原卷题号与题号依据不一致"),
        ("analysis-source-origin-without-source",
         {"kind": "analysis", "record": sample_analysis(
             id="ANA-REJECT-000001", origin="source_analysis", source_ref=None)},
         "source_ref"),
        ("analysis-unknown-reference",
         {"kind": "analysis", "record": sample_analysis(
             id="ANA-REJECT-000002", references=["QR-NOPE-01-001"])},
         "引用不存在"),
        ("strategy-link-applicable-unverified",
         {"kind": "strategy_link", "record": sample_strategy_link(
             id="QSL-REJECT-000001", verification="unverified")},
         "可用关联必须经过验证"),
        ("strategy-link-rejected-but-applicable",
         {"kind": "strategy_link", "record": sample_strategy_link(
             id="QSL-REJECT-000002", role="rejected", applicability="applicable")},
         "applicability"),
        ("strategy-reference-outside-node",
         {"kind": "strategy", "record": sample_strategy(
             id="STR-REJECT-000001", reference_ids=["F-DA-RATE-01-001-01"])},
         "不属于所引用的知识节点"),
        ("strategy-cross-module-node",
         {"kind": "strategy", "record": sample_strategy(
             id="STR-REJECT-000002", node_ids=["DA-RATE-01-001"])},
         "模块不一致"),
        ("variation-without-original",
         {"kind": "variation", "record": sample_variation(id="VAR-REJECT-000001", members=[
             {"kind": "question", "id": "Q-ORIGINAL-NA-000011", "relation": "variant", "note": None},
             {"kind": "node", "id": "QR-CMB-02-001", "relation": "variant", "note": None}])},
         "必须包含原始成员"),
        ("question-provided-with-empty-answer",
         {"kind": "question", "patch": {"id": "Q-ORIGINAL-NA-000011",
                                        "add": {"correct_answer": []}}},
         "non-empty"),
        ("question-disputed-with-grading",
         {"kind": "question", "patch": {"id": "Q-ORIGINAL-NA-000001",
                                        "add": {"answer_status": "unknown", "correct_answer": [],
                                                "answer_dispute_reason": "来源未给出答案",
                                                "grading": {"answers": ["6"], "units": ["天"],
                                                            "tolerance": 0}}}},
         "grading"),
    ]


# ---------- 清单 ----------

def id_inventory(root):
    nodes, methods, references = {}, {}, {}
    for module, path in knowledge_paths(root):
        meta, _ = markdown(path.read_text(encoding="utf-8"))
        nodes[meta["id"]] = {"module": meta["module"], "status": meta["status"],
                             "title": meta["title"], "category_id": meta["category_id"],
                             "model_id": meta["model_id"], "kind": meta.get("kind"),
                             "path": path.relative_to(root).as_posix(),
                             "question_ids": meta["question_ids"]}
        for field in ("formulas", "rules"):
            for item in meta.get(field, []):
                references[item["id"]] = {"node_id": meta["id"], "field": field}
    for path in sorted((root / "knowledge/methods").glob("*.md")):
        meta, _ = markdown(path.read_text(encoding="utf-8"))
        methods[meta["id"]] = {"title": meta.get("title"), "status": meta.get("status")}
    result = ValidationService(root).validate()
    if result.errors:
        raise ValueError("目标资料未通过校验：" + result.errors[0])
    records = {kind: sorted(records) for kind, records in sorted(result.records.items())}
    records["question"] = sorted(result.questions)
    return {"nodes": nodes, "methods": methods, "references": references, "records": records}


def schema_files(root):
    return sorted((root / "schemas").glob("*.json"))


def value_digest(value):
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":")).encode("utf-8"))


def snapshots(root, inventory):
    return {
        "schemas": value_digest({path.name: json.loads(path.read_text(encoding="utf-8-sig"))
                                 for path in schema_files(root)}),
        "taxonomy": value_digest(yaml.safe_load((root / "knowledge/taxonomy.yaml").read_bytes())),
        "sources": value_digest(yaml.safe_load((root / "knowledge/sources.yaml").read_bytes())),
        "ids": value_digest(inventory),
    }


def build(output):
    output = Path(output)
    inventory = id_inventory(ROOT)
    fingerprints = snapshots(ROOT, inventory)
    output.mkdir(parents=True)
    (output / "schemas").mkdir()
    (output / "ids").mkdir()
    (output / "samples/valid").mkdir(parents=True)
    (output / "samples/rejected").mkdir(parents=True)

    files = {}
    for path in schema_files(ROOT):
        name = f"schemas/{path.name}"
        data = path.read_bytes().replace(b"\r\n", b"\n")
        (output / name).write_bytes(data)
        files[name] = digest(data)
    taxonomy = ROOT / "knowledge/taxonomy.yaml"
    shutil.copyfile(taxonomy, output / "taxonomy.yaml")
    files["taxonomy.yaml"] = digest(taxonomy.read_bytes())
    sources = ROOT / "knowledge/sources.yaml"
    shutil.copyfile(sources, output / "sources.yaml")
    files["sources.yaml"] = digest(sources.read_bytes())

    for name, value in inventory.items():
        target = output / "ids" / f"{name}.json"
        target.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8")
        files[f"ids/{name}.json"] = digest(target.read_bytes())

    valid = {
        "paper-with-slots.json": sample_paper(),
        "occurrence-present.json": sample_occurrence(),
        "occurrence-missing.json": sample_missing_slot(),
        "analysis-own.json": sample_analysis(),
        "analysis-shortcut.json": sample_analysis(
            id="ANA-SAMPLE-000002", solution_key="SOL-SAMPLE-FAST", role="shortcut",
            layers={"l4_shortcut": {"content": "直接套用和值次数分布表。"}}),
        "strategy.json": sample_strategy(),
        "strategy-link.json": sample_strategy_link(),
        "variation.json": sample_variation(),
        "question-optional-fields.json": sample_question_patch(),
    }
    for name, value in valid.items():
        target = output / "samples/valid" / name
        target.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8")
        files[f"samples/valid/{name}"] = digest(target.read_bytes())

    expectations = []
    for name, payload, expected in rejected_samples():
        target = output / "samples/rejected" / f"{name}.json"
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8")
        files[f"samples/rejected/{name}.json"] = digest(target.read_bytes())
        expectations.append({"sample": f"samples/rejected/{name}.json", "expect": expected})
    target = output / "samples/rejected/expectations.json"
    target.write_text(json.dumps(expectations, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    files["samples/rejected/expectations.json"] = digest(target.read_bytes())

    readme = output / "README.md"
    readme.write_text(_readme(inventory), encoding="utf-8")
    files["README.md"] = digest(readme.read_bytes())
    for name in files:
        path = output / name
        data = path.read_bytes().replace(b"\r\n", b"\n")
        path.write_bytes(data)
        files[name] = digest(data)

    manifest = {
        "version": VERSION,
        "git_head": git_head(),
        "snapshots": fingerprints,
        "projection_version": _projection_version(),
        "modules": list(MODULES),
        "record_types": list(RECORD_TYPES),
        "record_schemas": {name: record_schema(name) for name in RECORD_TYPES},
        "new_schemas": list(NEW_SCHEMAS),
        "question_schema_version": 2,
        "new_entity_schema_version": 1,
        "counts": {"nodes": len(inventory["nodes"]), "methods": len(inventory["methods"]),
                   "references": len(inventory["references"]),
                   **{kind: len(ids) for kind, ids in inventory["records"].items()}},
        "commands": {
            "validate": "python scripts/validate.py",
            "contract_tests": "python -m unittest tests.data.test_d1_contract",
            "query_tests": "python -m unittest tests.data.test_d1_queries",
            "answer_isolation": "python -m unittest tests.data.test_d1_answer_isolation",
            "importer": "python -m unittest tests.data.test_d1_import_batch",
            "fixture": "python -m unittest tests.data.test_d1_fixture",
            "batch_dry_run": "python scripts/import_batch.py <批次目录> --root <资料根目录>",
            "batch_apply": "python scripts/import_batch.py <批次目录> --root <资料根目录> --apply",
            "batch_apply_private": "python scripts/import_batch.py <批次目录> --private-root <受控资料根> --apply",
        },
        "files": dict(sorted(files.items())),
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def _projection_version():
    sys.path.insert(0, str(ROOT))
    from xc.repository import PROJECTION_VERSION
    return PROJECTION_VERSION


def _readme(inventory):
    return f"""# G1 契约包（{VERSION}）

只读快照，供内容 Agent 在隔离工作区适配 staging 批次。**不要**直接写入本仓库；
正式导入由集成者在用户授权后执行。

## 1. 契约范围

| 项 | 结论 |
| --- | --- |
| 题目 `schema_version` | 保持 **2**，新增字段全部可选，旧题零迁移 |
| 新实体 `schema_version` | 统一 **1** |
| 题位建模 | 单一 `occurrence` 实体（不拆 slot + occurrence 两层） |
| 权威关系 | 题位→题目→知识/方法→套路/解析→变式，全部由 validator 统一校验 |
| 反向表 | 由索引派生，不维护第二份真值 |

## 2. 新增实体与落盘位置

| 实体 | Schema | 落盘 | ID 前缀 |
| --- | --- | --- | --- |
| 原卷题位 | `schemas/occurrence.schema.json` | `questions/occurrence/*.jsonl` | `OCC-` |
| 深度解析 | `schemas/analysis.schema.json` | `questions/analyses/*.jsonl` | `ANA-` |
| 速解套路 | `schemas/strategy.schema.json` | `knowledge/learning/strategies/*.yaml` | `STR-` |
| 题目↔套路 | `schemas/strategy_link.schema.json` | `questions/strategy_links/*.jsonl` | `QSL-` |
| 变式与反例组 | `schemas/variation.schema.json` | `knowledge/learning/variations/*.yaml` | `VAR-` |

`paper` 与 `question` 只做可选字段扩展，见 `schemas/paper.schema.json` 与
`schemas/question.schema.json`。

## 3. 关键语义

- **题位**：`question_id` 可为 `null`，此时 `completeness` 必须为 `missing` 且必须写 `reason`；
  缺题题位永远不生成可计分题。`completeness` 与审核 `status` 正交。
- **题号**：`number_basis` 说明 `source_number` 的依据：`original_number`（已核对原卷号）、
  `source_order`（上游来源序号）或 `unknown`（口径待核）。可选字段 `original_number`
  仅在核对原卷后填写；`source_order` 下不得把来源序号抄作 `original_number`，
  `original_number` 依据时若填写须与 `source_number` 一致；未核对保持 `null`，
  界面显示「来源序号 N（原卷题号未知）」，不得由序号推算原卷题号。旧记录可缺省该字段。
- **选项顺序**：`option_key_map` 是「本卷键 → 规范键」的一一映射；`answer_in_paper`
  必须经映射后与规范答案一致。没有映射时不得登记本卷答案。
- **答案状态**：`answer_status` 取 `provided | unknown | disputed | ambiguous`；
  非 `provided` 时 `correct_answer` 可为空数组、必须写 `answer_dispute_reason`、
  且**不得**登记 `grading`。这类题可阅读、可归类，但不进入自动计分。
- **来源核验**：`source.verification_state` 与 `source.verified` 必须一致；
  草稿允许填写考试信息，只有 `published` 才强制 `verified`。
- **解析**：`origin` 区分 `source_analysis`（第三方，必须登记 `source_ref`）与
  `own_analysis`（自研）；一题多解用 `(question_id, question_revision, solution_key)` 唯一。
- **套路关联**：`applicability=applicable` 必须 `verification=verified` 且至少一条
  `matched_conditions`；`role=rejected` 必须 `applicability=inapplicable`。

## 4. ID 命名空间

已占用前缀：`Q-`、`PAPER-`、`PROFILE-`、`GRP-`、`MAT-`、`ASSET-`、`SRC-`、
`M-`（通用方法）、`F-`（公式）、`R-`（规则）、
知识节点 `{{模块缩写}}-{{分类}}-{{模型}}-{{序号}}`。
新实体前缀见上表，**不要**复用 `M-` 表示具体套路。

现有 ID 清单：`ids/nodes.json`、`ids/methods.json`、`ids/references.json`、`ids/records.json`。

## 5. 样例

- 合法样例：`samples/valid/`
- 拒绝样例与期望错误片段：`samples/rejected/` + `expectations.json`

## 6. 验证命令

```powershell
python scripts/validate.py
python -m unittest tests.data.test_d1_contract
python -m unittest tests.data.test_d1_queries
python -m unittest tests.data.test_d1_answer_isolation
python -m unittest tests.data.test_d1_import_batch
python -m unittest tests.data.test_d1_fixture
```

## 7. 批量导入

```powershell
python scripts/import_batch.py <批次目录> --root <资料根目录>            # dry-run
python scripts/import_batch.py <批次目录> --root <资料根目录> --apply    # 单事务写入
```

批次目录含 `manifest.json`（`format: xc-staging-batch-v1`）与各实体文件。规则：

- 默认 dry-run，输出逐文件 diff 与 SHA256；`--apply` 走既有文件事务，失败整批回滚。
- **整批拒绝**条件：ID 与现有内容冲突、批次内 ID 重复、引用缺失、Schema 不合法、
  路径越界、现有资料本身未通过校验。
- 不自动升 `published`；已是 `published`/`deprecated` 的记录直接拒绝。
- 题目可关联仍有效的草稿、已核验或已发布节点，导入器补齐节点的反向 `question_ids`。
- 附件只能写入 `questions/assets/`，超过 25 MiB 或 SHA256 不符即拒绝。
- 受限批次用 `--private-root <受控资料根> --apply` 写入。确认可公开再分发的
  第三方资料用 `--root <资料根> --public-approved --apply` 写入。
- 批次可在清单中提供 `target_hashes`，以目标相对路径映射每个待写文件的
  dry-run `before`（文件尚不存在时为 `null`），写入范围或字节哈希不符即拒绝。

## 8. 迁移策略

- 现有 {len(inventory['records'].get('question', []))} 道题、
  {len(inventory['records'].get('paper', []))} 张卷、{len(inventory['nodes'])} 个知识节点
  **不需要迁移**：全部新增字段可选，`schema_version` 不变。
- 没有题位记录的旧卷继续按 `sequence` 校验；有题位记录的卷按题位守恒校验。
- 索引投影版本为 `{_projection_version()}`，旧索引会在下次刷新时自动重建；
  用户学习库 `data/user.sqlite3` 不受影响。

## 9. 兼容矩阵

| 场景 | 行为 |
| --- | --- |
| 旧题（无 `answer_status`） | 视为 `provided`，可计分 |
| 旧卷（无题位） | 按 `sequence` 校验，`paper_slots` 返回 0 |
| 新卷（有题位） | 题位守恒：题位题目集合 = 卷投影题目集合 |
| 旧题位（无 `original_number`） | 原卷题号未核，按 `number_basis` 显示来源序号或口径待核 |
| 同时登记原卷号与来源序号 | `original_number` 与 `source_number` 分开保存，不互相推算 |
| 缺题题位 | 保留在原卷顺序中，`question` 为 `null` |
| 非 `provided` 答案 | 可阅读、可归类，练习与模考入口拒绝 |
| 未核实来源的草稿 | 允许填写考试信息 |
| 未核实来源的已发布题 | 拒绝 |

## 10. 变更通知

本包冻结后，任何 Schema、ID 命名空间或校验规则的变化都必须先通知内容 Agent，
不得单方面变更后继续导入。版本号与全部文件哈希见 `manifest.json`。

`verify --package <契约包>` 校验包内完整性。加上 `--root <资料根>`
会核对 Schema、分类、来源注册表及 ID 清单，再运行样例。新增来源可以改变来源和
ID 摘要，无需变更 Schema。批次 `target_hashes` 另行核对目标文件的实际字节。
"""


def verify(package, root=None):
    package = Path(package).resolve()
    manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    for name, expected in manifest["files"].items():
        path = package / name
        if path.resolve() != path or not path.is_relative_to(package):
            problems.append(f"包内路径越界或包含链接 {name}")
        elif not path.is_file():
            problems.append(f"缺少文件 {name}")
        else:
            data = path.read_bytes()
            if digest(data) != expected and digest(data.replace(b"\r\n", b"\n")) != expected:
                problems.append(f"哈希不符 {name}")
    listed = set(manifest["files"]) | {"manifest.json"}
    for path in sorted(package.rglob("*")):
        if path.is_file() and path.relative_to(package).as_posix() not in listed:
            problems.append(f"包内存在未登记文件 {path.relative_to(package).as_posix()}")

    if problems or root is None:
        return problems

    root = Path(root).resolve()
    inventory = id_inventory(root)
    actual = snapshots(root, inventory)
    expected = manifest.get("snapshots")
    if expected is None:
        frozen_inventory = {name: json.loads((package / "ids" / f"{name}.json").read_text(encoding="utf-8"))
                            for name in inventory}
        expected = {
            "schemas": value_digest({path.name: json.loads(path.read_text(encoding="utf-8-sig"))
                                     for path in schema_files(package)}),
            "taxonomy": value_digest(yaml.safe_load((package / "taxonomy.yaml").read_bytes())),
            "ids": value_digest(frozen_inventory),
        }
        problems.append("历史包未冻结完整来源记录，无法确认来源注册表一致")
    for name, fingerprint in expected.items():
        if actual.get(name) != fingerprint:
            problems.append(f"目标根快照不同 {name}：包内 {fingerprint}，目标 {actual.get(name)}")
    if problems:
        return problems
    return verify_samples(package, root)


def verify_samples(package, source_root):
    problems = []
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary) / "repo"
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(source_root / name, root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))
        baseline = ValidationService(root).validate()
        if baseline.errors:
            problems.append("基线资料未通过校验：" + baseline.errors[0])

        valid = json.loads((package / "samples/valid/paper-with-slots.json").read_text(encoding="utf-8"))
        write_jsonl(root, "questions/paper/sample.jsonl", [valid])
        write_jsonl(root, "questions/occurrence/sample.jsonl", [
            json.loads((package / "samples/valid/occurrence-present.json").read_text(encoding="utf-8")),
            json.loads((package / "samples/valid/occurrence-missing.json").read_text(encoding="utf-8"))])
        write_jsonl(root, "questions/analyses/sample.jsonl", [
            json.loads((package / "samples/valid/analysis-own.json").read_text(encoding="utf-8")),
            json.loads((package / "samples/valid/analysis-shortcut.json").read_text(encoding="utf-8"))])
        write_jsonl(root, "questions/strategy_links/sample.jsonl", [
            json.loads((package / "samples/valid/strategy-link.json").read_text(encoding="utf-8"))])
        write_yaml(root, "knowledge/learning/strategies/STR-SAMPLE-ENG-LCM.yaml",
                   json.loads((package / "samples/valid/strategy.json").read_text(encoding="utf-8")))
        write_yaml(root, "knowledge/learning/variations/VAR-SAMPLE-000001.yaml",
                   json.loads((package / "samples/valid/variation.json").read_text(encoding="utf-8")))
        errors = ValidationService(root).validate().errors
        if errors:
            problems.append("合法样例未通过校验：" + errors[0])

        for entry in json.loads((package / "samples/rejected/expectations.json").read_text(encoding="utf-8")):
            payload = json.loads((package / entry["sample"]).read_text(encoding="utf-8"))
            found = apply_rejected(root, payload)
            if not any(entry["expect"] in message for message in found):
                problems.append(f"拒绝样例未被拒绝：{entry['sample']}（期望包含 {entry['expect']}）")
    return problems


def write_jsonl(root, relative, items):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8")


def write_yaml(root, relative, item):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(item, allow_unicode=True, sort_keys=False), encoding="utf-8")


def apply_rejected(root, payload):
    """把一条拒绝样例写进隔离副本，返回该副本的校验错误。"""
    with tempfile.TemporaryDirectory() as temporary:
        copy = Path(temporary) / "repo"
        shutil.copytree(root, copy)
        kind = payload["kind"]
        if kind == "question":
            patch = payload["patch"]
            for path in sorted((copy / "questions").rglob("*.jsonl")):
                lines = path.read_text(encoding="utf-8").splitlines()
                changed = False
                for index, line in enumerate(lines):
                    if not line.strip():
                        continue
                    item = json.loads(line)
                    if item.get("id") == patch["id"]:
                        item.update(patch["add"])
                        lines[index] = json.dumps(item, ensure_ascii=False)
                        changed = True
                if changed:
                    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        elif kind == "strategy":
            write_yaml(copy, f"knowledge/learning/strategies/{payload['record']['id']}.yaml", payload["record"])
        elif kind == "variation":
            write_yaml(copy, f"knowledge/learning/variations/{payload['record']['id']}.yaml", payload["record"])
        else:
            folder = {"occurrence": "occurrence", "analysis": "analyses",
                      "strategy_link": "strategy_links"}[kind]
            write_jsonl(copy, f"questions/{folder}/rejected.jsonl", [payload["record"]])
        return ValidationService(copy).validate().errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build", "verify"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--package", type=Path)
    parser.add_argument("--root", type=Path, help="同时核对目标资料根的快照和样例")
    args = parser.parse_args()
    if args.action == "build":
        if args.output is None:
            parser.error("build 必须指定新的 --output 目录")
        manifest = build(args.output)
        print(f"已生成契约包 {manifest['version']} -> {args.output}")
        print(f"  {len(manifest['files'])} 个文件，git HEAD {manifest['git_head'] or '未知'}")
        return
    package = args.package or args.output or ROOT / "snapshots/contracts/g1-d1"
    problems = verify(package, args.root)
    if problems:
        for problem in problems:
            print(f"  ✗ {problem}")
        raise SystemExit(f"契约包校验失败，共 {len(problems)} 项")
    print("包内完整性、目标根快照与样例校验通过" if args.root else "包内完整性校验通过")


if __name__ == "__main__":
    main()
