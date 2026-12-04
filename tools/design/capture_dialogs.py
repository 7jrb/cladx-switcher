"""Grab every secondary surface of the studio (dialogs, menus, message boxes, floating bar) to PNGs.

    python tools/design/capture_dialogs.py OUT_DIR [--en]

Sample data only: no real profile, session or token is read. Used to check that every surface
shares the main window's look.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"


def main() -> None:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

    import i18n
    app = QApplication(sys.argv[:1])
    i18n.set_language(sys.argv[sys.argv.index("--lang") + 1] if "--lang" in sys.argv
                      else "en" if "--en" in sys.argv else "ar", persist=False)
    app.setLayoutDirection(i18n.qt_direction())
    import studio_core
    import studio_quick
    import studio_ui
    from preview_app import sample
    studio_ui.apply_brand_font(app)
    app.setStyleSheet(studio_ui.APP_STYLESHEET)

    def grab(widget, name, size=None):
        if size:
            widget.resize(*size)
        widget.show()
        app.processEvents()
        widget.grab().save(str(out / f"{name}.png"))
        widget.hide()
        print("saved", name)

    snaps = sample(5)
    sess = studio_core.CodeSessionEntry(
        source_key="Work", source_name="Work", account_uuid="a", org_uuid="o", filename="local_x.json",
        file_path=Path("x.json"), cli_session_id="c1", title="Fix the checkout flow", cwd=r"C:\Projects\Shop",
        last_activity="2026-12-04 03:10", sort_ts=1.0, raw_tokens=212000, raw_bytes=4_800_000)
    sess2 = studio_core.CodeSessionEntry(
        source_key=snaps[0].key, source_name=snaps[0].display_name, account_uuid="a", org_uuid="o",
        filename="local_y.json", file_path=Path("y.json"), cli_session_id="c2", title="Landing page redesign",
        cwd=r"C:\Projects\Site", last_activity="2026-12-03 22:41", sort_ts=0.5, raw_tokens=48000, is_compact=True)
    distilled = {
        "seed_user_text": "1. Primary Request and Intent:\n   Finish the checkout flow and keep the old cart working.\n\n"
                          "8. Current Work:\n   Payment step done; shipping form next.\n\n"
                          "## Recent user requests:\nAdd the address autocomplete, then run the tests.",
        "final_assistant_text": "Payment step is done and the tests pass.", "raw_tokens": 212000,
    }
    with mock.patch.object(studio_core, "list_code_sessions", return_value=[sess, sess2]), \
         mock.patch.object(studio_core, "relay_target_ready", side_effect=lambda s: s.key != snaps[-1].key), \
         mock.patch.object(studio_core, "prepare_compact_relay", return_value=distilled), \
         mock.patch.object(studio_core, "get_studio_pref", side_effect=lambda name, default=None: default), \
         mock.patch.object(studio_core, "set_studio_pref"), \
         mock.patch.object(studio_core, "get_profile_color", return_value="#2563EB"), \
         mock.patch.object(studio_core, "suggest_new_profile_color", return_value="#2563EB"),          mock.patch("updates.set_autostart"):               # captures never touch the Run key
        grab(studio_ui.AddAccountDialog(), "dialog_add_account")
        relay = studio_ui.SessionRelayDialog(snaps)
        grab(relay, "dialog_relay", (980, 600))
        relay._on_preview()
        grab(relay, "dialog_relay_preview", (980, 600))

        import studio_dialogs
        import usage_history
        from datetime import date, timedelta

        class _Win(studio_ui.QWidget):
            def hotkey_failures(self):
                return []

            def apply_usage_interval(self):
                pass

            def apply_global_hotkeys(self):
                pass

        settings = studio_dialogs.SettingsDialog(_Win())
        grab(settings, "dialog_settings")
        for i in range(1, settings.tabs.count()):
            settings.tabs.setCurrentIndex(i)
            grab(settings, f"dialog_settings_{i}")
        today = date.today()
        fake = {"Work": {"days": {(today - timedelta(days=d)).isoformat(): {"used": u, "peak5": min(100, u * 6)}
                                  for d, u in enumerate([6.5, 11, 0, 4, 14.5, 9, 3, 0, 7, 12, 5, 8, 2, 10])}}}
        with mock.patch.object(usage_history, "load", return_value=fake):
            hist = studio_dialogs.UsageHistoryDialog(snaps)
            idx = hist.account.findData("Work")
            hist.account.setCurrentIndex(max(0, idx))
            grab(hist, "dialog_history", (820, 560))

        import studio_extras
        grab(studio_extras.WelcomeGuide(_Win()), "dialog_welcome")
        guide = studio_extras.WelcomeGuide(_Win())
        for step in (1, 2):
            guide._go(1)                                   # relative: one page forward
            grab(guide, f"dialog_welcome_{step}")
        grab(studio_extras.WorkModesDialog(snaps, lambda key: None), "dialog_work_modes")
        grab(studio_extras.SyncSetupDialog(snaps), "dialog_sync")
        grab(studio_extras.PinDialog(i18n.tr('أدخل رمز PIN'), i18n.tr('أدخل رمز PIN'), confirm=False), "dialog_pin")
        search = studio_extras.ConversationSearchDialog(_Win())
        search.query.setText("checkout")
        search._show([(sess, ""), (sess2, "… the checkout page keeps the old cart …")])
        grab(search, "dialog_search", (860, 480))
        toast = studio_extras.AutopilotToast(
            i18n.tr('{0} وصل إلى حده', "Work"),
            i18n.tr('«{0}» توقفت في {1}. ستُنقل إلى {2} وتُفتح هناك خلال {3} ثوانٍ.', sess.title, "Work", "MAX", 10),
            i18n.tr('انقلها الآن'), seconds=10)
        grab(toast, "toast_autopilot")

    box = studio_ui.build_brand_box(None, "warning", i18n.tr('تأكيد'),
                                    i18n.tr("سيُحذف الحساب '{0}' وبياناته من الجهاز نهائياً. هل تريد المتابعة؟", "Work"),
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                    QMessageBox.StandardButton.No)
    grab(box, "messagebox")
    dlg = QInputDialog()
    dlg.setWindowTitle(i18n.tr('تغيير ثيم الحساب'))
    dlg.setLabelText(i18n.tr('اختر الثيم:'))
    dlg.setComboBoxItems([label for label, _ in studio_ui.theme_choices()])
    grab(dlg, "inputdialog")

    floating = studio_ui.FloatingSwitcher()
    if hasattr(floating, "update_accounts"):
        floating.update_accounts(snaps)
    grab(floating, "floating")

    with mock.patch.object(studio_core, "list_account_snapshots", side_effect=lambda **_: snaps), \
         mock.patch.object(studio_core, "get_studio_pref", side_effect=lambda name, default=None: default), \
         mock.patch.object(studio_core, "set_studio_pref"):
        win = studio_quick.StudioQuickWindow(enable_tray=False)
        for t in (win._poll_timer, win._usage_timer):
            t.stop()
        win._snapshots = snaps
        m = win._menu()
        win._add(m, "tag", "#E9DFD2", i18n.tr('تغيير الاسم المختصر'), lambda: None)
        win._add(m, "palette", "#2563EB", i18n.tr('تغيير الثيم'), lambda: None)
        win._add(m, "folder", "#E9DFD2", i18n.tr('فتح مجلد البيانات'), lambda: None)
        m.addSeparator()
        win._add(m, "trash", "#F08A7A", i18n.tr('حذف الحساب المعزول'), lambda: None)
        m.popup(QPoint(200, 200))
        app.processEvents()
        m.grab().save(str(out / "menu_account.png"))
        m.close()
        print("saved menu_account")
    os._exit(0)


if __name__ == "__main__":
    main()
