"""将文件知识源导出为离线前端可读取的派生数据。"""
import json
import subprocess
import sys
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]
subprocess.run([sys.executable, str(ROOT / 'scripts/validate.py')], check=True)
taxonomy = yaml.safe_load((ROOT / 'knowledge/taxonomy.yaml').read_text(encoding='utf-8'))
nodes = []
for path in sorted((ROOT / 'knowledge/quantitative').rglob('*.md')):
    content = path.read_text(encoding='utf-8')
    meta, body = content[4:].split('\n---\n', 1)
    nodes.append({'meta': yaml.safe_load(meta), 'body': body.strip()})
questions = []
for path in sorted((ROOT / 'questions').rglob('*.jsonl')):
    questions.extend(json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip())
data = {'taxonomy': taxonomy, 'nodes': nodes, 'questions': questions}
output = ROOT / 'frontend/data.js'
output.write_text('window.KNOWLEDGE_DATA = ' + json.dumps(data, ensure_ascii=False).replace('</', '<\\/') + ';\n', encoding='utf-8')
print(f'已生成 {output.relative_to(ROOT)}：{len(nodes)} 个节点，{len(questions)} 道题。')
