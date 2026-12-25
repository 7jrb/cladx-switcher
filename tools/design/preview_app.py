"""Run the real StudioQuickWindow on sample accounts and save a picture of that window only.

    python tools/design/preview_app.py OUT.png [WIDTHxHEIGHT] [--accounts N]

Sample data only (no real profiles are read); grabs the app's own QQuickView, never the screen.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app"))
if "--hidpi" not in sys.argv:          # default: 1 QML px = 1 image px; --hidpi keeps the real screen scale
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"


def _days(n: float) -> float:
    import time
    return time.time() + n * 86400 + 3600


def _in(hours: float) -> str:
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()


def sample_sessions():
    import studio_core as c
    rows = [("Work", "Checkout page redesign", 5), ("Main", "Fix login redirect", 4), ("Dev", "Write API tests", 3),
            ("Work", "Refactor billing service", 2), ("Main", "Update README", 1)]
    return [c.CodeSessionEntry(source_key=k, source_name=k, account_uuid="", org_uuid="", filename="f",
                               file_path=Path("f"), cli_session_id=f"0000000{i}-0000-0000-0000-000000000000",
                               title=t, cwd="C:/Projects/shop", last_activity="", sort_ts=ts)
            for i, (k, t, ts) in enumerate(rows)]


def sample(n: int):
    import studio_core as c
    base = [
        dict(key="Main", display_name="Main", is_main=True, color_hex="#D97757", running=True, window_count=1,
             signed_in=True, account_label="main@example.com", rows=[("5h", 34.0, _in(2.6)), ("7d", 61.0, _in(70))], usage_fetched=True, login_expires=_days(26),
             plan="Max 5x", sub_status="active", sub_ends=_days(18), sub_renews=True),
        dict(key="Work", display_name="Work", is_main=False, color_hex="#DC2626", running=True, window_count=1,
             signed_in=True, account_label="work@example.com", rows=[("5h", 88.0, _in(0.8)), ("7d", 92.0, _in(19))], usage_fetched=True, login_expires=_days(5),
             plan="Pro", sub_status="trialing", sub_ends=_days(1), sub_renews=False),       # ends, almost nothing left
        dict(key="Dev", display_name="Dev", is_main=False, color_hex="#2563EB", running=False,
             signed_in=True, account_label="dev@example.com", rows=[("5h", 12.0, _in(4.3)), ("7d", 18.0, _in(130))], usage_fetched=True,
             plan="Pro", sub_status="trialing", sub_ends=_days(2), sub_renews=False),       # ends, much left: on top
        dict(key="Lab", display_name="Lab", is_main=False, color_hex="#10B981", running=True, window_count=0,
             signed_in=False),
        dict(key="Team", display_name="Team", is_main=False, color_hex="#E4E4E7", running=False,
             signed_in=True, usage_error="401", login_issue="Session expired"),
    ]
    themes = [colour for _, colour in c.taskbar_tagger.THEMES]
    for i, name in enumerate(("Studio", "Client", "Research", "Design", "Backup", "Support", "Sales", "Docs", "Ops", "Beta",
                              "Video", "Music", "Travel", "Garden", "Archive", "Writing", "Finance", "School", "Radio")):
        base.append(dict(key=name, display_name=name, is_main=False, color_hex=themes[(i + 6) % len(themes)], running=i % 3 != 1,
                         window_count=1, signed_in=True, account_label=f"{name.lower()}@example.com", usage_fetched=True, plan="Pro",
                         rows=[("5h", float(i * 37 % 101), _in(1 + i % 4)), ("7d", float(i * 23 % 97), _in(20 + 7 * i))]))
    return [c.AccountSnapshot(profile_dir=None, userdata_dir=None, **d) for d in base[:n]]


def main() -> None:
    out = Path(sys.argv[1])
    size = next((a for a in sys.argv[2:] if "x" in a and a[0].isdigit()), "1180x860")
    n = int(sys.argv[sys.argv.index("--accounts") + 1]) if "--accounts" in sys.argv else 5
    w, h = (int(v) for v in size.split("x"))
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    import studio_core
    import studio_quick

    app = QApplication(sys.argv[:1])
    import i18n
    i18n.set_language(sys.argv[sys.argv.index("--lang") + 1] if "--lang" in sys.argv
                      else "en" if "--en" in sys.argv else "ar", persist=False)
    app.setLayoutDirection(i18n.qt_direction())
    import studio_ui
    import usage_history
    studio_ui.apply_brand_font(app)
    if "--no-claude" in sys.argv:          # the bar shown when Claude Desktop is not on the PC
        import engine
        engine.find_app_exe = lambda *a, **k: None
    with mock.patch.object(studio_core, "list_account_snapshots", side_effect=lambda **_: sample(n)), \
         mock.patch.object(studio_core, "get_studio_pref", side_effect=lambda name, default=None:
             False if name == "animations" and "--no-motion" in sys.argv else default),          mock.patch.object(studio_core, "set_studio_pref"),          mock.patch.object(studio_core, "list_code_sessions", side_effect=lambda **_: sample_sessions()),          mock.patch.object(usage_history, "record"), \
         mock.patch.object(studio_core, "refresh_subscriptions", return_value=0):   # nor the real plan dates
        win = studio_quick.StudioQuickWindow(enable_tray=False)
        for t in (win._poll_timer, win._usage_timer):
            t.stop()
        win.resize(w, h)
        win.show()

        if "--claude-update" in sys.argv:      # the bar while Claude Desktop is updated: waiting, installing, stuck
            stage = sys.argv[sys.argv.index("--claude-update") + 1]
            win.claude_updater._on_stage(stage, ["Work", "Dev"] if stage == "waiting" else [])

        def grab():
            win._view.grabWindow().save(str(out))
            print("saved", out)
            os._exit(0)

        if "--switch" in sys.argv:        # exercise the live switch, then grab
            QTimer.singleShot(1200, lambda: win.apply_language("ar" if i18n.current() == "en" else "en"))
        wait = int(sys.argv[sys.argv.index("--wait") + 1]) if "--wait" in sys.argv else 2500   # ms, after the intro
        QTimer.singleShot(wait, grab)
        QTimer.singleShot(15000, lambda: os._exit(3))
        app.exec()


if __name__ == "__main__":
    main()
