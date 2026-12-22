"""Import one staging batch as a single validated transaction.

A batch directory holds a manifest plus one JSONL (or YAML) file per entity
kind. The importer is dry-run by default: it reports the per-file diff and the
resulting hashes without touching the repository. `--apply` writes the same
plan through the existing file transaction, so a failure rolls the whole batch
back.

Nothing is promoted to `published`; a record that is already published or
deprecated is refused. Any ID conflict, missing reference, schema error or
path escape rejects the entire batch.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path, PurePosixPath

import yaml

if __package__:
    from .catalog import RECORD_TYPES, ROOT, read_jsonl, record_schema
    from .migrate_v1_to_v2 import apply
    from .validation import ValidationService
else:
    from catalog import RECORD_TYPES, ROOT, read_jsonl, record_schema
    from migrate_v1_to_v2 import apply
    from validation import ValidationService
    sys.path.insert(0, str(ROOT))

from xc.file_transactions import pending, target_path

FORMAT = "xc-staging-batch-v1"
IMPORTABLE_STATUS = {"draft", "verified"}
# New questions may hang off any knowledge node that is still in use. The batch
# only appends the reverse link; it never rewrites a node's body or status.
LINKABLE_NODE_STATUS = {"draft", "verified", "published"}
# Schema name -> folder under questions/. The catalogue's record type is the
# folder name, which is not always the schema name.
JSONL_FOLDERS = {"question": "imported", **{record_schema(name): name for name in RECORD_TYPES}}
# Schema name -> folder under knowledge/learning/, one declaration per file.
YAML_FOLDERS = {"strategy": "strategies", "variation": "variations"}
SOURCE_REGISTRY = "knowledge/sources.yaml"
# Companion revision files: full replacement records for IDs that already
# exist in the root (e.g. a paper whose observed_slots/completeness changed
# after a补交 batch, or questions with corrected node_links reasons). They
# are recognised by convention filename so batch manifests (and their
# hashes) stay untouched. A revision must carry revision = existing + 1.
REVISION_FILES = {"paper": ("paper_revision.jsonl", "paper_revisions.jsonl"),
                  "question": ("question_revision.jsonl", "question_revisions.jsonl"),
                  "strategy_link": ("strategy_link_revision.jsonl",
                                    "strategy_link_revisions.jsonl")}
# Knowledge files are edited on Windows too, so front matter is matched with
# either line ending and rewritten in the style the file already uses.
FRONT_MATTER = re.compile(r"^(?:\ufeff)?---\r?\n(.*?)\r?\n---\r?\n", re.S)


def _split_front_matter(raw):
    """Return ``(meta, body, newline)``; the body is copied through untouched."""
    text = raw.decode("utf-8")
    match = FRONT_MATTER.match(text)
    if not match:
        raise ValueError("知识节点缺少可解析的 front matter")
    meta = yaml.safe_load(match.group(1))
    if not isinstance(meta, dict):
        raise ValueError("知识节点 front matter 不是对象")
    newline = "\r\n" if "\r\n" in match.group(0) else "\n"
    return meta, text[match.end():], newline


def _join_front_matter(meta, body, newline):
    dump = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True)
    if newline == "\r\n":
        dump = dump.replace("\n", "\r\n")
    return ("---" + newline + dump + "---" + newline + body).encode("utf-8")


def _digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def _safe_relative(name, *, allowed=None):
    if not isinstance(name, str) or not name:
        raise ValueError("批次文件路径无效")
    relative = PurePosixPath(name)
    if (relative.is_absolute() or ".." in relative.parts or "\\" in name or ":" in name
            or any(part.startswith(".") for part in relative.parts)):
        raise ValueError(f"批次文件路径越界：{name}")
    if allowed is not None and relative.parts[0] not in allowed:
        raise ValueError(f"批次文件路径不在允许范围：{name}")
    return relative


def _batch_file(directory, name):
    relative = _safe_relative(name)
    path = directory / relative
    if path.is_symlink() or not path.resolve().is_relative_to(directory):
        raise ValueError(f"批次文件越界或为链接：{name}")
    if not path.is_file():
        raise ValueError(f"批次文件不存在：{name}")
    return path


def load_manifest(directory):
    path = directory / "manifest.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError("批次目录缺少 manifest.json")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise ValueError(f"无法读取批次清单：{error}") from error
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        raise ValueError(f"批次清单格式必须为 {FORMAT}")
    batch_id = manifest.get("batch_id")
    if not isinstance(batch_id, str) or not batch_id or not batch_id.replace("-", "").isalnum():
        raise ValueError("批次清单缺少有效的 batch_id")
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise ValueError("批次清单缺少 files")
    if not files and not any((directory / name).is_file()
                             for names in REVISION_FILES.values() for name in names):
        raise ValueError("批次清单缺少 files 且无伴随修订文件")
    # Companion revisions are recognised by filename; some batches (K6-ZT-039)
    # also declare them in files. Accept that declaration and drop it here so
    # the companion mechanism applies each revision exactly once.
    for kind, names in REVISION_FILES.items():
        for declared in (f"{kind}_revision", f"{kind}_revisions"):
            if declared in files:
                value = files[declared]
                listed = value if isinstance(value, list) else [value]
                if not listed or any(name not in names for name in listed):
                    raise ValueError(f"批次清单 {declared} 只能声明伴随修订文件 {names}")
                files = {k: v for k, v in files.items() if k != declared}
    # Plural alias used by link-only batches (K6-ZT-038); canonical kind is singular.
    if "strategy_links" in files:
        if "strategy_link" in files:
            raise ValueError("批次清单 strategy_link 与 strategy_links 不能同时声明")
        files = {("strategy_link" if k == "strategy_links" else k): v for k, v in files.items()}
    known = set(JSONL_FOLDERS) | set(YAML_FOLDERS) | {"source"}
    unknown = set(files) - known
    if unknown:
        raise ValueError(f"批次清单包含未知实体：{', '.join(sorted(unknown))}")
    assets = manifest.get("assets", [])
    if not isinstance(assets, list):
        raise ValueError("批次清单的 assets 必须是数组")
    distribution = manifest.get("distribution", "unspecified")
    if distribution not in ("unspecified", "private", "public"):
        raise ValueError("distribution 必须是 private 或 public")
    target_hashes = manifest.get("target_hashes")
    if target_hashes is not None and (not isinstance(target_hashes, dict) or any(
            value is not None and (not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value))
            for value in target_hashes.values())):
        raise ValueError("target_hashes 必须为路径到 SHA-256 或 null 的映射")
    return batch_id, files, assets, distribution, target_hashes


def _read_records(directory, name):
    path = _batch_file(directory, name)
    records = []
    for number, item, issue in read_jsonl(path.read_text(encoding="utf-8-sig")):
        if issue:
            raise ValueError(f"{name} 第 {number} 行：{issue}")
        records.append((number, item))
    return records


def _json_line(item):
    return json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"


def _check_record(kind, item, where, seen, existing):
    if not isinstance(item, dict) or not isinstance(item.get("id"), str):
        raise ValueError(f"{where}：记录缺少字符串 ID")
    identifier = item["id"]
    if identifier in seen:
        raise ValueError(f"{where}：批次内 ID 重复 {identifier}")
    seen.add(identifier)
    if identifier in existing:
        raise ValueError(f"{where}：ID 与现有内容冲突 {identifier}")
    status = item.get("status")
    if status is not None and status not in IMPORTABLE_STATUS:
        raise ValueError(f"{where}：只导入草稿或已核验记录，实际为 {status}")
    if kind == "question":
        if item.get("schema_version") != 2:
            raise ValueError(f"{where}：题目必须声明 schema_version 2")
        if item.get("status") != "draft":
            raise ValueError(f"{where}：题目必须为草稿")
    if kind in {"occurrence", "analysis", "strategy_link", "strategy", "variation"}:
        if item.get("schema_version") != 1:
            raise ValueError(f"{where}：{kind} 必须声明 schema_version 1")
    if kind == "source" and item.get("verified"):
        raise ValueError(f"{where}：导入的来源不能直接标记为已核实")


def original_question(item):
    source = item.get("source")
    return (isinstance(source, dict) and source.get("type") == "original"
            and not item.get("source_ref") and not item.get("source_locator"))


def check_apply_scope(root, *, private=False, public_approved=False, distribution="unspecified",
                      needs_review=False):
    if private:
        if (root.is_relative_to(ROOT.resolve()) or ROOT.resolve().is_relative_to(root)
                or any((parent / ".git").exists() for parent in (root, *root.parents))):
            raise ValueError("--private-root 必须指向代码仓库之外的受控资料根")
    elif distribution == "private":
        raise ValueError("私有批次写入必须显式指定 --private-root")
    elif needs_review and not public_approved:
        raise ValueError("写入含第三方或未确认分发范围的资料须指定 --private-root，"
                         "或在确认可公开再分发后显式指定 --root 和 --public-approved")


def prepare(root, directory):
    """Plan one batch. Returns (changes, originals, report) without writing."""
    root, directory = Path(root).resolve(), Path(directory).resolve()
    if not directory.is_dir():
        raise ValueError("批次目录不存在")
    # A stopped writer may already have installed some or all of the IDs.
    # Diagnose its journal before validating a potentially mixed snapshot.
    transactions = pending(root / "data/file-transactions")
    if transactions:
        identifier, state = transactions[0]
        raise ValueError(f"存在未完成的文件事务 {identifier}（{state}），"
                         "请确认是否仍在写入，若已中断请先检查并恢复，再重新预演。")
    batch_id, files, assets, distribution, target_hashes = load_manifest(directory)
    service = ValidationService(root)
    current = service.validate()
    if current.errors:
        raise ValueError("现有内容未通过校验，拒绝导入：\n" + "\n".join(current.errors))

    existing = {kind: set(records) for kind, records in current.records.items()}
    existing["question"] = set(current.questions)
    seen, counts, changes, originals = set(), {}, {}, {}
    references, sources = {}, []
    needs_review = bool(assets or set(files) - {"source", "question"})

    def reserve(target):
        if target in changes:
            raise ValueError(f"批次把两个对象写到了同一目标文件：{target}")
        path = target_path(root, target)
        originals[target] = path.read_bytes() if path.exists() else None
        return target

    # A kind may declare several files (strategy/variation are one YAML
    # declaration per file, so a batch needs a list to carry more than one).
    declared = []
    for kind, names in sorted(files.items()):
        if isinstance(names, str):
            names = [names]
        if not isinstance(names, list) or not names or not all(
                isinstance(name, str) and name for name in names):
            raise ValueError(f"批次清单 files.{kind} 必须是文件名或非空文件名数组")
        if len(names) != len(set(names)):
            raise ValueError(f"批次清单 files.{kind} 包含重复文件名")
        declared.extend((kind, name) for name in names)

    for kind, name in declared:
        if kind in YAML_FOLDERS:
            path = _batch_file(directory, name)
            item = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
            if not isinstance(item, dict):
                raise ValueError(f"{name}：声明必须是对象")
            _check_record(kind, item, name, seen, existing.get(kind, set()))
            if item["id"] != path.stem:
                raise ValueError(f"{name}：声明 ID 与文件名不一致")
            target = reserve(f"knowledge/learning/{YAML_FOLDERS[kind]}/{path.name}")
            changes[target] = yaml.safe_dump(item, allow_unicode=True, sort_keys=False).encode("utf-8")
            counts[kind] = counts.get(kind, 0) + 1
            continue

        records = _read_records(directory, name)
        if not records:
            raise ValueError(f"{name}：没有记录")
        lines = []
        for number, item in records:
            where = f"{name} 第 {number} 行"
            # Cross-batch identical asset (same id/sha256/path/media_type,
            # e.g. deputy-provincial and prefecture papers sharing a figure)
            # dedupes instead of conflicting; differing content still conflicts.
            if kind == "asset" and isinstance(item, dict):
                prior = current.records.get("asset", {}).get(item.get("id"))
                if prior is not None:
                    if all(prior.get(k) == item.get(k)
                           for k in ("sha256", "path", "media_type")):
                        if item["id"] in seen:
                            raise ValueError(f"{where}：批次内 ID 重复 {item['id']}")
                        seen.add(item["id"])
                        counts["asset_deduped"] = counts.get("asset_deduped", 0) + 1
                        continue
                    raise ValueError(f"{where}：ID 与现有内容冲突 {item['id']}")
            _check_record(kind, item, where, seen, existing.get(kind, set()))
            if kind == "question":
                needs_review |= not original_question(item)
                for nid in [n for n in [item.get("primary_node_id"),
                                        *item.get("related_node_ids", [])] if n]:
                    node = current.nodes.get(nid)
                    if not node:
                        raise ValueError(f"{where}：知识节点不存在 {nid}")
                    if node["meta"]["status"] not in LINKABLE_NODE_STATUS:
                        raise ValueError(
                            f"{where}：知识节点状态不可关联 {nid}（{node['meta']['status']}）")
                    references.setdefault(nid, []).append(item["id"])
            elif kind == "source":
                sources.append(item)
            lines.append(_json_line(item))
        if kind == "source":
            continue
        target = f"questions/{JSONL_FOLDERS[kind]}/{batch_id}.jsonl"
        if target not in changes:
            reserve(target)
            changes[target] = originals[target] or b""
        changes[target] += "".join(lines).encode("utf-8")
        counts[kind] = counts.get(kind, 0) + len(lines)

    # Companion revisions replace existing records in place, in the same
    # transaction. The whole candidate is validated below, so a revision
    # that breaks references or projections rejects the entire batch.
    for kind, names in REVISION_FILES.items():
        for name in names:
            if not (directory / name).is_file():
                continue
            for number, item in _read_records(directory, name):
                where = f"{name} 第 {number} 行"
                if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                    raise ValueError(f"{where}：修订记录缺少字符串 ID")
                identifier = item["id"]
                if identifier in seen:
                    raise ValueError(f"{where}：批次内 ID 重复 {identifier}")
                seen.add(identifier)
                pool = current.questions if kind == "question" else current.records.get(kind, {})
                existing_record = pool.get(identifier)
                if existing_record is None:
                    raise ValueError(f"{where}：修订目标不存在 {identifier}")
                if item.get("revision") != existing_record.get("revision", 1) + 1:
                    raise ValueError(
                        f"{where}：修订号必须为现有 revision+1"
                        f"（现有 {existing_record.get('revision', 1)}，实际 {item.get('revision')}）")
                status = item.get("status")
                if status is not None and status not in IMPORTABLE_STATUS:
                    raise ValueError(f"{where}：只导入草稿或已核验记录，实际为 {status}")
                if kind == "strategy_link" and item.get("schema_version") != 1:
                    raise ValueError(f"{where}：strategy_link 修订必须声明 schema_version 1")
                if kind == "question":
                    if item.get("schema_version") != 2 or item.get("status") != "draft":
                        raise ValueError(f"{where}：题目修订必须为 schema_version 2 草稿")
                    needs_review |= not original_question(item)
                    for nid in [n for n in [item.get("primary_node_id"),
                                            *item.get("related_node_ids", [])] if n]:
                        node = current.nodes.get(nid)
                        if not node:
                            raise ValueError(f"{where}：知识节点不存在 {nid}")
                        if node["meta"]["status"] not in LINKABLE_NODE_STATUS:
                            raise ValueError(f"{where}：知识节点状态不可关联 {nid}")
                        references.setdefault(nid, []).append(identifier)
                # Locate the file currently holding this record and swap its line.
                holder = None
                for path in sorted((root / "questions").rglob("*.jsonl")):
                    text = path.read_text(encoding="utf-8-sig")
                    lines = text.splitlines(keepends=True)
                    for index, line in enumerate(lines):
                        if not line.strip():
                            continue
                        try:
                            record = json.loads(line)
                        except ValueError:
                            continue
                        if isinstance(record, dict) and record.get("id") == identifier:
                            holder = (path.relative_to(root).as_posix(), lines, index)
                            break
                    if holder:
                        break
                if holder is None:
                    raise ValueError(f"{where}：找不到现有记录所在文件 {identifier}")
                target, lines, index = holder
                if target in changes:
                    # Another revision in this batch already touched the file;
                    # re-read its planned content so both replacements apply.
                    lines = changes[target].decode("utf-8").splitlines(keepends=True)
                    index = next(i for i, line in enumerate(lines)
                                 if line.strip() and json.loads(line).get("id") == identifier)
                else:
                    reserve(target)
                lines[index] = _json_line(item)
                changes[target] = "".join(lines).encode("utf-8")
                counts[f"{kind}_revision"] = counts.get(f"{kind}_revision", 0) + 1

    if sources:
        registry = reserve(SOURCE_REGISTRY)
        former = yaml.safe_load(originals[registry].decode("utf-8")) if originals[registry] else []
        if not isinstance(former, list):
            raise ValueError("现有来源注册表不是列表，无法合并")
        merged = former + sources
        changes[registry] = yaml.safe_dump(merged, allow_unicode=True, sort_keys=False).encode("utf-8")
        counts["source"] = len(sources)

    for nid, ids in references.items():
        relative = current.nodes[nid]["path"]
        if relative in changes:
            raise ValueError(f"知识节点文件与批次目标冲突：{relative}")
        original = target_path(root, relative).read_bytes()
        meta, body, newline = _split_front_matter(original)
        # Only the reverse link changes. Body and publish status are copied
        # through untouched, so a published node is not re-published or edited.
        status = meta["status"]
        meta["question_ids"] = list(dict.fromkeys([*meta.get("question_ids", []), *ids]))
        if meta["status"] != status:
            raise ValueError(f"导入不得修改知识节点发布状态：{nid}")
        changes[relative] = _join_front_matter(meta, body, newline)
        originals[relative] = original

    for entry in assets:
        if not isinstance(entry, dict) or not isinstance(entry.get("source"), str):
            raise ValueError("assets 条目必须包含 source")
        source = _batch_file(directory, entry["source"])
        target = _safe_relative(entry.get("target", ""), allowed={"questions"})
        if target.parts[:2] != ("questions", "assets"):
            raise ValueError(f"附件只能写入 questions/assets：{entry.get('target')}")
        data = source.read_bytes()
        if len(data) > 25 * 1024 * 1024:
            raise ValueError(f"附件超过 25 MiB：{entry['source']}")
        if entry.get("sha256") and entry["sha256"] != _digest(data):
            raise ValueError(f"附件校验值不符：{entry['source']}")
        existing_file = target_path(root, target.as_posix())
        if existing_file.is_file():
            if _digest(existing_file.read_bytes()) == _digest(data):
                counts["asset_file_deduped"] = counts.get("asset_file_deduped", 0) + 1
                continue
            raise ValueError(f"附件目标已存在且内容不同：{target.as_posix()}")
        name = reserve(target.as_posix())
        changes[name] = data

    observed_hashes = {name: _digest(data) for name, data in originals.items()}
    if target_hashes is not None and target_hashes != observed_hashes:
        mismatched = sorted(name for name in set(target_hashes) | set(observed_hashes)
                            if name not in target_hashes or name not in observed_hashes
                            or target_hashes[name] != observed_hashes[name])
        raise ValueError("批次目标根文件哈希或写入范围不符：" + ", ".join(mismatched))
    candidate = service.validate(changes)
    if candidate.errors:
        raise ValueError("批次未通过整体校验，整批拒绝：\n" + "\n".join(candidate.errors))

    report = {"batch_id": batch_id, "format": FORMAT, "counts": counts,
              "distribution": distribution, "needs_distribution_review": needs_review,
              "node_references": {nid: len(ids) for nid, ids in sorted(references.items())},
              "files": [{"path": name,
                         "action": "create" if originals[name] is None else "modify",
                         "before": observed_hashes[name], "after": _digest(changes[name]),
                         "bytes": len(changes[name])}
                        for name in sorted(changes)]}
    return changes, originals, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path, help="staging 批次目录")
    parser.add_argument("--apply", action="store_true", help="单事务写入；默认只做 dry-run")
    roots = parser.add_mutually_exclusive_group()
    roots.add_argument("--root", type=Path, help="资料根目录，默认是仓库本身")
    roots.add_argument("--private-root", type=Path, help="仓库外受控资料根目录")
    parser.add_argument("--public-approved", action="store_true",
                        help="已确认该批资料可公开再分发，必须同时指定 --root")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出报告")
    args = parser.parse_args()
    if args.public_approved and args.root is None:
        parser.error("--public-approved 必须同时指定 --root")
    try:
        root = (args.private_root or args.root or ROOT).resolve(strict=True)
        if args.private_root is not None:
            check_apply_scope(root, private=True)
        changes, originals, report = prepare(root, args.batch)
        if args.apply:
            check_apply_scope(root, private=args.private_root is not None,
                              public_approved=args.public_approved, distribution=report["distribution"],
                              needs_review=report["needs_distribution_review"])
            apply(root, changes, originals, validate_candidate=True)
    except (OSError, ValueError, RuntimeError) as error:
        raise SystemExit(str(error)) from error
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"批次 {report['batch_id']}（{'写入' if args.apply else 'dry-run'}）")
        for kind, count in sorted(report["counts"].items()):
            print(f"  {kind}: {count} 条")
        for item in report["files"]:
            print(f"  [{item['action']}] {item['path']}  {item['before'] or '-'} -> {item['after']}")
        print(f"  合计 {len(report['files'])} 个文件，"
              f"{sum(report['node_references'].values())} 处知识节点反向引用")
        if args.apply:
            print("批次已写入")


if __name__ == "__main__":
    main()
