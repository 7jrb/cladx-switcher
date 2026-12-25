# Contributing

Bug reports, translations and fixes are welcome.

## Report a problem

Open an [issue](https://github.com/7jrb/cladx-switcher/issues/new/choose) with the app's version, your
Windows version, what you did and what happened. Please check screenshots for e-mail addresses first.

A security problem goes to **Security → Report a vulnerability** instead ([SECURITY.md](SECURITY.md)).

## Run it from source

You need Windows 10 or 11 and Python 3.10 or newer.

```powershell
python -m pip install -r requirements.txt
python studio.pyw          # the app
python cladx.py list       # the command line
```

## Before a pull request

```powershell
$env:QT_QPA_PLATFORM = "offscreen"; python -m unittest discover -s tests
python tools\i18n_export.py --check
```

- One change per pull request, with a test when the behaviour changes.
- Keep to Python 3.10: no newer syntax or library calls.
- Keep accounts safe. The user's own profile is only read, nothing prints or logs e-mail addresses,
  cookies or tokens, and the app talks to no new address. The full list is under **Rules** in
  [AGENTS.md](AGENTS.md), and it applies to every change.
- The checks on GitHub run the same two commands on Windows.

## Translations

The files are in [locales/](locales/README.md), one per language. To add a language, start from
`locales/_template.json`. To fix a text, change it in its file. Placeholders such as `{0}` stay as they are.

## License

The project is [GPL-3.0](LICENSE), and so is what you add to it. The name and logo stay trademarks
([NOTICE.md](NOTICE.md)).
