"""Produce an isolated offline KaTeX document from untrusted formula strings."""
import base64
import re
from functools import lru_cache
from html import escape
from pathlib import Path


@lru_cache(maxsize=1)
def resources():
    base = Path(__file__).resolve().parent / 'assets/katex'
    script = (base / 'katex.min.js').read_text(encoding='utf-8')
    style = (base / 'katex.min.css').read_text(encoding='utf-8')
    if '</script' in script.lower() or '</style' in style.lower():
        raise ValueError('离线公式资源格式无效。')
    style = re.sub(r',url\(fonts/[^)]+\) format\("(?:woff|truetype)"\)', '', style)

    def inline_font(match):
        name = match.group(1)
        data = (base / 'fonts' / name).read_bytes()
        return 'url(data:font/woff2;base64,' + base64.b64encode(data).decode('ascii') + ')'

    style = re.sub(r'url\(fonts/([A-Za-z0-9_-]+\.woff2)\)', inline_font, style)
    if 'url(fonts/' in style:
        raise ValueError('离线公式字体资源不完整。')
    return script, style


def document(latex_items, background, foreground):
    entries, used = [], 0
    for index, latex in enumerate(latex_items):
        if not isinstance(latex, str):
            raise ValueError('公式必须是文本。')
        data = latex.encode('utf-8')
        if index >= 50 or used + len(data) > 100000:
            entries.append('<pre class="formula-error">公式过多，请使用“复制 LaTeX”查看完整源码。</pre>')
            break
        if len(data) > 10000:
            entries.append('<pre class="formula-error">公式过长，请使用“复制 LaTeX”查看完整源码。</pre>')
            continue
        used += len(data)
        entries.append(formula_markup(latex, display=True))
    return page(''.join(entries), background, foreground, centered=True)


def formula_markup(source, *, display, block=None):
    element = 'div' if (display if block is None else block) else 'span'
    encoded = base64.b64encode(source.encode('utf-8')).decode('ascii')
    return (f'<{element} class="formula" data-tex="{encoded}" data-display="{int(display)}">'
            f'{escape(source)}</{element}>')


@lru_cache(maxsize=8)
def _page_parts(background, foreground, centered):
    """Cached (head, tail) around content: script+style are ~643KB and
    were re-concatenated into a fresh page string on every render."""
    script, style = resources()
    bootstrap = r"""
for (const item of document.querySelectorAll('.formula')) {
  let source = '';
  try {
    const bytes = Uint8Array.from(atob(item.dataset.tex), c => c.charCodeAt(0));
    source = new TextDecoder('utf-8').decode(bytes);
    katex.render(source, item, {displayMode:item.dataset.display === '1', throwOnError:true, trust:false,
                                maxExpand:200, maxSize:10, strict:'warn'});
  } catch (error) {
    item.className = 'formula-error';
    item.textContent = '暂不支持完整渲染，LaTeX 源码：\n' + source;
  }
}
"""
    csp = ("default-src 'none'; script-src 'nonce-xc-render'; style-src 'unsafe-inline'; "
           "font-src data:; img-src data:; base-uri 'none'; form-action 'none'")
    layout = "padding:0;text-align:center;font-size:18px;" if centered else (
        "padding:10px 12px;font:14px/1.68 'Microsoft YaHei UI','PingFang SC','Noto Sans SC','Segoe UI',sans-serif;"
        "overflow-wrap:anywhere;")
    head = ("<!doctype html><meta charset='utf-8'><meta http-equiv='Content-Security-Policy' content=\""
            + csp + "\"><style>" + style
            + "html,body{margin:0;background:" + background + ';color:' + foreground + ";}body{" + layout + "}"
            + "a{color:inherit;}p{margin:0 0 .75em;}h1,h2,h3,h4{margin:.85em 0 .4em;line-height:1.35;}"
            + "ul,ol{margin:0 0 .75em;padding-left:1.5em;}li{margin-bottom:.25em;}"
            + "blockquote{margin:.6em 0;padding-left:10px;border-left:3px solid rgba(128,128,128,.45);}"
            + "pre{overflow:auto;}table{border-collapse:collapse;margin:.6em 0;}"
            + "td,th{border:1px solid rgba(128,128,128,.35);padding:5px 10px;}"
            + "img{max-width:100%;height:auto;}.formula-error{white-space:pre-wrap;word-break:break-word;}"
            + "</style><body>")
    tail = ('<script nonce="xc-render">' + script
            + '</script><script nonce="xc-render">'
            + bootstrap + '</script></body>')
    return head, tail


def page(content, background, foreground, *, centered=False):
    head, tail = _page_parts(background, foreground, centered)
    return head + content + tail
