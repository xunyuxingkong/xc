import json, unittest
from pathlib import Path
from engineering.results import make_result, dump, validate_result
class ResultsTests(unittest.TestCase):
    def test_pass_fail_notrun(self):
        r=make_result("matrix",[{"id":"XC-H01","status":"PASS"},{"id":"XC-H02","status":"FAIL","detail":"x"}])
        self.assertEqual(r["status"],"FAIL"); self.assertEqual(r["summary"]["pass"],1)
        validate_result(json.loads(dump(r)))
    def test_bad_status(self):
        with self.assertRaises(ValueError): make_result("x",[{"id":"a","status":"OK"}])
    def test_baseline_file(self):
        b=json.loads(Path("engineering/baselines/quality.json").read_text(encoding="utf-8"))
        self.assertEqual(b["matrix_scenarios_pass"],10)
if __name__=="__main__": unittest.main()
