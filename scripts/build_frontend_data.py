"""将校验后的文件源导出为迁移期间网页可读的派生数据。"""
import json
import os
from tempfile import NamedTemporaryFile

from catalog import ROOT, module_tree
from validation import ValidationService


def main():
    result = ValidationService(ROOT).validate()
    if result.errors:
        raise SystemExit("\n".join(result.errors))
    modules = module_tree(result.taxonomy)
    taxonomy = {
        "version": result.taxonomy["version"], "modules": modules,
        "categories": [cat for module in modules for cat in module["categories"]],
    }
    nodes = [{key: item[key] for key in ("meta", "body")} for item in result.nodes.values()]
    # Legacy practice renders text choices and grades only single-choice / calculation.
    questions = [
        q for q in result.questions.values()
        if q["question_type"] in {"single_choice", "calculation"} and not q.get("group_id")
        and all("text" in choice for choice in q["options"])
    ]
    data = {"taxonomy": taxonomy, "nodes": nodes, "questions": questions}
    output = ROOT / "frontend/data.js"
    content = "window.KNOWLEDGE_DATA = " + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + ";\n"
    with NamedTemporaryFile(dir=output.parent, delete=False) as temp:
        temp.write(content.encode("utf-8"))
    try:
        os.replace(temp.name, output)
    finally:
        if os.path.exists(temp.name):
            os.unlink(temp.name)
    print(f"已生成 {output.relative_to(ROOT)}：{len(nodes)} 个节点，{len(questions)} 道网页兼容题。")


if __name__ == "__main__":
    main()
