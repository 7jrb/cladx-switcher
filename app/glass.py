# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The frosted-glass material of the limit toast, shared by every secondary surface.

    paint_glass(p, card, radius, backdrop=None)   the card: shadow, smoked fill, sheen, ember glow, rim
    blurred(pix)                                  a cheap frost for a still screen grab
    grab_backdrop(widget)                         what is on screen behind a widget, frosted
    GlassMenu                                     QMenu painted as glass over a frosted backdrop
    glassify(dialog)                              frameless glass window: header, close, move and resize
    SwitchCheck                                   QCheckBox drawn as a settings row: text, hint, switch

Menus and the toast are short-lived and do not move, so a still grab of the desktop behind them
reads as real frost. Dialogs move, so they get the same material without the grab.
"""
from __future__ import annotations

from PySide6.QtCore import (QEasingCurve, QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt,
                            QVariantAnimation)
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QIcon, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap)
from PySide6.QtWidgets import (QApplication, QBoxLayout, QCheckBox, QFrame, QHBoxLayout, QLabel, QMenu, QProxyStyle,
                               QStyle,
                               QPushButton, QScrollArea, QWidget)

import i18n

SHADOW = 14                 # room around a card for its shadow
RADIUS = 18
MENU_SHADOW = 12
MENU_RADIUS = 14
INK, SOFT, MUTED = "#F6EEDF", "#E8DDCB", "#A39A8F"
CHAMPAGNE, EMBER = "#D8B98A", "#E97851"


def blurred(pix: QPixmap) -> QPixmap:
    """A soft blur: shrink hard, then grow back smoothly (twice), the cheap way to frost glass."""
    w, h = pix.width(), pix.height()
    out = pix
    for factor in (14, 6):
        out = out.scaled(max(1, w // factor), max(1, h // factor), Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
        out = out.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return out


def grab_backdrop(widget: QWidget) -> QPixmap | None:
    """The screen behind `widget`'s geometry, frosted; None when it cannot be read."""
    screen = QApplication.screenAt(widget.geometry().center()) or QApplication.primaryScreen()
    if screen is None:
        return None
    origin = screen.geometry().topLeft()
    g = widget.geometry()
    try:
        shot = screen.grabWindow(0, g.x() - origin.x(), g.y() - origin.y(), g.width(), g.height())
    except Exception:
        return None
    if shot is None or shot.isNull():
        return None
    return blurred(shot)


def paint_glass(p: QPainter, card: QRectF, radius: float, *, backdrop: QPixmap | None = None,
                shadow: int = SHADOW, solid: int = 240) -> None:
    """Paint one glass card into `card` (the shadow spills `shadow` px outside it).

    With a backdrop the frost shows through a smoked tint; without one the fill is `solid` opaque."""
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(shadow, 0, -2):                                   # soft shadow
        p.setBrush(QColor(0, 0, 0, int(28 * (1 - i / shadow)) + 4))
        p.drawRoundedRect(card.adjusted(-i, -i + 3, i, i + 3), radius + i, radius + i)
    path = QPainterPath()
    path.addRoundedRect(card, radius, radius)
    p.save()
    p.setClipPath(path)
    if backdrop is not None:
        p.drawPixmap(0, 0, backdrop)
        p.fillPath(path, QColor(16, 13, 14, 178))                     # smoked tint over the frost
    else:
        p.fillPath(path, QColor(21, 18, 20, solid))
    sheen = QLinearGradient(card.topLeft(), card.bottomLeft())
    sheen.setColorAt(0.0, QColor(255, 255, 255, 22))
    sheen.setColorAt(min(1.0, 120 / max(1.0, card.height())), QColor(255, 255, 255, 4))
    sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.fillPath(path, sheen)
    glow = QLinearGradient(card.topLeft(), card.topLeft() + QPointF(0, 40))
    glow.setColorAt(0.0, QColor(233, 120, 81, 40))
    glow.setColorAt(1.0, QColor(233, 120, 81, 0))
    p.fillPath(path, glow)
    p.restore()
    rim = QLinearGradient(card.topLeft(), card.bottomLeft())
    rim.setColorAt(0.0, QColor(240, 160, 120, 170))
    rim.setColorAt(min(1.0, 90 / max(1.0, card.height())), QColor(244, 230, 210, 46))
    rim.setColorAt(1.0, QColor(244, 230, 210, 26))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(rim, 1.0))
    p.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)


# --- menus ---------------------------------------------------------------------------- #
def _ui_dir() -> str:
    from paths import RESOURCES

    return (RESOURCES / "assets" / "ui").as_posix()


_UI = _ui_dir()
MENU_QSS = f"""
QMenu {{ background: transparent; border: none; padding: {MENU_SHADOW + 6}px; }}
QMenu::item {{ padding: 8px 14px; margin: 1px 0; border-radius: 10px; color: {SOFT};
              border: 1px solid transparent; }}
QMenu::item:selected {{ color: #FFF4E8; border: 1px solid rgba(233, 120, 81, 0.45);
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(233,120,81,0.26),
                                      stop:1 rgba(233,120,81,0.14)); }}
QMenu::item:disabled {{ color: {MUTED}; }}
QMenu::icon {{ padding-left: 10px; padding-right: 10px; }}
QMenu::separator {{ height: 1px; background: rgba(255, 242, 224, 0.08); margin: 6px 10px; }}
QMenu::indicator {{ width: 16px; height: 16px; padding-left: 6px; padding-right: 6px; }}
QMenu::indicator:checked {{ image: url("{_UI}/check.svg"); }}
QMenu::right-arrow, QMenu::left-arrow {{ width: 8px; height: 8px; }}
"""


# GlassMenu paints the highlight itself so it can glide from item to item.
GLIDE_QSS = "\nQMenu::item:selected { background: transparent; border: 1px solid transparent; }"


def _motion() -> bool:
    try:
        import motion_fx

        return motion_fx.on()
    except Exception:  # noqa: BLE001 - only looks
        return False


MENU_ICON = 20               # the glass art icons in menus; the line icons stay 14 inside it


class _MenuStyle(QProxyStyle):
    def pixelMetric(self, metric, option=None, widget=None) -> int:  # noqa: N802 - Qt naming
        if metric == QStyle.PixelMetric.PM_SmallIconSize:
            return MENU_ICON
        return super().pixelMetric(metric, option, widget)


_MENU_STYLE: list[_MenuStyle] = []
_RLE, _PDF = "‫", "‬"          # right-to-left embedding, and its end (both invisible)


def embed_direction(text: str) -> str:
    """A menu line that mixes Arabic with Latin (a session title, an account name, a time) in the
    order the interface reads. The style sheet draws menu text left to right whatever the menu's
    direction, so in Arabic "title  ·  Work  ·  2 days ago" came out with its parts reversed; an
    embedding around the line fixes it. Lines in one script are left as they are."""
    if not text or not i18n.is_rtl() or text.startswith(_RLE):
        return text
    import unicodedata

    kinds = {unicodedata.bidirectional(ch) for ch in text}
    return _RLE + text + _PDF if "L" in kinds and kinds & {"R", "AL"} else text


def _menu_style() -> _MenuStyle:
    if not _MENU_STYLE:                              # one for every menu, kept for the app's life
        style = _MenuStyle(QApplication.style().name())
        style.setParent(QApplication.instance())
        _MENU_STYLE.append(style)
    return _MENU_STYLE[0]


def menu_icon(art: str) -> QIcon | None:
    """A menu item's glass art icon, or None when that art is not shipped (use a line icon)."""
    pix = heading_pixmap(art, MENU_ICON)
    return None if pix.isNull() else QIcon(pix)


class GlassMenu(QMenu):
    """A native QMenu (keyboard, screen edges, RTL and submenus keep working) painted as glass.

    `header(title, detail, dot)` adds a quiet first line naming what the menu acts on."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setLayoutDirection(i18n.qt_direction())
        self.setStyle(_menu_style())                     # room for the glass art icons
        self.setStyleSheet(MENU_QSS + GLIDE_QSS)
        self._backdrop: QPixmap | None = None
        self._pill: QRectF | None = None
        self._glide = QVariantAnimation(self)
        self._glide.setDuration(120)
        self._glide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._glide.valueChanged.connect(self._on_glide)
        self.hovered.connect(self._hover)

    def actionEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if event.type() in (QEvent.Type.ActionAdded, QEvent.Type.ActionChanged):
            act = event.action()
            text = act.text()
            fixed = embed_direction(text)
            if fixed != text:
                act.setText(fixed)                       # changes it once: the next pass leaves it
        super().actionEvent(event)

    def addMenu(self, *args):  # noqa: N802 - Qt naming
        if args and isinstance(args[-1], str):          # submenus are glass too: (title) or (icon, title)
            sub = GlassMenu(self)
            sub.setTitle(args[-1])
            if len(args) == 2:
                sub.setIcon(args[0])
            super().addMenu(sub)
            return sub
        return super().addMenu(*args)

    def header(self, title: str, detail: str = "", dot: str = "") -> None:
        from PySide6.QtWidgets import QWidgetAction

        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(12, 6, 12, 8)
        lay.setSpacing(8)
        if dot:
            mark = QLabel()
            mark.setFixedSize(9, 9)
            mark.setStyleSheet(f"background:{dot}; border-radius:4px;")
            lay.addWidget(mark)
        name = QLabel(title)
        name.setStyleSheet(f"color:{INK}; font-weight:700; font-size:13.5px; background:transparent;")
        lay.addWidget(name)
        lay.addStretch(1)
        if detail:
            more = QLabel(detail)
            more.setStyleSheet(f"color:{MUTED}; font-size:12px; background:transparent;")
            lay.addWidget(more)
        act = QWidgetAction(self)
        act.setDefaultWidget(row)
        act.setEnabled(False)
        self.addAction(act)
        self.addSeparator()

    def showEvent(self, event) -> None:  # noqa: N802
        self._backdrop = grab_backdrop(self)            # before the first paint: the menu is not on screen yet
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._glide.stop()
        self._pill = None                               # the next opening starts on its own item
        super().hideEvent(event)

    def _item_rect(self, action) -> QRectF | None:
        from PySide6.QtWidgets import QWidgetAction

        if action is None or action.isSeparator() or not action.isEnabled() or not action.isVisible():
            return None
        if isinstance(action, QWidgetAction) and action.defaultWidget() is not None:
            return None
        return QRectF(self.actionGeometry(action)).adjusted(0, 1, 0, -1)    # the item's 1px margin

    def _hover(self, action) -> None:
        target = self._item_rect(action)
        if target is None:
            return
        self._glide.stop()
        if self._pill is None or not self.isVisible() or not _motion():
            self._pill = target                         # first highlight: appear in place, no slide in
            self.update()
            return
        self._glide.setStartValue(QRectF(self._pill))
        self._glide.setEndValue(target)
        self._glide.start()

    def _on_glide(self, rect) -> None:
        self._pill = QRectF(rect)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        m = MENU_SHADOW
        paint_glass(p, QRectF(self.rect()).adjusted(m, m, -m, -m), MENU_RADIUS,
                    backdrop=self._backdrop, shadow=m)
        p.end()
        target = self._item_rect(self.activeAction())
        if target is None:                              # the pointer left the items
            self._glide.stop()
            self._pill = None
        else:
            if self._pill is None:
                self._pill = target
            pill = QPainter(self)
            pill.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            r = self._pill.adjusted(0.5, 0.5, -0.5, -0.5)
            fill = QLinearGradient(r.topLeft(), r.bottomLeft())
            fill.setColorAt(0.0, QColor(233, 120, 81, 66))
            fill.setColorAt(1.0, QColor(233, 120, 81, 36))
            pill.setPen(QPen(QColor(233, 120, 81, 115), 1.0))
            pill.setBrush(fill)
            pill.drawRoundedRect(r, 10, 10)
            pill.end()
        super().paintEvent(event)


# --- dialogs -------------------------------------------------------------------------- #
_EDGE = 8


class CloseButton(QPushButton):
    """The x of a window, drawn with two strokes. The app font has no "✕" letter, and asking Qt for a
    letter the font lacks makes it load its whole fallback font chain: about 26 MB on Windows."""

    def __init__(self, size: int = 30, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setStyleSheet("QPushButton { border-image: none; background: transparent; border: none;"
                           " min-width: 0; padding: 0; }")

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        hot = self.underMouse() or self.isDown()
        if hot:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 34 if self.isDown() else 24))
            p.drawEllipse(r)
        if self.hasFocus() and self.focusPolicy() != Qt.FocusPolicy.NoFocus:
            p.setPen(QPen(QColor(233, 120, 81, 170), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(r.adjusted(1, 1, -1, -1))
        pen = QPen(QColor(INK if hot else MUTED), 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        c, d = r.center(), r.width() * 0.17
        p.drawLine(QPointF(c.x() - d, c.y() - d), QPointF(c.x() + d, c.y() + d))
        p.drawLine(QPointF(c.x() + d, c.y() - d), QPointF(c.x() - d, c.y() + d))
        p.end()


# --- heading icons ------------------------------------------------------------------ #
# The glass symbols next to window titles, settings tabs and section headings: assets/icons, cut
# from a GPT-made sheet by tools/design/heading_icons.py. Buttons and menus keep the line icons.
_ART: dict[tuple[str, int, bool], QPixmap] = {}


def heading_pixmap(name: str, size: int, *, dim: bool = False) -> QPixmap:
    """A heading icon `size` logical pixels wide, drawn at 2x; `dim` is the quiet version an
    unselected tab shows. An empty pixmap when the art is missing."""
    key = (name, size, dim)
    if key in _ART:
        return _ART[key]
    import paths

    pix = QPixmap(str(paths.RESOURCES / "assets" / "icons" / f"{name}.png"))
    if not pix.isNull():
        pix = pix.scaled(size * 2, size * 2, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
        if dim:
            faded = QPixmap(pix.size())
            faded.fill(Qt.GlobalColor.transparent)
            painter = QPainter(faded)
            painter.setOpacity(0.5)
            painter.drawPixmap(0, 0, pix)
            painter.end()
            pix = faded
        pix.setDevicePixelRatio(2.0)
    _ART[key] = pix
    return pix


def heading_icon(name: str, size: int) -> QIcon:
    """For tabs: quiet while unselected, full on the open one."""
    icon = QIcon()
    icon.addPixmap(heading_pixmap(name, size, dim=True), QIcon.Mode.Normal, QIcon.State.Off)
    icon.addPixmap(heading_pixmap(name, size), QIcon.Mode.Normal, QIcon.State.On)
    icon.addPixmap(heading_pixmap(name, size), QIcon.Mode.Active, QIcon.State.On)
    return icon


def heading_mark(name: str, size: int) -> QLabel:
    mark = QLabel()
    mark.setPixmap(heading_pixmap(name, size))
    mark.setFixedSize(size, size)
    mark.setStyleSheet("background:transparent;")
    return mark


def heading(text: str, icon: str, style: str, *, size: int = 20) -> QWidget:
    """A section title with its glass icon in front (on the reading side in either direction)."""
    row = QWidget()
    row.setStyleSheet("background:transparent;")
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    if not heading_pixmap(icon, size).isNull():
        lay.addWidget(heading_mark(icon, size))
    label = QLabel(text)
    label.setStyleSheet(style)
    lay.addWidget(label, 1)
    row.label = label
    return row


class _Header(QWidget):
    def __init__(self, dialog: QWidget, icon: str = ""):
        super().__init__(dialog)
        self._dialog = dialog
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 4)
        lay.setSpacing(10)
        if icon and not heading_pixmap(icon, 30).isNull():
            self.mark = heading_mark(icon, 30)
            self.mark.setObjectName("GlassTitleIcon")
            lay.addWidget(self.mark, 0, Qt.AlignmentFlag.AlignVCenter)
        self.title = QLabel(dialog.windowTitle())
        self.title.setObjectName("GlassTitle")
        self.title.setStyleSheet(f"color:{INK}; font-size:17px; font-weight:800; background:transparent;")
        # on the reading side even when the title is Latin ("Cladx Switcher" in an Arabic window)
        side = Qt.AlignmentFlag.AlignRight if i18n.is_rtl() else Qt.AlignmentFlag.AlignLeft
        self.title.setAlignment(side | Qt.AlignmentFlag.AlignAbsolute | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self.title, 1)
        self.close = CloseButton(30)
        self.close.setObjectName("GlassClose")
        self.close.setToolTip(i18n.tr('إغلاق'))
        self.close.clicked.connect(dialog.reject)
        lay.addWidget(self.close, 0, Qt.AlignmentFlag.AlignTop)
        dialog.windowTitleChanged.connect(self.title.setText)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._dialog.windowHandle() is not None:
            self._dialog.windowHandle().startSystemMove()


def _edges(d: QWidget, pos: QPoint) -> Qt.Edge:
    """Which window edges a point in the shadow margin grabs (none for a fixed-size dialog)."""
    r = d.rect()
    if d.minimumSize() == d.maximumSize():
        return Qt.Edge(0)
    e = Qt.Edge(0)
    m = SHADOW - 2
    if pos.x() <= m:
        e |= Qt.Edge.LeftEdge
    elif pos.x() >= r.width() - m:
        e |= Qt.Edge.RightEdge
    if pos.y() <= m:
        e |= Qt.Edge.TopEdge
    elif pos.y() >= r.height() - m:
        e |= Qt.Edge.BottomEdge
    return e


_CURSORS = {
    Qt.Edge.LeftEdge: Qt.CursorShape.SizeHorCursor, Qt.Edge.RightEdge: Qt.CursorShape.SizeHorCursor,
    Qt.Edge.TopEdge: Qt.CursorShape.SizeVerCursor, Qt.Edge.BottomEdge: Qt.CursorShape.SizeVerCursor,
}


class GlassFilter(QObject):
    """Event filter owned by the dialog (its Qt parent): paint the glass, move and resize the window.
    Holds no Python reference to the dialog, so teardown order never matters."""

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is not self.parent():
            return False
        d = obj
        t = event.type()
        if t == QEvent.Type.Paint:
            p = QPainter(d)
            paint_glass(p, QRectF(d.rect()).adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW), RADIUS, solid=246)
            p.end()
            return False                       # the dialog paints nothing else of its own
        if t == QEvent.Type.MouseMove and not event.buttons():
            e = _edges(d, event.position().toPoint())
            if e in (Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge):
                d.setCursor(Qt.CursorShape.SizeFDiagCursor)
            elif e in (Qt.Edge.RightEdge | Qt.Edge.TopEdge, Qt.Edge.LeftEdge | Qt.Edge.BottomEdge):
                d.setCursor(Qt.CursorShape.SizeBDiagCursor)
            elif e in _CURSORS:
                d.setCursor(_CURSORS[e])
            else:
                d.unsetCursor()
        elif t == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            handle = d.windowHandle()
            if handle is not None:
                e = _edges(d, event.position().toPoint())
                if e != Qt.Edge(0):
                    handle.startSystemResize(e)
                else:
                    handle.startSystemMove()     # empty glass drags the window, like a title bar
                return True
        return False


def glassify(dialog: QWidget, *, header: bool = True, icon: str = "") -> None:
    """Turn a dialog into a frameless glass card. Call before it is first shown.

    Adds a header (the window's heading icon, its title, a close button, drag to move) above the
    dialog's own layout, and room for the shadow around it. Edges resize unless the dialog has a
    fixed size."""
    if getattr(dialog, "_glass", None) is not None:
        return
    dialog.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
    dialog.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    dialog.setStyleSheet(dialog.styleSheet() + "\nQDialog, QMessageBox { background: transparent; }")
    dialog.setMouseTracking(True)
    lay = dialog.layout()
    if lay is not None:
        l, t, r, b = lay.getContentsMargins()
        lay.setContentsMargins(SHADOW + max(l, 20), SHADOW + max(t, 16), SHADOW + max(r, 20), SHADOW + max(b, 16))
        if header and isinstance(lay, QBoxLayout):
            dialog._glass_header = _Header(dialog, icon)
            lay.insertWidget(0, dialog._glass_header)
    if lay is not None:                                   # never smaller than the content plus the glass
        dialog.setMinimumSize(dialog.minimumSize().expandedTo(lay.totalMinimumSize()))
    fit_to_screen(dialog)
    filt = GlassFilter(dialog)                       # parented: deleted with the dialog
    dialog.installEventFilter(filt)
    dialog._glass = filt


# --- windows that fit the screen ---------------------------------------------------- #
class FitScroll(QScrollArea):
    """The scrolling body of a window whose buttons sit below it. It asks for its content's whole
    height, so the window opens at its natural size where the screen has room (fit_to_screen caps it
    at the screen); only on a smaller screen does the body scroll, and the buttons stay in view."""

    def __init__(self, body: QWidget, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("GlassScroll")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWidgetResizable(True)
        self.viewport().setObjectName("GlassScrollViewport")
        self.viewport().setAutoFillBackground(False)
        if not body.objectName():
            body.setObjectName("GlassScrollBody")
        body.setAutoFillBackground(False)
        self.setWidget(body)
        self.setStyleSheet("#GlassScroll, #GlassScrollViewport, #GlassScrollBody { background: transparent; }")
        self.verticalScrollBar().rangeChanged.connect(self._gap)

    def _gap(self, _low: int = 0, high: int = 0) -> None:
        """Room between the content and the scrollbar while it shows, on its side (left in RTL)."""
        gap = 10 if high > 0 else 0
        rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        self.setViewportMargins(gap if rtl else 0, 0, 0 if rtl else gap, 0)

    def _bar(self) -> int:
        return self.verticalScrollBar().sizeHint().width() + 10

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt naming
        body = self.widget()
        if body is None:
            return super().sizeHint()
        hint = body.sizeHint()
        return QSize(hint.width() + self._bar(), hint.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt naming
        body = self.widget()
        if body is None:
            return super().minimumSizeHint()
        return QSize(body.minimumSizeHint().width() + self._bar(), min(body.sizeHint().height(), 160))


def fit_to_screen(dialog: QWidget) -> None:
    """Never open a window taller or wider than the screen it opens on: past the bottom edge its own
    buttons were out of reach. A window with a FitScroll body opens at its natural size up to the
    screen, instead of Qt's default of two thirds of it."""
    parent = dialog.parentWidget()
    screen = ((parent.window().screen() if parent is not None else None) or dialog.screen()
              or QApplication.primaryScreen())
    if screen is None:
        return
    avail = screen.availableGeometry().size()
    want = dialog.size() if dialog.testAttribute(Qt.WidgetAttribute.WA_Resized) else dialog.sizeHint()
    want = want.expandedTo(dialog.minimumSize())
    if dialog.findChild(FitScroll) is None and want.height() <= avail.height() and want.width() <= avail.width():
        return
    dialog.resize(min(want.width(), avail.width()), min(want.height(), avail.height()))


# --- switches ------------------------------------------------------------------------- #
def _mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t), round(a.alpha() + (b.alpha() - a.alpha()) * t))


class SwitchCheck(QCheckBox):
    """A QCheckBox (same signals and state) drawn as a settings row: the text and an optional
    hint on the reading side, the main window's switch on the far side."""

    TRACK = QSize(42, 24)
    PAD = 8                                             # inner room for the hover band around the row

    def __init__(self, text: str, hint: str = "", parent: QWidget | None = None):
        super().__init__(text, parent)
        self._hint = hint
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(self.sizePolicy().horizontalPolicy(), self.sizePolicy().verticalPolicy())
        self._t = 0.0                                   # 0 off .. 1 on, drives the knob and colours
        self._slide = QVariantAnimation(self)
        self._slide.setDuration(220)                    # Theme.medium, as the QML Switch
        self._slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._slide.valueChanged.connect(self._on_slide)
        self.toggled.connect(self._animate)

    def _animate(self, on: bool) -> None:
        self._slide.stop()
        if not self.isVisible() or not _motion():
            self._t = 1.0 if on else 0.0
            self.update()
            return
        self._slide.setStartValue(self._t)
        self._slide.setEndValue(1.0 if on else 0.0)
        self._slide.start()

    def _on_slide(self, value) -> None:
        self._t = float(value)
        self.update()

    def setHint(self, hint: str) -> None:  # noqa: N802
        self._hint = hint
        self.updateGeometry()
        self.update()

    def _fonts(self) -> tuple[QFont, QFont]:
        title = QFont(self.font())
        title.setWeight(QFont.Weight.DemiBold)
        hint = QFont(self.font())
        hint.setPointSizeF(max(7.5, self.font().pointSizeF() - 1))
        return title, hint

    def _text_width(self) -> int:
        return max(80, self.width() - self.TRACK.width() - 16 - 2 * self.PAD)

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        title, hint = self._fonts()
        w = max(260, QFontMetrics(title).horizontalAdvance(self.text()) + self.TRACK.width() + 24 + 2 * self.PAD)
        return QSize(w, self.heightForWidth(w))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.TRACK.width() + 120 + 2 * self.PAD, self.TRACK.height() + 12)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        title, hint = self._fonts()
        tw = max(80, width - self.TRACK.width() - 16 - 2 * self.PAD)
        flags = int(Qt.TextFlag.TextWordWrap)
        h = QFontMetrics(title).boundingRect(QRect(0, 0, tw, 10000), flags, self.text()).height()
        if self._hint:
            h += 3 + QFontMetrics(hint).boundingRect(QRect(0, 0, tw, 10000), flags, self._hint).height()
        return max(self.TRACK.height(), h) + 14

    def hitButton(self, pos: QPoint) -> bool:  # noqa: N802
        return self.rect().contains(pos)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        full = self.rect()
        if self.isEnabled() and self.underMouse():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 230, 204, 14))
            p.drawRoundedRect(QRectF(full).adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
        r = full.adjusted(self.PAD, 0, -self.PAD, 0)
        tw = self._text_width()
        track = QRectF(0, 0, self.TRACK.width(), self.TRACK.height())
        track.moveTop((r.height() - track.height()) / 2)
        track.moveLeft(r.left() if rtl else r.right() + 1 - track.width())
        enabled = self.isEnabled()
        if self._slide.state() != QVariantAnimation.State.Running:
            self._t = 1.0 if self.isChecked() else 0.0  # also right after a change with signals blocked
        t = self._t
        p.setOpacity(1.0 if enabled else 0.45)
        p.setPen(QPen(_mix(QColor(255, 230, 204, 46), QColor(CHAMPAGNE), t), 1.0))
        p.setBrush(_mix(QColor("#1A1718"), QColor(216, 184, 138, 72), t))
        p.drawRoundedRect(track.adjusted(0.5, 0.5, -0.5, -0.5), track.height() / 2, track.height() / 2)
        knob = track.height() - 8
        near, far = track.left() + 4, track.right() - knob - 4
        off_x, on_x = (far, near) if rtl else (near, far)   # on sits at the far end in the reading direction
        x = off_x + (on_x - off_x) * t
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_mix(QColor("#8F877D"), QColor("#F1D3A0"), t))
        p.drawEllipse(QRectF(x, track.top() + 4, knob, knob))
        if self.hasFocus():
            p.setPen(QPen(QColor(233, 120, 81, 170), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(track.adjusted(-3, -3, 3, 3), track.height() / 2 + 3, track.height() / 2 + 3)
        title, hint = self._fonts()
        align = (Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignAbsolute
        text_x = r.right() + 1 - tw if rtl else r.left()
        flags = int(align) | int(Qt.TextFlag.TextWordWrap)
        th = QFontMetrics(title).boundingRect(QRect(0, 0, tw, 10000), flags, self.text()).height()
        hh = QFontMetrics(hint).boundingRect(QRect(0, 0, tw, 10000), flags, self._hint).height() if self._hint else 0
        top = (r.height() - th - (hh + 3 if self._hint else 0)) / 2
        p.setFont(title)
        p.setPen(QColor(SOFT))
        p.drawText(QRectF(text_x, top, tw, th), flags, self.text())
        if self._hint:
            p.setFont(hint)
            p.setPen(QColor(MUTED))
            p.drawText(QRectF(text_x, top + th + 3, tw, hh), flags, self._hint)
        p.end()


# --- small input boxes ------------------------------------------------------------------ #
def _input(parent, title: str, label: str):
    import motion_fx
    from PySide6.QtWidgets import QInputDialog

    class GlassInput(motion_fx.FxDialog, QInputDialog):
        pass

    dlg = GlassInput(parent)
    dlg.setWindowTitle(title)
    dlg.setLabelText(label)                       # also builds the dialog's layout, which glassify needs
    dlg.setLayoutDirection(i18n.qt_direction())
    dlg.setOkButtonText(i18n.tr('حفظ'))
    dlg.setCancelButtonText(i18n.tr('إلغاء'))
    for lbl in dlg.findChildren(QLabel):
        lbl.setWordWrap(True)
    from PySide6.QtWidgets import QDialogButtonBox

    for box in dlg.findChildren(QDialogButtonBox):
        ok_btn = box.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn is not None:
            ok_btn.setObjectName("PrimaryBtn")            # the one action, in the main window's ember
    dlg.setMinimumWidth(420)
    return dlg


def get_text(parent, title: str, label: str, text: str = "") -> tuple[str, bool]:
    """QInputDialog.getText, as a glass box."""
    import motion_fx

    dlg = _input(parent, title, label)
    dlg.setTextValue(text)
    ok = bool(motion_fx.run_dialog(dlg))
    return dlg.textValue(), ok


def get_item(parent, title: str, label: str, items: list[str], current: int = 0,
             editable: bool = False) -> tuple[str, bool]:
    """QInputDialog.getItem, as a glass box."""
    import motion_fx

    dlg = _input(parent, title, label)
    dlg.setComboBoxItems(items)
    dlg.setComboBoxEditable(editable)
    if 0 <= current < len(items):
        dlg.setTextValue(items[current])
    ok = bool(motion_fx.run_dialog(dlg))
    return dlg.textValue(), ok


# --- any menu, empty views, app-wide hook ------------------------------------------------ #
class _MenuGlass(QObject):
    """Paints glass under a plain QMenu (one built by Qt, such as a text field's context menu)."""

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is not self.parent():
            return False
        if event.type() == QEvent.Type.Show:
            obj._glass_backdrop = grab_backdrop(obj)
        elif event.type() == QEvent.Type.Paint:
            p = QPainter(obj)
            paint_glass(p, QRectF(obj.rect()).adjusted(MENU_SHADOW, MENU_SHADOW, -MENU_SHADOW, -MENU_SHADOW),
                        MENU_RADIUS, backdrop=getattr(obj, "_glass_backdrop", None), shadow=MENU_SHADOW)
            p.end()
        return False


def glassify_menu(menu: QMenu) -> QMenu:
    """Give a QMenu that is not a GlassMenu the same look. Call before it is shown."""
    if isinstance(menu, GlassMenu) or getattr(menu, "_glass_menu", False):
        return menu
    menu._glass_menu = True
    menu.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
    menu.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint, True)
    menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    menu.setLayoutDirection(i18n.qt_direction())
    menu.setStyleSheet(MENU_QSS)
    menu.installEventFilter(_MenuGlass(menu))
    for act in menu.actions():
        if act.menu() is not None:
            glassify_menu(act.menu())
    return menu


class _EmptyHint(QObject):
    def __init__(self, view, text: str):
        super().__init__(view)
        self.label = QLabel(text, view.viewport())
        self.label.setWordWrap(True)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setStyleSheet(f"color:{MUTED}; font-size:12.5px; background:transparent; padding:12px;")
        self.label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        model = view.model()
        for sig in (model.rowsInserted, model.rowsRemoved, model.modelReset, model.layoutChanged):
            sig.connect(self.refresh)
        view.viewport().installEventFilter(self)
        self.refresh()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize:
            self.label.setGeometry(obj.rect())
        return False

    def refresh(self, *_args) -> None:
        view = self.parent()
        if not hasattr(view, "viewport"):               # the view is being destroyed
            return
        self.label.setGeometry(view.viewport().rect())
        empty = view.model().rowCount() == 0
        if empty and self.label.isHidden() and view.isVisible():
            import motion_fx

            motion_fx.fade_in(self.label, 260)          # the table just emptied: ease the line in
        else:
            self.label.setVisible(empty)


def empty_hint(view, text: str) -> QLabel:
    """A quiet line in the middle of a table or list while it has no rows."""
    return _EmptyHint(view, text).label


class _ClickRing(QWidget):
    """The main window's click answer (GlassButton) for widget buttons: a soft flash inside and an
    ember ring that spreads a few pixels out and fades. It sits on the button's window, above the
    button, and lets every click through."""

    SPREAD = 12
    MS = 480                                            # Theme.slow * 0.8, like GlassButton's ring

    def __init__(self, button: QWidget):
        host = button.window()
        super().__init__(host)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        name = button.objectName()
        self._flash = QColor("#FFE2CF") if name == "PrimaryBtn" else QColor("#F6EEDF")
        self._rim = QColor(229, 72, 77) if name == "DangerBtn" else QColor(233, 120, 81)
        s = self.SPREAD
        self._btn = QRectF(s, s, button.width(), button.height())
        self._radius = min(14.0, button.height() / 2)
        self.setGeometry(QRect(button.mapTo(host, QPoint(0, 0)), button.size()).adjusted(-s, -s, s, s))
        self._t = 0.0
        anim = QVariantAnimation(self)
        anim.setDuration(self.MS)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.valueChanged.connect(self._step)
        anim.finished.connect(self.deleteLater)
        self.show()
        self.raise_()
        anim.start()

    def _step(self, value) -> None:
        self._t = float(value)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        t = self._t
        flash = QColor(self._flash)
        flash.setAlphaF(max(0.0, 0.16 * (1.0 - t / 0.75)))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(flash)
        p.drawRoundedRect(self._btn.adjusted(2, 2, -2, -2), self._radius - 2, self._radius - 2)
        rim = QColor(self._rim)
        rim.setAlphaF(0.7 * (1.0 - t))
        grow = (self.SPREAD - 1) * t
        p.setPen(QPen(rim, 2.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(self._btn.adjusted(-grow, -grow, grow, grow), self._radius + grow, self._radius + grow)
        p.end()


# Buttons that close their window get no ring: it would play on a window that is leaving.
NO_RING = {"GlassClose", "ToastClose"}


def click_ring(button: QWidget) -> None:
    if _motion() and button.isVisible() and button.objectName() not in NO_RING:
        _ClickRing(button)


class _AppHooks(QObject):
    """App-wide: text fields get glass context menus; combo box pop-ups get a see-through frame;
    a clicked button answers with the ember ring."""

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        t = event.type()
        if t == QEvent.Type.MouseButtonRelease:
            from PySide6.QtWidgets import QPushButton

            if (isinstance(obj, QPushButton) and obj.isEnabled() and event.button() == Qt.MouseButton.LeftButton
                    and obj.isDown() and obj.rect().contains(event.position().toPoint())):
                click_ring(obj)
        elif t == QEvent.Type.Polish:
            from PySide6.QtWidgets import QComboBox

            if isinstance(obj, QComboBox):
                from PySide6.QtWidgets import QStyledItemDelegate

                if not isinstance(obj.itemDelegate(), QStyledItemDelegate):
                    obj.setItemDelegate(QStyledItemDelegate(obj))      # lets the stylesheet draw the rows
                popup = obj.view().window()
                if not getattr(popup, "_glass_popup", False):
                    popup._glass_popup = True
                    popup.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint, True)
                    popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        elif t == QEvent.Type.ContextMenu:
            from PySide6.QtWidgets import QAbstractSpinBox, QLineEdit, QPlainTextEdit, QTextEdit

            target = obj.lineEdit() if isinstance(obj, QAbstractSpinBox) else obj
            if isinstance(obj, QAbstractSpinBox) or (
                    isinstance(obj, (QLineEdit, QTextEdit, QPlainTextEdit)) and obj.contextMenuPolicy()
                    == Qt.ContextMenuPolicy.DefaultContextMenu):
                if target is None:
                    return False
                menu = target.createStandardContextMenu()
                if menu is None:
                    return False
                glassify_menu(menu)
                menu.exec(event.globalPos())
                menu.deleteLater()
                return True
        return False


_hooks: list = []


def install(app: QApplication) -> None:
    """Hook the app once (called next to motion_fx.install)."""
    if _hooks:
        return
    hooks = _AppHooks(app)
    app.installEventFilter(hooks)
    _hooks.append(hooks)
