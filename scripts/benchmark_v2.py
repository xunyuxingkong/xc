"""Measure the local index with disposable, deterministic synthetic content."""
import argparse
import hashlib
import json
import math
import platform
import shutil
import struct
import sys
import tempfile
import time
import zlib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.catalog import MODULES
from xc.repository import Repository


def png(width=1400, height=800):
    def chunk(kind, content):
        return struct.pack('>I', len(content)) + kind + content + struct.pack('>I', zlib.crc32(kind + content) & 0xffffffff)
    rows = (b'\0' + b'\xff\xff\xff' * width) * height
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


def generate(root, nodes, questions, images):
    shutil.copytree(ROOT / 'schemas', root / 'schemas')
    (root / 'knowledge/methods').mkdir(parents=True)
    (root / 'questions/original').mkdir(parents=True)
    (root / 'questions/assets').mkdir(parents=True)
    (root / 'questions/asset').mkdir(parents=True)
    (root / 'knowledge/redirects.yaml').write_text('redirects: []\n', encoding='utf-8')
    (root / 'knowledge/sources.yaml').write_text('[]\n', encoding='utf-8')
    assets = []
    image = png()
    digest = hashlib.sha256(image).hexdigest()
    for index in range(images):
        name = f'bench-{index:04}.png'
        (root / 'questions/assets' / name).write_bytes(image)
        assets.append({'id': f'ASSET-BENCH-{index:04}', 'path': name, 'sha256': digest,
                       'media_type': 'image/png', 'alt': '合成测试图片'})
    (root / 'questions/asset/synthetic.jsonl').write_text(
        ''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in assets), encoding='utf-8')
    taxonomy = {'version': 2, 'modules': [{'id': key, 'name': value[0], 'categories': []}
                                          for key, value in MODULES.items()]}
    category, model = 'VR-PERF', 'VR-PERF-01'
    leaves = []
    for item in taxonomy['modules']:
        if item['id'] == 'verbal_reasoning':
            item['categories'].append({'id': category, 'name': '合成测试分类',
                                       'models': [{'id': model, 'name': '合成测试模型', 'nodes': leaves}]})
    by_node = [[] for _ in range(nodes)]
    output = []
    for index in range(questions):
        node_index = index % nodes
        identifier = f'Q-BENCH-{index:08}'
        node_id = f'VR-PERF-01-{node_index:06}'
        by_node[node_index].append(identifier)
        output.append(dict(schema_version=2, revision=1, id=identifier, module='verbal_reasoning',
                           source=dict(type='original', exam=None, region=None, year=None, paper=None,
                                       number=None, reference='合成性能测试', verified=False),
                           source_ref=None, stem=f'合成检索样本 {index:08}',
                           options=[{'key': 'A', 'text': '选项一'}, {'key': 'B', 'text': '选项二'}],
                           correct_answer=['A'], question_type='single_choice', primary_node_id=node_id,
                           related_node_ids=[], method_ids=[], difficulty=1, target_time_seconds=30,
                           solutions=[{'type': 'standard', 'content': '合成测试解析'}], pitfalls=[],
                           assets=[assets[index % images]['id']] if images and index % 1000 == 0 else [],
                           group_id=None, material_ids=[], paper_refs=[], explanation_status='draft', status='draft'))
    with (root / 'questions/original/synthetic.jsonl').open('w', encoding='utf-8', newline='\n') as stream:
        for question in output:
            stream.write(json.dumps(question, ensure_ascii=False, separators=(',', ':')) + '\n')
    folder = root / 'knowledge/verbal_reasoning' / category / model
    folder.mkdir(parents=True)
    for index in range(nodes):
        identifier = f'VR-PERF-01-{index:06}'
        title = f'合成知识 {index:06}'
        leaves.append({'id': identifier, 'name': title, 'status': 'draft'})
        metadata = dict(schema_version=2, id=identifier, module='verbal_reasoning', category_id=category,
                        model_id=model, title=title, kind='rule', aliases=[], keywords=['合成检索样本'],
                        tags=['性能测试'], difficulty=1, target_time_seconds=30, status='draft', version=1,
                        methods=[], prerequisites=[], related_nodes=[], question_ids=by_node[index],
                        formulas=[], rules=[], source_refs=[])
        body = '\n# 合成知识\n\n## 规则与典型例题\n合成测试内容。\n\n## 边界\n仅用于性能测试。\n\n## 来源\n合成。\n'
        with (folder / f'{identifier}.md').open('w', encoding='utf-8', newline='\n') as stream:
            stream.write('---\n' + yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False) + '---\n' + body)
    with (root / 'knowledge/taxonomy.yaml').open('w', encoding='utf-8', newline='\n') as stream:
        stream.write(yaml.safe_dump(taxonomy, allow_unicode=True, sort_keys=False))


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)]


def peak_working_set():
    if sys.platform == 'win32':
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD),
                        ('PeakWorkingSetSize', ctypes.c_size_t), ('WorkingSetSize', ctypes.c_size_t),
                        ('QuotaPeakPagedPoolUsage', ctypes.c_size_t), ('QuotaPagedPoolUsage', ctypes.c_size_t),
                        ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t), ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
                        ('PagefileUsage', ctypes.c_size_t), ('PeakPagefileUsage', ctypes.c_size_t)]
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL('psapi', use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        if psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return counters.PeakWorkingSetSize
        return None
    try:
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak if sys.platform == 'darwin' else peak * 1024
    except (ImportError, OSError):
        return None


def desktop_measurements(root, questions):
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication
    from xc.desktop import MainWindow, ROLE

    app = QApplication.instance() or QApplication([])
    data = root / 'desktop-measurements'
    data.mkdir()
    start = time.perf_counter()
    window = MainWindow(root, data)
    window.show()
    app.processEvents()
    shown = time.perf_counter()
    loop = QEventLoop()
    timer = QTimer()
    timer.timeout.connect(lambda: loop.quit() if window.revision else None)
    timer.start(25)
    timeout = QTimer()
    timeout.setSingleShot(True)
    timeout.timeout.connect(loop.quit)
    timeout.start(30_000)
    try:
        if not window.revision:
            loop.exec()
        ready = time.perf_counter()
        if not window.revision:
            raise RuntimeError('桌面性能测试未在 30 秒内建成索引。')
        window.module.setCurrentIndex(window.module.findData('verbal_reasoning'))
        window.drafts.setChecked(True)
        window.tabs.setCurrentWidget(window.practice)
        panel = window.practice
        panel.page_index = (questions - 1) // panel.PAGE_SIZE
        start_page = time.perf_counter()
        panel.reload()
        last_page = (time.perf_counter() - start_page) * 1000
        last_item = panel.questions.item(panel.questions.count() - 1)
        if last_item is None or last_item.data(ROLE) != f'Q-BENCH-{questions - 1:08}':
            raise RuntimeError('专项训练末页缺少预期题目。')
        panel.difficulty.setCurrentIndex(panel.difficulty.findData(1))
        panel.source_filter.setCurrentIndex(panel.source_filter.findData('original'))
        panel.knowledge_filter.setText('合成知识')
        panel.page_index = (questions - 1) // panel.PAGE_SIZE
        start_page = time.perf_counter()
        panel.reload()
        filtered_last_page = (time.perf_counter() - start_page) * 1000
        last_item = panel.questions.item(panel.questions.count() - 1)
        if last_item is None or last_item.data(ROLE) != f'Q-BENCH-{questions - 1:08}' or panel.next_page.isEnabled():
            raise RuntimeError('专项训练筛选末页缺少预期题目，或错误显示仍有下一页。')
        return dict(window_shown_seconds=round(shown - start, 3),
                    first_index_ready_seconds=round(ready - start, 3),
                    last_question_page_ms=round(last_page, 3),
                    filtered_last_question_page_ms=round(filtered_last_page, 3))
    finally:
        timer.stop()
        timeout.stop()
        window.close()
        app.processEvents()


def generate_papers(root, questions):
    from contextlib import ExitStack
    papers = {}
    with ExitStack() as stack:
        streams = {}
        for kind in ('paper', 'profile', 'occurrence'):
            folder = root / 'questions' / kind
            folder.mkdir(exist_ok=True)
            streams[kind] = stack.enter_context((folder / 'synthetic.jsonl').open('w', encoding='utf-8'))
        for start in range(0, questions, 125):
            key = f'BENCH-{start // 125:06}'
            pid = 'PAPER-' + key
            ids = [f'Q-BENCH-{i:08}' for i in range(start, min(start + 125, questions))]
            papers[pid] = ids
            common = dict(revision=1, status='draft', source_refs=[])
            profile = dict(common, id='PROFILE-' + key, title='合成测试卷 ' + key,
                           sections=[dict(module='verbal_reasoning', count=len(ids), duration_seconds=None)],
                           duration_seconds=3600, allow_multiple_choice=False)
            paper = dict(common, id=pid, profile_id=profile['id'], sequence=ids, question_ids=ids,
                         group_ids=[], expected_slots=len(ids), observed_slots=len(ids), completeness='complete')
            print(json.dumps(profile), file=streams['profile'])
            print(json.dumps(paper), file=streams['paper'])
            for n, qid in enumerate(ids, 1):
                slot = dict(schema_version=1, revision=1, status='draft', id=f'OCC-{key}-{n:03}',
                            paper_id=pid, slot_key=f'S{n:03}', ordinal=n, source_number=str(n),
                            number_basis='source_order', module='verbal_reasoning', module_basis='overview_table',
                            question_id=qid, question_revision=1, completeness='present', reason=None,
                            option_key_map=None, answer_in_paper=None, material_ids=[], group_id=None,
                            source_locator=dict(path='synthetic.jsonl', line_start=start+n, line_end=start+n),
                            source_ref=None)
                print(json.dumps(slot), file=streams['occurrence'])
    return papers


def measure_pages(repo, papers):
    times = []
    revision = repo.revision()
    total = sum(map(len, papers.values()))
    counts = repo.occurrence_counts(drafts=True)
    if counts != dict(slots=total, questions=total, missing_slots=0):
        raise ValueError(f'题位数量异常：{counts}')
    for pid, ids in papers.items():
        for offset in range(0, len(ids), 25):
            start = time.perf_counter()
            page = repo.paper_slots(pid, drafts=True, offset=offset, limit=25)
            times.append((time.perf_counter() - start) * 1000)
            actual = [(x['slot']['ordinal'], x['question']['id']) for x in page['slots']]
            if (page['revision'] != revision or page['total'] != len(ids)
                    or actual != list(enumerate(ids[offset:offset+25], offset+1))):
                raise ValueError(f'题位分页不一致：{pid} offset={offset}')
    return dict(papers=len(papers), slots=total, pages=len(times),
                page_p50_ms=round(percentile(times, .5), 3), page_p95_ms=round(percentile(times, .95), 3))


def benchmark(nodes, questions, images, samples, *, desktop=False, papers=False):
    with tempfile.TemporaryDirectory(prefix='xc-benchmark-') as temporary:
        root = Path(temporary).resolve()
        start = time.perf_counter()
        generate(root, nodes, questions, images)
        expected = generate_papers(root, questions) if papers else {}
        generation_seconds = time.perf_counter() - start
        size_bytes = sum(path.stat().st_size for base in ('knowledge', 'questions', 'schemas')
                         for path in (root / base).rglob('*') if path.is_file())
        repo = Repository(root, root / 'data/index.sqlite3')
        start = time.perf_counter()
        status = repo.refresh()
        build_seconds = time.perf_counter() - start
        if status.errors:
            raise ValueError('\n'.join(status.errors[:20]))
        note = next((root / 'knowledge/verbal_reasoning').rglob('VR-PERF-01-000000.md'))
        note.write_text(note.read_text(encoding='utf-8') + '\n增量更新测量标记。\n', encoding='utf-8')
        start = time.perf_counter()
        status = repo.refresh()
        changed = repo.search('node', '增量更新测量标记', drafts=True)
        edit_seconds = time.perf_counter() - start
        if status.errors or not status.updated or len(changed) != 1:
            raise ValueError('单文件更新未生效：' + '\n'.join(status.errors[:20]))
        revision = repo.revision()
        start = time.perf_counter()
        status = repo.refresh()
        idle_seconds = time.perf_counter() - start
        if status.errors or status.updated or repo.revision() != revision:
            raise ValueError('无改动刷新异常')
        metrics = measure_pages(repo, expected) if papers else {}
        peak_bytes = peak_working_set()
        queries = [('question', 'Q-BENCH-00000000'), ('question', '检索样本'),
                   ('question', '样本'), ('node', 'VR-PERF-01-000000'), ('node', '合成')]
        timings = []
        for index in range(samples):
            kind, query = queries[index % len(queries)]
            start = time.perf_counter()
            result = repo.search(kind, query, 'verbal_reasoning', drafts=True, limit=20)
            timings.append((time.perf_counter() - start) * 1000)
            if not result:
                raise ValueError(f'合成检索无结果：{query}')
        return dict(os=platform.platform(), python=platform.python_version(), nodes=nodes, questions=questions,
                    images=images, source_bytes=size_bytes, generation_seconds=round(generation_seconds, 3),
                    full_index_seconds=round(build_seconds, 3), process_peak_working_set_bytes=peak_bytes,
                    single_note_refresh_seconds=round(edit_seconds, 3),
                    unchanged_refresh_seconds=round(idle_seconds, 3),
                    index_bytes=(root / 'data/index.sqlite3').stat().st_size, **metrics,
                    search_samples=samples, search_p50_ms=round(percentile(timings, .5), 3),
                    search_p95_ms=round(percentile(timings, .95), 3), synthetic=True,
                    **(desktop_measurements(root, questions) if desktop else {}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--nodes', type=int, default=1000)
    parser.add_argument('--questions', type=int, default=10000)
    parser.add_argument('--images', type=int, default=10)
    parser.add_argument('--samples', type=int, default=50)
    parser.add_argument('--papers', action='store_true', help='每卷最多 125 题，逐页核对全部合成题位')
    parser.add_argument('--desktop', action='store_true', help='同时测量 Qt 窗口和题目末页')
    args = parser.parse_args()
    if not 1 <= args.nodes <= 10000 or not 1 <= args.questions <= 100000 or not 0 <= args.images <= 1000 or not 1 <= args.samples <= 10000:
        parser.error('合成规模超出允许范围')
    print(json.dumps(benchmark(args.nodes, args.questions, args.images, args.samples, desktop=args.desktop,
                               papers=args.papers),
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
