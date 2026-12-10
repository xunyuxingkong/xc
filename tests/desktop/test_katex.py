"""Render trusted local KaTeX resources with untrusted formula input."""
import json
import unittest
from time import monotonic
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication

from xc.desktop import formula_html
from xc.rich_text import LocalPage, RichText


class OfflineKatexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def wait_for(self, predicate, timeout=5):
        deadline = monotonic() + timeout
        while not predicate() and monotonic() < deadline:
            QTest.qWait(20)
        self.assertTrue(predicate())

    def test_complex_formulas_render_and_input_cannot_execute_script(self):
        view = QWebEngineView()
        view.setPage(LocalPage(view))
        settings = view.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)
        source = r'\text{</script><script>window.__xc_injected=1</script>}'
        html = formula_html([r'\begin{pmatrix}a&b\\c&d\end{pmatrix}', r'\notARealCommand', source])
        self.assertNotIn(source, html)
        loaded, loop = [], QEventLoop()
        view.loadFinished.connect(lambda ok: (loaded.append(ok), loop.quit()))
        timeout = QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(loop.quit)
        timeout.start(20000)
        view.setHtml(html)
        loop.exec()
        self.assertEqual(loaded, [True], '离线公式页面未完成加载')
        results, loop2 = [], QEventLoop()
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop2.quit)
        timer.start(10000)
        view.page().runJavaScript(
            "JSON.stringify({rendered:document.querySelectorAll('.katex').length, "
            "errors:document.querySelectorAll('.formula-error').length, injected:!!window.__xc_injected})",
            0, lambda value: (results.append(value), loop2.quit()))
        loop2.exec()
        self.assertTrue(results)
        result = json.loads(results[0])
        self.assertGreaterEqual(result['rendered'], 1)
        self.assertGreaterEqual(result['errors'], 1)
        self.assertFalse(result['injected'])
        view.close()
        view.deleteLater()
        self.app.processEvents()

    def test_study_markdown_renders_math_tables_and_only_supplied_images(self):
        view = RichText(resolve_node=lambda target: 'QR-ENG-01-001' if target == '单人效率' else None)
        image = QImage(4, 4, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.red)
        source = r'''### 材料

题干 $\frac{1}{2}$、解析 $x^2$、代码 $不应渲染$。

| 项目 | 数量 |
| --- | --- |
| 第一期 | 2 |

[[单人效率|对应知识]]

![附图](xc-asset:ASSET-TEST)

![外部图](https://example.invalid/figure.png)

<em>原始 HTML</em>

$$
\begin{pmatrix}a&b\\c&d\end{pmatrix}
$$
'''
        source = source.replace('代码 $不应渲染$', '代码 ' + chr(96) + '$不应渲染$' + chr(96))
        view.markdown(source, images={'xc-asset:ASSET-TEST': image})
        self.assertEqual(view.source, source)
        self.assertIn(r'\frac{1}{2}', view.native.toPlainText())
        self.wait_for(lambda: view.currentWidget() is view.web, timeout=15)
        result = []
        view.web.page().runJavaScript(
            """JSON.stringify({
                formulas: document.querySelectorAll('.katex').length,
                tables: document.querySelectorAll('table').length,
                images: Array.from(document.images).map(image => image.naturalWidth),
                links: Array.from(document.links).map(link => link.getAttribute('href')),
                rawHtmlElements: document.querySelectorAll('em').length
            })""", result.append)
        self.wait_for(lambda: bool(result))
        self.assertEqual(json.loads(result[0]), dict(formulas=3, tables=1, images=[4],
                                                    links=['xc-node:QR-ENG-01-001'], rawHtmlElements=0))
        view.markdown('下一道题')
        self.assertIs(view.currentWidget(), view.native)
        self.assertEqual(view.native.toPlainText(), '下一道题')
        view.deleteLater()
        self.app.processEvents()

    def test_study_markdown_keeps_source_and_attachments_when_resources_are_missing(self):
        view = RichText()
        image = QImage(4, 4, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.red)
        source = r'试题 $\frac{3}{4}$。![图](xc-asset:ASSET-TEST) ![外链](https://example.invalid/remote.png)'
        with patch('xc.rich_text.page', side_effect=OSError('missing')), self.assertLogs(level='ERROR'):
            view.markdown(source, images={'xc-asset:ASSET-TEST': image})
        self.assertEqual(view.source, source)
        self.assertIs(view.currentWidget(), view.native)
        self.assertIn(r'\frac{3}{4}', view.native.toPlainText())
        self.assertIn('正文保留 LaTeX 源码', view.native.toPlainText())
        self.assertNotIn('https://example.invalid', view.native.document().toHtml())
        self.assertEqual(len(view.native.images), 1)
        view.deleteLater()
        self.app.processEvents()

    def test_missing_resources_use_source_preserving_mathml_fallback(self):
        with patch('xc.desktop.katex_document', side_effect=OSError('missing')):
            html = formula_html([r'\unknownCommand{x}'])
        self.assertIn('LaTeX 源码', html)
        self.assertIn(r'\unknownCommand{x}', html)

    def test_large_input_is_limited_and_user_is_informed(self):
        html = formula_html(['x' * 10001])
        self.assertIn('公式过长', html)
        self.assertNotIn('x' * 10001, html)
