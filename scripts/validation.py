"""Validate the file-backed catalogue and return the validated snapshot."""
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import PurePosixPath

import yaml
from jsonschema import Draft202012Validator, FormatChecker

if __package__:
    from .catalog import LEARNING_TYPES, MAX_KNOWLEDGE_ASSET, knowledge_assets, learning_kind, learning_paths
    from .learning_validation import validate_learning
else:
    from catalog import LEARNING_TYPES, MAX_KNOWLEDGE_ASSET, knowledge_assets, learning_kind, learning_paths
    from learning_validation import validate_learning
if __package__:
    from .catalog import MODULES, NODE_NAME, RECORD_TYPES, knowledge_paths, markdown, module_tree, read_jsonl, record_paths, record_schema
else:
    from catalog import MODULES, NODE_NAME, RECORD_TYPES, knowledge_paths, markdown, module_tree, read_jsonl, record_paths, record_schema


# 与 B 侧约定的跨模块主考点白名单：原卷模块保持不变，仅允许常识判断挂政治理论主节点。
CROSS_MODULE_PRIMARY = frozenset({("general_knowledge", "political_theory")})


@dataclass
class ValidationResult:
    errors: list = field(default_factory=list)
    taxonomy: dict = field(default_factory=dict)
    classes: dict = field(default_factory=dict)
    nodes: dict = field(default_factory=dict)
    formulas: dict = field(default_factory=dict)
    methods: dict = field(default_factory=dict)
    questions: dict = field(default_factory=dict)
    records: dict = field(default_factory=dict)
    redirects: dict = field(default_factory=dict)


class ValidationService:
    def __init__(self, root, *, read_schema=None):
        self.root = root
        self._validated = {}
        # A v2 data root can have no learning schemas or declarations.
        names = ("taxonomy", "knowledge", "question", "source",
                 *(record_schema(name) for name in RECORD_TYPES),
                 *(name for name in LEARNING_TYPES.values() if (root / "schemas" / f"{name}.schema.json").is_file()))
        self.schemas = {
            name: Draft202012Validator(
                json.loads(read_schema(root / "schemas" / f"{name}.schema.json") if read_schema is not None
                           else (root / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8")),
                format_checker=FormatChecker(),
            ) for name in names
        }

    def validate(self, changes=None, *, load_parsed=None):
        """Validate a proposed snapshot. Changes map relative paths to UTF-8 bytes."""
        root = self.root
        changes = changes or {}
        result = ValidationResult()
        seen = set()
        validated = {}
        reuse_schema_checks = load_parsed is not None and not changes

        def error(where, message):
            result.errors.append(f"{where}: {message}")

        def unique(identifier, where):
            if identifier in seen:
                error(where, f"ID 重复 {identifier}")
            seen.add(identifier)

        def read(path):
            if not path.resolve().is_relative_to(root.resolve()):
                raise ValueError("源文件不在资料目录内")
            relative = path.relative_to(root).as_posix()
            data = changes.get(relative)
            return data.decode("utf-8").replace("\r\n", "\n") if data is not None else path.read_text(encoding="utf-8")

        def parse(path, parser):
            try:
                if load_parsed is not None and not changes:
                    return load_parsed(path, parser)
                return parser(read(path))
            except (OSError, ValueError, yaml.YAMLError) as exc:
                error(path, str(exc))
                return None

        def schema(name, data, where):
            key = (name, id(data))
            # The parsed snapshot owns these objects and treats them as read-only.
            if reuse_schema_checks and key in self._validated:
                validated[key] = data
                return True
            errors = list(self.schemas[name].iter_errors(data))
            for failure in errors:
                error(where, f"{'/'.join(map(str, failure.absolute_path))}: {failure.message}")
            if not errors and reuse_schema_checks:
                validated[key] = data
            return not errors

        taxonomy = parse(root / "knowledge/taxonomy.yaml", yaml.safe_load)
        if not schema("taxonomy", taxonomy, "taxonomy"):
            return result
        result.taxonomy = taxonomy
        modules = module_tree(taxonomy)
        module_ids = [item["id"] for item in modules]
        if taxonomy["version"] == 2 and (len(set(module_ids)) != len(module_ids) or set(module_ids) != set(MODULES)):
            error("taxonomy", "必须包含注册的六个模块，每个模块只能出现一次")
        leaves = {}
        for module in modules:
            for category in module["categories"]:
                cid = category["id"]
                unique(cid, "taxonomy"); result.classes[cid] = category
                for model in category["models"]:
                    mid = model["id"]
                    unique(mid, "taxonomy"); result.classes[mid] = model
                    for item in model["nodes"]:
                        nid = item["id"]
                        unique(nid, "taxonomy"); result.classes[nid] = item
                        leaves[nid] = (module["id"], cid, mid, item)
        for path in sorted((root / "knowledge/methods").glob("*.md")):
            parsed = parse(path, markdown)
            if not parsed:
                continue
            meta, _ = parsed
            mid = meta.get("id") if isinstance(meta, dict) else None
            if not isinstance(mid, str) or mid != path.stem:
                error(path, "方法缺少 ID 或与文件名不一致")
                continue
            unique(mid, path)
            result.methods[mid] = meta

        node_files = set(knowledge_paths(root))
        for relative in changes:
            path = root / relative
            parts = path.relative_to(root).parts
            if len(parts) >= 3 and parts[0] == "knowledge" and parts[1] in MODULES and NODE_NAME.fullmatch(path.name):
                node_files.add((parts[1], path))
        for module, path in sorted(node_files):
            parsed = parse(path, markdown)
            if not parsed:
                continue
            meta, body = parsed
            if not schema("knowledge", meta, path):
                continue
            nid = meta["id"]
            if nid in result.nodes:
                error(path, f"知识 ID 重复 {nid}")
            result.nodes[nid] = {"meta": meta, "body": body, "path": path.relative_to(root).as_posix()}
            leaf = leaves.get(nid)
            if not leaf:
                error(path, "找不到对应三级分类")
            elif (meta["module"], meta["category_id"], meta["model_id"]) != leaf[:3] or (
                meta["title"], meta["status"]
            ) != (leaf[3]["name"], leaf[3]["status"]):
                error(path, "模块、分类、名称或状态不一致")
            if nid != path.stem or meta["module"] != module or not nid.startswith(MODULES[module][1] + "-"):
                error(path, "文件名、目录或模块 ID 不一致")
            kind = meta.get("kind", "math_model")
            if kind not in MODULES[module][2]:
                error(path, f"知识类型 {kind} 不适用于模块 {module}")
            if kind == "math_model" and module == "quantitative":
                headings = ("模型定义与识别特征", "变量与公式", "数学推导与常规解法",
                            "典型例题", "变式、边界与反例", "校验记录与来源")
            else:
                headings = ("典型例题", "边界", "来源")
            for heading in headings:
                if heading not in body:
                    error(path, f"缺少章节 {heading}")
            if kind in {"rule", "logic_model"} and not meta.get("rules") and "规则" not in body:
                error(path, "规则型知识缺少规则项或正文依据")
            for field_name in ("formulas", "rules"):
                for item in meta.get(field_name, []):
                    unique(item["id"], path)
                    if field_name == "formulas":
                        result.formulas[item["id"]] = item
            if meta.get("effective_from") and meta.get("effective_to") and meta["effective_from"] > meta["effective_to"]:
                error(path, "生效日期晚于失效日期")
        for nid, (_, _, _, leaf) in leaves.items():
            if leaf["status"] in {"draft", "verified", "published"} and nid not in result.nodes:
                error(nid, "非候选分类缺少知识文件")
            if leaf["status"] == "candidate" and nid in result.nodes:
                error(nid, "候选分类不应有知识文件")

        source_path = root / "knowledge/sources.yaml"
        sources = {}
        if source_path.exists() or "knowledge/sources.yaml" in changes:
            source_items = parse(source_path, yaml.safe_load)
            if not isinstance(source_items, list):
                error(source_path, "来源注册表必须为列表")
            else:
                for item in source_items:
                    if schema("source", item, source_path):
                        unique(item["id"], source_path)
                        sources[item["id"]] = item
        result.records["source"] = sources

        for record_type in ("question", *RECORD_TYPES):
            kind = record_schema(record_type)
            paths = set(record_paths(root, record_type))
            for relative in changes:
                path = root / relative
                parts = path.relative_to(root).parts
                if parts[0] != "questions" or path.suffix != ".jsonl":
                    continue
                folder = parts[1] if len(parts) > 2 else ""
                if (folder if folder in RECORD_TYPES else "question") == record_type:
                    paths.add(path)
            records = {}
            for path in sorted(paths):
                for number, item, issue in parse(path, lambda value: list(read_jsonl(value))) or []:
                    where = f"{path}:{number}"
                    if issue:
                        error(where, str(issue))
                    elif schema(kind, item, where):
                        unique(item["id"], where)
                        records[item["id"]] = item
            result.records[kind] = records
        result.questions = result.records["question"]
        files = set(learning_paths(root))
        files.update(root / name for name in changes if learning_kind(PurePosixPath(name)))
        for path in sorted(files):
            kind = learning_kind(path.relative_to(root))
            if kind not in self.schemas:
                error(path, f"缺少声明 Schema：{kind}.schema.json")
                continue
            if path.resolve() != path.absolute():
                error(path, "学习声明不允许使用链接")
                continue
            item = parse(path, yaml.safe_load)
            if schema(kind, item, path):
                if item["id"] != path.stem:
                    error(path, "声明 ID 与文件名不一致")
                unique(item["id"], path)
                result.records.setdefault(kind, {})[item["id"]] = item
        for asset in knowledge_assets(root):
            try:
                if asset.resolve() != asset.absolute() or asset.stat().st_size > MAX_KNOWLEDGE_ASSET:
                    error(asset, "知识附件不能使用链接或超过 10 MiB")
            except OSError as exc:
                error(asset, str(exc))
        validate_learning(result, error, unique, self._cycles)
        self._references(result, error, changes)
        raw = parse(root / "knowledge/redirects.yaml", yaml.safe_load)
        if not isinstance(raw, dict) or not isinstance(raw.get("redirects"), list):
            error("redirects", "必须是包含 redirects 数组的对象")
        else:
            for item in raw["redirects"]:
                if not isinstance(item, dict) or not all(isinstance(item.get(key), str) for key in ("from", "to")):
                    error("redirects", "每条映射必须包含字符串 from 和 to")
                    continue
                source, target = item["from"], item["to"]
                if source in result.redirects:
                    error("redirects", f"重复来源 {source}")
                result.redirects[source] = target
                if source not in result.classes or target not in result.classes:
                    error("redirects", f"未知节点 {source} -> {target}")
        self._cycles({key: [value] for key, value in result.redirects.items()}, "重定向", error)
        if reuse_schema_checks:
            self._validated = validated
        return result

    @staticmethod
    def _cycles(graph, relation, error):
        active, visited = set(), set()

        def visit(identifier):
            if identifier in active:
                error(identifier, f"{relation}成环")
                return
            if identifier in visited:
                return
            active.add(identifier)
            for other in graph.get(identifier, []):
                visit(other)
            active.remove(identifier)
            visited.add(identifier)

        for identifier in graph:
            visit(identifier)

    def _references(self, result, error, changes=None):
        records, nodes, questions = result.records, result.nodes, result.questions
        changes = changes or {}
        rule_ids = {item["id"] for node in nodes.values() for item in node["meta"].get("rules", [])}
        reference_ids = set(nodes) | set(result.formulas) | rule_ids | set(result.methods) | set(records.get("strategy", {}))
        seen_counterexamples = set()

        def refs(where, ids, collection, label, module=None):
            for identifier in ids:
                item = collection.get(identifier)
                if item is None:
                    error(where, f"{label}不存在 {identifier}")
                elif module and item.get("module") != module:
                    error(where, f"{label}模块不一致 {identifier}")

        def labeled_unverified_text(text):
            # 五口径：整理版/回忆版接受发布，但必须标注、不得宣称官方原卷。
            return any(k in (text or "") for k in
                       ("整理版", "整理版本", "回忆版", "未认证", "非官方"))

        def question_source_labeled(q):
            if labeled_unverified_text(q["source"].get("reference")):
                return True
            src = records["source"].get(q.get("source_ref") or "", {})
            return labeled_unverified_text(
                " ".join(str(src.get(k, "")) for k in
                         ("title", "publisher", "reference", "license")))

        def sources(where, ids, verified=False, allow_labeled=False,
                    allow_empty=False):
            refs(where, ids, records["source"], "来源")
            if not verified:
                return
            if not ids:
                if not allow_empty:
                    error(where, "发布需要已核实的来源")
                return
            for sid in ids:
                src = records["source"].get(sid, {})
                if src.get("verified"):
                    continue
                labeled = labeled_unverified_text(
                    " ".join(str(src.get(k, "")) for k in
                             ("title", "publisher", "reference", "license")))
                if not (allow_labeled and labeled):
                    error(where, "发布需要已核实的来源")

        def current_revision(where, item, question, label):
            if question is not None and item["question_revision"] > question.get("revision", 1):
                error(where, f"{label}记录的题目修订高于当前题目 {item['question_id']}")

        for nid, node in nodes.items():
            meta = node["meta"]
            refs(nid, meta["methods"], result.methods, "方法")
            refs(nid, meta["prerequisites"] + meta["related_nodes"], nodes, "知识引用")
            sources(nid, meta.get("source_refs", []), meta["status"] == "published" and meta.get("kind") in {"fact", "theory"})
            if meta["status"] in {"verified", "published"}:
                # 状态本身就是审核结论，必须留下审核痕迹；只有状态字段而无日期与结论的节点视为绕过审核。
                missing = [name for name in ("verified_at", "reviewer_note") if not meta.get(name)]
                if missing:
                    error(nid, "转 verified/published 缺少 " + "、".join(missing))
            for qid in meta["question_ids"]:
                question = questions.get(qid)
                if question is None:
                    error(nid, f"题目不存在 {qid}")
                elif nid not in [question["primary_node_id"], *question["related_node_ids"]]:
                    error(nid, f"题目未反向引用 {qid}")
        self._cycles({key: value["meta"]["prerequisites"] for key, value in nodes.items()}, "前置知识", error)

        for qid, q in questions.items():
            keys = [o["key"] for o in q["options"]]
            if len(keys) != len(set(keys)):
                error(qid, "选项键重复")
            if not set(q["correct_answer"]).issubset(keys) and not (q["question_type"] == "calculation" and q.get("grading")):
                error(qid, "答案不在选项中")
            graded = q.get("answer_status", "provided") == "provided"
            if graded and not q["correct_answer"]:
                error(qid, "答案状态为已提供但答案为空")
            if graded and q["question_type"] == "single_choice" and len(q["correct_answer"]) != 1:
                error(qid, "单选题答案数量不为 1")
            if not graded and q.get("grading"):
                error(qid, "答案状态非已提供的题不得登记判分规则")
            state = q["source"].get("verification_state")
            if state is not None and (state == "verified") != q["source"]["verified"]:
                error(qid, "来源核验状态与 verified 不一致")
            if (q["status"] == "published" and not q["source"]["verified"]
                    and not question_source_labeled(q)
                    and any(q["source"][key] is not None for key in ("exam", "region", "year", "paper", "number"))):
                error(qid, "未核实来源不能填写考试信息（整理版/回忆版须在 reference 标注）")
            seen_links = set()
            for link in q.get("node_links", []):
                nid = link["node_id"]
                expected = ("primary" if nid == q["primary_node_id"]
                            else "related" if nid in q["related_node_ids"] else None)
                if expected is None:
                    error(qid, f"知识关联记录了未引用的节点 {nid}")
                elif link["relation"] != expected:
                    error(qid, f"知识关联关系与引用不一致 {nid}")
                if nid in seen_links:
                    error(qid, f"知识关联重复 {nid}")
                seen_links.add(nid)
            if q.get("classification_status") == "unclassified" and q["status"] == "published":
                error(qid, "未分类题目不能发布")
            for nid in [n for n in [q["primary_node_id"], *q["related_node_ids"]] if n]:
                node = nodes.get(nid, {}).get("meta")
                if node is None:
                    error(qid, f"知识引用不存在 {nid}")
                elif qid not in node["question_ids"]:
                    error(qid, f"知识未反向引用题目 {nid}")
                if (node and nid == q["primary_node_id"] and q["module"] != node["module"]
                        and (q["module"], node["module"]) not in CROSS_MODULE_PRIMARY):
                    error(qid, "主知识节点模块不一致")
            refs(qid, q["method_ids"], result.methods, "方法")
            refs(qid, q.get("material_ids", []), records["material"], "材料", q["module"])
            refs(qid, q.get("paper_refs", []), records["paper"], "试卷")
            refs(qid, q["assets"] + [a for o in q["options"] for a in o.get("asset_ids", [])], records["asset"], "素材")
            if q.get("group_id"):
                refs(qid, [q["group_id"]], records["group"], "题组", q["module"])
                group = records["group"].get(q["group_id"])
                if group and (qid not in group["question_ids"] or not set(q.get("material_ids", [])).issubset(group["material_ids"])):
                    error(qid, "题组反向引用或材料范围不一致")
            elif q.get("material_ids"):
                error(qid, "材料题必须关联题组")
            if q["status"] == "published" and state == "disputed":
                error(qid, "来源争议未定版的题目不能发布")
            if (q["status"] == "published" and q["source"]["type"] != "original"
                    and not q["source"]["verified"]
                    and not question_source_labeled(q)):
                error(qid, "来源未核实的非原创题不能发布（整理版/回忆版须标注）")
            if q.get("source_ref"):
                sources(qid, [q["source_ref"]], q["status"] == "published",
                        allow_labeled=True)

        for mid, material in records["material"].items():
            refs(mid, material["assets"], records["asset"], "素材")
            if material["source_ref"]:
                sources(mid, [material["source_ref"]], material["status"] == "published")
        for gid, group in records["group"].items():
            refs(gid, group["material_ids"], records["material"], "材料", group["module"])
            refs(gid, group["question_ids"], questions, "题目", group["module"])
            for qid in group["question_ids"]:
                if qid in questions and questions[qid].get("group_id") != gid:
                    error(gid, f"题目未反向引用题组 {qid}")

        occurrences = records.get("occurrence", {})
        slots_by_paper = {}
        seen_slots, seen_ordinals = set(), set()
        for oid, occ in occurrences.items():
            pid = occ["paper_id"]
            slots_by_paper.setdefault(pid, []).append(occ)
            if pid not in records["paper"]:
                error(oid, f"试卷不存在 {pid}")
            slot, ordinal = (pid, occ["slot_key"]), (pid, occ["ordinal"])
            if slot in seen_slots:
                error(oid, f"题位重复 {occ['slot_key']}")
            if ordinal in seen_ordinals:
                error(oid, f"题位序号重复 {occ['ordinal']}")
            seen_slots.add(slot)
            seen_ordinals.add(ordinal)
            basis, source_number = occ["number_basis"], occ.get("source_number")
            original_number = occ.get("original_number")
            if basis == "original_number" and not source_number:
                error(oid, "原卷题号依据缺少题号")
            if original_number is not None:
                if basis == "original_number" and original_number != source_number:
                    error(oid, f"原卷题号与题号依据不一致 {original_number} ≠ {source_number}")
                if basis != "original_number" and original_number == source_number:
                    error(oid, f"来源序号不能作为原卷题号 {source_number}")
            qid = occ["question_id"]
            question = questions.get(qid) if qid else None
            if qid and question is None:
                error(oid, f"题目不存在 {qid}")
            if question is not None:
                if question["module"] != occ["module"]:
                    error(oid, f"题目模块与题位不一致 {qid}")
                current_revision(oid, occ, question, "题位")
            refs(oid, occ.get("material_ids", []), records["material"], "材料", occ["module"])
            if occ.get("group_id"):
                refs(oid, [occ["group_id"]], records["group"], "题组", occ["module"])
            key_map = occ.get("option_key_map")
            answer = occ.get("answer_in_paper")
            if key_map:
                if question is None:
                    error(oid, "缺题题位不能登记选项映射")
                else:
                    keys = {option["key"] for option in question["options"]}
                    if not set(key_map.values()) <= keys:
                        error(oid, "选项映射指向不存在的规范选项键")
                    if len(set(key_map.values())) != len(key_map):
                        error(oid, "选项映射不是一一对应")
                    if answer is not None:
                        mapped = {key_map.get(key) for key in answer}
                        if None in mapped:
                            error(oid, "本卷答案使用了未登记的选项键")
                        elif (question.get("answer_status", "provided") == "provided"
                              and mapped != set(question["correct_answer"])):
                            error(oid, "本卷答案与规范答案不一致")
            elif answer is not None:
                error(oid, "没有选项映射时不能登记本卷答案")
            if occ.get("source_ref"):
                sources(oid, [occ["source_ref"]], occ["status"] == "published")

        for pid, paper in records["paper"].items():
            refs(pid, [paper["profile_id"]], records["profile"], "考试配置")
            refs(pid, paper["group_ids"], records["group"], "题组")
            refs(pid, paper["question_ids"], questions, "题目")
            slots = slots_by_paper.get(pid, [])
            if not slots and not paper["sequence"]:
                error(pid, "没有题位记录的试卷必须填写顺序")
            if set(paper["sequence"]) != set(paper["question_ids"] + paper["group_ids"]):
                error(pid, "试卷顺序须覆盖全部单题和题组")
            profile = records["profile"].get(paper["profile_id"])
            included = paper["question_ids"] + [qid for gid in paper["group_ids"] for qid in records["group"].get(gid, {}).get("question_ids", [])]
            if len(included) != len(set(included)):
                error(pid, "试卷包含重复题目")
            if profile and not profile["allow_multiple_choice"] and any(questions.get(qid, {}).get("question_type") == "multiple_choice" for qid in included):
                error(pid, "考试配置不允许多选题")
            if slots:
                # observed_slots 两种登记口径并存：契约样例计全部题位记录（含 missing），
                # B5-12 批次计实际观测题位（present/incomplete，如 2021 缺题 3、观测 97/记录 100）。
                # 两者之一吻合即通过，口径统一待契约修订时定夺。
                observed = sum(1 for occ in slots if occ.get("completeness") != "missing")
                if paper.get("observed_slots") is not None and paper["observed_slots"] not in (len(slots), observed):
                    error(pid, f"观测题位数 {paper['observed_slots']} 与题位记录数 {len(slots)}/非缺题数 {observed} 均不一致")
                projected = set(included)
                slot_questions = {occ["question_id"] for occ in slots if occ["question_id"]}
                if not slot_questions <= projected:
                    error(pid, f"题位中的题目未列入试卷 {sorted(slot_questions - projected)}")
                if not projected <= slot_questions:
                    error(pid, f"试卷中的题目没有对应题位 {sorted(projected - slot_questions)}")
            sources(pid, paper["source_refs"], paper["status"] == "published")
        for pid, profile in records["profile"].items():
            sources(pid, profile["source_refs"], profile["status"] == "published")

        solution_keys = {}
        for aid, item in records.get("analysis", {}).items():
            question = questions.get(item["question_id"])
            if question is None:
                error(aid, f"题目不存在 {item['question_id']}")
            else:
                current_revision(aid, item, question, "解析")
            key = (item["question_id"], item["question_revision"], item["solution_key"])
            if key in solution_keys:
                error(aid, f"解法键重复 {item['solution_key']}")
            solution_keys[key] = aid
            for reference in item["references"]:
                if reference not in reference_ids:
                    error(aid, f"引用不存在 {reference}")
            if item["source_ref"]:
                sources(aid, [item["source_ref"]], item["status"] == "published", allow_labeled=True)
            elif item["origin"] == "source_analysis":
                error(aid, "第三方解析必须登记来源")

        seen_links = set()
        for lid, link in records.get("strategy_link", {}).items():
            question = questions.get(link["question_id"])
            if question is None:
                error(lid, f"题目不存在 {link['question_id']}")
            else:
                current_revision(lid, link, question, "关联")
            if link["strategy_id"] not in records.get("strategy", {}):
                error(lid, f"套路不存在 {link['strategy_id']}")
            # Same strategy may be preferred for one solution and rejected for
            # another; uniqueness is per solution and role.
            key = (link["question_id"], link["question_revision"], link["strategy_id"],
                   link["solution_key"], link["role"])
            if key in seen_links:
                error(lid, f"题目与套路关联重复 {link['strategy_id']}")
            seen_links.add(key)
            if link["solution_key"] and (link["question_id"], link["question_revision"], link["solution_key"]) not in solution_keys:
                error(lid, f"解法键不存在 {link['solution_key']}")
            if link["applicability"] == "applicable" and link["verification"] != "verified":
                error(lid, "可用关联必须经过验证")

        for sid, strategy in records.get("strategy", {}).items():
            refs(sid, strategy["method_ids"], result.methods, "方法")
            owned = set()
            for nid in strategy["node_ids"]:
                node = nodes.get(nid, {}).get("meta")
                if node is None:
                    error(sid, f"知识引用不存在 {nid}")
                elif node["module"] != strategy["module"]:
                    error(sid, f"知识模块不一致 {nid}")
                elif strategy["status"] == "published" and node["status"] == "deprecated":
                    # 五口径：套路发布不要求节点同步 published（节点 draft 保留），
                    # 但不得引用已废弃知识。
                    error(sid, f"已发布套路引用了已废弃知识 {nid}")
                if node is not None:
                    owned.update(item["id"] for field in ("formulas", "rules") for item in node.get(field, []))
            for reference in strategy["reference_ids"]:
                if reference not in owned:
                    error(sid, f"公式或规则 {reference} 不属于所引用的知识节点")
            for item in strategy["counterexamples"]:
                if item["id"] in seen_counterexamples:
                    error(sid, f"反例 ID 重复 {item['id']}")
                seen_counterexamples.add(item["id"])
                if item["question_id"] and item["question_id"] not in questions:
                    error(sid, f"反例题目不存在 {item['question_id']}")
            sources(sid, strategy["source_refs"], strategy["status"] == "published", allow_labeled=True, allow_empty=True)

        for vid, variation in records.get("variation", {}).items():
            for member in variation["members"]:
                if member["kind"] == "question":
                    question = questions.get(member["id"])
                    if question is None:
                        error(vid, f"题目不存在 {member['id']}")
                    elif question["module"] != variation["module"]:
                        error(vid, f"题目模块不一致 {member['id']}")
                else:
                    node = nodes.get(member["id"], {}).get("meta")
                    if node is None:
                        error(vid, f"知识引用不存在 {member['id']}")
                    elif node["module"] != variation["module"]:
                        error(vid, f"知识模块不一致 {member['id']}")
            if not any(member["relation"] == "original" for member in variation["members"]):
                error(vid, "变式组必须包含原始成员")
            sources(vid, variation["source_refs"], variation["status"] == "published" and variation["origin"] == "source")

        for aid, asset in records["asset"].items():
            relative = PurePosixPath(asset["path"])
            folder = (self.root / "questions/assets").resolve()
            suffixes = {"image/png": {".png"}, "image/jpeg": {".jpg", ".jpeg"}, "image/webp": {".webp"}, "image/gif": {".gif"}}
            try:
                if relative.is_absolute() or ".." in relative.parts or ":" in asset["path"] or "\\" in asset["path"]:
                    raise ValueError("素材路径必须位于 questions/assets 内")
                # A proposed batch may carry the asset bytes before they exist on disk.
                pending = changes.get(f"questions/assets/{asset['path']}")
                if pending is not None:
                    if relative.suffix.lower() not in suffixes[asset["media_type"]]:
                        raise ValueError("素材路径或格式不受支持")
                    if len(pending) > 25 * 1024 * 1024 or hashlib.sha256(pending).hexdigest() != asset["sha256"]:
                        raise ValueError("素材大小或 SHA256 不符合登记值")
                    continue
                path = (folder / relative).resolve(strict=True)
                if not path.is_relative_to(folder) or path.suffix.lower() not in suffixes[asset["media_type"]]:
                    raise ValueError("素材路径或格式不受支持")
                if path.stat().st_size > 25 * 1024 * 1024 or hashlib.sha256(path.read_bytes()).hexdigest() != asset["sha256"]:
                    raise ValueError("素材大小或 SHA256 不符合登记值")
            except (OSError, ValueError) as exc:
                error(aid, str(exc))
