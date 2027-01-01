<p align="center">
  <img src="docs/images/banner.jpg" alt="Cladx Switcher — Every Claude account. One switcher." width="100%">
</p>

<h1 align="center">Cladx Switcher</h1>

<p align="center">
  <b>Every Claude Desktop account open at once, every limit at a glance,<br>
  and your Claude Code session moves on when one runs out.</b>
</p>

<p align="center">
  <a href="https://github.com/7jrb/cladx-switcher/releases/latest"><img alt="Download for Windows" src="https://img.shields.io/badge/Download%20for%20Windows-v1.0.25-E97851?style=for-the-badge&logo=windows&logoColor=white&labelColor=1A1718" height="44"></a>
</p>

<p align="center">
  <img alt="Windows 10 / 11" src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=for-the-badge&logo=windows&logoColor=white">
  <!-- source-only --><img alt="Python 3.10+" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white"><!-- /source-only -->
  <img alt="10 languages" src="https://img.shields.io/badge/Languages-10-E07A5F?style=for-the-badge">
  <img alt="GPL-3.0" src="https://img.shields.io/badge/License-GPL--3.0-D8B98A?style=for-the-badge">
</p>

<p align="center">
  <a href="#features">Features</a> ·
  <a href="#install">Install</a> ·
  <a href="#command-line">Command line</a> ·
  <a href="#privacy-and-safety">Privacy</a> ·
  <a href="#faq">FAQ</a> ·
  <a href="https://7jrb.github.io/cladx-switcher/">Website</a><!-- source-only --> ·
  <a href="#project-layout">Layout</a><!-- /source-only --> ·
  <a href="README.ar.md">العربية</a>
</p>

<p align="center">
  <a href="https://7jrb.github.io/cladx-switcher/#film"><img src="docs/images/film/teaser.webp" alt="Watch the 56-second film of Cladx Switcher" width="820"></a><br>
  <a href="https://7jrb.github.io/cladx-switcher/#film"><b>Watch the film</b></a> (56 seconds, with sound)
</p>

**Cladx Switcher is a free, open-source Windows app for people who use more than one Claude account.**
Claude Desktop runs one account at a time. Cladx Switcher gives each of your accounts its own
isolated window, all open together, and shows how much of every 5-hour and weekly usage limit is left.
When one account hits its limit, your Claude Code session continues in another.
Your current sign-in stays the **Main** account and is never touched.

**Who it is for:** anyone with several Claude Pro, Max or Team accounts (work and personal, or one
per client), and Claude Code users who keep running into "usage limit reached" mid-task.

<p align="center"><img src="docs/images/film/accounts.webp" width="760" alt="Six accounts open at once, each in its own window with its 5-hour and weekly bars"></p>

## Features

<h3><img src="docs/images/sections/section-glance.svg" width="100%" alt="01 · See every Claude account's 5-hour and weekly usage limits at a glance"></h3>

<p align="center">Live 5-hour and weekly rings for every account, and the one with the most room is always named.</p>
<p align="center"><img src="docs/images/film/limits.webp" width="760" alt="The dashboard fills with every account's usage, and the best account lights up"></p>

<h3><img src="docs/images/sections/section-relay.svg" width="100%" alt="02 · Move a Claude Code session to another account"></h3>

<p align="center">Continue a Claude Code session in another account, as the same conversation with nothing copied or as a compact summary (about 95% fewer tokens). That account's window opens on it by itself, with no restart. The old session stays, or is archived so you never carry on in the wrong place.</p>
<p align="center"><img src="docs/images/film/move.webp" width="760" alt="A session leaves the PRO account and continues in ULTRA"></p>

<h3><img src="docs/images/sections/section-autopilot.svg" width="100%" alt="03 · Autopilot: continue automatically when a usage limit is reached"></h3>

<p align="center">A session stops on a limit? It moves to the best account: ask first, automatic, or off.</p>
<p align="center"><img src="docs/images/film/autopilot.webp" width="760" alt="The autopilot card counts down, then the session moves to ULTRA by itself"></p>

<h3><img src="docs/images/sections/section-forecast.svg" width="100%" alt="04 · Usage history, reset times and weekly forecast"></h3>

<p align="center">Two weeks of daily usage, every reset time, and whether the week will last at this pace.</p>
<p align="center"><img src="docs/images/forecast.jpg" width="760" alt="Usage history and forecast"></p>

<h3><img src="docs/images/sections/section-search.svg" width="100%" alt="05 · Search conversations across every Claude account"></h3>

<p align="center">Find any conversation by a word in it, across all accounts, then open or move it.</p>
<p align="center"><img src="docs/images/film/search.webp" width="760" alt="Searching a word across every account"></p>

<h3><img src="docs/images/sections/section-modes.svg" width="100%" alt="06 · Work modes and project-to-account binding"></h3>

<p align="center">Open a group of accounts in one click, and tie a project folder to the account that continues it.</p>
<p align="center"><img src="docs/images/work-modes.jpg" width="760" alt="Work modes"></p>

<h3><img src="docs/images/sections/section-pin.svg" width="100%" alt="07 · PIN lock and settings backup"></h3>

<p align="center">Lock the app with a PIN. Export and import your settings; the PIN never leaves.</p>
<p align="center"><img src="docs/images/pin.jpg" width="760" alt="PIN lock"></p>

<h3><img src="docs/images/sections/section-floating.svg" width="100%" alt="08 · Floating bar, tray icon and global hotkeys"></h3>

<p align="center">An always-on-top bar, a tray ring for the best account, and <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>1</kbd>…<kbd>9</kbd> to jump to any account.</p>
<p align="center"><img src="docs/images/film/hotkeys.webp" width="760" alt="Ctrl, Alt and a number jump to that account on the floating bar"></p>

<h3><img src="docs/images/sections/section-tokens.svg" width="100%" alt="09 · Token usage per account: today, 7 days, 30 days, all time"></h3>

<p align="center">Tokens per account and in total, for today, 7 days, 30 days or all time, with what the same tokens would cost at API prices. Counted on your PC only.</p>
<p align="center"><img src="docs/images/film/tokens.webp" width="760" alt="Token usage per account for the last 7 days"></p>

<h3><img src="docs/images/sections/section-warmup.svg" width="100%" alt="10 · Warm-up: start the 5-hour window before you wake up"></h3>

<p align="center">At a time you pick, each chosen account sends one tiny message, so its 5-hour window is already running when you start. Off by default.</p>
<p align="center"><img src="docs/images/warmup.jpg" width="760" alt="Scheduled warm-up at 05:00"></p>

<h3><img src="docs/images/sections/section-chatgpt.svg" width="100%" alt="11 · ChatGPT accounts, each in its own window"></h3>

<p align="center">Add ChatGPT accounts and each one opens in its own ChatGPT window, all at once, with its 5-hour and weekly limits. Copy chats and projects from one account to another, and undo the last move. Your own ChatGPT is only read. Needs the ChatGPT app for Windows.</p>
<p align="center"><img src="docs/images/film/chatgpt.webp" width="760" alt="The ChatGPT accounts window, with one window for each account behind it"></p>

**New in 1.0.25, worth installing:** no more accounts that will not open because Claude is stuck in the middle of its own update ("currently updating"). Windows finishes that update only once every Claude window is closed, so the app now offers to close them, waits, and opens the same accounts again. When Claude itself is damaged, the message says what to do instead of a Windows error code. The floating bar shows every account whole. From this version on, a release can be marked as required: an older app then asks you to update before you go on.

**In 1.0.24:** Skydive, ChatGPT's voice and computer control, now starts in every ChatGPT account opened from Cladx, not only in your own. The move button on a Claude window takes the session on screen, not another one still working behind it.

**In 1.0.23:** fixes only, worth installing. Account shortcuts and taskbar pins open their account again in the installed app. A session moved away and back no longer ends up archived in both accounts, and moves work for an account hidden in the tray. An account whose sign-in expired says so instead of showing old numbers. Moving a ChatGPT chat again never replaces work done in the other copy. Settings survive a damaged or locked file. The app no longer closes by itself when an account's menu is open during an update of the cards, no longer gains memory day after day, and problem reports leave out names however a path is written.

**In 1.0.22**

- **ChatGPT accounts** (above), in Tools and as `cladx gpt list | open | chats | move`.
- **Update Claude** in the Tools menu: waits for sessions that are answering, closes every account's window, installs the update, and opens the same accounts again. Claude's own updater does not work inside an added account's window.
- **Moves that survive a Claude update:** after Claude updates, the app checks that its session files still have the shape it knows before it writes to them. Until then a move uses Claude's own link.
- **When a plan ends, to the hour:** the card shows the day and the time, and counts the last day in hours. Ended and free accounts go to the bottom of the list, or hide.
- **Moves never close a window.** An account's window that is open stays open, and a move that is waiting can be seen and called off.
- **Lighter in Arabic** (about 34 MB less memory), and the app no longer quits when its last visible window closes.

**In 1.0.21:** a cleaner app: an eight-line tray menu, the same menu for a session wherever it shows, "x% left" everywhere, and a **Move stopped sessions** button for the sessions held up by a used-up account.

**Also:** an optional shared session library (every Claude Code session in every account) · setup sync between accounts · near-limit and sign-in reminders · a colour per account on
the taskbar · 10 languages, including Arabic (right-to-left) · motion that follows Windows settings.

## Install

**Easiest:** download **`CladxSwitcher-Setup-1.0.25.exe`** from the [latest release](https://github.com/7jrb/cladx-switcher/releases/latest)
and run it. It installs for you only (no admin rights), adds a Start-menu shortcut, and updates in place
without touching your accounts. Windows may show "Windows protected your PC" for a new, unsigned app:
choose **More info → Run anyway**. Uninstall any time from **Settings → Apps**.

No Claude Desktop yet? The app says so at the top of its window: **Install Claude** installs it with
winget (Windows' own installer, from Anthropic's download server), or **Locate it** if it is somewhere unusual.

<!-- source-only -->
**From source** (Windows 10 or 11, [Claude Desktop](https://claude.ai/download), [Python 3.10+](https://www.python.org/downloads/windows/)):

```powershell
git clone https://github.com/7jrb/cladx-switcher.git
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
cladx sessions | relay <last|n> --to <n|name|best|auto> [--full-copy] [--archive]
cladx tokens [--period today|7d|30d|all]
cladx parallel "task 1" "task 2" [--dry-run]   # one task per account, side by side
cladx warmup now|schedule|unschedule|status
cladx gpt list|open|chats|move    # ChatGPT accounts
cladx statusline                  # one line for Claude Code's status line
```

`list`, `best`, `sessions`, `tokens`, `share` and `warmup status` print JSON with `--json`. Recipes for
PowerToys, AutoHotkey and the status line: [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md).

**AI agents:** [skills/cladx/SKILL.md](skills/cladx/SKILL.md) teaches Claude Code, Codex or Cursor to
check which account has room and to move a session (after asking you). [AGENTS.md](AGENTS.md) is the
guide for agents working on the code, and [llms.txt](llms.txt) is the one-page summary.

## Privacy and safety

- **Local only.** No telemetry and no server of ours. Each account only talks to its own service: claude.ai for Claude, and chatgpt.com for ChatGPT accounts (their usage, only while that window of the app is open or you run `cladx gpt list`). Error reports (versions, the error and where in the code it happened, the end of the log; no e-mail, account names, conversations or tokens) reach the developer only when you press **Send report to the developer** on an error box, or after you switch on **Send error reports to the developer automatically** (the app asks once; off until you say yes).
- **Credentials stay put.** Sign-in data is never printed, logged or exported.
- **Plain, sparing requests.** Usage is read every 10 minutes by default (20 in the tray, 30 for a
  closed account), and each request names the app (`CladxSwitcher/<version>`) instead of posing as a browser.
- **Main is protected.** Your original Claude Desktop profile is only read, never written.
- **Your accounts, their rules.** Anthropic's [Consumer Terms](https://www.anthropic.com/legal/consumer-terms)
  and [Usage Policy](https://www.anthropic.com/legal/aup) still apply.
- **Built in the open.** Release files are built from this repository by GitHub Actions
  ([release workflow](.github/workflows/release.yml)). See the [Code signing policy](CODE_SIGNING_POLICY.md)
  for what is signed, by whom, and every network request the app makes.

## FAQ

<details>
<summary><b>Will it sign me out of Claude Desktop?</b></summary>

No. Main is never modified, and each added account stays signed in like a normal install.
</details>

<details>
<summary><b>How do I use multiple Claude accounts at the same time on Windows?</b></summary>

Install Cladx Switcher, press <b>Add account</b> and sign in once in the new window. Each account
gets its own isolated Claude Desktop profile, so all of them stay open and signed in side by side.
</details>

<details>
<summary><b>What happens when Claude says "usage limit reached"?</b></summary>

Cladx Switcher shows which of your accounts has the most room left. For Claude Code it can move the
session there, as the same conversation with nothing copied or as a compact summary (about 95% fewer
tokens), and Autopilot can do it for you. That account's window opens on it by itself. The old session
stays, or is archived if you choose.
</details>

<details>
<summary><b>Can I see when my Claude limit resets?</b></summary>

Yes. Every account shows its 5-hour and weekly usage, the exact reset times, two weeks of history,
and whether the week will last at your current pace.
</details>

<details>
<summary><b>Does it work with Claude Code?</b></summary>

Yes. It lists your Claude Code sessions, moves them between accounts, counts their tokens, and
adds a <code>cladx statusline</code> command for Claude Code's status line.
</details>

<details>
<summary><b>Does it work with ChatGPT accounts too?</b></summary>

Yes. Each ChatGPT account you add opens in its own ChatGPT window with its 5-hour and weekly limits, and
chats and projects can be copied from one account to another. Your own ChatGPT is only read.
</details>

<details>
<summary><b>Is it safe? Does it send my data anywhere?</b></summary>

Everything runs on your PC. There is no telemetry and no server of ours; each account only talks to
its own service: claude.ai for Claude, chatgpt.com for ChatGPT. Error reports reach the developer only if you switch them on. Sign-in data is
never logged or exported, and the source code is open.
</details>

<details>
<summary><b>Is it free? Does it work on macOS or Linux?</b></summary>

It is free and open source under the GPL-3.0 license. It runs on Windows 10 and 11 only.
</details>

<details>
<summary><b>Why is the token total so large?</b></summary>

Most of it is <i>cache read</i>: context re-sent each turn, far cheaper than new input. Each kind has its own column, and the equivalent-cost column weighs each one by its API price.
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
docs/         README images, integration recipes, and the website (GitHub Pages)
skills/       the cladx skill for AI agents

studio.pyw    starts the app           start_studio.bat   the same, by double-click
cladx.py      the command line         cladx.cmd          the same, from any terminal
AGENTS.md     guide for AI coding agents working on this repository
```

<!-- /source-only -->

## License

[GPL-3.0](LICENSE): you may use, change and share the code, and a shared changed version must stay open
under the same license and keep the author's notice. The logo files are under the same license, but the
name "Cladx Switcher" and its logo stay the author's trademarks ([NOTICE.md](NOTICE.md)); versions up to 1.0.4 were MIT. The full source code is open at
[7jrb/cladx-switcher](https://github.com/7jrb/cladx-switcher);
security reports go through its [security policy](https://github.com/7jrb/cladx-switcher/security/policy).
An independent project, not affiliated with or endorsed by Anthropic or OpenAI.
"Claude" is a trademark of Anthropic, PBC. "ChatGPT" is a trademark of OpenAI.
