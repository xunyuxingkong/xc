"""阶段 0：仅验证 Qt 原生窗口、分屏和本地富文本。"""
import argparse
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--webengine", action="store_true", help="额外验证离线 Qt WebEngine 和 MathML")
    parser.add_argument("--smoke", action="store_true", help="显示窗口并运行最小验证，然后自动关闭")
    parser.add_argument("--screenshot", type=Path, help="保存预研窗口截图（与 --smoke 一起使用）")
    args = parser.parse_args()

    try:
        from PySide6.QtCore import QByteArray, Qt, QTimer
        from PySide6.QtGui import QPalette, QStandardItem, QStandardItemModel
        from PySide6.QtWidgets import (
            QApplication, QMainWindow, QSplitter, QTextBrowser, QTextEdit,
            QTreeView, QVBoxLayout, QWidget,
        )
    except ImportError as error:
        parser.exit(2, f"无法加载 PySide6：{error}\n")

    class LocalTextBrowser(QTextBrowser):
        def loadResource(self, resource_type, name):
            return QByteArray()

    app = QApplication(sys.argv[:1])
    app.setApplicationName("xc desktop PoC")
    system_palette = app.palette()
    window = QMainWindow()
    window.setWindowTitle("行测研习室 · 桌面预研")
    window.resize(1000, 680)
    splitter = QSplitter(Qt.Orientation.Horizontal)
    tree = QTreeView()
    model = QStandardItemModel(tree)
    model.setHorizontalHeaderLabels(["知识目录"])
    module = QStandardItem("数量关系")
    module.appendRow(QStandardItem("等差数列两次选取和值相等"))
    model.appendRow(module)
    tree.setModel(model)
    tree.expandAll()
    splitter.addWidget(tree)

    read = LocalTextBrowser()
    read.setOpenLinks(False)
    read.document().setMarkdown(
        "# 等差数列两次选取和值相等\n\n"
        "两人各从同一个等差数列中有序选取两次，允许重复。"
        "当三种选择的和值频数是 1、2、3、2、1 时，平方和为 **19**。"
    )
    if not args.webengine:
        read.append("公式源码　S = n(2n² + 1) / 3")
    editor = QTextEdit()
    editor.setPlaceholderText("在此验证中文输入")
    editor.setAccessibleName("中文输入测试")
    editor.setMaximumHeight(110)
    layout = QVBoxLayout()
    layout.addWidget(read)
    web = None
    formula_loaded = False
    if args.webengine:
        try:
            from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
            from PySide6.QtWebEngineWidgets import QWebEngineView
        except ImportError as error:
            parser.exit(2, f"无法加载 Qt WebEngine：{error}\n")

        class LocalPage(QWebEnginePage):
            def acceptNavigationRequest(self, url, kind, main_frame):
                return url.scheme() == "data"

        web = QWebEngineView()
        local_page = LocalPage(web)
        web.setPage(local_page)
        settings = web.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, False)

        def formula_finished(ok):
            nonlocal formula_loaded
            formula_loaded = ok

        web.loadFinished.connect(formula_finished)
        web.setHtml('<html lang="zh-CN"><meta charset="utf-8"><body>'
                    '<math display="block"><mi>S</mi><mo>=</mo><mfrac>'
                    '<mrow><mi>n</mi><mo>(</mo><mn>2</mn><msup><mi>n</mi><mn>2</mn></msup>'
                    '<mo>+</mo><mn>1</mn><mo>)</mo></mrow><mn>3</mn>'
                    '</mfrac></math></body></html>')
        web.setMaximumHeight(135)
        layout.addWidget(web)
    layout.addWidget(editor)
    content = QWidget()
    content.setLayout(layout)
    splitter.addWidget(content)
    splitter.setSizes([260, 740])
    window.setCentralWidget(splitter)

    def set_dark(enabled):
        if not enabled:
            app.setPalette(system_palette)
            return
        from PySide6.QtGui import QColor
        palette = QPalette(system_palette)
        for role, shade in (
            (QPalette.ColorRole.Window, "#22272e"), (QPalette.ColorRole.Base, "#161b22"),
            (QPalette.ColorRole.WindowText, "#f0f3f6"), (QPalette.ColorRole.Text, "#f0f3f6"),
        ):
            palette.setColor(role, QColor(shade))
        app.setPalette(palette)

    view = window.menuBar().addMenu("视图")
    view.addAction("放大正文", "Ctrl++", read.zoomIn)
    view.addAction("缩小正文", "Ctrl+-", read.zoomOut)
    dark = view.addAction("深色主题")
    dark.setCheckable(True)
    dark.toggled.connect(set_dark)
    window.menuBar().addMenu("应用").addAction("关闭", "Ctrl+Q", window.close)
    window.show()

    if args.smoke:
        elapsed_steps = 0

        def check_window():
            nonlocal elapsed_steps
            if web and not formula_loaded and elapsed_steps < 50:
                elapsed_steps += 1
                QTimer.singleShot(100, check_window)
                return
            editor.setPlainText("中文输入测试")
            read.zoomIn()
            dark.setChecked(True)
            dark.setChecked(False)
            checks = {
                "visible": window.isVisible(),
                "splitter": splitter.count() == 2 and all(splitter.sizes()),
                "markdown": "平方和为 19" in read.toPlainText(),
                "chinese_text": editor.toPlainText() == "中文输入测试",
                "webengine": formula_loaded if web else "not requested",
            }
            if args.screenshot:
                checks["screenshot"] = window.grab().save(str(args.screenshot))
            print(checks, flush=True)
            error = any(result is False for result in checks.values())
            window.close()
            app.exit(1 if error else 0)

        QTimer.singleShot(200, check_window)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
