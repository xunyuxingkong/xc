import unittest
from pathlib import Path
from engineering.acceptance import parse_checklist, render_record, verify_record, checklist_items
ROOT=Path(__file__).resolve().parents[2]
class AcceptanceTests(unittest.TestCase):
    def test_real_checklist(self):
        items=checklist_items(ROOT); self.assertGreaterEqual(len(items),20)
        self.assertEqual(len(items),len({i for i,_ in items}))
    def test_template_all_not_run_verifies(self):
        items=[("WIN-QT-01","冷启动"),("WIN-XJ-01","打开")]
        ok,problems,counts=verify_record(render_record(items,"abc","2026-12-22"),items)
        self.assertTrue(ok,problems); self.assertEqual(counts["NOT_RUN"],2)
    def test_conclusion_mismatch_and_missing(self):
        items=[("WIN-QT-01","冷启动")]
        text=render_record(items,"abc","2026-12-22").replace("结论：NOT_RUN","结论：PASS")
        ok,problems,_=verify_record(text,items); self.assertFalse(ok)
        ok,problems,_=verify_record("结论：PASS",items); self.assertFalse(ok)
if __name__=="__main__": unittest.main()
