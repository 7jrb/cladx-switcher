# AGENTS.md: Cladx Switcher

Notes for AI coding agents (Claude Code, Codex, Cursor, Copilot) working in this repository.
People should start with [README.md](README.md).

## What this project is

Cladx Switcher is a free, open-source (GPL-3.0, logo files included; the name and logo stay trademarks, see NOTICE.md) Windows 10/11 desktop app for people with more than one
Claude account. It runs each Claude Desktop account in its own isolated profile, all open at once,
shows every account's 5-hour and weekly usage limits and reset times, and moves Claude Code sessions
to another account when one hits its usage limit. It also ships a command line, `cladx`.

- Language: Python 3.10+ with PySide6 (Qt 6). The main window is QML and the dialogs are QWidgets.
- Platform: Windows only. It calls Win32 through `ctypes` and starts the installed `claude.exe` with
  `--user-data-dir`.
- Version: `STUDIO_VERSION` in `app/updates.py`. The app and its Setup share this one number.

## Run, test, build

```powershell
python -m pip install -r requirements.txt
python studio.pyw                                   # the app (start_studio.bat does the same)
python cladx.py list                                # the command line (cladx.cmd from any terminal)
$env:QT_QPA_PLATFORM = "offscreen"; python -m unittest discover -s tests
python tools\i18n_export.py --check                 # every locale file has every UI string
python tools\build_exe.py                           # dist\CladxSwitcher\ + release zip
python tools\build_setup.py                         # dist\CladxSwitcher-Setup-<version>.exe
```

CI (`.github/workflows/tests.yml`) runs the translation check and the unit tests on Windows.
`build_setup.py` also starts the new Setup with a PATH that has no Python or Qt and fails if its
window would not open on a user's PC.

## Where things are

| Path | What it holds |
|---|---|
| `studio.pyw` | GUI entry point |
| `cladx.py` | command line: `list`, `best`, `switch`, `sessions`, `relay`, `tokens`, `warmup`, `share`, `statusline` |
| `app/studio_core.py` | accounts, isolated profiles, sign-in, usage readout, session relay |
| `app/engine.py` | profile and process management under `studio_core` |
| `app/usage.py`, `app/usage_history.py` | 5-hour and weekly usage per account, and its history |
| `app/studio_features.py` | autopilot, project binding, work modes, setup sync |
| `app/limit_watch.py` | notices a Claude Code session that stopped on a usage limit |
| `app/window_badges.py` | on each account's Claude Desktop window: its name tag and the one-click "move" button |
| `app/claude_finder.py` | no Claude Desktop on this PC: install it (winget), locate claude.exe, search again |
| `app/self_update.py` | the Update button: download the newest Setup, check its SHA-256, run it with `--update` |
| `app/session_done.py` | notices a Code session that finished answering (the studio's own notice, per account) |
| `app/shell_link.py` | writes .lnk shortcuts in-process (Setup and the app; no PowerShell) |
| `app/token_usage.py` | tokens per account, read from Claude Code transcripts on this PC |
| `app/warmup.py` | scheduled warm-up (Windows Task Scheduler) |
| `app/shared_sessions.py` | optional shared session library |
| `app/studio_ui.py`, `app/studio_quick.py` | tray, floating bar, QML window host |
| `app/studio_dialogs.py`, `app/studio_extras.py` | settings, history and feature windows |
| `app/i18n.py`, `locales/*.json` | UI languages |
| `app/install_core.py`, `installer/` | per-user install and the branded Setup window |
| `qml/` | main window (`qml/App/Main.qml`) and its components (`qml/Studio/`, tokens in `Theme.qml`) |
| `packaging/` | PyInstaller specs, winget and Scoop templates |
| `skills/cladx/SKILL.md` | skill that teaches an AI agent to use the `cladx` command |
| `docs/` | README images, `INTEGRATIONS.md`, and the project website (`docs/index.html`) |
| `tests/` | `unittest` suites |

## Rules

- **Never write to the Main profile.** The user's own Claude Desktop data is only read. Never stash,
  move, rename or delete it. Added accounts live in their own profile folders.
- **Never print, log or export credentials.** This covers session keys, OAuth tokens, cookies and
  e-mail addresses. `cladx` output and `--json` leave them out on purpose; keep it that way.
- **User data stays local.** `data/`, `ClaudeProfiles/` and `CodexProfiles/` are user state. Never
  commit, copy or upload them.
- **UI text is Arabic in the code.** Wrap user-visible strings as `tr("…")` (see `app/i18n.py`).
  English goes in `i18n.EN`, and other languages in `locales/<code>.json`, keyed by the English text.
  Keep placeholders such as `{0}` and `{1:,}` exactly as they are, then run `tools\i18n_export.py --check`.
- **No telemetry.** The only network calls are each account's own claude.ai requests and one
  anonymous daily GitHub release check (`app/updates.py`). Don't add others. Two exceptions, and only
  on a click:
  - when Claude Desktop is missing, **Install Claude** runs `winget install Anthropic.Claude` in a
    visible console (`app/claude_finder.py`); it sends nothing about the user, and winget asks the
    user to accept the terms.
  - when the daily check found a newer release, **Update** (`app/self_update.py`) downloads that
    release's `SHA256SUMS.txt` and `CladxSwitcher-Setup-<version>.exe` from this repository's own
    GitHub release, runs the Setup only if its SHA-256 matches, and sends nothing about the user.
    Nothing is downloaded before the click.
- **Honest, sparing requests.** Every request names the app (`usage._user_agent()`:
  `CladxSwitcher/<version>`). Never pose as a browser or as Claude, and never forward browser cookies such
  as `cf_clearance`. Don't shorten the usage intervals (`studio_dialogs.USAGE_INTERVALS_MIN`, the tray
  pace, `studio_core.CLOSED_ACCOUNT_REUSE_SECONDS`) or the back-off.
- **cladx prints no e-mail address.** `cladx.main()` filters every address to `name@…`, because profile
  folders are often named after one; keep new output going through `print`, and match accounts with
  `studio_core.account_names()` so the printed form still works as input.
- **Setup build:** `packaging/cladx_setup_spec.py` drops unused Qt files. Don't drop anything
  `Qt6Quick.dll` links to (for example `Qt6QmlModels.dll`).
- **Python 3.10 compatible:** no syntax or standard-library calls newer than 3.10.

## Using the app from an agent

To read accounts and limits, or to move a Claude Code session, use the `cladx` command rather than
reading the app's files. `cladx list --json` and `cladx best --json` return accounts with `used_pct`
per window and `left_pct`; `cladx relay last --to best` moves the latest session. The full guide is
[skills/cladx/SKILL.md](skills/cladx/SKILL.md).
