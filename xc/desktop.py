"""Qt Widgets application shell for the shared Vault and training services."""
import json
import logging
import sqlite3
import sys
from pathlib import Path

from PySide6.QtCore import QLockFile, QRunnable, Qt, QSettings, QThreadPool, QTimer, QObject, Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel,
    QMainWindow, QMessageBox, QPushButton, QTabWidget, QVBoxLayout, QWidget,
)

from scripts.catalog import MODULES
from scripts.export_obsidian_views import desktop_status
from . import theme
from .render import mathml
from .katex_renderer import document as katex_document
from .repository import IndexStatus, Repository
from .source_watcher import SourceWatcher
from .drills import DrillService
from .drill_panel import DrillPanel
from .learning.recognition import RecognitionService
from .recognition_panel import RecognitionPanel
from .learning.method_practice import IndependentSelectionService, MethodPracticeService
from .method_panel import MethodPanel

from .ui_common import ROLE, placeholder
from .nav_rail import NavRail
from .learning.catalog import LearningCatalog
from .learning.handbook import KnowledgePanel
from .learning.workbench import VIEWS, Workbench
from .learning.comparison import ComparisonPanel
from .learning.demos.panel import DemoPanel
from .learning.recall import MemoryCardPanel


def formula_html(latex_items, dark=False):
    """Centred formula block that inherits the theme colours."""
    values = theme.tokens(dark)
    try:
        return katex_document(latex_items, values['surface'], values['text'])
    except (OSError, ValueError):
        logging.exception('Offline KaTeX unavailable; using MathML fallback')
    style = (
        "<meta charset='utf-8'><style>"
        "html,body{margin:0;padding:0;background:__BG__;overflow:auto;}"
        "body{display:flex;flex-direction:column;justify-content:center;height:100%;"
        "font-family:'Cambria Math','Latin Modern Math',serif;color:__FG__;"
        "font-size:19px;line-height:1.6;text-align:center;}"
        "math{display:block;margin:2px auto;}"
        "</style>"
    ).replace("__BG__", values["surface"]).replace("__FG__", values["text"])
    rendered = []
    for item in latex_items:
        formula = mathml(item)
        if formula.startswith('<pre>'):
            rendered.append('<div>暂不支持完整渲染，以下为 LaTeX 源码：</div>')
        rendered.append(formula)
    return style + ''.join(rendered)


class IndexSignals(QObject):
    result = Signal(object)
class IndexJob(QRunnable):
    def __init__(self, repository, full=False):
        super().__init__()
        self.repository = repository
        self.full = full
        self.signals = IndexSignals()

    def run(self):
        try:
            result = self.repository.refresh(full=self.full)
        except Exception as exc:
            logging.exception("Index refresh failed")
            result = IndexStatus(0, False, (str(exc),))
        self.signals.result.emit(result)


class BackupJob(QRunnable):
    def __init__(self, root, data, destination):
        super().__init__()
        self.root, self.data, self.destination = root, data, destination
        self.signals = IndexSignals()

    def run(self):
        from scripts.backup_v2_baseline import snapshot, verify
        try:
            path = snapshot(self.root, self.destination, data_dir=self.data)
            manifest = verify(path)
            result = (str(path), len(manifest['sha256']), manifest['omitted'], None)
        except Exception as exc:
            logging.exception('Backup failed')
            result = (None, 0, [], str(exc))
        self.signals.result.emit(result)


class RestoreJob(QRunnable):
    def __init__(self, archive, destination, apply=False, *, expected_manifest=None):
        super().__init__()
        self.archive, self.destination, self.apply = archive, destination, apply
        self.expected_manifest = expected_manifest
        self.signals = IndexSignals()

    def run(self):
        from scripts.backup_v2_baseline import extract_archive, verify
        try:
            manifest = (extract_archive(self.archive, self.destination, expected_manifest=self.expected_manifest)
                        if self.apply else verify(self.archive))
            result = (self.apply, self.archive, self.destination, manifest, None)
        except Exception as exc:
            logging.exception('Restore failed')
            result = (self.apply, self.archive, self.destination, None, str(exc))
        self.signals.result.emit(result)


class MainWindow(QMainWindow):
    def __init__(self, root, data):
        super().__init__()
        from .practice_panel import PracticePanel
        from .exam_panel import ExamPanel
        from .learning_panel import LearningPanel
        from .review_panel import ReviewPanel
        from .reference_panel import ReferencePanel
        from .home_panel import HomePanel
        from .graph_panel import GraphPanel
        from .question_bank_panel import QuestionBankPanel
        from .settings_panel import SettingsPanel

        self.repo = Repository(root, data / "index.sqlite3")
        self.data = data
        self.job = None
        self.backup_job = None
        self.restore_job = None
        self.refresh_pending = False
        self.refresh_full = False
        # Start from the on-disk revision so the first index_ready does
        # not re-run switch_view over panels built moments earlier.
        self.revision = self.repo.revision()
        self._dirty_panels = set()
        self._recovery_stamp = None
        self.settings = QSettings(str(data / "desktop.ini"), QSettings.Format.IniFormat)
        self.setWindowTitle("行测研习室")
        self.resize(1360, 860)
        geometry = self.settings.value('window/geometry')
        if geometry:
            self.restoreGeometry(geometry)
        self.module = QComboBox()
        for key, (label, _, _) in MODULES.items():
            self.module.addItem(label, key)
        self.module.setCurrentIndex(max(0, self.module.findData(self.settings.value("module", "quantitative"))))
        self.module.setMinimumWidth(156)
        self.drafts = QCheckBox("查看待审核内容")
        self.reload_button = QPushButton("刷新索引")
        self.reload_button.setProperty("variant", "ghost")
        self.reload_button.clicked.connect(lambda: self.refresh(full=True))
        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(10)
        module_label = QLabel("模块")
        module_label.setObjectName("HeaderLabel")
        controls.addWidget(module_label)
        controls.addWidget(self.module)
        controls.addWidget(self.drafts)
        controls.addStretch()
        controls.addWidget(self.reload_button)
        toolbar = QWidget()
        toolbar.setObjectName("Header")
        toolbar.setLayout(controls)
        self.recovery_warning = QLabel()
        self.recovery_warning.setWordWrap(True)
        self.projection_warning = QLabel()
        self.projection_warning.setWordWrap(True)
        self.projection_warning.hide()
        self.tabs = QTabWidget()
        self.tabs.setObjectName("MainTabs")
        self.tabs.setDocumentMode(True)
        self.knowledge = KnowledgePanel(self.repo, self.module.currentData, self.drafts.isChecked, self.settings,
                                        LearningCatalog(self.repo), formula_html)
        self.practice = PracticePanel(root, data, self.repo, self.module.currentData, self.drafts.isChecked, self.settings)
        from .learning.progress import ReadingProgress
        self.reading_progress = ReadingProgress(self.practice.training.database)
        self.drills = DrillService(self.practice.training, self.repo)
        self.exam = ExamPanel(self.practice, self.repo, self.drafts.isChecked)
        self.practice.can_practice = lambda identifier: not self.exam.service.active_question(identifier)
        self.knowledge.can_practice = self.practice.can_practice
        self.drills.can_practice = self.practice.can_practice
        self.knowledge.training = self.practice.training
        self.question_bank = QuestionBankPanel(self.repo, self.practice.training, self.module.currentData,
                                               self.drafts.isChecked, self.open_training,
                                               open_knowledge=self.open_knowledge,
                                               open_drill=self.open_drill,
                                               can_reveal=self.practice.can_practice)
        self.reference = ReferencePanel(self.repo, self.module.currentData, self.drafts.isChecked,
                                        self.open_knowledge, self.practice.training)
        self.graph = GraphPanel(self.repo, self.module.currentData, self.drafts.isChecked, self.open_knowledge,
                                can_reveal=self.practice.can_practice)
        self.active_drill = None
        self.drill_notice = None
        self.practice.submitted.connect(self.record_drill)
        self.learning = LearningPanel(self.practice, self.module.currentData, self.drafts.isChecked)
        self.review = ReviewPanel(root, data, self.repo)
        self.home = HomePanel(self.practice.training, self.module.currentData, self.drafts.isChecked,
                              self.open_training, self.open_review, self.open_memory_cards,
                              repository=self.repo, open_knowledge=self.open_knowledge, settings=self.settings,
                              open_recognition=lambda: self.tabs.setCurrentWidget(self.recognition_panel),
                              open_method=lambda: self.tabs.setCurrentWidget(self.method_panel),
                              open_catalog=self.open_catalog)
        self.settings_panel = SettingsPanel(
            self.repo.root, self.data, self.settings,
            xournal_path=lambda: self.practice.scratch.exe,
            choose_xournal=self.practice.choose_xournal, check_obsidian=self.check_obsidian,
            backup=self.backup_data, restore=self.restore_data, refresh=self.refresh, set_dark=self.set_dark)
        self.practice.xournal_configured.connect(lambda *_: self.settings_panel.reload())
        self.tabs.addTab(self.home, "学习首页")
        comparison = ComparisonPanel(self.open_knowledge, self.settings)
        demo = DemoPanel(self.settings, self.open_knowledge)
        recall = MemoryCardPanel(self.repo, self.practice.training, self.module.currentData, self.drafts.isChecked,
                                 settings=self.settings, open_node=self.open_knowledge)
        exercises = QuestionBankPanel(self.repo, self.practice.training, self.module.currentData,
                                      self.drafts.isChecked, self.open_training,
                                      open_knowledge=self.open_knowledge, papers=False,
                                      can_reveal=self.practice.can_practice)
        exercises.precheck.hide()
        self.workbench = Workbench(self.knowledge, self.reference, self.graph, comparison, demo, recall,
                                   self.settings, self.set_module, exercises, self.reading_progress)
        self.practice.return_learning.clicked.connect(self.return_to_reading)
        self.training_origin = None
        self.tabs.currentChanged.connect(self.tab_changed)
        self.home.reading_progress = self.reading_progress
        self.home.learning_snapshot = self.knowledge.catalog.snapshot
        self.home.open_reading = self.resume_reading
        self.tabs.addTab(self.workbench, "知识学习")
        self.tabs.addTab(self.question_bank, "题库")
        self.drill_panel = DrillPanel(self.repo, self.drills, self.drafts.isChecked,
                                      self.open_training, open_knowledge=self.open_knowledge)
        self.tabs.addTab(self.drill_panel, "题集")
        recognition = RecognitionService(self.repo, self.practice.training, self.practice.can_practice)
        self.recognition_panel = RecognitionPanel(recognition, self.module.currentData,
                                                   self.drafts.isChecked, self.open_training)
        self.practice.return_recognition.clicked.connect(lambda: self.tabs.setCurrentWidget(self.recognition_panel))
        self.tabs.addTab(self.recognition_panel, "辨型练习")
        method_practice = MethodPracticeService(self.repo, self.practice.training, self.practice.can_practice)
        selection = IndependentSelectionService(self.repo, self.practice.training, self.practice.can_practice)
        self.method_panel = MethodPanel(method_practice, self.module.currentData,
                                        self.drafts.isChecked, self.open_knowledge,
                                        selection_service=selection)
        self.tabs.addTab(self.method_panel, "同法练习")
        self.tabs.addTab(self.practice, "专项训练")
        self.tabs.addTab(self.exam, "模拟考试")
        self.tabs.addTab(self.learning, "复习与分析")
        self.tabs.addTab(self.review, "内容审核")
        self.tabs.addTab(self.settings_panel, "系统设置")
        self.active_tab = self.tabs.currentIndex()
        self.tabs.tabBar().hide()
        self.nav = NavRail([self.tabs.tabText(index) for index in range(self.tabs.count())],
                           dark=self.settings.value("dark", False, type=bool))
        self.nav.selected.connect(self.tabs.setCurrentIndex)
        self.nav.theme_toggled.connect(self.set_dark)
        self.tabs.currentChanged.connect(self.sync_nav)
        self.nav.set_current(self.active_tab)
        content = QWidget()
        content.setObjectName("Content")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(16, 16, 16, 16)
        content_layout.setSpacing(12)
        content_layout.addWidget(toolbar)
        content_layout.addWidget(self.recovery_warning)
        content_layout.addWidget(self.projection_warning)
        content_layout.addWidget(self.tabs, 1)
        host = QWidget()
        host.setObjectName("Root")
        layout = QHBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.nav)
        layout.addWidget(content, 1)
        self.setCentralWidget(host)
        self.last_module_index = self.module.currentIndex()
        self.module.currentIndexChanged.connect(self.module_changed)
        self.drafts.toggled.connect(self.switch_view)
        view_menu = self.menuBar().addMenu("视图")
        self.theme_action = view_menu.addAction("深色主题")
        for index, title in enumerate(VIEWS):
            view_menu.addAction(title, f"Ctrl+{index + 1}", lambda checked=False, index=index: self.open_learning_view(index))
        view_menu.addAction("搜索知识", "Ctrl+K", self.focus_learning_search)
        self.theme_action.setCheckable(True)
        self.theme_action.toggled.connect(self.set_dark)
        self.theme_action.setChecked(self.settings.value("dark", False, type=bool))
        app_menu = self.menuBar().addMenu("应用")
        app_menu.addAction("检查 Obsidian 连接", self.check_obsidian)
        app_menu.addAction("设置 Xournal++ 路径", self.practice.choose_xournal)
        app_menu.addAction("备份资料与学习记录", self.backup_data)
        app_menu.addAction("恢复备份到新目录", self.restore_data)
        app_menu.addAction("导入旧网页答题记录", self.import_legacy)
        app_menu.addAction("关闭", "Ctrl+Q", self.close)
        self.timer = QTimer(self)
        self.watcher = SourceWatcher(root, self)
        self.watcher.changed.connect(self.refresh)
        self.timer.setInterval(30000)
        self.timer.timeout.connect(self.refresh_sources)
        self.timer.start()
        self.refresh_recovery_notice()
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        theme.apply_window_frame(self, theme.current_dark())

    def set_dark(self, dark):
        QApplication.instance().setProperty("xcBackground", self.settings.value("background", "classic"))
        theme.set_dark(QApplication.instance(), dark)
        if self.isVisible():
            theme.apply_window_frame(self, dark)
        self.settings.setValue("dark", dark)
        if hasattr(self, 'theme_action'):
            self.theme_action.blockSignals(True)
            self.theme_action.setChecked(bool(dark))
            self.theme_action.blockSignals(False)
        if hasattr(self, 'nav'):
            self.nav.set_theme(dark)
        if hasattr(self, 'settings_panel'):
            self.settings_panel.sync_theme(dark)
        self.knowledge.apply_theme()
        self.reference.details.apply_theme()
        self.question_bank.detail.apply_theme()
        if self.question_bank.paper_browse is not None:
            self.question_bank.paper_browse.detail.apply_theme()
        self.learning.card_answer.apply_theme()
        self.workbench.recall.card_answer.apply_theme()
        self.workbench.synchronize_view()
        if self.workbench.views.currentWidget() is not self.graph:
            self.graph.refresh_theme()
        self.recognition_panel.face.apply_theme()
        self.method_panel.face.apply_theme()
        self.method_panel.result_view.apply_theme()
        self.learning.trend.update()
        self.practice.stem.apply_theme()
        self.exam.content.apply_theme()

    def check_obsidian(self):
        status = self.knowledge.obsidian_link.status(self.repo.root / "knowledge")
        lines = []
        if not status["registry_exists"]:
            lines.append(f"未找到 Obsidian 注册表：{status['registry']}")
            lines.append("请确认已安装 Obsidian，并在其中打开过 knowledge 文件夹。")
        else:
            lines.append(f"注册表：{status['registry']}")
            lines.append(f"已注册 Vault：{len(status['vaults'])} 个")
            for vault in status["vaults"]:
                lines.append(f"  · {vault.name}（{'已打开' if vault.is_open else '未打开'}）{vault.path}")
            vault = status["knowledge_vault"]
            lines.append("当前知识目录：" + (f"已包含在 Vault「{vault.name}」中" if vault else "尚未在 Obsidian 中注册"))
        QMessageBox.information(self, "Obsidian 连接检查", "\n".join(lines))

    def import_legacy(self):
        filename, _ = QFileDialog.getOpenFileName(self, "导入旧作答记录", "", "JSON (*.json)")
        if not filename:
            return
        try:
            with open(filename, encoding="utf-8") as stream:
                count = self.practice.training.import_legacy(json.load(stream))
            self.statusBar().showMessage(f"已导入 {count} 条旧记录，重复记录自动跳过。", 8000)
        except (OSError, ValueError) as exc:
            self.statusBar().showMessage(f"导入失败：{exc}", 8000)

    def backup_data(self):
        if self.backup_job:
            self.statusBar().showMessage("备份正在进行，请稍候。", 8000)
            return
        destination = QFileDialog.getExistingDirectory(self, "选择备份保存目录", str(self.data))
        if not destination:
            return
        if not self.practice.save() or not self.exam.save():
            self.statusBar().showMessage("当前作答未成功保存，已暂停备份，请检查后重试。", 8000)
            return
        self.backup_job = BackupJob(self.repo.root, self.data, Path(destination))
        self.backup_job.signals.result.connect(self.backup_ready)
        self.statusBar().showMessage("正在备份资料与学习记录…")
        QThreadPool.globalInstance().start(self.backup_job)

    def backup_ready(self, result):
        self.backup_job = None
        path, count, omitted, error = result
        if error:
            self.statusBar().showMessage("备份失败，请查看错误。", 8000)
            QMessageBox.warning(self, "备份失败", error)
            return
        self.statusBar().showMessage("备份已完成并通过校验。", 8000)
        missing = "\n未包含：" + "、".join(omitted) if omitted else ""
        QMessageBox.information(self, "备份完成", f"{path}\n已校验 {count} 个文件。{missing}")

    def restore_data(self):
        if self.restore_job:
            self.statusBar().showMessage('备份检查或恢复正在进行，请稍候。', 8000)
            return
        archive, _ = QFileDialog.getOpenFileName(self, '选择备份归档', str(self.data), '备份归档 (*.zip)')
        if not archive:
            return
        parent = QFileDialog.getExistingDirectory(self, '选择恢复目录的上级文件夹', str(self.data.parent))
        if not parent:
            return
        name, accepted = QInputDialog.getText(self, '恢复到新目录', '输入要创建的文件夹名称：', text='行测资料恢复')
        name = name.strip()
        if not accepted:
            return
        if not name or name in {'.', '..'} or any(char in name for char in '/\\:'):
            QMessageBox.warning(self, '恢复目录无效', '请输入不含路径分隔符的文件夹名称。')
            return
        destination = Path(parent) / name
        if destination.exists():
            QMessageBox.warning(self, '恢复目录已存在', '请选择尚不存在的新目录。')
            return
        protected = [self.repo.root / part for part in ('knowledge', 'questions', 'schemas', 'drafts')]
        protected += [self.data / 'review-queue', self.data / 'file-transactions']
        if any(destination.resolve().is_relative_to(path.resolve()) for path in protected):
            QMessageBox.warning(self, '恢复目录无效', '恢复目录不能放入当前知识、题库、草稿或审核目录中。')
            return
        self.restore_job = RestoreJob(Path(archive), destination)
        self.restore_job.signals.result.connect(self.restore_ready)
        self.statusBar().showMessage('正在校验备份…')
        QThreadPool.globalInstance().start(self.restore_job)

    def restore_ready(self, result):
        self.restore_job = None
        applied, archive, destination, manifest, error = result
        if error:
            self.statusBar().showMessage('备份检查或恢复失败。', 8000)
            QMessageBox.warning(self, '恢复失败', error)
            return
        if applied:
            self.statusBar().showMessage('备份已恢复到新目录。', 8000)
            QMessageBox.information(self, '恢复完成', f'恢复目录：{destination}\n下次启动时可选择该目录作为资料根目录。')
            return
        names = manifest['sha256']
        drafts = sum(name.startswith('drafts/') for name in names)
        has_database = 'data/user.sqlite3' in names
        summary = (f'归档校验通过，共 {len(names)} 个文件，草稿 {drafts} 个，'
                   f"{'包含' if has_database else '不包含'}学习数据库。\n"
                   f'将恢复到新目录：{destination}\n确认恢复？')
        if QMessageBox.question(self, '确认恢复', summary) != QMessageBox.StandardButton.Yes:
            self.statusBar().showMessage('已取消恢复。', 8000)
            return
        self.restore_job = RestoreJob(archive, destination, apply=True, expected_manifest=manifest)
        self.restore_job.signals.result.connect(self.restore_ready)
        self.statusBar().showMessage('正在恢复备份…')
        QThreadPool.globalInstance().start(self.restore_job)

    def module_changed(self, index):
        if not self.save_before_leaving(self.tabs.currentWidget()):
            self.module.blockSignals(True)
            self.module.setCurrentIndex(self.last_module_index)
            self.module.blockSignals(False)
            return
        self.last_module_index = index
        self.switch_view()

    def save_before_leaving(self, widget):
        if widget is self.practice:
            return self.practice.save() and self.practice.detach_editor()
        if widget is self.exam:
            return self.exam.save()
        return True

    def _panel_reloaders(self):
        return {
            self.home: self.home.reload,
            self.workbench: self.workbench.refresh,
            self.question_bank: self.question_bank.reload,
            self.drill_panel: self.drill_panel.reload,
            self.recognition_panel: self.recognition_panel.reload,
            self.method_panel: self.method_panel.reload,
            self.practice: self.practice.reload,
            self.exam: self.exam.reload,
            self.learning: self.learning.reload,
            self.review: self.review.reload,
            self.settings_panel: self.settings_panel.reload,
        }

    def switch_view(self, *_):
        """Module/drafts/revision changed: reload only the visible panel.

        Hidden panels used to rebuild in full on every switch (handbook
        tree + markdown, question search, exam papers, history/analytics)
        even though nobody was looking at them; they are marked dirty and
        reload once when their tab is next opened (tab_changed).
        """
        self.settings.setValue("module", self.module.currentData())
        reloaders = self._panel_reloaders()
        self._dirty_panels = set(reloaders)
        current = self.tabs.currentWidget()
        if current in reloaders:
            reloaders[current]()
            self._dirty_panels.discard(current)

    def sync_nav(self, *_):
        # currentChanged carries the originally requested index; a rejected switch
        # rolls the stack back inside tab_changed, so always read the live index.
        self.nav.set_current(self.tabs.currentIndex())

    def tab_changed(self, index):
        previous = self.tabs.widget(self.active_tab)
        target = self.tabs.widget(index)
        blocked = (target is self.practice and self.practice.question
                   and not self.practice.can_practice(self.practice.question['id']))
        if blocked or (previous is not target and not self.save_before_leaving(previous)):
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(self.active_tab)
            self.tabs.blockSignals(False)
            self.nav.set_current(self.active_tab)
            if blocked:
                self.statusBar().showMessage('当前训练题属于尚未交卷的模考。', 8000)
            elif previous is not target:
                self.statusBar().showMessage('当前页面的作答尚未保存，已留在原页面。', 8000)
            return
        self.active_tab = index
        if previous is self.practice:
            self.practice.exercise_context = None
            self.training_origin = None
            self.practice.return_learning.setEnabled(False)
            self.practice.reload()
        self.refresh_recovery_notice()
        self.refresh_projection_notice()
        current = self.tabs.currentWidget()
        if current in self._dirty_panels:
            # Stale from a module/drafts/revision switch while hidden:
            # one full reload now, not the legacy entry reload on top.
            # Method/recognition/drill reload in their own showEvent.
            self._dirty_panels.discard(current)
            if current not in (self.method_panel, self.recognition_panel,
                               self.drill_panel):
                self._panel_reloaders()[current]()
        elif current is self.home:
            self.home.reload()
        elif current is self.workbench:
            self.workbench.refresh_visible_view()
        elif current is self.question_bank:
            self.question_bank.reload()
        elif current is self.learning:
            self.learning.reload()

    def refresh_recovery_notice(self):
        from .file_transactions import pending
        # Called on every tab switch; records() re-reads and re-parses
        # every proposal JSON. Skip while the queue/transaction dirs are
        # unchanged (name+mtime+size stamp).
        stamp = []
        for folder in (self.data / 'review-queue', self.data / 'file-transactions'):
            try:
                stamp.extend(sorted(
                    (entry.name, entry.stat().st_mtime_ns, entry.stat().st_size)
                    for entry in folder.iterdir()))
            except OSError:
                stamp.append((str(folder), None, None))
        stamp = tuple(stamp)
        if stamp == self._recovery_stamp:
            return
        self._recovery_stamp = stamp
        transactions = pending(self.data / 'file-transactions')
        try:
            proposals = [item for item in self.review.service.records() if item.get('status') == 'applying']
        except (OSError, ValueError, KeyError):
            proposals = []
        notices = []
        if transactions:
            notices.append(f'{len(transactions)} 个未完成写入事务')
        if proposals:
            notices.append(f'{len(proposals)} 个状态待核对的提案')
        self.recovery_warning.setText(
            f"发现{'、'.join(notices)}，请在「内容审核」中检查。" if notices else '')
        self.recovery_warning.setVisible(bool(notices))

    def refresh_projection_notice(self):
        message = desktop_status(self.repo)
        self.projection_warning.setText(message)
        self.projection_warning.setVisible(bool(message))

    def open_review(self):
        self.tabs.setCurrentWidget(self.learning)

    def open_memory_cards(self):
        self.tabs.setCurrentWidget(self.learning)
        self.learning.tabs.setCurrentWidget(self.learning.memory_page)

    def open_drill(self, kind, identifier):
        """Create a frozen drill set from a paper, slot, node or strategy."""
        creators = {"paper": self.drills.create_from_paper,
                    "occurrence": self.drills.create_from_occurrence,
                    "node": self.drills.create_from_node,
                    "strategy": self.drills.create_from_strategy}
        create = creators.get(kind)
        if create is None:
            self.statusBar().showMessage("未知的题集来源。", 8000)
            return
        try:
            state = create(identifier, drafts=self.drafts.isChecked())
        except (KeyError, ValueError) as error:
            self.statusBar().showMessage(f"无法组成题集：{error}", 12000)
            return
        self.tabs.setCurrentWidget(self.drill_panel)
        self.drill_panel.show_set(state["id"])
        self.statusBar().showMessage(f"已组成题集：{state['title']}（{state['total']} 个题位）", 8000)

    def record_drill(self, question_id, correct):
        """Refresh the UI after the attempt and its position were saved together."""
        if not self.active_drill:
            return
        set_id, position, attempt = self.active_drill
        if attempt != self.practice.attempt:
            return
        self.active_drill = None
        try:
            state = self.drills.state(set_id)
        except (KeyError, ValueError, sqlite3.Error) as error:
            self.statusBar().showMessage(f"暂时无法读取题集进度：{error}", 10000)
            return
        self.drill_panel.set_id = set_id
        self.drill_panel.reload()
        left = sum(1 for entry in state["items"] if entry["state"] == "pending")
        self.statusBar().showMessage(
            f"第 {position} 题已记入题集，剩余 {left} 个题位。", 8000)

    def open_training(self, identifier, *, retry=False, drill=None, recognition=None):
        if not self.practice.can_practice(identifier):
            self.statusBar().showMessage('这道题属于尚未交卷的模考。', 8000)
            return
        if not self.save_before_leaving(self.tabs.currentWidget()):
            return
        origin = None
        if self.tabs.currentWidget() is self.workbench and self.knowledge.snapshot:
            from .learning.exercises import ExerciseContext
            snapshot, scope = self.knowledge.snapshot, self.knowledge.scope
            ids = tuple(item['id'] for item in snapshot.exercises(scope))
            if identifier not in ids:
                self.statusBar().showMessage('题目已不在当前学习范围，请重新选择。', 8000)
                return
            origin = ExerciseContext(scope, snapshot.revision, ids, self.knowledge.selection_key,
                                     self.settings.value(f"learning/anchors/{self.knowledge.current}", ""))
        question = self.repo.get('question', identifier, drafts=self.drafts.isChecked())
        if not question:
            self.statusBar().showMessage('当前题目不可用，原作答记录仍然保留。', 8000)
            return
        index = self.module.findData(question['module'])
        if index >= 0:
            self.module.setCurrentIndex(index)
        self.practice.exercise_context = origin
        # Batch filter resets: each used to trigger its own full reload
        # (search + 4 combos) before the explicit one below.
        fields = (self.practice.search, self.practice.difficulty,
                  self.practice.source_filter, self.practice.knowledge_filter,
                  self.practice.progress_filter)
        for field in fields:
            field.blockSignals(True)
        try:
            self.practice.search.setText(identifier)
            self.practice.difficulty.setCurrentIndex(0)
            self.practice.source_filter.setCurrentIndex(0)
            self.practice.knowledge_filter.clear()
            self.practice.progress_filter.setCurrentIndex(0)
        finally:
            for field in fields:
                field.blockSignals(False)
        self.practice.reload()
        for row in range(self.practice.questions.count()):
            item = self.practice.questions.item(row)
            if item.data(ROLE) == identifier:
                if self.practice.open_question(item, retry=retry, drill=drill, recognition=recognition):
                    self.practice.questions.setCurrentRow(row)
                    self.tabs.setCurrentWidget(self.practice)
                    if self.tabs.currentWidget() is self.practice:
                        self.active_drill = (*drill, self.practice.attempt) if drill else None
                        self.training_origin = origin
                        self.practice.return_learning.setEnabled(bool(origin))
                        if origin:
                            self.practice.search.blockSignals(True)
                            self.practice.search.clear()
                            self.practice.search.blockSignals(False)
                            allowed = set(origin.question_ids)
                            visible = self.repo.search('question', module=origin.scope.module,
                                                       drafts=self.drafts.isChecked(), limit=-1,
                                                       matches=lambda candidate: candidate['id'] in allowed)
                            position = next((i for i, candidate in enumerate(visible)
                                             if candidate['id'] == identifier), 0)
                            self.practice.page_index = position // self.practice.PAGE_SIZE
                            self.practice.reload()
                            for position in range(self.practice.questions.count()):
                                if self.practice.questions.item(position).data(ROLE) == identifier:
                                    self.practice.questions.setCurrentRow(position)
                                    break
                else:
                    self.practice.exercise_context = self.training_origin
                    self.practice.reload()
                return
        self.practice.exercise_context = self.training_origin
        self.statusBar().showMessage('当前题目不可用，原作答记录仍然保留。', 8000)

    def return_to_reading(self):
        if not self.training_origin:
            return
        origin = self.training_origin
        attempt = self.practice.attempt
        if self.activate_workbench():
            self.set_module(origin.scope.module)
            self.knowledge.select_key(origin.selection)
            self.workbench.views.setCurrentWidget(self.knowledge)
            notices = []
            if self.knowledge.selection_key != origin.selection:
                notices.append('原教材位置已不可用')
            elif origin.anchor and not self.knowledge.open_anchor(origin.anchor):
                notices.append('原段落已更新')
            if attempt:
                try:
                    state = self.practice.training.resume(attempt)
                    result = self.practice.training.attempt_detail(attempt, drafts=self.drafts.isChecked()) if state['submitted'] else None
                    if result:
                        summary = '回答正确' if result['correct'] else '回答错误'
                    else:
                        summary = '已提交' if state['submitted'] else '未提交，可继续作答'
                    notices.append(f'{state["question"]["id"]} · {summary}')
                except (OSError, ValueError, KeyError, sqlite3.Error):
                    notices.append('暂时无法读取本次作答结果')
            if notices:
                self.statusBar().showMessage(' · '.join(notices), 8000)

    def open_catalog(self):
        """One-step route from the home page to readable textbook content."""
        if self.activate_workbench():
            self.workbench.views.setCurrentWidget(self.knowledge)

    def open_knowledge(self, identifier, *, anchor=None):
        node = self.repo.get('node', identifier, drafts=self.drafts.isChecked())
        if not node:
            self.statusBar().showMessage('知识节点不可用，请刷新资料或检查内容状态。', 8000)
            return
        if self.activate_workbench():
            self.workbench.open_node(node["meta"]["id"], node["meta"]["module"])
            if anchor and not self.knowledge.open_anchor(anchor):
                self.statusBar().showMessage("未找到指定章节，已打开完整笔记。", 6000)

    def resume_reading(self, item):
        self.open_knowledge(item['node_id'], anchor=item.get('anchor') or None)
        if self.tabs.currentWidget() is self.workbench and item.get('chapter_id'):
            self.knowledge.select_key((item['chapter_id'], item['node_id']))
            if item.get('anchor'):
                self.knowledge.open_anchor(item['anchor'])

    def set_module(self, module):
        index = self.module.findData(module)
        if index >= 0:
            self.module.setCurrentIndex(index)

    def activate_workbench(self):
        self.tabs.setCurrentWidget(self.workbench)
        return self.tabs.currentWidget() is self.workbench

    def open_learning_view(self, index):
        if self.activate_workbench():
            self.workbench.views.setCurrentIndex(index)

    def focus_learning_search(self):
        if self.activate_workbench():
            self.workbench.views.setCurrentWidget(self.knowledge)
            self.knowledge.search.setFocus()
            self.knowledge.search.selectAll()

    def refresh(self, *, full=False):
        if self.job:
            self.refresh_pending = True
            self.refresh_full = self.refresh_full or full
            return
        full = self.refresh_full or full
        self.refresh_full = False
        self.refresh_pending = False
        self.job = IndexJob(self.repo, full)
        self.job.signals.result.connect(self.index_ready)
        QThreadPool.globalInstance().start(self.job)

    # Periodic re-arm is only a safety net for missed watcher events or
    # temporary watch limits: directory events already re-arm on change,
    # and the 30s index refresh below hashes sources in the background, so
    # content edits are detected every tick regardless. Re-scanning the
    # whole source tree on the UI thread every tick froze clicks, so the
    # safety net runs every tenth tick (about five minutes).
    REARM_EVERY_TICKS = 10

    def refresh_sources(self):
        self._refresh_ticks = getattr(self, "_refresh_ticks", 0) + 1
        if self._refresh_ticks % MainWindow.REARM_EVERY_TICKS == 0:
            self.watcher.rearm()
        self.refresh()

    def index_ready(self, status):
        self.job = None
        if status.errors:
            self.statusBar().showMessage(f"资料更新失败，保留上一可用索引。{status.errors[0]}")
            logging.warning("Invalid catalogue: %s", status.errors[0])
        else:
            self.statusBar().showMessage(f"索引修订 {status.revision} · 本地资料")
        if status.revision != self.revision:
            self.revision = status.revision
            self.switch_view()
        self.refresh_projection_notice()
        if self.refresh_pending:
            self.refresh()

    def closeEvent(self, event):
        if not self.practice.save() or not self.exam.save() or not self.practice.detach_editor():
            event.ignore()
            return
        self.settings.setValue('window/geometry', self.saveGeometry())
        self.timer.stop()
        self.watcher.stop()
        super().closeEvent(event)


def run(root, data, smoke, screenshot=None):
    app = QApplication.instance() or QApplication(sys.argv[:1])
    settings = QSettings(str(data / "desktop.ini"), QSettings.Format.IniFormat)
    app.setProperty("xcBackground", settings.value("background", "classic"))
    theme.set_dark(app, settings.value("dark", False, type=bool))
    lock = QLockFile(str(data / "desktop.lock"))
    if not lock.tryLock(0):
        message = "该数据目录已在另一个行测研习室窗口中打开。"
        if smoke:
            print(message, file=sys.stderr)
        else:
            QMessageBox.warning(None, "数据目录正在使用", message)
        return 2
    window = MainWindow(root, data)
    window.show()
    if smoke:
        retries = 0

        def check():
            nonlocal retries
            if not window.revision and retries < 80:
                retries += 1
                QTimer.singleShot(100, check)
                return
            checks = [window.isVisible(), window.revision > 0, window.module.count() == 6]
            window.drafts.setChecked(True)
            window.open_learning_view(0)
            for index in range(window.module.count()):
                window.module.setCurrentIndex(index)
                # Hidden panels reload lazily on entry; navigate like a
                # user instead of reading stale hidden state.
                window.tabs.setCurrentWidget(window.workbench)
                if not window.knowledge.current:
                    window.knowledge.next.click()
                checks.append(bool(window.knowledge.current))
                window.tabs.setCurrentWidget(window.practice)
                checks.append(window.practice.questions.count() > 0)
            window.module.setCurrentIndex(window.module.findData("quantitative"))
            for index in range(window.practice.questions.count()):
                item = window.practice.questions.item(index)
                if item.data(ROLE) == "Q-ORIGINAL-NA-000001":
                    window.practice.open_question(item, retry=True)
                    if window.practice.inputs:
                        window.practice.inputs[0].setText("6")
                        window.practice.submit()
                        checks.append("回答正确" in window.practice.stem.native.toPlainText())
                    break
            else:
                checks.append(False)
            window.tabs.setCurrentWidget(window.exam)
            if window.exam.papers.count():
                window.exam.start()
                checks.append(bool(window.exam.state and len(window.exam.state["questions"]) == 6))
            else:
                checks.append(False)
            if screenshot:
                window.tabs.setCurrentWidget(window.practice)
                checks.append(window.grab().save(str(screenshot)))
            print(f"desktop smoke：{sum(checks)}/{len(checks)}，索引修订 {window.revision}", flush=True)
            window.close()
            app.exit(0 if all(checks) else 1)

        QTimer.singleShot(100, check)
    return app.exec()
