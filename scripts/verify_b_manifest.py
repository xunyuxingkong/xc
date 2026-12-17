"""Verify an Agent B handoff manifest (nodes + slot map) against A-side contracts.

只读取交付清单与公开资料根，不修改任何文件；输出的错误只包含 ID/键/计数字段，
不包含题干、选项或答案解析正文。
"""
import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.catalog import MODULES  # noqa: E402
from scripts.validation import CROSS_MODULE_PRIMARY  # noqa: E402

HANDOFF_FILES = ("nodes.jsonl", "slot_map.jsonl")
BASIS_VALUES = frozenset({"rule", "slot_override", "cross_module_politics", "unclassified"})
CLASSIFICATION_VALUES = frozenset({"classified", "unclassified"})
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
REQUIRED_ROW_FIELDS = ("paper_key", "number", "question_key", "module", "primary_node_id",
                       "basis", "matched_label", "answer_status", "content_sha256")


def sha256_of(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_path(base, relative):
    """Resolve a relative path under base; reject absolute paths, .., and symlinks."""
    candidate = Path(relative)
    if not relative or "\x00" in relative or candidate.anchor or ".." in candidate.parts:
        raise ValueError(f"路径越界或为绝对路径：{relative}")
    if ":" in str(relative) or "\\" in str(relative):
        raise ValueError(f"路径含盘符或反斜杠：{relative}")
    target = base
    for part in candidate.parts:
        target = target / part
        if target.is_symlink():
            raise ValueError(f"路径是符号链接：{relative}")
    resolved = target.resolve()
    base_resolved = base.resolve()
    if resolved != base_resolved and base_resolved not in resolved.parents:
        raise ValueError(f"路径解析后超出根目录：{relative}")
    return target


def read_jsonl(path, errors):
    records = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError as error:
            errors.append({"code": "invalid_jsonl", "message": f"{path.name} 第 {line_no} 行：{error}"})
            continue
        if not isinstance(item, dict):
            errors.append({"code": "invalid_jsonl", "message": f"{path.name} 第 {line_no} 行不是对象"})
            continue
        records.append(item)
    return records


def front_matter(path):
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\r?\n(.*?)\r?\n---(?:\r?\n|$)", text, re.S)
    if not match:
        raise ValueError("缺少 front matter")
    data = yaml.safe_load(match.group(1))
    if not isinstance(data, dict):
        raise ValueError("front matter 不是映射")
    return data


def verify_files(manifest_dir, root, manifest, errors):
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        errors.append({"code": "manifest_files_missing", "message": "manifest.files 缺失或为空"})
        return 0
    for name in HANDOFF_FILES:
        if name not in files:
            errors.append({"code": "manifest_file_unlisted", "message": f"manifest.files 缺少 {name}"})
    checked = 0
    valid_entries = []
    for relative, expected in files.items():
        if not isinstance(relative, str) or not relative.strip():
            errors.append({"code": "manifest_file_invalid", "message": f"manifest.files 文件键无效：{relative!r}"})
            continue
        valid_entries.append((relative, expected))
    for relative, expected in sorted(valid_entries, key=lambda item: item[0]):
        if not isinstance(expected, dict):
            errors.append({"code": "manifest_file_invalid", "message": f"{relative} 条目不是对象"})
            continue
        base = root if relative.startswith(("knowledge/", "schemas/")) else manifest_dir
        try:
            path = safe_path(base, relative)
        except ValueError as error:
            errors.append({"code": "unsafe_path", "message": str(error)})
            continue
        if not path.is_file():
            errors.append({"code": "manifest_file_missing", "message": f"清单文件不存在：{relative}"})
            continue
        try:
            data = path.read_bytes()
        except OSError as error:
            errors.append({"code": "manifest_file_unreadable", "message": f"{relative}：{error}"})
            continue
        if "bytes" in expected and (type(expected["bytes"]) is not int or expected["bytes"] != len(data)):
            errors.append({"code": "file_size_mismatch",
                           "message": f"{relative} 大小 {len(data)} 与清单 {expected['bytes']} 不一致"})
        sha_expected = expected.get("sha256")
        if not isinstance(sha_expected, str) or not SHA256_PATTERN.fullmatch(sha_expected):
            errors.append({"code": "manifest_file_invalid", "message": f"{relative} sha256 字段无效"})
        elif sha_expected != hashlib.sha256(data).hexdigest():
            errors.append({"code": "file_hash_mismatch", "message": f"{relative} SHA256 与清单不一致"})
        checked += 1
    return checked


def verify_nodes(manifest_dir, root, manifest, errors):
    path = manifest_dir / "nodes.jsonl"
    records = read_jsonl(path, errors) if path.is_file() else []
    counts = manifest.get("counts") or {}
    by_id = {}
    statuses = Counter()
    knowledge = 0
    methods = 0
    for record in records:
        node_id = record.get("id")
        if not isinstance(node_id, str) or not node_id.strip():
            errors.append({"code": "node_id_missing", "message": "节点记录缺少 ID"})
            continue
        if node_id in by_id:
            errors.append({"code": "node_duplicate", "message": f"节点 ID 重复：{node_id}"})
            continue
        if (not isinstance(record.get("status"), str) or not record["status"].strip()
                or (record.get("module") is not None and not isinstance(record["module"], str))):
            errors.append({"code": "node_field_invalid", "message": f"节点 {node_id} 状态或模块类型错误"})
            continue
        by_id[node_id] = record
        statuses[record.get("status")] += 1
        relative = record.get("file")
        if not isinstance(relative, str) or not relative.startswith("knowledge/"):
            errors.append({"code": "node_file_invalid", "message": f"节点 {node_id} 的 file 不在 knowledge/ 下"})
            continue
        try:
            node_path = safe_path(root, relative)
        except ValueError as error:
            errors.append({"code": "unsafe_path", "message": f"{node_id}：{error}"})
            continue
        if not node_path.is_file():
            errors.append({"code": "node_file_missing", "message": f"节点 {node_id} 文件不存在：{relative}"})
            continue
        try:
            data = node_path.read_bytes()
        except OSError as error:
            errors.append({"code": "node_file_unreadable", "message": f"节点 {node_id} 读取失败：{error}"})
            continue
        if hashlib.sha256(data).hexdigest() != record.get("file_sha256"):
            errors.append({"code": "node_file_hash_mismatch", "message": f"节点 {node_id} 文件哈希与记录不一致"})
        try:
            meta = front_matter(node_path)
        except (ValueError, yaml.YAMLError) as error:
            errors.append({"code": "node_front_matter_invalid", "message": f"节点 {node_id}：{error}"})
            continue
        if meta.get("id") != node_id:
            errors.append({"code": "node_id_mismatch", "message": f"节点 {node_id} 与文件 ID 不一致"})
        if meta.get("status") != record.get("status"):
            errors.append({"code": "node_status_mismatch",
                           "message": f"节点 {node_id} 状态 {record.get('status')} 与文件不一致"})
        module = meta.get("module")
        if module != record.get("module"):
            errors.append({"code": "node_module_mismatch",
                           "message": f"节点 {node_id} 模块 {record.get('module')} 与文件不一致"})
        if module is None:
            methods += 1
            if not relative.startswith("knowledge/methods/"):
                errors.append({"code": "node_file_invalid", "message": f"方法 {node_id} 文件不在 knowledge/methods/ 下"})
        else:
            knowledge += 1
            if not isinstance(module, str) or module not in MODULES:
                errors.append({"code": "node_module_invalid", "message": f"节点 {node_id} 模块不在六模块内：{module}"})
    if counts.get("nodes") != len(records):
        errors.append({"code": "count_mismatch",
                       "message": f"nodes 计数 {len(records)} 与清单 {counts.get('nodes')} 不一致"})
    expected_statuses = {str(key): value for key, value in (counts.get("nodes_by_status") or {}).items()}
    if expected_statuses != {str(key): value for key, value in statuses.items()}:
        errors.append({"code": "count_mismatch", "message": "nodes_by_status 与节点记录不一致"})
    return by_id, {"nodes": len(records), "knowledge_nodes": knowledge, "methods": methods,
                   "statuses": dict(statuses)}


def verify_slots(manifest_dir, manifest, node_map, errors):
    path = manifest_dir / "slot_map.jsonl"
    rows = read_jsonl(path, errors) if path.is_file() else []
    counts = manifest.get("counts") or {}
    basis_counts = Counter()
    cross_rows = 0
    seen_questions = set()
    seen_slots = set()
    used_nodes = set()
    unclassified_rows = 0
    for index, row in enumerate(rows, 1):
        missing = [field for field in REQUIRED_ROW_FIELDS if field not in row]
        if missing:
            errors.append({"code": "slot_field_missing",
                           "message": f"slot_map 第 {index} 行缺字段：{'、'.join(missing)}"})
            continue
        question_key = row["question_key"]
        paper_key = row["paper_key"]
        number = row["number"]
        if not isinstance(question_key, str) or not question_key.strip():
            errors.append({"code": "slot_field_invalid", "message": f"第 {index} 行 question_key 为空"})
        else:
            seen_questions.add(question_key)
        if not isinstance(paper_key, str) or not paper_key.strip():
            errors.append({"code": "slot_field_invalid", "message": f"第 {index} 行 paper_key 为空"})
        if not isinstance(number, int) or isinstance(number, bool) or number < 1:
            errors.append({"code": "slot_field_invalid", "message": f"第 {index} 行题号无效：{number!r}"})
        elif isinstance(paper_key, str) and paper_key.strip():
            slot_key = (paper_key, number)
            if slot_key in seen_slots:
                errors.append({"code": "slot_duplicate", "message": f"卷内题号重复：{paper_key} #{number}"})
            seen_slots.add(slot_key)
        module = row["module"]
        if not isinstance(module, str) or module not in MODULES:
            errors.append({"code": "slot_module_invalid", "message": f"第 {index} 行模块无效：{module}"})
            continue
        basis = row["basis"]
        if not isinstance(basis, str) or basis not in BASIS_VALUES:
            errors.append({"code": "slot_basis_invalid", "message": f"第 {index} 行 basis 无效：{basis}"})
        else:
            basis_counts[basis] += 1
        if basis == "slot_override" and (not isinstance(row.get("override_reason"), str)
                                         or not row["override_reason"].strip()):
            errors.append({"code": "override_reason_missing", "message": f"第 {index} 行 slot_override 缺少理由"})
        # R5: a slot whose source gave no tested-point label is delivered
        # explicitly as unclassified (primary_node_id null, basis
        # "unclassified", matched_label may be empty); never guess a node.
        classification = row.get("classification_status", "classified")
        if classification not in CLASSIFICATION_VALUES:
            errors.append({"code": "slot_classification_invalid",
                           "message": f"第 {index} 行 classification_status 无效：{classification}"})
            classification = "classified"
        unclassified = classification == "unclassified"
        if unclassified:
            unclassified_rows += 1
            if row["primary_node_id"] is not None:
                errors.append({"code": "slot_classification_mismatch",
                               "message": f"第 {index} 行 unclassified 但 primary_node_id 非空"})
            if basis != "unclassified":
                errors.append({"code": "slot_classification_mismatch",
                               "message": f"第 {index} 行 unclassified 但 basis 不是 unclassified"})
            if row.get("cross_module") is True:
                errors.append({"code": "slot_classification_mismatch",
                               "message": f"第 {index} 行 unclassified 但 cross_module 为真"})
        elif basis == "unclassified":
            errors.append({"code": "slot_classification_mismatch",
                           "message": f"第 {index} 行 basis 为 unclassified 但未声明 classification_status"})
        for field in ("primary_node_id", "matched_label", "answer_status"):
            if unclassified and field in ("primary_node_id", "matched_label"):
                continue
            if not isinstance(row[field], str) or not row[field].strip():
                errors.append({"code": "slot_field_invalid", "message": f"第 {index} 行 {field} 为空"})
        if not isinstance(row["content_sha256"], str) or not SHA256_PATTERN.fullmatch(row["content_sha256"]):
            errors.append({"code": "content_sha_invalid", "message": f"第 {index} 行 content_sha256 格式无效"})
        answer = row.get("answer")
        if (not isinstance(answer, list) or not answer
                or any(not isinstance(item, str) or not item.strip() for item in answer)):
            errors.append({"code": "slot_answer_invalid", "message": f"第 {index} 行 answer 为空或格式无效"})
        cross_flag = row.get("cross_module")
        if not isinstance(cross_flag, bool):
            errors.append({"code": "cross_flag_invalid", "message": f"第 {index} 行 cross_module 不是布尔值"})
        if not isinstance(row["primary_node_id"], str):
            continue
        node = node_map.get(row["primary_node_id"])
        if node is None:
            errors.append({"code": "node_missing",
                           "message": f"第 {index} 行主节点不存在：{row['primary_node_id']}"})
            continue
        used_nodes.add(row["primary_node_id"])
        if node.get("status") == "deprecated":
            errors.append({"code": "node_deprecated",
                           "message": f"第 {index} 行引用了废弃节点：{row['primary_node_id']}"})
        node_module = node.get("module")
        if node_module == module:
            cross_expected = False
            if cross_flag is True:
                errors.append({"code": "cross_flag_mismatch",
                               "message": f"{question_key} 标记跨模块但主节点与题目同模块"})
        elif (module, node_module) in CROSS_MODULE_PRIMARY:
            cross_expected = True
            if cross_flag is False:
                errors.append({"code": "cross_flag_mismatch",
                               "message": f"{question_key} 主节点跨模块但未标记"})
        else:
            cross_expected = False
            errors.append({"code": "module_mismatch",
                           "message": f"{question_key} 主知识节点模块不一致：{module} → {node_module}"})
        if cross_expected:
            cross_rows += 1
            if basis == "rule":
                errors.append({"code": "cross_basis_mismatch",
                               "message": f"{question_key} 跨模块但 basis 仍为 rule"})
        elif basis == "cross_module_politics":
            errors.append({"code": "cross_basis_mismatch",
                           "message": f"{question_key} 非跨模块但 basis 为 cross_module_politics"})
    mapped = len(rows)
    if "override" in counts and counts["override"] != basis_counts["slot_override"]:
        errors.append({"code": "count_mismatch", "message": "override 与实际覆盖题位数不一致"})
    if counts.get("mapped") != mapped:
        errors.append({"code": "count_mismatch", "message": f"mapped {mapped} 与清单 {counts.get('mapped')} 不一致"})
    if counts.get("slot_with_label") != mapped - unclassified_rows:
        errors.append({"code": "count_mismatch",
                       "message": "slot_with_label 与 slot_map 已分类行数不一致"})
    if "unclassified" in counts and counts["unclassified"] != unclassified_rows:
        errors.append({"code": "count_mismatch", "message": "unclassified 与实际未分类题位数不一致"})
    if counts.get("slot_empty_label") is not None and counts.get("slots_total") is not None:
        if mapped + counts["slot_empty_label"] != counts["slots_total"]:
            errors.append({"code": "count_mismatch", "message": "slots_total 与 mapped + slot_empty_label 不一致"})
    if {str(key): value for key, value in (counts.get("basis") or {}).items()} != {
            str(key): value for key, value in basis_counts.items()}:
        errors.append({"code": "count_mismatch", "message": "basis 分布与清单不一致"})
    if counts.get("cross_module") != cross_rows:
        errors.append({"code": "count_mismatch",
                       "message": f"cross_module {cross_rows} 与清单 {counts.get('cross_module')} 不一致"})
    for field in ("node_missing", "no_rule"):
        if field in counts and counts[field] not in (0, None):
            errors.append({"code": "count_mismatch", "message": f"清单 {field}={counts[field]}，存在未映射项"})
    return {"slots": len(rows), "unclassified": unclassified_rows,
            "basis": dict(basis_counts), "cross_module": cross_rows,
            "distinct_questions": len(seen_questions), "distinct_papers": len({p for p, _ in seen_slots}),
            "distinct_primary_nodes": len(used_nodes)}


def verify_manifest(manifest_dir, root=ROOT):
    try:
        for name in ("manifest.json", *HANDOFF_FILES):
            safe_path(Path(manifest_dir), name)
        return _verify_manifest(manifest_dir, root)
    except (OSError, ValueError, RuntimeError) as exc:
        return {"label": None, "ok": False, "files_checked": 0,
                "errors": [{"code": "handoff_read_error", "message": f"交付文件读取失败 ({type(exc).__name__})"}]}


def _verify_manifest(manifest_dir, root):
    manifest_dir = Path(manifest_dir)
    root = Path(root)
    errors = []
    manifest_path = manifest_dir / "manifest.json"
    report = {"label": None, "ok": False, "errors": errors, "files_checked": 0}
    if not manifest_path.is_file():
        errors.append({"code": "manifest_missing", "message": f"缺少交接清单：{manifest_path}"})
        return report
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except ValueError as error:
        errors.append({"code": "manifest_invalid", "message": f"manifest.json 无法解析：{error}"})
        return report
    if not isinstance(manifest, dict):
        errors.append({"code": "manifest_invalid", "message": "manifest.json 不是对象"})
        return report
    counts = manifest.get("counts")
    if not isinstance(counts, dict):
        errors.append({"code": "manifest_invalid", "message": "counts 必须是对象"})
        return report
    for key in ("nodes", "mapped", "slot_with_label", "slot_empty_label", "slots_total",
                "cross_module", "override", "no_rule", "node_missing", "nodes_by_status", "basis"):
        if key not in counts:
            errors.append({"code": "manifest_invalid", "message": f"缺少 counts.{key}"})
            return report
        value = counts[key]
        if key in ("nodes_by_status", "basis"):
            valid = isinstance(value, dict) and all(type(n) is int and n >= 0 for n in value.values())
        else:
            valid = type(value) is int and value >= 0
        if not valid:
            errors.append({"code": "manifest_invalid", "message": f"counts.{key} 类型或数值无效"})
            return report
    label = manifest.get("label")
    if not isinstance(label, str) or not label.strip():
        errors.append({"code": "manifest_invalid", "message": "缺少有效的交付标识 label"})
        return report
    report.update(label=label, slots_total=counts["slots_total"], slot_empty_label=counts["slot_empty_label"])
    report["files_checked"] = verify_files(manifest_dir, root, manifest, errors)
    node_map, node_stats = verify_nodes(manifest_dir, root, manifest, errors)
    slot_stats = verify_slots(manifest_dir, manifest, node_map, errors)
    report.update(node_stats)
    report.update(slot_stats)
    report["ok"] = not errors
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="校验 B 侧交付清单与题位映射是否符合 A 侧契约")
    parser.add_argument("--manifest-dir", required=True, type=Path, help="含 manifest.json 的交付目录")
    parser.add_argument("--root", type=Path, default=ROOT, help="公开资料根（默认仓库根）")
    parser.add_argument("--json", action="store_true", help="输出 JSON 报告")
    args = parser.parse_args(argv)
    report = verify_manifest(args.manifest_dir, args.root)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"label={report['label']} ok={report['ok']} files={report['files_checked']} "
              f"nodes={report.get('nodes')} slots={report.get('slots')} "
              f"slots_total={report.get('slots_total')} empty_labels={report.get('slot_empty_label')} "
              f"cross_module={report.get('cross_module')} errors={len(report['errors'])}")
        for error in report["errors"][:20]:
            print(f"  [{error['code']}] {error['message']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
