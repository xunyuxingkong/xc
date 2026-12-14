"""备份恢复和本地审核的文件安全回归。"""
import hashlib
import json
import os
import contextlib
import io
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile
from unittest.mock import patch

from scripts.backup_v2_baseline import extract_archive, snapshot, verify
from scripts import review_content
from scripts.draft_store import DraftStore
from xc.proposals import ProposalService
from xc.repository import Repository
from xc.training import TrainingService
from xc.exams import ExamService
from xc.file_transactions import RelocatedTransaction, create as create_transaction, inspect, pending, rollback

ROOT = Path(__file__).resolve().parents[2]


class BackupReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        for name in ('knowledge', 'questions', 'schemas'):
            shutil.copytree(ROOT / name, self.root / name)

    def test_snapshot_includes_schema_config_queue_and_wal_database(self):
        data = self.root / 'data'
        (data / 'review-queue').mkdir(parents=True)
        (data / 'desktop.ini').write_text('[ui]\ntheme=light\n', encoding='utf-8')
        (data / 'review-queue' / 'pending.json').write_text('{}', encoding='utf-8')
        journal = data / 'file-transactions/txn-test'
        journal.mkdir(parents=True)
        (journal / '0000.original').write_bytes(b'original')
        connection = sqlite3.connect(data / 'user.sqlite3')
        self.addCleanup(connection.close)
        connection.execute('PRAGMA journal_mode=WAL')
        connection.execute('CREATE TABLE sample (value INTEGER)')
        connection.execute('INSERT INTO sample VALUES (19)')
        connection.commit()
        result = snapshot(self.root, data / 'backups')
        manifest = verify(result)
        self.assertIn('schemas/knowledge.schema.json', manifest['sha256'])
        self.assertIn('data/desktop.ini', manifest['sha256'])
        self.assertIn('data/review-queue/pending.json', manifest['sha256'])
        self.assertIn('data/file-transactions/txn-test/0000.original', manifest['sha256'])
        with ZipFile(result) as archive:
            archive.extract('data/user.sqlite3', self.root / 'restore')
        restored = sqlite3.connect(self.root / 'restore/data/user.sqlite3')
        self.addCleanup(restored.close)
        self.assertEqual(restored.execute('SELECT value FROM sample').fetchone(), (19,))

    def test_backup_uses_selected_data_directory_and_rejects_self_inclusion(self):
        data = self.root / 'separate-data'
        data.mkdir()
        (data / 'desktop.ini').write_text('custom-data', encoding='utf-8')
        conn = sqlite3.connect(data / 'user.sqlite3')
        conn.execute('CREATE TABLE selected_data (value INTEGER)')
        conn.execute('INSERT INTO selected_data VALUES (42)')
        conn.commit()
        conn.close()
        result = snapshot(self.root, self.root / 'backups', data_dir=data)
        self.assertIn('data/desktop.ini', verify(result)['sha256'])
        with ZipFile(result) as archive:
            self.assertEqual(archive.read('data/desktop.ini'), b'custom-data')
            archive.extract('data/user.sqlite3', self.root / 'restored')
        conn = sqlite3.connect(self.root / 'restored/data/user.sqlite3')
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute('SELECT value FROM selected_data').fetchone(), (42,))
        with self.assertRaisesRegex(ValueError, '备份目录不能'):
            snapshot(self.root, self.root / 'knowledge/backups', data_dir=data)
        self.assertFalse((self.root / 'knowledge/backups').exists())

    def test_restore_into_new_directory_allows_resume_and_new_attempt(self):
        data = self.root / 'personal-data'
        repo = Repository(self.root, data / 'index.sqlite3')
        self.assertFalse(repo.refresh().errors)
        question = repo.get('question', 'Q-ORIGINAL-NA-000001', drafts=True)
        training = TrainingService(data / 'user.sqlite3')
        attempt = training.start(question)
        training.save_answer(attempt, '6', 5000)
        drafts = DraftStore(self.root / 'drafts', data / 'previews', None)
        draft_bytes = drafts.ensure(question['id']).read_bytes()
        archive = snapshot(self.root, self.root / 'backups', data_dir=data)
        restored = self.root / 'restored-session'
        run = subprocess.run([sys.executable, str(ROOT / 'scripts/backup_v2_baseline.py'), '--extract',
                              str(archive), '--destination', str(restored)],
                             capture_output=True, text=True, encoding='utf-8',
                             env=dict(os.environ, PYTHONUTF8='1'))
        self.assertEqual(run.returncode, 0, run.stderr)
        reopened_repo = Repository(restored, restored / 'data/index.sqlite3')
        self.assertFalse(reopened_repo.refresh().errors)
        reopened = TrainingService(restored / 'data/user.sqlite3')
        self.assertEqual(reopened.resume(attempt)['answer'], '6')
        self.assertEqual((restored / 'drafts' / (question['id'] + '.xopp')).read_bytes(), draft_bytes)
        self.assertTrue(reopened.submit(attempt)['correct'])
        retry = reopened.start(reopened_repo.get('question', question['id'], drafts=True), retry=True)
        self.assertNotEqual(retry, attempt)

    def test_restore_rejects_changed_backup_and_invalid_database_before_publish(self):
        target = self.root / 'restored'
        archive = self.root / 'invalid.zip'
        content = b'invalid sqlite'
        name = 'data/user.sqlite3'
        with ZipFile(archive, 'w') as output:
            output.writestr(name, content)
            output.writestr('manifest.json', json.dumps(dict(version=1, omitted=[],
                sha256={name: hashlib.sha256(content).hexdigest()})))
        approved = verify(snapshot(self.root, self.root / 'backups'))
        with self.assertRaisesRegex(ValueError, '确认后发生变化'):
            extract_archive(archive, target, expected_manifest=approved)
        self.assertFalse(target.exists())
        with self.assertRaisesRegex(ValueError, 'SQLite'):
            extract_archive(archive, target, expected_manifest=verify(archive))
        self.assertFalse(target.exists())

    def test_restore_preserves_unfinished_exam_snapshot_and_position(self):
        data = self.root / 'data'
        repo = Repository(self.root, data / 'index.sqlite3')
        self.assertFalse(repo.refresh().errors)
        exams = ExamService(TrainingService(data / 'user.sqlite3'), repo)
        session = exams.start('PAPER-ORIGINAL-000001', drafts=True)
        qid = exams.state(session)['questions'][1]['id']
        self.assertTrue(exams.save(session, qid, 'A'))
        self.assertTrue(exams.remember_position(session, qid))
        exams.set_mark(session, qid, True)
        archive = snapshot(self.root, self.root / 'backups')
        exams.state(session, submit=True)
        restored = self.root / '恢复 试卷'
        extract_archive(archive, restored, expected_manifest=verify(archive))
        reopened = ExamService(TrainingService(restored / 'data/user.sqlite3'),
                               Repository(restored, restored / 'data/index.sqlite3'))
        self.assertEqual(reopened.unfinished(), session)
        state = reopened.state(session)
        self.assertEqual(state['position'], qid)
        self.assertEqual(state['answers'][qid], 'A')
        self.assertEqual(state['marks'], [qid])
        self.assertIsNone(state['results'])
        self.assertTrue(exams.state(session)['submitted'])

    def test_interrupted_transaction_can_be_reviewed_after_backup_relocation(self):
        node = next((self.root / 'knowledge/verbal_reasoning').rglob('*.md'))
        relative = node.relative_to(self.root).as_posix()
        original = node.read_bytes()
        changed = original + b'\ninterrupted\n'
        data = self.root / 'data'
        directory = data / 'file-transactions'
        folder = create_transaction(self.root, directory, {relative: changed}, {relative: original})
        node.write_bytes(changed)
        archive = snapshot(self.root, self.root / 'backups')
        restored = self.root / 'relocated'
        extract_archive(archive, restored)
        restored_journal = restored / 'data/file-transactions'
        self.assertEqual(pending(restored_journal)[0][0], folder.name)
        with self.assertRaises(RelocatedTransaction):
            inspect(restored, restored_journal, folder.name)
        _, entries = inspect(restored, restored_journal, folder.name, allow_relocation=True)
        self.assertEqual(entries[0][1], 'changed_by_transaction')
        self.assertEqual(rollback(restored, restored_journal, folder.name, allow_relocation=True), [])
        self.assertEqual((restored / relative).read_bytes(), original)
        self.assertEqual(node.read_bytes(), changed)

    def test_proposal_rejects_invalid_and_preserves_valid_content(self):
        queue = self.root / 'queue'
        service = ProposalService(self.root, queue)
        self.assertFalse(queue.exists())
        node = next((self.root / 'knowledge/verbal_reasoning').rglob('*.md'))
        relative = node.relative_to(self.root).as_posix()
        original = node.read_text(encoding='utf-8')
        bad = service.stage('坏数据', {relative: 'not yaml'})
        self.assertTrue(service.inspect(bad)[2])
        with self.assertRaises(ValueError):
            service.approve(bad)
        self.assertEqual(node.read_text(encoding='utf-8'), original)
        good = service.stage('补充说明', {relative: original + '\n补充说明。\n'})
        service.approve(good)
        self.assertIn('补充说明。', node.read_text(encoding='utf-8'))
        self.assertEqual(json.loads((queue / (good + '.json')).read_text(encoding='utf-8'))['status'], 'approved')

    def test_cli_rejects_conflicting_proposal_only_after_apply(self):
        data = self.root / 'data'
        service = ProposalService(self.root, data / 'review-queue')
        node = next((self.root / 'knowledge/verbal_reasoning').rglob('*.md'))
        original = node.read_text(encoding='utf-8')
        identifier = service.stage('待退回', {node.relative_to(self.root).as_posix(): original + '\n提议内容\n'})
        node.write_text(original + '\n外部修改\n', encoding='utf-8')
        args = ['review_content.py', '--data-dir', str(data), 'reject', identifier]
        with patch.object(review_content, 'ROOT', self.root), contextlib.redirect_stdout(io.StringIO()):
            with patch('sys.argv', args):
                self.assertEqual(review_content.main(), 0)
            self.assertEqual(service.get(identifier)['status'], 'draft')
            with patch('sys.argv', args + ['--apply']):
                self.assertEqual(review_content.main(), 0)
        self.assertEqual(service.get(identifier)['status'], 'rejected')
        self.assertEqual(node.read_text(encoding='utf-8'), original + '\n外部修改\n')

    def test_interrupted_proposal_status_can_be_reconciled_safely(self):
        queue = self.root / 'data/review-queue'
        service = ProposalService(self.root, queue)
        node = next((self.root / 'knowledge/verbal_reasoning').rglob('*.md'))
        original = node.read_text(encoding='utf-8')
        identifier = service.stage('中断提案', {node.relative_to(self.root).as_posix(): original + '\n新说明\n'})
        record = queue / (identifier + '.json')

        def mark_applying():
            proposal = json.loads(record.read_text(encoding='utf-8'))
            proposal['status'] = 'applying'
            record.write_text(json.dumps(proposal, ensure_ascii=False), encoding='utf-8')

        mark_applying()
        self.assertEqual(service.reconciliation(identifier), 'draft')
        self.assertEqual(service.get(identifier)['status'], 'applying')
        self.assertEqual(service.reconcile(identifier), 'draft')
        mark_applying()
        node.write_bytes((original + '\n新说明\n').encode('utf-8'))
        self.assertEqual(service.reconciliation(identifier), 'approved')
        node.write_bytes((original + '\n其他编辑\n').encode('utf-8'))
        with self.assertRaisesRegex(ValueError, '人工核对'):
            service.reconcile(identifier)
        self.assertEqual(service.get(identifier)['status'], 'applying')
        node.write_bytes((original + '\n新说明\n').encode('utf-8'))
        self.assertEqual(service.reconcile(identifier), 'approved')

    def test_proposal_process_crash_after_file_commit_can_be_reconciled(self):
        queue = self.root / 'data/review-queue'
        service = ProposalService(self.root, queue)
        node = next((self.root / 'knowledge/verbal_reasoning').rglob('*.md'))
        original = node.read_text(encoding='utf-8')
        identifier = service.stage('中断提案', {node.relative_to(self.root).as_posix(): original + '\n提交后的说明\n'})
        code = '''
import os, sys
from pathlib import Path
import xc.proposals as proposals
original_replace = proposals.replace
def interrupted(path, data):
    if b'"status":"approved"' in data:
        os._exit(37)
    return original_replace(path, data)
proposals.replace = interrupted
root = Path(sys.argv[1])
proposals.ProposalService(root, root / 'data/review-queue').approve(sys.argv[2])
'''
        run = subprocess.run([sys.executable, '-c', code, str(self.root), identifier], cwd=ROOT,
                             capture_output=True, env=dict(os.environ, PYTHONUTF8='1'))
        self.assertEqual(run.returncode, 37, run.stderr)
        self.assertIn('提交后的说明', node.read_text(encoding='utf-8'))
        self.assertEqual(service.get(identifier)['status'], 'applying')
        self.assertEqual(service.reconcile(identifier), 'approved')


if __name__ == '__main__':
    unittest.main()
