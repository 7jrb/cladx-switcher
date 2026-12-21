---
name: cladx
description: Check Claude account usage limits and move Claude Code sessions between accounts on Windows with Cladx Switcher's `cladx` command. Use when the user hits "usage limit reached", asks which Claude account has room left or when a limit resets, wants token usage per account, or wants to continue a Claude Code session in another account.
---

# cladx: Cladx Switcher from the terminal

[Cladx Switcher](https://github.com/7jrb/cladx-switcher) is a free Windows app that runs several
Claude Desktop accounts side by side and tracks each one's 5-hour and weekly usage limits. `cladx`
is its command line. Use it instead of reading the app's files: its output never contains tokens,
cookies or e-mail addresses.

## Find the command

Try these in order and use the first that works:

1. `cladx --help`: on PATH (Scoop install, or the source folder's `cladx.cmd`).
2. `& "$env:LOCALAPPDATA\Programs\Cladx Switcher\cladx.exe" --help`: the Setup install.
3. `python cladx.py --help` inside a clone of the repository.

If none works, Cladx Switcher is not installed. Tell the user and link
https://github.com/7jrb/cladx-switcher/releases/latest instead of guessing.

## Read (safe, no confirmation needed)

| Question | Command |
|---|---|
| Usage of every account | `cladx list --json` |
| Account with the most room now | `cladx best --json` |
| Recent Claude Code sessions, numbered | `cladx sessions -n 15 --json` |
| Tokens per account | `cladx tokens --period today\|7d\|30d\|all --json` |
| Warm-up mode (fixed times or auto), next sends and last results | `cladx warmup status --json` |
| Shared session library state | `cladx share status --json` |
| Which account would take which task (runs nothing) | `cladx parallel "task 1" "task 2" --dry-run --json` |
| ChatGPT accounts and their 5h / 7d usage | `cladx gpt list --json` |
| A ChatGPT account's chats (newest first) and projects | `cladx gpt chats <n\|name> -n 20 --json` |

Each account from `list` and `best` looks like this:

```json
{
  "n": 2, "key": "…", "name": "PRO", "main": false, "plan": "Pro", "note": "",
  "open": true, "signed_in": true,
  "usage": [{"window": "5h", "used_pct": 42.0, "resets": "2026-12-06T14:00:00+00:00"},
            {"window": "7d", "used_pct": 18.0, "resets": "2026-12-10T09:00:00+00:00"}],
  "left_pct": 58.0, "best": true, "inactive": ""
}
```

- `used_pct` is the share of that window already used. `left_pct` is the room left in the fullest
  window, so it is the number to compare. `null` means no reading yet (signed out or never opened).
- `resets` is the reset time from claude.ai (ISO 8601, usually UTC), or `""` when unknown. Convert
  it to the user's local time when you mention it.
- `inactive` is `"ended"` (its plan or trial stopped) or `"free"` (Free plan, no Claude Code), else `""`.
  Such an account shows little use because it cannot be used: `best` never picks it; don't move work to it.
- `best` exits with an error when no account has quota left. Say so, and give the earliest reset
  from `cladx list --json`.
- `cladx statusline` prints one line from cached values up to six hours old. Use `list` for fresh numbers.
- A `key` or `name` like `name@…` is an account folder named after an e-mail address, cut on purpose.
  Pass it back as printed (`cladx switch name@…`) or use the number `n`. Don't try to recover the address.
- Readings are reused for 5 minutes (30 for a closed account), so calling `list` in a loop gets the same
  numbers without new requests.

## Act (ask the user first)

These change something, so confirm before you run them:

- **Move a session:** `cladx relay <last|n|title> --to <best|auto|n|name>`.
  The default sends a compact summary (far fewer tokens). `--full-copy` continues the same
  conversation there, nothing copied (its first message re-reads all of it). It refuses while the
  session is answering somewhere. `--to auto` prefers the account bound to the session's project
  folder. The original session stays, unless `--archive` archives it in the account it left (that
  window restarts if nothing there is answering; Main is never touched). That account's Claude
  window opens on the session by itself, with no restart.
- **Bring an account's window up:** `cladx switch <best|n|name>`.
- **Warm up now:** `cladx warmup now` sends one short message from each chosen account and uses a
  little of its quota.
- **Auto warm-up:** `cladx warmup auto [--accounts all]` makes each chosen account send that message
  one minute after its 5-hour window ends, while Cladx Switcher is open; `cladx warmup unschedule`
  turns warm-up off. Ask the user first: every send uses a little quota.
- **Shared session library:** `cladx share on|off|sync`.
- **Bring a ChatGPT account's window up:** `cladx gpt open <n|name>` (each account runs its own
  ChatGPT window, all open at once).
- **Move ChatGPT chats or projects:** `cladx gpt move <from> <to> <chat id ...> [--project id] [--close]`
  copies them to another account (ids from `cladx gpt chats`). They stay in the source too. The target
  must be an added account (the main ChatGPT is only read) and its window closed: `--close` closes it
  for the move and opens it again. The last move can be undone in the app.
- **Run tasks side by side:** `cladx parallel "task 1" "task 2" [--file tasks.txt] [--cwd DIR]`
  starts one `claude -p` per task, each on its own signed-in account with room (emptiest first),
  in the same project folder, then waits and prints each one's result and log file. Tasks that
  edit files need `--claude-args "--permission-mode acceptEdits"`; give them separate files so
  they don't overwrite each other. Each task uses that account's quota. Try `--dry-run` first.

## Don't

- Don't read or edit the profile folders, `data/` or Claude's own files to get usage. Use `cladx`.
- Don't print or store session keys, tokens or e-mail addresses.
- The account marked `"main": true` is the user's own Claude Desktop sign-in. Never change its files.
- The ChatGPT account marked `"main": true` is the user's own ChatGPT (`~/.codex`). Never change its files.
