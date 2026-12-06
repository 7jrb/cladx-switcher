<div dir="rtl">

<p align="center">
  <img src="docs/images/banner.jpg" alt="Cladx Switcher: كل حسابات Claude في مبدّل واحد" width="100%">
</p>

<h1 align="center">Cladx Switcher</h1>

<p align="center">
  <b>كل حسابات Claude Desktop مفتوحة معاً، وحدود كل حساب أمامك،<br>
  وجلسة Claude Code تكمل في حساب آخر لما ينتهي الحد.</b>
</p>

<p align="center">
  <a href="https://github.com/TevadYt/cladx-switcher/releases/latest"><img alt="تحميل لويندوز" src="https://img.shields.io/badge/Download%20for%20Windows-v1.0.3-E97851?style=for-the-badge&logo=windows&logoColor=white&labelColor=1A1718" height="44"></a>
</p>

<p align="center"><a href="README.md">English</a> · <a href="https://tevadyt.github.io/cladx-switcher/ar/">الموقع</a></p>

**Cladx Switcher برنامج مجاني ومفتوح المصدر لويندوز، لكل من يستخدم أكثر من حساب Claude.**
تطبيق Claude Desktop يشغّل حساباً واحداً فقط في كل مرة. Cladx Switcher يعطي كل حساب نافذة مستقلة،
وكلها مفتوحة معاً، ويعرض المتبقي من حد الـ 5 ساعات والحد الأسبوعي لكل حساب.
ولما يصل حساب إلى حده، تكمل جلسة Claude Code في حساب آخر.
حسابك الحالي يبقى الحساب **الرئيسي (Main)** ولا يُلمس أبداً.

**لمن هو؟** لكل من عنده أكثر من حساب Claude Pro أو Max أو Team (حساب للعمل وحساب شخصي، أو حساب لكل عميل)،
ولمستخدمي Claude Code الذين تتوقف شغلهم رسالة «usage limit reached» في منتصف المهمة.

## المزايا

- **كل الحسابات في نظرة واحدة:** حلقات حيّة لحد الـ 5 ساعات والحد الأسبوعي، مع اسم الحساب الذي عنده أكبر مساحة.
- **نقل جلسة Claude Code لحساب آخر:** كملخص مضغوط (أقل بحوالي 95% من التوكنز) أو كنسخة كاملة. الأصل يبقى، وكل نقل يمكن التراجع عنه.
- **الطيار الآلي:** توقفت جلسة بسبب الحد؟ تنتقل لأفضل حساب: يسألك أولاً، أو تلقائياً، أو مطفأ.
- **السجل والتوقعات:** أسبوعان من الاستخدام اليومي، وكل أوقات إعادة الضبط، وهل يكفيك الأسبوع بهذا المعدل.
- **البحث في كل الحسابات:** ابحث عن أي محادثة بكلمة منها، ثم افتحها أو انقلها.
- **أوضاع العمل وربط المشاريع:** افتح مجموعة حسابات بضغطة، واربط مجلد مشروع بالحساب الذي يكمله.
- **قفل برمز PIN ونسخ احتياطي للإعدادات.** الرمز لا يخرج من جهازك.
- **شريط عائم وأيقونة في شريط المهام واختصارات** <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>1</kbd>…<kbd>9</kbd>.
- **استهلاك التوكنز** لكل حساب وللمجموع: اليوم، 7 أيام، 30 يوماً، أو الكل، مع تكلفتها المكافئة بأسعار API. يُحسب على جهازك فقط.
- **التسخين المسبق:** في وقت تختاره، يرسل كل حساب رسالة صغيرة، فتكون نافذة الـ 5 ساعات بدأت قبل أن تبدأ أنت. مطفأ افتراضياً.

<p align="center"><img src="docs/images/hero.jpg" width="760" alt="لوحة Cladx Switcher مع ستة حسابات Claude"></p>

وأيضاً: مكتبة جلسات مشتركة اختيارية (كل جلسة Claude Code في كل الحسابات) · مزامنة الإعدادات بين الحسابات · تنبيهات قرب الحد وتسجيل الدخول · لون لكل حساب في شريط المهام ·
10 لغات منها العربية (من اليمين لليسار).

## التثبيت

حمّل **`CladxSwitcher-Setup-1.0.3.exe`** من [آخر إصدار](https://github.com/TevadYt/cladx-switcher/releases/latest) وشغّله.
يثبّت لحسابك فقط (بدون صلاحيات مدير)، ويضيف اختصاراً في قائمة ابدأ، ويتحدّث في مكانه بدون أن يلمس حساباتك.
قد يظهر ويندوز رسالة «Windows protected your PC» لأن البرنامج جديد وغير موقّع: اختر **More info ← Run anyway**.

بعد التشغيل اضغط **Add account**، وسجّل الدخول مرة واحدة في نافذته، ويبقى مسجّلاً.

## سطر الأوامر ووكلاء الذكاء الاصطناعي

الأمر `cladx` يعرض الحسابات وحدودها (`cladx list`)، والحساب الأوسع (`cladx best`)، وينقل جلسة (`cladx relay last --to best`).
الأوامر `list` و`best` و`sessions` و`tokens` تطبع JSON مع `--json`، بدون توكنز أو عناوين بريد. التفاصيل في [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md).

مهارة [skills/cladx/SKILL.md](skills/cladx/SKILL.md) تعلّم Claude Code وCodex وCursor كيف يعرفون أي حساب عنده مساحة، وكيف ينقلون جلسة بعد ما يستأذنونك.
و[AGENTS.md](AGENTS.md) دليل الوكلاء الذين يشتغلون على الكود نفسه.

## الخصوصية والأمان

- **محلي بالكامل.** لا تتبع ولا خادم خاص بنا. كل حساب يتصل بـ claude.ai لنفسه فقط.
- **بيانات الدخول في مكانها.** لا تُطبع ولا تُسجّل ولا تُصدّر.
- **الحساب الرئيسي محمي.** ملف Claude Desktop الأصلي يُقرأ فقط ولا يُكتب فيه.
- **حساباتك وقواعدها.** [شروط Anthropic](https://www.anthropic.com/legal/consumer-terms) و[سياسة الاستخدام](https://www.anthropic.com/legal/aup) ما زالت تنطبق.

## أسئلة شائعة

<details>
<summary><b>كيف أستخدم أكثر من حساب Claude في نفس الوقت على ويندوز؟</b></summary>

ثبّت Cladx Switcher، اضغط **Add account** وسجّل الدخول مرة واحدة. كل حساب يأخذ ملف Claude Desktop مستقلاً، فتبقى كلها مفتوحة ومسجّلة جنباً إلى جنب.
</details>

<details>
<summary><b>ماذا يحدث لما يقول Claude «usage limit reached»؟</b></summary>

يعرض لك البرنامج أي حساب عنده أكبر مساحة، وينقل جلسة Claude Code إليه، والطيار الآلي يقدر يسويها عنك.
</details>

<details>
<summary><b>هل يسجّل خروجي من Claude Desktop؟</b></summary>

لا. الحساب الرئيسي لا يُعدّل أبداً، وكل حساب مضاف يبقى مسجّلاً مثل أي تثبيت عادي.
</details>

<details>
<summary><b>هل هو مجاني؟ هل يعمل على ماك أو لينكس؟</b></summary>

مجاني بترخيص MIT، ويعمل على ويندوز 10 و11 فقط.
</details>

## الترخيص

[MIT](LICENSE). الكود المصدري كامل في [TevadYt/cladx-switcher](https://github.com/TevadYt/cladx-switcher).
مشروع مستقل، غير تابع لـ Anthropic ولا معتمد منها. «Claude» علامة تجارية لشركة Anthropic, PBC.

</div>
