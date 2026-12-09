"""校验阶段零数据；只读取源文件，不修改知识库。"""
import json
import sys
from pathlib import Path
import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
errors = []
def error(where, message): errors.append(f'{where}: {message}')
def read_yaml(path):
    try: return yaml.safe_load(path.read_text(encoding='utf-8'))
    except (OSError, yaml.YAMLError) as exc: error(path, str(exc)); return None
def validate(data, schema, where):
    failures = list(Draft202012Validator(schema).iter_errors(data))
    for e in failures: error(where, f'{"/".join(map(str,e.absolute_path))}: {e.message}')
    return not failures
def front(path):
    try:
        text = path.read_text(encoding='utf-8')
        if not text.startswith('---\n'): raise ValueError('缺少 front matter')
        raw, body = text[4:].split('\n---\n', 1)
        return yaml.safe_load(raw), body
    except (ValueError, OSError, yaml.YAMLError) as exc: error(path, str(exc)); return None, ''
schemas = {n:json.loads((ROOT/'schemas'/f'{n}.schema.json').read_text(encoding='utf-8')) for n in ('taxonomy','knowledge','question')}
taxonomy = read_yaml(ROOT/'knowledge/taxonomy.yaml')
if not isinstance(taxonomy, dict):
    print('\n'.join(errors or ['分类数据必须是对象'])); sys.exit(1)
if not validate(taxonomy,schemas['taxonomy'],'taxonomy'):
    print('\n'.join(errors)); print(f'校验失败：{len(errors)} 项'); sys.exit(1)
ids, classes = set(), {}
def unique(id_, where):
    if id_ in ids: error(where, f'ID 重复 {id_}')
    ids.add(id_)
for cat in taxonomy.get('categories',[]):
    unique(cat['id'],'taxonomy'); classes[cat['id']] = cat
    for model in cat['models']:
        unique(model['id'],'taxonomy'); classes[model['id']] = (cat['id'],model)
        for node in model['nodes']:
            unique(node['id'],'taxonomy'); classes[node['id']] = (cat['id'],model['id'],node)
methods = {}
for path in (ROOT/'knowledge/methods').glob('*.md'):
    meta, body = front(path)
    if isinstance(meta,dict) and 'id' in meta:
        unique(meta['id'],path); methods[meta['id']] = meta
    else: error(path,'方法缺少 ID')
knowledge, formulas = {}, {}
for path in (ROOT/'knowledge/quantitative').rglob('*.md'):
    meta, body = front(path)
    if not isinstance(meta,dict): error(path,'元数据必须为对象'); continue
    if not validate(meta,schemas['knowledge'],path): continue
    nid = meta.get('id'); cls = classes.get(nid)
    if nid in knowledge: error(path, f'知识 ID 重复 {nid}')
    knowledge[nid] = meta
    if not cls or not isinstance(cls,tuple) or len(cls)!=3: error(path, '找不到对应三级分类')
    elif (meta.get('category_id'),meta.get('model_id')) != cls[:2] or meta.get('title') != cls[2]['name'] or meta.get('status') != cls[2]['status']: error(path,'分类、名称或状态不一致')
    if path.stem != nid: error(path,'文件名与 ID 不一致')
    for heading in ('模型定义与识别特征','变量与公式','数学推导与常规解法','典型例题','变式、边界与反例','校验记录与来源'):
        if heading not in body: error(path, f'缺少章节 {heading}')
    for fid in meta.get('formulas',[]):
        unique(fid['id'],path); formulas[fid['id']] = fid
for nid, cls in classes.items():
    if isinstance(cls,tuple) and len(cls)==3:
        if cls[2]['status'] != 'candidate' and nid not in knowledge: error(nid,'非候选分类缺少知识文件')
        if cls[2]['status'] == 'candidate' and nid in knowledge: error(nid,'候选分类不应有知识文件')
questions = {}
for path in (ROOT/'questions').rglob('*.jsonl'):
    for line_no, line in enumerate(path.read_text(encoding='utf-8').splitlines(),1):
        if not line.strip(): continue
        where=f'{path}:{line_no}'
        try: q=json.loads(line)
        except json.JSONDecodeError as exc: error(where,str(exc)); continue
        if not validate(q,schemas['question'],where): continue
        qid=q.get('id'); unique(qid,where); questions[qid]=q
        keys=[o['key'] for o in q.get('options',[])]
        if len(keys)!=len(set(keys)): error(where,'选项键重复')
        if not set(q.get('correct_answer',[])).issubset(keys): error(where,'答案不在选项中')
        if q.get('question_type')=='single_choice' and len(q.get('correct_answer',[]))!=1: error(where,'单选题答案数量不为 1')
        if not q.get('source',{}).get('verified') and any(q.get('source',{}).get(k) for k in ('exam','region','year','paper','number')): error(where,'未核实来源不能填写考试信息')
for nid,meta in knowledge.items():
    for mid in meta.get('methods',[]):
        if mid not in methods: error(nid,f'方法不存在 {mid}')
    for ref in meta.get('prerequisites',[])+meta.get('related_nodes',[]):
        if ref not in knowledge: error(nid,f'知识引用不存在 {ref}')
    for qid in meta.get('question_ids',[]):
        if qid not in questions: error(nid,f'题目不存在 {qid}')
        elif questions[qid].get('primary_node_id') != nid and nid not in questions[qid].get('related_node_ids',[]): error(nid,f'题目未反向引用 {qid}')
for qid,q in questions.items():
    for ref in [q.get('primary_node_id')]+q.get('related_node_ids',[]):
        if ref not in knowledge: error(qid,f'知识引用不存在 {ref}')
        elif qid not in knowledge[ref].get('question_ids',[]): error(qid,f'知识未反向引用题目 {ref}')
    for ref in q.get('method_ids',[]):
        if ref not in methods: error(qid,f'方法不存在 {ref}')
redirects=read_yaml(ROOT/'knowledge/redirects.yaml')
if not isinstance(redirects, dict) or not isinstance(redirects.get('redirects'), list):
    error('redirects','必须是包含 redirects 数组的对象')
    redirects={'redirects': []}
mapping={}
for item in redirects.get('redirects',[]):
    if not isinstance(item,dict) or not isinstance(item.get('from'),str) or not isinstance(item.get('to'),str):
        error('redirects','每条映射必须包含字符串 from 和 to'); continue
    source,target=item.get('from'),item.get('to')
    if source in mapping: error('redirects',f'重复来源 {source}')
    mapping[source]=target
    if source not in classes or target not in classes: error('redirects',f'未知节点 {source} -> {target}')
for start in mapping:
    seen=set(); current=start
    while current in mapping:
        if current in seen: error('redirects',f'重定向成环 {start}'); break
        seen.add(current); current=mapping[current]
if errors:
    print('\n'.join(map(str,errors))); print(f'校验失败：{len(errors)} 项'); sys.exit(1)
print(f'校验通过：{len(classes)} 个分类、{len(knowledge)} 个知识节点、{len(formulas)} 个公式、{len(methods)} 个方法、{len(questions)} 道题。')
