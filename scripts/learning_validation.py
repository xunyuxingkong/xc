"""Cross-file checks for learning declarations after schema validation."""

if __package__:
    from .demo_registry import check_parameters
else:
    from demo_registry import check_parameters

VISIBLE = {"published"}
PREVIEW = VISIBLE | {"draft", "verified"}


def validate_learning(result, error, unique, cycles):
    nodes = {key: value["meta"] for key, value in result.nodes.items()}
    references = {
        key: {item["id"] for field in ("formulas", "rules") for item in node.get(field, [])}
        for key, node in nodes.items()
    }
    records = result.records

    def target(owner, node_id, reference=None):
        node = nodes.get(node_id)
        if not node or owner["module"] != node["module"]:
            error(owner["id"], f"未知或跨模块知识 {node_id}")
        elif owner["status"] == "published" and node["status"] not in VISIBLE:
            error(owner["id"], f"发布声明引用了未发布知识 {node_id}")
        if reference and reference not in references.get(node_id, ()):
            error(owner["id"], f"公式或规则 {reference} 不属于 {node_id}")

    for book in records.get("curriculum", {}).values():
        graph = {}
        chapter_ids = {chapter["id"] for chapter in book["chapters"]}
        for chapter in book["chapters"]:
            key = chapter["id"]
            unique(key, book["id"])
            if not set(chapter["required_node_ids"]) <= set(chapter["node_ids"]):
                error(key, "必修知识必须属于本章")
            dependencies = chapter["prerequisite_chapter_ids"]
            if not set(dependencies) <= chapter_ids:
                error(key, "前置章节必须属于同一教材")
            graph[key] = [item for item in dependencies if item in chapter_ids]
            for node in chapter["node_ids"]:
                target(book, node)
        cycles(graph, "前置章节", error)

    for comparison in records.get("comparison", {}).values():
        items = comparison["items"]
        dimensions = comparison["dimensions"]
        key = comparison["id"]
        if len({item["node_id"] for item in items}) != len(items):
            error(key, "对比知识重复")
        if len({item["id"] for item in dimensions}) != len(dimensions):
            error(key, "对比维度重复")
        for item in items:
            target(comparison, item["node_id"], item.get("reference_id"))
        for dimension in dimensions:
            mode = dimension["mode"]
            if mode == "curated":
                if len(dimension.get("values", [])) != len(items):
                    error(key, "自定义维度需要为每个对比项填写内容")
            elif "values" in dimension:
                error(key, "派生维度不能重复保存内容")
            if mode.startswith("reference_") and not all(item.get("reference_id") for item in items):
                error(key, "公式或规则维度需要对应的引用 ID")

    for demo in records.get("demo", {}).values():
        target(demo, demo["node_id"], demo.get("reference_id"))
        try:
            check_parameters(demo)
        except ValueError as exc:
            error(demo["id"], str(exc))

    for key, node in nodes.items():
        learning = node.get("learning", {})
        prompts = [item["reference_id"] for item in learning.get("recall_prompts", [])]
        if len(set(prompts)) != len(prompts) or not set(prompts) <= references[key]:
            error(key, "回忆提示必须引用本节点的唯一公式或规则")
        for formula in node.get("formulas", []):
            symbols = [item["symbol"] for item in formula.get("variables", [])]
            if len(set(symbols)) != len(symbols):
                error(key, f"公式 {formula['id']} 的变量符号重复")
        for locator in node.get("source_locators", []):
            source = locator["source_id"]
            if source not in records.get("source", {}) or source not in node.get("source_refs", []):
                error(key, f"页码定位缺少对应来源 {source}")
        for kind in ("demo", "comparison"):
            for identifier in learning.get(kind + "_ids", []):
                declaration = records.get(kind, {}).get(identifier)
                related = [] if declaration is None else (
                    [declaration["node_id"]] if kind == "demo" else
                    [item["node_id"] for item in declaration["items"]]
                )
                if key not in related:
                    error(key, f"未知或不属于本节点的声明 {identifier}")
                elif node["status"] == "published" and declaration["status"] not in VISIBLE:
                    error(key, f"已发布知识引用了未发布声明 {identifier}")
