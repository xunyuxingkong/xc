"""Render local study Markdown in Qt with offline KaTeX for mathematical content."""
import base64
import logging
import re
from collections import OrderedDict
from hashlib import sha256
from html import escape
from urllib.parse import unquote

from markdown_it import MarkdownIt
from mdit_py_plugins.dollarmath import dollarmath_plugin
from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QImage, QImageReader
from PySide6.QtWebEngineCore import QWebEngineLoadingInfo, QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QStackedWidget, QTextBrowser

from . import theme
from .katex_renderer import formula_markup, page

NODE_LINK = re.compile(r'xc-node:([A-Z]{2}-[A-Z0-9]+-[A-Z0-9]+-\d{3,})\Z')
WIKI_LINK = re.compile(r'\[\[([^\[\]\r\n]+)\]\]')


class LocalPage(QWebEnginePage):
    node_clicked = Signal(str)

    def acceptNavigationRequest(self, url, kind, main_frame):
        if kind == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
            link = NODE_LINK.fullmatch(url.toString())
            if main_frame and link:
                self.node_clicked.emit(link[1])
            return False
        return main_frame and url.scheme() == 'data' and kind in {
            QWebEnginePage.NavigationType.NavigationTypeOther,
            QWebEnginePage.NavigationType.NavigationTypeTyped,
        }


def offline_view(parent):
    view = QWebEngineView(parent)
    view.setPage(LocalPage(view))
    settings = view.settings()
    for flag in (QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls,
                 QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls,
                 QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows):
        settings.setAttribute(flag, False)
    settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
    return view


class RasterCache:
    """GUI-thread LRU bounded by decoded pixel bytes and number of images."""

    def __init__(self, max_bytes=32 * 1024 * 1024, max_entries=64):
        self.max_bytes = max_bytes
        self.max_entries = max_entries
        self.clear()

    def clear(self):
        self.images = OrderedDict()
        self.used = 0

    def get(self, key, load):
        if key in self.images:
            self.images.move_to_end(key)
            return QImage(self.images[key])
        data = load()
        if not data:
            return QImage()
        buffer = QBuffer()
        buffer.setData(data)
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        image = _decode_raster(QImageReader(buffer))
        if image is None or image.isNull():
            return QImage()
        size = image.sizeInBytes()
        if size <= self.max_bytes and self.max_entries > 0:
            while self.used + size > self.max_bytes or len(self.images) >= self.max_entries:
                self.used -= self.images.popitem(last=False)[1].sizeInBytes()
            self.images[key] = QImage(image)
            self.used += size
        return image


def read_raster(path):
    return _decode_raster(QImageReader(str(path)))


def _decode_raster(reader):
    width, height = reader.size().width(), reader.size().height()
    if bytes(reader.format()) in {b'png', b'jpeg', b'webp', b'gif', b'bmp'} and 0 < width * height <= 16_000_000:
        return reader.read()
    return None


def render_markdown_image(self, tokens, index, options, env):
    token = tokens[index]
    source = unquote(token.attrGet('src') or '')
    url = env['image_url'](source)
    label = escape(self.renderInlineAsText(token.children, options, env))
    return f'<img src="{escape(url)}" alt="{label}">' if url else label


def render_markdown_link(self, tokens, index, options, env):
    href = unquote(tokens[index].attrGet('href') or '')
    return node_anchor(href, env)


def node_anchor(href, env):
    identifier = env['resolve_node'](href) if env['resolve_node'] else None
    target = f'xc-node:{identifier}'
    return f'<a href="{target}">' if NODE_LINK.fullmatch(target) else '<a>'


def wiki_link(state, silent):
    match = WIKI_LINK.match(state.src, state.pos, state.posMax)
    if match is None:
        return False
    if not silent:
        token = state.push('wiki_link', '', 0)
        token.content = match[1]
    state.pos = match.end()
    return True


def render_wiki_link(self, tokens, index, options, env):
    target, _, label = tokens[index].content.partition('|')
    return node_anchor(target, env) + escape(label or target) + '</a>'


def render_markdown_math(self, tokens, index, options, env):
    source = tokens[index].content.strip()
    if not env['web']:
        return f'<code>{escape(source)}</code>'
    size = len(source.encode('utf-8'))
    if size > 10_000 or env['math_bytes'] + size > 100_000 or env['math_count'] >= 50:
        return '<code>公式超出渲染上限</code>'
    env['math_bytes'] += size
    env['math_count'] += 1
    return formula_markup(source, display=tokens[index].type != 'math_inline',
                          block=tokens[index].type == 'math_block')


MARKDOWN = (MarkdownIt('commonmark', {'html': False})
            .enable(['table', 'strikethrough'])
            .use(dollarmath_plugin, allow_labels=False, double_inline=True))
MARKDOWN.add_render_rule('image', render_markdown_image)
MARKDOWN.add_render_rule('link_open', render_markdown_link)
MARKDOWN.inline.ruler.before('link', 'wiki_link', wiki_link)
MARKDOWN.add_render_rule('wiki_link', render_wiki_link)
for rule in ('math_inline', 'math_inline_double', 'math_block'):
    MARKDOWN.add_render_rule(rule, render_markdown_math)


class NativeText(QTextBrowser):
    def __init__(self):
        super().__init__()
        self.images = {}
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.refresh_theme()

    def refresh_theme(self):
        colors = theme.tokens(theme.current_dark())
        border = colors["border_strong"]
        self.document().setDefaultStyleSheet(
            'body { line-height: 165%; }'
            'h1, h2, h3, h4 { margin-top: 12px; margin-bottom: 6px; font-weight: 600; }'
            'h1 { font-size: 18px; } h2 { font-size: 16px; } h3 { font-size: 14px; }'
            'p { margin-top: 0; margin-bottom: 8px; line-height: 165%; }'
            'ul, ol { margin-top: 2px; margin-bottom: 8px; }'
            'li { margin-bottom: 3px; }'
            f'blockquote {{ margin: 6px 0; padding-left: 10px; border-left: 3px solid {border}; }}'
            'code { font-family: "Cascadia Mono", Consolas, monospace; }'
            'table { border-collapse: collapse; margin: 8px 0; }'
            f'th, td {{ padding: 5px 10px; border: 1px solid {border}; }}'
            f'a {{ color: {colors["primary"]}; }}'
        )

    def loadResource(self, resource_type, url):
        return self.images.get(url.toString(), QByteArray())


class RichText(QStackedWidget):
    """Keep an immediately available native text view and display maths when ready."""
    node_clicked = Signal(str)
    height_changed = Signal()

    def __init__(self, *, resolve_node=None):
        super().__init__()
        self.native = NativeText()
        self.native.anchorClicked.connect(self.follow)
        self.native.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.addWidget(self.native)
        self.web = None
        self.web_url = QUrl()
        self.source = ''
        self._rendered = None
        self._rendered_dark = None
        self._theme_dirty = False
        self.heading_titles = []
        self.heading_ids = []
        self.heading_index = None
        self.reading_zoom = 100
        self.native_zoom_steps = 0
        self.resolve_node = resolve_node
        self.add_copy_actions(self.native, self.native.copy)

    def add_copy_actions(self, widget, copy_selected):
        widget.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        selected = QAction('复制所选内容', widget)
        selected.triggered.connect(copy_selected)
        original = QAction('复制原始 Markdown', widget)
        original.triggered.connect(lambda: QApplication.clipboard().setText(self.source))
        widget.addActions([selected, original])

    def follow(self, url):
        link = NODE_LINK.fullmatch(url.toString())
        if link:
            self.node_clicked.emit(link[1])

    def setPlainText(self, source):
        self.source = source
        self.heading_titles = []
        self.heading_ids = []
        self.heading_index = None
        self._rendered = None
        self.web_url = QUrl()
        self.native.images.clear()
        self.native.setPlainText(source)
        self.setCurrentWidget(self.native)
        if self.web:
            self.web.stop()
        self.height_changed.emit()

    def set_reading_zoom(self, percent):
        self.reading_zoom = percent
        steps = round((percent - 100) / 12.5)
        self.native.zoomIn(steps - self.native_zoom_steps)
        self.native_zoom_steps = steps
        if self.web:
            self.web.setZoomFactor(percent / 100)

    def jump_to_heading(self, index):
        if type(index) is not int or not 0 <= index < len(self.heading_titles):
            return
        self.heading_index = index
        anchor = self.heading_ids[index]
        self.native.scrollToAnchor(anchor)
        if self.web and self.currentWidget() is self.web:
            self.web.page().runJavaScript(f"document.getElementById('{anchor}')?.scrollIntoView()")

    def markdown(self, source, *, images=None, attachment=None):
        self.heading_index = None
        self.heading_titles = []
        self.heading_ids = []
        self.source = source
        self._rendered = (source, images, attachment)
        self._rendered_dark = theme.current_dark()
        self._theme_dirty = False
        self.web_url = QUrl()
        self.setCurrentWidget(self.native)
        self.native.images.clear()
        declared = images or {}
        resolved = dict(declared)
        used_urls = set()
        web_images = {}

        def render(web):
            used_urls.clear()

            def image_url(url):
                if url not in resolved:
                    resolved[url] = attachment(url) if attachment else None
                image = resolved[url]
                if image is None or image.isNull():
                    return ''
                used_urls.add(url)
                if web:
                    if url not in web_images:
                        raw = QByteArray()
                        buffer = QBuffer(raw)
                        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
                        scaled = image.scaledToWidth(min(560, image.width()), Qt.TransformationMode.SmoothTransformation)
                        web_images[url] = ('data:image/png;base64,' + bytes(raw.toBase64()).decode('ascii')
                                           if scaled.save(buffer, 'PNG') else '')
                    return web_images[url]
                key = f'xc-image:{len(self.native.images)}'
                self.native.images[key] = image.scaledToWidth(min(560, image.width()),
                                                             Qt.TransformationMode.SmoothTransformation)
                return key

            env = dict(web=web, math_count=0, math_bytes=0, image_url=image_url, resolve_node=self.resolve_node)
            tokens = MARKDOWN.parse(source, env)
            titles, anchors, occurrences = [], [], {}
            for index, token in enumerate(tokens[:-1]):
                if token.type == 'heading_open':
                    title = tokens[index + 1].content
                    digest = sha256(title.casefold().strip().encode()).hexdigest()[:16]
                    occurrences[digest] = occurrences.get(digest, 0) + 1
                    anchor = f'xc-heading-{digest}-{occurrences[digest]}'
                    token.attrSet('id', anchor)
                    if not web:
                        token.attrSet('name', anchor)
                    titles.append(title)
                    anchors.append(anchor)
            self.heading_titles = titles
            self.heading_ids = anchors
            html = MARKDOWN.renderer.render(tokens, MARKDOWN.options, env)
            for url in declared:
                if url in used_urls:
                    continue
                img = image_url(url)
                if img:
                    html += f'<p><img src="{img}" alt="题目附图"></p>'
            return html, bool(env['math_count'])

        native, _ = render(False)
        self.native.refresh_theme()
        self.native.setHtml(native.rstrip())
        self.native_zoom_steps = 0
        self.set_reading_zoom(self.reading_zoom)
        self.height_changed.emit()
        if '$' not in source:
            if self.web:
                self.web.stop()
            return
        body, has_math = render(True)
        if not has_math:
            if self.web:
                self.web.stop()
            return
        colors = theme.tokens(theme.current_dark())
        try:
            html = page(body, colors['surface'], colors['text'])
        except (OSError, ValueError):
            logging.exception('Offline KaTeX unavailable; keeping readable Markdown')
            self.unavailable()
            return
        encoded = b'data:text/html;charset=utf-8;base64,' + base64.b64encode(html.encode('utf-8'))
        # Keep generated pages below Qt WebEngine's data URL limit.
        if len(encoded) >= 2_000_000:
            self.unavailable()
            return
        if self.web is None:
            self.web = offline_view(self)
            self.web.page().node_clicked.connect(self.node_clicked)
            self.web.page().contentsSizeChanged.connect(lambda _: self.height_changed.emit())
            self.web.page().loadingChanged.connect(self.loaded)
            self.web.page().renderProcessTerminated.connect(self.renderer_stopped)
            self.add_copy_actions(self.web, lambda: self.web.triggerPageAction(QWebEnginePage.WebAction.Copy))
            self.addWidget(self.web)
        self.web.setZoomFactor(self.reading_zoom / 100)
        self.web.page().setBackgroundColor(QColor(colors['surface']))
        self.web_url = QUrl.fromEncoded(encoded)
        self.web.setUrl(self.web_url)

    def loaded(self, info):
        if self.web_url.isEmpty() or info.url() != self.web_url:
            return
        if info.status() == QWebEngineLoadingInfo.LoadStatus.LoadSucceededStatus:
            self.setCurrentWidget(self.web)
            if self.heading_index is not None:
                self.jump_to_heading(self.heading_index)
            self.height_changed.emit()
        elif info.status() == QWebEngineLoadingInfo.LoadStatus.LoadFailedStatus:
            self.renderer_stopped()

    def renderer_stopped(self, *_):
        if not self.web_url.isEmpty():
            self.web_url = QUrl()
            self.setCurrentWidget(self.native)
            self.unavailable()

    def unavailable(self):
        self.native.append('公式暂不可渲染，正文保留 LaTeX 源码。')
        self.height_changed.emit()

    def apply_theme(self):
        if not self._rendered:
            return
        if not self.isVisible():
            # set_dark re-renders ~10 RichTexts incl. hidden panels, each
            # a full markdown+KaTeX page rebuild. Defer hidden ones to
            # showEvent; visible behaviour unchanged.
            self._theme_dirty = self._rendered_dark != theme.current_dark()
            return
        source, images, attachment = self._rendered
        self.markdown(source, images=images, attachment=attachment)

    def showEvent(self, event):
        super().showEvent(event)
        if self._theme_dirty and self._rendered:
            source, images, attachment = self._rendered
            self.markdown(source, images=images, attachment=attachment)
