# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Motion for the QWidget windows (dialogs, message boxes, toast, menus, pages), matching the QML window.

Every helper does nothing when motion is off (the app's switch or Windows' "Animation effects"), so
the interface then changes instantly, exactly as before.

    FxDialog        mixin for QDialog subclasses: rises and fades in on open, fades and sinks on close
    run_dialog(d)   d.exec(), then d is freed; every window and box opens through it
    install(app)    menus fade in and settle toward their opener; combo pop-ups fade in
    count_to(l, n)  a figure counts from its old value to the new one
    slide_in(w)     a page or tab content slides a little and fades in
    TabSlider       moving underline under a QTabBar, and sliding tab content
    shake(w)        "no" shake for a window (wrong PIN)
    pulse(w)        a soft glow pulse, for the warning emblem in message boxes
    CheckMark       a check that draws itself, for "done" messages
    reveal_rows(t)  table rows appear one after another
"""
from __future__ import annotations

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QEvent,
    QObject,
    QParallelAnimationGroup,
    QPoint,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSequentialAnimationGroup,
    Qt,
    QTimer,
    QVariantAnimation,
)
from PySide6.QtGui import QColor, QCursor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QGraphicsOpacityEffect,
    QLabel,
    QMenu,
    QMessageBox,
    QTabWidget,
    QTableWidget,
    QWidget,
)
from shiboken6 import delete, isValid

import motion

EMBER = "#E07A5F"
OK = "#52DB43"

OPEN_MS, CLOSE_MS, PAGE_MS = 230, 150, 240
FREE_RETRY_MS = 1000          # a closed window whose job still runs: look again after this


def on() -> bool:
    try:
        return motion.enabled()
    except Exception:  # noqa: BLE001 - prefs unreadable: animate, it is only looks
        return True


def _keep(owner: QObject, anim: QAbstractAnimation) -> QAbstractAnimation:
    """Hold a Python reference until the animation has ended, and free it then, outside its own signal.
    Its slots often hold the last reference to `owner` (a card without a parent): Qt deleting the
    animation (DeleteWhenStopped) would then delete the owner from inside it, and the owner its child
    animation once more, which kills the app. So it stops being the owner's child first."""
    store = owner.__dict__.setdefault("_fx_anims", set()) if hasattr(owner, "__dict__") else set()
    store.add(anim)

    def let_go() -> None:
        store.discard(anim)
        if isValid(anim):
            anim.setParent(None)
            delete(anim)                 # its slots, and what they held, go with it

    anim.finished.connect(lambda: QTimer.singleShot(0, let_go))
    return anim


def _prop(target: QObject, name: bytes, start, end, ms: int, curve=QEasingCurve.Type.OutCubic,
          parent: QObject | None = None) -> QPropertyAnimation:
    anim = QPropertyAnimation(target, name, parent if parent is not None else target)
    anim.setDuration(ms)
    anim.setStartValue(start)
    anim.setEndValue(end)
    anim.setEasingCurve(curve)
    return anim


# --- windows ------------------------------------------------------------------------- #
def window_in(win: QWidget, rise: int = 14, ms: int = OPEN_MS) -> None:
    """Fade a top-level window in while it rises a few pixels into place."""
    if not on() or getattr(win, "_fx_opening", False):
        return
    win._fx_opening = True
    end = win.pos()
    win.setWindowOpacity(0.0)
    group = QParallelAnimationGroup(win)
    group.addAnimation(_prop(win, b"windowOpacity", 0.0, 1.0, ms, parent=group))
    group.addAnimation(_prop(win, b"pos", end + QPoint(0, rise), end, ms + 60,
                             QEasingCurve.Type.OutCubic, parent=group))

    def done():
        win._fx_opening = False
        win.setWindowOpacity(1.0)

    group.finished.connect(done)
    _keep(win, group).start()


def window_out(win: QWidget, then, sink: int = 10, ms: int = CLOSE_MS) -> None:
    """Fade a top-level window out while it sinks a little, then call `then`."""
    if not on() or not win.isVisible():
        then()
        return
    start = win.pos()
    group = QParallelAnimationGroup(win)
    group.addAnimation(_prop(win, b"windowOpacity", win.windowOpacity(), 0.0, ms,
                             QEasingCurve.Type.InCubic, parent=group))
    group.addAnimation(_prop(win, b"pos", start, start + QPoint(0, sink), ms,
                             QEasingCurve.Type.InCubic, parent=group))

    def close_now():
        if not isValid(win):             # the app quit while the window was leaving
            return
        then()
        win.move(start)                  # a reopened dialog comes back where it was
        win.setWindowOpacity(1.0)

    def finish():
        # Never end a dialog's exec() from inside the finished signal of its own animation: with
        # PySide6 6.12 the app then died with an access violation a moment later, which looked like
        # "clicking OK/X closes the whole studio".
        QTimer.singleShot(0, close_now)

    group.finished.connect(finish)
    _keep(win, group).start()


class FxDialog:
    """Mix in before QDialog: `class X(FxDialog, QDialog)`. accept/reject/done all close with motion;
    the first result wins if the user clicks again while the window is leaving."""

    GLASS_HEADER = True        # BrandBox puts its title in the text instead
    GLASS_ICON = ""            # the heading icon in front of the title (glass.heading_pixmap)

    def setVisible(self, visible: bool) -> None:  # noqa: N802 - Qt naming
        if visible and getattr(self, "_glass", None) is None:
            import glass

            glass.glassify(self, header=self.GLASS_HEADER, icon=self.GLASS_ICON)   # frameless glass, same as the toast
        super().setVisible(visible)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().showEvent(event)
        self._fx_closing = False
        if not event.spontaneous():
            window_in(self)

    def done(self, result: int) -> None:
        if getattr(self, "_fx_closing", False):
            return
        if not on() or not self.isVisible():
            super().done(result)
            return
        self._fx_closing = True
        base = super()
        window_out(self, lambda: base.done(result))


def run_dialog(dlg: QDialog) -> int:
    """dlg.exec(), then free the window. A window with a parent is otherwise kept until the app quits
    (its own lambdas hold it), megabytes for each opening. Its fields can still be read right after
    this returns: Qt deletes it only once control is back in the event loop."""
    try:
        return dlg.exec()
    finally:
        free_dialog(dlg)


def free_dialog(dlg: QDialog) -> None:
    """Delete a closed window; while a background job of it runs, wait until its result was handled."""
    if not isValid(dlg):
        return
    if _awaited(dlg):
        QTimer.singleShot(FREE_RETRY_MS, lambda: free_dialog(dlg))
    else:
        dlg.deleteLater()


def _awaited(dlg: QDialog) -> bool:
    """A job still has a result to bring to this window or to one it opened (freed with it), or a box
    that shows one is still in use."""
    inner = dlg.findChildren(QDialog)
    return any(getattr(d, name, None) for d in (dlg, *inner) for name in ("_worker", "_workers", "_jobs")) \
        or dlg.isVisible() or any(isinstance(d, QMessageBox) or d.isVisible() for d in inner)


class BrandBox(FxDialog, QMessageBox):
    """QMessageBox with the open/close motion; `emphasis()` pulses its emblem once it is up."""

    GLASS_HEADER = False

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if getattr(self, "_fx_pulse", False):
            label = self.findChild(QLabel, "qt_msgboxex_icon_label")
            if label is not None:
                QTimer.singleShot(OPEN_MS, label, lambda: pulse(label))
        mark = getattr(self, "_fx_check", None)
        if mark is not None:
            mark.play(delay=OPEN_MS - 60)

    def emphasis(self) -> None:
        self._fx_pulse = True

    def check_mark(self) -> None:
        """Draw a check over the emblem when the box opens: the move is done."""
        label = self.findChild(QLabel, "qt_msgboxex_icon_label")
        if label is None:
            return
        self._fx_check = CheckMark(label)


# --- menus and pop-ups ---------------------------------------------------------------- #
class _PopupFx(QObject):
    """Fades every menu in as it opens (Qt's own menu effect does not respect our switch)."""

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow():
            name = obj.metaObject().className()
            if name == "QInputDialog" and not event.spontaneous():
                window_in(obj)
            elif isinstance(obj, QMenu) and on():
                menu_in(obj)
            elif name == "QComboBoxPrivateContainer" and on():
                obj.setWindowOpacity(0.0)
                anim = _prop(obj, b"windowOpacity", 0.0, 1.0, 110)
                _keep(obj, anim).start()
        return False


def menu_in(menu: QWidget, drift: int = 6, ms: int = 150) -> None:
    """A menu fades in while it settles a few pixels toward where it opened from: down when it
    opened below the pointer, up when it opened above it. Submenus only fade (they open sideways)."""
    menu.setWindowOpacity(0.0)
    group = QParallelAnimationGroup(menu)
    group.addAnimation(_prop(menu, b"windowOpacity", 0.0, 1.0, ms - 20, parent=group))
    if not isinstance(menu.parentWidget(), QMenu):
        end = menu.pos()
        below = menu.geometry().center().y() >= QCursor.pos().y()
        group.addAnimation(_prop(menu, b"pos", end + QPoint(0, -drift if below else drift), end, ms,
                                 parent=group))
    group.finished.connect(lambda: menu.setWindowOpacity(1.0))
    _keep(menu, group).start()


_installed: list = []


def install(app: QApplication) -> None:
    """Fade menus and combo lists in; turn Qt's own menu effects off so they do not double up."""
    if _installed:
        return
    for effect in (Qt.UIEffect.UI_AnimateMenu, Qt.UIEffect.UI_FadeMenu, Qt.UIEffect.UI_AnimateCombo):
        QApplication.setEffectEnabled(effect, False)
    fx = _PopupFx(app)
    app.installEventFilter(fx)
    _installed.append(fx)


# --- pages and tabs -------------------------------------------------------------------- #
def slide_in(page: QWidget, forward: bool = True, distance: int = 26, ms: int = PAGE_MS) -> None:
    """A page that just became current slides in from the side it comes from and fades in.
    Right-to-left layouts mirror the direction."""
    if not on() or page is None:
        return
    rtl = page.layoutDirection() == Qt.LayoutDirection.RightToLeft
    sign = (1 if forward else -1) * (-1 if rtl else 1)
    end = page.pos()
    effect = QGraphicsOpacityEffect(page)
    effect.setOpacity(0.0)
    page.setGraphicsEffect(effect)
    group = QParallelAnimationGroup(page)
    group.addAnimation(_prop(effect, b"opacity", 0.0, 1.0, ms, parent=group))
    group.addAnimation(_prop(page, b"pos", end + QPoint(sign * distance, 0), end, ms + 40,
                             QEasingCurve.Type.OutCubic, parent=group))

    def done():
        page.setGraphicsEffect(None)     # nested effects (tables, charts) paint faster without it
        page.move(end)

    group.finished.connect(done)
    _keep(page, group).start()


class TabSlider(QObject):
    """Ember underline that glides to the chosen tab; the new tab's content slides in."""

    def __init__(self, tabs: QTabWidget):
        super().__init__(tabs)
        self._tabs = tabs
        bar = tabs.tabBar()
        bar.setProperty("fxUnderline", True)
        self._line = QWidget(bar)                      # an ember pill that glides under the chosen tab
        self._line.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._line.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._line.setStyleSheet(
            "background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(233,120,81,0.30),"
            " stop:1 rgba(233,120,81,0.12)); border: 1px solid rgba(233,120,81,0.55); border-radius: 10px;")
        self._anim = QPropertyAnimation(self._line, b"geometry", self)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._last = tabs.currentIndex()
        tabs.currentChanged.connect(self._on_change)
        bar.installEventFilter(self)
        QTimer.singleShot(0, self, lambda: self._place(animate=False))

    def _target(self) -> QRect:
        r = self._tabs.tabBar().tabRect(self._tabs.currentIndex())
        return r.adjusted(2, 4, -2, -4)                 # the tab's own margin (stylesheet: 4px 2px)

    def _place(self, animate: bool) -> None:
        if self._tabs.currentIndex() < 0:
            self._line.hide()
            return
        self._line.show()
        self._line.raise_()
        target = self._target()
        self._anim.stop()
        if animate and on() and self._line.geometry().isValid():
            self._anim.setDuration(PAGE_MS)
            self._anim.setStartValue(self._line.geometry())
            self._anim.setEndValue(target)
            self._anim.start()
        else:
            self._line.setGeometry(target)

    def _on_change(self, index: int) -> None:
        self._place(animate=True)
        slide_in(self._tabs.widget(index), forward=index >= self._last)
        self._last = index

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.LayoutDirectionChange):
            QTimer.singleShot(0, self, lambda: self._place(animate=False))
        return False


# --- small effects ---------------------------------------------------------------------- #
def shake(win: QWidget, amplitude: int = 9, ms: int = 380) -> None:
    """Shake a window sideways: "that was wrong"."""
    if not on():
        return
    if getattr(win, "_fx_shaking", False):
        return
    win._fx_shaking = True
    home = win.pos()
    anim = QPropertyAnimation(win, b"pos", win)
    anim.setDuration(ms)
    for t, k in ((0.0, 0), (0.12, -1), (0.27, 1), (0.42, -0.75), (0.57, 0.6), (0.72, -0.35), (0.86, 0.15),
                 (1.0, 0)):
        anim.setKeyValueAt(t, home + QPoint(int(k * amplitude), 0))

    def done():
        win._fx_shaking = False
        win.move(home)

    anim.finished.connect(done)
    _keep(win, anim).start()


def fade_in(widget: QWidget, ms: int = 200) -> None:
    """Show a widget (an error line, a status) with a short fade instead of popping."""
    widget.show()
    if not on():
        return
    effect = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    anim = _prop(effect, b"opacity", 0.0, 1.0, ms)
    anim.finished.connect(lambda: widget.setGraphicsEffect(None))
    _keep(widget, anim).start()


def count_to(label: QLabel, value: float, fmt, ms: int = 560) -> None:
    """Show a number on a label, counting from what it showed before (0 the first time) so a new
    period or a fresh reading visibly changes the figure. Without motion it is set at once."""
    start = float(getattr(label, "_fx_value", 0.0) or 0.0)
    old = getattr(label, "_fx_count", None)
    label._fx_count = None
    if old is not None:
        try:
            if old.state() == QAbstractAnimation.State.Running:
                start = float(old.currentValue())     # a new figure mid-count goes on from what is shown
            old.stop()
        except RuntimeError:             # it already finished and Qt deleted it
            pass
    label._fx_value = float(value or 0.0)
    if not on() or not label.isVisible() or start == label._fx_value:
        label.setText(fmt(value))
        return
    anim = QVariantAnimation(label)
    anim.setDuration(ms)
    anim.setStartValue(start)
    anim.setEndValue(label._fx_value)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    anim.valueChanged.connect(lambda v: label.setText(fmt(v)))
    anim.finished.connect(lambda: label.setText(fmt(value)))      # the exact figure, never a rounded step
    label._fx_count = anim
    _keep(label, anim).start()


def pulse(widget: QWidget, times: int = 2, ms: int = 520) -> None:
    """Dim and brighten a widget a couple of times, to draw the eye to it."""
    if not on():
        return
    effect = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    seq = QSequentialAnimationGroup(widget)
    for _ in range(times):
        seq.addAnimation(_prop(effect, b"opacity", 1.0, 0.35, ms // 2, QEasingCurve.Type.InOutSine, seq))
        seq.addAnimation(_prop(effect, b"opacity", 0.35, 1.0, ms // 2, QEasingCurve.Type.InOutSine, seq))
    seq.finished.connect(lambda: widget.setGraphicsEffect(None))
    _keep(widget, seq).start()


class CheckMark(QWidget):
    """A green ring and check drawn over another widget (the message box emblem) when played."""

    def __init__(self, host: QWidget):
        super().__init__(host)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._t = 1.0 if not on() else 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(650)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._step)
        host.installEventFilter(self)
        self._fit()

    def _fit(self) -> None:
        host = self.parentWidget()
        side = min(host.width(), host.height(), 30)
        self.setGeometry(host.width() - side, host.height() - side, side, side)
        self.raise_()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize:
            self._fit()
        return False

    def play(self, delay: int = 0) -> None:
        if not on():
            self._t = 1.0
            self.update()
            return
        self._t = 0.0
        QTimer.singleShot(max(0, delay), self, self._anim.start)

    def _step(self, value) -> None:
        self._t = float(value)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if self._t <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        ring = min(1.0, self._t / 0.55)
        p.setBrush(QColor("#0F1A10"))
        p.setPen(QPen(QColor(OK), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(r, 90 * 16, -int(360 * 16 * ring))
        if ring >= 1.0:
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(r.adjusted(1.2, 1.2, -1.2, -1.2))
            p.setPen(QPen(QColor(OK), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(r, 0, 360 * 16)
        tick = max(0.0, (self._t - 0.45) / 0.55)
        if tick > 0:
            path = QPainterPath()
            a = QPoint(int(r.left() + r.width() * 0.28), int(r.top() + r.height() * 0.53))
            b = QPoint(int(r.left() + r.width() * 0.44), int(r.top() + r.height() * 0.68))
            c = QPoint(int(r.left() + r.width() * 0.73), int(r.top() + r.height() * 0.36))
            path.moveTo(a)
            path.lineTo(b)
            path.lineTo(c)
            length = path.length()
            sub = QPainterPath()
            sub.moveTo(a)
            # draw the first `tick` share of the path
            for i in range(1, 41):
                frac = i / 40
                if frac > tick:
                    break
                sub.lineTo(path.pointAtPercent(path.percentAtLength(length * frac)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(sub)
        p.end()


def reveal_rows(table: QTableWidget, step_ms: int = 45, limit: int = 30) -> None:
    """Rows of a freshly filled table appear one after another (only the first `limit`)."""
    rows = table.rowCount()
    if not on() or rows <= 1:
        return
    token = object()
    table._fx_reveal = token
    shown = min(rows, limit)
    for r in range(1, shown):
        table.setRowHidden(r, True)

    def show(r: int) -> None:
        if getattr(table, "_fx_reveal", None) is token and r < table.rowCount():
            table.setRowHidden(r, False)

    for r in range(1, shown):
        QTimer.singleShot(r * step_ms, table, lambda r=r: show(r))


class PageDots(QWidget):
    """Step dots for a short guide; the current step stretches into a pill and the change glides."""

    def __init__(self, count: int, colour: str = "#D8B98A", parent: QWidget | None = None):
        super().__init__(parent)
        self._count = max(1, count)
        self._pos = 0.0
        self._colour = QColor(colour)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(PAGE_MS + 60)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._step)
        self.setFixedSize(self._count * 14 + 18, 14)

    def current(self) -> int:
        return int(round(self._pos))

    def set_current(self, index: int) -> None:
        index = max(0, min(self._count - 1, index))
        self._anim.stop()
        if on() and self.isVisible():
            self._anim.setStartValue(float(self._pos))
            self._anim.setEndValue(float(index))
            self._anim.start()
        else:
            self._step(float(index))

    def _step(self, value) -> None:
        self._pos = float(value)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        x = 0.0
        h = 6.0
        y = (self.height() - h) / 2
        order = range(self._count - 1, -1, -1) if rtl else range(self._count)
        for i in order:
            near = max(0.0, 1.0 - abs(self._pos - i))          # 1 on the current step, 0 two away
            w = h + 18 * near
            c = QColor(self._colour)
            c.setAlphaF(0.35 + 0.65 * near)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(x, y, w, h), h / 2, h / 2)
            x += w + 6
        p.end()


def animate_stack(stack) -> None:
    """Every page change in a QStackedWidget slides the new page in (forward = higher index)."""
    state = {"last": stack.currentIndex()}

    def changed(index: int) -> None:
        slide_in(stack.widget(index), forward=index >= state["last"])
        state["last"] = index

    stack.currentChanged.connect(changed)
