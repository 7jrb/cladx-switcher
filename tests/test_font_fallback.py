# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The UI font has no direction marks, isolates or joiners. Drawing one of them in a Qt text (QML or a
QLabel) makes Qt open every font on the PC (791 files here, about 30 MB that stays for the life of
the app). These tests keep the three ways one got in from coming back."""
from __future__ import annotations

import ast
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

MARKS = "​‌‍‎‏‪‫‬‭‮⁦⁧⁨⁩؜﻿"
ESCAPED = re.compile(r"\\u(200[b-f]|202[a-e]|206[6-9]|061c|feff)", re.I)


class FontFallbackTests(unittest.TestCase):
    def test_qml_cuts_text_without_qts_elide(self):
        """Qt's elide puts U+200D between an Arabic letter and the "…": CutText (TextMetrics) does not."""
        found = []
        for folder in ("App", "Studio"):
            for path in (ROOT / "qml" / folder).glob("*.qml"):
                if path.name == "CutText.qml":
                    continue
                lines = path.read_text(encoding="utf-8").splitlines()
                for n, line in enumerate(lines):
                    if "elide:" not in line or line.strip().startswith("//"):
                        continue
                    if any("TextMetrics" in prev for prev in lines[max(0, n - 3): n + 1]):
                        continue                          # a TextMetrics cuts without the joiner
                    found.append(f"{folder}/{path.name}:{n + 1}")
        self.assertEqual(found, [], "use CutText, or cut through a TextMetrics")

    def test_no_direction_character_in_the_apps_text(self):
        """The menus (glass.py) keep theirs: QMenu draws through the style, which skips them."""
        found = []
        for path in (ROOT / "app").glob("*.py"):
            if path.name == "glass.py":
                continue
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if any(ch in line for ch in MARKS) or ESCAPED.search(line):
                    found.append(f"{path.name}:{n}")
        self.assertEqual(found, [])

    def test_tr_adds_no_mark(self):
        import i18n
        try:
            for lang, text in (("ar", "Meridian"), ("en", "مشروع")):
                i18n.set_language(lang, persist=False)
                out = i18n.tr("الجلسة «{0}» مفتوحة الآن في {1}.", text, "Work")
                self.assertFalse(any(ch in out for ch in MARKS), lang)
        finally:
            i18n.set_language("ar", persist=False)

    def test_no_arabic_sentence_starts_with_a_sessions_title(self):
        """A line that starts with an English title is laid out left to right without a mark, so the
        Arabic sentences start with a word ("الجلسة «{0}» …")."""
        found = []
        for path in (ROOT / "app").glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr" and node.args \
                        and isinstance(node.args[0], ast.Constant) and str(node.args[0].value).startswith("«{"):
                    found.append(f"{path.name}:{node.lineno}")
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
