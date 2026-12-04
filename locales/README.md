# Translations

Each file maps the English UI text to its translation. English (`i18n.EN`) is the fallback for any
string a file does not have yet, so a partly translated language still works.

| File | Language |
|---|---|
| `zh.json` | 简体中文 |
| `es.json` | Español |
| `pt.json` | Português (Brasil) |
| `ru.json` | Русский |
| `ja.json` | 日本語 |
| `de.json` | Deutsch |
| `fr.json` | Français |
| `ko.json` | 한국어 |

Arabic and English are built in (`i18n.py`).

**Fix or add a translation:** edit the value, keep placeholders like `{0}` and `{1:,}` and line
breaks (`\n`) exactly as in the English key, then run `python -m unittest discover -s tests`.

**Add a language:** `python tools/i18n_export.py` writes `_template.json`; copy it to
`<code>.json`, fill the values, and add the code to `LANGS`, `LANG_NAMES` and `SHORT` in `i18n.py`.
`python tools/i18n_export.py --check` lists what each file is still missing.

Corrections from native speakers are very welcome — the first versions were machine-assisted.
