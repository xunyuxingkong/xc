"""预览或执行文件源 v1 → v2 迁移，保留稳定 ID 和原有内容。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
from fractions import Fraction
from tempfile import NamedTemporaryFile

import yaml

if __package__:
    from .catalog import MODULES, ROOT, knowledge_paths, read_jsonl, record_paths
    from .validation import ValidationService
else:
    from catalog import MODULES, ROOT, knowledge_paths, read_jsonl, record_paths
    from validation import ValidationService


EXAMPLES = {
    "political_theory": (
        "PT-READ", "理论材料阅读", "读懂题设表述", "区分原则与落实措施", "rule",
        "这份原创题仅依据题设。原则说明遵循什么要求，措施说明具体怎样执行。",
        "题设：服务以便民为原则，社区设置流动服务点。哪一项是落实措施？",
        ["设置流动服务点", "以便民为原则", "两句均为原则"],
        "设置流动服务点是可执行的措施；以便民为原则是判断措施的依据。",
        "真实政策题须查证原文和适用时间；这份原创题的表述不引用政策文件。",
    ),
    "general_knowledge": (
        "GK-SCI", "科技常识", "物理现象", "单位与物理量", "concept",
        "先识别题目问的是哪种物理量，再匹配单位。",
        "以下哪一项是时间单位？", ["秒", "米", "千克"],
        "秒是时间单位，米是长度单位，千克是质量单位。",
        "有些单位符号脱离语境会被误读，例如单位符号 m 与变量名 m。",
    ),
    "verbal_reasoning": (
        "VR-LEX", "逻辑填空", "词义辨析", "词义轻重与语境匹配", "rule",
        "找出语境中的程度提示，再比较候选词的强度和搭配。",
        "她只是发现一处标点错误，于是给同事发消息做了个善意的（　）。",
        ["提醒", "谴责", "质问"], "「只是」「善意」限定语气，提醒与语境最吻合。",
        "固定搭配和反语可能改变判断，不能机械选择程度最轻的词。",
    ),
    "logical_reasoning": (
        "LR-LOG", "逻辑判断", "命题推理", "充分条件的逆否", "logic_model",
        "如果 P 则 Q，与如果非 Q 则非 P 等价。",
        "题设：进入设备间的人都佩戴了工牌。哪项必然成立？",
        ["未佩戴工牌的人未进入设备间", "佩戴工牌的人都进入了设备间", "未进入的人均未佩戴工牌"],
        "佩戴工牌是进入设备间的必要条件，未佩戴就不能满足进入条件。",
        "不能由原命题推出逆命题或否命题；结论仅在题设范围内成立。",
    ),
    "data_analysis": (
        "DA-RATE", "增长率", "同口径增长率", "用基期量计算增长率", "indicator",
        "分子为现期量减基期量，分母为基期量；两期统计范围、单位须相同。",
        "根据材料，第二期借阅量比第一期增长多少？", ["25%", "20%", "5%"],
        "第一期是基期，增长量为 25−20＝5 册，增长率为 5÷20＝25%。",
        "基期为零时通常不能使用此增长率；增长率和增长量的单位不同。",
    ),
}


def yaml_text(data):
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


def json_line(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"


def samples():
    categories, files, questions = {}, {}, []
    for number, (module, example) in enumerate(EXAMPLES.items(), 6):
        category, name, model, title, kind, rule, stem, options, explanation, boundary = example
        mid, nid = f"{category}-01", f"{category}-01-001"
        qid = f"Q-ORIGINAL-NA-{number:06}"
        leaves = [{"id": nid, "name": title, "status": "draft"},
                  {"id": f"{mid}-002", "name": f"{model}的综合应用", "status": "candidate"}]
        categories[module] = [{"id": category, "name": name, "models": [{"id": mid, "name": model, "nodes": leaves}]}]
        meta = dict(schema_version=2, id=nid, module=module, category_id=category, model_id=mid, title=title,
                    kind=kind, aliases=[], keywords=[title], tags=["行测", name], difficulty=1,
                    target_time_seconds=35, status="draft", version=1, methods=[], prerequisites=[],
                    related_nodes=[], question_ids=[qid], formulas=[], source_refs=[])
        if kind in {"rule", "logic_model"}:
            meta["rules"] = [dict(id=f"R-{nid}-01", title=title, statement=rule, conditions=["题设条件有效"], exceptions=[boundary])]
        if kind == "indicator":
            meta["formulas"] = [dict(id=f"F-{nid}-01", name=title, latex=r"g=\frac{V_t-V_0}{V_0}",
                                     conditions=["基期量非零", "两期统计口径一致"])]
        body = f"""
# {title}

## 1. 知识定义与适用规则
{rule}

## 2. 典型例题
{stem}

## 3. 解题依据
{explanation}

## 4. 边界与反例
{boundary}

## 5. 关联知识与练习
{qid}

## 6. 校验记录与来源
原创练习，等待人工审核。
"""
        files[f"knowledge/{module}/{category}/{mid}/{nid}.md"] = "---\n" + yaml_text(meta) + "---\n" + body
        q = dict(schema_version=2, revision=1, id=qid, module=module,
                 source=dict(type="original", exam=None, region=None, year=None, paper=None, number=None,
                             reference="原创练习", verified=False), source_ref=None,
                 stem=stem, options=[{"key": chr(65+i), "text": text} for i, text in enumerate(options)],
                 correct_answer=["A"], question_type="single_choice", primary_node_id=nid, related_node_ids=[],
                 method_ids=[], difficulty=1, target_time_seconds=35,
                 solutions=[{"type": "standard", "content": explanation}], pitfalls=[boundary], assets=[],
                 group_id=None, material_ids=[], paper_refs=[], explanation_status="draft", status="draft")
        if kind == "indicator":
            q["group_id"], q["material_ids"] = "GRP-ORIGINAL-000001", ["MAT-ORIGINAL-000001"]
            files["questions/material/original.jsonl"] = json_line(dict(
                id=q["material_ids"][0], module=module, kind="table", title="原创借阅统计",
                body_markdown="| 时期 | 借阅量（册） |\n| --- | ---: |\n| 第一期 | 20 |\n| 第二期 | 25 |",
                assets=[], source_ref=None, status="draft", revision=1))
            files["questions/group/original.jsonl"] = json_line(dict(
                id=q["group_id"], module=module, material_ids=q["material_ids"], question_ids=[qid],
                status="draft", revision=1))
        questions.append(json_line(q))
    files["questions/original/v2-samples.jsonl"] = "".join(questions)
    files["knowledge/sources.yaml"] = "[]\n"
    return categories, files


def plan(root, current):
    if current.taxonomy["version"] == 2:
        return {}
    categories, files = samples()
    files["knowledge/taxonomy.yaml"] = yaml_text({"version": 2, "modules": [
        {"id": module, "name": spec[0], "categories": (
            current.taxonomy["categories"] if module == "quantitative" else categories[module])}
        for module, spec in MODULES.items()
    ]})
    for _, path in knowledge_paths(root):
        original = path.read_text(encoding="utf-8")
        files[path.relative_to(root).as_posix()] = original.replace(
            "---\n", "---\nschema_version: 2\nkind: math_model\ntags: []\nsource_refs: []\n", 1)
    for path in record_paths(root, "question"):
        migrated = []
        for _, question, _ in read_jsonl(path.read_text(encoding="utf-8")):
            question.update(schema_version=2, revision=1, group_id=None, material_ids=[], paper_refs=[],
                            explanation_status=question["status"], source_ref=None)
            if question["question_type"] == "calculation":
                answers = [choice["text"] for choice in question["options"] if choice["key"] in question["correct_answer"]]
                try:
                    for answer in answers:
                        Fraction(answer)
                except (ValueError, ZeroDivisionError) as exc:
                    raise ValueError(f"{question['id']} 的计算题需人工登记判分规则") from exc
                question["grading"] = {"answers": answers, "units": [], "tolerance": 0}
            migrated.append(json_line(question))
        files[path.relative_to(root).as_posix()] = "".join(migrated)
    return {path: content.encode("utf-8") for path, content in files.items()}


def replace(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = stream.name
        stream.write(data)
    try:
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def apply(root, changes, originals, journal_dir=None, *, validate_candidate=False):
    from xc.file_transactions import create, commit, rollback_unlocked, target_path, transaction_lock
    root = Path(root).resolve()
    journal_dir = Path(journal_dir).resolve() if journal_dir is not None else root / 'data/file-transactions'
    with transaction_lock(journal_dir):
        if validate_candidate:
            errors = ValidationService(root).validate(changes).errors
            if errors:
                raise ValueError("写入前资料根校验失败：" + "\n".join(errors))
        folder = create(root, journal_dir, changes, originals)
        try:
            for path, data in changes.items():
                dest = target_path(root, path)
                former = dest.read_bytes() if dest.exists() else None
                if originals[path] != former:
                    raise ValueError(f"迁移期间文件已变更：{path}")
                replace(dest, data)
            if validate_candidate:
                for path, data in changes.items():
                    if target_path(root, path).read_bytes() != data:
                        raise ValueError(f"提交前文件内容与预演不一致：{path}")
            commit(folder)
        except BaseException as error:
            try:
                conflicts = rollback_unlocked(root, journal_dir, folder.name)
            except (OSError, ValueError, KeyError, TypeError) as recovery_error:
                raise RuntimeError(f"文件写入失败，事务 {folder.name} 需人工恢复：{recovery_error}；原错误：{error}") from error
            if conflicts:
                raise RuntimeError(f"写入失败，事务 {folder.name} 中的文件发生外部修改，请人工核对：{', '.join(conflicts)}；原错误：{error}") from error
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="显式写入已校验的迁移方案")
    args = parser.parse_args()
    service = ValidationService(ROOT)
    current = service.validate()
    if current.errors:
        raise SystemExit("\n".join(current.errors))
    changes = plan(ROOT, current)
    if not changes:
        print("已为 v2，0 个文件需要修改。")
        return
    candidate = service.validate(changes)
    if candidate.errors:
        raise SystemExit("\n".join(candidate.errors))
    originals = {path: (ROOT / path).read_bytes() if (ROOT / path).exists() else None for path in changes}
    mutable = {item["path"] for item in current.nodes.values()}
    mutable.update(path.relative_to(ROOT).as_posix() for path in record_paths(ROOT, "question"))
    mutable.add("knowledge/taxonomy.yaml")
    if any(originals[path] is not None and path not in mutable for path in changes):
        raise SystemExit("示例目标文件已存在，请人工核对后再迁移。")
    for path, content in changes.items():
        previous = hashlib.sha256(originals[path]).hexdigest() if originals[path] is not None else "新增"
        print(f"{path}: {previous} -> {hashlib.sha256(content).hexdigest()}")
    identifiers = set(current.classes) | set(current.nodes) | set(current.questions) | set(current.methods) | set(current.formulas)
    after = set(candidate.classes) | set(candidate.nodes) | set(candidate.questions) | set(candidate.methods) | set(candidate.formulas)
    if not identifiers <= after:
        raise SystemExit("迁移会丢失已有 ID，已停止。")
    mode = "apply" if args.apply else "dry-run"
    print(f"{mode}: {len(changes)} 个文件，保留 {len(identifiers)} 个已有 ID（逐项原 ID → 原 ID）。")
    if args.apply:
        apply(ROOT, changes, originals)


if __name__ == "__main__":
    main()
