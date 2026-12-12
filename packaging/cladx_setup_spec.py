# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
# PyInstaller spec for CladxSwitcher-Setup-<version>.exe: one file holding the branded installer
# (installer/setup_app.py + Setup.qml) and the release zip it unpacks.
#
#   python tools/build_setup.py          # sets CLADX_ROOT and CLADX_PAYLOAD, then builds this
#
# Kept as .py because the project's .gitignore ignores *.spec.
import os
import sys
from pathlib import Path

ROOT = Path(os.environ["CLADX_ROOT"]).resolve()
PAYLOAD = Path(os.environ["CLADX_PAYLOAD"]).resolve()
VERSION = os.environ.get("CLADX_VERSION", "1.0.17")
ICON = ROOT / "data" / "icons" / "_studio_app.ico"
sys.path.insert(0, str(ROOT / "packaging"))
from version_info import version_info  # noqa: E402

datas = [
    (str(ROOT / "installer" / "Setup.qml"), "installer"),
    (str(ROOT / "assets" / "studio_emblem.png"), "assets"),
    (str(PAYLOAD), "."),
]
excludes = ["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
            "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtPdf"]

a = Analysis([str(ROOT / "installer" / "setup_app.py")], pathex=[str(ROOT / "app"), str(ROOT / "installer")],  # noqa: F821
             datas=datas, hiddenimports=["install_core", "updates", "PySide6.QtQuick", "PySide6.QtQml",
                                         "PySide6.QtNetwork"],
             excludes=excludes, noarchive=False)

# Never add "qmlmodels": Qt6Quick.dll links Qt6QmlModels.dll, and without it `import QtQuick` fails
# on every PC that has no PySide6 on PATH (Setup 1.0.3 closed there without a window). build_setup.py
# runs the built Setup with a clean PATH to catch any DLL dropped here that the window still needs.
_UNUSED = ("webengine", "quick3d", "qt3d", "pdf", "charts", "datavisualization", "graphs", "location",
           "multimedia", "spatialaudio", "virtualkeyboard", "qt5compat", "qttest", "sensors", "serialport",
           "remoteobjects", "scxml", "texttospeech", "positioning", "bluetooth", "nfc", "designer",
           "qtquick/controls", "qtquick\\controls", "quickcontrols", "quicktemplates", "quickdialogs",
           "qtquick/dialogs", "qtquick\\dialogs", "shapes", "lottie", "timeline", "wayland")


def _keep(entries):
    return [e for e in entries if not any(w in e[0].lower().replace("/", "\\") for w in _UNUSED)
            or e[0].lower().endswith(".zip")]


a.binaries = _keep(a.binaries)
a.datas = _keep(a.datas)

exe = EXE(PYZ(a.pure), a.scripts, a.binaries, a.datas, [],                              # noqa: F821
          name=f"CladxSwitcher-Setup-{VERSION}", console=False, upx=False,
          icon=str(ICON) if ICON.is_file() else None,
          version=version_info(VERSION, "Cladx Switcher Setup", f"CladxSwitcher-Setup-{VERSION}.exe"))
