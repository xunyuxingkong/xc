"""Safe MathML subset for the local formula set.

The knowledge base only uses a small LaTeX vocabulary. Anything outside it is
rendered as source text instead of guessing, so a bad formula stays visible
rather than silently turning into the wrong symbol.
"""
import re
from html import escape

SYMBOLS = {
    "Rightarrow": "⇒", "rightarrow": "→", "to": "→",
    "Leftarrow": "⇐", "leftarrow": "←",
    "Leftrightarrow": "⇔", "leftrightarrow": "↔",
    "mid": "|", "nmid": "∤", "neq": "≠", "ne": "≠", "equiv": "≡",
    "sim": "∼", "cong": "≅", "propto": "∝",
    "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥",
    "perp": "⊥", "parallel": "∥", "approx": "≈",
    "pm": "±", "mp": "∓", "div": "÷", "times": "×",
    "cdot": "·", "cdots": "⋯", "ldots": "…", "dots": "…",
    "sum": "∑", "prod": "∏", "in": "∈", "notin": "∉",
    "subset": "⊂", "subseteq": "⊆", "cup": "∪", "cap": "∩",
    "emptyset": "∅", "triangle": "△", "angle": "∠",
    "circ": "∘", "prime": "′", "degree": "°",
    "because": "∵", "therefore": "∴", "forall": "∀", "exists": "∃",
    "infty": "∞", "pi": "π", "alpha": "α", "beta": "β", "gamma": "γ",
    "delta": "δ", "theta": "θ", "lambda": "λ", "mu": "μ", "sigma": "σ",
}

SPACING = re.compile(r"\\[,;:!]|\\(?:quad|qquad)\b|\\\s")


class Formula:
    def __init__(self, latex):
        self.tokens = iter(re.findall(r"\\[a-zA-Z]+|[0-9]+|[^\s]", latex))
        self.token = next(self.tokens, None)

    def take(self):
        token, self.token = self.token, next(self.tokens, None)
        if token is None:
            raise ValueError("incomplete expression")
        return token

    def row(self, end=None):
        parts = []
        while self.token is not None and self.token != end:
            item = self.atom()
            while self.token in {"_", "^"}:
                tag = "msub" if self.take() == "_" else "msup"
                item = f"<{tag}>{item}{self.atom()}</{tag}>"
            parts.append(item)
        return "<mrow>" + "".join(parts) + "</mrow>"

    def text(self):
        """Read a braced argument as literal text, keeping inner braces."""
        self.take()
        depth, out = 1, []
        while self.token is not None:
            if self.token == "{":
                depth += 1
            elif self.token == "}":
                depth -= 1
                if depth == 0:
                    self.take()
                    break
            out.append(self.take())
        return "".join(out)

    def atom(self):
        token = self.take()
        if token == "{":
            inner = self.row("}")
            self.take()
            return inner
        if token == "\\frac":
            return "<mfrac>" + self.atom() + self.atom() + "</mfrac>"
        if token == "\\sqrt":
            index = ""
            if self.token == "[":
                self.take()
                index = self.row("]")
                self.take()
            body = self.atom()
            if index:
                return "<mroot>" + body + index + "</mroot>"
            return "<msqrt>" + body + "</msqrt>"
        if token == "\\bar":
            return "<mover>" + self.atom() + "<mo>¯</mo></mover>"
        if token in {"\\text", "\\mathrm", "\\mathbf"}:
            return "<mtext>" + escape(self.text()) + "</mtext>"
        if token == "\\pmod":
            return ("<mrow><mo>(</mo><mi>mod</mi><mspace width=\"0.2em\"/>"
                    + self.atom() + "<mo>)</mo></mrow>")
        if token in {"\\left", "\\right"}:
            return self.atom()
        if token.startswith("\\"):
            name = token[1:]
            if name in SYMBOLS:
                return f"<mo>{SYMBOLS[name]}</mo>"
            raise ValueError(f"unsupported token {token}")
        if token in {"}", "_", "^"}:
            raise ValueError("unsupported token")
        tag = "mn" if token.isdigit() else "mi" if token.isalpha() else "mo"
        return f"<{tag}>{escape(token)}</{tag}>"


def _clean(latex):
    return SPACING.sub(" ", latex).strip()


def _row(latex):
    return Formula(_clean(latex)).row()


def _table(latex):
    """Render a top-level cases environment as a left-aligned table."""
    start = latex.index("\\begin{cases}") + len("\\begin{cases}")
    end = latex.index("\\end{cases}")
    rows = [row for row in latex[start:end].split("\\\\") if row.strip()]
    if not rows:
        raise ValueError("empty cases")
    cells = []
    for row in rows:
        parts = row.split("&")
        cells.append("<mtr>" + "".join(f"<mtd>{_row(cell)}</mtd>" for cell in parts) + "</mtr>")
    return '<mtable columnalign="left">' + "".join(cells) + "</mtable>"


def mathml(latex):
    try:
        cleaned = _clean(latex)
        body = _table(cleaned) if "\\begin{cases}" in cleaned else _row(cleaned)
        return '<math display="block">' + body + "</math>"
    except (ValueError, RecursionError):
        return "<pre>" + escape(latex) + "</pre>"
