"""Precision custom Qt widgets & micro-animations for Cladx Switcher."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QEasingCurve, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QComboBox, QLabel, QVBoxLayout, QWidget

import paths
import usage
import i18n
from i18n import tr

ASSETS_DIR = paths.RESOURCES / "assets"

TOKENS = {
    # Obsidian Ember
    "bg_canvas": "#0B090B",      # obsidian base (same as qml/Studio/Theme.qml)
    "bg_surface": "#141113",
    "bg_surface_hover": "#1A1618",
    "bg_elevated": "#1E1A1B",    # smoked glass
    "bg_inset": "#0C0A0C",
    "accent": "#E07A5F",         # terracotta ember (action)
    "accent_hover": "#F09A80",
    "gold": "#D8B98A",           # champagne gold (identity / healthy headroom)
    "ivory": "#F4E6D2",
    "text_primary": "#F4ECE1",
    "text_secondary": "#B5AA9C",
    "text_muted": "#8A8074",
    "ok": "#D8B98A",
    "warn": "#E07A5F",
    "danger": "#E5484D",
}


class LanguageCombo(QComboBox):
    """The UI-language picker, each language named in its own script.

    Showing 日本語 / 中文 / 한국어 / Русский makes Qt load the whole fallback font chain (about
    26 MB, never given back), because the brand font has none of those letters. So the box
    starts with the current language only and fills the list when the user opens it (or steps
    through it with the keyboard or the wheel)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(14)
        code = i18n.current() if i18n.current() in i18n.LANG_NAMES else i18n.LANGS[0]
        self.addItem(i18n.LANG_NAMES[code], code)
        self._filled = False

    def fill(self) -> None:
        if self._filled:
            return
        self._filled = True
        current = self.currentData()
        blocked = self.blockSignals(True)
        self.clear()
        for code in i18n.LANGS:
            self.addItem(i18n.LANG_NAMES[code], code)
        self.setCurrentIndex(max(0, self.findData(current)))
        self.blockSignals(blocked)

    def showPopup(self) -> None:  # noqa: N802
        self.fill()
        super().showPopup()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        self.fill()
        super().keyPressEvent(event)

    def wheelEvent(self, event) -> None:  # noqa: N802
        self.fill()
        super().wheelEvent(event)


def language_combo(parent: QWidget | None = None) -> LanguageCombo:
    return LanguageCombo(parent)


@lru_cache(maxsize=32)
def load_asset_pixmap(filename: str, size: int) -> QPixmap | None:
    """Load an image asset at 2x HiDPI with smooth scaling, or None if missing.

    Cached: the source PNGs are large (~1250 px, ~6 MB decoded), and the floating
    bar / dialogs used to decode them again on every refresh."""
    path = ASSETS_DIR / filename
    if not path.is_file():
        return None
    src = QPixmap(str(path))
    if src.isNull():
        return None
    dpr = 2
    scaled = src.scaled(
        size * dpr,
        size * dpr,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    scaled.setDevicePixelRatio(float(dpr))
    return scaled


def build_studio_app_icon(fallback_color: str = TOKENS["accent"]) -> QIcon:
    """Use the Codex-generated studio emblem if present, else a clean vector badge."""
    emblem = ASSETS_DIR / "studio_emblem.png"
    if emblem.is_file():
        src = QPixmap(str(emblem))
        if not src.isNull():
            icon = QIcon()
            for sz in (16, 20, 24, 32, 40, 48, 64, 128, 256):
                icon.addPixmap(
                    src.scaled(
                        sz,
                        sz,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
            return icon

    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setBrush(QColor(fallback_color))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(4, 4, 56, 56, 15, 15)
    painter.setPen(QColor("#FFFFFF"))
    font = painter.font()
    font.setBold(True)
    font.setPixelSize(34)
    painter.setFont(font)
    painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, "C")
    painter.end()
    return QIcon(pix)


class AnimatedEmblemWidget(QWidget):
    """Header studio mark rendered from assets with a crisp specular light sweep."""

    def __init__(self, asset_name: str = "studio_emblem.png", size: int = 44, parent: QWidget | None = None):
        super().__init__(parent)
        self._size = size
        self._asset_name = asset_name
        self._pix = load_asset_pixmap(asset_name, size)
        self._sheen_pos = -0.6
        self.setFixedSize(size + 8, size + 8)

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(750)
        self._anim.setStartValue(-0.5)
        self._anim.setEndValue(1.5)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_step)

    def _on_step(self, val: object) -> None:
        self._sheen_pos = float(val)
        self.update()

    def trigger_sheen(self) -> None:
        self._anim.stop()
        self._anim.start()

    def enterEvent(self, event) -> None:
        self.trigger_sheen()
        super().enterEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = QRectF(4.0, 4.0, float(self._size), float(self._size))
        cx, cy = rect.center().x(), rect.center().y()

        glow = QRadialGradient(cx, cy, self._size * 0.7)
        glow.setColorAt(0.0, QColor(224, 122, 95, 70))
        glow.setColorAt(1.0, QColor(224, 122, 95, 0))
        painter.fillRect(self.rect(), glow)

        clip = QPainterPath()
        clip.addRoundedRect(rect, self._size * 0.24, self._size * 0.24)
        painter.setClipPath(clip)

        if self._pix is not None:
            painter.drawPixmap(rect.topLeft(), self._pix)
        else:
            painter.fillRect(rect, QColor(TOKENS["accent"]))
            painter.setPen(QColor("#FFFFFF"))
            font = painter.font()
            font.setBold(True)
            font.setPixelSize(int(self._size * 0.56))
            painter.setFont(font)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "C")

        # Subtle specular diagonal sheen during hover/startup trigger
        if -0.45 < self._sheen_pos < 1.45:
            x0 = rect.left() + self._sheen_pos * rect.width()
            grad = QLinearGradient(x0 - 16, rect.top(), x0 + 16, rect.bottom())
            grad.setColorAt(0.0, QColor(255, 255, 255, 0))
            grad.setColorAt(0.5, QColor(255, 255, 255, 75))
            grad.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.fillRect(rect, grad)

        painter.setClipping(False)
        painter.setPen(QPen(QColor(216, 185, 138, 70), 1.0))
        painter.drawRoundedRect(rect, self._size * 0.24, self._size * 0.24)


class StatusPulseDot(QWidget):
    """Profile dot: a soft static halo when running, a hollow ring when closed.

    Was a 45 ms animation timer per card; static keeps the studio idle at ~0% CPU."""

    def __init__(self, color_hex: str, running: bool, parent: QWidget | None = None):
        super().__init__(parent)
        self._color = QColor(color_hex)
        self._running = running
        self.setFixedSize(22, 22)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        if self._running:
            halo = QRadialGradient(cx, cy, 10.0)
            c0 = QColor(self._color)
            c0.setAlpha(110)
            c1 = QColor(self._color)
            c1.setAlpha(0)
            halo.setColorAt(0.35, c0)
            halo.setColorAt(1.0, c1)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(QRectF(cx - 10, cy - 10, 20, 20))
            painter.setBrush(self._color)
            painter.drawEllipse(QRectF(cx - 4.8, cy - 4.8, 9.6, 9.6))
        else:
            ring = QColor(self._color)
            ring.setAlpha(150)
            painter.setBrush(QColor(TOKENS["bg_inset"]))
            painter.setPen(QPen(ring, 2.0))
            painter.drawEllipse(QRectF(cx - 4.5, cy - 4.5, 9.0, 9.0))


def quota_semantic_color(pct: float) -> str:
    if pct >= 90:
        return TOKENS["danger"]
    if pct >= 70:
        return TOKENS["warn"]
    return TOKENS["ok"]


def humanize_reset_ar(reset_iso: str) -> str:
    """usage.humanize_reset ('in 1d 4h 27m') in Arabic: 'بعد 1ي 4س 27د'."""
    raw = usage.humanize_reset(reset_iso) if reset_iso else "—"
    if i18n.current() != "ar":          # every other language reads the English form
        return raw
    if raw == "now":
        return "الآن"
    if not raw.startswith("in "):
        return raw
    parts = []
    for tok in raw[3:].split():
        num, unit = tok[:-1], tok[-1:]
        parts.append(num + " " + {"d": "ي", "h": "س", "m": "د", "s": "ث"}.get(unit, unit))
    return "بعد " + "  ".join(parts)


class QuotaArcWidget(QWidget):
    """One quota window as a ring: label + percent inside, time-to-reset underneath."""

    def __init__(
        self,
        label: str,
        pct: float,
        reset_iso: str,
        *,
        start_pct: float = 0.0,
        animate: bool = True,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._target_pct = max(0.0, min(100.0, float(pct)))
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        title = tr('5 ساعات') if label == "5h" else (tr('أسبوعي') if label == "7d" else label)
        self.setToolTip(
            tr('{0}: مستخدم {1:.0f}% • يتجدد {2}', tr('حد الـ 5 ساعات') if label == '5h' else tr('الحد الأسبوعي'), self._target_pct, humanize_reset_ar(reset_iso))
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(4)
        self._dial = _ArcDial(QColor(quota_semantic_color(self._target_pct)), title, parent=self)
        layout.addWidget(self._dial, 0, Qt.AlignmentFlag.AlignHCenter)
        reset_lbl = QLabel(tr('يتجدد {0}', humanize_reset_ar(reset_iso)) if reset_iso else " ")
        reset_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        reset_lbl.setStyleSheet(f"font-size:11px; color:{TOKENS['text_muted']};")
        layout.addWidget(reset_lbl)

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(420)
        self._anim.setStartValue(max(0.0, min(100.0, float(start_pct))))
        self._anim.setEndValue(self._target_pct)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._dial.set_pct)
        if animate and abs(self._target_pct - start_pct) >= 0.5:
            self._dial.set_pct(start_pct)
            self._anim.start()
        else:
            self._dial.set_pct(self._target_pct)

    def stop_animation(self) -> None:
        self._anim.stop()


class _ArcDial(QWidget):
    SIZE = 96

    def __init__(self, arc_color: QColor, title: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._pct = 0.0
        self._color = arc_color
        self._title = title
        self.setFixedSize(self.SIZE, self.SIZE)

    def set_pct(self, value: object) -> None:
        self._pct = max(0.0, min(100.0, float(value)))
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = 7.0
        rect = QRectF(w / 2 + 2, w / 2 + 2, self.SIZE - w - 4, self.SIZE - w - 4)

        track = QPen(QColor(244, 230, 210, 20), w)
        track.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(track)
        painter.drawArc(rect, 0, 360 * 16)

        if self._pct > 0.5:
            # soft under-glow, then the arc itself
            glow_c = QColor(self._color)
            glow_c.setAlpha(45)
            glow = QPen(glow_c, w + 5)
            glow.setCapStyle(Qt.PenCapStyle.RoundCap)
            span = -int(round((self._pct / 100.0) * 360 * 16))
            painter.setPen(glow)
            painter.drawArc(rect, 90 * 16, span)
            val = QPen(self._color, w)
            val.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(val)
            painter.drawArc(rect, 90 * 16, span)

        inner = QRectF(0, 0, self.SIZE, self.SIZE)
        font = QFont(painter.font())
        font.setPixelSize(11)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor(TOKENS["text_secondary"]))
        painter.drawText(inner.adjusted(0, 24, 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, self._title)
        font.setPixelSize(22)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(TOKENS["text_primary"]))
        painter.drawText(inner.adjusted(0, 8, 0, 0), Qt.AlignmentFlag.AlignCenter, f"{self._pct:.0f}%")
