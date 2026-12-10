"""Qt Widgets application shell for the shared Vault and training services."""
import json
import logging
import re
import sys
from pathlib import Path

from PySide6.QtCore import QLockFile, QRunnable, Qt, QSettings, QThreadPool, QTimer, QUrl, QObject, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QSplitter, QStackedWidget, QTabWidget,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from scripts.catalog import MODULES
from . import theme
from .obsidian import Link, ObsidianLink, note_is_open
from .render import mathml
from .katex_renderer import document as katex_document
from .repository import IndexStatus, Repository
from .rich_text import RichText, offline_view, read_raster
from .source_watcher import SourceWatcher

ROLE = Qt.ItemDataRole.UserRole


def placeholder(text):
    """A non-selectable hint row for empty lists."""
    item = QListWidgetItem(text)
    item.setFlags(Qt.ItemFlag.NoItemFlags)
    return item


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
    def __init__(self, archive, destination, apply=False):
        super().__init__()
        self.archive, self.destination, self.apply = archive, destination, apply
        self.signals = IndexSignals()

    def run(self):
        from scripts.backup_v2_baseline import extract_archive, verify
        try:
            manifest = extract_archive(self.archive, self.destination) if self.apply else verify(self.archive)
            result = (self.apply, self.archive, self.destination, manifest, None)
        except Exception as exc:
            logging.exception('Restore failed')
            result = (self.apply, self.archive, self.destination, None, str(exc))
        self.signals.result.emit(result)


class KnowledgePanel(QWidget):
    def __init__(self, repo, module, drafts, settings):
        super().__init__()
        self.repo, self.module, self.drafts = repo, module, drafts
        self.current = None
        self.current_formula = ""
        self.obsidian_link = ObsidianLink()
        self.pending_note = None
        self.pending_vault = ""
        self.pending_tries = 0
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索标题、正文或稳定 ID")
        self.search.textChanged.connect(self.reload)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabel("知识目录")
        self.tree.currentItemChanged.connect(self.show_item)
        left = QWidget()
        columns = QVBoxLayout(left)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(8)
        columns.addWidget(self.search)
        columns.addWidget(self.tree)

        self.heading = QLabel("知识中心")
        self.heading.setObjectName("PageTitle")
        self.heading.setTextFormat(Qt.TextFormat.PlainText)
        self.badge = QLabel()
        self.badge.setObjectName("BadgePending")
        self.badge.hide()
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(9)
        title_row.addWidget(self.heading)
        title_row.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignVCenter)
        title_row.addStretch()
        self.body = RichText(resolve_node=self.resolve_markdown_link)
        self.body.node_clicked.connect(lambda identifier: self.window().open_knowledge(identifier))
        self.formula = offline_view(self)
        self.formula.setMaximumHeight(320)
        self.formula.setMinimumHeight(46)
        self.formula_source = QLabel()
        self.formula_source.setTextFormat(Qt.TextFormat.PlainText)
        self.formula_source.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.formula_source.setWordWrap(True)
        self.formula_view = QStackedWidget()
        self.formula_view.addWidget(self.formula)
        self.formula_view.addWidget(self.formula_source)
        self.formula.loadFinished.connect(self.formula_loaded)
        self.formula.page().renderProcessTerminated.connect(lambda *_: self.formula_loaded(False))
        self.formula_card = QFrame()
        self.formula_card.setObjectName("FormulaCard")
        card_layout = QVBoxLayout(self.formula_card)
        card_layout.setContentsMargins(1, 1, 1, 1)
        card_layout.addWidget(self.formula_view)
        self.formula_card.hide()
        self.copy = QPushButton("复制 LaTeX")
        self.copy.setProperty("variant", "ghost")
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText(self.current_formula))
        self.obsidian = QPushButton("在 Obsidian 中打开")
        self.obsidian.setProperty("variant", "primary")
        self.obsidian.clicked.connect(self.open_obsidian)
        self.vault_folder = QPushButton("打开 Vault 文件夹")
        self.vault_folder.setProperty("variant", "ghost")
        self.vault_folder.clicked.connect(self.open_vault_folder)
        self.local = QPushButton("在本地编辑器中打开")
        self.local.setProperty("variant", "ghost")
        self.local.clicked.connect(self.open_local)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(8)
        for button in (self.copy, self.obsidian, self.vault_folder, self.local):
            buttons.addWidget(button)
        buttons.addStretch()
        reader = QWidget()
        content = QVBoxLayout(reader)
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(10)
        content.addLayout(title_row)
        content.addWidget(self.formula_card)
        content.addLayout(buttons)
        content.addWidget(self.body)
        self.links = QListWidget()
        self.links.setWordWrap(True)
        self.links.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.links.itemActivated.connect(self.follow_link)
        related = QWidget()
        sidebar = QVBoxLayout(related)
        sidebar.setContentsMargins(0, 0, 0, 0)
        sidebar.setSpacing(8)
        caption = QLabel("关联与反向链接")
        caption.setObjectName("SectionTitle")
        sidebar.addWidget(caption)
        sidebar.addWidget(self.links)
        split = QSplitter()
        for panel in (left, reader, related):
            split.addWidget(panel)
        split.setSizes([252, 650, 240])
        old_state = settings.value("knowledge/splitter")
        if old_state:
            split.restoreState(old_state)
        split.splitterMoved.connect(lambda *_: settings.setValue("knowledge/splitter", split.saveState()))
        QVBoxLayout(self).addWidget(split)

    def reload(self, *_):
        selected = self.current
        module = self.module()
        matches = self.repo.search("node", self.search.text(), module, drafts=self.drafts(), limit=-1)
        available = {node["meta"]["id"]: node for node in matches}
        self.tree.clear()
        current_item = first = None
        for entry in self.repo.tree():
            if entry["id"] != module:
                continue
            for category in entry["categories"]:
                category_item = QTreeWidgetItem([category["name"]])
                for model in category["models"]:
                    model_item = QTreeWidgetItem([model["name"]])
                    for leaf in model["nodes"]:
                        nid = leaf["id"]
                        node = available.get(nid)
                        if not node and (leaf["status"] != "candidate" or not self.drafts() or self.search.text()):
                            continue
                        label = leaf["name"]
                        if leaf["status"] != "published":
                            label += " · " + ("候选" if not node else "待审核")
                        item = QTreeWidgetItem([label])
                        model_item.addChild(item)
                        if node:
                            item.setData(0, ROLE, nid)
                            first = first or item
                            if nid == selected:
                                current_item = item
                        else:
                            item.setDisabled(True)
                    if model_item.childCount():
                        category_item.addChild(model_item)
                if category_item.childCount():
                    self.tree.addTopLevelItem(category_item)
        self.tree.expandAll()
        chosen = current_item or first
        if chosen:
            self.tree.setCurrentItem(chosen)
        else:
            self.show_item(None)

    def show_item(self, item, *_):
        self.current = item.data(0, ROLE) if item else None
        node = self.repo.get("node", self.current, drafts=self.drafts()) if self.current else None
        self.links.clear()
        for button in (self.obsidian, self.local):
            button.setEnabled(bool(node))
        if not node:
            self.heading.setText("暂无可读知识")
            self.body.setPlainText("可在顶部打开草稿预览，或切换模块、调整搜索条件。")
            self.badge.hide()
            self.formula_card.hide()
            self.copy.hide()
            return
        meta = node["meta"]
        self.heading.setText(meta["title"])
        published = meta["status"] == "published"
        self.badge.setText("已发布" if published else "待审核")
        self.badge.setObjectName("BadgePublished" if published else "BadgePending")
        self.badge.style().unpolish(self.badge)
        self.badge.style().polish(self.badge)
        self.badge.show()
        body = re.sub(r"^\s*#\s+" + re.escape(meta["title"]) + r"\s*\n", "", node["body"], count=1)
        self.body.markdown(body, attachment=self.knowledge_image)
        formulas = meta["formulas"]
        self.current_formula = "\n".join(formula["latex"] for formula in formulas)
        if formulas:
            preview = self.current_formula[:500]
            if len(self.current_formula) > len(preview):
                preview += "\n… 使用「复制 LaTeX」查看完整公式。"
            self.formula_source.setText("正在加载离线公式。\n" + preview)
            self.formula_view.setCurrentWidget(self.formula_source)
            self.formula.page().setBackgroundColor(
                QColor(theme.tokens(theme.current_dark())["surface"]))
            self.formula.setHtml(formula_html([formula["latex"] for formula in formulas],
                                              theme.current_dark()))
            rows = sum(max(1, formula['latex'].count('\\\\') + 1) for formula in formulas)
            self.formula.setFixedHeight(min(320, max(60, 35 + 34 * rows)))
        self.formula_card.setVisible(bool(formulas))
        self.copy.setVisible(bool(formulas))
        forward, backward = self.repo.links(self.current, drafts=self.drafts())
        for prefix, links in (("关联", forward), ("反向", backward)):
            for nid in links:
                related = self.repo.get("node", nid, drafts=self.drafts())
                item = QListWidgetItem(f"{prefix} · {related['meta']['title']}", self.links)
                item.setData(ROLE, nid)
        for qid in meta["question_ids"]:
            if self.repo.get("question", qid, drafts=self.drafts()):
                item = QListWidgetItem(f"关联题目 · {qid}", self.links)
                item.setData(ROLE, qid)
                item.setData(ROLE + 1, 'question')

    def formula_loaded(self, ok):
        if ok:
            self.formula_view.setCurrentWidget(self.formula)
        else:
            self.formula_source.setText(self.formula_source.text().replace(
                "正在加载离线公式。", "离线公式暂不可渲染，以下为 LaTeX 源码。", 1))
            self.formula_view.setCurrentWidget(self.formula_source)

    def apply_theme(self):
        """Re-render the formula block so its colours follow the theme."""
        self.show_item(self.tree.currentItem())

    def resolve_markdown_link(self, reference):
        return self.repo.resolve_knowledge_link(self.current, reference, drafts=self.drafts())

    def knowledge_image(self, reference):
        if not reference.startswith('assets/') or '\\' in reference or ':' in reference:
            return None
        base = self.repo.root / 'knowledge' / 'assets'
        try:
            path = (base.parent / reference).resolve()
            if path.is_relative_to(base) and path.is_file() and path.stat().st_size <= 10 * 1024 * 1024:
                return read_raster(path)
        except (OSError, ValueError, RuntimeError):
            pass
        return None

    def follow_link(self, item):
        identifier = item.data(ROLE)
        if not identifier:
            return
        if item.data(ROLE + 1) == 'question':
            self.window().open_training(identifier)
        else:
            self.window().open_knowledge(identifier)

    def open_obsidian(self):
        if not self.current:
            return
        path = self.repo.obsidian_path(self.current, drafts=self.drafts())
        if not path:
            self.window().statusBar().showMessage("找不到这条知识的文件，无法在 Obsidian 中打开。", 8000)
            return
        result = self.obsidian_link.uri(path)
        if not isinstance(result, Link):
            self.window().statusBar().showMessage(
                f"未在 Obsidian 中打开：{result.reason}。可改用「打开 Vault 文件夹」或「在本地编辑器中打开」。", 12000)
            return
        if not QDesktopServices.openUrl(QUrl(result.uri)):
            self.window().statusBar().showMessage("无法唤起 Obsidian，请确认已安装并注册 obsidian:// 协议。", 12000)
            return
        self.pending_note, self.pending_vault, self.pending_tries = path.stem, result.vault.name, 0
        self.window().statusBar().showMessage(f"已请求 Obsidian 打开 {path.stem}，正在确认窗口…", 4000)
        QTimer.singleShot(600, self.confirm_obsidian)

    def confirm_obsidian(self):
        if not self.pending_note:
            return
        if note_is_open(self.pending_note):
            self.window().statusBar().showMessage(
                f"已在 Obsidian 打开 {self.pending_note}（Vault：{self.pending_vault}）。", 8000)
            self.pending_note = None
        elif self.pending_tries < 12:
            self.pending_tries += 1
            QTimer.singleShot(700, self.confirm_obsidian)
        else:
            self.window().statusBar().showMessage(
                f"未检测到 Obsidian 打开 {self.pending_note} 的窗口。请确认该 Vault 已在 Obsidian 中打开后重试。", 12000)
            self.pending_note = None

    def open_vault_folder(self):
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.repo.root / "knowledge"))):
            self.window().statusBar().showMessage("无法打开 Vault 文件夹。", 8000)

    def open_local(self):
        path = self.repo.obsidian_path(self.current, drafts=self.drafts())
        if path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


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
        self.revision = 0
        self.settings = QSettings(str(data / "desktop.ini"), QSettings.Format.IniFormat)
        self.setWindowTitle("行测研习室")
        self.resize(1180, 760)
        geometry = self.settings.value('window/geometry')
        if geometry:
            self.restoreGeometry(geometry)
        self.module = QComboBox()
        for key, (label, _, _) in MODULES.items():
            self.module.addItem(label, key)
        self.module.setCurrentIndex(max(0, self.module.findData(self.settings.value("module", "quantitative"))))
        self.drafts = QCheckBox("查看待审核内容")
        self.reload_button = QPushButton("刷新资料索引")
        self.reload_button.setProperty("variant", "ghost")
        self.reload_button.clicked.connect(lambda: self.refresh(full=True))
        controls = QHBoxLayout()
        controls.setContentsMargins(12, 8, 12, 8)
        controls.setSpacing(10)
        controls.addWidget(QLabel("模块"))
        controls.addWidget(self.module)
        controls.addWidget(self.drafts)
        controls.addStretch()
        controls.addWidget(self.reload_button)
        toolbar = QWidget()
        toolbar.setObjectName("Toolbar")
        toolbar.setLayout(controls)
        self.recovery_warning = QLabel()
        self.recovery_warning.setWordWrap(True)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("MainTabs")
        self.tabs.setDocumentMode(True)
        self.knowledge = KnowledgePanel(self.repo, self.module.currentData, self.drafts.isChecked, self.settings)
        self.practice = PracticePanel(root, data, self.repo, self.module.currentData, self.drafts.isChecked, self.settings)
        self.question_bank = QuestionBankPanel(self.repo, self.practice.training, self.module.currentData,
                                               self.drafts.isChecked, self.open_training)
        self.reference = ReferencePanel(self.repo, self.module.currentData, self.drafts.isChecked,
                                        self.open_knowledge, self.practice.training)
        self.graph = GraphPanel(self.repo, self.module.currentData, self.drafts.isChecked, self.open_knowledge)
        self.exam = ExamPanel(self.practice, self.repo, self.drafts.isChecked)
        self.learning = LearningPanel(self.practice, self.module.currentData, self.drafts.isChecked)
        self.review = ReviewPanel(root, data, self.repo)
        self.home = HomePanel(self.practice.training, self.module.currentData, self.drafts.isChecked,
                              self.open_training, self.open_review, self.open_memory_cards,
                              repository=self.repo, open_knowledge=self.open_knowledge, settings=self.settings)
        self.settings_panel = SettingsPanel(
            self.repo.root, self.data, self.settings,
            xournal_path=lambda: self.practice.scratch.exe,
            choose_xournal=self.practice.choose_xournal, check_obsidian=self.check_obsidian,
            backup=self.backup_data, restore=self.restore_data, refresh=self.refresh, set_dark=self.set_dark)
        self.practice.xournal_configured.connect(lambda *_: self.settings_panel.reload())
        self.tabs.addTab(self.home, "学习首页")
        self.tabs.addTab(self.knowledge, "知识中心")
        self.tabs.addTab(self.reference, "公式与规则")
        self.tabs.addTab(self.graph, "知识关系")
        self.tabs.addTab(self.question_bank, "题库")
        self.tabs.addTab(self.practice, "专项训练")
        self.tabs.addTab(self.exam, "模拟考试")
        self.tabs.addTab(self.learning, "复习与分析")
        self.tabs.addTab(self.review, "内容审核")
        self.tabs.addTab(self.settings_panel, "系统设置")
        self.tabs.currentChanged.connect(self.tab_changed)
        host = QWidget()
        host.setObjectName("Root")
        layout = QVBoxLayout(host)
        layout.setContentsMargins(14, 12, 14, 10)
        layout.setSpacing(10)
        layout.addWidget(toolbar)
        layout.addWidget(self.recovery_warning)
        layout.addWidget(self.tabs)
        self.setCentralWidget(host)
        self.module.currentIndexChanged.connect(self.switch_view)
        self.drafts.toggled.connect(self.switch_view)
        self.theme_action = self.menuBar().addMenu("视图").addAction("深色主题")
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

    def set_dark(self, dark):
        theme.set_dark(QApplication.instance(), dark)
        self.settings.setValue("dark", dark)
        if hasattr(self, 'theme_action'):
            self.theme_action.blockSignals(True)
            self.theme_action.setChecked(bool(dark))
            self.theme_action.blockSignals(False)
        if hasattr(self, 'settings_panel'):
            self.settings_panel.sync_theme(dark)
        self.knowledge.apply_theme()
        self.reference.details.apply_theme()
        self.question_bank.detail.apply_theme()
        self.learning.card_answer.apply_theme()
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
        self.restore_job = RestoreJob(archive, destination, apply=True)
        self.restore_job.signals.result.connect(self.restore_ready)
        self.statusBar().showMessage('正在恢复备份…')
        QThreadPool.globalInstance().start(self.restore_job)

    def switch_view(self, *_):
        self.settings.setValue("module", self.module.currentData())
        self.knowledge.reload()
        if self.tabs.currentWidget() is self.reference:
            self.reference.reload()
        if self.tabs.currentWidget() is self.graph:
            self.graph.reload()
        self.practice.reload()
        self.question_bank.reload()
        self.settings_panel.reload()
        self.exam.reload()
        self.learning.reload()
        self.home.reload()

    def tab_changed(self, *_):
        self.refresh_recovery_notice()
        if self.tabs.currentWidget() is self.home:
            self.home.reload()
        if self.tabs.currentWidget() is self.reference:
            self.reference.reload()
        if self.tabs.currentWidget() is self.graph:
            self.graph.reload()
        if self.tabs.currentWidget() is self.question_bank:
            self.question_bank.reload()
        if self.tabs.currentWidget() is self.learning:
            self.learning.reload()

    def refresh_recovery_notice(self):
        from .file_transactions import pending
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

    def open_review(self):
        self.tabs.setCurrentWidget(self.learning)

    def open_memory_cards(self):
        self.tabs.setCurrentWidget(self.learning)
        self.learning.tabs.setCurrentWidget(self.learning.memory_page)

    def open_training(self, identifier, *, retry=False):
        question = self.repo.get('question', identifier, drafts=self.drafts.isChecked())
        if not question:
            self.statusBar().showMessage('当前题目不可用，原作答记录仍然保留。', 8000)
            return
        index = self.module.findData(question['module'])
        if index >= 0:
            self.module.setCurrentIndex(index)
        self.practice.search.setText(identifier)
        self.practice.difficulty.setCurrentIndex(0)
        self.practice.source_filter.setCurrentIndex(0)
        self.practice.knowledge_filter.clear()
        self.practice.progress_filter.setCurrentIndex(0)
        self.practice.reload()
        for row in range(self.practice.questions.count()):
            item = self.practice.questions.item(row)
            if item.data(ROLE) == identifier:
                self.practice.open_question(item, retry=retry)
                if self.practice.question and self.practice.question['id'] == identifier:
                    self.practice.questions.setCurrentRow(row)
                    self.tabs.setCurrentWidget(self.practice)
                return
        self.statusBar().showMessage('当前题目不可用，原作答记录仍然保留。', 8000)

    def open_knowledge(self, identifier):
        node = self.repo.get('node', identifier, drafts=self.drafts.isChecked())
        if not node:
            self.statusBar().showMessage('知识节点不可用，请刷新资料或检查内容状态。', 8000)
            return
        self.knowledge.current = identifier
        module_index = self.module.findData(node['meta']['module'])
        if module_index >= 0:
            self.module.setCurrentIndex(module_index)
        self.knowledge.search.clear()
        self.knowledge.reload()
        self.tabs.setCurrentWidget(self.knowledge)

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

    def refresh_sources(self):
        # Re-arm as well as scanning, so missed events or temporary watch limits
        # do not leave newly created paths permanently unwatched.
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
            for index in range(window.module.count()):
                window.module.setCurrentIndex(index)
                checks.append(bool(window.knowledge.current))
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
