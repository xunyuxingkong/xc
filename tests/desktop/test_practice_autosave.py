"""Exercise answer autosave using a real widget and disposable databases."""
import shutil
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from PySide6.QtTest import QTest
from PySide6.QtCore import QByteArray, QBuffer, QCoreApplication, QEvent, QIODevice, QSettings, Qt, QUrl
from PySide6.QtGui import QColor, QImage, QTextDocument
from PySide6.QtWidgets import QApplication, QDialog, QInputDialog, QListWidgetItem, QMessageBox

from xc.desktop import ROLE, BackupJob, MainWindow, RestoreJob
from xc.practice_panel import PracticePanel
from xc.learning_panel import LearningPanel
from xc.exam_panel import CustomExamDialog, ExamPanel
from xc.repository import Repository
from xc.reference_panel import ReferencePanel
from xc.home_panel import HomePanel
from xc.graph_panel import GraphPanel
from xc.training import TrainingService
from xc.review_panel import ReviewPanel
from xc.file_transactions import create as create_transaction, pending
from scripts.benchmark_v2 import generate
from scripts.catalog import MODULES
from scripts.import_batch import _join_front_matter, _split_front_matter

ROOT = Path(__file__).resolve().parents[2]


class PracticeAutosaveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def add_common_knowledge_sample(self, root):
        node_path = root / 'knowledge/general_knowledge/GK-SCI/GK-SCI-01/GK-SCI-01-002.md'
        meta, body, newline = _split_front_matter(node_path.read_bytes())
        question_id = 'Q-TEST-GK-000001'
        question_path = root / 'questions/original/v2-samples.jsonl'
        template = next(row for line in question_path.read_text(encoding='utf-8').splitlines()
                        if (row := json.loads(line))['id'] == 'Q-ORIGINAL-NA-000007')
        question = dict(template, id=question_id, stem='合成测试：长度的国际单位是什么？',
                        options=[{'key': 'A', 'text': '米'}, {'key': 'B', 'text': '秒'}],
                        correct_answer=['A'], primary_node_id=meta['id'], related_node_ids=[],
                        solutions=[{'type': 'standard', 'content': '长度的国际单位是米。'}])
        (question_path.parent / 'desktop-fixture.jsonl').write_text(
            json.dumps(question, ensure_ascii=False) + '\n', encoding='utf-8')
        meta['question_ids'].append(question_id)
        node_path.write_bytes(_join_front_matter(meta, body, newline))
        return meta['id'], question_id

    def test_six_module_drafts_link_knowledge_training_and_review(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ('knowledge', 'questions', 'schemas'):
                shutil.copytree(ROOT / name, root / name,
                                ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
            common_node, common_question = self.add_common_knowledge_sample(root)
            data = root / 'data'
            data.mkdir()
            with patch.object(MainWindow, 'refresh'):
                window = MainWindow(root, data)
            try:
                status = window.repo.refresh()
                self.assertFalse(status.errors)
                window.index_ready(status)
                window.drafts.setChecked(True)
                samples = [
                    ('PT-READ-01-001', 'Q-ORIGINAL-NA-000006', 'B'),
                    (common_node, common_question, 'B'),
                    ('VR-LEX-01-001', 'Q-ORIGINAL-NA-000008', 'B'),
                    ('QR-ENG-01-001', 'Q-ORIGINAL-NA-000001', '9'),
                    ('LR-LOG-01-001', 'Q-ORIGINAL-NA-000009', 'B'),
                    ('DA-RATE-01-001', 'Q-ORIGINAL-NA-000010', 'B'),
                ]
                self.assertIsNone(window.repo.get('node', 'GK-SCI-01-001', drafts=True))
                old_question = window.repo.get('question', 'Q-ORIGINAL-NA-000007', drafts=True)
                self.assertEqual(old_question['primary_node_id'], 'GK-SCI-01-002')
                self.assertEqual(old_question['revision'], 2)
                window.module.setCurrentIndex(window.module.findData('general_knowledge'))
                window.tabs.setCurrentWidget(window.workbench)
                self.assertTrue(window.knowledge.next.isEnabled())
                window.knowledge.next.click()
                self.assertIn(window.knowledge.current, window.knowledge.sequence)
                exercised = set()
                for node_id, question_id, wrong in samples:
                    with self.subTest(node=node_id):
                        node = window.repo.get('node', node_id, drafts=True)
                        self.assertIsNotNone(node)
                        window.open_knowledge(node_id)
                        self.assertEqual(window.knowledge.current, node_id)
                        links = window.knowledge.links
                        link = next(links.item(i) for i in range(links.count())
                                    if links.item(i).data(ROLE) == question_id)
                        links.itemActivated.emit(link)
                        panel = window.practice
                        self.assertIs(window.tabs.currentWidget(), panel)
                        self.assertEqual(panel.question['id'], question_id)
                        self.assertNotIn('solutions', panel.question)
                        if panel.question['question_type'] == 'calculation':
                            panel.inputs[0].setText(wrong)
                        else:
                            next(field for field in panel.inputs if field.property('answer') == wrong).click()
                        panel.submit()
                        self.assertIn('回答错误', panel.stem.native.toPlainText())
                        window.open_review()
                        window.learning.reload()
                        row = window.learning.reviews.item(0).data(ROLE)
                        self.assertEqual((row['question_id'], row['attempt_id']), (question_id, panel.attempt))
                        exercised.add(node['meta']['module'])
                self.assertEqual(exercised, set(MODULES))
            finally:
                window.close()
                window.deleteLater()
                QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                self.app.processEvents()

    def test_typed_calculation_answer_is_saved_before_focus_changes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ('knowledge', 'questions', 'schemas'):
                shutil.copytree(ROOT / name, root / name,
                                ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
            data = root / 'data'
            repo = Repository(root, data / 'index.sqlite3')
            self.assertFalse(repo.refresh().errors)
            panel = PracticePanel(root, data, repo, lambda: 'quantitative', lambda: True)
            item = QListWidgetItem()
            item.setData(ROLE, 'Q-ORIGINAL-NA-000001')
            panel.open_question(item)
            field = panel.inputs[0]
            QTest.keyClicks(field, '123')
            self.assertEqual(field.text(), '123')
            QTest.qWait(1000)
            self.assertEqual(panel.training.resume(panel.attempt)['answer'], '123')
            panel.toggle_pause()
            elapsed = panel.elapsed_ms()
            self.assertTrue(panel.paused)
            self.assertFalse(field.isEnabled())
            QTest.qWait(150)
            self.assertEqual(panel.elapsed_ms(), elapsed)
            panel.toggle_pause()
            self.assertFalse(panel.paused)
            self.assertTrue(field.isEnabled())
            previous = panel.attempt
            panel.reload()
            index = next(i for i in range(panel.questions.count())
                         if panel.questions.item(i).data(ROLE) == 'Q-ORIGINAL-NA-000001')
            panel.questions.setCurrentRow(index)
            step = 1 if index + 1 < panel.questions.count() else -1
            panel.move_question(step)
            self.assertNotEqual(panel.attempt, previous)
            self.assertEqual(panel.training.resume(previous)['answer'], '123')
            panel.show()
            panel.activateWindow()
            panel.setFocus()
            QTest.qWait(100)
            key = Qt.Key.Key_Left if step == 1 else Qt.Key.Key_Right
            QTest.keyClick(panel, key, Qt.KeyboardModifier.AltModifier)
            QTest.qWait(100)
            self.assertEqual(panel.attempt, previous)
            panel.close()
            panel.deleteLater()
            self.app.processEvents()

    def test_question_filters_favorites_and_retry_work_together(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ('knowledge', 'questions', 'schemas'):
                shutil.copytree(ROOT / name, root / name,
                                ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
            data = root / 'data'
            repo = Repository(root, data / 'index.sqlite3')
            self.assertFalse(repo.refresh().errors)
            panel = PracticePanel(root, data, repo, lambda: 'quantitative', lambda: True)
            item = QListWidgetItem()
            item.setData(ROLE, 'Q-ORIGINAL-NA-000001')
            panel.open_question(item)
            first = panel.attempt
            panel.favorite.setChecked(True)
            self.assertIn('Q-ORIGINAL-NA-000001', panel.training.favorite_question_ids())
            panel.progress_filter.setCurrentIndex(panel.progress_filter.findData('favorite'))
            self.assertEqual(panel.questions.count(), 1)
            node = repo.get('node', panel.question['primary_node_id'], drafts=True)
            panel.knowledge_filter.setText(node['meta']['category_id'])
            panel._filter_debounce.flush()
            self.assertEqual(panel.questions.count(), 1)
            panel.favorite.setChecked(False)
            self.assertEqual(panel.questions.count(), 0)
            panel.inputs[0].setText('999')
            panel.submit()
            panel.progress_filter.setCurrentIndex(panel.progress_filter.findData('wrong'))
            self.assertEqual(panel.questions.count(), 1)
            panel.progress_filter.setCurrentIndex(panel.progress_filter.findData('favorite'))
            self.assertEqual(panel.questions.count(), 0)
            panel.retry_current()
            self.assertNotEqual(panel.attempt, first)
            panel.close()
            panel.deleteLater()
            self.app.processEvents()

    def test_editor_process_is_remembered_after_switching_questions(self):
        panel = SimpleNamespace(question={'id': 'Q-1'}, draft_job=None, editors={}, docked_editor=None,
                                scratch=SimpleNamespace(launch_editor=MagicMock()),
                                draft_status=SimpleNamespace(setText=MagicMock()))
        def run_draft(_action, on_success):
            panel.draft_success = on_success
            panel.draft_job = object()
        panel.run_draft = run_draft
        PracticePanel.open_editor(panel, False)
        panel.question = {'id': 'Q-2'}
        process = object()
        PracticePanel.draft_ready(panel, 'Q-1', None, process)
        self.assertIs(panel.editors['Q-1'], process)
        panel.draft_status.setText.assert_not_called()

    def test_selected_editor_is_saved_after_successful_version_check(self):
        panel = SimpleNamespace(xournal_config_job=object(), scratch=SimpleNamespace(exe=None),
                                settings=MagicMock(), draft_status=SimpleNamespace(setText=MagicMock()),
                                xournal_config_missing=True,
                                xournal_configured=SimpleNamespace(emit=MagicMock()))
        with patch.object(QMessageBox, 'information'):
            PracticePanel.xournal_checked(panel, '', None, ('C:/test/xournalpp.exe', 'xournalpp 1.3.8'))
        self.assertEqual(panel.scratch.exe, Path('C:/test/xournalpp.exe'))
        panel.settings.setValue.assert_called_once_with('xournal/executable', 'C:/test/xournalpp.exe')
        self.assertFalse(panel.xournal_config_missing)

    def test_changed_question_revision_offers_new_attempt(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ('knowledge', 'questions', 'schemas'):
                shutil.copytree(ROOT / name, root / name,
                                ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
            data = root / 'data'
            repo = Repository(root, data / 'index.sqlite3')
            self.assertFalse(repo.refresh().errors)
            panel = PracticePanel(root, data, repo, lambda: 'quantitative', lambda: True)
            item = QListWidgetItem()
            item.setData(ROLE, 'Q-ORIGINAL-NA-000001')
            panel.open_question(item)
            old_attempt = panel.attempt
            get_original = repo.get

            def changed(kind, identifier, **kwargs):
                result = get_original(kind, identifier, **kwargs)
                if kind == 'question' and result:
                    result['revision'] += 1
                return result

            with patch.object(repo, 'get', side_effect=changed), patch.object(
                QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes
            ) as prompt:
                panel.open_question(item)
            prompt.assert_called_once()
            self.assertNotEqual(panel.attempt, old_attempt)
            self.assertEqual(panel.training.resume(old_attempt)['question']['revision'], 1)
            self.assertEqual(panel.training.resume(panel.attempt)['question']['revision'], 2)
            panel.close()
            panel.deleteLater()
            self.app.processEvents()

    def test_review_page_configures_intervals_and_restores_paused_item(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ('knowledge', 'questions', 'schemas'):
                shutil.copytree(ROOT / name, root / name,
                                ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
            data = root / 'data'
            repo = Repository(root, data / 'index.sqlite3')
            self.assertFalse(repo.refresh().errors)
            practice = PracticePanel(root, data, repo, lambda: 'quantitative', lambda: True)
            question = repo.get('question', 'Q-ORIGINAL-NA-000001', drafts=True)
            attempt = practice.training.start(question)
            practice.training.save_answer(attempt, '999', 1000)
            self.assertFalse(practice.training.submit(attempt)['correct'])
            panel = LearningPanel(practice, lambda: 'quantitative', lambda: True)
            panel.reload()
            panel.reviews.setCurrentRow(0)
            panel.toggle_review()
            self.assertEqual(practice.training.review_items(drafts=True), [])
            panel.include_paused.setChecked(True)
            panel.reviews.setCurrentRow(0)
            panel.toggle_review()
            self.assertTrue(practice.training.review_items(drafts=True)[0]['active'])
            panel.reviews.setCurrentRow(0)
            panel.mark_mastered()
            self.assertEqual(practice.training.review_items(drafts=True, include_paused=True)[0]['state'], 'mastered')
            panel.reviews.setCurrentRow(0)
            panel.toggle_review()
            self.assertTrue(practice.training.review_items(drafts=True)[0]['active'])
            with patch.object(QInputDialog, 'getText', return_value=('2，5，10', True)):
                panel.configure_intervals()
            self.assertEqual(practice.training.review_intervals(), [2, 5, 10])
            panel.close()
            practice.close()
            panel.deleteLater()
            practice.deleteLater()
            self.app.processEvents()

    def test_partial_only_disables_full_exam_until_reload(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            data = root / 'data'
            repo = MagicMock()
            repo.get.return_value = {'title': '样卷'}
            sample = {'id': 'PAPER-1', 'profile_id': 'PROFILE-1'}
            partial = dict(sample, id='PAPER-2', completeness='partial')
            practice = PracticePanel(root, data, repo, lambda: 'quantitative', lambda: True)
            panel = ExamPanel(practice, repo, lambda: True)
            self.addCleanup(practice.close)
            self.addCleanup(panel.close)
            repo.search.return_value = [partial]
            panel.reload()
            self.assertEqual(panel.papers.count(), 0)
            self.assertFalse(panel.start_button.isEnabled())
            repo.search.return_value = [partial, sample]
            panel.reload()
            self.assertEqual(panel.papers.count(), 1)
            self.assertEqual(panel.papers.currentData(), sample['id'])
            self.assertTrue(panel.start_button.isEnabled())

    def test_open_practice_locks_during_exam(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ('knowledge', 'questions', 'schemas'):
                shutil.copytree(ROOT / name, root / name,
                                ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
            data = root / 'data'
            repo = Repository(root, data / 'index.sqlite3')
            self.assertFalse(repo.refresh().errors)
            practice = PracticePanel(root, data, repo, lambda: 'quantitative', lambda: True)
            exam = ExamPanel(practice, repo, lambda: True)
            practice.can_practice = lambda key: not exam.service.active_question(key)
            item = QListWidgetItem()
            item.setData(ROLE, 'Q-ORIGINAL-NA-000001')
            try:
                practice.open_question(item)
                attempt = practice.attempt
                practice.inputs[0].setText('999')
                exam.reload()
                paper = exam.papers.currentData()
                session = exam.service.start(paper, drafts=True)
                with patch.object(practice.training, 'submit') as submit:
                    practice.submit()
                    submit.assert_not_called()
                self.assertIsNone(practice.question)
                exam.service.state(session, submit=True)
                practice.open_question(item)
                self.assertEqual(practice.attempt, attempt)
                self.assertEqual(practice.inputs[0].text(), '999')
                practice.submit()
                self.assertIsNotNone(practice.question)
                exam.service.start(paper, drafts=True)
                practice.show()
                self.assertIsNone(practice.question)
                self.assertFalse(practice.submit_button.isEnabled())
            finally:
                practice.close()
                exam.close()

    def test_exam_navigation_and_mark_use_persistent_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ('knowledge', 'questions', 'schemas'):
                shutil.copytree(ROOT / name, root / name,
                                ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
            data = root / 'data'
            repo = Repository(root, data / 'index.sqlite3')
            self.assertFalse(repo.refresh().errors)
            practice = PracticePanel(root, data, repo, lambda: 'quantitative', lambda: True)
            panel = ExamPanel(practice, repo, lambda: True)
            panel.reload()
            panel.start()
            first = panel.question['id']
            self.assertIn('当前', panel.nav.item(0).text())
            panel.mark_button.click()
            self.assertIn('标记', panel.nav.item(0).text())
            panel.move_question(1)
            self.assertEqual(panel.current_index, 1)
            self.assertIn('当前', panel.nav.item(1).text())
            self.assertEqual(panel.service.state(panel.session)['marks'], [first])
            restored = ExamPanel(practice, repo, lambda: True)
            restored.reload()
            restored.start()
            self.assertIsNone(restored.session)
            self.assertIn('续做最近试卷', restored.summary.text())
            with patch.object(restored, 'drafts', return_value=False):
                restored.resume()
                self.assertIsNone(restored.session)
                self.assertIn('待审核', restored.summary.text())
            restored.resume()
            self.assertEqual(restored.session, panel.session)
            self.assertEqual(restored.current_index, 1)
            self.assertEqual(restored.question['id'], panel.question['id'])
            self.assertEqual(restored.state['marks'], [first])
            restored.timer.stop()
            restored.close()
            practice.scratch.exe = root / 'test-xournalpp.exe'
            with patch('xc.exam_panel.xournal_recovery_file', return_value=None), \
                    patch('scripts.draft_store.subprocess.Popen') as launch:
                launch.return_value.poll.return_value = None
                for whole in (True, False):
                    panel.open_draft(whole)
                    for _ in range(100):
                        if panel.draft_job is None:
                            break
                        QTest.qWait(20)
                    self.assertIsNone(panel.draft_job)
                launch_paths = [Path(call.args[0][1]) for call in launch.call_args_list]
            folder = root / 'drafts' / 'exams' / panel.session
            question_id = panel.question['id']
            self.assertEqual(launch_paths, [folder / 'paper/whole-paper.xopp',
                                            folder / 'questions' / f'{question_id}.xopp'])
            self.assertTrue(all(path.is_file() for path in launch_paths))
            self.assertFalse(practice.scratch.path(question_id).exists())
            panel.close()
            practice.close()
            panel.deleteLater()
            practice.deleteLater()
            self.app.processEvents()

    def test_custom_exam_dialog_creates_a_resumable_session(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ('knowledge', 'questions', 'schemas'):
                shutil.copytree(ROOT / name, root / name,
                                ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
            data = root / 'data'
            repo = Repository(root, data / 'index.sqlite3')
            self.assertFalse(repo.refresh().errors)
            practice = PracticePanel(root, data, repo, lambda: 'quantitative', lambda: True)
            panel = ExamPanel(practice, repo, lambda: True)
            dialog = CustomExamDialog('quantitative')
            dialog.count.setValue(1)
            dialog.minutes.setValue(5)
            dialog.module_rows['verbal_reasoning'][0].setChecked(True)
            dialog.module_rows['verbal_reasoning'][1].setValue(1)
            dialog.module_rows['verbal_reasoning'][2].setValue(5)
            dialog.move_module_row('quantitative', -1)
            dialog.seed.setValue(42)
            with patch('xc.exam_panel.CustomExamDialog', return_value=dialog), patch.object(
                dialog, 'exec', return_value=QDialog.DialogCode.Accepted
            ):
                panel.start_custom()
            self.assertEqual([item['module'] for item in panel.state['questions']],
                             ['quantitative', 'verbal_reasoning'])
            self.assertIn('自定义模拟', panel.state['title'])
            self.assertEqual(panel.service.latest(), panel.session)
            panel.close()
            practice.close()
            panel.deleteLater()
            practice.deleteLater()
            self.app.processEvents()

    def test_exam_renders_saved_stem_and_option_images(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ('knowledge', 'questions', 'schemas'):
                shutil.copytree(ROOT / name, root / name,
                                ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
            data = root / 'data'
            repo = Repository(root, data / 'index.sqlite3')
            self.assertFalse(repo.refresh().errors)
            practice = PracticePanel(root, data, repo, lambda: 'quantitative', lambda: True)
            panel = ExamPanel(practice, repo, lambda: True)
            panel.reload()
            panel.start()
            pixels = QImage(4, 4, QImage.Format.Format_RGB32)
            pixels.fill(Qt.GlobalColor.red)
            output = QByteArray()
            buffer = QBuffer(output)
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            self.assertTrue(pixels.save(buffer, 'PNG'))
            buffer.close()
            content = bytes(output)
            with practice.training._connection() as conn:
                conn.execute('INSERT INTO exam_assets VALUES (?,?,?,?)',
                             (panel.session, 'ASSET-TEST', hashlib.sha256(content).hexdigest(), content))
            question = panel.state['questions'][0]
            question['assets'] = ['ASSET-TEST']
            question['options'][0]['asset_ids'] = ['ASSET-TEST']
            with patch.object(panel.service, 'asset', wraps=panel.service.asset) as read:
                panel.show_question(0)
                panel.show_question(0)
                read.assert_called_once_with(panel.session, 'ASSET-TEST')
                previous = panel.session
                panel.session = 'other-session'
                self.assertTrue(panel.exam_image('ASSET-TEST').isNull())
                panel.session = previous
            resource = panel.content.native.loadResource(QTextDocument.ResourceType.ImageResource, QUrl('xc-image:0'))
            self.assertIsInstance(resource, QImage)
            self.assertEqual(resource.pixelColor(0, 0), QColor(Qt.GlobalColor.red))
            self.assertTrue(any(getattr(panel.answer.itemAt(i).widget(), 'pixmap', lambda: None)()
                                for i in range(panel.answer.count())))
            panel.close()
            practice.close()
            panel.deleteLater()
            practice.deleteLater()
            self.app.processEvents()

    def test_backup_stops_when_current_answer_cannot_be_saved(self):
        window = MagicMock()
        window.backup_job = None
        window.practice.save.return_value = True
        window.exam.save.return_value = False
        with patch('xc.desktop.QFileDialog.getExistingDirectory', return_value='backups'), patch(
                'xc.desktop.BackupJob') as job:
            MainWindow.backup_data(window)
            window.practice.save.assert_called_once()
            window.exam.save.assert_called_once()
            job.assert_not_called()

    def test_desktop_backup_job_reports_verified_archive(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ('knowledge', 'questions', 'schemas'):
                shutil.copytree(ROOT / name, root / name,
                                ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
            data = root / 'other-data'
            data.mkdir()
            (data / 'desktop.ini').write_text('[ui]\ntheme=light\n', encoding='utf-8')
            job = BackupJob(root, data, root / 'backup-output')
            results = []
            job.signals.result.connect(results.append)
            job.run()
            path, count, _omitted, error = results[0]
            self.assertIsNone(error)
            self.assertGreater(count, 0)
            self.assertTrue(Path(path).is_file())
            destination = root / 'restored'
            inspect = RestoreJob(Path(path), destination)
            inspected = []
            inspect.signals.result.connect(inspected.append)
            inspect.run()
            self.assertIsNone(inspected[0][-1])
            self.assertFalse(destination.exists())
            restore = RestoreJob(Path(path), destination, apply=True, expected_manifest=inspected[0][3])
            restored = []
            restore.signals.result.connect(restored.append)
            restore.run()
            self.assertIsNone(restored[0][-1])
            self.assertTrue((destination / 'data/desktop.ini').is_file())

    def test_formula_and_rule_reference_respects_module_and_draft_filter(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ('knowledge', 'questions', 'schemas'):
                shutil.copytree(ROOT / name, root / name,
                                ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
            repo = Repository(root, root / 'index.sqlite3')
            self.assertFalse(repo.refresh().errors)
            visible = {'drafts': False, 'module': 'verbal_reasoning'}
            opened = []
            training = TrainingService(root / 'data/user.sqlite3')
            panel = ReferencePanel(repo, lambda: visible['module'], lambda: visible['drafts'], opened.append, training)
            self.assertIsNone(panel.listing.item(0).data(ROLE))
            visible['drafts'] = True
            panel.reload()
            item = panel.listing.currentItem()
            self.assertEqual(item.data(ROLE)['kind'], '规则')
            self.assertIn('适用条件', panel.details.native.toPlainText())
            panel.favorite.setChecked(True)
            self.assertIn(('规则', item.data(ROLE)['record']['id']), training.favorite_reference_ids())
            panel.only_favorites.setChecked(True)
            self.assertEqual(panel.listing.count(), 1)
            panel.follow()
            self.assertTrue(opened[0].startswith('VR-'))
            visible['module'] = 'quantitative'
            panel.only_favorites.setChecked(False)
            panel.reload()
            self.assertEqual(panel.listing.currentItem().data(ROLE)['kind'], '公式')
            panel.close()
            panel.deleteLater()
            self.app.processEvents()

    def test_home_overview_uses_saved_unfinished_and_due_records(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ('knowledge', 'questions', 'schemas'):
                shutil.copytree(ROOT / name, root / name,
                                ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
            data = root / 'data'
            repo = Repository(root, data / 'index.sqlite3')
            self.assertFalse(repo.refresh().errors)
            practice = PracticePanel(root, data, repo, lambda: 'quantitative', lambda: True)
            question = repo.get('question', 'Q-ORIGINAL-NA-000001', drafts=True)
            attempt = practice.training.start(question)
            practice.training.save_answer(attempt, '999', 1000)
            practice.training.submit(attempt)
            retry = practice.training.start(question, retry=True)
            with practice.training._connection() as conn:
                conn.execute("UPDATE review SET due=date('now','localtime') WHERE attempt_id=?", (attempt,))
            opened = []
            panel = HomePanel(practice.training, lambda: 'quantitative', lambda: True, opened.append, lambda: None)
            self.assertIn('已提交 1 次 · 到期复习 1 项', panel.summary.text())
            self.assertEqual(panel.latest['id'], retry)
            panel.resume.click()
            self.assertEqual(opened, [question['id']])
            panel.close()
            practice.close()
            panel.deleteLater()
            practice.deleteLater()
            self.app.processEvents()

    def test_home_navigation_opens_saved_question_in_main_window(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ('knowledge', 'questions', 'schemas'):
                shutil.copytree(ROOT / name, root / name,
                                ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
            data = root / 'data'
            data.mkdir()
            with patch.object(MainWindow, 'refresh'):
                window = MainWindow(root, data)
                status = window.repo.refresh()
                self.assertFalse(status.errors)
                window.index_ready(status)
                window.drafts.setChecked(True)
                question = window.repo.get('question', 'Q-ORIGINAL-NA-000001', drafts=True)
                attempt = window.practice.training.start(question)
                window.home.reload()
                self.assertEqual(window.home.latest['id'], attempt)
                window.home.resume.click()
                self.assertIs(window.tabs.currentWidget(), window.practice)
                self.assertEqual(window.practice.attempt, attempt)
                self.assertEqual(window.practice.search.text(), question['id'])
                window.close()
                window.deleteLater()
                self.app.processEvents()

    def test_graph_uses_real_forward_and_reverse_links(self):
        nodes = {key: {'meta': {'id': key, 'title': title, 'status': 'published'}}
                 for key, title in [('A', '起点'), ('B', '关联节点'), ('C', '反向节点')]}
        repo = SimpleNamespace(
            search=lambda kind, query, module, **kwargs: [node for node in nodes.values()
                                                          if query in node['meta']['title']],
            get=lambda kind, identifier, **kwargs: nodes.get(identifier),
            links=lambda identifier, **kwargs: (['B'], ['C']) if identifier == 'A' else ([], []),
        )
        opened = []
        panel = GraphPanel(repo, lambda: 'quantitative', lambda: False, opened.append)
        self.assertEqual(panel.neighbors.count(), 2)
        self.assertIn('关联', panel.neighbors.item(0).text())
        self.assertIn('反向', panel.neighbors.item(1).text())
        self.assertGreaterEqual(len(panel.scene.items()), 5)
        panel.neighbors.setCurrentRow(0)
        panel.follow_neighbor()
        self.assertEqual(opened, ['B'])
        panel.close()
        panel.deleteLater()
        self.app.processEvents()

    def test_question_list_pages_and_filter_reset(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            data = root / 'data'
            data.mkdir()
            questions = [dict(id=f'Q-{i:06}', stem=f'题目 {i}', status='draft', difficulty=1,
                              source={'type': 'original'}, primary_node_id='NODE', related_node_ids=[])
                         for i in range(251)]
            def search(kind, query='', module=None, *, limit=200, offset=0, **_kwargs):
                values = [q for q in questions if query in q['id'] or query in q['stem']] if kind == 'question' else []
                return values[offset:] if limit < 0 else values[offset:offset + limit]
            panel = PracticePanel(root, data, SimpleNamespace(search=search), lambda: 'quantitative', lambda: True)
            panel.reload()
            self.assertEqual(panel.questions.count(), 100)
            self.assertTrue(panel.next_page.isEnabled())
            panel.change_list_page(1)
            self.assertEqual(panel.questions.item(0).data(ROLE), 'Q-000100')
            panel.change_list_page(1)
            self.assertEqual(panel.questions.count(), 51)
            self.assertFalse(panel.next_page.isEnabled())
            panel.search.setText('Q-000001')
            panel._filter_debounce.flush()
            self.assertEqual(panel.page_index, 0)
            self.assertEqual(panel.questions.count(), 1)
            panel.close()
            panel.deleteLater()
            self.app.processEvents()

    def test_filtered_pages_apply_filters_before_offset(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            generate(root, nodes=3, questions=501, images=0)
            path = root / 'questions/original/synthetic.jsonl'
            questions = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
            for index, question in enumerate(questions):
                question['difficulty'] = 2 if index % 2 else 1
            path.write_text(''.join(json.dumps(question) + '\n' for question in questions), encoding='utf-8')
            data = root / 'data'
            repo = Repository(root, data / 'index.sqlite3')
            self.assertEqual(repo.refresh().errors, ())
            panel = PracticePanel(root, data, repo, lambda: 'verbal_reasoning', lambda: True)
            panel.difficulty.setCurrentIndex(panel.difficulty.findData(2))
            panel.source_filter.setCurrentIndex(panel.source_filter.findData('original'))
            panel.knowledge_filter.setText('合成知识')
            panel._filter_debounce.flush()
            self.assertEqual(panel.questions.count(), 100)
            self.assertEqual(panel.questions.item(0).data(ROLE), 'Q-BENCH-00000001')
            panel.questions.setCurrentRow(99)
            panel.open_question(panel.questions.currentItem())
            self.assertEqual(panel.question['id'], 'Q-BENCH-00000199')
            with patch.object(panel, 'save', return_value=False):
                panel.move_question(1)
                self.assertEqual(panel.page_index, 0)
                self.assertEqual(panel.questions.currentRow(), 99)
                self.assertEqual(panel.question['id'], 'Q-BENCH-00000199')
            panel.move_question(1)
            self.assertEqual(panel.page_index, 1)
            self.assertEqual(panel.question['id'], 'Q-BENCH-00000201')
            panel.move_question(-1)
            self.assertEqual(panel.page_index, 0)
            self.assertEqual(panel.question['id'], 'Q-BENCH-00000199')
            panel.change_list_page(1)
            self.assertEqual(panel.questions.item(0).data(ROLE), 'Q-BENCH-00000201')
            panel.change_list_page(1)
            self.assertEqual(panel.questions.count(), 50)
            self.assertEqual(panel.questions.item(0).data(ROLE), 'Q-BENCH-00000401')
            self.assertEqual(panel.questions.item(49).data(ROLE), 'Q-BENCH-00000499')
            self.assertFalse(panel.next_page.isEnabled())
            panel.difficulty.setCurrentIndex(panel.difficulty.findData(1))
            self.assertEqual(panel.page_index, 0)
            self.assertEqual(panel.questions.item(0).data(ROLE), 'Q-BENCH-00000000')
            panel.close()
            panel.deleteLater()
            self.app.processEvents()

    def test_review_panel_recovers_interrupted_write_after_confirmation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            (root / 'knowledge').mkdir()
            (root / 'questions').mkdir()
            target = root / 'knowledge/a'
            target.write_bytes(b'original')
            data = root / 'data'
            directory = data / 'file-transactions'
            folder = create_transaction(root, directory, {'knowledge/a': b'new'}, {'knowledge/a': b'original'})
            target.write_bytes(b'new')
            panel = ReviewPanel(root, data, None)
            window = SimpleNamespace(refresh_recovery_notice=MagicMock(), refresh=MagicMock())
            with patch.object(panel, 'window', return_value=window), patch.object(
                QInputDialog, 'getItem', return_value=(folder.name, True)
            ), patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes):
                panel.recover()
            self.assertEqual(target.read_bytes(), b'original')
            self.assertEqual(pending(directory), [])
            window.refresh_recovery_notice.assert_called_once()
            panel.close()
            panel.deleteLater()
            self.app.processEvents()

    def test_practice_splitter_setting_is_saved_and_restored(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            data = root / 'data'
            data.mkdir()
            settings = QSettings(str(data / 'desktop.ini'), QSettings.Format.IniFormat)
            panel = PracticePanel(root, data, object(), lambda: 'quantitative', lambda: True, settings)
            panel.split.setSizes([260, 500, 700])
            panel.split.splitterMoved.emit(260, 1)
            state = settings.value('practice/splitter')
            self.assertTrue(state)
            restored = PracticePanel(root, data, object(), lambda: 'quantitative', lambda: True, settings)
            self.assertEqual(restored.split.saveState(), state)
            panel.close()
            restored.close()
            panel.deleteLater()
            restored.deleteLater()
            self.app.processEvents()


if __name__ == '__main__':
    unittest.main()
