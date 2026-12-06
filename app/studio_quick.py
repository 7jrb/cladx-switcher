"""Obsidian Ember window: the Codex identity rendered by Qt Quick (qml/App/Main.qml).

All behaviour (refresh thread, change detection, tray, dialogs, account actions, trimming memory
while hidden) is inherited unchanged from studio_ui.StudioWindow; this module only replaces what is
drawn. Python talks to QML through one object, `studio` (StudioBridge): plain properties going in,
slots coming back out.
"""
from __future__ import annotations

import time


from PySide6.QtCore import Property, QObject, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QColor, QCursor, QKeySequence, QShortcut
from PySide6.QtQuick import QQuickView, QQuickWindow, QSGRendererInterface
from PySide6.QtWidgets import QApplication, QMenu, QWidget

import paths
import qml_icons
import studio_core
import studio_ui
import studio_widgets
import svg_icons
import i18n
from i18n import tr

QML_DIR = paths.RESOURCES / "qml"
ASSETS_DIR = paths.RESOURCES / "assets"


def _state_text(snap: studio_core.AccountSnapshot) -> str:
    if snap.running and snap.window_count > 0:
        return tr('مفتوح') if snap.window_count == 1 else tr('مفتوح • {0} نوافذ', snap.window_count)
    return tr('بالخلفية') if snap.running else tr('مغلق')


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


def _hint(snap: studio_core.AccountSnapshot) -> tuple[str, bool]:
    if snap.usage_error:
        return tr('تعذّرت قراءة الاستهلاك: {0}', snap.usage_error), True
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


def _payment_problem(state: str) -> str:
    if state == "past_due":
        return tr('الدفع متأخر — الاشتراك معلّق')
    if state in ("unpaid", "incomplete"):
        return tr('الاشتراك غير مدفوع')
    return ""


def subscription_status(snap: studio_core.AccountSnapshot, now: float | None = None) -> tuple[str, bool]:
    """(text, warn) for when the plan renews or stops; ('', False) when nothing is known.

    A plan that renews only says when; one that stops (cancelled, a trial with no card, or the
    owner's own date) warns from SUB_WARN_DAYS days before."""
    import datetime as _dt
    state = (snap.sub_status or "").lower()
    problem = "" if snap.sub_manual else _payment_problem(state)
    if problem:
        return problem, True
    if not snap.sub_ends:
        return "", False
    days = studio_core.days_until(snap.sub_ends, now)
    # isolated left-to-right, or an Arabic line shows 2026-12-17 as 17-12-2026
    date = "⁦" + _dt.date.fromtimestamp(snap.sub_ends).isoformat() + "⁩"
    trial = state == "trialing" and not snap.sub_manual
    if snap.sub_renews:
        if days <= 0:
            return tr('الاشتراك يتجدد اليوم'), False
        return (tr('التجربة تتحول لاشتراك بعد {0} يوم ({1})', days, date) if trial
                else tr('الاشتراك يتجدد بعد {0} يوم ({1})', days, date)), False
    if days < 0 or (days == 0 and snap.sub_ends <= (time.time() if now is None else now)):
        return (tr('انتهت التجربة') if trial else tr('انتهى الاشتراك')), True
    if days == 0:
        return (tr('التجربة تنتهي اليوم') if trial else tr('الاشتراك ينتهي اليوم')), True
    text = (tr('التجربة تنتهي بعد {0} يوم ({1})', days, date) if trial
            else tr('الاشتراك ينتهي بعد {0} يوم ({1})', days, date))
    return text, days <= SUB_WARN_DAYS


def _icon_url(snap: studio_core.AccountSnapshot) -> str:
    try:
        path = studio_core.profile_icon_png(studio_core.MAIN_KEY if snap.is_main else snap.key, snap.color_hex)
    except Exception:
        path = None
    return QUrl.fromLocalFile(str(path)).toString() if path else ""


def snapshot_to_view(snap: studio_core.AccountSnapshot, best_key: str | None) -> dict:
    """Everything one card shows, as plain values QML can bind to."""
    worst, _, _ = studio_core.account_bottleneck(snap)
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
        "rings": [
            {"label": lbl, "pct": float(pct), "reset": tr("يتجدد {0}", studio_widgets.humanize_reset_ar(rst)) if rst else ""}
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
        # labels the card shows (already in the active language)
        "openLabel": tr("الانتقال للنافذة") if snap.running else tr("فتح الحساب"),
        "signInLabel": tr("تسجيل الدخول"),
        "pill2": tr("الأنسب الآن") if snap.key == best_key else avail or (tr("الرئيسي • محمي") if snap.is_main else tr("معزول")),
        "pill2Icon": "sparkle" if snap.key == best_key else "lock" if snap.is_main else "" if avail else "lock-open",
    }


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

    @Slot(str, result=str)
    def tr(self, text: str) -> str:
        """Static QML text. QML passes studio.lang alongside so bindings refresh on a switch."""
        return tr(text)

    @Slot()
    def toggleLanguage(self) -> None:
        self._win._show_language_menu()

    # --- actions coming back from QML --- #
    @Slot()
    def refresh(self) -> None:
        self._win.refresh_accounts(fetch_usage=True)

    @Slot(str)
    def openAccount(self, key: str) -> None:
        self._win._on_focus_or_launch(key)

    @Slot()
    def switchBest(self) -> None:
        self._win._on_switch_best()

    @Slot(str)
    def signIn(self, key: str) -> None:
        self._win._on_signin_helper(key)

    @Slot(str)
    def closeAccount(self, key: str) -> None:
        self._win._on_close_account(key)

    @Slot()
    def addAccount(self) -> None:
        self._win._on_add_account()

    @Slot()
    def openRelay(self) -> None:
        self._win._on_open_relay()

    @Slot()
    def toggleFloating(self) -> None:
        self._win._toggle_floating()

    @Slot(bool)
    def setAutoMinimize(self, value: bool) -> None:
        studio_core.set_studio_pref("auto_minimize_others", bool(value))
        self.set(auto_min=bool(value))

    @Slot()
    def openAbout(self) -> None:
        self._win._on_open_about()

    @Slot()
    def toolsMenu(self) -> None:
        self._win._show_tools_menu()

    @Slot(str)
    def moreMenu(self, key: str) -> None:
        self._win._show_account_menu(key)

    @Slot(str, result=str)
    def asset(self, name: str) -> str:
        return QUrl.fromLocalFile(str(ASSETS_DIR / name)).toString()


class StudioQuickWindow(studio_ui.StudioWindow):
    """StudioWindow with the Obsidian Ember QML view as its whole content."""

    def _build_ui(self) -> None:
        self.bridge = StudioBridge(self)
        self._version_ready.connect(lambda v: self.bridge.set(version=v))
        import threading

        threading.Thread(target=self._lookup_version, daemon=True).start()
        # Qt Quick's GPU path costs ~160 MB in the graphics driver even for an empty window; the
        # software renderer draws the same frames (they are images) for ~50 MB. No shader effects
        # are used anywhere in qml/, so nothing is lost.
        QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
        self._view = QQuickView()
        self._view.setColor(QColor("#0B090B"))
        self._view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
        self._view.engine().addImportPath(str(QML_DIR))
        qml_icons.install(self._view.engine())
        self._view.rootContext().setContextProperty("studio", self.bridge)
        self._view.setSource(QUrl.fromLocalFile(str(QML_DIR / "App" / "Main.qml")))
        for err in self._view.errors():
            print("QML:", err.toString())
        # a native child window (no off-screen copy of every frame, unlike QQuickWidget)
        container = QWidget.createWindowContainer(self._view, self)
        container.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCentralWidget(container)
        self._cards: list = []          # the base class's widget cards are not used here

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
            p5 = next((f"{p:.0f}%" for lbl, p, _ in best.rows if lbl == "5h"), "—")
            p7 = next((f"{p:.0f}%" for lbl, p, _ in best.rows if lbl == "7d"), "—")
            self.bridge.set(best_text=tr('الحساب الأنسب الآن: {0}   (5h: {1} • 7d: {2})', best.display_name, p5, p7),
                            best_button=tr('الانتقال إلى {0}', studio_core.short_account_label(best)))
            return
        signed = [s for s in self._snapshots if s.signed_in]
        if signed and any(s.rows for s in signed):
            text = tr('جميع الحسابات قاربت على الامتلاء — راقب عداد التجديد.')
        else:
            text = tr('اضغط «تحديث الاستهلاك» لترشيح الحساب صاحب أكبر رصيد متاح.')
        self.bridge.set(best_text=text, best_button="")

    def _render_cards(self, *, animate_gauges: bool = False) -> None:
        self.bridge.set(accounts=[snapshot_to_view(s, self._best_key) for s in self._snapshots])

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
        menu = QMenu(self)
        menu.setLayoutDirection(i18n.qt_direction())
        return menu

    def _add(self, menu: QMenu, icon: str, color: str, text: str, slot) -> None:
        act = QAction(svg_icons.svg_icon(icon, color, 14), text, menu)
        act.triggered.connect(slot)
        menu.addAction(act)

    def _show_language_menu(self) -> None:
        m = self._menu()
        for code in i18n.LANGS:
            act = QAction(i18n.LANG_NAMES[code], m)
            act.setCheckable(True)
            act.setChecked(code == i18n.current())
            act.triggered.connect(lambda _=False, c=code: c != i18n.current() and self.apply_language(c))
            m.addAction(act)
        m.exec(QCursor.pos())

    def _show_tools_menu(self) -> None:
        m = self._menu()
        self._add(m, "settings", "#E9DFD2", tr('الإعدادات'), self._on_open_settings)
        self._add(m, "chart", "#E9DFD2", tr('سجل الاستهلاك'), self._on_open_history)
        self._add(m, "layers", "#E9DFD2", tr('استهلاك التوكنز'), self._on_open_tokens)
        self._add(m, "search", "#E9DFD2", tr('البحث في المحادثات'), self._on_open_search)
        self._add(m, "relay", "#E9DFD2", tr('مزامنة الإعداد بين الحسابات'), self._on_open_sync)
        self._add(m, "clock", "#E9DFD2", tr('التسخين المجدول'), self._on_open_warmup)
        self._add_work_modes_menu(m)
        m.addSeparator()
        self._add(m, "pin", "#E9DFD2", tr('إنشاء اختصار على سطح المكتب'), self._on_create_shortcut)
        self._add(m, "keyboard", "#E9DFD2", tr('اختصارات لوحة المفاتيح'), self._on_show_shortcuts)
        self._add(m, "sparkle", "#E9DFD2", tr('دليل البداية'), self._on_open_guide)
        m.exec(QCursor.pos())

    def _show_account_menu(self, key: str) -> None:
        snap = next((s for s in self._snapshots if s.key == key), None)
        if snap is None:
            return
        m = self._menu()
        self._add(m, "relay", "#D8B98A", tr('نقل جلسة إلى هذا الحساب'), lambda: self._on_open_relay(key))
        m.addSeparator()
        self._add(m, "tag", "#E9DFD2", tr('تغيير الاسم المختصر'), lambda: self._on_change_alias(key))
        self._add(m, "rename", "#E9DFD2", tr('ملاحظة على الحساب'), lambda: self._on_change_note(key))
        self._add(m, "clock", "#E9DFD2", tr('تاريخ انتهاء الاشتراك'), lambda: self._on_set_subscription_end(key))
        if not snap.is_main:
            self._add(m, "palette", snap.color_hex, tr('تغيير الثيم'), lambda: self._on_change_color(key))
            self._add(m, "link", "#E9DFD2", tr('تسجيل / تمرير رابط الدخول'), lambda: self._on_signin_helper(key))
            self._add(m, "rename", "#E9DFD2", tr('إعادة تسمية مجلد البروفايل'), lambda: self._on_rename_profile(key))
        self._add(m, "folder", "#E9DFD2", tr('فتح مجلد البيانات'), lambda: self._on_open_folder(key))
        if snap.running:
            self._add(m, "close", "#E9DFD2", tr('إغلاق النافذة (بدون تسجيل خروج)'), lambda: self._on_close_account(key))
        if not snap.is_main:
            m.addSeparator()
            self._add(m, "trash", "#F08A7A", tr('حذف الحساب المعزول'), lambda: self._on_delete_profile(key))
        m.exec(QCursor.pos())
