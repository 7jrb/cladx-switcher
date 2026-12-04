<p align="center">
  <img src="docs/images/banner.jpg" alt="Cladx Switcher — Every Claude account. One switcher." width="100%">
</p>

<p align="center">
  <b>Every Claude Desktop account open at once, every limit at a glance,<br>
  and your Claude Code session moves on when one runs out.</b>
</p>

<p align="center">
  <a href="https://github.com/TevadYt/cladx-switcher-releases/releases/latest"><img alt="Download for Windows" src="https://img.shields.io/badge/Download%20for%20Windows-v1.0.1-E97851?style=for-the-badge&logo=windows&logoColor=white&labelColor=1A1718" height="44"></a>
</p>

<p align="center">
  <img alt="Windows 10 / 11" src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=for-the-badge&logo=windows&logoColor=white">
  <!-- source-only --><img alt="Python 3.10+" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white"><!-- /source-only -->
  <img alt="10 languages" src="https://img.shields.io/badge/Languages-10-E07A5F?style=for-the-badge">
  <img alt="MIT" src="https://img.shields.io/badge/License-MIT-D8B98A?style=for-the-badge">
</p>

<p align="center">
  <a href="#features">Features</a> ·
  <a href="#install">Install</a> ·
  <a href="#command-line">Command line</a> ·
  <a href="#privacy-and-safety">Privacy</a> ·
  <a href="#faq">FAQ</a><!-- source-only --> ·
  <a href="#project-layout">Layout</a><!-- /source-only -->
</p>

<p align="center">
  <img src="docs/images/motion.gif" alt="The Cladx Switcher dashboard: account cards with live 5-hour and weekly usage rings" width="820">
</p>

Claude Desktop runs one account at a time. Cladx Switcher gives each of your accounts its own
isolated window, all open together, and shows how much of every limit is left.
Your current sign-in stays the **Main** account and is never touched.

## Features

<img src="docs/images/sections/section-glance.svg" width="100%" alt="01 Every account at a glance">

<p align="center">Live 5-hour and weekly rings for every account, and the one with the most room is always named.</p>
<p align="center"><img src="docs/images/hero.jpg" width="760" alt="Dashboard with six accounts"></p>

<img src="docs/images/sections/section-relay.svg" width="100%" alt="02 Move a session to another account">

<p align="center">Continue a Claude Code session in another account, as a compact summary (about 95% fewer tokens) or a full copy. The original stays, and every move can be undone.</p>
<p align="center"><img src="docs/images/relay.jpg" width="760" alt="Moving a session from PRO to ULTRA"></p>

<img src="docs/images/sections/section-autopilot.svg" width="100%" alt="03 Autopilot when a limit hits">

<p align="center">A session stops on a limit? It moves to the best account: ask first, automatic, or off.</p>
<p align="center"><img src="docs/images/autopilot.jpg" width="760" alt="Autopilot card: PRO hit its limit"></p>

<img src="docs/images/sections/section-forecast.svg" width="100%" alt="04 History, resets and forecast">

<p align="center">Two weeks of daily usage, every reset time, and whether the week will last at this pace.</p>
<p align="center"><img src="docs/images/forecast.jpg" width="760" alt="Usage history and forecast"></p>

<img src="docs/images/sections/section-search.svg" width="100%" alt="05 Search every account at once">

<p align="center">Find any conversation by a word in it, across all accounts, then open or move it.</p>
<p align="center"><img src="docs/images/search.jpg" width="760" alt="Searching conversations across accounts"></p>

<img src="docs/images/sections/section-modes.svg" width="100%" alt="06 Work modes and project binding">

<p align="center">Open a group of accounts in one click, and tie a project folder to the account that continues it.</p>
<p align="center"><img src="docs/images/work-modes.jpg" width="760" alt="Work modes"></p>

<img src="docs/images/sections/section-pin.svg" width="100%" alt="07 PIN lock and settings backup">

<p align="center">Lock the app with a PIN. Export and import your settings; the PIN never leaves.</p>
<p align="center"><img src="docs/images/pin.jpg" width="760" alt="PIN lock"></p>

<img src="docs/images/sections/section-floating.svg" width="100%" alt="08 Floating bar, tray and hotkeys">

<p align="center">An always-on-top bar, a tray ring for the best account, and <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>1</kbd>…<kbd>9</kbd> to jump to any account.</p>
<p align="center"><img src="docs/images/floating-bar.jpg" width="760" alt="Floating bar"></p>

<img src="docs/images/sections/section-tokens.svg" width="100%" alt="09 Token usage for every account">

<p align="center">Tokens per account and in total, for today, 7 days, 30 days or all time. Counted on your PC only.</p>
<p align="center"><img src="docs/images/tokens.jpg" width="760" alt="Token usage across all accounts"></p>

<img src="docs/images/sections/section-warmup.svg" width="100%" alt="10 Warm-up while you sleep">

<p align="center">At a time you pick, each chosen account sends one tiny message, so its 5-hour window is already running when you start. Off by default.</p>
<p align="center"><img src="docs/images/warmup.jpg" width="760" alt="Scheduled warm-up at 05:00"></p>

**Also:** setup sync between accounts · near-limit and sign-in reminders · a colour per account on
the taskbar · 10 languages, including Arabic (right-to-left) · motion that follows Windows settings.

## Install

**Easiest:** download **`CladxSwitcher-Setup-1.0.1.exe`** from the [latest release](https://github.com/TevadYt/cladx-switcher-releases/releases/latest)
and run it. It installs for you only (no admin rights), adds a Start-menu shortcut, and updates in place
without touching your accounts. Windows may show "Windows protected your PC" for a new, unsigned app:
choose **More info → Run anyway**. Uninstall any time from **Settings → Apps**.

<!-- source-only -->
**From source** (Windows 10 or 11, [Claude Desktop](https://claude.ai/download), [Python 3.10+](https://www.python.org/downloads/windows/)):

```powershell
git clone https://github.com/TevadYt/cladx-switcher.git
cd cladx-switcher
python -m pip install -r requirements.txt
.\start_studio.bat
```

<!-- /source-only -->

A short guide opens on first run. **Add account** creates an isolated profile; sign in once in its
window and it stays signed in. A Start-menu shortcut is added for you.

## Command line

```text
cladx list | best | switch <n|name|best>
cladx sessions | relay <last|n> --to <n|name|best|auto>
cladx tokens [--period today|7d|30d|all]
cladx warmup now|schedule|unschedule|status
cladx statusline                  # one line for Claude Code's status line
```

Every command takes `--json`. Recipes for PowerToys, AutoHotkey and the status line:
[docs/INTEGRATIONS.md](docs/INTEGRATIONS.md).

## Privacy and safety

- **Local only.** No telemetry and no server of ours. Each account only talks to claude.ai for itself.
- **Credentials stay put.** Sign-in data is never printed, logged or exported.
- **Main is protected.** Your original Claude Desktop profile is only read, never written.
- **Your accounts, their rules.** Anthropic's [Consumer Terms](https://www.anthropic.com/legal/consumer-terms)
  and [Usage Policy](https://www.anthropic.com/legal/aup) still apply.

## FAQ

<details>
<summary><b>Will it sign me out of Claude Desktop?</b></summary>

No. Main is never modified, and each added account stays signed in like a normal install.
</details>

<details>
<summary><b>Why is the token total so large?</b></summary>

Most of it is <i>cache read</i>: context re-sent each turn, far cheaper than new input. Each kind has its own column.
</details>

<!-- source-only -->
<details>
<summary><b>How do I build an .exe or run the tests?</b></summary>

`python tools\build_exe.py` writes `dist\CladxSwitcher\` (app + `cladx.exe`).
`python -m unittest discover -s tests` runs the tests.
</details>
<!-- /source-only -->

<!-- source-only -->
## Project layout

```text
app/          all the Python code: accounts, usage, relay, windows, dialogs, command line
qml/          the main window (QML, Obsidian Ember look)
assets/       emblem, tray and card art, taskbar themes
locales/      translations (English is built in, Arabic is the source)
installer/    the branded Setup window
packaging/    PyInstaller specs, winget and Scoop templates
tools/        build, release, translation and design helpers
tests/        unit tests
docs/         README images and integration recipes

studio.pyw    starts the app           start_studio.bat   the same, by double-click
cladx.py      the command line         cladx.cmd          the same, from any terminal
```

<!-- /source-only -->

## License

[MIT](LICENSE). The full source code is open at [TevadYt/cladx-switcher](https://github.com/TevadYt/cladx-switcher);
security reports go through its [security policy](https://github.com/TevadYt/cladx-switcher/security/policy).
An independent project, not affiliated with or endorsed by Anthropic.
"Claude" is a trademark of Anthropic, PBC.
