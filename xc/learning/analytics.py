"""Deterministic learning statistics derived from saved events and paper slots.

No second user database is created here. Attempts, exam answers, recognition
events and strategy context stay in the existing user library; paper frequency
is derived from the current source index revision. Drafts are never silently
promoted, and statistics with too few real samples report "缺数据" instead of
inventing a mastery score.
"""
import json
from collections import defaultdict
from datetime import datetime, timezone

from scripts.catalog import MODULES

MIN_SAMPLE = 5


def _rate(correct, total):
    return correct / total if total else None


def _percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _timing(values):
    if not values:
        return {"sample": 0, "sample_sufficient": False, "median_ms": None,
                "p25_ms": None, "p75_ms": None}
    return {"sample": len(values), "sample_sufficient": len(values) >= MIN_SAMPLE,
            "median_ms": _percentile(values, 0.5), "p25_ms": _percentile(values, 0.25),
            "p75_ms": _percentile(values, 0.75)}


def _sample(total, minimum=MIN_SAMPLE):
    return {"total": total, "minimum": minimum, "sufficient": total >= minimum}


class LearningAnalytics:
    """Read-only statistics over the current index and the existing user library."""

    def __init__(self, repository, training):
        self.repo = repository
        self.training = training

    # ---------- 6.18 考频：从卷位与关联派生 ----------

    def _verified_strategies(self, question, *, drafts):
        """Verified, applicable, revision-matched relations only."""
        result = []
        for row in self.repo.question_strategies(question["id"], drafts=drafts):
            link, strategy = row["link"], row["strategy"]
            if not strategy or link.get("role") == "rejected":
                continue
            if link.get("verification") != "verified" or link.get("applicability") != "applicable":
                continue
            if link.get("question_revision") != question.get("revision", 1):
                continue
            result.append((strategy["id"], strategy.get("title") or strategy["id"]))
        return result

    def exam_frequency(self, *, module=None, drafts=False, exam_year=None,
                       region_code=None, variant=None, strategy_id=None):
        """Slots and distinct questions counted separately, with explicit gaps.

        Every number comes from an indexed paper slot or a verified strategy
        relation. A slot without a question is reported as a gap, never filled
        with a guess; an unfinished classification stays unclassified.
        """
        by_year, by_region, by_variant = {}, {}, {}
        tables = {"year": by_year, "region": by_region, "variant": by_variant}
        primary, related, strategies = {}, {}, {}
        all_questions, paper_ids = set(), set()
        strategy_cache = {}
        slots = missing = expected = unclassified = scope_slots = 0
        unregistered = unknown_totals = inconsistent = 0

        def bucket(kind, key):
            return tables[kind].setdefault(key, {"papers": set(), "slots": 0,
                                                 "questions": set(), "expected_slots": 0,
                                                 "missing_slots": 0})

        for paper in self.repo.search("paper", "", None, drafts=drafts, limit=-1):
            if exam_year is not None and paper.get("exam_year") != exam_year:
                continue
            if region_code and paper.get("region_code") != region_code:
                continue
            if variant and paper.get("variant_normalized") != variant:
                continue
            paper_slots = self.repo.paper_slots(paper["id"], drafts=drafts, limit=None)["slots"]
            year_key = paper.get("exam_year")
            keys = {"year": year_key if year_key is not None else "未标注年度",
                    "region": paper.get("region_code") or "未标注地区",
                    "variant": paper.get("variant_normalized") or "未标注卷型"}
            buckets = [bucket(kind, keys[kind]) for kind in ("year", "region", "variant")]
            value = paper.get("expected_slots")
            if value is None:
                if paper_slots or paper.get("completeness"):
                    unknown_totals += 1
            elif len(paper_slots) > value:
                inconsistent += 1
            else:
                unregistered += value - len(paper_slots)
            if isinstance(value, int) and value > 0:
                expected += value
                for item in buckets:
                    item["expected_slots"] += value

            for slot in paper_slots:
                question = slot.get("question")
                if not question:
                    missing += 1
                    for item in buckets:
                        item["missing_slots"] += 1
                    continue
                if module and question.get("module") != module:
                    continue
                scope_slots += 1
                cache_key = (question["id"], question.get("revision", 1))
                if cache_key not in strategy_cache:
                    strategy_cache[cache_key] = self._verified_strategies(question, drafts=drafts)
                verified = strategy_cache[cache_key]
                if strategy_id and not any(identifier == strategy_id for identifier, _ in verified):
                    continue
                slots += 1
                all_questions.add(question["id"])
                for item in buckets:
                    item["slots"] += 1
                    item["questions"].add(question["id"])
                    item["papers"].add(paper["id"])
                paper_ids.add(paper["id"])

                node = question.get("primary_node_id")
                if node:
                    entry = primary.setdefault(node, {"node_id": node,
                                                      "module": question.get("module"),
                                                      "slots": 0, "questions": set()})
                    entry["slots"] += 1
                    entry["questions"].add(question["id"])
                else:
                    unclassified += 1
                for node in question.get("related_node_ids", ()):
                    entry = related.setdefault(node, {"node_id": node,
                                                      "module": question.get("module"),
                                                      "slots": 0, "questions": set()})
                    entry["slots"] += 1
                    entry["questions"].add(question["id"])
                for identifier, title in verified:
                    if strategy_id and identifier != strategy_id:
                        continue
                    entry = strategies.setdefault(identifier, {"strategy_id": identifier,
                                                               "title": title, "slots": 0,
                                                               "questions": set()})
                    entry["slots"] += 1
                    entry["questions"].add(question["id"])

        def finish(table):
            result = []
            for key, item in sorted(table.items(), key=lambda pair: str(pair[0])):
                result.append({"key": key, "papers": len(item["papers"]), "slots": item["slots"],
                               "questions": len(item["questions"]),
                               "expected_slots": item["expected_slots"] or None,
                               "missing_slots": item["missing_slots"]})
            return result

        def entries(table):
            return [{**item, "questions": len(item["questions"])}
                    for _, item in sorted(table.items(), key=lambda pair: (-pair[1]["slots"], str(pair[0])))]

        # A narrowed module/method view cannot be compared with whole-paper
        # expectations, so its coverage rate is withheld rather than guessed.
        narrowed = bool(module or strategy_id)
        coverage = None
        if expected > 0 and not narrowed and not unknown_totals and not inconsistent:
            coverage = {"found_slots": slots, "expected_slots": expected,
                        "observed_slots": slots + missing, "missing_slots": missing,
                        "rate": (slots + missing) / expected}
        return {
            "filters": dict(module=module, drafts=drafts, exam_year=exam_year,
                            region_code=region_code, variant=variant, strategy_id=strategy_id),
            "papers": len(paper_ids), "slots": slots, "questions": len(all_questions),
            "scope_slots": scope_slots, "missing_slots": missing,
            "unclassified_slots": unclassified, "expected_slots": expected or None,
            "coverage": coverage, "primary_nodes": entries(primary),
            "related_nodes": entries(related), "strategies": entries(strategies),
            "by_year": finish(by_year), "by_region": finish(by_region),
            "by_variant": finish(by_variant), "index_revision": self.repo.revision(),
            "paper_gaps": {"unregistered": unregistered, "unknown_totals": unknown_totals,
                           "inconsistent": inconsistent},
            "sample": _sample(slots),
            "has_gaps": bool(missing or unclassified or unregistered or unknown_totals or inconsistent),
        }

    # ---------- 作答与用时：练习和考试分开 ----------

    def answer_stats(self, *, module=None, drafts=False, source='training',
                     from_date=None, to_date=None):
        if source not in {'training', 'exam', 'all'}:
            raise ValueError('学习记录来源无效。')
        records = (self.training.history() if source == 'training' else
                   self.training.exam_history() if source == 'exam' else
                   self.training.history() + self.training.exam_history())
        entries, seen = [], set()
        for row in sorted(records, key=lambda item: (item['submitted_at'], item.get('sequence', 0))):
            if module and row['module'] != module:
                continue
            if not drafts and row['status'] != 'published':
                continue
            local_date = datetime.fromisoformat(row['submitted_at']).replace(
                tzinfo=timezone.utc).astimezone().date().isoformat()
            if (from_date and local_date < from_date) or (to_date and local_date > to_date):
                continue
            entries.append((row, row['question_id'] not in seen))
            seen.add(row['question_id'])
        first = [row for row, is_first in entries if is_first]
        repeat = [row for row, is_first in entries if not is_first]
        elapsed = [row['elapsed_ms'] for row, _ in entries if row.get('elapsed_ms', 0) > 0]
        return {
            "filters": dict(module=module, drafts=drafts, source=source,
                            from_date=from_date, to_date=to_date),
            "attempts": len(entries), "questions": len(seen),
            "first": {"count": len(first), "correct": sum(int(row['correct']) for row in first),
                      "accuracy": _rate(sum(int(row['correct']) for row in first), len(first))},
            "repeat": {"count": len(repeat), "correct": sum(int(row['correct']) for row in repeat),
                       "accuracy": _rate(sum(int(row['correct']) for row in repeat), len(repeat))},
            "elapsed": _timing(elapsed), "sample": _sample(len(entries)),
        }

    # ---------- 方法掌握：只用用户实际选定的解法 ----------

    def method_mastery(self, *, module=None, drafts=False, strategy_id=None):
        with self.training._connection() as conn:
            rows = conn.execute("""SELECT a.id,a.snapshot,a.correct,a.submitted_at,
                                c.strategy_id,c.hint_count,c.independent_answer
                                FROM attempt_context c JOIN attempts a ON a.id=c.attempt_id
                                WHERE c.strategy_id IS NOT NULL AND c.strategy_id<>''""").fetchall()
            unknown = conn.execute("""SELECT count(*) FROM attempts a WHERE a.submitted_at IS NOT NULL
                                   AND NOT EXISTS (SELECT 1 FROM attempt_context c WHERE c.attempt_id=a.id)""").fetchone()[0]
        totals = {}
        for row in rows:
            question = json.loads(row["snapshot"])
            if module and question.get("module") != module:
                continue
            if not drafts and question.get("status") != "published":
                continue
            if strategy_id and row["strategy_id"] != strategy_id:
                continue
            entry = totals.setdefault(row["strategy_id"], dict(
                strategy_id=row["strategy_id"], attempts=0, submitted=0, correct=0,
                independent=0, independent_correct=0, hinted=0, unsubmitted=0))
            entry["attempts"] += 1
            if not row["submitted_at"]:
                entry["unsubmitted"] += 1
                continue
            entry["submitted"] += 1
            entry["correct"] += int(bool(row["correct"]))
            # P0-01: feedback-seen solving is hinted even without an explicit
            # hint; independent submissions/correct are separate counts.
            independent = row["independent_answer"] == 1 and not row["hint_count"]
            entry["independent"] += int(independent)
            entry["independent_correct"] += int(independent and bool(row["correct"]))
            entry["hinted"] += int(not independent)
        result = []
        for identifier, entry in sorted(totals.items(), key=lambda pair: (-pair[1]["submitted"], pair[0])):
            strategy = self.repo.get("strategy", identifier, drafts=drafts)
            result.append({**entry, "title": (strategy or {}).get("title", identifier),
                           "accuracy": _rate(entry["correct"], entry["submitted"]),
                           "independent_accuracy": _rate(entry["independent_correct"], entry["independent"]),
                           "sample": _sample(entry["submitted"])})
        return {"entries": result, "legacy_unknown_attempts": unknown,
                "filters": dict(module=module, drafts=drafts, strategy_id=strategy_id),
                "note": "题目关联一个方法不等于用户使用了它；旧记录无法判定是否用了套路，不计入方法统计。"}

    # ---------- 辨型与错因 ----------

    def recognition_stats(self, *, module=None, drafts=False):
        with self.training._connection() as conn:
            rows = conn.execute("""SELECT r.*,a.correct AS answer_correct,a.submitted_at AS answer_at
                                FROM recognition_events r LEFT JOIN attempts a ON a.id=r.attempt_id""").fetchall()
        buckets = defaultdict(lambda: dict(events=0, correct=0, answered=0, answer_correct=0, elapsed_ms=0))
        for row in rows:
            if module and row["module"] != module:
                continue
            if not drafts and row["source_status"] != "published":
                continue
            entry = buckets[row["verification"]]
            entry["events"] += 1
            entry["correct"] += int(row["correct"])
            entry["elapsed_ms"] += row["elapsed_ms"]
            if row["answer_at"]:
                entry["answered"] += 1
                entry["answer_correct"] += int(bool(row["answer_correct"]))
        result = []
        for verification, entry in sorted(buckets.items()):
            result.append({"verification": verification, **entry,
                           "accuracy": _rate(entry["correct"], entry["events"]),
                           "answer_accuracy": _rate(entry["answer_correct"], entry["answered"]),
                           "sample": _sample(entry["events"])})
        return {"entries": result, "filters": dict(module=module, drafts=drafts),
                "note": "辨型未提交不产生事件，也不计为失败；辨型正确与解题正确分开。"}

    def reason_stats(self, *, module=None, drafts=False):
        counts = {}
        with self.training._connection() as conn:
            attempts = {row["id"]: json.loads(row["snapshot"]) for row in conn.execute(
                "SELECT id,snapshot FROM attempts WHERE correct=0 AND submitted_at IS NOT NULL")}
            for row in conn.execute("SELECT attempt_id,reason_code FROM mistake_reason_events WHERE source='user'"):
                question = attempts.get(row["attempt_id"])
                if not question:
                    continue
                if module and question.get("module") != module:
                    continue
                if not drafts and question.get("status") != "published":
                    continue
                counts[row["reason_code"]] = counts.get(row["reason_code"], 0) + 1
                attempts.pop(row["attempt_id"], None)
            unknown = sum(1 for question in attempts.values()
                          if (not module or question.get("module") == module)
                          and (drafts or question.get("status") == "published"))
        return {"reasons": [{"reason_code": key, "count": value}
                            for key, value in sorted(counts.items(), key=lambda item: (-item[1], item[0]))],
                "unknown_attempts": unknown, "sample": _sample(sum(counts.values()) + unknown),
                "note": "自由文本理由按用户记录原样分组；无事件的历史错题记为 unknown，不倒推。"}

    def drill_stats(self, *, module=None):
        with self.training._connection() as conn:
            rows = conn.execute("""SELECT s.id,s.title,s.module,s.status,i.state,i.correct
                                FROM drill_sets s LEFT JOIN drill_items i ON i.set_id=s.id""").fetchall()
        sets = {}
        for row in rows:
            if module and row["module"] != module:
                continue
            entry = sets.setdefault(row["id"], dict(set_id=row["id"], title=row["title"],
                                                    status=row["status"], items=0, pending=0,
                                                    skipped=0, answered=0, correct=0))
            if row["state"] is None:
                continue
            entry["items"] += 1
            entry[row["state"]] += 1
            if row["state"] == "answered":
                entry["correct"] += int(bool(row["correct"]))
        result = sorted(sets.values(), key=lambda item: (item["status"], item["set_id"]))
        return {"sets": result, "sets_count": len(result),
                "items": sum(item["items"] for item in result),
                "answered": sum(item["answered"] for item in result),
                "skipped": sum(item["skipped"] for item in result),
                "sample": _sample(sum(item["answered"] for item in result))}

    # ---------- 可解释的学习建议 ----------

    def suggestions(self, *, module=None, drafts=False):
        frequency = self.exam_frequency(module=module, drafts=drafts)
        reasons = self.reason_stats(module=module, drafts=drafts)
        due = len(self.training.review_items(drafts=drafts, due_only=True))
        practiced = self.training.attempted_question_ids()
        wrong = self.training.wrong_question_ids()
        result = []
        for node in frequency["primary_nodes"][:5]:
            result.append({"kind": "高频主考点", "title": node["node_id"],
                           "evidence": [f"题次 {node['slots']}", f"独立题 {node['questions']}"],
                           "sample": _sample(node["slots"]),
                           "reason": "来自已核验卷位的主考点统计；历史频率仅供学习参考。"})
        for reason in reasons["reasons"][:3]:
            result.append({"kind": "错因", "title": reason["reason_code"],
                           "evidence": [f"用户记录 {reason['count']} 次"],
                           "sample": _sample(reason["count"]),
                           "reason": "仅来自用户主动填写的错因事件。"})
        result.append({"kind": "到期复习", "title": "到期错题",
                       "evidence": [f"当前到期 {due} 条", f"已做题 {len(practiced)} 道",
                                    f"错过题 {len(wrong)} 道"],
                       "sample": _sample(due), "reason": "到期条目来自现有复习计划。"})
        return {"items": result, "module": module,
                "note": "样本不足只展示事实，不生成分数或预测；不调用 AI 与外部服务。"}
