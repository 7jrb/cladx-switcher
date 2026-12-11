# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""A problem report the owner can hand to the developer: what is installed, what failed, and the
last lines of crash.log, with nothing personal in it.

Left out on purpose, whatever the source: e-mail addresses (name@…), the Windows user name in
paths, account and profile folder names, tokens and cookies (crash.log never holds those, and the
report adds none). It is built on this PC and leaves it only on the owner's click, or by itself
once the owner switched on automatic reports (auto_report).
"""
from __future__ import annotations

import os
import platform
import re
import sys
from pathlib import Path

LOG_LINES = 40
_TOKENISH = re.compile(r"(sk-ant-[A-Za-z0-9_\-]{8,}|sessionKey=[^;\s]+|Bearer\s+[A-Za-z0-9._\-]+)")


def clean(text: str) -> str:
    """The text with nothing that names the person: addresses, the Windows user, account folders."""
    import studio_core

    text = studio_core.hide_emails(str(text))
    import engine

    for own in (str(engine.PROJECT_DIR), str(engine.PROJECT_DIR).replace("\\", "/")):
        text = text.replace(own, "<app folder>")                # its own path names its owner's folders
    home = str(Path.home())
    if home and len(home) > 3:
        text = text.replace(home, "%USERPROFILE%").replace(home.replace("\\", "/"), "%USERPROFILE%")
    text = re.sub(r"(?i)(\\Users\\)[^\\/:*?\"<>|\r\n]+", r"\1…", text)
    text = re.sub(r"(?i)(ClaudeProfiles|CodexProfiles)[\\/][^\\/\r\n'\")]+", r"\1\\…", text)
    return _TOKENISH.sub("[removed]", text)


def _windows() -> str:
    try:
        ver = sys.getwindowsversion()
        return f"Windows {ver.major}.{ver.minor} build {ver.build} ({platform.machine()})"
    except AttributeError:
        return platform.platform()


def _claude() -> list[str]:
    import engine

    lines = []
    try:
        exe = engine.find_app_exe(app=engine.CLAUDE)
    except Exception as exc:  # noqa: BLE001
        exe, lines = None, [f"Claude lookup failed: {type(exc).__name__}"]
    lines.append(f"Claude: {engine.app_version(exe) or 'not found'} at {exe}")
    try:
        apps = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "WindowsApps"
        found = sorted(p.name for p in apps.glob(f"{engine.CLAUDE.package_prefix}*__{engine.CLAUDE.publisher_hash}"))
        lines.append("Claude packages on disk: " + (", ".join(found) or "none visible"))
    except OSError as exc:
        lines.append(f"Claude packages on disk: cannot list ({type(exc).__name__})")
    lines.append(f"Claude alias (claude-desktop.exe): {'yes' if engine.execution_alias(engine.CLAUDE) else 'no'}")
    lines.append(f"started by alias this session: {'yes' if 'claude' in engine._via_alias else 'no'}")
    return lines


def _accounts() -> str:
    try:
        import studio_core

        snaps = studio_core.list_account_snapshots(fetch_usage=False, use_disk_cache=True)
        return (f"accounts: {len(snaps)} ({sum(1 for s in snaps if s.signed_in)} signed in, "
                f"{sum(1 for s in snaps if s.running)} open)")
    except Exception as exc:  # noqa: BLE001
        return f"accounts: unknown ({type(exc).__name__})"


def _log_tail() -> list[str]:
    import engine

    path = engine.RUNTIME_DIR / "crash.log"
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ["(no crash.log)"]
    return lines[-LOG_LINES:] or ["(crash.log is empty)"]


def report(error: str = "", where: str = "") -> str:
    """The whole report as text, cleaned."""
    import updates

    out = [f"Cladx Switcher {updates.STUDIO_VERSION} ({'installed build' if getattr(sys, 'frozen', False) else 'from source'})",
           _windows(), f"Python {platform.python_version()}"]
    out += _claude()
    out.append(_accounts())
    if where:
        out.append(f"where: {where}")
    if error:
        out.append(f"error: {error}")
    out.append(f"--- last lines of crash.log ---")
    out += _log_tail()
    return clean("\n".join(out))


# --- Sending a report: on «Send to the developer», or by itself once the owner switched on ------- #
# automatic reports (auto_report). The one request this makes goes to the project's own Discord
# channel (a webhook). It carries the cleaned report above and the app's name. Mentions are switched
# off so an error text can never ping anyone, and a few sends per ten minutes are allowed at most.
REPORT_WEBHOOK = ("https://discord.com/api/webhooks/1581060728109015251/"
                  "0-MbE-s2lFqkU3VVyY4gQSM3W2iuBYAQMk1qo29pzx-eFXahnICJcpSX0TcwNfaCt2ub")
SEND_LIMIT = 3                     # sends …
SEND_WINDOW = 600.0                # … per this many seconds
_sent: list[float] = []


def can_send(now: float | None = None) -> bool:
    import time

    now = time.time() if now is None else now
    return bool(REPORT_WEBHOOK) and len([t for t in _sent if now - t < SEND_WINDOW]) < SEND_LIMIT


def _summary(text: str, kind: str = "") -> str:
    lines = text.splitlines()
    head = lines[0] if lines else "Cladx Switcher"
    if kind:
        head = f"[{kind}] {head}"
    error = next((ln for ln in lines if ln.startswith("error:")), "")
    windows = lines[1] if len(lines) > 1 else ""
    claude = next((ln for ln in lines if ln.startswith("Claude:")), "")
    return "\n".join(x for x in (f"**{head}**", windows, claude, error[:900]) if x)[:1900]


def send(text: str, *, timeout: float = 15.0, opener=None, kind: str = "") -> bool:
    """Post the report to the developer's channel: a short summary, the whole report as a file.
    `kind` ("crash", "error", "problem") marks an automatic one. True when Discord took it."""
    import json
    import time
    import urllib.request
    import uuid

    import usage

    if not can_send():
        return False
    boundary = uuid.uuid4().hex
    payload = {"username": "Cladx Switcher reports", "content": _summary(text, kind),
               "allowed_mentions": {"parse": []}}
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"payload_json\"\r\n"
            f"Content-Type: application/json\r\n\r\n{json.dumps(payload, ensure_ascii=False)}\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"files[0]\"; filename=\"report.txt\"\r\n"
            f"Content-Type: text/plain; charset=utf-8\r\n\r\n").encode("utf-8") + text.encode("utf-8") + \
        f"\r\n--{boundary}--\r\n".encode("utf-8")
    req = urllib.request.Request(REPORT_WEBHOOK + "?wait=true", data=body, method="POST", headers={
        "User-Agent": usage._user_agent(), "Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=timeout) as resp:
            ok = 200 <= resp.status < 300
    except OSError:
        return False
    if ok:
        _sent.append(time.time())
    return ok
