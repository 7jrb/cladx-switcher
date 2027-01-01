# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Update Claude Desktop from the app: every window closed first, all of them back afterwards.

Why the app has to do this. An account's Claude is started by its file path, so Windows does not see
it as the installed package: Claude's own updater cannot work in it ("Can not find Squirrel"), and an
update started by hand can wait a long time for those windows and then fail. With no Claude running it
takes seconds.

The steps (Update.run, on a worker thread):
  1. waiting     sessions that are answering finish first; nothing is locked yet, and it can be
                 called off;
  2. closing     from here nothing opens Claude or moves a session (claude_hold); every open account
                 is closed the safe way (studio_core.close_account), the main one too;
  3. installing  winget (the same package as "Install Claude"), or a Setup / MSIX file the person
                 picked, accepted only with Anthropic's valid signature;
  4. reopening   the accounts that were open, also when the update failed.

Asking winget for the newest version and installing it happen only on the person's click, and send
nothing about them. The accounts to open again are remembered on disk, so a restart of the PC in the
middle does not lose them (reopen_left_over).
"""
from __future__ import annotations

import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QMessageBox

import claude_finder
import claude_hold
import engine
import i18n
import motion_fx
import studio_core
from i18n import tr

REOPEN_PREF = "claude_update_reopen"
REOPEN_MAX_AGE = 24 * 3600.0
PUBLISHER = "Anthropic, PBC"
POLL_S = 3.0
QUIET_POLLS = 2                 # not answering at this many looks in a row: between two steps is not done
MOVES_WAIT_S = 90.0             # a move already under way when the update begins
EXIT_GRACE_S = 120.0            # Windows can register the package a while after its installer exits
LAST_STEPS_S = 20.0
STUCK_S = 8 * 60.0              # past this the person is offered their accounts back
GIVE_UP_S = 40 * 60.0
FINISH_S = 3 * 60.0             # with every Claude closed, Windows finishes a waiting update in seconds
_WINGET_NOTHING_NEWER = 0x8A15002B
_ELEVATION_REQUIRED = 740
_VERSION = re.compile(r"^[^:]+:\s*(\d+(?:\.\d+){1,3})\s*$")


class UpdateFailed(RuntimeError):
    """Shown as it is: what went wrong. The accounts are open again by then."""


# --- versions --------------------------------------------------------------------------------- #
def installed_version() -> str:
    version = engine.app_version(engine.find_app_exe(refresh=True, app=engine.CLAUDE))
    return "" if version == "?" else version


def newer(a: str, b: str) -> bool:
    """`a` is a later version than `b`. winget leaves out the package's last number."""
    def parts(v: str) -> tuple:
        nums = [int(p) for p in re.findall(r"\d+", v)][:4]
        return tuple(nums + [0] * (4 - len(nums)))

    return bool(a) and parts(a) > parts(b)


def parse_winget_version(text: str) -> str:
    """The version `winget show` prints: its first "label: 1.2.3" line, whatever language it is in."""
    return next((m.group(1) for m in map(_VERSION.match, text.splitlines()) if m), "")


def winget_version(timeout: float = 45.0) -> str:
    """The newest Claude Desktop winget offers; "" when winget is missing or gives no answer."""
    cmd = claude_finder.winget_command()
    if not cmd:
        return ""
    try:
        out = subprocess.run([cmd[0], "show", *cmd[2:], "--disable-interactivity"], capture_output=True,
                             encoding="utf-8", errors="replace", timeout=timeout,
                             creationflags=engine.NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    return parse_winget_version(out or "")


# --- installers ------------------------------------------------------------------------------- #
def _powershell(script: str, path: Path, **kwargs):
    """The path travels in the environment, so no character in it is ever read as code."""
    return subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                            env=dict(os.environ, CLADX_FILE=str(path)), **kwargs)


def signed_by_anthropic(path: Path) -> bool:
    script = ("$s = Get-AuthenticodeSignature -LiteralPath $env:CLADX_FILE; "
              "[Console]::OutputEncoding = [Text.UTF8Encoding]::new(); "
              "$s.Status; $s.SignerCertificate.Subject")
    try:
        proc = _powershell(script, path, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8",
                           creationflags=engine.NO_WINDOW)
        out = proc.communicate(timeout=120)[0].splitlines()
    except (OSError, subprocess.SubprocessError):
        return False
    return len(out) >= 2 and out[0].strip() == "Valid" and f'O="{PUBLISHER}"' in out[1]


def start_winget():
    cmd = claude_finder.winget_command()
    if not cmd:
        raise UpdateFailed(tr('أداة winget غير موجودة على هذا الجهاز. اختر ملف التثبيت بدلاً منها.'))
    return subprocess.Popen([cmd[0], "upgrade", *cmd[2:]], creationflags=claude_finder.CREATE_NEW_CONSOLE)


def start_file(path: Path):
    """Run a picked installer. The process to wait for, or None when Windows starts it elevated."""
    if not signed_by_anthropic(path):
        raise UpdateFailed(tr('هذا الملف ليس موقّعاً من Anthropic، فلم يُشغَّل. نزّله من موقع Claude.'))
    if path.suffix.lower() == ".msix":
        return _powershell("$ErrorActionPreference = 'Stop'; try { Add-AppxPackage -Path $env:CLADX_FILE } "
                           "catch { exit 1 }", path, creationflags=engine.NO_WINDOW)
    try:
        return subprocess.Popen([str(path)], cwd=str(path.parent))
    except OSError as exc:
        if getattr(exc, "winerror", None) != _ELEVATION_REQUIRED:
            raise
        os.startfile(str(path))                       # Windows asks for permission itself
        return None


# --- which accounts --------------------------------------------------------------------------- #
def open_accounts() -> list[str]:
    """Every account with Claude running, the main one included (last, so an account is in front)."""
    profiles, main = engine.running_instances(engine.CLAUDE)
    return [k for k, pids in profiles.items() if pids] + ([studio_core.MAIN_KEY] if main else [])


def busy_accounts(keys: list[str]) -> list[str]:
    """Of these accounts, the ones where a session is answering right now."""
    busy = {run.key for runs in studio_core.running_sessions().values() for run in runs if run.busy}
    return [k for k in keys if k in busy]


def account_names(keys: list[str]) -> str:
    return ("، " if i18n.is_rtl() else ", ").join(studio_core.effective_display_name(k, studio_core.get_profile_alias(k)) for k in keys)


def _remember(keys: list[str]) -> None:
    studio_core.set_studio_pref(REOPEN_PREF, {"keys": keys, "at": time.time()} if keys else None)


def reopen(keys: list[str], patience: float = 0.0) -> list[str]:
    """Open these accounts again; the ones that would not open come back. For `patience` seconds in
    all, one that Windows refuses is tried again: Claude is still being put in place."""
    failed = []
    deadline = time.monotonic() + patience
    for key in keys:
        try:
            if key != studio_core.MAIN_KEY and not engine._profile_path(key).is_dir():
                continue                              # deleted meanwhile
            while True:
                try:
                    studio_core.focus_or_launch_account(key, minimize_others=False)
                    break
                except (engine.AppLaunchDenied, engine.AppNotFound, OSError):
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(POLL_S)
        except Exception:  # noqa: BLE001 - one account must not keep the others closed
            failed.append(key)
    _remember([])
    return failed


def reopen_left_over() -> list[str]:
    """At the app's start: the accounts an update closed and a restart of the PC left closed."""
    saved = studio_core.get_studio_pref(REOPEN_PREF)
    if not isinstance(saved, dict) or claude_hold.held():
        return []
    keys = [k for k in saved.get("keys") or [] if isinstance(k, str)]
    try:
        fresh = 0 <= time.time() - float(saved.get("at") or 0) < REOPEN_MAX_AGE
    except (TypeError, ValueError):
        fresh = False
    if not keys or not fresh:
        _remember([])
        return []
    engine.set_app(engine.CLAUDE, persist=False)
    reopen(keys)
    return keys


# --- the update itself ------------------------------------------------------------------------ #
class Update:
    """One run. `installer()` starts the installation and returns its process (or None).
    `on_stage(stage, keys)` tells what is happening; it is called on the worker thread."""

    def __init__(self, installer: Callable[[], object], on_stage: Callable[[str, list], None] = lambda s, k: None):
        self._installer = installer
        self._on_stage = on_stage
        self._stop = threading.Event()
        self.stage = ""

    def cancel(self) -> None:
        """While waiting: call it off. While stuck: stop waiting and open the accounts again."""
        if self.stage in ("waiting", "stuck"):
            self._stop.set()

    def _go(self, stage: str, keys: list | None = None) -> None:
        self.stage = stage
        self._on_stage(stage, keys or [])

    def run(self) -> dict:
        """{"status": "updated" / "nothing" / "cancelled" / "stuck", "version", "failed": keys that did
        not open again}. Raises UpdateFailed (or ClaudeUpdating) with the accounts open again."""
        while True:
            if not self._wait_quiet():
                return {"status": "cancelled", "version": "", "failed": []}
            self._go("closing")                       # past calling off from here on
            if self._stop.is_set():
                return {"status": "cancelled", "version": "", "failed": []}
            claude_hold.begin()
            keys: list[str] = []
            failed: list[str] = []
            try:
                if not claude_hold.wait_idle(MOVES_WAIT_S):
                    raise UpdateFailed(tr('ما زال نقل جلسات جارياً. جرّب التحديث بعد أن ينتهي.'))
                keys = open_accounts()
                if busy_accounts(keys):               # it began to answer in between: wait again
                    keys = []
                    continue
                _remember(keys)
                self._close(keys)
                status, version = self._install()
            finally:
                claude_hold.end()
                if keys:
                    self._go("reopening", keys)
                    failed = reopen(keys)
            return {"status": status, "version": version, "failed": failed}

    def _wait_quiet(self) -> bool:
        quiet = 0
        while quiet < QUIET_POLLS:
            busy = busy_accounts(open_accounts())
            quiet = 0 if busy else quiet + 1
            if busy or not self.stage:
                self._go("waiting", busy)
            if quiet < QUIET_POLLS and self._stop.wait(POLL_S):
                return False
        return not self._stop.is_set()

    def _close(self, keys: list[str]) -> None:
        self._go("closing", keys)
        for key in keys:
            studio_core.close_account(key)
        deadline = time.monotonic() + 10.0
        while (left := open_accounts()) and time.monotonic() < deadline:
            time.sleep(0.5)
        if left:
            raise UpdateFailed(tr('لم تُغلق نافذة {0}. أغلقها بنفسك ثم جرّب مرة ثانية.', account_names(left)))

    def _install(self) -> tuple[str, str]:
        self._go("installing")
        before = installed_version()
        try:
            proc = self._installer()
        except OSError as exc:
            raise UpdateFailed(str(exc)) from exc
        started = time.monotonic()
        changed_at = exited_at = None
        while True:
            code = proc.poll() if proc is not None else None
            now, t = installed_version(), time.monotonic()
            if code is not None and exited_at is None:
                exited_at = t
            if now and now != before:                 # in place: let the installer finish its last steps
                changed_at = changed_at or t
                if proc is None or code is not None or t - changed_at > LAST_STEPS_S:
                    return "updated", now
            elif code is not None:
                if code & 0xFFFFFFFF == _WINGET_NOTHING_NEWER:
                    return "nothing", now
                if code:
                    raise UpdateFailed(tr('لم يكتمل تثبيت تحديث Claude (الرمز {0}). بقيت النسخة السابقة كما هي.',
                                          f"0x{code & 0xFFFFFFFF:X}"))
                if t - exited_at > EXIT_GRACE_S:
                    return "nothing", now
            if t - started > STUCK_S and self.stage != "stuck":
                self._go("stuck")
            if t - started > GIVE_UP_S or self._stop.wait(POLL_S):
                return "stuck", now


class FinishUpdate(Update):
    """An update Windows has already downloaded and cannot finish while a Claude of the old version runs
    (engine._UPDATING): every account is closed, then `key` and the ones that were open are opened as
    soon as Windows lets Claude start. Nothing is downloaded or installed here."""

    def __init__(self, key: str, on_stage: Callable[[str, list], None] = lambda s, k: None):
        super().__init__(lambda: None, on_stage)
        self._key = key

    def run(self) -> dict:
        keys = None
        while keys is None:                       # None: a session began to answer in between, wait again
            if not self._wait_quiet():
                return {"status": "cancelled", "version": "", "failed": []}
            keys = self._close_all()
        self._go("finishing")
        keys = [self._key] + [k for k in keys if k != self._key]
        failed = reopen(keys, patience=FINISH_S)
        if self._key in failed:
            _remember(keys)                       # a restart of the PC finishes it: they open again then
            return {"status": "stuck", "version": "", "failed": []}
        return {"status": "updated", "version": installed_version(), "failed": failed}

    def _close_all(self) -> list[str] | None:
        """Close every open account and say which they were; None (nothing closed) when one is busy."""
        self._go("closing")                       # past calling off from here on
        claude_hold.begin()
        keys: list[str] = []
        try:
            if not claude_hold.wait_idle(MOVES_WAIT_S):
                raise UpdateFailed(tr('ما زال نقل جلسات جارياً. جرّب التحديث بعد أن ينتهي.'))
            keys = open_accounts()
            if busy_accounts(keys):
                return None
            _remember(keys)
            self._close(keys)
        except Exception:
            claude_hold.end()
            reopen(keys)
            raise
        finally:
            claude_hold.end()
        return keys


# --- in the main window ----------------------------------------------------------------------- #
class ClaudeUpdater(QObject):
    """The "Update Claude" action of one window: asks, runs an Update, and drives the bar (`text`,
    `action`: the button beside it, "" for none)."""

    changed = Signal()
    _found = Signal(str, str, list, list)     # installed, winget's, open accounts, busy accounts
    _staged = Signal(str, list)
    _ended = Signal(object, str)              # (the result or None, the error)

    def __init__(self, win):
        super().__init__(win)
        self._win = win
        self.text = ""
        self.action = ""
        self._update: Update | None = None
        self._looking = False
        self._found.connect(self._ask)
        self._staged.connect(self._on_stage)
        self._ended.connect(self._on_ended)

    @property
    def active(self) -> bool:
        return self._update is not None

    def _show(self, text: str = "", action: str = "") -> None:
        if (text, action) != (self.text, self.action):
            self.text, self.action = text, action
            self.changed.emit()

    # --- asking --- #
    def start(self) -> None:
        if self.active or self._looking:
            return
        self._looking = True
        self._win._set_status(tr('نبحث عن إصدار أحدث من Claude…'))

        def work() -> None:
            try:
                keys = open_accounts()
                found = (installed_version(), winget_version(), keys, busy_accounts(keys))
            except Exception:  # noqa: BLE001 - the file way is still offered
                found = ("", "", [], [])
            self._found.emit(*found)

        threading.Thread(target=work, name="claude-update-check", daemon=True).start()

    def _ask(self, installed: str, offered: str, keys: list, busy: list) -> None:
        import studio_ui

        self._looking = False
        self._win._set_status("")
        has_new = newer(offered, installed)
        if has_new:
            title = tr('تحديث Claude إلى {0}', offered)
            lines = []
        else:
            title = tr('لا يوجد إصدار أحدث في winget')
            lines = [tr('المثبّت الآن: {0}. قد يصل الإصدار الجديد إلى موقع Claude قبل winget: نزّله منه، ثم اختر ملفه هنا.',
                        installed or "?")]
        if keys:
            lines.append(tr('تُغلق النوافذ المفتوحة ({0}) أثناء التحديث، ثم تُفتح من جديد. يبقى كل حساب مسجّلاً.',
                            account_names(keys)))
        if busy:
            lines.append(tr('توجد جلسات تعمل الآن في: {0}. يبدأ التحديث بعد أن تنتهي.', account_names(busy)))
        if not lines:
            lines.append(tr('لا توجد نوافذ مفتوحة، فيبدأ التحديث الآن.'))
        box = studio_ui.build_brand_box(self._win, "information", title, "\n".join(lines),
                                        QMessageBox.StandardButton.Cancel)
        box.button(QMessageBox.StandardButton.Cancel).setText(tr('إلغاء'))
        main = box.addButton(tr('حدّث Claude') if has_new else tr('صفحة التحميل'),
                             QMessageBox.ButtonRole.AcceptRole)
        main.setObjectName("PrimaryBtn")
        pick = box.addButton(tr('اختر ملفاً'), QMessageBox.ButtonRole.ActionRole)
        box.setDefaultButton(main)
        motion_fx.run_dialog(box)
        clicked = box.clickedButton()
        if clicked is pick:
            self._pick()
        elif clicked is main and has_new:
            self.run(start_winget)
        elif clicked is main:
            QDesktopServices.openUrl(QUrl(claude_finder.DOWNLOAD_URL))

    def offer_finish(self, key: str, error: str) -> None:
        """`key` would not open because Claude's own update is waiting for its windows to close."""
        import studio_ui

        if self.active:
            return
        keys = open_accounts()
        text = error
        if keys:
            text += "\n" + tr('تُغلق النوافذ المفتوحة ({0}) أثناء التحديث، ثم تُفتح من جديد. يبقى كل حساب مسجّلاً.',
                              account_names(keys))
        box = studio_ui.build_brand_box(self._win, "warning", tr('تعذر التشغيل'), text,
                                        QMessageBox.StandardButton.Cancel)
        box.button(QMessageBox.StandardButton.Cancel).setText(tr('إلغاء'))
        finish = box.addButton(tr('أغلق Claude وأكمل التحديث'), QMessageBox.ButtonRole.AcceptRole)
        finish.setObjectName("PrimaryBtn")
        box.setDefaultButton(finish)
        motion_fx.run_dialog(box)
        if box.clickedButton() is finish:
            self._begin(FinishUpdate(key, self._staged.emit))

    def _pick(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self._win, tr('اختر ملفاً'),
                                              str(Path(os.environ.get("USERPROFILE") or Path.home()) / "Downloads"),
                                              "Claude (*.exe *.msix)")
        if path:
            self.run(lambda: start_file(Path(path)))

    # --- running --- #
    def run(self, installer: Callable[[], object]) -> None:
        if not self.active:
            self._begin(Update(installer, self._staged.emit))

    def _begin(self, update: Update) -> None:
        if self.active:
            return
        self._update = update

        def work() -> None:
            try:
                self._ended.emit(update.run(), "")
            except Exception as exc:  # noqa: BLE001 - shown to the person
                self._ended.emit(None, str(exc) or exc.__class__.__name__)

        threading.Thread(target=work, name="claude-update", daemon=True).start()

    def act(self) -> None:
        """The button in the bar: call the update off, or open the accounts without it."""
        if self._update is not None:
            self._update.cancel()

    def _on_stage(self, stage: str, keys: list) -> None:
        if stage == "waiting":
            text = tr('ينتظر تحديث Claude أن تنتهي الجلسات في: {0}', account_names(keys)) if keys \
                else tr('يبدأ تحديث Claude بعد لحظات…')
            self._show(text, tr('إلغاء'))
        elif stage == "closing":
            self._show(tr('نغلق نوافذ Claude لتثبيت التحديث…'))
        elif stage == "installing":
            self._show(tr('يُثبَّت تحديث Claude الآن. لا يُفتح أي حساب حتى ينتهي.'))
        elif stage == "stuck":
            self._show(tr('طال التثبيت أكثر من المعتاد. انتظر، أو افتح حساباتك وأعد التحديث بعد إعادة تشغيل الجهاز.'),
                       tr('افتح حساباتي'))
        elif stage == "finishing":
            self._show(tr('ننتظر أن يكمل Windows تحديث Claude…'))
        elif stage == "reopening":
            self._show(tr('نفتح حساباتك من جديد…'))

    def _on_ended(self, result, error: str) -> None:
        import studio_ui

        self._update = None
        self._show()
        finder = getattr(self._win, "claude", None)
        if finder is not None:
            finder.check()                                  # the version under the app's name
        self._win.refresh_accounts(fetch_usage=False)
        self._win._next_move()                              # moves asked for meanwhile
        if error:
            studio_ui.warn(self._win, tr('تعذّر تحديث Claude'), error)
            return
        if result["failed"]:
            studio_ui.warn(self._win, tr('لم تُفتح بعض الحسابات'),
                           tr('افتحها من بطاقاتها: {0}', account_names(result["failed"])))
        text = {"updated": tr('تحدّث Claude إلى {0}، وحساباتك مفتوحة كما كانت.', result["version"]),
                "nothing": tr('لم تتغيّر نسخة Claude: لا يوجد إصدار أحدث.'),
                "stuck": tr('لم يكتمل تحديث Claude. أعد تشغيل الجهاز ثم جرّب مرة ثانية.'),
                "cancelled": tr('أُلغي تحديث Claude. لم يتغيّر شيء.')}[result["status"]]
        self._win._set_status(text)
        if result["status"] in ("updated", "stuck"):
            self._win._notify(tr('تحديث Claude'), text, None, always=True)


def after_start(win) -> None:
    """Once, shortly after the app starts: accounts an interrupted update left closed."""
    def work() -> None:
        try:
            reopen_left_over()
        except Exception:  # noqa: BLE001
            pass

    QTimer.singleShot(4000, win, lambda: threading.Thread(target=work, daemon=True).start())
