# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""One-off migration: wrap every Arabic UI string literal in i18n.tr().

    python tools/i18n_wrap.py FILE [--skip-lines a-b,c-d,...]

Plain strings become tr("..."); f-strings become tr("... {0} ...", expr) with the same format specs.
Docstrings, existing tr() calls and the given line ranges are left alone. Prints the templates.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

AR = re.compile(r"[؀-ۿ]")


def has_ar(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return bool(AR.search(node.value))
    if isinstance(node, ast.JoinedStr):
        return any(isinstance(v, ast.Constant) and AR.search(v.value) for v in node.values)
    return False


class Src:
    def __init__(self, text: str):
        self.text = text
        self.lines = text.splitlines(keepends=True)
        self.starts = [0]
        for ln in self.lines:
            self.starts.append(self.starts[-1] + len(ln))

    def pos(self, lineno: int, col_byte: int) -> int:
        line = self.lines[lineno - 1]
        return self.starts[lineno - 1] + len(line.encode("utf-8")[:col_byte].decode("utf-8"))

    def span(self, node: ast.AST) -> tuple[int, int]:
        return self.pos(node.lineno, node.col_offset), self.pos(node.end_lineno, node.end_col_offset)


def main() -> None:
    path = Path(sys.argv[1])
    skip: list[tuple[int, int]] = []
    if "--skip-lines" in sys.argv:
        for part in sys.argv[sys.argv.index("--skip-lines") + 1].split(","):
            a, _, b = part.partition("-")
            skip.append((int(a), int(b or a)))
    text = path.read_text(encoding="utf-8")
    src = Src(text)
    tree = ast.parse(text)

    docstrings = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body:
            first = n.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docstrings.add(id(first.value))
    in_tr = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, (ast.Name, ast.Attribute)) and \
                getattr(n.func, "id", getattr(n.func, "attr", "")) == "tr":
            for sub in ast.walk(n):
                in_tr.add(id(sub))

    def eligible(n: ast.AST) -> bool:
        if not has_ar(n) or id(n) in docstrings or id(n) in in_tr:
            return False
        return not any(a <= n.lineno <= b for a, b in skip)

    def top_level_targets(root: ast.AST) -> list[ast.AST]:
        found: list[ast.AST] = []

        def visit(n: ast.AST) -> None:
            for child in ast.iter_child_nodes(n):
                if isinstance(child, (ast.Constant, ast.JoinedStr)) and eligible(child):
                    found.append(child)
                elif isinstance(child, ast.JoinedStr):
                    for v in child.values:          # f-string without Arabic: look inside its expressions
                        if isinstance(v, ast.FormattedValue):
                            visit(v)
                else:
                    visit(child)
        visit(root)
        return found

    templates: list[str] = []

    def transform(node: ast.AST) -> str:
        """Source of `node` with every Arabic string inside it wrapped."""
        a, b = src.span(node)
        out = text[a:b]
        for t in sorted(top_level_targets(node), key=lambda x: src.span(x)[0], reverse=True):
            ta, tb = src.span(t)
            out = out[: ta - a] + render(t) + out[tb - a:]
        return out

    def render(node: ast.AST) -> str:
        if isinstance(node, ast.Constant):
            templates.append(node.value)
            return f"tr({node.value!r})"
        parts, args = [], []
        for v in node.values:
            if isinstance(v, ast.Constant):
                parts.append(v.value.replace("{", "{{").replace("}", "}}"))
            else:
                i = len(args)
                args.append(transform(v.value))
                conv = {115: "!s", 114: "!r", 97: "!a"}.get(v.conversion, "")
                spec = ""
                if v.format_spec is not None:
                    spec = ":" + "".join(c.value for c in v.format_spec.values if isinstance(c, ast.Constant))
                parts.append("{" + str(i) + conv + spec + "}")
        tpl = "".join(parts)
        templates.append(tpl)
        return f"tr({tpl!r}" + "".join(", " + x for x in args) + ")"

    targets = top_level_targets(tree)
    new = text
    for t in sorted(targets, key=lambda x: src.span(x)[0], reverse=True):
        a, b = src.span(t)
        new = new[:a] + render(t) + new[b:]
    path.write_text(new, encoding="utf-8")
    ast.parse(new)
    sys.stdout.reconfigure(encoding="utf-8")
    for t in templates:
        print(repr(t))


if __name__ == "__main__":
    main()
