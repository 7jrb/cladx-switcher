# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Cladx Switcher Setup: the branded installer window (QML) around install_core.

    CladxSwitcher-Setup.exe            install or update for the current user (no admin rights)
    CladxSwitcher-Setup.exe --silent [--dir PATH] [--desktop] [--no-shortcuts] [--no-register]
    CladxSwitcher-Setup.exe --update --dir PATH
                                       started by the app's Update button: the window installs at once
                                       into PATH (the running app's folder), then opens the app again
    python installer/setup_app.py --demo [--page welcome|progress|done|error]
                                       the same window with nothing written (previews, screenshots)
    CladxSwitcher-Setup.exe --selftest load the window off-screen and exit 0 if it loads (build check)
"""
from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QUICK_BACKEND", "software")      # same renderer as the app: works on every GPU
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(ROOT / "app"))

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot  # noqa: E402
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication, QIcon  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog  # noqa: E402

import install_core  # noqa: E402

try:
    from updates import STUDIO_VERSION as VERSION      # one version number for the app and its setup
except Exception:                                      # pragma: no cover - frozen without updates
    VERSION = "1.0.11"
BRAND_FONTS = ("thmanyah sans", "Segoe UI Variable Display", "Segoe UI")


class SetupBridge(QObject):
    changed = Signal()
    progressed = Signal(float, str)
    finished = Signal(bool, str)

    def __init__(self, demo: bool, page: str, target: str = "", update: bool = False):
        super().__init__()
        self._demo = demo
        self._page = page
        self._update = update
        self._progress, self._status, self._error = 0.0, "", ""
        self._existing = "" if demo else (install_core.installed_version() or "")
        where = None if demo else install_core.installed_location()
        self._target = target or str(where or install_core.default_install_dir())
        self._desktop = False
        self._exe: Path | None = None
        if demo and page == "update":
            self._existing, self._page = "0.9.0", "welcome"
        if demo and page == "progress":
            self._progress, self._status = 0.62, "Copying files"
        if demo and page == "error":
            self._error = "Cladx Switcher could not write to this folder. Choose another folder and try again."
        self.progressed.connect(self._on_progress)
        self.finished.connect(self._on_finished)

    # --- properties --------------------------------------------------------------------- #
    def _get(name):                                             # noqa: N805 - tiny helper
        return lambda self: getattr(self, name)

    version = Property(str, lambda self: VERSION, constant=True)
    updating = Property(bool, lambda self: self._update, constant=True)
    existing = Property(str, _get("_existing"), notify=changed)
    target = Property(str, _get("_target"), notify=changed)
    desktop = Property(bool, _get("_desktop"), notify=changed)
    page = Property(str, _get("_page"), notify=changed)
    progress = Property(float, _get("_progress"), notify=changed)
    status = Property(str, _get("_status"), notify=changed)
    error = Property(str, _get("_error"), notify=changed)

    @Slot(bool)
    def setDesktop(self, on: bool) -> None:                     # noqa: N802 - QML naming
        self._desktop = on
        self.changed.emit()

    @Slot()
    def chooseFolder(self) -> None:                             # noqa: N802
        folder = QFileDialog.getExistingDirectory(None, "Install Cladx Switcher in", self._target)
        if folder:
            path = Path(folder)
            if path.name != install_core.APP_NAME:
                # always a folder of its own: uninstall removes the whole install folder, so a folder
                # chosen empty (D:\Apps) would lose whatever is put there later
                path = path / install_core.APP_NAME
            self._target = str(path)
            self.changed.emit()

    @Slot()
    def install(self) -> None:
        self._page, self._progress, self._status = "progress", 0.0, "Preparing"
        self.changed.emit()
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self) -> None:
        report = lambda f, s: self.progressed.emit(f, s)        # noqa: E731 - queued to the UI thread
        try:
            if self._demo:
                for i in range(101):
                    time.sleep(0.03)
                    report(i / 100, "Copying files" if i < 90 else "Creating shortcuts")
                self.finished.emit(True, "")
                return
            target = Path(self._target)
            # Update of a copy that is not the registered install (a portable zip): its files only, so
            # the Apps entry and the Start-menu shortcut keep pointing at the real install
            registered = install_core.installed_location()
            owns = not self._update or registered is None or _same_folder(registered, target)
            plan = install_core.Plan(install_core.payload_path(), target, VERSION, desktop=self._desktop,
                                     start_menu=owns, register=owns)
            self._exe = install_core.install(plan, report)
            self.finished.emit(True, "")
        except Exception as exc:                                # shown on the error page
            self.finished.emit(False, str(exc) or exc.__class__.__name__)

    def _on_progress(self, fraction: float, status: str) -> None:
        self._progress, self._status = fraction, status
        self.changed.emit()

    def _on_finished(self, ok: bool, message: str) -> None:
        self._page, self._error = ("done", "") if ok else ("error", message)
        self.changed.emit()
        if ok and self._update:                                 # the Update button: straight back to the app
            from PySide6.QtCore import QTimer

            QTimer.singleShot(1400, lambda: self.finish(True))

    @Slot(bool)
    def finish(self, launch: bool) -> None:
        if launch and self._exe is not None and not self._demo:
            install_core.launch(self._exe)
        QGuiApplication.quit()

    @Slot()
    def retry(self) -> None:
        self._page, self._error = "welcome", ""
        self.changed.emit()


def _same_folder(a: Path, b: Path) -> bool:
    try:
        return os.path.normcase(str(a.resolve())) == os.path.normcase(str(b.resolve()))
    except OSError:
        return False


def _brand_font(app: QApplication) -> None:
    families = set(QFontDatabase.families())
    family = next((f for f in BRAND_FONTS if f in families), "Segoe UI")
    font = QFont(family, 10)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    app.setFont(font)


def _silent(argv: list[str]) -> int:
    """`Setup.exe --silent [--dir PATH] [--desktop] [--no-shortcuts] [--no-register]`: no window."""
    target = Path(argv[argv.index("--dir") + 1]) if "--dir" in argv else (
        install_core.installed_location() or install_core.default_install_dir())
    plan = install_core.Plan(install_core.payload_path(), target, VERSION,
                             start_menu="--no-shortcuts" not in argv,
                             desktop="--desktop" in argv and "--no-shortcuts" not in argv,
                             register="--no-register" not in argv)
    try:
        install_core.install(plan)
    except Exception as exc:
        (target.parent / "CladxSwitcher-setup-error.txt").write_text(str(exc), encoding="utf-8")
        return 1
    return 0


def _window_failed(errors: list[str]) -> None:
    """Say so instead of closing without a word (a windowed exe has no console for Qt's warnings)."""
    from PySide6.QtWidgets import QMessageBox

    detail = "\n".join(errors[-6:]) or "The window file could not be loaded."
    QMessageBox.critical(None, "Cladx Switcher Setup",
                         "Setup could not open its window.\n\n"
                         "Download CladxSwitcher-<version>-win64.zip from the same release, unzip it and run "
                         f"CladxSwitcher.exe instead.\n\nDetails:\n{detail}")


def main(argv: list[str]) -> int:
    if "--silent" in argv:
        return _silent(argv)
    selftest = "--selftest" in argv
    if selftest:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"             # nothing appears on screen
    demo = "--demo" in argv or selftest
    page = argv[argv.index("--page") + 1] if "--page" in argv else "welcome"
    update = "--update" in argv and not demo
    target = argv[argv.index("--dir") + 1] if "--dir" in argv and argv.index("--dir") + 1 < len(argv) else ""
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        __import__("PySide6.QtCore", fromlist=["Qt"]).Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv)
    app.setApplicationName("Cladx Switcher Setup")
    _brand_font(app)
    icon = ROOT / "assets" / "studio_emblem.png"
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))
    bridge = SetupBridge(demo, page, target if update else "", update)
    global ENGINE
    engine = ENGINE = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("setup", bridge)
    engine.rootContext().setContextProperty("emblemUrl", QUrl.fromLocalFile(str(icon)).toString())
    errors: list[str] = []
    engine.warnings.connect(lambda found: errors.extend(e.toString() for e in found))
    engine.load(QUrl.fromLocalFile(str(ROOT / "installer" / "Setup.qml")))
    if not engine.rootObjects():
        if not selftest:
            _window_failed(errors)
        return 1
    if selftest:
        return 0
    if update:
        from PySide6.QtCore import QTimer

        QTimer.singleShot(250, bridge.install)                  # no welcome page: the click was the choice
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
