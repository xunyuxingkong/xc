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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--nodes', type=int, default=200)
    parser.add_argument('--questions', type=int, default=1200)
    parser.add_argument('--images', type=int, default=8)
    parser.add_argument('--display-pages', type=int, default=20)
    args = parser.parse_args()
    if not (1 <= args.nodes <= 10000 and 1 <= args.questions <= 100000
            and 0 <= args.images <= 1000 and 1 <= args.display_pages <= 500):
        parser.error('规模超出允许范围')
    report = {
        'os': platform.platform(),
        'python': platform.python_version(),
        'peak_working_set_bytes': peak_working_set(),
        'real_data': real_data_section(args.display_pages),
        'image_papers': image_paper_section(args.nodes, args.questions, args.images,
                                            args.display_pages),
        'note': '无稳定历史基线，不设绝对门槛；真实数据与合成数据分开，不得混为真题成绩。',
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
