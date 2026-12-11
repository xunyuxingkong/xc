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
    from .catalog import MODULES, NODE_NAME, RECORD_TYPES, knowledge_paths, markdown, module_tree, read_jsonl, record_paths
else:
    from catalog import MODULES, NODE_NAME, RECORD_TYPES, knowledge_paths, markdown, module_tree, read_jsonl, record_paths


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
        names = ("taxonomy", "knowledge", "question", "source", *RECORD_TYPES,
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
                    elif schema(record_type, item, where):
                        unique(item["id"], where)
                        records[item["id"]] = item
            result.records[record_type] = records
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
        self._references(result, error)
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

    def _references(self, result, error):
        records, nodes, questions = result.records, result.nodes, result.questions

        def refs(where, ids, collection, label, module=None):
            for identifier in ids:
                item = collection.get(identifier)
                if item is None:
                    error(where, f"{label}不存在 {identifier}")
                elif module and item.get("module") != module:
                    error(where, f"{label}模块不一致 {identifier}")

        def sources(where, ids, verified=False):
            refs(where, ids, records["source"], "来源")
            if verified and (not ids or any(not records["source"].get(s, {}).get("verified") for s in ids)):
                error(where, "发布需要已核实的来源")

        for nid, node in nodes.items():
            meta = node["meta"]
            refs(nid, meta["methods"], result.methods, "方法")
            refs(nid, meta["prerequisites"] + meta["related_nodes"], nodes, "知识引用")
            sources(nid, meta.get("source_refs", []), meta["status"] == "published" and meta.get("kind") in {"fact", "theory"})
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
            if q["question_type"] == "single_choice" and len(q["correct_answer"]) != 1:
                error(qid, "单选题答案数量不为 1")
            if not q["source"]["verified"] and any(q["source"][key] is not None for key in ("exam", "region", "year", "paper", "number")):
                error(qid, "未核实来源不能填写考试信息")
            for nid in [q["primary_node_id"], *q["related_node_ids"]]:
                node = nodes.get(nid, {}).get("meta")
                if node is None:
                    error(qid, f"知识引用不存在 {nid}")
                elif qid not in node["question_ids"]:
                    error(qid, f"知识未反向引用题目 {nid}")
                if node and nid == q["primary_node_id"] and q["module"] != node["module"]:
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
            if q["status"] == "published" and q["source"]["type"] != "original" and not q["source"]["verified"]:
                error(qid, "来源未核实的非原创题不能发布")
            if q.get("source_ref"):
                sources(qid, [q["source_ref"]], q["status"] == "published")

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
        for pid, paper in records["paper"].items():
            refs(pid, [paper["profile_id"]], records["profile"], "考试配置")
            refs(pid, paper["group_ids"], records["group"], "题组")
            refs(pid, paper["question_ids"], questions, "题目")
            if set(paper["sequence"]) != set(paper["question_ids"] + paper["group_ids"]):
                error(pid, "试卷顺序须覆盖全部单题和题组")
            profile = records["profile"].get(paper["profile_id"])
            included = paper["question_ids"] + [qid for gid in paper["group_ids"] for qid in records["group"].get(gid, {}).get("question_ids", [])]
            if len(included) != len(set(included)):
                error(pid, "试卷包含重复题目")
            if profile and not profile["allow_multiple_choice"] and any(questions.get(qid, {}).get("question_type") == "multiple_choice" for qid in included):
                error(pid, "考试配置不允许多选题")
            sources(pid, paper["source_refs"], paper["status"] == "published")
        for pid, profile in records["profile"].items():
            sources(pid, profile["source_refs"], profile["status"] == "published")
        for aid, asset in records["asset"].items():
            relative = PurePosixPath(asset["path"])
            folder = (self.root / "questions/assets").resolve()
            suffixes = {"image/png": {".png"}, "image/jpeg": {".jpg", ".jpeg"}, "image/webp": {".webp"}, "image/gif": {".gif"}}
            try:
                if relative.is_absolute() or ".." in relative.parts or ":" in asset["path"] or "\\" in asset["path"]:
                    raise ValueError("素材路径必须位于 questions/assets 内")
                path = (folder / relative).resolve(strict=True)
                if not path.is_relative_to(folder) or path.suffix.lower() not in suffixes[asset["media_type"]]:
                    raise ValueError("素材路径或格式不受支持")
                if path.stat().st_size > 25 * 1024 * 1024 or hashlib.sha256(path.read_bytes()).hexdigest() != asset["sha256"]:
                    raise ValueError("素材大小或 SHA256 不符合登记值")
            except (OSError, ValueError) as exc:
                error(aid, str(exc))
