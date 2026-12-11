"""Report curriculum and source coverage directly from the validated Vault."""
import argparse
from collections import Counter
from pathlib import Path

from catalog import MODULES, ROOT
from validation import ValidationService


def render(result):
    lines = ["# 教材覆盖与来源核对", "",
             "| 模块 | 正式教材／章节／知识／关联题 | 可预览教材／章节／知识／关联题 | 已登记来源的知识 |",
             "| --- | --- | --- | ---: |"]
    for module, (label, _, _) in MODULES.items():
        counts = []
        for states in ({"published"}, {"draft", "verified", "published"}):
            books = [book for book in result.records.get("curriculum", {}).values()
                     if book["module"] == module and book["status"] in states]
            chapters = [chapter for book in books for chapter in book["chapters"]]
            ids = {key for chapter in chapters for key in chapter["node_ids"]
                   if result.nodes[key]["meta"]["status"] in states}
            questions = {key for key, item in result.questions.items()
                         if item["module"] == module and item["status"] in states
                         and ids.intersection([item.get("primary_node_id"), *item.get("related_node_ids", [])])}
            counts.append(f"{len(books)}／{len(chapters)}／{len(ids)}／{len(questions)}")
        sourced = sum(bool(item["meta"].get("source_refs")) for item in result.nodes.values()
                      if item["meta"]["module"] == module)
        lines.append(f"| {label} | {counts[0]} | {counts[1]} | {sourced} |")
    lines.extend(["", "## 内容状态", ""])
    for label, items in (("知识", (item["meta"] for item in result.nodes.values())),
                         ("题目", result.questions.values()),
                         ("对比", result.records.get("comparison", {}).values()),
                         ("演示", result.records.get("demo", {}).values())):
        lines.append(f"- {label} {dict(sorted(Counter(item['status'] for item in items).items()))}")
    lines.append(f"- 来源待核实题 {sum(q['source']['type'] != 'original' and not q['source']['verified'] for q in result.questions.values())} 道")
    lines.extend(["", "「可预览」包含草稿、已核验和已发布状态。知识与题目按稳定 ID 在模块内去重。"])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    result = ValidationService(parser.parse_args().root.resolve()).validate()
    if result.errors:
        parser.exit(1, "\n".join(result.errors) + "\n")
    print(render(result))


if __name__ == "__main__":
    main()
