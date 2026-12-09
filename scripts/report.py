"""输出分类统计及从知识源提取的公式索引，默认不落盘。"""
from collections import Counter
from pathlib import Path
import yaml
ROOT=Path(__file__).resolve().parents[1]
taxonomy=yaml.safe_load((ROOT/'knowledge/taxonomy.yaml').read_text(encoding='utf-8'))
print('# 分类统计')
for cat in taxonomy['categories']:
    nodes=[n for m in cat['models'] for n in m['nodes']]
    states=Counter(n['status'] for n in nodes)
    print(f"{cat['id']} {cat['name']}：{len(cat['models'])} 个二级，{len(nodes)} 个三级；"+'，'.join(f'{k}={v}' for k,v in sorted(states.items())))
print('\n# 公式索引（派生）')
for path in sorted((ROOT/'knowledge/quantitative').rglob('*.md')):
    meta=yaml.safe_load(path.read_text(encoding='utf-8').split('---',2)[1])
    for f in meta['formulas']: print(f"{f['id']} | {meta['id']} | {meta['status']} | {f['name']} | {f['latex']} | {'；'.join(f['conditions'])}")
