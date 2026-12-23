import json
import tempfile
import unittest
from pathlib import Path

from engineering.publication import check_family, load_spec, render, run

ROOT = Path(__file__).resolve().parents[2]


def make_root(base, questions=("Q1", "Q2"), retained=("Q3",),
              analyses=True, links=True, leak=False):
    root = Path(base)
    (root / "questions" / "analyses").mkdir(parents=True)
    (root / "questions" / "strategy_links").mkdir(parents=True)
    (root / "questions" / "imported").mkdir(parents=True)
    (root / "knowledge" / "learning" / "strategies").mkdir(parents=True)
    rows = [{"id": q, "module": "verbal", "status": "draft"}
            for q in list(questions) + list(retained)]
    (root / "questions" / "imported" / "p.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    if analyses:
        arows = [{"id": f"A-{q}-{k}", "question_id": q,
                  "solution_key": k, "status": "draft"}
                 for q in questions
                 for k in ("SOL-SRC", "SOL-STD", "SOL-FAST")]
        if leak:
            arows.append({"id": "A-Q3", "question_id": "Q3",
                          "solution_key": "SOL-SRC", "status": "draft"})
        (root / "questions" / "analyses" / "a.jsonl").write_text(
            "\n".join(json.dumps(r) for r in arows), encoding="utf-8")
    if links:
        lrows = [
            {"id": "L1", "question_id": "Q1", "strategy_id": "STR-X",
             "role": "preferred", "applicability": "applicable"},
            {"id": "L2", "question_id": "Q2", "strategy_id": "STR-X",
             "role": "rejected", "applicability": "inapplicable"}]
        (root / "questions" / "strategy_links" / "l.jsonl").write_text(
            "\n".join(json.dumps(r) for r in lrows), encoding="utf-8")
    (root / "knowledge" / "learning" / "strategies" / "STR-X.yaml") \
        .write_text("id: STR-X\nstatus: draft\n", encoding="utf-8")
    return root


def spec(retained=("Q3",)):
    return {"family_id": "T", "title": "测试族",
            "question_ids": ["Q1", "Q2"], "retained_ids": list(retained),
            "strategy_ids": ["STR-X"],
            "expected": {"questions": 3, "retained": 1,
                         "solution_keys": ["SOL-SRC", "SOL-STD", "SOL-FAST"],
                         "min_preferred": 1, "min_rejected": 1}}


class PublicationTests(unittest.TestCase):
    def test_machine_items_pass_human_not_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            overall, items = check_family(spec(), make_root(tmp))
            by_id = {i["id"]: i["status"] for i in items}
            self.assertEqual(overall, "NOT_RUN")  # 人工审核恒 NOT_RUN
            self.assertEqual(by_id["human_review_and_authorization"],
                             "NOT_RUN")
            for item_id, status in by_id.items():
                if item_id != "human_review_and_authorization":
                    self.assertEqual(status, "PASS", item_id)

    def test_missing_analyses_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            overall, items = check_family(
                spec(), make_root(tmp, analyses=False))
            self.assertEqual(overall, "FAIL")
            self.assertIn("analyses_complete",
                          [i["id"] for i in items if i["status"] == "FAIL"])

    def test_retained_leak_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            overall, items = check_family(
                spec(), make_root(tmp, leak=True))
            self.assertEqual(overall, "FAIL")
            self.assertEqual(
                {i["id"]: i["status"] for i in items}["retained_sealed"],
                "FAIL")

    def test_post_publication_retained_analyses_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            path = root / "questions" / "analyses" / "a.jsonl"
            rows = [json.loads(x) for x in
                    path.read_text(encoding="utf-8").splitlines()]
            rows += [{"id": f"A-Q3-{k}", "question_id": "Q3",
                      "solution_key": k, "status": "published"}
                     for k in ("SOL-SRC", "SOL-STD", "SOL-FAST")]
            path.write_text("\n".join(json.dumps(r) for r in rows),
                            encoding="utf-8")
            _, items = check_family(spec(), root, post_publication=True)
            by_id = {i["id"]: i["status"] for i in items}
            self.assertEqual(by_id["retained_sealed"], "PASS")
            self.assertEqual(by_id["analyses_complete"], "PASS")
            # 发布前模式同一数据仍判密封 FAIL
            _, items = check_family(spec(), root)
            self.assertEqual({i["id"]: i["status"] for i in items}
                             ["retained_sealed"], "FAIL")

    def test_sealed_retained_ids_not_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            overall, items = check_family(
                spec(retained=()), make_root(tmp))
            by_id = {i["id"]: i["status"] for i in items}
            self.assertEqual(by_id["retained_sealed"], "NOT_RUN")
            self.assertEqual(by_id["questions_present"], "NOT_RUN")
            self.assertNotEqual(overall, "PASS")

    def test_missing_root_not_run_no_crash(self):
        overall, items = check_family(spec(), "/nonexistent-root")
        self.assertEqual(overall, "NOT_RUN")
        self.assertTrue(all(i["status"] in ("PASS", "NOT_RUN")
                            for i in items))

    def test_vr_sen_spec_loads_and_renders(self):
        loaded = load_spec(ROOT / "engineering" / "families" / "vr-sen.json")
        self.assertEqual(len(loaded["question_ids"]), 15)
        self.assertEqual(loaded["expected"]["questions"], 18)
        self.assertEqual(loaded["expected"]["retained"], 3)
        overall, items = check_family(loaded, "/nonexistent-root")
        text = render(loaded, "/nonexistent-root", overall, items)
        self.assertIn("VR-SEN-CHENGSHANGQIXIA", text)
        self.assertIn("NOT_RUN", text)

    def test_analogy_collocation_specs_load(self):
        cases = (("lr-analogy.json", 9, 12, 5, 4),
                 ("vr-collocation.json", 10, 13, 4, 6))
        for name, n_ids, n_questions, min_pref, min_rej in cases:
            loaded = load_spec(ROOT / "engineering" / "families" / name)
            self.assertEqual(len(loaded["question_ids"]), n_ids, name)
            self.assertEqual(len(set(loaded["question_ids"])), n_ids, name)
            self.assertEqual(loaded["retained_ids"], [], name)  # 保留密封
            self.assertEqual(loaded["expected"]["questions"], n_questions)
            self.assertEqual(loaded["expected"]["retained"], 3)
            self.assertEqual(loaded["expected"]["min_preferred"], min_pref)
            self.assertEqual(loaded["expected"]["min_rejected"], min_rej)
            overall, items = check_family(loaded, "/nonexistent-root")
            by_id = {i["id"]: i["status"] for i in items}
            self.assertEqual(by_id["spec_complete"], "PASS", name)
            self.assertEqual(overall, "NOT_RUN", name)

    def test_run_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            spec_path = Path(tmp) / "spec.json"
            spec_path.write_text(json.dumps(spec()), encoding="utf-8")
            self.assertEqual(run(spec_path, root), 3)  # 人工项 NOT_RUN
            self.assertEqual(run(spec_path, "/nonexistent-root"), 3)


if __name__ == "__main__":
    unittest.main()
