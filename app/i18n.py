# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Studio UI language.

    tr("مفتوح")                          -> "Open" in English, "Offen" in German, ...
    tr("مفتوح • {0} نوافذ", n)           -> "Open • 3 windows"

The strings in the code are the Arabic originals. English lives in `EN` below and is the fallback
for every other language: locales/<code>.json maps the English text to its translation, so a string
a translator has not reached yet shows in English, never in Arabic. New installs start in the
Windows display language when it is supported, else English. The choice is saved in the studio prefs
("language") and switches live (see StudioQuickWindow.apply_language).

Adding a language: copy locales/de.json, translate the values, add the code to LANGS / LANG_NAMES.
"""
from __future__ import annotations

import json

import paths

LANGS = ("en", "ar", "zh", "es", "pt", "ru", "ja", "de", "fr", "ko")
LANG_NAMES = {
    "en": "English", "ar": "العربية", "zh": "简体中文", "es": "Español", "pt": "Português (Brasil)",
    "ru": "Русский", "ja": "日本語", "de": "Deutsch", "fr": "Français", "ko": "한국어",
}
SHORT = {"en": "EN", "ar": "ع", "zh": "中", "es": "ES", "pt": "PT", "ru": "RU", "ja": "日", "de": "DE", "fr": "FR", "ko": "한"}
RTL = ("ar",)
_QT_CATALOG = {"zh": "zh_CN", "pt": "pt_BR"}
LOCALE_DIR = paths.RESOURCES / "locales"

_lang: str | None = None
_catalogs: dict[str, dict[str, str]] = {}


def system_language() -> str:
    """The Windows display language when the studio speaks it, else English."""
    try:
        from PySide6.QtCore import QLocale

        names = QLocale.system().uiLanguages() or [QLocale.system().name()]
    except Exception:
        import locale

        names = [locale.getlocale()[0] or ""]
    for name in names:
        code = str(name).replace("_", "-").split("-")[0].lower()
        if code in LANGS:
            return code
    return "en"


def current() -> str:
    global _lang
    if _lang is None:
        try:
            import studio_core

            value = studio_core.get_studio_pref("language", None)
        except Exception:
            value = None
        _lang = value if value in LANGS else system_language()
    return _lang


def set_language(lang: str, *, persist: bool = True) -> None:
    global _lang
    _lang = lang if lang in LANGS else "en"
    if persist:
        import studio_core

        studio_core.set_studio_pref("language", _lang)
    install_qt_translator()


def catalog(lang: str) -> dict[str, str]:
    """English text -> translation for one language (empty for ar / en)."""
    if lang in ("ar", "en"):
        return {}
    if lang not in _catalogs:
        try:
            data = json.loads((LOCALE_DIR / f"{lang}.json").read_text(encoding="utf-8"))
            _catalogs[lang] = {k: v for k, v in data.items() if isinstance(v, str) and v}
        except (OSError, ValueError):
            _catalogs[lang] = {}
    return _catalogs[lang]


_qt_translator = None


def install_qt_translator() -> None:
    """Qt's own words (Yes / No / OK / Cancel, context menus) in the studio language."""
    global _qt_translator
    try:
        from PySide6.QtCore import QCoreApplication, QLibraryInfo, QTranslator
    except Exception:
        return
    app = QCoreApplication.instance()
    if app is None:
        return
    if _qt_translator is not None:
        app.removeTranslator(_qt_translator)
        _qt_translator = None
    if current() == "en":
        return
    tr_obj = QTranslator(app)
    name = f"qtbase_{_QT_CATALOG.get(current(), current())}"
    if tr_obj.load(name, QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(tr_obj)
        _qt_translator = tr_obj


def is_rtl() -> bool:
    return current() in RTL


def qt_direction():
    from PySide6.QtCore import Qt

    return Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight


def tr(text: str, *args) -> str:
    lang = current()
    if lang == "ar":
        out = text
    else:
        english = EN.get(text, text)
        out = english if lang == "en" else catalog(lang).get(english, english)
    # No direction mark in front: the UI font has none, and drawing one makes Qt open every font on
    # the PC (about 30 MB that stays). A sentence that would start with a name starts with a word of
    # its own language instead ("الجلسة «{0}» …"), so Qt lays it out the interface's way.
    return out.format(*args) if args else out


EN: dict[str, str] = {
    # --- studio_core: errors and notes ---
    "ملف بيانات الجلسة المصدر غير صالح.": "The source session data file is not valid.",
    "لم يتم العثور على سجل المحادثة المحلي (.jsonl) لضغطه.": "The local conversation log (.jsonl) to compact was not found.",
    "الحساب الهدف لم يفتح تبويب Code بعد. افتح تبويب Code فيه مرة واحدة أولاً ثم أعد المحاولة.":
        "The target account hasn't opened the Code tab yet. Open its Code tab once, then try again.",
    "الحساب الهدف غير موجود.": "The target account doesn't exist.",
    "الحساب الهدف هو نفس الحساب المصدر.": "The target account is the same as the source account.",
    "الحساب مفتوح حالياً. أغلقه أولاً قبل الحذف.": "The account is open right now. Close it before deleting.",
    "محمي: لا يمكن حذف الحساب الرئيسي أبداً.": "Protected: the main account can never be deleted.",
    "أغلق نافذة هذا الحساب أولاً قبل إعادة تسميته.": "Close this account's window before renaming it.",
    "لا يمكن إعادة تسمية الحساب الرئيسي.": "The main account can't be renamed.",
    "لم يتم العثور على تطبيق Claude Desktop المثبت.": "The installed Claude Desktop app was not found.",
    "الرابط يجب أن يبدأ بـ claude:// أو https://claude.ai/magic-link":
        "The link must start with claude:// or https://claude.ai/magic-link",
    "الرابط يحتوي على مسافات غير صالحة.": "The link contains invalid spaces.",
    "الرابط فارغ.": "The link is empty.",
    "اسم محجوز.": "That name is reserved.",
    "معزول • نفس استهلاك Desktop 1:1": "Isolated • same usage as Desktop 1:1",
    "محمي • يدعم Cowork VM": "Protected • supports Cowork VM",
    "تعذر جلب الاستخدام عبر OAuth": "Couldn't fetch usage over OAuth",
    "انتهت الجلسة — أعد تسجيل الدخول في نافذة هذا الحساب": "Session expired — sign in again in this account's window",
    "محدود مؤقتاً (429) من نقطة القياس — جرّب بعد دقيقة": "Temporarily rate-limited (429) by the usage endpoint — try again in a minute",
    "الحساب الرئيسي (Main)": "Main account",
    # --- quota widgets ---
    "يتجدد {0}": "Resets {0}",
    "الحد الأسبوعي": "Weekly limit",
    "حد الـ 5 ساعات": "5-hour limit",
    "{0}: مستخدم %{1:.0f} • يتجدد {2}": "{0}: {1:.0f}% used • resets {2}",
    "أسبوعي": "Weekly",
    "5 ساعات": "5 hours",
    # --- account menu / tools ---
    "حذف الحساب المعزول": "Delete isolated account",
    "إغلاق النافذة (بدون تسجيل خروج)": "Close window (stay signed in)",
    "فتح مجلد البيانات": "Open data folder",
    "إعادة تسمية مجلد البروفايل": "Rename profile folder",
    "تسجيل / تمرير رابط الدخول": "Sign in / pass a sign-in link",
    "تغيير اللون": "Change color",
    "تغيير الاسم المختصر": "Change short name",
    "اختصارات لوحة المفاتيح": "Keyboard shortcuts",
    "إنشاء اختصار على سطح المكتب": "Create desktop shortcut",
    # --- best account / status ---
    "اضغط «تحديث الاستهلاك» لترشيح الحساب صاحب أكبر رصيد متاح.": "Press “Refresh usage” to pick the account with the most quota left.",
    "جميع الحسابات قاربت على الامتلاء — راقب عداد التجديد.": "All accounts are nearly full — watch the reset timers.",
    "جميع الحسابات قاربت على الامتلاء — راقب عداد التجديد بالأسفل.": "All accounts are nearly full — watch the reset timers below.",
    "الانتقال إلى {0}": "Switch to {0}",
    "الحساب الأنسب الآن: {0}   (المستخدم 5h: {1} • 7d: {2})": "Best account now: {0}   (used 5h: {1} • 7d: {2})",
    "مستخدم": "used",
    "جاري تحليل رصيد الحسابات لتحديد الأنسب الآن...": "Checking account quotas to find the best one...",
    "جاهز.": "Ready.",
    "سجّل الدخول في هذا الحساب لعرض الاستهلاك": "Sign in to this account to see its usage",
    "اضغط «تحديث الاستهلاك» لقراءة حد الـ 5 ساعات والأسبوع": "Press “Refresh usage” to read the 5-hour and weekly limits",
    "لا توجد قيود 5h / 7d مفعّلة على هذه الخطة": "This plan has no 5h / 7d limits",
    "تعذّرت قراءة الاستهلاك: {0}": "Couldn't read usage: {0}",
    "ملف: {0}": "Profile: {0}",
    "الرئيسي • محمي": "Main • protected",
    "غير مسجّل الدخول بعد": "Not signed in yet",
    "مسجّل الدخول": "Signed in",
    "انتهت جلسة الدخول — سجّل الدخول من جديد": "Signed out — sign in again",
    "الدخول ينتهي اليوم — افتح الحساب ليتجدد": "Sign-in ends today: open it to renew",
    "الدخول ينتهي بعد {0} يوم — افتح الحساب ليتجدد": "Sign-in ends in {0} days: open it to renew",
    "الدخول صالح {0} يوم": "Signed in for {0} more days",
    "مغلق": "Closed",
    "بالخلفية": "Background",
    "يعمل بلا نافذة": "In the tray",
    "مفتوح • {0} نوافذ": "Open • {0} windows",
    "مفتوح": "Open",
    "• F5 أو Ctrl+R: تحديث استهلاك جميع الحسابات\n• Ctrl+N: إضافة / تسجيل دخول حساب معزول\n• Ctrl+Shift+R: نقل جلسات Code المضغوط\n• Ctrl+F: إظهار / إخفاء الشريط العائم\n\nكما يمكنك فتح الشريط العائم أو أيقونة الساعة للتبديل بضغطة واحدة.":
        "• F5 or Ctrl+R: refresh usage for all accounts\n• Ctrl+N: add / sign in an isolated account\n• Ctrl+Shift+R: relay Code sessions (compacted)\n• Ctrl+F: show / hide the floating bar\n\nYou can also switch in one click from the floating bar or the tray icon.",
    "تعذر الإنشاء": "Couldn't create it",
    "تم وضع اختصار البرنامج على سطح المكتب:\n{0}": "The app shortcut was placed on the desktop:\n{0}",
    "تم إنشاء الاختصار": "Shortcut created",
    "اكتب اسماً مختصراً مريحاً (أو اتركه فارغاً للعودة للاسم الافتراضي):": "Type a short, friendly name (or leave it empty to use the default):",
    "الاسم المختصر للحساب": "Account short name",
    "المجلد غير موجود بعد (افتح الحساب مرة واحدة أولاً).": "The folder doesn't exist yet (open the account once first).",
    "ملاحظة": "Note",
    "اختر اللون:": "Pick a color:",
    "تغيير لون الحساب": "Change account color",
    "أحمر (#EF4444)": "Red (#EF4444)",
    "سماوي (#06B6D4)": "Cyan (#06B6D4)",
    "وردي (#EC4899)": "Pink (#EC4899)",
    "ذهبي (#F59E0B)": "Gold (#F59E0B)",
    "بنفسجي (#8B5CF6)": "Violet (#8B5CF6)",
    "أخضر (#10B981)": "Green (#10B981)",
    "أزرق (#2563EB)": "Blue (#2563EB)",
    "تيراكوتا (#D97757)": "Terracotta (#D97757)",
    "تعذر الحذف": "Couldn't delete",
    "سيتم حذف مجلد البروفايل المعزول '{0}' من القرص نهائياً.\nهل أنت متأكد؟":
        "The isolated profile folder '{0}' will be permanently deleted from disk.\nAre you sure?",
    "تأكيد الحذف": "Confirm delete",
    "تعذر التغيير": "Couldn't change it",
    "الاسم الجديد:": "New name:",
    "إعادة تسمية": "Rename",
    "خطأ": "Error",
    "تم إغلاق {0} عملية للحساب '{1}'.": "Closed {0} processes for account '{1}'.",
    "جاري إغلاق الحساب '{0}'...": "Closing account '{0}'...",
    "هل تريد إغلاق نوافذ الحساب '{0}'؟ (لن يتم تسجيل الخروج).": "Close the windows of account '{0}'? (You stay signed in.)",
    "تأكيد الإغلاق": "Confirm close",
    "تعذر التشغيل": "Couldn't launch",
    "تم تشغيل '{0}' عبر Claude.exe الرسمي.": "Launched '{0}' with the official Claude.exe.",
    "تم إحضار نافذة '{0}' للأمام.": "Brought the '{0}' window to the front.",
    "تنبيه: {0}": "Warning: {0}",
    "إجمالي الحسابات: {0}  •  قيد التشغيل الآن: {1}": "Accounts: {0}  •  running now: {1}",
    "جاري قراءة حالة النوافذ والاستهلاك المباشر...": "Reading window state and live usage...",
    "ما زال البرنامج يعمل في الخلفية بجانب الساعة للتبديل السريع.": "Still running in the tray by the clock for quick switching.",
    "خروج نهائي": "Quit",
    "فتح لوحة التحكم": "Open the studio",
    "تحديث الاستهلاك": "Refresh usage",
    "الأنسب الآن: {0}": "Best now: {0}",
    "الرئيسي محمي • Cowork VM على الرئيسي فقط • Chat وCode وMCP في كل الحسابات":
        "Main is protected • Cowork VM on main only • Chat, Code and MCP in every account",
    "التبديل للأفضل الآن": "Switch to the best now",
    "تصغير النوافذ الأخرى تلقائياً": "Minimize other windows automatically",
    "اختصار: Ctrl+N": "Shortcut: Ctrl+N",
    "إضافة حساب": "Add account",
    "أدوات ▾": "Tools ▾",
    "أدوات": "Tools",
    "اختصار: Ctrl+F": "Shortcut: Ctrl+F",
    "الشريط العائم": "Floating bar",
    "اختصار: Ctrl+Shift+R": "Shortcut: Ctrl+Shift+R",
    "نقل جلسات Code": "Relay Code sessions",
    "اختصار: F5 أو Ctrl+R": "Shortcut: F5 or Ctrl+R",
    "إصدار v{0}  •  استهلاك 1:1 مطابق لـ Claude Desktop": "Version v{0}  •  usage 1:1 with Claude Desktop",
    "استهلاك 1:1 مطابق لـ Claude Desktop": "Usage 1:1 with Claude Desktop",
    "Cladx Switcher — التبديل الآمن بين حسابات Claude Desktop": "Cladx Switcher — safe switching between Claude Desktop accounts",
    "غير مثبت": "not installed",
    "كل حساب يفتح بنسخة Claude Desktop الرسمية المعزولة، والرئيسي يبقى محمياً.":
        "Each account opens in its own isolated official Claude Desktop, and your main account stays protected.",
    "أضف حسابك الثاني": "Add your second account",
    "خيارات": "Options",
    "تسجيل الدخول": "Sign in",
    "فتح الحساب": "Open account",
    "الانتقال للنافذة": "Go to window",
    "★  الأنسب الآن": "★  Best now",
    "الأنسب الآن": "Best now",
    "معزول": "Isolated",
    "لوحة التحكم": "Studio",
    "{0}\n{1}\nاضغط للتبديل إلى هذه النافذة": "{0}\n{1}\nClick to switch to this window",
    "اسحب لتغيير مكان الشريط": "Drag to move the bar",
    "متاح بالكامل (100%)": "Fully available (100%)",
    "متاح ({0:.0f}% متبقي)": "Available ({0:.0f}% left)",
    "قريب من الحد ({0:.0f}%)": "Near the limit ({0:.0f}%)",
    "ممتلئ ({0}) • يتجدد {1}": "Full ({0}) • resets {1}",
    "قريباً": "soon",
    "اللغة": "Language",
    # --- session relay ---
    "\n\nإذا كان الحساب الهدف مفتوحاً الآن، أعد تشغيل نافذته لتظهر في قائمة Code.":
        "\n\nIf the target account is open now, restart its window so the session shows in the Code list.",
    "{0}\n\nالحساب الهدف مفتوح الآن — هل تريد إعادة تشغيل نافذته فوراً لتظهر الجلسة في تبويب Code؟":
        "{0}\n\nThe target account is open now — restart its window so the session shows in the Code tab?",
    "تعذر النقل": "Couldn't relay",
    "هذه الجلسة محذوفة مسبقاً في الحساب الهدف.": "This session was already deleted in the target account.",
    "تم التخطي": "Skipped",
    "هذه الجلسة موجودة بالفعل في الحساب الهدف.": "This session already exists in the target account.",
    "موجودة مسبقاً": "Already there",
    "تم نسخ الجلسة بنجاح!": "Session copied!",
    "تم النقل": "Relayed",
    "تم نقل نسخة مضغوطة من هذه الجلسة بالفعل للحساب الهدف.": "A compacted copy of this session was already relayed to the target account.",
    "تم النقل المضغوط بنجاح": "Compacted relay done",
    "الموديل: {0} (الجهد: {1})\n": "Model: {0} (effort: {1})\n",
    "السياق قبل الضغط: ~{0:,} توكن\nالسياق بعد الضغط: ~{1:,} توكن فقط!\n":
        "Context before compacting: ~{0:,} tokens\nContext after compacting: only ~{1:,} tokens!\n",
    "تم إنشاء نسخة خفيفة مضغوطة بعنوان:\n{0}\n\n": "Created a light compacted copy titled:\n{0}\n\n",
    "اختر جلسة من الجدول أولاً.": "Pick a session from the table first.",
    "تنبيه": "Notice",
    "إغلاق": "Close",
    "نقل الجلسة للحساب المختار": "Relay session to the chosen account",
    "نقل إلى الحساب:": "Relay to account:",
    "نسخ كامل كما هو بدون ضغط (يستهلك توكنز عالية لو الجلسة كبيرة)": "Full copy as is, no compacting (costs many tokens for a big session)",
    "نقل مضغوط فقط — الإبقاء على نفس الموديل والجهد الأصليين": "Compacted only — keep the original model and effort",
    "نقل مضغوط متوازن — Opus 5.5 + Medium (قوة كاملة بسياق مضغوط ~95%)": "Balanced compacted — Opus 5.5 + Medium (full power, ~95% smaller context)",
    "نقل مضغوط خفيف — Sonnet 5.5 + Medium (أقل استهلاك وأطول عمر للحد)": "Light compacted — Sonnet 5.5 + Medium (lowest usage, limit lasts longest)",
    "طريقة النقل:": "Relay mode:",
    "آخر نشاط": "Last activity",
    "مجلد المشروع": "Project folder",
    "حجم السياق": "Context size",
    "الحساب الحالي": "Current account",
    "عنوان الجلسة": "Session title",
    "حل توفير التوكنز عند تبديل الحساب: نقل الجلسات الضخمة كما هي يعيد تسخين مئات الآلاف من التوكنز.\nوضع «النقل المضغوط الخفيف» يستخلص الخلاصة وآخر تقرير فقط (توفير ~95%) لتكمل الشغل بسلاسة دون حرق الرصيد.":
        "Save tokens when switching accounts: relaying a huge session as is re-warms hundreds of thousands of tokens.\n“Light compacted” keeps only the summary and the latest report (~95% saved), so you carry on without burning quota.",
    "نقل جلسات Code بين الحسابات (Session Relay)": "Relay Code sessions between accounts (Session Relay)",
    "صغيرة / محلية": "small / local",
    "~{0:,} توكن ({1:.1f} MB){2}": "~{0:,} tokens ({1:.1f} MB){2}",
    " — ثقيلة": " — heavy",
    "مضغوطة ({0})": "compacted ({0})",
    "~{0:,} توكن": "~{0:,} tokens",
    # --- add account dialog ---
    "تم تمرير رابط تسجيل الدخول مباشرة إلى نافذة الحساب المعزول.": "The sign-in link was passed straight to the isolated account's window.",
    "تم الإرسال": "Sent",
    "الصق رابط claude:// أولاً.": "Paste a claude:// link first.",
    "أنشئ الحساب بالخطوة (1) أولاً.": "Create the account in step (1) first.",
    "تم فتح نافذة Claude الرسمية المعزولة للحساب '{0}'.\nسجّل الدخول بالكود أو لصق رابط claude://.":
        "Opened the isolated official Claude window for account '{0}'.\nSign in with the code, or paste a claude:// link.",
    "تم فتح النافذة": "Window opened",
    "اكتب اسماً للحساب أولاً.": "Type a name for the account first.",
    "2) إكمال الدخول بالرابط": "2) Finish signing in with the link",
    "claude://... أو https://claude.ai/magic-link...": "claude://... or https://claude.ai/magic-link...",
    "طريقة تسجيل الدخول في النافذة الجديدة:\n• الطريقة الأسهل: اختر Continue with email واكتب كود التحقق (6 أرقام) داخل النافذة الجديدة.\n• إذا وصلك رابط https://claude.ai/magic-link أو رابط claude:// من Google/F12 Console، الصقه بالأسفل وسيتم تمريره وتحويله تلقائياً:":
        "How to sign in in the new window:\n• Easiest: choose Continue with email and type the 6-digit code inside the new window.\n• If you got an https://claude.ai/magic-link link or a claude:// link from Google / the F12 console, paste it below and it is passed on automatically:",
    "1) فتح نافذة هذا الحساب": "1) Open this account's window",
    "1) إنشاء وفتح نافذة الحساب المعزول": "1) Create and open the isolated account's window",
    "أحمر": "Red",
    "سماوي": "Cyan",
    "وردي": "Pink",
    "ذهبي": "Gold",
    "بنفسجي": "Purple",
    "أخضر": "Green",
    "أزرق": "Blue",
    "تيراكوتا": "Terracotta",
    "لون الزر في شريط المهام:": "Taskbar button color:",
    "ثيم الأيقونة:": "Icon theme:",
    "تغيير الثيم": "Change theme",
    "تغيير ثيم الحساب": "Change account theme",
    "اختر الثيم:": "Pick a theme:",
    "أسود": "Black",
    "أبيض": "White",
    "مثال: Work أو Client2 أو Max-2": "e.g. Work, Client2 or Max-2",
    "اسم الحساب:": "Account name:",
    "حماية كاملة: حسابك الرئيسي لن يُنقل ولن يُغلق ولن يتأثر أبداً.\nالحساب الجديد يفتح بنسخة Claude Desktop الرسمية المستقلة (نفس الاستهلاك 1:1).":
        "Fully protected: your main account is never moved, closed or touched.\nThe new account opens in its own official Claude Desktop (same usage 1:1).",
    "تسجيل دخول: {0}": "Sign in: {0}",
    "إضافة / تسجيل دخول حساب معزول": "Add / sign in an isolated account",
}

# Polished copy (2026-12-04): shorter, formal strings.
EN.update({
    'يُفتح الحساب في نسخة معزولة من Claude Desktop، ولا يتأثر حسابك الرئيسي.': 'The account opens in an isolated copy of Claude Desktop. Your main account is never touched.',
    'مثال: Work': 'e.g. Work',
    'إنشاء الحساب وفتحه': 'Create and open',
    'فتح نافذة الحساب': 'Open account window',
    'سجّل الدخول في النافذة الجديدة بالبريد ورمز التحقق. وإن وصلك رابط دخول، فالصقه هنا.': 'Sign in inside the new window with your email and code. If you received a sign-in link, paste it here.',
    'الصق رابط الدخول هنا': 'Paste the sign-in link here',
    'إكمال الدخول': 'Complete sign-in',
    'اكتب اسم الحساب أولاً.': 'Enter an account name first.',
    'تم فتح الحساب': 'Account opened',
    "فُتحت نافذة '{0}'. سجّل الدخول فيها.": "'{0}' is open. Sign in there.",
    'أنشئ الحساب أولاً.': 'Create the account first.',
    'الصق رابط الدخول أولاً.': 'Paste the sign-in link first.',
    'أُرسل رابط الدخول إلى نافذة الحساب.': 'The sign-in link was sent to the account window.',
    'نقل الجلسات': 'Session Relay',
    'تكمل الجلسة في الحساب الآخر بالمحادثة نفسها بلا نسخ، أو بملخص مضغوط يوفّر نحو 95% من التوكنز. والقديمة تبقى، أو تُؤرشف إن اخترت.': 'The session carries on in the other account as the same conversation with nothing copied, or as a compact summary that saves about 95% of the tokens. The old one stays, or is archived if you choose.',
    'الجلسة': 'Session',
    'الحساب': 'Account',
    'الحجم': 'Size',
    'المشروع': 'Project',
    'مضغوط · Sonnet 5.5 · الأوفر': 'Compact · Sonnet 5.5 · most economical',
    'مضغوط · Opus 5.5 · الأقوى': 'Compact · Opus 5.5 · most capable',
    'مضغوط · نفس الموديل': 'Compact · same model',
    'إلى الحساب:': 'To account:',
    'نقل الجلسة': 'Move session',
    'اختر جلسة أولاً.': 'Select a session first.',
    '{0}\n\n': '{0}\n\n',
    'قبل الضغط: {0:,} توكن\nبعد الضغط: {1:,} توكن\n': 'Before: {0:,} tokens\nAfter: {1:,} tokens\n',
    'الموديل: {0} · الجهد: {1}': 'Model: {0} · Effort: {1}',
    'تم النقل': 'Moved',
    'يوجد في {0} نسخة سابقة من هذه الجلسة باسم «{1}» ({2}).':
        '{0} already has an earlier copy of this session, named “{1}” ({2}).',
    'هذه النسخة مؤرشفة، لذلك لا تظهر في قائمة الجلسات.': 'That copy is archived, so it does not show in the session list.',
    'الجلسة الأصلية استمرت بعدها، فالنسخة قديمة.': 'The original session kept going after that, so the copy is out of date.',
    'نقلها من جديد بملخص محدّث؟': 'Move it again with an up-to-date summary?',
    'نقل من جديد': 'Move again',
    'الجلسة «{0}» صارت في: {1}.': '“{0}” is now in: {1}.',
    '{0} جلسات صارت في: {1}.': '{0} sessions are now in: {1}.',
    'مكتبة الجلسات المشتركة': 'Shared session library',
    'تظهر عند فتح الحساب أو إعادة تشغيله.': 'They show when the account is opened or restarted.',
    'مستخدمة الآن في {0}': 'in use now in {0}',
    'هذه الجلسة تعمل الآن. لا تفتحها في حساب آخر حتى تنتهي.': 'This session is running now. Do not open it in another account until it finishes.',
    'كل جلسة Code تظهر في كل الحسابات بلا توكنز: المحادثة نفسها محفوظة مرة واحدة على جهازك. الحساب الرئيسي لا يُكتب فيه، والجلسة التي تحذفها أو تؤرشفها في حساب لا ترجع له.': 'Every Code session shows in every account at no token cost: the conversation itself is stored once on your PC. Main is never written to, and a session you delete or archive in an account does not come back there.',
    'اعرض كل جلسة في كل الحسابات': 'Show every session in every account',
    'التكلفة المكافئة بأسعار API': 'Equivalent cost at API prices',
    'ما تكلّفه نفس التوكنز لو دُفعت بأسعار API: كل نوع بسعره. للمقارنة بين الحسابات، وليست فاتورة.': 'What the same tokens would cost at API prices, each kind at its own price. For comparing accounts, not a bill.',
    'التكلفة المكافئة': 'Equivalent cost',
    '«قراءة الكاش» سياقٌ أُعيد استخدامه بنحو 5% من سعر الإدخال، لذلك يكبر الإجمالي بسرعة. التكلفة المكافئة تزن كل نوع بسعره.': '“Cache read” is reused context at about 5% of the input price, so the total grows fast. The equivalent cost weighs each kind by its price.',
    'نُسخت الجلسة إلى الحساب.': 'The session was copied to the account.',
    'هذه الجلسة موجودة في الحساب.': 'This session already exists in that account.',
    'هذه الجلسة محذوفة في الحساب الهدف.': 'This session was deleted in the target account.',
    '{0}\n\nأعيد تشغيل نافذة الحساب الآن لتظهر الجلسة؟': '{0}\n\nRestart the account window now to show the session?',
    '\n\nأعد تشغيل نافذة الحساب لتظهر الجلسة.': '\n\nRestart the account window to show the session.',
    'مضغوطة · {0:,} توكن': 'Compact · {0:,} tokens',
    'مضغوطة': 'Compact',
    '{0:,} توكن': '{0:,} tokens',
    'كل حساب يُفتح في نسخة معزولة من Claude Desktop، ويبقى الرئيسي محمياً.': 'Each account opens in an isolated copy of Claude Desktop; the main one stays protected.',
    'الرئيسي محمي  •  كل حساب معزول': 'Main protected  •  every account isolated',
    'محمي': 'Protected',
    'معزول': 'Isolated',
    "إغلاق نوافذ '{0}'؟ يبقى الحساب مسجّلاً.": "Close the windows of '{0}'? The account stays signed in.",
    "سيُحذف الحساب '{0}' وبياناته من الجهاز نهائياً. هل تريد المتابعة؟": "'{0}' and its data will be permanently deleted from this computer. Continue?",
})

# Glass redesign of dialogs and menus (2026-12-06).
EN.update({
    'حذف الحساب «{0}»؟': 'Delete the account “{0}”?',
    'يُحذف مجلد هذا الحساب المعزول من الجهاز: تسجيل الدخول والإعدادات والمحادثات المحفوظة فيه. لا يمكن التراجع. تبقى توكنز Claude Code الخاصة به في جدول التوكنز باسمه، وحسابك الرئيسي لا يتأثر.': "This isolated account's folder is deleted from this computer, with its sign-in, settings and saved conversations. This can't be undone. Its Claude Code tokens stay in the token table under its name, and your main account isn't affected.",
    '(محذوف)': '(deleted)',
    'حذف النسخة': 'Delete copy',
    'في {0} جلسة تعمل الآن. احذف النسخة بعد أن تنتهي، فنافذته تعيدها إن حُذفت الآن.': 'A session is answering in {0} right now. Delete the copy once it finishes: its window would put it back if it were deleted now.',
    'تُعاد نافذة {0} الآن لتختفي منها.': "{0}'s window restarts now so the copy leaves it.",
    'إغلاق النوافذ': 'Close windows',
    'حذف الحساب': 'Delete account',
    'حذف الحساب…': 'Delete account…',
    'عند الانتقال إلى حساب، تُصغَّر نوافذ الحسابات الأخرى.': "When you switch to an account, the other accounts' windows are minimized.",
    'مسح السجل': 'Clear history',
    'أنشئ أول وضع': 'Create your first mode',
    'الحسابات التي يفتحها': 'Accounts it opens',
    'لا مشاريع مرتبطة بعد. اربط مجلداً ليُكمل الطيار الآلي جلساته في حساب محدد.': 'No linked projects yet. Link a folder so autopilot continues its sessions in one account.',
    'لا حسابات أخرى للمزامنة إليها.': 'No other accounts to sync to.',
    'اكتب كلمة واضغط «بحث».': 'Type a word and press Search.',
    'يظهر هنا كل تشغيل للتسخين.': 'Each warm-up run shows up here.',
    'تظهر هنا أرقام كل حساب بعد قراءة السجلات.': "Each account's numbers show up here once the logs are read.",
})

# --- relay, settings, usage history, global shortcuts ---
EN.update({
    'نُقلت «{0}» إلى {1}.': 'Moved “{0}” to {1}.',
    'ملف الجلسة غير صالح.': 'The session file is not valid.',
    'وأُرشفت القديمة في {0}.': 'The old one was archived in {0}.',
    'وأُرشفت القديمة في {0}: تُعاد نافذته الآن لتختفي من قائمته.': 'The old one was archived in {0}: its window is restarting now so it leaves the list.',
    'وأُرشفت القديمة في {0}، وتختفي من قائمته عند إعادة تشغيله (فيه جلسة تعمل الآن).': 'The old one was archived in {0} and leaves its list when that window restarts (a session there is running now).',
    'القديمة في الحساب الرئيسي: أرشفها هناك بنفسك، فالأداة لا تكتب فيه.': 'The old one is in the main account: archive it there yourself, since the app never writes to it.',
    'لم تُؤرشف القديمة: ما زالت تعمل في {0}. أرشفها بنفسك بعد أن تنتهي.': 'The old one was not archived: it is still running in {0}. Archive it yourself once it finishes.',
    'أرشفة الجلسة القديمة بعد النقل': 'Archive the old session after moving',
    'تختفي القديمة من قائمة حسابها وتبقى في أرشيفه. يسري على نافذة النقل والطيار الآلي واختصار Ctrl+Alt+R.': 'The old one leaves its account’s list and stays in that account’s archive. Applies to the move window, autopilot and the Ctrl+Alt+R shortcut.',
    'تختفي من قائمة الحساب الذي كانت فيه وتبقى في أرشيفه، فلا تكملها في المكان الخطأ.': 'It leaves the list of the account it was in and stays in its archive, so you never carry on in the wrong place.',
    'تعذرت أرشفة القديمة: {0}': 'Could not archive the old one: {0}',
    'أُرشفت القديمة': 'Old one archived',
    'إرجاع القديمة': 'Bring the old one back',
    'وتعود القديمة من الأرشيف إلى قائمة {0}.': 'The old one also comes back from the archive into the list of {0}.',
    'تعود «{0}» من الأرشيف إلى قائمة {1}.': '“{0}” comes back from the archive into the list of {1}.',
    'إرجاع': 'Bring back',
    'تظهر في {0} عند إعادة تشغيله (فيه جلسة تعمل الآن).': 'It shows up in {0} when that window restarts (a session there is running now).',
    "حماية: لا نعيد تشغيل الحساب الرئيسي تلقائياً.": "Protection: the main account is never restarted automatically.",
    "أعد تشغيل نافذة الحساب لتظهر الجلسة.": "Restart the account window to see the session.",
    "إعادة تشغيل الحساب": "Restart account",
    "افتح الجلسة في تبويب Code واكتب «أكمل».": "Open the session in the Code tab and type “continue”.",
    "حماية: لا نكتب في الحساب الرئيسي.": "Protection: nothing is written into the main account.",
    "لم يفتحها {0} تلقائياً. في تبويب Code عنده، استخدم زر استيراد جلسات Claude Code (Import … CLI sessions).": "{0} did not open it by itself. In its Code tab, use the button that imports Claude Code sessions (Import … CLI sessions).",
    "جارٍ فتحها في الحساب الآخر…": "Opening it in the other account…",
    'أو انقلها الآن بملخص مضغوط.': 'Or move it now as a compact summary.',
    "الجلسة نفسها كاملة · بلا نسخ": "Same session, in full · nothing copied",
    "نُقلت «{0}» إلى {1} وفُتحت هناك.": "Moved “{0}” to {1} and opened it there.",
    "الجلسة نفسها": "Same session",
    "الجلسة «{0}» مفتوحة الآن في {1}.": "“{0}” is now open in {1}.",
    "الجلسة مفتوحة الآن هناك. اكتب «أكمل» لتتابع.": "It is open there now. Type “continue” to carry on.",
    "ما زالت مفتوحة في {0} أيضاً: أكملها في {1} فقط حتى لا تتفرّع.": "It is still open in {0} too: carry on in {1} only, so it does not split.",
    "فتح الموجودة": "Open the existing one",
    "ستكمل «{0}» في {1}: المحادثة نفسها كاملة، بلا نسخ.": "“{0}” will carry on in {1}: the same conversation in full, nothing copied.",
    "أول رسالة هناك تقرأها كلها (نحو {0:,} توكن).": "Its first message there re-reads all of it (about {0:,} tokens).",
    "الجلسة «{0}» تعمل الآن في {1}. انتظر حتى تنتهي أو أوقفها، ثم انقلها.": "“{0}” is running in {1} right now. Wait for it to finish or stop it, then move it.",
    "الطرفية": "the terminal",
    "رقم الجلسة غير صالح.": "Invalid session ID.",
    "لم يتم العثور على سجل المحادثة المحلي (.jsonl) لهذه الجلسة.": "The local conversation file (.jsonl) for this session was not found.",
    'ابحث بالاسم أو المشروع أو الحساب': 'Search by name, project or account',
    'معاينة وتعديل': 'Preview & edit',
    'هذا ما سيبدأ به الحساب الجديد. عدّله إن أردت، ثم انقل.': 'This is what the other account starts from. Edit it if you like, then move.',
    'رجوع': 'Back',
    'اختر جلسة من القائمة.': 'Pick a session from the list.',
    'الجلسة «{0}» إلى {1}': '“{0}” to {1}',
    'تم': 'Done',
    'الإعدادات': 'Settings',
    'سجل الاستهلاك': 'Usage history',
    'داخل البرنامج\n• F5: تحديث الاستهلاك\n• Ctrl+N: إضافة حساب\n• Ctrl+Shift+R: نقل الجلسات\n• Ctrl+F: الشريط العائم\n• Ctrl+H: سجل الاستهلاك\n• Ctrl+,: الإعدادات\n\nمن أي مكان\n• Ctrl+Alt+1…9: الحساب بترتيبه\n• Ctrl+Alt+0: الحساب الأنسب الآن\n• Ctrl+Alt+F: الشريط العائم':
        'In the app\n• F5: refresh usage\n• Ctrl+N: add account\n• Ctrl+Shift+R: move sessions\n• Ctrl+F: floating bar\n• Ctrl+H: usage history\n• Ctrl+,: settings\n\nFrom anywhere\n• Ctrl+Alt+1…9: account by its order\n• Ctrl+Alt+0: best account now\n• Ctrl+Alt+F: floating bar',
    'لا توجد جلسات Code على هذا الجهاز بعد.': 'No Code sessions on this computer yet.',
    'افتح تبويب Code فيه أولاً': 'Open its Code tab first',
    'نحو {0:,} توكن بدل {1:,}': 'About {0:,} tokens instead of {1:,}',
    'نحو {0:,} توكن': 'About {0:,} tokens',
    'اختر حساباً غير الحساب الذي فيه الجلسة.': 'Pick an account other than the one the session is in.',
    'الملخص فارغ.': 'The summary is empty.',
    'افتح تبويب Code في {0} مرة واحدة، ثم انقل إليه.': 'Open the Code tab in {0} once, then move to it.',
    'ستبدأ «{0}» في {1} بملخص مضغوط.': '“{0}” will continue in {1} from a compact summary.',
    'نقل جلسة إلى هذا الحساب': 'Move a session here',
    'تفعيل الاختصارات العامة': 'Enable system-wide shortcuts',
    '{0}\nمن الحصة الأسبوعية: {1:.1f}%\nأعلى نافذة 5 ساعات: {2:.0f}%': '{0}\nOf the weekly quota: {1:.1f}%\n5-hour peak: {2:.0f}%',
    'الاستهلاك اليومي • آخر 14 يوماً': 'Daily usage • last 14 days',
    'لا توجد بيانات بعد. يُسجَّل الاستهلاك تلقائياً مع كل تحديث.': 'No data yet. Usage is recorded automatically with every refresh.',
    'آخر 7 أيام': 'Last 7 days',
    'متوسط يوم الاستخدام': 'Average active day',
    'أعلى يوم': 'Busiest day',
    'عام': 'General',
    'الاستهلاك': 'Usage',
    'التحديث التلقائي': 'Auto refresh',
    'كل {0} دقائق': 'Every {0} minutes',
    'كل {0} دقيقة': 'Every {0} minutes',
    'يبطؤ تلقائياً إلى كل {0} دقيقة والبرنامج في الخلفية، والحسابات المغلقة كل {1} دقيقة.':
        'Slows to every {0} minutes while the app is in the background; closed accounts every {1} minutes.',
    'الطريقة الافتراضية': 'Default method',
    'اختصارات من أي مكان': 'Shortcuts from anywhere',
    'الحساب بترتيبه': 'Account by its order',
    'الحساب الأنسب الآن': 'Best account now',
    'محجوزة لبرنامج آخر أو للوحة المفاتيح: {0}': 'Taken by another app or the keyboard layout: {0}',
    'النسب من الحصة الأسبوعية لكل حساب. تبقى البيانات على جهازك فقط.': 'Shares of each account’s weekly quota. The data stays on this computer.',
})

# --- relay size, move log, notifications, notes, start-up ---
EN.update({
    'خفيف · الأوفر': 'Light · cheapest',
    'متوازن · موصى به': 'Balanced · recommended',
    'مفصّل · الأدق': 'Detailed · most accurate',
    'حجم الملخص:': 'Summary size:',
    'سجل النقل': 'Move log',
    'جارٍ تجهيز الملخص…': 'Preparing the summary…',
    'لم تُضغط هذه الجلسة من قبل: لأدق نقل اكتب /compact فيها أولاً إن بقي في حسابها رصيد.':
        'This session was never compacted: for the most accurate move, type /compact in it first if its account still has quota.',
    'حذف النسخة المنقولة لا يمسّ الجلسة الأصلية.': 'Deleting a moved copy never touches the original session.',
    'من': 'From',
    'إلى': 'To',
    'الطريقة': 'Method',
    'التاريخ': 'Date',
    'لم تُنقل أي جلسة بعد.': 'Nothing has been moved yet.',
    'حذف النسخة المنقولة': 'Delete moved copy',
    'نسخة كاملة': 'Full copy',
    'خفيف': 'Light',
    'متوازن': 'Balanced',
    'مفصّل': 'Detailed',
    'مضغوط': 'Compact',
    'حُذفت النسخة': 'Copy deleted',
    'ستُحذف نسخة «{0}» من الحساب الذي نُقلت إليه. الجلسة الأصلية تبقى كما هي.':
        'The copy of “{0}” will be removed from the account it was moved to. The original session stays as it is.',
    '{0} وصل إلى حده': '{0} hit its limit',
    'الجلسة «{0}» توقفت، ولا يوجد حساب آخر برصيد الآن.': '“{0}” stopped and no other account has quota right now.',
    'الجلسة «{0}» توقفت. اضغط هنا لنقلها إلى {1} وإكمالها.': '“{0}” stopped. Click here to move it to {1} and continue.',
    '{0} متاح من جديد': '{0} is available again',
    'تجدد الحد، والمستخدم الآن %{0:.0f}.': 'The limit reset; {0:.0f}% used now.',
    'استُهلك %{0:.0f} من حد {1}.': '{0:.0f}% of the {1} limit used.',
    'الأنسب الآن: {0}.': 'Best now: {0}.',
    '{0} قريب من الحد': '{0} is close to its limit',
    'إشعارات الحد: قرب الحد، وتوقف جلسة، وعودة الرصيد': 'Limit notifications: near the limit, a stopped session, quota back',
    'التشغيل مع Windows (في الخلفية بجانب الساعة)': 'Start with Windows (quietly in the tray)',
    'التحقق من وجود إصدار جديد مرة يومياً': 'Check for a new version once a day',
    'إصدار جديد: {0}': 'New version: {0}',
    'اضغط هنا لفتح صفحة التحميل.': 'Click here to open the download page.',
    'ملاحظة على الحساب': 'Account note',
    'كلمة أو كلمتان تظهران على البطاقة، مثل «شخصي» أو «عميل X»:': 'A word or two shown on the card, like “Personal” or “Client X”:',
    'اللغة': 'Language',
})

# --- autopilot, forecast, work modes, search, PIN, backup, welcome guide --- #
EN.update({
    'انقل جلستي الحالية الآن': 'Move my current session now',
    'الجلسة «{0}» توقفت في {1}. ستُنقل إلى {2} وتُفتح هناك خلال {3} ثوانٍ.': '“{0}” stopped on {1}. It moves to {2} and opens there in {3} seconds.',
    'الجلسة «{0}» توقفت في {1}. انقلها إلى {2} وأكمل من حيث وقفت؟': '“{0}” stopped on {1}. Move it to {2} and continue where you left off?',
    'انقلها الآن': 'Move it now',
    'وصل للحد': 'Limit reached',
    'انقل وأكمل': 'Move & continue',
    'ليس الآن': 'Not now',
    'ملخص الأسبوع': 'Your week',
    'أوضاع العمل': 'Work modes',
    'إدارة الأوضاع…': 'Manage modes…',
    '{0}: ينتهي تسجيل الدخول قريباً': '{0}: sign-in expires soon',
    'يبقى {0} يوم. اضغط هنا لفتح الحساب فيتجدد تلقائياً.': '{0} days left. Click here to open the account and it renews by itself.',
    'البحث في المحادثات': 'Search conversations',
    'مزامنة الإعداد بين الحسابات': 'Sync setup across accounts',
    'دليل البداية': 'Getting started',
    'الآن': 'now',
    'ينفد {0} بهذا المعدل': 'Runs out {0} at this pace',
    'آخر 7 أيام: {0} عملية نقل': 'Moves in the last 7 days: {0}',
    'إزالة': 'Uninstall',
    'إزالة {0}': 'Uninstall {0}',
    'الإزالة متاحة للنسخة المثبتة فقط.': 'Uninstall is only available in the installed version.',
    'سيُحذف البرنامج واختصاراته من هذا الجهاز.': 'The app and its shortcuts will be removed from this PC.',
    'احذف حساباتي وإعداداتي أيضاً': 'Also delete my accounts and settings',
    'حول': 'About',
    'للاقتراحات أو المشاكل، تواصل معي.': 'Ideas or problems? Reach me here.',
    'تم نسخ {0}': 'Copied {0}',
    'طريقة عرض الوقت': 'Clock format',
    'وقت مختلف لكل حساب': 'A different time for each account',
    'وزّع الأوقات': 'Spread the times',
    'يبدأ من الوقت أعلاه ويضع ساعة بين كل حساب والذي يليه، فيتجدد حد كل حساب في وقت مختلف.': "Starts at the time above and puts one hour between each account and the next, so each account's limit renews at a different time.",
    'الوقت الافتراضي:': 'Default time:',
    'تبدأ النافذة {0} وتتجدد {1}': 'Window starts {0}, renews {1}',
    'تتجدد {0}': 'renews {0}',
    'زر الإغلاق يُبقي البرنامج بجانب الساعة بدل الخروج': 'Closing the window keeps the app in the tray',
    'عرض دليل البداية': 'Show the getting-started guide',
    # --- an account's own picture --- #
    'صورة الحساب…': 'Account picture…',
    'إرجاع الصورة الأصلية': 'Use the original picture',
    'اختر صورة للحساب': 'Choose a picture for this account',
    'الصور': 'Images',
    'تعذّر فتح هذه الصورة.': 'This picture could not be opened.',
    'تعذّر حفظ الصورة.': 'The picture could not be saved.',
    'ذكّرني قبل انتهاء تسجيل الدخول بثلاثة أيام': 'Remind me three days before a sign-in expires',
    'ملخص أسبوعي كل يوم اثنين': 'Weekly summary every Monday',
    'أيقونة الساعة تعرض رصيد الحساب الأنسب': "Tray icon shows the best account's remaining quota",
    'مسح سجل الاستهلاك': 'Clear usage history',
    'النقل والطيار الآلي': 'Relay & autopilot',
    'ربط مجلد بحساب': 'Bind a folder to an account',
    'إلغاء الربط': 'Unbind',
    'الاختصارات': 'Shortcuts',
    'الأمان والنسخ': 'Security & backup',
    'إزالة الرمز': 'Remove PIN',
    'تصدير…': 'Export…',
    'استيراد…': 'Import…',
    'سيُحذف سجل الاستهلاك اليومي لكل الحسابات. هل تريد المتابعة؟': 'The daily usage history of every account will be deleted. Continue?',
    'اختر مجلد المشروع': 'Choose the project folder',
    'الحساب الذي تكمل فيه جلسات هذا المشروع:': "Account that continues this project's sessions:",
    'تصدير الإعدادات': 'Export settings',
    'استيراد الإعدادات': 'Import settings',
    'استُوردت الإعدادات.': 'Settings imported.',
    'بعد {0}س {1}د': 'in {0}h {1}m',
    'بعد {0} دقيقة': 'in {0} min',
    'لا تكفي البيانات بعد': 'Not enough data yet',
    'يكفي حتى التجديد': 'Lasts until the reset',
    'يتجدد 5 ساعات': '5-hour reset',
    'يتجدد الأسبوعي': 'Weekly reset',
    'التوقع': 'Forecast',
    'وفّرت نحو {0:,} توكن': 'Saved about {0:,} tokens',
    'الأكثر استهلاكاً: {0}': 'Busiest: {0}',
    'نبّهني عند': 'Alert me at',
    'حجم الملخص': 'Summary size',
    'الطيار الآلي': 'Autopilot',
    'حين تتوقف جلسة عند الحد، تُنقل إلى الحساب الأنسب (أو حساب مشروعها) وتُفتح لتكمل منها.': "When a session stops at its limit, it moves to the best account (or its project's account) and opens there so you can continue.",
    'عند توقف جلسة': 'When a session stops',
    'لا تفعل شيئاً': 'Do nothing',
    'اسألني بنافذة صغيرة': 'Ask me in a small card',
    'انقلها تلقائياً بعد عدّ تنازلي': 'Move it automatically after a countdown',
    'العدّ التنازلي': 'Countdown',
    'مشاريع مرتبطة بحسابات': 'Projects bound to accounts',
    'مفاتيح التعديل': 'Modifier keys',
    'قفل برمز PIN': 'PIN lock',
    'يُطلب الرمز لفتح البرنامج وللتبديل بين الحسابات بعد عودته من الخلفية.': 'The PIN is asked to open the app, and to switch accounts after it comes back from the background.',
    'نسخة احتياطية للإعدادات': 'Settings backup',
    'الأسماء والألوان والملاحظات وأوضاع العمل والمشاريع المرتبطة والتفضيلات. لا تحوي أي بيانات دخول ولا رمز PIN.': 'Names, colours, notes, work modes, bound projects and preferences. It holds no sign-in data and no PIN.',
    'القفل مفعّل.': 'Lock is on.',
    'القفل غير مفعّل.': 'Lock is off.',
    'تغيير الرمز': 'Change PIN',
    'تعيين رمز': 'Set PIN',
    'مُسح سجل الاستهلاك.': 'Usage history cleared.',
    'حدّث الاستهلاك لتظهر مواعيد التجديد.': 'Refresh usage to see the reset times.',
    'مواعيد التجديد والتوقع': 'Resets and forecast',
    '{0} ثوانٍ': '{0} seconds',
    '{0} ثانية': '{0} seconds',
    'حُفظت الإعدادات في:\n{0}': 'Settings saved to:\n{0}',
    'تعذر الاستيراد': 'Import failed',
    'هذا الملف ليس نسخة إعدادات من Cladx Switcher.': 'This file is not a Cladx Switcher settings backup.',
    'تعذر الحفظ': 'Could not save',
    'MCP: {0}  ·  الإضافات: {1}': 'MCP: {0}  ·  Extensions: {1}',
    'إلغاء': 'Cancel',
    'مزامنة': 'Sync',
    'فتح الوضع': 'Open mode',
    'حذف': 'Delete',
    'مثلاً: العمل': 'e.g. Work',
    'حفظ الوضع': 'Save mode',
    'مثلاً: صفحة الدفع': 'e.g. checkout page',
    'داخل نص المحادثات': 'Inside conversation text',
    'بحث': 'Search',
    '{0} جلسة في كل الحسابات.': '{0} sessions across all accounts.',
    'فتح حسابها': 'Open its account',
    'نقلها إلى حساب آخر': 'Move to another account',
    'جارٍ البحث…': 'Searching…',
    'أعد كتابة الرمز': 'Type the PIN again',
    'تأكيد': 'Confirm',
    'أهلاً بك في Cladx Switcher': 'Welcome to Cladx Switcher',
    'اختصارات من أي مكان (Ctrl+Alt+1…9، و0 للأنسب، وR لنقل جلستك الحالية)': 'Shortcuts from anywhere (Ctrl+Alt+1…9, 0 for the best account, R to move your current session)',
    'التالي': 'Next',
    'انسخ خوادم MCP والإضافات مرة واحدة': 'Copy MCP servers and extensions once',
    'الإضافة فقط: ما في الحساب الهدف يبقى كما هو. إعدادات Claude Code (CLAUDE.md والمهارات والإعدادات) مشتركة أصلاً بين كل الحسابات.': 'Add-only: what the target account already has stays as it is. Claude Code settings (CLAUDE.md, skills, settings) are already shared by every account.',
    'من الحساب:': 'From account:',
    'إلى الحسابات:': 'To accounts:',
    'تمت المزامنة': 'Synced',
    'افتح مجموعة حسابات بضغطة': 'Open a group of accounts in one click',
    'مثلاً «العمل» يفتح MAX وTEAM معاً، و«شخصي» يفتح الرئيسي فقط.': 'For example “Work” opens MAX and TEAM together, and “Personal” opens only the main account.',
    'اسم الوضع:': 'Mode name:',
    'ابحث في كل الحسابات مرة واحدة': 'Search every account at once',
    'المقطع': 'Excerpt',
    '{0} نتيجة.': '{0} results.',
    'لا نتائج.': 'No results.',
    'شغّل كل حسابات Claude Desktop معاً: Pro وMax وTeam وغيرها، كل حساب في نافذة معزولة. ترى رصيد كل حساب، وتنتقل للأنسب بضغطة، وإذا امتلأ حساب تكمل جلستك في غيره من حيث وقفت.': "Run all your Claude Desktop accounts together: Pro, Max, Team and more, each in its own isolated window. See every account's quota, jump to the best one in one click, and when an account fills up, your session continues on another one right where you stopped.",
    'أضف حساباتك': 'Add your accounts',
    'حسابك الحالي هو «الرئيسي» ويبقى محمياً. أضف كل حساب آخر مرة واحدة، وسجّل دخوله في نافذته. لا خروج، ولا تعارض، ولا مشاركة لبيانات الدخول بين الحسابات.': 'Your current account is “Main” and stays protected. Add each other account once and sign in to it in its own window. No sign-outs, no conflicts, and no sign-in data shared between accounts.',
    'بعد إضافة الحسابات، «مزامنة الإعداد» في قائمة الأدوات تنسخ خوادم MCP والإضافات إليها.': 'After adding accounts, “Sync setup” in the Tools menu copies MCP servers and extensions to them.',
    'اختر مستوى الأتمتة': 'Choose how much to automate',
    'عند توقف جلسة عند الحد': 'When a session hits its limit',
    'ابدأ': 'Start',
    'الحساب {0}: مفتوح، أغلقه ثم أعد المحاولة': '{0}: open, close it and try again',
    'الحساب {0}: أُضيف {1} خادم MCP و{2} إضافة': '{0}: added {1} MCP servers and {2} extensions',
    'الحساب {0}: محدّث مسبقاً': '{0}: already up to date',
    'اكتب اسماً واختر حساباً واحداً على الأقل.': 'Type a name and pick at least one account.',
    'الرمز من 4 إلى 8 أرقام.': 'The PIN is 4 to 8 digits.',
    'رمز غير صحيح.': 'Wrong PIN.',
    'أغلقه أولاً': 'Close it first',
    'الرمزان غير متطابقين.': 'The PINs do not match.',
    'اختر رمزاً من 4 إلى 8 أرقام': 'Choose a PIN of 4 to 8 digits',
    'أدخل رمز PIN': 'Enter your PIN',
})

# --- motion --- #
EN.update({
    'حركة الواجهة والتأثيرات': 'Interface motion and effects',
    'مطفأة لأن «تأثيرات الحركة» مطفأة في إعدادات Windows.': 'Off because "Animation effects" is off in Windows settings.',
})

# --- scheduled warm-up --- #
EN.update({
    'التسخين المجدول': 'Scheduled warm-up',
    'ابدأ نافذة الخمس ساعات مبكراً': 'Start the 5-hour window early',
    'في الوقت المحدد يرسل كل حساب مختار رسالة قصيرة جداً، فتبدأ نافذة الخمس ساعات وأنت نائم وتتجدد أبكر حين تبدأ العمل.': 'At the set time each chosen account sends one very short message, so its 5-hour window starts while you sleep and renews sooner once you start working.',
    'تشغيل التسخين المجدول': 'Turn on scheduled warm-up',
    'الوقت:': 'Time:',
    'الإثنين': 'Mon',
    'الثلاثاء': 'Tue',
    'الأربعاء': 'Wed',
    'الخميس': 'Thu',
    'الجمعة': 'Fri',
    'السبت': 'Sat',
    'الأحد': 'Sun',
    'أيقظ الكمبيوتر من السكون للتشغيل': 'Wake the computer from sleep to run',
    'الحسابات:': 'Accounts:',
    'كل الحسابات المعزولة (ومنها ما يُضاف لاحقاً)': 'All isolated accounts (including ones added later)',
    'الرئيسي: لا يُضمّن إلا إذا اخترته': 'Main: included only if you tick it',
    'الرسالة:': 'Message:',
    'بعد دقيقة من انتهاء نافذة الخمس ساعات في أي حساب مختار، إن لم تكتب فيه بنفسك، يرسل الحساب الرسالة فتبدأ نافذة جديدة فوراً. يعمل ما دام البرنامج مفتوحاً (ولو مصغّراً بجانب الساعة)، ويلحق بما فاته حين يعود الكمبيوتر من السكون.': "One minute after a chosen account's 5-hour window ends, unless you wrote in it yourself, the account sends the message, so a new window starts right away. Works while the app is open (also minimized to the tray) and catches up when the PC wakes from sleep.",
    'سيُرسَل: «{0}» مع طلب الرد بـ «{1}» فقط، بأرخص نموذج ({2}) ودون أدوات.': 'Sends «{0}» and asks for «{1}» only as the reply, with the cheapest model ({2}) and no tools.',
    'مواعيد ثابتة': 'Fixed times',
    'تلقائي بعد كل خمس ساعات': 'Auto, after every 5 hours',
    'تشغيل التسخين التلقائي': 'Turn on auto warm-up',
    'التسخين التلقائي متوقف': 'Auto warm-up is off',
    'التالي: {0}': 'Next: {0}',
    'حُفظ: يعمل التسخين التلقائي ما دام البرنامج مفتوحاً': 'Saved: auto warm-up runs while the app is open',
    'حُفظ: التسخين متوقف': 'Saved: warm-up is off',
    'بلغ حد الاستخدام': 'Usage limit reached',
    'مؤسسة الحساب أوقفت Claude Code لاشتراكه': "The account's organization turned Claude Code off for its plan",
    'التسخين المجدول متوقف': 'Scheduled warm-up is off',
    'التشغيل القادم: {0}': 'Next run: {0}',
    'آخر تشغيل:': 'Last run:',
    'النتيجة': 'Result',
    'الوقت': 'Time',
    'جرّب الآن': 'Test now',
    'حفظ': 'Save',
    'اختر حساباً واحداً على الأقل.': 'Pick at least one account.',
    'اختر يوماً واحداً على الأقل.': 'Pick at least one day.',
    'سيُرسل كل حساب من هذه الحسابات رسالة حقيقية الآن، فتبدأ نافذة الخمس ساعات فيه:\n{0}\n\nمتابعة؟': 'Each of these accounts will send a real message now, which starts its 5-hour window:\n{0}\n\nContinue?',
    'جارٍ الإرسال… قد يستغرق دقيقة': 'Sending… this can take a minute',
    'جارٍ الحفظ…': 'Saving…',
    'حُفظ وسُجّلت المهمة في مجدول Windows': 'Saved, and the task is registered in Windows Task Scheduler',
    'حُفظ وأُزيلت المهمة المجدولة': 'Saved, and the scheduled task was removed',
    'خطأ: {0}': 'Error: {0}',
    'غير مسجّل الدخول': 'Signed out',
    'انتهى تسجيل الدخول — افتح الحساب مرة': 'Sign-in expired — open the account once',
    'لم يُعثر على Claude Code CLI': 'Claude Code CLI not found',
    'انتهت المهلة': 'Timed out',
    'فشل': 'Failed',
    'تخطّي': 'Skipped',
})

# --- token usage --- #
EN.update({
    'استهلاك التوكنز': 'Token usage',
    'كم توكن استهلك كل حساب في Claude Code': 'Tokens each account has used in Claude Code',
    'من سجلات جلسات Code على هذا الجهاز. المحادثات العادية خارج تبويب Code لا تحفظ أرقام التوكنز، فلا تُحسب هنا.': 'From the Code session transcripts on this computer. Regular chats outside the Code tab keep no token numbers, so they are not counted here.',
    'اليوم': 'Today',
    'آخر 30 يوماً': 'Last 30 days',
    'الكل': 'All time',
    'الإجمالي لكل الحسابات': 'Total, all accounts',
    'ردود Claude (المُخرَج)': "Claude's replies (output)",
    'عدد الردود': 'Replies',
    'الإجمالي': 'Total',
    'النسبة': 'Share',
    'الإدخال': 'Input',
    'المُخرَج': 'Output',
    'كتابة الكاش': 'Cache write',
    'قراءة الكاش': 'Cache read',
    'الردود': 'Replies',
    '«قراءة الكاش» سياقٌ أُعيد استخدامه، وكلفته أقل بكثير من بقية الأنواع؛ لذلك يكبر الإجمالي بسرعة.': '"Cache read" is context that was reused; it costs far less than the other kinds, which is why the total grows so fast.',
    'تحديث': 'Refresh',
    'جارٍ قراءة سجلات الجلسات… أول مرة قد تستغرق دقيقة، وبعدها ثوانٍ.': 'Reading the session transcripts… the first time can take a minute, then seconds.',
    'تعذرت القراءة: {0}': 'Could not read: {0}',
    'كل الحسابات': 'All accounts',
    'جلسات من الطرفية (خارج الحسابات)': 'Terminal sessions (no account)',
    'جلسات Claude Code التي بدأت من سطر الأوامر لا تتبع ملف حساب، فلا تدخل في الإجمالي.': 'Claude Code sessions started from the command line belong to no account profile, so they are not in the total.',
})

# --- subscription dates --- #
EN.update({
    'ينتهي اليوم.': 'Ends today.',
    'يبقى {0} يوم.': '{0} days left.',
    '{0}: الاشتراك ينتهي قريباً': '{0}: plan ends soon',
    'تاريخ انتهاء الاشتراك': 'Plan end date',
    'إذا كنت تعرف متى ينتهي اشتراك هذا الحساب (مثلاً اشتراك مشترى لمدة محددة)، اكتب التاريخ بصيغة YYYY-MM-DD. اتركه فارغاً ليعود البرنامج إلى تاريخ claude.ai.': "If you know when this account's plan ends (for example a plan bought for a fixed term), type the date as YYYY-MM-DD. Leave it empty to go back to claude.ai's date.",
    'تاريخ غير صالح': 'Invalid date',
    'اكتب التاريخ هكذا: 2026-12-31': 'Type the date like this: 2026-12-31',
    'ذكّرني قبل انتهاء الاشتراك بثلاثة أيام': 'Remind me three days before a plan ends',
    'الدفع متأخر — الاشتراك معلّق': 'Payment overdue — plan on hold',
    'الاشتراك غير مدفوع': 'Plan unpaid',
    'انتهت التجربة': 'Trial ended',
    'انتهى الاشتراك': 'Plan ended',
    'الاشتراك': 'Plan',
    'التجربة': 'Trial',
    'انتهى': 'Ended',
    'ينتهي': 'ends',
    'يتجدد': 'renews',
    'يوم للتجربة': 'days of trial',
    'يوم للاشتراك': 'days of plan',
    'الحسابات المنتهية والمجانية': 'Ended and free accounts',
    'أسفل القائمة، باهتة': 'At the bottom, faded',
    'مخفية': 'Hidden',
    'مثل أي حساب': 'Like any account',
    'حساب انتهى اشتراكه أو تجربته، أو خطته مجانية (بلا Claude Code). لا يُرشَّح «الأنسب الآن» ولا ينقل إليه الطيار الآلي في كل الحالات. يتغيّر مكان بطاقته فقط: جلساته وتوكنزه وسجل استهلاكه تبقى كما هي.': 'An account whose plan or trial ended, or whose plan is Free (no Claude Code). In every case it is never "Best now" and autopilot never moves work to it. Only where its card goes changes: its sessions, tokens and usage history stay as they are.',
    'حسابات منتهية أو مجانية: {0}': 'Ended or free accounts: {0}',
    'ظاهرة الآن': 'shown now',
    'إظهار': 'Show',
    'إخفاء': 'Hide',
    'يوم للتجديد': 'days to renewal',
    'تاريخ الاشتراك يُقرأ عند إغلاق نافذة هذا الحساب':
        "The plan date is read once this account's window is closed",
    'claude.ai طلب تحققاً مؤقتاً، ويُعاد قراءة تاريخ الاشتراك خلال دقائق':
        'claude.ai asked for a brief check; the plan date is read again in a few minutes',
    'اختر في نافذته: {0} (الموديل والجهد الذي كانت تعمل به).':
        'Pick this in its window: {0} (the model and effort it was running on).',
})

EN.update({
    'خيارات الحساب': 'Account options',
    'تخطي': 'Skip',
    'يمكنك فتحه لاحقاً من «دليل البداية» في قائمة الأدوات': 'You can open it later from Getting started in the Tools menu',
    'اعرف متى ينفد الحد، وانتقل قبله': 'See when a limit runs out, and move first',
    'في بطاقة كل حساب حلقتان: حد الـ 5 ساعات والحد الأسبوعي. الأخضر يعني أن المتبقي كثير، والبرتقالي أنه يقل، والأحمر أن الحد قارب على الامتلاء.': 'Each account card has two rings: the 5-hour limit and the weekly limit. Green means plenty is left, orange that it is getting low, and red that the limit is nearly full.',
    'الشريط أعلى النافذة يرشّح دائماً الحساب صاحب أكبر رصيد، و«الانتقال إلى…» يفتح نافذته. وإذا توقفت جلسة Claude Code عند الحد، ينقلها التطبيق إلى حساب فيه رصيد لتكمل من حيث وقفت.': 'The bar at the top always suggests the account with the most left, and “Switch to…” opens its window. If a Claude Code session stops at a limit, the app moves it to an account with room, so you carry on where you stopped.',
})

# --- today row, command palette, renewal reminder --- #
EN.update({
    'انتظر التجديد': 'Wait for renewal',
    '• Ctrl+K: أوامر سريعة': '• Ctrl+K: Quick commands',
    'اضغط هنا لتكمل «{0}» فيه.': 'Click here to continue “{0}” there.',
    'جاهز الآن: {0}  •  أقرب تجديد {1}': 'Ready now: {0}  •  next renewal {1}',
    'لا حساب جاهز الآن  •  أقرب تجديد {0}': 'No account ready now  •  next renewal {0}',
    'جاهز الآن: {0}': 'Ready now: {0}',
    'لا حساب جاهز الآن': 'No account ready now',
    'وقبل ذلك، حين يقترب حساب من حده وفيه جلسة تعمل، يعرض عليك نقلها قبل أن تتوقف.': 'And before that, when an account nears its limit while a session works there, it offers to move it before it stops.',
    'أفلت هنا لنقلها': 'Drop here to move it',
    'أوامر سريعة  (Ctrl+K)': 'Quick commands  (Ctrl+K)',
    'الحساب {0} · {1}: يتجدد {2} (المستخدم %{3:.0f})': '{0} · {1}: renews {2} ({3:.0f}% used)',
    'الجلسة «{0}» في {1} أصلاً.': '“{0}” is already on {1}.',
    'أوامر سريعة': 'Quick commands',
    'اكتب اسم حساب أو أمر أو جلسة…': 'Type an account, a command or a session…',
    'لا شيء يطابق ما كتبت.': 'Nothing matches what you typed.',
    'نقل «{0}»': 'Move “{0}”',
    'نقل جلسة إلى {0}': 'Move a session to {0}',
    'اسحب جلسة إلى بطاقة حساب لنقلها، أو اضغطها لخيارات النقل': 'Drag a session onto an account card to move it, or click it for move options',
    'لا جلسات Code حديثة': 'No recent Code sessions',
    'التجديدات خلال 24 ساعة': 'Renewals in the next 24 hours',
    'لا تجديد خلال 24 ساعة': 'Nothing renews in 24 hours',
})


# Claude Desktop not on this PC (claude_finder)
EN.update({
    'تطبيق Claude Desktop غير مثبت على هذا الجهاز. كل حساب يفتح فيه، فثبّته أو حدّد مكانه.': 'Claude Desktop is not installed on this PC. Every account opens in it, so install it or show where it is.',
    'تطبيق Claude Desktop غير مثبت': 'Claude Desktop is not installed',
    'ثبّت Claude': 'Install Claude',
    'جارٍ التثبيت…': 'Installing…',
    'حدّد مكانه': 'Locate it',
    'ابحث مرة ثانية': 'Search again',
    'وجدنا Claude Desktop. يمكنك فتح حساباتك الآن.': 'Claude Desktop found. You can open your accounts now.',
    'لم يكتمل تثبيت Claude Desktop. جرّب مرة ثانية أو ثبّته من موقعه.': 'Claude Desktop did not finish installing. Try again, or install it from its website.',
    'ما زال Claude Desktop غير موجود.': 'Claude Desktop is still not found.',
    'يُثبَّت Claude Desktop في نافذة ويندوز المفتوحة. وافق على الشروط هناك إن طُلب منك، وسنكمل تلقائياً عند انتهائه.': 'Claude Desktop is installing in the Windows window that opened. Accept the terms there if asked; we carry on by ourselves when it finishes.',
    'فُتحت صفحة تحميل Claude. ثبّته ثم ارجع هنا، وسنجده تلقائياً.': 'The Claude download page is open. Install it, then come back here: we find it by ourselves.',
    'اختر ملف claude.exe': 'Choose claude.exe',
    'هذا ليس تطبيق Claude Desktop. اختر claude.exe من مجلد تثبيت Claude Desktop، وليس Claude Code.': 'That is not the Claude Desktop app. Choose claude.exe from the Claude Desktop install folder, not Claude Code.',
})

EN.update({    # relay that waits, the corner card's account picker, window name tags, recent sessions
    'تابع من حيث توقفت': 'Continue where you left off',
    'انقلها عند انتهائها': 'Move when it finishes',
    'بانتظار انتهاء الجلسة': 'Waiting for the session to finish',
    'الجلسة «{0}» تعمل الآن في {1}. ستنتقل إلى {2} كاملة وحدها حين تنتهي من ردّها.': '“{0}” is running in {1}. It moves to {2} in full by itself as soon as it finishes its answer.',
    'أُلغي النقل المنتظر': 'Waiting move cancelled',
    'الجلسة «{0}» ما زالت تعمل بعد ساعات. انقلها بنفسك حين تنتهي.': '“{0}” is still running after hours. Move it yourself when it finishes.',
    'الجلسة «{0}» تعمل الآن في {1}. «انقلها عند انتهائها» ينقلها كاملة وحدها حين تنتهي من ردّها، أو اختر ملخصاً مضغوطاً لتنقلها الآن.': '“{0}” is running in {1} right now. “Move when it finishes” moves it in full by itself once it finishes its answer, or pick a compact summary to move it now.',
    'اسم الحساب على نافذة Claude الخاصة به': "The account's name on its Claude window",
    'يسري على نافذة النقل والطيار الآلي وبطاقة الإشعار والسحب إلى بطاقة. الجلسة نفسها كاملة تنتظر حتى تنتهي الجلسة من ردّها إن كانت تعمل.': 'Used by the relay window, autopilot, the notification card and drag-and-drop. “Same session, in full” waits for a running session to finish its answer.',
    'شارة صغيرة بلون الحساب واسمه أعلى كل نافذة، فلا تخلط بين النوافذ المفتوحة.': "A small tag in the account's colour with its name at the top of each window, so open windows are never mixed up.",
    'اختر الحساب الذي تنتقل إليه': 'Pick the account it moves to',
})

EN.update({    # the account's letters on its taskbar icon
    'اختصار اسم الحساب على أيقونته في شريط المهام': "The account's initials on its taskbar icon",
    'حرفان من اسم كل حساب على أيقونته (مثل WT لـ Work Team)، فتعرف كل نافذة من شريط المهام. يتغيّران مع اسم الحساب.': "Two letters of each account's name on its icon (like WT for Work Team), so you can tell every window apart on the taskbar. They follow the account's name.",
})

EN.update({    # card order: the account to use first on top
    'ترتيب ذكي: ما سيضيع أولاً في الأعلى': 'Smart order: what is about to be lost on top',
    'أولاً حساب ينتهي اشتراكه خلال أسبوع وفيه رصيد كبير، ثم حساب يتجدد أسبوعيّه خلال يومين '
    'وفيه رصيد غير مستخدم، ثم البقية حسب أقرب تجديد. حساب قارب على الانتهاء وباقيه ضئيل '
    '(أقل من 10%) لا يأخذ أولوية. اختصارات Ctrl+Alt+1…9 تبقى على الترتيب الثابت.':
        'First an account whose plan ends within a week with plenty left, then one whose weekly window '
        'renews within two days with quota unused, then the rest by the nearest renewal. An account about '
        'to end with almost nothing left (under 10%) gets no priority. Ctrl+Alt+1…9 keep the fixed order.',
    'استخدمه قبل انتهاء الاشتراك: باقٍ %{0:.0f}': 'Use it before the plan ends: {0:.0f}% left',
    'الأسبوعي يتجدد قريباً: باقٍ %{0:.0f} غير مستخدم': 'Weekly renews soon: {0:.0f}% unused',
})

EN.update({    # the "move" button on each Claude window
    'نقل': 'Move',
    'انقل هذه الجلسة إلى حساب آخر': 'Move this session to another account',
    'لا جلسات Code': 'No Code sessions',
    'نقل الجلسات…': 'Move sessions…',
    'تعمل الآن': 'Running now',
    'ستنتقل عند انتهاء ردّها، كاملة كما هي': 'It moves as soon as it finishes its answer, in full, as it is',
    'انقلها كاملة كما هي وأكمل عليها في:': 'Move it in full, as it is, and continue in:',
    'ممتلئ، يتجدد {0}': 'full, renews {0}',
    'الأنسب الآن: فيه أكبر رصيد متاح': 'Best right now: it has the most quota left',
    'لا يوجد حساب آخر جاهز للنقل': 'No other account is ready to take it',
    'جلسة أخرى من هذا الحساب': 'Another session from this account',
    'خيارات النقل…': 'Move options…',
    'زر «نقل» على نافذة Claude لكل حساب': "A “Move” button on each account's Claude window",
    'ضغطة عليه تعرض الحسابات الأخرى باستهلاك الـ 5 ساعات والأسبوعي، وتختار واحداً فتنتقل الجلسة كاملة كما هي وتكمل عليها هناك.': 'One click lists the other accounts with their 5-hour and weekly usage; pick one and the session moves there in full, as it is, and you continue it there.',
})

EN.update({    # recent activity: what you worked on last, and where
    'الجلسات التي اشتغلت عليها مؤخراً، واضغط واحدة لتفتحها في حسابها': 'The sessions you worked on lately; click one to open it in its account',
    'كل مجلد وآخر جلسة فيه: اضغط لتكمل في حسابها': 'Each folder and its last session: click to go on in its account',
    'كل الجلسات الأخيرة ({0})': 'All recent sessions ({0})',
    'آخر جلسة: {0}': 'Last session: {0}',
    'في {0}': 'In {0}',
    '{0} جلسات في هذا المجلد': '{0} sessions in this folder',
    'قبل {0} د': '{0} min ago',
    'قبل {0} س': '{0} h ago',
    'أمس': 'yesterday',
    'قبل {0} يوم': '{0} days ago',
})

EN.update({    # recent activity, to the minute
    'قبل {0} س {1} د': '{0} h {1} min ago',
    'أمس {0}': 'yesterday {0}',
})

EN.update({    # recent activity: older sessions behind "show more"
    'عرض المزيد ({0})': 'Show more ({0})',
})

EN.update({    # conversation search: open the session itself
    'فتح الجلسة': 'Open session',
    'تفتح المحادثة نفسها داخل حسابها، ويُشغَّل الحساب أولاً إن كان مغلقاً.': 'Opens the conversation itself in its account, starting the account first if it is closed.',
})

EN.update({    # session relay: what each account has left of its 5h and 7d limits
    '{0}: متبقي %{1:.0f}': '{0}: {1:.0f}% left',
    '{0}: لم يُقرأ بعد': '{0}: not read yet',
})

EN.update({    # a Code session finished its answer: the studio's own notice, with the account
    'انتهت «{0}»': '“{0}” finished',
    'انتهت جلسة': 'A session finished',
    'الجلسة «{0}» تنتظرك': '“{0}” is waiting for you',
    'جلسة تنتظرك': 'A session is waiting for you',
    'في {0}. اضغط هنا لفتحها.': 'In {0}. Click here to open it.',
    'أشعرني حين تنتهي جلسة Code من ردّها أو تنتظرني': 'Notify me when a Code session finishes its answer or waits for me',
    'باسم الحساب وأيقونته، وضغطة عليه تفتح الجلسة نفسها في حسابها.':
        "With the account's name and icon, and a click opens that very session in its own account.",
    'أطفئ إشعار Claude المكرر («Claude» بلا اسم حساب)':
        "Turn off Claude's duplicate notice (just “Claude”, no account name)",
    'نفس مفتاح Windows: الإعدادات، ثم الإشعارات، ثم Claude. يعمل والإشعار أعلاه مشتغل، '
    'ويرجع كما كان إن أطفأت أحدهما أو أغلقت البرنامج.':
        'The same switch as Windows Settings, then Notifications, then Claude. It applies while the notice '
        'above is on, and goes back as it was when you turn either off or quit the app.',
    'إعدادات الإشعارات في Windows': 'Windows notification settings',
    'قائمة Windows نفسها، لو أردت ضبط إشعارات أي برنامج بيدك.':
        "Windows' own list, to set any app's notifications by hand.",
})

EN.update({    # the account's name as its Claude window title (window_titles)
    'اسم الحساب عنوان نافذته بدل «Claude»': "The account's name as its window title, instead of “Claude”",
    'شريط المهام وAlt+Tab ومُبدِّل النوافذ تعرض اسم الحساب بدل «Claude» المكرر. '
    'يرجع عنوان Claude إن أطفأته أو أغلقت البرنامج.':
        "The taskbar, Alt+Tab and the window switcher show the account's name instead of the same "
        "“Claude” everywhere. Claude's own title comes back when you turn this off or quit the app.",
})

EN.update({    # one-click update (self_update): the Update button, its notice and its errors
    'تحديث مطلوب: {0}': "Update required: {0}",
    'نسختك ({0}) لم تعد مدعومة، ويلزم التحديث لتكمل استخدام البرنامج. تبقى حساباتك وإعداداتك ونوافذ Claude المفتوحة كما هي.': "Your version ({0}) is no longer supported. Update to keep using the app. Your accounts, settings and open Claude windows stay as they are.",
    'إغلاق البرنامج': "Quit the app",
    'حدّث إلى {0}': 'Update to {0}',
    'اضغط هنا للتحديث الآن.': 'Click here to update now.',
    'جارٍ التنزيل %{0}': 'Downloading {0}%',
    'جارٍ التحديث…': 'Updating…',
    'تعذّر التحديث': 'Could not update',
    'لم يتغيّر شيء. حاول مرة ثانية، أو نزّل الإصدار من صفحته.': 'Nothing was changed. Try again, or download the release from its page.',
    'افتح صفحة الإصدار': 'Open the release page',
    'ينزّل الإصدار الجديد من GitHub ويتحقق منه ويثبّته، ثم يفتح البرنامج من جديد. حساباتك وإعداداتك تبقى كما هي.':
        'Downloads the new version from GitHub, checks it, installs it and opens the app again. Your accounts and settings stay as they are.',
    'لا يوجد ملف Setup في هذا الإصدار.': 'This release has no Setup to download.',
    'تعذّر تنزيل {0}: {1}': 'Could not download {0}: {1}',
    'لا توجد بصمة لـ {1} في {0}.': '{0} has no checksum for {1}.',
    'الملف المنزَّل أكبر بكثير من ملف Setup، فأُوقف.': 'The download is far larger than a Setup, so it was stopped.',
    'توقف التنزيل: {0}': 'The download stopped: {0}',
    'ملف Setup المنزَّل لا يطابق بصمته المنشورة (SHA-256)، فلم يُشغَّل.': 'The downloaded Setup does not match its published SHA-256, so it was not run.',
})

EN.update({    # a quota ring whose window already renewed: no reset time
    '{0}: مستخدم %{1:.0f}': '{0}: {1:.0f}% used',
})

EN.update({    # move every session of an account to another one (move_all)
    'انقل كل جلساته إلى…': 'Move all its sessions to…',
    'تنتقل {0} جلسة من {1} إلى {2} كما هي: المحادثة نفسها كاملة، بنفس الموديل والجهد، ولا يُنسخ شيء ولا تُصرف توكنز.': '{0} sessions move from {1} to {2} as they are: the same full conversations, with the same model and effort. Nothing is copied and no tokens are spent.',
    'انتقلت {0} جلسة من {1} إلى {2}، بنفس الموديل والجهد.': 'Moved {0} sessions from {1} to {2}, with the same model and effort.',
    'نقل كل الجلسات': 'Move all sessions',
    'انقل الكل': 'Move all',
    'القديمة تختفي من {0} عند إعادة تشغيل نافذته (فيه جلسة تعمل الآن).': 'The old ones leave {0} when its window restarts (a session there is running now).',
    'وتبقى ظاهرة في الرئيسي: البرنامج لا يكتب فيه.': 'They stay listed in Main too: the app never writes to it.',
    'تم التراجع': 'Undone',
    'رجعت الجلسات إلى {0}.': 'The sessions are back in {0}.',
    'تبقى ظاهرة في الرئيسي أيضاً: البرنامج لا يكتب فيه أبداً.': 'They also stay listed in Main: the app never writes to it.',
    '{0} تعمل الآن: تنتقل وحدها حين تنتهي من ردّها.': '{0} running now: each moves by itself once its answer is done.',
    'تُعاد نافذة {0} مرة واحدة لتقرأ القائمة الجديدة.': 'The window of {0} restarts once to read the new list.',
    '{0} لم تُنقل لأنك حذفتها من قبل في {1}.': '{0} were not moved because you had deleted them in {1}.',
    '{0} تعمل الآن وتنتقل حين تنتهي.': '{0} running now: they move once they finish.',
    'تراجع عن الكل': 'Undo all',
    'تعذر التراجع': 'Could not undo',
    'القديمة تُؤرشف في {0}، فلا تظهر في حسابين.': 'The old ones are archived in {0}, so none shows in two accounts.',
    'لا ننقل جلسات إلى الحساب الرئيسي: البرنامج لا يكتب فيه أبداً.': 'Sessions are not moved into the main account: the app never writes to it.',
    'افتح تبويب Code في الحساب الهدف مرة واحدة أولاً، ثم انقل.': 'Open the Code tab in the target account once first, then move.',
    'لا توجد جلسات في هذا الحساب لنقلها.': 'This account has no sessions to move.',
    'جلسة تعمل الآن في الحساب الهدف: انتظر حتى تنتهي من ردّها ثم انقل.': 'A session is running in the target account: wait for its answer to finish, then move.',
    '{0} و{1}': '{0} and {1}',
})

EN.update({    # a refused Claude launch, and checking for updates now
    'تحديث Claude Desktop لم يكتمل بعد، وينتظره Windows حتى تُغلق كل نوافذ Claude. أغلق Claude في كل الحسابات، ومن أيقونته بجانب الساعة أيضاً، وانتظر دقيقة ثم جرّب. إن بقي كذلك، أعد تشغيل الجهاز.': "Claude Desktop hasn't finished updating: Windows waits until every Claude window is closed. Quit Claude in every account, also from its icon next to the clock, wait a minute, then try again. If it stays like this, restart the PC.",
    'أغلق Claude وأكمل التحديث': "Close Claude and finish the update",
    'ننتظر أن يكمل Windows تحديث Claude…': "Waiting for Windows to finish updating Claude…",
    'لا يستطيع Windows تشغيل Claude Desktop الآن، حتى خارج هذا البرنامج. أعد تشغيل الجهاز (Restart) ثم جرّب. إن تكرر، افتح إعدادات Windows ثم التطبيقات ثم Claude ثم خيارات متقدمة، واضغط «إصلاح» وليس «إعادة تعيين». التفاصيل في data\\crash.log.':
        "Windows can't start Claude Desktop right now, even outside this app. Restart the PC, then try again. If it happens again, open Windows Settings, Apps, Claude, Advanced options and press Repair, not Reset. Details are in data\\crash.log.",
    'رفض Windows تشغيل Claude Desktop لمستخدم Windows هذا. افتح Claude مرة واحدة من قائمة ابدأ ثم جرّب مرة ثانية. إن تكرر، أعد تثبيت Claude لهذا المستخدم، أو حدّد مكان claude.exe من الإعدادات. التفاصيل في data\\crash.log.': 'Windows refused to start Claude Desktop for this Windows user. Open Claude once from the Start menu, then try again. If it happens again, reinstall Claude for this user, or point to claude.exe in Settings. Details are in data\\crash.log.',
    'التحقق من التحديث الآن': 'Check for updates now',
    'لديك أحدث إصدار': 'You have the latest version',
    'الإصدار {0} هو الأحدث.': 'Version {0} is the newest.',
    'تعذر التحقق من التحديث': 'Could not check for updates',
    'لا اتصال بـ GitHub الآن. جرّب لاحقاً.': 'GitHub cannot be reached right now. Try again later.',
})

EN.update({    # the problem report on error boxes (diagnostics)
    'نسخ تقرير المشكلة': 'Copy problem report',
    'ينسخ تقريراً بلا بريد ولا أسماء حسابات، لترسله للمطوّر.': 'Copies a report with no e-mail or account names, to send to the developer.',
    'نُسخ التقرير': 'Report copied',
    'تعذر نسخ التقرير': 'Could not copy the report',
    'إرسال التقرير للمطوّر': 'Send report to the developer',
    'يرسل إصدار البرنامج وويندوز وClaude، وهذا الخطأ وآخر السجل، بلا بريد ولا أسماء حسابات. لا يُرسل شيء إلا بهذه الضغطة.': 'Sends the app, Windows and Claude versions, this error and the end of the log, with no e-mail or account names. Nothing is sent without this click.',
    'جارٍ الإرسال…': 'Sending…',
    'أُرسل التقرير، شكراً': 'Report sent, thank you',
    'تعذر الإرسال، انسخ التقرير وأرسله': 'Could not send; copy the report and send it',
})

EN.update({    # automatic reports, the move check, the running-windows check
    'تعذر التحقق من نوافذ {0} المفتوحة. حاول مرة أخرى.': 'Could not check which {0} windows are open. Try again.',
    'أُرسل التقرير تلقائياً': 'Report sent automatically',
    'أُغلق البرنامج فجأة آخر مرة': 'The app closed unexpectedly last time',
    'نرسل تقرير العطل للمطوّر ليصلحه؟': 'Send the crash report to the developer so it can be fixed?',
    'ساعدنا نصلّح الأعطال': 'Help us fix problems',
    'إذا صار خطأ أو انغلق البرنامج فجأة، يرسل البرنامج تقريراً للمطوّر بنفسه.': 'When an error happens or the app closes unexpectedly, the app sends a report to the developer by itself.',
    'التقرير فيه إصدار البرنامج وويندوز وClaude، ونص الخطأ ومكانه في الكود. لا بريد ولا أسماء حسابات ولا محادثات ولا توكنز. تقدر تغيّر هذا من الإعدادات متى شئت.': 'A report holds the app, Windows and Claude versions, the error and where in the code it happened. No e-mail, account names, conversations or tokens. You can change this in Settings at any time.',
    'إرسال تلقائي': 'Send automatically',
    'لا، شكراً': 'No, thanks',
    'أرسل هذه المرة فقط': 'Send this time only',
    'فحص بعد النقل: {0} من {1} موجودة الآن في قائمة {2} بموديلها وجهدها، ومحادثاتها كاملة على الجهاز.': "Checked after the move: {0} of {1} are now in {2}'s list with their model and effort, and their conversations are complete on this PC.",
    'لم تكتمل: «{0}»: {1}': 'Not complete: “{0}”: {1}',
    '«تراجع عن الكل» يعيدها كما كانت.': '“Undo all” puts them back as they were.',
    'تم النقل مع مشكلة': 'Moved, with a problem',
    'و{0} غيرها': 'and {0} more',
    'أرسل تقارير الأعطال للمطوّر تلقائياً': 'Send error reports to the developer automatically',
    'عند خطأ أو إغلاق مفاجئ: إصدار البرنامج وويندوز وClaude، ونص الخطأ ومكانه في الكود. لا بريد ولا أسماء حسابات ولا محادثات ولا توكنز. ثمانية تقارير في اليوم على الأكثر.': 'On an error or an unexpected close: the app, Windows and Claude versions, the error and where in the code it happened. No e-mail, account names, conversations or tokens. Eight reports a day at most.',
    'لا توجد في قائمة الحساب الهدف': "not in the target account's list",
    'ملفها في الحساب الهدف لا يُقرأ': 'its file in the target account cannot be read',
    'مؤرشفة في الحساب الهدف': 'archived in the target account',
    'الموديل أو الجهد لم يُحفظ': 'the model or effort was not saved',
    'ملف المحادثة غير موجود على الجهاز': 'the conversation file is not on this PC',
})

EN.update({    # tidy sessions and the history menu
    'أُرشفت {0} جلسة.': '{0} sessions archived.',
    'مجلداتك وجلساتها: أكمل أو انقل أو أرشف من هنا': 'Your folders and their sessions: go on, move or archive from here',
    'ترتيب الجلسات…': 'Tidy sessions…',
    'أكمل آخر جلسة: «{0}»': 'Go on with the last session: “{0}”',
    'انقل جلسات المجلد إلى…': "Move the folder's sessions to…",
    'أرشف جلسات المجلد…': "Archive the folder's sessions…",
    'أخفِ هذا المجلد من القائمة': 'Hide this folder from the menu',
    'أكمل في {0}': 'Go on in {0}',
    'انقلها إلى…': 'Move it to…',
    'أرشفها': 'Archive it',
    'تخصيص القائمة': 'Set up this menu',
    'عدد المجلدات': 'Folders shown',
    'جلسات كل مجلد': 'Sessions per folder',
    'ترتيب المجلدات': 'Folder order',
    '«ترتيب الجلسات» يُبقي في كل مشروع': '“Tidy sessions” keeps in each project',
    'أظهر الجلسات التي بلا مجلد': 'Show sessions with no folder',
    'تنتقل {0} جلسة من مجلد {1} إلى {2} كما هي: المحادثة نفسها كاملة، بنفس الموديل والجهد.': '{0} sessions of the {1} folder move to {2} as they are: the same whole conversation, with the same model and effort.',
    'انتقلت {0} جلسة من مجلد {1} إلى {2}، بنفس الموديل والجهد.': '{0} sessions of the {1} folder moved to {2}, with the same model and effort.',
    'تمت الأرشفة': 'Archived',
    'تراجع': 'Undo',
    'بلا مجلد': 'No folder',
    'افتح المجلد': 'Open the folder',
    'انسخ المسار': 'Copy the path',
    'ألغِ التثبيت': 'Unpin',
    'ثبّته في الأعلى': 'Pin to the top',
    'انسخ أمر المتابعة في الطرفية': 'Copy the command to go on in a terminal',
    'آخر {0} جلسات': 'the last {0} sessions',
    'المجلدات المخفية ({0})': 'Hidden folders ({0})',
    'لا شيء للنقل': 'Nothing to move',
    'كل جلسات هذا المجلد في {0} أصلاً.': 'Every session of this folder is in {0} already.',
    'نقل جلسات المجلد': "Move the folder's sessions",
    'أرشفة جلسات المجلد': "Archive the folder's sessions",
    'تُؤرشف {0} جلسة من «{1}»: تختفي من القائمة وتبقى في «المؤرشفة» داخل Claude، و«تراجع» يرجعها.': '{0} sessions of “{1}” are archived: they leave the list and stay under “Archived” in Claude, and “Undo” brings them back.',
    'تُؤرشف {0} جلسة:': '{0} sessions will be archived:',
    'من: {0}': 'From: {0}',
    'أرشفة لا حذف: تبقى في «المؤرشفة» داخل Claude، و«تراجع» يرجعها كلها. المميّزة بنجمة والتي تعمل الآن والحساب الرئيسي لا تُلمس.': 'Archived, not deleted: they stay under “Archived” in Claude, and “Undo” brings them all back. Starred sessions, sessions answering now and the Main account are left alone.',
    'ترتيب الجلسات': 'Tidy sessions',
    'أرشف {0}': 'Archive {0}',
    'في {0} جلسة تعمل الآن: تختفي من قائمته عند إعادة تشغيل نافذته.': '{0} has a session answering now: they leave its list when its window restarts.',
    'الحساب الرئيسي لا يكتب فيه البرنامج.': 'The app never writes to the Main account.',
    'تعمل الآن: أرشفها بعد أن تنتهي من ردّها.': 'Answering now: archive it once it finishes.',
    'آخر نشاط أولاً': 'Last used first',
    'حسب الاسم': 'By name',
    'القديمة تُؤرشف في حساباتها، فلا تظهر في حسابين.': 'The old copies are archived in their accounts, so none shows in two accounts.',
    'أرشف': 'Archive',
    'تعذر الأرشفة': 'Could not archive',
    'الجلسات مرتبة': 'Sessions are tidy',
    'لا شيء يحتاج أرشفة الآن.': 'Nothing needs archiving right now.',
    '{0} جلسة': '{0} sessions',
    'رجعت {0} جلسة إلى قوائمها.': '{0} sessions are back in their lists.',
    'رجعت الجلسات إلى حساباتها.': 'The sessions are back in their accounts.',
    'مكررة في حساب آخر': 'a duplicate of one in another account',
    'بداية لم تكتمل': 'a start never carried on',
    'أقدم من آخر {0} في مشروعها': 'older than the last {0} of its project',
    'اخترت أرشفتها': 'you picked it',
})

EN.update({    # the six newer account themes
    'غروب (برتقالي ووردي)': 'Sunset (orange and pink)',
    'بحيرة (سماوي وليموني)': 'Lagoon (cyan and lime)',
    'كوني (أزرق وفوشي)': 'Cosmic (blue and fuchsia)',
    'شفق (أخضر وبنفسجي)': 'Aurora (green and violet)',
    'لهب (أحمر وذهبي)': 'Flame (red and gold)',
    'حلوى (وردي وسماوي)': 'Candy (pink and cyan)',
    'مستخدم في: {0}': 'In use: {0}',
    'الثيم الحالي': 'Current theme',
})

EN.update({    # the default move, the move queue and the autopilot menu
    'مطفأ': 'Off',
    'يسألني': 'Asks me',
    'تلقائي': 'Automatic',
    'الطيار الآلي: {0}': 'Autopilot: {0}',
    'النقل الافتراضي: {0}': 'Default move: {0}',
    'إعدادات النقل…': 'Move settings…',
    'يُنقل ملخصها ({0}) وتكمل في:': 'Its summary moves ({0}) and goes on in:',
    'مطفأ: لا تفعل شيئاً حين تتوقف جلسة': 'Off: do nothing when a session stops',
    'يسألني: نافذة صغيرة حين تتوقف جلسة عند الحد': 'Asks me: a small window when a session stops at its limit',
    'تلقائي: ينقلها للحساب الأنسب بعد عدّ تنازلي': 'Automatic: moves it to the best account after a countdown',
    'النقل التالي في الدور': 'Next move in line',
    'الجلسة «{0}» تنتقل حين ينتهي النقل الجاري.': '“{0}” moves once the current move is done.',
    'لم تصل الجلسة إلى {0}. جرّب من «نقل الجلسات…».': 'The session did not reach {0}. Try from “Move sessions…”.',
})

EN.update({    # tray, account menu and rescue (phase 1 of the clean-up)
    'باقي %{0}': '{0}% left',
    'ممتلئ · يتجدد {0}': 'Full · renews {0}',
    'افتح لوحة التحكم': 'Open the studio',
    'الحسابات ({0})': 'Accounts ({0})',
    'النقل': 'Moving',
    'المزيد': 'More',
    'انقل الجلسات المتوقفة ({0})…': 'Move {0} sessions that stopped on a limit…',
    'إلى الحسابات التي فيها رصيد، بنفس الموديل والجهد. تُعرض القائمة قبل النقل.': 'To the accounts with room, with the same model and effort. You see the list before anything moves.',
    'انتقلت {0} جلسة إلى حسابات فيها رصيد، بنفس الموديل والجهد.': '{0} sessions moved to accounts with room, with the same model and effort.',
    'كل النشاط الأخير…': 'All recent activity…',
    '{0} جلسة تنتقل كاملة، بنفس الموديل والجهد:': '{0} sessions move in full, with the same model and effort:',
    'نقل الجلسات المتوقفة': 'Move stopped sessions',
    'انتقل للأنسب: {0}': 'Go to the best: {0}',
    'لا توجد جلسات متوقفة': 'No stopped sessions',
    'كل الجلسات في حسابات فيها رصيد.': 'Every session is in an account with room.',
    'فحص بعد النقل: {0} من {1} موجودة في قوائمها الجديدة.': 'Checked after the move: {0} of {1} are in their new lists.',
    'من {0}': 'from {0}',
    'تخصيص': 'Customize',
    'متقدم': 'Advanced',
})

EN.update({    # main window: best bar and usage errors in words (phase 2)
    'الحساب الأنسب الآن: {0}': 'Best account now: {0}',
    'انتهى تسجيل الدخول في هذا الحساب. سجّل الدخول من جديد.': "This account's sign-in has expired. Sign in again.",
    'claude.ai طلب التمهّل. تُعاد القراءة بعد قليل تلقائياً.': 'claude.ai asked to slow down. Usage is read again shortly by itself.',
    'فحص مؤقت من claude.ai. تُعاد القراءة تلقائياً.': 'A temporary check from claude.ai. Usage is read again by itself.',
    'تعذّر الاتصال بـ claude.ai. تُعاد القراءة تلقائياً.': 'Could not reach claude.ai. Usage is read again by itself.',
})

EN.update({    # settings sections and clearer labels (phase 3)
    'النوافذ وشريط المهام': 'Windows and the taskbar',
    'التشغيل والمظهر': 'Starting and look',
    'التحديثات والتقارير': 'Updates and reports',
    'شارة باسم الحساب ولونه أعلى نافذته': "A tag with the account's name and colour on top of its window",
    'اسم الحساب في شريط المهام وAlt+Tab بدل «Claude»': "The account's name on the taskbar and in Alt+Tab instead of “Claude”",
    'مستخدم في {0} حسابات': 'In use in {0} accounts',
})

EN.update({    # usability review follow-ups
    'الإعدادات، حسابات ChatGPT، سجل الاستهلاك، التوكنز، البحث في المحادثات، التسخين، الشريط العائم…': 'Settings, ChatGPT accounts, usage history, tokens, chat search, warm-up, the floating bar…',
})
EN.update({    # unified chat: context, actions, notifications, branch, panels, Ultracode
    'والقديمة تُؤرشف في {0} حين تُغلق نافذته، فلا تظهر في قائمته بعدها.': 'The old one is archived in {0} once its window is closed, so it no longer shows in its list.',
})
EN.update({    # unified chat: context, actions, notifications, branch, panels, Ultracode
    'تنتقل إلى {0} حين تنتهي من ردّها': 'Moves to {0} when it finishes answering',
    'ألغِ هذا النقل': 'Cancel this move',
    'الجلسة «{0}» تبقى في حسابها.': 'The session “{0}” stays in its account.',
})

EN.update({    # ChatGPT accounts: each in its own window, their usage, moving chats and projects
    'حسابات ChatGPT': 'ChatGPT accounts',
    'إدارة حسابات ChatGPT…': 'Manage ChatGPT accounts…',
    'نقل المحادثات والمشاريع…': 'Move chats and projects…',
    'تعذر فتح ChatGPT': "Couldn't open ChatGPT",
    'باقي %{0:.0f}': '{0:.0f}% left',
    'نقل محادثات ChatGPT ومشاريعه': 'Move ChatGPT chats and projects',
    'الحساب الأساسي': 'Main account',
    'اسم غير صالح. استخدم حروفاً وأرقاماً بدون الرموز \\ / : * ? " < > |': 'Invalid name. Use letters and numbers without \\ / : * ? " < > |',
    'يوجد حساب ChatGPT بهذا الاسم.': 'A ChatGPT account with this name already exists.',
    'الحساب الأساسي لا يُحذف من هنا أبداً.': 'The main account is never deleted from here.',
    'الحساب غير موجود.': "The account doesn't exist.",
    'أغلق نافذة هذا الحساب أولاً.': "Close this account's window first.",
    'تعذر نقل مجلد الحساب إلى سلة المحذوفات. أغلق كل ما يستخدمه وجرّب مرة ثانية.': "Couldn't move the account's folder to the Recycle Bin. Close anything that uses it and try again.",
    'تطبيق ChatGPT غير مثبت على هذا الجهاز. ثبّته من Microsoft Store ثم جرّب مرة ثانية.': "The ChatGPT app isn't installed on this PC. Install it from the Microsoft Store, then try again.",
    'نافذة {0} مفتوحة. أغلقها أولاً، ثم انقل.': "{0}'s window is open. Close it first, then move.",
    'اختر حساباً آخر للنقل إليه.': 'Choose another account to move to.',
    'الحساب الأساسي للقراءة فقط: انقل منه إلى حساب مضاف، لا إليه.': 'The main account is only read: move from it to an added account, not into it.',
    'لا توجد محادثات في هذا الحساب بعد.': 'This account has no chats yet.',
    'افتح الحساب الهدف مرة وسجّل دخوله أولاً، ثم انقل إليه.': 'Open the target account once and sign in first, then move to it.',
    'يُنقل مجلد الحساب إلى سلة المحذوفات، وتقدر ترجعه منها. محادثاته المحفوظة على هذا الجهاز تذهب معه، وحسابك على ChatGPT نفسه لا يتأثر.': "The account's folder goes to the Recycle Bin, where you can restore it. Its chats saved on this PC go with it; your ChatGPT account itself is not affected.",
    'أُزيلت من الحساب الهدف: {0}': 'Removed from the target account: {0}',
    'حسابك الأساسي في ChatGPT يبقى كما هو. الحساب المضاف تسجّل دخوله مرة واحدة في نافذته، ويبقى مسجّلاً.': 'Your main ChatGPT stays as it is. You sign in to an added account once, in its own window, and it stays signed in.',
    'إضافة حساب ChatGPT': 'Add ChatGPT account',
    'يقرأ الاستهلاك من جديد (مرة في الدقيقة على الأكثر لكل حساب).': 'Reads usage again (at most once a minute per account).',
    'باقي %{0:.0f}، يتجدد {1}': '{0:.0f}% left, resets {1}',
    'اسم للحساب، مثل Work. بعدها تنفتح نافذة ChatGPT جديدة تسجّل دخوله فيها (اختر «Use another account» إن ظهر لك حساب آخر):': 'A name for the account, such as Work. A new ChatGPT window then opens for you to sign in (choose “Use another account” if a different account shows up):',
    'انفتحت نافذة ChatGPT للحساب الجديد: سجّل دخوله فيها، ويظهر استهلاكه هنا بعدها.': 'A ChatGPT window opened for the new account: sign in there, and its usage shows here afterwards.',
    'نقل محادثات من هذا الحساب…': 'Move chats from this account…',
    'تغيير الاسم…': 'Rename…',
    'اسم الحساب': 'Account name',
    'الاسم الذي يظهر هنا (اتركه فارغاً للرجوع للاسم الأصلي):': 'The name shown here (leave it empty to go back to the original name):',
    'نقل المحادثات والمشاريع': 'Move chats and projects',
    'ابحث في العناوين والمجلدات…': 'Search titles and folders…',
    'المؤرشفة أيضاً': 'Archived too',
    'لا محادثات في هذا الحساب بعد.': 'No chats in this account yet.',
    'تبقى المحادثات في الحساب الأصلي أيضاً. إن كانت نافذة الحساب الهدف مفتوحة تُغلق لحظة النقل وتنفتح بعده، لأن ChatGPT يقرأ محادثاته عند فتحه.': "The chats stay in the original account too. If the target account's window is open, it closes for the move and opens again after, because ChatGPT reads its chats when it starts.",
    'تراجع عن آخر نقل': 'Undo the last move',
    'نافذة {0} مفتوحة': "{0}'s window is open",
    'يقرأ ChatGPT محادثاته عند فتحه، فتُغلق نافذة هذا الحساب أثناء النقل ثم تنفتح من جديد. تأكد أن ما فيها من رد جارٍ قد انتهى.': "ChatGPT reads its chats when it starts, so this account's window closes during the move and then opens again. Make sure any answer in progress there has finished.",
    'يقرأ ChatGPT محادثاته عند فتحه، فتُغلق نافذة هذا الحساب أثناء التراجع ثم تنفتح من جديد. تأكد أن ما فيها من رد جارٍ قد انتهى.': "ChatGPT reads its chats when it starts, so this account's window closes during the undo and then opens again. Make sure any answer in progress there has finished.",
    'جارٍ النقل…': 'Moving…',
    'المحادثات المنقولة: {0}': 'Chats moved: {0}',
    'لم يتم النقل': 'Not moved',
    'كل حساب في نافذة ChatGPT خاصة به، وكلها مفتوحة معاً': 'Each account in its own ChatGPT window, all open at once',
    'مسجّل بنفس حساب {0}': 'Signed in with the same account as {0}',
    'انتهى الدخول: افتح الحساب ليتجدد': 'Sign-in expired: open the account to renew it',
    'وصل الحد': 'Limit reached',
    'على هذا الجهاز': 'On this PC',
    'هو ChatGPT المثبت عندك كما تفتحه من قائمة ابدأ. البرنامج يقرأ منه فقط ولا يغيّر فيه شيئاً.': 'This is the ChatGPT installed on this PC, as you open it from the Start menu. The app only reads from it and never changes anything in it.',
    'يُقرأ الاستهلاك…': 'Reading usage…',
    'تعذرت قراءة الاستهلاك الآن.': "Couldn't read usage right now.",
    'إغلاق النافذة': 'Close window',
    'لم تُغلق النافذة': "The window didn't close",
    'أغلق نافذة {0} بنفسك من زر الإغلاق فيها.': "Close {0}'s window yourself with its close button.",
    'حذف الحساب {0}؟': 'Delete the account {0}?',
    'انقل محادثات ChatGPT ومشاريعه من حساب إلى آخر': 'Move ChatGPT chats and projects from one account to another',
    'من:': 'From:',
    'إلى:': 'To:',
    'أضف حساب ChatGPT أولاً': 'Add a ChatGPT account first',
    'المشاريع (كل مشروع مع محادثاته)': 'Projects (each with its chats)',
    'المحادثات': 'Chats',
    'آخر نشاط {1} في {0}': 'Last active {1}, in {0}',
    'آخر نشاط اليوم في {0}': 'Last active today, in {0}',
    'آخر نشاط أمس في {0}': 'Last active yesterday, in {0}',
    'نقل ({0})': 'Move ({0})',
    'آخر نقل: إلى {0}، {1}': 'Last move: to {0}, {1}',
    'أغلق وتابع': 'Close and continue',
    'لم تُغلق نافذة {0}. أغلقها بنفسك ثم جرّب مرة ثانية.': "{0}'s window didn't close. Close it yourself and try again.",
    'المشاريع المضافة: {0}': 'Projects added: {0}',
    'موجودة في الهدف من قبل: {0}': 'Already in the target: {0}',
    'لم يُعثر على ملفها فلم تُنقل: {0}': "Not moved, their file wasn't found: {0}",
    'تم النقل إلى {0}': 'Moved to {0}',
    'تجدها في قائمة المحادثات عند فتح الحساب.': "You'll find them in the chat list when you open the account.",
    'التراجع عن آخر نقل إلى {0}؟': 'Undo the last move to {0}?',
    'تُشال من الحساب الهدف المحادثات والمشاريع التي أضافها النقل. أي محادثة أكملت فيها بعد النقل تبقى كما هي.': 'The chats and projects the move added are taken out of the target account. Any chat you continued after the move stays as it is.',
    'بقيت لأنك أكملت فيها بعد النقل: {0}': 'Kept because you continued them after the move: {0}',
    'لا حسابات بعد. اضغط «إضافة حساب ChatGPT» لتبدأ.': 'No accounts yet. Click “Add ChatGPT account” to start.',
    'مفتوح: سجّل الدخول في نافذته': 'Open: sign in in its window',
    'لم يُسجَّل الدخول بعد': 'Not signed in yet',
    'افتح': 'Launch',
    'تعذرت إضافة الحساب': "Couldn't add the account",
    'تعذر فتح المجلد': "Couldn't open the folder",
    'تعذر حذف الحساب': "Couldn't delete the account",
    'تعذرت قراءة محادثات هذا الحساب: {0}': "Couldn't read this account's chats: {0}",
    'محادثاته: {0}': 'Chats: {0}',
    'مرتبط بمشروع على chatgpt.com في الحساب الأصلي: ينتقل المشروع بمجلداته وإعداداته، ويبقى ارتباطه الإلكتروني للحساب الأصلي.': 'Linked to a project on chatgpt.com in the original account: the project moves with its folders and settings, and its online link stays with the original account.',
    '(مؤرشفة)': '(archived)',
    'افتح الحساب': 'Open the account',
    'معها محادثات مساعدة بدأتها: {0}': 'With helper chats it started: {0}',
    'محادثة بلا عنوان': 'Untitled chat',
})

EN.update({    # ChatGPT accounts: Codex's default mode
    'ابدأ Codex بوضع Full access في كل حساب مضاف': 'Start Codex in Full access in every added account',
    'يُضبط عند فتح الحساب أو إغلاقه من البرنامج، ما لم تختر له وضعاً بنفسك في نافذته. Full access يعني أن Codex ينفّذ الأوامر ويعدّل الملفات دون أن يستأذنك. حسابك الأساسي لا يتغيّر.': 'Set when the app opens or closes the account, unless you picked a mode for it in its window yourself. Full access means Codex runs commands and edits files without asking you. Your main account is not changed.',
})

EN.update({    # Claude Desktop: its update from the app, and its session files after one
    'الجلسة «{0}» تنتقل بعد أن ينتهي تحديث Claude.': '“{0}” moves once Claude is updated.',
    'تحديث Claude…': 'Update Claude…',
    'يُحدَّث Claude الآن. جرّب مرة ثانية بعد أن ينتهي التحديث.': 'Claude is being updated. Try again once the update is done.',
    'أداة winget غير موجودة على هذا الجهاز. اختر ملف التثبيت بدلاً منها.': "winget isn't on this PC. Choose the installer file instead.",
    'هذا الملف ليس موقّعاً من Anthropic، فلم يُشغَّل. نزّله من موقع Claude.': "This file isn't signed by Anthropic, so it wasn't run. Download it from Claude's website.",
    'نبحث عن إصدار أحدث من Claude…': 'Looking for a newer Claude…',
    'تحديث Claude إلى {0}': 'Update Claude to {0}',
    'لا يوجد إصدار أحدث في winget': 'winget has no newer version',
    'اختر ملفاً': 'Choose file',
    'المثبّت الآن: {0}. قد يصل الإصدار الجديد إلى موقع Claude قبل winget: نزّله منه، ثم اختر ملفه هنا.': "Installed now: {0}. A new version can reach Claude's website before winget: download it there, then choose the file here.",
    'تُغلق النوافذ المفتوحة ({0}) أثناء التحديث، ثم تُفتح من جديد. يبقى كل حساب مسجّلاً.': 'The open windows ({0}) close for the update and open again afterwards. Every account stays signed in.',
    'توجد جلسات تعمل الآن في: {0}. يبدأ التحديث بعد أن تنتهي.': 'Sessions are working now in: {0}. The update starts once they finish.',
    'لا توجد نوافذ مفتوحة، فيبدأ التحديث الآن.': 'No windows are open, so the update starts right away.',
    'حدّث Claude': 'Update Claude',
    'صفحة التحميل': 'Download page',
    'ينتظر تحديث Claude أن تنتهي الجلسات في: {0}': 'The Claude update is waiting for sessions to finish in: {0}',
    'يبدأ تحديث Claude بعد لحظات…': 'The Claude update starts in a moment…',
    'تعذّر تحديث Claude': "Couldn't update Claude",
    'لم تُفتح بعض الحسابات': "Some accounts didn't open",
    'افتحها من بطاقاتها: {0}': 'Open them from their cards: {0}',
    'تحدّث Claude إلى {0}، وحساباتك مفتوحة كما كانت.': 'Claude is updated to {0}, and your accounts are open as before.',
    'لم تتغيّر نسخة Claude: لا يوجد إصدار أحدث.': "Claude's version didn't change: there is nothing newer.",
    'لم يكتمل تحديث Claude. أعد تشغيل الجهاز ثم جرّب مرة ثانية.': "The Claude update didn't finish. Restart the PC, then try again.",
    'أُلغي تحديث Claude. لم يتغيّر شيء.': 'Claude update cancelled. Nothing changed.',
    'تحديث Claude': 'Claude update',
    'نغلق نوافذ Claude لتثبيت التحديث…': 'Closing the Claude windows to install the update…',
    'ما زال نقل جلسات جارياً. جرّب التحديث بعد أن ينتهي.': 'Sessions are still being moved. Try the update once that is done.',
    'يُثبَّت تحديث Claude الآن. لا يُفتح أي حساب حتى ينتهي.': 'Installing the Claude update. No account opens until it is done.',
    'لم يكتمل تثبيت تحديث Claude (الرمز {0}). بقيت النسخة السابقة كما هي.': "The Claude update wasn't installed (code {0}). The previous version is still in place.",
    'طال التثبيت أكثر من المعتاد. انتظر، أو افتح حساباتك وأعد التحديث بعد إعادة تشغيل الجهاز.': 'This is taking longer than usual. Wait, or open your accounts and update again after restarting the PC.',
    'افتح حساباتي': 'Open my accounts',
    'نفتح حساباتك من جديد…': 'Opening your accounts again…',
    'تحدّث Claude ولم يتأكد البرنامج بعد من شكل ملفات الجلسات. أرسل رسالة في أي جلسة Code، ثم جرّب مرة ثانية.': "Claude was updated and the app hasn't confirmed its session files yet. Send a message in any Code session, then try again.",
    'غيّر تحديث Claude شكل ملفات الجلسات، فلا يكتب البرنامج فيها. انقل الجلسات واحدة واحدة، وحدّث Cladx Switcher حين يصدر إصدار جديد.': "A Claude update changed its session files, so the app doesn't write to them. Move sessions one at a time, and update Cladx Switcher when a new version is out.",
})

EN.update({    # the card: when a plan or trial ends, to the hour
    'التجربة تنتهي: {0}': 'Trial ends: {0}',
    'الاشتراك ينتهي: {0}': 'Plan ends: {0}',
    'الاشتراك يتجدد: {0}': 'Plan renews: {0}',
    'اليوم {0}': 'today {0}',
    'غداً {0}': 'tomorrow {0}',
    'بعد {0}': 'in {0}',
    '{0} ي {1} س': '{0}d {1}h',
    '{0} س': '{0}h',
    '{0} د': '{0}m',
    'ينتهي {0}': 'ends {0}',
    'بعد التجربة يُخصم الاشتراك. إن لم ينجح الدفع، يصير الحساب مجانياً.': 'The plan is charged after the trial. If the payment fails, the account becomes free.',
})
