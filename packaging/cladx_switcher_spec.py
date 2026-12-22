# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
# PyInstaller spec: one folder with CladxSwitcher.exe (the app, no console) and cladx.exe (the CLI).
#
#   python tools/build_exe.py            # copies this file to <work>/cladx_switcher.spec, builds, zips
#
# Kept as .py because the project's .gitignore ignores *.spec. CLADX_ROOT is set by build_exe.py.
#
# Both programs share one _internal folder. State (data/) is written next to the .exe files, so
# install into a folder the user can write to, e.g. %LOCALAPPDATA%\Programs\CladxSwitcher.
# Promo art (assets/brand, assets/identity) is left out; the app never loads it.
import os
import re
import sys
from pathlib import Path

ROOT = Path(os.environ["CLADX_ROOT"]).resolve()
ICON = ROOT / "data" / "icons" / "_studio_app.ico"
sys.path.insert(0, str(ROOT / "packaging"))
from version_info import version_info  # noqa: E402

VERSION = re.search(r'STUDIO_VERSION = "([^"]+)"', (ROOT / "app" / "updates.py").read_text(encoding="utf-8")).group(1)

datas = [
    (str(ROOT / "qml"), "qml"),
    (str(ROOT / "locales"), "locales"),
    (str(ROOT / "assets" / "themes"), "assets/themes"),
    (str(ROOT / "assets" / "ui"), "assets/ui"),          # switch images the stylesheet points at
    (str(ROOT / "assets" / "guide"), "assets/guide"),    # welcome guide pictures
    (str(ROOT / "assets" / "icons"), "assets/icons"),    # glass heading icons (windows, tabs, sections)
]
for name in ("studio_emblem.png", "empty_state.png", "relay_orb.png", "tray_mark.png", "vault_shield.png",
             "icon_github.png", "icon_discord.png"):
    datas.append((str(ROOT / "assets" / name), "assets"))

hidden = ["crash_log", "shared_sessions", "studio_features", "studio_extras", "studio_dialogs", "updates", "global_hotkeys",
          "window_titles", "claude_notices", "detached", "open_account", "shell_link", "move_all", "diagnostics", "auto_report", "tidy_sessions", "rescue",
          "limit_watch", "usage_history", "warmup", "warmup_dialog", "token_usage", "token_dialog", "glass", "command_palette", "claude_finder",
          "motion", "motion_fx", "gpt_accounts", "gpt_move", "gpt_dialog", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtSvg"]
excludes = ["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
            "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtPdf"]

app_a = Analysis([str(ROOT / "studio.pyw")], pathex=[str(ROOT / "app")], datas=datas,           # noqa: F821
                 hiddenimports=hidden, excludes=excludes, noarchive=False)
cli_a = Analysis([str(ROOT / "cladx.py")], pathex=[str(ROOT / "app")], hiddenimports=["studio_features", "shell_link", "rescue", "move_all", "limit_watch",
                                                                               "gpt_accounts", "gpt_move"],  # noqa: F821
                 excludes=excludes, noarchive=False)

# Qt modules the app never loads (WebEngine alone is ~200 MB). Dropped from both programs.
_UNUSED = ("webengine", "quick3d", "qt3d", "pdf", "charts", "datavisualization", "graphs", "location",
           "multimedia", "spatialaudio", "virtualkeyboard", "qt5compat", "qttest", "sensors", "serialport",
           "remoteobjects", "scxml", "texttospeech", "positioning", "bluetooth", "nfc", "designer")


def _keep(entries):
    return [e for e in entries if not any(word in e[0].lower().replace("/", "\\") for word in _UNUSED)]


for _a in (app_a, cli_a):
    _a.binaries = _keep(_a.binaries)
    _a.datas = _keep(_a.datas)

app_exe = EXE(PYZ(app_a.pure), app_a.scripts, [], exclude_binaries=True,               # noqa: F821
              name="CladxSwitcher", console=False, icon=str(ICON) if ICON.is_file() else None,
              version=version_info(VERSION, "Cladx Switcher", "CladxSwitcher.exe"))
cli_exe = EXE(PYZ(cli_a.pure), cli_a.scripts, [], exclude_binaries=True,               # noqa: F821
              name="cladx", console=True, icon=str(ICON) if ICON.is_file() else None,
              version=version_info(VERSION, "Cladx Switcher command line", "cladx.exe"))

COLLECT(app_exe, app_a.binaries, app_a.datas, cli_exe, cli_a.binaries, cli_a.datas,   # noqa: F821
        name="CladxSwitcher")
