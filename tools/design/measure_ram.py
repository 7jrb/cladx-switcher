"""Compare RAM of the classic widget window and the Qt Quick window on the same sample accounts.

    python tools/design/measure_ram.py classic|quick

Prints working set and private bytes (MB): visible after 5 s, then hidden (tray) after trimming.
"""
from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "tools" / "design"))


class PMC(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t), ("PrivateUsage", ctypes.c_size_t)]


def mem() -> tuple[float, float]:
    k = ctypes.WinDLL("kernel32"); p = ctypes.WinDLL("psapi")
    k.GetCurrentProcess.restype = wintypes.HANDLE
    p.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
    c = PMC(); c.cb = ctypes.sizeof(PMC)
    p.GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(c), c.cb)
    return c.WorkingSetSize / 2**20, c.PrivateUsage / 2**20


def main() -> None:
    which = sys.argv[1]
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    import studio_core
    import studio_ui
    from preview_app import sample

    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setStyleSheet(studio_ui.APP_STYLESHEET)
    with mock.patch.object(studio_core, "list_account_snapshots", side_effect=lambda **_: sample(5)), \
         mock.patch.object(studio_core, "get_studio_pref", side_effect=lambda name, default=None: default):
        if which == "quick":
            import studio_quick
            win = studio_quick.StudioQuickWindow(enable_tray=False)
        else:
            win = studio_ui.StudioWindow(enable_tray=False)
        for t in (win._poll_timer, win._usage_timer):
            t.stop()
        win.resize(1180, 880)
        win.show()

        def visible():
            ws, pv = mem()
            print(f"{which:8s} visible  working-set {ws:6.1f} MB   private {pv:6.1f} MB", flush=True)
            win.hide()
            QTimer.singleShot(2500, hidden)

        def hidden():
            ws, pv = mem()
            print(f"{which:8s} hidden   working-set {ws:6.1f} MB   private {pv:6.1f} MB", flush=True)
            os._exit(0)

        QTimer.singleShot(5000, visible)
        QTimer.singleShot(30000, lambda: os._exit(3))
        app.exec()


if __name__ == "__main__":
    main()
