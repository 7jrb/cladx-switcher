# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Write locales/_template.json: every English UI string with an empty translation.

    python tools/i18n_export.py            # refresh the template
    python tools/i18n_export.py --check    # list strings each locale file is still missing

Translators copy the template to locales/<code>.json and fill the values. Placeholders such as
{0} or {1:,} must stay exactly as they are; tests/test_studio.py checks them.
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import i18n  # noqa: E402

SOURCES = ("studio_ui.py", "studio_quick.py", "studio_widgets.py", "studio_core.py", "studio_dialogs.py",
           "studio_extras.py", "studio_features.py", "limit_watch.py", "updates.py", "warmup_dialog.py", "token_dialog.py",
           "command_palette.py", "claude_finder.py", "self_update.py", "move_all.py", "tidy_sessions.py", "rescue.py",
           "gpt_accounts.py", "gpt_move.py", "gpt_dialog.py", "claude_hold.py", "claude_update.py", "session_format.py")


def used_english() -> list[str]:
    found: list[str] = []
    for name in SOURCES:
        tree = ast.parse((ROOT / "app" / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr" and node.args \
                    and isinstance(node.args[0], ast.Constant):
                found.append(node.args[0].value)
    for qml in (ROOT / "qml").rglob("*.qml"):
        found += re.findall(r'root\.t\("([^"]+)"\)', qml.read_text(encoding="utf-8"))
    return list(dict.fromkeys(i18n.EN.get(s, s) for s in found))


def main() -> None:
    strings = used_english()
    if "--check" in sys.argv:
        for path in sorted(i18n.LOCALE_DIR.glob("[a-z]*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            missing = [s for s in strings if not data.get(s)]
            print(f"{path.stem}: {len(strings) - len(missing)}/{len(strings)}", *(f"  - {m!r}" for m in missing[:20]), sep="\n")
        return
    out = i18n.LOCALE_DIR / "_template.json"
    out.write_text(json.dumps({s: "" for s in strings}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(strings)} strings -> {out}")


if __name__ == "__main__":
    main()
