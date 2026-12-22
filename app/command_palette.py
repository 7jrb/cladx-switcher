# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Ctrl+K: one box to reach any account, action or recent session by typing a few letters."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QEvent, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPalette, QTextOption
from PySide6.QtWidgets import (QApplication, QDialog, QLineEdit, QListWidget, QListWidgetItem, QStyle,
                               QStyledItemDelegate, QStyleOptionViewItem, QVBoxLayout, QWidget)

import glass
import i18n
import motion_fx
import studio_core
import svg_icons
from i18n import tr


@dataclass
class Command:
    text: str
    run: Callable[[], None]
    icon: str = ""           # glass art name (glass.menu_icon), else a line icon of the same name
    hint: str = ""           # extra words it is found by (shown dimmed after the text)
    color: str = "#E9DFD2"


def matches(cmd: Command, query: str) -> bool:
    """Every word typed appears somewhere in the command's text or hint, in any order or case."""
    hay = f"{cmd.text} {cmd.hint}".casefold()
    return all(word in hay for word in query.casefold().split())


def build_commands(win) -> list[Command]:
    """Accounts first (switching is what people do most), then actions, then recent sessions."""
    out: list[Command] = []
    for snap in getattr(win, "_snapshots", None) or []:
        name = snap.display_name
        key = snap.key
        worst, label, _ = studio_core.account_bottleneck(snap) if snap.rows else (-1, "", "")
        hint = f"{worst:.0f}% {label}" if worst >= 0 else ""
        out.append(Command(tr('الانتقال إلى {0}', name), lambda k=key: win._on_focus_or_launch(k),
                           "open_window", hint, snap.color_hex))
        if not snap.is_main or snap.signed_in:
            out.append(Command(tr('نقل جلسة إلى {0}', name), lambda k=key: win._on_open_relay(k), "relay"))
    out += [
        Command(tr('تحديث الاستهلاك'), lambda: win.refresh_accounts(fetch_usage=True), "refresh", "F5"),
        Command(tr('نقل الجلسات'), win._on_open_relay, "relay", "Ctrl+Shift+R"),
        Command(tr('انقل جلستي الحالية الآن'), win._relay_current_now, "zap"),
        Command(tr('إضافة حساب'), win._on_add_account, "add_account", "Ctrl+N"),
        Command(tr('البحث في المحادثات'), win._on_open_search, "search", "Ctrl+Shift+F"),
        Command(tr('سجل الاستهلاك'), win._on_open_history, "usage_history", "Ctrl+H"),
        Command(tr('استهلاك التوكنز'), win._on_open_tokens, "tokens"),
        Command(tr('مزامنة الإعداد بين الحسابات'), win._on_open_sync, "sync"),
        Command(tr('حسابات ChatGPT'), win._on_open_gpt, "add_account"),
        Command(tr('نقل محادثات ChatGPT ومشاريعه'), win._on_open_gpt_move, "relay"),
        Command(tr('التسخين المجدول'), win._on_open_warmup, "warmup"),
        Command(tr('الشريط العائم'), win._toggle_floating, "layers", "Ctrl+F"),
        Command(tr('الإعدادات'), win._on_open_settings, "settings", "Ctrl+,"),
        Command(tr('اختصارات لوحة المفاتيح'), win._on_show_shortcuts, "shortcuts"),
        Command(tr('دليل البداية'), win._on_open_guide, "guide"),
    ]
    updater = getattr(win, "claude_updater", None)
    if updater is not None and not updater.active:
        out.append(Command(tr('تحديث Claude…'), updater.start, "sync"))
    bridge = getattr(win, "bridge", None)
    for sess in getattr(bridge, "_sessions", None) or []:      # what the main window already shows
        out.append(Command(tr('نقل «{0}»', sess["title"]),
                           lambda c=sess["cli"]: win._on_open_relay(session_cli=c),
                           "relay", sess["account"], sess["color"]))
    return out


def _icon(cmd: Command) -> QIcon:
    art = glass.menu_icon(cmd.icon) if cmd.icon else None
    if art is not None:
        return art
    name = cmd.icon if cmd.icon in svg_icons._PATHS else "zap"
    return svg_icons.svg_icon(name, cmd.color, 16)


CMD_ROLE = Qt.ItemDataRole.UserRole
HINT_ROLE = Qt.ItemDataRole.UserRole + 1
HINT_COLOR = "#8F877D"


class _RowDelegate(QStyledItemDelegate):
    """The command, then its hint dimmed at the far end. Drawn apart so an English hint next to an
    Arabic command never gets reordered into the middle of it."""

    def paint(self, painter, option, index) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text, opt.text = opt.text, ""
        hint = index.data(HINT_ROLE) or ""
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        rect = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, opt, opt.widget).adjusted(4, 0, -4, 0)
        fm = opt.fontMetrics
        hint_w = min(fm.horizontalAdvance(hint) + 18, rect.width() // 3) if hint else 0
        rtl = opt.direction == Qt.LayoutDirection.RightToLeft
        main = rect.adjusted(hint_w, 0, 0, 0) if rtl else rect.adjusted(0, 0, -hint_w, 0)
        side_x = rect.left() if rtl else rect.right() - hint_w + 1
        side = QRect(side_x, rect.top(), hint_w, rect.height())
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        start = Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft
        end = Qt.AlignmentFlag.AlignLeft if rtl else Qt.AlignmentFlag.AlignRight

        def draw(box: QRect, line: str, align) -> None:
            # absolute alignment (Qt would mirror it again in RTL); each text reads in its own direction
            o = QTextOption(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute | align)
            o.setTextDirection(Qt.LayoutDirection.LayoutDirectionAuto)
            o.setWrapMode(QTextOption.WrapMode.NoWrap)
            painter.drawText(QRectF(box), fm.elidedText(line, Qt.TextElideMode.ElideRight, box.width()), o)

        painter.save()
        painter.setPen(opt.palette.color(QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text))
        draw(main, text, start)
        if hint:
            painter.setPen(QColor(HINT_COLOR))
            draw(side, hint, end)
        painter.restore()


class CommandPalette(motion_fx.FxDialog, QDialog):
    GLASS_ICON = "search"

    def __init__(self, commands: list[Command], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr('أوامر سريعة'))
        self.setLayoutDirection(i18n.qt_direction())
        self.setMinimumSize(560, 440)
        self._commands = commands
        self.chosen: Command | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 16)
        lay.setSpacing(10)
        self.query = QLineEdit()
        self.query.setPlaceholderText(tr('اكتب اسم حساب أو أمر أو جلسة…'))
        self.query.textChanged.connect(self._fill)
        self.query.returnPressed.connect(self._run_current)
        self.query.installEventFilter(self)
        lay.addWidget(self.query)
        self.list = QListWidget()
        self.list.setIconSize(QSize(20, 20))
        self.list.setUniformItemSizes(True)
        self.list.setItemDelegate(_RowDelegate(self.list))
        self.list.itemActivated.connect(lambda _item: self._run_current())
        glass.empty_hint(self.list, tr('لا شيء يطابق ما كتبت.'))
        lay.addWidget(self.list, 1)
        self._fill("")
        self.query.setFocus()

    def _fill(self, query: str) -> None:
        self.list.clear()
        for cmd in self._commands:
            if not matches(cmd, query):
                continue
            item = QListWidgetItem(_icon(cmd), cmd.text)
            item.setData(CMD_ROLE, cmd)
            item.setData(HINT_ROLE, cmd.hint)
            item.setToolTip(f"{cmd.text}\n{cmd.hint}" if cmd.hint else cmd.text)
            item.setSizeHint(QSize(0, 34))
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt naming
        """Arrow keys and Page Up/Down in the box move the selection, so hands stay on the keyboard."""
        if obj is self.query and event.type() == QEvent.Type.KeyPress:
            step = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1, Qt.Key.Key_PageDown: 8, Qt.Key.Key_PageUp: -8}.get(event.key())
            if step and self.list.count():
                row = max(0, min(self.list.count() - 1, self.list.currentRow() + step))
                self.list.setCurrentRow(row)
                return True
        return super().eventFilter(obj, event)

    def _run_current(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        self.chosen = item.data(CMD_ROLE)
        self.accept()


def run(win) -> None:
    """Show the palette over the main window; the chosen command runs after it has closed."""
    dlg = CommandPalette(build_commands(win), win)
    if motion_fx.run_dialog(dlg) and dlg.chosen is not None:
        dlg.chosen.run()
