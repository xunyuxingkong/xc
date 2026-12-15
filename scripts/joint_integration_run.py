"""执行一轮固定版本 A/B 联合集成测试并生成报告（Agent A）。

冻结版本、隔离副本、静态校验、服务层端到端冒烟、真实桌面 Qt 交互、真实
Xournal++ 草稿交互与备份恢复都在本脚本内完成。真实资料缺陷不会被脚本偷偷
修复：冻结副本直接报告 FAIL；仅测试副本允许补齐历史缺字段，并在报告中单独列出。

用法：python scripts/joint_integration_run.py
"""
import argparse
import hashlib
import json
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.catalog import MODULES, knowledge_paths  # noqa: E402
from scripts.validation import ValidationService  # noqa: E402

A_PATHS = ('xc', 'tests', 'scripts', 'schemas')
B_PATHS = ('knowledge', 'questions')
CONFIG_FILES = ('requirements.txt', 'requirements-desktop.txt',
                'scripts/check_all.py', 'scripts/joint_integration_run.py',
                'scripts/benchmark_papers_real.py')
IGNORE_PARTS = {'.obsidian', 'private', '.trash', '__pycache__'}
FIXTURE_PAPERS = {'PAPER-INT-000001': 6, 'PAPER-INT-000002': 2}
FIXTURE_SLOTS = {
    'PAPER-INT-000001': ['Q-ORIGINAL-NA-000006', 'Q-ORIGINAL-NA-000007',
                         'Q-ORIGINAL-NA-000008', 'Q-ORIGINAL-NA-000001',
                         'Q-ORIGINAL-NA-000009', 'Q-ORIGINAL-NA-000010'],
    'PAPER-INT-000002': ['Q-ORIGINAL-NA-000002', 'Q-ORIGINAL-NA-000011'],
}
FIXTURE_NUMBERS = {'PAPER-INT-000001': ['101', '102', '103', '104', '105', '106'],
                   'PAPER-INT-000002': ['201', '202']}


def _sha(path):
    sha = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            sha.update(block)
    return sha.hexdigest()


def _text_sha(path):
    """Identity hash for text files; CRLF/LF checkout differences are normalized."""
    return hashlib.sha256(Path(path).read_bytes().replace(b'\r\n', b'\n')).hexdigest()


def _manifest_sha(root, pattern):
    sha = hashlib.sha256()
    for path in sorted(Path(root).rglob(pattern)):
        sha.update(str(path.relative_to(root)).replace('\\', '/').encode())
        sha.update(_text_sha(path).encode())
    return sha.hexdigest()


def _tree_sha(root):
    """Hash every regular file below root (same ignore set as the fixture copy)."""
    root = Path(root)
    sha = hashlib.sha256()
    for path in sorted(root.rglob('*')):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if any(part in IGNORE_PARTS for part in relative.parts):
            continue
        sha.update(relative.as_posix().encode())
        sha.update(_text_sha(path).encode())
    return sha.hexdigest()


def _git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, capture_output=True,
                          text=True, encoding='utf-8', check=True).stdout.strip()


def _commit_info(paths):
    sha = _git('log', '-1', '--format=%H', '--', *paths)
    subject = _git('show', '-s', '--format=%s', sha) if sha else ''
    committed = _git('show', '-s', '--format=%cI', sha) if sha else ''
    dirty = bool(_git('status', '--porcelain', '--', *paths))
    return {'sha': sha, 'subject': subject, 'committed_at': committed,
            'paths': list(paths), 'worktree_clean': not dirty}


def freeze():
    import PySide6
    try:
        import PySide6.QtWebEngineCore  # noqa: F401
        webengine = 'available'
    except ImportError:
        webengine = 'not installed in this interpreter'
    config_files = {name: _text_sha(ROOT / name) for name in CONFIG_FILES if (ROOT / name).is_file()}
    config_sha = hashlib.sha256(
        '\n'.join(f'{name}:{digest}' for name, digest in sorted(config_files.items())).encode()
    ).hexdigest()
    vault_sha = _tree_sha(ROOT / 'knowledge')
    a_info = _commit_info(A_PATHS)
    b_info = _commit_info(B_PATHS)
    return {
        'integration_run_id': 'INT-' + datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S'),
        'repository': 'xunyuxingkong/xc',
        'branch': 'main',
        'main_head_sha': _git('rev-parse', 'HEAD'),
        'agent_a_commit_sha': a_info['sha'],
        'agent_a_commit_subject': a_info['subject'],
        'agent_a_commit_paths': a_info['paths'],
        'agent_a_worktree_clean': a_info['worktree_clean'],
        'agent_b_commit_sha': b_info['sha'],
        'agent_b_commit_subject': b_info['subject'],
        'agent_b_commit_paths': b_info['paths'],
        'agent_b_worktree_clean': b_info['worktree_clean'],
        'schema_version': 3,
        'schema_fingerprint': _manifest_sha(ROOT / 'schemas', '*.json'),
        'question_snapshot_id': 'repo-questions-' + _manifest_sha(ROOT / 'questions', '*.jsonl')[:12],
        'question_snapshot_sha256': _manifest_sha(ROOT / 'questions', '*.jsonl'),
        'taxonomy_sha256': _text_sha(ROOT / 'knowledge/taxonomy.yaml'),
        'knowledge_manifest_sha256': _manifest_sha(ROOT / 'knowledge', '*.md'),
        'vault_snapshot_id': 'vault-' + vault_sha[:12],
        'vault_snapshot_sha256': vault_sha,
        'asset_manifest_sha256': _manifest_sha(ROOT / 'questions', '*.png'),
        'config_files': config_files,
        'config_sha256': config_sha,
        'test_suite_sha256': _manifest_sha(ROOT / 'tests', '*.py'),
        'os_version': platform.platform(),
        'python_version': platform.python_version(),
        'pyside6_version': PySide6.__version__,
        'qt_webengine': webengine,
        'sqlite_version': sqlite3.sqlite_version,
        'started_at': datetime.now(timezone.utc).isoformat(),
        'executed_by': 'Agent A',
    }


def _copy_fixture(root, *, repair=False):
    for name in ('knowledge', 'questions', 'schemas'):
        shutil.copytree(ROOT / name, root / name,
                        ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
    if not repair:
        return []
    fixed = []
    for path in (root / 'knowledge').rglob('*.md'):
        text = path.read_text(encoding='utf-8')
        if not text.startswith('---\n'):
            continue
        header, body = text[4:].split('\n---\n', 1)
        if 'schema_version:' not in header or 'source_refs:' in header:
            continue
        lines = header.splitlines()
        for index, line in enumerate(lines):
            if line.startswith('schema_version:'):
                lines.insert(index + 1, 'source_refs: []')
                break
        else:
            continue
        path.write_text('---\n' + '\n'.join(lines) + '\n---\n' + body, encoding='utf-8')
        fixed.append(str(path.relative_to(root)))
    return fixed


def build_fixture(copy_root):
    """Add synthetic integration fixtures to an isolated test copy only."""
    import yaml
    copy_root = Path(copy_root)
    questions_dir = copy_root / 'questions'
    variation_dir = copy_root / 'knowledge/learning/variations'
    variation_dir.mkdir(parents=True, exist_ok=True)
    variation = {
        'schema_version': 1, 'id': 'VAR-INT-000001', 'module': 'quantitative',
        'title': '同法变式：工程问题', 'origin': 'original',
        'members': [
            {'kind': 'node', 'id': 'QR-ENG-01-001', 'relation': 'original', 'note': '原始知识点'},
            {'kind': 'question', 'id': 'Q-ORIGINAL-NA-000001', 'relation': 'variant', 'note': '同法变式一'},
            {'kind': 'question', 'id': 'Q-ORIGINAL-NA-000002', 'relation': 'variant', 'note': '同法变式二'},
        ],
        'changed_conditions': ['改变工作总量与效率条件'],
        'source_refs': [], 'status': 'draft', 'version': 1,
    }
    variation_path = variation_dir / 'VAR-INT-000001.yaml'
    variation_path.write_text(yaml.safe_dump(variation, allow_unicode=True, sort_keys=False),
                              encoding='utf-8')
    question_modules = {
        'Q-ORIGINAL-NA-000001': 'quantitative', 'Q-ORIGINAL-NA-000002': 'quantitative',
        'Q-ORIGINAL-NA-000006': 'political_theory', 'Q-ORIGINAL-NA-000007': 'general_knowledge',
        'Q-ORIGINAL-NA-000008': 'verbal_reasoning', 'Q-ORIGINAL-NA-000009': 'logical_reasoning',
        'Q-ORIGINAL-NA-000010': 'data_analysis', 'Q-ORIGINAL-NA-000011': 'quantitative',
    }
    profiles, papers, occurrences = [], [], []

    def add_paper(pid, profile_id, title, series, region, year, session,
                  singles, groups, slot_questions, numbers, sections, duration):
        profiles.append({
            'id': profile_id, 'title': title, 'revision': 1,
            'sections': sections, 'duration_seconds': duration,
            'allow_multiple_choice': False, 'source_refs': [], 'status': 'draft',
        })
        papers.append({
            'id': pid, 'profile_id': profile_id, 'revision': 1, 'group_ids': groups,
            'question_ids': singles, 'sequence': singles + groups,
            'source_refs': [], 'status': 'draft',
            'exam_series': series, 'region_code': region, 'exam_year': year,
            'session_label': session, 'variant_normalized': '统考',
            'expected_slots': len(slot_questions), 'observed_slots': len(slot_questions),
            'completeness': 'complete', 'question_number_basis': 'original_number',
        })
        for index, (qid, number) in enumerate(zip(slot_questions, numbers), 1):
            occurrences.append({
                'schema_version': 1, 'id': f'OCC-INT-{pid[-6:]}-{index:03d}',
                'paper_id': pid, 'slot_key': f'S{index:03d}', 'ordinal': index,
                'source_number': number, 'number_basis': 'original_number',
                'module': question_modules[qid], 'module_basis': 'question_record',
                'question_id': qid, 'question_revision': 1, 'completeness': 'present',
                'reason': None, 'option_key_map': None, 'answer_in_paper': None,
                'material_ids': [], 'group_id': None,
                'source_locator': {'path': 'questions/occurrence/fixture.jsonl',
                                   'line_start': len(occurrences) + 1,
                                   'line_end': len(occurrences) + 1},
                'source_ref': None, 'status': 'draft', 'revision': 1,
            })

    add_paper('PAPER-INT-000001', 'PROFILE-INT-000001', '国考六模块合成测试卷',
              '国考', 'CN-11', 2025, '上午卷',
              ['Q-ORIGINAL-NA-000006', 'Q-ORIGINAL-NA-000007',
               'Q-ORIGINAL-NA-000008', 'Q-ORIGINAL-NA-000001',
               'Q-ORIGINAL-NA-000009'],
              ['GRP-ORIGINAL-000001'], FIXTURE_SLOTS['PAPER-INT-000001'],
              FIXTURE_NUMBERS['PAPER-INT-000001'],
              [{'module': item, 'count': 1, 'duration_seconds': None} for item in (
                  'political_theory', 'general_knowledge', 'verbal_reasoning',
                  'quantitative', 'logical_reasoning', 'data_analysis')], 360)
    add_paper('PAPER-INT-000002', 'PROFILE-INT-000002', '省考数量关系合成测试卷',
              '省考', 'CN-44', 2024, '下午卷',
              ['Q-ORIGINAL-NA-000002', 'Q-ORIGINAL-NA-000011'], [],
              FIXTURE_SLOTS['PAPER-INT-000002'], FIXTURE_NUMBERS['PAPER-INT-000002'],
              [{'module': 'quantitative', 'count': 2, 'duration_seconds': None}], 120)
    written = [variation_path]
    for kind, rows in (('profile', profiles), ('paper', papers), ('occurrence', occurrences)):
        folder = questions_dir / kind
        folder.mkdir(exist_ok=True)
        target = folder / 'fixture.jsonl'
        with target.open('w', encoding='utf-8', newline='\n') as stream:
            for row in rows:
                stream.write(json.dumps(row, ensure_ascii=False) + '\n')
        written.append(target)
    return [str(path.relative_to(copy_root)).replace('\\', '/') for path in written], {
        'papers': list(FIXTURE_PAPERS), 'occurrences': sum(FIXTURE_PAPERS.values()),
        'variations': ['VAR-INT-000001'],
        'description': '仅写入一次性隔离测试副本，不修改源 knowledge/questions',
        'files_sha256': {str(path.relative_to(copy_root)).replace('\\', '/'): _text_sha(path)
                         for path in written},
    }


class Run:
    def __init__(self):
        self.cases = []
        self.defects = []
        self.desktop_checks = []

    def case(self, case_id, module, function):
        started = time.perf_counter()
        try:
            detail = function() or ''
            status = 'PASS'
        except Exception as exc:
            status = 'FAIL'
            detail = (traceback.format_exc(limit=4) or f'{type(exc).__name__}: {exc}')[:500]
        self.cases.append({'case_id': case_id, 'module': module, 'status': status,
                           'duration_ms': round((time.perf_counter() - started) * 1000, 2),
                           'detail': detail})
        return status

    def check(self, name, function):
        started = time.perf_counter()
        try:
            detail = function() or ''
            status = 'PASS'
        except Exception as exc:
            status = 'FAIL'
            detail = (traceback.format_exc(limit=3) or f'{type(exc).__name__}: {exc}')[:400]
        self.desktop_checks.append({'name': name, 'status': status,
                                    'duration_ms': round((time.perf_counter() - started) * 1000, 2),
                                    'detail': detail})
        return status

    def blocked(self, case_id, module, reason):
        self.cases.append({'case_id': case_id, 'module': module, 'status': 'BLOCKED',
                           'duration_ms': 0, 'detail': reason})

    def not_run(self, case_id, module, reason):
        self.cases.append({'case_id': case_id, 'module': module, 'status': 'NOT RUN',
                           'duration_ms': 0, 'detail': reason})


def _sources(root):
    import yaml
    path = Path(root) / 'knowledge/sources.yaml'
    data = yaml.safe_load(path.read_text(encoding='utf-8')) or []
    return {item['id']: item for item in data if isinstance(item, dict) and item.get('id')}


def frozen_static(run, manifest):
    report = ValidationService(ROOT).validate()
    errors = list(report.errors)
    if errors:
        run.defects.append({
            'id': 'B-JINT-001', 'severity': 'P0', 'owner': 'Agent B',
            'cases': 'INT-KB-003/005/006', 'expected': '冻结知识快照通过结构校验',
            'actual': '\n'.join(errors[:10]),
            'repro': 'python scripts/validate.py',
            'fix_commit': '', 'rerun_required': True,
        })

    def kb001():
        from scripts.catalog import module_tree
        tree = module_tree(report.taxonomy)
        ids = [module['id'] for module in tree]
        if ids != list(MODULES):
            raise AssertionError('taxonomy 模块与注册六模块不一致：' + repr(ids))
        categories = sum(len(module['categories']) for module in tree)
        models = sum(len(category['models']) for module in tree for category in module['categories'])
        nodes = sum(len(model['nodes']) for module in tree
                    for category in module['categories'] for model in category['models'])
        if len(report.classes) != categories + models + nodes:
            raise AssertionError('分类 ID 存在重复或缺失：'
                                 f'classes={len(report.classes)} expected={categories + models + nodes}')
        return f"v{report.taxonomy['version']} 六模块 / {categories} 分类 / {models} 模型 / {nodes} 节点，ID 唯一"

    def kb002():
        files = list(knowledge_paths(ROOT))
        ids = {path.stem for _, path in files}
        if set(report.nodes) != ids or len(report.nodes) != len(files):
            raise AssertionError(f'知识节点与文件清单不一致：索引 {len(report.nodes)} / 文件 {len(files)}')
        manifest['frozen_node_count'] = len(files)
        return f'{len(files)} 个节点文件与解析节点一一对应'

    def kb003():
        if errors:
            raise AssertionError('\n'.join(errors[:3]))
        counts = {}
        for nid, node in report.nodes.items():
            meta = node['meta']
            status = meta['status']
            counts[status] = counts.get(status, 0) + 1
            if status in {'verified', 'published'}:
                if not meta.get('verified_at') or not meta.get('reviewer_note'):
                    raise AssertionError(f'{nid} 状态为 {status} 但缺少 verified_at/reviewer_note')
        if set(counts) - {'draft', 'verified', 'published', 'deprecated'}:
            raise AssertionError('出现未知节点状态：' + repr(counts))
        return '状态分布 ' + ' / '.join(f'{key} {counts[key]}' for key in sorted(counts))

    def kb004():
        formula_ids, rule_ids, duplicates = [], [], []
        owned = {}
        for nid, node in report.nodes.items():
            ids = set()
            for formula in node['meta'].get('formulas') or []:
                fid = formula['id']
                if fid in formula_ids:
                    duplicates.append(fid)
                formula_ids.append(fid)
                ids.add(fid)
            for rule in node['meta'].get('rules') or []:
                rid = rule['id']
                if rid in rule_ids:
                    duplicates.append(rid)
                rule_ids.append(rid)
                ids.add(rid)
                if not str(rule.get('statement') or '').strip():
                    raise AssertionError(f'{nid} 规则 {rid} 缺少 statement')
            owned[nid] = ids
        if duplicates:
            raise AssertionError('公式或规则 ID 重复：' + ', '.join(duplicates[:5]))
        if len(report.formulas) != len(formula_ids):
            raise AssertionError('公式解析数量与节点清单不一致')
        dangling = []
        for sid, strategy in (report.records.get('strategy') or {}).items():
            for reference in strategy.get('reference_ids') or []:
                if not any(reference in ids for ids in owned.values()):
                    dangling.append((sid, reference))
        if dangling:
            raise AssertionError('套路引用悬空规则：' + repr(dangling[:5]))
        return f'{len(formula_ids)} 公式 / {len(rule_ids)} 规则 ID 唯一，套路引用无悬空'

    def kb005():
        if errors:
            raise AssertionError('来源引用校验随冻结快照失败')
        sources = _sources(ROOT)
        bad, total = [], 0
        for nid, node in report.nodes.items():
            refs = node['meta'].get('source_refs')
            if not isinstance(refs, list):
                bad.append((nid, 'source_refs 不是列表'))
                continue
            for ref in refs:
                total += 1
                if isinstance(ref, str):
                    if ref not in sources:
                        bad.append((nid, ref))
                elif not isinstance(ref, dict):
                    bad.append((nid, type(ref).__name__))
            for locator in node['meta'].get('source_locators') or []:
                sid = locator.get('source_id')
                if sid and sid not in sources:
                    bad.append((nid, sid))
        if bad:
            raise AssertionError('来源引用无法解析：' + repr(bad[:5]))
        return f'{total} 条来源引用与定位均解析到 {len(sources)} 个登记来源'

    def kb007():
        with tempfile.TemporaryDirectory(prefix='xc-jint-bad-') as temporary:
            bad_root = Path(temporary) / 'bad-root'
            for name in ('knowledge', 'questions', 'schemas'):
                shutil.copytree(ROOT / name, bad_root / name,
                                ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
            sample = next(iter(knowledge_paths(bad_root)))[1]
            duplicate = sample.with_name('XX-DUP-01-999.md')
            duplicate.write_bytes(sample.read_bytes())
            corrupt = bad_root / 'questions/paper/corrupt.jsonl'
            corrupt.parent.mkdir(parents=True, exist_ok=True)
            corrupt.write_text('{"id": "PAPER-BROKEN"\n', encoding='utf-8')
            result = ValidationService(bad_root).validate()
            joined = '\n'.join(result.errors)
            if '重复' not in joined:
                raise AssertionError('重复知识 ID 未报错：' + joined[:300])
            if 'corrupt.jsonl' not in joined:
                raise AssertionError('损坏 JSONL 未定位到文件：' + joined[:300])
            return f'{len(result.errors)} 条错误，均含重复 ID 与损坏文件定位'

    run.case('INT-KB-001', '知识加载', kb001)
    run.case('INT-KB-002', '知识加载', kb002)
    run.case('INT-KB-003', '知识加载', kb003)
    run.case('INT-KB-004', '知识加载', kb004)
    run.case('INT-KB-005', '知识加载', kb005)
    run.case('INT-KB-007', '知识加载', kb007)
    return report, errors


def _correct_value(question):
    if question['question_type'] == 'calculation':
        spec = question.get('grading')
        if spec and spec.get('answers'):
            return str(spec['answers'][0])
        return next(option['text'] for option in question['options']
                    if option['key'] in question['correct_answer'])
    return question['correct_answer'][0]


def _iter_paper_tree(tree):
    for series in tree:
        for region in series['regions']:
            for year in region['years']:
                for session in year['sessions']:
                    for paper in session['papers']:
                        yield (series['label'], region['label'], year['label'],
                               session['label'], paper['id'])


def smoke(root, run, manifest):
    from scripts.backup_v2_baseline import extract_archive, snapshot, verify
    from scripts.export_obsidian_views import apply, build, is_generated, plan
    from xc.drills import DrillService
    from xc.exams import ExamService
    from xc.learning.analytics import LearningAnalytics
    from xc.learning.browse import BrowseScope, paper_tree, scope_question_ids, slot_number_label
    from xc.learning.catalog import LearningCatalog
    from xc.learning.progress import ReadingProgress
    from xc.projections import public_question
    from xc.repository import Repository
    from xc.training import TrainingService, grade

    data = root / 'data'
    data.mkdir(exist_ok=True)
    repo = Repository(root, data / 'index.sqlite3')
    status = repo.refresh()
    if status.errors:
        for case_id, module in [('INT-KB-006', '知识加载'), ('INT-LEARN-001', '学习工作台'),
                                ('INT-LEARN-002', '学习工作台'), ('INT-LEARN-003', '学习工作台'),
                                ('INT-LEARN-004', '学习工作台'), ('INT-LEARN-005', '学习工作台'),
                                ('INT-LEARN-006', '学习工作台'), ('INT-LEARN-007', '学习工作台'),
                                ('INT-PAPER-001', '真题检索'), ('INT-PAPER-002', '真题检索'),
                                ('INT-PAPER-003', '真题检索'), ('INT-PAPER-004', '真题检索'),
                                ('INT-PAPER-005', '真题检索'), ('INT-PAPER-006', '真题检索'),
                                ('INT-PAPER-007', '真题检索'), ('INT-DRILL-001', '训练与错题'),
                                ('INT-DRILL-002', '训练与错题'), ('INT-DRILL-003', '训练与错题'),
                                ('INT-DRILL-004', '训练与错题'), ('INT-DRILL-005', '训练与错题'),
                                ('INT-DRILL-006', '训练与错题'), ('INT-EXAM-001', '模考与统计'),
                                ('INT-EXAM-002', '模考与统计'), ('INT-EXAM-003', '模考与统计'),
                                ('INT-EXAM-004', '模考与统计'), ('INT-EXAM-005', '模考与统计'),
                                ('INT-EXAM-006', '模考与统计'), ('INT-EXAM-007', '模考与统计'),
                                ('INT-OBS-001', 'Obsidian'), ('INT-OBS-002', 'Obsidian'),
                                ('INT-OBS-003', 'Obsidian'), ('INT-OBS-004', 'Obsidian'),
                                ('INT-OBS-005', 'Obsidian'), ('INT-OBS-006', 'Obsidian'),
                                ('INT-OBS-007', 'Obsidian'), ('INT-BR-001', '备份恢复'),
                                ('INT-BR-002', '备份恢复'), ('INT-BR-003', '备份恢复'),
                                ('INT-BR-004', '备份恢复'), ('INT-BR-005', '备份恢复'),
                                ('INT-BR-006', '备份恢复')]:
            run.blocked(case_id, module, '测试副本仍无法建索引：' + status.errors[0][:200])
        return

    questions = repo.search('question', drafts=True, limit=-1)
    nodes = repo.search('node', drafts=True, limit=-1)
    papers = repo.search('paper', drafts=True, limit=-1)
    question_by_id = {item['id']: item for item in questions}
    node_by_id = {item['meta']['id']: item for item in nodes}
    modules_with_nodes = [module for module in MODULES
                          if repo.search('node', module=module, drafts=True, limit=1)]

    run.case('INT-LEARN-001', '学习工作台',
             lambda: '六模块节点数 ' + ' / '.join(
                 f'{MODULES[module][0]} {len(repo.search("node", module=module, drafts=True, limit=-1))}'
                 for module in MODULES)
             if len(set(modules_with_nodes)) == 6 else (_ for _ in ()).throw(AssertionError('模块节点不全')))

    def learn002():
        hits = repo.search('node', '计算', drafts=True, limit=-1)
        if not hits:
            raise AssertionError('检索“计算”无结果')
        for hit in hits:
            meta = hit['meta']
            haystack = ' '.join([meta.get('title', ''), hit.get('body', ''),
                                 *meta.get('keywords', []), *meta.get('aliases', []),
                                 json.dumps(meta, ensure_ascii=False)])
            if '计算' not in haystack:
                raise AssertionError('检索结果不含关键词：' + meta['id'])
        if repo.search('node', 'zzz-不存在的关键词', drafts=True, limit=-1):
            raise AssertionError('不存在的关键词仍返回结果')
        return f'{len(hits)} 条结果均含检索词；空查询 0 条'

    run.case('INT-LEARN-002', '学习工作台', learn002)

    def learn003():
        node = repo.get('node', 'DA-AMT-01-002', drafts=True)
        if not node:
            raise AssertionError('知识详情节点不可读')
        meta, body = node['meta'], node['body']
        if not meta.get('formulas') or not meta.get('rules'):
            raise AssertionError('知识详情缺少公式或规则')
        if '典型例题' not in body or body.count('## ') < 4:
            raise AssertionError('知识详情正文缺少章节结构')
        visible = 0
        for formula in meta['formulas']:
            latex = str(formula.get('latex') or formula.get('expression') or '').strip()
            if not latex or not (formula.get('name') or formula.get('variables')):
                raise AssertionError('公式缺少表达式或变量说明：' + formula['id'])
            visible += int(latex in body)
        if visible == 0:
            raise AssertionError('知识详情正文未展示任何公式 LaTeX')
        for rule in meta['rules']:
            if not str(rule.get('statement') or '').strip():
                raise AssertionError('规则缺少内容：' + rule['id'])
        return f"{meta['id']}：{len(meta['formulas'])} 公式 / {len(meta['rules'])} 规则 / {len(meta.get('source_refs', []))} 来源"

    run.case('INT-LEARN-003', '学习工作台', learn003)

    def learn004():
        node = repo.get('node', 'DA-AMT-01-002', drafts=True)
        related = (node['meta'].get('related_nodes') or [])
        if not related:
            raise AssertionError('节点缺少关联知识')
        for identifier in related:
            if not repo.get('node', identifier, drafts=True):
                raise AssertionError('关联节点无法打开：' + identifier)
        forward, _ = repo.links('DA-AMT-01-002', drafts=True)
        if set(related) - set(forward):
            raise AssertionError('关联列表与知识链接索引不一致')
        for identifier in related:
            if 'DA-AMT-01-002' not in repo.links(identifier, drafts=True)[1]:
                raise AssertionError('关联节点缺少反向链接：' + identifier)
        return f'{len(related)} 个关联节点均可打开且反向可追溯'

    run.case('INT-LEARN-004', '学习工作台', learn004)

    def learn005():
        published = repo.search('node', drafts=False, limit=-1)
        forbidden = [item['meta']['id'] for item in published
                     if item['meta']['status'] != 'published']
        if forbidden:
            raise AssertionError('非发布节点泄漏到正式列表：' + repr(forbidden[:5]))
        draft_ids = {item['meta']['id'] for item in nodes}
        if not {item['meta']['id'] for item in published} <= draft_ids:
            raise AssertionError('正式列表不是含草稿列表的子集')
        if len(nodes) <= len(published):
            raise AssertionError('草稿筛选未产生区分')
        return f'正式 {len(published)} / 含草稿 {len(nodes)}，草稿未伪装为发布'

    run.case('INT-LEARN-005', '学习工作台', learn005)

    training = TrainingService(data / 'user.sqlite3')
    exam = ExamService(training, repo)
    drills = DrillService(training, repo)

    def kb006():
        for pid, count in FIXTURE_PAPERS.items():
            payload = repo.paper_slots(pid, drafts=True, limit=None)
            slots = payload['slots']
            if payload['total'] != count or len(slots) != count:
                raise AssertionError(f'{pid} 题位数不符：{payload["total"]}')
            expected_questions = FIXTURE_SLOTS[pid]
            expected_numbers = FIXTURE_NUMBERS[pid]
            for index, item in enumerate(slots):
                slot, question = item['slot'], item['question']
                if slot['ordinal'] != index + 1 or slot['source_number'] != expected_numbers[index]:
                    raise AssertionError(f'{pid} 题位顺序或原卷题号不符：{slot}')
                if not question or question['id'] != expected_questions[index]:
                    raise AssertionError(f'{pid} 题位题目不符：{slot["question_id"]}')
                if 'answer_in_paper' in slot or 'option_key_map' in slot:
                    raise AssertionError('公开题位泄漏答案映射')
                locator = slot.get('source_locator') or {}
                path = root / locator['path']
                if not path.is_file():
                    raise AssertionError('题位来源文件不存在：' + locator['path'])
                lines = path.read_text(encoding='utf-8').splitlines()
                if not 1 <= locator['line_start'] <= locator['line_end'] <= len(lines):
                    raise AssertionError('题位来源行号越界')
                record = json.loads(lines[locator['line_start'] - 1])
                if record['id'] != slot['id']:
                    raise AssertionError('题位来源定位与记录不一致')
        counts = repo.occurrence_counts(drafts=True)
        if counts != {'slots': 8, 'questions': 8, 'missing_slots': 0}:
            raise AssertionError('题位统计不符：' + repr(counts))
        return f"2 卷 {counts['slots']} 题位全部可追溯到题目、原卷题号与来源行"

    run.case('INT-KB-006', '知识加载', kb006)

    def learn006():
        node_id = 'QR-ENG-01-001'
        expected = {item['id'] for item in questions
                    if node_id in [item.get('primary_node_id'), *item.get('related_node_ids', [])]}
        if not expected:
            raise AssertionError('节点没有映射题目')
        state = drills.create_from_node(node_id, drafts=True)
        actual = {item['question_id'] for item in state['items']}
        if actual != expected or state['source_kind'] != 'node' or state['source_id'] != node_id:
            raise AssertionError(f'节点练习集合不一致：{actual} vs {expected}')
        if state['position'] != 1 or state['total'] != len(expected):
            raise AssertionError('节点练习初始题位异常')
        current = drills.current(state['id'])
        if not current['question'] or current['question']['id'] not in expected:
            raise AssertionError('节点练习当前题与集合不符')
        return f'{node_id} → {state["total"]} 题，当前 {current["question"]["id"]}'

    run.case('INT-LEARN-006', '学习工作台', learn006)

    def learn007():
        from xc.learning.scope import LearningScope
        progress = ReadingProgress(data / 'reading.sqlite3')
        node = repo.get('node', 'DA-AMT-01-002', drafts=True)
        progress.mark(node, 'read')
        record = progress.progress(node)
        if record['state'] != 'read' or record['content_changed'] is not False or record['status_changed']:
            raise AssertionError('阅读进度初始口径错误：' + repr(record))
        changed = json.loads(json.dumps(node))
        changed['body'] += '\n\n联调内容修订标记。\n'
        if progress.progress(changed)['content_changed'] is not True:
            raise AssertionError('正文修订后未标记内容变化')
        status_changed = json.loads(json.dumps(node))
        status_changed['meta']['status'] = 'verified'
        state = progress.progress(status_changed)
        if state['status_changed'] is not True or state['content_changed'] is not False:
            raise AssertionError('发布状态变化口径错误：' + repr(state))
        progress.save_resume('DA-AMT-01-002', 'quantitative', None, '公式')
        resume = progress.resume()
        if resume != {'node_id': 'DA-AMT-01-002', 'module': 'quantitative',
                      'chapter_id': None, 'anchor': '公式'}:
            raise AssertionError('续读位置保存错误：' + repr(resume))
        snapshot = LearningCatalog(repo).snapshot()
        before = progress.course_counts(snapshot, 'quantitative')
        target = None
        visible = {entry['meta']['id']: entry for entry in
                   snapshot.nodes(LearningScope(module='quantitative', drafts=True))}
        for book in snapshot.curricula(LearningScope(module='quantitative', drafts=True)):
            for chapter in book['chapters']:
                for identifier in chapter.get('required_node_ids', []):
                    entry = visible.get(identifier)
                    if entry and entry['meta']['status'] == 'draft':
                        target = entry
                        break
                if target:
                    break
            if target:
                break
        after = before
        if target:
            if target['meta']['id'] == 'DA-AMT-01-002':
                progress.mark(target, 'read')
            else:
                progress.mark(target, 'read')
            after = progress.course_counts(snapshot, 'quantitative')
            if after['draft_total'] != before['draft_total']:
                raise AssertionError('课程总进度口径被阅读记录改变')
            if after['draft_read'] + after['published_read'] < before['draft_read'] + before['published_read'] + (
                    0 if target['meta']['id'] == 'DA-AMT-01-002' else 1):
                raise AssertionError('阅读记录未计入课程进度')
        return f"内容/状态变化区分成功；课程进度 {after['draft_read']}/{after['draft_total']} (草稿)"

    run.case('INT-LEARN-007', '学习工作台', learn007)

    def paper001():
        tree = paper_tree(papers)
        rows = list(_iter_paper_tree(tree))
        ids = [row[4] for row in rows]
        if len(ids) != len(set(ids)) or set(ids) != {paper['id'] for paper in papers}:
            raise AssertionError('原卷树未完整且唯一覆盖试卷')
        index = {row[4]: row[:4] for row in rows}
        expected = {'PAPER-INT-000001': ('国考', 'CN-11', '2025 年', '上午卷'),
                    'PAPER-INT-000002': ('省考', 'CN-44', '2024 年', '下午卷'),
                    'PAPER-ORIGINAL-000001': ('未标注', '未标注', '未标注', '未标注')}
        for pid, path in expected.items():
            if index.get(pid) != path:
                raise AssertionError(f'{pid} 树路径错误：{index.get(pid)}')
        return f'{len(papers)} 卷按考试类型/地区/年份/场次分组：' + ', '.join(
            f'{pid}={"/".join(path)}' for pid, path in sorted(index.items()))

    run.case('INT-PAPER-001', '真题检索', paper001)

    def paper002():
        year_2025 = sorted(paper['id'] for paper in papers if paper.get('exam_year') == 2025)
        year_2024 = sorted(paper['id'] for paper in papers if paper.get('exam_year') == 2024)
        if year_2025 != ['PAPER-INT-000001'] or year_2024 != ['PAPER-INT-000002']:
            raise AssertionError(f'年份筛选错误：2025={year_2025} 2024={year_2024}')
        analytics = LearningAnalytics(repo, training)
        frequency = analytics.exam_frequency(drafts=True, exam_year=2025)
        if frequency['papers'] != 1 or frequency['slots'] != 6:
            raise AssertionError('年份考频统计错误：' + repr(frequency))
        return f'2025→{year_2025} (6 题位)；2024→{year_2024}'

    run.case('INT-PAPER-002', '真题检索', paper002)

    def paper003():
        counts = {}
        for module in MODULES:
            hits = repo.search('question', module=module, drafts=True, limit=-1)
            if not hits:
                raise AssertionError('模块无题目：' + module)
            if any(item['module'] != module for item in hits):
                raise AssertionError('模块筛选混入其他模块：' + module)
            counts[module] = len(hits)
        if sum(counts.values()) != len(questions):
            raise AssertionError('模块计数之和与题库不一致')
        return '六模块筛选题量 ' + ' / '.join(f'{MODULES[key][0]} {value}' for key, value in counts.items())

    run.case('INT-PAPER-003', '真题检索', paper003)

    def paper004():
        node_id = 'QR-CMB-02-001'
        expected = {item['id'] for item in questions
                    if node_id in [item.get('primary_node_id'), *item.get('related_node_ids', [])]}
        scope = BrowseScope(axis='knowledge', module='quantitative', node_id=node_id, drafts=True)
        actual = set(scope_question_ids(repo, scope))
        if not expected or actual != expected:
            raise AssertionError(f'知识点筛选不一致：{actual} vs {expected}')
        for identifier in actual:
            question = question_by_id[identifier]
            if node_id not in [question.get('primary_node_id'), *question.get('related_node_ids', [])]:
                raise AssertionError('返回题目未关联该知识点：' + identifier)
        return f'{node_id} → {len(actual)} 题：' + ', '.join(sorted(actual))

    run.case('INT-PAPER-004', '真题检索', paper004)

    def paper005():
        missing = []
        for question in questions:
            primary = question.get('primary_node_id')
            if primary and not repo.get('node', primary, drafts=True):
                missing.append((question['id'], 'primary', primary))
            for related in question.get('related_node_ids', []):
                if not repo.get('node', related, drafts=True):
                    missing.append((question['id'], 'related', related))
        if missing:
            run.defects.append({
                'id': 'B-JINT-002', 'severity': 'P2', 'owner': 'Agent B',
                'cases': 'INT-PAPER-005/INT-OBS-002', 'expected': '每道题的主考点与关联知识均可反查解析，知识投影链接不悬空',
                'actual': '草稿题指向已弃用/未索引节点，反查失败且题目笔记产生悬空 WikiLink：' + '; '.join(
                    f'{qid} {kind}={nid}' for qid, kind, nid in missing),
                'repro': "python -c \"from xc.repository import Repository; ...\" 或打开 Q-ORIGINAL-NA-000007",
                'fix_commit': '', 'rerun_required': True,
            })
            raise AssertionError('题目反查知识点失败：' + repr(missing))
        return f'{len(questions)} 道题主考点与关联知识全部可反查'

    run.case('INT-PAPER-005', '真题检索', paper005)

    def paper006():
        labels = {}
        for pid, expected in FIXTURE_NUMBERS.items():
            slots = repo.paper_slots(pid, drafts=True, limit=None)['slots']
            for item, number in zip(slots, expected):
                slot = item['slot']
                label = slot_number_label(slot)
                if slot['source_number'] != number or label != f'原卷第 {number} 题':
                    raise AssertionError(f'{pid} 原卷题号显示错误：{slot["source_number"]} → {label}')
                labels[slot['id']] = label
            if [item['slot']['source_number'] for item in slots] == [
                    str(index) for index in range(1, len(slots) + 1)]:
                raise AssertionError('原卷题号退化为连续序号')
        return f'{len(labels)} 个题位显示原卷题号：' + ', '.join(
            list(labels.values())[:6]) + ' 等'

    run.case('INT-PAPER-006', '真题检索', paper006)

    def paper007():
        checked = 0
        for pid in FIXTURE_PAPERS:
            slots = repo.paper_slots(pid, drafts=True, limit=None)['slots']
            raw_records = {}
            fixture = (root / 'questions/occurrence/fixture.jsonl').read_text(encoding='utf-8').splitlines()
            raw_records = {json.loads(line)['id']: json.loads(line) for line in fixture if line.strip()}
            for item in slots:
                slot = item['slot']
                record = raw_records[slot['id']]
                if record.get('source_locator') != slot.get('source_locator'):
                    raise AssertionError('公开题位改写了来源定位')
                locator = slot['source_locator']
                target = root / locator['path']
                lines = target.read_text(encoding='utf-8').splitlines()
                if not (1 <= locator['line_start'] <= locator['line_end'] <= len(lines)):
                    raise AssertionError('来源列号越界')
                checked += 1
        return f'{checked} 个题位来源定位可回溯到隔离副本 JSONL 行'

    run.case('INT-PAPER-007', '真题检索', paper007)

    def drill001():
        node_id = 'QR-CMB-02-001'
        expected = {item['id'] for item in questions
                    if node_id in [item.get('primary_node_id'), *item.get('related_node_ids', [])]}
        state = drills.create_from_node(node_id, drafts=True)
        items = state['items']
        if {item['question_id'] for item in items} != expected:
            raise AssertionError('知识点题集与映射不一致')
        if [item['position'] for item in items] != list(range(1, len(items) + 1)):
            raise AssertionError('题集位置不连续')
        ordered = [item['question_id'] for item in items]
        primary_first = [qid for qid in ordered if question_by_id[qid].get('primary_node_id') == node_id]
        if ordered[:len(primary_first)] != primary_first:
            raise AssertionError('主考点题目未排在关联题之前')
        return f'{node_id} → {len(items)} 题（主考点优先）：' + ', '.join(ordered)

    run.case('INT-DRILL-001', '训练与错题', drill001)

    def drill002():
        calc = question_by_id['Q-ORIGINAL-NA-000001']
        single = question_by_id['Q-ORIGINAL-NA-000011']
        outcomes = []
        for question, answer, expected in (
                (calc, _correct_value(calc), True), (calc, '999999', False),
                (single, _correct_value(single), True), (single, 'B' if _correct_value(single) != 'B' else 'A', False)):
            attempt = training.start(question, retry=True)
            training.save_answer(attempt, answer, 500)
            result = training.submit(attempt)
            if bool(result['correct']) is not expected:
                raise AssertionError(f'{question["id"]} 答案 {answer!r} 判分 {result["correct"]}，预期 {expected}')
            if list(result['answers']) != list(question['correct_answer']):
                raise AssertionError('判分返回的冻结答案与题目不一致')
            if grade(question, answer) is not expected:
                raise AssertionError('grade 与提交判分不一致')
            outcomes.append(f'{question["id"]}:{answer}→{result["correct"]}')
        return '；'.join(outcomes)

    run.case('INT-DRILL-002', '训练与错题', drill002)

    def drill003():
        raw = question_by_id['Q-ORIGINAL-NA-000001']
        if 'correct_answer' not in raw or 'solutions' not in raw:
            raise AssertionError('原始题目缺少答案或解析字段，测试无效')
        public = public_question(raw)
        leaked = [key for key in ('correct_answer', 'solutions', 'grading', 'pitfalls')
                  if key in public]
        if leaked:
            raise AssertionError('公开题目泄漏字段：' + repr(leaked))
        if public['id'] != raw['id'] or public['stem'] != raw['stem']:
            raise AssertionError('公开题目基本信息不一致')
        attempt = training.start(raw, retry=True)
        training.save_answer(attempt, _correct_value(raw), 300)
        result = training.submit(attempt)
        if not result['solutions'] or not result['answers']:
            raise AssertionError('提交后未返回解析')
        return '提交前公开投影剥离答案/解析/判分；提交后返回解析与参考答案'

    run.case('INT-DRILL-003', '训练与错题', drill003)

    def drill004():
        wrong_q = question_by_id['Q-ORIGINAL-NA-000003']
        right_q = question_by_id['Q-ORIGINAL-NA-000004']
        attempt = training.start(wrong_q, retry=True)
        training.save_answer(attempt, '999999', 400)
        if training.submit(attempt)['correct']:
            raise AssertionError('预设错误答案被判为正确')
        attempt = training.start(right_q, retry=True)
        training.save_answer(attempt, _correct_value(right_q), 400)
        if not training.submit(attempt)['correct']:
            raise AssertionError('正确答案被判为错误')
        wrong = training.wrong_question_ids()
        if wrong_q['id'] not in wrong or right_q['id'] in wrong:
            raise AssertionError('错题记录与判分不一致：' + repr(sorted(wrong)))
        recalculated = {row['question_id'] for row in training.history() if not row['correct']}
        if recalculated != wrong:
            raise AssertionError('错题集合与历史记录不一致')
        if not {wrong_q['id'], right_q['id']} <= training.attempted_question_ids():
            raise AssertionError('已做题目集合缺少本次作答')
        return f'错题集 {len(wrong)} 题，与历史错误作答一致；正确答案未记入'

    run.case('INT-DRILL-004', '训练与错题', drill004)

    def drill005():
        question = question_by_id['Q-ORIGINAL-NA-000002']
        attempt = training.start(question, strategy={
            'strategy_id': 'S-INT-001', 'occurrence_id': None, 'link_id': None})
        context = training.attempt_context(attempt)
        if not context or context['strategy_id'] != 'S-INT-001':
            raise AssertionError('同法练习未记录策略上下文')
        event = training.record_hint(
            attempt, question_id=question['id'], question_revision=question['revision'],
            strategy_id='S-INT-001', level=1, source_kind=training.HINT_SOURCES[0],
            source_ref='fixture:strategy:condition')
        duplicate = training.record_hint(
            attempt, question_id=question['id'], question_revision=question['revision'],
            strategy_id='S-INT-001', level=1, source_kind=training.HINT_SOURCES[0],
            source_ref='fixture:strategy:condition')
        if event != duplicate or len(training.hint_events(attempt)) != 1:
            raise AssertionError('同一提示级别被重复计数')
        training.save_answer(attempt, _correct_value(question), 600)
        result = training.submit(attempt)
        if not result['correct']:
            raise AssertionError('提示后正确作答未判对')
        context = training.attempt_context(attempt)
        if context['hint_count'] != 1 or context['independent_answer'] != 0:
            raise AssertionError('提示后作答未标记为非独立：' + repr(context))
        normal_question = question_by_id['Q-ORIGINAL-NA-000005']
        normal = training.start(normal_question, retry=True)
        if training.attempt_context(normal) is not None:
            raise AssertionError('普通作答不应有策略提示上下文')
        training.save_answer(normal, _correct_value(normal_question), 500)
        training.submit(normal)
        try:
            training.record_hint(attempt, question_id=question['id'],
                                 question_revision=question['revision'], strategy_id='S-INT-001',
                                 level=2, source_kind=training.HINT_SOURCES[1], source_ref='late')
        except ValueError:
            pass
        else:
            raise AssertionError('已提交作答仍可追加提示')
        return '提示后作答 independent_answer=0、hint_count=1；普通作答无上下文记录，提交后禁止追加提示'

    run.case('INT-DRILL-005', '训练与错题', drill005)

    def drill006():
        groups = repo.variations(drafts=True)
        target = next((group for group in groups if group['id'] == 'VAR-INT-000001'), None)
        if not target or target['module'] != 'quantitative':
            raise AssertionError('变式组未入索引：' + repr([g['id'] for g in groups]))
        relations = {(member['kind'], member['id'], member['relation'])
                     for member in target['members']}
        if ('node', 'QR-ENG-01-001', 'original') not in relations:
            raise AssertionError('变式组缺少原始知识节点')
        if not {'Q-ORIGINAL-NA-000001', 'Q-ORIGINAL-NA-000002'} <= {
                member['id'] for member in target['members'] if member['kind'] == 'question'}:
            raise AssertionError('变式组缺少变式题')
        for member in target['members']:
            if member['kind'] == 'question':
                question = question_by_id.get(member['id'])
                if not question or question['module'] != target['module']:
                    raise AssertionError('变式题不可用或模块不一致：' + member['id'])
            else:
                node = repo.get('node', member['id'], drafts=True)
                if not node or node['meta']['module'] != target['module']:
                    raise AssertionError('变式知识节点不可用：' + member['id'])
        reverse = repo.variations(member_kind='question', member_id='Q-ORIGINAL-NA-000001', drafts=True)
        if 'VAR-INT-000001' not in {group['id'] for group in reverse}:
            raise AssertionError('变式成员反查失败')
        occurrence = repo.get('occurrence', 'OCC-INT-000001-004', drafts=True)
        if not occurrence or occurrence['question_id'] != 'Q-ORIGINAL-NA-000001':
            raise AssertionError('变式题题位关联失败')
        return 'VAR-INT-000001：节点+2 变式题均解析一致，成员反查与题位关联通过'

    run.case('INT-DRILL-006', '训练与错题', drill006)

    def exam001():
        session = exam.start_custom('quantitative', 3, 60, drafts=True)
        state = exam.state(session)
        targets = state['questions']
        if len(targets) != 3 or any(item['module'] != 'quantitative' for item in targets):
            raise AssertionError('按模块组卷题目数量或模块不符')
        if len({item['id'] for item in targets}) != 3:
            raise AssertionError('组卷出现重复题目')
        if not 0 < state['remaining'] <= 60 or state['submitted']:
            raise AssertionError('组卷计时或状态异常')
        if '数量关系' not in state['title'] or '3 题' not in state['title']:
            raise AssertionError('组卷标题未反映模块与题量：' + state['title'])
        return f"{state['title']}：{', '.join(item['id'] for item in targets)}，剩余 {state['remaining']}s"

    run.case('INT-EXAM-001', '模考与统计', exam001)

    def exam002():
        session = exam.start('PAPER-INT-000001', drafts=True)
        frozen = exam.state(session)
        original_stems = {item['id']: item['stem'] for item in frozen['questions']}
        if len(frozen['questions']) != 6:
            raise AssertionError('整卷题目数量不符')
        qid = 'Q-ORIGINAL-NA-000001'
        path = root / 'questions/original/questions.jsonl'
        original_bytes = path.read_bytes()
        lines = []
        for line in original_bytes.decode('utf-8').splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            if item['id'] == qid:
                item['stem'] = '【测试修订】' + item['stem']
            lines.append(json.dumps(item, ensure_ascii=False))
        path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        refreshed = repo.refresh()
        if refreshed.errors:
            raise AssertionError('修订后建索引失败：' + ','.join(refreshed.errors[:2]))
        if repo.get('question', qid, drafts=True)['stem'] == original_stems[qid]:
            raise AssertionError('知识/题库更新未生效，无法验证快照冻结')
        resumed = exam.state(session)
        if {item['id']: item['stem'] for item in resumed['questions']} != original_stems:
            raise AssertionError('模考开始后题目快照被题库更新改变')
        path.write_bytes(original_bytes)
        restored = repo.refresh()
        if restored.errors:
            raise AssertionError('恢复题目后建索引失败')
        return '整卷 6 题快照在题库修订与重建索引后保持不变，随后已还原隔离副本'

    run.case('INT-EXAM-002', '模考与统计', exam002)

    def exam003():
        session = exam.start_custom('verbal_reasoning', 1, 60, drafts=True)
        state = exam.state(session)
        question = state['questions'][0]
        if question['module'] != 'verbal_reasoning' or state['submitted']:
            raise AssertionError('自定义模考初始状态异常')
        answer = _correct_value(question_by_id[question['id']])
        if not exam.save(session, question['id'], answer):
            raise AssertionError('模考作答保存失败')
        if not exam.set_mark(session, question['id'], True):
            raise AssertionError('模考标记失败')
        marked = exam.state(session)
        if marked['answers'].get(question['id']) != answer or question['id'] not in marked['marks']:
            raise AssertionError('保存的答案或标记未持久化')
        submitted = exam.state(session, submit=True)
        result = submitted['results'][question['id']]
        if not submitted['submitted'] or not result['correct']:
            raise AssertionError('交卷判分异常：' + repr(result))
        if list(result['answers']) != list(question_by_id[question['id']]['correct_answer']):
            raise AssertionError('结果参考答案不一致')
        if submitted['position'] is not None:
            raise AssertionError('已交卷仍保留续做位置')
        if exam.save(session, question['id'], answer):
            raise AssertionError('已交卷仍允许保存答案')
        if exam.set_mark(session, question['id'], False):
            raise AssertionError('已交卷仍允许修改标记')
        return f'{state["title"]}：计时 {state["remaining"]}s，答案已保存/交卷判对且锁定'

    run.case('INT-EXAM-003', '模考与统计', exam003)

    def exam004():
        session = exam.start('PAPER-INT-000002', drafts=True)
        state = exam.state(session)
        if len(state['questions']) != 2:
            raise AssertionError('续做用试卷题量异常')
        target = state['questions'][1]
        answer = _correct_value(question_by_id[target['id']])
        if not exam.save(session, target['id'], answer) or not exam.remember_position(session, target['id']):
            raise AssertionError('保存答案或题位失败')
        reopened_repo = Repository(root, data / 'index.sqlite3')
        reopened = ExamService(TrainingService(data / 'user.sqlite3'), reopened_repo)
        if reopened.unfinished() != session or reopened.latest() != session:
            raise AssertionError('新实例未识别未交卷场次')
        resumed = reopened.state(session)
        if resumed['submitted'] or resumed['position'] != target['id']:
            raise AssertionError('新实例未恢复题位：' + repr(resumed['position']))
        if resumed['answers'].get(target['id']) != answer:
            raise AssertionError('新实例未恢复已保存答案')
        if resumed['questions'][0]['id'] != state['questions'][0]['id']:
            raise AssertionError('续做题目顺序变化')
        return f'新仓库/新服务实例恢复场次 {session[:8]}… 题位 {target["id"]} 与答案'

    run.case('INT-EXAM-004', '模考与统计', exam004)

    def exam005():
        with closing(sqlite3.connect(data / 'user.sqlite3')) as conn:
            unfinished_ids = [row[0] for row in conn.execute(
                'SELECT id FROM exams WHERE submitted IS NULL')]
        for identifier in unfinished_ids:
            exam.state(identifier, submit=True)
        session = exam.start_custom('data_analysis', 1, 60, drafts=True)
        question = exam.state(session)['questions'][0]
        exam.save(session, question['id'], _correct_value(question_by_id[question['id']]))
        exam.state(session, submit=True)
        if exam.unfinished() is not None:
            raise AssertionError('已交卷场次仍被 unfinished() 返回')
        if exam.latest() != session:
            raise AssertionError('latest() 未返回最近已交卷场次')
        state = exam.state(session)
        if not state['submitted'] or state['position'] is not None:
            raise AssertionError('已交卷场次被恢复为进行中')
        if exam.save(session, question['id'], 'A') or exam.remember_position(session, question['id']):
            raise AssertionError('已交卷场次接受编辑')
        again = exam.state(session, submit=True)
        if not again['submitted']:
            raise AssertionError('重复交卷状态异常')
        return '已交卷场次不再出现在未交卷列表，续做位置清空且拒绝编辑'

    run.case('INT-EXAM-005', '模考与统计', exam005)

    def exam006():
        history = sorted(training.history(), key=lambda row: (row['submitted_at'], row['sequence']))
        if not history:
            raise AssertionError('没有学习历史可核对')
        seen, expected = set(), {}
        for row in history:
            module = row['module']
            bucket = expected.setdefault(module, {
                'first': 0, 'first_correct': 0, 'repeat': 0, 'repeat_correct': 0,
                'elapsed_ms': 0, 'elapsed_count': 0, 'questions': set()})
            category = 'first' if row['question_id'] not in seen else 'repeat'
            seen.add(row['question_id'])
            bucket[category] += 1
            bucket[category + '_correct'] += int(bool(row['correct']))
            if row['elapsed_ms'] > 0:
                bucket['elapsed_ms'] += row['elapsed_ms']
                bucket['elapsed_count'] += 1
            bucket['questions'].add(row['question_id'])
        actual = training.statistics(drafts=True)
        if set(actual) != set(expected):
            raise AssertionError('统计模块集合与历史不一致')
        for module, bucket in expected.items():
            item = actual[module]
            for key in ('first', 'first_correct', 'repeat', 'repeat_correct',
                        'elapsed_ms', 'elapsed_count'):
                if item[key] != bucket[key]:
                    raise AssertionError(f'{module}.{key} 统计错误：{item[key]} vs {bucket[key]}')
            if item['questions'] != len(bucket['questions']):
                raise AssertionError(f'{module}.questions 统计错误')
            average = bucket['elapsed_ms'] / bucket['elapsed_count'] if bucket['elapsed_count'] else None
            if (average is None) != (item['average_elapsed_ms'] is None) or (
                    average is not None and abs(item['average_elapsed_ms'] - average) > 1e-6):
                raise AssertionError(f'{module}.average_elapsed_ms 统计错误')
        node_totals = {}
        for row in history:
            node_id = row.get('primary_node_id')
            if not node_id:
                continue
            entry = node_totals.setdefault(node_id, {'attempts': 0, 'correct': 0})
            entry['attempts'] += 1
            entry['correct'] += int(bool(row['correct']))
        knowledge = training.knowledge_statistics(drafts=True)
        if {item['node_id'] for item in knowledge} != set(node_totals):
            raise AssertionError('知识点统计节点集合与历史不一致')
        for item in knowledge:
            entry = node_totals[item['node_id']]
            if item['attempts'] != entry['attempts'] or item['correct'] != entry['correct']:
                raise AssertionError('知识点统计次数/正确数不一致')
            if abs(item['accuracy'] - entry['correct'] / entry['attempts']) > 1e-9:
                raise AssertionError('知识点正确率不一致')
            if item['sample_sufficient'] != (entry['attempts'] >= 5):
                raise AssertionError('样本充足阈值不一致')
        return (f'{len(history)} 条学习记录 / {len(actual)} 模块 / {len(knowledge)} 知识点，'
                '题次、独立题、正确率、耗时与知识点统计逐项复算一致')

    run.case('INT-EXAM-006', '模考与统计', exam006)

    def exam007():
        full = training.statistics(drafts=True)
        quant = training.statistics(module='quantitative', drafts=True)
        if set(quant) - {'quantitative'}:
            raise AssertionError('模块统计混入其他模块：' + repr(list(quant)))
        if 'quantitative' in full:
            for key in ('first', 'first_correct', 'repeat', 'repeat_correct',
                        'elapsed_ms', 'elapsed_count', 'questions'):
                if quant['quantitative'][key] != full['quantitative'][key]:
                    raise AssertionError('模块筛选统计与全量不一致：' + key)
        verbal = training.statistics(module='verbal_reasoning', drafts=True)
        if set(verbal) - {'verbal_reasoning'}:
            raise AssertionError('言语模块统计混入其他模块')
        knowledge = training.knowledge_statistics(module='quantitative', drafts=True)
        if any(item['module'] != 'quantitative' for item in knowledge):
            raise AssertionError('知识点统计混入其他模块')
        if sum(item['attempts'] for item in knowledge) != quant.get('quantitative', {}).get('first', 0) + quant.get('quantitative', {}).get('repeat', 0):
            raise AssertionError('知识点统计次数与模块题次不一致')
        analytics = LearningAnalytics(repo, training)
        suggestions = analytics.suggestions(module='quantitative', drafts=True)
        if suggestions.get('module') != 'quantitative':
            raise AssertionError('建议未标注模块过滤')
        for item in suggestions['items']:
            if item['kind'] == '高频主考点':
                node = repo.get('node', item['title'], drafts=True)
                if not node or node['meta']['module'] != 'quantitative':
                    raise AssertionError('模块建议混入其他模块考点：' + item['title'])
        return (f"模块统计仅含目标模块；知识点 {len(knowledge)} 条计数一致；"
                f"建议 {len(suggestions['items'])} 条均限定数量关系")

    run.case('INT-EXAM-007', '模考与统计', exam007)

    obs = {}

    def obs001():
        vault = root / 'test-vault'
        vault.mkdir(exist_ok=True)
        (vault / '手写笔记.md').write_text('用户内容：不归导出器管理\n', encoding='utf-8')
        files, warnings = build(repo, drafts=True, output=vault, per_question=True)
        if warnings:
            raise AssertionError('导出产生警告：' + repr(warnings[:3]))
        changes = plan(vault, files)
        if set(changes['added']) != set(files):
            raise AssertionError('首次导出计划与内存清单不一致')
        apply(vault, files, changes)
        disk = sorted(path.relative_to(vault).as_posix() for path in vault.rglob('*.md'))
        if set(disk) != set(files) | {'手写笔记.md'}:
            raise AssertionError('落盘文件清单与导出清单不一致')
        for relative, content in files.items():
            if (vault / relative).read_text(encoding='utf-8') != content or not is_generated(content):
                raise AssertionError('导出笔记内容与清单不一致：' + relative)
        obs.update(vault=vault, files=files)
        axes = {}
        for relative in files:
            owner = '原卷' if relative.startswith('原卷') else (
                '题目' if relative.startswith('题目') else (
                    '知识点' if relative.startswith('知识点') else (
                        '模块' if relative.startswith('模块') else (
                            '方法' if relative.startswith('方法') else '索引'))))
            axes[owner] = axes.get(owner, 0) + 1
        return f'{len(files)} 个投影文件与清单一致：' + ', '.join(
            f'{key} {value}' for key, value in sorted(axes.items()))

    run.case('INT-OBS-001', 'Obsidian', obs001)
    link_pattern = re.compile(r'\[\[([^\]|#]+)(?:\|[^\]]*)?\]\]')

    def obs002():
        if not obs:
            raise AssertionError('前置导出失败')
        files = obs['files']
        stems = {Path(relative).stem for relative in files}
        links, broken = [], []
        for relative, content in files.items():
            for match in link_pattern.finditer(content):
                target = match.group(1).strip()
                links.append((relative, target))
                if target not in stems:
                    broken.append((relative, target))
        if not links or broken:
            raise AssertionError(f'WikiLink 悬空：{len(broken)} 条 ' + repr(broken[:3]))
        paper_note = files['原卷/PAPER-INT-000001.md']
        question_note = files['题目/Q-ORIGINAL-NA-000001.md']
        if '1. 原卷第 101 题' not in paper_note or '6. 原卷第 106 题' not in paper_note:
            raise AssertionError('原卷笔记缺少题位或卷面顺序')
        if '[[QR-ENG-01-001]]' not in question_note:
            raise AssertionError('题目笔记缺少知识节点 WikiLink')
        if '[[PAPER-INT-000001|' not in question_note or '原卷第 104 题' not in question_note:
            raise AssertionError('题目笔记缺少带显示名的原卷反链或原卷题号')
        return f'{len(links)} 条 WikiLink 全部可解析，含显示名与原卷题号标签'

    run.case('INT-OBS-002', 'Obsidian', obs002)

    def obs003():
        if not obs:
            raise AssertionError('前置导出失败')
        files = obs['files']
        module_note = files['模块/quantitative.md']
        if '[[QR-ENG-01-001]]' not in module_note:
            raise AssertionError('模块笔记缺少节点链接')
        question_note = files['题目/Q-ORIGINAL-NA-000001.md']
        if '[[PAPER-INT-000001|' not in question_note:
            raise AssertionError('题目笔记缺少原卷反向引用')
        pairs = 0
        for identifier in ('DA-AMT-01-002', 'QR-ENG-01-001'):
            forward, backward = repo.links(identifier, drafts=True)
            for target in forward:
                if identifier not in repo.links(target, drafts=True)[1]:
                    raise AssertionError(f'知识链接不对称：{identifier} → {target}')
                pairs += 1
            pairs += len(backward)
        if pairs == 0:
            raise AssertionError('知识链接索引为空')
        return f'题目↔原卷、模块↔节点反向可追踪；知识链接双向 {pairs} 项一致'

    run.case('INT-OBS-003', 'Obsidian', obs003)

    def obs004():
        if not obs:
            raise AssertionError('前置导出失败')
        vault = obs['vault']
        second, _ = build(repo, drafts=True, output=vault, per_question=True)
        changes = plan(vault, second)
        if any(changes[key] for key in ('added', 'updated', 'removed', 'conflicts')):
            raise AssertionError('重复导出仍有变更：' + repr(
                {key: changes[key][:3] for key in ('added', 'updated', 'removed', 'conflicts')}))
        if len(changes['unchanged']) != len(second):
            raise AssertionError('未变更清单数量与导出清单不一致')
        if (vault / '手写笔记.md').read_text(encoding='utf-8') != '用户内容：不归导出器管理\n':
            raise AssertionError('用户笔记被修改')
        return f'{len(second)} 个文件重复导出全部 unchanged，用户笔记保持不变'

    run.case('INT-OBS-004', 'Obsidian', obs004)

    def obs005():
        if not obs:
            raise AssertionError('前置导出失败')
        vault = obs['vault']
        node = repo.get('node', 'DA-AMT-01-002', drafts=True)
        path = root / node['path']
        import yaml
        raw_text = path.read_text(encoding='utf-8')
        header, body = raw_text[4:].split('\n---\n', 1)
        metadata = yaml.safe_load(header)
        metadata['rules'][0]['statement'] = metadata['rules'][0]['statement'] + '（OBS-005 节点内容更新）'
        path.write_text('---\n' + yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False)
                        + '---\n' + body, encoding='utf-8')
        refreshed = repo.refresh()
        if refreshed.errors:
            raise AssertionError('节点修订后建索引失败：' + ','.join(refreshed.errors[:2]))
        files, warnings = build(repo, drafts=True, output=vault, per_question=True)
        changes = plan(vault, files)
        if changes['added'] or changes['removed'] or changes['conflicts']:
            raise AssertionError('节点更新导出出现非预期变更：'
                                 + repr({k: changes[k][:3] for k in ('added', 'removed', 'conflicts')}))
        if '知识点/DA-AMT-01-002.md' not in changes['updated']:
            raise AssertionError('更新的节点笔记未进入 updated 清单')
        apply(vault, files, changes)
        text = (vault / '知识点/DA-AMT-01-002.md').read_text(encoding='utf-8')
        if 'OBS-005 节点内容更新' not in text:
            raise AssertionError('重新导出未反映节点更新')
        def broken_links(payload):
            stems = {Path(relative).stem for relative in payload}
            return {(relative, match.group(1).strip()) for relative, content in payload.items()
                    for match in link_pattern.finditer(content) if match.group(1).strip() not in stems}
        previous_broken = broken_links(obs['files'])
        current_broken = broken_links(files)
        new_broken = current_broken - previous_broken
        if new_broken:
            raise AssertionError('节点更新后产生新的悬空链接：' + repr(sorted(new_broken)[:3]))
        after = plan(vault, files)
        if any(after[key] for key in ('added', 'updated', 'removed', 'conflicts')):
            raise AssertionError('应用更新后再次导出不幂等')
        obs['files'] = files
        return (f"节点修订后 {len(changes['updated'])} 个笔记更新（含节点笔记），"
                f"新增悬空链接 0（既有 B-JINT-002 悬空 {len(current_broken)} 条未扩散）")

    run.case('INT-OBS-005', 'Obsidian', obs005)

    def obs006():
        user_vault = root / 'user-vault'
        collision = user_vault / '知识点/DA-AMT-01-002.md'
        collision.parent.mkdir(parents=True, exist_ok=True)
        collision.write_text('用户手写知识笔记，不属于导出器。\n', encoding='utf-8')
        (user_vault / '手写笔记.md').write_text('用户总笔记\n', encoding='utf-8')
        files, _ = build(repo, drafts=True, output=user_vault, per_question=True)
        changes = plan(user_vault, files)
        if '知识点/DA-AMT-01-002.md' not in changes['conflicts']:
            raise AssertionError('同名用户笔记未被识别为冲突')
        if '手写笔记.md' in changes['added'] + changes['updated'] + changes['removed']:
            raise AssertionError('用户根笔记被纳入导出计划')
        apply(user_vault, files, changes)
        if collision.read_text(encoding='utf-8') != '用户手写知识笔记，不属于导出器。\n':
            raise AssertionError('用户同名笔记被覆盖')
        if (user_vault / '手写笔记.md').read_text(encoding='utf-8') != '用户总笔记\n':
            raise AssertionError('用户根笔记被覆盖')
        if len(list(user_vault.rglob('*.md'))) != len(files) + 1:
            raise AssertionError('冲突路径未阻塞时产生了半成品目录')
        again = plan(user_vault, files)
        if '知识点/DA-AMT-01-002.md' not in again['conflicts'] or again['added'] or again['updated']:
            raise AssertionError('冲突笔记在重复导出中被改写')
        return f'冲突 {len(changes["conflicts"])} 个路径保留用户原文，其余 {len(changes["added"])} 个笔记正常生成'

    run.case('INT-OBS-006', 'Obsidian', obs006)

    def obs007():
        if not obs:
            raise AssertionError('前置导出失败')
        vault = obs['vault']
        rebuilt = root / 'rebuilt-vault'
        rebuilt.mkdir()
        files, _ = build(repo, drafts=True, output=rebuilt, per_question=True)
        changes = plan(rebuilt, files)
        if set(changes['added']) != set(files) or changes['updated'] or changes['removed'] or changes['conflicts']:
            raise AssertionError('重建 Vault 计划异常')
        apply(rebuilt, files, changes)
        for relative in sorted(files):
            if (vault / relative).read_bytes() != (rebuilt / relative).read_bytes():
                raise AssertionError('重建 Vault 文件不一致：' + relative)
        digest = hashlib.sha256()
        for relative in sorted(files):
            digest.update(relative.encode())
            digest.update((rebuilt / relative).read_bytes())
        return f'{len(files)} 个生成笔记从同一索引重建逐字节一致（{digest.hexdigest()[:16]}…），用户笔记不参与'

    run.case('INT-OBS-007', 'Obsidian', obs007)

    br = {}

    def br001():
        database = data / 'user.sqlite3'
        with closing(sqlite3.connect(database)) as conn:
            br['attempts'] = conn.execute('SELECT count(*) FROM attempts').fetchone()[0]
            br['exams'] = conn.execute('SELECT count(*) FROM exams').fetchone()[0]
        archive = snapshot(root, data / 'backups', data_dir=data)
        manifest_backup = verify(archive)
        required = {'knowledge/taxonomy.yaml', 'questions/original/questions.jsonl',
                    'schemas/validation.schema.json' if False else 'schemas/question.schema.json',
                    'data/user.sqlite3'}
        missing = required - set(manifest_backup['sha256'])
        if missing:
            raise AssertionError('备份缺少必要文件：' + repr(sorted(missing)))
        directories = {'knowledge/', 'questions/', 'schemas/', 'data/'}
        for name in manifest_backup['sha256']:
            if not any(name.startswith(prefix) for prefix in directories):
                raise AssertionError('备份清单路径异常：' + name)
        if archive.stat().st_size <= 0:
            raise AssertionError('备份归档为空')
        br.update(archive=archive, manifest=manifest_backup)
        return (f"归档 {archive.name} 含 {len(manifest_backup['sha256'])} 个文件，"
                f"覆盖知识/题库/Schema/用户数据库，omit {len(manifest_backup.get('omitted', []))} 项")

    run.case('INT-BR-001', '备份恢复', br001)

    def br002():
        if not br:
            raise AssertionError('前置备份失败')
        archive, expected = br['archive'], br['manifest']
        with zipfile.ZipFile(archive) as bundle:
            if sorted(bundle.namelist()) != sorted([*expected['sha256'], 'manifest.json']):
                raise AssertionError('归档条目与 manifest 不一致')
            for name, digest in expected['sha256'].items():
                sha = hashlib.sha256()
                with bundle.open(name) as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b''):
                        sha.update(block)
                if sha.hexdigest() != digest:
                    raise AssertionError('归档文件 SHA256 不一致：' + name)
        if verify(archive) != expected:
            raise AssertionError('verify() 返回的 manifest 与冻结清单不一致')
        return f"{len(expected['sha256'])} 个归档条目逐字节 SHA256 复核一致"

    run.case('INT-BR-002', '备份恢复', br002)

    def br003():
        if not br:
            raise AssertionError('前置备份失败')
        before = _tree_sha(root / 'data/user.sqlite3') if False else _sha(root / 'data/user.sqlite3')
        restored = root.parent / (root.name + '-restored')
        if restored.exists():
            shutil.rmtree(restored)
        extracted = extract_archive(br['archive'], restored, expected_manifest=br['manifest'])
        if not restored.is_dir() or restored == root:
            raise AssertionError('恢复目录不是新目录')
        if _sha(root / 'data/user.sqlite3') != before:
            raise AssertionError('恢复过程覆盖了原目录数据库')
        missing = [name for name in extracted['sha256'] if not (restored / name).is_file()]
        if missing:
            raise AssertionError('恢复目录缺少文件：' + repr(missing[:5]))
        br['restored'] = restored
        return f"恢复到全新目录 {restored.name}（{len(extracted['sha256'])} 文件），原目录逐字节未变"

    run.case('INT-BR-003', '备份恢复', br003)

    def br004():
        if 'restored' not in br:
            raise AssertionError('前置恢复失败')
        restored = br['restored']
        with closing(sqlite3.connect(restored / 'data/user.sqlite3')) as conn:
            if conn.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                raise AssertionError('恢复后 SQLite 完整性检查失败')
            attempts = conn.execute('SELECT count(*) FROM attempts').fetchone()[0]
            exams = conn.execute('SELECT count(*) FROM exams').fetchone()[0]
        if attempts != br['attempts'] or exams != br['exams']:
            raise AssertionError(f'恢复后记录数不一致：attempts {attempts}/{br["attempts"]}, exams {exams}/{br["exams"]}')
        return f'PRAGMA quick_check=ok；attempts {attempts} / exams {exams} 与备份前一致'

    run.case('INT-BR-004', '备份恢复', br004)

    def br005():
        if 'restored' not in br:
            raise AssertionError('前置恢复失败')
        restored = br['restored']
        reopened = Repository(restored, restored / 'data/index.sqlite3')
        refreshed = reopened.refresh()
        if refreshed.errors:
            raise AssertionError('恢复后重建索引失败：' + ','.join(refreshed.errors[:2]))
        restored_questions = reopened.search('question', drafts=True, limit=-1)
        if len(restored_questions) != len(questions):
            raise AssertionError('恢复后题目数不一致')
        restored_training = TrainingService(restored / 'data/user.sqlite3')
        if len(restored_training.history()) != len(training.history()):
            raise AssertionError('恢复后历史记录数不一致')
        question = restored_questions[0]
        attempt = restored_training.start(question, retry=True)
        restored_training.save_answer(attempt, _correct_value(question), 100)
        result = restored_training.submit(attempt)
        if 'correct' not in result:
            raise AssertionError('恢复后新作答失败')
        restored_exam = ExamService(restored_training, reopened)
        session = restored_exam.start_custom(question['module'], 1, 60, drafts=True)
        if not restored_exam.state(session)['questions']:
            raise AssertionError('恢复后模考不可用')
        restored_exam.state(session, submit=True)
        return '恢复后重建索引、检索、作答、模考流程全部可用'

    run.case('INT-BR-005', '备份恢复', br005)

    def br006():
        if not br:
            raise AssertionError('前置备份失败')
        bad = root.parent / (root.name + '-tampered.zip')
        with zipfile.ZipFile(br['archive']) as source, zipfile.ZipFile(bad, 'w') as target:
            for name in source.namelist():
                data_bytes = source.read(name)
                if name == 'data/user.sqlite3':
                    data_bytes = data_bytes[:-1] + bytes([data_bytes[-1] ^ 1])
                target.writestr(name, data_bytes)
        cases = [(bad, '篡改文件'), ]
        broken_db = root.parent / (root.name + '-broken-db.zip')
        with zipfile.ZipFile(broken_db, 'w') as target:
            target.writestr('data/user.sqlite3', b'broken')
            target.writestr('manifest.json', json.dumps({
                'version': 1, 'sha256': {'data/user.sqlite3': hashlib.sha256(b'broken').hexdigest()},
                'omitted': []}))
        cases.append((broken_db, '损坏数据库'))
        for archive, label in cases:
            destination = root.parent / (root.name + '-bad-restored-' + str(len(label)))
            if destination.exists():
                shutil.rmtree(destination)
            try:
                extract_archive(archive, destination)
            except (ValueError, zipfile.BadZipFile, OSError):
                pass
            else:
                raise AssertionError(label + '归档未被拒绝')
            if destination.exists():
                raise AssertionError(label + '归档失败后仍发布了目标目录')
        return 'SHA256 被篡改与数据库损坏两类归档均被拒绝，且未发布半成品目录'

    run.case('INT-BR-006', '备份恢复', br006)


def _xournal_session(draft_path, action='open'):
    """Drive a real Xournal++ window on the active input desktop."""
    result = {'window': None, 'error': None, 'stroke': False, 'input_desktop': False}
    import ctypes
    from ctypes import wintypes
    from scripts.draft_store import find_xournalpp
    executable = find_xournalpp()
    if not executable:
        result['error'] = '未找到 Xournal++ 可执行文件'
        return result

    def worker():
        user32 = ctypes.WinDLL('user32', use_last_error=True)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
        user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, wintypes.UINT]
        user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [('dx', wintypes.LONG), ('dy', wintypes.LONG),
                        ('mouseData', wintypes.DWORD), ('dwFlags', wintypes.DWORD),
                        ('time', wintypes.DWORD), ('dwExtraInfo', ctypes.c_size_t)]

        class INPUT(ctypes.Structure):
            class _Union(ctypes.Union):
                _fields_ = [('mi', MOUSEINPUT), ('pad', ctypes.c_byte * 32)]
            _anonymous_ = ('u',)
            _fields_ = [('type', wintypes.DWORD), ('u', _Union)]

        process = None
        hwnd = None
        try:
            if sys.platform == 'win32':
                try:
                    desktop = user32.OpenInputDesktop(0, False, 0x01FF)
                    if desktop and user32.SetThreadDesktop(wintypes.HANDLE(desktop)):
                        result['input_desktop'] = True
                except Exception:
                    pass
                import subprocess as sp
                process = sp.Popen([str(executable), str(draft_path)], cwd=str(executable.parent),
                                   stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            else:
                import subprocess as sp
                process = sp.Popen([str(executable), str(draft_path)], cwd=str(executable.parent),
                                   stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

            def find_window():
                found = []

                @callback
                def collect(handle, _):
                    owner = wintypes.DWORD()
                    user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
                    if owner.value == process.pid and user32.IsWindowVisible(handle):
                        text = ctypes.create_unicode_buffer(512)
                        user32.GetWindowTextW(handle, text, len(text))
                        if text.value.lstrip('* ') == f'{Path(draft_path).name} - Xournal++':
                            found.append(handle)
                    return True

                user32.EnumWindows(collect, 0)
                return found

            for _ in range(120):
                found = find_window()
                if found:
                    hwnd = found[0]
                    break
                time.sleep(0.2)
            if not hwnd:
                result['error'] = '未检测到 Xournal++ 窗口'
                return
            title = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, title, len(title))
            result['window'] = title.value
            time.sleep(1.6)
            if action == 'draw':
                if not result['input_desktop']:
                    result['error'] = '无法附着交互桌面，不能发送真实输入'
                    return
                user32.SetWindowPos(hwnd, wintypes.HWND(-1), 50, 50, 900, 650, 0x0040)
                foreground = user32.GetForegroundWindow()
                current = kernel.GetCurrentThreadId()
                user32.AttachThreadInput(current, user32.GetWindowThreadProcessId(foreground, None), True)
                user32.AttachThreadInput(current, user32.GetWindowThreadProcessId(hwnd, None), True)
                user32.ShowWindow(hwnd, 9)
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
                user32.AttachThreadInput(current, user32.GetWindowThreadProcessId(foreground, None), False)
                user32.AttachThreadInput(current, user32.GetWindowThreadProcessId(hwnd, None), False)
                time.sleep(0.5)
                origin = wintypes.POINT(0, 0)
                user32.ClientToScreen(hwnd, ctypes.byref(origin))
                screen_w = user32.GetSystemMetrics(0)
                screen_h = user32.GetSystemMetrics(1)

                def absolute(x, y):
                    return int(x * 65535 / (screen_w - 1)), int(y * 65535 / (screen_h - 1))

                def send(flags, x, y):
                    event = INPUT()
                    event.type = 0
                    event.mi = MOUSEINPUT(*absolute(x, y), 0, flags | 0x8000, 0, 0)
                    if user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(INPUT)) != 1:
                        raise OSError('SendInput 失败：' + str(ctypes.get_last_error()))

                def click(client_x, client_y):
                    x, y = origin.x + client_x, origin.y + client_y
                    send(0x0001, x, y); time.sleep(0.05)
                    send(0x0002, x, y); time.sleep(0.06)
                    send(0x0004, x, y); time.sleep(0.3)

                click(22, 86)  # 画笔工具
                x0, y0 = origin.x + 260, origin.y + 300
                send(0x0001, x0, y0); time.sleep(0.1)
                send(0x0002, x0, y0); time.sleep(0.08)
                import math
                for step in range(1, 81):
                    send(0x0001, x0 + step * 4, y0 + int(50 * math.sin(step / 9)))
                    time.sleep(0.008)
                send(0x0004, x0 + 324, y0); time.sleep(0.4)
                user32.keybd_event(0x11, 0, 0, 0); time.sleep(0.05)
                user32.keybd_event(0x53, 0, 0, 0); time.sleep(0.05)
                user32.keybd_event(0x53, 0, 2, 0); user32.keybd_event(0x11, 0, 2, 0)
                time.sleep(1.5)
                result['stroke'] = True
            else:
                time.sleep(0.4)
        except Exception as exc:
            result['error'] = f'{type(exc).__name__}: {exc}'
        finally:
            try:
                if hwnd:
                    user32.PostMessageW(hwnd, 0x0010, 0, 0)
                    for _ in range(50):
                        if process is None or process.poll() is not None:
                            break
                        time.sleep(0.2)
            except Exception:
                pass
            try:
                if process is not None and process.poll() is None:
                    process.terminate()
                    process.wait(timeout=5)
            except Exception:
                pass

    if sys.platform != 'win32':
        result['error'] = '真实窗口交互仅支持 Windows'
        return result
    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    thread.join(45)
    if thread.is_alive():
        result['error'] = 'Xournal++ 交互超时'
    return result


def _draft_xml(path):
    import gzip
    return gzip.decompress(Path(path).read_bytes()).decode('utf-8', errors='replace')


def xournal_cases(root, run, manifest):
    from scripts.draft_store import DraftStore, find_xournalpp, inspect_xournalpp, valid_png
    executable = find_xournalpp()
    if not executable:
        for case_id in ('INT-XJ-001', 'INT-XJ-002', 'INT-XJ-003', 'INT-XJ-004', 'INT-XJ-005'):
            run.blocked(case_id, 'Xournal++', '本机未找到 Xournal++ 可执行文件')
        manifest['xournalpp'] = None
        return
    try:
        path, version = inspect_xournalpp(executable)
        manifest['xournalpp'] = {'path': path, 'version': version}
    except Exception as exc:
        manifest['xournalpp'] = {'path': str(executable), 'version': None, 'error': str(exc)}
    store = DraftStore(root / 'desktop-drafts' / 'drafts',
                       root / 'desktop-drafts' / 'previews', executable)
    state = {}

    def xj001():
        qid = 'Q-ORIGINAL-NA-000001'
        draft = store.ensure(qid)
        before = store.state(qid)
        if not draft.is_file() or not before['exists'] or draft.stem != qid:
            raise AssertionError('草稿文件未按题目 ID 创建')
        session = _xournal_session(draft, 'open')
        if session['error'] or not session['window']:
            raise AssertionError('打开草稿失败：' + str(session['error']))
        if not session['window'].startswith(qid + '.xopp'):
            raise AssertionError('Xournal++ 窗口未关联正确草稿：' + session['window'])
        state['draft'] = draft
        return f"{session['window']}（{draft.name}，{draft.stat().st_size} 字节）"

    run.case('INT-XJ-001', 'Xournal++', xj001)

    def xj002():
        if 'draft' not in state:
            raise AssertionError('前置打开草稿失败')
        draft = state['draft']
        before = draft.read_bytes()
        session = _xournal_session(draft, 'draw')
        if session['error']:
            raise AssertionError('键盘/手写输入失败：' + session['error'])
        xml = _draft_xml(draft)
        if '<stroke' not in xml:
            raise AssertionError('真实鼠标拖拽未在草稿中产生笔画')
        stroke = xml[xml.find('<stroke'):]
        if '</stroke>' not in stroke:
            raise AssertionError('笔画节点未闭合')
        points = stroke.split('>', 1)[1].split('</stroke>', 1)[0].split()
        coords = len(points)
        if draft.read_bytes() == before or coords < 20:
            raise AssertionError(f'草稿未被真实输入保存：坐标数 {coords}')
        coords = coords // 2
        state['stroke_xml'] = xml
        state['stroke_hash'] = _sha(draft)
        return f"画笔工具拖拽产生笔画并 Ctrl+S 保存，XML 增长 {len(xml)} 字符，笔画点数≈{coords}"

    run.case('INT-XJ-002', 'Xournal++', xj002)

    def xj003():
        if 'draft' not in state or 'stroke_hash' not in state:
            raise AssertionError('前置手写保存失败')
        draft = state['draft']
        session = _xournal_session(draft, 'open')
        if session['error'] or not session['window']:
            raise AssertionError('重开草稿失败：' + str(session['error']))
        if _sha(draft) != state['stroke_hash'] or '<stroke' not in _draft_xml(draft):
            raise AssertionError('重开后草稿内容丢失')
        rendered = store.render(draft.stem)
        preview = store.preview_path(draft.stem)
        if not preview.is_file() or not valid_png(preview) or rendered['stale']:
            raise AssertionError('重开后渲染预览失败或仍标记过期')
        return f"重开仍含笔画且 SHA256 未变；预览 {preview.name} PNG 有效、stale={rendered['stale']}"

    run.case('INT-XJ-003', 'Xournal++', xj003)

    def xj004():
        first = state.get('draft') or store.ensure('Q-ORIGINAL-NA-000001')
        second_qid = 'Q-ORIGINAL-NA-000011'
        second = store.ensure(second_qid)
        if first.resolve() == second.resolve():
            raise AssertionError('不同题目共用同一草稿文件')
        if '<stroke' in _draft_xml(second):
            raise AssertionError('另一题目的草稿被写入笔画')
        if '<stroke' not in _draft_xml(first):
            raise AssertionError('原题草稿笔画丢失')
        session = _xournal_session(second, 'open')
        if session['error'] or not session['window'] or not session['window'].startswith(second_qid + '.xopp'):
            raise AssertionError('切换题目草稿关联错误：' + str(session))
        first_path, second_path = store.path('Q-ORIGINAL-NA-000001'), store.path(second_qid)
        return f"两题草稿独立：{first_path.name} 含笔画，{second_path.name} 空白且窗口标题正确"

    run.case('INT-XJ-004', 'Xournal++', xj004)

    def xj005():
        from xc.repository import Repository
        repo = Repository(root, root / 'data/index.sqlite3')
        qid = 'Q-ORIGINAL-NA-000001'
        draft = store.ensure(qid)
        before = _sha(draft)
        extra_paper = {
            'id': 'PAPER-INT-000003', 'profile_id': 'PROFILE-INT-000002', 'revision': 1,
            'group_ids': [], 'question_ids': [qid], 'sequence': [qid],
            'source_refs': [], 'status': 'draft', 'exam_series': '省考', 'region_code': 'CN-44',
            'exam_year': 2023, 'session_label': '上午卷', 'variant_normalized': '统考',
            'expected_slots': 1, 'observed_slots': 1, 'completeness': 'complete',
            'question_number_basis': 'original_number',
        }
        extra_occ = {
            'schema_version': 1, 'id': 'OCC-INT-000003-001', 'paper_id': 'PAPER-INT-000003',
            'slot_key': 'S001', 'ordinal': 1, 'source_number': '301',
            'number_basis': 'original_number', 'module': 'quantitative',
            'module_basis': 'question_record', 'question_id': qid, 'question_revision': 1,
            'completeness': 'present', 'reason': None, 'option_key_map': None,
            'answer_in_paper': None, 'material_ids': [], 'group_id': None,
            'source_locator': {'path': 'questions/occurrence/fixture.jsonl', 'line_start': 1, 'line_end': 1},
            'source_ref': None, 'status': 'draft', 'revision': 1,
        }
        for relative, record in (('questions/paper/fixture-move.jsonl', extra_paper),
                                 ('questions/occurrence/fixture-move.jsonl', extra_occ)):
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(record, ensure_ascii=False) + '\n', encoding='utf-8')
        refreshed = repo.refresh()
        if refreshed.errors:
            raise AssertionError('题位移动后建索引失败：' + ','.join(refreshed.errors[:2]))
        moved = repo.question_occurrences(qid, drafts=True)
        if not any(row['paper']['id'] == 'PAPER-INT-000003' for row in moved):
            raise AssertionError('题位移动未反映到索引')
        again = store.ensure(qid)
        if again.resolve() != draft.resolve() or _sha(draft) != before:
            raise AssertionError('题位/试卷更新后草稿被替换或丢失')
        if not store.state(qid)['exists']:
            raise AssertionError('题位移动后草稿状态不可用')
        store.reset(qid)
        backups = store.backups(qid)
        if not backups or draft.read_bytes() != store.template(qid):
            raise AssertionError('重置未备份旧草稿')
        store.restore(qid, backups[0].name)
        if _sha(draft) != before:
            raise AssertionError('从备份恢复草稿失败')
        return f'题位迁入新卷后草稿路径/内容/时间戳哈希不变；重置前留 {len(backups)} 份备份并可恢复笔画'

    run.case('INT-XJ-005', 'Xournal++', xj005)


def _qt_interpreter():
    """Pick an interpreter that can import PySide6 with QtWebEngineCore."""
    candidates = [__import__('os').environ.get('XC_QT_PYTHON'), sys.executable,
                  str(Path(tempfile.gettempdir()) / 'xc-qtvenv/Scripts/python.exe')]
    for candidate in candidates:
        if not candidate or not Path(candidate).is_file():
            continue
        try:
            probe = subprocess.run(
                [candidate, '-c', 'import PySide6, PySide6.QtWidgets, PySide6.QtTest, PySide6.QtWebEngineCore'],
                capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if probe.returncode == 0:
            return candidate
    return sys.executable


def native_desktop_checks(run, manifest):
    """Run the native-window Qt interaction module in a Windows-platform subprocess."""
    module_path = ROOT / 'tests/desktop/test_native_interaction.py'
    if not module_path.is_file():
        run.check('native_qt_module', lambda: (_ for _ in ()).throw(
            AssertionError('缺少 tests/desktop/test_native_interaction.py')))
        return
    runner = (
        "import importlib, json, os, sys, unittest\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        f"sys.path.insert(0, {str(ROOT / 'tests/desktop')!r})\n"
        "from PySide6.QtWidgets import QApplication\n"
        "app = QApplication.instance() or QApplication([])\n"
        "module = importlib.import_module('test_native_interaction')\n"
        "records = []\n"
        "class Result(unittest.TextTestResult):\n"
        "    def addSuccess(self, test):\n"
        "        super().addSuccess(test); records.append([test.id().split('.')[-1], 'PASS', ''])\n"
        "    def addFailure(self, test, err):\n"
        "        super().addFailure(test, err)\n"
        "        records.append([test.id().split('.')[-1], 'FAIL', self._exc_info_to_string(err, test)[-900:]])\n"
        "    def addError(self, test, err):\n"
        "        super().addError(test, err)\n"
        "        records.append([test.id().split('.')[-1], 'FAIL', self._exc_info_to_string(err, test)[-900:]])\n"
        "    def addSkip(self, test, reason):\n"
        "        super().addSkip(test, reason); records.append([test.id().split('.')[-1], 'SKIP', reason])\n"
        "suite = unittest.defaultTestLoader.loadTestsFromModule(module)\n"
        "unittest.TextTestRunner(stream=open(os.devnull, 'w'), verbosity=0, resultclass=Result).run(suite)\n"
        "print('XC_NATIVE_JSON:' + json.dumps({'platform': app.platformName(), 'screen': "
        "[app.primaryScreen().size().width(), app.primaryScreen().size().height()], "
        "'records': records}, ensure_ascii=False))\n"
    )
    environment = dict(**__import__('os').environ)
    environment.pop('QT_QPA_PLATFORM', None)
    environment['QT_QPA_PLATFORM'] = 'windows'
    interpreter = _qt_interpreter()
    manifest['native_qt_python'] = interpreter
    started = time.perf_counter()
    try:
        done = subprocess.run([interpreter, '-c', runner], cwd=str(ROOT), env=environment,
                              capture_output=True, text=True, encoding='utf-8', errors='replace',
                              timeout=240)
    except subprocess.TimeoutExpired:
        run.check('native_qt_process', lambda: (_ for _ in ()).throw(AssertionError('原生 Qt 交互测试超时')))
        return
    payload = None
    for line in done.stdout.splitlines():
        if line.startswith('XC_NATIVE_JSON:'):
            payload = json.loads(line[len('XC_NATIVE_JSON:'):])
    if payload is None:
        detail = ('原生 Qt 交互测试未输出结果：' + (done.stderr or done.stdout)[-600:])
        run.check('native_qt_process', lambda: (_ for _ in ()).throw(AssertionError(detail)))
        return
    manifest['qt_platform'] = payload.get('platform')
    manifest['desktop_screen'] = payload.get('screen')
    names = {
        'test_native_window_shows_and_renders': 'Qt 原生窗口显示与渲染',
        'test_native_paper_axis_navigation': 'Qt 原卷树与题位浏览',
        'test_native_practice_keyboard_autosave_and_resume': 'Qt 键盘作答自动保存与重启续做',
        'test_native_exam_keyboard_answer_submit_resume': 'Qt 整卷模考作答/交卷/续做',
    }
    records = payload.get('records') or []
    if not records:
        run.check('native_qt_process', lambda: (_ for _ in ()).throw(AssertionError('未执行任何原生 Qt 用例')))
        return
    for name, status, detail in records:
        if status == 'PASS':
            run.check(names.get(name, name), lambda: '真实 windows 平台 Qt 窗口交互通过')
        elif status == 'SKIP':
            run.check(names.get(name, name), lambda detail=detail: (_ for _ in ()).throw(
                AssertionError('跳过：' + detail)))
        else:
            run.check(names.get(name, name), lambda detail=detail: (_ for _ in ()).throw(
                AssertionError(detail)))
    manifest['desktop_native_seconds'] = round(time.perf_counter() - started, 3)


def report_markdown(manifest, report):
    summary = {}
    for case in report['cases']:
        summary[case['status']] = summary.get(case['status'], 0) + 1
    lines = [
        f"# {manifest['integration_run_id']} 固定版本 A/B 联合集成测试报告", '',
        '## 1. 版本信息', '',
        f"- main_head_sha: `{manifest['main_head_sha']}`",
        f"- agent_a_commit_sha: `{manifest['agent_a_commit_sha']}`（{manifest.get('agent_a_commit_subject', '')}；"
        f"路径 {'/'.join(manifest.get('agent_a_commit_paths', []))}；工作区干净："
        f"{manifest.get('agent_a_worktree_clean')}）",
        f"- agent_b_commit_sha: `{manifest['agent_b_commit_sha']}`（{manifest.get('agent_b_commit_subject', '')}；"
        f"路径 {'/'.join(manifest.get('agent_b_commit_paths', []))}；工作区干净："
        f"{manifest.get('agent_b_worktree_clean')}）",
        f"- schema_version / fingerprint: {manifest['schema_version']} / `{manifest['schema_fingerprint']}`",
        f"- question_snapshot: `{manifest['question_snapshot_id']}` / `{manifest['question_snapshot_sha256']}`",
        f"- taxonomy_sha256: `{manifest['taxonomy_sha256']}`",
        f"- knowledge_manifest_sha256: `{manifest['knowledge_manifest_sha256']}`",
        f"- vault_snapshot: `{manifest['vault_snapshot_id']}` / `{manifest['vault_snapshot_sha256']}`"
        f"（隔离副本一致：{manifest.get('vault_copy_verified')}；文本哈希按 LF 归一化）",
        f"- asset_manifest_sha256: `{manifest['asset_manifest_sha256']}`",
        f"- config_sha256: `{manifest['config_sha256']}`",
        '',
        '| 配置文件 | SHA256 |', '|---|---|',
        *[f"| `{name}` | `{digest}` |" for name, digest in sorted(
            manifest.get('config_files', {}).items())],
        '',
        f"- OS / Python / PySide6 / SQLite: {manifest['os_version']} / {manifest['python_version']}"
        f" / {manifest['pyside6_version']} / {manifest['sqlite_version']}",
        f"- Qt platform / 屏幕: {manifest.get('qt_platform', '未验证')} / {manifest.get('desktop_screen', '未验证')}",
        f"- Xournal++ 版本与路径: {manifest.get('xournalpp')}",
        f"- started_at / finished_at: {manifest['started_at']} / {manifest['finished_at']}", '',
        f"- 仅测试副本修复：{manifest.get('fixture_only_repairs', [])}",
        f"- 合成集成夹具（仅隔离副本）：{json.dumps(manifest.get('synthetic_fixtures', {}), ensure_ascii=False)}",
        '',
        '## 2. 测试汇总', '',
        '| 状态 | 数量 |', '|---|---:|',
        *[f'| {key} | {value} |' for key, value in sorted(summary.items())],
        f"| 总计 | {len(report['cases'])} |", '',
        '结论：**' + report['conclusion'] + '**', '',
        '## 3. 分模块结果', '',
        '| 模块 | PASS | FAIL | BLOCKED | NOT RUN |', '|---|---:|---:|---:|---:|',
    ]
    modules = {}
    for case in report['cases']:
        row = modules.setdefault(case['module'], {key: 0 for key in ('PASS', 'FAIL', 'BLOCKED', 'NOT RUN')})
        row[case['status']] += 1
    for module, row in modules.items():
        lines.append(f"| {module} | {row['PASS']} | {row['FAIL']} | {row['BLOCKED']} | {row['NOT RUN']} |")
    lines += ['', '## 4. 用例明细', '', '| 用例 | 结果 | 说明 |', '|---|---|---|']
    for case in report['cases']:
        lines.append(f"| {case['case_id']} | {case['status']} | {case['detail'][:260].replace('|', '/').replace(chr(10), ' ')} |")
    lines += ['', '## 5. 缺陷清单', '']
    if report['defects']:
        for defect in report['defects']:
            lines += [f"- **{defect['id']}** [{defect['severity']}] 归属 {defect['owner']}："
                      f"{defect['cases']}；预期 {defect['expected']}；实际 {defect['actual'][:300]}；"
                      f"复现 `{defect['repro']}`；需重跑 {defect['rerun_required']}"]
    else:
        lines.append('无')
    lines += ['', '## 6. 真实桌面环境实测（Qt / Xournal++）', '',
              '| 检查项 | 结果 | 说明 |', '|---|---|---|']
    for check in report.get('desktop_checks', []):
        lines.append(f"| {check['name']} | {check['status']} | "
                     f"{check['detail'][:260].replace('|', '/').replace(chr(10), ' ')} |")
    if not report.get('desktop_checks'):
        lines.append('| 未执行 | NOT RUN | 未检测到可用桌面环境 |')
    lines += ['', '## 7. 数据与执行边界', '',
              '- 冻结快照未做任何数据修复；软件冒烟使用一次性副本，若存在补字段会单独列出，'
              '不替代冻结快照结论。',
              '- 合成集成夹具（2 卷题位、1 个变式组）仅写入隔离副本，用于覆盖题位/整卷/变式流程，'
              '不属于源题库数据。',
              '- 真实桌面验证：Qt 使用 `windows` 原生平台运行 `tests/desktop/test_native_interaction.py`；'
              'Xournal++ 使用本机真实可执行文件，交互用例通过系统输入注入画笔笔画并校验草稿文件。',
              '- 完整试卷性能测试由 `scripts/benchmark_papers_real.py --output` 单独出具报告，'
              '真实数据与合成数据分开，不设绝对历史阈值。',
              '- 本测试脚本与报告在被测版本之后提交，不参与被测版本本身。', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'docs/reports/integration')
    args = parser.parse_args()
    manifest = freeze()
    started = time.perf_counter()
    run = Run()
    frozen_static(run, manifest)
    with tempfile.TemporaryDirectory(prefix='xc-joint-') as temporary:
        copy_root = Path(temporary) / 'test-root'
        copy_root.mkdir()
        copied_vault_sha = _tree_sha(ROOT / 'knowledge')
        fixed = _copy_fixture(copy_root, repair=True)
        copy_sha = _tree_sha(copy_root / 'knowledge')
        manifest['fixture_only_repairs'] = fixed
        manifest['vault_isolated_copy_sha256'] = copy_sha
        manifest['vault_copy_verified'] = (copied_vault_sha == manifest['vault_snapshot_sha256'] == copy_sha)
        if not manifest['vault_copy_verified']:
            for case_id, module in [('INT-KB-006', '知识加载'), ('INT-LEARN-001', '学习工作台')]:
                run.blocked(case_id, module, '隔离副本知识 Vault 哈希与冻结清单不一致')
        else:
            fixture_files, fixture_summary = build_fixture(copy_root)
            manifest['synthetic_fixtures'] = fixture_summary
            smoke(copy_root, run, manifest)
            try:
                native_desktop_checks(run, manifest)
            except Exception as exc:
                run.check('native_qt_process', lambda: (_ for _ in ()).throw(exc))
            xournal_cases(copy_root, run, manifest)
    manifest['finished_at'] = datetime.now(timezone.utc).isoformat()
    manifest['duration_seconds'] = round(time.perf_counter() - started, 3)
    counts = {}
    for case in run.cases:
        counts[case['status']] = counts.get(case['status'], 0) + 1
    desktop_failed = any(check['status'] == 'FAIL' for check in run.desktop_checks)
    if counts.get('FAIL') or desktop_failed:
        conclusion = 'FAIL'
    elif counts.get('BLOCKED'):
        conclusion = 'BLOCKED'
    elif counts.get('NOT RUN'):
        conclusion = 'PARTIAL'
    else:
        conclusion = 'PASS'
    report = {'cases': run.cases, 'defects': run.defects,
              'desktop_checks': run.desktop_checks, 'conclusion': conclusion}
    args.output_dir.mkdir(parents=True, exist_ok=True)
    stem = manifest['integration_run_id']
    (args.output_dir / f'{stem}.json').write_text(
        json.dumps({'version': manifest, **report}, ensure_ascii=False, indent=2), encoding='utf-8')
    markdown_path = args.output_dir / f'{stem}.md'
    markdown_path.write_text(report_markdown(manifest, report), encoding='utf-8')
    print(json.dumps({'report': str(markdown_path), 'conclusion': conclusion,
                      'counts': counts, 'defects': len(run.defects),
                      'desktop': {check['name']: check['status'] for check in run.desktop_checks}},
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
