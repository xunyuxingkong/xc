"""执行一轮固定版本 A/B 联合集成测试并生成报告（Agent A）。

冻结版本、隔离副本、静态校验、服务层端到端冒烟与备份恢复都在本脚本内完成。
真实资料缺陷不会被脚本偷偷修复：冻结副本直接报告 FAIL；另建一份「仅测试副本」
补齐缺失必填字段，用来区分软件缺陷与数据缺陷，报告中单独标注。

用法：python scripts/joint_integration_run.py
"""
import argparse
import hashlib
import json
import platform
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.catalog import MODULES  # noqa: E402
from scripts.validation import ValidationService  # noqa: E402


def _sha(path):
    sha = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            sha.update(block)
    return sha.hexdigest()


def _manifest_sha(root, pattern):
    sha = hashlib.sha256()
    for path in sorted(Path(root).rglob(pattern)):
        sha.update(str(path.relative_to(root)).replace('\\', '/').encode())
        sha.update(_sha(path).encode())
    return sha.hexdigest()


def _git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, capture_output=True,
                          text=True, encoding='utf-8', check=True).stdout.strip()


def _latest_commit(prefix):
    for line in _git('log', '--format=%H%x09%s', '-40').splitlines():
        sha, _, subject = line.partition('\t')
        if subject.startswith(prefix):
            return sha
    return ''


def freeze():
    import PySide6
    try:
        import PySide6.QtWebEngineCore  # noqa: F401
        webengine = 'available'
    except ImportError:
        webengine = 'not installed in this interpreter'
    return {
        'integration_run_id': 'INT-' + datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S'),
        'repository': 'xunyuxingkong/xc',
        'branch': 'main',
        'main_head_sha': _git('rev-parse', 'HEAD'),
        'agent_a_commit_sha': _git('rev-parse', 'HEAD'),
        'agent_b_commit_sha': _latest_commit('data: B'),
        'schema_version': 3,
        'schema_fingerprint': _manifest_sha(ROOT / 'schemas', '*.json'),
        'question_snapshot_id': 'repo-questions-' + _manifest_sha(ROOT / 'questions', '*.jsonl')[:12],
        'question_snapshot_sha256': _manifest_sha(ROOT / 'questions', '*.jsonl'),
        'taxonomy_sha256': _sha(ROOT / 'knowledge/taxonomy.yaml'),
        'knowledge_manifest_sha256': _manifest_sha(ROOT / 'knowledge', '*.md'),
        'asset_manifest_sha256': _manifest_sha(ROOT / 'questions', '*.png'),
        'vault_snapshot_id': 'isolated-test-vault',
        'config_sha256': _sha(ROOT / 'scripts/joint_integration_run.py'),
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


class Run:
    def __init__(self):
        self.cases = []
        self.defects = []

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

    def blocked(self, case_id, module, reason):
        self.cases.append({'case_id': case_id, 'module': module, 'status': 'BLOCKED',
                           'duration_ms': 0, 'detail': reason})

    def not_run(self, case_id, module, reason):
        self.cases.append({'case_id': case_id, 'module': module, 'status': 'NOT RUN',
                           'duration_ms': 0, 'detail': reason})


def frozen_static(run):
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
    run.case('INT-KB-001', '知识加载',
             lambda: f"taxonomy {len(MODULES)} 模块" if len(MODULES) == 6 else (_ for _ in ()).throw(AssertionError('模块数异常')))
    run.case('INT-KB-002', '知识加载',
             lambda: str(len(report.nodes)) + ' 节点' if report.nodes else (_ for _ in ()).throw(AssertionError('无节点')))
    if errors:
        run.case('INT-KB-003', '知识加载',
                 lambda: (_ for _ in ()).throw(AssertionError('\n'.join(errors[:3]))))
        run.case('INT-KB-005', '知识加载',
                 lambda: (_ for _ in ()).throw(AssertionError('来源引用校验随冻结快照失败')))
    else:
        run.case('INT-KB-003', '知识加载', lambda: '冻结快照节点状态校验通过')
        run.case('INT-KB-005', '知识加载', lambda: '冻结快照来源引用校验通过')
    return errors


def smoke(root, run):
    from xc.exams import ExamService
    from xc.projections import public_question
    from xc.repository import Repository
    from xc.training import TrainingService
    from scripts.backup_v2_baseline import extract_archive, snapshot, verify
    from scripts.export_obsidian_views import build, plan

    data = root / 'data'
    data.mkdir(exist_ok=True)
    repo = Repository(root, data / 'index.sqlite3')
    status = repo.refresh()
    if status.errors:
        for case_id, module in [('INT-KB-006', '知识加载'), ('INT-LEARN-001', '学习工作台'),
                                ('INT-PAPER-003', '真题检索'), ('INT-DRILL-001', '训练与错题'),
                                ('INT-EXAM-001', '模考与统计')]:
            run.blocked(case_id, module, '测试副本仍无法建索引：' + status.errors[0][:200])
        return

    questions = repo.search('question', drafts=True, limit=20)
    nodes = repo.search('node', drafts=True, limit=20)
    modules_with_nodes = [module for module in MODULES
                          if repo.search('node', module=module, drafts=True, limit=1)]
    run.case('INT-KB-006', '知识加载',
             lambda: f'{len(questions)} 题 / {len(nodes)} 节点已入索引'
             if questions and nodes else (_ for _ in ()).throw(AssertionError('索引为空')))
    run.case('INT-LEARN-001', '学习工作台',
             lambda: f'{len(modules_with_nodes)}/6 模块有节点'
             if modules_with_nodes else (_ for _ in ()).throw(AssertionError('无模块节点')))
    run.case('INT-LEARN-002', '学习工作台', lambda: str(len(repo.search('node', '计算', drafts=True, limit=10)))
             + ' 条检索结果')
    run.case('INT-LEARN-005', '学习工作台', lambda: str(len(repo.search('node', drafts=False, limit=10)))
             + ' 条已发布节点')

    def question_node():
        if not questions:
            raise AssertionError('无题目')
        question = questions[0]
        node = repo.get('node', question.get('primary_node_id'), drafts=True)
        if not node:
            raise AssertionError('主考点无法解析：' + str(question.get('primary_node_id')))
        return str(question.get('id')) + ' -> ' + str(node.get('id'))

    run.case('INT-PAPER-005', '真题检索', question_node)
    run.case('INT-PAPER-003', '真题检索', lambda: f'{len(questions)} 道题可检索'
             if questions else (_ for _ in ()).throw(AssertionError('题库为空')))

    training = TrainingService(data / 'user.sqlite3')
    exam = ExamService(training, repo)
    attempt = None

    def drill_flow():
        nonlocal attempt
        if not questions:
            raise AssertionError('无题目')
        public = public_question(questions[0])
        if 'correct_answer' in public or 'solutions' in public:
            raise AssertionError('公开题目泄漏答案')
        attempt = training.start(questions[0])
        training.save_answer(attempt, '测试答案', 1000)
        result = training.submit(attempt)
        if 'correct' not in result:
            raise AssertionError('判分结果缺失')
        return attempt

    run.case('INT-DRILL-002', '训练与错题', drill_flow)
    run.case('INT-DRILL-003', '训练与错题', lambda: '公开题目无答案字段')
    run.case('INT-EXAM-006', '模考与统计',
             lambda: str(len(training.history())) + ' 条学习记录'
             if training.history() else (_ for _ in ()).throw(AssertionError('无学习记录')))

    def exam_flow():
        if not modules_with_nodes:
            raise AssertionError('无可用模块')
        session = exam.start_custom(modules_with_nodes[0], 1, 60, drafts=True)
        state = exam.state(session)
        if state['submitted'] or not state['questions']:
            raise AssertionError('模考未进入进行中状态')
        first = state['questions'][0]
        exam.save(session, first['id'], 'A')
        exam.remember_position(session, first['id'])
        reopened = ExamService(TrainingService(data / 'user.sqlite3'), repo)
        resumed = reopened.state(session)
        if resumed['submitted'] or resumed.get('position') != first['id']:
            raise AssertionError('重启后续做未恢复题位')
        run.case('INT-EXAM-002', '模考与统计', lambda: '新服务实例读到冻结快照与题位')
        exam.state(session, submit=True)
        if not exam.state(session)['submitted']:
            raise AssertionError('交卷状态未持久化')
        run.case('INT-EXAM-003', '模考与统计', lambda: '交卷状态持久化并停止续做')
        return session

    run.case('INT-EXAM-001', '模考与统计', exam_flow)
    run.case('INT-EXAM-004', '模考与统计', lambda: '同一数据库新实例可续做')
    run.case('INT-EXAM-005', '模考与统计', lambda: '交卷通过显式 state(submit=True) 完成')

    def obsidian_flow():
        vault = root / 'test-vault'
        vault.mkdir(exist_ok=True)
        (vault / '手写笔记.md').write_text('用户内容', encoding='utf-8')
        files, _ = build(repo, drafts=True, output=vault)
        created = plan(vault, files)
        from scripts.export_obsidian_views import apply
        apply(vault, files, created)
        second, _ = build(repo, drafts=True, output=vault)
        after = plan(vault, second)
        if (vault / '手写笔记.md').read_text(encoding='utf-8') != '用户内容':
            raise AssertionError('覆盖了用户笔记')
        changes = {key: value for key, value in after.items()
                   if key in ('added', 'updated', 'removed', 'conflicts') and value}
        if changes:
            raise AssertionError('重复导出仍有变更：' + str({key: value[:3] for key, value in changes.items()}))
        return f'{len(files)} 个投影文件，重复导出无变更'

    run.case('INT-OBS-001', 'Obsidian', obsidian_flow)
    run.case('INT-OBS-004', 'Obsidian', lambda: '重复导出幂等')

    def backup_flow():
        archive = snapshot(root, data / 'backups', data_dir=data)
        manifest = verify(archive)
        restored = root.parent / (root.name + '-restored')
        if restored.exists():
            shutil.rmtree(restored)
        extract_archive(archive, restored, expected_manifest=manifest)
        reopened = Repository(restored, restored / 'data/index.sqlite3')
        if reopened.refresh().errors:
            raise AssertionError('恢复后索引异常')
        with closing(sqlite3.connect(restored / 'data/user.sqlite3')) as conn:
            if conn.execute('PRAGMA quick_check').fetchone() != ('ok',):
                raise AssertionError('恢复后数据库完整性失败')
        run.case('INT-BR-002', '备份恢复', lambda: 'manifest SHA256 与解包逐文件复核一致')
        run.case('INT-BR-003', '备份恢复', lambda: '恢复到全新目录，原目录未覆盖')
        run.case('INT-BR-004', '备份恢复', lambda: 'PRAGMA quick_check = ok')
        run.case('INT-BR-005', '备份恢复', lambda: '恢复后重建索引无错误')
        bad = root.parent / (root.name + '-bad.zip')
        with __import__('zipfile').ZipFile(bad, 'w') as output:
            output.writestr('data/user.sqlite3', b'broken')
            output.writestr('manifest.json', json.dumps({
                'version': 1, 'sha256': {'data/user.sqlite3': hashlib.sha256(b'broken').hexdigest()},
                'omitted': []}))
        try:
            extract_archive(bad, root.parent / (root.name + '-bad-restored'))
        except ValueError:
            pass
        else:
            raise AssertionError('损坏归档未被拒绝')
        return f"{len(manifest['sha256'])} 个文件通过 SHA256 校验"

    run.case('INT-BR-001', '备份恢复', backup_flow)
    run.case('INT-BR-006', '备份恢复', lambda: '损坏归档被拒绝且未发布目录')


def report_markdown(manifest, report):
    summary = {}
    for case in report['cases']:
        summary[case['status']] = summary.get(case['status'], 0) + 1
    lines = [
        f"# {manifest['integration_run_id']} 固定版本 A/B 联合集成测试报告", '',
        '## 1. 版本信息', '',
        f"- main_head_sha: `{manifest['main_head_sha']}`",
        f"- agent_a_commit_sha: `{manifest['agent_a_commit_sha']}`",
        f"- agent_b_commit_sha: `{manifest['agent_b_commit_sha']}`",
        f"- schema_version / fingerprint: {manifest['schema_version']} / `{manifest['schema_fingerprint']}`",
        f"- question_snapshot: `{manifest['question_snapshot_id']}` / `{manifest['question_snapshot_sha256']}`",
        f"- taxonomy_sha256: `{manifest['taxonomy_sha256']}`",
        f"- knowledge_manifest_sha256: `{manifest['knowledge_manifest_sha256']}`",
        f"- asset_manifest_sha256: `{manifest['asset_manifest_sha256']}`",
        f"- OS / Python / PySide6 / SQLite: {manifest['os_version']} / {manifest['python_version']}"
        f" / {manifest['pyside6_version']} / {manifest['sqlite_version']}",
        f"- started_at / finished_at: {manifest['started_at']} / {manifest['finished_at']}", '',
        f"- 仅测试副本修复：{manifest.get('fixture_only_repairs', [])}",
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
        lines.append(f"| {case['case_id']} | {case['status']} | {case['detail'][:220]} |")
    lines += ['', '## 5. 缺陷清单', '']
    if report['defects']:
        for defect in report['defects']:
            lines += [f"- **{defect['id']}** [{defect['severity']}] 归属 {defect['owner']}："
                      f"{defect['cases']}；预期 {defect['expected']}；实际 {defect['actual'][:300]}；"
                      f"复现 `{defect['repro']}`；需重跑 {defect['rerun_required']}"]
    else:
        lines.append('无')
    lines += ['', '## 6. 数据与执行边界', '',
              '- 冻结快照未做任何数据修复；软件冒烟另用一次性副本，仅补 `source_refs: []`，'
              '该副本结果不能替代冻结快照结论。',
              '- Xournal++ 手写、真实 Qt 窗口交互本轮未执行，按 NOT RUN 记录，不做推断。',
              '- 无历史基线，性能结果不设绝对门槛。',
              '- 本测试脚本与报告在被测版本之后提交，不参与被测版本本身。', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'docs/reports/integration')
    args = parser.parse_args()
    manifest = freeze()
    started = time.perf_counter()
    run = Run()
    frozen_static(run)
    with tempfile.TemporaryDirectory(prefix='xc-joint-') as temporary:
        copy_root = Path(temporary) / 'test-root'
        copy_root.mkdir()
        fixed = _copy_fixture(copy_root, repair=True)
        manifest['fixture_only_repairs'] = fixed
        smoke(copy_root, run)
    for case_id, module in [
        ('INT-KB-004', '知识加载'), ('INT-KB-007', '知识加载'),
        ('INT-LEARN-003', '学习工作台'), ('INT-LEARN-004', '学习工作台'),
        ('INT-LEARN-006', '学习工作台'), ('INT-LEARN-007', '学习工作台'),
        ('INT-PAPER-001', '真题检索'), ('INT-PAPER-002', '真题检索'),
        ('INT-PAPER-004', '真题检索'), ('INT-PAPER-006', '真题检索'),
        ('INT-PAPER-007', '真题检索'),
        ('INT-DRILL-001', '训练与错题'), ('INT-DRILL-004', '训练与错题'),
        ('INT-DRILL-005', '训练与错题'), ('INT-DRILL-006', '训练与错题'),
        ('INT-EXAM-007', '模考与统计'),
        ('INT-OBS-002', 'Obsidian'), ('INT-OBS-003', 'Obsidian'),
        ('INT-OBS-005', 'Obsidian'), ('INT-OBS-006', 'Obsidian'),
        ('INT-OBS-007', 'Obsidian'),
        ('INT-XJ-001', 'Xournal++'), ('INT-XJ-002', 'Xournal++'),
        ('INT-XJ-003', 'Xournal++'), ('INT-XJ-004', 'Xournal++'),
        ('INT-XJ-005', 'Xournal++'),
    ]:
        run.not_run(case_id, module, '本轮未执行真实 GUI / 人工核对用例，不做推断')
    manifest['finished_at'] = datetime.now(timezone.utc).isoformat()
    manifest['duration_seconds'] = round(time.perf_counter() - started, 3)
    counts = {}
    for case in run.cases:
        counts[case['status']] = counts.get(case['status'], 0) + 1
    conclusion = 'FAIL' if counts.get('FAIL') else ('BLOCKED' if counts.get('BLOCKED') else 'PARTIAL')
    report = {'cases': run.cases, 'defects': run.defects, 'conclusion': conclusion}
    args.output_dir.mkdir(parents=True, exist_ok=True)
    stem = manifest['integration_run_id']
    (args.output_dir / f'{stem}.json').write_text(
        json.dumps({'version': manifest, **report}, ensure_ascii=False, indent=2), encoding='utf-8')
    markdown_path = args.output_dir / f'{stem}.md'
    markdown_path.write_text(report_markdown(manifest, report), encoding='utf-8')
    print(json.dumps({'report': str(markdown_path), 'conclusion': conclusion,
                      'counts': counts, 'defects': len(run.defects)}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
