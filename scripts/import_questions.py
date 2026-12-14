"""Validate and optionally append a batch of reviewed-for-import draft questions."""
import argparse
from pathlib import Path

import yaml

if __package__:
    from .catalog import ROOT, read_jsonl
    from .import_batch import check_apply_scope, original_question
    from .migrate_v1_to_v2 import apply, json_line
    from .validation import ValidationService
else:
    from catalog import ROOT, read_jsonl
    from import_batch import check_apply_scope, original_question
    from migrate_v1_to_v2 import apply, json_line
    from validation import ValidationService


def prepare(root, source):
    service = ValidationService(root)
    current = service.validate()
    if current.errors:
        raise ValueError("\n".join(current.errors))
    target = "questions/imported/questions.jsonl"
    output = root / target
    changes, originals = {}, {}
    incoming = []
    ids = set(current.questions)
    stems = {(q["module"], " ".join(q["stem"].split())) for q in current.questions.values()}
    references = {}
    for number, question, issue in read_jsonl(source.read_text(encoding="utf-8-sig")):
        if issue:
            raise ValueError(f"第 {number} 行：{issue}")
        errors = list(service.schemas["question"].iter_errors(question))
        if errors:
            raise ValueError(f"第 {number} 行：{errors[0].message}")
        if question["status"] != "draft" or question.get("schema_version") != 2:
            raise ValueError(f"第 {number} 行：仅导入 v2 草稿题目")
        qid = question["id"]
        stem = (question["module"], " ".join(question["stem"].split()))
        if qid in ids or stem in stems:
            raise ValueError(f"第 {number} 行：重复题目 {qid}")
        ids.add(qid); stems.add(stem)
        for nid in [question["primary_node_id"], *question["related_node_ids"]]:
            node = current.nodes.get(nid)
            if not node or node["meta"]["status"] != "draft":
                raise ValueError(f"第 {number} 行：请先关联有效的知识草稿 {nid}")
            references.setdefault(nid, []).append(qid)
        incoming.append(question)
    if not incoming:
        raise ValueError("没有待导入题目")
    originals[target] = output.read_bytes() if output.exists() else None
    former = (originals[target] or b"").decode("utf-8").rstrip()
    changes[target] = ((former + "\n" if former else "") + "".join(map(json_line, incoming))).encode("utf-8")
    for nid, ids in references.items():
        node = current.nodes[nid]
        relative = node["path"]
        originals[relative] = (root / relative).read_bytes()
        header, body = (root / relative).read_text(encoding="utf-8")[4:].split("\n---\n", 1)
        meta = yaml.safe_load(header)
        meta["question_ids"].extend(ids)
        changes[relative] = ("---\n" + yaml.safe_dump(meta, sort_keys=False, allow_unicode=True)
                             + "---\n" + body).encode("utf-8")
    candidate = service.validate(changes)
    if candidate.errors:
        raise ValueError("\n".join(candidate.errors))
    return changes, originals, [question["id"] for question in incoming]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--apply", action="store_true",
                        help="写入原创题；受限或获准再分发的第三方资料请用 import_batch.py")
    args = parser.parse_args()
    try:
        changes, originals, ids = prepare(ROOT, args.file)
        print(f"{len(ids)} 道待导入草稿，涉及 {len(changes)} 个文件：{', '.join(ids)}")
        if args.apply:
            incoming = set(ids)
            pending = (question for _, question, issue in
                       read_jsonl(changes["questions/imported/questions.jsonl"].decode("utf-8"))
                       if not issue and question["id"] in incoming)
            check_apply_scope(ROOT, needs_review=any(not original_question(question) for question in pending))
            apply(ROOT, changes, originals, validate_candidate=True)
            print("草稿已导入")
    except (OSError, ValueError, RuntimeError) as error:
        raise SystemExit(str(error)) from error


if __name__ == "__main__":
    main()
