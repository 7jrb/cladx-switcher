# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Settings and usage-history windows (same Obsidian Ember look as the other studio dialogs)."""
from __future__ import annotations

import math
import os
import time
from datetime import date
from pathlib import Path

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

import i18n
import motion_fx
import glass
import studio_core
import usage_history
from i18n import tr

# Each refresh asks the server once per open account. 3 minutes was dropped: a saved 3 reads as the new
# default. Fewer, steadier requests are less like the round-the-clock polling bot detection looks for.
USAGE_INTERVALS_MIN = (5, 10, 15, 30)
DEFAULT_USAGE_INTERVAL_MIN = 10
USAGE_HIDDEN_MIN = 20              # in the tray or minimized, with the floating bar hidden

INK, MUTED, FAINT = "#F6EEDF", "#A39A8F", "#7A7168"
EMBER, EMBER_HOT, CHAMPAGNE = "#E97851", "#F09A80", "#D8B98A"

GITHUB_URL = "https://github.com/7jrb/cladx-switcher"
DISCORD_NAME = "@7jrb"
DISCORD_URL = "https://discord.com/users/160827069205446658"


def usage_interval_min() -> int:
    value = studio_core.get_studio_pref("usage_interval_min", DEFAULT_USAGE_INTERVAL_MIN)
    return value if value in USAGE_INTERVALS_MIN else DEFAULT_USAGE_INTERVAL_MIN


def notifications_enabled() -> bool:
    return bool(studio_core.get_studio_pref("notifications", True))


def session_done_enabled() -> bool:
    return bool(studio_core.get_studio_pref("session_done_notice", True))


def _open_windows_notifications() -> None:
    """Windows' own notification list, where Claude's duplicate "finished" notice can be turned off."""
    try:
        os.startfile("ms-settings:notifications")
    except OSError:
        pass


def hotkeys_enabled() -> bool:
    return bool(studio_core.get_studio_pref("global_hotkeys", True))


def hotkey_modifier() -> str:
    import global_hotkeys

    value = studio_core.get_studio_pref("hotkey_modifier", global_hotkeys.DEFAULT_MODIFIER)
    return value if value in global_hotkeys.MODIFIERS else global_hotkeys.DEFAULT_MODIFIER


def _section(title: str, icon: str = "", tip: str = "") -> QWidget:
    """A section heading; with `icon`, its glass heading icon in front. `tip` holds the
    explanation that used to sit under it as a paragraph: the heading says enough at a glance."""
    style = f"color:{CHAMPAGNE}; font-size:{13 if icon else 12}px; font-weight:700; background:transparent;"
    if icon:
        import glass

        row = glass.heading(title, icon, style, size=22)
        row.setContentsMargins(0, 8, 0, 0)
        row.setToolTip(tip)
        return row
    lbl = QLabel(title)
    lbl.setStyleSheet(style + " padding-top:6px;")
    lbl.setToolTip(tip)
    return lbl


def _muted(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    lbl.setStyleSheet(f"color:{MUTED}; font-size:12px;")
    return lbl


class SettingsDialog(motion_fx.FxDialog, QDialog):
    """Every preference in one place, in tabs. Changes apply at once; there is nothing to save."""
    GLASS_ICON = "settings"

    def __init__(self, win, parent: QWidget | None = None, *, about: bool = False, open_page: str = ""):
        super().__init__(parent or win)
        import studio_features as feats

        self._win = win
        self.setWindowTitle(tr('الإعدادات'))
        self.setMinimumSize(600, 520)
        self.setLayoutDirection(i18n.qt_direction())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("SettingsTabs")
        self.tabs.setUsesScrollButtons(False)      # long labels (German, Russian) widen the window instead
        self._tab_fx = motion_fx.TabSlider(self.tabs)
        layout.addWidget(self.tabs, 1)

        # --- general --- #
        grid, page = self._page(tr('عام'), "general")
        row = 0
        grid.addWidget(QLabel(tr('اللغة')), row, 0)
        from studio_widgets import language_combo

        self.lang = language_combo()
        self.lang.currentIndexChanged.connect(self._on_language)
        grid.addWidget(self.lang, row, 1); row += 1

        import glass

        grid.addWidget(_section(tr('النوافذ وشريط المهام'), "open_window"), row, 0, 1, 2); row += 1
        self.auto_min = glass.SwitchCheck(tr('تصغير النوافذ الأخرى تلقائياً'))
        self.auto_min.setToolTip(tr('عند الانتقال إلى حساب، تُصغَّر نوافذ الحسابات الأخرى.'))
        self.auto_min.setChecked(bool(studio_core.get_studio_pref("auto_minimize_others", True)))
        self.auto_min.toggled.connect(self._on_auto_min)
        grid.addWidget(self.auto_min, row, 0, 1, 2); row += 1
        self.taskbar_badges = self._pref_check(
            tr('اختصار اسم الحساب على أيقونته في شريط المهام'), studio_core.TASKBAR_BADGE_PREF, False,
            after=lambda: getattr(self._win, "refresh_taskbar_icons", lambda: None)(),
            tip=tr('حرفان من اسم كل حساب على أيقونته (مثل WT لـ Work Team)، فتعرف كل نافذة من شريط المهام. يتغيّران مع اسم الحساب.'))
        grid.addWidget(self.taskbar_badges, row, 0, 1, 2); row += 1
        import window_badges

        self.name_tags = self._pref_check(
            tr('شارة باسم الحساب ولونه أعلى نافذته'), window_badges.PREF, False,
            after=lambda: getattr(self._win, "set_window_badges", lambda: None)(),
            tip=tr('شارة صغيرة بلون الحساب واسمه أعلى كل نافذة، فلا تخلط بين النوافذ المفتوحة.'))
        grid.addWidget(self.name_tags, row, 0, 1, 2); row += 1
        self.move_button = self._pref_check(
            tr('زر «نقل» على نافذة Claude لكل حساب'), window_badges.MOVE_PREF, True,
            after=lambda: getattr(self._win, "set_window_badges", lambda: None)(),
            tip=tr('ضغطة عليه تعرض الحسابات الأخرى باستهلاك الـ 5 ساعات والأسبوعي، '
                   'وتختار واحداً فتنتقل الجلسة كاملة كما هي وتكمل عليها هناك.'))
        grid.addWidget(self.move_button, row, 0, 1, 2); row += 1
        import window_titles

        self.title_names = self._pref_check(
            tr('اسم الحساب في شريط المهام وAlt+Tab بدل «Claude»'), window_titles.PREF, True,
            after=lambda: getattr(self._win, "set_window_titles", lambda: None)(),
            tip=tr('شريط المهام وAlt+Tab ومُبدِّل النوافذ تعرض اسم الحساب بدل «Claude» المكرر. '
                   'يرجع عنوان Claude إن أطفأته أو أغلقت البرنامج.'))
        grid.addWidget(self.title_names, row, 0, 1, 2); row += 1

        import updates

        grid.addWidget(_section(tr('التشغيل والمظهر'), "general"), row, 0, 1, 2); row += 1
        self.autostart = glass.SwitchCheck(tr('التشغيل مع Windows (في الخلفية بجانب الساعة)'))
        self.autostart.setChecked(updates.autostart_enabled())
        self.autostart.toggled.connect(self._on_autostart)
        grid.addWidget(self.autostart, row, 0, 1, 2); row += 1
        self.close_tray = self._pref_check(tr('زر الإغلاق يُبقي البرنامج بجانب الساعة بدل الخروج'), "close_to_tray", True)
        grid.addWidget(self.close_tray, row, 0, 1, 2); row += 1
        import motion

        self.motion = self._pref_check(tr('حركة الواجهة والتأثيرات'), motion.PREF, True, after=self._on_motion)
        if not motion.windows_allows_motion():
            self.motion.setEnabled(False)
            self.motion.setToolTip(tr('مطفأة لأن «تأثيرات الحركة» مطفأة في إعدادات Windows.'))
        grid.addWidget(self.motion, row, 0, 1, 2); row += 1
        self.use_first = self._pref_check(
            tr('ترتيب ذكي: ما سيضيع أولاً في الأعلى'), feats.ORDER_PREF, True,
            after=lambda: getattr(self._win, "_snapshots", None) and getattr(self._win, "_render_cards", lambda: None)(),
            tip=tr('أولاً حساب ينتهي اشتراكه خلال أسبوع وفيه رصيد كبير، ثم حساب يتجدد أسبوعيّه خلال يومين '
                   'وفيه رصيد غير مستخدم، ثم البقية حسب أقرب تجديد. حساب قارب على الانتهاء وباقيه ضئيل '
                   '(أقل من 10%) لا يأخذ أولوية. اختصارات Ctrl+Alt+1…9 تبقى على الترتيب الثابت.'))
        grid.addWidget(self.use_first, row, 0, 1, 2); row += 1
        grid.addWidget(QLabel(tr('الحسابات المنتهية والمجانية')), row, 0)
        self.inactive = QComboBox()
        for label, data in ((tr('أسفل القائمة، باهتة'), "bottom"), (tr('مخفية'), "hidden"),
                            (tr('مثل أي حساب'), "normal")):
            self.inactive.addItem(label, data)
        self.inactive.setCurrentIndex(max(0, self.inactive.findData(feats.inactive_mode())))
        self.inactive.currentIndexChanged.connect(self._on_inactive_mode)
        self.inactive.setToolTip(tr('حساب انتهى اشتراكه أو تجربته، أو خطته مجانية (بلا Claude Code). '
                                    'لا يُرشَّح «الأنسب الآن» ولا ينقل إليه الطيار الآلي في كل الحالات. '
                                    'يتغيّر مكان بطاقته فقط: جلساته وتوكنزه وسجل استهلاكه تبقى كما هي.'))
        grid.addWidget(self.inactive, row, 1); row += 1
        grid.addWidget(_section(tr('التحديثات والتقارير'), "bell"), row, 0, 1, 2); row += 1
        if updates.UPDATE_REPO:
            self.check_updates = self._pref_check(tr('التحقق من وجود إصدار جديد مرة يومياً'), "check_updates", True)
            grid.addWidget(self.check_updates, row, 0, 1, 2); row += 1
            check_now = QPushButton(tr('التحقق من التحديث الآن'))
            check_now.setCursor(Qt.CursorShape.PointingHandCursor)
            check_now.clicked.connect(lambda: getattr(self._win, "check_for_update_now", lambda: None)())
            grid.addWidget(check_now, row, 0, 1, 1); row += 1
        import auto_report

        self.auto_reports = self._pref_check(
            tr('أرسل تقارير الأعطال للمطوّر تلقائياً'), auto_report.PREF, False,
            tip=tr('عند خطأ أو إغلاق مفاجئ: إصدار البرنامج وويندوز وClaude، ونص الخطأ ومكانه في الكود. '
                   'لا بريد ولا أسماء حسابات ولا محادثات ولا توكنز. ثمانية تقارير في اليوم على الأكثر.'))
        grid.addWidget(self.auto_reports, row, 0, 1, 2); row += 1
        guide = QPushButton(tr('عرض دليل البداية'))
        guide.setCursor(Qt.CursorShape.PointingHandCursor)
        guide.clicked.connect(self._on_guide)
        grid.addWidget(guide, row, 0, 1, 1); row += 1
        grid.setRowStretch(row, 1)

        # --- usage --- #
        grid, page = self._page(tr('الاستهلاك'), "usage")
        row = 0
        grid.addWidget(QLabel(tr('التحديث التلقائي')), row, 0)
        self.interval = QComboBox()
        for minutes in USAGE_INTERVALS_MIN:
            label = tr('كل {0} دقائق', minutes) if minutes <= 10 else tr('كل {0} دقيقة', minutes)
            self.interval.addItem(label, minutes)
        self.interval.setCurrentIndex(USAGE_INTERVALS_MIN.index(usage_interval_min()))
        self.interval.currentIndexChanged.connect(self._on_interval)
        grid.addWidget(self.interval, row, 1); row += 1
        self.interval.setToolTip(tr('يبطؤ تلقائياً إلى كل {0} دقيقة والبرنامج في الخلفية، والحسابات المغلقة كل {1} دقيقة.',
                                    USAGE_HIDDEN_MIN, int(studio_core.CLOSED_ACCOUNT_REUSE_SECONDS // 60)))
        self.notifications = self._pref_check(tr('إشعارات الحد: قرب الحد، وتوقف جلسة، وعودة الرصيد'), "notifications", True)
        grid.addWidget(self.notifications, row, 0, 1, 2); row += 1
        import claude_notices

        done_tip = tr('باسم الحساب وأيقونته، وضغطة عليه تفتح الجلسة نفسها في حسابها.')

        def sync_notices() -> None:
            getattr(self._win, "sync_claude_notices", lambda: None)()

        self.session_done = self._pref_check(tr('أشعرني حين تنتهي جلسة Code من ردّها أو تنتظرني'), "session_done_notice", True,
                                             after=sync_notices, tip=done_tip)
        grid.addWidget(self.session_done, row, 0, 1, 2); row += 1
        self.mute_claude = self._pref_check(
            tr('أطفئ إشعار Claude المكرر («Claude» بلا اسم حساب)'), claude_notices.PREF, True,
            after=sync_notices,
            tip=tr('نفس مفتاح Windows: الإعدادات، ثم الإشعارات، ثم Claude. يعمل والإشعار أعلاه مشتغل، '
                   'ويرجع كما كان إن أطفأت أحدهما أو أغلقت البرنامج.'))
        grid.addWidget(self.mute_claude, row, 0, 1, 2); row += 1
        windows_notices = QPushButton(tr('إعدادات الإشعارات في Windows'))
        windows_notices.setCursor(Qt.CursorShape.PointingHandCursor)
        windows_notices.setToolTip(tr('قائمة Windows نفسها، لو أردت ضبط إشعارات أي برنامج بيدك.'))
        windows_notices.clicked.connect(_open_windows_notifications)
        grid.addWidget(windows_notices, row, 0, 1, 1); row += 1
        grid.addWidget(QLabel(tr('نبّهني عند')), row, 0)
        self.alert = QComboBox()
        for pct in feats.ALERT_LEVELS:
            self.alert.addItem(f"{pct}%", pct)
        self.alert.setCurrentIndex(feats.ALERT_LEVELS.index(feats.alert_level()))
        self.alert.currentIndexChanged.connect(lambda _i: studio_core.set_studio_pref("alert_pct", int(self.alert.currentData())))
        grid.addWidget(self.alert, row, 1); row += 1
        self.login_reminder = self._pref_check(tr('ذكّرني قبل انتهاء تسجيل الدخول بثلاثة أيام'), "login_reminder", True)
        grid.addWidget(self.login_reminder, row, 0, 1, 2); row += 1
        self.sub_reminder = self._pref_check(tr('ذكّرني قبل انتهاء الاشتراك بثلاثة أيام'), "sub_reminder", True)
        grid.addWidget(self.sub_reminder, row, 0, 1, 2); row += 1
        self.weekly = self._pref_check(tr('ملخص أسبوعي كل يوم اثنين'), "weekly_report", True)
        grid.addWidget(self.weekly, row, 0, 1, 2); row += 1
        self.tray_ring = self._pref_check(tr('أيقونة الساعة تعرض رصيد الحساب الأنسب'), "tray_ring", True,
                                          after=lambda: getattr(self._win, "update_tray_ring", lambda: None)())
        grid.addWidget(self.tray_ring, row, 0, 1, 2); row += 1
        clear = QPushButton(tr('مسح سجل الاستهلاك'))
        clear.setCursor(Qt.CursorShape.PointingHandCursor)
        clear.clicked.connect(self._on_clear_history)
        grid.addWidget(clear, row, 0); row += 1
        grid.setRowStretch(row, 1)

        # --- relay & autopilot --- #
        grid, page = self._page(tr('النقل والطيار الآلي'), "relay")
        row = 0
        import studio_ui

        grid.addWidget(QLabel(tr('الطريقة الافتراضية')), row, 0)
        self.relay_mode = QComboBox()
        for label, data in studio_ui.relay_modes():
            self.relay_mode.addItem(label, data)
        self.relay_mode.setCurrentIndex(studio_ui.saved_relay_index())
        self.relay_mode.currentIndexChanged.connect(lambda i: studio_core.set_studio_pref("relay_mode", int(i)))
        self.relay_mode.setToolTip(tr('يسري على نافذة النقل والطيار الآلي وبطاقة الإشعار والسحب إلى بطاقة. '
                                      'الجلسة نفسها كاملة تنتظر حتى تنتهي الجلسة من ردّها إن كانت تعمل.'))
        grid.addWidget(self.relay_mode, row, 1); row += 1
        grid.addWidget(QLabel(tr('حجم الملخص')), row, 0)
        self.detail = QComboBox()
        for label, data in studio_ui.relay_details():
            self.detail.addItem(label, data)
        self.detail.setCurrentIndex(max(0, self.detail.findData(feats.relay_detail())))
        self.detail.currentIndexChanged.connect(lambda _i: studio_core.set_studio_pref("relay_detail", self.detail.currentData()))
        grid.addWidget(self.detail, row, 1); row += 1
        self.archive_old = self._pref_check(
            tr('أرشفة الجلسة القديمة بعد النقل'), studio_core.ARCHIVE_PREF, studio_core.archive_on_move(),
            tip=tr('تختفي القديمة من قائمة حسابها وتبقى في أرشيفه. يسري على نافذة النقل والطيار الآلي واختصار Ctrl+Alt+R.'))
        grid.addWidget(self.archive_old, row, 0, 1, 2); row += 1

        library_tip = tr('كل جلسة Code تظهر في كل الحسابات بلا توكنز: المحادثة نفسها محفوظة مرة واحدة على جهازك. '
                         'الحساب الرئيسي لا يُكتب فيه، والجلسة التي تحذفها أو تؤرشفها في حساب لا ترجع له.')
        grid.addWidget(_section(tr('مكتبة الجلسات المشتركة'), "library", library_tip), row, 0, 1, 2); row += 1
        import shared_sessions

        self.shared = self._pref_check(tr('اعرض كل جلسة في كل الحسابات'), shared_sessions.PREF, False,
                                       after=lambda: getattr(self._win, "sync_shared_sessions", lambda **_k: None)(now=True),
                                       tip=library_tip)
        grid.addWidget(self.shared, row, 0, 1, 2); row += 1

        grid.addWidget(_section(tr('الطيار الآلي'), "autopilot",
                                tr('حين تتوقف جلسة عند الحد، تُنقل إلى الحساب الأنسب (أو حساب مشروعها) وتُفتح لتكمل منها.')
                                + " " + tr('وقبل ذلك، حين يقترب حساب من حده وفيه جلسة تعمل، يعرض عليك نقلها قبل أن تتوقف.')),
                       row, 0, 1, 2); row += 1
        grid.addWidget(QLabel(tr('عند توقف جلسة')), row, 0)
        self.autopilot = QComboBox()
        for label, data in ((tr('لا تفعل شيئاً'), "off"), (tr('اسألني بنافذة صغيرة'), "ask"),
                            (tr('انقلها تلقائياً بعد عدّ تنازلي'), "auto")):
            self.autopilot.addItem(label, data)
        self.autopilot.setCurrentIndex(max(0, self.autopilot.findData(feats.autopilot_mode())))
        self.autopilot.currentIndexChanged.connect(self._on_autopilot)
        grid.addWidget(self.autopilot, row, 1); row += 1
        grid.addWidget(QLabel(tr('العدّ التنازلي')), row, 0)
        self.countdown = QComboBox()
        for sec in feats.COUNTDOWNS:
            self.countdown.addItem(tr('{0} ثوانٍ', sec) if sec <= 10 else tr('{0} ثانية', sec), sec)
        self.countdown.setCurrentIndex(feats.COUNTDOWNS.index(feats.autopilot_countdown()))
        self.countdown.currentIndexChanged.connect(
            lambda _i: studio_core.set_studio_pref("autopilot_countdown", int(self.countdown.currentData())))
        grid.addWidget(self.countdown, row, 1); row += 1
        self._on_autopilot(-1)

        grid.addWidget(_section(tr('مشاريع مرتبطة بحسابات'), "projects"), row, 0, 1, 2); row += 1
        self.bindings = QTableWidget(0, 2)
        glass.empty_hint(self.bindings, tr('لا مشاريع مرتبطة بعد. اربط مجلداً ليُكمل الطيار الآلي جلساته في حساب محدد.'))
        self.bindings.setHorizontalHeaderLabels([tr('المشروع'), tr('الحساب')])
        self.bindings.verticalHeader().setVisible(False)
        self.bindings.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.bindings.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.bindings.horizontalHeader().setStretchLastSection(True)
        self.bindings.setMinimumHeight(110)
        grid.addWidget(self.bindings, row, 0, 1, 2); row += 1
        brow = QHBoxLayout()
        add_b = QPushButton(tr('ربط مجلد بحساب'))
        add_b.clicked.connect(self._on_add_binding)
        del_b = QPushButton(tr('إلغاء الربط'))
        del_b.clicked.connect(self._on_remove_binding)
        del_b.setEnabled(False)                 # until a binding is picked: it used to do nothing
        self.bindings.itemSelectionChanged.connect(
            lambda: del_b.setEnabled(bool(self.bindings.selectedItems())))
        for b in (add_b, del_b):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            brow.addWidget(b)
        brow.addStretch(1)
        grid.addLayout(brow, row, 0, 1, 2); row += 1
        self._fill_bindings()

        # --- shortcuts --- #
        grid, page = self._page(tr('الاختصارات'), "shortcuts")
        row = 0
        import glass

        self.hotkeys = glass.SwitchCheck(tr('تفعيل الاختصارات العامة'))
        self.hotkeys.setChecked(hotkeys_enabled())
        self.hotkeys.toggled.connect(self._on_hotkeys)
        grid.addWidget(self.hotkeys, row, 0, 1, 2); row += 1
        import global_hotkeys

        grid.addWidget(QLabel(tr('مفاتيح التعديل')), row, 0)
        self.modifier = QComboBox()
        for code, (_flags, label) in global_hotkeys.MODIFIERS.items():
            self.modifier.addItem(label, code)
        self.modifier.setCurrentIndex(max(0, self.modifier.findData(hotkey_modifier())))
        self.modifier.currentIndexChanged.connect(self._on_modifier)
        grid.addWidget(self.modifier, row, 1); row += 1
        self._key_labels: list[QLabel] = []
        for _key, what in (("1…9", tr('الحساب بترتيبه')), ("0", tr('الحساب الأنسب الآن')),
                           ("F", tr('الشريط العائم')), ("R", tr('انقل جلستي الحالية الآن'))):
            key_lbl = QLabel()
            key_lbl.setProperty("key_suffix", _key)
            key_lbl.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            key_lbl.setStyleSheet(f"color:{INK}; font-size:12px; font-weight:600;")
            self._key_labels.append(key_lbl)
            grid.addWidget(key_lbl, row, 0)
            grid.addWidget(_muted(what), row, 1); row += 1
        self.hotkey_note = QLabel()
        self.hotkey_note.setWordWrap(True)
        self.hotkey_note.setStyleSheet("color:#FFAA2E; font-size:12px;")
        grid.addWidget(self.hotkey_note, row, 0, 1, 2); row += 1
        grid.setRowStretch(row, 1)
        self._show_hotkey_state()

        # --- security & backup --- #
        grid, page = self._page(tr('الأمان والنسخ'), "security")
        row = 0
        grid.addWidget(_section(tr('قفل برمز PIN'), "security",
                                tr('يُطلب الرمز لفتح البرنامج وللتبديل بين الحسابات بعد عودته من الخلفية.')), row, 0, 1, 2); row += 1
        self.pin_state = QLabel()
        grid.addWidget(self.pin_state, row, 0, 1, 2); row += 1
        prow = QHBoxLayout()
        self.pin_set = QPushButton()
        self.pin_set.clicked.connect(self._on_set_pin)
        self.pin_off = QPushButton(tr('إزالة الرمز'))
        self.pin_off.clicked.connect(self._on_remove_pin)
        for b in (self.pin_set, self.pin_off):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            prow.addWidget(b)
        prow.addStretch(1)
        grid.addLayout(prow, row, 0, 1, 2); row += 1
        self._show_pin_state()

        grid.addWidget(_section(tr('نسخة احتياطية للإعدادات'), "backup",
                                tr('الأسماء والألوان والملاحظات وأوضاع العمل والمشاريع المرتبطة والتفضيلات. لا تحوي أي بيانات دخول ولا رمز PIN.')),
                       row, 0, 1, 2); row += 1
        xrow = QHBoxLayout()
        exp = QPushButton(tr('تصدير…'))
        exp.clicked.connect(self._on_export)
        imp = QPushButton(tr('استيراد…'))
        imp.clicked.connect(self._on_import)
        for b in (exp, imp):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            xrow.addWidget(b)
        xrow.addStretch(1)
        grid.addLayout(xrow, row, 0, 1, 2); row += 1
        grid.setRowStretch(row, 1)

        self._build_about()
        start = self.tabs.count() - 1 if about else getattr(self, "_pages", {}).get(open_page, -1)
        if start >= 0:                             # no slide-in: the window is not on screen yet
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(start)
            self.tabs.blockSignals(False)
            self._tab_fx._last = self.tabs.currentIndex()

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        done = QPushButton(tr('تم'))
        done.setObjectName("PrimaryBtn")
        done.setDefault(True)
        done.setCursor(Qt.CursorShape.PointingHandCursor)
        done.clicked.connect(self.accept)
        bottom.addWidget(done)
        layout.addLayout(bottom)
        done.setFocus()

    # --- about --- #
    def _build_about(self) -> None:
        import svg_icons
        import updates
        from studio_widgets import load_asset_pixmap

        grid, page = self._page(tr('حول'), "about")
        box = QVBoxLayout()
        box.setSpacing(6)
        box.addStretch(1)
        mark = QLabel()
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pix = load_asset_pixmap("studio_emblem.png", 84)
        if pix is not None:
            mark.setPixmap(pix)
        box.addWidget(mark)
        # a plain space: the app font has no no-break space, and one missing letter makes Qt load
        # every fallback font (about 27 MB that stays)
        name = QLabel(f'<span style="color:#F4E6D2; font-weight:700;">Cladx</span>'
                      f' <span style="color:{CHAMPAGNE}; font-weight:300;">Switcher</span>')
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        name.setStyleSheet("font-size:24px; letter-spacing:0.4px;")
        box.addWidget(name)
        ver = QLabel(f"v{updates.STUDIO_VERSION}")
        ver.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ver.setStyleSheet(f"color:{MUTED}; font-size:12px;")
        box.addWidget(ver)
        by = QLabel("Made by Tevad")
        by.setAlignment(Qt.AlignmentFlag.AlignCenter)
        by.setStyleSheet(f"color:{INK}; font-size:14px; font-weight:600; padding-top:10px;")
        box.addWidget(by)
        hint = _muted(tr('للاقتراحات أو المشاكل، تواصل معي.'))
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(hint)
        links = QHBoxLayout()
        links.setSpacing(10)
        links.addStretch(1)
        for icon, art, text, slot in (("github", "icon_github.png", "GitHub", self._on_github),
                                      ("chat", "icon_discord.png", "Discord", self._on_discord)):
            btn = QPushButton("  " + text)                     # brand names: icon first, in every language
            btn.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            pix = load_asset_pixmap(art, 26)                   # the 3D glass logo; flat line icon if missing
            if pix is not None:
                btn.setIcon(QIcon(pix))
                btn.setIconSize(QSize(26, 26))
            else:
                btn.setIcon(svg_icons.svg_icon(icon, INK, 16))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumWidth(140)
            btn.setMinimumHeight(40)
            btn.clicked.connect(slot)
            links.addWidget(btn)
            if icon == "chat":
                btn.setToolTip(DISCORD_NAME)
                self._discord_btn = btn
        links.addStretch(1)
        box.addSpacing(8)
        box.addLayout(links)
        box.addStretch(2)
        grid.addLayout(box, 0, 0, 1, 2)
        grid.setRowStretch(0, 1)

    def _on_github(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl(GITHUB_URL))

    def _on_discord(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices, QGuiApplication

        QGuiApplication.clipboard().setText(DISCORD_NAME)
        btn = self._discord_btn
        QToolTip.showText(btn.mapToGlobal(QPoint(btn.width() // 2, -6)), tr('تم نسخ {0}', DISCORD_NAME), btn)
        QDesktopServices.openUrl(QUrl(DISCORD_URL))

    # --- helpers --- #
    def _page(self, title: str, icon: str = "") -> tuple[QGridLayout, QWidget]:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 4, 0, 0)
        card = QFrame()
        card.setObjectName("GlassCard")                 # the main window's card material
        outer.addWidget(card)
        outer.addStretch(1)                              # the card hugs its content; short tabs end early
        grid = QGridLayout(card)
        grid.setContentsMargins(18, 14, 18, 14)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(1, 1)
        import glass

        scroll = glass.FitScroll(page)                   # a tall tab scrolls on a small screen
        index = self.tabs.addTab(scroll, title.replace("&", "&&"))     # '&' would become a shortcut mark
        if icon:
            self.__dict__.setdefault("_pages", {})[icon] = index          # opened straight on it by name
        if icon:                                         # its glass heading icon: quiet, full on the open tab
            self.tabs.setTabIcon(index, glass.heading_icon(icon, 22))
            self.tabs.setIconSize(QSize(22, 22))
        return grid, page

    def _on_motion(self) -> None:
        import motion

        bridge = getattr(self._win, "bridge", None)
        if bridge is not None:
            bridge.set(motion=motion.enabled())

    def _pref_check(self, text: str, pref: str, default: bool, *, after=None, hint: str = "",
                    tip: str = "") -> QCheckBox:
        import glass

        box = glass.SwitchCheck(text, hint)
        box.setToolTip(tip)
        box.setChecked(bool(studio_core.get_studio_pref(pref, default)))

        def changed(value: bool) -> None:
            studio_core.set_studio_pref(pref, bool(value))
            if after is not None:
                after()

        box.toggled.connect(changed)
        return box

    def _show_hotkey_state(self) -> None:
        import global_hotkeys

        prefix = global_hotkeys.MODIFIERS[hotkey_modifier()][1]
        for lbl in self._key_labels:
            lbl.setText(f"{prefix}+{lbl.property('key_suffix')}")
        failed = getattr(self._win, "hotkey_failures", lambda: [])()
        if self.hotkeys.isChecked() and failed:
            self.hotkey_note.setText(tr('محجوزة لبرنامج آخر أو للوحة المفاتيح: {0}', ("، " if i18n.is_rtl() else ", ").join(failed)))
            self.hotkey_note.show()
        else:
            self.hotkey_note.hide()

    def _fill_bindings(self) -> None:
        import studio_features as feats

        names = {s.key: s.display_name for s in getattr(self._win, "_snapshots", [])}
        items = sorted(feats.project_bindings().items())
        self.bindings.setRowCount(len(items))
        for r, (path, key) in enumerate(items):
            p_item = QTableWidgetItem(path)
            p_item.setToolTip(path)
            p_item.setData(Qt.ItemDataRole.UserRole, path)
            self.bindings.setItem(r, 0, p_item)
            self.bindings.setItem(r, 1, QTableWidgetItem(names.get(key, key)))
        self.bindings.resizeColumnToContents(0)

    def _show_pin_state(self) -> None:
        import studio_features as feats

        on = feats.pin_enabled()
        self.pin_state.setText(tr('القفل مفعّل.') if on else tr('القفل غير مفعّل.'))
        self.pin_state.setStyleSheet(f"color:{'#52DB43' if on else MUTED}; font-size:12px;")
        self.pin_set.setText(tr('تغيير الرمز') if on else tr('تعيين رمز'))
        self.pin_off.setVisible(on)

    # --- handlers --- #
    def _on_language(self, _index: int) -> None:
        lang = self.lang.currentData()
        if lang and lang != i18n.current() and hasattr(self._win, "apply_language"):
            self._win.apply_language(lang)
            self.accept()               # reopen in the new language from the tools menu

    def _on_autostart(self, value: bool) -> None:
        import updates

        try:
            updates.set_autostart(bool(value))
        except OSError:
            self.autostart.blockSignals(True)
            self.autostart.setChecked(updates.autostart_enabled())
            self.autostart.blockSignals(False)

    def _on_auto_min(self, value: bool) -> None:
        studio_core.set_studio_pref("auto_minimize_others", bool(value))
        bridge = getattr(self._win, "bridge", None)
        if bridge is not None:
            bridge.set(auto_min=bool(value))

    def _on_guide(self) -> None:
        opener = getattr(self._win, "_on_open_guide", None)
        if callable(opener):
            self.accept()
            opener()

    def _on_interval(self, _index: int) -> None:
        studio_core.set_studio_pref("usage_interval_min", int(self.interval.currentData()))
        self._win.apply_usage_interval()

    def _on_clear_history(self) -> None:
        import studio_ui

        reply = studio_ui.ask(self, tr('مسح سجل الاستهلاك'), tr('سيُحذف سجل الاستهلاك اليومي لكل الحسابات. هل تريد المتابعة؟'),
                              action=tr('مسح السجل'), danger=True)
        if reply == QMessageBox.StandardButton.Yes:
            usage_history.clear()
            studio_ui.notify(self, tr('تم'), tr('مُسح سجل الاستهلاك.'))

    def _on_inactive_mode(self, index: int) -> None:
        import studio_features as feats

        if index < 0:
            return
        studio_core.set_studio_pref(feats.INACTIVE_PREF, self.inactive.currentData())
        if self._win is None:
            return
        self._win._show_inactive = False              # a «show» from the hidden line ends with the choice
        if getattr(self._win, "_snapshots", None):
            getattr(self._win, "_render_cards", lambda: None)()

    def _on_autopilot(self, _index: int) -> None:
        if _index >= 0:
            studio_core.set_studio_pref("autopilot", self.autopilot.currentData())
        self.countdown.setEnabled(self.autopilot.currentData() == "auto")

    def _on_add_binding(self) -> None:
        import studio_features as feats

        folder = QFileDialog.getExistingDirectory(self, tr('اختر مجلد المشروع'))
        if not folder:
            return
        snaps = [s for s in getattr(self._win, "_snapshots", []) if s.signed_in]
        if not snaps:
            return
        names = [s.display_name for s in snaps]
        name, ok = glass.get_item(self, tr('ربط مجلد بحساب'), tr('الحساب الذي تكمل فيه جلسات هذا المشروع:'),
                                        names, 0, False)
        if ok and name in names:
            feats.bind_project(folder, snaps[names.index(name)].key)
            self._fill_bindings()

    def _on_remove_binding(self) -> None:
        import studio_features as feats

        row = self.bindings.currentRow()
        item = self.bindings.item(row, 0) if row >= 0 else None
        if item is not None:
            feats.unbind_project(item.data(Qt.ItemDataRole.UserRole))
            self._fill_bindings()

    def _on_hotkeys(self, value: bool) -> None:
        studio_core.set_studio_pref("global_hotkeys", bool(value))
        self._win.apply_global_hotkeys()
        self._show_hotkey_state()

    def _on_modifier(self, _index: int) -> None:
        studio_core.set_studio_pref("hotkey_modifier", self.modifier.currentData())
        self._win.apply_global_hotkeys()
        self._show_hotkey_state()

    def _on_set_pin(self) -> None:
        import studio_extras

        if studio_extras.PinDialog.choose(self):
            self._show_pin_state()

    def _on_remove_pin(self) -> None:
        import studio_extras
        import studio_features as feats

        if studio_extras.PinDialog.unlock(self):
            feats.clear_pin()
            self._show_pin_state()

    def _on_export(self) -> None:
        import studio_features as feats
        import studio_ui

        path, _ = QFileDialog.getSaveFileName(self, tr('تصدير الإعدادات'), "cladx-switcher-settings.json", "JSON (*.json)")
        if path:
            try:
                feats.export_settings(Path(path))
                studio_ui.notify(self, tr('تم'), tr('حُفظت الإعدادات في:\n{0}', path))
            except OSError as exc:
                studio_ui.fail(self, tr('تعذر الحفظ'), str(exc))

    def _on_import(self) -> None:
        import studio_features as feats
        import studio_ui

        path, _ = QFileDialog.getOpenFileName(self, tr('استيراد الإعدادات'), "", "JSON (*.json)")
        if not path:
            return
        try:
            feats.import_settings(Path(path))
        except (OSError, ValueError):
            studio_ui.fail(self, tr('تعذر الاستيراد'), tr('هذا الملف ليس نسخة إعدادات من Cladx Switcher.'))
            return
        self._fill_bindings()
        refresh = getattr(self._win, "refresh_accounts", None)
        if callable(refresh):
            refresh(fetch_usage=False)
        try:                                  # the Windows task must match the imported warm-up
            import warmup

            warmup.apply_schedule(warmup.load_settings())
        except Exception as exc:
            studio_ui.warn(self, tr('التسخين المجدول'), tr('خطأ: {0}', str(exc)))
            return
        studio_ui.notify(self, tr('تم'), tr('استُوردت الإعدادات.'))


# --- usage history -------------------------------------------------------- #
class UsageChart(QWidget):
    """Daily bars: share of the weekly quota spent each day (one account, last 14 days)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setMinimumHeight(240)
        self.setMouseTracking(True)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)     # time runs left to right
        self._series: list[tuple[date, float, float]] = []
        self._hover = -1
        self._bars: list[QRectF] = []
        self._grow = 1.0                       # 0..1: bars rise from the floor, one after another
        self._grow_anim = QVariantAnimation(self)
        self._grow_anim.setStartValue(0.0)
        self._grow_anim.setEndValue(1.0)
        self._grow_anim.setDuration(900)
        self._grow_anim.valueChanged.connect(self._on_grow)

    def set_series(self, series: list[tuple[date, float, float]]) -> None:
        self._series = series
        self._hover = -1
        self._grow_anim.stop()
        if motion_fx.on() and series:
            self._grow = 0.0
            self._grow_anim.start()
        else:
            self._grow = 1.0
        self.update()

    def _on_grow(self, value) -> None:
        self._grow = float(value)
        self.update()

    def _bar_share(self, i: int, n: int) -> float:
        """How far bar i has risen: each starts a little after the one before, eases out with a soft overshoot."""
        if self._grow >= 1.0:
            return 1.0
        lag = 0.45 * i / max(1, n - 1)
        t = max(0.0, min(1.0, (self._grow - lag) / 0.55))
        s = 1.25
        t -= 1.0
        return 1.0 + t * t * ((s + 1) * t + s)          # OutBack

    def _scale_max(self) -> float:
        peak = max((u for _, u, _ in self._series), default=0.0)
        return max(10.0, math.ceil(peak * 1.15 / 10.0) * 10.0)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        font = QFont(self.font())
        font.setPixelSize(11)
        p.setFont(font)
        left, right, top, bottom = 44, 10, 12, 26
        plot = QRectF(left, top, max(10, self.width() - left - right), max(10, self.height() - top - bottom))
        top_val = self._scale_max()

        # recessive grid + y labels
        for frac in (0.0, 0.5, 1.0):
            y = plot.bottom() - plot.height() * frac
            p.setPen(QPen(QColor(244, 230, 210, 26 if frac else 60), 1))
            p.drawLine(int(plot.left()), int(y), int(plot.right()), int(y))
            p.setPen(QColor(MUTED))
            p.drawText(QRectF(0, y - 8, left - 8, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       f"{top_val * frac:.0f}%")

        n = len(self._series)
        self._bars = []
        if not n:
            p.end()
            return
        slot = plot.width() / n
        bar_w = max(6.0, min(28.0, slot * 0.56))
        today = date.today()
        for i, (day, used, _peak5) in enumerate(self._series):
            cx = plot.left() + slot * (i + 0.5)
            h = plot.height() * min(1.0, used / top_val) * self._bar_share(i, n) if used > 0 else 0.0
            h = max(0.0, min(plot.height(), h))
            rect = QRectF(cx - bar_w / 2, plot.bottom() - h, bar_w, h)
            self._bars.append(QRectF(cx - slot / 2, plot.top(), slot, plot.height()))   # hit target: whole column
            if h > 0:
                path = QPainterPath()
                r = min(4.0, bar_w / 2, h)
                path.moveTo(rect.left(), rect.bottom())
                path.lineTo(rect.left(), rect.top() + r)
                path.quadTo(rect.left(), rect.top(), rect.left() + r, rect.top())
                path.lineTo(rect.right() - r, rect.top())
                path.quadTo(rect.right(), rect.top(), rect.right(), rect.top() + r)
                path.lineTo(rect.right(), rect.bottom())
                path.closeSubpath()
                p.fillPath(path, QColor(EMBER_HOT if i == self._hover else EMBER))
            elif i == self._hover:
                p.setPen(QPen(QColor(EMBER_HOT), 2))
                p.drawLine(int(rect.left()), int(plot.bottom()), int(rect.right()), int(plot.bottom()))
            # x labels: every other day, plus today
            if i % 2 == (n - 1) % 2 or day == today:
                f2 = QFont(font)
                f2.setBold(day == today)
                p.setFont(f2)
                p.setPen(QColor(INK if day == today else MUTED))
                p.drawText(QRectF(cx - slot, plot.bottom() + 6, slot * 2, 16), Qt.AlignmentFlag.AlignHCenter,
                           f"{day.day}/{day.month}")
                p.setFont(font)
        p.end()

    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        idx = next((i for i, r in enumerate(self._bars) if r.contains(pos)), -1)
        if idx != self._hover:
            self._hover = idx
            self.update()
        if idx >= 0:
            day, used, peak5 = self._series[idx]
            text = tr('{0}\nمن الحصة الأسبوعية: {1:.1f}%\nأعلى نافذة 5 ساعات: {2:.0f}%',
                      f"{day.day}/{day.month}/{day.year}", used, peak5)
            QToolTip.showText(self.mapToGlobal(QPoint(int(pos.x()), int(pos.y()))), text, self)
        else:
            QToolTip.hideText()

    def leaveEvent(self, _event) -> None:
        self._hover = -1
        QToolTip.hideText()
        self.update()


def summarize(series: list[tuple[date, float, float]]) -> dict:
    last7 = series[-7:]
    week = sum(u for _, u, _ in last7)
    active = [u for _, u, _ in last7 if u > 0]
    busiest = max(series, key=lambda s: s[1], default=None)
    return {
        "week": week,
        "avg": (sum(active) / len(active)) if active else 0.0,
        "busiest": busiest if busiest and busiest[1] > 0 else None,
    }



def when_text(ts: float, now: float | None = None) -> str:
    """A moment as the reader says it: "in 2h 10m" when close, else "Thu 14:00"."""
    from PySide6.QtCore import QDateTime, QLocale

    now = time.time() if now is None else now
    if ts <= 0:
        return "—"
    left = ts - now
    if left <= 60:
        return tr('الآن')
    if left < 12 * 3600:
        h, m = int(left // 3600), int(left % 3600 // 60)
        return tr('بعد {0}س {1}د', h, m) if h else tr('بعد {0} دقيقة', m)
    loc = QLocale({"zh": "zh_CN", "pt": "pt_BR"}.get(i18n.current(), i18n.current()))
    return loc.toString(QDateTime.fromSecsSinceEpoch(int(ts)), "ddd HH:mm")


def forecast_text(fc: dict | None, now: float | None = None) -> tuple[str, str]:
    """(text, colour) for one account's weekly outlook."""
    if not fc or not fc.get("pace"):
        return tr('لا تكفي البيانات بعد'), MUTED
    if fc.get("lasts"):
        return tr('يكفي حتى التجديد'), "#52DB43"
    return tr('ينفد {0} بهذا المعدل', when_text(fc["runs_out"], now)), "#FFAA2E"


class ForecastPanel(QFrame):
    """Per account: when the 5-hour and weekly windows reset, and whether the week will last."""

    def __init__(self, snapshots, data: dict, parent: QWidget | None = None):
        super().__init__(parent)
        import studio_ui

        self.setObjectName("SafetyBanner")
        now = time.time()
        grid = QGridLayout(self)
        grid.setContentsMargins(12, 10, 12, 10)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)
        heads = (tr('الحساب'), tr('يتجدد 5 ساعات'), tr('يتجدد الأسبوعي'), tr('التوقع'))
        for c, head in enumerate(heads):
            lbl = QLabel(head)
            lbl.setStyleSheet(f"color:{CHAMPAGNE}; font-size:11.5px; font-weight:700;")
            grid.addWidget(lbl, 0, c)
        row = 1
        for snap in snapshots:
            if not snap.rows:
                continue
            name = QLabel()
            name.setText(snap.display_name + (f"  ·  {snap.plan}" if getattr(snap, "plan", "") else ""))
            name.setStyleSheet(f"color:{INK}; font-size:12px; font-weight:600;")
            icon = QLabel()
            icon.setPixmap(studio_ui._account_icon(snap, 16).pixmap(16, 16))
            cell = QHBoxLayout()
            cell.setSpacing(6)
            cell.addWidget(icon)
            cell.addWidget(name, 1)
            grid.addLayout(cell, row, 0)
            for c, label in ((1, "5h"), (2, "7d")):
                hit = next(((p, r) for lbl, p, r in snap.rows if lbl == label), None)
                at = usage_history.parse_reset(hit[1]) if hit is not None else 0
                txt = "—" if hit is None else (f"{hit[0]:.0f}%  ·  {when_text(at, now)}" if at > now else f"{hit[0]:.0f}%")
                cell_lbl = QLabel(txt)
                cell_lbl.setStyleSheet(f"color:{MUTED}; font-size:12px;")
                grid.addWidget(cell_lbl, row, c)
            text, colour = forecast_text(usage_history.forecast(data, snap.key, snap.rows, now), now)
            fc_lbl = QLabel(text)
            fc_lbl.setStyleSheet(f"color:{colour}; font-size:12px; font-weight:600;")
            grid.addWidget(fc_lbl, row, 3)
            row += 1
        if row == 1:
            empty = QLabel(tr('حدّث الاستهلاك لتظهر مواعيد التجديد.'))
            empty.setStyleSheet(f"color:{MUTED}; font-size:12px;")
            grid.addWidget(empty, 1, 0, 1, 4)
        grid.setColumnStretch(3, 1)


def weekly_summary_text(snapshots, data: dict, now: float | None = None) -> str:
    now = time.time() if now is None else now
    report = usage_history.weekly_report(data, studio_core.relay_history(), [s.key for s in snapshots], now)
    names = {s.key: s.display_name for s in snapshots}
    parts = [tr('آخر 7 أيام: {0} عملية نقل', report["relays"])]
    if report["tokens_saved"]:
        parts.append(tr('وفّرت نحو {0:,} توكن', report["tokens_saved"]))
    if report["busiest"]:
        parts.append(tr('الأكثر استهلاكاً: {0}', names.get(report["busiest"], report["busiest"])))
    return "  ·  ".join(parts)


class UsageHistoryDialog(motion_fx.FxDialog, QDialog):
    GLASS_ICON = "usage_history"
    def __init__(self, snapshots: list[studio_core.AccountSnapshot], parent: QWidget | None = None):
        super().__init__(parent)
        import studio_ui

        self.setWindowTitle(tr('سجل الاستهلاك'))
        self.setMinimumSize(780, 640)
        self.setLayoutDirection(i18n.qt_direction())
        self._data = usage_history.load()
        self._snapshots = [s for s in snapshots if s.signed_in or usage_history.has_data(self._data, s.key)]

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)

        top = QHBoxLayout()
        title = QLabel(tr('الاستهلاك اليومي • آخر 14 يوماً'))
        title.setStyleSheet(f"color:{INK}; font-size:15px; font-weight:700;")
        top.addWidget(title)
        top.addStretch(1)
        self.account = QComboBox()
        self.account.setMinimumWidth(220)
        for snap in self._snapshots:
            self.account.addItem(studio_ui._account_icon(snap, 16), snap.display_name, snap.key)
        self.account.currentIndexChanged.connect(self._render)
        top.addWidget(self.account)
        layout.addLayout(top)

        frame = QFrame()
        frame.setObjectName("SafetyBanner")
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(12, 12, 12, 8)
        self.chart = UsageChart()
        fl.addWidget(self.chart)
        self.empty = QLabel(tr('لا توجد بيانات بعد. يُسجَّل الاستهلاك تلقائياً مع كل تحديث.'))
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setStyleSheet(f"color:{MUTED}; font-size:12.5px;")
        fl.addWidget(self.empty)
        layout.addWidget(frame, 1)

        stats = QHBoxLayout()
        stats.setSpacing(10)
        self.stat_week = self._stat(stats, tr('آخر 7 أيام'))
        self.stat_avg = self._stat(stats, tr('متوسط يوم الاستخدام'))
        self.stat_peak = self._stat(stats, tr('أعلى يوم'))
        layout.addLayout(stats)

        layout.addWidget(_section(tr('مواعيد التجديد والتوقع'), "relay_history"))
        layout.addWidget(ForecastPanel(self._snapshots, self._data))
        self.week_line = _muted(weekly_summary_text(self._snapshots, self._data))
        layout.addWidget(self.week_line)

        bottom = QHBoxLayout()
        bottom.addWidget(_muted(tr('النسب من الحصة الأسبوعية لكل حساب. تبقى البيانات على جهازك فقط.')), 1)
        close_btn = QPushButton(tr('إغلاق'))
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.accept)
        bottom.addWidget(close_btn)
        layout.addLayout(bottom)
        self._render()

    def _stat(self, row: QHBoxLayout, caption: str) -> QLabel:
        box = QFrame()
        box.setObjectName("SafetyBanner")
        v = QVBoxLayout(box)
        v.setContentsMargins(12, 8, 12, 8)
        v.setSpacing(2)
        cap = QLabel(caption)
        cap.setStyleSheet(f"color:{MUTED}; font-size:11.5px;")
        val = QLabel("—")
        val.setStyleSheet(f"color:{INK}; font-size:17px; font-weight:700;")
        v.addWidget(cap)
        v.addWidget(val)
        row.addWidget(box, 1)
        return val

    def _render(self) -> None:
        key = self.account.currentData()
        series = usage_history.daily_series(self._data, key, 14) if key else []
        has = bool(key) and any(u > 0 or p5 > 0 for _, u, p5 in series)
        self.chart.set_series(series if has else [])
        self.chart.setVisible(has)
        self.empty.setVisible(not has)
        s = summarize(series) if has else {"week": 0.0, "avg": 0.0, "busiest": None}
        self.stat_week.setText(f"{s['week']:.0f}%" if has else "—")
        self.stat_avg.setText(f"{s['avg']:.0f}%" if has else "—")
        b = s["busiest"]
        self.stat_peak.setText(f"{b[0].day}/{b[0].month} · {b[1]:.0f}%" if b else "—")
