<p align="center">
  <img src="docs/images/banner.jpg" alt="Cladx Switcher — Every Claude account. One switcher." width="100%">
</p>

<p align="center">
  <b>Run several Claude Desktop accounts side by side on Windows, see every account's limits at a glance,<br>
  and move a Claude Code session to another account when one runs out.</b>
</p>

<p align="center">
  <img alt="Windows 10 / 11" src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=for-the-badge&logo=windows&logoColor=white">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white">
  <img alt="Qt for Python" src="https://img.shields.io/badge/UI-PySide6%20%2F%20QML-41CD52?style=for-the-badge&logo=qt&logoColor=white">
  <img alt="10 languages" src="https://img.shields.io/badge/Languages-10-E07A5F?style=for-the-badge">
  <img alt="MIT" src="https://img.shields.io/badge/License-MIT-D8B98A?style=for-the-badge">
</p>

<p align="center">
  <a href="#features">Features</a> ·
  <a href="#install">Install</a> ·
  <a href="#first-run">First run</a> ·
  <a href="#command-line">Command line</a> ·
  <a href="#privacy-and-safety">Privacy</a> ·
  <a href="#faq">FAQ</a> ·
  <a href="#build-from-source">Build</a>
</p>

---

<p align="center">
  <img src="docs/images/motion.gif" alt="The Cladx Switcher dashboard: account cards with live 5-hour and weekly usage rings" width="820">
</p>

## Why

Claude Desktop runs one account at a time. If you have a personal Pro plan, a Max plan and a Team
seat, you sign out and in again, lose your place, and never quite know which account still has room.

Cladx Switcher gives every account its own isolated copy of Claude Desktop, all open at once, and a
dashboard that shows how much of each account's 5-hour and weekly limit is left. When one account hits
its limit in the middle of a Claude Code session, the session moves to the account with the most room
and continues where it stopped.

Your current Claude Desktop sign-in stays the **Main** account. It is never modified.

## Features

<table>
<tr>
<td width="50%" valign="top">

### Every account at a glance
Each account is a card with live **5-hour** and **weekly** usage rings, its plan, its sign-in state
and when it resets. A banner always names the account with the most room, one click away.

</td>
<td width="50%"><img src="docs/images/hero.jpg" alt="Dashboard with six accounts"></td>
</tr>
<tr>
<td width="50%"><img src="docs/images/relay.jpg" alt="Moving a session from PRO to ULTRA"></td>
<td width="50%" valign="top">

### Move a session to another account
Pick a Claude Code session and the account to continue in. By default it travels as a compact
summary of the work (often around 95% fewer tokens than the full conversation); a full copy is one
click away. The original stays untouched, and every move can be undone.

</td>
</tr>
<tr>
<td width="50%" valign="top">

### Autopilot when a limit hits
When a session stops on a usage limit, a small card in the corner offers to continue it on the best
account, or does it by itself after a short countdown. You choose: ask, automatic, or off.

</td>
<td width="50%"><img src="docs/images/autopilot.jpg" alt="Autopilot card: PRO hit its limit"></td>
</tr>
<tr>
<td width="50%"><img src="docs/images/forecast.jpg" alt="Usage history and forecast"></td>
<td width="50%" valign="top">

### History, resets and forecast
Daily usage per account for the last two weeks, when each window resets, and whether the week will
last at the current pace.

</td>
</tr>
<tr>
<td width="50%" valign="top">

### Search every account at once
Find a conversation by a word in it, across all accounts, then open its account or move it.

</td>
<td width="50%"><img src="docs/images/search.jpg" alt="Searching conversations across accounts"></td>
</tr>
<tr>
<td width="50%"><img src="docs/images/work-modes.jpg" alt="Work modes"></td>
<td width="50%" valign="top">

### Work modes and project binding
Open a named group of accounts in one click ("Client work", "Heavy refactor"), and bind a project
folder to the account that should continue its sessions.

</td>
</tr>
<tr>
<td width="50%" valign="top">

### PIN lock and settings backup
Lock the app with a PIN, and export or import your settings (the PIN itself is never exported).

</td>
<td width="50%"><img src="docs/images/pin.jpg" alt="PIN lock"></td>
</tr>
<tr>
<td width="50%"><img src="docs/images/floating-bar.jpg" alt="Floating bar"></td>
<td width="50%" valign="top">

### Floating bar, tray and hotkeys
An always-on-top pill bar to switch accounts, a tray icon whose ring shows the best account's
remaining quota, and global hotkeys: <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>1</kbd>…<kbd>9</kbd> to
bring an account up, <kbd>0</kbd> for the best one, <kbd>R</kbd> to move your current session.

</td>
</tr>
<tr>
<td width="50%" valign="top">

### Token usage for every account
How many tokens each account has used in Claude Code (input, output, cache write, cache read) for
today, the last 7 or 30 days, or all time, with each account's share and the total for all of them.
Read from the session transcripts on your PC; nothing is sent anywhere.

</td>
<td width="50%"><img src="docs/images/tokens.jpg" alt="Token usage across all accounts"></td>
</tr>
<tr>
<td width="50%"><img src="docs/images/warmup.jpg" alt="Scheduled warm-up at 05:00"></td>
<td width="50%" valign="top">

### Start the 5-hour window while you sleep
At a time you choose, each selected account sends one tiny message, so its 5-hour window is already
running when you sit down and renews sooner. Runs from Windows Task Scheduler and can wake the PC.
Off by default; the main account joins only if you tick it.

</td>
</tr>
</table>

### And also

| | |
|---|---|
| **Setup sync** | Copy MCP servers and Desktop extensions from one account to the others. Add-only, with a backup. |
| **Reminders** | Near-limit alerts at the level you set, a note when an account is available again, a reminder three days before a sign-in expires, and a weekly summary. |
| **Window themes** | Each account gets its own colour on the taskbar and in its title bar, so you always know which one you are in. |
| **10 languages** | English, العربية (right-to-left), 中文, Español, Português, Русский, 日本語, Deutsch, Français, 한국어. |
| **Motion** | Cards, rings, dialogs and menus animate; everything turns instant when Windows "Animation effects" is off. |

## Install

**Requirements:** Windows 10 or 11, [Claude Desktop](https://claude.ai/download) installed, and
[Python 3.10+](https://www.python.org/downloads/windows/).

```powershell
git clone https://github.com/TevadYt/cladx-switcher.git
cd cladx-switcher
python -m pip install -r requirements.txt
.\start_studio.bat
```

The app puts a **Cladx Switcher** shortcut in the Start menu on first run. To start it with Windows,
turn on *Start with Windows* in Settings; it then waits in the tray.

A standalone `.exe` build (no Python needed) is described in [Build from source](#build-from-source).

## First run

1. A three-step guide opens: language, adding accounts, and how much automation you want.
2. **Add account** creates a new isolated profile and opens its Claude Desktop window. Sign in there
   once. Each profile keeps its own sign-in; nothing is shared between accounts.
3. The dashboard fills in each account's usage within a few seconds. Click a card to bring that
   account's window to the front, or launch it.

## Command line

`cladx` (or `cladx.cmd` from the project folder) controls the app from any terminal:

```text
cladx list [--json]                      accounts and their usage
cladx best [--json]                      the account with the most room right now
cladx switch <n|name|best>               bring an account up
cladx sessions [-n 15] [--json]          recent Claude Code sessions
cladx relay <last|n|text> --to <n|name|best|auto>
cladx tokens [--period today|7d|30d|all] [--json]
cladx warmup now|schedule|unschedule|status
cladx statusline                         one line for Claude Code's status line
```

Show the best account inside Claude Code's own status line:

```json
{ "statusLine": { "type": "command", "command": "cladx statusline" } }
```

More recipes (PowerToys, AutoHotkey, JSON fields) are in [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md).

## How it works

- Every extra account is a separate Claude Desktop **user-data folder**, started with its own
  profile, so sign-ins, settings and conversations never mix. The Main account's own folder is only
  read, never written.
- Usage comes from each account's own claude.ai session, asked for by that account's profile only.
- A moved session is written as a new Claude Code session in the target account; the original is
  left as it was.
- All settings, history and caches live in the local `data/` folder next to the app.

## Privacy and safety

- **Local only.** No telemetry, no analytics, no server of ours. The only network calls are the
  usage requests each account makes to claude.ai for itself, and the messages you choose to send.
- **No credentials leave the machine.** Sign-in data is read in memory where a feature needs it and
  is never printed, logged or exported.
- **Main is protected.** The app never writes to your original Claude Desktop profile.
- **Use it within the rules.** Each account must be yours, and Anthropic's
  [Consumer Terms](https://www.anthropic.com/legal/consumer-terms) and
  [Usage Policy](https://www.anthropic.com/legal/aup) still apply to how you use them. Features like
  autopilot and scheduled warm-up are tools; whether and how you use them is up to you.

## FAQ

<details>
<summary><b>Will this sign me out of Claude Desktop?</b></summary>

No. Main is never modified, and every other account signs in once in its own window and stays signed
in like any Claude Desktop install.
</details>

<details>
<summary><b>Why does "Total" in Token usage look so large?</b></summary>

Most of it is <i>cache read</i>: context that Claude Code re-sends on every turn and that costs far less
than new input. The columns show each kind separately.
</details>

<details>
<summary><b>Are regular chats counted in Token usage?</b></summary>

No. Only Claude Code sessions store token numbers on disk. Sessions you start from a terminal belong
to no account profile and are listed apart.
</details>

<details>
<summary><b>Can I turn the animations off?</b></summary>

Yes: Settings → General → <i>Interface motion and effects</i>. They also turn off by themselves when
Windows "Animation effects" is off.
</details>

## Build from source

```powershell
python -m pip install -r requirements.txt pyinstaller
python tools\build_exe.py
```

This writes `dist\CladxSwitcher\` with `CladxSwitcher.exe` (the app) and `cladx.exe` (the command
line), plus a zip and its SHA-256. Winget and Scoop templates are in [packaging/](packaging/).

Run the tests:

```powershell
python -m unittest discover -s tests
```

### Translations

UI strings are written once in the source and translated in `locales/<code>.json`.
`python tools\i18n_export.py --check` lists anything missing per language.

## License

[MIT](LICENSE).

Cladx Switcher is an independent project. It is not affiliated with, endorsed by, or sponsored by
Anthropic. "Claude" and "Claude Desktop" are trademarks of Anthropic, PBC.
