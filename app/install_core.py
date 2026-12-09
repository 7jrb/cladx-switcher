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

APP_NAME = "Cladx Switcher"
APP_EXE = "CladxSwitcher.exe"
CLI_EXE = "cladx.exe"
APP_ID = "Nitax.ClaudeAccountStudio"          # same AppUserModelID the app stamps on its window
PUBLISHER = "Tevad"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\CladxSwitcher"
RUN_KEY, RUN_VALUE = r"Software\Microsoft\Windows\CurrentVersion\Run", "CladxSwitcher"
WARMUP_TASK = "CladxSwitcher-Warmup"
KEEP = ("data", "ClaudeProfiles")             # the user's settings and accounts: never replaced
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
_SHORTCUT_PS = r"""
param($Lnk, $Target, $Dir, $AppId)
Add-Type -TypeDefinition @'
using System; using System.Runtime.InteropServices;
[ComImport, Guid("000214F9-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IShellLinkW {
  void GetPath(IntPtr a, int b, IntPtr c, int d); void GetIDList(out IntPtr a); void SetIDList(IntPtr a);
  void GetDescription(IntPtr a, int b); void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string a);
  void GetWorkingDirectory(IntPtr a, int b); void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string a);
  void GetArguments(IntPtr a, int b); void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string a);
  void GetHotkey(out short a); void SetHotkey(short a); void GetShowCmd(out int a); void SetShowCmd(int a);
  void GetIconLocation(IntPtr a, int b, out int c); void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string a, int b);
  void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string a, int b); void Resolve(IntPtr a, int b);
  void SetPath([MarshalAs(UnmanagedType.LPWStr)] string a); }
[StructLayout(LayoutKind.Sequential, Pack = 4)] public struct PKey { public Guid f; public uint p; }
[StructLayout(LayoutKind.Explicit)] public struct PVar { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr p; [FieldOffset(16)] public IntPtr q; }
[ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IPropStore { int GetCount(out uint c); int GetAt(uint i, out PKey k); int GetValue(ref PKey k, out PVar v);
  int SetValue(ref PKey k, ref PVar v); int Commit(); }
[ComImport, Guid("0000010B-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IPFile { void GetClassID(out Guid g); [PreserveSig] int IsDirty();
  void Load([MarshalAs(UnmanagedType.LPWStr)] string f, int m); void Save([MarshalAs(UnmanagedType.LPWStr)] string f, bool r);
  void SaveCompleted([MarshalAs(UnmanagedType.LPWStr)] string f); void GetCurFile(out IntPtr f); }
public static class CladxLnk {
  public static void Write(string lnk, string target, string dir, string appId) {
    var link = (IShellLinkW)Activator.CreateInstance(Type.GetTypeFromCLSID(new Guid("00021401-0000-0000-C000-000000000046")));
    link.SetPath(target); link.SetWorkingDirectory(dir); link.SetIconLocation(target, 0);
    var key = new PKey { f = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), p = 5 };
    var v = new PVar { vt = 31, p = Marshal.StringToCoTaskMemUni(appId) };
    var store = (IPropStore)link; store.SetValue(ref key, ref v); store.Commit(); Marshal.FreeCoTaskMem(v.p);
    ((IPFile)link).Save(lnk, true); } }
'@
[CladxLnk]::Write($Lnk, $Target, $Dir, $AppId)
"""


def write_shortcut(lnk: Path, target: Path, workdir: Path) -> Path:
    lnk.parent.mkdir(parents=True, exist_ok=True)
    script = Path(os.environ.get("TEMP", str(workdir))) / "cladx_setup_shortcut.ps1"
    script.write_text(_SHORTCUT_PS, encoding="utf-8-sig")
    try:
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
                        str(lnk), str(target), str(workdir), APP_ID],
                       capture_output=True, text=True, creationflags=NO_WINDOW, check=True, timeout=90)
    finally:
        script.unlink(missing_ok=True)
    return lnk


# --- running copies ---------------------------------------------------------------------- #
def running_pids(folder: Path) -> list[int]:
    """PIDs of CladxSwitcher.exe / cladx.exe started from `folder`."""
    folder = folder.resolve()
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-CimInstance Win32_Process -Filter \"Name='CladxSwitcher.exe' OR Name='cladx.exe'\" | "
         "ForEach-Object { \"$($_.ProcessId)|$($_.ExecutablePath)\" }"],
        capture_output=True, text=True, creationflags=NO_WINDOW, timeout=60).stdout
    pids = []
    for line in out.splitlines():
        pid, _, path = line.partition("|")
        if path and Path(path).resolve().parent == folder:
            pids.append(int(pid))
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
        done = 0
        for info, rel in members:
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(dest, "wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
            done += info.file_size
            progress(0.08 + 0.80 * done / total, "Copying files")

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

    for child in list(target.iterdir()) if target.is_dir() else []:
        if keep_accounts and child.name in KEEP:
            continue
        try:
            shutil.rmtree(child) if child.is_dir() else child.unlink()
        except OSError:
            left.append(str(child))
    return left


def schedule_folder_removal(target: Path, keep_accounts: bool) -> None:
    """After this process exits, delete what was still in use (the running .exe and _internal)."""
    internal, app, cli = target / "_internal", target / APP_EXE, target / CLI_EXE
    if keep_accounts:
        cmd = f'ping 127.0.0.1 -n 3 >nul & rd /s /q "{internal}" & del /f /q "{app}" "{cli}"'
    else:
        cmd = f'ping 127.0.0.1 -n 3 >nul & rd /s /q "{target}"'
    subprocess.Popen(["cmd", "/c", cmd], creationflags=NO_WINDOW | 0x00000008, close_fds=True)


def payload_path() -> Path:
    """The release zip bundled into Setup.exe (PyInstaller unpacks it to sys._MEIPASS)."""
    base = paths.RESOURCES
    found = sorted(base.glob("CladxSwitcher-*-win64.zip"))
    if not found:
        raise RuntimeError("The installer package is damaged: no app files inside.")
    return found[-1]
