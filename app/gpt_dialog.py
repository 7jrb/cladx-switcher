# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The ChatGPT windows (logic in gpt_accounts.py and gpt_move.py):

    GptAccountsDialog   every ChatGPT account with what is left of its 5-hour and weekly limits;
                        open, close, add, rename, delete
    GptMoveDialog       copy chats and projects from one ChatGPT account to another, and undo the last move
"""
from __future__ import annotations

import os
import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

import engine
import glass
import gpt_accounts as ga
import gpt_move as gm
import i18n
import motion_fx
import studio_widgets
import svg_icons
from i18n import tr
from studio_extras import CHAMPAGNE, DANGER, INK, MUTED, OK, SOFT, WARN, _button, _elide, _muted, _title, _Worker

_PLANS = {"free": "Free", "plus": "Plus", "pro": "Pro", "team": "Team", "business": "Business",
          "enterprise": "Enterprise", "edu": "Edu", "go": "Go"}


def _plan(plan: str) -> str:
    return _PLANS.get(plan.lower(), plan.capitalize()) if plan else ""


def _window_name(label: str) -> str:
    return tr('5 ساعات') if label == "5h" else (tr('أسبوعي') if label == "7d" else label)


def _ui():
    import studio_ui

    return studio_ui


class _Bridge(QObject):
    """What the worker threads tell the window. It has no parent: a thread may outlive the window, and
    then its signal simply reaches nobody."""
    listed = Signal(object)                 # list[ga.GptAccount], or the exception
    usage = Signal(str, object)
    closed = Signal(str, bool)


def _run(menu, *args):
    """exec() a menu opened here, then free it (its parent would keep it until the app quits). Windows go
    through motion_fx.run_dialog, which waits for their running job."""
    try:
        return menu.exec(*args)
    finally:
        if isValid(menu):
            menu.deleteLater()


def _open_account(key: str) -> None:
    engine.forget_missing_exe(ga.APP)       # ChatGPT may have been installed a moment ago
    ga.open_account(key)


# --- accounts ------------------------------------------------------------------------ #
class GptAccountsDialog(motion_fx.FxDialog, QDialog):
    """Every ChatGPT account, each in its own ChatGPT window."""
    GLASS_ICON = "add_account"

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr('حسابات ChatGPT'))
        self.setMinimumSize(620, 520)
        self.resize(680, 660)                          # four accounts without scrolling
        self.setLayoutDirection(i18n.qt_direction())
        self._usage: dict[str, dict] = {}
        self._accounts: list[ga.GptAccount] = []
        self._signature = None
        self._scanning = False                          # one list_accounts at a time
        self._again: tuple[bool, bool] | None = None    # (fetch, force) asked for while it ran
        self._bridge = _Bridge()
        self._bridge.listed.connect(self._on_listed)
        self._bridge.usage.connect(self._on_usage)
        self._bridge.closed.connect(self._on_closed)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)
        lay.addWidget(_title(tr('كل حساب في نافذة ChatGPT خاصة به، وكلها مفتوحة معاً')))
        self.note = _muted(tr('حسابك الأساسي في ChatGPT يبقى كما هو. الحساب المضاف تسجّل دخوله مرة واحدة '
                              'في نافذته، ويبقى مسجّلاً.'))
        lay.addWidget(self.note)

        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setStyleSheet("QScrollArea{background:transparent;} QScrollArea > QWidget > QWidget{background:transparent;}")
        self.holder = QWidget()
        self.rows = QVBoxLayout(self.holder)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(8)
        self.area.setWidget(self.holder)
        lay.addWidget(self.area, 1)

        self.full_access = QCheckBox(tr('ابدأ Codex بوضع Full access في كل حساب مضاف'))
        self.full_access.setToolTip(tr('يُضبط عند فتح الحساب أو إغلاقه من البرنامج، ما لم تختر له وضعاً بنفسك في نافذته. '
                                       'Full access يعني أن Codex ينفّذ الأوامر ويعدّل الملفات دون أن يستأذنك. '
                                       'حسابك الأساسي لا يتغيّر.'))
        self.full_access.setChecked(ga.full_access_default())
        self.full_access.toggled.connect(ga.set_full_access_default)
        lay.addWidget(self.full_access)

        bottom = QHBoxLayout()
        add = _button(tr('إضافة حساب ChatGPT'), primary=True)
        add.clicked.connect(self._on_add)
        move = _button(tr('نقل المحادثات والمشاريع…'))
        move.clicked.connect(lambda: self._open_move())
        refresh = _button(tr('تحديث'))
        refresh.setToolTip(tr('يقرأ الاستهلاك من جديد (مرة في الدقيقة على الأكثر لكل حساب).'))
        refresh.clicked.connect(self._on_refresh)
        close = _button(tr('إغلاق'))
        close.clicked.connect(self.reject)
        bottom.addWidget(add)
        bottom.addWidget(move)
        bottom.addStretch(1)
        bottom.addWidget(refresh)
        bottom.addWidget(close)
        lay.addLayout(bottom)

        self._timer = QTimer(self)
        self._timer.setInterval(4000)
        self._timer.timeout.connect(lambda: self.refresh(fetch=False))

    # -- only while it is on screen -- #
    def showEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().showEvent(event)
        self._timer.start()
        if not event.spontaneous():
            engine.forget_missing_exe(ga.APP)
        self.refresh(fetch=not event.spontaneous())

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt naming
        self._timer.stop()
        super().hideEvent(event)

    def done(self, result: int) -> None:
        self._timer.stop()                              # not while it fades out either
        super().done(result)

    # -- data -- #
    def _on_refresh(self) -> None:
        engine.forget_missing_exe(ga.APP)
        self.refresh(fetch=True, force=True)

    def refresh(self, *, fetch: bool, force: bool = False) -> None:
        """Read the accounts again, in a worker (a process scan, and PowerShell when ChatGPT is not found)."""
        if not isValid(self) or not self.isVisible():
            return                                      # a delayed refresh of a window closed since
        if self._scanning:
            was = self._again or (False, False)
            self._again = (was[0] or fetch, was[1] or force)
            return
        self._scanning = True
        self._fetch = (fetch, force)
        bridge = self._bridge

        def run() -> None:
            try:
                found: object = ga.list_accounts()
            except Exception as exc:  # noqa: BLE001 - shown, never raised in a thread
                found = exc
            bridge.listed.emit(found)

        threading.Thread(target=run, daemon=True).start()

    def _on_listed(self, found: object) -> None:
        self._scanning = False
        again, self._again = self._again, None
        if isinstance(found, Exception):
            self.note.setText(str(found))
        else:
            self._show_accounts(found)
            fetch, force = self._fetch
            if fetch:
                self._fetch_usage([a.key for a in found if a.signed_in], force)
        if again is not None:
            self.refresh(fetch=again[0], force=again[1])

    def _show_accounts(self, accounts: list[ga.GptAccount]) -> None:
        self._accounts = accounts
        for acc in accounts:
            if acc.key not in self._usage:
                cached = ga.cached_usage(acc.key)
                if cached:
                    self._usage[acc.key] = cached
        signature = [(a.key, a.name, a.signed_in, a.plan, a.running, repr(self._usage.get(a.key))) for a in accounts]
        if signature != self._signature:
            self._signature = signature
            self._render()

    def _fetch_usage(self, keys: list[str], force: bool) -> None:
        bridge = self._bridge

        def run() -> None:
            for key in keys:
                try:
                    entry = ga.fetch_usage(key, force=force)
                except Exception as exc:  # noqa: BLE001
                    entry = {"rows": [], "error": str(exc)}
                bridge.usage.emit(key, entry)

        threading.Thread(target=run, daemon=True).start()

    def _on_usage(self, key: str, entry: object) -> None:
        if isinstance(entry, dict):
            self._usage[key] = entry
            self.refresh(fetch=False)

    # -- view -- #
    def _render(self) -> None:
        while self.rows.count():
            item = self.rows.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        if not self._accounts:
            self.rows.addWidget(_muted(tr('لا حسابات بعد. اضغط «إضافة حساب ChatGPT» لتبدأ.')))
        for acc in self._accounts:
            self.rows.addWidget(self._row(acc))
        self.rows.addStretch(1)

    def _state(self, acc: ga.GptAccount) -> tuple[str, str]:
        entry = self._usage.get(acc.key) or {}
        if not acc.signed_in:
            return (tr('مفتوح: سجّل الدخول في نافذته') if acc.running else tr('لم يُسجَّل الدخول بعد')), WARN
        same = ga.duplicate_of(acc.key)
        if same:
            return tr('مسجّل بنفس حساب {0}', ga.display_name(same)), WARN
        if entry.get("login_issue") == "Session expired":
            return tr('انتهى الدخول: افتح الحساب ليتجدد'), WARN
        if entry.get("limited"):
            return tr('وصل الحد'), DANGER
        return (tr('مفتوح') if acc.running else tr('مغلق')), (OK if acc.running else MUTED)

    def _row(self, acc: ga.GptAccount) -> QFrame:
        frame = QFrame()
        frame.setObjectName("GptRow")
        frame.setStyleSheet("#GptRow{background:rgba(255,255,255,0.045); border:1px solid rgba(255,255,255,0.08);"
                            " border-radius:12px;}")
        box = QVBoxLayout(frame)
        box.setContentsMargins(14, 10, 14, 10)
        box.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)
        state, colour = self._state(acc)
        dot = QLabel()
        dot.setFixedSize(9, 9)
        dot.setStyleSheet(f"background:{colour}; border-radius:4px;")
        top.addWidget(dot)
        name = QLabel(_elide(acc.name, 30))
        name.setStyleSheet(f"color:{INK}; font-size:14px; font-weight:700;")
        top.addWidget(name)
        if acc.plan:
            plan = QLabel(_plan(acc.plan))
            plan.setFixedHeight(20)
            plan.setAlignment(Qt.AlignmentFlag.AlignCenter)
            plan.setStyleSheet(f"color:{CHAMPAGNE}; font-size:11px; border:1px solid rgba(216,185,138,0.45);"
                               " border-radius:9px; padding:0 7px;")
            top.addWidget(plan, 0, Qt.AlignmentFlag.AlignVCenter)
        if acc.is_main:
            main = QLabel(tr('على هذا الجهاز'))
            main.setStyleSheet(f"color:{MUTED}; font-size:11.5px;")
            main.setToolTip(tr('هو ChatGPT المثبت عندك كما تفتحه من قائمة ابدأ. البرنامج يقرأ منه فقط ولا يغيّر فيه شيئاً.'))
            top.addWidget(main)
        top.addStretch(1)
        status = QLabel(state)
        status.setStyleSheet(f"color:{colour}; font-size:12px;")
        top.addWidget(status)

        open_btn = _button(tr('إظهار') if acc.running else (tr('افتح') if acc.signed_in else tr('تسجيل الدخول')),
                           primary=not acc.signed_in and not acc.running)
        open_btn.clicked.connect(lambda _=False, k=acc.key: self._on_open(k))
        top.addWidget(open_btn)
        more = QPushButton()
        more.setObjectName("GhostBtn")                   # a quiet icon button beside the one action
        more.setStyleSheet("QPushButton#GhostBtn { min-width: 0px; padding: 4px; }")
        more.setIcon(svg_icons.svg_icon("more", SOFT, 16))
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.setToolTip(tr('المزيد'))
        more.setFixedSize(34, 34)
        more.clicked.connect(lambda _=False, k=acc.key: self._on_more(k))
        top.addWidget(more)
        box.addLayout(top)

        entry = self._usage.get(acc.key) or {}
        rows = entry.get("rows") or []
        for row in rows:
            if len(row) < 3:
                continue
            label, used, reset = row[0], float(row[1]), row[2]
            box.addLayout(self._bar(label, used, reset))
        if acc.signed_in and not rows:
            hint = tr('يُقرأ الاستهلاك…') if not entry.get("error") else tr('تعذرت قراءة الاستهلاك الآن.')
            lbl = _muted(hint)
            if entry.get("error"):
                lbl.setToolTip(str(entry["error"]))
            box.addWidget(lbl)
        return frame

    def _bar(self, label: str, used: float, reset: str) -> QHBoxLayout:
        import usage

        used = max(0.0, min(100.0, used))
        left = 100.0 - used
        line = QHBoxLayout()
        line.setSpacing(10)
        title = QLabel(_window_name(label))
        title.setFixedWidth(70)
        title.setStyleSheet(f"color:{SOFT}; font-size:12px;")
        line.addWidget(title)
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(int(round(left)))
        bar.setTextVisible(False)
        bar.setFixedHeight(6)
        colour = studio_widgets.quota_semantic_color(used)
        bar.setStyleSheet("QProgressBar{background:rgba(255,255,255,0.08); border:none; border-radius:3px;}"
                          f"QProgressBar::chunk{{background:{colour}; border-radius:3px;}}")
        line.addWidget(bar, 1)
        ahead = (usage._reset_seconds(reset) or 0) > 0 if reset else False
        text = tr('باقي %{0:.0f}', left)
        if ahead:
            text = tr('باقي %{0:.0f}، يتجدد {1}', left, studio_widgets.humanize_reset_ar(reset))
        value = QLabel(text)
        value.setStyleSheet(f"color:{INK}; font-size:12px;")
        value.setFixedWidth(205)                      # every bar the same length, whatever the text
        line.addWidget(value)
        return line

    # -- actions -- #
    def _fail(self, title: str, exc: BaseException) -> None:
        if isinstance(exc, ga.GptError):
            _ui().warn(self, title, str(exc))
        else:
            _ui().fail(self, title, str(exc))

    def _on_open(self, key: str) -> None:
        try:
            _open_account(key)
        except Exception as exc:  # noqa: BLE001
            self._fail(tr('تعذر فتح ChatGPT'), exc)
            return
        QTimer.singleShot(2500, lambda: self.refresh(fetch=False))

    def _on_add(self) -> None:
        name, ok = glass.get_text(self, tr('إضافة حساب ChatGPT'),
                                  tr('اسم للحساب، مثل Work. بعدها تنفتح نافذة ChatGPT جديدة تسجّل دخوله فيها '
                                     '(اختر «Use another account» إن ظهر لك حساب آخر):'))
        name = (name or "").strip()
        if not ok or not name:
            return
        try:
            ga.create_account(name)
            _open_account(name)
        except Exception as exc:  # noqa: BLE001
            self._fail(tr('تعذرت إضافة الحساب'), exc)
            self.refresh(fetch=False)
            return
        self.note.setText(tr('انفتحت نافذة ChatGPT للحساب الجديد: سجّل دخوله فيها، ويظهر استهلاكه هنا بعدها.'))
        self.refresh(fetch=False)
        QTimer.singleShot(60_000, lambda: self.refresh(fetch=True))

    def _on_more(self, key: str) -> None:
        from PySide6.QtGui import QAction, QCursor

        acc = next((a for a in self._accounts if a.key == key), None)
        if acc is None:
            return
        m = glass.GlassMenu(self)
        m.header(acc.name, self._state(acc)[0], CHAMPAGNE)

        def add(text: str, icon: str, slot, art: str = "", colour: str = "#E9DFD2") -> None:
            act = QAction((glass.menu_icon(art) if art else None) or svg_icons.svg_icon(icon, colour, 14), text, m)
            act.triggered.connect(slot)
            m.addAction(act)

        add(tr('نقل محادثات من هذا الحساب…'), "relay", lambda: self._open_move(key), art="relay")
        if acc.running:
            add(tr('إغلاق النافذة'), "close", lambda: self._on_close(key), art="power")
        m.addSeparator()
        add(tr('تغيير الاسم…'), "tag", lambda: self._on_rename(key), art="tag")
        add(tr('فتح مجلد البيانات'), "folder", lambda: self._on_folder(key), art="folder")
        if not acc.is_main:
            m.addSeparator()
            add(tr('حذف الحساب…'), "trash", lambda: self._on_delete(key), art="trash", colour="#FF8A78")
        _run(m, QCursor.pos())

    def _on_close(self, key: str) -> None:
        bridge = self._bridge

        def run() -> None:
            try:
                ok = ga.close_account(key)
            except Exception:  # noqa: BLE001
                ok = False
            bridge.closed.emit(key, ok)

        threading.Thread(target=run, daemon=True).start()

    def _on_closed(self, key: str, ok: bool) -> None:
        if not ok:
            _ui().warn(self, tr('لم تُغلق النافذة'), tr('أغلق نافذة {0} بنفسك من زر الإغلاق فيها.', ga.display_name(key)))
        self.refresh(fetch=False)

    def _on_rename(self, key: str) -> None:
        name, ok = glass.get_text(self, tr('اسم الحساب'),
                                  tr('الاسم الذي يظهر هنا (اتركه فارغاً للرجوع للاسم الأصلي):'), text=ga.get_alias(key))
        if ok:
            ga.set_alias(key, name)
            self.refresh(fetch=False)

    def _on_folder(self, key: str) -> None:
        target = ga.home_of(key) if key == ga.MAIN_KEY else ga.profiles_root() / key
        try:
            os.startfile(str(target))       # noqa: S606 - the account's own folder, in Explorer
        except OSError as exc:
            self._fail(tr('تعذر فتح المجلد'), exc)

    def _on_delete(self, key: str) -> None:
        name = ga.display_name(key)
        text = tr('يُنقل مجلد الحساب إلى سلة المحذوفات، وتقدر ترجعه منها. محادثاته المحفوظة على هذا الجهاز تذهب معه، '
                  'وحسابك على ChatGPT نفسه لا يتأثر.')
        if _ui().ask(self, tr('حذف الحساب {0}؟', name), text, action=tr('حذف الحساب'), danger=True) \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            if ga.running().get(key) and not ga.close_account(key):
                raise ga.GptError(tr('أغلق نافذة هذا الحساب أولاً.'))
            ga.delete_account(key)
        except Exception as exc:  # noqa: BLE001
            self._fail(tr('تعذر حذف الحساب'), exc)
        self.refresh(fetch=False)

    def _open_move(self, source: str | None = None) -> None:
        self._timer.stop()
        try:
            motion_fx.run_dialog(GptMoveDialog(self, source_key=source))
        finally:
            if isValid(self) and self.isVisible():
                self._timer.start()
                self.refresh(fetch=False)


# --- moving chats and projects ------------------------------------------------------ #
def _last_active(ts: float, folder: str) -> str:
    day = time.strftime("%Y-%m-%d", time.localtime(ts)) if ts > 0 else ""
    if day == time.strftime("%Y-%m-%d"):
        return tr('آخر نشاط اليوم في {0}', folder)
    if day == time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400)):
        return tr('آخر نشاط أمس في {0}', folder)
    return tr('آخر نشاط {1} في {0}', folder, day)


class GptMoveDialog(motion_fx.FxDialog, QDialog):
    """Copy chats and projects from one ChatGPT account to another."""
    GLASS_ICON = "relay"

    def __init__(self, parent: QWidget | None = None, source_key: str | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr('نقل المحادثات والمشاريع'))
        self.setMinimumSize(640, 600)
        self.setLayoutDirection(i18n.qt_direction())
        self._worker: _Worker | None = None
        self._projects: list[gm.GptProject] = []
        self._threads: list[gm.GptThread] = []
        self._pending: tuple | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)
        lay.addWidget(_title(tr('انقل محادثات ChatGPT ومشاريعه من حساب إلى آخر')))

        pick = QHBoxLayout()
        pick.addWidget(QLabel(tr('من:')))
        self.source = QComboBox()
        pick.addWidget(self.source, 1)
        pick.addSpacing(10)
        pick.addWidget(QLabel(tr('إلى:')))
        self.target = QComboBox()
        pick.addWidget(self.target, 1)
        lay.addLayout(pick)

        find = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr('ابحث في العناوين والمجلدات…'))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self._fill_list())
        find.addWidget(self.search, 1)
        self.archived = QCheckBox(tr('المؤرشفة أيضاً'))
        self.archived.toggled.connect(lambda _on: self._load())
        find.addWidget(self.archived)
        lay.addLayout(find)

        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.itemChanged.connect(lambda _item: self._update_go())
        glass.empty_hint(self.list, tr('لا محادثات في هذا الحساب بعد.'))
        lay.addWidget(self.list, 1)

        self.note = _muted(tr('تبقى المحادثات في الحساب الأصلي أيضاً. إن كانت نافذة الحساب الهدف مفتوحة تُغلق '
                              'لحظة النقل وتنفتح بعده، لأن ChatGPT يقرأ محادثاته عند فتحه.'))
        lay.addWidget(self.note)

        bottom = QHBoxLayout()
        self.undo_btn = _button(tr('تراجع عن آخر نقل'))
        self.undo_btn.clicked.connect(self._on_undo)
        bottom.addWidget(self.undo_btn)
        bottom.addStretch(1)
        close = _button(tr('إغلاق'))
        close.clicked.connect(self.reject)
        self.go = _button(tr('نقل'), primary=True)
        self.go.clicked.connect(self._on_move)
        bottom.addWidget(close)
        bottom.addWidget(self.go)
        lay.addLayout(bottom)

        self._accounts = ga.list_accounts()
        for acc in self._accounts:
            self.source.addItem(acc.name, acc.key)
        index = self.source.findData(source_key) if source_key else -1
        self.source.setCurrentIndex(index if index >= 0 else 0)
        self.source.currentIndexChanged.connect(lambda _i: (self._fill_targets(), self._load()))
        self.target.currentIndexChanged.connect(lambda _i: self._update_go())
        self._fill_targets()
        self._load()
        self._update_undo()

    # -- data -- #
    def _fill_targets(self) -> None:
        src = self.source.currentData()
        keep = self.target.currentData()
        self.target.blockSignals(True)
        self.target.clear()
        for acc in self._accounts:
            if acc.is_main or acc.key == src:
                continue                                   # Main is only read; never a target
            self.target.addItem(acc.name, acc.key)
        index = self.target.findData(keep)
        self.target.setCurrentIndex(index if index >= 0 else 0)
        self.target.blockSignals(False)
        if self.target.count() == 0:
            self.target.addItem(tr('أضف حساب ChatGPT أولاً'), None)
        self._update_go()

    def _load(self) -> None:
        src = self.source.currentData()
        try:
            self._projects = gm.list_projects(src) if src else []
            self._threads = gm.list_threads(src, archived=self.archived.isChecked()) if src else []
        except Exception as exc:  # noqa: BLE001 - a database ChatGPT is busy with: say so, keep the window
            self._projects, self._threads = [], []
            self.note.setText(tr('تعذرت قراءة محادثات هذا الحساب: {0}', exc))
        self._fill_list()

    def _checked(self) -> tuple[set[str], set[str]]:
        threads, projects = set(), set()
        for i in range(self.list.count()):
            item = self.list.item(i)
            data = item.data(Qt.ItemDataRole.UserRole)
            if not data or item.checkState() != Qt.CheckState.Checked:
                continue
            kind, ident = data
            (projects if kind == "project" else threads).add(ident)
        return threads, projects

    def _fill_list(self) -> None:
        threads, projects = self._checked()
        needle = self.search.text().strip().casefold()
        names = {p.id: p.name for p in self._projects}
        self.list.blockSignals(True)
        self.list.clear()

        def header(text: str) -> None:
            item = QListWidgetItem(text)
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            item.setForeground(QColor(CHAMPAGNE))
            font = item.font()
            font.setBold(True)
            item.setFont(font)
            self.list.addItem(item)

        def entry(kind: str, ident: str, text: str, tip: str, checked: bool) -> None:
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, (kind, ident))
            item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            item.setToolTip(tip)
            self.list.addItem(item)

        shown_projects = [p for p in self._projects
                          if not needle or needle in p.name.casefold() or any(needle in r.casefold() for r in p.roots)]
        if shown_projects:
            header(tr('المشاريع (كل مشروع مع محادثاته)'))
            for p in shown_projects:
                text = _elide(p.name, 60) + "\n" + tr('محادثاته: {0}', p.chats)
                tip = "\n".join(p.roots)
                if p.online:
                    tip += "\n" + tr('مرتبط بمشروع على chatgpt.com في الحساب الأصلي: ينتقل المشروع بمجلداته وإعداداته، '
                                     'ويبقى ارتباطه الإلكتروني للحساب الأصلي.')
                entry("project", p.id, text, tip, p.id in projects)
        shown_threads = [t for t in self._threads
                         if not needle or needle in t.title.casefold() or needle in t.cwd.casefold()]
        if shown_threads:
            header(tr('المحادثات'))
            for t in shown_threads:
                folder = names.get(t.project_id) or os.path.basename(t.cwd.rstrip("\\/")) or t.cwd
                second = _last_active(t.updated_at, _elide(folder, 40))
                if t.archived:
                    second += "  " + tr('(مؤرشفة)')
                text = _elide(t.title or tr('محادثة بلا عنوان'), 90) + "\n" + second
                tip = t.cwd + ("\n" + tr('معها محادثات مساعدة بدأتها: {0}', len(t.children)) if t.children else "")
                entry("thread", t.id, text, tip, t.id in threads)
        self.list.blockSignals(False)
        self._update_go()

    def _count(self) -> int:
        """Chats a move takes: the ticked ones plus every chat of the ticked projects (an empty project
        counts as one thing to move)."""
        threads, projects = self._checked()
        outside = {t.id for t in self._threads if t.id in threads and t.project_id not in projects}
        return len(outside) + sum(max(1, p.chats) for p in self._projects if p.id in projects)

    def _update_go(self) -> None:
        if not hasattr(self, "go"):
            return
        n = self._count()
        ready = n > 0 and self.target.currentData() is not None and self._worker is None
        self.go.setEnabled(ready)
        self.go.setText(tr('نقل ({0})', n) if n else tr('نقل'))

    def _update_undo(self) -> None:
        last = gm.last_undoable()
        self.undo_btn.setEnabled(last is not None and self._worker is None)
        if last is not None:
            self.undo_btn.setToolTip(tr('آخر نقل: إلى {0}، {1}', ga.display_name(last["dst"]),
                                        time.strftime("%Y-%m-%d %H:%M", time.localtime(last.get("at", 0)))))

    # -- running a move or an undo -- #
    def _close_first(self, dst: str, why: str) -> bool | None:
        """None: cancelled. True: the target's window is open and will be closed, then opened again."""
        if not ga.running().get(dst):
            return False
        answer = _ui().ask(self, tr('نافذة {0} مفتوحة', ga.display_name(dst)), why, action=tr('أغلق وتابع'))
        return True if answer == QMessageBox.StandardButton.Yes else None

    def _start(self, job, on_done) -> None:
        self._worker = _Worker()
        self._worker.done.connect(on_done)
        self._worker.failed.connect(self._on_failed)
        self.go.setEnabled(False)
        self.undo_btn.setEnabled(False)
        self.go.setText(tr('جارٍ النقل…'))
        self._worker.start(job)

    @staticmethod
    def _with_target_closed(dst: str, reopen: bool, work):
        if reopen and not ga.close_account(dst):
            raise ga.GptError(tr('لم تُغلق نافذة {0}. أغلقها بنفسك ثم جرّب مرة ثانية.', ga.display_name(dst)))
        try:
            return work()
        finally:
            if reopen:
                try:
                    ga.open_account(dst)
                except Exception:  # noqa: BLE001 - the move is done; the window can be opened by hand
                    pass

    def _on_move(self) -> None:
        src, dst = self.source.currentData(), self.target.currentData()
        threads, projects = self._checked()
        if not src or not dst or not (threads or projects):
            return
        reopen = self._close_first(dst, tr('يقرأ ChatGPT محادثاته عند فتحه، فتُغلق نافذة هذا الحساب أثناء النقل ثم '
                                           'تنفتح من جديد. تأكد أن ما فيها من رد جارٍ قد انتهى.'))
        if reopen is None:
            return
        self._pending = (src, dst, reopen)
        self._start(lambda _progress: self._with_target_closed(
            dst, reopen, lambda: gm.move(src, dst, sorted(threads), sorted(projects))), self._on_moved)

    def _on_moved(self, result: object) -> None:
        self._worker = None
        src, dst, reopen = self._pending or ("", "", False)
        name = ga.display_name(dst)
        lines = [tr('المحادثات المنقولة: {0}', len(result.copied))]
        if result.projects:
            lines.append(tr('المشاريع المضافة: {0}', len(result.projects)))
        if result.already:
            lines.append(tr('موجودة في الهدف من قبل: {0}', len(result.already)))
        if result.went_on:
            lines.append(tr('بقيت لأنك أكملت فيها بعد النقل: {0}', len(result.went_on)))
        if result.missing:
            lines.append(tr('لم يُعثر على ملفها فلم تُنقل: {0}', len(result.missing)))
        if reopen:
            _ui().notify(self, tr('تم النقل إلى {0}', name), "\n".join(lines))
        else:
            lines.append(tr('تجدها في قائمة المحادثات عند فتح الحساب.'))
            if _ui().ask(self, tr('تم النقل إلى {0}', name), "\n".join(lines), action=tr('افتح الحساب')) \
                    == QMessageBox.StandardButton.Yes:
                try:
                    _open_account(dst)
                except Exception as exc:  # noqa: BLE001
                    _ui().warn(self, tr('تعذر فتح ChatGPT'), str(exc))
        self._fill_list()
        self._update_undo()

    def _on_undo(self) -> None:
        last = gm.last_undoable()
        if last is None:
            return
        dst = last["dst"]
        name = ga.display_name(dst)
        if _ui().ask(self, tr('التراجع عن آخر نقل إلى {0}؟', name),
                     tr('تُشال من الحساب الهدف المحادثات والمشاريع التي أضافها النقل. أي محادثة أكملت فيها بعد النقل '
                        'تبقى كما هي.'), action=tr('تراجع')) != QMessageBox.StandardButton.Yes:
            return
        reopen = self._close_first(dst, tr('يقرأ ChatGPT محادثاته عند فتحه، فتُغلق نافذة هذا الحساب أثناء التراجع ثم '
                                           'تنفتح من جديد. تأكد أن ما فيها من رد جارٍ قد انتهى.'))
        if reopen is None:
            return
        self._pending = ("", dst, reopen)
        self._start(lambda _progress: self._with_target_closed(dst, reopen, lambda: gm.undo(last)), self._on_undone)

    def _on_undone(self, result: object) -> None:
        self._worker = None
        removed, kept = result
        text = tr('أُزيلت من الحساب الهدف: {0}', removed)
        if kept:
            text += "\n" + tr('بقيت لأنك أكملت فيها بعد النقل: {0}', len(kept))
        _ui().notify(self, tr('تم التراجع'), text)
        self._update_undo()
        self._update_go()

    def _on_failed(self, message: str) -> None:
        self._worker = None
        self._update_go()
        self._update_undo()
        _ui().warn(self, tr('لم يتم النقل'), message)
