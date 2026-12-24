"""Deterministic learning statistics derived from saved events and paper slots.

No second user database is created here. Attempts, exam answers, recognition
events and strategy context stay in the existing user library; paper frequency
is derived from the current source index revision. Drafts are never silently
promoted, and statistics with too few real samples report "缺数据" instead of
inventing a mastery score.
"""
import copy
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
        self._frequency_cache = {}

    # ---------- 6.18 考频：从卷位与关联派生 ----------

    def _verified_strategies(self, question, *, drafts, rows=None):
        """Verified, applicable, revision-matched relations only."""
        result = []
        if rows is None:
            rows = self.repo.question_strategies(question["id"], drafts=drafts)
        for row in rows:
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
        # Whole-index derivation (all papers/slots/strategies); cache per
        # index stamp + filters. suggestions() re-asked it in the same
        # panel refresh, doubling a multi-second main-thread scan.
        stamp = self.repo.index_stamp() if hasattr(self.repo, "index_stamp") else None
        frequency_key = (stamp, module, drafts, exam_year, region_code, variant,
                         strategy_id) if stamp and stamp[1] else None
        if frequency_key is not None and frequency_key in self._frequency_cache:
            return copy.deepcopy(self._frequency_cache[frequency_key])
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

        papers = []
        for paper in self.repo.search("paper", "", None, drafts=drafts, limit=-1):
            if exam_year is not None and paper.get("exam_year") != exam_year:
                continue
            if region_code and paper.get("region_code") != region_code:
                continue
            if variant and paper.get("variant_normalized") != variant:
                continue
            papers.append((paper, self.repo.paper_slots(
                paper["id"], drafts=drafts, limit=None)["slots"]))
        # One batched strategy query for every distinct in-scope question
        # instead of a connection per question.
        strategy_rows = {}
        if hasattr(self.repo, "question_strategies_many"):
            wanted = {slot["question"]["id"] for _, slots_ in papers for slot in slots_
                      if slot.get("question")
                      and (not module or slot["question"].get("module") == module)}
            strategy_rows = self.repo.question_strategies_many(wanted, drafts=drafts)
        for paper, paper_slots in papers:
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
                    strategy_cache[cache_key] = self._verified_strategies(
                        question, drafts=drafts,
                        rows=strategy_rows.get(question["id"]))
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
        result = {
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
        if frequency_key is not None:
            self._frequency_cache = {frequency_key: copy.deepcopy(result)}
        return result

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


    # ---------- S3 个人五问：证据不足一律待评估 ----------

    def five_questions(self, *, module=None, drafts=False):
        """Personal capability five questions, each judged on its own evidence.

        认得出 / 漏条件 / 选法 / 时间 / 未见. Every question carries its own
        sample and denominator; below MIN_SAMPLE (or with no identifiable
        records) the status is 待评估 and no rate/conclusion is invented.
        Rates describe recorded behaviour only, never mastery or speed rank.
        """
        def keep(status):
            return drafts or status == "published"

        with self.training._connection() as conn:
            rec = [dict(r) for r in conn.execute("SELECT * FROM recognition_events")]
            sel_cols = {r[1] for r in conn.execute("PRAGMA table_info(selection_sessions)")}
            sel = [dict(r) for r in conn.execute("SELECT * FROM selection_sessions")]
            short = [dict(r) for r in conn.execute(
                "SELECT * FROM short_practice_sessions WHERE stage IN ('submitted','revealed')")]
            attempts = [dict(r) for r in conn.execute(
                "SELECT a.*,c.hint_count,c.independent_answer FROM attempts a "
                "LEFT JOIN attempt_context c ON c.attempt_id=a.id "
                "WHERE a.submitted_at IS NOT NULL")]
            cohort_cols = {r[1] for r in conn.execute("PRAGMA table_info(assessment_cohorts)")}
            cohorts = [dict(r) for r in conn.execute("SELECT * FROM assessment_cohorts")] \
                if cohort_cols else []
        if module:
            rec = [r for r in rec if r["module"] == module]
            sel = [r for r in sel if r["module"] == module]
            short = [r for r in short if r["module"] == module]
            attempts = [r for r in attempts
                        if json.loads(r["snapshot"]).get("module") == module]
            cohorts = [r for r in cohorts if r.get("module") in (None, module)]
        rec = [r for r in rec if keep(r["source_status"])]
        # Selection/short rows carry no source status; drafts gate applies to
        # recognition/attempts only, stated in each evidence note.
        attempts = [r for r in attempts if keep(json.loads(r["snapshot"]).get("status"))]

        def item(key, question, total, evidence, conclusion):
            sufficient = total >= MIN_SAMPLE
            return {"key": key, "question": question,
                    "status": "可评估" if sufficient else "待评估",
                    "sample": _sample(total), "evidence": evidence,
                    "conclusion": conclusion if sufficient else None}

        def first_per_question(rows):
            seen, result = set(), []
            for row in rows:
                if row["question_id"] in seen:
                    continue
                seen.add(row["question_id"])
                result.append(row)
            return result

        # Q1 认得出：独立题（族）数判可评估，同题重复事件只作旁证。
        rec_first = first_per_question(rec)
        q1_total = len(rec_first)
        q1_correct = sum(int(r["correct"]) for r in rec_first)
        q1 = item("recognition", "能否认出这类题？", q1_total,
                  {"events": len(rec), "event_correct": sum(int(r["correct"]) for r in rec),
                   "distinct_questions": q1_total, "correct": q1_correct,
                   "accuracy": _rate(q1_correct, q1_total) if q1_total >= MIN_SAMPLE else None},
                  f"辨型 {q1_correct}/{q1_total} 独立题认对（重复事件不增样本，不等于掌握）")

        # Q2 漏条件：短练按独立题计；选法被拒单列，不直接记漏核。
        cond = first_per_question([r for r in short
                                   if r["kind"] in ("conditions", "reject_misuse")
                                   and r["correct"] is not None])
        rejected_sel = [r for r in sel if r["selection_status"] == "rejected"
                        and r["selection_correct"] == 0]
        judged_sel = [r for r in sel
                      if (r["selection_status"] == "accepted" and r["selection_correct"] == 1)
                      or (r["selection_status"] == "rejected" and r["selection_correct"] == 0)]
        conflict_sel = [r for r in sel if r["selection_correct"] is not None
                        and r not in judged_sel]
        q2_total = len(cond)
        q2_correct = sum(int(r["correct"]) for r in cond)
        q2 = item("conditions", "是否漏核必要条件？", q2_total,
                  {"short_drills": q2_total, "short_correct": q2_correct,
                   "short_accuracy": _rate(q2_correct, q2_total) if q2_total >= MIN_SAMPLE else None,
                   "selection_rejected": len(rejected_sel),
                   "selection_judged": len(judged_sel),
                   "selection_conflicts": len(conflict_sel)},
                  f"核条件/拒误用短练 {q2_correct}/{q2_total} 独立题对；"
                  f"选法被核不适用 {len(rejected_sel)}/{len(judged_sel)}（不直接记漏核）")

        # Q3 选法：状态与判定自洽才入分母；矛盾/未核/争议单列不判错。
        q3_total = len(judged_sel)
        q3_correct = sum(int(r["selection_correct"]) for r in judged_sel)
        switched = [r for r in sel if r["initial_strategy_id"] and r["actual_strategy_id"]
                    and r["initial_strategy_id"] != r["actual_strategy_id"]]
        q3 = item("selection", "选法是否合理？", q3_total,
                  {"judged": q3_total, "accepted": q3_correct,
                   "accepted_rate": _rate(q3_correct, q3_total) if q3_total >= MIN_SAMPLE else None,
                   "unverified": sum(1 for r in sel if r["selection_status"] == "unverified"),
                   "conflicts": len(conflict_sel),
                   "switched": len(switched)},
                  f"已核选法 {q3_correct}/{q3_total} 适用（未核/矛盾不判错，不排个人快慢）")

        # Q4 时间：样本=三阶段齐全的可比会话，阶段观测数不相加冒充样本。
        rec_by_id = {r["id"]: r for r in rec}
        attempt_by_id = {r["id"]: r for r in attempts}
        complete_timing = []
        for r in sel:
            event = rec_by_id.get(r.get("recognition_event_id"))
            attempt = attempt_by_id.get(r.get("attempt_id"))
            if (event and event["active_ms"] is not None
                    and r.get("selection_active_ms") is not None
                    and attempt and attempt["active_ms"] is not None):
                complete_timing.append((event["active_ms"], r["selection_active_ms"],
                                        attempt["active_ms"]))
        stages = {}
        for index, name in enumerate(("recognition", "selection", "solving")):
            stages[name] = _timing([row[index] for row in complete_timing])
            stages[name]["observed"] = sum(
                1 for r in (rec if name == "recognition" else sel if name == "selection"
                            else attempts)
                if (r.get("active_ms") if name != "selection"
                    else r.get("selection_active_ms")) is not None)
        q4_total = len(complete_timing)
        slowest = max((v["median_ms"] or 0, k) for k, v in stages.items())[1] if q4_total else None
        q4 = item("timing", "时间主要耗在哪一环？", q4_total,
                  {"stages": stages, "complete_sessions": q4_total,
                   "slowest_stage_by_median": slowest if q4_total >= MIN_SAMPLE else None,
                   "paused_ms_total": sum(r["paused_ms"] or 0 for r in rec + attempts),
                   "note": "样本为三阶段齐全会话；仅 active 分列，旧记录 NULL 为未知，不填零"},
                  f"中位耗时最长环节：{slowest}（暂停已分列，不计入有效）")

        # Q5 未见：提示后提交不入独立分母；未完成保留冻结分母、不记错。
        unseen = [r for r in sel if r.get("unseen") == 1] if "unseen" in sel_cols else []
        submitted = [r for r in unseen if r["answer_correct"] is not None]
        independent = [r for r in submitted if not r.get("hinted")]
        hinted_submitted = [r for r in submitted if r.get("hinted")]
        unfinished = [r for r in unseen if r.get("outcome") in ("skipped", "exited")]
        complete_success = [r for r in independent if r["answer_correct"] == 1
                            and r.get("recognition_correct") == 1
                            and r.get("selection_correct") == 1
                            and r.get("selection_status") == "accepted"]
        eligible_total = sum(int(r["eligible_total"]) for r in cohorts) if cohorts else None
        q5_total = len(independent)
        q5_correct = sum(int(r["answer_correct"]) for r in independent)
        q5 = item("unseen", "换一道陌生题还能否做对？", q5_total,
                  {"eligible_total": eligible_total,
                   "unseen_sessions": len(unseen),
                   "final_submitted": len(submitted),
                   "final_correct": sum(int(r["answer_correct"]) for r in submitted),
                   "independent_submitted": q5_total,
                   "independent_correct": q5_correct,
                   "accuracy": _rate(q5_correct, q5_total) if q5_total >= MIN_SAMPLE else None,
                   "complete_independent_success": len(complete_success),
                   "complete_rate": (_rate(len(complete_success), eligible_total)
                                     if eligible_total and eligible_total >= MIN_SAMPLE else None),
                   "hinted_submitted": len(hinted_submitted),
                   "unfinished": len(unfinished),
                   "skipped": sum(1 for r in unfinished if r.get("outcome") == "skipped"),
                   "exited": sum(1 for r in unfinished if r.get("outcome") == "exited"),
                   # legacy key kept for existing readers; now independent-only
                   "unseen_completed": q5_total, "correct": q5_correct,
                   "legacy_unknown_sessions": sum(1 for r in sel if r.get("unseen") is None)},
                  f"未见独立求解 {q5_correct}/{q5_total} 答对；"
                  f"完整独立成功 {len(complete_success)}/{eligible_total if eligible_total is not None else '未知分母'}"
                  "（提示/未完成分列）")

        items = [q1, q2, q3, q4, q5]
        return {"items": items,
                "assessable": sum(1 for i in items if i["status"] == "可评估"),
                "pending": sum(1 for i in items if i["status"] == "待评估"),
                "filters": dict(module=module, drafts=drafts),
                "note": "每问独立样本与分母；不足待评估，不用全部正确率代替模型掌握，不宣称个人最快。"}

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
