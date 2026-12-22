# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Tokens used per account in Claude Code, and the total for all accounts (logic in token_usage.py)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import glass
import i18n
import motion_fx
import studio_core
import token_usage as tu
from i18n import tr
from studio_extras import EMBER, INK, MUTED, _Worker, _button, _muted, _title


def _tile(label: str) -> tuple[QFrame, QLabel]:
    box = QFrame()
    box.setObjectName("GlassCard")
    lay = QVBoxLayout(box)
    lay.setContentsMargins(14, 10, 14, 10)
    lay.setSpacing(2)
    head = QLabel(label)
    head.setStyleSheet(f"color:{MUTED}; font-size:11.5px;")
    value = QLabel("—")
    value.setStyleSheet(f"color:{INK}; font-size:22px; font-weight:800;")
    lay.addWidget(head)
    lay.addWidget(value)
    return box, value


class TokenUsageDialog(motion_fx.FxDialog, QDialog):
    GLASS_ICON = "tokens"
    def __init__(self, snapshots=None, parent: QWidget | None = None):
        super().__init__(parent)
        self._snaps = snapshots
        self._report: dict | None = None
        self._period = "7d"
        self._cancel = False
        self._worker: _Worker | None = None
        self.setWindowTitle(tr('استهلاك التوكنز'))
        self.setMinimumSize(900, 600)
        self.setLayoutDirection(i18n.qt_direction())

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)
        head = _title(tr('كم توكن استهلك كل حساب في Claude Code'))
        head.setToolTip(tr('من سجلات جلسات Code على هذا الجهاز. المحادثات العادية خارج تبويب Code لا تحفظ أرقام التوكنز، فلا تُحسب هنا.'))
        lay.addWidget(head)

        periods = QHBoxLayout()
        periods.setSpacing(6)
        self._group = QButtonGroup(self)
        for code, label in (("today", tr('اليوم')), ("7d", tr('آخر 7 أيام')), ("30d", tr('آخر 30 يوماً')),
                            ("all", tr('الكل'))):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setChecked(code == self._period)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setProperty("period", code)
            btn.setStyleSheet(
                "QPushButton { border-image:none; background:rgba(255,255,255,0.04); border:1px solid rgba(255,242,224,0.12);"
                " padding:6px 14px; border-radius:14px; }"
                "QPushButton:hover { border-color: rgba(255,242,224,0.26); }"
                "QPushButton:checked { background: rgba(216,184,138,0.16); border: 1px solid rgba(216,184,138,0.70);"
                " color: #F7E6CB; font-weight: 700; }")
            self._group.addButton(btn)
            periods.addWidget(btn)
        self._group.buttonClicked.connect(lambda b: self._set_period(b.property("period")))
        periods.addStretch(1)
        lay.addLayout(periods)

        tiles = QHBoxLayout()
        box, self.cost_value = _tile(tr('التكلفة المكافئة بأسعار API'))
        box.setToolTip(tr('ما تكلّفه نفس التوكنز لو دُفعت بأسعار API: كل نوع بسعره. للمقارنة بين الحسابات، وليست فاتورة.'))
        tiles.addWidget(box, 1)
        box, self.total_value = _tile(tr('الإجمالي لكل الحسابات'))
        tiles.addWidget(box, 1)
        box, self.output_value = _tile(tr('ردود Claude (المُخرَج)'))
        tiles.addWidget(box, 1)
        box, self.answers_value = _tile(tr('عدد الردود'))
        tiles.addWidget(box, 1)
        lay.addLayout(tiles)

        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(4)
        self.bar.hide()
        lay.addWidget(self.bar)

        heads = (tr('الحساب'), tr('التكلفة المكافئة'), tr('النسبة'), tr('الإجمالي'), tr('الإدخال'), tr('المُخرَج'), tr('كتابة الكاش'),
                 tr('قراءة الكاش'), tr('الردود'))
        self.table = QTableWidget(0, len(heads))
        glass.empty_hint(self.table, tr('تظهر هنا أرقام كل حساب بعد قراءة السجلات.'))
        self.table.setHorizontalHeaderLabels(heads)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.horizontalHeader().setStretchLastSection(False)
        lay.addWidget(self.table, 1)

        self.status = _muted(tr('«قراءة الكاش» سياقٌ أُعيد استخدامه بنحو 5% من سعر الإدخال، لذلك يكبر الإجمالي بسرعة. التكلفة المكافئة تزن كل نوع بسعره.'))
        lay.addWidget(self.status)

        bottom = QHBoxLayout()
        self.refresh = _button(tr('تحديث'))
        self.refresh.clicked.connect(self._load)
        bottom.addWidget(self.refresh)
        bottom.addStretch(1)
        close = _button(tr('إغلاق'), primary=True)
        close.clicked.connect(self.accept)
        bottom.addWidget(close)
        lay.addLayout(bottom)
        self._load()

    # --- data ---------------------------------------------------------------------- #
    def _load(self) -> None:
        if self._worker is not None:
            return
        self._cancel = False
        self.refresh.setEnabled(False)
        self.bar.setRange(0, 0)
        self.bar.show()
        self.status.setText(tr('جارٍ قراءة سجلات الجلسات… أول مرة قد تستغرق دقيقة، وبعدها ثوانٍ.'))
        worker = _Worker(self)
        self._worker = worker
        snaps = self._snaps

        def progress(n: int, total: int) -> None:
            worker.progress.emit(n, total)

        worker.progress.connect(self._on_progress)
        worker.done.connect(self._on_done)
        worker.failed.connect(self._on_failed)
        worker.start(lambda _p: tu.collect(progress, lambda: self._cancel, snapshots=snaps))

    def _on_progress(self, n: int, total: int) -> None:
        self.bar.setRange(0, max(1, total))
        self.bar.setValue(n)

    def _on_failed(self, message: str) -> None:
        self._worker = None
        self.refresh.setEnabled(True)
        self.bar.hide()
        self.status.setText(tr('تعذرت القراءة: {0}', message))

    def _on_done(self, report: dict) -> None:
        self._worker = None
        self.refresh.setEnabled(True)
        self.bar.hide()
        self._report = report
        self.status.setText(tr('«قراءة الكاش» سياقٌ أُعيد استخدامه بنحو 5% من سعر الإدخال، لذلك يكبر الإجمالي بسرعة. التكلفة المكافئة تزن كل نوع بسعره.'))
        self._show()

    def _set_period(self, period: str) -> None:
        self._period = period
        self._show()

    # --- view ------------------------------------------------------------------------ #
    def _show(self) -> None:
        if self._report is None:
            return
        s = tu.summary(self._report, self._period)
        all_t = s["all"]
        # The figures count from the last period's values, so switching period shows what changed.
        motion_fx.count_to(self.cost_value, all_t["cost"], tu.money)
        motion_fx.count_to(self.total_value, all_t["total"], tu.compact)
        self.total_value.setToolTip(f"{all_t['total']:,}")
        motion_fx.count_to(self.output_value, all_t["output"], tu.compact)
        self.output_value.setToolTip(f"{all_t['output']:,}")
        motion_fx.count_to(self.answers_value, all_t["answers"], lambda v: f"{round(v):,}")

        rows = list(s["accounts"])
        other = s["other"]
        self.table.setRowCount(len(rows) + 1 + (1 if other["total"] else 0))
        icons = {}
        if self._snaps:
            import studio_ui

            icons = {snap.key: studio_ui._account_icon(snap, 18) for snap in self._snaps}
        grand = all_t["cost"] or 0.0

        def put(r: int, name: str, t: dict, *, share: str, bold=False, muted=False, icon=None) -> None:
            values = [name, tu.money(t["cost"]), share, tu.compact(t["total"]), tu.compact(t["input"]),
                      tu.compact(t["output"]), tu.compact(t["cache_write"]), tu.compact(t["cache_read"]),
                      f"{t['answers']:,}"]
            exact = [name, None, None, t["total"], t["input"], t["output"], t["cache_write"], t["cache_read"], None]
            for c, text in enumerate(values):
                item = QTableWidgetItem(text)
                if exact[c] is not None and c:
                    item.setToolTip(f"{exact[c]:,}")
                if c:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if bold:
                    f = QFont(self.table.font())
                    f.setBold(True)
                    item.setFont(f)
                    item.setForeground(QColor(EMBER if c == 1 else INK))
                elif muted:
                    item.setForeground(QColor(MUTED))
                if c == 0 and icon is not None:
                    item.setIcon(icon)
                self.table.setItem(r, c, item)

        for r, t in enumerate(rows):
            share = f"{100 * t['cost'] / grand:.0f}%" if grand else "—"
            name = f"{t['name']} {tr('(محذوف)')}" if t.get("removed") else t["name"]
            put(r, name, t, share=share, icon=icons.get(t["key"]))
        put(len(rows), tr('كل الحسابات'), all_t, share="100%" if grand else "—", bold=True)
        if other["total"]:
            put(len(rows) + 1, tr('جلسات من الطرفية (خارج الحسابات)'), other, share="—", muted=True)
            self.table.item(len(rows) + 1, 0).setToolTip(
                tr('جلسات Claude Code التي بدأت من سطر الأوامر لا تتبع ملف حساب، فلا تدخل في الإجمالي.'))
        self.table.resizeColumnsToContents()
        for c in range(1, self.table.columnCount()):      # room for the bold totals row
            self.table.setColumnWidth(c, self.table.columnWidth(c) + 14)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        motion_fx.reveal_rows(self.table)

    def reject(self) -> None:
        self._cancel = True
        super().reject()

    def accept(self) -> None:
        self._cancel = True
        super().accept()


def open_for(win) -> None:
    motion_fx.run_dialog(TokenUsageDialog(getattr(win, "_snapshots", None) or studio_core.list_account_snapshots(
        fetch_usage=False, use_disk_cache=True), win))
