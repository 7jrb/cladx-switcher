# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""PySide6 Desktop UI, System Tray & Floating Switcher for Cladx Switcher."""
from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QAbstractAnimation, QEasingCurve, QEvent, QObject, QPoint, QPropertyAnimation, QRect, QRectF, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    QSystemTrayIcon,
)
from shiboken6 import isValid

import engine
import glass
import motion_fx
import studio_core
import studio_widgets
import svg_icons
import taskbar_tagger
import limit_watch
import usage
import usage_history
import winproc
import i18n
from i18n import tr


# --- Styling (Obsidian Slate + Warm Terracotta Craft System) ---------------- #
APP_STYLESHEET = """
/* Obsidian Ember: warm obsidian surfaces, ivory ink, ember (action) + champagne gold (identity).
   Depth = warm low-opacity seams only; elevation steps are a few % of lightness. */
QMainWindow, QDialog {
    background-color: #0B090B;
    color: #F4ECE1;
}
QWidget {
    color: #F4ECE1;
    font-size: 13px;      /* the family comes from apply_brand_font: one family, never a list (see there) */
}
QLabel { background: transparent; }
QWidget#CardsHost, QWidget#CardsViewport { background-color: #0B090B; }
QScrollArea { border: none; background-color: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 4px 0; }
QScrollBar::handle:vertical { background: rgba(244, 230, 210, 0.12); border-radius: 4px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: rgba(244, 230, 210, 0.22); }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 8px; margin: 0 4px; }
QScrollBar::handle:horizontal { background: rgba(244, 230, 210, 0.12); border-radius: 4px; min-width: 28px; }
QScrollBar::handle:horizontal:hover { background: rgba(244, 230, 210, 0.22); }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }
QProgressBar { background: rgba(244, 230, 210, 0.08); border: none; border-radius: 2px; }
QProgressBar::chunk { background-color: #E97851; border-radius: 2px; }
QAbstractSpinBox {
    background-color: #0C0A0C;
    border: 1px solid rgba(244, 230, 210, 0.10);
    border-radius: 9px;
    padding: 6px 8px;
    color: #F4ECE1;
}
QAbstractSpinBox:focus { border-color: #E07A5F; }
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button { border: none; background: transparent; width: 18px; }
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover { background: rgba(244, 230, 210, 0.06); border-radius: 5px; }
QComboBoxPrivateContainer { background: transparent; border: none; }

QFrame#HeaderCard {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #15120F, stop:0.55 #141113, stop:1 #100D0F);
    border: 1px solid rgba(216, 185, 138, 0.14);
    border-radius: 16px;
}
QFrame#AccountCard {
    background-color: #141113;
    border: 1px solid rgba(244, 230, 210, 0.07);
    border-radius: 16px;
}
QFrame#AccountCard:hover {
    background-color: #1A1618;
    border: 1px solid rgba(244, 230, 210, 0.14);
}
QFrame#AccountCard[recommended="true"] {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #17130F, stop:1 #141113);
    border: 1px solid rgba(216, 185, 138, 0.38);
}
QFrame#AccountCard[recommended="true"]:hover { border: 1px solid rgba(216, 185, 138, 0.6); }
QFrame#SafetyBanner, QFrame#BestBar {
    background-color: #141210;
    border: 1px solid rgba(216, 185, 138, 0.18);
    border-radius: 12px;
}

QPushButton {
    /* the main window's own glass button, cut from qml/Studio/skin (see _SKIN_QSS) */
    background: transparent;
    color: #F1E7D8;
    border-width: 14px 19px;
    padding: 0 4px;
    min-height: 18px;
    font-size: 12.5px;
    font-weight: 700;
}
QPushButton::menu-indicator { image: none; width: 0px; }
QPushButton { min-width: 48px; }
QPushButton:disabled { color: #8A8076; }
QPushButton#PrimaryBtn { color: #FFF4E8; }
QPushButton#PrimaryBtn:disabled { color: #9C8678; }
QPushButton#DangerBtn {
    border-image: none;
    border: 1px solid rgba(244, 78, 56, 0.70);
    border-radius: 13px;
    padding: 9px 22px;
    margin: 5px 0;
    color: #FFFFFF;
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #C2412E, stop:1 #8E2418);
}
QPushButton#DangerBtn:hover { background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #D24A35, stop:1 #9C2A1C); }
QPushButton#DangerBtn:pressed { background-color: #7E1F14; }
QPushButton#GoldBtn {
    border-image: none;
    border-radius: 11px;
    padding: 8px 14px;
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #E6CBA0, stop:1 #C9A574);
    border: 1px solid rgba(255, 240, 210, 0.4);
    color: #22180C;
    font-weight: 700;
}
QPushButton#GoldBtn:hover { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #EED7B1, stop:1 #D3B07F); }
QPushButton#GhostBtn { border-image: none; border-radius: 9px; padding: 7px 12px; background-color: transparent; border: 1px solid transparent; }
QPushButton#GhostBtn:hover { background-color: rgba(244, 230, 210, 0.06); border-color: rgba(244, 230, 210, 0.1); }

QLineEdit, QComboBox {
    background-color: #0C0A0C;
    border: 1px solid rgba(244, 230, 210, 0.10);
    border-radius: 9px;
    padding: 8px 11px;
    color: #F4ECE1;
    font-size: 13px;
    selection-background-color: rgba(224, 122, 95, 0.4);
}
QLineEdit:focus, QComboBox:focus { border-color: #E07A5F; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    background-color: rgb(24, 20, 22);
    border: 1px solid rgba(240, 160, 120, 0.40);
    border-radius: 12px;
    padding: 5px;
    outline: none;
}
QComboBox QAbstractItemView::item { min-height: 30px; padding: 0 10px; border-radius: 8px; color: #E8DDCB; }
QComboBox QAbstractItemView::item:hover { background-color: rgba(244, 230, 210, 0.06); }
QComboBox QAbstractItemView::item:selected { color: #FFF4E8; border: 1px solid rgba(233, 120, 81, 0.45);
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(233,120,81,0.26), stop:1 rgba(233,120,81,0.14)); }
QMenu {
    background-color: #1A1718;
    border: 1px solid rgba(244, 230, 210, 0.12);
    border-radius: 11px;
    padding: 5px;
}
QMenu::item { padding: 7px 16px; border-radius: 7px; color: #E9DFD2; }
QMenu::item:selected { background-color: rgba(224, 122, 95, 0.2); color: #FBF6EE; }
QMenu::item:disabled { color: #6E665C; }
QMenu::separator { height: 1px; background: rgba(244, 230, 210, 0.08); margin: 4px 8px; }
QToolTip {
    background-color: #1E1A1B;
    color: #F4ECE1;
    border: 1px solid rgba(216, 185, 138, 0.25);
    border-radius: 7px;
    padding: 5px 8px;
}
QCheckBox { spacing: 10px; color: #E8DDCB; }
QCheckBox::indicator { width: 42px; height: 24px; }
QCheckBox:disabled { color: #8A8076; }
QTableWidget {
    background-color: #100D0F;
    alternate-background-color: #11141A;
    border: 1px solid rgba(244, 230, 210, 0.08);
    border-radius: 12px;
    gridline-color: rgba(244, 230, 210, 0.04);
    selection-background-color: rgba(224, 122, 95, 0.24);
    selection-color: #FBF6EE;
    outline: none;
}
QTableWidget::item { padding: 4px 8px; }
QListWidget {
    background-color: #100D0F;
    border: 1px solid rgba(244, 230, 210, 0.08);
    border-radius: 12px;
    padding: 4px;
    outline: none;
}
QListWidget::item { padding: 6px 8px; border-radius: 7px; color: #E9DFD2; }
QListWidget::item:hover { background-color: rgba(244, 230, 210, 0.05); }
QListWidget::item:selected { background-color: rgba(224, 122, 95, 0.18); color: #FBF6EE; }
QListWidget::indicator { width: 42px; height: 24px; }
QTabWidget::pane { background: transparent; border: none; top: 6px; }
QTabWidget::tab-bar { alignment: center; }
QTabBar { background: transparent; }
QTabBar::tab {
    background-color: transparent;
    color: #B3A899;
    padding: 7px 14px;
    margin: 4px 2px;
    border: 1px solid transparent;
    border-radius: 10px;
    font-weight: 600;
}
QTabBar::tab:hover { color: #F1E7D8; background-color: rgba(244, 230, 210, 0.05); }
QTabBar::tab:selected { color: #FFF4E8; }
QFrame#GlassCard {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(255,255,255,0.045), stop:1 rgba(255,255,255,0.015));
    border: 1px solid rgba(255, 242, 224, 0.12);
    border-radius: 16px;
}
QLabel#SectionTitle { color: #D8B98A; font-size: 12.5px; font-weight: 700; }
QTableWidget::item:selected { background-color: rgba(224, 122, 95, 0.18); color: #FBF6EE; }
QHeaderView::section {
    background-color: #1A1618;
    color: #B5AA9C;
    padding: 8px;
    border: none;
    border-bottom: 1px solid rgba(244, 230, 210, 0.08);
    font-weight: 600;
}
QTableCornerButton::section { background-color: #1A1618; border: none; }
QMessageBox QLabel { color: #F4ECE1; }
"""


def _skin_qss() -> str:
    """Point the buttons and switches at their images (absolute paths, from source and the built app)."""
    from paths import RESOURCES

    skin = (RESOURCES / "qml" / "Studio" / "skin").as_posix()
    ui = (RESOURCES / "assets" / "ui").as_posix()
    side = "rtl" if i18n.is_rtl() else "ltr"
    slice_ = "62 80 62 80 stretch stretch"
    rules = [
        f'QPushButton {{ border-image: url("{skin}/glass.png") {slice_}; }}',
        f'QPushButton:hover {{ border-image: url("{skin}/glass_hover.png") {slice_}; }}',
        f'QPushButton:pressed {{ border-image: url("{skin}/glass_pressed.png") {slice_}; }}',
        f'QPushButton:disabled {{ border-image: url("{skin}/glass_off.png") {slice_}; }}',
        f'QPushButton#PrimaryBtn {{ border-image: url("{skin}/primary.png") {slice_}; }}',
        f'QPushButton#PrimaryBtn:hover {{ border-image: url("{skin}/primary_hover.png") {slice_}; }}',
        f'QPushButton#PrimaryBtn:pressed {{ border-image: url("{skin}/primary_pressed.png") {slice_}; }}',
        f'QPushButton#PrimaryBtn:disabled {{ border-image: url("{skin}/primary_off.png") {slice_}; }}',
        f'QCheckBox::indicator:unchecked {{ image: url("{ui}/switch_off_{side}.svg"); }}',
        f'QCheckBox::indicator:checked {{ image: url("{ui}/switch_on_{side}.svg"); }}',
        f'QListWidget::indicator:unchecked {{ image: url("{ui}/switch_off_{side}.svg"); }}',
        f'QListWidget::indicator:checked {{ image: url("{ui}/switch_on_{side}.svg"); }}',
        f'QComboBox::down-arrow {{ image: url("{ui}/chevron_down.svg"); width: 14px; height: 14px; }}',
        f'QAbstractSpinBox::up-arrow {{ image: url("{ui}/chevron_up.svg"); width: 12px; height: 12px; }}',
        f'QAbstractSpinBox::down-arrow {{ image: url("{ui}/chevron_down.svg"); width: 12px; height: 12px; }}',
        f'QMenu::indicator:checked {{ image: url("{ui}/check.svg"); width: 16px; height: 16px; }}',
    ]
    return "\n".join(rules) + "\n"


APP_STYLESHEET += _skin_qss()


def _make_dot_icon(color_hex: str, running: bool, size: int = 10) -> QIcon:
    dpr = 2
    px = size * dpr
    pix = QPixmap(px, px)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    c = QColor(color_hex)
    if running:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(c)
        painter.drawEllipse(2, 2, px - 4, px - 4)
    else:
        c.setAlpha(170)
        pen = painter.pen()
        pen.setColor(c)
        pen.setWidth(2)
        painter.setPen(pen)
        painter.drawEllipse(3, 3, px - 6, px - 6)
    painter.end()
    pix.setDevicePixelRatio(float(dpr))
    return QIcon(pix)


def _account_icon(snap, size: int = 18) -> QIcon:
    """The account's own theme icon (same art as its card and taskbar), dimmed while closed."""
    try:
        key = studio_core.MAIN_KEY if snap.is_main else snap.key
        path = studio_core.profile_icon_png(key, snap.color_hex)
    except Exception:
        path = None
    if not path:
        return _make_dot_icon(snap.color_hex, snap.running, 10)
    dpr = 2
    src = QPixmap(str(path))
    if src.isNull():
        return _make_dot_icon(snap.color_hex, snap.running, 10)
    src = src.scaled(size * dpr, size * dpr, Qt.AspectRatioMode.KeepAspectRatio,
                     Qt.TransformationMode.SmoothTransformation)
    pix = QPixmap(size * dpr, size * dpr)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.setOpacity(1.0 if snap.running else 0.45)
    painter.drawPixmap((pix.width() - src.width()) // 2, (pix.height() - src.height()) // 2, src)
    painter.end()
    pix.setDevicePixelRatio(float(dpr))
    return QIcon(pix)


REQUIRED_RETRY_MS = 4000                # a required update waits for the window that is open to close
UPDATE_POLL_MS = 3 * 3600 * 1000         # how often the tray app looks whether its daily check is due
NOTICE_ON_SCREEN_SECONDS = 8            # a notification stays on screen this long (showMessage below)
LIMIT_SNOOZE_SECONDS = 30 * 60          # after Cancel, the same session does not ask again for this long
IDLE_POLL_MS = 3000                      # how often a move that waits for a busy session looks again
IDLE_WAIT_SECONDS = 3 * 3600             # ...and how long it waits before giving up


# --- Background Workers ---------------------------------------------------- #
class RefreshWorker(QObject):
    """One account read. It lives on the UI thread and its run() goes on a plain Python thread, so
    every signal reaches the window queued.

    It used to run on a QThread made and torn down for every poll (every 8 s, thousands a day).
    About once in a few thousand, Qt deleted that thread while it was still clearing its Python
    state, and the whole app died with an access violation inside python313.dll, on a thread with
    no Python frame. A Python thread is set up and cleared by Python itself."""

    finished = Signal(list, bool)
    failed = Signal(str)
    limit_hits = Signal(list)          # [(cli_session_id, title, source_key)]
    ended = Signal()                   # last, after finished or failed: the read is over

    def __init__(self, fetch_usage: bool, use_disk_cache: bool, limit_seen: set | None = None):
        super().__init__()
        self.fetch_usage = fetch_usage
        self.use_disk_cache = use_disk_cache
        self.limit_seen = limit_seen

    def _watch_limits(self) -> None:
        if self.limit_seen is None:
            return
        try:
            if limit_watch.PRIMED not in self.limit_seen:
                limit_watch.prime(self.limit_seen)          # stops from before the app opened stay quiet
                return
            hits = limit_watch.scan(self.limit_seen)
            if not hits:
                return
            by_cli = {e.cli_session_id: e for e in studio_core.list_code_sessions(include_metrics=False)}
            found = [(cli, by_cli[cli].title, by_cli[cli].source_key) for cli in hits if cli in by_cli]
            if found:
                self.limit_hits.emit(found)
        except Exception:
            pass

    def run(self) -> None:
        try:
            try:
                studio_core.session_format.writable()   # a Claude update is noticed soon, not at the next move
                studio_core.apply_pending_archives()    # moves' old sessions, once their window is closed
            except Exception:
                pass
            snaps = studio_core.list_account_snapshots(
                fetch_usage=self.fetch_usage,
                use_disk_cache=self.use_disk_cache,
            )
            if self.fetch_usage:
                try:
                    usage_history.record(snaps)
                except Exception:
                    pass
                try:
                    studio_core.refresh_subscriptions(snaps)
                except Exception:
                    pass
            else:
                try:                        # a newly added account has no date yet: it costs a
                    studio_core.refresh_subscriptions(snaps, missing_only=True)   # local look only
                except Exception:
                    pass
            self._watch_limits()
            self.finished.emit(snaps, self.fetch_usage)
        except Exception as exc:
            _report_error(exc, "account read")
            self.failed.emit(str(exc))
        finally:
            self.ended.emit()


def theme_choices() -> list[tuple[str, str]]:
    """(label, accent) for each account theme, in the order accounts receive them."""
    names = {
        "blue": tr('أزرق'), "red": tr('أحمر'), "purple": tr('بنفسجي'),
        "green": tr('أخضر'), "black": tr('أسود'), "white": tr('أبيض'),
        "sunset": tr('غروب (برتقالي ووردي)'), "lagoon": tr('بحيرة (سماوي وليموني)'),
        "cosmic": tr('كوني (أزرق وفوشي)'), "aurora": tr('شفق (أخضر وبنفسجي)'),
        "flame": tr('لهب (أحمر وذهبي)'), "candy": tr('حلوى (وردي وسماوي)'),
    }
    return [(names.get(n, n), hx) for n, hx in taskbar_tagger.THEMES]


def theme_icon(hex_color: str) -> QIcon:
    """The theme's own tile, for the pickers ("" when its art is missing)."""
    art = taskbar_tagger.theme_png(taskbar_tagger.theme_for_color(hex_color))
    return QIcon(str(art)) if art else QIcon()


def theme_users(hex_color: str, users: dict, names: dict, skip: str = "") -> list[str]:
    return [names.get(k, k) for k in users.get(hex_color, []) if k != skip]


def theme_users_text(hex_color: str, users: dict, names: dict, skip: str = "") -> str:
    """"In use: A, B" for a theme one or two accounts have, "In use in N accounts" for more (the names
    then go in the tooltip, so a line never runs off the picker); "" when it is free."""
    who = theme_users(hex_color, users, names, skip)
    if not who:
        return ""
    if len(who) <= 2:
        return tr('مستخدم في: {0}', ", ".join(who))   # the Arabic comma reads as a full stop here
    return tr('مستخدم في {0} حسابات', len(who))


def build_brand_box(parent, kind: str, title: str, text: str,
                    buttons=None, default=None, *, action: str = "", danger: bool = False) -> QMessageBox:
    """A message box in the studio's look: its own emblem, never the system's blue icons.

    The glass box has no title bar, so the title leads the text. `action` names the Yes button by
    what it does ("Delete account"); `danger` paints it red. No stays the default either way."""
    from html import escape

    box = motion_fx.BrandBox(parent)
    box.setWindowTitle(title)
    box.setTextFormat(Qt.TextFormat.RichText)
    body = escape(text).replace("\n", "<br>")
    box.setText(f'<div style="font-size:16px; font-weight:800; color:#F6EEDF;">{escape(title)}</div>'
                f'<div style="margin-top:6px; color:#E8DDCB; line-height:150%;">{body}</div>')
    box.setLayoutDirection(i18n.qt_direction())
    asset = "vault_shield.png" if kind in ("warning", "critical") else "studio_emblem.png"
    pix = studio_widgets.load_asset_pixmap(asset, 44)
    if pix is not None and not pix.isNull():
        box.setIconPixmap(pix)
    box.setStandardButtons(buttons if buttons is not None else QMessageBox.StandardButton.Ok)
    if default is not None:
        box.setDefaultButton(default)
    yes, no = box.button(QMessageBox.StandardButton.Yes), box.button(QMessageBox.StandardButton.No)
    if action and yes is not None:
        yes.setText(action.replace("&", "&&"))
        if no is not None:
            no.setText(tr('إلغاء'))
    if danger and yes is not None:
        yes.setObjectName("DangerBtn")
    elif yes is not None and no is not None:
        yes.setObjectName("PrimaryBtn")
    for btn in box.buttons():
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if kind in ("warning", "critical"):
        box.emphasis()
    return box


def _brand_box(parent, kind, title, text, buttons=None, default=None, **style):
    box = build_brand_box(parent, kind, title, text, buttons, default, **style)
    motion_fx.run_dialog(box)
    return box.standardButton(box.clickedButton())


def notify(parent, title, text, buttons=None, default=None):
    return _brand_box(parent, "information", title, text, buttons, default)


def warn(parent, title, text, buttons=None, default=None, **style):
    return _brand_box(parent, "warning", title, text, buttons, default, **style)


def _report_error(exc: BaseException, where: str) -> None:
    """An error a user met, to the developer when automatic reports are on (auto_report)."""
    if isinstance(exc, (studio_core.claude_hold.ClaudeUpdating, studio_core.session_format.FormatChanged)):
        return                                 # an answer for the person, not a fault
    try:
        import traceback

        import auto_report

        auto_report.submit("error", f"{type(exc).__name__}: {exc}", where,
                           "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
    except Exception:  # noqa: BLE001 - a report must never raise a second error
        pass


def fail(parent, title, text, buttons=None, default=None):
    """An error box. Its «Copy problem report» puts a report on the clipboard (diagnostics.report:
    what is installed, this error, the end of crash.log, nothing personal) to send to the developer."""
    import diagnostics

    import auto_report

    box = build_brand_box(parent, "critical", title, text, buttons, default)
    send = box.addButton(tr('إرسال التقرير للمطوّر'), QMessageBox.ButtonRole.ActionRole)
    if auto_report.submit("error", str(text), str(title)):          # automatic reports are on
        send.setText(tr('أُرسل التقرير تلقائياً'))
        send.setEnabled(False)
    send.setToolTip(tr('يرسل إصدار البرنامج وويندوز وClaude، وهذا الخطأ وآخر السجل، بلا بريد ولا أسماء حسابات. '
                       'لا يُرسل شيء إلا بهذه الضغطة.'))
    copy = box.addButton(tr('نسخ تقرير المشكلة'), QMessageBox.ButtonRole.ActionRole)
    copy.setToolTip(tr('ينسخ تقريراً بلا بريد ولا أسماء حسابات، لترسله للمطوّر.'))
    report: list[str] = []

    def built() -> str:
        if not report:
            report.append(diagnostics.report(error=str(text), where=str(title)))
        return report[0]

    while True:
        box.exec()
        clicked = box.clickedButton()
        if clicked is copy:
            try:
                QApplication.clipboard().setText(built())
                copy.setText(tr('نُسخ التقرير'))
            except Exception:  # noqa: BLE001 - a report must never raise a second error
                copy.setText(tr('تعذر نسخ التقرير'))
        elif clicked is send:
            send.setEnabled(False)
            send.setText(tr('جارٍ الإرسال…'))
            done: list[bool] = []
            try:
                body = built()
            except Exception:  # noqa: BLE001
                body = f"error: {text}"
            threading.Thread(target=lambda: done.append(diagnostics.send(body)), daemon=True).start()
            deadline = time.monotonic() + 20
            while not done and time.monotonic() < deadline:          # the box stays responsive meanwhile
                QApplication.processEvents()
                time.sleep(0.05)
            ok = bool(done and done[0])
            send.setText(tr('أُرسل التقرير، شكراً') if ok else tr('تعذر الإرسال، انسخ التقرير وأرسله'))
            if not ok:
                send.setEnabled(diagnostics.can_send())
        else:
            motion_fx.free_dialog(box)               # shown again until now, so not through run_dialog
            return box.standardButton(clicked)


def ask(parent, title, text, buttons=None, default=None, **style):
    yes_no = QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
    return _brand_box(parent, "question", title, text, buttons if buttons is not None else yes_no,
                      default if default is not None else QMessageBox.StandardButton.No, **style)


# --- Dialogs --------------------------------------------------------------- #
class AddAccountDialog(motion_fx.FxDialog, QDialog):
    """Create an isolated account safely without touching Main."""
    GLASS_ICON = "add_account"

    def __init__(self, parent: QWidget | None = None, existing_name: str | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr('إضافة حساب') if not existing_name else tr('تسجيل دخول: {0}', existing_name))
        self.setMinimumWidth(520)
        self.setLayoutDirection(i18n.qt_direction())
        self._existing_name = existing_name
        self._selected_color = (
            studio_core.get_profile_color(existing_name) if existing_name else studio_core.suggest_new_profile_color()
        )

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        banner_frame = QFrame()
        banner_frame.setObjectName("SafetyBanner")
        b_layout = QHBoxLayout(banner_frame)
        b_layout.setContentsMargins(12, 10, 12, 10)
        b_layout.setSpacing(10)
        shield_lbl = QLabel()
        shield_pix = studio_widgets.load_asset_pixmap("vault_shield.png", 30) or svg_icons.svg_pixmap("shield", "#D8B98A", 24)
        shield_lbl.setPixmap(shield_pix)
        shield_lbl.setFixedSize(32, 32)
        b_layout.addWidget(shield_lbl)
        banner = QLabel(
            tr('يُفتح الحساب في نسخة معزولة من Claude Desktop، ولا يتأثر حسابك الرئيسي.')
        )
        banner.setStyleSheet("color:#E9D6B5; font-size:12.5px;")
        banner.setWordWrap(True)
        b_layout.addWidget(banner, 1)
        layout.addWidget(banner_frame)

        # Profile name + Color
        row_name = QHBoxLayout()
        row_name.addWidget(QLabel(tr('اسم الحساب:')))
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText(tr('مثال: Work'))
        if existing_name:
            self.name_edit.setText(existing_name)
            self.name_edit.setReadOnly(True)
        row_name.addWidget(self.name_edit, 1)
        layout.addLayout(row_name)

        row_color = QHBoxLayout()
        row_color.addWidget(QLabel(tr('ثيم الأيقونة:')))
        self.color_combo = QComboBox()
        self.color_combo.setIconSize(QSize(22, 22))
        users = studio_core.themes_in_use()
        names = {k: studio_core.effective_display_name(k, studio_core.get_profile_alias(k))
                 for ks in users.values() for k in ks}
        for label, hx in theme_choices():                      # each with its tile, and who has it
            note = theme_users_text(hx, users, names, skip=existing_name or "")
            self.color_combo.addItem(theme_icon(hx), f"{label}  ·  {note}" if note else label, hx)
            who = theme_users(hx, users, names, skip=existing_name or "")
            if who:
                self.color_combo.setItemData(self.color_combo.count() - 1, ", ".join(who), Qt.ItemDataRole.ToolTipRole)
        idx = self.color_combo.findData(self._selected_color)
        if idx >= 0:
            self.color_combo.setCurrentIndex(idx)
        if existing_name:
            self.color_combo.setEnabled(False)
        row_color.addWidget(self.color_combo, 1)
        layout.addLayout(row_color)

        self.launch_btn = QPushButton(tr('إنشاء الحساب وفتحه') if not existing_name else tr('فتح نافذة الحساب'))
        self.launch_btn.setObjectName("PrimaryBtn")
        self.launch_btn.setIcon(svg_icons.svg_icon("external", "#24140D", 15))
        self.launch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.launch_btn.clicked.connect(self._on_create_and_open)
        if not existing_name:                   # nothing to create until it has a name
            self.launch_btn.setEnabled(False)
            self.name_edit.textChanged.connect(lambda text: self.launch_btn.setEnabled(bool(text.strip())))
            self.name_edit.returnPressed.connect(self._on_create_and_open)
        layout.addWidget(self.launch_btn)

        # Sign-in instructions + claude:// callback helper: only once there is a window to sign in to
        self.signin_box = QWidget()
        signin_lay = QVBoxLayout(self.signin_box)
        signin_lay.setContentsMargins(0, 0, 0, 0)
        signin_lay.setSpacing(8)
        guide = QLabel(
            tr('سجّل الدخول في النافذة الجديدة بالبريد ورمز التحقق. وإن وصلك رابط دخول، فالصقه هنا.')
        )
        guide.setWordWrap(True)
        guide.setStyleSheet("color:#B5AA9C; font-size:12px; padding-top:4px;")
        signin_lay.addWidget(guide)

        cb_row = QHBoxLayout()
        self.callback_edit = QLineEdit()
        self.callback_edit.setPlaceholderText(tr('الصق رابط الدخول هنا'))
        self.callback_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        cb_row.addWidget(self.callback_edit, 1)
        self.callback_btn = QPushButton(tr('إكمال الدخول'))
        self.callback_btn.setIcon(svg_icons.svg_icon("link", "#E9DFD2", 15))
        self.callback_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.callback_btn.clicked.connect(self._on_send_callback)
        self.callback_btn.setEnabled(False)     # until a link is pasted
        self.callback_edit.textChanged.connect(lambda text: self.callback_btn.setEnabled(bool(text.strip())))
        self.callback_edit.returnPressed.connect(self._on_send_callback)
        cb_row.addWidget(self.callback_btn)
        signin_lay.addLayout(cb_row)
        self.signin_box.setVisible(bool(existing_name))
        layout.addWidget(self.signin_box)

        close_row = QHBoxLayout()
        close_row.addStretch()
        done_btn = QPushButton(tr('إغلاق'))
        done_btn.clicked.connect(self.accept)
        close_row.addWidget(done_btn)
        layout.addLayout(close_row)

    def _target_name(self) -> str:
        return self._existing_name or self.name_edit.text().strip()

    def _on_create_and_open(self) -> None:
        name = self._target_name()
        if not name:
            warn(self, tr('تنبيه'), tr('اكتب اسم الحساب أولاً.'))
            return
        try:
            if not self._existing_name:
                color = self.color_combo.currentData()
                studio_core.create_safe_profile(name, color)
                self._existing_name = name
                self.name_edit.setReadOnly(True)
                self.color_combo.setEnabled(False)
                self.launch_btn.setText(tr('فتح نافذة الحساب'))
                self.signin_box.setVisible(True)
                self.adjustSize()
            studio_core.focus_or_launch_account(name)
            notify(
                self,
                tr('تم فتح الحساب'),
                tr("فُتحت نافذة '{0}'. سجّل الدخول فيها.", name),
            )
        except engine.AppNotFound:
            owner = self.parent()
            if hasattr(owner, "_claude_missing"):
                owner._claude_missing()
            else:
                fail(self, tr('خطأ'), str(engine.AppNotFound(engine.CLAUDE)))
        except Exception as exc:
            half = getattr(self.parent(), "_claude_half_updated", None)
            if half is None or not half(name, exc):
                fail(self, tr('خطأ'), str(exc))

    def _on_send_callback(self) -> None:
        name = self._target_name()
        url = self.callback_edit.text().strip()
        if not name:
            warn(self, tr('تنبيه'), tr('أنشئ الحساب أولاً.'))
            return
        if not url:
            warn(self, tr('تنبيه'), tr('الصق رابط الدخول أولاً.'))
            return
        try:
            if not self._existing_name:
                studio_core.set_profile_color(name, self.color_combo.currentData())
            studio_core.launch_with_callback(name, url)
            self.callback_edit.clear()
            notify(self, tr('تم الإرسال'), tr('أُرسل رابط الدخول إلى نافذة الحساب.'))
        except Exception as exc:
            fail(self, tr('خطأ'), str(exc))


def _elide_text(text, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _format_session_size_badge(sess: studio_core.CodeSessionEntry) -> str:
    if sess.is_compact:
        return tr('مضغوطة · {0:,} توكن', sess.raw_tokens) if sess.raw_tokens > 0 else tr('مضغوطة')
    if sess.raw_tokens > 0:
        return tr('{0:,} توكن', sess.raw_tokens)
    if sess.raw_bytes > 0:
        return f"{sess.raw_bytes / 1024:.0f} KB"
    return tr('صغيرة / محلية')


def relay_modes() -> list[tuple[str, tuple]]:
    """(label, (mode, model, effort)) in the order the relay picker shows them."""
    return [
        (tr('مضغوط · Sonnet 5.5 · الأوفر'), ("compact", "claude-sonnet-5-5", "medium")),
        (tr('مضغوط · Opus 5.5 · الأقوى'), ("compact", "claude-opus-5-5", "medium")),
        (tr('مضغوط · نفس الموديل'), ("compact", None, None)),
        (tr('الجلسة نفسها كاملة · بلا نسخ'), ("same", None, None)),
    ]


def default_relay_index() -> int:
    """Where the move picker starts for someone who never chose: the same session in full, so a
    move keeps the conversation, its model and its effort (a summary on another model is a choice)."""
    return next(i for i, (_label, data) in enumerate(relay_modes()) if data[0] == "same")


def saved_relay_index() -> int:
    modes = relay_modes()
    saved = studio_core.get_studio_pref("relay_mode", None)
    return saved if isinstance(saved, int) and 0 <= saved < len(modes) else default_relay_index()


def saved_relay_mode() -> tuple:
    """(mode, model, effort) the owner set as the default move (Settings, or the relay window).
    Autopilot, the corner card, drag-and-drop, the move button on each window and the history menu
    all move this way, so "the same session in full" is never swapped for a summary behind the
    owner's back, and a summary chosen as the default is what every quick move makes."""
    return relay_modes()[saved_relay_index()][1]


def relay_details() -> list[tuple[str, str]]:
    """(label, level) for the summary size picker."""
    return [
        (tr('خفيف · الأوفر'), "light"),
        (tr('متوازن · موصى به'), "balanced"),
        (tr('مفصّل · الأدق'), "full"),
    ]


class _Job(QObject):
    """Run slow work (reading a transcript that can reach gigabytes) off the UI thread."""

    done = Signal(object)
    failed = Signal(str)

    def start(self, fn) -> None:
        def run() -> None:
            try:
                self.done.emit(fn())
            except Exception as exc:          # shown to the user as-is
                _report_error(exc, getattr(fn, "__qualname__", "background job"))
                self.failed.emit(str(exc))

        threading.Thread(target=run, daemon=True).start()


def _restart_in_background(parent: QWidget, key: str, between=None, then=None) -> None:
    """Restart an account window without freezing the studio: closing it can take ~20 s
    (grace, sign-in save, profile lock), which Windows would show as "Not Responding".
    `between` runs while the window is closed and `then` after it is relaunched
    (see studio_core.restart_account_async)."""
    owner = parent
    while isinstance(owner, QDialog) and owner.parentWidget() is not None:
        owner = owner.parentWidget()                     # a dialog is freed once closed, often before this ends
    job = _Job(owner)                                    # lives on the UI thread: errors arrive queued

    def failed(msg: str) -> None:
        warn(parent if isValid(parent) and parent.isVisible() else owner, tr('تعذر النقل'), msg)
        job.deleteLater()

    job.failed.connect(failed)
    if not studio_core.restart_account_async(key, on_error=job.failed.emit, between=between, then=then):
        job.deleteLater()


def archive_old_session(sess, res: dict, delivery: str) -> None:
    """After a move (on a worker thread): archive the session it left behind when that is
    switched on, and only once the other account has the session, so it never vanishes from both."""
    if not studio_core.archive_on_move() or delivery not in ("opened", "written"):
        return
    try:
        res["archive"] = studio_core.archive_left_session(sess)
    except (OSError, ValueError) as exc:
        res["archive_error"] = str(exc)


def finish_archive(parent: QWidget, sess, target_key: str, res: dict, source_name: str) -> str:
    """Back on the UI thread: restart the old account's window if it needs it (then put the new
    account back in front) and return the line that says what happened, "" when nothing did."""
    status = str(res.get("archive") or "")
    if res.get("archive_error"):
        return tr('تعذرت أرشفة القديمة: {0}', res["archive_error"])
    return archive_note(status, source_name)


def archive_note(status: str, source_name: str) -> str:
    """One line on what happened to the session a move left behind (studio_core.archive_left_session)."""
    return {
        "done": tr('وأُرشفت القديمة في {0}.', source_name),
        "pending": tr('والقديمة تُؤرشف في {0} حين تُغلق نافذته، فلا تظهر في قائمته بعدها.', source_name),
        "main": tr('القديمة في الحساب الرئيسي: أرشفها هناك بنفسك، فالأداة لا تكتب فيه.'),
        "running": tr('لم تُؤرشف القديمة: ما زالت تعمل في {0}. أرشفها بنفسك بعد أن تنتهي.', source_name),
    }.get(status, "")


class SessionRelayDialog(motion_fx.FxDialog, QDialog):
    """Move a Claude Code session to another account in two short steps: pick, then (optionally)
    review the summary the new account will start from. Nothing is written until «نقل الجلسة»."""
    GLASS_ICON = "relay"

    def __init__(self, snapshots: list[studio_core.AccountSnapshot], parent: QWidget | None = None,
                 *, target_key: str | None = None, session_cli: str | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr('نقل الجلسات'))
        self.setMinimumSize(900, 560)
        self.setLayoutDirection(i18n.qt_direction())
        self._snapshots = snapshots
        self._by_key = {s.key: s for s in snapshots}
        self._ready = {s.key: studio_core.relay_target_ready(s) for s in snapshots}
        self._sessions = studio_core.list_code_sessions(include_metrics=True)
        self._distilled: dict | None = None
        self._preview_for: tuple | None = None
        self._busy = False
        self._jobs: list[_Job] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        self._stack = QStackedWidget()
        outer.addWidget(self._stack)
        self._stack.addWidget(self._build_pick_page())
        self._stack.addWidget(self._build_preview_page())
        self._stack.addWidget(self._build_history_page())
        motion_fx.animate_stack(self._stack)

        if target_key and target_key in self._by_key:
            idx = self.target_combo.findData(target_key)
            if idx >= 0:
                self.target_combo.setCurrentIndex(idx)
            row = next((i for i, s in enumerate(self._sessions) if s.source_key != target_key), -1)
            if row >= 0:
                self.table.setCurrentCell(row, 0)
        if session_cli:
            row = next((i for i, s in enumerate(self._sessions) if s.cli_session_id == session_cli), -1)
            if row >= 0:
                self.table.setCurrentCell(row, 0)
        self._sync_target(force=not target_key)
        self._update_hint()
        self.table.setFocus()
        if session_cli:
            self.copy_btn.setFocus()

    # --- page 1: pick --- #
    def _build_pick_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        # The window's title and icon say what it does; how the two methods differ is in the
        # method list's tooltip, so the list of sessions starts at the top.
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr('ابحث بالاسم أو المشروع أو الحساب'))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)
        layout.addWidget(self.search)

        self.table = QTableWidget(len(self._sessions), 5)
        self.table.setHorizontalHeaderLabels([tr('الجلسة'), tr('الحساب'), tr('الحجم'), tr('المشروع'), tr('آخر نشاط')])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(1, 155)
        self.table.setColumnWidth(2, 200)
        self.table.setColumnWidth(4, 125)
        try:
            # Claude Code's own registry, the same check that refuses to move a session while it answers.
            running = studio_core.running_sessions()
        except Exception:  # noqa: BLE001 - a hint only; never blocks the dialog
            running = {}
        for row, sess in enumerate(self._sessions):
            title_item = QTableWidgetItem(sess.title)
            user = studio_core.busy_where(running.get(sess.cli_session_id, []))
            if user:
                title_item.setText(sess.title + "  ·  " + tr('مستخدمة الآن في {0}', user))
                title_item.setForeground(QColor("#F0B45A"))
                title_item.setToolTip(tr('هذه الجلسة تعمل الآن. لا تفتحها في حساب آخر حتى تنتهي.'))
            self.table.setItem(row, 0, title_item)
            src_item = QTableWidgetItem(sess.source_name)
            src_snap = self._by_key.get(sess.source_key)
            if src_snap is not None:
                src_item.setIcon(_account_icon(src_snap, 16))
            self.table.setItem(row, 1, src_item)
            size_item = QTableWidgetItem(_format_session_size_badge(sess))
            if sess.is_compact:
                size_item.setIcon(svg_icons.svg_icon("zap", "#D8B98A", 14))
            elif sess.raw_tokens >= 60_000:
                size_item.setForeground(QColor("#F0B45A"))
            self.table.setItem(row, 2, size_item)
            self.table.setItem(row, 3, QTableWidgetItem(sess.cwd or "—"))
            self.table.setItem(row, 4, QTableWidgetItem(sess.last_activity))
        if self._sessions:
            self.table.setCurrentCell(0, 0)
        self.table.itemSelectionChanged.connect(lambda: (self._sync_target(), self._update_hint()))
        self.table.itemDoubleClicked.connect(lambda _item: self._on_preview())
        layout.addWidget(self.table, 1)

        if not self._sessions:
            empty = QLabel(tr('لا توجد جلسات Code على هذا الجهاز بعد.'))
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet("color:#8F877D; font-size:13px; padding:8px;")
            layout.addWidget(empty)

        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        form.addWidget(QLabel(tr('إلى الحساب:')), 0, 0)
        # Each account with what it has left of both limits, 5h and 7d, as two small rings.
        self.target_combo = studio_widgets.AccountQuotaCombo()
        for snap in self._snapshots:
            note = "" if self._ready.get(snap.key) else tr('افتح تبويب Code فيه أولاً')
            self.target_combo.add_account(_account_icon(snap, 16), snap.display_name, snap.key, snap.rows, note)
        self.target_combo.currentIndexChanged.connect(lambda _i: self._update_hint())
        form.addWidget(self.target_combo, 0, 1)
        form.addWidget(QLabel(tr('طريقة النقل:')), 1, 0)
        self.mode_combo = QComboBox()
        self.mode_combo.setToolTip(tr('تكمل الجلسة في الحساب الآخر بالمحادثة نفسها بلا نسخ، أو بملخص مضغوط يوفّر نحو 95% من التوكنز. والقديمة تبقى، أو تُؤرشف إن اخترت.'))
        for label, data in relay_modes():
            self.mode_combo.addItem(label, data)
        self.mode_combo.setCurrentIndex(saved_relay_index())     # the default move, until changed here
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        form.addWidget(self.mode_combo, 1, 1)
        self.detail_label = QLabel(tr('حجم الملخص:'))
        form.addWidget(self.detail_label, 2, 0)
        self.detail_combo = QComboBox()
        for label, level in relay_details():
            self.detail_combo.addItem(label, level)
        saved_detail = studio_core.get_studio_pref("relay_detail", studio_core.DEFAULT_RELAY_DETAIL)
        self.detail_combo.setCurrentIndex(max(0, self.detail_combo.findData(saved_detail)))
        self.detail_combo.currentIndexChanged.connect(
            lambda _i: (studio_core.set_studio_pref("relay_detail", self.detail_combo.currentData()), self._update_hint()))
        form.addWidget(self.detail_combo, 2, 1)
        self.archive_chk = QCheckBox(tr('أرشفة الجلسة القديمة بعد النقل'))
        self.archive_chk.setToolTip(tr('تختفي من قائمة الحساب الذي كانت فيه وتبقى في أرشيفه، فلا تكملها في المكان الخطأ.'))
        self.archive_chk.setCursor(Qt.CursorShape.PointingHandCursor)
        self.archive_chk.setChecked(studio_core.archive_on_move())
        self.archive_chk.toggled.connect(
            lambda val: (studio_core.set_studio_pref(studio_core.ARCHIVE_PREF, bool(val)), self._update_hint()))
        form.addWidget(self.archive_chk, 3, 1)
        form.setColumnStretch(1, 1)
        layout.addLayout(form)

        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color:#B5AA9C; font-size:12px;")
        layout.addWidget(self.hint)

        bottom = QHBoxLayout()
        close_btn = QPushButton(tr('إغلاق'))
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.accept)
        bottom.addWidget(close_btn)
        history_btn = QPushButton(tr('سجل النقل'))
        history_btn.setIcon(svg_icons.svg_icon("chart", "#E9DFD2", 15))
        history_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        history_btn.clicked.connect(self._show_history)
        bottom.addWidget(history_btn)
        bottom.addStretch(1)
        self.preview_btn = QPushButton(tr('معاينة وتعديل').replace("&", "&&"))   # "Preview & edit": no shortcut mark
        self.preview_btn.setIcon(svg_icons.svg_icon("rename", "#E9DFD2", 15))
        self.preview_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preview_btn.clicked.connect(self._on_preview)
        bottom.addWidget(self.preview_btn)
        self.copy_btn = QPushButton(tr('نقل الجلسة'))
        self.copy_btn.setObjectName("PrimaryBtn")
        self.copy_btn.setIcon(svg_icons.svg_icon("relay", "#24140D", 15))
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.setDefault(True)
        self.copy_btn.clicked.connect(lambda: self._on_copy(from_preview=False))
        bottom.addWidget(self.copy_btn)
        layout.addLayout(bottom)
        return page

    # --- page 2: review the summary --- #
    def _build_preview_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.preview_title = QLabel()
        self.preview_title.setStyleSheet("color:#F6EEDF; font-size:15px; font-weight:700;")
        self.preview_title.setWordWrap(True)
        layout.addWidget(self.preview_title)
        sub = QLabel(tr('هذا ما سيبدأ به الحساب الجديد. عدّله إن أردت، ثم انقل.'))
        sub.setStyleSheet("color:#B5AA9C; font-size:12px;")
        layout.addWidget(sub)
        self.editor = QPlainTextEdit()
        self.editor.setObjectName("SummaryEditor")
        self.editor.setStyleSheet(
            "QPlainTextEdit#SummaryEditor { background:#0E0C0E; border:1px solid rgba(244,230,210,0.10);"
            " border-radius:12px; padding:10px; color:#F4ECE1; font-size:12.5px;"
            " selection-background-color: rgba(224,122,95,0.4); }"
            "QPlainTextEdit#SummaryEditor:focus { border-color:#E07A5F; }"
        )
        self.editor.textChanged.connect(self._update_counter)
        layout.addWidget(self.editor, 1)
        self.counter = QLabel()
        self.counter.setStyleSheet("color:#D8B98A; font-size:12px; font-weight:600;")
        layout.addWidget(self.counter)

        bottom = QHBoxLayout()
        back_btn = QPushButton(tr('رجوع'))
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.clicked.connect(lambda: self._stack.setCurrentIndex(0))
        bottom.addWidget(back_btn)
        bottom.addStretch(1)
        go_btn = QPushButton(tr('نقل الجلسة'))
        go_btn.setObjectName("PrimaryBtn")
        go_btn.setIcon(svg_icons.svg_icon("relay", "#24140D", 15))
        go_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        go_btn.clicked.connect(lambda: self._on_copy(from_preview=True))
        bottom.addWidget(go_btn)
        layout.addLayout(bottom)
        return page

    # --- page 3: what was moved, with undo --- #
    def _build_history_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        title = QLabel(tr('سجل النقل'))
        title.setStyleSheet("color:#F6EEDF; font-size:15px; font-weight:700;")
        layout.addWidget(title)
        layout.addWidget(QLabel(tr('حذف النسخة المنقولة لا يمسّ الجلسة الأصلية.')))
        self.history = QTableWidget(0, 5)
        self.history.setHorizontalHeaderLabels([tr('الجلسة'), tr('من'), tr('إلى'), tr('الطريقة'), tr('التاريخ')])
        self.history.verticalHeader().setVisible(False)
        self.history.verticalHeader().setDefaultSectionSize(40)
        self.history.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.history.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.history.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.history.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, width in ((1, 140), (2, 140), (3, 150), (4, 140)):
            self.history.setColumnWidth(col, width)
        self.history.itemSelectionChanged.connect(self._update_undo)
        layout.addWidget(self.history, 1)
        self.history_empty = QLabel(tr('لم تُنقل أي جلسة بعد.'))
        self.history_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.history_empty.setStyleSheet("color:#8F877D; font-size:13px; padding:8px;")
        layout.addWidget(self.history_empty)
        bottom = QHBoxLayout()
        back_btn = QPushButton(tr('رجوع'))
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.clicked.connect(lambda: self._stack.setCurrentIndex(0))
        bottom.addWidget(back_btn)
        bottom.addStretch(1)
        self.undo_btn = QPushButton(tr('حذف النسخة المنقولة'))
        self.undo_btn.setIcon(svg_icons.svg_icon("trash", "#F08A7A", 15))
        self.undo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.undo_btn.clicked.connect(self._on_undo)
        bottom.addWidget(self.undo_btn)
        layout.addLayout(bottom)
        return page

    def _show_history(self) -> None:
        from datetime import datetime

        self._history = studio_core.relay_history()
        self.history.setRowCount(len(self._history))
        for row, e in enumerate(self._history):
            src = self._by_key.get(str(e.get("source_key") or ""))
            dst = self._by_key.get(str(e.get("target_key") or ""))
            if e.get("mode") == "resume":
                mode = tr('الجلسة نفسها')
            elif e.get("mode") == "raw":
                mode = tr('نسخة كاملة')
            else:
                mode = {"light": tr('خفيف'), "balanced": tr('متوازن'), "full": tr('مفصّل')}.get(
                    str(e.get("detail")), tr('مضغوط'))
            if e.get("archived_source"):
                mode += " · " + tr('أُرشفت القديمة')
            title = QTableWidgetItem(str(e.get("title") or "—"))
            if not e.get("exists"):
                title.setForeground(QColor("#5E5750"))
                title.setToolTip(tr('حُذفت النسخة'))
            self.history.setItem(row, 0, title)
            self.history.setItem(row, 1, QTableWidgetItem(src.display_name if src else str(e.get("source_key") or "—")))
            self.history.setItem(row, 2, QTableWidgetItem(dst.display_name if dst else str(e.get("target_key") or "—")))
            self.history.setItem(row, 3, QTableWidgetItem(mode))
            when = datetime.fromtimestamp(float(e.get("ts") or 0)).strftime("%Y-%m-%d %H:%M") if e.get("ts") else "—"
            self.history.setItem(row, 4, QTableWidgetItem(when))
        self.history.setVisible(bool(self._history))
        self.history_empty.setVisible(not self._history)
        if self._history:
            self.history.setCurrentCell(0, 0)
        self._update_undo()
        self._stack.setCurrentIndex(2)

    @staticmethod
    def _has_copy(e: dict) -> bool:
        return bool(e.get("exists")) and e.get("mode") != "resume"

    def _update_undo(self) -> None:
        row = self.history.currentRow()
        entries = getattr(self, "_history", [])
        e = entries[row] if 0 <= row < len(entries) else {}
        self.undo_btn.setEnabled(bool(e.get("undoable")))
        self.undo_btn.setText(tr('إرجاع القديمة') if e and not self._has_copy(e) else tr('حذف النسخة المنقولة'))

    def _on_undo(self) -> None:
        row = self.history.currentRow()
        entries = getattr(self, "_history", [])
        if not (0 <= row < len(entries)):
            return
        e = entries[row]
        key = str(e.get("source_key") or "")
        src = self._by_key.get(key)
        src_name = src.display_name if src else key
        title = str(e.get("title") or "")
        dst_key = str(e.get("target_key") or "")
        dst = self._by_key.get(dst_key)
        dst_name = dst.display_name if dst else dst_key
        # An open window holds the copy in memory and writes it back if its files just vanish:
        # it is restarted, and the files are removed again while it is closed.
        dst_plan = (studio_core.window_plan(dst_key)
                    if self._has_copy(e) and dst_key and dst_key != studio_core.MAIN_KEY else "done")
        if dst_plan == "later":
            warn(self, tr('حذف النسخة المنقولة'),
                 tr('في {0} جلسة تعمل الآن. احذف النسخة بعد أن تنتهي، فنافذته تعيدها إن حُذفت الآن.', dst_name))
            return
        if self._has_copy(e):
            text = tr('ستُحذف نسخة «{0}» من الحساب الذي نُقلت إليه. الجلسة الأصلية تبقى كما هي.', title)
            if e.get("archived_source"):
                text += "\n" + tr('وتعود القديمة من الأرشيف إلى قائمة {0}.', src_name)
            if dst_plan == "restart":
                text += "\n" + tr('تُعاد نافذة {0} الآن لتختفي منها.', dst_name)
            reply = ask(self, tr('حذف النسخة المنقولة'), text, action=tr('حذف النسخة'), danger=True)
        else:
            reply = ask(self, tr('إرجاع القديمة'), tr('تعود «{0}» من الأرشيف إلى قائمة {1}.', title, src_name),
                        action=tr('إرجاع'))
        if reply != QMessageBox.StandardButton.Yes:
            return
        source_file = str(e.get("source_file") or "")
        was_pending = any(r.get("file") == source_file for r in studio_core.pending_archives())
        try:
            studio_core.undo_relay(e)               # a still-waiting archive is simply dropped
        except studio_core.session_format.FormatChanged as exc:
            warn(self, tr('تعذر التراجع'), str(exc))
            return
        if dst_plan == "restart":
            _restart_in_background(self, dst_key, studio_core.remove_copy_later(e))
        if e.get("archived_source") and e.get("source_file") and key and key != studio_core.MAIN_KEY                 and not was_pending:                # never written: its window never hid it
            plan = studio_core.window_plan(key)
            source = Path(str(e["source_file"]))
            if plan == "restart":                   # an open window keeps it archived in memory
                _restart_in_background(self, key, lambda: studio_core.set_session_archived(source, False))
            elif plan == "later":
                notify(self, tr('إرجاع القديمة'), tr('تظهر في {0} عند إعادة تشغيله (فيه جلسة تعمل الآن).', src_name))
        self._show_history()

    # --- state --- #
    def _current_session(self) -> studio_core.CodeSessionEntry | None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self._sessions) or self.table.isRowHidden(row):
            return None
        return self._sessions[row]

    def _apply_filter(self, text: str) -> None:
        needle = text.strip().casefold()
        first_visible = -1
        for row, sess in enumerate(self._sessions):
            hay = f"{sess.title} {sess.cwd} {sess.source_name}".casefold()
            hidden = bool(needle) and needle not in hay
            self.table.setRowHidden(row, hidden)
            if not hidden and first_visible < 0:
                first_visible = row
        cur = self.table.currentRow()
        if (cur < 0 or self.table.isRowHidden(cur)) and first_visible >= 0:
            self.table.setCurrentCell(first_visible, 0)
        self._update_hint()

    def _sync_target(self, *, force: bool = False) -> None:
        """Never leave the session's own account as the destination; prefer the best ready one."""
        sess = self._current_session()
        current = self.target_combo.currentData()
        if sess is None or (not force and current != sess.source_key and self._ready.get(current)):
            return
        options = [s for s in self._snapshots if s.key != sess.source_key and self._ready.get(s.key)]
        best = studio_core.pick_best_account(options) or (options[0] if options else None)
        if best is not None:
            idx = self.target_combo.findData(best.key)
            if idx >= 0:
                self.target_combo.setCurrentIndex(idx)

    def _on_mode_changed(self, index: int) -> None:
        studio_core.set_studio_pref("relay_mode", int(index))
        self._update_hint()

    def _update_hint(self) -> None:
        sess = self._current_session()
        target = self._by_key.get(self.target_combo.currentData())
        mode = (self.mode_combo.currentData() or ("compact",))[0]
        compact = mode == "compact"
        for widget in (self.preview_btn, self.detail_label, self.detail_combo):
            widget.setVisible(compact)                    # a summary only exists in a compact move
        self.preview_btn.setEnabled(sess is not None and compact and not self._busy)
        ok = sess is not None and target is not None
        self._waits = False                               # "the same session" while it answers
        if sess is None:
            text = tr('اختر جلسة من القائمة.')
        elif target is None or target.key == sess.source_key:
            text, ok = tr('اختر حساباً غير الحساب الذي فيه الجلسة.'), False
        elif not self._ready.get(target.key):
            text, ok = tr('افتح تبويب Code في {0} مرة واحدة، ثم انقل إليه.', target.display_name), False
        elif mode == "compact":
            text = tr('ستبدأ «{0}» في {1} بملخص مضغوط.', sess.title, target.display_name)
        elif where := studio_core.busy_where(studio_core.session_runs(sess.cli_session_id)):
            if hasattr(self.parent(), "queue_move_when_idle"):
                # two accounts writing one conversation would split it: wait for the answer to end
                self._waits = True
                text = tr('الجلسة «{0}» تعمل الآن في {1}. «انقلها عند انتهائها» ينقلها كاملة وحدها حين تنتهي من ردّها، أو اختر ملخصاً مضغوطاً لتنقلها الآن.', sess.title, where)
            else:
                text, ok = studio_core.busy_message(sess.title, where) + " " + tr('أو انقلها الآن بملخص مضغوط.'), False
        else:
            text = tr('ستكمل «{0}» في {1}: المحادثة نفسها كاملة، بلا نسخ.', sess.title, target.display_name)
            if sess.raw_tokens >= 60_000:
                text += " " + tr('أول رسالة هناك تقرأها كلها (نحو {0:,} توكن).', sess.raw_tokens)
        if ok and self.archive_chk.isChecked() and sess.source_key == studio_core.MAIN_KEY:
            text += " " + archive_note("main", "")
        blocked = not ok and sess is not None and not self._busy
        if self._busy:
            text, ok = (tr('جارٍ تجهيز الملخص…') if mode == "compact" else tr('جارٍ فتحها في الحساب الآخر…')), False
        self.hint.setText(text)
        # a greyed-out button alone reads as broken: say why, in a colour that stands out
        self.hint.setStyleSheet(f"color:{'#F0B45A' if blocked or self._waits else '#B5AA9C'}; font-size:12px;")
        self.copy_btn.setText(tr('انقلها عند انتهائها') if self._waits else tr('نقل الجلسة'))
        self.copy_btn.setEnabled(ok)
        self.copy_btn.setToolTip(text if blocked else "")

    def _update_counter(self) -> None:
        if not self._distilled:
            self.counter.clear()
            return
        est = studio_core.estimate_relay_tokens(self.editor.toPlainText(),
                                                str(self._distilled.get("final_assistant_text") or ""))
        before = int(self._distilled.get("raw_tokens") or 0)
        text = tr('نحو {0:,} توكن بدل {1:,}', est, before) if before > est else tr('نحو {0:,} توكن', est)
        if not self._distilled.get("has_compact_summary"):
            text += "\n" + tr('لم تُضغط هذه الجلسة من قبل: لأدق نقل اكتب /compact فيها أولاً إن بقي في حسابها رصيد.')
        self.counter.setText(text)

    # --- actions --- #
    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        if busy:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        else:
            QApplication.restoreOverrideCursor()
        self._update_hint()

    def _run(self, fn, on_done) -> None:
        job = _Job(self)
        self._jobs.append(job)

        def finish(result) -> None:
            self._set_busy(False)
            self._jobs.remove(job)
            on_done(result)

        def failed(msg: str) -> None:
            self._set_busy(False)
            self._jobs.remove(job)
            warn(self, tr('تعذر النقل'), msg)

        job.done.connect(finish)
        job.failed.connect(failed)
        self._set_busy(True)
        job.start(fn)

    def _on_preview(self) -> None:
        sess = self._current_session()
        target = self._by_key.get(self.target_combo.currentData())
        if sess is None or target is None or self._busy or not self.preview_btn.isEnabled():
            return
        detail = self.detail_combo.currentData()
        key = (sess.cli_session_id, detail)

        def show() -> None:
            self.preview_title.setText(tr('الجلسة «{0}» إلى {1}', sess.title, target.display_name))
            self._update_counter()
            self._stack.setCurrentIndex(1)
            self.editor.setFocus()

        if self._preview_for == key and self._distilled is not None:
            show()
            return

        def loaded(distilled) -> None:
            self._distilled = distilled
            self._preview_for = key
            self.editor.setPlainText(str(distilled.get("seed_user_text") or ""))
            show()

        self._run(lambda: studio_core.prepare_compact_relay(sess, detail), loaded)

    def _on_copy(self, *, from_preview: bool) -> None:
        sess = self._current_session()
        if sess is None or self._busy:
            if sess is None:
                warn(self, tr('تنبيه'), tr('اختر جلسة أولاً.'))
            return
        target_key = self.target_combo.currentData()
        target = self._by_key.get(target_key)
        mode, model_ov, effort_ov = self.mode_combo.currentData()
        detail = self.detail_combo.currentData()
        distilled = None
        if from_preview and self._distilled is not None:
            seed = self.editor.toPlainText().strip()
            if not seed:
                warn(self, tr('تنبيه'), tr('الملخص فارغ.'))
                return
            distilled = dict(self._distilled, seed_user_text=seed)
            mode = "compact"

        target_name = target.display_name if target else target_key
        source = self._by_key.get(sess.source_key)
        source_name = source.display_name if source else sess.source_name
        if mode == "same" and getattr(self, "_waits", False):
            self.parent().queue_move_when_idle(sess, target_key)     # the studio watches it from the tray
            self.accept()
            return

        def archive_source(res: dict, delivery: str) -> None:
            archive_old_session(sess, res, delivery)

        def archive_feedback(res: dict) -> str:
            note = finish_archive(self, sess, target_key, res, source_name)
            return "\n" + note if note else ""

        def settings_feedback(res: dict) -> str:       # only when the model/effort could not be set
            note = studio_core.settings_note(str(res.get("model") or ""), str(res.get("effort") or ""),
                                             str(res.get("settings") or ""))
            return "\n" + note if note else ""

        def work(force: bool = False):
            # Either way the target's own Claude Desktop opens the conversation and lists it, with
            # no restart. Only if it does not take the link is the entry written the old way.
            if mode == "compact":
                res = studio_core.compact_relay_code_session(
                    sess, target_key, model_override=model_ov, effort_override=effort_ov,
                    distilled=distilled, detail=detail, force=force, write_entry=False)
                if res["status"] == "copied":                 # on the model and effort it ran on
                    res["delivery"], res["settings"] = studio_core.deliver_compact(res, target_key)
                    archive_source(res, str(res["delivery"]))
                return res["status"], int(res.get("raw_tokens") or 0), int(res.get("distilled_est_tokens") or 0), res
            res = studio_core.resume_in_account(sess, target_key)
            archive_source(res, str(res.get("status")))
            return "same", 0, 0, res

        def done(result) -> None:
            status, before, after, res = result
            if status == "same":
                delivery = str(res.get("status"))
                msg = (tr('الجلسة «{0}» مفتوحة الآن في {1}.', sess.title, target_name) if delivery == "opened"
                       else tr('نُقلت «{0}» إلى {1}.', sess.title, target_name))
                if res.get("source_open") and delivery != "not_opened" and res.get("archive") != "done":
                    msg += "\n" + tr('ما زالت مفتوحة في {0} أيضاً: أكملها في {1} فقط حتى لا تتفرّع.',
                                     source_name, target_name)
                msg += settings_feedback(res)
                msg += archive_feedback(res)
                self._finish_relay_feedback(msg, target_key, delivery)
                return
            if status == "already_exists":
                # Say WHICH copy is there: it is often an older snapshot under the source's old
                # auto-title, so "already moved" alone sent people looking for a session they could not find.
                text = tr('يوجد في {0} نسخة سابقة من هذه الجلسة باسم «{1}» ({2}).',
                          target_name, str(res.get("title") or sess.title), str(res.get("existing_created") or ""))
                if res.get("existing_archived"):
                    text += "\n" + tr('هذه النسخة مؤرشفة، لذلك لا تظهر في قائمة الجلسات.')
                if res.get("existing_stale"):
                    text += "\n" + tr('الجلسة الأصلية استمرت بعدها، فالنسخة قديمة.')
                text += "\n\n" + tr('نقلها من جديد بملخص محدّث؟')
                box = build_brand_box(self, "question", tr('موجودة مسبقاً'), text, QMessageBox.StandardButton.NoButton)
                again = box.addButton(tr('نقل من جديد'), QMessageBox.ButtonRole.AcceptRole)
                open_old = box.addButton(tr('فتح الموجودة'), QMessageBox.ButtonRole.ActionRole) if res.get("cli") else None
                box.addButton(tr('إلغاء'), QMessageBox.ButtonRole.RejectRole)
                box.setDefaultButton(again)
                motion_fx.run_dialog(box)
                if box.clickedButton() is again:
                    self._run(lambda: work(force=True), done)
                elif open_old is not None and box.clickedButton() is open_old:
                    try:
                        studio_core.open_session_in_account(target_key, str(res["cli"]))
                    except (OSError, RuntimeError, ValueError) as exc:
                        warn(self, tr('تعذر النقل'), str(exc))
                return
            if status != "copied":
                notify(self, tr('تم التخطي'), tr('هذه الجلسة محذوفة في الحساب الهدف.'))
                return
            delivery = str(res.get("delivery") or "opened")
            msg = (tr('نُقلت «{0}» إلى {1} وفُتحت هناك.', sess.title, target_name) if delivery == "opened"
                   else tr('نُقلت «{0}» إلى {1}.', sess.title, target_name))
            if before > after > 0:
                msg += "\n" + tr('نحو {0:,} توكن بدل {1:,}', after, before)
            msg += settings_feedback(res)
            msg += archive_feedback(res)
            self._stack.setCurrentIndex(0)
            self._distilled, self._preview_for = None, None
            self._finish_relay_feedback(msg, target_key, delivery)

        self._run(work, done)

    def _finish_relay_feedback(self, msg: str, target_key: str, delivery: str) -> None:
        """"opened": the target already shows the session, nothing left to click. "written": its
        Claude Desktop did not take the link, so the entry was added the old way and its window
        needs a restart (or a start). "not_opened": Main, which is never written to."""
        if delivery == "not_opened":
            target = self._by_key.get(target_key)
            msg += "\n\n" + tr('لم يفتحها {0} تلقائياً. في تبويب Code عنده، استخدم زر استيراد جلسات Claude Code (Import … CLI sessions).',
                                target.display_name if target else target_key)
            warn(self, tr('تنبيه'), msg)
            return
        box = build_brand_box(self, "information", tr('تم النقل'), msg + (
            "\n\n" + tr('أعد تشغيل نافذة الحساب لتظهر الجلسة.') if delivery == "written" else ""),
            QMessageBox.StandardButton.NoButton)
        box.check_mark()
        primary = None
        running = studio_core.account_running(target_key)       # hidden in the tray too: it needs the restart
        if delivery == "written":
            primary = box.addButton(tr('إعادة تشغيل الحساب') if running else tr('فتح الحساب'),
                                    QMessageBox.ButtonRole.AcceptRole)
        done = box.addButton(tr('تم'), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(primary or done)
        motion_fx.run_dialog(box)
        if primary is None or box.clickedButton() is not primary:
            return
        if running:
            _restart_in_background(self, target_key)
        else:
            opener = getattr(self.parent(), "_on_focus_or_launch", None)
            if callable(opener):
                opener(target_key)
            else:
                studio_core.focus_or_launch_account(target_key)


def quota_left_text(snap) -> str:
    """What an account has left, said the same way everywhere (tray, menus, the best-account bar):
    "باقي 57%" from its tighter window, or "ممتلئ · يتجدد بعد 2 س" when that window is used up;
    "" before its usage was read."""
    worst, _lbl, rst = studio_core.account_bottleneck(snap)
    if worst < 0:
        return ""
    if worst >= 95:
        return tr('ممتلئ · يتجدد {0}', studio_widgets.humanize_reset_ar(rst) if rst else tr('قريباً'))
    # "%" written before the number shows "98%" in an Arabic line with no direction mark (a mark is a
    # letter the UI font lacks: drawing one makes Qt open every font on the PC)
    return tr('باقي %{0}', f"{100 - worst:.0f}")


def _format_quota_chip(snap: studio_core.AccountSnapshot) -> tuple[str, str, str]:
    """Return (short_quota_text, badge_text, badge_style) using true 5h/7d bottleneck."""
    worst, lbl, rst = studio_core.account_bottleneck(snap)
    if worst < 0:
        return "", "", ""
    tag = f"{worst:.0f}% {lbl}"            # always the window: "61%" alone left "of what?"
    if worst >= 95:
        rst_str = studio_widgets.humanize_reset_ar(rst) if rst else tr('قريباً')
        return (
            tag,
            tr('ممتلئ ({0}) • يتجدد {1}', lbl, rst_str),
            "background:rgba(229,72,77,0.12); color:#F5A3A0; border:1px solid rgba(229,72,77,0.38);",
        )
    if worst >= 75:
        return (
            tag,
            tr('قريب من الحد ({0:.0f}%)', worst),
            "background:rgba(224,122,95,0.12); color:#F2A88F; border:1px solid rgba(224,122,95,0.38);",
        )
    return (
        tag,
        tr('متاح ({0:.0f}% متبقي)', 100 - worst) if worst > 0 else tr('متاح بالكامل (100%)'),
        "background:rgba(216,185,138,0.09); color:#E3C99E; border:1px solid rgba(216,185,138,0.28);",
    )


# --- Floating Always-On-Top Mini Switcher --------------------------------- #
class _AccountPill(QPushButton):
    """One account on the floating bar: icon and name, and at the far end what it has used. Name and usage
    are drawn apart: in one text an Arabic name takes the figures after it along, and "61% 7d" comes out
    scrambled."""

    INK = "#F4ECE1"
    GAP = 8                      # between name and usage

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.key = self.name = self.chip = self.usage = ""
        self.setIconSize(QSize(18, 18))
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def fill(self, snap: studio_core.AccountSnapshot) -> None:
        self.key, self.name = snap.key, studio_core.short_account_label(snap)
        self.chip, _, _ = _format_quota_chip(snap)
        self.setIcon(_account_icon(snap, 18))
        self.setAccessibleName(f"{self.name} {self.chip}".strip())
        about = "\n".join(line for line in (snap.account_label, quota_left_text(snap)) if line)
        self.setToolTip(tr('{0}\n{1}\nاضغط للتبديل إلى هذه النافذة', snap.display_name, about).replace("\n\n", "\n"))
        worst, _, _ = studio_core.account_bottleneck(snap)
        border = "rgba(244,78,56,0.70)" if worst >= 95 else "rgba(255,242,224,0.14)"
        style = (                                    # "left" is the side of the icon, in Arabic too
            f"QPushButton {{ border-image:none; min-width:0; background-color:rgba(255,255,255,0.05);"
            f" border:1px solid {border}; color:{self.INK}; border-radius:14px; padding:5px 12px 5px 8px;"
            f" text-align:left; font-size:12px; font-weight:700; }}"
            f"QPushButton:hover {{ background-color:rgba(233,120,81,0.16); border-color:rgba(233,120,81,0.55); }}"
        )
        if style != self.styleSheet():
            self.setStyleSheet(style)

    def show_name(self, on: bool) -> None:
        """Name and usage, or the percentage alone ("–" before the first reading)."""
        self.setText(self.name.replace("&", "&&") if on else "")
        usage = self.chip if on else self.chip.split(" ")[0] or "–"
        if usage != self.usage:
            self.usage = usage
            self.updateGeometry()
            self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        hint = super().sizeHint()
        if self.usage:
            hint += QSize(self.fontMetrics().horizontalAdvance(self.usage) + (self.GAP if self.text() else 0), 0)
        return hint

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)                    # the pill, the icon and the name
        p = QPainter(self)
        p.setPen(QColor(self.INK))
        rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        end = Qt.AlignmentFlag.AlignLeft if rtl else Qt.AlignmentFlag.AlignRight
        flags = int(Qt.TextFlag.TextForceLeftToRight) | int(Qt.AlignmentFlag.AlignVCenter) | int(end)
        p.drawText(self.rect().adjusted(13, 0, -13, 0), flags, self.usage)     # 13: the style's padding and border
        p.end()


class FloatingSwitcher(QWidget):
    """Compact always-on-top pill bar for 1-click switching between open/saved accounts.

    The window is always as big as its content, and the content takes the first form its screen has
    room for (`_fit`), so no account is ever cut or left out."""

    switch_requested = Signal(str)
    refresh_requested = Signal()
    show_studio_requested = Signal()

    # (names, lines, the studio button's label), widest first. The names go last: accounts share colours, so
    # an icon does not always say whose it is. A second line adds only 20 px to the height.
    FORMS = ((True, 1, True), (True, 2, True), (True, 2, False))
    RADIUS = 30                  # half of one line's height; with more lines the corners stay as they are

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setLayoutDirection(i18n.qt_direction())
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)    # glass pill, painted below
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips, True)       # it is used while another app is active
        self._drag_pos: QPoint | None = None
        self._placed = False
        self.form = self.FORMS[0]
        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(160)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_anim.finished.connect(self._after_fade)
        self._layout = QHBoxLayout(self)
        m = glass.MENU_SHADOW
        self._layout.setContentsMargins(m + 12, m + 7, m + 12, m + 7)
        self._layout.setSpacing(6)
        # not adjustSize(): that one stops at two thirds of the screen
        self._layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)

        self._mark = QLabel()
        self._mark.setPixmap(studio_widgets.load_asset_pixmap("studio_emblem.png", 18)
                             or svg_icons.svg_pixmap("layers", "#D97757", 15))
        self._mark.setFixedSize(20, 20)
        self._layout.addWidget(self._mark)
        self._pills: list[_AccountPill] = []
        self._grid = QGridLayout()
        self._grid.setSpacing(6)
        self._layout.addLayout(self._grid)
        self._refresh_btn = QPushButton()
        self._refresh_btn.setIcon(svg_icons.svg_icon("refresh", "#B5AA9C", 14))
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.setStyleSheet("min-width:0; padding:0 2px;")
        self._refresh_btn.clicked.connect(self.refresh_requested.emit)
        self._layout.addWidget(self._refresh_btn)
        self._studio_btn = QPushButton()
        self._studio_btn.setIcon(svg_icons.svg_icon("sliders", "#E9DFD2", 13))
        self._studio_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._studio_btn.setStyleSheet("min-width:0; padding:0 4px; font-size:11.5px;")
        self._studio_btn.clicked.connect(self.show_studio_requested.emit)
        self._layout.addWidget(self._studio_btn)

        # another scaling or resolution, a monitor gone: fit again, once Windows is done with its steps
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(400)
        self._settle.timeout.connect(self._fit)
        for screen in QApplication.screens():
            self._watch(screen)
        QApplication.instance().screenAdded.connect(self._watch)
        QApplication.instance().screenRemoved.connect(self._screens_changed)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        m = glass.MENU_SHADOW
        card = QRectF(self.rect()).adjusted(m, m, -m, -m)
        glass.paint_glass(p, card, min(card.height() / 2, self.RADIUS), shadow=m)
        p.end()

    def place_smartly(self) -> None:
        saved = studio_core.get_studio_pref("floating_pos")
        screen = QApplication.primaryScreen()
        # A saved spot on a monitor that is no longer attached would open the bar off-screen.
        if (isinstance(saved, list) and len(saved) == 2 and all(isinstance(v, int) for v in saved)
                and QApplication.screenAt(QPoint(saved[0] + 20, saved[1] + 20)) is not None):
            self.move(saved[0], saved[1])
        elif not self._placed and screen:
            geo = screen.availableGeometry()
            x = geo.right() - self.width() - 24
            y = geo.bottom() - self.height() - 24
            self.move(max(geo.center().x() - self.width() // 2, x), max(geo.top() + 12, y))
        self._placed = True
        self._fit()                 # that spot may be on another screen, or too near an edge for today's accounts

    # --- size and place --- #
    def _area(self) -> QRect | None:
        """The free part of the screen the bar is on; None while no monitor is attached."""
        screen = QApplication.screenAt(self.geometry().center()) or self.screen() or QApplication.primaryScreen()
        return screen.availableGeometry() if screen else None

    def _arrange(self, names: bool, lines: int, label: bool) -> int:
        """Lay the bar out in this form, without resizing the window yet; returns the width it takes."""
        columns = max(1, -(-len(self._pills) // lines))
        for i, pill in enumerate(self._pills):
            pill.show_name(names)
            self._grid.addWidget(pill, i // columns, i % columns)
        self._studio_btn.setText(" " + tr('لوحة التحكم') if label else "")      # Qt leaves 2 px after an icon
        self._studio_btn.setToolTip("" if label else tr('لوحة التحكم'))
        self._layout.invalidate()                    # moving a pill inside the grid alone does not reach the bar's layout
        return self._layout.totalSizeHint().width()

    def _fit(self) -> None:
        """Take the first form that is not wider than the screen, and stay on it: the accounts with their names
        on one line, else on two, else icons and percentages on two lines or more (the tooltips say the rest)."""
        area = self._area()
        if area is None:
            return
        forms = [*self.FORMS, *((False, lines, False) for lines in range(2, max(2, len(self._pills)) + 1))]
        # Back to a wider form only with room to spare: a "9%" that turns "10%" must not flip it to and fro.
        now = forms.index(self.form) if self.form in forms else 0
        for i, form in enumerate(forms):
            if self._arrange(*form) + (40 if i < now else 0) <= area.width():
                break
        self.form = form
        was = self.geometry()
        self._layout.activate()
        if self._drag_pos is not None:
            return
        # Grow away from the nearest edges, so a bar at the right or at the bottom stays there. Only the
        # shadow may reach past the screen.
        m, mid = glass.MENU_SHADOW, area.center()
        x = was.x() if was.center().x() <= mid.x() else was.right() + 1 - self.width()
        y = was.y() if was.center().y() <= mid.y() else was.bottom() + 1 - self.height()
        self.move(max(area.left() - m, min(x, area.right() + 1 + m - self.width())),
                  max(area.top() - m, min(y, area.bottom() + 1 + m - self.height())))

    def _watch(self, screen) -> None:
        screen.availableGeometryChanged.connect(self._screens_changed)
        self._screens_changed()

    def _screens_changed(self) -> None:
        if self.isVisible():
            self._settle.start()

    def show_smooth(self) -> None:
        self.place_smartly()
        self._fade_anim.stop()
        was_visible = self.isVisible()
        self.setWindowOpacity(1.0)
        self.show()
        if not was_visible:
            motion_fx.window_in(self, rise=-14, ms=260)      # drops in from just above its spot

    def leaving(self) -> bool:
        return self._fade_anim.state() == QAbstractAnimation.State.Running

    def hide_smooth(self) -> None:
        """Fade out, then hide; showing it again mid-fade brings it straight back."""
        self._fade_anim.stop()
        if not motion_fx.on() or not self.isVisible():
            self.hide()
            return
        self._fade_anim.setStartValue(self.windowOpacity())
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.start()

    def _after_fade(self) -> None:
        if self.windowOpacity() < 0.05:
            self.hide()
            self.setWindowOpacity(1.0)

    def update_accounts(self, snapshots: list[studio_core.AccountSnapshot]) -> None:
        """Show these accounts. The pills themselves stay: a refresh only changes what they say, so it
        never takes one away from under the pointer."""
        self._layout.setEnabled(False)               # one new size at the end, not one for every pill
        while len(self._pills) > len(snapshots):
            gone = self._pills.pop()
            gone.hide()
            gone.deleteLater()
        while len(self._pills) < len(snapshots):
            self._pills.append(self._new_pill())
        for pill, snap in zip(self._pills, snapshots):
            pill.fill(snap)
        self._mark.setToolTip(tr('اسحب لتغيير مكان الشريط'))
        self._refresh_btn.setToolTip(tr('تحديث الاستهلاك'))
        self._refresh_btn.setAccessibleName(tr('تحديث الاستهلاك'))
        self._studio_btn.setAccessibleName(tr('لوحة التحكم'))
        self._layout.setEnabled(True)
        self._fit()

    def _new_pill(self) -> _AccountPill:
        pill = _AccountPill(self)
        pill.clicked.connect(lambda: self.switch_requested.emit(pill.key))
        # On a bar that is already on screen a new child stays hidden until later, and the layout counts
        # no hidden one: measured then, the bar shrank to nothing at every refresh.
        pill.show()
        return pill

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_pos is not None:
            self._drag_pos = None
            self._fit()             # it may have been dropped over an edge, or on a screen with less room
            pos = self.pos()
            studio_core.set_studio_pref("floating_pos", [pos.x(), pos.y()])


# --- Account Card Widget --------------------------------------------------- #
class AccountCard(QFrame):
    """Grid card: identity on top, the two quota rings as the focal point, actions at the bottom."""

    focus_clicked = Signal(str)
    signin_clicked = Signal(str)
    close_clicked = Signal(str)
    alias_clicked = Signal(str)
    rename_clicked = Signal(str)
    delete_clicked = Signal(str)
    color_clicked = Signal(str)
    open_folder_clicked = Signal(str)

    def __init__(
        self,
        snap: studio_core.AccountSnapshot,
        *,
        is_recommended: bool = False,
        prev_pcts: dict[str, float] | None = None,
        animate_gauges: bool = False,
    ):
        super().__init__()
        self.snap = snap
        self.setObjectName("AccountCard")
        self.setProperty("recommended", is_recommended)
        self.setMinimumWidth(320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.setLayoutDirection(i18n.qt_direction())

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        # Identity: dot + name (+ best tag) / account line / state
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(studio_widgets.StatusPulseDot(snap.color_hex, snap.running, parent=self), 0, Qt.AlignmentFlag.AlignTop)
        title_box = QVBoxLayout()
        title_box.setSpacing(3)
        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        name_lbl = QLabel(snap.display_name)
        name_lbl.setStyleSheet("font-size:16px; font-weight:700; color:#FBF6EE;")
        name_lbl.setText(name_lbl.fontMetrics().elidedText(snap.display_name, Qt.TextElideMode.ElideMiddle, 190))
        name_lbl.setMinimumWidth(40)
        name_lbl.setToolTip(snap.display_name)
        name_row.addWidget(name_lbl)
        if is_recommended:
            rec_tag = QLabel(tr('★  الأنسب الآن'))
            rec_tag.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            rec_tag.setStyleSheet(
                "background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #E6CBA0,stop:1 #C9A574); color:#22180C; "
                "border-radius:9px; padding:2px 8px; font-size:11px; font-weight:700;"
            )
            name_row.addWidget(rec_tag, 0, Qt.AlignmentFlag.AlignVCenter)
        name_row.addStretch()
        title_box.addLayout(name_row)

        sub_parts = []
        if snap.account_label and snap.account_label != snap.display_name:
            sub_parts.append(snap.account_label)
        elif not snap.account_label:
            sub_parts.append(tr('مسجّل الدخول') if snap.signed_in else tr('غير مسجّل الدخول بعد'))
        if snap.is_main:
            sub_parts.append(tr('الرئيسي • محمي'))
        elif snap.display_name != snap.key:
            sub_parts.append(tr('ملف: {0}', snap.key))
        sub_lbl = QLabel(" • ".join(sub_parts))
        sub_lbl.setStyleSheet("font-size:12px; color:#B5AA9C;")
        sub_lbl.setToolTip(snap.status_note)
        title_box.addWidget(sub_lbl)
        top.addLayout(title_box, 1)

        if snap.running and snap.window_count > 0:
            state_txt = tr('مفتوح') if snap.window_count == 1 else tr('مفتوح • {0} نوافذ', snap.window_count)
            state_style = "background:rgba(244,236,225,0.06); color:#F4ECE1; border:1px solid rgba(244,236,225,0.16);"
        elif snap.running:
            state_txt = tr('يعمل بلا نافذة')
            state_style = "background:rgba(244,236,225,0.04); color:#CFC4B6; border:1px solid rgba(244,236,225,0.10);"
        else:
            state_txt = tr('مغلق')
            state_style = "background:transparent; color:#8A8074; border:1px solid rgba(244,236,225,0.07);"
        pill = QLabel(state_txt)
        pill.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        pill.setStyleSheet(f"{state_style} border-radius:11px; padding:3px 10px; font-size:11.5px; font-weight:600;")
        top.addWidget(pill, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(top)

        # Focal point: the quota rings (or a clear message in the same slot)
        body = QFrame()
        body.setObjectName("RingWell")
        body.setStyleSheet(
            "QFrame#RingWell { background-color:#0C0E12; border:1px solid rgba(244,230,210,0.05); border-radius:13px; }"
        )
        body.setMinimumHeight(178)
        body_l = QVBoxLayout(body)
        body_l.setContentsMargins(12, 12, 12, 10)
        body_l.setSpacing(8)
        if snap.rows:
            rings = QHBoxLayout()
            rings.setSpacing(6)
            rings.addStretch()
            prev = prev_pcts or {}
            for label, pct, reset_iso in snap.rows[:3]:
                rings.addWidget(
                    studio_widgets.QuotaArcWidget(
                        label, pct, reset_iso,
                        start_pct=prev.get(label, 0.0 if animate_gauges else pct),
                        animate=animate_gauges, parent=body,
                    )
                )
                rings.addStretch()
            body_l.addLayout(rings)
            _, avail_txt, avail_style = _format_quota_chip(snap)
            if avail_txt:
                avail = QLabel(avail_txt)
                avail.setAlignment(Qt.AlignmentFlag.AlignCenter)
                avail.setStyleSheet(f"{avail_style} border-radius:10px; padding:3px 10px; font-size:11.5px; font-weight:600;")
                avail.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
                body_l.addWidget(avail, 0, Qt.AlignmentFlag.AlignHCenter)
        else:
            if snap.usage_error or snap.login_issue:
                import studio_quick

                msg, color = studio_quick.usage_error_text(snap.usage_error, studio_quick.auth_expired(snap)), "#F0B45A"
            elif snap.signed_in and snap.usage_fetched:
                msg, color = tr('لا توجد قيود 5h / 7d مفعّلة على هذه الخطة'), "#B5AA9C"
            elif snap.signed_in:
                msg, color = tr('اضغط «تحديث الاستهلاك» لقراءة حد الـ 5 ساعات والأسبوع'), "#B5AA9C"
            else:
                msg, color = tr('سجّل الدخول في هذا الحساب لعرض الاستهلاك'), "#B5AA9C"
            hint = QLabel(msg)
            hint.setWordWrap(True)
            hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            hint.setStyleSheet(f"font-size:12.5px; color:{color};")
            body_l.addStretch()
            body_l.addWidget(hint)
            body_l.addStretch()
        root.addWidget(body)

        # Actions
        actions = QHBoxLayout()
        actions.setSpacing(8)
        open_btn = QPushButton(tr('الانتقال للنافذة') if snap.running else tr('فتح الحساب'))
        if is_recommended:
            open_btn.setObjectName("GoldBtn")
            open_btn.setIcon(svg_icons.svg_icon("external", "#22180C", 14))
        else:
            open_btn.setIcon(svg_icons.svg_icon("external", "#E9DFD2", 14))
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.clicked.connect(lambda: self.focus_clicked.emit(snap.key))
        actions.addWidget(open_btn, 1)

        if not snap.is_main and not snap.signed_in:
            signin_btn = QPushButton(tr('تسجيل الدخول'))
            signin_btn.setIcon(svg_icons.svg_icon("link", "#E9DFD2", 14))
            signin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            signin_btn.clicked.connect(lambda: self.signin_clicked.emit(snap.key))
            actions.addWidget(signin_btn)

        if snap.running:
            close_btn = QPushButton()
            close_btn.setIcon(svg_icons.svg_icon("close", "#CFC4B6", 14))
            close_btn.setToolTip(tr('إغلاق النافذة (بدون تسجيل خروج)'))
            close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            close_btn.clicked.connect(lambda: self.close_clicked.emit(snap.key))
            actions.addWidget(close_btn)

        more_btn = QPushButton()
        more_btn.setIcon(svg_icons.svg_icon("more", "#CFC4B6", 15))
        more_btn.setToolTip(tr('خيارات'))
        more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        menu = glass.GlassMenu(more_btn)
        menu.setLayoutDirection(i18n.qt_direction())
        act_alias = QAction(svg_icons.svg_icon("tag", "#E9DFD2", 14), tr('تغيير الاسم المختصر'), menu)
        act_alias.triggered.connect(lambda: self.alias_clicked.emit(snap.key))
        menu.addAction(act_alias)
        act_folder = QAction(svg_icons.svg_icon("folder", "#E9DFD2", 14), tr('فتح مجلد البيانات'), menu)
        act_folder.triggered.connect(lambda: self.open_folder_clicked.emit(snap.key))
        if not snap.is_main:
            act_color = QAction(svg_icons.svg_icon("palette", snap.color_hex, 14), tr('تغيير الثيم'), menu)
            act_color.triggered.connect(lambda: self.color_clicked.emit(snap.key))
            act_signin = QAction(svg_icons.svg_icon("link", "#E9DFD2", 14), tr('تسجيل / تمرير رابط الدخول'), menu)
            act_signin.triggered.connect(lambda: self.signin_clicked.emit(snap.key))
            act_rename = QAction(svg_icons.svg_icon("rename", "#E9DFD2", 14), tr('إعادة تسمية مجلد البروفايل'), menu)
            act_rename.triggered.connect(lambda: self.rename_clicked.emit(snap.key))
            act_delete = QAction(svg_icons.svg_icon("trash", "#F08A7A", 14), tr('حذف الحساب المعزول'), menu)
            act_delete.triggered.connect(lambda: self.delete_clicked.emit(snap.key))
            for act in (act_color, act_signin, act_rename, act_folder):
                menu.addAction(act)
            menu.addSeparator()
            menu.addAction(act_delete)
        else:
            menu.addAction(act_folder)
        more_btn.setMenu(menu)
        actions.addWidget(more_btn)
        root.addLayout(actions)


class EmptyStateCard(QFrame):
    """Shown when only the main account exists: invites adding the second one."""

    add_clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("AccountCard")
        self.setLayoutDirection(i18n.qt_direction())
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 18)
        lay.setSpacing(8)
        art = QLabel()
        pix = studio_widgets.load_asset_pixmap("empty_state.png", 260)
        if pix is not None:
            art.setPixmap(pix)
        art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(art)
        t = QLabel(tr('أضف حسابك الثاني'))
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t.setStyleSheet("font-size:16px; font-weight:700; color:#F4E6D2;")
        lay.addWidget(t)
        d = QLabel(tr('كل حساب يفتح بنسخة Claude Desktop الرسمية المعزولة، والرئيسي يبقى محمياً.'))
        d.setWordWrap(True)
        d.setAlignment(Qt.AlignmentFlag.AlignCenter)
        d.setStyleSheet("font-size:12px; color:#B5AA9C;")
        lay.addWidget(d)
        btn = QPushButton(tr('إضافة حساب'))
        btn.setObjectName("PrimaryBtn")
        btn.setIcon(svg_icons.svg_icon("plus", "#24140D", 15))
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(self.add_clicked.emit)
        lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignHCenter)


_INSTANCE_SOCKET_NAME = "ClaudeAccountStudio_IPC_v1"
_POLL_VISIBLE_MS = 8000
_POLL_HIDDEN_MS = 30000
_USAGE_VISIBLE_MS = 180000   # live usage while the studio or its floating bar is on screen


def _plan_tick(ends: float) -> tuple:
    """Changes whenever the card's countdown to the plan's end does: each day, each hour, and each
    minute of the last hour."""
    if not ends:
        return ()
    left = ends - time.time()
    return (int(ends), studio_core.days_until(ends),
            -1 if left <= 0 else int(left // 3600) if left >= 3600 else -2 - int(left // 60))


def _snapshots_signature(snapshots: list[studio_core.AccountSnapshot]) -> tuple:
    """Everything the UI shows; equal signatures mean nothing needs repainting."""
    return tuple(
        (
            s.key, s.display_name, s.color_hex, s.running, s.window_count, s.signed_in,
            s.account_label, tuple((l, round(float(p), 1), r) for l, p, r in s.rows),
            s.usage_error, s.login_issue, s.usage_fetched, s.user_note,
            s.plan, s.sub_status, _plan_tick(s.sub_ends), s.sub_renews, s.sub_manual,
        )
        for s in snapshots
    )


# --- Main Studio Window ---------------------------------------------------- #
class StudioWindow(QMainWindow):
    _version_ready = Signal(str)
    _account_closed = Signal(str)

    def _lookup_version(self) -> None:
        try:
            exe = engine.find_app_exe(app=engine.CLAUDE)
            self._version_ready.emit(engine.app_version(exe) if exe else tr('غير مثبت'))
        except Exception:
            pass

    def __init__(self, *, enable_tray: bool = True):
        super().__init__()
        app = QApplication.instance()
        if isinstance(app, QApplication) and not app.styleSheet():
            app.setStyleSheet(APP_STYLESHEET)
        self.setWindowTitle(tr('Cladx Switcher — التبديل الآمن بين حسابات Claude Desktop'))
        self.setMinimumSize(1020, 680)
        self.resize(1140, 790)
        self.setLayoutDirection(i18n.qt_direction())
        self._icon = studio_widgets.build_studio_app_icon()
        self.setWindowIcon(self._icon)

        self._snapshots: list[studio_core.AccountSnapshot] = []
        self._last_usage: dict[str, tuple[str, list[tuple[str, float, str]], str, bool, str]] = {}
        self._prev_pcts: dict[tuple[str, str], float] = {}
        self._refresh_thread: threading.Thread | None = None
        self._refresh_worker: RefreshWorker | None = None
        self._pending_usage_refresh = False
        self._quitting = False
        self._tray_notified_once = False
        self._best_key: str | None = None
        self._spin_angle = 0
        self._last_sig: tuple | None = None
        self._cards_dirty = True
        self._limit_seen: set[str] = set()
        self._alerted: set[tuple] = set()        # (key, window, reset) already announced as near the limit
        self._full_keys: set[str] = set()        # accounts last seen at their limit
        self._quota_primed = False               # first usage reading only sets the baseline, silently
        self._tray_click: tuple | None = None    # what clicking the last notification does
        self._tray_shown: list[tuple] = []       # (when shown, its action) for notices not answered yet
        self._reminded: set[tuple] = set()       # (key, day) sign-in reminders already shown
        self._autopilot_busy = False             # one automatic move at a time
        self._toast = None                       # the autopilot card on screen, if any
        self._toast_cli = ""                     # ...and the session it is about
        self._limit_snoozed: dict[str, float] = {}   # session -> when the user said Cancel to it
        self._idle_moves: dict[str, tuple] = {}      # session -> (session, target key, since): moves
        self._idle_checking = False                  # that wait for the session to finish answering
        self._idle_timer = QTimer(self)
        self._idle_timer.setInterval(IDLE_POLL_MS)
        self._idle_timer.timeout.connect(self._check_idle_moves)
        self._waiting: dict[str, tuple[str, str]] = {}   # account -> (session, title) stopped there, not moved
        self._locked = False                     # PIN lock engaged (set again whenever the studio hides)

        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(35)
        self._spin_timer.timeout.connect(self._advance_refresh_spinner)

        self.floating = FloatingSwitcher()
        self.floating.switch_requested.connect(self._on_focus_or_launch)
        self.floating.refresh_requested.connect(lambda: self.refresh_accounts(fetch_usage=True))
        self.floating.show_studio_requested.connect(self._bring_studio_front)

        self._account_closed.connect(self._after_account_closed)
        self._build_ui()
        self._bind_shortcuts()
        self._tray: QSystemTrayIcon | None = None
        if enable_tray and QSystemTrayIcon.isSystemTrayAvailable():
            self._init_tray()

        import window_badges                     # each account's name / "move" button on its own Claude window
        import window_titles                     # and its name as the window's title (taskbar, Alt+Tab)

        self._badges = window_badges.WindowBadges(self, self._badge_labels, studio_core.find_profile_windows,
                                                  on_move=self._move_from_window)
        self._titles = window_titles.WindowTitles(self, self._badge_labels, studio_core.find_profile_windows)
        import gpt_accounts                      # the same for each ChatGPT account's window

        self._gpt_titles = window_titles.WindowTitles(self, gpt_accounts.title_labels, gpt_accounts.find_windows,
                                                      default_title="ChatGPT", is_app_window=gpt_accounts.app_window)
        self._window_menu_busy = False
        QTimer.singleShot(1500, self.set_window_badges)
        QTimer.singleShot(1800, self.set_window_titles)
        QTimer.singleShot(2200, self.sync_claude_notices)
        QTimer.singleShot(2400, studio_core.archive_on_move)   # on by default from 1.0.8 (once)

        self.refresh_accounts(fetch_usage=False, use_disk_cache=True)
        # Auto-fetch live usage gently on startup + periodic local poll + gentle 3-min quota refresh
        self._startup_timer = QTimer(self)
        self._startup_timer.setSingleShot(True)
        self._startup_timer.timeout.connect(lambda: self.refresh_accounts(fetch_usage=True))
        self._startup_timer.start(400)
        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(lambda: self.refresh_accounts(fetch_usage=False, use_disk_cache=False))
        self._poll_timer.start(8000)
        self._usage_timer = QTimer(self)
        self._usage_timer.timeout.connect(lambda: self.refresh_accounts(fetch_usage=True))
        self._usage_timer.start(self._usage_visible_ms())
        self._warmup_timer = QTimer(self)
        self._warmup_timer.timeout.connect(self._warmup_tick)
        self._warmup_timer.start(60_000)
        # shared session library: every session in every account (off unless chosen in Settings)
        self._shared_busy = False
        self._shared_synced.connect(self._on_shared_synced)
        self._shared_timer = QTimer(self)
        self._shared_timer.timeout.connect(self.sync_shared_sessions)
        self._shared_timer.start(45_000)
        QTimer.singleShot(3000, self.sync_shared_sessions)
        # sessions that finish answering: told by the studio itself, with the account's name and icon
        import session_done

        self._done_watch = session_done.Watcher()
        self._done_timer = QTimer(self)
        self._done_timer.timeout.connect(self._check_finished_sessions)
        self._done_timer.start(session_done.POLL_MS)
        self._hotkeys = None
        QTimer.singleShot(0, self.apply_global_hotkeys)
        self._update_release = None
        self._update_busy: float | None = None       # download progress while updating, else None
        self._update_found.connect(self._on_update_found)
        self._update_gone.connect(self._on_update_gone)
        self._update_progress.connect(self._on_update_progress)
        self._update_ready.connect(self._on_update_ready)
        self._update_none.connect(self._on_update_none)
        QTimer.singleShot(0, self._restore_update)
        QTimer.singleShot(20_000, self._check_for_update)
        self._update_timer = QTimer(self)            # an app that lives in the tray for days still asks daily
        self._update_timer.timeout.connect(self._check_for_update)
        self._update_timer.start(UPDATE_POLL_MS)
        QTimer.singleShot(900, self._maybe_welcome)
        self._ask_reports_on_show = False
        QTimer.singleShot(4000, self._check_reports)     # after the welcome guide, off the first paint
        QTimer.singleShot(15_000, self._ensure_warmup_task)
        import studio_features

        self._locked = studio_features.pin_enabled()

    # --- view hooks (the QML window in studio_quick.py overrides these) --- #
    def _set_status(self, text: str) -> None:
        self.status_lbl.setText(text)

    def _set_refreshing(self, busy: bool) -> None:
        self.refresh_btn.setEnabled(not busy)
        if busy:
            self._spin_timer.start()
        else:
            self._spin_timer.stop()
            self._spin_angle = 0
            self.refresh_btn.setIcon(svg_icons.svg_icon("refresh", "#E9DFD2", 15))

    def _advance_refresh_spinner(self) -> None:
        self._spin_angle = (self._spin_angle + 20) % 360
        self.refresh_btn.setIcon(svg_icons.svg_icon("refresh", "#B5AA9C", 15, self._spin_angle))

    def _bind_shortcuts(self) -> None:
        QShortcut(QKeySequence("F5"), self, activated=lambda: self.refresh_accounts(fetch_usage=True))
        QShortcut(QKeySequence("Ctrl+R"), self, activated=lambda: self.refresh_accounts(fetch_usage=True))
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self._on_add_account)
        QShortcut(QKeySequence("Ctrl+Shift+R"), self, activated=self._on_open_relay)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._toggle_floating)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self._on_open_settings)
        QShortcut(QKeySequence("Ctrl+H"), self, activated=self._on_open_history)

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(18, 16, 18, 14)
        main_layout.setSpacing(11)

        # Header card with sculpted studio mark + vector controls
        header = QFrame()
        header.setObjectName("HeaderCard")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(14, 12, 14, 12)
        h_layout.setSpacing(10)

        self._emblem = studio_widgets.AnimatedEmblemWidget("studio_emblem.png", 44, parent=header)
        h_layout.addWidget(self._emblem)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel(studio_core.APP_NAME)
        title.setStyleSheet(
            'font-size:21px; font-weight:700; '
            "color:#F4E6D2; letter-spacing:-0.3px;"
        )
        # Looking up the MSIX install runs PowerShell (~0.6 s): do it off the UI thread.
        sub = QLabel(tr('استهلاك 1:1 مطابق لـ Claude Desktop'))
        self._version_lbl = sub
        self._version_ready.connect(lambda v: sub.setText(tr('إصدار v{0}  •  استهلاك 1:1 مطابق لـ Claude Desktop', v)))
        threading.Thread(target=self._lookup_version, daemon=True).start()
        sub.setStyleSheet("font-size:12px; color:#B5AA9C;")
        title_col.addWidget(title)
        title_col.addWidget(sub)
        h_layout.addLayout(title_col, 1)

        self.refresh_btn = QPushButton(tr('تحديث الاستهلاك'))
        self.refresh_btn.setIcon(svg_icons.svg_icon("refresh", "#E9DFD2", 15))
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.setToolTip(tr('اختصار: F5 أو Ctrl+R'))
        self.refresh_btn.clicked.connect(lambda: self.refresh_accounts(fetch_usage=True))
        h_layout.addWidget(self.refresh_btn)

        relay_btn = QPushButton(tr('نقل جلسات Code'))
        relay_btn.setIcon(svg_icons.svg_icon("relay", "#E9DFD2", 15))
        relay_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        relay_btn.setToolTip(tr('اختصار: Ctrl+Shift+R'))
        relay_btn.clicked.connect(self._on_open_relay)
        h_layout.addWidget(relay_btn)

        self.float_btn = QPushButton(tr('الشريط العائم'))
        self.float_btn.setIcon(svg_icons.svg_icon("layers", "#E9DFD2", 15))
        self.float_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.float_btn.setToolTip(tr('اختصار: Ctrl+F'))
        self.float_btn.clicked.connect(self._toggle_floating)
        h_layout.addWidget(self.float_btn)

        tools_btn = QPushButton(tr('أدوات ▾'))
        tools_btn.setIcon(svg_icons.svg_icon("sliders", "#E9DFD2", 15))
        tools_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        tmenu = glass.GlassMenu(tools_btn)
        tmenu.setLayoutDirection(i18n.qt_direction())
        act_sc = QAction(svg_icons.svg_icon("pin", "#E9DFD2", 14), tr('إنشاء اختصار على سطح المكتب'), tmenu)
        act_sc.triggered.connect(self._on_create_shortcut)
        act_keys = QAction(svg_icons.svg_icon("keyboard", "#E9DFD2", 14), tr('اختصارات لوحة المفاتيح'), tmenu)
        act_keys.triggered.connect(self._on_show_shortcuts)
        act_set = QAction(svg_icons.svg_icon("settings", "#E9DFD2", 14), tr('الإعدادات'), tmenu)
        act_set.triggered.connect(self._on_open_settings)
        act_hist = QAction(svg_icons.svg_icon("chart", "#E9DFD2", 14), tr('سجل الاستهلاك'), tmenu)
        act_hist.triggered.connect(self._on_open_history)
        tmenu.addAction(act_set)
        tmenu.addAction(act_hist)
        tmenu.addSeparator()
        tmenu.addAction(act_sc)
        tmenu.addAction(act_keys)
        tools_btn.setMenu(tmenu)
        h_layout.addWidget(tools_btn)

        add_btn = QPushButton(tr('إضافة حساب'))
        add_btn.setObjectName("PrimaryBtn")
        add_btn.setIcon(svg_icons.svg_icon("plus", "#24140D", 15))
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.setToolTip(tr('اختصار: Ctrl+N'))
        add_btn.clicked.connect(self._on_add_account)
        h_layout.addWidget(add_btn)
        main_layout.addWidget(header)

        # Smart Recommendation + Focus Toggle Row
        rec_bar = QFrame()
        rec_bar.setObjectName("BestBar")
        r_layout = QHBoxLayout(rec_bar)
        r_layout.setContentsMargins(12, 9, 12, 9)
        r_layout.setSpacing(10)

        rec_art = QLabel()
        rec_pix = studio_widgets.load_asset_pixmap("vault_shield.png", 26) or svg_icons.svg_pixmap("shield", "#D8B98A", 20)
        rec_art.setPixmap(rec_pix)
        rec_art.setFixedSize(28, 28)
        r_layout.addWidget(rec_art)

        self._rec_lbl = QLabel(tr('جاري تحليل رصيد الحسابات لتحديد الأنسب الآن...'))
        self._rec_lbl.setWordWrap(True)
        self._rec_lbl.setStyleSheet("color:#E9D6B5; font-size:12.5px; font-weight:600;")
        r_layout.addWidget(self._rec_lbl, 1)

        self._focus_chk = QCheckBox(tr('تصغير النوافذ الأخرى تلقائياً'))
        self._focus_chk.setChecked(bool(studio_core.get_studio_pref("auto_minimize_others", True)))
        self._focus_chk.setCursor(Qt.CursorShape.PointingHandCursor)
        self._focus_chk.setStyleSheet("color:#CFC4B6; font-size:12px;")
        self._focus_chk.toggled.connect(lambda val: studio_core.set_studio_pref("auto_minimize_others", bool(val)))
        r_layout.addWidget(self._focus_chk)

        self._rec_btn = QPushButton(tr('التبديل للأفضل الآن'))
        self._rec_btn.setObjectName("GoldBtn")
        self._rec_btn.setIcon(svg_icons.svg_icon("zap", "#22180C", 14))
        self._rec_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._rec_btn.setVisible(False)
        self._rec_btn.clicked.connect(self._on_switch_best)
        r_layout.addWidget(self._rec_btn)
        main_layout.addWidget(rec_bar)

        # Scrollable cards area
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.viewport().setObjectName("CardsViewport")
        self._cards_host = QWidget()
        self._cards_host.setObjectName("CardsHost")
        self._cards_layout = QGridLayout(self._cards_host)
        self._cards_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._cards_layout.setContentsMargins(0, 2, 0, 2)
        self._cards_layout.setHorizontalSpacing(12)
        self._cards_layout.setVerticalSpacing(12)
        self._cards: list[QWidget] = []
        self._grid_cols = 0
        self._scroll = scroll
        scroll.setWidget(self._cards_host)
        main_layout.addWidget(scroll, 1)

        # Footer status + clean shield mark
        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.status_lbl = QLabel(tr('جاهز.'))
        self.status_lbl.setStyleSheet("color:#B5AA9C; font-size:12px;")
        footer.addWidget(self.status_lbl, 1)

        sh_mini = QLabel()
        sh_mini.setPixmap(svg_icons.svg_pixmap("shield", "#8A8074", 13))
        footer.addWidget(sh_mini)
        note_lbl = QLabel(tr('الرئيسي محمي • Cowork VM على الرئيسي فقط • Chat وCode وMCP في كل الحسابات'))
        note_lbl.setStyleSheet("color:#8A8074; font-size:11.5px;")
        footer.addWidget(note_lbl)
        main_layout.addLayout(footer)

    def _init_tray(self) -> None:
        tray_pix = studio_widgets.load_asset_pixmap("tray_mark.png", 32)
        self._tray = QSystemTrayIcon(QIcon(tray_pix) if tray_pix is not None else self._icon, self)
        self._tray.setToolTip(studio_core.APP_NAME)
        self._tray_menu = glass.GlassMenu()
        self._tray_menu.aboutToShow.connect(self._on_tray_menu_opening)
        self._tray_menu.aboutToHide.connect(lambda: QTimer.singleShot(0, self._on_tray_menu_closed))
        self._tray.setContextMenu(self._tray_menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.messageClicked.connect(self._on_tray_message_clicked)
        self._tray.show()

    def _tray_signature(self) -> tuple:
        """Everything the tray menu shows; an equal signature means it is still right. What its
        submenus read when they open (recent sessions, ChatGPT accounts) is not in it."""
        import studio_features

        def icon(snap) -> tuple:
            picture = studio_core.profile_picture_path(studio_core.MAIN_KEY if snap.is_main else snap.key)
            try:
                return snap.color_hex, picture.stat().st_mtime_ns
            except OSError:                                  # no picture of its own: the theme's tile
                return snap.color_hex, 0

        best = studio_core.pick_best_account(self._snapshots)
        return (
            i18n.current(), self.update_label(), getattr(self, "_update_busy", None) is None,
            getattr(self, "_rescue_count", 0),
            (best.key, studio_core.short_account_label(best)) if best else None,
            tuple((s.key, s.display_name, s.running, studio_core.account_bottleneck(s)[0], quota_left_text(s), icon(s))
                  for s in self._snapshots),
            self._has_gpt_accounts(), studio_features.autopilot_mode(), saved_relay_index(),
            tuple(sorted(studio_features.work_modes())),
        )

    def _on_tray_menu_opening(self) -> None:
        """A last look before it is on screen, so it never opens on something old; its recent
        sessions are read again the first time that submenu opens."""
        self._rebuild_tray_menu()
        recent = getattr(self, "_tray_recent", None)
        if recent is not None:
            recent.setProperty("filled", False)

    def _on_tray_menu_closed(self) -> None:
        """The rebuild that was asked for while the menu was open. Not inside the event loop of a window
        its own item opened: the next refresh, or the next opening, does it."""
        if getattr(self, "_tray_waiting", False) and QThread.currentThread().loopLevel() <= 1:
            self._rebuild_tray_menu()

    @staticmethod
    def _free_old_submenus(menu) -> None:
        """QMenu.clear() drops the items but keeps the submenus alive (about 0.5 MB for the tray's six).
        Freed only from the main event loop: deeper, a window opened from one of them may be waiting
        in that item's own call, and Qt goes back into the submenu after it. The next call frees them."""
        if QThread.currentThread().loopLevel() > 1:
            return
        shown = [act.menu() for act in menu.actions() if act.menu()]
        for sub in menu.findChildren(QMenu, options=Qt.FindChildOption.FindDirectChildrenOnly):
            if sub not in shown:
                sub.deleteLater()

    def _rebuild_tray_menu(self) -> None:
        """The tray menu: what is done every day on top (open the studio, the best account, the
        sessions that stopped on a limit, where you left off), then three groups (accounts, moving,
        everything else) and Quit. Twenty-three lines in one column used to spill into a second.
        Built again only when something it shows has changed, and never under the user's pointer: while
        it is open the rebuild waits for it to close."""
        if not self._tray:
            return
        m = self._tray_menu
        self._tray_waiting = m.isVisible() or any(sub.isVisible() for sub in m.findChildren(QMenu))
        if self._tray_waiting:
            return
        self._free_old_submenus(m)                                   # what an earlier rebuild had to leave
        sig = self._tray_signature()
        if sig == getattr(self, "_tray_sig", None):
            return
        self._tray_sig = None                                        # until it is whole again
        m.clear()
        self._free_old_submenus(m)
        if getattr(self, "_update_release", None) is not None:     # only when there is one
            upd = m.addAction(svg_icons.svg_icon("sparkle", "#E97851", 14), self.update_label())
            upd.setEnabled(getattr(self, "_update_busy", None) is None)
            upd.triggered.connect(self.start_update)
        self._add_rescue_action(m)                                   # only when sessions stopped on a limit
        show = m.addAction(glass.menu_icon("open_window") or svg_icons.svg_icon("layers", "#E3C99E", 14),
                           tr('افتح لوحة التحكم'))
        font = show.font()
        font.setBold(True)
        show.setFont(font)
        show.triggered.connect(self._bring_studio_front)
        best = studio_core.pick_best_account(self._snapshots)
        if best:
            left = quota_left_text(best)
            go = m.addAction(svg_icons.svg_icon("zap", "#7BD88F", 14),
                             tr('انتقل للأنسب: {0}', studio_core.short_account_label(best))
                             + (f"  ·  {left}" if left else ""))
            go.triggered.connect(lambda _=False, k=best.key: self._on_focus_or_launch(k))
        recent = m.addMenu(svg_icons.svg_icon("clock", "#E9DFD2", 14), tr('تابع من حيث توقفت'))
        recent.setToolTipsVisible(True)
        self._lazy(recent, lambda: self._fill_recent_menu(recent))
        self._tray_recent = recent
        m.addSeparator()

        accounts = m.addMenu(svg_icons.svg_icon("tag", "#E9DFD2", 14), tr('الحسابات ({0})', len(self._snapshots)))
        accounts.setToolTipsVisible(True)

        def room(snap) -> float:
            worst, _l, _r = studio_core.account_bottleneck(snap)
            return -1.0 if worst < 0 else 100.0 - worst

        for snap in sorted(self._snapshots, key=room, reverse=True):     # the most room first
            left = quota_left_text(snap)
            act = accounts.addAction(_account_icon(snap, glass.MENU_ICON),
                                     f"{snap.display_name}" + (f"  ·  {left}" if left else ""))
            act.setToolTip(tr('مفتوح') if snap.running else tr('مغلق'))
            act.triggered.connect(lambda _=False, k=snap.key: self._on_focus_or_launch(k))

        self._add_gpt_menu(m)                                       # only when there are ChatGPT accounts

        moving = m.addMenu(glass.menu_icon("relay") or svg_icons.svg_icon("relay", "#E9DFD2", 14), tr('النقل'))
        moving.setToolTipsVisible(True)
        moving.addAction(svg_icons.svg_icon("zap", "#E9DFD2", 14), tr('انقل جلستي الحالية الآن'), self._relay_current_now)
        moving.addAction(svg_icons.svg_icon("relay", "#E9DFD2", 14), tr('نقل الجلسات…'), self._on_open_relay)
        moving.addAction(svg_icons.svg_icon("sparkle", "#E9DFD2", 14), tr('ترتيب الجلسات…'), self._on_tidy_sessions)
        moving.addSeparator()
        self.add_move_settings_menu(moving)

        more = m.addMenu(svg_icons.svg_icon("more", "#E9DFD2", 14), tr('المزيد'))
        more.addAction(svg_icons.svg_icon("refresh", "#E9DFD2", 14), tr('تحديث الاستهلاك'),
                       lambda: self.refresh_accounts(fetch_usage=True))
        more.addAction(glass.menu_icon("warmup") or svg_icons.svg_icon("clock", "#E9DFD2", 14), tr('التسخين المجدول'),
                       self._on_open_warmup)
        self._add_work_modes_menu(more)
        more.addAction(svg_icons.svg_icon("refresh", "#E9DFD2", 14), tr('التحقق من التحديث الآن'), self.check_for_update_now)
        more.addAction(svg_icons.svg_icon("settings", "#E9DFD2", 14), tr('الإعدادات'), self._on_open_settings)
        m.addSeparator()
        quit_ = m.addAction(glass.menu_icon("power") or svg_icons.svg_icon("close", "#F08A7A", 14), tr('خروج نهائي'))
        quit_.triggered.connect(self._quit_app)
        self._tray_sig = sig

    # --- rescue: the sessions a used-up account holds, to the accounts with room (rescue.py) --- #
    RESCUE_EVERY = 60.0                                  # seconds between two background counts

    def _count_rescue(self, snapshots: list) -> None:
        """Count, off the UI thread and at most once a minute, the sessions a rescue would move; the
        tray rebuilds when that number changes (its line shows only when there is something)."""
        now = time.monotonic()
        if getattr(self, "_rescue_busy", False) or now - getattr(self, "_rescue_at", -1e9) < self.RESCUE_EVERY:
            return
        self._rescue_busy, self._rescue_at = True, now
        snaps = list(snapshots)
        job = _Job(self)

        def done(items) -> None:
            job.deleteLater()
            self._rescue_busy = False
            count = len(items or [])
            if count != getattr(self, "_rescue_count", 0):
                self._rescue_count = count
                self._rebuild_tray_menu()

        def failed(_msg: str) -> None:
            job.deleteLater()
            self._rescue_busy = False

        import rescue

        job.done.connect(done)
        job.failed.connect(failed)
        job.start(lambda: rescue.plan(snaps))

    def _add_rescue_action(self, menu) -> None:
        """«Move the N sessions that stopped on a limit…», only while there are some."""
        count = getattr(self, "_rescue_count", 0)
        if not count:
            return
        act = menu.addAction(svg_icons.svg_icon("relay", "#F0A060", 14), tr('انقل الجلسات المتوقفة ({0})…', count))
        font = act.font()
        font.setBold(True)
        act.setFont(font)
        act.setToolTip(tr('إلى الحسابات التي فيها رصيد، بنفس الموديل والجهد. تُعرض القائمة قبل النقل.'))
        act.triggered.connect(self._on_rescue)

    def _on_rescue(self) -> None:
        """Plan (fresh), show where each session goes, move on a yes, then what arrived and one undo."""
        import rescue

        if not self._ensure_unlocked() or getattr(self, "_move_all_busy", False):
            return
        self._move_all_busy = True
        snaps = list(self._snapshots)
        names = {s.key: s.display_name for s in snaps}
        job = _Job(self)

        def planned(items: list) -> None:
            self._move_all_busy = False
            job.deleteLater()
            self._rescue_count = len(items)
            self._rebuild_tray_menu()
            if not items:
                notify(self, tr('لا توجد جلسات متوقفة'), tr('كل الجلسات في حسابات فيها رصيد.'))
                return
            lines = [tr('{0} جلسة تنتقل كاملة، بنفس الموديل والجهد:', len(items))]
            for item in items[:8]:
                lines.append(f"  ·  «{_elide_text(item.session.title, 34)}»  ←  {names.get(item.target_key, item.target_key)}"
                             f"  ({tr('من {0}', names.get(item.session.source_key, item.session.source_key))})")
            if len(items) > 8:
                lines.append(tr('و{0} غيرها', len(items) - 8))
            if studio_core.archive_on_move():
                lines.append(tr('القديمة تُؤرشف في حساباتها، فلا تظهر في حسابين.'))
            box = build_brand_box(self, "question", tr('نقل الجلسات المتوقفة'), "\n".join(lines),
                                  QMessageBox.StandardButton.NoButton)
            go = box.addButton(tr('انقل الكل'), QMessageBox.ButtonRole.AcceptRole)
            box.addButton(tr('إلغاء'), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(go)
            motion_fx.run_dialog(box)
            if box.clickedButton() is go:
                self._run_rescue(items, names)

        job.done.connect(planned)
        job.failed.connect(lambda msg: (setattr(self, "_move_all_busy", False), warn(self, tr('تعذر النقل'), msg)))
        job.start(lambda: rescue.plan(snaps))

    def _run_rescue(self, items: list, names: dict) -> None:
        import move_all
        import rescue

        self._move_all_busy = True
        job = _Job(self)

        def done(res: dict) -> None:
            self._move_all_busy = False
            job.deleteLater()
            for sess, target in res["waiting"]:            # answering now: each goes once it is done
                self.queue_move_when_idle(sess, target)
            moved = len(res["moved"])
            text = tr('انتقلت {0} جلسة إلى حسابات فيها رصيد، بنفس الموديل والجهد.', moved)
            if moved:
                text += "\n" + tr('فحص بعد النقل: {0} من {1} موجودة في قوائمها الجديدة.', len(res["verified"]), moved)
            for title, why in res["problems"][:5]:
                text += "\n" + tr('لم تكتمل: «{0}»: {1}', _elide_text(title, 32), why)
            if res["waiting"]:
                text += "\n" + tr('{0} تعمل الآن وتنتقل حين تنتهي.', len(res["waiting"]))
            for source, target, why in res["errors"][:3]:
                text += "\n" + f"{names.get(source, source)} ← {names.get(target, target)}: {why}"
            if res["problems"] or res["errors"]:
                import auto_report

                auto_report.submit("problem", f"rescue: {len(res['problems'])} not in place, {len(res['errors'])} refused",
                                   "rescue stopped sessions")
            box = build_brand_box(self, "warning" if (res["problems"] or res["errors"]) else "info",
                                  tr('تم النقل'), text, QMessageBox.StandardButton.NoButton)
            undo = box.addButton(tr('تراجع عن الكل'), QMessageBox.ButtonRole.ActionRole) if res["batches"] else None
            box.addButton(tr('تم'), QMessageBox.ButtonRole.AcceptRole)
            motion_fx.run_dialog(box)
            self._rescue_at = -1e9                          # count again on the next read
            QTimer.singleShot(1500, lambda: self.refresh_accounts(fetch_usage=False))
            if undo is not None and box.clickedButton() is undo:
                back = _Job(self)
                back.done.connect(lambda _r: (back.deleteLater(), notify(self, tr('تم التراجع'), tr('رجعت الجلسات إلى حساباتها.'))))
                back.failed.connect(lambda msg: warn(self, tr('تعذر التراجع'), msg))
                back.start(lambda: [move_all.undo_batch(b) for b in res["batches"]])

        job.done.connect(done)
        job.failed.connect(lambda msg: (setattr(self, "_move_all_busy", False), warn(self, tr('تعذر النقل'), msg)))
        job.start(lambda: rescue.run(items))

    def _recent_sessions(self) -> list[dict]:
        """The newest Code sessions (title, account, project, time), as the main window last read
        them; [] before the first read."""
        bridge = getattr(self, "bridge", None)
        return list(getattr(bridge, "_sessions", None) or [])

    def _fill_recent_menu(self, menu) -> None:
        """What you were working on last, newest first, each session with the same menu it has in the
        history (go on, move, archive, the terminal command). Read when it opens (about 0.1 s)."""
        import studio_features

        menu.clear()                                         # what an earlier opening listed
        self._free_old_submenus(menu)
        try:
            sessions, runs = studio_core.list_code_sessions(), studio_core.running_sessions()
        except Exception:  # noqa: BLE001 - an empty list, never a broken menu
            sessions, runs = [], {}
        found = studio_features.recent_activity(sessions, runs, studio_features.RECENT_ACTIVITY)
        if not found:
            empty = menu.addAction(tr('لا جلسات Code حديثة'))
            empty.setEnabled(False)
            return
        by_key = {s.key: s for s in self._snapshots}
        for sess, state in found:
            self._add_session_menu(menu, sess, state, by_key)
        menu.addSeparator()
        menu.addAction(svg_icons.svg_icon("clock", "#E9DFD2", 14), tr('كل النشاط الأخير…'), self._show_recent_activity)

    def _open_recent(self, key: str, cli: str) -> None:
        """Open a session in the account it is in (starting that account if it is closed)."""
        if not key or not cli or not self._ensure_unlocked():
            return
        try:
            studio_core.open_session_in_account(key, cli)
        except (OSError, RuntimeError, ValueError):
            self._on_focus_or_launch(key)

    # --- recent activity: what you worked on last, and where --- #
    def _show_recent_activity(self) -> None:
        """The "recent activity" button: read the sessions fresh (off the UI thread), then list them;
        a click opens that conversation inside its own account."""
        import studio_features
        from PySide6.QtGui import QCursor

        if getattr(self, "_activity_busy", False):
            return
        self._activity_busy = True
        pos = QCursor.pos()
        job = _Job(self)

        def work() -> tuple:
            sessions, runs = studio_core.list_code_sessions(), studio_core.running_sessions()
            loose = studio_features.history_prefs()["loose"]
            return (studio_features.recent_activity(sessions, runs, studio_features.RECENT_ACTIVITY_MAX),
                    studio_features.recent_by_folder(sessions, runs, None, include_loose=loose))

        def finish(found) -> None:
            self._activity_busy = False
            found, folders = found if isinstance(found, tuple) else ([], [])
            self._recent_activity_menu(found, pos, folders)
            job.deleteLater()

        job.done.connect(finish)
        job.failed.connect(lambda _msg: finish(None))
        job.start(work)

    def _recent_activity_menu(self, found: list, pos, folders: list | None = None) -> None:
        """Where you were working: each project folder as its own submenu (pinned ones first), with
        every session in it; each session goes on, moves to another account or is archived from right
        there. Then every recent session newest first, how the menu is set up, and the tidy."""
        import studio_features

        prefs = studio_features.history_prefs()
        menu = glass.GlassMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._activity_menu = menu
        menu.header(tr('آخر نشاط'), tr('مجلداتك وجلساتها: أكمل أو انقل أو أرشف من هنا'))
        self._add_rescue_action(menu)                    # only when sessions stopped on a limit
        if not found:
            empty = menu.addAction(tr('لا جلسات Code حديثة'))
            empty.setEnabled(False)
        by_key = {s.key: s for s in self._snapshots}
        shown, hidden = studio_features.arrange_folders(folders or [], prefs)
        for n, folder in enumerate(shown):
            self._add_folder_menu(menu, folder, by_key, prefs, first=n == 0)
        if shown:
            menu.addSeparator()
            holder = menu.addMenu(svg_icons.svg_icon("clock", glass.INK, 14), tr('كل الجلسات الأخيرة ({0})', len(found)))
            holder.setToolTipsVisible(True)
        else:
            holder = menu
        first, rest = found[:studio_features.RECENT_ACTIVITY], found[studio_features.RECENT_ACTIVITY:]
        self._add_activity_items(holder, first, by_key, bold_first=True)
        while rest:                                      # each "more" opens the next few beside it
            chunk, rest = rest[:studio_features.RECENT_MORE], rest[studio_features.RECENT_MORE:]
            holder = holder.addMenu(svg_icons.svg_icon("more", glass.INK, 14), tr('عرض المزيد ({0})', len(chunk)))
            holder.setToolTipsVisible(True)
            self._add_activity_items(holder, chunk, by_key)
        menu.setToolTipsVisible(True)
        menu.addSeparator()
        self._add_history_options(menu, prefs, hidden)
        menu.addAction(svg_icons.svg_icon("sparkle", glass.INK, 14), tr('ترتيب الجلسات…'), self._on_tidy_sessions)
        menu.addAction(svg_icons.svg_icon("relay", glass.INK, 14), tr('نقل الجلسات…'), lambda: self._on_open_relay())
        menu.popup(pos)

    @staticmethod
    def _lazy(sub, fill) -> None:
        """Build a submenu the first time it opens: a long history opens at once."""
        def show() -> None:
            if not sub.property("filled"):
                sub.setProperty("filled", True)
                fill()
        sub.aboutToShow.connect(show)

    def _reopen_history(self) -> None:
        QTimer.singleShot(0, self._show_recent_activity)

    def _add_folder_menu(self, menu, folder, by_key: dict, prefs: dict, *, first: bool = False) -> None:
        import studio_features

        name, path, items = folder
        last, state = items[0]
        pinned = studio_features.folder_key(path) in prefs["pinned"]
        when = tr('تعمل الآن') if any(st == "busy" for _, st in items) else studio_features.since_text(last.sort_ts)
        label = "  ·  ".join(x for x in (_elide_text(name, 26) if name else tr('بلا مجلد'),
                                         tr('{0} جلسة', len(items)), when) if x)
        sub = menu.addMenu(svg_icons.svg_icon("pin" if pinned else "folder", "#E3C99E", 14), label)
        sub.setToolTipsVisible(True)
        if first:
            font = sub.menuAction().font()
            font.setBold(True)
            sub.menuAction().setFont(font)
        sub.menuAction().setToolTip("\n".join(x for x in (path, tr('آخر جلسة: {0}', last.title)) if x))
        self._lazy(sub, lambda: self._fill_folder_menu(sub, folder, by_key, prefs))

    def _fill_folder_menu(self, m, folder, by_key: dict, prefs: dict) -> None:
        import studio_features
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        name, path, items = folder
        m.header(name or tr('بلا مجلد'), _elide_text(path, 46) if path else "")
        last, _state = items[0]
        go = m.addAction(svg_icons.svg_icon("arrow-left", "#E3C99E", 14),
                         tr('أكمل آخر جلسة: «{0}»', _elide_text(last.title, 34)))
        font = go.font()
        font.setBold(True)
        go.setFont(font)
        go.triggered.connect(lambda _=False, k=last.source_key, c=last.cli_session_id: self._open_recent(k, c))
        m.addSeparator()
        limit = prefs["per_folder"] or len(items)
        head, more = items[:limit], items[limit:]
        for sess, st in head:
            self._add_session_menu(m, sess, st, by_key)
        if more:
            extra = m.addMenu(svg_icons.svg_icon("more", glass.INK, 14), tr('عرض المزيد ({0})', len(more)))
            extra.setToolTipsVisible(True)
            self._lazy(extra, lambda: [self._add_session_menu(extra, s, st, by_key) for s, st in more])
        m.addSeparator()
        moving = m.addMenu(svg_icons.svg_icon("relay", "#D8B98A", 14), tr('انقل جلسات المجلد إلى…'))
        moving.setToolTipsVisible(True)
        self._lazy(moving, lambda: self._add_target_actions(
            moving, "", lambda key: self._on_move_folder(name or tr('بلا مجلد'), items, key), main=False))
        m.addAction(svg_icons.svg_icon("trash", glass.INK, 14), tr('أرشف جلسات المجلد…'),
                    lambda: self._archive_picked([s for s, _ in items], name or tr('بلا مجلد')))
        m.addSeparator()
        if path:
            m.addAction(svg_icons.svg_icon("folder", glass.INK, 14), tr('افتح المجلد'),
                        lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(path)))
            m.addAction(svg_icons.svg_icon("link", glass.INK, 14), tr('انسخ المسار'),
                        lambda: QApplication.clipboard().setText(path))
        pinned = studio_features.folder_key(path) in prefs["pinned"]
        m.addAction(svg_icons.svg_icon("pin", glass.INK, 14), tr('ألغِ التثبيت') if pinned else tr('ثبّته في الأعلى'),
                    lambda: (studio_features.toggle_folder("pinned", path), self._reopen_history()))
        m.addAction(svg_icons.svg_icon("close", glass.INK, 14), tr('أخفِ هذا المجلد من القائمة'),
                    lambda: (studio_features.toggle_folder("hidden", path), self._reopen_history()))

    def _add_session_menu(self, m, sess, state: str, by_key: dict) -> None:
        import studio_features

        snap = by_key.get(sess.source_key)
        account = snap.display_name if snap else sess.source_name
        when = tr('تعمل الآن') if state == "busy" else studio_features.since_text(sess.sort_ts)
        label = "  ·  ".join(x for x in (_elide_text(sess.title, 30), account, when) if x)   # the full title is its tooltip
        sub = m.addMenu(_account_icon(snap, glass.MENU_ICON) if snap else QIcon(), label)
        sub.setToolTipsVisible(True)
        sub.menuAction().setToolTip("  ·  ".join(x for x in (sess.title, account, sess.last_activity) if x))
        self._lazy(sub, lambda: self._fill_session_menu(sub, sess, state, snap, account))

    def _fill_session_menu(self, sub, sess, state: str, snap, account: str) -> None:
        busy = state == "busy"
        key, cli = sess.source_key, sess.cli_session_id
        sub.header(_elide_text(sess.title, 34), tr('تعمل الآن') if busy else account, snap.color_hex if snap else "")
        go = sub.addAction(svg_icons.svg_icon("arrow-left", "#E3C99E", 14), tr('أكمل في {0}', account))
        go.triggered.connect(lambda _=False: self._open_recent(key, cli))
        moving = sub.addMenu(svg_icons.svg_icon("relay", "#D8B98A", 14), tr('انقلها إلى…'))
        moving.setToolTipsVisible(True)

        def fill_targets() -> None:
            if busy:
                note = moving.addAction(tr('ستنتقل عند انتهاء ردّها، كاملة كما هي'))
                note.setEnabled(False)
            self._add_target_actions(moving, key, lambda target: self.move_by_default(sess, target))
        self._lazy(moving, fill_targets)
        sub.addAction(svg_icons.svg_icon("sliders", glass.INK, 14), tr('خيارات النقل…'),
                      lambda: self._on_open_relay(session_cli=cli))
        sub.addSeparator()
        if sess.cwd:
            sub.addAction(svg_icons.svg_icon("keyboard", glass.INK, 14), tr('انسخ أمر المتابعة في الطرفية'),
                          lambda: QApplication.clipboard().setText(f'cd "{sess.cwd}"; claude --resume {cli}'))
        archive = sub.addAction(svg_icons.svg_icon("trash", glass.INK, 14), tr('أرشفها'),
                                lambda: self._archive_picked([sess], sess.title))
        if key == studio_core.MAIN_KEY or busy:
            archive.setEnabled(False)
            archive.setToolTip(tr('الحساب الرئيسي لا يكتب فيه البرنامج.') if key == studio_core.MAIN_KEY
                               else tr('تعمل الآن: أرشفها بعد أن تنتهي من ردّها.'))

    def _add_target_actions(self, menu, source_key: str, pick, *, main: bool = True) -> None:
        """The accounts something can move to, with what each has left: the best one bold, a full one
        greyed with when it renews. `pick(key)` runs on a click."""
        targets = [t for t in self._move_targets(source_key) if main or not t.is_main]
        best = studio_core.pick_best_account(targets)
        for target in targets:
            pct = {lbl: float(p) for lbl, p, _ in target.rows}
            worst, _lbl, reset = studio_core.account_bottleneck(target)
            label = f"{target.display_name}    " + "  ·  ".join(
                f"{w} {pct[w]:.0f}%" if w in pct else f"{w} —" for w in ("5h", "7d"))
            full = worst >= 95
            if full:
                label += "  ·  " + tr('ممتلئ، يتجدد {0}', studio_widgets.humanize_reset_ar(reset) if reset
                                      else tr('قريباً'))
            act = menu.addAction(_account_icon(target, glass.MENU_ICON), label)
            act.setEnabled(not full)
            if best is not None and target.key == best.key:
                font = act.font()
                font.setBold(True)
                act.setFont(font)
                act.setToolTip(tr('الأنسب الآن: فيه أكبر رصيد متاح'))
            act.triggered.connect(lambda _=False, k=target.key: pick(k))
        if not targets:
            none = menu.addAction(tr('لا يوجد حساب آخر جاهز للنقل'))
            none.setEnabled(False)

    def _add_history_options(self, menu, prefs: dict, hidden: list) -> None:
        """«Set up this menu»: how many folders and sessions, their order, sessions with no folder,
        how many a tidy keeps per project, and the hidden folders to bring back."""
        import studio_features

        opt = menu.addMenu(svg_icons.svg_icon("sliders", glass.INK, 14), tr('تخصيص القائمة'))
        mark = svg_icons.svg_icon("check", "#D8B98A", 14)

        def choices(title: str, name: str, values, label) -> None:
            sub = opt.addMenu(title)
            for value in values:
                act = sub.addAction(label(value))
                if prefs[name] == value:
                    act.setIcon(mark)
                act.triggered.connect(lambda _=False, v=value: (studio_features.set_history_pref(name, v),
                                                                self._reopen_history()))

        everything = tr('الكل')
        choices(tr('عدد المجلدات'), "folders", studio_features.HISTORY_FOLDER_CHOICES,
                lambda v: str(v) if v else everything)
        choices(tr('جلسات كل مجلد'), "per_folder", studio_features.HISTORY_PER_FOLDER_CHOICES,
                lambda v: str(v) if v else everything)
        choices(tr('ترتيب المجلدات'), "sort", ("recent", "name"),
                lambda v: tr('آخر نشاط أولاً') if v == "recent" else tr('حسب الاسم'))
        choices(tr('«ترتيب الجلسات» يُبقي في كل مشروع'), "tidy_keep", studio_features.TIDY_KEEP_CHOICES,
                lambda v: tr('آخر {0} جلسات', v))
        loose = opt.addAction(tr('أظهر الجلسات التي بلا مجلد'))
        if prefs["loose"]:
            loose.setIcon(mark)
        loose.triggered.connect(lambda _=False: (studio_features.set_history_pref("loose", not prefs["loose"]),
                                                 self._reopen_history()))
        if hidden:
            opt.addSeparator()
            back = opt.addMenu(tr('المجلدات المخفية ({0})', len(hidden)))
            for name, path, _items in hidden:
                back.addAction(svg_icons.svg_icon("folder", glass.INK, 14), name or tr('بلا مجلد'),
                               lambda p=path: (studio_features.toggle_folder("hidden", p), self._reopen_history()))

    # --- moving, archiving and tidying from the history menu --- #
    def _on_move_folder(self, folder_name: str, items: list, target_key: str) -> None:
        """Every session of one folder to one account, from whichever accounts they are in: one
        move_all per source account, then one result with what arrived and one undo."""
        import move_all

        if not self._ensure_unlocked() or getattr(self, "_move_all_busy", False):
            return
        sessions = [s for s, _ in items if s.source_key != target_key]
        names = {s.key: s.display_name for s in self._snapshots}
        dst = names.get(target_key, target_key)
        if not sessions:
            notify(self, tr('لا شيء للنقل'), tr('كل جلسات هذا المجلد في {0} أصلاً.', dst))
            return
        self._move_all_busy = True
        job = _Job(self)

        def work() -> list:
            runs = studio_core.running_sessions()
            return [move_all.plan(src, target_key, [s for s in sessions if s.source_key == src], runs)
                    for src in sorted({s.source_key for s in sessions})]

        def planned(plans: list) -> None:
            self._move_all_busy = False
            job.deleteLater()
            ready = [p for p in plans if not move_all.check(p)]
            if not ready:
                why = next((move_all.check(p) for p in plans if move_all.check(p)), "")
                warn(self, tr('تعذر النقل'), why or tr('لا توجد جلسات في هذا الحساب لنقلها.'))
                return
            n, busy = sum(len(p.movable) for p in ready), sum(len(p.busy) for p in ready)
            text = tr('تنتقل {0} جلسة من مجلد {1} إلى {2} كما هي: المحادثة نفسها كاملة، بنفس الموديل والجهد.',
                      n, folder_name, dst)
            if studio_core.archive_on_move():
                text += "\n" + tr('القديمة تُؤرشف في حساباتها، فلا تظهر في حسابين.')
            if busy:
                text += "\n" + tr('{0} تعمل الآن: تنتقل وحدها حين تنتهي من ردّها.', busy)
            box = build_brand_box(self, "question", tr('نقل جلسات المجلد'), text, QMessageBox.StandardButton.NoButton)
            go = box.addButton(tr('انقل الكل'), QMessageBox.ButtonRole.AcceptRole)
            box.addButton(tr('إلغاء'), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(go)
            motion_fx.run_dialog(box)
            if box.clickedButton() is go:
                self._run_folder_move(ready, folder_name, dst)

        job.done.connect(planned)
        job.failed.connect(lambda msg: (setattr(self, "_move_all_busy", False), warn(self, tr('تعذر النقل'), msg)))
        job.start(work)

    def _run_folder_move(self, plans: list, folder_name: str, dst: str) -> None:
        import move_all

        self._move_all_busy = True
        job = _Job(self)

        def work() -> list:
            archive = studio_core.archive_on_move()
            return [move_all.run(p, archive=archive) for p in plans if p.movable]

        def done(results: list) -> None:
            self._move_all_busy = False
            job.deleteLater()
            for p in plans:
                for sess in p.busy:
                    self.queue_move_when_idle(sess, p.target_key)
            moved = sum(len(r["moved"]) for r in results)
            checked = sum(len(r.get("verified", [])) for r in results)
            problems = [x for r in results for x in r.get("problems", [])]
            text = tr('انتقلت {0} جلسة من مجلد {1} إلى {2}، بنفس الموديل والجهد.', moved, folder_name, dst)
            if moved:
                text += "\n" + tr('فحص بعد النقل: {0} من {1} موجودة الآن في قائمة {2} بموديلها وجهدها، '
                                   'ومحادثاتها كاملة على الجهاز.', checked, moved, dst)
            for title, why in problems[:5]:
                text += "\n" + tr('لم تكتمل: «{0}»: {1}', _elide_text(title, 32), why)
            if problems:
                import auto_report

                auto_report.submit("problem", f"folder move: {len(problems)} of {moved} not in place: "
                                   + "; ".join(why for _, why in problems[:5]), "move a folder's sessions")
            busy = sum(len(p.busy) for p in plans)
            if busy:
                text += "\n" + tr('{0} تعمل الآن وتنتقل حين تنتهي.', busy)
            batches = [r["batch"] for r in results if r.get("batch")]
            box = build_brand_box(self, "warning" if problems else "info",
                                  tr('تم النقل مع مشكلة') if problems else tr('تم النقل'),
                                  text, QMessageBox.StandardButton.NoButton)
            undo = box.addButton(tr('تراجع عن الكل'), QMessageBox.ButtonRole.ActionRole) if batches else None
            box.addButton(tr('تم'), QMessageBox.ButtonRole.AcceptRole)
            motion_fx.run_dialog(box)
            QTimer.singleShot(1500, lambda: self.refresh_accounts(fetch_usage=False))
            if undo is not None and box.clickedButton() is undo:
                undo_job = _Job(self)
                undo_job.done.connect(lambda _r: (undo_job.deleteLater(), notify(self, tr('تم التراجع'),
                                                                                  tr('رجعت الجلسات إلى حساباتها.'))))
                undo_job.failed.connect(lambda msg: warn(self, tr('تعذر التراجع'), msg))
                undo_job.start(lambda: [move_all.undo_batch(b) for b in batches])

        job.done.connect(done)
        job.failed.connect(lambda msg: (setattr(self, "_move_all_busy", False), warn(self, tr('تعذر النقل'), msg)))
        job.start(work)

    def _archive_picked(self, sessions: list, label: str) -> None:
        """Archive what the owner picked in the history menu: one session at once, a folder after
        asking. Undo brings it back."""
        import tidy_sessions

        if not self._ensure_unlocked():
            return
        if len(sessions) > 1:
            reply = ask(self, tr('أرشفة جلسات المجلد'),
                        tr('تُؤرشف {0} جلسة من «{1}»: تختفي من القائمة وتبقى في «المؤرشفة» داخل Claude، '
                           'و«تراجع» يرجعها.', len(sessions), label), action=tr('أرشف'))
            if reply != QMessageBox.StandardButton.Yes:
                return
        job = _Job(self)
        job.done.connect(lambda res: (job.deleteLater(), self._tidy_done(res)))
        job.failed.connect(lambda msg: warn(self, tr('تعذر الأرشفة'), msg))
        job.start(lambda: tidy_sessions.archive(sessions))

    def _on_tidy_sessions(self) -> None:
        """«Tidy sessions»: list what would be archived and why, archive it on a yes, one undo."""
        import tidy_sessions

        if not self._ensure_unlocked() or getattr(self, "_tidy_busy", False):
            return
        self._tidy_busy = True
        names = {s.key: s.display_name for s in self._snapshots}
        job = _Job(self)

        def planned(items: list) -> None:
            self._tidy_busy = False
            job.deleteLater()
            if not items:
                notify(self, tr('الجلسات مرتبة'), tr('لا شيء يحتاج أرشفة الآن.'))
                return
            from collections import Counter

            reasons = Counter(i.reason for i in items)
            accounts = Counter(i.session.source_key for i in items)
            lines = [tr('تُؤرشف {0} جلسة:', len(items))]
            lines += [f"  ·  {tidy_sessions.reason_text(r)}: {reasons[r]}" for r in tidy_sessions.REASONS if reasons[r]]
            lines.append(tr('من: {0}', "، ".join(f"{names.get(k, k)} ({n})" for k, n in accounts.most_common())))
            sample = [f"«{_elide_text(i.session.title, 34)}»" for i in items[:6]]
            lines.append("، ".join(sample) + (" " + tr('و{0} غيرها', len(items) - 6) if len(items) > 6 else ""))
            lines.append(tr('أرشفة لا حذف: تبقى في «المؤرشفة» داخل Claude، و«تراجع» يرجعها كلها. '
                            'المميّزة بنجمة والتي تعمل الآن والحساب الرئيسي لا تُلمس.'))
            restarts = [names.get(k, k) for k in accounts if k != studio_core.MAIN_KEY
                        and studio_core.account_running(k)]
            if restarts:
                lines.append(tr('تُعاد نافذة {0} مرة واحدة لتقرأ القائمة الجديدة.', "، ".join(restarts)))
            box = build_brand_box(self, "question", tr('ترتيب الجلسات'), "\n".join(lines),
                                  QMessageBox.StandardButton.NoButton)
            go = box.addButton(tr('أرشف {0}', len(items)), QMessageBox.ButtonRole.AcceptRole)
            box.addButton(tr('إلغاء'), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(go)
            motion_fx.run_dialog(box)
            if box.clickedButton() is not go:
                return
            run = _Job(self)
            run.done.connect(lambda res: (run.deleteLater(), self._tidy_done(res)))
            run.failed.connect(lambda msg: warn(self, tr('تعذر الأرشفة'), msg))
            run.start(lambda: tidy_sessions.run(items))

        job.done.connect(planned)
        job.failed.connect(lambda msg: (setattr(self, "_tidy_busy", False), warn(self, tr('تعذر الأرشفة'), msg)))
        job.start(lambda: tidy_sessions.plan())

    def _tidy_done(self, res: dict) -> None:
        import tidy_sessions

        names = {s.key: s.display_name for s in self._snapshots}
        text = tr('أُرشفت {0} جلسة.', res["archived"])
        if res.get("later"):
            text += "\n" + tr('في {0} جلسة تعمل الآن: تختفي من قائمته عند إعادة تشغيل نافذته.',
                              "، ".join(names.get(k, k) for k in res["later"]))
        QTimer.singleShot(1500, lambda: self.refresh_accounts(fetch_usage=False))
        if not res.get("batch"):
            notify(self, tr('تمت الأرشفة'), text)
            return
        box = build_brand_box(self, "info", tr('تمت الأرشفة'), text, QMessageBox.StandardButton.NoButton)
        undo = box.addButton(tr('تراجع'), QMessageBox.ButtonRole.ActionRole)
        box.addButton(tr('تم'), QMessageBox.ButtonRole.AcceptRole)
        motion_fx.run_dialog(box)
        if box.clickedButton() is undo:
            job = _Job(self)
            job.done.connect(lambda r: (job.deleteLater(), notify(self, tr('تم التراجع'),
                                                                  tr('رجعت {0} جلسة إلى قوائمها.', r["restored"]))))
            job.failed.connect(lambda msg: warn(self, tr('تعذر التراجع'), msg))
            job.start(lambda b=res["batch"]: tidy_sessions.undo(b))

    def _add_activity_items(self, menu, items: list, by_key: dict, *, bold_first: bool = False) -> None:
        """Every recent session with the same menu it has under its folder (go on, move, archive, the
        terminal command), so a session can be handled the same way wherever it is listed."""
        for n, (sess, state) in enumerate(items):
            self._add_session_menu(menu, sess, state, by_key)
            if bold_first and n == 0:                    # the one you were on last
                act = menu.actions()[-1]
                font = act.font()
                font.setBold(True)
                act.setFont(font)

    # --- shared session library --- #
    _shared_synced = Signal(object)

    def sync_shared_sessions(self, *, now: bool = False) -> None:
        """Run one sync in the background (it only copies small list files; never blocks the window)."""
        import shared_sessions

        if self._shared_busy or getattr(self, "_quitting", False) or not shared_sessions.enabled():
            return
        self._shared_busy = True

        def work() -> None:
            result = None
            try:
                result = shared_sessions.sync()
            finally:
                self._shared_synced.emit(result)

        threading.Thread(target=work, name="shared-sessions", daemon=True).start()

    def _on_shared_synced(self, result) -> None:
        self._shared_busy = False
        if result is None or not result.added:
            return
        accounts = sorted({name for _, name in result.added})
        titles = sorted({title for title, _ in result.added})
        text = (tr('الجلسة «{0}» صارت في: {1}.', titles[0], "، ".join(accounts)) if len(titles) == 1
                else tr('{0} جلسات صارت في: {1}.', len(titles), "، ".join(accounts)))
        self._notify(tr('مكتبة الجلسات المشتركة'),
                     text + "\n" + tr('تظهر عند فتح الحساب أو إعادة تشغيله.'), None)

    # --- notifications --- #
    def _notify(self, title: str, text: str, click: tuple | None, icon: str = "", *, always: bool = False) -> None:
        """A Windows notification from the tray. `always`: not one of the limit notices that the
        "limit notifications" switch turns off (a new version, a finished session with its own switch)."""
        import studio_dialogs

        if not (always or studio_dialogs.notifications_enabled()) or not self._tray or not self._tray.isVisible():
            return
        now = time.monotonic()
        self._tray_click = click
        self._tray_shown = self._tray_shown[-50:] + [(now, click)]     # notices not clicked yet
        shown = QIcon(icon) if icon and os.path.isfile(icon) else self._app_notice_icon()
        if shown is not None and not shown.isNull():
            self._tray.showMessage(title, text, shown, 8000)
        else:
            self._tray.showMessage(title, text, QSystemTrayIcon.MessageIcon.Information, 8000)

    def _app_notice_icon(self) -> QIcon | None:
        try:
            return QIcon(str(studio_core.ensure_studio_app_ico()))
        except Exception:  # noqa: BLE001 - Windows' own icon then
            return None

    def _click_is_clear(self, *, on_screen_only: bool = False) -> bool:
        """Qt says only that "a notification" was clicked, not which. The last one's action is safe when
        it is the only notice not clicked yet (Windows keeps the others in its list for hours), or while
        it is on screen with no other notice shown just before it (two toasts side by side).
        It is safe too when every notice still unanswered asks for the same thing (a session that
        waited for you and then finished): whichever of them was clicked, the action is the same.
        `on_screen_only`: the action closes the app (Update): its own toast, on screen, and no other
        notice left that the click could have been on."""
        shown = self._tray_shown
        if not shown:
            return False
        last, action = shown[-1]
        on_screen = time.monotonic() - last <= NOTICE_ON_SCREEN_SECONDS
        if on_screen_only:
            return on_screen and len(shown) == 1
        if len(shown) == 1:
            return True
        if action is not None and all(other == action for _when, other in shown):
            return True
        return on_screen and last - shown[-2][0] > NOTICE_ON_SCREEN_SECONDS

    _update_found = Signal(object)
    _update_gone = Signal()                   # the saved newer release is not the latest any more
    _update_progress = Signal(float)
    _update_ready = Signal(object, str)       # (checked Setup path or None, error text)

    def _check_for_update(self, now: bool = False) -> None:
        """Once a day, in the background: is there a newer release on GitHub? It only tells (a notice,
        and the Update button that stays until it is installed); downloading waits for a click.
        A timer looks every few hours whether the day has passed, so an app that stays in the tray for
        days still asks daily. `now`: "Check for updates now" (a click), which also says when there is
        nothing newer."""
        import updates

        if not now and not studio_core.get_studio_pref("check_updates", True):
            return
        if not now and not updates.check_due(studio_core.get_studio_pref("update_last_check", 0)):
            return
        studio_core.set_studio_pref("update_last_check", time.time())

        def work() -> None:
            import self_update

            found = self_update.fetch_latest()
            if found and updates.is_newer(found.tag):
                self._update_found.emit(found)
            elif found:                              # e.g. a release that was pulled: forget its button
                self._update_gone.emit()
            if now and not (found and updates.is_newer(found.tag)):
                self._update_none.emit(bool(found))

        threading.Thread(target=work, daemon=True).start()

    _update_none = Signal(bool)              # a check asked by a click found nothing newer (False: no answer)

    def check_for_update_now(self) -> None:
        self._check_for_update(now=True)

    def _on_update_none(self, answered: bool) -> None:
        import updates

        if answered:
            self._notify(tr('لديك أحدث إصدار'), tr('الإصدار {0} هو الأحدث.', updates.STUDIO_VERSION), None, always=True)
        else:
            self._notify(tr('تعذر التحقق من التحديث'), tr('لا اتصال بـ GitHub الآن. جرّب لاحقاً.'), None, always=True)

    def _restore_update(self) -> None:
        """At start: a release found on an earlier day still waits (the button shows at once), or it
        is installed now (forget it and remove the downloaded Setup)."""
        import self_update
        import updates

        saved = self_update.Release.from_pref(studio_core.get_studio_pref("update_release", None))
        if saved is not None and updates.is_newer(saved.tag):
            self._set_update(saved)                  # a required one asks once the window shows (showEvent)
            return
        if saved is not None:
            studio_core.set_studio_pref("update_release", None)
        threading.Thread(target=self_update.cleanup, daemon=True).start()

    def _on_update_found(self, release) -> None:
        import self_update

        studio_core.set_studio_pref("update_release", release.to_pref())
        self._set_update(release)
        how = tr('اضغط هنا للتحديث الآن.') if self_update.can_self_update() else tr('اضغط هنا لفتح صفحة التحميل.')
        title = tr('تحديث مطلوب: {0}', release.tag) if release.required else tr('إصدار جديد: {0}', release.tag)
        self._notify(title, how, ("update",), always=True)
        self._update_failed = ""
        self._require_update()

    def _require_update(self) -> None:
        """A release that no longer lets this version go on (Release.required): update, or quit. Asked
        only in a window that is on screen, never over another box, and not again in this run when the
        update itself failed, so nobody is locked out of their accounts by a broken connection."""
        import self_update
        import updates

        release = getattr(self, "_update_release", None)
        if release is None or not release.required or not release.setup_url or not self_update.can_self_update() \
                or self._update_busy is not None or getattr(self, "_update_failed", "") == release.tag \
                or self._quitting or not self.isVisible():
            return
        if self.isMinimized() or getattr(self, "_locked", False) or QApplication.activeModalWidget() is not None \
                or QApplication.activePopupWidget() is not None:
            if not getattr(self, "_update_waits", False):
                self._update_waits = True
                QTimer.singleShot(REQUIRED_RETRY_MS, self._require_update_again)
            return
        box = build_brand_box(
            self, "warning", tr('تحديث مطلوب: {0}', release.tag),
            tr('نسختك ({0}) لم تعد مدعومة، ويلزم التحديث لتكمل استخدام البرنامج. تبقى حساباتك وإعداداتك ونوافذ Claude '
               'المفتوحة كما هي.', updates.STUDIO_VERSION), QMessageBox.StandardButton.Cancel)
        box.button(QMessageBox.StandardButton.Cancel).setText(tr('إغلاق البرنامج'))
        now = box.addButton(tr('حدّث إلى {0}', release.version), QMessageBox.ButtonRole.AcceptRole)
        now.setObjectName("PrimaryBtn")
        box.setDefaultButton(now)
        motion_fx.run_dialog(box)
        if box.clickedButton() is now:
            self.start_update()
        else:
            self._quit_app()

    def _require_update_again(self) -> None:
        self._update_waits = False
        self._require_update()

    def _on_update_gone(self) -> None:
        if getattr(self, "_update_release", None) is None or getattr(self, "_update_busy", None) is not None:
            return
        studio_core.set_studio_pref("update_release", None)
        self._set_update(None)

    def _set_update(self, release) -> None:
        self._update_release = release
        self._update_state_changed()

    def _update_state_changed(self, progress_only: bool = False) -> None:
        """The Update button's look follows this (StudioQuickWindow passes it to the QML header). The
        tray menu is rebuilt when the state changes, not on every percent of a download."""
        if not progress_only:
            self._rebuild_tray_menu()

    def update_label(self) -> str:
        release = getattr(self, "_update_release", None)
        if release is None:
            return ""
        progress = getattr(self, "_update_busy", None)
        if progress is not None:
            return tr('جارٍ التنزيل %{0}', int(progress * 100)) if progress < 1 else tr('جارٍ التحديث…')
        return tr('حدّث إلى {0}', release.version)

    def start_update(self) -> None:
        """The Update button: download the Setup, check its SHA-256, run it, and close so it can work.
        Run from source (no Setup can replace it), the release page opens instead."""
        import self_update

        release = getattr(self, "_update_release", None)
        if release is None or getattr(self, "_update_busy", None) is not None:
            return
        if not self_update.can_self_update() or not release.setup_url:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices

            QDesktopServices.openUrl(QUrl(release.page))
            return
        self._update_busy = 0.0
        self._update_state_changed()

        def work() -> None:
            try:
                path = self_update.download(release, progress=self._update_progress.emit)
            except self_update.UpdateError as exc:
                self._update_ready.emit(None, str(exc))
                return
            except Exception as exc:  # noqa: BLE001 - shown to the person, nothing was changed
                self._update_ready.emit(None, str(exc) or exc.__class__.__name__)
                return
            self._update_ready.emit(path, "")

        threading.Thread(target=work, name="update-download", daemon=True).start()

    def _on_update_progress(self, fraction: float) -> None:
        before = getattr(self, "_update_busy", None)
        if before is None or int(fraction * 100) == int(before * 100):
            return                                   # one repaint per percent
        self._update_busy = fraction
        self._update_state_changed(progress_only=True)

    def _on_update_ready(self, path, error: str) -> None:
        import self_update

        if path is not None:
            try:
                self_update.launch_setup(path)
            except OSError as exc:
                error = str(exc)
            else:
                self._update_busy = 1.0
                self._update_state_changed()
                QTimer.singleShot(600, self._quit_app)       # the Setup closes us anyway; leave first
                return
        self._update_busy = None
        self._update_state_changed()
        release = getattr(self, "_update_release", None)
        self._update_failed = release.tag if release is not None else ""
        choice = warn(self, tr('تعذّر التحديث'),
                      error + "\n\n" + tr('لم يتغيّر شيء. حاول مرة ثانية، أو نزّل الإصدار من صفحته.'),
                      buttons=QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                      default=QMessageBox.StandardButton.No, action=tr('افتح صفحة الإصدار'))
        if choice == QMessageBox.StandardButton.Yes and release is not None:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices

            QDesktopServices.openUrl(QUrl(release.page))

    def _on_tray_message_clicked(self) -> None:
        click, self._tray_click = self._tray_click, None
        if click and not self._click_is_clear(on_screen_only=click[0] == "update"):
            click = None                             # not sure which notification it was: open the studio
        if self._tray_shown:
            self._tray_shown.pop()                   # a click answers one notice (Windows removes it)
        if not click:
            self._bring_studio_front()
        elif click[0] == "relay":
            self._on_open_relay(target_key=click[2], session_cli=click[1])
        elif click[0] == "open":
            self._on_focus_or_launch(click[1])
        elif click[0] == "session":                  # that session finished, waits for you, or its
            try:                                     # account renewed: go to the account that has it
                studio_core.raise_account_window(click[1])
                studio_core.open_session_in_account(click[1], click[2])
            except (OSError, RuntimeError, ValueError):
                self._on_focus_or_launch(click[1])
        elif click[0] == "history":
            self._on_open_history()
        elif click[0] == "update":
            self._bring_studio_front()
            self.start_update()
        elif click[0] == "url":
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices

            QDesktopServices.openUrl(QUrl(click[1]))
        else:
            self._bring_studio_front()

    def _on_limit_hits(self, hits: list) -> None:
        """A session just stopped on a limit: continue it on another account.

        Autopilot "ask" shows a corner card with Move / Cancel, "auto" counts down and moves by
        itself (compact summary, then opens the target account). "off" only notifies.
        """
        import studio_features

        now = time.time()
        hits = [h for h in hits if now - self._limit_snoozed.get(h[0], 0.0) > LIMIT_SNOOZE_SECONDS]
        if not hits or (self._toast is not None and self._toast_cli == hits[0][0]):
            return                                   # told to leave it alone, or already on screen
        cli, title, source_key = hits[0]
        source = next((s for s in self._snapshots if s.key == source_key), None)
        self._waiting[source_key] = (cli, title)          # until it is moved or its account renews
        mode = studio_features.autopilot_mode()
        if mode != "off" and not self._autopilot_busy:
            sess = next((x for x in studio_core.list_code_sessions() if x.cli_session_id == cli), None)
            target = studio_features.choose_relay_target(self._snapshots, source_key, sess.cwd if sess else "")
            if sess is not None and target is not None:
                self._offer_autopilot(sess, target, countdown=mode == "auto")
                return
        others = [s for s in self._snapshots if s.key != source_key]
        best = studio_core.pick_best_account(others)
        name = source.display_name if source else source_key
        if best is None:
            self._notify(tr('{0} وصل إلى حده', name), tr('الجلسة «{0}» توقفت، ولا يوجد حساب آخر برصيد الآن.', title), None)
            return
        self._notify(tr('{0} وصل إلى حده', name),
                     tr('الجلسة «{0}» توقفت. اضغط هنا لنقلها إلى {1} وإكمالها.', title, best.display_name),
                     ("relay", cli, best.key))

    def _announce_quota_changes(self, snapshots: list[studio_core.AccountSnapshot]) -> None:
        import studio_features

        alert_at = studio_features.alert_level()
        if not self._quota_primed:
            # Opening the app is not news: remember what is already near or at the limit, tell nothing.
            read = [s for s in snapshots if s.signed_in and s.rows]
            if not read:
                return
            self._quota_primed = True
            for s in read:
                worst, label, reset = studio_core.account_bottleneck(s)
                if worst >= 95:
                    self._full_keys.add(s.key)
                if worst >= alert_at:
                    self._alerted.add((s.key, label, reset))
            return
        for s in snapshots:
            if not s.signed_in or not s.rows:
                continue
            worst, label, reset = studio_core.account_bottleneck(s)
            if worst >= 95:
                self._full_keys.add(s.key)
            if worst >= alert_at and (s.key, label, reset) not in self._alerted:
                self._alerted.add((s.key, label, reset))
                if self._offer_before_limit(s, snapshots):
                    continue                         # a session is working there: offer to move it now
                best = studio_core.pick_best_account([o for o in snapshots if o.key != s.key])
                body = tr('استُهلك %{0:.0f} من حد {1}.', worst, label)
                if best is not None:
                    body += " " + tr('الأنسب الآن: {0}.', best.display_name)
                self._notify(tr('{0} قريب من الحد', s.display_name), body,
                             ("open", best.key) if best is not None else None)

    def _announce_renewals(self, snapshots: list[studio_core.AccountSnapshot]) -> None:
        """An account that was at its limit can be used again: say so when it happens.

        This runs on every refresh, the local one every 8-30 s included, and a window counts as
        renewed as soon as its reset time passes (usage.renewed_rows). It used to wait for the next
        reading from claude.ai: every 20 minutes in the tray, 30 for a closed account."""
        if not self._quota_primed:
            return
        for s in snapshots:
            if s.key not in self._full_keys or not s.signed_in or not s.rows:
                continue
            worst, _label, _reset = studio_core.account_bottleneck(s)
            if worst >= 95:
                continue                             # still full, or its other window is
            self._full_keys.discard(s.key)
            icon = self._account_notice_icon(s.key)
            waiting = self._waiting.pop(s.key, None)
            if waiting is not None:                  # the session that stopped here can go on here now
                self._notify(tr('{0} متاح من جديد', s.display_name),
                             tr('اضغط هنا لتكمل «{0}» فيه.', waiting[1]), ("session", s.key, waiting[0]), icon)
                continue
            self._notify(tr('{0} متاح من جديد', s.display_name),
                         tr('تجدد الحد، والمستخدم الآن %{0:.0f}.', worst), ("open", s.key), icon)

    def _account_notice_icon(self, key: str) -> str:
        if key == studio_core.MAIN_KEY:
            return ""
        try:
            return str(studio_core.ensure_profile_icon(key))
        except Exception:  # noqa: BLE001 - the studio's own icon then
            return ""

    def _check_finished_sessions(self) -> None:
        """A Claude Code session in one of the accounts finished answering, or stopped to wait for you
        (a permission, a question): tell it here, with the account's name and icon. Claude Desktop's
        own notice says only "Claude"; with it turned off, this one keeps the "waiting" alert too."""
        import session_done
        import studio_dialogs

        if getattr(self, "_quitting", False):
            return
        try:
            states = studio_core.live_session_states()
        except Exception:  # noqa: BLE001 - try again on the next tick
            return
        notices = self._done_watch.step(states, time.monotonic())
        if not notices or not studio_dialogs.session_done_enabled():
            return
        focused = self._focused_account()
        for n in notices:
            if not n.key or n.key == focused:
                continue                             # a terminal session, or you are looking at it
            if n.kind == session_done.DONE and limit_watch.stopped_on_limit(n.cli_session_id):
                continue                             # it stopped on the limit: that has its own notice
            snap = next((s for s in self._snapshots if s.key == n.key), None)
            account = snap.display_name if snap else studio_core.effective_display_name(
                n.key, studio_core.get_profile_alias(n.key))
            title = n.name or self._session_title(n.cli_session_id)
            if n.kind == session_done.WAITING:
                head = tr('الجلسة «{0}» تنتظرك', title) if title else tr('جلسة تنتظرك')
            else:
                head = tr('انتهت «{0}»', title) if title else tr('انتهت جلسة')
            self._notify(head, tr('في {0}. اضغط هنا لفتحها.', account),
                         ("session", n.key, n.cli_session_id), self._account_notice_icon(n.key), always=True)

    def _session_title(self, cli: str) -> str:
        try:
            sess = next((x for x in studio_core.list_code_sessions(include_metrics=False)
                         if x.cli_session_id == cli), None)
        except Exception:  # noqa: BLE001 - the notice says "the session" then
            return ""
        return sess.title if sess is not None else ""

    def _focused_account(self) -> str:
        """The account whose Claude window is in front right now, or ""."""
        import ctypes
        from ctypes import wintypes

        try:
            user32 = ctypes.WinDLL("user32")
            user32.GetForegroundWindow.restype = wintypes.HWND
            user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
            user32.GetAncestor.restype = wintypes.HWND
            front = user32.GetAncestor(user32.GetForegroundWindow(), 2)        # GA_ROOT
        except Exception:  # noqa: BLE001
            return ""
        return next((s.key for s in self._snapshots if front and front in (s.window_handles or [])), "")

    def _offer_before_limit(self, snap, snapshots) -> bool:
        """An account just crossed the alert level while one of its sessions is open: offer to move
        that session before it stops mid-task. Only with autopilot on, and never over another card."""
        import studio_features

        if studio_features.autopilot_mode() == "off" or self._toast is not None or self._autopilot_busy:
            return False
        try:
            runs = studio_core.running_sessions()
        except Exception:  # noqa: BLE001 - a hint only
            return False
        here = [(cli, any(r.busy for r in rs)) for cli, rs in runs.items() if any(r.key == snap.key for r in rs)]
        if not here:
            return False
        cli = sorted(here, key=lambda c: not c[1])[0][0]        # the one answering first
        sess = next((x for x in studio_core.list_code_sessions() if x.cli_session_id == cli), None)
        if sess is None:
            return False
        target = studio_features.choose_relay_target(snapshots, snap.key, sess.cwd)
        if target is None:
            return False
        self._offer_autopilot(sess, target, countdown=False, stopped=False,
                              title=tr('{0} قريب من الحد', snap.display_name))
        return True

    # --- autopilot --- #
    def _relay_choices(self, source_key: str) -> list[tuple]:
        """(key, label, icon) for every account the card can send a session to."""
        out = []
        for snap in self._snapshots:
            if snap.key == source_key or not snap.signed_in or not studio_core.relay_target_ready(snap):
                continue
            chip, _, _ = _format_quota_chip(snap)
            out.append((snap.key, snap.display_name + (f"  ·  {chip}" if chip else ""), _account_icon(snap, 16)))
        return out

    def _offer_autopilot(self, sess, target, *, countdown: bool, stopped: bool = True, title: str = "") -> None:
        import studio_extras
        import studio_features

        if self._toast is not None:
            self._toast.close()
        source = next((s for s in self._snapshots if s.key == sess.source_key), None)
        src_name = source.display_name if source else sess.source_name
        seconds = studio_features.autopilot_countdown() if countdown else 0
        title = title or (tr('وصل للحد') if stopped else tr('نقل الجلسة'))
        whole = saved_relay_mode()[0] == "same"
        try:
            busy = whole and bool(studio_core.busy_where(studio_core.session_runs(sess.cli_session_id)))
        except Exception:  # noqa: BLE001 - only picks the button's words
            busy = False
        if busy:
            action = tr('انقلها عند انتهائها')       # the same session cannot move while it answers
        else:
            action = tr('انقلها الآن') if countdown else tr('انقل وأكمل')
        # a stopped session left where it is comes back when its account renews (_announce_quota_changes)
        toast = studio_extras.AutopilotToast(
            title, sess.title, src_name, target.display_name, action,
            seconds=seconds, dismiss=tr('انتظر التجديد') if stopped else tr('ليس الآن'),
            target_key=target.key, choices=self._relay_choices(sess.source_key))
        toast.accepted.connect(lambda key: self._run_autopilot(sess, key or target.key))
        toast.dismissed.connect(lambda: self._limit_snoozed.__setitem__(sess.cli_session_id, time.time()))
        toast.destroyed.connect(lambda *_: setattr(self, "_toast", None))
        self._toast = toast
        self._toast_cli = sess.cli_session_id
        toast.popup()

    def _run_autopilot(self, sess, target_key: str, mode: tuple | None = None) -> None:
        """Move in the background the way the relay window is set to: the same session in full
        (nothing copied; it waits if the session is answering right now) or a compact summary.
        The target account then opens it (no restart)."""
        import studio_features

        mode = mode or saved_relay_mode()
        updating = studio_core.claude_hold.held()    # it goes once Claude is updated (ClaudeUpdater)
        if self._autopilot_busy or updating:         # one move at a time: this one goes next, never lost
            queue = self.__dict__.setdefault("_move_queue", [])
            if all(q[0].cli_session_id != sess.cli_session_id for q in queue):
                queue.append((sess, target_key, mode))
                self._notify(tr('النقل التالي في الدور'),
                             tr('الجلسة «{0}» تنتقل بعد أن ينتهي تحديث Claude.', sess.title) if updating
                             else tr('الجلسة «{0}» تنتقل حين ينتهي النقل الجاري.', sess.title), None, always=True)
            return
        whole = mode[0] == "same"
        if whole:
            try:
                answering = studio_core.busy_where(studio_core.session_runs(sess.cli_session_id))
            except Exception:  # noqa: BLE001 - resume_in_account checks again
                answering = ""
            if answering:
                self._move_when_idle(sess, target_key, answering)
                return
        self._autopilot_busy = True
        target = next((s for s in self._snapshots if s.key == target_key), None)
        name = target.display_name if target else target_key
        source = next((s for s in self._snapshots if s.key == sess.source_key), None)
        src_name = source.display_name if source else sess.source_name
        job = _Job(self)
        self._autopilot_job = job

        def work() -> dict:
            if whole:
                found = studio_core.resume_in_account(sess, target_key)
                res = {"status": "same", "delivery": found.get("status"), "source_open": found.get("source_open"),
                       "model": found.get("model"), "effort": found.get("effort"), "settings": found.get("settings")}
                archive_old_session(sess, res, str(res["delivery"]))
                return res
            res = studio_core.compact_relay_code_session(
                sess, target_key, model_override=mode[1], effort_override=mode[2],
                detail=studio_features.relay_detail(), write_entry=False)
            if res.get("status") in ("copied", "already_exists") and res.get("cli"):
                if res.get("status") == "copied":             # on the model and effort it ran on
                    res["delivery"], res["settings"] = studio_core.deliver_compact(res, target_key)
                else:
                    res["delivery"] = studio_core.deliver_session(
                        target_key, str(res["cli"]), lambda: studio_core.write_relay_entry(res))
                archive_old_session(sess, res, str(res["delivery"]))   # it carries on there now
            return res

        def done(result) -> None:
            self._autopilot_busy = False
            status = result.get("status") if isinstance(result, dict) else ""
            if status not in ("copied", "already_exists", "same"):
                self._notify(tr('تعذر النقل'), tr('لم تصل الجلسة إلى {0}. جرّب من «نقل الجلسات…».', name),
                             ("relay", sess.cli_session_id, target_key), always=True)
                self._next_move()
                return
            for key, (cli, _title) in list(self._waiting.items()):
                if cli == sess.cli_session_id:
                    self._waiting.pop(key, None)         # it goes on elsewhere: no renewal reminder
            delivery = result.get("delivery")
            if delivery == "written" and studio_core.account_running(target_key):
                # the link was not taken: the window shows it once it restarts, which is the owner's
                # to do (an open window is never closed by a move)
                body = tr('أعد تشغيل نافذة الحساب لتظهر الجلسة.')
            elif delivery == "written":
                self._on_focus_or_launch(target_key)
                body = tr('افتح الجلسة في تبويب Code واكتب «أكمل».')
            elif delivery == "not_opened":
                body = tr('لم يفتحها {0} تلقائياً. في تبويب Code عنده، استخدم زر استيراد جلسات Claude Code (Import … CLI sessions).', name)
            else:
                body = tr('الجلسة مفتوحة الآن هناك. اكتب «أكمل» لتتابع.')
            if whole and result.get("source_open") and delivery != "not_opened" \
                    and result.get("archive") != "done":
                body += "\n" + tr('ما زالت مفتوحة في {0} أيضاً: أكملها في {1} فقط حتى لا تتفرّع.', src_name, name)
            pick = studio_core.settings_note(str(result.get("model") or ""), str(result.get("effort") or ""),
                                             str(result.get("settings") or ""))
            if pick:                                     # the model and effort could not be set there
                body += "\n" + pick
            note = finish_archive(self, sess, target_key, result, src_name)
            if note:
                body += "\n" + note
            self._notify(tr('نُقلت «{0}» إلى {1}.', sess.title, name), body, ("open", target_key), always=True)
            self._next_move()
            QTimer.singleShot(2500, lambda: self.refresh_accounts(fetch_usage=False))

        def failed(msg: str) -> None:
            self._autopilot_busy = False
            self._notify(tr('تعذر النقل'), msg, ("relay", sess.cli_session_id, target_key), always=True)
            self._next_move()

        job.done.connect(done)
        job.failed.connect(failed)
        job.start(work)

    def _next_move(self) -> None:
        """Start the move that waited for the last one (see _run_autopilot)."""
        queue = self.__dict__.get("_move_queue") or []
        if queue and not self._autopilot_busy and not studio_core.claude_hold.held():
            sess, key, mode = queue.pop(0)
            QTimer.singleShot(1500, lambda: self._run_autopilot(sess, key, mode))

    def move_by_default(self, sess, target_key: str) -> None:
        """A quick move (the button on a window, the history menu) made the default way: the same
        session in full waits for an answer under way; a summary is made right away."""
        mode = saved_relay_mode()
        if mode[0] == "same":
            self.queue_move_when_idle(sess, target_key)
        else:
            self._run_autopilot(sess, target_key, mode)

    # --- a move that waits for the session to finish answering --- #
    def queue_move_when_idle(self, sess, target_key: str) -> None:
        """The relay window's «move when it finishes»: the same session, moved once it stops answering."""
        where = ""
        try:
            where = studio_core.busy_where(studio_core.session_runs(sess.cli_session_id))
        except Exception:  # noqa: BLE001
            pass
        if where:
            self._move_when_idle(sess, target_key, where)
        else:
            self._run_autopilot(sess, target_key, ("same", None, None))

    def _move_when_idle(self, sess, target_key: str, where: str) -> None:
        self._idle_moves[sess.cli_session_id] = (sess, target_key, time.time())
        target = next((s for s in self._snapshots if s.key == target_key), None)
        name = target.display_name if target else target_key
        self._notify(tr('بانتظار انتهاء الجلسة'),
                     tr('الجلسة «{0}» تعمل الآن في {1}. ستنتقل إلى {2} كاملة وحدها حين تنتهي من ردّها.', sess.title, where, name),
                     None, always=True)
        if not self._idle_timer.isActive():
            self._idle_timer.start()

    def _cancel_idle_move(self, cli: str) -> None:
        entry = self._idle_moves.pop(cli, None)
        if entry is not None:
            self._notify(tr('أُلغي النقل المنتظر'), tr('الجلسة «{0}» تبقى في حسابها.', entry[0].title), None, always=True)
        if not self._idle_moves:
            self._idle_timer.stop()

    def _check_idle_moves(self) -> None:
        if self._idle_checking or not self._idle_moves:
            if not self._idle_moves:
                self._idle_timer.stop()
            return
        if studio_core.claude_hold.held():
            return                                       # Claude is being updated: they go after it
        self._idle_checking = True
        clis = list(self._idle_moves)
        job = _Job(self)

        def work() -> dict:
            runs = studio_core.running_sessions()          # one read of the registry for all of them
            return {cli: bool(studio_core.busy_where(runs.get(cli, []))) for cli in clis}

        def done(busy: dict) -> None:
            self._idle_checking = False
            now = time.time()
            for cli, answering in busy.items():
                entry = self._idle_moves.get(cli)
                if entry is None:
                    continue
                sess, key, since = entry
                if not answering and not self._autopilot_busy:
                    self._idle_moves.pop(cli, None)
                    self._run_autopilot(sess, key, ("same", None, None))
                elif answering and now - since > IDLE_WAIT_SECONDS:
                    self._idle_moves.pop(cli, None)
                    self._notify(tr('أُلغي النقل المنتظر'),
                                 tr('الجلسة «{0}» ما زالت تعمل بعد ساعات. انقلها بنفسك حين تنتهي.', sess.title),
                                 ("relay", cli, key), always=True)
            if not self._idle_moves:
                self._idle_timer.stop()

        def failed(_msg: str) -> None:
            self._idle_checking = False

        job.done.connect(done)
        job.failed.connect(failed)
        job.start(work)

    def _relay_current_now(self) -> None:
        """Hotkey / tray: move the session touched most recently to the best other account."""
        import studio_features

        if not self._ensure_unlocked():
            return
        sess = studio_features.latest_session(studio_core.list_code_sessions())
        if sess is None:
            self._notify(studio_core.APP_NAME, tr('لا توجد جلسات Code على هذا الجهاز بعد.'), None)
            return
        target = studio_features.choose_relay_target(self._snapshots, sess.source_key, sess.cwd)
        if target is None:
            self._on_open_relay(session_cli=sess.cli_session_id)
            return
        self._offer_autopilot(sess, target, countdown=False, stopped=False)

    # --- reminders & report --- #
    def _remind_sign_ins(self, snapshots: list[studio_core.AccountSnapshot]) -> None:
        if not studio_core.get_studio_pref("login_reminder", True):
            return
        now = time.time()
        today = time.strftime("%Y-%m-%d")
        for s in snapshots:
            left = s.login_expires - now if s.login_expires else 0
            if 0 < left < 3 * 86400 and (s.key, today) not in self._reminded:
                self._reminded.add((s.key, today))
                days = max(1, int(left // 86400))
                self._notify(tr('{0}: ينتهي تسجيل الدخول قريباً', s.display_name),
                             tr('يبقى {0} يوم. اضغط هنا لفتح الحساب فيتجدد تلقائياً.', days), ("open", s.key))
                return

    def _remind_subscriptions(self, snapshots: list[studio_core.AccountSnapshot]) -> None:
        """Once a day, the first account whose plan stops (not renews) within 3 days."""
        if not studio_core.get_studio_pref("sub_reminder", True):
            return
        now = time.time()
        today = time.strftime("%Y-%m-%d")
        for s in snapshots:
            if not s.sub_ends or s.sub_renews or ("sub", s.key, today) in self._reminded:
                continue
            days = studio_core.days_until(s.sub_ends, now)
            if 0 <= days <= 3:
                self._reminded.add(("sub", s.key, today))
                body = tr('ينتهي اليوم.') if days == 0 else tr('يبقى {0} يوم.', days)
                self._notify(tr('{0}: الاشتراك ينتهي قريباً', s.display_name), body, ("open", s.key))
                return

    def _maybe_weekly_report(self, snapshots: list[studio_core.AccountSnapshot]) -> None:
        import studio_dialogs
        import usage_history

        if not studio_core.get_studio_pref("weekly_report", True):
            return
        now = time.time()
        week = usage_history.week_id(now)
        last = studio_core.get_studio_pref("weekly_report_week", "")
        if not last:                                   # first run: start counting from next week
            studio_core.set_studio_pref("weekly_report_week", week)
            return
        if last == week:
            return
        studio_core.set_studio_pref("weekly_report_week", week)
        data = usage_history.load()
        if not any(usage_history.has_data(data, s.key) for s in snapshots):
            return
        self._notify(tr('ملخص الأسبوع'), studio_dialogs.weekly_summary_text(snapshots, data, now), ("history",))

    def update_tray_ring(self) -> None:
        """Tray icon = the mark inside a ring of what the best account has left."""
        import studio_extras

        if not self._tray:
            return
        base = studio_widgets.load_asset_pixmap("tray_mark.png", 64)
        best = studio_core.pick_best_account(self._snapshots)
        left = None
        if studio_core.get_studio_pref("tray_ring", True) and best is not None:
            worst, _, _ = studio_core.account_bottleneck(best)
            left = 100.0 - worst if worst >= 0 else None
        self._tray.setIcon(studio_extras.tray_ring_icon(base, left) if base is not None else self._icon)
        if best is not None and left is not None:
            self._tray.setToolTip(f"{studio_core.APP_NAME}\n{best.display_name}: {left:.0f}%")

    # --- lock --- #
    def _ensure_unlocked(self) -> bool:
        import studio_extras

        if not self._locked:
            return True
        if studio_extras.PinDialog.unlock(self if self.isVisible() else None):
            self._locked = False
            return True
        return False

    # --- first run --- #
    def _maybe_welcome(self) -> None:
        if studio_core.get_studio_pref("onboarded", False):
            return
        profiles = engine.list_profiles(engine.PROJECT_DIR / engine.CLAUDE.profiles_dirname)
        if profiles:                               # an existing user: no guide, just remember
            studio_core.set_studio_pref("onboarded", True)
            return
        self._on_open_guide()

    # --- automatic error reports (auto_report): asked once, and after a crash while unanswered --- #
    def _check_reports(self) -> None:
        import auto_report

        try:
            crashes = auto_report.last_run_crashes()
        except Exception:  # noqa: BLE001
            crashes = []
        if auto_report.enabled():
            auto_report.report_crashes(crashes)
            return
        if auto_report.answered() or getattr(self, "_quitting", False):
            return
        if crashes:
            self._ask_reports(crashes)
        elif not studio_core.get_studio_pref("auto_reports_asked", False):
            if self.isVisible() and not self.isMinimized():
                self._ask_reports([])
            else:
                self._ask_reports_on_show = True             # started in the tray: ask when it opens

    def _ensure_warmup_task(self) -> None:
        """A scheduled warm-up whose Windows task points at a copy of the app that moved is mended,
        off the UI thread (schtasks)."""
        def work() -> None:
            try:
                import warmup

                fixed = warmup.ensure_task()
                if fixed in ("created", "fixed"):
                    import crash_log

                    crash_log.note(f"warm-up task {fixed}: it now runs this copy of the app")
            except Exception as exc:  # noqa: BLE001 - the next start tries again
                _report_error(exc, "warm-up task check")

        threading.Thread(target=work, name="warmup-task", daemon=True).start()

    def _ask_reports(self, crashes: list) -> None:
        import auto_report

        self._ask_reports_on_show = False
        studio_core.set_studio_pref("auto_reports_asked", True)
        if crashes:
            title = tr('أُغلق البرنامج فجأة آخر مرة')
            text = tr('نرسل تقرير العطل للمطوّر ليصلحه؟')
        else:
            title = tr('ساعدنا نصلّح الأعطال')
            text = tr('إذا صار خطأ أو انغلق البرنامج فجأة، يرسل البرنامج تقريراً للمطوّر بنفسه.')
        text += "\n" + tr('التقرير فيه إصدار البرنامج وويندوز وClaude، ونص الخطأ ومكانه في الكود. '
                           'لا بريد ولا أسماء حسابات ولا محادثات ولا توكنز. تقدر تغيّر هذا من الإعدادات متى شئت.')
        box = build_brand_box(self, "question", title, text, QMessageBox.StandardButton.NoButton)
        always = box.addButton(tr('إرسال تلقائي'), QMessageBox.ButtonRole.AcceptRole)
        once = box.addButton(tr('أرسل هذه المرة فقط'), QMessageBox.ButtonRole.ActionRole) if crashes else None
        box.addButton(tr('لا، شكراً'), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(always)
        motion_fx.run_dialog(box)
        clicked = box.clickedButton()
        if clicked is always:
            auto_report.set_enabled(True)
            auto_report.report_crashes(crashes)
        elif once is not None and clicked is once:
            auto_report.report_crashes(crashes, force=True)       # still unanswered: asked after a crash
        else:
            auto_report.set_enabled(False)

    def _on_open_guide(self) -> None:
        import studio_extras

        self._bring_studio_front()
        while motion_fx.run_dialog(studio_extras.WelcomeGuide(self)) == 2:     # 2 = language changed: reopen
            pass
        self.refresh_accounts(fetch_usage=True)

    # --- ChatGPT accounts (gpt_accounts, gpt_move, gpt_dialog) --- #
    def _on_open_gpt(self) -> None:
        import gpt_dialog

        if self._ensure_unlocked():
            motion_fx.run_dialog(gpt_dialog.GptAccountsDialog(self))

    def _on_open_gpt_move(self) -> None:
        import gpt_dialog

        if self._ensure_unlocked():
            motion_fx.run_dialog(gpt_dialog.GptMoveDialog(self))

    def _on_open_gpt_account(self, key: str) -> None:
        import gpt_accounts

        try:
            gpt_accounts.open_account(key)
        except gpt_accounts.GptError as exc:
            warn(self, tr('تعذر فتح ChatGPT'), str(exc))
        except Exception as exc:  # noqa: BLE001
            fail(self, tr('تعذر فتح ChatGPT'), str(exc))

    @staticmethod
    def _has_gpt_accounts() -> bool:
        """An added ChatGPT account, or a ChatGPT signed in on this PC."""
        import gpt_accounts

        try:
            return bool(gpt_accounts.account_keys()) or (gpt_accounts.main_home() / "auth.json").is_file()
        except OSError:
            return False

    def _add_gpt_menu(self, menu) -> None:
        """The tray's ChatGPT accounts, each a click away, with what is left of its limit. Shown once
        there is one."""
        if not self._has_gpt_accounts():
            return
        sub = menu.addMenu(glass.menu_icon("add_account") or svg_icons.svg_icon("tag", "#E9DFD2", 14),
                           tr('حسابات ChatGPT'))
        sub.setToolTipsVisible(True)
        sub.aboutToShow.connect(lambda: self._fill_gpt_menu(sub))   # fresh each time: open or closed

    def _fill_gpt_menu(self, sub) -> None:
        import gpt_accounts

        sub.clear()
        try:
            accounts = gpt_accounts.list_accounts()
        except Exception:  # noqa: BLE001 - a failed scan leaves only the two actions below
            accounts = []
        for acc in accounts:
            left = gpt_accounts.left_pct(gpt_accounts.cached_usage(acc.key))
            text = acc.name + (f"  ·  {tr('باقي %{0:.0f}', left)}" if left is not None else "")
            act = sub.addAction(svg_icons.svg_icon("external", "#7BD88F" if acc.running else "#E9DFD2", 14), text)
            act.setToolTip(tr('مفتوح') if acc.running else tr('مغلق'))
            act.triggered.connect(lambda _=False, k=acc.key: self._on_open_gpt_account(k))
        if accounts:
            sub.addSeparator()
        sub.addAction(glass.menu_icon("add_account") or svg_icons.svg_icon("tag", "#E9DFD2", 14),
                      tr('إدارة حسابات ChatGPT…'), self._on_open_gpt)
        sub.addAction(glass.menu_icon("relay") or svg_icons.svg_icon("relay", "#E9DFD2", 14),
                      tr('نقل المحادثات والمشاريع…'), self._on_open_gpt_move)

    # --- more tools --- #
    def _on_open_search(self) -> None:
        import studio_extras

        if self._ensure_unlocked():
            motion_fx.run_dialog(studio_extras.ConversationSearchDialog(self))

    def _on_open_sync(self) -> None:
        import studio_extras

        if self._ensure_unlocked():
            motion_fx.run_dialog(studio_extras.SyncSetupDialog(self._snapshots, self))

    def _on_open_tokens(self) -> None:
        import token_dialog

        if self._ensure_unlocked():
            motion_fx.run_dialog(token_dialog.TokenUsageDialog(self._snapshots, self))

    def _on_open_warmup(self) -> None:
        import warmup_dialog

        if self._ensure_unlocked():
            motion_fx.run_dialog(warmup_dialog.WarmupDialog(self._snapshots, self))

    def _warmup_tick(self) -> None:
        """Every minute: the scheduled slot if the Task Scheduler task did not warm it (one run per
        slot), and auto mode: an account whose 5-hour window ended a minute ago sends its message."""
        import warmup

        snaps = list(self._snapshots)
        try:
            due = warmup.is_due()
            auto = not getattr(self, "_auto_warming", False) and bool(warmup.auto_targets(snaps))
        except Exception:  # noqa: BLE001 - a broken pref must never disturb the window
            return
        if due:
            threading.Thread(target=warmup.run_if_due, daemon=True).start()
        if auto:
            self._auto_warming = True

            def run() -> None:
                try:
                    warmup.run_auto_if_due(snaps=snaps)
                except Exception:  # noqa: BLE001 - a broken run must never reach the window; the next tick tries again
                    pass
                finally:
                    self._auto_warming = False

            threading.Thread(target=run, daemon=True).start()

    def _on_open_modes(self) -> None:
        import studio_extras

        if self._ensure_unlocked():
            motion_fx.run_dialog(studio_extras.WorkModesDialog(self._snapshots, self._on_focus_or_launch, self))

    def _launch_mode(self, name: str) -> None:
        import studio_features

        if self._ensure_unlocked():
            studio_features.launch_work_mode(name, {s.key for s in self._snapshots}, self._on_focus_or_launch)

    def _add_work_modes_menu(self, menu) -> None:
        import studio_features

        modes = studio_features.work_modes()
        sub = menu.addMenu(glass.menu_icon("modes") or svg_icons.svg_icon("layers", "#E9DFD2", 14), tr('أوضاع العمل'))
        for name in sorted(modes):
            act = QAction(name, sub)
            act.triggered.connect(lambda _=False, n=name: self._launch_mode(n))
            sub.addAction(act)
        if modes:
            sub.addSeparator()
        manage = QAction(tr('إدارة الأوضاع…'), sub)
        manage.triggered.connect(self._on_open_modes)
        sub.addAction(manage)

    def _on_tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._bring_studio_front()

    def _bring_studio_front(self) -> None:
        if not self._ensure_unlocked():
            return
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self._emblem.trigger_sheen()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if getattr(self, "_ask_reports_on_show", False):
            self._ask_reports_on_show = False
            QTimer.singleShot(1200, lambda: self._ask_reports([]))
        QTimer.singleShot(1500, self._require_update)
        self._stamp_taskbar_identity()
        self._poll_timer.setInterval(_POLL_VISIBLE_MS)
        self._set_usage_pace(visible=True)
        if self._cards_dirty and self._snapshots:
            self._render_cards(animate_gauges=False)
            self._cards_dirty = False

    def _stamp_taskbar_identity(self) -> None:
        """Stamp the studio's own AppUserModelID + icon onto its window.

        The process-wide AUMID alone is not enough when pythonw.exe is pinned to the taskbar:
        Windows still groups the window under that pin and shows Python's icon. Window
        properties win over both, and the relaunch command makes "Pin to taskbar" reopen the studio.
        """
        if sys.platform != "win32" or QApplication.platformName() != "windows":
            return
        hwnd = int(self.winId())
        if not hwnd or getattr(self, "_stamped_hwnd", 0) == hwnd:
            return
        self._stamped_hwnd = hwnd
        relaunch = studio_core.studio_command_line()

        try:
            icon = str(studio_core.ensure_studio_app_ico())
        except Exception:
            icon = ""
        taskbar_tagger.stamp_own_window(hwnd, STUDIO_APP_ID, studio_core.APP_NAME, icon, relaunch)

    def _set_usage_pace(self, *, visible: bool) -> None:
        floating = getattr(self, "floating", None)
        on_screen = visible or (floating is not None and floating.isVisible())
        visible_ms = self._usage_visible_ms()
        import studio_dialogs

        hidden_ms = studio_dialogs.USAGE_HIDDEN_MIN * 60_000    # sitting in the tray: ask the servers less
        ms = visible_ms if on_screen else max(hidden_ms, visible_ms)
        if self._usage_timer.interval() != ms:
            self._usage_timer.setInterval(ms)

    def _usage_visible_ms(self) -> int:
        import studio_dialogs

        return studio_dialogs.usage_interval_min() * 60_000

    def apply_usage_interval(self) -> None:
        self._set_usage_pace(visible=self.isVisible() and not self.isMinimized())

    # --- system-wide shortcuts --- #
    def apply_global_hotkeys(self) -> None:
        import global_hotkeys
        import studio_dialogs

        app = QApplication.instance()
        if self._hotkeys is not None:
            self._hotkeys.unregister()
            if app is not None:
                app.removeNativeEventFilter(self._hotkeys)
            self._hotkeys = None
        if not studio_dialogs.hotkeys_enabled() or sys.platform != "win32" or app is None:
            return
        self._hotkeys = global_hotkeys.GlobalHotkeys(int(self.winId()), self._on_global_hotkey,
                                                     studio_dialogs.hotkey_modifier())
        app.installNativeEventFilter(self._hotkeys)
        self._hotkeys.register()

    def hotkey_failures(self) -> list[str]:
        return list(self._hotkeys.failed) if self._hotkeys is not None else []

    def _on_global_hotkey(self, action) -> None:
        import global_hotkeys

        if action == global_hotkeys.FLOATING:
            self._toggle_floating()
            return
        if action == global_hotkeys.RELAY_NOW:
            self._relay_current_now()
            return
        if action == global_hotkeys.BEST:
            best = studio_core.pick_best_account(self._snapshots)
            if best is not None:
                self._on_focus_or_launch(best.key)
            return
        if isinstance(action, int) and 0 <= action < len(self._snapshots):
            self._on_focus_or_launch(self._snapshots[action].key)

    def _release_hotkeys(self) -> None:
        if self._hotkeys is not None:
            self._hotkeys.unregister()
            app = QApplication.instance()
            if app is not None:
                app.removeNativeEventFilter(self._hotkeys)
            self._hotkeys = None

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        import studio_features

        if studio_features.pin_enabled() and not self.isMinimized():
            self._locked = True
        self._poll_timer.setInterval(_POLL_HIDDEN_MS)
        self._set_usage_pace(visible=False)
        # Sitting in the tray: give idle pages back to Windows a moment after hiding.
        QTimer.singleShot(1500, self._trim_if_hidden)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            if self.isMinimized():
                self._poll_timer.setInterval(_POLL_HIDDEN_MS)
                self._set_usage_pace(visible=False)
                QTimer.singleShot(1500, self._trim_if_hidden)
            else:
                self._poll_timer.setInterval(_POLL_VISIBLE_MS)
                self._set_usage_pace(visible=True)
                if self._cards_dirty and self._snapshots:
                    self._render_cards(animate_gauges=False)
                    self._cards_dirty = False

    def _trim_if_hidden(self) -> None:
        if not self.isVisible() or self.isMinimized():
            winproc.trim_working_set()

    def _badge_labels(self) -> dict:
        """{window key: (name, colour)} for the name tags on the Claude windows (window_badges)."""
        return {(studio_core.MAIN_KEY if s.is_main else s.key): (s.display_name, s.color_hex)
                for s in getattr(self, "_snapshots", None) or []}

    def refresh_taskbar_icons(self) -> None:
        """Rebuild every open account's taskbar icon (its letters were switched on or off)."""
        for snap in self._snapshots:
            if not snap.is_main:
                studio_core.stamp_open_account_windows(snap.key)

    def set_window_badges(self, *_on) -> None:
        """Show what the settings ask for on the Claude windows: the name, the move button, both."""
        import window_badges

        badges = getattr(self, "_badges", None)
        if badges is not None and not self._quitting:
            badges.configure(names=bool(studio_core.get_studio_pref(window_badges.PREF, False)),
                             move=bool(studio_core.get_studio_pref(window_badges.MOVE_PREF, True)))

    def set_window_titles(self, *_on) -> None:
        """Title each account's Claude window with the account's name, or give Claude's title back."""
        import window_titles

        on = bool(studio_core.get_studio_pref(window_titles.PREF, True))
        for titles in (getattr(self, "_titles", None), getattr(self, "_gpt_titles", None)):
            if titles is not None and not self._quitting:
                titles.set_enabled(on)

    def sync_claude_notices(self, *_on) -> None:
        """Claude Desktop's own "Claude" toast: off while the studio sends its own notice with the
        account's name, back on the moment either switch goes off."""
        import claude_notices

        claude_notices.sync()

    # --- the "move" button on a Claude window --- #
    def _move_from_window(self, window_key: str, pos) -> None:
        """The move button on an account's Claude window: find the session it is on (off the UI
        thread: it reads every profile), then open the menu of accounts to continue it in."""
        import studio_features

        snap = next((s for s in self._snapshots
                     if (studio_core.MAIN_KEY if s.is_main else s.key) == window_key), None)
        if snap is None or self._window_menu_busy:
            return
        self._window_menu_busy = True
        job = _Job(self)

        def work() -> list:
            return studio_features.window_sessions(studio_core.list_code_sessions(),
                                                   studio_core.running_sessions(), snap.key, window_key)[:7]

        def done(found) -> None:
            self._window_menu_busy = False
            self._show_window_move_menu(snap, found, pos)
            job.deleteLater()

        def failed(_msg: str) -> None:
            self._window_menu_busy = False
            self._show_window_move_menu(snap, [], pos)
            job.deleteLater()

        job.done.connect(done)
        job.failed.connect(failed)
        job.start(work)

    def _move_targets(self, source_key: str) -> list:
        """The accounts a session can go on in, in the cards' order (studio_features.use_first_order)."""
        import studio_features

        ready = [s for s in self._snapshots
                 if s.key != source_key and s.signed_in and studio_core.relay_target_ready(s)]
        return studio_features.use_first_order(ready) if ready else []

    # --- every session of an account, to another one --- #
    def add_move_all_menu(self, menu, source_key: str) -> None:
        """«Move all its sessions to…» with the accounts they can go to and how much each has left.
        Main is not offered: nothing is ever written into it."""
        targets = [t for t in self._move_targets(source_key) if not t.is_main]
        sub = menu.addMenu(glass.menu_icon("relay") or svg_icons.svg_icon("relay", "#D8B98A", 14), tr('انقل كل جلساته إلى…'))
        sub.setToolTipsVisible(True)
        for target in targets:
            pct = {lbl: float(p) for lbl, p, _ in target.rows}
            used = "  ·  ".join(f"{w} {pct[w]:.0f}%" if w in pct else f"{w} —" for w in ("5h", "7d"))
            act = sub.addAction(_account_icon(target, glass.MENU_ICON), f"{target.display_name}    {used}")
            act.triggered.connect(lambda _=False, k=target.key: self._on_move_all(source_key, k))
        if not targets:
            none = sub.addAction(tr('لا يوجد حساب آخر جاهز للنقل'))
            none.setEnabled(False)

    def _on_move_all(self, source_key: str, target_key: str) -> None:
        """Read what would move (off the UI thread), ask once, move, then offer to undo it all."""
        import move_all

        if not self._ensure_unlocked() or getattr(self, "_move_all_busy", False):
            return
        self._move_all_busy = True
        names = {s.key: s.display_name for s in self._snapshots}
        src, dst = names.get(source_key, source_key), names.get(target_key, target_key)
        job = _Job(self)

        def planned(p) -> None:
            self._move_all_busy = False
            job.deleteLater()
            why = move_all.check(p)
            if why:
                warn(self, tr('تعذر النقل'), why)
                return
            text = tr('تنتقل {0} جلسة من {1} إلى {2} كما هي: المحادثة نفسها كاملة، بنفس الموديل والجهد، '
                      'ولا يُنسخ شيء ولا تُصرف توكنز.', len(p.movable), src, dst)
            if source_key == studio_core.MAIN_KEY:
                text += "\n" + tr('تبقى ظاهرة في الرئيسي أيضاً: البرنامج لا يكتب فيه أبداً.')
            elif studio_core.archive_on_move():
                text += "\n" + tr('القديمة تُؤرشف في {0}، فلا تظهر في حسابين.', src)
            if p.busy:
                text += "\n" + tr('{0} تعمل الآن: تنتقل وحدها حين تنتهي من ردّها.', len(p.busy))
            restarts = [n for k, n in ((target_key, dst), (source_key, src))
                        if k != studio_core.MAIN_KEY and studio_core.account_running(k)]
            if restarts:
                names = restarts[0] if len(restarts) == 1 else tr('{0} و{1}', restarts[0], restarts[1])
                text += "\n" + tr('تُعاد نافذة {0} مرة واحدة لتقرأ القائمة الجديدة.', names)
            box = build_brand_box(self, "question", tr('نقل كل الجلسات'), text, QMessageBox.StandardButton.NoButton)
            go = box.addButton(tr('انقل الكل'), QMessageBox.ButtonRole.AcceptRole)
            box.addButton(tr('إلغاء'), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(go)
            motion_fx.run_dialog(box)
            if box.clickedButton() is go:
                self._run_move_all(p, src, dst)

        job.done.connect(planned)
        job.failed.connect(lambda msg: (setattr(self, "_move_all_busy", False), warn(self, tr('تعذر النقل'), msg)))
        job.start(lambda: move_all.plan(source_key, target_key))

    def _run_move_all(self, p, src: str, dst: str) -> None:
        import move_all

        self._move_all_busy = True
        job = _Job(self)

        def done(res: dict) -> None:
            self._move_all_busy = False
            job.deleteLater()
            for sess in p.busy:                          # each goes on there once its answer is done
                self.queue_move_when_idle(sess, p.target_key)
            text = tr('انتقلت {0} جلسة من {1} إلى {2}، بنفس الموديل والجهد.', len(res["moved"]), src, dst)
            checked, problems = res.get("verified", []), res.get("problems", [])
            if res["moved"]:
                text += "\n" + tr('فحص بعد النقل: {0} من {1} موجودة الآن في قائمة {2} بموديلها وجهدها، '
                                   'ومحادثاتها كاملة على الجهاز.', len(checked), len(res["moved"]), dst)
                shown = checked[:4]
                if shown:
                    more = len(checked) - len(shown)
                    text += "\n" + "، ".join(f"«{_elide_text(t, 28)}»" for t in shown) \
                        + (" " + tr('و{0} غيرها', more) if more > 0 else "")
            for title, why in problems[:5]:
                text += "\n" + tr('لم تكتمل: «{0}»: {1}', _elide_text(title, 32), why)
            if problems:
                text += "\n" + tr('«تراجع عن الكل» يعيدها كما كانت.')
            notes = {"done": tr('وأُرشفت القديمة في {0}.', src), "restart": tr('وأُرشفت القديمة في {0}.', src),
                     "later": tr('القديمة تختفي من {0} عند إعادة تشغيل نافذته (فيه جلسة تعمل الآن).', src),
                     "main": tr('وتبقى ظاهرة في الرئيسي: البرنامج لا يكتب فيه.')}
            if res["archived"] in notes:
                text += "\n" + notes[res["archived"]]
            if res["skipped_deleted"]:
                text += "\n" + tr('{0} لم تُنقل لأنك حذفتها من قبل في {1}.', len(res["skipped_deleted"]), dst)
            if res["busy"]:
                text += "\n" + tr('{0} تعمل الآن وتنتقل حين تنتهي.', len(res["busy"]))
            if problems:
                import auto_report
                import crash_log

                line = (f"move-all: {len(problems)} of {len(res['moved'])} not in place after the move: "
                        + "; ".join(why for _, why in problems[:5]))
                crash_log.note(line)
                auto_report.submit("problem", line, "move all sessions")
            box = build_brand_box(self, "warning" if problems else "info",
                                  tr('تم النقل') if not problems else tr('تم النقل مع مشكلة'),
                                  text, QMessageBox.StandardButton.NoButton)
            undo = box.addButton(tr('تراجع عن الكل'), QMessageBox.ButtonRole.ActionRole) if res["batch"] else None
            box.addButton(tr('تم'), QMessageBox.ButtonRole.AcceptRole)
            motion_fx.run_dialog(box)
            QTimer.singleShot(1500, lambda: self.refresh_accounts(fetch_usage=False))
            if undo is not None and box.clickedButton() is undo:
                self._undo_move_all(res["batch"], src)

        job.done.connect(done)
        job.failed.connect(lambda msg: (setattr(self, "_move_all_busy", False), warn(self, tr('تعذر النقل'), msg)))
        job.start(lambda: move_all.run(p, archive=studio_core.archive_on_move()))

    def _undo_move_all(self, batch: str, src: str) -> None:
        import move_all

        job = _Job(self)

        def done(res: dict) -> None:
            job.deleteLater()
            notify(self, tr('تم التراجع'), tr('رجعت الجلسات إلى {0}.', src))
            QTimer.singleShot(1500, lambda: self.refresh_accounts(fetch_usage=False))

        job.done.connect(done)
        job.failed.connect(lambda msg: warn(self, tr('تعذر التراجع'), msg))
        job.start(lambda: move_all.undo_batch(batch))

    def _show_window_move_menu(self, snap, found: list, pos) -> None:
        menu = glass.GlassMenu()
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._window_menu = menu                     # a parentless menu must stay referenced while open
        sess, busy = found[0] if found else (None, False)
        if sess is None:
            menu.header(snap.display_name, tr('لا جلسات Code'), snap.color_hex)
            menu.addAction(svg_icons.svg_icon("relay", glass.INK, 14), tr('نقل الجلسات…'),
                           lambda: self._on_open_relay())
            menu.popup(pos)
            return
        menu.header(_elide_text(sess.title, 34), tr('تعمل الآن') if busy else snap.display_name, snap.color_hex)
        waiting = getattr(self, "_idle_moves", {}).get(sess.cli_session_id)
        if waiting is not None:                      # already asked: say where it goes, and offer to call it off
            to = next((s.display_name for s in self._snapshots if s.key == waiting[1]), waiting[1])
            line = menu.addAction(tr('تنتقل إلى {0} حين تنتهي من ردّها', to))
            line.setEnabled(False)
            menu.addAction(svg_icons.svg_icon("close", glass.INK, 14), tr('ألغِ هذا النقل'),
                           lambda c=sess.cli_session_id: self._cancel_idle_move(c))
            menu.addSeparator()
        if saved_relay_mode()[0] == "same":
            note = menu.addAction(tr('ستنتقل عند انتهاء ردّها، كاملة كما هي') if busy
                                  else tr('انقلها كاملة كما هي وأكمل عليها في:'))
        else:                                        # the default move is a summary
            note = menu.addAction(tr('يُنقل ملخصها ({0}) وتكمل في:', relay_modes()[saved_relay_index()][0]))
        note.setEnabled(False)
        self._add_target_actions(menu, snap.key, lambda k, s=sess: self.move_by_default(s, k))
        others = found[1:]
        menu.addSeparator()
        if others:
            sub = menu.addMenu(tr('جلسة أخرى من هذا الحساب'))
            for other, other_busy in others:
                item = sub.addAction(_elide_text(other.title, 40) + (f"  ·  {tr('تعمل الآن')}" if other_busy else ""))
                item.triggered.connect(lambda _=False, c=other.cli_session_id: self._on_open_relay(session_cli=c))
        menu.addAction(svg_icons.svg_icon("relay", glass.INK, 14), tr('خيارات النقل…'),
                       lambda c=sess.cli_session_id: self._on_open_relay(session_cli=c))
        menu.popup(pos)

    def _quit_app(self) -> None:
        self._quitting = True
        if getattr(self, "_badges", None) is not None:
            self._badges.stop()
        for titles in (getattr(self, "_titles", None), getattr(self, "_gpt_titles", None)):
            if titles is not None:
                titles.stop(wait=True)           # Claude's (and ChatGPT's) own title back before we go
        try:
            import claude_notices

            claude_notices.restore()             # the studio is not here to notify: Claude's toast back
        except Exception:  # noqa: BLE001 - never hold up the quit
            pass
        self._release_hotkeys()
        self.floating.close()
        if self._tray:
            self._tray.hide()
        for t in (self._startup_timer, self._poll_timer, self._usage_timer, self._spin_timer, self._warmup_timer,
                  self._shared_timer, self._done_timer):
            t.stop()
        if self._refresh_thread is not None:
            self._refresh_thread.join(5.0)
        QApplication.quit()

    def closeEvent(self, event) -> None:
        if not self._quitting and self._tray and self._tray.isVisible() \
                and not studio_core.get_studio_pref("close_to_tray", True):
            event.ignore()
            self._quit_app()
            return
        if not self._quitting and self._tray and self._tray.isVisible():
            self.hide()
            if not self._tray_notified_once:
                self._tray_notified_once = True
                self._tray_click = None              # a click on this one must not run an older notice's action
                self._tray_shown.append((time.monotonic(), None))
                self._tray.showMessage(
                    studio_core.APP_NAME,
                    tr('ما زال البرنامج يعمل في الخلفية بجانب الساعة للتبديل السريع.'),
                    QSystemTrayIcon.MessageIcon.Information,
                    2500,
                )
            event.ignore()
            return
        self._release_hotkeys()
        self._startup_timer.stop()
        self._poll_timer.stop()
        self._usage_timer.stop()
        self._spin_timer.stop()
        self._warmup_timer.stop()
        self._shared_timer.stop()
        self._done_timer.stop()
        if self._refresh_thread is not None:
            self._refresh_thread.join(3.0)
        self.floating.close()
        super().closeEvent(event)
        if event.isAccepted():          # no tray to stay in: the window closing is the app ending
            QTimer.singleShot(0, QApplication.quit)   # (quit-on-last-window is off, see main())

    def refresh_accounts(self, *, fetch_usage: bool, use_disk_cache: bool = True) -> None:
        if self._refresh_thread is not None:
            if fetch_usage:
                self._pending_usage_refresh = True
            return
        if fetch_usage:
            self._set_refreshing(True)
            self._set_status(tr('جاري قراءة حالة النوافذ والاستهلاك المباشر...'))

        import studio_dialogs

        import studio_features

        wants = studio_dialogs.notifications_enabled() or studio_features.autopilot_mode() != "off"
        watch = self._limit_seen if wants else None
        worker = RefreshWorker(fetch_usage=fetch_usage, use_disk_cache=use_disk_cache, limit_seen=watch)
        worker.finished.connect(self._on_refresh_done)
        worker.failed.connect(self._on_refresh_error)
        worker.limit_hits.connect(self._on_limit_hits)
        worker.ended.connect(self._cleanup_refresh)
        thread = threading.Thread(target=worker.run, name="account-read", daemon=True)
        self._refresh_thread = thread
        self._refresh_worker = worker
        try:
            thread.start()
        except RuntimeError:                         # no thread to be had right now: the next poll tries
            self._refresh_thread = self._refresh_worker = None    # again (never stuck as "reading")
            self._set_refreshing(False)

    def _cleanup_refresh(self) -> None:
        if self._refresh_thread is not None:
            # "ended" is its last act: the join is a moment. It makes the UI thread hold the last
            # reference, so the worker (a QObject of this thread) is freed here, never on the reader
            self._refresh_thread.join(2.0)
        self._refresh_worker = None
        self._refresh_thread = None
        self._set_refreshing(False)
        if self._pending_usage_refresh:
            self._pending_usage_refresh = False
            self.refresh_accounts(fetch_usage=True)

    def _on_refresh_done(self, snapshots: list[studio_core.AccountSnapshot], fetched: bool) -> None:
        if fetched:
            for s in snapshots:
                if s.usage_fetched or s.account_label or s.rows or s.usage_error:
                    self._last_usage[s.key] = (s.account_label, s.rows, s.usage_error, s.usage_fetched, s.login_issue)
        else:
            for s in snapshots:
                if s.login_renewed:                  # signed in again: what was read before is over,
                    self._last_usage.pop(s.key, None)            # and the new sign-in is read now
                    self.refresh_accounts(fetch_usage=True)      # (once this read has ended)
                elif s.usage_fetched:
                    self._last_usage[s.key] = (s.account_label, s.rows, s.usage_error, s.usage_fetched, s.login_issue)
                elif s.key in self._last_usage:
                    lbl, rows, err, uf, issue = self._last_usage[s.key]
                    if lbl and not s.account_label:
                        s.account_label = lbl
                    if rows and not s.rows:
                        s.rows = rows
                    if err and not s.usage_error:
                        s.usage_error = err
                    s.login_issue = s.login_issue or issue
                    s.usage_fetched = s.usage_fetched or uf
        now = time.time()
        for s in snapshots:                          # a window whose reset time passed has renewed
            if s.rows:
                s.rows = usage.renewed_rows(s.rows, now)
        self._snapshots = snapshots
        self._stamp_new_profile_windows(snapshots)
        self._announce_renewals(snapshots)           # on the local poll too: within seconds of the reset
        if fetched:
            self._announce_quota_changes(snapshots)
            self._remind_sign_ins(snapshots)
            self._remind_subscriptions(snapshots)
            self._maybe_weekly_report(snapshots)
        self._count_rescue(snapshots)
        # The 8 s poll used to tear down and rebuild every card, the floating bar and the
        # tray menu even when nothing changed (and even while hidden in the tray). Only
        # rebuild what actually changed, and defer the window's cards until it is shown.
        sig = _snapshots_signature(snapshots)
        if sig == self._last_sig and not fetched:
            return
        self._last_sig = sig
        self.update_tray_ring()                      # a renewal on the local poll shows on the tray too
        self._update_recommendation_bar()
        if self.isVisible() and not self.isMinimized():
            self._render_cards(animate_gauges=fetched)
            self._cards_dirty = False
        else:
            self._cards_dirty = True
        if self.floating.isVisible():
            self.floating.update_accounts(snapshots)
        self._rebuild_tray_menu()
        running_count = sum(1 for s in snapshots if s.running)
        self._set_status(tr('إجمالي الحسابات: {0}  •  قيد التشغيل الآن: {1}', len(snapshots), running_count))

    def _stamp_new_profile_windows(self, snapshots: list[studio_core.AccountSnapshot]) -> None:
        """Give every profile window the studio has not stamped yet its taskbar identity and icon.

        Covers windows opened outside the studio (launcher, shortcuts) and windows that were
        already open when the studio started. The icons belong to this process, so a restarted
        studio has to stamp them again.
        """
        seen = getattr(self, "_stamped_profile_hwnds", None)
        if seen is None:
            seen = self._stamped_profile_hwnds = set()
        live: set[int] = set()
        for snap in snapshots:
            if snap.is_main or not snap.window_handles:
                continue
            live.update(snap.window_handles)
            if any(h not in seen for h in snap.window_handles):
                studio_core.stamp_open_account_windows(snap.key)
        seen.clear()
        seen.update(live)

    def _update_recommendation_bar(self) -> None:
        best = studio_core.pick_best_account(self._snapshots)
        self._best_key = best.key if best else None
        if best:
            left = quota_left_text(best)
            self._rec_lbl.setText(tr('الحساب الأنسب الآن: {0}', best.display_name) + (f"  ·  {left}" if left else ""))
            self._rec_btn.setText(tr('الانتقال إلى {0}', studio_core.short_account_label(best)))
            self._rec_btn.setVisible(True)
        else:
            signed = [s for s in self._snapshots if s.signed_in]
            if signed and any(s.rows for s in signed):
                self._rec_lbl.setText(tr('جميع الحسابات قاربت على الامتلاء — راقب عداد التجديد بالأسفل.'))
            else:
                self._rec_lbl.setText(tr('اضغط «تحديث الاستهلاك» لترشيح الحساب صاحب أكبر رصيد متاح.'))
            self._rec_btn.setVisible(False)

    def _on_switch_best(self) -> None:
        if self._best_key:
            self._on_focus_or_launch(self._best_key)

    def _on_refresh_error(self, msg: str) -> None:
        self._set_status(tr('تنبيه: {0}', msg))

    def _render_cards(self, *, animate_gauges: bool = False) -> None:
        for w in self._cards:
            self._cards_layout.removeWidget(w)
            w.deleteLater()
        self._cards = []

        for snap in self._snapshots:
            prev_map = {lbl: self._prev_pcts.get((snap.key, lbl), 0.0) for lbl, _, _ in snap.rows}
            card = AccountCard(
                snap,
                is_recommended=(snap.key == self._best_key),
                prev_pcts=prev_map,
                animate_gauges=animate_gauges,
            )
            for lbl, pct, _ in snap.rows:
                self._prev_pcts[(snap.key, lbl)] = float(pct)
            card.focus_clicked.connect(self._on_focus_or_launch)
            card.signin_clicked.connect(self._on_signin_helper)
            card.close_clicked.connect(self._on_close_account)
            card.alias_clicked.connect(self._on_change_alias)
            card.rename_clicked.connect(self._on_rename_profile)
            card.delete_clicked.connect(self._on_delete_profile)
            card.color_clicked.connect(self._on_change_color)
            card.open_folder_clicked.connect(self._on_open_folder)
            self._cards.append(card)
        if len(self._snapshots) <= 1:
            empty = EmptyStateCard()
            empty.add_clicked.connect(self._on_add_account)
            self._cards.append(empty)
        self._grid_cols = 0
        self._relayout_grid()

    def _relayout_grid(self) -> None:
        width = self._scroll.viewport().width() if hasattr(self, "_scroll") else self.width()
        cols = max(1, min(3, (width + 12) // (340 + 12)))
        if cols == self._grid_cols and all(self._cards_layout.indexOf(w) >= 0 for w in self._cards):
            return
        self._grid_cols = cols
        for w in self._cards:
            self._cards_layout.removeWidget(w)
        for i, w in enumerate(self._cards):
            self._cards_layout.addWidget(w, i // cols, i % cols)
        for c in range(3):
            self._cards_layout.setColumnStretch(c, 1 if c < cols else 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if getattr(self, "_cards", None):
            self._relayout_grid()

    def _toggle_floating(self) -> None:
        if self.floating.isVisible() and not self.floating.leaving():
            self.floating.hide_smooth()
        else:
            self.floating.update_accounts(self._snapshots)
            self.floating.show_smooth()
        self._set_usage_pace(visible=self.isVisible() and not self.isMinimized())

    def _on_focus_or_launch(self, key: str) -> None:
        if not self._ensure_unlocked():
            return
        try:
            action = studio_core.focus_or_launch_account(key)
            name = next((s.display_name for s in self._snapshots if s.key == key), key)
            self._set_status(
                tr("تم إحضار نافذة '{0}' للأمام.", name) if action == "focused" else tr("تم تشغيل '{0}' عبر Claude.exe الرسمي.", name)
            )
            QTimer.singleShot(1500, lambda: self.refresh_accounts(fetch_usage=False))
        except engine.AppNotFound:
            self._claude_missing()
        except studio_core.claude_hold.ClaudeUpdating as exc:
            self._set_status(str(exc))
        except Exception as exc:
            if not self._claude_half_updated(key, exc):
                fail(self, tr('تعذر التشغيل'), str(exc))

    def _claude_half_updated(self, key: str, exc: Exception) -> bool:
        """Claude's own update waits for its windows to close: offer to do that (claude_update)."""
        updater = getattr(self, "claude_updater", None)
        if updater is None or not getattr(exc, "updating", False):
            return False
        updater.offer_finish(key, str(exc))
        return True

    def _claude_missing(self) -> None:
        """No Claude Desktop to open an account in: offer install / locate (claude_finder)."""
        finder = getattr(self, "claude", None)
        if finder is not None:
            finder.prompt()
        else:
            fail(self, tr('تعذر التشغيل'), str(engine.AppNotFound(engine.CLAUDE)))

    def _on_add_account(self) -> None:
        motion_fx.run_dialog(AddAccountDialog(self))
        self.refresh_accounts(fetch_usage=True)

    def _on_signin_helper(self, key: str) -> None:
        motion_fx.run_dialog(AddAccountDialog(self, existing_name=key))
        self.refresh_accounts(fetch_usage=True)

    def _on_close_account(self, key: str) -> None:
        reply = ask(
            self,
            tr('تأكيد الإغلاق'),
            tr("إغلاق نوافذ '{0}'؟ يبقى الحساب مسجّلاً.", key),
            action=tr('إغلاق النوافذ'),
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self._set_status(tr("جاري إغلاق الحساب '{0}'...", key))

        def work() -> None:            # closing waits a few seconds for Claude: keep the UI live
            try:
                n = studio_core.close_account(key)
                self._account_closed.emit(tr("تم إغلاق {0} عملية للحساب '{1}'.", n, key))
            except Exception as exc:
                self._account_closed.emit(tr('خطأ') + ": " + str(exc))

        threading.Thread(target=work, daemon=True).start()

    def _after_account_closed(self, text: str) -> None:
        self._set_status(text)
        self.refresh_accounts(fetch_usage=False)

    def _on_rename_profile(self, key: str) -> None:
        new_name, ok = glass.get_text(self, tr('إعادة تسمية'), tr('الاسم الجديد:'), text=key)
        if not ok or not new_name.strip() or new_name.strip() == key:
            return
        try:
            studio_core.safe_rename_profile(key, new_name.strip())
            self.refresh_accounts(fetch_usage=False)
        except Exception as exc:
            warn(self, tr('تعذر التغيير'), str(exc))

    def _on_delete_profile(self, key: str) -> None:
        reply = warn(
            self,
            tr('حذف الحساب «{0}»؟', key),
            tr('يُحذف مجلد هذا الحساب المعزول من الجهاز: تسجيل الدخول والإعدادات والمحادثات المحفوظة فيه. '
               'لا يمكن التراجع. تبقى توكنز Claude Code الخاصة به في جدول التوكنز باسمه، وحسابك الرئيسي لا يتأثر.'),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
            action=tr('حذف الحساب'), danger=True,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            studio_core.safe_delete_profile(key)
            usage_history.forget(key)
            self.refresh_accounts(fetch_usage=False)
        except Exception as exc:
            warn(self, tr('تعذر الحذف'), str(exc))

    def _on_change_color(self, key: str) -> None:
        """Every theme with its tile; the account's own marked, the ones other accounts have say
        who, so picking a free one keeps every account looking different."""
        from PySide6.QtGui import QCursor

        current = studio_core.get_profile_color(key)
        users = studio_core.themes_in_use()
        names = {s.key: s.display_name for s in self._snapshots}
        menu = glass.GlassMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._theme_menu = menu
        menu.header(tr('تغيير ثيم الحساب'), names.get(key, key))
        menu.setToolTipsVisible(True)
        for label, hx in theme_choices():
            note = theme_users_text(hx, users, names, skip=key)
            act = menu.addAction(theme_icon(hx), f"{label}  ·  {note}" if note else label)
            who = theme_users(hx, users, names, skip=key)
            if len(who) > 2:
                act.setToolTip(", ".join(who))
            if hx == current:
                font = act.font()
                font.setBold(True)
                act.setFont(font)
                act.setToolTip(tr('الثيم الحالي'))
            act.triggered.connect(lambda _=False, c=hx: (studio_core.set_profile_color(key, c),
                                                         self.refresh_accounts(fetch_usage=False)))
        menu.popup(QCursor.pos())

    def _on_change_picture(self, key: str) -> None:
        start = Path.home() / "Pictures"
        path, _ = QFileDialog.getOpenFileName(
            self, tr('اختر صورة للحساب'), str(start if start.is_dir() else Path.home()),
            tr('الصور') + " (*.png *.jpg *.jpeg *.webp *.bmp *.gif *.ico)")
        if not path:
            return
        try:
            studio_core.set_profile_picture(key, Path(path))
        except (OSError, ValueError) as exc:
            warn(self, tr('تعذر التغيير'), str(exc))
            return
        self._last_sig = None               # the picture is not in the signature: repaint now
        self.refresh_accounts(fetch_usage=False)

    def _on_clear_picture(self, key: str) -> None:
        if studio_core.clear_profile_picture(key):
            self._last_sig = None
            self.refresh_accounts(fetch_usage=False)

    def _on_open_folder(self, key: str) -> None:
        snap = next((s for s in self._snapshots if s.key == key), None)
        target = (snap.userdata_dir or snap.profile_dir) if snap else None
        if target and target.exists():
            os.startfile(str(target))
        else:
            notify(self, tr('ملاحظة'), tr('المجلد غير موجود بعد (افتح الحساب مرة واحدة أولاً).'))

    def _on_change_alias(self, key: str) -> None:
        cur = studio_core.get_profile_alias(key)
        new_alias, ok = glass.get_text(
            self,
            tr('الاسم المختصر للحساب'),
            tr('اكتب اسماً مختصراً مريحاً (أو اتركه فارغاً للعودة للاسم الافتراضي):'),
            text=cur,
        )
        if not ok:
            return
        studio_core.set_profile_alias(key, new_alias)
        self.refresh_accounts(fetch_usage=False)

    def _on_change_note(self, key: str) -> None:
        store = studio_core.MAIN_KEY if any(s.key == key and s.is_main for s in self._snapshots) else key
        cur = studio_core.get_profile_note(store)
        note, ok = glass.get_text(self, tr('ملاحظة على الحساب'),
                                        tr('كلمة أو كلمتان تظهران على البطاقة، مثل «شخصي» أو «عميل X»:'), text=cur)
        if ok:
            studio_core.set_profile_note(store, note)
            self._last_sig = None
            self.refresh_accounts(fetch_usage=False)

    def _on_set_subscription_end(self, key: str) -> None:
        store = studio_core.MAIN_KEY if any(s.key == key and s.is_main for s in self._snapshots) else key
        cur = studio_core.get_subscription_end(store)
        while True:
            text, ok = glass.get_text(
                self, tr('تاريخ انتهاء الاشتراك'),
                tr('إذا كنت تعرف متى ينتهي اشتراك هذا الحساب (مثلاً اشتراك مشترى لمدة محددة)، اكتب التاريخ بصيغة YYYY-MM-DD. '
                   'اتركه فارغاً ليعود البرنامج إلى تاريخ claude.ai.'),
                text=cur)
            if not ok:
                return
            try:
                studio_core.set_subscription_end(store, text)
                break
            except ValueError:
                notify(self, tr('تاريخ غير صالح'), tr('اكتب التاريخ هكذا: 2026-12-31'))
                cur = text
        self._last_sig = None
        self.refresh_accounts(fetch_usage=False)

    def _on_create_shortcut(self) -> None:
        try:
            lnk = studio_core.create_desktop_shortcut()
            notify(self, tr('تم إنشاء الاختصار'), tr('تم وضع اختصار البرنامج على سطح المكتب:\n{0}', lnk))
        except Exception as exc:
            warn(self, tr('تعذر الإنشاء'), str(exc))

    def _on_show_shortcuts(self) -> None:
        text = tr('داخل البرنامج\n• F5: تحديث الاستهلاك\n• Ctrl+N: إضافة حساب\n• Ctrl+Shift+R: نقل الجلسات\n• Ctrl+F: الشريط العائم\n• Ctrl+H: سجل الاستهلاك\n• Ctrl+,: الإعدادات\n\nمن أي مكان\n• Ctrl+Alt+1…9: الحساب بترتيبه\n• Ctrl+Alt+0: الحساب الأنسب الآن\n• Ctrl+Alt+F: الشريط العائم')
        inside, _, anywhere = text.partition("\n\n")          # Ctrl+K joins the in-app list
        notify(self, tr('اختصارات لوحة المفاتيح'),
               inside + "\n" + tr('• Ctrl+K: أوامر سريعة') + ("\n\n" + anywhere if anywhere else ""))

    def _on_open_relay(self, target_key: str | None = None, session_cli: str | None = None) -> None:
        self._bring_studio_front()
        dlg = SessionRelayDialog(self._snapshots, self, target_key=target_key or None, session_cli=session_cli)
        motion_fx.run_dialog(dlg)
        self.refresh_accounts(fetch_usage=False)

    def _on_open_settings(self, *_signal_args, about: bool = False, page: str = "") -> None:
        import studio_dialogs

        motion_fx.run_dialog(studio_dialogs.SettingsDialog(self, about=about, open_page=page))

    def _on_open_move_settings(self) -> None:
        """Settings, on its «Move and autopilot» tab: the default move, archiving, the autopilot."""
        self._on_open_settings(page="relay")

    def add_move_settings_menu(self, menu) -> None:
        """«Autopilot: …» with its three ways to pick from at once, and the way to every move setting:
        put in each menu that moves sessions, so neither is ever hidden in Settings."""
        import studio_features

        names = {"off": tr('مطفأ'), "ask": tr('يسألني'), "auto": tr('تلقائي')}
        current = studio_features.autopilot_mode()
        sub = menu.addMenu(svg_icons.svg_icon("zap", "#D8B98A", 14),
                           tr('الطيار الآلي: {0}', names.get(current, current)))
        sub.setToolTipsVisible(True)
        mark = svg_icons.svg_icon("check", "#D8B98A", 14)
        for mode, label, tip in (
                ("off", tr('مطفأ: لا تفعل شيئاً حين تتوقف جلسة'), ""),
                ("ask", tr('يسألني: نافذة صغيرة حين تتوقف جلسة عند الحد'), ""),
                ("auto", tr('تلقائي: ينقلها للحساب الأنسب بعد عدّ تنازلي'), "")):
            act = sub.addAction(label)
            if mode == current:
                act.setIcon(mark)
            act.triggered.connect(lambda _=False, m=mode: self._set_autopilot(m))
        sub.addSeparator()
        default = relay_modes()[saved_relay_index()][0]
        info = sub.addAction(tr('النقل الافتراضي: {0}', default))
        info.setEnabled(False)
        menu.addAction(svg_icons.svg_icon("sliders", glass.INK, 14), tr('إعدادات النقل…'), self._on_open_move_settings)

    def _set_autopilot(self, mode: str) -> None:
        studio_core.set_studio_pref("autopilot", mode)
        names = {"off": tr('مطفأ'), "ask": tr('يسألني'), "auto": tr('تلقائي')}
        self._set_status(tr('الطيار الآلي: {0}', names.get(mode, mode)))
        self._rebuild_tray_menu()

    def _on_open_about(self) -> None:
        self._on_open_settings(about=True)

    def _on_open_history(self) -> None:
        import studio_dialogs

        motion_fx.run_dialog(studio_dialogs.UsageHistoryDialog(self._snapshots, self))


STUDIO_APP_ID = studio_core.STUDIO_APP_ID


def _claim_taskbar_identity() -> None:
    """Give the studio its own taskbar identity.

    Without this, Windows files the window under pythonw.exe and shows Python's icon on the
    taskbar. Must run before the first window is created.
    """
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(STUDIO_APP_ID)
    except (AttributeError, OSError):
        pass


BRAND_FONTS = ("thmanyah sans", "Segoe UI Variable Text", "Segoe UI")
# per language: preferred families, and a few letters the chosen one must actually have
_LANG_FONTS = {
    "zh": (("Microsoft YaHei UI", "Microsoft YaHei"), "设置账号"),
    "ja": (("Yu Gothic UI", "Meiryo UI", "Meiryo"), "設定アカウント"),
    "ko": (("Malgun Gothic",), "설정계정"),
    "ru": ((), "Настройки"),
}
_LATIN_SAMPLE = "ÄÖÜßéèçãõñ"


def apply_brand_font(app) -> str:
    """The brand family for the active language (QML's Theme reads it from here).

    thmanyah sans for Arabic and Latin text when it has the letters; Windows' own families for
    Cyrillic and CJK, so no glyph falls back to a mismatched font mid-word.
    """
    from PySide6.QtGui import QFont, QFontDatabase, QFontMetrics

    installed = set(QFontDatabase.families())
    lang = i18n.current()
    preferred, sample = _LANG_FONTS.get(lang, ((), _LATIN_SAMPLE if lang not in ("ar", "en") else ""))

    def has_letters(family: str) -> bool:
        metrics = QFontMetrics(QFont(family))
        return all(metrics.inFontUcs4(ord(ch)) for ch in sample)

    candidates = [f for f in (*preferred, *BRAND_FONTS) if f in installed]
    family = next((f for f in candidates if has_letters(f)), candidates[0] if candidates else "Segoe UI")
    font = QFont(app.font())
    # One family, never a list: a family list (or a generic name such as sans-serif) makes Qt load a
    # long chain of fallback fonts up front, about 25 MB private / 65 MB working set on Windows. With
    # one family, Qt still finds a fallback by itself for a letter the family lacks, only when needed.
    font.setFamily(family)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)   # smooth shapes at 125 % scaling
    app.setFont(font)
    return family


def _run_uninstall(quiet: bool = False) -> int:
    """Windows "Apps" > Uninstall runs `CladxSwitcher.exe --uninstall` (written by Setup.exe).
    Accounts and settings are kept unless the user ticks the box to delete them too."""
    from pathlib import Path

    import install_core
    from PySide6.QtWidgets import QCheckBox

    if not getattr(sys, "frozen", False):
        warn(None, tr('إزالة'), tr('الإزالة متاحة للنسخة المثبتة فقط.'))
        return 1
    target = Path(sys.executable).resolve().parent
    keep = True
    if not quiet:
        box = build_brand_box(None, "warning", tr('إزالة {0}', studio_core.APP_NAME),
                              tr('سيُحذف البرنامج واختصاراته من هذا الجهاز.'),
                              QMessageBox.StandardButton.NoButton)
        wipe = QCheckBox(tr('احذف حساباتي وإعداداتي أيضاً'))
        box.setCheckBox(wipe)
        go = box.addButton(tr('إزالة'), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(tr('إلغاء'), QMessageBox.ButtonRole.RejectRole)
        motion_fx.run_dialog(box)
        if box.clickedButton() is not go:
            return 0
        keep = not wipe.isChecked()
    probe = QLocalSocket()                       # ask a running studio to quit first
    probe.connectToServer(_INSTANCE_SOCKET_NAME)
    if probe.waitForConnected(250):
        probe.write(b"QUIT")
        probe.waitForBytesWritten(250)
        probe.disconnectFromServer()
        time.sleep(1.5)
    if not keep:                                 # an open account would be half-deleted
        studio_core.close_isolated_accounts()
    install_core.uninstall(target, keep_accounts=keep)
    install_core.schedule_folder_removal(target, keep)
    return 0


def main() -> int:
    import crash_log
    import updates

    crash_log.install(engine.RUNTIME_DIR, updates.STUDIO_VERSION)   # pythonw has no console: keep a trace
    crash_log.install_qt_handler()
    import auto_report

    auto_report.install()                  # uncaught errors go out only when the owner switched it on
    studio_core.sanitize_inherited_env()   # before anything reads paths or launches Claude
    engine.initialize_runtime()
    studio_core.enable_shared_usage_cache()   # one request rhythm shared with `cladx` commands
    studio_core.session_format.enable()       # after a Claude update, look before writing its files
    _claim_taskbar_identity()
    app = QApplication(sys.argv)
    # The studio lives in the tray and quits only through _quit_app. Qt's default would quit it when the
    # last visible window closes: the Chats window, a dialog or the floating bar closed while the main
    # window is hidden ended the whole app, with nothing in crash.log.
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(studio_widgets.build_studio_app_icon())
    app.setLayoutDirection(i18n.qt_direction())
    i18n.install_qt_translator()
    apply_brand_font(app)
    # Fusion renders the stylesheet identically everywhere (the native windows11 style
    # drew focused custom buttons washed out) and is lighter than the native style.
    app.setStyle("Fusion")
    app.setApplicationName(studio_core.APP_NAME)
    app.setStyleSheet(APP_STYLESHEET)
    motion_fx.install(app)
    glass.install(app)

    if "--uninstall" in sys.argv:
        return _run_uninstall(quiet="--quiet" in sys.argv)

    probe = QLocalSocket()
    probe.connectToServer(_INSTANCE_SOCKET_NAME)
    if probe.waitForConnected(250):
        probe.write(b"SHOW\n")
        probe.waitForBytesWritten(250)
        probe.disconnectFromServer()
        return 0

    QLocalServer.removeServer(_INSTANCE_SOCKET_NAME)
    ipc_server = QLocalServer()
    ipc_server.listen(_INSTANCE_SOCKET_NAME)

    # Obsidian Ember (Qt Quick) by default; the classic widget window stays available as a fallback.
    window_cls = StudioWindow
    if "--classic" not in sys.argv and not studio_core.get_studio_pref("classic_ui", False):
        try:
            import studio_quick

            window_cls = studio_quick.StudioQuickWindow
        except Exception:
            window_cls = StudioWindow
    win = window_cls(enable_tray=True)
    if getattr(win, "claude_updater", None) is not None:
        import claude_update

        claude_update.after_start(win)     # accounts an interrupted Claude update left closed

    def _on_ipc() -> None:
        while ipc_server.hasPendingConnections():
            conn = ipc_server.nextPendingConnection()
            if conn:
                conn.waitForReadyRead(100)
                quit_asked = bytes(conn.readAll()).startswith(b"QUIT")   # Setup / uninstall
                conn.close()
                conn.deleteLater()
                if quit_asked:
                    win._quit_app()
                else:
                    win._bring_studio_front()

    ipc_server.newConnection.connect(_on_ipc)
    app.aboutToQuit.connect(ipc_server.close)
    studio_core.ensure_start_menu_shortcut()   # maps the AUMID to the studio icon (fast when present)
    threading.Thread(target=studio_core.refresh_profile_shortcuts, name="shortcuts", daemon=True).start()
    win._stamp_taskbar_identity()   # before the taskbar button exists
    start_hidden = "--tray" in sys.argv and win._tray is not None
    if not start_hidden and win._locked and not win._ensure_unlocked():
        if win._tray is None:
            return 0
        start_hidden = True          # wrong / cancelled PIN: stay in the tray, locked
    if start_hidden:
        win._cards_dirty = True      # started with Windows: stay quietly in the tray
    else:
        win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
