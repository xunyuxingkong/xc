"""真实资料快照与含图试卷的端到端性能基准（Agent A / 计划 §7）。

两段数据严格分开：
- real_data：只读复制项目 knowledge/questions/schemas，不修改原始资料；
  当前仓库真实试卷规模很小（demo 卷、无 assets），结果按真实规模如实报告。
- image_papers：用 benchmark_v2.generate 生成可复现的含图试卷，补充真实数据
  当前不具备的图片与翻页规模；synthetic=true，绝不冒充真题。

用法：QT_QPA_PLATFORM=offscreen python scripts/benchmark_papers_real.py
"""
import argparse
import json
import platform
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.benchmark_v2 import (generate, generate_papers, measure_pages,  # noqa: E402
                                  peak_working_set, percentile)
from scripts.catalog import MODULES  # noqa: E402


def _stats(times, prefix):
    if not times:
        return {f'{prefix}_samples': 0, f'{prefix}_p50_ms': 0, f'{prefix}_p95_ms': 0}
    return {f'{prefix}_samples': len(times),
            f'{prefix}_p50_ms': round(percentile(times, .5), 3),
            f'{prefix}_p95_ms': round(percentile(times, .95), 3)}


def _ignore(directory, names):
    return [name for name in names if name in {'.obsidian', 'private', '.trash'}]


def _qt_display(sources, images=None):
    from PySide6.QtWidgets import QApplication
    from xc.rich_text import RichText

    app = QApplication.instance() or QApplication([])
    view = RichText()
    times = []
    for source in sources:
        start = time.perf_counter()
        view.markdown(source, images=images or {})
        times.append((time.perf_counter() - start) * 1000)
    view.close()
    app.processEvents()
    return times


def _repair_snapshot(root):
    """只在一次性副本里补缺失的 source_refs，不改原始资料。

    当前 B 版本有两份真实节点缺该必填字段（见联合测试缺陷单），不修会无法建索引。
    """
    repaired = []
    for path in (root / 'knowledge').rglob('*.md'):
        text = path.read_text(encoding='utf-8')
        if not text.startswith('---\n') or 'schema_version:' not in text:
            continue
        header = text[4:].split('\n---\n', 1)[0]
        if 'source_refs:' in header:
            continue
        lines = header.splitlines()
        for index, line in enumerate(lines):
            if line.startswith('schema_version:'):
                lines.insert(index + 1, 'source_refs: []')
                break
        else:
            continue
        path.write_text('---\n' + '\n'.join(lines) + '\n---\n'
                        + text[4:].split('\n---\n', 1)[1], encoding='utf-8')
        repaired.append(str(path.relative_to(root)))
    return repaired


def real_data_section(display_pages):
    from xc.repository import Repository

    with tempfile.TemporaryDirectory(prefix='xc-bench-real-') as temporary:
        root = Path(temporary)
        start = time.perf_counter()
        for name in ('knowledge', 'questions', 'schemas'):
            shutil.copytree(ROOT / name, root / name, ignore=_ignore)
        repaired = _repair_snapshot(root)
        copy_seconds = time.perf_counter() - start
        repo = Repository(root, root / 'data/index.sqlite3')
        start = time.perf_counter()
        status = repo.refresh()
        build_seconds = time.perf_counter() - start
        if status.errors:
            raise ValueError('\n'.join(status.errors[:10]))
        revision = repo.revision()
        start = time.perf_counter()
        idle = repo.refresh()
        unchanged_seconds = time.perf_counter() - start
        if idle.errors or idle.updated or repo.revision() != revision:
            raise ValueError('真实快照的无改动刷新异常')

        page_times, slots, papers = [], 0, repo.search('paper', drafts=True, limit=-1)
        for paper in papers:
            first = repo.paper_slots(paper['id'], drafts=True, limit=None)
            total = first['total']
            for offset in range(0, total, 25):
                start = time.perf_counter()
                page = repo.paper_slots(paper['id'], drafts=True, offset=offset, limit=25)
                page_times.append((time.perf_counter() - start) * 1000)
                if page['total'] != total:
                    raise ValueError(f'真实试卷分页不一致：{paper["id"]}')
            slots += total

        search_times = []
        queries = [('question', question['id']) for question in
                   repo.search('question', drafts=True, limit=10)]
        queries += [('node', module) for module in MODULES]
        for kind, query in queries:
            start = time.perf_counter()
            repo.search(kind, query, drafts=True, limit=20)
            search_times.append((time.perf_counter() - start) * 1000)

        questions = repo.search('question', drafts=True, limit=60)
        source = '\n\n'.join(f"### {item['id']}\n{item.get('stem', '')}" for item in questions)
        images = repo.search('asset', drafts=True, limit=-1)
        display_times = _qt_display([source] * display_pages)
        return {
            'synthetic': False,
            'source': '项目当前 knowledge/questions/schemas 的只读快照',
            'snapshot_copy_seconds': round(copy_seconds, 3),
            'snapshot_source_refs_repaired': repaired,
            'index_build_seconds': round(build_seconds, 3),
            'unchanged_refresh_seconds': round(unchanged_seconds, 3),
            'papers': len(papers),
            'slots': slots,
            'assets': len(images),
            'question_samples': len(questions),
            'search_queries': len(search_times),
            **_stats(page_times, 'paper_page'),
            **_stats(search_times, 'search'),
            **_stats(display_times, 'qt_display'),
        }


def image_paper_section(nodes, questions, images, display_pages):
    from xc.repository import Repository

    with tempfile.TemporaryDirectory(prefix='xc-bench-images-') as temporary:
        root = Path(temporary)
        generate(root, nodes, questions, images)
        expected = generate_papers(root, questions)
        repo = Repository(root, root / 'data/index.sqlite3')
        status = repo.refresh()
        if status.errors:
            raise ValueError('\n'.join(status.errors[:10]))
        paging = measure_pages(repo, expected) if expected else {}

        from PySide6.QtGui import QImage
        from PySide6.QtWidgets import QApplication
        from xc.rich_text import RasterCache

        app = QApplication.instance() or QApplication([])
        asset_times, cache = [], RasterCache()
        # 合成资产记录未带 status，search 只返回已定状态，故按 id 直接读取。
        assets = [repo.get('asset', f'ASSET-BENCH-{index:04}') for index in range(images)]
        assets = [asset for asset in assets if asset]
        for asset in assets:
            start = time.perf_counter()
            verified = repo.verified_asset(asset['id'])
            asset_times.append((time.perf_counter() - start) * 1000)
            if verified:
                cache.get(verified[1], lambda data=verified[2]: data)

        pictures = {}
        for asset in assets:
            verified = repo.verified_asset(asset['id'])
            if verified:
                pictures[f"xc-asset:{asset['id']}"] = QImage.fromData(verified[2])
        markdown = '\n\n'.join(f"![图](xc-asset:{asset['id']})" for asset in assets)
        display_times = _qt_display([markdown] * display_pages, pictures)
        return {
            'synthetic': True,
            'source': 'benchmark_v2.generate 合成试卷与图片，非真题',
            'nodes': nodes,
            'questions': questions,
            'images': images,
            'assets_indexed': len(assets),
            'cached_entries': len(cache.images),
            'cached_pixel_bytes': cache.used,
            **paging,
            **_stats(asset_times, 'image_load'),
            **_stats(display_times, 'qt_display'),
        }


def _write_full_paper(root, count):
    """Turn generated single-choice questions into one complete 整卷 with slots."""
    source = root / 'questions/original/synthetic.jsonl'
    rows = [json.loads(line) for line in source.read_text(encoding='utf-8').splitlines() if line.strip()]
    if len(rows) < count:
        raise ValueError('生成题目数不足整卷规模')
    rows = rows[:count]
    for index in range(min(8, count)):
        rows[index]['assets'] = [f'ASSET-BENCH-{index:04}']
    source.write_text(''.join(json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n'
                              for row in rows), encoding='utf-8')
    profile = {
        'id': 'PROFILE-FULL-000001', 'title': '合成整卷性能测试', 'revision': 1,
        'sections': [{'module': 'verbal_reasoning', 'count': count, 'duration_seconds': None}],
        'duration_seconds': 7200, 'allow_multiple_choice': False,
        'source_refs': [], 'status': 'draft',
    }
    ids = [row['id'] for row in rows]
    paper = {
        'id': 'PAPER-FULL-000001', 'profile_id': profile['id'], 'revision': 1,
        'group_ids': [], 'question_ids': ids, 'sequence': ids,
        'source_refs': [], 'status': 'draft',
        'expected_slots': count, 'observed_slots': count, 'completeness': 'complete',
    }
    occurrences = []
    for index, row in enumerate(rows, 1):
        occurrences.append({
            'schema_version': 1, 'id': f'OCC-FULL-{index:03d}', 'paper_id': paper['id'],
            'slot_key': f'S{index:03d}', 'ordinal': index, 'source_number': str(index),
            'number_basis': 'source_order', 'module': 'verbal_reasoning',
            'module_basis': 'overview_table', 'question_id': row['id'], 'question_revision': 1,
            'completeness': 'present', 'reason': None, 'option_key_map': None,
            'answer_in_paper': None, 'material_ids': [], 'group_id': None,
            'source_locator': {'path': 'questions/original/synthetic.jsonl',
                               'line_start': index, 'line_end': index},
            'source_ref': None, 'status': 'draft', 'revision': 1,
        })
    for kind, records in (('profile', [profile]), ('paper', [paper]), ('occurrence', occurrences)):
        folder = root / 'questions' / kind
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / 'full-paper.jsonl').open('w', encoding='utf-8', newline='\n') as stream:
            for record in records:
                stream.write(json.dumps(record, ensure_ascii=False) + '\n')
    return paper['id'], ids


def full_paper_section(nodes, questions, images, display_pages, page_size=25, repeats=20):
    """Synthetic complete 整卷: index, paging, search, exam, snapshots, images, Qt display."""
    from xc.exams import ExamService
    from xc.repository import Repository
    from xc.training import TrainingService

    with tempfile.TemporaryDirectory(prefix='xc-bench-full-paper-') as temporary:
        root = Path(temporary).resolve()
        start = time.perf_counter()
        generate(root, nodes, questions, images)
        paper_id, question_ids = _write_full_paper(root, questions)
        generation_seconds = time.perf_counter() - start

        repo = Repository(root, root / 'data/index.sqlite3')
        start = time.perf_counter()
        status = repo.refresh()
        build_seconds = time.perf_counter() - start
        if status.errors:
            raise ValueError('整卷索引失败：' + '\n'.join(status.errors[:10]))
        revision = repo.revision()
        start = time.perf_counter()
        idle = repo.refresh()
        idle_seconds = time.perf_counter() - start
        if idle.errors or idle.updated or repo.revision() != revision:
            raise ValueError('整卷无改动刷新异常')

        start = time.perf_counter()
        full = repo.paper_slots(paper_id, drafts=True, limit=None)
        full_load_ms = (time.perf_counter() - start) * 1000
        if full['total'] != questions or len(full['slots']) != questions:
            raise ValueError('整卷题位数量不符')
        page_times = []
        for offset in range(0, questions, page_size):
            started_page = time.perf_counter()
            page = repo.paper_slots(paper_id, drafts=True, offset=offset, limit=page_size)
            page_times.append((time.perf_counter() - started_page) * 1000)
            if page['total'] != questions or len(page['slots']) != min(page_size, questions - offset):
                raise ValueError('整卷分页数量不符')

        search_times = []
        queries = [('question', question_ids[0]), ('question', '合成检索样本'),
                   ('question', question_ids[-1]), ('node', 'VR-PERF-01-000000'),
                   ('node', '合成知识')]
        for index in range(repeats):
            kind, query = queries[index % len(queries)]
            started_query = time.perf_counter()
            hits = repo.search(kind, query, drafts=True, limit=20)
            search_times.append((time.perf_counter() - started_query) * 1000)
            if not hits:
                raise ValueError(f'整卷检索无结果：{kind}/{query}')

        training = TrainingService(root / 'data/user.sqlite3')
        exam = ExamService(training, repo)
        start = time.perf_counter()
        session = exam.start(paper_id, drafts=True)
        exam_start_ms = (time.perf_counter() - start) * 1000
        frozen = exam.state(session)
        if len(frozen['questions']) != questions:
            raise ValueError('整卷模考题量不符')
        asset_ids = sorted({asset for question in frozen['questions'] for asset in question.get('assets', [])})
        asset_read_times, asset_bytes = [], 0
        for asset_id in asset_ids:
            started_asset = time.perf_counter()
            content = exam.asset(session, asset_id)
            asset_read_times.append((time.perf_counter() - started_asset) * 1000)
            if content is None:
                raise ValueError('整卷附件快照缺失：' + asset_id)
            asset_bytes += len(content)

        state_times = []
        for _ in range(repeats):
            started_state = time.perf_counter()
            exam.state(session)
            state_times.append((time.perf_counter() - started_state) * 1000)
        save_times = []
        for index, question in enumerate(frozen['questions'][:min(20, questions)]):
            started_save = time.perf_counter()
            if not exam.save(session, question['id'], 'A'):
                raise ValueError('整卷答案保存失败')
            save_times.append((time.perf_counter() - started_save) * 1000)
        start = time.perf_counter()
        submitted = exam.state(session, submit=True)
        submit_ms = (time.perf_counter() - start) * 1000
        if not submitted['submitted'] or len(submitted['results']) != questions:
            raise ValueError('整卷交卷结果数量不符')

        image_times, pictures = [], {}
        from PySide6.QtGui import QImage
        for asset_id in asset_ids:
            started_image = time.perf_counter()
            verified = repo.verified_asset(asset_id)
            if not verified:
                raise ValueError('整卷图片资产校验失败：' + asset_id)
            image_times.append((time.perf_counter() - started_image) * 1000)
            pictures['xc-asset:' + asset_id] = QImage.fromData(verified[2])
        sources = []
        for offset in range(0, questions, page_size):
            block = []
            for question in frozen['questions'][offset:offset + page_size]:
                block.append(f"### {question['id']}\n{question.get('stem', '')}")
                block.extend(f"![图](xc-asset:{asset})" for asset in question.get('assets', []))
            sources.append('\n\n'.join(block))
        render_sources = [source for source in sources for _ in range(max(1, display_pages // max(1, len(sources)) + 1))][:display_pages]
        display_times = _qt_display(render_sources, pictures)
        return {
            'synthetic': True,
            'source': 'benchmark_v2.generate 合成题目 + 单卷 135 题完整整卷，非真题',
            'sections': 'verbal_reasoning（合成单模块整卷）',
            'questions': questions,
            'nodes': nodes,
            'images': images,
            'generation_seconds': round(generation_seconds, 3),
            'index_build_seconds': round(build_seconds, 3),
            'unchanged_refresh_seconds': round(idle_seconds, 3),
            'papers': 1,
            'slots': full['total'],
            'full_slot_load_ms': round(full_load_ms, 3),
            **{k: v for k, v in _stats(page_times, 'paper_page').items()},
            'page_pages': len(page_times),
            **_stats(search_times, 'search'),
            'search_queries': len(search_times),
            'exam_start_ms': round(exam_start_ms, 3),
            'exam_questions': len(frozen['questions']),
            'exam_assets': len(asset_ids),
            'exam_asset_bytes': asset_bytes,
            **_stats(asset_read_times, 'exam_asset_read'),
            **_stats(state_times, 'exam_state'),
            **_stats(save_times, 'exam_save'),
            'exam_submit_ms': round(submit_ms, 3),
            'exam_results': len(submitted['results']),
            'exam_answered': len(submitted['answers']),
            'exam_correct': sum(1 for item in submitted['results'].values() if item['correct']),
            'image_assets': len(image_times),
            **_stats(image_times, 'image_load'),
            **_stats(display_times, 'qt_display'),
            'peak_working_set_bytes': peak_working_set(),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--nodes', type=int, default=200)
    parser.add_argument('--questions', type=int, default=1200)
    parser.add_argument('--images', type=int, default=8)
    parser.add_argument('--display-pages', type=int, default=20)
    parser.add_argument('--full-questions', type=int, default=135)
    parser.add_argument('--output', type=Path, default=None,
                        help='将完整 JSON 结果写入该路径')
    args = parser.parse_args()
    if not (1 <= args.nodes <= 10000 and 1 <= args.questions <= 100000
            and 0 <= args.images <= 1000 and 1 <= args.display_pages <= 500
            and 1 <= args.full_questions <= 300):
        parser.error('规模超出允许范围')
    report = {
        'os': platform.platform(),
        'python': platform.python_version(),
        'peak_working_set_bytes': peak_working_set(),
        'real_data': real_data_section(args.display_pages),
        'image_papers': image_paper_section(args.nodes, args.questions, args.images,
                                            args.display_pages),
        'full_paper': full_paper_section(args.nodes, args.full_questions, args.images,
                                         args.display_pages),
        'note': '无稳定历史基线，不设绝对门槛；真实数据与合成数据分开，不得混为真题成绩。',
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + '\n', encoding='utf-8')
    print(text)


if __name__ == '__main__':
    main()
