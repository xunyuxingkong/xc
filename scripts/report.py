"""从经过验证的文件源输出分类覆盖和公式、规则索引。"""
from collections import Counter

from catalog import ROOT, module_tree
from validation import ValidationService


def main():
    data = ValidationService(ROOT).validate()
    if data.errors:
        raise SystemExit("\n".join(data.errors))
    print("# 全行测分类覆盖")
    for module in module_tree(data.taxonomy):
        leaves = [
            node for category in module["categories"]
            for model in category["models"] for node in model["nodes"]
        ]
        statuses = Counter(item["status"] for item in leaves)
        questions = Counter(q["status"] for q in data.questions.values() if q["module"] == module["id"])
        print(f"{module['name']} | 节点 {dict(statuses)} | 题目 {dict(questions)}")
    print("\n# 公式与规则索引")
    for item in data.nodes.values():
        meta = item["meta"]
        for formula in meta["formulas"]:
            print(f"{formula['id']} | {meta['id']} | {meta['status']} | {formula['name']} | {formula['latex']}")
        for rule in meta.get("rules", []):
            print(f"{rule['id']} | {meta['id']} | {meta['status']} | {rule['title']} | {rule['statement']}")


if __name__ == "__main__":
    main()
