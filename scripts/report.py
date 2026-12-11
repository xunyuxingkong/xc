"""从经过验证的文件源输出分类覆盖和公式、规则索引。"""
import argparse
from collections import Counter
from html import escape
from urllib.parse import quote

from catalog import ROOT, module_tree
from validation import ValidationService

GENERATED = '<!-- scripts/report.py --vault-navigation -->'


def coverage(module, questions):
    categories = module['categories']
    models = [model for category in categories for model in category['models']]
    nodes = [node for model in models for node in model['nodes']]
    node_ids = {node['id'] for node in nodes}
    questions = list(questions)
    module_questions = [q for q in questions if q['module'] == module['id']]
    linked = set()
    for question in questions:
        references = {question.get('primary_node_id'), *question.get('related_node_ids', [])} - {None, ''}
        linked.update(references & node_ids)
    without_links = 0
    linked_questions = 0
    unverified = 0
    originals = 0
    for question in module_questions:
        references = {question.get('primary_node_id'), *question.get('related_node_ids', [])} - {None, ''}
        if not references:
            without_links += 1
        linked_questions += bool(references & node_ids)
        source = question['source']
        if source['type'] == 'original':
            originals += 1
        elif not source['verified']:
            unverified += 1
    statuses = Counter(node['status'] for node in nodes)
    return {
        'categories': len(categories), 'models': len(models), 'nodes': len(nodes),
        'statuses': {status: statuses[status] for status in ('candidate', 'draft', 'verified', 'published', 'deprecated')},
        'questions': len(module_questions), 'linked_questions': linked_questions, 'linked_nodes': len(linked),
        'nodes_without_questions': len(node_ids - linked),
        'questions_without_links': without_links, 'unverified_sources': unverified,
        'original_questions': originals,
    }


def vault_navigation(data):
    lines = [GENERATED, '# 行测分类导航', '',
             '[[Views/待审核知识.base|待审核知识]] · [[Views/已发布知识.base|已发布知识]]', '']

    def link(node, label):
        relative = node['path'].removeprefix('knowledge/')
        return f'[{escape(label).replace("[", "&#91;").replace("]", "&#93;")}]({quote(relative)})'

    references = []
    for module in module_tree(data.taxonomy):
        lines += [f"## {module['name']}", '']
        for category in module['categories']:
            lines += [f"### {category['name']}", '']
            for model in category['models']:
                lines.append(f"- **{model['name']}**")
                for leaf in model['nodes']:
                    node = data.nodes.get(leaf['id'])
                    label = leaf['name'] if node is None else link(node, leaf['name'])
                    lines.append(f"  - {label} · `{leaf['id']}` · {leaf['status']}")
                    if node:
                        meta = node['meta']
                        for item in meta['formulas'] + meta.get('rules', []):
                            title = item.get('name') or item['title']
                            references.append(f"- {link(node, title)} · `{item['id']}` · {meta['status']}")
            lines.append('')
    lines.extend(['## 公式与规则', '', *references, ''])
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vault-navigation', action='store_true', help='重新生成 Vault 根目录的分类导航')
    args = parser.parse_args()
    data = ValidationService(ROOT).validate()
    if data.errors:
        raise SystemExit("\n".join(data.errors))
    if args.vault_navigation:
        target = ROOT / 'knowledge/分类导航.md'
        if target.is_symlink() or (target.exists() and not target.read_text(encoding='utf-8').startswith(GENERATED)):
            raise SystemExit('分类导航目标已经存在，且不是生成文件。')
        target.write_text(vault_navigation(data), encoding='utf-8')
        print(target)
        return
    print("# 全行测分类覆盖")
    for module in module_tree(data.taxonomy):
        stats = coverage(module, data.questions.values())
        questions = Counter(q['status'] for q in data.questions.values() if q['module'] == module['id'])
        print(f"{module['name']} | 一级 {stats['categories']} | 二级 {stats['models']} | "
              f"三级 {stats['nodes']} {stats['statuses']} | 题目 {dict(questions)} | "
              f"关联本模块题 {stats['linked_questions']} | 有题节点 {stats['linked_nodes']} | 无题节点 {stats['nodes_without_questions']} | "
              f"无知识链接题 {stats['questions_without_links']} | "
              f"来源待核实题 {stats['unverified_sources']} | 原创题 {stats['original_questions']}")
    print("\n# 学习声明")
    for kind, label in (("curriculum", "教材"), ("comparison", "对比"), ("demo", "演示")):
        records = data.records.get(kind, {})
        print(f"{label} {len(records)} | {dict(Counter(item['status'] for item in records.values()))}")
        for item in records.values():
            print(f"{item['id']} | {item['module']} | {item['status']} | {item['title']}")
    print("\n# 公式与规则索引")
    for item in data.nodes.values():
        meta = item["meta"]
        for formula in meta["formulas"]:
            print(f"{formula['id']} | {meta['id']} | {meta['status']} | {formula['name']} | {formula['latex']}")
        for rule in meta.get("rules", []):
            print(f"{rule['id']} | {meta['id']} | {meta['status']} | {rule['title']} | {rule['statement']}")


if __name__ == "__main__":
    main()
