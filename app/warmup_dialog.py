# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Scheduled warm-up settings (logic in warmup.py).

    WarmupDialog   fixed times or auto mode (after every 5-hour window); accounts (one shared time
                   or a time each), 12/24-hour clock, when each window renews or each account sends
                   next, days, wake, message preview, Test now, Save, last results

Opened from the tools menu; see docs/WARMUP_INTEGRATION.md for the hooks.
"""
from __future__ import annotations

import threading
from datetime import datetime

from PySide6.QtCore import QLocale, QObject, QSize, QTime, Qt, Signal
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

import glass
import i18n
import motion_fx
import warmup
from i18n import tr

INK, MUTED, CHAMPAGNE = "#F6EEDF", "#8F877D", "#D8B98A"
OK_COL, DANGER_COL = "#52DB43", "#F44E38"


def day_names() -> list[str]:
    return [tr('الإثنين'), tr('الثلاثاء'), tr('الأربعاء'), tr('الخميس'), tr('الجمعة'), tr('السبت'), tr('الأحد')]


def code_text(code: str) -> str:
    return {
        warmup.OK: tr('تم'),
        warmup.SIGNED_OUT: tr('غير مسجّل الدخول'),
        warmup.EXPIRED: tr('انتهى تسجيل الدخول — افتح الحساب مرة'),
        warmup.NO_CLI: tr('لم يُعثر على Claude Code CLI'),
        warmup.TIMEOUT: tr('انتهت المهلة'),
        warmup.FAILED: tr('فشل'),
        warmup.SKIPPED: tr('تخطّي'),
        warmup.LIMITED: tr('بلغ حد الاستخدام'),
        warmup.DENIED: tr('مؤسسة الحساب أوقفت Claude Code لاشتراكه'),
    }.get(code, tr('فشل'))


def system_uses_12h() -> bool:
    return "a" in QLocale.system().timeFormat(QLocale.FormatType.ShortFormat).lower()


def clock_locale() -> QLocale:
    """ص / م in Arabic with Latin digits (as the rest of the app), AM / PM otherwise."""
    if i18n.current() == "ar":
        return QLocale(QLocale.Language.Arabic, QLocale.Country.Morocco)
    return QLocale(QLocale.Language.English, QLocale.Country.UnitedStates)


def _button(text: str, *, primary: bool = False) -> QPushButton:
    btn = QPushButton(text)
    if primary:
        btn.setObjectName("PrimaryBtn")
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


def _muted(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    lbl.setStyleSheet(f"color:{MUTED}; font-size:12px;")
    return lbl


def _style_chips(buttons) -> None:
    """Toggle chips, like the account chips in Work modes."""
    for btn in buttons:
        on = btn.isChecked()
        btn.setStyleSheet(
            "border-image:none; min-width:0; padding:6px 10px; border-radius:14px; font-size:12px; font-weight:700;"
            f"color:{'#F7E6CB' if on else MUTED};"
            f"background:{'rgba(216,184,138,0.16)' if on else 'rgba(255,255,255,0.03)'};"
            f"border:1px solid {'rgba(216,184,138,0.70)' if on else 'rgba(255,242,224,0.12)'};")


def _title(text: str, size: int = 15) -> QLabel:
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    lbl.setStyleSheet(f"color:{INK}; font-size:{size}px; font-weight:700;")
    return lbl


class _Worker(QObject):
    done = Signal(object)
    failed = Signal(str)

    def start(self, fn) -> None:
        def run() -> None:
            try:
                self.done.emit(fn())
            except Exception as exc:          # shown to the user, never raised in a thread
                self.failed.emit(warmup.scrub(exc, 300))

        threading.Thread(target=run, daemon=True).start()


class _AccountRow(QWidget):
    """One account: tick, icon, name, its own time (per-account mode) and when its window renews."""

    def __init__(self, snap, icon: QIcon, chosen: bool, time_edit: QTimeEdit):
        super().__init__()
        self.snap = snap
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 2, 8, 2)
        row.setSpacing(8)
        self.check = QCheckBox()
        self.check.setChecked(chosen)
        row.addWidget(self.check)
        mark = QLabel()
        if not icon.isNull():
            mark.setPixmap(icon.pixmap(18, 18))
        row.addWidget(mark)
        name = QLabel(snap.display_name)
        name.setStyleSheet(f"color:{INK}; font-size:13px;")
        row.addWidget(name)
        if snap.is_main:
            note = _muted(tr('الرئيسي: لا يُضمّن إلا إذا اخترته'))
            note.setWordWrap(False)
            row.addWidget(note)
        row.addStretch(1)
        self.renew = QLabel("")
        self.renew.setStyleSheet(f"color:{MUTED}; font-size:12px;")
        row.addWidget(self.renew)
        self.time = time_edit
        self.time.setMinimumHeight(30)
        row.addWidget(self.time)
        mark.mousePressEvent = name.mousePressEvent = lambda _e: self.check.toggle() if self.check.isEnabled() else None


class WarmupDialog(motion_fx.FxDialog, QDialog):
    """Pick accounts, time and days; save registers the Windows scheduled task."""
    GLASS_ICON = "warmup"

    def __init__(self, snapshots, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr('التسخين المجدول'))
        self.setMinimumSize(620, 460)
        self.setLayoutDirection(i18n.qt_direction())
        self._snaps = list(snapshots)
        self._workers: list[_Worker] = []
        settings = warmup.load_settings()
        self._auto_state = warmup.auto_state()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)
        body = QWidget()                                 # scrolls on a small screen; the buttons stay below
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(10)
        head = _title(tr('ابدأ نافذة الخمس ساعات مبكراً'))
        head.setToolTip(tr('في الوقت المحدد يرسل كل حساب مختار رسالة قصيرة جداً، فتبدأ نافذة الخمس ساعات وأنت نائم وتتجدد أبكر حين تبدأ العمل.'))
        body_lay.addWidget(head)

        kind_row = QHBoxLayout()
        kind_row.setSpacing(6)
        self.kind_buttons: dict[str, QPushButton] = {}
        for kind, text in (("schedule", tr('مواعيد ثابتة')), ("auto", tr('تلقائي بعد كل خمس ساعات'))):
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setAutoExclusive(True)
            btn.setChecked(settings["mode"] == kind)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.toggled.connect(self._sync_kind)
            kind_row.addWidget(btn)
            self.kind_buttons[kind] = btn
        kind_row.addStretch(1)
        body_lay.addLayout(kind_row)

        self.enabled = QCheckBox(tr('تشغيل التسخين المجدول'))
        self.enabled.setChecked(settings["enabled"])
        body_lay.addWidget(self.enabled)
        self.auto_note = _muted(tr('بعد دقيقة من انتهاء نافذة الخمس ساعات في أي حساب مختار، إن لم تكتب فيه بنفسك، '
                                   'يرسل الحساب الرسالة فتبدأ نافذة جديدة فوراً. يعمل ما دام البرنامج مفتوحاً '
                                   '(ولو مصغّراً بجانب الساعة)، ويلحق بما فاته حين يعود الكمبيوتر من السكون.'))
        body_lay.addWidget(self.auto_note)

        clock = settings["clock"]
        self._h12 = system_uses_12h() if clock == "auto" else clock == "12"
        self._clock_touched = False
        self._time_edits: list[QTimeEdit] = []
        self.time_box = QWidget()
        time_row = QHBoxLayout(self.time_box)
        time_row.setContentsMargins(0, 0, 0, 0)
        self.time_label = QLabel(tr('الوقت:'))
        time_row.addWidget(self.time_label)
        self.time = self._time_edit(settings["time"])
        time_row.addWidget(self.time)
        self.clock_btn = _button("")
        self.clock_btn.setToolTip(tr('طريقة عرض الوقت'))
        self.clock_btn.setFixedWidth(64)
        self.clock_btn.clicked.connect(self._toggle_clock)
        time_row.addWidget(self.clock_btn)
        self.renew_label = QLabel("")
        self.renew_label.setStyleSheet(f"color:{CHAMPAGNE}; font-size:12px;")
        time_row.addWidget(self.renew_label)
        time_row.addStretch(1)
        body_lay.addWidget(self.time_box)

        self.days_box = QWidget()
        days_row = QHBoxLayout(self.days_box)
        days_row.setContentsMargins(0, 0, 0, 0)
        days_row.setSpacing(4)
        self.day_buttons: list[QPushButton] = []
        for code, name in zip(warmup.DAYS, day_names()):
            btn = QPushButton(name)
            btn.setCheckable(True)
            btn.setChecked(code in settings["days"])
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setProperty("day", code)
            btn.toggled.connect(self._style_days)
            days_row.addWidget(btn)
            self.day_buttons.append(btn)
        body_lay.addWidget(self.days_box)
        self._style_days()

        self.wake = QCheckBox(tr('أيقظ الكمبيوتر من السكون للتشغيل'))
        self.wake.setChecked(settings["wake"])
        body_lay.addWidget(self.wake)

        acc_row = QHBoxLayout()
        acc_row.addWidget(QLabel(tr('الحسابات:')))
        acc_row.addStretch(1)
        self.per_account = QCheckBox(tr('وقت مختلف لكل حساب'))
        self.per_account.setChecked(settings["per_account"])
        self.per_account.toggled.connect(self._sync_mode)
        acc_row.addWidget(self.per_account)
        self.spread = _button(tr('وزّع الأوقات'))
        self.spread.setToolTip(tr('يبدأ من الوقت أعلاه ويضع ساعة بين كل حساب والذي يليه، فيتجدد حد كل حساب في وقت مختلف.'))
        self.spread.clicked.connect(self._on_spread)
        acc_row.addWidget(self.spread)
        body_lay.addLayout(acc_row)
        self.all_isolated = QCheckBox(tr('كل الحسابات المعزولة (ومنها ما يُضاف لاحقاً)'))
        self.all_isolated.setChecked(warmup.ALL in settings["accounts"])
        self.all_isolated.toggled.connect(self._sync_all)
        body_lay.addWidget(self.all_isolated)
        self.accounts = QListWidget()
        self.accounts.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.accounts.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.rows: list[_AccountRow] = []
        for snap in self._snaps:
            chosen = snap.key in settings["accounts"] or (warmup.ALL in settings["accounts"] and not snap.is_main)
            row = _AccountRow(snap, self._icon(snap), chosen,
                              self._time_edit(settings["times"].get(snap.key) or settings["time"]))
            row.check.toggled.connect(self._update_times)
            item = QListWidgetItem()
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            item.setSizeHint(QSize(0, row.sizeHint().height() + 10))
            self.accounts.addItem(item)
            self.accounts.setItemWidget(item, row)
            self.rows.append(row)
        rows = min(max(len(self._snaps), 2), 5)          # up to five accounts without scrolling
        row_h = self.accounts.sizeHintForRow(0) if self.accounts.count() else 44
        self.accounts.setFixedHeight(rows * (row_h + self.accounts.spacing()) + 2 * self.accounts.frameWidth() + 10)
        body_lay.addWidget(self.accounts)
        self._sync_all(self.all_isolated.isChecked())

        msg_row = QHBoxLayout()
        msg_row.addWidget(QLabel(tr('الرسالة:')))
        self.message = QLineEdit(settings["message"])
        self.message.setMaxLength(40)
        self.message.textChanged.connect(self._update_preview)
        msg_row.addWidget(self.message, 1)
        body_lay.addLayout(msg_row)
        self._model = settings["model"]
        self.preview = _muted("")
        body_lay.addWidget(self.preview)
        self._update_preview()

        self.next_label = QLabel("")
        self.next_label.setStyleSheet(f"color:{CHAMPAGNE}; font-size:12px;")
        body_lay.addWidget(self.next_label)

        body_lay.addWidget(QLabel(tr('آخر تشغيل:')))
        self.table = QTableWidget(0, 3)
        glass.empty_hint(self.table, tr('يظهر هنا كل تشغيل للتسخين.'))
        self.table.setHorizontalHeaderLabels([tr('الحساب'), tr('النتيجة'), tr('الوقت')])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumHeight(150)
        body_lay.addWidget(self.table, 1)
        self.status = _muted("")
        body_lay.addWidget(self.status)

        lay.addWidget(glass.FitScroll(body), 1)

        bottom = QHBoxLayout()
        self.test = _button(tr('جرّب الآن'))
        self.test.clicked.connect(self._on_test)
        bottom.addWidget(self.test)
        bottom.addStretch(1)
        close = _button(tr('إغلاق'))
        close.clicked.connect(self.reject)
        self.save = _button(tr('حفظ'), primary=True)
        self.save.clicked.connect(self._on_save)
        bottom.addWidget(close)
        bottom.addWidget(self.save)
        lay.addLayout(bottom)

        self._fill_results(warmup.last_run())
        self._apply_clock()
        self._sync_kind()
        self._update_next(settings)

    # --- view --- #
    @staticmethod
    def _icon(snap):
        try:
            import studio_ui

            return studio_ui._account_icon(snap, 16)
        except Exception:
            return QIcon()

    def _style_days(self, *_args) -> None:
        _style_chips(self.day_buttons)

    def _kind(self) -> str:
        return "auto" if self.kind_buttons["auto"].isChecked() else "schedule"

    def _sync_kind(self, *_args) -> None:
        """Fixed times or auto mode: show only what the chosen one uses."""
        _style_chips(self.kind_buttons.values())
        if not hasattr(self, "rows"):
            return
        auto = self._kind() == "auto"
        self.enabled.setText(tr('تشغيل التسخين التلقائي') if auto else tr('تشغيل التسخين المجدول'))
        for widget in (self.time_box, self.days_box, self.wake, self.per_account):
            widget.setVisible(not auto)
        self.auto_note.setVisible(auto)
        self._sync_mode(self.per_account.isChecked())

    def _sync_all(self, on: bool) -> None:
        for row in self.rows:
            if row.snap.is_main:
                continue                      # the main account is never part of "all"
            if on:
                row.check.setChecked(True)
            row.check.setEnabled(not on)

    # --- times --- #
    def _time_edit(self, hhmm: str) -> QTimeEdit:
        edit = QTimeEdit()
        # direction before the format: in an Arabic window Qt would otherwise show 05:00 as 00:05
        edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        edit.setLocale(clock_locale())
        h, m = warmup.parse_time(hhmm)
        edit.setTime(QTime(h, m))
        edit.timeChanged.connect(self._update_times)
        self._time_edits.append(edit)
        return edit

    def _fmt(self, hhmm: str) -> str:
        # no isolate around it: "8:30 \u0635" sits in an Arabic line in order by itself (the isolate showed
        # "\u0635 8:30"), and an isolate is a letter the UI font lacks: drawing it makes Qt open every font
        h, m = warmup.parse_time(hhmm)
        return clock_locale().toString(QTime(h, m), "h:mm AP" if self._h12 else "HH:mm")

    @staticmethod
    def _hhmm(edit: QTimeEdit) -> str:
        t = edit.time()
        return f"{t.hour():02d}:{t.minute():02d}"

    def _apply_clock(self) -> None:
        fmt = "h:mm AP" if self._h12 else "HH:mm"
        for edit in self._time_edits:
            edit.setDisplayFormat(fmt)
            edit.setMinimumWidth(96 if self._h12 else 72)
        self.clock_btn.setText("12h" if self._h12 else "24h")
        self._update_times()

    def _toggle_clock(self) -> None:
        self._h12 = not self._h12
        self._clock_touched = True
        self._apply_clock()
        self._fill_results(warmup.last_run())

    def _sync_mode(self, per_account: bool) -> None:
        shown = per_account and self._kind() == "schedule"
        self.spread.setVisible(shown)
        self.time_label.setText(tr('الوقت الافتراضي:') if per_account else tr('الوقت:'))
        for row in self.rows:
            row.time.setVisible(shown)
        self._update_times()

    def _when(self, at: datetime, now: datetime) -> str:
        """An auto send time: 'now', a clock time today, else with its date."""
        if at <= now:
            return tr('الآن')
        day = "" if at.date() == now.date() else at.strftime("%m/%d") + " "
        return day + self._fmt(at.strftime("%H:%M"))

    def _update_times(self, *_args) -> None:
        if not hasattr(self, "rows"):
            return
        if self._kind() == "auto":                  # each chosen account: when it sends next
            now = datetime.now()
            for row in self.rows:
                on = row.check.isChecked()
                at = warmup.auto_next(row.snap, self._auto_state.get(row.snap.key), now)
                row.renew.setText(tr('التالي: {0}', self._when(at, now)) if on else "")
            return
        shared = self._hhmm(self.time)
        per = self.per_account.isChecked()
        self.renew_label.setText("" if per else tr('تبدأ النافذة {0} وتتجدد {1}', self._fmt(shared),
                                                     self._fmt(warmup.renews_at(shared))))
        for row in self.rows:
            on = row.check.isChecked()
            row.time.setEnabled(on)
            start = self._hhmm(row.time) if per else shared
            row.renew.setText(tr('تتجدد {0}', self._fmt(warmup.renews_at(start))) if on and per else "")

    def _on_spread(self) -> None:
        chosen = [row for row in self.rows if row.check.isChecked()]
        for row, hhmm in zip(chosen, warmup.spread_times(self._hhmm(self.time), len(chosen))):
            h, m = warmup.parse_time(hhmm)
            row.time.setTime(QTime(h, m))

    def _update_preview(self, *_args) -> None:
        msg = self.message.text().strip() or warmup.DEFAULT_MESSAGE
        self.preview.setText(tr('سيُرسَل: «{0}» مع طلب الرد بـ «{1}» فقط، بأرخص نموذج ({2}) ودون أدوات.',
                                msg, warmup.reply_text(msg), self._model))

    def _update_next(self, settings: dict) -> None:
        if settings.get("mode") == "auto":
            plan = warmup.auto_schedule(self._snaps, settings=settings) if settings["enabled"] else []
            if not plan:
                self.next_label.setText(tr('التسخين التلقائي متوقف'))
                return
            snap, at = plan[0]
            self.next_label.setText(tr('التشغيل القادم: {0}', f"{self._when(at, datetime.now())} — {snap.display_name}"))
            return
        nxt = warmup.next_due(settings=settings)
        if nxt is None:
            self.next_label.setText(tr('التسخين المجدول متوقف'))
        else:
            self.next_label.setText(tr('التشغيل القادم: {0}', nxt.strftime("%Y/%m/%d") + " " + self._fmt(nxt.strftime("%H:%M"))))

    def _fill_results(self, last: dict) -> None:
        results = last.get("results") if isinstance(last.get("results"), dict) else {}
        names = {s.key: s.display_name for s in self._snaps}
        self.table.setRowCount(0)
        for key, res in results.items():
            if not isinstance(res, dict):
                continue
            row = self.table.rowCount()
            self.table.insertRow(row)
            ok = bool(res.get("ok"))
            text = code_text(str(res.get("code", "")))
            if ok and res.get("reply"):
                text += f" — {res['reply']}"
            when = str(res.get("at", "")).replace("T", " ")[:16]
            if len(when) == 16:
                when = when[:10] + " " + self._fmt(when[11:])
            cells = [names.get(key, str(res.get("name", ""))), text, when]
            for col, value in enumerate(cells):
                cell = QTableWidgetItem(value)
                if col == 1:
                    cell.setForeground(QColor(OK_COL if ok else DANGER_COL))
                    cell.setToolTip(str(res.get("detail") or value))     # the CLI's own words, English
                self.table.setItem(row, col, cell)
        self.table.resizeColumnToContents(0)
        self.table.resizeColumnToContents(2)

    # --- reading the form --- #
    def chosen_accounts(self) -> list[str]:
        keys: list[str] = [warmup.ALL] if self.all_isolated.isChecked() else []
        for row in self.rows:
            if not row.check.isChecked():
                continue
            if self.all_isolated.isChecked() and not row.snap.is_main:
                continue
            keys.append(row.snap.key)
        return keys

    def form_settings(self) -> dict:
        settings = warmup.load_settings()
        t = self.time.time()
        settings.update(
            enabled=self.enabled.isChecked(),
            time=f"{t.hour():02d}:{t.minute():02d}",
            days=[b.property("day") for b in self.day_buttons if b.isChecked()],
            wake=self.wake.isChecked(),
            accounts=self.chosen_accounts(),
            message=self.message.text().strip() or warmup.DEFAULT_MESSAGE,
            per_account=self.per_account.isChecked(),
            times={row.snap.key: self._hhmm(row.time) for row in self.rows},
            mode=self._kind(),
        )
        if self._clock_touched:
            settings["clock"] = "12" if self._h12 else "24"
        return settings

    # --- actions --- #
    def _busy(self, on: bool, text: str = "") -> None:
        self.test.setEnabled(not on)
        self.save.setEnabled(not on)
        self.status.setText(text)

    def _run(self, fn, done) -> None:
        worker = _Worker()
        self._workers.append(worker)

        def finish(value) -> None:
            self._workers.remove(worker)
            self._busy(False)
            done(value)

        def failed(text: str) -> None:
            self._workers.remove(worker)
            self._busy(False, tr('خطأ: {0}', text))

        worker.done.connect(finish)
        worker.failed.connect(failed)
        worker.start(fn)

    def _on_test(self) -> None:
        import studio_ui

        settings = self.form_settings()
        try:
            targets = warmup.select_accounts(self._snaps, settings["accounts"])
        except ValueError as exc:
            studio_ui.warn(self, tr('التسخين المجدول'), str(exc))
            return
        if not targets:
            studio_ui.warn(self, tr('التسخين المجدول'), tr('اختر حساباً واحداً على الأقل.'))
            return
        names = "، ".join(s.display_name for s in targets)
        answer = studio_ui.ask(self, tr('جرّب الآن'),
                               tr('سيُرسل كل حساب من هذه الحسابات رسالة حقيقية الآن، فتبدأ نافذة الخمس ساعات فيه:\n{0}\n\nمتابعة؟', names))
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._busy(True, tr('جارٍ الإرسال… قد يستغرق دقيقة'))
        keys = [s.key for s in targets]
        message, model = settings["message"], settings["model"]
        self._run(lambda: warmup.warm_up(keys, message, model=model, snaps=self._snaps), self._after_send)

    def _after_send(self, _results=None) -> None:
        self._fill_results(warmup.last_run())
        self._auto_state = warmup.auto_state()
        self._update_times()

    def _on_save(self) -> None:
        import studio_ui

        settings = self.form_settings()
        if settings["enabled"] and settings["mode"] == "schedule" and not settings["days"]:
            studio_ui.warn(self, tr('التسخين المجدول'), tr('اختر يوماً واحداً على الأقل.'))
            return
        if settings["enabled"] and not settings["accounts"]:
            studio_ui.warn(self, tr('التسخين المجدول'), tr('اختر حساباً واحداً على الأقل.'))
            return
        self._busy(True, tr('جارٍ الحفظ…'))

        def saved(clean: dict) -> None:
            self._auto_state = warmup.auto_state()
            self._update_times()
            self._update_next(clean)
            if clean["mode"] == "auto":
                self.status.setText(tr('حُفظ: يعمل التسخين التلقائي ما دام البرنامج مفتوحاً') if clean["enabled"]
                                    else tr('حُفظ: التسخين متوقف'))
                return
            self.status.setText(tr('حُفظ وسُجّلت المهمة في مجدول Windows') if clean["enabled"]
                                else tr('حُفظ وأُزيلت المهمة المجدولة'))

        self._run(lambda: warmup.apply_schedule(settings), saved)
