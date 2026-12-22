import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from engineering.checks import MATRIX, check_architecture, run_matrix

ROOT = Path(__file__).resolve().parents[2]


class MatrixTests(unittest.TestCase):
    def test_all_ten_scenarios_mapped_to_existing_tests(self):
        self.assertEqual([f"XC-H{i:02d}" for i in range(1, 11)],
                         list(MATRIX))
        for code, (_title, modules) in MATRIX.items():
            self.assertTrue(modules, code)
            for module in modules:
                path = ROOT / (module.replace(".", "/") + ".py")
                self.assertTrue(path.is_file(), f"{code} {module}")

    def test_matrix_reports_fail_and_pass(self):
        calls = []

        def runner(command, **_kw):
            calls.append(command)
            return SimpleNamespace(returncode=1 if len(calls) == 1 else 0)

        self.assertEqual(1, run_matrix(ROOT, runner=runner,
                                       only={"XC-H01", "XC-H02"}))
        self.assertEqual(0, run_matrix(
            ROOT, runner=lambda *a, **k: SimpleNamespace(returncode=0),
            only={"XC-H01"}))


class ArchitectureTests(unittest.TestCase):
    def _tree(self, files):
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        (root / "engineering").mkdir()
        for rel, body in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        self.addCleanup(tmp.cleanup)
        return root

    def test_service_qt_and_cycle_and_engineering_import_fail(self):
        root = self._tree({
            "xc/__init__.py": "",
            "xc/training.py": "from PySide6.QtWidgets import QWidget\n",
            "xc/a.py": "import xc.b\n", "xc/b.py": "import xc.a\n",
            "engineering/bad.py": "import xc.training\n"})
        self.assertEqual(1, check_architecture(root))

    def test_clean_tree_passes_and_repo_passes(self):
        root = self._tree({"xc/__init__.py": "",
                           "xc/training.py": "import json\n"})
        self.assertEqual(0, check_architecture(root))
        self.assertEqual(0, check_architecture(ROOT))


if __name__ == "__main__":
    unittest.main()
