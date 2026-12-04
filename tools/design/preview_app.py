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


def sample(n: int):
    import studio_core as c
    base = [
        dict(key="Main", display_name="Main", is_main=True, color_hex="#D97757", running=True, window_count=1,
             signed_in=True, account_label="main@example.com", rows=[("5h", 34.0, ""), ("7d", 61.0, "")], usage_fetched=True, login_expires=_days(26)),
        dict(key="Work", display_name="Work", is_main=False, color_hex="#DC2626", running=True, window_count=1,
             signed_in=True, account_label="work@example.com", rows=[("5h", 88.0, ""), ("7d", 92.0, "")], usage_fetched=True, login_expires=_days(5)),
        dict(key="Dev", display_name="Dev", is_main=False, color_hex="#2563EB", running=False,
             signed_in=True, account_label="dev@example.com", rows=[("5h", 12.0, ""), ("7d", 18.0, "")], usage_fetched=True),
        dict(key="Lab", display_name="Lab", is_main=False, color_hex="#10B981", running=True, window_count=0,
             signed_in=False),
        dict(key="Team", display_name="Team", is_main=False, color_hex="#E4E4E7", running=False,
             signed_in=True, usage_error="401"),
    ]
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
    with mock.patch.object(studio_core, "list_account_snapshots", side_effect=lambda **_: sample(n)), \
         mock.patch.object(studio_core, "get_studio_pref", side_effect=lambda name, default=None: default),          mock.patch.object(studio_core, "set_studio_pref"),          mock.patch.object(usage_history, "record"):         # sample accounts never reach the real history
        win = studio_quick.StudioQuickWindow(enable_tray=False)
        for t in (win._poll_timer, win._usage_timer):
            t.stop()
        win.resize(w, h)
        win.show()

        def grab():
            win._view.grabWindow().save(str(out))
            print("saved", out)
            os._exit(0)

        if "--switch" in sys.argv:        # exercise the live switch, then grab
            QTimer.singleShot(1200, lambda: win.apply_language("ar" if i18n.current() == "en" else "en"))
        QTimer.singleShot(2500, grab)
        QTimer.singleShot(15000, lambda: os._exit(3))
        app.exec()


if __name__ == "__main__":
    main()
