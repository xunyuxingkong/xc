"""Small, explicit summaries derived only from saved learning records."""
from datetime import datetime, timezone


def daily_trend(records, *, limit=30):
    days = {}
    for row in records:
        submitted = datetime.fromisoformat(row['submitted_at'])
        day = submitted.replace(tzinfo=timezone.utc).astimezone().date().isoformat()
        bucket = days.setdefault(day, dict(date=day, attempts=0, correct=0, elapsed_ms=0, elapsed_count=0))
        bucket['attempts'] += 1
        bucket['correct'] += int(bool(row['correct']))
        elapsed = row.get('elapsed_ms') or 0
        if elapsed > 0:
            bucket['elapsed_ms'] += elapsed
            bucket['elapsed_count'] += 1
    result = []
    for day in sorted(days)[-limit:]:
        row = days[day]
        row['accuracy'] = row['correct'] / row['attempts'] if row['attempts'] else None
        row['average_elapsed_ms'] = (row['elapsed_ms'] / row['elapsed_count']
                                     if row['elapsed_count'] else None)
        result.append(row)
    return result


def knowledge_coverage(eligible_node_ids, practiced_node_ids):
    eligible = set(eligible_node_ids)
    if not eligible:
        return None
    practiced = eligible.intersection(practiced_node_ids)
    return dict(practiced=len(practiced), available=len(eligible), rate=len(practiced) / len(eligible))
