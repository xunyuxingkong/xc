"""engineering.cli minimal entry: orchestration + exit codes only."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from engineering import cli


class FakeRunner:
    def __init__(self, codes):
        self.codes = list(codes)
        self.calls = []

    def __call__(self, command, cwd=None, env=None):
        self.calls.append((command, cwd, env))
        return subprocess.CompletedProcess(command, self.codes.pop(0))


class CheckQuickTests(unittest.TestCase):
    def test_runs_validate_then_contract_and_passes(self):
        runner = FakeRunner([0, 0])
        self.assertEqual(cli.check_quick(cli.ROOT, runner=runner), 0)
        scripts = [Path(call[0][1]).name for call in runner.calls]
        self.assertEqual(scripts, ["validate.py", "contract_package.py"])
        self.assertIn("verify", runner.calls[1][0])
        self.assertTrue(all(call[2]["PYTHONUTF8"] == "1" for call in runner.calls))

    def test_any_failure_returns_one_and_still_runs_rest(self):
        runner = FakeRunner([1, 0])
        self.assertEqual(cli.check_quick(cli.ROOT, runner=runner), 1)
        self.assertEqual(len(runner.calls), 2)

    def test_missing_entry_fails_without_traceback(self):
        with tempfile.TemporaryDirectory() as folder:
            runner = FakeRunner([])
            self.assertEqual(cli.check_quick(Path(folder), runner=runner), 1)
            self.assertEqual(runner.calls, [])


class DoctorTests(unittest.TestCase):
    def test_current_repo_passes(self):
        self.assertEqual(cli.doctor(cli.ROOT), 0)

    def test_missing_root_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(cli.doctor(Path(folder)), 1)

    def test_optional_missing_warns_and_strict_fails(self):
        # xournalpp absent + PYTHONUTF8 forced: WARN only, strict -> 1.
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"PYTHONUTF8": "1"}):
            self.assertEqual(cli.doctor(cli.ROOT, which=lambda _: None), 0)
            self.assertEqual(
                cli.doctor(cli.ROOT, strict=True, which=lambda _: None), 1)

    def test_required_dependency_missing_fails(self):
        def broken(name):
            raise ImportError(name)
        self.assertEqual(cli.doctor(cli.ROOT, import_module=broken), 1)

    def test_usage_error_exit_code_two(self):
        with self.assertRaises(SystemExit) as caught:
            cli.main(["check", "bogus"])
        self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
