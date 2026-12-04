"""Scheduled warm-up settings (logic in warmup.py).

    WarmupDialog   accounts, time, days, wake, message preview, Test now, Save, last results

Opened from the tools menu; see docs/WARMUP_INTEGRATION.md for the hooks.
"""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QTime, Qt, Signal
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
    }.get(code, tr('فشل'))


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


class WarmupDialog(motion_fx.FxDialog, QDialog):
    """Pick accounts, time and days; save registers the Windows scheduled task."""

    def __init__(self, snapshots, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr('التسخين المجدول'))
        self.setMinimumSize(620, 780)
        self.setLayoutDirection(i18n.qt_direction())
        self._snaps = list(snapshots)
        self._workers: list[_Worker] = []
        settings = warmup.load_settings()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)
        lay.addWidget(_title(tr('ابدأ نافذة الخمس ساعات مبكراً')))
        lay.addWidget(_muted(tr('في الوقت المحدد يرسل كل حساب مختار رسالة قصيرة جداً، فتبدأ نافذة الخمس ساعات وأنت نائم وتتجدد أبكر حين تبدأ العمل.')))

        self.enabled = QCheckBox(tr('تشغيل التسخين المجدول'))
        self.enabled.setChecked(settings["enabled"])
        lay.addWidget(self.enabled)

        time_row = QHBoxLayout()
        time_row.addWidget(QLabel(tr('الوقت:')))
        self.time = QTimeEdit()
        # direction before the format: in an Arabic window Qt would otherwise show 05:00 as 00:05
        self.time.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.time.setDisplayFormat("HH:mm")
        h, m = warmup.parse_time(settings["time"])
        self.time.setTime(QTime(h, m))
        self.time.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        time_row.addWidget(self.time)
        time_row.addStretch(1)
        lay.addLayout(time_row)

        days_row = QHBoxLayout()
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
        lay.addLayout(days_row)
        self._style_days()

        self.wake = QCheckBox(tr('أيقظ الكمبيوتر من السكون للتشغيل'))
        self.wake.setChecked(settings["wake"])
        lay.addWidget(self.wake)

        lay.addWidget(QLabel(tr('الحسابات:')))
        self.all_isolated = QCheckBox(tr('كل الحسابات المعزولة (ومنها ما يُضاف لاحقاً)'))
        self.all_isolated.setChecked(warmup.ALL in settings["accounts"])
        self.all_isolated.toggled.connect(self._sync_all)
        lay.addWidget(self.all_isolated)
        self.accounts = QListWidget()
        for snap in self._snaps:
            text = snap.display_name
            if snap.is_main:
                text += "  —  " + tr('الرئيسي: لا يُضمّن إلا إذا اخترته')
            item = QListWidgetItem(self._icon(snap), text)
            item.setData(Qt.ItemDataRole.UserRole, snap.key)
            item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            chosen = snap.key in settings["accounts"] or (warmup.ALL in settings["accounts"] and not snap.is_main)
            item.setCheckState(Qt.CheckState.Checked if chosen else Qt.CheckState.Unchecked)
            self.accounts.addItem(item)
        rows = min(max(len(self._snaps), 2), 5)          # up to five accounts without scrolling
        row_h = self.accounts.sizeHintForRow(0) if self.accounts.count() else 40
        self.accounts.setFixedHeight(rows * (row_h + self.accounts.spacing()) + 2 * self.accounts.frameWidth() + 10)
        lay.addWidget(self.accounts)
        self._sync_all(self.all_isolated.isChecked())

        msg_row = QHBoxLayout()
        msg_row.addWidget(QLabel(tr('الرسالة:')))
        self.message = QLineEdit(settings["message"])
        self.message.setMaxLength(40)
        self.message.textChanged.connect(self._update_preview)
        msg_row.addWidget(self.message, 1)
        lay.addLayout(msg_row)
        self._model = settings["model"]
        self.preview = _muted("")
        lay.addWidget(self.preview)
        self._update_preview()

        self.next_label = QLabel("")
        self.next_label.setStyleSheet(f"color:{CHAMPAGNE}; font-size:12px;")
        lay.addWidget(self.next_label)

        lay.addWidget(QLabel(tr('آخر تشغيل:')))
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([tr('الحساب'), tr('النتيجة'), tr('الوقت')])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumHeight(150)
        lay.addWidget(self.table, 1)
        self.status = _muted("")
        lay.addWidget(self.status)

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
        for btn in self.day_buttons:
            on = btn.isChecked()
            btn.setStyleSheet(
                f"padding:5px 8px; border-radius:8px; font-size:12px;"
                f"color:{'#1A1210' if on else MUTED}; background:{CHAMPAGNE if on else 'transparent'};"
                f"border:1px solid {CHAMPAGNE if on else 'rgba(244,230,210,0.15)'};")

    def _sync_all(self, on: bool) -> None:
        for i in range(self.accounts.count()):
            item = self.accounts.item(i)
            snap = self._snaps[i]
            if snap.is_main:
                continue                      # the main account is never part of "all"
            if on:
                item.setCheckState(Qt.CheckState.Checked)
            flags = Qt.ItemFlag.ItemIsUserCheckable | (Qt.ItemFlag.NoItemFlags if on else Qt.ItemFlag.ItemIsEnabled)
            item.setFlags(flags)

    def _update_preview(self, *_args) -> None:
        msg = self.message.text().strip() or warmup.DEFAULT_MESSAGE
        self.preview.setText(tr('سيُرسَل: «{0}» مع طلب الرد بـ «{0}» فقط، بأرخص نموذج ({1}) ودون أدوات.', msg, self._model))

    def _update_next(self, settings: dict) -> None:
        nxt = warmup.next_due(settings=settings)
        if nxt is None:
            self.next_label.setText(tr('التسخين المجدول متوقف'))
        else:
            self.next_label.setText(tr('التشغيل القادم: {0}', "⁦" + nxt.strftime("%Y-%m-%d %H:%M") + "⁩"))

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
        for i in range(self.accounts.count()):
            item = self.accounts.item(i)
            snap = self._snaps[i]
            if item.checkState() != Qt.CheckState.Checked:
                continue
            if self.all_isolated.isChecked() and not snap.is_main:
                continue
            keys.append(snap.key)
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
        )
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
        self._run(lambda: warmup.warm_up(keys, message, model=model, snaps=self._snaps),
                  lambda _results: self._fill_results(warmup.last_run()))

    def _on_save(self) -> None:
        import studio_ui

        settings = self.form_settings()
        if settings["enabled"] and not settings["days"]:
            studio_ui.warn(self, tr('التسخين المجدول'), tr('اختر يوماً واحداً على الأقل.'))
            return
        if settings["enabled"] and not settings["accounts"]:
            studio_ui.warn(self, tr('التسخين المجدول'), tr('اختر حساباً واحداً على الأقل.'))
            return
        self._busy(True, tr('جارٍ الحفظ…'))

        def saved(clean: dict) -> None:
            self._update_next(clean)
            self.status.setText(tr('حُفظ وسُجّلت المهمة في مجدول Windows') if clean["enabled"]
                                else tr('حُفظ وأُزيلت المهمة المجدولة'))

        self._run(lambda: warmup.apply_schedule(settings), saved)
