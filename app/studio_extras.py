"""Windows for the second wave of features (logic in studio_features.py):

    AutopilotToast          frosted corner card: source -> target, Move / Not now (optional countdown)
    tray_ring_icon          tray icon with a ring showing the best account's remaining quota
    SyncSetupDialog         copy MCP servers + Desktop extensions from one account to others
    WorkModesDialog         named groups of accounts opened together
    ConversationSearchDialog search every account's conversations, then move or open the hit
    PinDialog               set / check the PIN lock
    WelcomeGuide            four-step first-run guide, with pictures
"""
from __future__ import annotations

import html
import threading

from PySide6.QtCore import (QEasingCurve, QElapsedTimer, QObject, QParallelAnimationGroup, QPoint,
                            QPropertyAnimation, QRectF, Qt, QTimer, Signal)
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QRegularExpressionValidator, QTransform
from PySide6.QtCore import QRegularExpression
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import glass
import i18n
import motion_fx
import studio_core
import studio_features as feats
import studio_widgets
import svg_icons
from i18n import tr

INK, SOFT, MUTED, CHAMPAGNE, EMBER = "#F6EEDF", "#E8DDCB", "#A39A8F", "#D8B98A", "#E97851"
OK, WARN, DANGER = "#52DB43", "#FFAA2E", "#F44E38"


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


# --- autopilot toast ---------------------------------------------------------- #
def _elide(text: str, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _blurred(pix: QPixmap) -> QPixmap:
    return glass.blurred(pix)


class AutopilotToast(QWidget):
    """A frosted-glass card in the screen corner: who stopped, where it goes, one session line, two
    buttons. With `seconds` it counts down and then accepts by itself; without, it waits.
    Emits `accepted` or `dismissed`, once."""

    accepted = Signal()
    dismissed = Signal()

    SHADOW = 14             # room around the card for its shadow
    RADIUS = 18
    WIDTH = 400

    def __init__(self, title: str, session: str, source: str, target: str, action: str, *,
                 seconds: int = 0, dismiss: str = "", art: str = "relay_orb.png"):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setLayoutDirection(i18n.qt_direction())
        self._done = False
        self._total = max(0, int(seconds)) * 1000
        self._left = self._total
        self._backdrop: QPixmap | None = None
        self._in_anim = None
        self._out_anim = None

        m = self.SHADOW
        col = QVBoxLayout(self)
        col.setContentsMargins(m + 16, m + 14, m + 16, m + 14)
        col.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(10)
        orb = QLabel()
        pix = studio_widgets.load_asset_pixmap(art, 30)
        if pix is not None:
            orb.setPixmap(pix)
        orb.setFixedSize(32, 32)
        head.addWidget(orb)
        self.title = QLabel(title)
        self.title.setStyleSheet(f"color:{INK}; font-size:15px; font-weight:700; background:transparent;")
        head.addWidget(self.title, 1)
        self.close_btn = glass.CloseButton(26)
        self.close_btn.setObjectName("ToastClose")
        self.close_btn.setToolTip(dismiss or tr('إلغاء'))
        self.close_btn.clicked.connect(self._dismiss)
        head.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignTop)
        col.addLayout(head)

        route = QHBoxLayout()
        route.setSpacing(8)
        route.addWidget(self._chip(source, DANGER, strong=False))
        arrow = QLabel()          # an icon, not "→": the app font has no arrow letters (see glass.CloseButton)
        arrow.setPixmap(svg_icons.svg_pixmap("arrow-left" if i18n.is_rtl() else "arrow-right", CHAMPAGNE, 16))
        arrow.setStyleSheet("background:transparent;")
        route.addWidget(arrow)
        route.addWidget(self._chip(target, OK, strong=True))
        route.addStretch(1)
        col.addLayout(route)

        self.body = QLabel(_elide(session, 52))
        self.body.setToolTip(session)
        self.body.setAlignment((Qt.AlignmentFlag.AlignRight if i18n.is_rtl() else Qt.AlignmentFlag.AlignLeft)
                               | Qt.AlignmentFlag.AlignAbsolute | Qt.AlignmentFlag.AlignVCenter)
        self.body.setStyleSheet(f"color:{MUTED}; font-size:12px; background:transparent;")
        col.addWidget(self.body)

        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(3)
        self.bar.setRange(0, max(1, self._total))
        self.bar.setValue(self._total)
        self.bar.setStyleSheet(
            "QProgressBar { background: rgba(244,230,210,0.10); border: none; border-radius: 1px; }"
            f"QProgressBar::chunk {{ background: {EMBER}; border-radius: 1px; }}")
        self.bar.setVisible(self._total > 0)
        col.addWidget(self.bar)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.go = _button(action.replace("&", "&&"), primary=True)     # a lone & would turn into a shortcut
        self.go.clicked.connect(self._accept)
        self.cancel = QPushButton((dismiss or tr('إلغاء')).replace("&", "&&"))
        self.cancel.setObjectName("ToastGhost")
        self.cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel.clicked.connect(self._dismiss)
        buttons.addWidget(self.go)
        buttons.addWidget(self.cancel)
        buttons.addStretch(1)
        col.addLayout(buttons)

        self.setFixedWidth(self.WIDTH + 2 * m)

        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    @staticmethod
    def _chip(name: str, dot: str, *, strong: bool) -> QFrame:
        chip = QFrame()
        chip.setObjectName("RouteChip")
        chip.setToolTip(name)
        if strong:
            css = (f"color:{INK}; background: rgba(233,120,81,0.16); border: 1px solid rgba(233,120,81,0.60);")
        else:
            css = (f"color:{MUTED}; background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.12);")
        chip.setStyleSheet(f"QFrame#RouteChip {{ {css} border-radius: 12px; }}")
        row = QHBoxLayout(chip)
        row.setContentsMargins(10, 4, 11, 4)
        row.setSpacing(6)
        mark = QLabel()           # a painted dot, not "●" (the app font lacks it, see glass.CloseButton)
        mark.setFixedSize(8, 8)
        mark.setStyleSheet(f"background:{dot}; border-radius:4px; border:none;")
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)
        text = QLabel(_elide(name, 22))
        text.setStyleSheet(f"color:{INK if strong else MUTED}; font-size:12px; font-weight:700;"
                           " background:transparent; border:none;")
        row.addWidget(text)
        return chip

    # --- glass ---------------------------------------------------------------- #
    def _grab_backdrop(self) -> None:
        """What is on screen behind the card, frosted. Taken once before it shows (the card is small
        and short-lived, so a still frame reads as glass)."""
        self._backdrop = glass.grab_backdrop(self) or self._backdrop

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        m = self.SHADOW
        glass.paint_glass(p, QRectF(self.rect()).adjusted(m, m, -m, -m), self.RADIUS,
                          backdrop=self._backdrop, shadow=m)
        p.end()

    # --- show / leave ----------------------------------------------------------- #
    def popup(self) -> None:
        self.adjustSize()
        screen = QApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.move(QPoint(area.right() - self.width() + self.SHADOW - 8,
                             area.bottom() - self.height() + self.SHADOW - 8))
        home = self.pos()
        self._grab_backdrop()
        self.show()
        self.raise_()
        if motion_fx.on():
            # fades in with a short rise; no sideways slide, so the frosted backdrop stays lined up
            self.setWindowOpacity(0.0)
            group = QParallelAnimationGroup(self)
            fade = QPropertyAnimation(self, b"windowOpacity", group)
            fade.setDuration(200)
            fade.setStartValue(0.0)
            fade.setEndValue(1.0)
            rise = QPropertyAnimation(self, b"pos", group)
            rise.setDuration(320)
            rise.setStartValue(home + QPoint(0, 14))
            rise.setEndValue(home)
            rise.setEasingCurve(QEasingCurve.Type.OutCubic)
            group.addAnimation(fade)
            group.addAnimation(rise)
            self._in_anim = group
            group.start()
        if self._total:
            self._clock.start()
            self._timer.start()

    def _tick(self) -> None:
        # measured time, not tick counts: the bar shrinks smoothly even when the event loop is busy
        if self._clock.isValid():
            self._left = self._total - self._clock.elapsed()
        else:
            self._left -= self._timer.interval()
        self.bar.setValue(max(0, self._left))
        if self._left <= 0:
            self._accept()

    def _leave(self) -> None:
        """Answer the click at once (buttons off), then fade out and close."""
        for b in (self.go, self.cancel, self.close_btn):
            b.setEnabled(False)
        if self._in_anim is not None:
            self._in_anim.stop()
        if not motion_fx.on() or not self.isVisible():
            self.close()
            return
        fade = QPropertyAnimation(self, b"windowOpacity", self)
        fade.setDuration(160)
        fade.setStartValue(self.windowOpacity())
        fade.setEndValue(0.0)
        fade.finished.connect(self.close)
        self._out_anim = fade
        fade.start()
        QTimer.singleShot(400, self.close)                      # closes even if the animation stalls

    def _accept(self) -> None:
        if not self._done:
            self._done = True
            self._timer.stop()
            self.accepted.emit()
            self._leave()

    def _dismiss(self) -> None:
        if not self._done:
            self._done = True
            self._timer.stop()
            self.dismissed.emit()
            self._leave()


# --- tray icon with a quota ring ---------------------------------------------- #
def ring_colour(left: float) -> str:
    return OK if left >= 40 else WARN if left >= 15 else DANGER


def tray_ring_icon(base: QPixmap | None, left_pct: float | None, size: int = 64) -> QIcon:
    """The tray mark inside a ring that fills with what the best account has left."""
    canvas = QPixmap(size, size)
    canvas.fill(Qt.GlobalColor.transparent)
    p = QPainter(canvas)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    width = max(4, size // 10)
    rect = QRectF(width / 2 + 1, width / 2 + 1, size - width - 2, size - width - 2)
    if base is not None and not base.isNull():
        inner = int(size * 0.62)
        scaled = base.scaled(inner, inner, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        p.drawPixmap((size - scaled.width()) // 2, (size - scaled.height()) // 2, scaled)
    if left_pct is not None:
        left = max(0.0, min(100.0, float(left_pct)))
        p.setPen(QPen(QColor(244, 230, 210, 60), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, 0, 360 * 16)
        p.setPen(QPen(QColor(ring_colour(left)), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, 90 * 16, -int(360 * 16 * left / 100))
    p.end()
    return QIcon(canvas)


# --- background helper ---------------------------------------------------------- #
class _Worker(QObject):
    progress = Signal(int, int)
    done = Signal(object)
    failed = Signal(str)

    def start(self, fn) -> None:
        def run() -> None:
            try:
                self.done.emit(fn(self.progress.emit))
            except Exception as exc:          # shown to the user, never raised in a thread
                self.failed.emit(str(exc))

        threading.Thread(target=run, daemon=True).start()


# --- Desktop setup sync -------------------------------------------------------- #
class SyncSetupDialog(motion_fx.FxDialog, QDialog):
    """Copy one account's MCP servers and Desktop extensions to other accounts (add-only)."""
    GLASS_ICON = "sync"

    def __init__(self, snapshots, parent: QWidget | None = None):
        super().__init__(parent)
        import studio_ui

        self.setWindowTitle(tr('مزامنة الإعداد بين الحسابات'))
        self.setMinimumSize(560, 470)
        self.setLayoutDirection(i18n.qt_direction())
        self._snaps = [s for s in snapshots if s.userdata_dir is not None]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)
        head = _title(tr('انسخ خوادم MCP والإضافات مرة واحدة'))
        head.setToolTip(tr('الإضافة فقط: ما في الحساب الهدف يبقى كما هو. إعدادات Claude Code (CLAUDE.md والمهارات والإعدادات) مشتركة أصلاً بين كل الحسابات.'))
        lay.addWidget(head)

        src_row = QHBoxLayout()
        src_row.addWidget(QLabel(tr('من الحساب:')))
        self.source = QComboBox()
        for snap in self._snaps:
            self.source.addItem(studio_ui._account_icon(snap, 16), snap.display_name, snap.key)
        self.source.currentIndexChanged.connect(self._fill)
        src_row.addWidget(self.source, 1)
        lay.addLayout(src_row)
        self.summary = _muted("")
        lay.addWidget(self.summary)
        lay.addWidget(QLabel(tr('إلى الحسابات:')))
        self.targets = QListWidget()
        glass.empty_hint(self.targets, tr('لا حسابات أخرى للمزامنة إليها.'))
        lay.addWidget(self.targets, 1)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        close = _button(tr('إغلاق'))
        close.clicked.connect(self.reject)
        self.go = _button(tr('مزامنة'), primary=True)
        self.go.clicked.connect(self._on_sync)
        self.targets.itemChanged.connect(lambda _item: self._update_go())
        bottom.addWidget(close)
        bottom.addWidget(self.go)
        lay.addLayout(bottom)
        self._fill()
        self._update_go()

    def _setup_text(self, snap) -> str:
        setup = feats.desktop_setup(snap.userdata_dir)
        mcp = ", ".join(setup["mcp"]) or "—"
        ext = ", ".join(e.split(".")[-1] for e in setup["extensions"]) or "—"
        return tr('MCP: {0}  ·  الإضافات: {1}', mcp, ext)

    def _fill(self) -> None:
        import studio_ui

        src_key = self.source.currentData()
        src = next((s for s in self._snaps if s.key == src_key), None)
        self.summary.setText(self._setup_text(src) if src else "")
        self.targets.clear()
        for snap in self._snaps:
            if snap.key == src_key:
                continue
            busy = bool(studio_core._account_pids(snap.key)) if not snap.is_main else snap.running
            text = snap.display_name + ("  —  " + tr('أغلقه أولاً') if busy else "")
            item = QListWidgetItem(studio_ui._account_icon(snap, 16), text)
            item.setData(Qt.ItemDataRole.UserRole, snap.key)
            item.setToolTip(self._setup_text(snap))
            flags = Qt.ItemFlag.ItemIsUserCheckable | (Qt.ItemFlag.NoItemFlags if busy else Qt.ItemFlag.ItemIsEnabled)
            item.setFlags(flags)
            item.setCheckState(Qt.CheckState.Unchecked if busy else Qt.CheckState.Checked)
            self.targets.addItem(item)
        self._update_go()

    def _update_go(self) -> None:
        """«مزامنة» only when there is a source and at least one account ticked to copy to."""
        if not hasattr(self, "go"):
            return
        ticked = any(self.targets.item(i).checkState() == Qt.CheckState.Checked for i in range(self.targets.count()))
        self.go.setEnabled(self.source.currentData() is not None and ticked)

    def _on_sync(self) -> None:
        import studio_ui

        src = next((s for s in self._snaps if s.key == self.source.currentData()), None)
        if src is None:
            return
        lines = []
        for i in range(self.targets.count()):
            item = self.targets.item(i)
            if item.checkState() != Qt.CheckState.Checked:
                continue
            tgt = next((s for s in self._snaps if s.key == item.data(Qt.ItemDataRole.UserRole)), None)
            if tgt is None:
                continue
            if studio_core._account_pids(tgt.key):
                lines.append(tr('{0}: مفتوح، أغلقه ثم أعد المحاولة', tgt.display_name))
                continue
            try:
                added = feats.sync_desktop_setup(src.userdata_dir, tgt.userdata_dir)
            except OSError as exc:
                lines.append(f"{tgt.display_name}: {exc}")
                continue
            if added["mcp"] or added["extensions"]:
                lines.append(tr('{0}: أُضيف {1} خادم MCP و{2} إضافة', tgt.display_name, len(added["mcp"]), len(added["extensions"])))
            else:
                lines.append(tr('{0}: محدّث مسبقاً', tgt.display_name))
        if lines:
            studio_ui.notify(self, tr('تمت المزامنة'), "\n".join(lines))
            self._fill()


# --- work modes ------------------------------------------------------------------ #
class WorkModesDialog(motion_fx.FxDialog, QDialog):
    """Named groups of accounts ("Work" = MAX + TEAM) that open together."""
    GLASS_ICON = "modes"

    def __init__(self, snapshots, opener, parent: QWidget | None = None):
        super().__init__(parent)
        import studio_ui

        self.setWindowTitle(tr('أوضاع العمل'))
        self.setMinimumSize(560, 620)
        self.setLayoutDirection(i18n.qt_direction())
        self._snaps = snapshots
        self._opener = opener
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)
        lay.addWidget(_muted(tr('افتح مجموعة حسابات بضغطة')))
        self.empty = QFrame()                          # shown until the first mode is saved
        self.empty.setObjectName("EmptyCard")
        self.empty.setStyleSheet("QFrame#EmptyCard { border: 1px dashed rgba(216,185,138,0.30); border-radius: 16px;"
                                 " background: rgba(255,255,255,0.025); }")
        ecol = QVBoxLayout(self.empty)
        ecol.setContentsMargins(20, 18, 20, 18)
        ecol.setSpacing(6)
        orb = QLabel()
        orb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pix = studio_widgets.load_asset_pixmap("relay_orb.png", 40)
        if pix is not None:
            orb.setPixmap(pix)
        ecol.addWidget(orb)
        head = _title(tr('أنشئ أول وضع'))
        head.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ecol.addWidget(head)
        example = _muted(tr('مثلاً «العمل» يفتح MAX وTEAM معاً، و«شخصي» يفتح الرئيسي فقط.'))
        example.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ecol.addWidget(example)
        lay.addWidget(self.empty)
        self.modes = QListWidget()
        self.modes.setMaximumHeight(130)
        self.modes.currentItemChanged.connect(self._load)
        lay.addWidget(self.modes)
        self.mode_row = QWidget()
        mrow = QHBoxLayout(self.mode_row)
        mrow.setContentsMargins(0, 0, 0, 0)
        self.open_btn = _button(tr('فتح الوضع'), primary=True)
        self.open_btn.clicked.connect(self._on_open)
        self.del_btn = _button(tr('حذف'))
        self.del_btn.clicked.connect(self._on_delete)
        mrow.addWidget(self.open_btn)
        mrow.addWidget(self.del_btn)
        mrow.addStretch(1)
        lay.addWidget(self.mode_row)

        lay.addSpacing(4)
        lay.addWidget(QLabel(tr('اسم الوضع:')))
        self.name = QLineEdit()
        self.name.setPlaceholderText(tr('مثلاً: العمل'))
        self.name.setMaxLength(30)
        lay.addWidget(self.name)
        lay.addWidget(QLabel(tr('الحسابات التي يفتحها')))
        self.chips: dict[str, QPushButton] = {}         # one toggle chip per account, in its own colour
        grid_host = QWidget()
        chip_grid = QGridLayout(grid_host)
        chip_grid.setContentsMargins(0, 0, 0, 0)
        chip_grid.setSpacing(8)
        running = {s.key for s in snapshots if s.running}
        for i, snap in enumerate(snapshots):
            chip = QPushButton(snap.display_name)
            chip.setObjectName("AccountChip")
            chip.setCheckable(True)
            chip.setChecked(snap.key in running)

            def _mark(on: bool, chip=chip, snap=snap) -> None:
                chip.setIcon(svg_icons.svg_icon("check", "#F7E6CB", 16) if on else studio_ui._account_icon(snap, 18))

            chip.toggled.connect(_mark)
            _mark(chip.isChecked())
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setStyleSheet(
                "QPushButton#AccountChip { border-image: none; border-radius: 16px; padding: 7px 14px; margin: 0;"
                " background: rgba(255,255,255,0.02); border: 1px solid rgba(255,242,224,0.10); color: #8F877D; }"
                "QPushButton#AccountChip:hover { border-color: rgba(255,242,224,0.26); }"
                "QPushButton#AccountChip:checked { background: rgba(216,184,138,0.26); font-weight: 700;"
                " border: 1px solid rgba(232,200,150,0.95); color: #FFF1DC; }")
            chip.setProperty("key", snap.key)
            self.chips[snap.key] = chip
            chip_grid.addWidget(chip, i // 3, i % 3)
        lay.addWidget(grid_host)
        lay.addStretch(1)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        close = _button(tr('إغلاق'))
        close.clicked.connect(self.accept)
        save = _button(tr('حفظ الوضع'), primary=True)
        save.clicked.connect(self._on_save)
        bottom.addWidget(close)
        bottom.addWidget(save)
        lay.addLayout(bottom)
        self._fill()

    def _fill(self, select: str = "") -> None:
        self.modes.clear()
        names = {s.key: s.display_name for s in self._snaps}
        for name, keys in sorted(feats.work_modes().items()):
            item = QListWidgetItem(f"{name}  —  " + ", ".join(names.get(k, k) for k in keys))
            item.setData(Qt.ItemDataRole.UserRole, name)
            self.modes.addItem(item)
            if name == select:
                self.modes.setCurrentItem(item)
        has = self.modes.count() > 0
        first = has and self.modes.isHidden() and self.isVisible()     # the first mode was just saved
        self.empty.setVisible(not has)
        self.modes.setVisible(has)
        self.mode_row.setVisible(has)
        if first:
            motion_fx.fade_in(self.modes, 260)
            motion_fx.fade_in(self.mode_row, 260)

    def _current(self) -> str:
        item = self.modes.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else ""

    def _load(self, *_args) -> None:
        name = self._current()
        keys = set(feats.work_modes().get(name, []))
        if not name:
            return
        self.name.setText(name)
        for key, chip in self.chips.items():
            chip.setChecked(key in keys)

    def _on_save(self) -> None:
        import studio_ui

        keys = [key for key, chip in self.chips.items() if chip.isChecked()]
        try:
            name = feats.save_work_mode(self.name.text(), keys)
        except ValueError:
            studio_ui.warn(self, tr('تنبيه'), tr('اكتب اسماً واختر حساباً واحداً على الأقل.'))
            return
        self._fill(select=name)

    def _on_delete(self) -> None:
        name = self._current()
        if name:
            feats.delete_work_mode(name)
            self._fill()

    def _on_open(self) -> None:
        name = self._current()
        if name:
            feats.launch_work_mode(name, {s.key for s in self._snaps}, self._opener)
            self.accept()


# --- conversation search ------------------------------------------------------- #
class ConversationSearchDialog(motion_fx.FxDialog, QDialog):
    """Find a conversation in any account by a word in it, then move it or open its account."""
    GLASS_ICON = "search"

    def __init__(self, win, parent: QWidget | None = None):
        super().__init__(parent or win)
        self._win = win
        self.setWindowTitle(tr('البحث في المحادثات'))
        self.setMinimumSize(860, 520)
        self.setLayoutDirection(i18n.qt_direction())
        self._sessions = studio_core.list_code_sessions(include_metrics=False)
        self._results: list = []
        self._cancel = False
        self._worker: _Worker | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)
        row = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText(tr('مثلاً: صفحة الدفع'))
        self.query.setToolTip(tr('ابحث في كل الحسابات مرة واحدة'))
        self.query.returnPressed.connect(self._on_search)
        row.addWidget(self.query, 1)
        self.deep = QCheckBox(tr('داخل نص المحادثات'))
        self.deep.setChecked(True)
        row.addWidget(self.deep)
        self.go = _button(tr('بحث'), primary=True)
        self.go.clicked.connect(self._on_search)
        row.addWidget(self.go)
        lay.addLayout(row)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(4)
        self.bar.hide()
        lay.addWidget(self.bar)
        self.table = QTableWidget(0, 4)
        glass.empty_hint(self.table, tr('اكتب كلمة واضغط «بحث».'))
        self.table.setHorizontalHeaderLabels([tr('الجلسة'), tr('الحساب'), tr('المشروع'), tr('المقطع')])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.doubleClicked.connect(lambda *_: self._on_move())
        lay.addWidget(self.table, 1)
        self.status = _muted(tr('{0} جلسة في كل الحسابات.', len(self._sessions)))
        lay.addWidget(self.status)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        close = _button(tr('إغلاق'))
        close.clicked.connect(self.reject)
        open_acc = _button(tr('فتح حسابها'))
        open_acc.clicked.connect(self._on_open_account)
        move = _button(tr('نقلها إلى حساب آخر'), primary=True)
        move.clicked.connect(self._on_move)
        for b in (close, open_acc, move):
            bottom.addWidget(b)
        lay.addLayout(bottom)
        self.query.setFocus()

    def _on_search(self) -> None:
        text = self.query.text().strip()
        if not text or self._worker is not None:
            return
        self._cancel = False
        self.go.setEnabled(False)
        self.bar.setRange(0, max(1, len(self._sessions)))
        self.bar.setValue(0)
        self.bar.setVisible(self.deep.isChecked())
        self.status.setText(tr('جارٍ البحث…'))
        worker = _Worker(self)
        self._worker = worker
        deep = self.deep.isChecked()
        worker.progress.connect(lambda n, _t: self.bar.setValue(n))
        worker.done.connect(self._show)
        worker.failed.connect(lambda msg: self._show([]))
        worker.start(lambda progress: feats.search_sessions(
            self._sessions, text, deep=deep, progress=progress, cancel=lambda: self._cancel))

    def _show(self, results) -> None:
        self._worker = None
        self.go.setEnabled(True)
        self.bar.hide()
        self._results = list(results or [])
        self.table.setRowCount(len(self._results))
        for r, (sess, snippet) in enumerate(self._results):
            for c, value in enumerate((sess.title, sess.source_name, sess.cwd, snippet or "—")):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        if self._results:
            self.table.setCurrentCell(0, 0)
            motion_fx.reveal_rows(self.table)
        self.status.setText(tr('{0} نتيجة.', len(self._results)) if self._results else tr('لا نتائج.'))

    def _picked(self):
        row = self.table.currentRow()
        return self._results[row][0] if 0 <= row < len(self._results) else None

    def _on_move(self) -> None:
        sess = self._picked()
        if sess is not None:
            self.accept()
            self._win._on_open_relay(session_cli=sess.cli_session_id)

    def _on_open_account(self) -> None:
        sess = self._picked()
        if sess is not None:
            self.accept()
            self._win._on_focus_or_launch(sess.source_key)

    def reject(self) -> None:
        self._cancel = True
        super().reject()

    def accept(self) -> None:
        self._cancel = True
        super().accept()


# --- PIN ------------------------------------------------------------------------- #
class PinDialog(motion_fx.FxDialog, QDialog):
    def __init__(self, title: str, prompt: str, *, confirm: bool, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setLayoutDirection(i18n.qt_direction())
        self.setMinimumWidth(360)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)
        art = QLabel()
        pix = studio_widgets.load_asset_pixmap("vault_shield.png", 56)
        if pix is not None:
            art.setPixmap(pix)
        art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(art)
        lay.addWidget(_title(prompt, 14))
        validator = QRegularExpressionValidator(QRegularExpression(r"\d{0,8}"))
        self.first = QLineEdit()
        self.second = QLineEdit()
        for edit in (self.first, self.second):
            edit.setEchoMode(QLineEdit.EchoMode.Password)
            edit.setValidator(validator)
            edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
            edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            lay.addWidget(edit)
        self.second.setPlaceholderText(tr('أعد كتابة الرمز'))
        self.second.setVisible(confirm)
        self.error = QLabel()
        self.error.setStyleSheet(f"color:{DANGER}; font-size:12px;")
        self.error.hide()
        lay.addWidget(self.error)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = _button(tr('إلغاء'))
        cancel.clicked.connect(self.reject)
        ok = _button(tr('تأكيد'), primary=True)
        ok.setDefault(True)
        ok.clicked.connect(self._check)
        row.addWidget(cancel)
        row.addWidget(ok)
        lay.addLayout(row)
        self._confirm = confirm
        self.first.setFocus()

    def _fail(self, text: str) -> None:
        self.error.setText(text)
        motion_fx.fade_in(self.error)
        motion_fx.shake(self)
        self.first.clear()
        self.second.clear()
        self.first.setFocus()

    def _check(self) -> None:
        pin = self.first.text()
        if self._confirm:
            if not feats.valid_pin(pin):
                self._fail(tr('الرمز من 4 إلى 8 أرقام.'))
            elif pin != self.second.text():
                self._fail(tr('الرمزان غير متطابقين.'))
            else:
                feats.set_pin(pin)
                self.accept()
        elif feats.check_pin(pin):
            self.accept()
        else:
            self._fail(tr('رمز غير صحيح.'))

    @classmethod
    def choose(cls, parent=None) -> bool:
        return cls(tr('قفل برمز PIN'), tr('اختر رمزاً من 4 إلى 8 أرقام'), confirm=True, parent=parent).exec() == QDialog.DialogCode.Accepted

    @classmethod
    def unlock(cls, parent=None) -> bool:
        if not feats.pin_enabled():
            return True
        return cls(studio_core.APP_NAME, tr('أدخل رمز PIN'), confirm=False, parent=parent).exec() == QDialog.DialogCode.Accepted


# --- welcome guide ------------------------------------------------------------------ #
class _GuideArt(QWidget):
    """One picture of the welcome guide (assets/guide/<name>.png), fitted into a fixed slot.

    The PNGs are glow on transparency, so they sit on the glass. A picture that shows movement is
    drawn for one reading direction (``drawn_for`` "rtl" or "ltr") and flipped for the other, so
    the movement always follows the text. The file is read when its page is first painted and
    only the scaled copy is kept (the full one would hold ~1.4 MB per picture). A missing file
    hides the slot instead of leaving a hole."""

    def __init__(self, name: str, height: int, *, drawn_for: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self._path = studio_widgets.ASSETS_DIR / "guide" / f"{name}.png"
        self._flip = bool(drawn_for) and (drawn_for == "rtl") != i18n.is_rtl()
        self._pix: QPixmap | None = None
        self.setFixedHeight(height)
        if not self._path.is_file():
            self.hide()

    def picture(self, size) -> QPixmap:
        """The picture fitted into ``size`` device pixels (null if the file is missing or broken)."""
        src = QPixmap(str(self._path))
        if src.isNull():
            return src
        pix = src.scaled(size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        return pix.transformed(QTransform().scale(-1, 1)) if self._flip else pix

    def paintEvent(self, _event) -> None:  # noqa: N802
        dpr = self.devicePixelRatioF()
        want = self.size() * dpr
        if self._pix is None or (self._pix.width() < want.width() - 1 and self._pix.height() < want.height() - 1):
            self._pix = self.picture(want)
            self._pix.setDevicePixelRatio(dpr)
        if self._pix.isNull():
            return
        w, h = self._pix.width() / dpr, self._pix.height() / dpr
        p = QPainter(self)
        p.drawPixmap(int((self.width() - w) / 2), int((self.height() - h) / 2), self._pix)
        p.end()


def _body(text: str, colour: str = "#C7BDB0") -> QLabel:
    """Guide text: 13 px with room between the lines, so a paragraph reads at a glance."""
    lbl = QLabel(f'<div style="line-height:145%;">{html.escape(text)}</div>')
    lbl.setTextFormat(Qt.TextFormat.RichText)
    lbl.setWordWrap(True)
    lbl.setStyleSheet(f"color:{colour}; font-size:13px;")
    return lbl


class WelcomeGuide(motion_fx.FxDialog, QDialog):
    """Four short steps on first run: what the app does, add accounts, read the limits and move,
    choose the automation. Every step can be skipped; skipping counts as seen."""

    PAGES = 4

    def __init__(self, win, parent: QWidget | None = None):
        super().__init__(parent or win)
        import updates

        self._win = win
        self.setWindowTitle(studio_core.APP_NAME)
        # fits a 1366x768 laptop at 125% (about 576 px of free height): smaller pictures there
        screen = self.screen() or QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else None
        roomy = avail is None or avail.height() >= 660
        art_h, auto_h = (200, 150) if roomy else (160, 120)
        self.setMinimumSize(600, 500)
        if avail is not None:
            self.resize(min(660, avail.width() - 40), min(580, avail.height() - 40))
        self.setLayoutDirection(i18n.qt_direction())
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 18, 26, 16)
        self.pages = QStackedWidget()
        lay.addWidget(self.pages, 1)
        start = Qt.AlignmentFlag.AlignLeft          # Qt mirrors it to the right in RTL

        def page() -> QVBoxLayout:
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(10)
            self.pages.addWidget(w)
            return v

        # 1 · welcome
        v = page()
        v.addStretch(1)
        art = QLabel()
        pix = studio_widgets.load_asset_pixmap("studio_emblem.png", 104)
        if pix is not None:
            art.setPixmap(pix)
        art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(art)
        v.addSpacing(4)
        head = _title(tr('أهلاً بك في Cladx Switcher'), 21)
        head.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(head)
        intro = _body(tr('شغّل كل حسابات Claude Desktop معاً: Pro وMax وTeam وغيرها، كل حساب في نافذة معزولة. ترى رصيد كل حساب، وتنتقل للأنسب بضغطة، وإذا امتلأ حساب تكمل جلستك في غيره من حيث وقفت.'))
        intro.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(intro)
        v.addSpacing(8)
        lang_row = QHBoxLayout()
        lang_row.addStretch(1)
        lang_row.addWidget(QLabel(tr('اللغة')))
        self.lang = studio_widgets.language_combo()
        self.lang.setMinimumWidth(200)
        self.lang.currentIndexChanged.connect(self._on_language)
        lang_row.addWidget(self.lang)
        lang_row.addStretch(1)
        v.addLayout(lang_row)
        v.addStretch(2)

        # 2 · accounts
        v = page()
        v.addWidget(_GuideArt("accounts", art_h))
        v.addWidget(_title(tr('أضف حساباتك'), 18))
        v.addWidget(_body(tr('حسابك الحالي هو «الرئيسي» ويبقى محمياً. أضف كل حساب آخر مرة واحدة، وسجّل دخوله في نافذته. لا خروج، ولا تعارض، ولا مشاركة لبيانات الدخول بين الحسابات.')))
        add = _button(tr('إضافة حساب'), primary=True)
        add.clicked.connect(lambda: getattr(self._win, "_on_add_account", lambda: None)())
        v.addWidget(add, 0, start)
        v.addWidget(_muted(tr('بعد إضافة الحسابات، «مزامنة الإعداد» في قائمة الأدوات تنسخ خوادم MCP والإضافات إليها.')))
        v.addStretch(1)

        # 3 · limits and moving a session
        v = page()
        v.addWidget(_GuideArt("relay", art_h, drawn_for="rtl"))
        v.addWidget(_title(tr('اعرف متى ينفد الحد، وانتقل قبله'), 18))
        v.addWidget(_body(tr('في بطاقة كل حساب حلقتان: حد الـ 5 ساعات والحد الأسبوعي. الأخضر يعني أن المتبقي كثير، والبرتقالي أنه يقل، والأحمر أن الحد قارب على الامتلاء.')))
        v.addWidget(_body(tr('الشريط أعلى النافذة يرشّح دائماً الحساب صاحب أكبر رصيد، و«الانتقال إلى…» يفتح نافذته. وإذا توقفت جلسة Claude Code عند الحد، ينقلها التطبيق إلى حساب فيه رصيد لتكمل من حيث وقفت.')))
        v.addStretch(1)

        # 4 · automation
        v = page()
        v.addWidget(_GuideArt("auto", auto_h, drawn_for="ltr"))
        v.addWidget(_title(tr('اختر مستوى الأتمتة'), 18))
        v.addWidget(_body(tr('عند توقف جلسة عند الحد'), SOFT))
        self.autopilot = QComboBox()
        for label, data in ((tr('اسألني بنافذة صغيرة'), "ask"), (tr('انقلها تلقائياً بعد عدّ تنازلي'), "auto"),
                            (tr('لا تفعل شيئاً'), "off")):
            self.autopilot.addItem(label, data)
        self.autopilot.setCurrentIndex(max(0, self.autopilot.findData(feats.autopilot_mode())))
        v.addWidget(self.autopilot)
        v.addSpacing(4)
        self.hotkeys = QCheckBox(tr('اختصارات من أي مكان (Ctrl+Alt+1…9، و0 للأنسب، وR لنقل جلستك الحالية)'))
        self.hotkeys.setChecked(bool(studio_core.get_studio_pref("global_hotkeys", True)))
        v.addWidget(self.hotkeys)
        self.autostart = QCheckBox(tr('التشغيل مع Windows (في الخلفية بجانب الساعة)'))
        self.autostart.setChecked(updates.autostart_enabled())
        v.addWidget(self.autostart)
        v.addStretch(1)

        nav = QHBoxLayout()
        nav.setSpacing(8)
        self.dots = motion_fx.PageDots(self.PAGES, CHAMPAGNE)
        nav.addWidget(self.dots, 0, Qt.AlignmentFlag.AlignVCenter)
        nav.addStretch(1)
        self.skip = _button(tr('تخطي'))
        self.skip.setObjectName("GhostBtn")
        self.skip.setToolTip(tr('يمكنك فتحه لاحقاً من «دليل البداية» في قائمة الأدوات'))
        self.skip.clicked.connect(self.reject)
        self.back = _button(tr('رجوع'))
        self.back.clicked.connect(lambda: self._go(-1))
        self.next = _button(tr('التالي'), primary=True)
        self.next.clicked.connect(lambda: self._go(1))
        self.next.setDefault(True)
        nav.addWidget(self.skip)
        nav.addWidget(self.back)
        nav.addWidget(self.next)
        lay.addLayout(nav)
        self._go(0)

    def _go(self, step: int) -> None:
        idx = self.pages.currentIndex() + step
        if idx >= self.pages.count():
            self._finish()
            return
        idx = max(0, idx)
        before = self.pages.currentIndex()
        self.pages.setCurrentIndex(idx)
        if idx != before:
            motion_fx.slide_in(self.pages.currentWidget(), forward=idx > before, distance=40)
        last = idx == self.pages.count() - 1
        self.back.setVisible(idx > 0)
        self.skip.setVisible(not last)
        self.next.setText(tr('ابدأ') if last else tr('التالي'))
        self.dots.set_current(idx)
        self.next.setFocus()

    def _on_language(self, _i: int) -> None:
        code = self.lang.currentData()
        if code and code != i18n.current() and hasattr(self._win, "apply_language"):
            self._win.apply_language(code)
            self.done(2)                 # reopened by the caller in the new language

    def _finish(self) -> None:
        import updates

        studio_core.set_studio_pref("autopilot", self.autopilot.currentData())
        studio_core.set_studio_pref("global_hotkeys", self.hotkeys.isChecked())
        if self.autostart.isChecked() != updates.autostart_enabled():
            try:
                updates.set_autostart(self.autostart.isChecked())
            except OSError:
                pass
        studio_core.set_studio_pref("onboarded", True)
        apply = getattr(self._win, "apply_global_hotkeys", None)
        if callable(apply):
            apply()
        self.accept()

    def reject(self) -> None:
        studio_core.set_studio_pref("onboarded", True)
        super().reject()
