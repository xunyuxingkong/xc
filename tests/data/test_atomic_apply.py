"""Do not erase concurrent edits when a multi-file update fails."""
import tempfile
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import migrate_v1_to_v2
from xc.file_transactions import inspect, pending, rollback, transaction_lock


class ApplyRollbackTests(unittest.TestCase):
    def crash_during_second_write(self, root):
        code = '''
import os, sys
from pathlib import Path
from scripts import migrate_v1_to_v2 as migration
root = Path(sys.argv[1])
real = migration.replace
def interrupted(path, data):
    if path == root / 'questions/b':
        os._exit(37)
    real(path, data)
migration.replace = interrupted
migration.apply(root, {'knowledge/a': b'new-a', 'questions/b': b'new-b'},
                {'knowledge/a': b'original-a', 'questions/b': b'original-b'})
'''
        return subprocess.run([sys.executable, '-c', code, str(root)], cwd=Path(__file__).resolve().parents[2],
                              env=dict(os.environ, PYTHONUTF8='1'), capture_output=True).returncode

    def test_ordinary_failure_restores_earlier_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'knowledge').mkdir()
            (root / 'questions').mkdir()
            first, second = root / 'knowledge/a', root / 'questions/b'
            first.write_bytes(b'original-a')
            second.write_bytes(b'external-b')
            changes = {'knowledge/a': b'new-a', 'questions/b': b'new-b'}
            originals = {'knowledge/a': b'original-a', 'questions/b': b'original-b'}
            with self.assertRaisesRegex(ValueError, '文件已变更'):
                migrate_v1_to_v2.apply(root, changes, originals)
            self.assertEqual(first.read_bytes(), b'original-a')
            self.assertEqual(second.read_bytes(), b'external-b')

    def test_rollback_does_not_overwrite_a_concurrent_edit(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'knowledge').mkdir()
            (root / 'questions').mkdir()
            first, second = root / 'knowledge/a', root / 'questions/b'
            first.write_bytes(b'original-a')
            second.write_bytes(b'original-b')
            changes = {'knowledge/a': b'new-a', 'questions/b': b'new-b'}
            originals = {'knowledge/a': b'original-a', 'questions/b': b'original-b'}
            replace = migrate_v1_to_v2.replace

            def external_edit(path, content):
                replace(path, content)
                if path == first and content == b'new-a':
                    first.write_bytes(b'user-a')
                    second.write_bytes(b'user-b')

            with patch.object(migrate_v1_to_v2, 'replace', side_effect=external_edit):
                with self.assertRaisesRegex(RuntimeError, '人工核对'):
                    migrate_v1_to_v2.apply(root, changes, originals)
            self.assertEqual(first.read_bytes(), b'user-a')
            self.assertEqual(second.read_bytes(), b'user-b')

    def test_process_crash_is_detected_and_recoverable(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            (root / 'knowledge').mkdir()
            (root / 'questions').mkdir()
            (root / 'knowledge/a').write_bytes(b'original-a')
            (root / 'questions/b').write_bytes(b'original-b')
            self.assertEqual(self.crash_during_second_write(root), 37)
            directory = root / 'data/file-transactions'
            transactions = pending(directory)
            self.assertEqual(len(transactions), 1)
            identifier = transactions[0][0]
            _, entries = inspect(root, directory, identifier)
            self.assertEqual([entry[1] for entry in entries], ['changed_by_transaction', 'original'])
            command = [sys.executable, str(Path(__file__).resolve().parents[2] / 'scripts/recover_transactions.py'),
                       '--root', str(root), 'rollback', identifier]
            preview = subprocess.run(command, capture_output=True, env=dict(os.environ, PYTHONUTF8='1'))
            self.assertEqual(preview.returncode, 0, preview.stderr)
            self.assertEqual((root / 'knowledge/a').read_bytes(), b'new-a')
            applied = subprocess.run(command + ['--apply'], capture_output=True, env=dict(os.environ, PYTHONUTF8='1'))
            self.assertEqual(applied.returncode, 0, applied.stderr)
            self.assertEqual((root / 'knowledge/a').read_bytes(), b'original-a')
            self.assertEqual((root / 'questions/b').read_bytes(), b'original-b')
            self.assertEqual(pending(directory), [])

    def test_recovery_leaves_external_edit_and_transaction_intact(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            (root / 'knowledge').mkdir()
            (root / 'questions').mkdir()
            (root / 'knowledge/a').write_bytes(b'original-a')
            (root / 'questions/b').write_bytes(b'original-b')
            self.assertEqual(self.crash_during_second_write(root), 37)
            directory = root / 'data/file-transactions'
            identifier = pending(directory)[0][0]
            (root / 'knowledge/a').write_bytes(b'external edit')
            self.assertEqual(rollback(root, directory, identifier), ['knowledge/a'])
            self.assertEqual((root / 'knowledge/a').read_bytes(), b'external edit')
            self.assertEqual(pending(directory)[0][0], identifier)

    def test_another_process_cannot_write_while_transaction_lock_is_held(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            (root / 'knowledge').mkdir()
            (root / 'knowledge/a').write_bytes(b'old')
            code = '''
import sys
from pathlib import Path
from scripts.migrate_v1_to_v2 import apply
try:
    apply(Path(sys.argv[1]), {'knowledge/a': b'new'}, {'knowledge/a': b'old'})
except ValueError:
    sys.exit(7)
'''
            with transaction_lock(root / 'data/file-transactions'):
                result = subprocess.run([sys.executable, '-c', code, str(root)],
                                        cwd=Path(__file__).resolve().parents[2], capture_output=True)
            self.assertEqual(result.returncode, 7, result.stderr)
            self.assertEqual((root / 'knowledge/a').read_bytes(), b'old')
            migrate_v1_to_v2.apply(root, {'knowledge/a': b'new'}, {'knowledge/a': b'old'})
            self.assertEqual((root / 'knowledge/a').read_bytes(), b'new')


if __name__ == '__main__':
    unittest.main()
