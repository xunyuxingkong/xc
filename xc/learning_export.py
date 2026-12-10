"""Export selected learning history without changing the personal database."""
import csv
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def export_history_csv(training, destination, *, module=None, drafts=False):
    destination = Path(destination)
    rows = [row for row in training.history()
            if (module is None or row['module'] == module) and (drafts or row['status'] == 'published')]
    return export_records_csv(rows, destination)


def export_records_csv(rows, destination):
    destination = Path(destination)
    rows = list(rows)
    temporary = None
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8-sig', newline='', dir=destination.parent,
                                delete=False) as stream:
            temporary = Path(stream.name)
            writer = csv.writer(stream)
            writer.writerow(['提交时间 UTC', '记录来源', '题目 ID', '版本', '模块', '题目来源', '难度',
                             '主知识点', '结果', '耗时毫秒', '内容状态'])
            for row in rows:
                writer.writerow([row['submitted_at'], row.get('source_kind', 'training'), row['question_id'],
                                 row['revision'], row['module'], row.get('question_source') or '',
                                 row.get('difficulty') if row.get('difficulty') is not None else '',
                                 row.get('primary_node_id') or '', '正确' if row['correct'] else '错误',
                                 row.get('elapsed_ms') if row.get('elapsed_ms') is not None else '', row['status']])
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return len(rows)


def export_records_json(rows, destination):
    destination = Path(destination)
    rows = list(rows)
    temporary = None
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', newline='', dir=destination.parent,
                                delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(list(rows), stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return len(rows)
