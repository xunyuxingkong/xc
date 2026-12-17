"""A-N05: verify the real learning chain on an isolated imported data root.

Read-only against the data root (index is built in a separate user DB path).
Outputs structural facts only: counts, IDs, flags, revisions. Never prints
question stems, options, answers or analysis bodies, so private content stays
out of public logs and reports.

Usage:
    python scripts/verify_learning_chain.py --root <isolated-root> \
        --user-db <writable-user.sqlite3> [--json] [--expect-analysis 18]

Exit 0 when every check passes, 1 otherwise.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from xc.exams import ExamService  # noqa: E402
from xc.learning.analytics import LearningAnalytics  # noqa: E402
from xc.learning.method_practice import MethodPracticeService, hint_levels  # noqa: E402
from xc.learning.recognition import RecognitionService  # noqa: E402
from xc.repository import Repository  # noqa: E402
from xc.training import TrainingService  # noqa: E402

MODULES = ("quantitative", "verbal_reasoning", "logical_reasoning",
           "general_knowledge", "political_theory", "data_analysis")


class Check:
    def __init__(self):
        self.rows = []

    def ok(self, name, detail=None):
        self.rows.append({"check": name, "status": "PASS", "detail": detail or {}})

    def fail(self, name, reason, detail=None):
        self.rows.append({"check": name, "status": "FAIL", "reason": reason,
                          "detail": detail or {}})

    def require(self, name, condition, reason, detail=None):
        (self.ok(name, detail) if condition else self.fail(name, reason, detail))
        return bool(condition)

    @property
    def passed(self):
        return all(row["status"] == "PASS" for row in self.rows)


def verify(root, user_db, expect_analysis, expect_strategy, min_strategy_modules):
    check = Check()
    repo = Repository(root, user_db)
    status = repo.refresh()
    if not check.require("index_refresh", status.updated, "索引刷新失败",
                         {"errors": list(status.errors)[:5], "revision": status.revision}):
        return check
    training = TrainingService(user_db)

    # ---- 1. Paper / Occurrence / Question three-layer relations ----
    papers = repo.search("paper", drafts=True, limit=-1)
    check.ok("paper_count", {"count": len(papers), "ids": [p["id"] for p in papers]})
    complete = [p for p in papers if p.get("completeness") == "complete"]
    partial = [p for p in papers if p.get("completeness") == "partial"]
    # partial 卷可为零：全部真题卷 complete 时（如 2012 全卷 + 四川补齐后）
    # 不存在 partial 样本，只要求 complete 样本存在并记录实际 split。
    check.require("paper_completeness_split", bool(complete),
                  "缺少 complete 卷样本",
                  {"complete": [p["id"] for p in complete],
                   "partial": [p["id"] for p in partial]})

    slot_totals = {}
    option_order_ok = True
    for paper in papers:
        pid = paper["id"]
        page = repo.paper_slots(pid, drafts=True, limit=None)
        slots = page["slots"]
        slot_totals[pid] = {"total": page.get("total"), "records": len(slots),
                            "missing": sum(1 for s in slots if s["slot"].get("completeness") == "missing"),
                            "no_question": sum(1 for s in slots if not s.get("question"))}
        for item in slots:
            q = item.get("question")
            if not q:
                continue
            # option keys must be a stable bijection and answer must reference them
            keys = [opt["key"] for opt in q.get("options", [])]
            if len(keys) != len(set(keys)):
                option_order_ok = False
            answer = q.get("correct_answer")
            if answer is not None:
                values = answer if isinstance(answer, list) else [answer]
                if any(v not in keys for v in values):
                    option_order_ok = False
    check.ok("paper_slot_totals", slot_totals)
    check.require("option_key_order_and_answer", option_order_ok,
                  "选项键重复或答案不在选项键集合内")

    questions = repo.search("question", drafts=True, limit=-1)
    occurrences = repo.search("occurrence", drafts=True, limit=-1)
    check.require("three_layer_counts",
                  len(questions) >= 233 and len(occurrences) >= 233,
                  "规范题或题位数量不足",
                  {"questions": len(questions), "occurrences": len(occurrences)})

    # ---- 2. Multi-directional knowledge/analysis/strategy/variation links ----
    analyses = repo.search("analysis", drafts=True, limit=-1)
    strategies = repo.search("strategy", drafts=True, limit=-1)
    variations = repo.search("variation", drafts=True, limit=-1)
    links = repo.search("strategy_link", drafts=True, limit=-1)
    check.require("analysis_count", len(analyses) >= expect_analysis,
                  f"解析数量少于预期 {expect_analysis}",
                  {"count": len(analyses), "expect": expect_analysis})
    check.require("strategy_chain_counts",
                  len(strategies) >= expect_strategy and len(variations) >= expect_strategy
                  and len(links) >= expect_strategy,
                  "策略/变式/关联数量不足",
                  {"strategy": len(strategies), "variation": len(variations),
                   "link": len(links), "expect": expect_strategy})

    origins = {}
    missing_source = []
    for analysis in analyses:
        origin = analysis.get("origin")
        origins[origin] = origins.get(origin, 0) + 1
        # third-party analysis must carry a source reference
        if origin == "source_analysis" and not analysis.get("source_ref"):
            missing_source.append(analysis["id"])
    check.require("source_analysis_has_ref", not missing_source,
                  "第三方解析缺少来源", {"origins": origins, "missing": missing_source[:5]})

    # every strategy must be reachable from a question via a verified applicable link
    linked_strategy_ids = {link["strategy_id"] for link in links
                           if link.get("verification") == "verified"
                           and link.get("applicability") == "applicable"}
    check.require("verified_applicable_links", len(linked_strategy_ids) >= expect_strategy,
                  "经过验证且可用的策略关联不足",
                  {"count": len(linked_strategy_ids), "expect": expect_strategy})

    # variation membership: each group has an original member
    variation_ok = all(
        any(member.get("relation") == "original" for member in v.get("members", []))
        for v in variations)
    check.require("variation_has_original", variation_ok,
                  "变式组缺少原始成员", {"count": len(variations)})

    # ---- 3. Recognition practice on real questions ----
    # No active exam yet -> all questions are practiceable.
    exam = ExamService(training, repo)
    can_practice = lambda qid: not exam.active_question(qid)
    recognition_attempted = []
    for module in MODULES:
        service = RecognitionService(repo, training, can_practice)
        prompt = service.next_prompt(module, drafts=True)
        if prompt is None:
            check.fail(f"recognition_prompt[{module}]", "无可用辨型题")
            continue
        # Submit index 0; this check asserts the event is recorded and the
        # six-module chain runs, not that a particular candidate is correct.
        try:
            result = service.submit(0, "", module=module, drafts=True)
        except ValueError as error:
            check.fail(f"recognition_submit[{module}]", str(error))
            continue
        recognition_attempted.append({"module": module, "event": result.get("id") or result.get("event_id")})
    check.require("recognition_six_modules", len(recognition_attempted) == len(MODULES),
                  "辨型六模块未全部跑通", {"attempted": recognition_attempted})

    # ---- 4. Method (same-strategy) practice on real verified links ----
    method = MethodPracticeService(repo, training, can_practice)
    module_strategies = {}
    for module in MODULES:
        rows = method.strategies(module, drafts=True)
        module_strategies[module] = len(rows)
    modules_with_strategy = sum(1 for count in module_strategies.values() if count > 0)
    check.require("method_strategies_by_module",
                  modules_with_strategy >= min_strategy_modules,
                  "有可用同法策略的模块数不足",
                  {"counts": module_strategies, "with_strategy": modules_with_strategy,
                   "min": min_strategy_modules})

    method_flow = []
    for strategy in strategies[:expect_strategy]:
        sid = strategy["id"]
        try:
            # next_question sets pending only when a verified, applicable,
            # revision-matched link exists; returns the redacted prompt.
            prompt = method.next_question(sid, drafts=True)
            if prompt is None:
                check.fail(f"method_next_question[{sid}]", "无可抽题")
                continue
            attempt_id = method.begin(sid, drafts=True)
            # Reveal one real hint level if this strategy has any.
            levels = hint_levels(strategy)
            if levels:
                method.reveal_hint(attempt_id, levels[0]["level"], drafts=True)
            # Submit a synthetic answer so result() exposes solutions/variations.
            training.save_answer(attempt_id, "A", 1000)
            training.submit(attempt_id)
            result = method.result(attempt_id, drafts=True)
            if not result:
                check.fail(f"method_flow[{sid}]", "result 为空")
                continue
            method_flow.append({"strategy": sid, "attempt": attempt_id[:8],
                                "solutions": len(result.get("solutions", [])),
                                "has_variations": bool(result.get("variations"))})
        except ValueError as error:
            check.fail(f"method_flow[{sid}]", str(error))
    check.require("method_practice_flow", len(method_flow) >= expect_strategy,
                  "同法练习未跑通预期条数的策略",
                  {"flow": method_flow, "expect": expect_strategy})

    # ---- 5. Exam answer isolation ----
    if not complete:
        check.fail("exam_answer_isolation", "没有 complete 卷可开模考")
    else:
        pid = complete[0]["id"]
        try:
            session = exam.start(pid, drafts=True)
        except ValueError as error:
            check.fail("exam_answer_isolation", f"模考启动失败：{error}")
        else:
            state0 = exam.state(session)
            qids = [item["id"] for item in state0["questions"]]
            # answers must not be exposed before submission
            leaked = any("answer" in q or "correct_answer" in q for q in state0["questions"])
            check.require("exam_answers_hidden_before_submit", not leaked,
                          "未交卷时题面泄露答案")
            # answer one question, verify frozen snapshot survives data-root reindex
            exam.save(session, qids[0], ["A"])
            saved = exam.state(session)["answers"]
            check.require("exam_save_answer", qids[0] in saved,
                          "模考作答未保存", {"saved": len(saved)})
            repo.refresh(full=True)
            state1 = exam.state(session)
            check.require("exam_snapshot_frozen",
                          [q["id"] for q in state1["questions"]] == qids,
                          "题库重建后模考快照题目变化")
            exam.state(session, submit=True)
            final = exam.state(session)
            check.require("exam_results_after_submit",
                          final["submitted"] and bool(final["results"]),
                          "交卷后未产生结果")
            check.ok("exam_ids", {"paper": pid, "session_prefix": session[:8],
                                  "question_count": len(qids)})

    # ---- 6. Wrong-question review loop and statistics ----
    wrong_ids = training.wrong_question_ids()
    review_items = training.review_items(drafts=True)
    check.ok("wrong_question_review", {"wrong": len(wrong_ids),
                                       "review_items": len(review_items)})
    if recognition_attempted:
        # recognition events live in their own table, not training.history()
        with training._connection() as conn:
            event_count = conn.execute("SELECT COUNT(*) FROM recognition_events").fetchone()[0]
        check.require("recognition_events_recorded",
                      event_count >= len(recognition_attempted),
                      "辨型事件未写入学习记录",
                      {"events": event_count, "expected": len(recognition_attempted)})

    stats = training.statistics(drafts=True)
    knowledge = training.knowledge_statistics(drafts=True)
    analytics = LearningAnalytics(repo, training)
    answer_stats = analytics.answer_stats(drafts=True)
    exam_frequency = analytics.exam_frequency(drafts=True)
    method_mastery = analytics.method_mastery(drafts=True)
    check.ok("statistics", {
        "statistics": list(stats.keys())[:8] if isinstance(stats, dict) else type(stats).__name__,
        "knowledge": list(knowledge.keys())[:8] if isinstance(knowledge, dict) else type(knowledge).__name__,
        "answer_stats": len(answer_stats) if hasattr(answer_stats, "__len__") else None,
        "exam_frequency": len(exam_frequency) if hasattr(exam_frequency, "__len__") else None,
        "method_mastery": len(method_mastery) if hasattr(method_mastery, "__len__") else None,
    })
    check.require("statistics_available",
                  stats is not None and knowledge is not None and exam_frequency is not None,
                  "统计接口返回空")

    return check


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, help="isolated imported data root")
    parser.add_argument("--user-db", required=True,
                        help="writable user DB path (must NOT be under the data root)")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--expect-analysis", type=int, default=18)
    parser.add_argument("--expect-strategy", type=int, default=6,
                        help="expected number of strategy/variation/link records")
    parser.add_argument("--min-strategy-modules", type=int, default=6,
                        help="minimum number of modules with an available strategy")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    user_db = Path(args.user_db).resolve()
    if not root.is_dir():
        print(f"data root does not exist: {root}", file=sys.stderr)
        return 2
    if root in user_db.parents:
        print("user DB must be outside the data root", file=sys.stderr)
        return 2

    result = verify(root, user_db, args.expect_analysis, args.expect_strategy,
                    args.min_strategy_modules)
    payload = {"root": str(root), "passed": result.passed,
               "checks": result.rows,
               "summary": {"pass": sum(r["status"] == "PASS" for r in result.rows),
                           "fail": sum(r["status"] == "FAIL" for r in result.rows)}}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for row in result.rows:
            print(f"[{row['status']}] {row['check']}" +
                  (f" - {row['reason']}" if row["status"] == "FAIL" else ""))
        print(f"\n{result.passed}: pass={payload['summary']['pass']} fail={payload['summary']['fail']}")
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
