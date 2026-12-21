# Cladx Switcher — integrations

Everything below uses the `cladx` command (`cladx.cmd` from source, `cladx.exe` in the built app).
It prints plain English, never tokens, e-mail addresses or file paths of other accounts' data.

| Command | What it does |
|---|---|
| `cladx list [--json]` | accounts with plan, open state and 5h / 7d usage |
| `cladx best [--json]` | the account with the most room right now |
| `cladx switch <n \| name \| best>` | bring an account up, opening it when closed |
| `cladx sessions [-n 15] [--json]` | recent Claude Code sessions, numbered |
| `cladx relay <n \| text \| last> --to <n \| name \| best \| auto>` | move a session to another account |
| `cladx statusline` | one short line for a status bar, no network |
| `cladx tokens [--period today\|7d\|30d\|all] [--json]` | tokens used per account in Claude Code |
| `cladx parallel "task" "task" … [--file F] [--dry-run] [--json]` | run several `claude -p` tasks at once, each on its own account with room |
| `cladx warmup now\|schedule\|auto\|unschedule\|status` | start accounts' 5-hour window early, at fixed times or after every window |
| `cladx gpt list\|open\|chats\|move` | ChatGPT accounts: usage, open a window, list chats and projects, copy them to another account |
| `cladx share [on\|off\|sync\|status] [--json]` | shared session library |

`--to auto` follows the same rule as the app's autopilot: the account bound to the session's
project folder first, else the best other account that is signed in and not almost full.

## Claude Code status line

Show the account you are on and which one has the most room, under every prompt:

```json
{
  "statusLine": { "type": "command", "command": "cladx statusline" }
}
```

Put it in `.claude/settings.json` of a project (or your user settings). Output looks like
`PRO 5h 42% · 7d 18% | best: MAX 2`. It reads the last values the app saw (up to six hours old),
so keep the app running in the tray for fresh numbers.

## AI agents (Claude Code, Codex, Cursor)

[skills/cladx/SKILL.md](../skills/cladx/SKILL.md) teaches an AI agent to use `cladx`: which
account has room, when limits reset, tokens per account, and moving a session (only after asking you).
To add it to Claude Code for every project:

```powershell
$dir = "$env:USERPROFILE\.claude\skills\cladx"; New-Item -ItemType Directory -Force $dir | Out-Null
Invoke-WebRequest https://raw.githubusercontent.com/7jrb/cladx-switcher/main/skills/cladx/SKILL.md -OutFile "$dir\SKILL.md"
```

Then ask Claude Code something like "which of my Claude accounts has room left?". Other agents can
read the same file. [AGENTS.md](../AGENTS.md) describes the code for agents working on the project itself.

## Continue on another account from a script

```powershell
cladx relay last --to auto
```

The session you touched last continues on the right account with a short summary instead of the
full transcript. That account's Claude window opens on it, even if it was already open. Add
`--full-copy` to carry on in the same conversation instead, and `--archive` to archive the old
session in the account it left, so only one copy stays in sight.

## Keyboard launchers

- **PowerToys Run / Flow Launcher**: add a shell command alias, e.g. `cladx switch best`.
- **AutoHotkey v2**:

  ```ahk
  ^!b::Run "cladx switch best", , "Hide"
  ^!r::Run "cladx relay last --to auto", , "Hide"
  ```

The app has its own global shortcuts too (Settings → Shortcuts): Ctrl+Alt+1…9 for an account,
Ctrl+Alt+0 for the best one, Ctrl+Alt+F for the floating bar.

## Stream Deck, Rainmeter and other dashboards

Poll `cladx list --json` (or `cladx best --json`) every few minutes. Each account looks like:

```json
{
  "n": 2, "key": "pro", "name": "PRO", "main": false, "plan": "Pro", "note": "Client work",
  "open": true, "signed_in": true,
  "usage": [{"window": "5h", "used_pct": 42.0, "resets": "2026-12-04T18:00:00Z"},
            {"window": "7d", "used_pct": 18.0, "resets": "2026-12-09T08:00:00Z"}],
  "left_pct": 58.0, "best": false, "inactive": ""
}
```

`inactive` is `"ended"` (the plan or trial stopped) or `"free"` (Free plan, no Claude Code), else
`""`; `best` never picks such an account.

`list` and `best` ask Claude for fresh usage only when the last reading (by the app or another
`cladx` run) is over 5 minutes old (30 minutes for a closed account), and an account that failed or
is signed out is left alone for its back-off time. Polling more often only returns the same numbers.

An account folder named after an e-mail address prints as `name@…` in every `cladx` output, JSON
included; `cladx switch name@…` and `--to name@…` accept it in that form.

## Start with Windows

Settings → General → "Start with Windows" adds a per-user entry that opens the app quietly in the
tray (`--tray`). No administrator rights are needed and it is removed when you untick it.
