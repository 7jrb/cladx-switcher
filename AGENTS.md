# AGENTS.md: Cladx Switcher

Notes for AI coding agents (Claude Code, Codex, Cursor, Copilot) working in this repository.
People should start with [README.md](README.md).

## What this project is

Cladx Switcher is a free, open-source (GPL-3.0, logo files included; the name and logo stay trademarks, see NOTICE.md) Windows 10/11 desktop app for people with more than one
Claude account. It runs each Claude Desktop account in its own isolated profile, all open at once,
shows every account's 5-hour and weekly usage limits and reset times, and moves Claude Code sessions
to another account when one hits its usage limit. ChatGPT accounts get the same: each in its own
ChatGPT window, their limits, and their chats and projects moved between them. It also ships a
command line, `cladx`.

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
| `app/window_titles.py` | the account's name as its Claude window title, so the taskbar and Alt+Tab say which is which |
| `app/move_all.py` | every session of one account to another in one go (entries written while each window is closed), with one undo |
| `app/tidy_sessions.py` | «Tidy sessions»: archive duplicates, dead and old sessions of every account (never delete), one undo |
| `app/detached.py` | starts each account's Claude through a relay that exits, so it is a program of its own (End task on one ends only it) |
| `app/open_account.py` | `--open-account <name>`: what an account's Start menu shortcut and taskbar pin run: opens that account as a click on its card does, without the studio |
| `app/diagnostics.py` | the problem report on error boxes: copy it, or send it to the developer on a click |
| `app/auto_report.py` | automatic error and crash reports, only once the owner switched them on |
| `app/claude_notices.py` | Claude Desktop's own "Claude" toast, off while the studio sends its own (and back on when it is not) |
| `app/claude_finder.py` | no Claude Desktop on this PC: install it (winget), locate claude.exe, search again |
| `app/claude_update.py` | «Update Claude»: waits for busy sessions, closes every account, updates Claude Desktop (winget, or a picked file signed by Anthropic), opens them again. `FinishUpdate`: an update Windows already has but cannot finish behind open windows (WinError 15616) |
| `app/claude_hold.py` | while Claude is being updated, nothing opens it and no session is moved |
| `app/session_format.py` | after a Claude update, looks at its session files before the app writes to them again |
| `app/self_update.py` | the Update button: download the newest Setup, check its SHA-256, run it with `--update` |
| `app/session_done.py` | notices a Code session that finished answering (the studio's own notice, per account) |
| `app/shell_link.py` | writes .lnk shortcuts in-process (Setup and the app; no PowerShell) |
| `app/token_usage.py` | tokens per account, read from Claude Code transcripts on this PC |
| `app/warmup.py` | scheduled warm-up (Windows Task Scheduler) |
| `app/gpt_accounts.py` | ChatGPT accounts: each in its own ChatGPT window (`CodexProfiles/<name>`), their usage |
| `app/gpt_move.py` | ChatGPT chats and projects copied to another account (add-only; an older copy is brought up to date, one that went on there is left alone), and the undo |
| `app/gpt_dialog.py` | the ChatGPT accounts window and the move window |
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
- **ChatGPT works the same way.** The user's own ChatGPT (`~/.codex`) is only read: a move copies from
  it, never into it. An added account's chats database and its window settings
  (`.codex-global-state.sqlite`: the sidebar's projects, and Codex's Full access mode only while the
  owner's switch `gpt_accounts.FULL_ACCESS_PREF` is on and the account has no mode of its own) are
  written only while its window is closed (ChatGPT reads them when it starts), add-only (one exception:
  a chat's copy that did not go on there is replaced by the newer one, and kept for the undo), and never its
  `auth.json`: the studio never refreshes a ChatGPT token (a refresh token works once, so a second user
  would sign that window out). Start it through `gpt_accounts.open_account` and close it through
  `gpt_accounts.close_account`.
- **Never print, log or export credentials.** This covers session keys, OAuth tokens, cookies and
  e-mail addresses. `cladx` output and `--json` leave them out on purpose; keep it that way.
- **User data stays local.** `data/`, `ClaudeProfiles/` and `CodexProfiles/` are user state. Never
  commit, copy or upload them.
- **A failed read is not an empty file.** A file in `data/` that is read, changed and written back goes
  through `engine.state_file_to_save` and `save_state_file` (`_mutate_studio_meta` for the settings): a file
  that cannot be read fails that one save, a damaged one goes on from its last good copy (`.bak`).
- **UI text is Arabic in the code.** Wrap user-visible strings as `tr("…")` (see `app/i18n.py`).
  English goes in `i18n.EN`, and other languages in `locales/<code>.json`, keyed by the English text.
  Keep placeholders such as `{0}` and `{1:,}` exactly as they are, then run `tools\i18n_export.py --check`.
- **No telemetry.** The only network calls are each account's own claude.ai requests, each ChatGPT
  account's own usage request to chatgpt.com (`gpt_accounts.fetch_usage`), and one anonymous daily
  GitHub release check (`app/updates.py`). Don't add others. The exceptions, each
  only on a click or the owner's yes:
  - when Claude Desktop is missing, **Install Claude** runs `winget install Anthropic.Claude` in a
    visible console (`app/claude_finder.py`); it sends nothing about the user, and winget asks the
    user to accept the terms.
  - **Update Claude** (`app/claude_update.py`) runs `winget show` and then `winget upgrade Anthropic.Claude`
    in a visible console, or the installer the person picked, only with Anthropic's valid signature. It
    sends nothing about the user.
  - when the daily check found a newer release, **Update** (`app/self_update.py`) downloads that
    release's `SHA256SUMS.txt` and `CladxSwitcher-Setup-<version>.exe` from this repository's own
    GitHub release, runs the Setup only if its SHA-256 matches, and sends nothing about the user.
    Nothing is downloaded before the click. Required updates: a line "Minimum version: 1.0.25" in the
    release's notes makes every installed app older than that (and not older than 1.0.25, which first
    knew the line) ask "update or quit" when its window shows (`StudioWindow._require_update`). Only the
    newest release is read, so keep the line in the notes of every later release.
  - on an error box, **Send report to the developer** (`app/diagnostics.py`) posts the cleaned report
    (versions, the error, the end of crash.log; `diagnostics.clean` removes addresses, the Windows user
    and account names, however a path is quoted) to the project's Discord webhook, with mentions off and a few sends per ten minutes.
  - **automatic error reports** (`app/auto_report.py`), only after the owner said yes: the studio asks
    once (and after a crash while unanswered), and Settings has the switch (`auto_report.PREF`, off
    until then). When on, the same cleaned report goes to the same webhook by itself for a crash of the
    last run (found in crash.log at the next start), an uncaught error, a failed background job or an
    error box, and a problem the app found itself (a move that did not land). Each error once a week
    at most, `DAILY_LIMIT` a day. Never send anything while the switch is off, and never widen what a
    report holds beyond `diagnostics.report`.
- **Honest, sparing requests.** Every request names the app (`usage._user_agent()`:
  `CladxSwitcher/<version>`). Never pose as a browser or as Claude, and never forward browser cookies such
  as `cf_clearance`. Don't shorten the usage intervals (`studio_dialogs.USAGE_INTERVALS_MIN`, the tray
  pace, `studio_core.CLOSED_ACCOUNT_REUSE_SECONDS`) or the back-off.
- **cladx prints no e-mail address.** `cladx.main()` filters every address to `name@…`, because profile
  folders are often named after one; keep new output going through `print`, and match accounts with
  `studio_core.account_names()` so the printed form still works as input. A window title is readable by
  every app on the PC and shows in screenshots, so `window_titles.shorten()` runs it through
  `studio_core.hide_emails()` too.
- **What the app changes outside itself, it puts back.** Two things of Claude Desktop's are touched, both
  from a switch in Settings: its window title (`app/window_titles.py`) and its Windows notification
  switch (`app/claude_notices.py`, the `Enabled` value under `Notifications\Settings\<AUMID>` in HKCU).
  Each remembers what was there and restores it when the switch goes off, when the studio quits
  (`_quit_app`) and on uninstall (`install_core.uninstall`). Keep that round trip for anything new of
  this kind, and write nothing else of Windows or of Claude Desktop. (The accounts' own Start menu
  shortcuts are the app's; at start they, and taskbar pins that name the app's old launcher, are pointed
  at the current program: `studio_core.refresh_profile_shortcuts`.)
- **Start Claude through `detached.spawn`, never with a bare `subprocess.Popen`.** A Claude the studio
  starts directly hangs under the studio's process: Task Manager groups every account under it and
  "End task" ends them all. `studio.pyw --spawn-detached` is the relay; keep that check above every
  other import there (`--open-account` comes next, before anything of the window loads). The relay also leaves the caller's Windows job (CREATE_BREAKAWAY_FROM_JOB, or
  through the shell when the job refuses): a Claude started from inside a Claude Code session would
  otherwise die with the window that hosts that session.
- **Close Claude through `studio_core.close_account`, never with a bare `taskkill`.** It first asks Claude
  to quit the way Windows does at sign-out (`end_session_close`: WM_QUERYENDSESSION, then WM_ENDSESSION
  with ENDSESSION_CLOSEAPP), so Chromium writes its cookies and quits in about half a second; force is
  only the fallback, after the sign-in files settle. A forced end can lose a cookie Claude renewed in
  the last half minute, the one way a close could sign an account out.
- **Claude's own updater cannot work in an account's window** (started by its file path, it has no package
  identity), and an open window can leave an update from outside waiting for a long time. So the app
  updates Claude itself (`claude_update.Update`). Put `@claude_hold.guarded` on anything new that
  opens or closes Claude windows or moves sessions.
- **An account counts as closed only when its Claude is not running** (`studio_core.account_running`,
  `window_plan`): X hides Claude to the tray, where it still holds its session list and saves it over the
  files. `find_profile_windows` is for the window itself (focus, badges, titles), never for whether session
  files may be written.
- **Write Claude's session files only through `session_format`.** Every writer asks `writable()` or calls
  `require()` first: after a Claude update nothing is written until an entry the new version made
  itself fits `problems()`. A copy for another account goes through `portable()`. When a new Claude
  adds fields worth carrying, add them to `KNOWN_KEYS` and raise `CONTRACT`.
- **A move keeps the session's model and effort** (`studio_core.session_settings`, `prewrite_entry`,
  `keep_session_settings`). Claude Desktop's own import drops the effort and reads entries only when it
  starts, so the values are written while the target window is closed.
- **Setup build:** `packaging/cladx_setup_spec.py` drops unused Qt files. Don't drop anything
  `Qt6Quick.dll` links to (for example `Qt6QmlModels.dll`).
- **Python 3.10 compatible:** no syntax or standard-library calls newer than 3.10.

## Using the app from an agent

To read accounts and limits, or to move a Claude Code session, use the `cladx` command rather than
reading the app's files. `cladx list --json` and `cladx best --json` return accounts with `used_pct`
per window and `left_pct`; `cladx relay last --to best` moves the latest session. The full guide is
[skills/cladx/SKILL.md](skills/cladx/SKILL.md).
