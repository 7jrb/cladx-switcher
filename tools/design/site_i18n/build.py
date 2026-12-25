"""Build the website's other languages from docs/index.html.

docs/index.html (English) and docs/ar/index.html (Arabic) are written by hand. This script:
  1. gives both of them the language menu, hreflang links and the script tags (idempotent);
  2. turns the English page into a template, using strings/en.json to find every text;
  3. writes docs/<lang>/index.html for every other strings/<lang>.json;
  4. rewrites docs/sitemap.xml.

Run after changing the English page or a strings file:
    python -X utf8 tools/design/site_i18n/build.py
A string that is missing from a language falls back to English and is reported.
"""
import hashlib
import html
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DOCS = ROOT / "docs"
STRINGS = HERE / "strings"
BASE = "https://7jrb.github.io/cladx-switcher/"

# code, folder, menu name, html lang, og locale
LANGS = [
    ("en", "", "English", "en", "en_US"),
    ("ar", "ar/", "العربية", "ar", "ar_AR"),
    ("de", "de/", "Deutsch", "de", "de_DE"),
    ("es", "es/", "Español", "es", "es_ES"),
    ("fr", "fr/", "Français", "fr", "fr_FR"),
    ("ja", "ja/", "日本語", "ja", "ja_JP"),
    ("ko", "ko/", "한국어", "ko", "ko_KR"),
    ("pt", "pt/", "Português", "pt-BR", "pt_BR"),
    ("ru", "ru/", "Русский", "ru", "ru_RU"),
    ("zh", "zh/", "中文", "zh-Hans", "zh_CN"),
]
HAND_WRITTEN = {"en", "ar"}
LANGUAGE_WORD = {"en": "Language", "ar": "اللغة"}

MONTHS = {
    "en": "January February March April May June July August September October November December".split(),
    "de": "Januar Februar März April Mai Juni Juli August September Oktober November Dezember".split(),
    "es": "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split(),
    "fr": "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split(),
    "pt": "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split(),
    "ru": "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split(),
}


def date_text(code, iso):
    y, m, d = (int(x) for x in iso.split("-"))
    if code in ("ja", "zh"):
        return f"{y}年{m}月{d}日"
    if code == "ko":
        return f"{y}년 {m}월 {d}일"
    name = MONTHS[code][m - 1]
    return {
        "en": f"{d} {name} {y}",
        "de": f"{d}. {name} {y}",
        "es": f"{d} de {name} de {y}",
        "pt": f"{d} de {name} de {y}",
        "fr": f"{d} {name} {y}",
        "ru": f"{d} {name} {y} г.",
    }[code]


def rel(src_folder, dst_folder):
    if src_folder == dst_folder:
        return "./"
    return ("../" if src_folder else "") + (dst_folder or "")


GLOBE = ('<symbol id="i-globe" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M3 12h18"/>'
         '<path d="M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3Z"/></symbol>')


def menu(code, folder, word):
    name = next(n for c, f, n, *_ in LANGS if c == code)
    items = []
    for c, f, n, hl, _ in LANGS:
        cur = ' aria-current="page"' if c == code else ""
        items.append(f'<li><a href="{rel(folder, f)}" hreflang="{hl}" lang="{hl}"{cur}>{n}</a></li>')
    return (f'<details class="langs"><summary aria-label="{html.escape(word)}: {name}">'
            f'<svg class="i" width="18" height="18" aria-hidden="true"><use href="#i-globe"/></svg>'
            f'<span>{name}</span></summary>\n        <ul>' + "".join(items) + '</ul></details>')


def foot_langs(code, folder, word):
    links = []
    for c, f, n, hl, _ in LANGS:
        cur = ' aria-current="page"' if c == code else ""
        links.append(f'<a href="{rel(folder, f)}" hreflang="{hl}" lang="{hl}"{cur}>{n}</a>')
    return f'<!-- langs --><nav class="foot-langs" aria-label="{html.escape(word)}">' + "".join(links) + "</nav><!-- /langs -->"


def alternates():
    lines = [f'<link rel="alternate" hreflang="{hl}" href="{BASE}{f}">' for c, f, n, hl, _ in LANGS]
    lines.append(f'<link rel="alternate" hreflang="x-default" href="{BASE}">')
    return "\n".join(lines) + "\n"


def stamp(name):
    """Short content hash, added as ?v= so browsers never mix a new page with an old cached file."""
    return hashlib.sha1((DOCS / name).read_bytes()).hexdigest()[:8]


def scripts(folder):
    up = "../" if folder else ""
    return ("<!-- scripts -->\n"
            f'<script src="{up}vendor/gsap.min.js" defer></script>\n'
            f'<script src="{up}vendor/ScrollTrigger.min.js" defer></script>\n'
            f'<script src="{up}vendor/lenis.min.js" defer></script>\n'
            f'<script src="{up}site.js?v={stamp("site.js")}" defer></script>\n'
            "<!-- /scripts -->\n")


def patch_page(text, code, folder, word):
    """Language menu, hreflang, og:locale, sprite icon and scripts; safe to run again."""
    own_locale = next(o for c, *_, o in LANGS if c == code)
    text = re.sub(r'(<link rel="alternate" hreflang="[^"]+" href="[^"]+">\n)+', lambda m: alternates(), text, count=1)
    others = "".join(f'<meta property="og:locale:alternate" content="{o}">\n' for c, *_, o in LANGS if o != own_locale)
    text = re.sub(r'(<meta property="og:locale:alternate" content="[^"]+">\n)+', lambda m: others, text, count=1)
    if 'id="i-globe"' not in text:
        text = text.replace("</svg>\n<a class=\"skip\"", "  " + GLOBE + "\n</svg>\n<a class=\"skip\"", 1)
    new_menu = menu(code, folder, word)
    if '<details class="langs">' in text:
        text = re.sub(r'<details class="langs">.*?</details>', lambda m: new_menu, text, count=1, flags=re.S)
    else:
        text, n = re.subn(r'<a class="lang"[^>]*>[^<]*</a>', lambda m: new_menu, text, count=1)
        assert n == 1, "no language link in the header"
    # the old single language link in the footer
    text = re.sub(r'\n\s*<a href="[^"]*" hreflang="[a-z-]+" lang="[a-zA-Z-]+">[^<]*</a>(?=\n\s*</nav>)', "", text)
    block = foot_langs(code, folder, word)
    if "<!-- langs -->" in text:
        text = re.sub(r"<!-- langs -->.*?<!-- /langs -->", lambda m: block, text, count=1, flags=re.S)
    else:
        text = text.replace("    <small>", "    " + block + "\n    <small>", 1)
    if "<!-- scripts -->" in text:
        text = re.sub(r"<!-- scripts -->.*?<!-- /scripts -->\n", lambda m: scripts(folder), text, count=1, flags=re.S)
    else:
        text = text.replace("</body>", scripts(folder) + "</body>", 1)
    text = re.sub(r'href="((?:\.\./)?)site\.css(?:\?v=\w+)?"', lambda m: f'href="{m.group(1)}site.css?v={stamp("site.css")}"', text)
    codes = ", ".join(f'"{c}"' for c, *_ in LANGS)
    text = re.sub(r'("@type": "WebSite",(?:(?!"@type").)*?"inLanguage": )\[[^\]]*\]', lambda m: m.group(1) + "[" + codes + "]", text, count=1, flags=re.S)
    return text


def flatten(part):
    """Join wrapped text lines into one line (outside <pre>), so strings match whole."""
    out = []
    for i, chunk in enumerate(re.split(r"(<pre\b.*?</pre>)", part, flags=re.S)):
        out.append(chunk if i % 2 else re.sub(r"\n[ \t]*(?=[^<\s])", " ", chunk))
    return "".join(out)


def fill(value, code, version, date):
    return value.replace("{version}", version).replace("{date}", date).replace("{date_text}", date_text(code, date))


def make_template(body, en, version, date):
    body = flatten(body)
    keys = sorted((k for k in en if not k.startswith("_")), key=lambda k: -len(fill(en[k], "en", version, date)))
    for k in keys:
        v = fill(en[k], "en", version, date)
        attr_only = k.endswith("_alt") or k.endswith("_aria")
        n = 0
        if not attr_only:
            body, n = re.subn(re.escape(">" + v + "<"), lambda m: ">{{" + k + "}}<", body)
        body, n2 = re.subn(re.escape('="' + v + '"'), lambda m: '="{{' + k + '}}"', body)
        if n + n2 == 0:
            sys.exit(f"string '{k}' is not on the English page: {v[:70]}")
    return body


def strip_tags(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s))


def head(code, folder, hl, locale, s, version, date):
    h = s["_head"]
    url = BASE + folder
    up = "../" if folder else ""
    others = "".join(f'<meta property="og:locale:alternate" content="{o}">\n' for c, *_, o in LANGS if o != locale)
    faq = [{"@type": "Question", "name": strip_tags(s[f"q{i}"]),
            "acceptedAnswer": {"@type": "Answer", "text": strip_tags(fill(s[f"a{i}"], code, version, date))}}
           for i in range(1, 11)]
    graph = {"@context": "https://schema.org", "@graph": [
        {"@type": "SoftwareApplication", "@id": BASE + "#app", "name": "Cladx Switcher", "alternateName": "cladx",
         "description": h["app_description"], "applicationCategory": "UtilitiesApplication",
         "operatingSystem": "Windows 10, Windows 11", "softwareVersion": version, "dateModified": date,
         "inLanguage": [c for c, *_ in LANGS], "isAccessibleForFree": True,
         "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
         "license": "https://www.gnu.org/licenses/gpl-3.0.html", "url": BASE,
         "downloadUrl": "https://github.com/7jrb/cladx-switcher/releases/latest",
         "softwareRequirements": h["requirements"], "image": BASE + "images/social-preview.jpg",
         "sameAs": ["https://github.com/7jrb/cladx-switcher"]},
        {"@type": "WebPage", "@id": url + "#page", "url": url, "name": h["title"], "inLanguage": hl,
         "about": {"@id": BASE + "#app"}, "isPartOf": {"@id": BASE + "#site"}},
        {"@type": "FAQPage", "@id": url + "#faq", "inLanguage": hl, "mainEntity": faq},
    ]}
    e = html.escape
    return f"""<!doctype html>
<html lang="{hl}" dir="ltr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(h["title"])}</title>
<meta name="description" content="{e(h["description"])}">
<link rel="canonical" href="{url}">
{alternates()}<link rel="alternate" type="text/plain" title="llms.txt" href="{up}llms.txt">
<link rel="icon" type="image/png" href="{up}images/favicon-48.png">
<link rel="apple-touch-icon" href="{up}images/emblem-192.png">
<link rel="stylesheet" href="{up}site.css?v={stamp("site.css")}">
<meta name="theme-color" content="#0b090b">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Cladx Switcher">
<meta property="og:title" content="{e(h["og_title"])}">
<meta property="og:description" content="{e(h["og_description"])}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{BASE}images/social-preview.jpg">
<meta property="og:image:width" content="1280">
<meta property="og:image:height" content="640">
<meta property="og:locale" content="{locale}">
{others}<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">
{json.dumps(graph, ensure_ascii=False, indent=2)}
</script>
</head>
"""


def sitemap(date):
    alt = "".join(f'    <xhtml:link rel="alternate" hreflang="{hl}" href="{BASE}{f}"/>\n' for c, f, n, hl, _ in LANGS)
    alt += f'    <xhtml:link rel="alternate" hreflang="x-default" href="{BASE}"/>\n'
    urls = "".join(f"  <url>\n    <loc>{BASE}{f}</loc>\n    <lastmod>{date}</lastmod>\n{alt}  </url>\n" for c, f, *_ in LANGS)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
            + urls + "</urlset>\n")


def main():
    en = json.loads((STRINGS / "en.json").read_text(encoding="utf-8"))
    en_path, ar_path = DOCS / "index.html", DOCS / "ar" / "index.html"
    en_page = en_path.read_text(encoding="utf-8")
    version = re.search(r'"softwareVersion": "([^"]+)"', en_page).group(1)
    date = re.search(r'"dateModified": "([^"]+)"', en_page).group(1)

    en_page = patch_page(en_page, "en", "", LANGUAGE_WORD["en"])
    en_path.write_text(en_page, encoding="utf-8", newline="\n")
    ar_path.write_text(patch_page(ar_path.read_text(encoding="utf-8"), "ar", "ar/", LANGUAGE_WORD["ar"]),
                       encoding="utf-8", newline="\n")

    body = en_page[en_page.index("<body>"):]
    template = make_template(body, en, version, date)
    left = re.findall(r">([^<>{}\n]*[A-Za-z]{4,}[^<>{}\n]*)<", template)
    keep = {"Cladx ", "Switcher", "GitHub", "llms.txt", "cladx", "AGENTS.md", "English", "Deutsch", "Español", "Français", "Português"}
    left = [t for t in left if t.strip() and t.strip() not in keep and not t.strip().startswith(("&gt;", "cladx "))]
    if left:
        print("English text without a string key:", left)

    for code, folder, name, hl, locale in LANGS:
        if code in HAND_WRITTEN:
            continue
        f = STRINGS / f"{code}.json"
        if not f.exists():
            print(f"skip {code}: no strings file")
            continue
        s = json.loads(f.read_text(encoding="utf-8"))
        missing = [k for k in en if k not in s and not k.startswith("_")]
        missing += [k for k in en["_head"] if k not in s.get("_head", {})]
        if missing:
            print(f"{code}: missing {missing} (English used)")
        s = {**en, **s, "_head": {**en["_head"], **s.get("_head", {})}}
        page_body = re.sub(r"\{\{(\w+)\}\}", lambda m: fill(s[m.group(1)], code, version, date), template)
        page_body = (page_body.replace('src="images/', 'src="../images/').replace('src="img/', 'src="../img/')
                     .replace('src="video/', 'src="../video/').replace('poster="video/', 'poster="../video/')
                     .replace('href="llms', 'href="../llms'))
        word = s["_head"]["language_menu"]
        page_body = patch_page(page_body, code, folder, word)
        out = DOCS / folder / "index.html"
        out.parent.mkdir(exist_ok=True)
        out.write_text(head(code, folder, hl, locale, s, version, date) + page_body, encoding="utf-8", newline="\n")
        print("wrote", out.relative_to(ROOT))

    (DOCS / "sitemap.xml").write_text(sitemap(date), encoding="utf-8", newline="\n")
    print("version", version, "date", date)


if __name__ == "__main__":
    main()
