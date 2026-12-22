# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Native Windows process listing (pid, parent, exe path, command line) via ctypes.

Replaces a PowerShell `Get-CimInstance Win32_Process` call that the studio ran every
few seconds: spawning PowerShell costs ~0.5 s of CPU and a 60+ MB memory spike each
time. This reads the same data straight from the kernel in a few milliseconds.

Command lines come from NtQueryInformationProcess(ProcessCommandLineInformation),
which needs only PROCESS_QUERY_LIMITED_INFORMATION (Windows 8.1+). Returns None when
the native path is unavailable so callers can fall back to PowerShell.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

_TH32CS_SNAPPROCESS = 0x00000002
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_PROCESS_COMMAND_LINE_INFORMATION = 60
_STILL_ACTIVE = 259
_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
_STATUS_INFO_LENGTH_MISMATCH = 0xC0000004
_STATUS_BUFFER_OVERFLOW = 0x80000005
_STATUS_BUFFER_TOO_SMALL = 0xC0000023


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


class _UNICODE_STRING(ctypes.Structure):
    _fields_ = [
        ("Length", ctypes.c_ushort),
        ("MaximumLength", ctypes.c_ushort),
        ("Buffer", ctypes.c_void_p),
    ]


try:
    _K32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _NTDLL = ctypes.WinDLL("ntdll")
    _K32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    _K32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    _K32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    _K32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    _K32.OpenProcess.restype = wintypes.HANDLE
    _K32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _K32.CloseHandle.argtypes = [wintypes.HANDLE]
    _K32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    ]
    _K32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _K32.GetCurrentProcess.restype = wintypes.HANDLE
    _K32.SetProcessWorkingSetSize.argtypes = [wintypes.HANDLE, ctypes.c_size_t, ctypes.c_size_t]
    _NTDLL.NtQueryInformationProcess.restype = ctypes.c_ulong
    _NTDLL.NtQueryInformationProcess.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)
    ]
    _AVAILABLE = True
except (AttributeError, OSError):
    _AVAILABLE = False


def _image_path(handle: int) -> str:
    size = wintypes.DWORD(1024)
    buf = ctypes.create_unicode_buffer(size.value)
    if _K32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
        return buf.value
    return ""


def _command_line(handle: int) -> str:
    need = wintypes.ULONG(0)
    size = 2048
    for _ in range(3):
        buf = ctypes.create_string_buffer(size)
        status = _NTDLL.NtQueryInformationProcess(
            handle, _PROCESS_COMMAND_LINE_INFORMATION, buf, size, ctypes.byref(need)
        )
        if status == 0:
            us = _UNICODE_STRING.from_buffer(buf)
            if not us.Buffer or not us.Length:
                return ""
            return ctypes.wstring_at(us.Buffer, us.Length // 2)
        if status in (_STATUS_INFO_LENGTH_MISMATCH, _STATUS_BUFFER_OVERFLOW, _STATUS_BUFFER_TOO_SMALL):
            size = max(int(need.value), size * 2) + 64
            continue
        return ""
    return ""


def _ended(handle: int) -> bool:
    code = wintypes.DWORD()
    return bool(_K32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value != _STILL_ACTIVE


def list_processes(exe_name: str) -> list[tuple[int, int, str, str]] | None:
    """Return (pid, parent_pid, exe_path, cmdline) for every process named `exe_name`.

    One that has just ended is left out: Windows lists it a moment longer, without a command line, and
    engine._native_processes would take that for "cannot be read" and start PowerShell (seconds).
    None means the native API is unavailable (caller should fall back).
    """
    if not _AVAILABLE:
        return None
    snap = _K32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if not snap or snap == _INVALID_HANDLE_VALUE:
        return None
    target = exe_name.lower()
    matches: list[tuple[int, int]] = []
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        ok = _K32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.lower() == target:
                matches.append((int(entry.th32ProcessID), int(entry.th32ParentProcessID)))
            ok = _K32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        _K32.CloseHandle(snap)

    rows: list[tuple[int, int, str, str]] = []
    for pid, ppid in matches:
        handle = _K32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            continue
        try:
            cmd = _command_line(handle)
            if cmd or not _ended(handle):
                rows.append((pid, ppid, _image_path(handle), cmd))
        finally:
            _K32.CloseHandle(handle)
    return rows


def trim_working_set() -> None:
    """Hand idle pages back to Windows (used while the studio sits hidden in the tray)."""
    if not _AVAILABLE:
        return
    try:
        _K32.SetProcessWorkingSetSize(_K32.GetCurrentProcess(), ctypes.c_size_t(-1), ctypes.c_size_t(-1))
    except (AttributeError, OSError):
        pass
