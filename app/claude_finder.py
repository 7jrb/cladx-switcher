# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""What the app does when Claude Desktop is not on this PC.

The main window says so and offers three ways out:
  * Install Claude: winget (Windows' own package manager) downloads Anthropic's installer from
    downloads.claude.ai and checks its SHA256 before running it, in a console window the user
    can see. Without winget, Claude's download page opens in the browser instead.
  * Locate it: the user picks claude.exe; only Claude Desktop is accepted (engine.is_desktop_exe).
  * Search again.
While an install runs, the app looks for Claude every few seconds and carries on by itself.

The install is the one network action besides each account's claude.ai requests and the update
check. It runs only when the user presses Install Claude, and it sends nothing about the user.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QMessageBox

import engine
import motion_fx
from i18n import tr

WINGET_ID = "Anthropic.Claude"
DOWNLOAD_URL = "https://claude.ai/download"
POLL_MS = 4000                 # a local check (Get-AppxPackage), only while an install is running
EXIT_GRACE_S = 10.0            # the package can register a moment after winget exits
BROWSER_WAIT_S = 15 * 60       # after opening the download page, keep looking this long
CREATE_NEW_CONSOLE = 0x00000010
MISSING_TEXT = 'تطبيق Claude Desktop غير مثبت على هذا الجهاز. كل حساب يفتح فيه، فثبّته أو حدّد مكانه.'


def winget_command() -> list[str] | None:
    exe = shutil.which("winget")
    return [exe, "install", "--id", WINGET_ID, "--exact", "--source", "winget"] if exe else None


class ClaudeFinder(QObject):
    """Owns "is Claude Desktop here?" for one window. `missing` and `installing` drive the bar."""

    changed = Signal()
    _checked = Signal(object, bool)          # (exe or None, asked by the user), from a worker thread

    def __init__(self, win):
        super().__init__(win)
        self._win = win
        self.missing = False
        self.installing = False
        self._proc: subprocess.Popen | None = None
        self._exited_at = 0.0
        self._deadline = 0.0
        self._busy = False
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(lambda: self.check(manual=False))
        self._checked.connect(self._on_checked)

    # --- looking ---------------------------------------------------------------------------- #
    def check(self, manual: bool = False) -> None:
        if self._busy:
            return
        self._busy = True
        threading.Thread(target=self._work, args=(manual,), daemon=True).start()

    def _work(self, manual: bool) -> None:
        try:
            exe = engine.find_app_exe(refresh=True, app=engine.CLAUDE)
        except Exception:
            exe = None
        self._checked.emit(exe, manual)

    def _on_checked(self, exe, manual: bool) -> None:
        self._busy = False
        was_missing = self.missing
        self.missing = exe is None
        self._win._version_ready.emit(engine.app_version(exe) if exe else tr('غير مثبت'))
        if exe is not None:
            if was_missing or self.installing:
                self._win._set_status(tr('وجدنا Claude Desktop. يمكنك فتح حساباتك الآن.'))
            self._stop()
        elif self.installing and self._gave_up():
            self._stop()
            self._win._set_status(tr('لم يكتمل تثبيت Claude Desktop. جرّب مرة ثانية أو ثبّته من موقعه.'))
        elif manual:
            self._win._set_status(tr('ما زال Claude Desktop غير موجود.'))
        self.changed.emit()

    def _gave_up(self) -> bool:
        if self._proc is not None:
            if self._proc.poll() is None:
                return False
            if not self._exited_at:
                self._exited_at = time.monotonic()
            return time.monotonic() - self._exited_at > EXIT_GRACE_S
        return time.monotonic() > self._deadline

    def _stop(self) -> None:
        self._timer.stop()
        self.installing = False
        self._proc, self._exited_at, self._deadline = None, 0.0, 0.0

    # --- the three ways out ----------------------------------------------------------------- #
    def install(self) -> None:
        if self.installing:
            return
        cmd = winget_command()
        if cmd:
            try:
                self._proc = subprocess.Popen(cmd, creationflags=CREATE_NEW_CONSOLE)
            except OSError:
                self._proc, cmd = None, None
        if cmd:
            self._win._set_status(tr('يُثبَّت Claude Desktop في نافذة ويندوز المفتوحة. وافق على الشروط هناك إن '
                                     'طُلب منك، وسنكمل تلقائياً عند انتهائه.'))
        else:
            QDesktopServices.openUrl(QUrl(DOWNLOAD_URL))
            self._deadline = time.monotonic() + BROWSER_WAIT_S
            self._win._set_status(tr('فُتحت صفحة تحميل Claude. ثبّته ثم ارجع هنا، وسنجده تلقائياً.'))
        self.installing = True
        self.changed.emit()
        self._timer.start()

    def pick(self) -> None:
        import studio_ui

        start = os.environ.get("LOCALAPPDATA") or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self._win, tr('اختر ملف claude.exe'), start,
                                              "claude.exe (claude.exe);;*.exe (*.exe)")
        if not path:
            return
        try:
            engine.set_custom_app_exe(Path(path), app=engine.CLAUDE)
        except ValueError:
            studio_ui.warn(self._win, tr('حدّد مكانه'),
                           tr('هذا ليس تطبيق Claude Desktop. اختر claude.exe من مجلد تثبيت Claude Desktop، '
                              'وليس Claude Code.'))
            return
        except OSError as exc:
            studio_ui.fail(self._win, tr('خطأ'), str(exc))
            return
        self.check(manual=True)

    def prompt(self) -> None:
        """Opening an account found no Claude Desktop: the same choices as the bar, in a box."""
        import studio_ui

        self.missing = True
        self.changed.emit()
        box = studio_ui.build_brand_box(self._win, "warning", tr('تعذر التشغيل'), tr(MISSING_TEXT),
                                        QMessageBox.StandardButton.Cancel)
        cancel = box.button(QMessageBox.StandardButton.Cancel)
        cancel.setText(tr('إلغاء'))
        install = box.addButton(tr('ثبّت Claude'), QMessageBox.ButtonRole.AcceptRole)
        install.setObjectName("PrimaryBtn")
        locate = box.addButton(tr('حدّد مكانه'), QMessageBox.ButtonRole.ActionRole)
        for btn in box.buttons():
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
        box.setDefaultButton(install)
        motion_fx.run_dialog(box)
        clicked = box.clickedButton()
        if clicked is install:
            self.install()
        elif clicked is locate:
            self.pick()
