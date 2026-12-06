---
name: cladx
description: Check Claude account usage limits and move Claude Code sessions between accounts on Windows with Cladx Switcher's `cladx` command. Use when the user hits "usage limit reached", asks which Claude account has room left or when a limit resets, wants token usage per account, or wants to continue a Claude Code session in another account.
---

# cladx: Cladx Switcher from the terminal

[Cladx Switcher](https://github.com/TevadYt/cladx-switcher) is a free Windows app that runs several
Claude Desktop accounts side by side and tracks each one's 5-hour and weekly usage limits. `cladx`
is its command line. Use it instead of reading the app's files: its output never contains tokens,
cookies or e-mail addresses.

## Find the command

Try these in order and use the first that works:

1. `cladx --help`: on PATH (Scoop install, or the source folder's `cladx.cmd`).
2. `& "$env:LOCALAPPDATA\Programs\Cladx Switcher\cladx.exe" --help`: the Setup install.
3. `python cladx.py --help` inside a clone of the repository.

If none works, Cladx Switcher is not installed. Tell the user and link
https://github.com/TevadYt/cladx-switcher/releases/latest instead of guessing.

## Read (safe, no confirmation needed)

| Question | Command |
|---|---|
| Usage of every account | `cladx list --json` |
| Account with the most room now | `cladx best --json` |
| Recent Claude Code sessions, numbered | `cladx sessions -n 15 --json` |
| Tokens per account | `cladx tokens --period today\|7d\|30d\|all --json` |
| Warm-up schedule and last results | `cladx warmup status --json` |
| Shared session library state | `cladx share status --json` |

Each account from `list` and `best` looks like this:

```json
{
  "n": 2, "key": "…", "name": "PRO", "main": false, "plan": "Pro", "note": "",
  "open": true, "signed_in": true,
  "usage": [{"window": "5h", "used_pct": 42.0, "resets": "2026-12-06T14:00:00+00:00"},
            {"window": "7d", "used_pct": 18.0, "resets": "2026-12-10T09:00:00+00:00"}],
  "left_pct": 58.0, "best": true
}
```

- `used_pct` is the share of that window already used. `left_pct` is the room left in the fullest
  window, so it is the number to compare. `null` means no reading yet (signed out or never opened).
- `resets` is the reset time from claude.ai (ISO 8601, usually UTC), or `""` when unknown. Convert
  it to the user's local time when you mention it.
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
  The default sends a compact summary (far fewer tokens). `--full-copy` copies the whole conversation.
  `--to auto` prefers the account bound to the session's project folder. The original session stays.
  Afterwards, tell the user to restart that account's Claude window if it is open.
- **Bring an account's window up:** `cladx switch <best|n|name>`.
- **Warm up now:** `cladx warmup now` sends one short message from each chosen account and uses a
  little of its quota.
- **Shared session library:** `cladx share on|off|sync`.

## Don't

- Don't read or edit the profile folders, `data/` or Claude's own files to get usage. Use `cladx`.
- Don't print or store session keys, tokens or e-mail addresses.
- The account marked `"main": true` is the user's own Claude Desktop sign-in. Never change its files.
