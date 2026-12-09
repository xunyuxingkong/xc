"""Qt Widgets application shell for the shared Vault and training services."""
import json
import logging
import re
import sys
from html import escape

from PySide6.QtCore import QByteArray, QLockFile, QRunnable, Qt, QSettings, QThreadPool, QTimer, QUrl, QObject, Signal
from PySide6.QtGui import (
    QColor, QDesktopServices, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument,
)
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QSplitter, QTabWidget,
    QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView

from scripts.catalog import MODULES
from . import theme
from .obsidian import Link, ObsidianLink, note_is_open
from .render import mathml
from .repository import IndexStatus, Repository

ROLE = Qt.ItemDataRole.UserRole


def placeholder(text):
    """A non-selectable hint row for empty lists."""
    item = QListWidgetItem(text)
    item.setFlags(Qt.ItemFlag.NoItemFlags)
    return item


class LocalBrowser(QTextBrowser):
    def __init__(self):
        super().__init__()
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)

    def loadResource(self, resource_type, url):
        return QByteArray()

    def markdown(self, value):
        # The body keeps its formulas as LaTeX; show them as inline code instead of
        # bare $$ delimiters. The rendered block above the text carries the maths.
        value = re.sub(r"\$\$(.+?)\$\$", lambda match: "`" + match.group(1).strip() + "`",
                       value, flags=re.DOTALL)
        self.document().setMarkdown(value, QTextDocument.MarkdownFeature.MarkdownDialectGitHub |
                                    QTextDocument.MarkdownFeature.MarkdownNoHTML)
        self.relax()

    def setPlainText(self, value):
        super().setPlainText(value)
        self.relax()

    def relax(self):
        """Give body text room to breathe: 1.6 line height and block spacing."""
        document = self.document()
        document.setDocumentMargin(4)
        cursor = QTextCursor(document)
        cursor.select(QTextCursor.SelectionType.Document)
        block = QTextBlockFormat()
        block.setLineHeight(160, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
        block.setBottomMargin(7)
        cursor.mergeBlockFormat(block)
        self.tint_formulas()

    def tint_formulas(self):
        """Inline formulas arrive as code spans; colour them like knowledge links."""
        document = self.document()
        ranges = []
        current = document.begin()
        while current.isValid():
            iterator = current.begin()
            while not iterator.atEnd():
                fragment = iterator.fragment()
                if fragment.isValid() and fragment.charFormat().fontFixedPitch():
                    ranges.append((fragment.position(), fragment.length()))
                iterator += 1
            current = current.next()
        if not ranges:
            return
        tint = QTextCharFormat()
        tint.setForeground(QColor(theme.tokens(theme.current_dark())["accent"]))
        tint.setFontWeight(600)
        cursor = QTextCursor(document)
        for start, length in ranges:
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(tint)


class LocalPage(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, main_frame):
        return url.scheme() == "data"


def formula_html(latex_items, dark=False):
    """Centred formula block that inherits the theme colours."""
    values = theme.tokens(dark)
    style = (
        "<meta charset='utf-8'><style>"
        "html,body{margin:0;padding:0;background:__BG__;overflow:hidden;}"
        "body{display:flex;flex-direction:column;justify-content:center;height:100%;"
        "font-family:'Cambria Math','Latin Modern Math',serif;color:__FG__;"
        "font-size:19px;line-height:1.6;text-align:center;}"
        "math{display:block;margin:2px auto;}"
        "</style>"
    ).replace("__BG__", values["surface"]).replace("__FG__", values["text"])
    return style + "".join(mathml(item) for item in latex_items)


class IndexSignals(QObject):
    result = Signal(object)
class IndexJob(QRunnable):
    def __init__(self, repository):
        super().__init__()
        self.repository = repository
        self.signals = IndexSignals()

    def run(self):
        try:
            result = self.repository.refresh()
        except Exception as exc:
            logging.exception("Index refresh failed")
            result = IndexStatus(0, False, (str(exc),))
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
        self.body = LocalBrowser()
        self.formula = QWebEngineView()
        page = LocalPage(self.formula)
        self.formula.setPage(page)
        preferences = page.settings()
        for flag in (QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls,
                     QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls,
                     QWebEngineSettings.WebAttribute.JavascriptEnabled):
            preferences.setAttribute(flag, False)
        self.formula.setMaximumHeight(150)
        self.formula.setMinimumHeight(46)
        self.formula_card = QFrame()
        self.formula_card.setObjectName("FormulaCard")
        card_layout = QVBoxLayout(self.formula_card)
        card_layout.setContentsMargins(1, 1, 1, 1)
        card_layout.addWidget(self.formula)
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
        self.body.markdown(body)
        formulas = meta["formulas"]
        self.current_formula = "\n".join(formula["latex"] for formula in formulas)
        if formulas:
            self.formula.page().setBackgroundColor(
                QColor(theme.tokens(theme.current_dark())["surface"]))
            self.formula.setHtml(formula_html([formula["latex"] for formula in formulas],
                                              theme.current_dark()))
            self.formula.setFixedHeight(min(148, 44 + 34 * len(formulas)))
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
                self.links.addItem(f"关联题目 · {qid}")

    def apply_theme(self):
        """Re-render the formula block so its colours follow the theme."""
        self.show_item(self.tree.currentItem())

    def follow_link(self, item):
        identifier = item.data(ROLE)
        if not identifier:
            return
        node = self.repo.get("node", identifier, drafts=self.drafts())
        if node:
            self.current = identifier
            self.window().module.setCurrentIndex(self.window().module.findData(node["meta"]["module"]))
            self.search.clear()
            self.reload()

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

        self.repo = Repository(root, data / "index.sqlite3")
        self.job = None
        self.revision = 0
        self.settings = QSettings(str(data / "desktop.ini"), QSettings.Format.IniFormat)
        self.setWindowTitle("行测研习室")
        self.resize(1180, 760)
        self.module = QComboBox()
        for key, (label, _, _) in MODULES.items():
            self.module.addItem(label, key)
        self.module.setCurrentIndex(max(0, self.module.findData(self.settings.value("module", "quantitative"))))
        self.drafts = QCheckBox("查看待审核内容")
        self.reload_button = QPushButton("刷新资料索引")
        self.reload_button.setProperty("variant", "ghost")
        self.reload_button.clicked.connect(self.refresh)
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
        self.tabs = QTabWidget()
        self.tabs.setObjectName("MainTabs")
        self.tabs.setDocumentMode(True)
        self.knowledge = KnowledgePanel(self.repo, self.module.currentData, self.drafts.isChecked, self.settings)
        self.practice = PracticePanel(root, data, self.repo, self.module.currentData, self.drafts.isChecked)
        self.exam = ExamPanel(self.practice, self.repo, self.drafts.isChecked)
        self.learning = LearningPanel(self.practice, self.module.currentData, self.drafts.isChecked)
        self.review = ReviewPanel(root, data, self.repo)
        self.tabs.addTab(self.knowledge, "知识中心")
        self.tabs.addTab(self.practice, "题库与专项训练")
        self.tabs.addTab(self.exam, "模拟考试")
        self.tabs.addTab(self.learning, "复习与分析")
        self.tabs.addTab(self.review, "提案审核")
        self.tabs.currentChanged.connect(lambda _: self.learning.reload())
        host = QWidget()
        host.setObjectName("Root")
        layout = QVBoxLayout(host)
        layout.setContentsMargins(14, 12, 14, 10)
        layout.setSpacing(10)
        layout.addWidget(toolbar)
        layout.addWidget(self.tabs)
        self.setCentralWidget(host)
        self.module.currentIndexChanged.connect(self.switch_view)
        self.drafts.toggled.connect(self.switch_view)
        theme = self.menuBar().addMenu("视图").addAction("深色主题")
        theme.setCheckable(True)
        theme.toggled.connect(self.set_dark)
        theme.setChecked(self.settings.value("dark", False, type=bool))
        app_menu = self.menuBar().addMenu("应用")
        app_menu.addAction("检查 Obsidian 连接", self.check_obsidian)
        app_menu.addAction("导入旧网页答题记录", self.import_legacy)
        app_menu.addAction("关闭", "Ctrl+Q", self.close)
        self.timer = QTimer(self)
        self.timer.setInterval(3000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def set_dark(self, dark):
        theme.set_dark(QApplication.instance(), dark)
        self.settings.setValue("dark", dark)
        self.knowledge.apply_theme()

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

    def switch_view(self, *_):
        self.settings.setValue("module", self.module.currentData())
        self.knowledge.reload()
        self.practice.reload()
        self.exam.reload()
        self.learning.reload()

    def refresh(self):
        if self.job:
            return
        self.job = IndexJob(self.repo)
        self.job.signals.result.connect(self.index_ready)
        QThreadPool.globalInstance().start(self.job)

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

    def closeEvent(self, event):
        if not self.practice.save() or not self.exam.save():
            event.ignore()
            return
        self.timer.stop()
        super().closeEvent(event)


def run(root, data, smoke, screenshot=None):
    app = QApplication.instance() or QApplication(sys.argv[:1])
    settings = QSettings(str(data / "desktop.ini"), QSettings.Format.IniFormat)
    theme.set_dark(app, settings.value("dark", False, type=bool))
    lock = QLockFile(str(data / "desktop.lock"))
    if not lock.tryLock(0):
        print("该数据目录已在另一个行测研习室窗口中打开。", file=sys.stderr)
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
                        checks.append("回答正确" in window.practice.stem.toPlainText())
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
