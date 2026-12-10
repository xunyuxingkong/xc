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
    "epsilon": "ε", "varepsilon": "ϵ", "zeta": "ζ", "eta": "η", "iota": "ι",
    "kappa": "κ", "nu": "ν", "xi": "ξ", "rho": "ρ", "tau": "τ",
    "phi": "φ", "varphi": "ϕ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ",
    "Pi": "Π", "Sigma": "Σ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
}

SPACING = re.compile(r"\\[,;:!]|\\(?:quad|qquad)\b|\\\s")


class Formula:
    def __init__(self, latex):
        self.tokens = iter(re.findall(r"\\(?:begin|end)\{[a-zA-Z*]+\}|\\\\|\\[a-zA-Z]+|[0-9]+|\s+|[^\s]", latex))
        self.token = next(self.tokens, None)

    def skip_space(self):
        while self.token is not None and self.token.isspace():
            self.take()

    def take(self):
        token, self.token = self.token, next(self.tokens, None)
        if token is None:
            raise ValueError("incomplete expression")
        return token

    def row(self, end=None):
        parts = []
        ends = end if isinstance(end, set) else {end}
        while True:
            self.skip_space()
            if self.token is None or self.token in ends:
                break
            item = self.atom()
            self.skip_space()
            while self.token in {"_", "^"}:
                tag = "msub" if self.take() == "_" else "msup"
                item = f"<{tag}>{item}{self.atom()}</{tag}>"
                self.skip_space()
            parts.append(item)
        return "<mrow>" + "".join(parts) + "</mrow>"

    def text(self):
        """Read a braced argument as literal text, keeping inner braces."""
        self.skip_space()
        if self.take() != '{':
            raise ValueError('expected text group')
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
        if depth:
            raise ValueError('unclosed text group')
        return "".join(out)

    def atom(self):
        self.skip_space()
        token = self.take()
        if token.startswith('\\begin{'):
            name = token[7:-1]
            if name not in {'cases', 'matrix', 'pmatrix', 'bmatrix', 'aligned'}:
                raise ValueError('unsupported environment')
            return self.table(name)
        if token == "{":
            inner = self.row("}")
            self.take()
            return inner
        if token in {"\\frac", "\\dfrac", "\\tfrac"}:
            return "<mfrac>" + self.atom() + self.atom() + "</mfrac>"
        if token == "\\binom":
            return '<mrow><mo>(</mo><mfrac linethickness="0">' + self.atom() + self.atom() + '</mfrac><mo>)</mo></mrow>'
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
        if token in {"\\bar", "\\overline"}:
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

    def table(self, name):
        end = '\\end{' + name + '}'
        rows = []
        while True:
            cells = []
            while True:
                cells.append('<mtd>' + self.row({'&', '\\\\', end}) + '</mtd>')
                if self.token == '&':
                    self.take()
                    continue
                break
            rows.append('<mtr>' + ''.join(cells) + '</mtr>')
            if self.token == end:
                self.take()
                break
            if self.token != '\\\\':
                raise ValueError('unclosed environment')
            self.take()
        table = '<mtable columnalign="left">' + ''.join(rows) + '</mtable>'
        if name == 'cases':
            return '<mrow><mo stretchy="true">{</mo>' + table + '</mrow>'
        if name == 'pmatrix':
            return '<mrow><mo>(</mo>' + table + '<mo>)</mo></mrow>'
        if name == 'bmatrix':
            return '<mrow><mo>[</mo>' + table + '<mo>]</mo></mrow>'
        return table


def _clean(latex):
    return SPACING.sub(" ", latex).strip()


def _row(latex):
    return Formula(_clean(latex)).row()


def mathml(latex):
    try:
        cleaned = _clean(latex)
        body = _row(cleaned)
        return '<math display="block">' + body + "</math>"
    except (ValueError, RecursionError):
        return "<pre>" + escape(latex) + "</pre>"
