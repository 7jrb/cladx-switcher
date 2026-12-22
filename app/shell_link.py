# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Windows shortcuts (.lnk) written in this process through the Shell's own COM objects (ctypes).

Setup and the app used to run a hidden PowerShell that compiled C# with `Add-Type` for this. On some
PCs that never finished (an antivirus holding a hidden script that compiles code, or a slow first
csc.exe run), and Setup failed at "Creating shortcuts" after its 90-second timeout. This needs no
PowerShell, no compiler and no temporary script, and takes a few milliseconds.

The shortcut carries an AppUserModelID: Windows takes a taskbar button's icon from the shortcut that
carries the window's ID.
"""
from __future__ import annotations

import ctypes
import uuid
from ctypes import wintypes
from pathlib import Path

_CLSID_SHELL_LINK = "00021401-0000-0000-C000-000000000046"
_IID_SHELL_LINK_W = "000214F9-0000-0000-C000-000000000046"
_IID_PERSIST_FILE = "0000010B-0000-0000-C000-000000000046"
_IID_PROPERTY_STORE = "886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"
_PKEY_APP_USER_MODEL_ID = ("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3", 5)
_CLSCTX_INPROC_SERVER = 0x1
_COINIT_APARTMENTTHREADED = 0x2
_VT_LPWSTR = 31

# vtable slots (IUnknown takes 0-2)
_QUERY_INTERFACE, _RELEASE = 0, 2
_GET_PATH, _GET_ARGUMENTS = 3, 10                                         # IShellLinkW
_SET_DESCRIPTION, _SET_WORKING_DIRECTORY, _SET_ARGUMENTS = 7, 9, 11
_SET_ICON_LOCATION, _SET_PATH = 17, 20
_PS_SET_VALUE, _PS_COMMIT = 6, 7                                          # IPropertyStore
_PF_LOAD, _PF_SAVE = 5, 6                                                 # IPersistFile


class _GUID(ctypes.Structure):
    _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", wintypes.DWORD)]


class _PROPVARIANT(ctypes.Structure):
    # 16 bytes on 32-bit Windows, 24 on 64-bit: vt, three reserved words, then the value union
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                ("r3", ctypes.c_ushort), ("value", ctypes.c_void_p), ("pad", ctypes.c_void_p)]


def _guid(text: str) -> _GUID:
    u = uuid.UUID(text)
    return _GUID(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))


def _call(obj: ctypes.c_void_p, slot: int, argtypes: tuple, *args, restype=ctypes.HRESULT):
    """Call vtable slot `slot` of a COM interface pointer (an HRESULT failure raises OSError)."""
    vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtable[slot])(obj, *args)


def _query(obj: ctypes.c_void_p, iid: str) -> ctypes.c_void_p:
    out = ctypes.c_void_p()
    _call(obj, _QUERY_INTERFACE, (ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)),
          ctypes.byref(_guid(iid)), ctypes.byref(out))
    return out


def _release(obj: ctypes.c_void_p) -> None:
    if obj and obj.value:
        _call(obj, _RELEASE, (), restype=ctypes.c_ulong)


def write_shortcut(lnk: Path, target: str | Path, *, args: str = "", workdir: str | Path = "",
                   icon: str | Path = "", app_id: str = "", description: str = "") -> Path:
    """Write `lnk` pointing at `target`. Raises OSError when Windows refuses (folder not writable)."""
    lnk = Path(lnk)
    lnk.parent.mkdir(parents=True, exist_ok=True)
    ole32 = ctypes.windll.ole32
    hr = ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
    started = hr in (0, 1)              # S_OK / S_FALSE; RPC_E_CHANGED_MODE: the thread already has COM
    link, store, persist = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    try:
        created = ole32.CoCreateInstance(ctypes.byref(_guid(_CLSID_SHELL_LINK)), None, _CLSCTX_INPROC_SERVER,
                                         ctypes.byref(_guid(_IID_SHELL_LINK_W)), ctypes.byref(link))
        if created or not link.value:
            raise OSError(f"Windows could not create a shortcut (0x{created & 0xFFFFFFFF:08X})")
        text = (wintypes.LPCWSTR,)
        _call(link, _SET_PATH, text, str(target))
        if args:
            _call(link, _SET_ARGUMENTS, text, args)
        if str(workdir):
            _call(link, _SET_WORKING_DIRECTORY, text, str(workdir))
        _call(link, _SET_ICON_LOCATION, (wintypes.LPCWSTR, ctypes.c_int), str(icon or target), 0)
        if description:
            _call(link, _SET_DESCRIPTION, text, description)
        if app_id:
            store = _query(link, _IID_PROPERTY_STORE)
            key = _PROPERTYKEY(_guid(_PKEY_APP_USER_MODEL_ID[0]), _PKEY_APP_USER_MODEL_ID[1])
            value = ctypes.create_unicode_buffer(app_id)      # SetValue copies it
            var = _PROPVARIANT(vt=_VT_LPWSTR, value=ctypes.addressof(value))
            _call(store, _PS_SET_VALUE, (ctypes.POINTER(_PROPERTYKEY), ctypes.POINTER(_PROPVARIANT)),
                  ctypes.byref(key), ctypes.byref(var))
            _call(store, _PS_COMMIT, ())
        persist = _query(link, _IID_PERSIST_FILE)
        _call(persist, _PF_SAVE, (wintypes.LPCWSTR, wintypes.BOOL), str(lnk), True)
    finally:
        for obj in (persist, store, link):
            _release(obj)
        if started:
            ole32.CoUninitialize()
    return lnk


def read_shortcut(lnk: Path) -> tuple[str, str]:
    """(target, arguments) as written in `lnk`; the target is not looked for. Raises OSError when it
    cannot be read."""
    ole32 = ctypes.windll.ole32
    started = ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED) in (0, 1)
    link, persist = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        created = ole32.CoCreateInstance(ctypes.byref(_guid(_CLSID_SHELL_LINK)), None, _CLSCTX_INPROC_SERVER,
                                         ctypes.byref(_guid(_IID_SHELL_LINK_W)), ctypes.byref(link))
        if created or not link.value:
            raise OSError(f"Windows could not read a shortcut (0x{created & 0xFFFFFFFF:08X})")
        persist = _query(link, _IID_PERSIST_FILE)
        _call(persist, _PF_LOAD, (wintypes.LPCWSTR, wintypes.DWORD), str(lnk), 0)
        target, args = ctypes.create_unicode_buffer(1024), ctypes.create_unicode_buffer(2048)
        _call(link, _GET_PATH, (wintypes.LPWSTR, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD),
              target, len(target), None, 0)
        _call(link, _GET_ARGUMENTS, (wintypes.LPWSTR, ctypes.c_int), args, len(args))
        return target.value, args.value
    finally:
        for obj in (persist, link):
            _release(obj)
        if started:
            ole32.CoUninitialize()
