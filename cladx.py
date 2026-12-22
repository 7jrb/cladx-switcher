# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Cladx Switcher from the terminal.

    cladx list [--json]                accounts, plan, open state and 5h / 7d usage
    cladx best [--json]                the account with the most room right now
    cladx switch <n | name | best>     bring an account up (opens it when closed)
    cladx sessions [-n 15] [--json]    recent Claude Code sessions, numbered
    cladx share on|off|sync|status     shared session library: every session in every account
    cladx relay <n | text | last> --to <n | name | best | auto> [--detail light|balanced|full] [--full-copy] [--archive]
    cladx parallel "task" "task" ... [--file tasks.txt] [--accounts ...] [--cwd DIR] [--claude-args "..."] [--dry-run]
                                       run several Claude Code tasks at once, one account each
    cladx statusline                   one short line for Claude Code's status line (no network)
    cladx warmup now [--accounts n|name,...|all]                 one tiny message to start the 5h window
    cladx warmup schedule HH:MM [--days ...] [--accounts ...] [--at name=HH:MM ...] [--wake] | unschedule | status
    cladx warmup auto [--accounts ...]                           1 min after each 5h window ends, while the app runs
    cladx gpt list [--json]            ChatGPT accounts, plan, open state and 5h / 7d usage
    cladx gpt open <n | name>          bring a ChatGPT account's window up (starts it when closed)
    cladx gpt chats <n | name> [-n 20] [--json]      its chats (newest first) and projects
    cladx gpt move <from> <to> [chat id ...] [--project id ...] [--close]
                                       copy chats and projects to another ChatGPT account

`relay last --to auto` is the autopilot from a script: the session touched most recently goes to
the account bound to its project, else the best other account.

Accounts and sessions are numbered as `list` / `sessions` print them. Same rules as the app:
the main account is never modified, moves are add-only, and usage reads respect the app's cooldown.
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "app"))

import i18n  # noqa: E402

i18n.set_language("en", persist=False)        # terminal output in English, whatever the app uses

import studio_core  # noqa: E402


def _accounts(fetch: bool = False) -> list:
    return studio_core.list_account_snapshots(fetch_usage=fetch, use_disk_cache=True)


def _pick_account(snaps: list, ref: str):
    if ref.lower() == "best":
        best = studio_core.pick_best_account(snaps)
        if best is None:
            sys.exit("No account has quota left right now.")
        return best
    if ref.isdigit() and 1 <= int(ref) <= len(snaps):
        return snaps[int(ref) - 1]
    low = ref.casefold()
    for s in snaps:
        if low in studio_core.account_names(s):
            return s
    matches = [s for s in snaps if low in s.display_name.casefold()]
    if len(matches) == 1:
        return matches[0]
    sys.exit(f"No account matches '{ref}'. Run: cladx list")


def account_dict(snap, n: int, best_key: str = "") -> dict:
    """What scripts get for one account: no tokens, no paths, no e-mail (main() cuts any address
    in a folder name or label to "name@…"; `cladx switch` accepts it in that form)."""
    worst, _, _ = studio_core.account_bottleneck(snap)
    return {
        "n": n,
        "key": snap.key,
        "name": snap.display_name,
        "main": snap.is_main,
        "plan": snap.plan,
        "note": snap.user_note,
        "open": snap.running,
        "signed_in": snap.signed_in,
        "usage": [{"window": lbl, "used_pct": round(pct, 1), "resets": reset} for lbl, pct, reset in snap.rows],
        "left_pct": None if not snap.rows else round(max(0.0, 100.0 - worst), 1),
        "best": snap.key == best_key,
        "inactive": studio_core.plan_inactive(snap),     # "ended" | "free" | "": never "best"
    }


def _shown(text: str) -> str:
    """`text` as it will print (e-mail cut), so padded columns stay aligned."""
    return studio_core.hide_emails(str(text))


def _print_json(data) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_list(args) -> None:
    snaps = _accounts(fetch=True)
    best = studio_core.pick_best_account(snaps)
    best_key = best.key if best else ""
    if args.json:
        _print_json([account_dict(s, n, best_key) for n, s in enumerate(snaps, 1)])
        return
    for n, s in enumerate(snaps, 1):
        usage = "  ".join(f"{lbl} {pct:>3.0f}%" for lbl, pct, _ in s.rows) or ("signed out" if not s.signed_in or s.login_issue else "—")
        state = "open" if s.running else "closed"
        mark = "  <- best" if s.key == best_key else (f"  ({why})" if (why := studio_core.plan_inactive(s)) else "")
        print(f"{n:>2}. {_shown(s.display_name):<18} {s.plan or '':<8} {state:<7} {usage}{mark}")


def cmd_best(args) -> None:
    snaps = _accounts(fetch=True)
    best = studio_core.pick_best_account(snaps)
    if best is None:
        sys.exit("No account has quota left right now.")
    if args.json:
        _print_json(account_dict(best, snaps.index(best) + 1, best.key))
    else:
        print(best.display_name)


def statusline_text(snaps: list) -> str:
    """'Main 5h 42% · 7d 18% | best: PRO' from cached readings only, so it is instant."""
    if not snaps:
        return "Cladx: no accounts"
    with_rows = [s for s in snaps if s.rows]
    focus = next((s for s in with_rows if s.running), None) or (with_rows[0] if with_rows else snaps[0])
    parts = [focus.display_name]
    parts += [f"{lbl} {pct:.0f}%" for lbl, pct, _ in focus.rows[:2]]
    line = " ".join(parts[:1]) + (" " + " · ".join(parts[1:]) if len(parts) > 1 else "")
    best = studio_core.pick_best_account(snaps)
    if best is not None and best.key != focus.key:
        line += f" | best: {best.display_name}"
    return line


def cmd_statusline(_args) -> None:
    import time

    import usage
    import usage_history

    try:
        sys.stdin.read() if not sys.stdin.isatty() else None    # Claude Code pipes its own JSON in
    except (OSError, ValueError):
        pass
    snaps = _accounts(fetch=False)
    data, now = usage_history.load(), time.time()
    for snap in snaps:
        if not snap.rows:                       # the app's last reading (kept up to 6 hours)
            snap.rows = usage.renewed_rows(usage_history.last_reading(data, snap.key, now), now)
    print(statusline_text(snaps))


def cmd_switch(args) -> None:
    snap = _pick_account(_accounts(fetch=args.ref.lower() == "best"), args.ref)
    action = studio_core.focus_or_launch_account(snap.key)
    print(f"{'Brought up' if action == 'focused' else 'Opened'} {snap.display_name}.")


def _sessions(limit: int) -> list:
    return studio_core.list_code_sessions(include_metrics=False)[:limit]


def cmd_sessions(args) -> None:
    sessions = _sessions(args.n)
    if args.json:
        _print_json([{"n": n, "title": s.title, "account": s.source_name, "account_key": s.source_key,
                      "project": s.cwd, "last_activity": s.last_activity} for n, s in enumerate(sessions, 1)])
        return
    for n, s in enumerate(sessions, 1):
        print(f"{n:>2}. {_shown(s.title)[:48]:<48}  {_shown(s.source_name):<14} {s.last_activity}")


def cmd_relay(args) -> None:
    import studio_features

    sessions = _sessions(200)
    if args.session.lower() == "last":
        sess = studio_features.latest_session(sessions)
        if sess is None:
            sys.exit("No Claude Code session found.")
    elif args.session.isdigit() and 1 <= int(args.session) <= len(sessions):
        sess = sessions[int(args.session) - 1]
    else:
        found = [s for s in sessions if args.session.casefold() in s.title.casefold()]
        if len(found) != 1:
            sys.exit(f"{len(found)} sessions match '{args.session}'. Use its number from: cladx sessions")
        sess = found[0]
    archive = studio_core.archive_on_move() if args.archive is None else args.archive
    to = args.to.lower()
    snaps = _accounts(fetch=to in ("best", "auto"))
    if to == "auto":
        target = studio_features.choose_relay_target(snaps, sess.source_key, sess.cwd)
        if target is None:
            sys.exit("No other account is ready: open its Code tab once, or wait for its quota to reset.")
    else:
        target = _pick_account([s for s in snaps if s.key != sess.source_key] if to == "best" else snaps, args.to)
    # Either way the target account's Claude Desktop opens the session itself, with no restart.
    # If it does not take the link, the entry is written the old way and that window must restart.
    name = target.display_name
    after_delivery = {
        "written": f"Its window did not pick it up, so it was added the old way: restart {name}'s window to see it.",
        "not_opened": f"{name} did not open it. In its Code tab, use the Import Claude Code CLI sessions button.",
    }
    if args.full_copy:
        try:
            res = studio_core.resume_in_account(sess, target.key)
        except (RuntimeError, ValueError) as exc:
            sys.exit(str(exc))
        if res["status"] == "opened":
            print(f"Opened '{sess.title}' in {name}: the same conversation, nothing copied.")
        else:
            print(after_delivery[str(res["status"])])
        _print_settings(res.get("model"), res.get("effort"), res.get("settings"))
        archived = _archive_left(sess, target.key, str(res["status"])) if archive else ""
        if res.get("source_open") and res["status"] != "not_opened" and archived not in ("done", "restart"):
            print(f"It is still open in {sess.source_name} too: carry on in {name} only.")
        return
    res = studio_core.compact_relay_code_session(sess, target.key, detail=args.detail, write_entry=False)
    kept = ""
    if res.get("cli") and res["status"] == "copied":            # on the model and effort it ran on
        delivery, kept = studio_core.deliver_compact(res, target.key)
    elif res.get("cli"):
        delivery = studio_core.deliver_session(target.key, str(res["cli"]), lambda: studio_core.write_relay_entry(res))
    else:
        delivery = "not_opened"
    if res["status"] == "already_exists":
        print(f"It is already there: opened it in {name}." if delivery == "opened" else after_delivery[delivery])
        return
    before, after = int(res.get("raw_tokens") or 0), int(res.get("distilled_est_tokens") or 0)
    saved = f" (~{after:,} tokens instead of {before:,})" if before > after > 0 else ""
    print(f"Moved '{sess.title}' to {name}{saved}" + (" and opened it there." if delivery == "opened" else "."))
    if delivery != "opened":
        print(after_delivery[delivery])
    _print_settings(res.get("model"), res.get("effort"), kept)
    if archive:
        _archive_left(sess, target.key, delivery)


def _print_settings(model, effort, kept) -> None:
    """The model and effort the session goes on with there: the ones it was running on."""
    pick = " / ".join(x for x in (model, effort) if x)
    if not pick:
        return
    if kept == "kept":
        print(f"Same model and effort there: {pick}.")
    elif kept == "later":
        print(f"Pick {pick} in that window: it could not be set from here now.")
    elif kept == "main":
        print(f"Pick {pick} in that window: cladx never writes to the main account.")


def _archive_left(sess, target_key: str, delivery: str) -> str:
    """--archive: archive the session the move left behind, once the target has it."""
    if delivery not in ("opened", "written"):
        print("The old one was left as it is, since the move did not reach the other account.")
        return ""
    src = sess.source_name
    try:
        status = studio_core.archive_left_session(sess)
    except (OSError, ValueError) as exc:
        print(f"Could not archive the old one: {exc}")
        return ""
    print({
        "done": f"Archived the old one in {src}.",
        "restart": f"Archived the old one in {src}: restarting its window so it leaves the list...",
        "later": f"Archived the old one in {src}; it leaves the list when that window restarts "
                 "(a session there is answering now).",
        "pending": f"The old one in {src} is archived by the app once its window is closed.",
        "main": "The old one is in the main account, which cladx never writes to: archive it there yourself.",
        "running": f"Not archived: the old one is still answering in {src}. Archive it there once it is done.",
    }[status])
    if status == "restart":
        try:
            studio_core.restart_account(sess.source_key, between=studio_core.archive_later(sess))
            studio_core.front_again(sess.source_key, target_key)    # the relaunched window took the front
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"Restart it yourself to hide the old one ({exc}).")
    return status


def _print_warm_results(results: list, as_json: bool = False) -> None:
    if as_json:
        _print_json([{"key": r.key, "name": r.name, "ok": r.ok, "code": r.code, "detail": r.detail,
                      "reply": r.reply, "at": r.at, "seconds": r.seconds} for r in results])
        return
    for r in results:
        print(f"{_shown(r.name):<18} {'ok' if r.ok else 'FAILED':<7} {r.reply or r.detail}  ({r.seconds:.0f} s)")


def cmd_warmup_now(args) -> None:
    import warmup

    if args.scheduled:                     # what the scheduled task runs: the saved accounts, once per slot
        results = warmup.run_scheduled()
        if results is None:
            print("Nothing to do: warm-up is off, or this time slot already ran.")
            return
    else:
        typed = warmup.parse_account_refs(args.accounts)
        settings = warmup.load_settings()
        refs = typed or settings["accounts"]
        results = warmup.warm_up(refs, args.message or settings["message"], args.timeout, model=settings["model"],
                                 strict=bool(typed))       # a saved, since-removed account is skipped
        if not results:
            sys.exit("No account selected. Use --accounts n|name,...|all (the main account only by name/number).")
    _print_warm_results(results, args.json)
    if results and not any(r.ok for r in results):
        raise SystemExit(2)


def cmd_warmup_schedule(args) -> None:
    import warmup

    h, m = warmup.parse_time(args.time)
    settings = warmup.load_settings()
    settings.update(enabled=True, mode="schedule", time=f"{h:02d}:{m:02d}", days=warmup.parse_days(args.days),
                    wake=args.wake)
    if args.accounts:
        refs = warmup.parse_account_refs(args.accounts)
        if any(r.casefold() == "all" for r in refs):
            settings["accounts"] = [warmup.ALL]
        else:
            picked = warmup.select_accounts(_accounts(), refs)
            settings["accounts"] = [s.key for s in picked]
    if args.message:
        settings["message"] = args.message
    if args.shared:
        settings["per_account"] = False
    if args.at:                                   # a time per account
        settings["per_account"] = True
        for pair in args.at:
            ref, _, hhmm = pair.rpartition("=")
            if not ref:
                raise SystemExit(f"--at needs name=HH:MM, not '{pair}'")
            h2, m2 = warmup.parse_time(hhmm)
            for snap in warmup.select_accounts(_accounts(), [ref]):
                settings["times"][snap.key] = f"{h2:02d}:{m2:02d}"
    clean = warmup.apply_schedule(settings)
    nxt = warmup.next_due(settings=clean)
    when = f" Next: {nxt:%a %Y-%m-%d %H:%M}." if nxt else ""
    print(f"Warm-up scheduled at {clean['time']} on {','.join(clean['days'])}"
          f"{' (wakes the PC)' if clean['wake'] else ''}.{when}")


def _warmup_select(settings: dict, accounts: str | None) -> None:
    import warmup

    if not accounts:
        return
    refs = warmup.parse_account_refs(accounts)
    if any(r.casefold() == "all" for r in refs):
        settings["accounts"] = [warmup.ALL]
    else:
        settings["accounts"] = [s.key for s in warmup.select_accounts(_accounts(), refs)]


def _print_auto_plan(settings: dict, snaps: list) -> None:
    import warmup

    now = datetime.datetime.now()
    for snap, at in warmup.auto_schedule(snaps, now, settings):
        when = "now" if at <= now else f"{at:%a %H:%M}"
        print(f"  {_shown(snap.display_name):<18} next send {when}")


def cmd_warmup_auto(args) -> None:
    import warmup

    settings = warmup.load_settings()
    settings.update(enabled=True, mode="auto")
    _warmup_select(settings, args.accounts)
    if args.message:
        settings["message"] = args.message
    clean = warmup.apply_schedule(settings)          # auto mode needs no scheduled task: removes one
    print(f"Auto warm-up on: one minute after an account's 5-hour window ends, it sends '{clean['message']}' "
          "so a new window starts at once. It runs while Cladx Switcher is open (also from the tray).")
    _print_auto_plan(clean, _accounts(fetch=True))     # the plan needs each account's 5-hour reset


def cmd_warmup_unschedule(_args) -> None:
    import warmup

    settings = warmup.load_settings()
    settings["enabled"] = False
    warmup.save_settings(settings)
    print("Warm-up off. " + ("Scheduled task removed." if warmup.remove_task() else "No scheduled task was set."))


def _warm_account_names(refs: list[str], snaps: list) -> list[str]:
    import warmup

    if refs == [warmup.ALL]:
        return ["all (isolated accounts)"]
    names = {s.key: s.display_name for s in snaps}
    return [names.get(k, "(removed account)") for k in refs]


def cmd_warmup_status(args) -> None:
    import warmup

    settings = warmup.load_settings()
    snaps = _accounts(fetch=settings["enabled"] and settings["mode"] == "auto")   # auto: when windows end
    task = warmup.task_status()
    nxt = warmup.next_due(settings=settings)
    last = warmup.last_run()
    names = {s.key: s.display_name for s in snaps}
    results = last.get("results") if isinstance(last.get("results"), dict) else {}
    if args.json:
        now = datetime.datetime.now()
        _print_json({
            "enabled": settings["enabled"], "mode": settings["mode"],
            "auto_next": [{"name": _shown(s.display_name), "next": at.isoformat(timespec="minutes"),
                           "due": at <= now}
                          for s, at in warmup.auto_schedule(snaps, now, settings)]
            if settings["mode"] == "auto" else [],
            "time": settings["time"], "days": settings["days"],
            "accounts": _warm_account_names(settings["accounts"], snaps), "wake": settings["wake"],
            "per_account": settings["per_account"],
            "times": {names.get(k, k): v for k, v in settings["times"].items()} if settings["per_account"] else {},
            "message": settings["message"], "model": settings["model"],
            "next": nxt.isoformat(timespec="minutes") if nxt else None, "task": task,
            "last_run": {"at": last.get("at"), "slot": last.get("slot"),
                         "results": [{"name": names.get(k, v.get("name", "")), "ok": v.get("ok"),
                                      "code": v.get("code"), "detail": v.get("detail"), "at": v.get("at")}
                                     for k, v in results.items() if isinstance(v, dict)]},
        })
        return
    state = "on" if settings["enabled"] else "off"
    if settings["mode"] == "auto":
        print(f"Warm-up: {state}  auto (1 min after each 5-hour window ends, while the app runs)"
              f"  message: {settings['message']}  model: {settings['model']}")
        print("Accounts: " + ", ".join(_warm_account_names(settings["accounts"], snaps)))
        if settings["enabled"]:
            _print_auto_plan(settings, snaps)
    else:
        print(f"Warm-up: {state}  {settings['time']} on {','.join(settings['days']) or '(no day)'}"
              f"  wake: {'yes' if settings['wake'] else 'no'}  message: {settings['message']}  model: {settings['model']}")
        print("Accounts: " + ", ".join(_warm_account_names(settings["accounts"], snaps)))
        if settings["per_account"]:
            for snap in warmup.select_accounts(snaps, settings["accounts"], strict=False):
                at = warmup.time_for(settings, snap.key)
                print(f"  {_shown(snap.display_name):<18} {at}  (renews {warmup.renews_at(at)})")
        print(f"Next run: {nxt:%a %Y-%m-%d %H:%M}" if nxt else "Next run: —")
    if task.get("exists"):
        print(f"Task {warmup.TASK_NAME}: {task.get('state', '?')}, next {task.get('next') or '—'}, "
              f"last {task.get('last') or 'never'} (result {task.get('result', '?')})")
    else:
        print(f"Task {warmup.TASK_NAME}: not registered")
    if results:
        print(f"Last run {last.get('at', '')}:")
        for k, v in results.items():
            if isinstance(v, dict):
                print(f"  {_shown(names.get(k, v.get('name', ''))):<18} {'ok' if v.get('ok') else 'FAILED':<7} "
                      f"{v.get('reply') or v.get('detail') or ''}  {v.get('at', '')}")


def cmd_share(args) -> None:
    import shared_sessions

    if args.action in ("on", "off"):
        shared_sessions.set_enabled(args.action == "on")
    result = shared_sessions.sync() if args.action in ("on", "sync") else None
    on = shared_sessions.enabled()
    in_use = result.in_use if result else shared_sessions.who_uses()
    if args.json:
        _print_json({"enabled": on,
                     "added": [{"title": t, "account": a} for t, a in result.added] if result else [],
                     "refreshed": [{"title": t, "account": a} for t, a in result.refreshed] if result else [],
                     "not_ready": result.not_ready if result else [],
                     "in_use": [{"session": k, "account": v} for k, v in in_use.items()]})
        return
    print(f"Shared session library: {'on' if on else 'off'}")
    if result:
        for title, account in result.added:
            print(f"  added      {title[:48]:<48}  -> {account}")
        for title, account in result.refreshed:
            print(f"  refreshed  {title[:48]:<48}  in {account}")
        if not result.changed:
            print("  every account is up to date")
        for name in result.not_ready:
            print(f"  {name}: open its Code tab once first")
    titles = {name: str(copies[0].data.get("title") or name) for name, copies in shared_sessions.collect().items()}
    for name, account in in_use.items():
        print(f"  in use now in {account}: {titles.get(name, name)[:60]}")


def _add_warmup_parser(sub) -> None:
    p = sub.add_parser("warmup", help="start accounts' 5-hour window early with one tiny message",
                       description="Send one short message (default 'هلا', Haiku) from each chosen account through "
                                   "the Claude Code CLI, now or on a Windows schedule. The main account is used only "
                                   "when named or numbered; 'all' means every isolated account.")
    wsub = p.add_subparsers(dest="warm_cmd", required=True)
    w = wsub.add_parser("now", help="warm up now")
    w.add_argument("--accounts", help="n|name,...|all (default: the saved selection)")
    w.add_argument("--message", help="text to send (default: the saved message)")
    w.add_argument("--timeout", type=float, default=120.0, help="seconds per account")
    w.add_argument("--scheduled", action="store_true", help=argparse.SUPPRESS)
    w.add_argument("--json", action="store_true", help="machine-readable output")
    w.set_defaults(fn=cmd_warmup_now)
    w = wsub.add_parser("schedule", help="warm up every chosen day at HH:MM (Windows Task Scheduler)")
    w.add_argument("time", help="24-hour time, e.g. 05:00")
    w.add_argument("--days", default="daily", help="daily | weekdays | weekend | mon,tue,... (default daily)")
    w.add_argument("--accounts", help="n|name,...|all (default: keep the saved selection)")
    w.add_argument("--message", help="text to send (default: the saved message)")
    w.add_argument("--wake", action="store_true", help="wake the computer from sleep to run")
    w.add_argument("--at", action="append", metavar="NAME=HH:MM",
                   help="a time for one account (repeat it); the others use the main time")
    w.add_argument("--shared", action="store_true", help="one time for every account again")
    w.set_defaults(fn=cmd_warmup_schedule)
    w = wsub.add_parser("auto", help="warm up one minute after each 5-hour window ends (while the app runs)")
    w.add_argument("--accounts", help="n|name,...|all (default: keep the saved selection)")
    w.add_argument("--message", help="text to send (default: the saved message)")
    w.set_defaults(fn=cmd_warmup_auto)
    wsub.add_parser("unschedule", help="turn warm-up off (fixed times or auto) and remove the scheduled task")         .set_defaults(fn=cmd_warmup_unschedule)
    w = wsub.add_parser("status", help="schedule, next run, task state and the last results")
    w.add_argument("--json", action="store_true", help="machine-readable output")
    w.set_defaults(fn=cmd_warmup_status)


def cmd_rescue(args) -> None:
    """Sessions that stopped on a usage limit (or were just worked on in a used-up account), and the
    account with room each would move to. Moves them only with --yes."""
    import rescue

    snaps = _accounts(fetch=True)
    names = {s.key: s.display_name for s in snaps}
    items = rescue.plan(snaps)
    rows = [{"title": i.session.title, "from": _shown(names.get(i.session.source_key, i.session.source_key)),
             "to": _shown(names.get(i.target_key, i.target_key)), "reason": i.reason} for i in items]
    if not args.yes:
        if args.json:
            _print_json({"sessions": rows, "moved": False})
            return
        if not rows:
            print("No session is held up by a used-up account.")
            return
        for r in rows:
            print(f"{r['title'][:48]:<48}  {r['from']} -> {r['to']}  ({r['reason']})")
        print()
        print("Run again with --yes to move them.")
        return
    res = rescue.run(items) if items else {"moved": [], "verified": [], "problems": [], "busy": [], "errors": [],
                                           "batches": [], "waiting": []}
    if args.json:
        _print_json({"sessions": rows, "moved": True, "moved_count": len(res["moved"]),
                     "verified": len(res["verified"]), "problems": [list(x) for x in res["problems"]],
                     "waiting": len(res["waiting"]), "errors": [list(x) for x in res["errors"]]})
        return
    print(f"Moved {len(res['moved'])} session(s); {len(res['verified'])} checked in place.")
    for title, why in res["problems"]:
        print(f"  not complete: {title}: {why}")
    if res["waiting"]:
        print(f"  {len(res['waiting'])} answering now: move them with `cladx relay` once they finish.")
    for source, target, why in res["errors"]:
        print(f"  {_shown(names.get(source, source))} -> {_shown(names.get(target, target))}: {why}")


def cmd_tokens(args) -> None:
    import token_usage

    def progress(n: int, total: int) -> None:
        if not args.json and sys.stderr.isatty():
            print(f"\rReading transcripts {n}/{total}", end="", file=sys.stderr, flush=True)

    report = token_usage.collect(progress)
    if not args.json and sys.stderr.isatty():
        print("\r" + " " * 40 + "\r", end="", file=sys.stderr)
    s = token_usage.summary(report, args.period)
    if args.json:
        _print_json(s)
        return
    c, m = token_usage.compact, token_usage.money
    print(f"Claude Code tokens, {args.period}" + (f" (since {s['since']})" if s["since"] else ""))
    print(f"{'Account':<24}{'API cost':>11}{'Total':>9}{'Input':>9}{'Output':>9}{'Cache w':>9}{'Cache r':>9}{'Answers':>9}")
    rows = [dict(r, name=f"{r['name']} (removed)") if r.get("removed") else r for r in s["accounts"]]
    rows += [dict(s["all"], name="All accounts")]
    if s["other"]["total"]:
        rows.append(dict(s["other"], name="(terminal, no account)"))
    for r in rows:
        print(f"{r['name'][:23]:<24}{m(r['cost']):>11}{c(r['total']):>9}{c(r['input']):>9}{c(r['output']):>9}"
              f"{c(r['cache_write']):>9}{c(r['cache_read']):>9}{r['answers']:>9,}")
    print("API cost: what the same tokens would cost at Anthropic's API prices (an estimate, not a bill).")


class _NoEmails:
    """A text stream that lets no e-mail address through (studio_core.hide_emails)."""

    def __init__(self, stream) -> None:
        self._stream = stream

    def write(self, text: str) -> int:
        self._stream.write(studio_core.hide_emails(text))
        return len(text)

    def __getattr__(self, name: str):
        return getattr(self._stream, name)


PARALLEL_CEILING = 95.0          # an account this full gets no new task


def plan_parallel(snaps: list, tasks: list[str]) -> list[tuple[str, object]]:
    """(task, account) pairs: tasks dealt in turn over the signed-in accounts that still have room,
    the emptiest first, so three tasks on three accounts each get their own."""
    room = []
    for s in snaps:
        if not s.signed_in:
            continue
        worst = studio_core.account_bottleneck(s)[0] if s.rows else 0.0
        if worst < PARALLEL_CEILING:
            room.append((worst, s))
    room.sort(key=lambda r: r[0])
    if not room:
        return []
    return [(task, room[i % len(room)][1]) for i, task in enumerate(tasks)]


def _parallel_tasks(args) -> list[str]:
    tasks = [t.strip() for t in args.task if t.strip()]
    if args.file:
        text = Path(args.file).read_text(encoding="utf-8")
        tasks += [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    return tasks


def cmd_parallel(args) -> None:
    import subprocess
    import time

    import engine
    import warmup

    tasks = _parallel_tasks(args)
    if not tasks:
        sys.exit("No task given. Example: cladx parallel \"write the tests\" \"update the README\"")
    snaps = _accounts(fetch=True)
    if args.accounts:
        snaps = [_pick_account(snaps, ref.strip()) for ref in args.accounts.split(",") if ref.strip()]
    plan = plan_parallel(snaps, tasks)
    if not plan:
        sys.exit("No signed-in account has room for a task right now. Run: cladx list")
    cwd = Path(args.cwd or Path.cwd()).resolve()
    extra = args.claude_args.split() if args.claude_args else []
    if args.dry_run:
        rows = [{"task": t, "account": s.display_name} for t, s in plan]
        if args.json:
            _print_json({"cwd": str(cwd), "plan": rows})
        else:
            for n, row in enumerate(rows, 1):
                print(f"[{n}] {row['account']}: {row['task']}")
        return
    runs_dir = engine.RUNTIME_DIR / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    running = []
    for n, (task, snap) in enumerate(plan, 1):
        log = runs_dir / f"{stamp}-task{n}.log"      # no account name: folders are often e-mail addresses
        token, problem = warmup._token_state(snap)
        cli = warmup.find_claude_cli(snap)
        if token is None or not cli:
            why = "Claude Code CLI not found" if token is not None else f"account {problem}"
            running.append({"n": n, "task": task, "account": snap.display_name, "proc": None,
                            "log": log, "error": why, "started": time.monotonic()})
            continue
        env = warmup.child_env(token, cwd)
        env.pop("CLAUDE_CONFIG_DIR", None)          # the usual ~/.claude: `claude --resume` and `cladx tokens` see the run
        with open(log, "w", encoding="utf-8") as fh:
            fh.write(_shown(f"# task: {task}\n# account: {snap.display_name}\n# cwd: {cwd}\n\n"))   # no e-mail in a file either
        out = open(log, "a", encoding="utf-8")       # noqa: SIM115 - closed when the run ends
        proc = subprocess.Popen([cli, "-p", task, *extra], cwd=str(cwd), env=env, stdout=out,
                                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                creationflags=engine.NO_WINDOW)
        running.append({"n": n, "task": task, "account": snap.display_name, "proc": proc, "out": out,
                        "log": log, "error": "", "started": time.monotonic()})
        if not args.json:
            print(f"[{n}] started on {snap.display_name}: {task}")
    results = []
    deadline = time.monotonic() + args.timeout * 60 if args.timeout else None
    for r in running:
        code = None
        if r["proc"] is not None:
            try:
                left = None if deadline is None else max(1.0, deadline - time.monotonic())
                code = r["proc"].wait(timeout=left)
            except subprocess.TimeoutExpired:
                r["proc"].kill()
                r["error"] = f"stopped after {args.timeout} min"
            finally:
                r["out"].close()
        results.append({"task": r["task"], "account": r["account"], "ok": code == 0 and not r["error"],
                        "exit": code, "seconds": round(time.monotonic() - r["started"]),
                        "error": r["error"], "log": str(r["log"])})
    if args.json:
        _print_json({"cwd": str(cwd), "results": results})
        return
    for n, res in enumerate(results, 1):
        state = "done" if res["ok"] else (res["error"] or f"exit code {res['exit']}")
        print(f"[{n}] {res['account']}: {state} in {res['seconds']} s, log: {res['log']}")


# --- ChatGPT accounts (gpt_accounts, gpt_move) --- #
def _gpt_pick(ref: str):
    import gpt_accounts

    accounts = gpt_accounts.list_accounts()
    if ref.isdigit() and 1 <= int(ref) <= len(accounts):
        return accounts[int(ref) - 1]
    low = ref.casefold()
    for acc in accounts:
        if low in (acc.key.casefold(), acc.name.casefold(), _shown(acc.name).casefold(), _shown(acc.key).casefold()):
            return acc
    matches = [a for a in accounts if low in a.name.casefold()]
    if len(matches) == 1:
        return matches[0]
    sys.exit(f"No ChatGPT account matches '{ref}'. Run: cladx gpt list")


def gpt_account_dict(acc, n: int, entry: dict | None) -> dict:
    """One ChatGPT account for scripts: no token, no path, no e-mail."""
    import gpt_accounts

    rows = (entry or {}).get("rows") or []
    return {
        "n": n,
        "key": acc.key,
        "name": acc.name,
        "main": acc.is_main,
        "plan": acc.plan,
        "open": acc.running,
        "signed_in": acc.signed_in,
        "usage": [{"window": r[0], "used_pct": round(float(r[1]), 1), "resets": r[2]} for r in rows],
        "left_pct": None if not rows else round(gpt_accounts.left_pct(entry), 1),
    }


def cmd_gpt_list(args) -> None:
    import gpt_accounts

    accounts = gpt_accounts.list_accounts()
    entries = {a.key: (gpt_accounts.fetch_usage(a.key) if a.signed_in else None) for a in accounts}
    if args.json:
        _print_json([gpt_account_dict(a, n, entries[a.key]) for n, a in enumerate(accounts, 1)])
        return
    if not accounts:
        print("No ChatGPT accounts. Add one in the app: Tools > ChatGPT accounts.")
    for n, a in enumerate(accounts, 1):
        rows = (entries[a.key] or {}).get("rows") or []
        usage = "  ".join(f"{r[0]} {float(r[1]):>3.0f}%" for r in rows) or ("signed out" if not a.signed_in else "-")
        state = "open" if a.running else "closed"
        print(f"{n:>2}. {_shown(a.name):<18} {a.plan or '':<8} {state:<7} {usage}")


def cmd_gpt_open(args) -> None:
    import gpt_accounts

    acc = _gpt_pick(args.ref)
    how = gpt_accounts.open_account(acc.key)
    print(f"{_shown(acc.name)}: {'brought to the front' if how == 'focused' else 'started' if how == 'launched' else 'already open'}")


def cmd_gpt_chats(args) -> None:
    import gpt_move

    acc = _gpt_pick(args.ref)
    threads = gpt_move.list_threads(acc.key, archived=args.archived)[: max(1, args.n)]
    projects = gpt_move.list_projects(acc.key)
    if args.json:
        _print_json({
            "account": acc.name,
            "projects": [{"id": p.id, "name": p.name, "folders": p.roots, "chats": p.chats} for p in projects],
            "chats": [{"id": t.id, "title": t.title, "folder": t.cwd, "project": t.project_id or None,
                       "updated": datetime.datetime.fromtimestamp(t.updated_at).isoformat(timespec="minutes"),
                       "archived": t.archived} for t in threads],
        })
        return
    names = {p.id: p.name for p in projects}
    for p in projects:
        print(f"project  {p.id}  {p.name}  ({p.chats} chats)")
    for n, t in enumerate(threads, 1):
        when = datetime.datetime.fromtimestamp(t.updated_at).strftime("%Y-%m-%d %H:%M")
        where = names.get(t.project_id) or Path(t.cwd).name
        print(f"{n:>2}. {t.id}  {when}  {t.title[:60]}  [{where}]")


def cmd_gpt_move(args) -> None:
    import gpt_accounts
    import gpt_move

    src, dst = _gpt_pick(args.source), _gpt_pick(args.target)
    if not args.chat and not args.project:
        sys.exit("Name at least one chat id or --project id. Run: cladx gpt chats <account>")
    reopen = False
    if args.close and gpt_accounts.running().get(dst.key):
        if not gpt_accounts.close_account(dst.key):
            sys.exit(f"{_shown(dst.name)}'s window did not close. Close it and try again.")
        reopen = True
    try:
        res = gpt_move.move(src.key, dst.key, args.chat, args.project)
    finally:
        if reopen:
            gpt_accounts.open_account(dst.key)
    print(f"Moved to {_shown(dst.name)}: {len(res.copied)} chats, {len(res.projects)} projects added"
          + (f", {len(res.already)} already there" if res.already else "")
          + (f", {len(res.went_on)} left as they are (continued there since the last move)" if res.went_on else "")
          + (f", {len(res.missing)} not found" if res.missing else ""))


def _add_gpt_parser(sub) -> None:
    p = sub.add_parser("gpt", help="ChatGPT accounts: each in its own window; move chats and projects")
    gsub = p.add_subparsers(dest="gpt_cmd", required=True)
    g = gsub.add_parser("list", help="ChatGPT accounts and usage")
    g.add_argument("--json", action="store_true", help="machine-readable output")
    g.set_defaults(fn=cmd_gpt_list)
    g = gsub.add_parser("open", help="bring a ChatGPT account's window up")
    g.add_argument("ref", help="number or name from 'cladx gpt list'")
    g.set_defaults(fn=cmd_gpt_open)
    g = gsub.add_parser("chats", help="an account's chats and projects")
    g.add_argument("ref", help="number or name from 'cladx gpt list'")
    g.add_argument("-n", type=int, default=20)
    g.add_argument("--archived", action="store_true", help="archived chats too")
    g.add_argument("--json", action="store_true", help="machine-readable output")
    g.set_defaults(fn=cmd_gpt_chats)
    g = gsub.add_parser("move", help="copy chats and projects to another ChatGPT account (the main one is only read)")
    g.add_argument("source", help="the account they are in")
    g.add_argument("target", help="the account they go to (an added one)")
    g.add_argument("chat", nargs="*", help="chat ids from 'cladx gpt chats'")
    g.add_argument("--project", action="append", default=[], help="a project id: the project with all its chats")
    g.add_argument("--close", action="store_true", help="close the target's window for the move and open it again")
    g.set_defaults(fn=cmd_gpt_move)


def main(argv: list[str] | None = None) -> int:
    # Run from a terminal inside a Claude Code session (how AI agents use cladx), the environment
    # belongs to that session's account: its e-mail, UUIDs and session tokens, and its profile's
    # redirected LOCALAPPDATA. Left in place, the main account is not found (it reads as signed
    # out) and `switch` would open it with the other account's identity. The app does the same.
    studio_core.sanitize_inherited_env()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")    # session titles can be any script
        except (AttributeError, ValueError):
            pass
    out, err = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = _NoEmails(out), _NoEmails(err)
    try:
        return _run(argv)
    finally:
        sys.stdout, sys.stderr = out, err


def _run(argv: list[str] | None) -> int:
    # list / best / switch best reuse any reading under 5 minutes old, from this or the app's process:
    # an agent that calls cladx in a loop must not turn into a stream of requests
    studio_core.enable_shared_usage_cache(reuse_seconds=300)
    studio_core.session_format.enable()       # after a Claude update, look before writing its files
    parser = argparse.ArgumentParser(prog="cladx", description="Cladx Switcher from the terminal.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list", help="accounts and usage")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(fn=cmd_list)
    p = sub.add_parser("best", help="the account with the most room right now")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(fn=cmd_best)
    sub.add_parser("statusline", help="one line for Claude Code's status line").set_defaults(fn=cmd_statusline)
    p = sub.add_parser("switch", help="bring an account up")
    p.add_argument("ref", help="number, name or 'best'")
    p.set_defaults(fn=cmd_switch)
    p = sub.add_parser("sessions", help="recent Claude Code sessions")
    p.add_argument("-n", type=int, default=15)
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(fn=cmd_sessions)
    p = sub.add_parser("relay", help="move a session to another account")
    p.add_argument("session", help="number from 'cladx sessions', part of its title, or 'last'")
    p.add_argument("--to", required=True, help="number, name, 'best', or 'auto' (project binding first)")
    p.add_argument("--detail", choices=studio_core.RELAY_DETAILS, default=studio_core.DEFAULT_RELAY_DETAIL)
    p.add_argument("--full-copy", action="store_true", help="continue the same conversation there, nothing copied (its first message re-reads all of it)")
    p.add_argument("--archive", dest="archive", action="store_true", default=None,
                   help="archive the old session in the account it left (restarts that window if nothing "
                        "there is answering); the default follows the app's setting, which is on")
    p.add_argument("--no-archive", dest="archive", action="store_false", help="keep the old session listed")
    p.set_defaults(fn=cmd_relay)
    _add_warmup_parser(sub)
    _add_gpt_parser(sub)
    p = sub.add_parser("share", help="shared session library: every Claude Code session in every account")
    p.add_argument("action", choices=("on", "off", "sync", "status"), nargs="?", default="status")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(fn=cmd_share)
    p = sub.add_parser("rescue", help="sessions held up by a used-up account, to the accounts with room")
    p.add_argument("--yes", action="store_true", help="move them (without it, only the list)")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(fn=cmd_rescue)
    p = sub.add_parser("tokens", help="tokens used per account in Claude Code, and the total")
    p.add_argument("--period", choices=("today", "7d", "30d", "all"), default="7d")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(fn=cmd_tokens)
    p = sub.add_parser("parallel", help="run several Claude Code tasks at once, one account each")
    p.add_argument("task", nargs="*", help="a task in quotes; give several to run them side by side")
    p.add_argument("--file", help="a text file with one task per line (# starts a comment)")
    p.add_argument("--accounts", help="only these accounts: numbers or names, comma-separated")
    p.add_argument("--cwd", help="the project folder the tasks work in (default: this folder)")
    p.add_argument("--claude-args", default="", help="passed to every claude run, e.g. \"--permission-mode acceptEdits\"")
    p.add_argument("--timeout", type=float, default=0, help="stop a task after this many minutes (default: no limit)")
    p.add_argument("--dry-run", action="store_true", help="show which account gets which task, run nothing")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(fn=cmd_parallel)
    args = parser.parse_args(argv)
    try:
        args.fn(args)
    except (RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
