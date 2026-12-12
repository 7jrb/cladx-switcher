# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Install / uninstall logic for Cladx Switcher, shared by Setup.exe and the app's --uninstall
(no UI here, so it can be tested on its own).

Per-user install, no admin rights:
  * files      %LOCALAPPDATA%\\Programs\\Cladx Switcher   (the user's own Programs folder)
  * Start menu <Programs>\\Cladx Switcher.lnk, carrying the app's AppUserModelID (taskbar icon)
  * Apps list  HKCU\\...\\Uninstall\\CladxSwitcher         (uninstall from Windows Settings)

The app keeps its state next to the .exe (data\\ and ClaudeProfiles\\, i.e. the user's accounts),
so an update replaces only the program files and never touches those two folders.
"""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import time
import zipfile
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import paths
import shell_link
import winproc

APP_NAME = "Cladx Switcher"
APP_EXE = "CladxSwitcher.exe"
CLI_EXE = "cladx.exe"
APP_ID = "Nitax.ClaudeAccountStudio"          # same AppUserModelID the app stamps on its window
PUBLISHER = "Tevad"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\CladxSwitcher"
RUN_KEY, RUN_VALUE = r"Software\Microsoft\Windows\CurrentVersion\Run", "CladxSwitcher"
WARMUP_TASK = "CladxSwitcher-Warmup"
KEEP = ("data", "ClaudeProfiles", "CodexProfiles")   # the user's settings and accounts: never replaced
# Everything the release package puts in the install folder. Uninstall removes these by name (and
# KEEP too when the owner asks), never "whatever is in the folder": a portable copy run from a
# shared folder, or a silent install with --dir, must not take the folder's other files with it.
APP_ITEMS = ("_internal", APP_EXE, CLI_EXE, "LICENSE", "NOTICE.md")
NO_WINDOW = 0x08000000

Progress = Callable[[float, str], None]


# --- well-known folders ------------------------------------------------------------------ #
KF_FLAG_DONT_VERIFY = 0x4000   # give the path even when the folder does not exist yet


def _known_folder(guid: str) -> Path:
    """SHGetKnownFolderPath, so a redirected %LOCALAPPDATA% in this process cannot mislead us.

    DONT_VERIFY matters: on a fresh Windows account %LOCALAPPDATA%\\Programs does not exist yet, and
    without the flag Windows answers "file not found" instead of the path (Setup crashed on start)."""
    class GUID(ctypes.Structure):
        _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

    import uuid

    u = uuid.UUID(guid)
    g = GUID(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))
    out = ctypes.c_wchar_p()
    hr = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), KF_FLAG_DONT_VERIFY, None, ctypes.byref(out))
    try:
        if hr or not out.value:
            raise OSError(f"Known folder {guid} not found (0x{hr & 0xFFFFFFFF:08X})")
        return Path(out.value)
    finally:
        if out.value:
            ctypes.windll.ole32.CoTaskMemFree(out)


def _folder(guid: str, *fallbacks: Callable[[], Path]) -> Path:
    """The known folder, or the first fallback that gives a path; never raises for Setup's sake."""
    try:
        return _known_folder(guid)
    except OSError:
        pass
    for make in fallbacks:
        try:
            found = make()
        except OSError:
            continue
        if str(found).strip() not in ("", "."):
            return found
    raise OSError(f"Known folder {guid} not found")


def _local_appdata() -> Path:
    try:
        return _known_folder("F1B32785-6FBA-4FCF-9D55-7B8E7F157091")                  # LocalAppData
    except OSError:
        env = os.environ.get("LOCALAPPDATA")
        return Path(env) if env else Path.home() / "AppData" / "Local"


def _roaming_appdata() -> Path:
    try:
        return _known_folder("3EB685DB-65F9-4CF6-A03A-E3EF65729F3D")                  # RoamingAppData
    except OSError:
        env = os.environ.get("APPDATA")
        return Path(env) if env else Path.home() / "AppData" / "Roaming"


def default_install_dir() -> Path:
    return _folder("5CD7AEE2-2219-4A67-B85D-6C9CE15660CB",                           # UserProgramFiles
                   lambda: _local_appdata() / "Programs") / APP_NAME


def start_menu_dir() -> Path:
    return _folder("A77F5D77-2E2B-44C3-A6A2-ABA601054A51",                           # Programs
                   lambda: _roaming_appdata() / "Microsoft" / "Windows" / "Start Menu" / "Programs")


def desktop_dir() -> Path:
    return _folder("B4BFCC3A-DB2C-424C-B029-7FE99A87C641",                           # Desktop
                   lambda: Path.home() / "Desktop")


# --- shortcuts --------------------------------------------------------------------------- #
def write_shortcut(lnk: Path, target: Path, workdir: Path) -> Path:
    """In-process (shell_link), never a hidden PowerShell: that hung on some PCs until its timeout."""
    return shell_link.write_shortcut(lnk, target, workdir=workdir, app_id=APP_ID)


# --- running copies ---------------------------------------------------------------------- #
def running_pids(folder: Path) -> list[int]:
    """PIDs of CladxSwitcher.exe / cladx.exe started from `folder` (read natively, no PowerShell)."""
    folder = folder.resolve()
    pids = []
    for name in (APP_EXE, CLI_EXE):
        for pid, _parent, path, _cmd in winproc.list_processes(name) or []:
            try:
                if path and Path(path).resolve().parent == folder:
                    pids.append(pid)
            except OSError:
                continue
    return pids


IPC_NAME = "ClaudeAccountStudio_IPC_v1"     # the app's single-instance socket (studio_ui)


def _ask_app_to_quit() -> None:
    """The app hides to the tray on close, so ask it over its own socket to quit for real."""
    try:
        from PySide6.QtNetwork import QLocalSocket
    except ImportError:
        return
    sock = QLocalSocket()
    sock.connectToServer(IPC_NAME)
    if sock.waitForConnected(300):
        sock.write(b"QUIT")
        sock.waitForBytesWritten(300)
        sock.disconnectFromServer()


def close_running(folder: Path, wait: float = 10.0) -> None:
    """Ask the app to quit (socket, then taskkill without /F), and force whatever remains."""
    pids = running_pids(folder)
    if not pids:
        return
    _ask_app_to_quit()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and running_pids(folder):
        time.sleep(0.4)
    pids = running_pids(folder)
    for pid in pids:
        subprocess.run(["taskkill", "/PID", str(pid)], capture_output=True, creationflags=NO_WINDOW)
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline and running_pids(folder):
        time.sleep(0.4)
    for pid in running_pids(folder):
        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, creationflags=NO_WINDOW)


# --- install ----------------------------------------------------------------------------- #
@dataclass
class Plan:
    payload: Path                       # the release zip (contains a top folder CladxSwitcher/)
    target: Path
    version: str
    start_menu: bool = True
    desktop: bool = False
    register: bool = True               # write the Windows "Apps" entry
    shortcuts_dir: Path | None = None   # tests point these somewhere harmless
    desktop_dir: Path | None = None
    notes: list[str] = field(default_factory=list)


def _members(zf: zipfile.ZipFile) -> list[tuple[zipfile.ZipInfo, str]]:
    """(entry, path relative to the app folder); the zip's single top folder is dropped."""
    out = []
    for info in zf.infolist():
        parts = Path(info.filename).parts
        if len(parts) < 2 or info.is_dir():
            continue
        rel = Path(*parts[1:])
        if rel.is_absolute() or rel.drive or rel.parts[0] in KEEP or ".." in rel.parts:
            continue
        out.append((info, str(rel)))
    return out


def install(plan: Plan, progress: Progress = lambda f, s: None) -> Path:
    target = plan.target
    progress(0.02, "Preparing")
    target.mkdir(parents=True, exist_ok=True)
    close_running(target)

    old = target / "_internal"                        # program files of the previous version
    if old.exists():
        progress(0.05, "Removing the previous version")
        shutil.rmtree(old, ignore_errors=True)

    with zipfile.ZipFile(plan.payload) as zf:
        members = _members(zf)
        total = sum(i.file_size for i, _ in members) or 1
        done, shown = 0, 0.0
        for info, rel in members:
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            _copy_member(zf, info, dest, target)
            done += info.file_size
            fraction = 0.08 + 0.80 * done / total
            if fraction - shown >= 0.005 or done >= total:    # not once per file: thousands of repaints
                shown = fraction
                progress(fraction, "Copying files")

    exe = target / APP_EXE
    if not exe.is_file():
        raise RuntimeError("The package is incomplete: CladxSwitcher.exe is missing.")

    progress(0.90, "Creating shortcuts")
    if plan.start_menu:
        write_shortcut((plan.shortcuts_dir or start_menu_dir()) / f"{APP_NAME}.lnk", exe, target)
    if plan.desktop:
        write_shortcut((plan.desktop_dir or desktop_dir()) / f"{APP_NAME}.lnk", exe, target)

    if plan.register:
        progress(0.96, "Registering with Windows")
        register(target, plan.version, total)
    progress(1.0, "Done")
    return exe


COPY_TRIES = 12                  # a file in use for a moment (cladx.exe run by a Claude Code status line)


def _copy_member(zf: zipfile.ZipFile, info: zipfile.ZipInfo, dest: Path, target: Path,
                 *, tries: int = COPY_TRIES, pause: float = 0.5) -> None:
    """Write one file of the package. A file Windows holds open for a moment (the status line runs
    cladx.exe every few seconds) is retried, closing the copies started meanwhile, instead of
    stopping the update halfway with the old version already gone."""
    for attempt in range(tries):
        try:
            with zf.open(info) as src, open(dest, "wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
            return
        except PermissionError:
            if attempt == tries - 1:
                raise RuntimeError(f"A file of the app is in use and could not be replaced: {dest.name}. "
                                   "Close Cladx Switcher and any terminal running cladx, then try again.")
            close_running(target, wait=2.0)
            time.sleep(pause)


def register(target: Path, version: str, size_bytes: int) -> None:
    import winreg

    exe = target / APP_EXE
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
        for name, value in (("DisplayName", APP_NAME), ("DisplayVersion", version), ("Publisher", PUBLISHER),
                            ("DisplayIcon", f"{exe},0"), ("InstallLocation", str(target)),
                            ("UninstallString", f'"{exe}" --uninstall'),
                            ("QuietUninstallString", f'"{exe}" --uninstall --quiet'),
                            ("URLInfoAbout", "https://github.com/7jrb/cladx-switcher")):
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, size_bytes // 1024)
        for flag in ("NoModify", "NoRepair"):
            winreg.SetValueEx(key, flag, 0, winreg.REG_DWORD, 1)


def installed_location() -> Path | None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
            return Path(winreg.QueryValueEx(key, "InstallLocation")[0])
    except OSError:
        return None


def installed_version() -> str | None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
            return winreg.QueryValueEx(key, "DisplayVersion")[0]
    except OSError:
        return None


def launch(exe: Path) -> None:
    subprocess.Popen([str(exe)], cwd=str(exe.parent), close_fds=True,
                     creationflags=0x00000008 | 0x00000200)        # DETACHED | NEW_PROCESS_GROUP


# --- uninstall --------------------------------------------------------------------------- #
def uninstall(target: Path, *, keep_accounts: bool, shortcuts_dir: Path | None = None,
              desktop: Path | None = None, unregister: bool = True) -> list[str]:
    """Remove shortcuts, autostart, the warm-up task and the Apps entry, then the program files.
    With keep_accounts the data\\ and ClaudeProfiles\\ folders stay where they are.
    Returns what could not be removed (files still in use are left for a delayed delete)."""
    import winreg

    left: list[str] = []
    for folder in (shortcuts_dir or start_menu_dir(), desktop or desktop_dir()):
        (folder / f"{APP_NAME}.lnk").unlink(missing_ok=True)
    apps_folder = (shortcuts_dir or start_menu_dir()) / APP_NAME          # per-account shortcuts
    if apps_folder.is_dir():
        shutil.rmtree(apps_folder, ignore_errors=True)
    if unregister:
        try:
            import claude_notices                   # before the files go: it reads data\studio_meta.json

            claude_notices.restore()                # Claude Desktop's own notifications back on
        except Exception:  # noqa: BLE001 - nothing here may stop an uninstall
            pass
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, RUN_VALUE)
        except OSError:
            pass
        subprocess.run(["schtasks", "/Delete", "/TN", WARMUP_TASK, "/F"], capture_output=True,
                       creationflags=NO_WINDOW)
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
        except OSError:
            pass

    names = APP_ITEMS if keep_accounts else APP_ITEMS + KEEP
    for name in names:
        child = target / name
        if not (child.exists() or child.is_symlink()):
            continue
        try:
            shutil.rmtree(child) if child.is_dir() and not child.is_symlink() else child.unlink()
        except OSError:
            left.append(str(child))
    return left


def removal_command(target: Path, keep_accounts: bool) -> str:
    """The cmd line that, after this process exits, deletes what was still in use: the app's own
    items by name (and the accounts when not kept), then the folder itself only if that left it
    empty (rd without /s), so nothing else that lives there is ever touched."""
    folders = ["_internal"] + ([] if keep_accounts else list(KEEP))
    files = [n for n in APP_ITEMS if n != "_internal"]
    steps = ["ping 127.0.0.1 -n 3 >nul"]
    steps += [f'rd /s /q "{target / name}" 2>nul' for name in folders]
    steps.append("del /f /q " + " ".join(f'"{target / name}"' for name in files) + " 2>nul")
    steps.append(f'rd "{target}" 2>nul')
    return " & ".join(steps)


def cmd_line(command: str) -> str:
    """The whole process command line for `cmd` running `command` as written. Handed to Popen as a
    list, Python escaped every quote in it as \\" (C rules), which cmd does not read: each path broke at
    its first space and nothing was deleted, so an uninstalled app left CladxSwitcher.exe, cladx.exe
    and _internal (about 140 MB) behind. /s makes cmd take everything between the outer quotes."""
    return f'cmd.exe /d /s /c "{command}"'


def schedule_folder_removal(target: Path, keep_accounts: bool) -> None:
    """After this process exits, delete what was still in use (the running .exe and _internal)."""
    subprocess.Popen(cmd_line(removal_command(target, keep_accounts)),
                     creationflags=NO_WINDOW | 0x00000008, close_fds=True)


def payload_path() -> Path:
    """The release zip bundled into Setup.exe (PyInstaller unpacks it to sys._MEIPASS)."""
    base = paths.RESOURCES
    found = sorted(base.glob("CladxSwitcher-*-win64.zip"))
    if not found:
        raise RuntimeError("The installer package is damaged: no app files inside.")
    return found[-1]
