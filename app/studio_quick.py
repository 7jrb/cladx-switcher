# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Obsidian Ember window: the Codex identity rendered by Qt Quick (qml/App/Main.qml).

All behaviour (refresh thread, change detection, tray, dialogs, account actions, trimming memory
while hidden) is inherited unchanged from studio_ui.StudioWindow; this module only replaces what is
drawn. Python talks to QML through one object, `studio` (StudioBridge): plain properties going in,
slots coming back out.
"""
from __future__ import annotations

import functools
import threading
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QColor, QCursor, QKeySequence, QShortcut
from PySide6.QtQuick import QQuickView, QQuickWindow, QSGRendererInterface
from PySide6.QtWidgets import QApplication, QMenu, QWidget

import paths
import qml_icons
import studio_core
import studio_features
import studio_ui
import studio_widgets
import svg_icons
import usage
import glass
import i18n
from i18n import tr

QML_DIR = paths.RESOURCES / "qml"
ASSETS_DIR = paths.RESOURCES / "assets"


def _state_text(snap: studio_core.AccountSnapshot) -> str:
    if snap.running and snap.window_count > 0:
        return tr('مفتوح') if snap.window_count == 1 else tr('مفتوح • {0} نوافذ', snap.window_count)
    return tr('يعمل بلا نافذة') if snap.running else tr('مغلق')


def _sub_text(snap: studio_core.AccountSnapshot) -> str:
    parts = [snap.user_note] if snap.user_note else []
    if snap.account_label and snap.account_label != snap.display_name:
        parts.append(snap.account_label)
    elif not snap.account_label:
        parts.append(tr('مسجّل الدخول') if snap.signed_in else tr('غير مسجّل الدخول بعد'))
    if snap.is_main:
        parts.append(tr('الرئيسي • محمي'))
    elif snap.display_name != snap.key:
        parts.append(tr('ملف: {0}', snap.key))
    return " • ".join(parts)


def auth_expired(snap) -> bool:
    """claude.ai refused this account's saved sign-in (401): it needs signing in again. Read from the
    flag set where the 401 was seen: the error text is in the user's language and names no code."""
    return bool(getattr(snap, "login_issue", ""))


def usage_error_text(err: str, expired: bool = False) -> str:
    """A usage-read failure in words, with what happens next, instead of a bare HTTP code.
    `expired`: auth_expired() of that account."""
    low = str(err or "").lower()
    if low == "not signed in":                 # never was, or signed out: nothing expired
        return tr('سجّل الدخول في هذا الحساب لعرض الاستهلاك')
    if expired:
        return tr('انتهى تسجيل الدخول في هذا الحساب. سجّل الدخول من جديد.')
    if "429" in low or "rate" in low:
        return tr('claude.ai طلب التمهّل. تُعاد القراءة بعد قليل تلقائياً.')
    if "challenge" in low or "cloudflare" in low:
        return tr('فحص مؤقت من claude.ai. تُعاد القراءة تلقائياً.')
    if any(k in low for k in ("timed out", "timeout", "urlopen", "connection", "network", "getaddrinfo")):
        return tr('تعذّر الاتصال بـ claude.ai. تُعاد القراءة تلقائياً.')
    return tr('تعذّرت قراءة الاستهلاك: {0}', err)


def _hint(snap: studio_core.AccountSnapshot) -> tuple[str, bool]:
    if snap.usage_error or auth_expired(snap):
        return usage_error_text(snap.usage_error, auth_expired(snap)), True
    if snap.signed_in and snap.usage_fetched:
        return tr('لا توجد قيود 5h / 7d مفعّلة على هذه الخطة'), False
    if snap.signed_in:
        return tr('اضغط «تحديث الاستهلاك» لقراءة حد الـ 5 ساعات والأسبوع'), False
    return tr('سجّل الدخول في هذا الحساب لعرض الاستهلاك'), False


LOGIN_WARN_DAYS = 10


def login_status(expires: float, now: float | None = None) -> tuple[str, bool]:
    """(text, warn) for how long the account stays signed in; ('', False) when unknown."""
    if expires <= 0:
        return "", False
    import time
    left = expires - (time.time() if now is None else now)
    if left <= 0:
        return tr('انتهت جلسة الدخول — سجّل الدخول من جديد'), True
    days = int(left // 86400)
    if days < 1:
        return tr('الدخول ينتهي اليوم — افتح الحساب ليتجدد'), True
    if days < LOGIN_WARN_DAYS:
        return tr('الدخول ينتهي بعد {0} يوم — افتح الحساب ليتجدد', days), True
    return tr('الدخول صالح {0} يوم', days), False


SUB_WARN_DAYS = 5


def _is_trial(snap: studio_core.AccountSnapshot) -> bool:
    return (snap.sub_status or "").lower() == "trialing" and not snap.sub_manual


def _plan_stops(snap: studio_core.AccountSnapshot) -> bool:
    """The date is an end, not a renewal. A trial always counts as one: claude.ai names a next charge
    for it, but whether that charge goes through is only known afterwards."""
    return not snap.sub_renews or _is_trial(snap)


def _knows_hour(snap: studio_core.AccountSnapshot) -> bool:
    """False for a date without a time: the owner's own, or a bare calendar date (usage._to_epoch
    puts it at noon)."""
    import datetime as _dt

    at = _dt.datetime.fromtimestamp(snap.sub_ends)
    return not snap.sub_manual and (at.hour, at.minute, at.second) != (12, 0, 0)


def clock_text(epoch: float) -> str:
    """The time of day the way this PC writes it: 5:32 ص / 5:32 AM, or 05:32."""
    import datetime as _dt

    from PySide6.QtCore import QLocale

    at = _dt.datetime.fromtimestamp(epoch)
    if "a" not in QLocale.system().timeFormat(QLocale.FormatType.ShortFormat).lower():
        return at.strftime("%H:%M")
    half = ("ص", "م") if i18n.current() == "ar" else ("AM", "PM")
    return f"{at.hour % 12 or 12}:{at.minute:02d} {half[at.hour >= 12]}"


def _time_left(seconds: float) -> str:
    """4d 22h, 5h, or 38m: as fine as the card is repainted (studio_ui._plan_tick)."""
    hours = int(seconds // 3600)
    if hours >= 24:
        return tr('{0} ي {1} س', hours // 24, hours % 24)
    return tr('{0} س', hours) if hours else tr('{0} د', max(1, int(seconds // 60)))


def _plan_when(snap: studio_core.AccountSnapshot, now: float) -> str:
    """Today 5:32 AM / Tomorrow 9:21 PM / Thu 2026/12/24, 9:21 PM; no time when only the day is known."""
    import datetime as _dt

    days = studio_core.days_until(snap.sub_ends, now)
    clock = clock_text(snap.sub_ends) if _knows_hour(snap) else ""
    if days in (0, 1):
        return (tr('اليوم {0}', clock) if days == 0 else tr('غداً {0}', clock)).strip()
    # Slashes, not hyphens: in an Arabic line "/" keeps 2026/12/17 in order on its own, while
    # 2026-12-17 shows as 17-12-2026. (Direction marks would also fix it, but the app font has no
    # glyph for them and Qt then loads its whole fallback font chain, about 26 MB.)
    at = _dt.datetime.fromtimestamp(snap.sub_ends)
    week = (tr('الإثنين'), tr('الثلاثاء'), tr('الأربعاء'), tr('الخميس'), tr('الجمعة'), tr('السبت'), tr('الأحد'))
    text = f"{week[at.weekday()]} {at:%Y/%m/%d}"
    return text + (("، " if i18n.is_rtl() else ", ") + clock if clock else "")


def subscription_countdown(snap: studio_core.AccountSnapshot, now: float | None = None) -> tuple[str, str, bool]:
    """(big, caption, warn) for the countdown in the card's corner: the days left of the plan, and
    what happens then; on the last day the hours left, and the time it happens. ("—", "plan", False)
    when no date is known yet (the line under it says why)."""
    if not snap.sub_ends:
        return "—", tr('الاشتراك'), False
    now = time.time() if now is None else now
    days, left = studio_core.days_until(snap.sub_ends, now), snap.sub_ends - now
    stops, trial = _plan_stops(snap), _is_trial(snap)
    if stops and left <= 0:
        return tr('انتهى'), tr('التجربة') if trial else tr('الاشتراك'), True
    if 0 < left < 86400 and _knows_hour(snap):
        clock = clock_text(snap.sub_ends)
        return _time_left(left), tr('ينتهي {0}', clock) if stops else tr('يتجدد {0}', clock), stops
    if days <= 0:
        return tr('اليوم'), tr('ينتهي') if stops else tr('يتجدد'), stops
    if stops:
        return str(days), tr('يوم للتجربة') if trial else tr('يوم للاشتراك'), days <= SUB_WARN_DAYS
    return str(days), tr('يوم للتجديد'), False


def subscription_days(snap: studio_core.AccountSnapshot, now: float | None = None) -> int:
    """Days until the plan renews or stops; -1 when no date is known."""
    if not snap.sub_ends:
        return -1
    return max(0, studio_core.days_until(snap.sub_ends, now))


def _payment_problem(state: str) -> str:
    if state == "past_due":
        return tr('الدفع متأخر — الاشتراك معلّق')
    if state in ("unpaid", "incomplete"):
        return tr('الاشتراك غير مدفوع')
    return ""


def subscription_status(snap: studio_core.AccountSnapshot, now: float | None = None) -> tuple[str, bool]:
    """(text, warn) for when the plan renews or stops; ('', False) when nothing is known.

    A plan that renews only says when; one that stops (cancelled, a trial, or the owner's own date)
    warns from SUB_WARN_DAYS days before."""
    state = (snap.sub_status or "").lower()
    problem = "" if snap.sub_manual else _payment_problem(state)
    if problem:
        return problem, True
    if not snap.sub_ends:
        # A Claude that is open holds its cookie store shut, so the date cannot be read while the
        # account runs. Say so instead of leaving the line blank on every newly added account.
        if snap.signed_in and snap.sub_wait == "locked":
            return tr('تاريخ الاشتراك يُقرأ عند إغلاق نافذة هذا الحساب'), False
        if snap.signed_in and snap.sub_wait == usage.CHALLENGE:
            return tr('claude.ai طلب تحققاً مؤقتاً، ويُعاد قراءة تاريخ الاشتراك خلال دقائق'), False
        return "", False
    now = time.time() if now is None else now
    left, trial = snap.sub_ends - now, _is_trial(snap)
    line = subscription_line(snap, now)
    if left <= 0:
        return line, _plan_stops(snap)
    if _knows_hour(snap):
        line += " (" + tr('بعد {0}', _time_left(left)) + ")"
    if trial and snap.sub_renews:
        line += "\n" + tr('بعد التجربة يُخصم الاشتراك. إن لم ينجح الدفع، يصير الحساب مجانياً.')
    return line, _plan_stops(snap) and studio_core.days_until(snap.sub_ends, now) <= SUB_WARN_DAYS


def subscription_line(snap: studio_core.AccountSnapshot, now: float | None = None) -> str:
    """One line: what happens to the plan, on which day and at what time; "" when no date is known."""
    if not snap.sub_ends:
        return ""
    now = time.time() if now is None else now
    trial = _is_trial(snap)
    if not _plan_stops(snap):
        return tr('الاشتراك يتجدد: {0}', _plan_when(snap, now))
    if snap.sub_ends <= now:
        return tr('انتهت التجربة') if trial else tr('انتهى الاشتراك')
    when = _plan_when(snap, now)
    return tr('التجربة تنتهي: {0}', when) if trial else tr('الاشتراك ينتهي: {0}', when)


def _icon_url(snap: studio_core.AccountSnapshot) -> str:
    try:
        path = studio_core.profile_icon_png(studio_core.MAIN_KEY if snap.is_main else snap.key, snap.color_hex)
    except Exception:
        path = None
    if not path:
        return ""
    url = QUrl.fromLocalFile(str(path))
    try:                                 # a new picture at the same path must not come from QML's cache
        url.setQuery(f"v={int(Path(path).stat().st_mtime)}")
    except OSError:
        pass
    return url.toString()


def snapshot_to_view(snap: studio_core.AccountSnapshot, best_key: str | None, *, dim: bool = True) -> dict:
    """Everything one card shows, as plain values QML can bind to. `dim`: an ended or free account's
    card is shown faded (the Settings choice "at the bottom" or "hidden"; not "like any account")."""
    worst, _, _ = studio_core.account_bottleneck(snap)
    inactive = studio_core.plan_inactive(snap)
    _, avail, _ = studio_ui._format_quota_chip(snap)
    hint, hint_warn = _hint(snap)
    return {
        "key": snap.key,
        "name": snap.display_name,
        "short": studio_core.short_account_label(snap),
        "sub": _sub_text(snap),
        "note": snap.status_note or "",
        "plan": (snap.plan or "").upper(),
        "color": snap.color_hex,
        "icon": _icon_url(snap),
        "running": bool(snap.running),
        "windows": int(snap.window_count),
        "stateText": _state_text(snap),
        "signedIn": bool(snap.signed_in),
        "isMain": bool(snap.is_main),
        "best": snap.key == best_key,
        "inactive": inactive,                         # "ended" | "free" | ""
        "dim": bool(inactive) and dim,
        "rings": [
            {"label": lbl, "pct": float(pct), "reset": tr("يتجدد {0}", studio_widgets.humanize_reset_ar(rst))
             if (usage._reset_seconds(rst) or 0) > 0 else ""}          # a window that already renewed: no time
            for lbl, pct, rst in snap.rows[:3]
        ],
        "worst": float(worst),
        "avail": avail,
        "hint": hint,
        "hintWarn": hint_warn,
        "login": login_status(snap.login_expires)[0],
        "loginWarn": login_status(snap.login_expires)[1],
        "subText": subscription_status(snap)[0],
        "subWarn": subscription_status(snap)[1],
        "subLine": subscription_line(snap) if subscription_countdown(snap)[2] else "",   # its line on the card
        "subDays": subscription_days(snap),           # -1 = no date yet
        "priority": studio_features.priority_reason(snap),   # why it is near the top, or ""
        "subBig": subscription_countdown(snap)[0],
        "subCaption": subscription_countdown(snap)[1],
        "subCountWarn": subscription_countdown(snap)[2],
        "bestTag": tr("الأنسب الآن") if snap.key == best_key else "",
        "subEnding": bool(snap.sub_ends) and not snap.sub_renews,
        # labels the card shows (already in the active language)
        "openLabel": tr("الانتقال للنافذة") if snap.running else tr("فتح الحساب"),
        "signInLabel": tr("تسجيل الدخول"),
        "authExpired": auth_expired(snap),
        "moreTip": tr("خيارات الحساب"),
        # "Isolated" / "Main · protected" repeated what the line under the name and the footer say
        "pill2": tr("الأنسب الآن") if snap.key == best_key else avail,
        "pill2Icon": "sparkle" if snap.key == best_key else "lock" if snap.is_main else "",
    }


RECENT_SESSIONS = 6          # chips in the main window's "drag a session onto an account" row
TIMELINE_HOURS = 24


def recent_sessions_view(sessions, snaps) -> list[dict]:
    """The newest Code sessions, newest first, as chips the main window lets you drag onto a card."""
    by_key = {s.key: s for s in snaps}
    out: list[dict] = []
    for sess in sorted(sessions, key=lambda s: s.sort_ts or 0, reverse=True):
        if not sess.cli_session_id:
            continue                         # an entry whose conversation is gone: nothing to move
        snap = by_key.get(sess.source_key)
        out.append({"cli": sess.cli_session_id, "title": sess.title or "—", "key": sess.source_key,
                    "account": snap.display_name if snap else sess.source_name,
                    "color": snap.color_hex if snap else "#8F877D",
                    "when": sess.last_activity or "", "project": sess.cwd or ""})
        if len(out) == RECENT_SESSIONS:
            break
    return out


def reset_timeline(snaps, now: float | None = None) -> list[dict]:
    """Every used quota window that renews in the next 24 hours, placed 0..1 along that day."""
    span = TIMELINE_HOURS * 3600
    out: list[dict] = []
    for s in snaps:
        if not s.signed_in:
            continue
        for label, pct, iso in s.rows:
            secs = usage._reset_seconds(iso, now=now)
            if secs is None or not 0 < secs <= span or pct <= 0:
                continue
            out.append({"key": s.key, "name": s.display_name, "color": s.color_hex, "label": label,
                        "short": f"{studio_core.short_account_label(s)} {label}", "named": False,
                        "pct": float(pct), "pos": secs / span,
                        "tip": tr('الحساب {0} · {1}: يتجدد {2} (المستخدم %{3:.0f})', s.display_name, label,
                                  studio_widgets.humanize_reset_ar(iso), pct)})
    out.sort(key=lambda r: r["pos"])
    last = -1.0
    for r in out:                    # a name under every dot that has room for one; the rest on hover
        if r["pos"] - last >= TIMELINE_LABEL_GAP:
            r["named"] = True
            last = r["pos"]
    return out


TIMELINE_LABEL_GAP = 0.13            # of the track's width: about one short name


def today_summary(snaps, now: float | None = None) -> str:
    """What to act on: how many accounts have room now (under 80%), and when the next one renews."""
    read = [s for s in snaps if s.signed_in and s.rows]
    if not read:
        return ""
    ready = sum(1 for s in read if 0 <= studio_core.account_bottleneck(s)[0] < 80)
    soonest = None
    for s in read:
        for _label, pct, iso in s.rows:
            secs = usage._reset_seconds(iso, now=now)
            if pct > 0 and secs is not None and secs > 0 and (soonest is None or secs < soonest[0]):
                soonest = (secs, iso)
    if soonest is None:
        return tr('جاهز الآن: {0}', ready) if ready else tr('لا حساب جاهز الآن')
    when = studio_widgets.humanize_reset_ar(soonest[1])
    if not ready:
        return tr('لا حساب جاهز الآن  •  أقرب تجديد {0}', when)
    return tr('جاهز الآن: {0}  •  أقرب تجديد {1}', ready, when)


def _after_the_click(action):
    """A slot QML calls that runs once QML's own handler is over, in the order the calls came. Most of them
    open a menu or a window, which waits inside the call. Usage read meanwhile builds the cards anew, and a
    card deleted while its click is still being handled ends the whole app (a Qt fatal error)."""
    @functools.wraps(action)
    def later(self, *args):
        QTimer.singleShot(0, self, lambda: action(self, *args))
    return later


class StudioBridge(QObject):
    """The single object QML sees as `studio`."""

    changed = Signal()

    def __init__(self, win: "StudioQuickWindow"):
        super().__init__(win)
        self._win = win
        self._accounts: list = []
        self._status = tr('جاهز.')
        self._refreshing = False
        self._best_text = tr('جاري تحليل رصيد الحسابات لتحديد الأنسب الآن...')
        self._best_button = ""
        self._version = ""
        self._sessions: list = []
        self._resets: list = []
        self._summary = ""
        self._claude_missing = False
        self._claude_installing = False
        self._claude_update_text = ""           # Claude Desktop is being updated (claude_update); "" = it is not
        self._claude_update_action = ""
        self._update_text = ""                  # "" hides the Update button
        self._intro_played = False              # the window's opening reveal, once per run
        self._update_busy = False
        self._hidden_count = 0                  # ended / free cards left out ("hidden" in Settings)
        self._hidden_text = ""                  # the line under the cards about them; "" = no line
        self._hidden_button = ""
        self._dim_inactive = True               # their cards dimmed (all but "normal")
        self._auto_min = bool(studio_core.get_studio_pref("auto_minimize_others", True))
        self._lang = i18n.current()
        import motion

        self._motion = motion.enabled()

    # --- state pushed from Python --- #
    def set(self, **values) -> None:
        dirty = False
        for name, value in values.items():
            attr = "_" + name
            if getattr(self, attr) != value:
                setattr(self, attr, value)
                dirty = True
        if dirty:
            self.changed.emit()

    accounts = Property("QVariantList", lambda self: self._accounts, notify=changed)
    status = Property(str, lambda self: self._status, notify=changed)
    refreshing = Property(bool, lambda self: self._refreshing, notify=changed)
    bestText = Property(str, lambda self: self._best_text, notify=changed)
    bestButton = Property(str, lambda self: self._best_button, notify=changed)
    version = Property(str, lambda self: self._version, notify=changed)
    autoMinimize = Property(bool, lambda self: self._auto_min, notify=changed)
    lang = Property(str, lambda self: self._lang, notify=changed)
    rtl = Property(bool, lambda self: self._lang in i18n.RTL, notify=changed)
    langShort = Property(str, lambda self: i18n.SHORT.get(self._lang, self._lang.upper()), notify=changed)
    motion = Property(bool, lambda self: self._motion, notify=changed)
    sessions = Property("QVariantList", lambda self: self._sessions, notify=changed)
    resets = Property("QVariantList", lambda self: self._resets, notify=changed)
    summary = Property(str, lambda self: self._summary, notify=changed)
    claudeMissing = Property(bool, lambda self: self._claude_missing, notify=changed)
    claudeUpdateText = Property(str, lambda self: self._claude_update_text, notify=changed)
    claudeUpdateAction = Property(str, lambda self: self._claude_update_action, notify=changed)
    claudeInstalling = Property(bool, lambda self: self._claude_installing, notify=changed)
    updateText = Property(str, lambda self: self._update_text, notify=changed)
    updateBusy = Property(bool, lambda self: self._update_busy, notify=changed)
    introPlayed = Property(bool, lambda self: self._intro_played, notify=changed)
    hiddenCount = Property(int, lambda self: self._hidden_count, notify=changed)
    hiddenText = Property(str, lambda self: self._hidden_text, notify=changed)
    hiddenButton = Property(str, lambda self: self._hidden_button, notify=changed)

    @Slot()
    @_after_the_click
    def toggleInactive(self) -> None:  # noqa: N802 - QML naming
        """The line under the cards: show or hide the ended and free accounts."""
        self._win.toggle_inactive()

    @Slot()
    def setIntroPlayed(self) -> None:  # noqa: N802 - QML naming
        self.set(intro_played=True)
    cardNote = Signal(str, str)      # (account key, text): a short note shown over that card

    @Slot(str, result=str)
    def tr(self, text: str) -> str:
        """Static QML text. QML passes studio.lang alongside so bindings refresh on a switch."""
        return tr(text)

    @Slot()
    @_after_the_click
    def toggleLanguage(self) -> None:
        self._win._show_language_menu()

    # --- actions coming back from QML --- #
    @Slot()
    @_after_the_click
    def refresh(self) -> None:
        self._win.refresh_accounts(fetch_usage=True)

    @Slot(str)
    @_after_the_click
    def openAccount(self, key: str) -> None:
        self._win._on_focus_or_launch(key)

    @Slot()
    @_after_the_click
    def switchBest(self) -> None:
        self._win._on_switch_best()

    @Slot(str)
    @_after_the_click
    def signIn(self, key: str) -> None:
        self._win._on_signin_helper(key)

    @Slot(str)
    @_after_the_click
    def closeAccount(self, key: str) -> None:
        self._win._on_close_account(key)

    @Slot()
    @_after_the_click
    def addAccount(self) -> None:
        self._win._on_add_account()

    @Slot()
    @_after_the_click
    def openRelay(self) -> None:
        self._win._on_open_relay()

    @Slot()
    @_after_the_click
    def recentActivity(self) -> None:  # noqa: N802 - QML naming
        """The "recent activity" button: the sessions you worked on last; a click opens one in its account."""
        self._win._show_recent_activity()

    @Slot(str, str)
    @_after_the_click
    def dropSession(self, cli: str, key: str) -> None:  # noqa: N802 - QML naming
        """A session chip was dropped on an account card."""
        self._win._on_drop_session(cli, key)

    @Slot(bool)
    @_after_the_click
    def setDragging(self, on: bool) -> None:  # noqa: N802 - QML naming
        """A session chip is being dragged: hold the card order until it is dropped."""
        self._win.set_dragging(on)

    @Slot()
    @_after_the_click
    def palette(self) -> None:
        self._win._open_palette()

    # --- a newer version (self_update) --- #
    @Slot()
    @_after_the_click
    def startUpdate(self) -> None:  # noqa: N802
        self._win.start_update()

    # --- no Claude Desktop on this PC (claude_finder) --- #
    @Slot()
    @_after_the_click
    def installClaude(self) -> None:  # noqa: N802
        self._win.claude.install()

    @Slot()
    @_after_the_click
    def pickClaude(self) -> None:  # noqa: N802
        self._win.claude.pick()

    @Slot()
    @_after_the_click
    def findClaude(self) -> None:  # noqa: N802
        self._win.claude.check(manual=True)

    # --- Claude Desktop's own update (claude_update) --- #
    @Slot()
    @_after_the_click
    def claudeUpdateAct(self) -> None:  # noqa: N802
        self._win.claude_updater.act()

    @Slot(str)
    @_after_the_click
    def openSession(self, cli: str) -> None:  # noqa: N802
        """A session chip was clicked: the relay window, with that session picked."""
        self._win._on_open_relay(session_cli=cli)

    @Slot()
    @_after_the_click
    def toggleFloating(self) -> None:
        self._win._toggle_floating()

    @Slot(bool)
    def setAutoMinimize(self, value: bool) -> None:
        studio_core.set_studio_pref("auto_minimize_others", bool(value))
        self.set(auto_min=bool(value))

    @Slot()
    @_after_the_click
    def openAbout(self) -> None:
        self._win._on_open_about()

    @Slot(str, int, int)
    def showTip(self, text: str, gx: int, gy: int) -> None:  # noqa: N802 - QML naming
        """A button's name under it (icon-only buttons); Qt's own tooltip, so a card never clips it."""
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QToolTip

        QToolTip.showText(QPoint(gx, gy), text)

    @Slot()
    def hideTip(self) -> None:  # noqa: N802
        from PySide6.QtWidgets import QToolTip

        QToolTip.hideText()

    @Slot()
    @_after_the_click
    def toolsMenu(self) -> None:
        self._win._show_tools_menu()

    @Slot(str)
    @_after_the_click
    def moreMenu(self, key: str) -> None:
        self._win._show_account_menu(key)

    @Slot(str, result=str)
    def asset(self, name: str) -> str:
        return QUrl.fromLocalFile(str(ASSETS_DIR / name)).toString()


VIEW_UNLOAD_MS = 20_000       # in the tray this long: the window's QML view is let go (see _ensure_view)


class StudioQuickWindow(studio_ui.StudioWindow):
    """StudioWindow with the Obsidian Ember QML view as its whole content."""

    def _update_state_changed(self, progress_only: bool = False) -> None:
        super()._update_state_changed(progress_only)
        bridge = getattr(self, "bridge", None)
        if bridge is not None:
            bridge.set(update_text=self.update_label(), update_busy=self._update_busy is not None)

    _sessions_ready = Signal(object)

    def _build_ui(self) -> None:
        self.bridge = StudioBridge(self)
        self._version_ready.connect(lambda v: self.bridge.set(version=v))
        import claude_finder

        self.claude = claude_finder.ClaudeFinder(self)          # also reads the Claude Desktop version
        self.claude.changed.connect(lambda: self.bridge.set(claude_missing=self.claude.missing,
                                                            claude_installing=self.claude.installing))
        self.claude.check()
        import claude_update

        self.claude_updater = claude_update.ClaudeUpdater(self)
        self.claude_updater.changed.connect(
            lambda: self.bridge.set(claude_update_text=self.claude_updater.text,
                                    claude_update_action=self.claude_updater.action))
        # Qt Quick's GPU path costs ~160 MB in the graphics driver even for an empty window; the
        # software renderer draws the same frames (they are images) for ~50 MB. No shader effects
        # are used anywhere in qml/, so nothing is lost.
        QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
        # The window's QML view (engine, scene, images: ~35 MB) exists only while it is needed: built
        # on the first show (an app started with Windows stays in the tray without it) and let go a
        # while after the window goes to the tray. Rebuilding takes ~0.1 s; all state is in `bridge`.
        self._view = None
        self._cards: list = []          # the base class's widget cards are not used here
        self._sessions_at = -1e9
        self._sessions_ready.connect(lambda items: self.bridge.set(sessions=items))
        from PySide6.QtCore import QTimer

        self._today_timer = QTimer(self)            # the timeline moves on even when nothing refreshes
        self._today_timer.setInterval(60_000)
        self._today_timer.timeout.connect(self._push_today)
        self._today_timer.start()                   # also in the tray: its "continue where you left off" list
        self._view_unload = QTimer(self)
        self._view_unload.setSingleShot(True)
        self._view_unload.setInterval(VIEW_UNLOAD_MS)
        self._view_unload.timeout.connect(self._unload_view)

    def _ensure_view(self) -> None:
        if self._view is not None:
            return
        view = QQuickView()
        view.setColor(QColor("#0B090B"))
        view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
        view.engine().addImportPath(str(QML_DIR))
        qml_icons.install(view.engine())
        view.rootContext().setContextProperty("studio", self.bridge)
        view.setSource(QUrl.fromLocalFile(str(QML_DIR / "App" / "Main.qml")))
        for err in view.errors():
            print("QML:", err.toString())
        self._view = view
        # a native child window (no off-screen copy of every frame, unlike QQuickWidget)
        container = QWidget.createWindowContainer(view, self)
        container.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCentralWidget(container)

    def _unload_view(self) -> None:
        """In the tray for a while: let the QML view go. Nothing is lost; the next show rebuilds it."""
        if self._view is None or self.isVisible() or getattr(self, "_quitting", False):
            return
        import gc

        from PySide6.QtGui import QPixmapCache

        view, self._view = self._view, None
        container = self.takeCentralWidget()
        if container is not None:
            container.deleteLater()
        view.deleteLater()
        QPixmapCache.clear()
        gc.collect()
        QTimer.singleShot(1500, self._trim_if_hidden)

    def showEvent(self, event) -> None:
        self._view_unload.stop()
        self._ensure_view()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        if not self.isMinimized():
            self._view_unload.start()

    # --- the "today" row: recent sessions to drag, renewals in the next 24 hours --- #
    def _push_today(self) -> None:
        snaps = list(getattr(self, "_snapshots", None) or [])
        self.bridge.set(resets=reset_timeline(snaps), summary=today_summary(snaps))
        self._reload_sessions()

    def _reload_sessions(self, *, force: bool = False) -> None:
        """Re-read the recent sessions off the UI thread, at most every 20 s unless forced."""
        now = time.monotonic()
        if not force and now - self._sessions_at < 20:
            return
        self._sessions_at = now
        snaps = list(getattr(self, "_snapshots", None) or [])

        def work() -> None:
            try:
                items = recent_sessions_view(studio_core.list_code_sessions(), snaps)
            except Exception:  # noqa: BLE001 - the row just keeps what it showed
                return
            self._sessions_ready.emit(items)

        threading.Thread(target=work, daemon=True).start()

    def _on_drop_session(self, cli: str, key: str) -> None:
        """Drag-and-drop move: the same confirm card as autopilot, so a slip never moves anything."""
        target = next((s for s in self._snapshots if s.key == key), None)
        sess = next((x for x in studio_core.list_code_sessions() if x.cli_session_id == cli), None)
        if target is None or sess is None:
            return
        note = ""
        if sess.source_key == key:
            note = tr('الجلسة «{0}» في {1} أصلاً.', sess.title, target.display_name)
        elif not studio_core.relay_target_ready(target):
            note = tr('افتح تبويب Code في {0} مرة واحدة، ثم انقل إليه.', target.display_name)
        if note:                                     # said on the card it was dropped on, and in the footer
            self.bridge.cardNote.emit(key, note)
            self.bridge.set(status=note)
            return
        if not self._ensure_unlocked():
            return
        self._offer_autopilot(sess, target, countdown=False, stopped=False)

    def _open_palette(self) -> None:
        import command_palette

        if not self._ensure_unlocked():
            return
        self._bring_studio_front()
        command_palette.run(self)

    def apply_language(self, lang: str) -> None:
        """Switch every visible text and the layout direction live, and remember the choice."""
        i18n.set_language(lang)
        app = QApplication.instance()
        if app is not None:
            app.setLayoutDirection(i18n.qt_direction())
        self.setLayoutDirection(i18n.qt_direction())
        self.setWindowTitle(tr("Cladx Switcher — التبديل الآمن بين حسابات Claude Desktop"))
        if app is not None:
            studio_ui.apply_brand_font(app)
        self.floating.setLayoutDirection(i18n.qt_direction())
        self.bridge.set(lang=i18n.current(), status=tr("جاهز."))
        self._update_state_changed()                 # the Update button's label in the new language
        self._last_sig = None
        if self._snapshots:
            self._update_recommendation_bar()
            self._render_cards()
            self._rebuild_tray_menu()
            if self.floating.isVisible():
                self.floating.update_accounts(self._snapshots)
        # names like "Main account" and notes come from the core: re-read them in the new language
        self.refresh_accounts(fetch_usage=False)

    def _bind_shortcuts(self) -> None:
        # the QML view is its own native window: shortcuts must not depend on widget focus
        for keys, slot in (
            ("F5", lambda: self.refresh_accounts(fetch_usage=True)),
            ("Ctrl+R", lambda: self.refresh_accounts(fetch_usage=True)),
            ("Ctrl+N", self._on_add_account),
            ("Ctrl+Shift+R", self._on_open_relay),
            ("Ctrl+F", self._toggle_floating),
            ("Ctrl+,", self._on_open_settings),
            ("Ctrl+H", self._on_open_history),
            ("Ctrl+Shift+F", self._on_open_search),
            ("Ctrl+K", self._open_palette),
        ):
            sc = QShortcut(QKeySequence(keys), self, activated=slot)
            sc.setContext(Qt.ShortcutContext.ApplicationShortcut)

    # --- view hooks --- #
    def _set_status(self, text: str) -> None:
        self.bridge.set(status=text)

    def _set_refreshing(self, busy: bool) -> None:
        self.bridge.set(refreshing=busy)

    def _update_recommendation_bar(self) -> None:
        best = studio_core.pick_best_account(self._snapshots)
        self._best_key = best.key if best else None
        if best:
            left = studio_ui.quota_left_text(best)              # "x% left", the way the tray says it
            self.bridge.set(best_text=tr('الحساب الأنسب الآن: {0}', best.display_name) + (f"  ·  {left}" if left else ""),
                            best_button=tr('الانتقال إلى {0}', studio_core.short_account_label(best)))
            return
        signed = [s for s in self._snapshots if s.signed_in]
        if signed and any(s.rows for s in signed):
            text = tr('جميع الحسابات قاربت على الامتلاء — راقب عداد التجديد.')
        else:
            text = tr('اضغط «تحديث الاستهلاك» لترشيح الحساب صاحب أكبر رصيد متاح.')
        self.bridge.set(best_text=text, best_button="")

    def _card_order(self) -> list:
        """The cards in the order to use the accounts (studio_features.use_first_order), or the
        usual order when that is switched off. Only the view moves: self._snapshots keeps its
        order, which Ctrl+Alt+1…9 and the tray follow. While a session is dragged the cards stay
        where they are, so the target never slides away from the pointer."""
        import studio_features

        snaps = list(self._snapshots)
        if getattr(self, "_dragging", False) and getattr(self, "_shown_order", None):
            pos = {k: i for i, k in enumerate(self._shown_order)}
            return [s for s in sorted(snaps, key=lambda s: pos.get(s.key, len(pos))) if s.key in pos]
        mode = studio_features.inactive_mode()
        inactive = sum(1 for s in snaps if studio_core.plan_inactive(s))
        showing = mode == "hidden" and getattr(self, "_show_inactive", False)
        if showing:
            mode = "bottom"                      # «show» on the hidden line: for this run, at the bottom
        snaps, hidden = studio_features.arrange_cards(
            snaps, smart=bool(studio_core.get_studio_pref(studio_features.ORDER_PREF, True)), mode=mode)
        self._shown_order = [s.key for s in snaps]
        line = bool(inactive) and (bool(hidden) or showing)
        self._card_extras = {                    # what _render_cards tells QML besides the cards
            "hidden_count": len(hidden), "dim_inactive": mode != "normal",
            "hidden_text": (tr('حسابات منتهية أو مجانية: {0}', inactive)
                            + "  ·  " + (tr('ظاهرة الآن') if showing else tr('مخفية'))) if line else "",
            "hidden_button": (tr('إخفاء') if showing else tr('إظهار')) if line else ""}
        return snaps

    def toggle_inactive(self) -> None:
        """The line under the cards: show the hidden ended and free accounts, or hide them again."""
        self._show_inactive = not getattr(self, "_show_inactive", False)
        if self._snapshots:
            self._render_cards()

    def _render_cards(self, *, animate_gauges: bool = False) -> None:
        cards = self._card_order()
        extras = getattr(self, "_card_extras", {})
        self.bridge.set(**extras)                # the hidden count first: the grid reads it with the cards
        dim = extras.get("dim_inactive", True)
        self.bridge.set(accounts=[snapshot_to_view(s, self._best_key, dim=dim) for s in cards])
        self._push_today()

    def set_dragging(self, on: bool) -> None:
        self._dragging = bool(on)
        if not on and self._snapshots:
            self._render_cards()                 # what came in during the drag takes its place now

    def _relayout_grid(self) -> None:
        pass                             # QML lays the grid out itself

    def _bring_studio_front(self) -> None:
        if not self._ensure_unlocked():
            return
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # --- native menus (keep the platform behaviour: keyboard, screen edges, RTL) --- #
    def _menu(self) -> QMenu:
        """A menu to exec() and then deleteLater(): the window is its parent, so it would stay for good.
        (exec() is back only when the chosen item has run, with any window that item opened.)"""
        return glass.GlassMenu(self)

    def _add(self, menu: QMenu, icon: str, color: str, text: str, slot, art: str = "") -> None:
        """A menu item: its glass `art` icon when that ships, else the line `icon`."""
        act = QAction((glass.menu_icon(art) if art else None) or svg_icons.svg_icon(icon, color, 14), text, menu)
        act.triggered.connect(slot)
        menu.addAction(act)

    def _show_language_menu(self) -> None:
        m = self._menu()
        for code in i18n.LANGS:
            act = QAction(i18n.LANG_NAMES[code], m)
            if code == i18n.current():                 # a champagne check, like the menus' own marks
                act.setIcon(svg_icons.svg_icon("check", "#D8B98A", 14))
            act.triggered.connect(lambda _=False, c=code: c != i18n.current() and self.apply_language(c))
            m.addAction(act)
        m.exec(QCursor.pos())
        m.deleteLater()

    def _show_tools_menu(self) -> None:
        m = self._menu()
        self._add(m, "search", "#D8B98A", tr('أوامر سريعة  (Ctrl+K)'), self._open_palette, art="search")
        m.addSeparator()
        self._add(m, "settings", "#E9DFD2", tr('الإعدادات'), self._on_open_settings, art="settings")
        self._add(m, "chart", "#E9DFD2", tr('سجل الاستهلاك'), self._on_open_history, art="usage_history")
        self._add(m, "layers", "#E9DFD2", tr('استهلاك التوكنز'), self._on_open_tokens, art="tokens")
        self._add(m, "search", "#E9DFD2", tr('البحث في المحادثات'), self._on_open_search, art="search")
        self._add(m, "relay", "#E9DFD2", tr('مزامنة الإعداد بين الحسابات'), self._on_open_sync, art="sync")
        self._add(m, "tag", "#E9DFD2", tr('حسابات ChatGPT'), self._on_open_gpt, art="add_account")
        self._add(m, "layers", "#E9DFD2", tr('الشريط العائم'), self._toggle_floating)
        self._add(m, "clock", "#E9DFD2", tr('التسخين المجدول'), self._on_open_warmup, art="warmup")
        self._add_work_modes_menu(m)
        m.addSeparator()
        if not self.claude_updater.active:
            self._add(m, "refresh", "#E9DFD2", tr('تحديث Claude…'), self.claude_updater.start, art="sync")
        self._add(m, "pin", "#E9DFD2", tr('إنشاء اختصار على سطح المكتب'), self._on_create_shortcut, art="pin")
        self._add(m, "keyboard", "#E9DFD2", tr('اختصارات لوحة المفاتيح'), self._on_show_shortcuts, art="shortcuts")
        self._add(m, "sparkle", "#E9DFD2", tr('دليل البداية'), self._on_open_guide, art="guide")
        m.exec(QCursor.pos())
        m.deleteLater()

    def _show_account_menu(self, key: str) -> None:
        snap = next((s for s in self._snapshots if s.key == key), None)
        if snap is None:
            return
        m = self._menu()
        m.header(snap.display_name, _state_text(snap), snap.color_hex)
        # what is done with an account, on top; how it looks and its files, one level down
        self._add(m, "relay", "#D8B98A", tr('نقل جلسة إلى هذا الحساب'), lambda: self._on_open_relay(key), art="relay")
        self.add_move_all_menu(m, key)                  # every session of this account, to another one
        m.addSeparator()
        look = m.addMenu(glass.menu_icon("palette") or svg_icons.svg_icon("palette", "#E9DFD2", 14), tr('تخصيص'))
        self._add(look, "tag", "#E9DFD2", tr('تغيير الاسم المختصر'), lambda: self._on_change_alias(key), art="tag")
        self._add(look, "rename", "#E9DFD2", tr('ملاحظة على الحساب'), lambda: self._on_change_note(key), art="note")
        self._add(look, "clock", "#E9DFD2", tr('تاريخ انتهاء الاشتراك'), lambda: self._on_set_subscription_end(key), art="calendar")
        if not snap.is_main:
            self._add(look, "palette", snap.color_hex, tr('تغيير الثيم'), lambda: self._on_change_color(key), art="palette")
        self._add(look, "image", "#E9DFD2", tr('صورة الحساب…'), lambda: self._on_change_picture(key), art="picture")
        if studio_core.profile_picture(key):
            self._add(look, "refresh", "#E9DFD2", tr('إرجاع الصورة الأصلية'), lambda: self._on_clear_picture(key), art="undo")
        deeper = m.addMenu(svg_icons.svg_icon("more", "#E9DFD2", 14), tr('متقدم'))
        if not snap.is_main:
            self._add(deeper, "link", "#E9DFD2", tr('تسجيل / تمرير رابط الدخول'), lambda: self._on_signin_helper(key), art="link")
            self._add(deeper, "rename", "#E9DFD2", tr('إعادة تسمية مجلد البروفايل'), lambda: self._on_rename_profile(key), art="rename")
        self._add(deeper, "folder", "#E9DFD2", tr('فتح مجلد البيانات'), lambda: self._on_open_folder(key), art="folder")
        if snap.running:
            self._add(m, "close", "#E9DFD2", tr('إغلاق النافذة (بدون تسجيل خروج)'), lambda: self._on_close_account(key), art="power")
        if not snap.is_main:
            m.addSeparator()
            self._add(m, "trash", "#FF8A78", tr('حذف الحساب…'), lambda: self._on_delete_profile(key), art="trash")
        m.exec(QCursor.pos())
        m.deleteLater()
