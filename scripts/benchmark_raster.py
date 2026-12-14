"""可复现的解码图片缓存基准：命中率、p50/p95、Qt 绘制与内存峰值。

用法（需桌面依赖 PySide6）：
    QT_QPA_PLATFORM=offscreen python scripts/benchmark_raster.py --rounds 240

场景：steady（少量图片反复浏览）、churn（超 LRU 容量的连续换卷）、
long_page（默认 64 张上限下的长卷连续翻页）。数据为确定性合成 PNG，
非真题或私人资料。PeakWorkingSet 在 Windows 上包含 Qt 原生像素内存；
tracemalloc 只统计 Python 分配，因此单独列出而不混用。
"""
import argparse
import json
import platform
import sys
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.benchmark_v2 import peak_working_set, percentile, png  # noqa: E402


def _sequence(cache, keys, payloads, canvas, warmup):
    from PySide6.QtGui import QImage, QPainter

    lookup, decode, paint = [], [], []
    hits = misses = 0
    for index, key in enumerate(keys):
        payload = payloads[key % len(payloads)]
        cache_key = f'asset:{key}'
        hit = cache_key in cache.images
        begin = time.perf_counter()
        image = cache.get(cache_key, lambda data=payload: data)
        elapsed = (time.perf_counter() - begin) * 1000
        if index < warmup or image.isNull():
            continue
        if hit:
            hits += 1
            lookup.append(elapsed)
        else:
            misses += 1
            decode.append(elapsed)
        begin = time.perf_counter()
        painter = QPainter(canvas)
        painter.drawImage(0, 0, image)
        painter.end()
        paint.append((time.perf_counter() - begin) * 1000)
    requests = hits + misses
    return {
        'samples': requests,
        'hits': hits,
        'misses': misses,
        'hit_rate': round(hits / requests, 4) if requests else 0,
        'lookup_p50_ms': round(percentile(lookup, .5), 4) if lookup else 0,
        'lookup_p95_ms': round(percentile(lookup, .95), 4) if lookup else 0,
        'decode_p50_ms': round(percentile(decode, .5), 4) if decode else 0,
        'decode_p95_ms': round(percentile(decode, .95), 4) if decode else 0,
        'paint_p50_ms': round(percentile(paint, .5), 4) if paint else 0,
        'paint_p95_ms': round(percentile(paint, .95), 4) if paint else 0,
    }


def benchmark(rounds=240, warmup=20, long_page_slots=120, widths=(400, 1400, 2048)):
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication

    from xc.rich_text import RasterCache

    app = QApplication.instance() or QApplication([])

    sizes = [(width, max(120, width * 9 // 16)) for width in widths]
    payloads = [png(width, height) for width, height in sizes]
    if any(QImage.fromData(data).isNull() for data in payloads):
        raise RuntimeError('合成 PNG 解码失败')
    canvas = QImage(900, 600, QImage.Format.Format_RGB32)
    tracemalloc.start()
    started = time.perf_counter()
    steady = _sequence(RasterCache(), list(range(len(payloads))) * rounds,
                       payloads, canvas, warmup)
    churn = _sequence(RasterCache(max_entries=3), list(range(12)) * (rounds // 4 or 1),
                      payloads, canvas, warmup)
    # 长卷使用小图，使默认 32 MiB / 64 张预算可容纳回翻的图位。
    long_payloads = [png(200, 120)]
    half = long_page_slots // 2
    long_page_keys = list(range(half)) * 2 + list(range(long_page_slots))
    long_page = _sequence(RasterCache(), long_page_keys, long_payloads, canvas, warmup)
    duration = time.perf_counter() - started
    _, python_peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {
        'os': platform.platform(),
        'python': platform.python_version(),
        'qt_binding': 'PySide6',
        'synthetic': True,
        'sizes_px': [list(size) for size in sizes],
        'rounds': rounds,
        'warmup': warmup,
        'long_page_slots': long_page_slots,
        'duration_seconds': round(duration, 3),
        'steady': steady,
        'churn': churn,
        'long_page': long_page,
        'process_peak_working_set_bytes': peak_working_set(),
        'python_tracemalloc_peak_bytes': python_peak,
        'note': '无历史基线，不设绝对门槛；decode 含缓存未命中时的 QImage 解码。',
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rounds', type=int, default=240)
    parser.add_argument('--warmup', type=int, default=20)
    parser.add_argument('--long-page-slots', type=int, default=120)
    args = parser.parse_args()
    if args.rounds < 10 or not 0 <= args.warmup < args.rounds or args.long_page_slots < 10:
        parser.error('需要 rounds >= 10、0 <= warmup < rounds、long_page_slots >= 10')
    print(json.dumps(benchmark(args.rounds, args.warmup, args.long_page_slots),
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
