"""Safe MathML subset for the currently supported local formulas."""
import re
from html import escape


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
        while self.token != end:
            item = self.atom()
            while self.token in {"_", "^"}:
                tag = "msub" if self.take() == "_" else "msup"
                item = f"<{tag}>{item}{self.atom()}</{tag}>"
            parts.append(item)
        return "<mrow>" + "".join(parts) + "</mrow>"

    def atom(self):
        token = self.take()
        if token == "{":
            row = self.row("}")
            self.take()
            return row
        if token == "\\frac":
            return "<mfrac>" + self.atom() + self.atom() + "</mfrac>"
        if token == "\\bar":
            return "<mover>" + self.atom() + "<mo>¯</mo></mover>"
        if token in {"\\cdot", "\\cdots", "\\times"}:
            return f"<mo>{dict(cdot='·', cdots='⋯', times='×')[token[1:]]}</mo>"
        if token.startswith("\\") or token in {"}", "_", "^"}:
            raise ValueError("unsupported token")
        tag = "mn" if token.isdigit() else "mi" if token.isalpha() else "mo"
        return f"<{tag}>{escape(token)}</{tag}>"


def mathml(latex):
    try:
        return '<math display="block">' + Formula(latex).row() + "</math>"
    except (ValueError, RecursionError):
        return "<pre>" + escape(latex) + "</pre>"
