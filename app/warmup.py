"""Scheduled warm-up: one tiny message per account to start its 5-hour usage window early.

Why: the 5-hour window opens at an account's first message. Sending "هلا" at, say, 05:00 while
the owner sleeps means the window is nearly over when they start working, so it renews sooner.

Route (official, nothing hand-made): the Claude Code CLI in print mode, run once per account.
    claude -p "هلا" --model haiku --system-prompt 'Reply with exactly "هلا" ...' --tools ""
           --strict-mcp-config --no-session-persistence --max-turns 1 --output-format json
with, in the child's environment only:
    CLAUDE_CODE_OAUTH_TOKEN  the account's own Claude Desktop sign-in, read in memory through
                             studio_core.read_oauth_token (the same read the usage meter does).
                             The isolated profiles hold no Claude Code credentials of their own:
                             Claude Desktop's Code tab hands this same token to its bundled CLI.
    CLAUDE_CONFIG_DIR        data/warmup/cfg/<hash>: an empty folder per account, so the run
                             never reads or writes ~/.claude (no hooks, MCP servers, history or
                             sessions there), and nothing of one account leaks into another.
The token is never printed, logged, written to disk or put on a command line.

Cost: Haiku, a one-line system prompt in place of Claude Code's own, no tools, one turn.

Main account: it is only ever read (its token), never modified, and it is warmed only when the
user picks it explicitly; "all" means every isolated account.

Scheduling: Windows Task Scheduler (task "CladxSwitcher-Warmup", XML so it can wake the PC and
catch up a missed run) runs `cladx warmup now --scheduled`, which reads the saved accounts. Each
account can have its own time ("per_account" + "times"); the task gets one trigger per distinct
time, and a run sends only from the accounts whose time it is. A tray app can call `run_if_due()`
on a timer as a fallback; both claim each time slot under the meta file lock, so a slot is never
warmed twice.

Settings live in studio prefs: "warmup" (schedule) and "warmup_last" (last run results).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape as _xml_escape

import engine
import paths
import studio_core

PREF_KEY = "warmup"
LAST_KEY = "warmup_last"
TASK_NAME = "CladxSwitcher-Warmup"
DEFAULT_MESSAGE = "هلا"
DEFAULT_TIME = "05:00"
DEFAULT_MODEL = "haiku"             # the cheapest model; any message starts the 5-hour window
DEFAULT_TIMEOUT = 120.0
ALL = "*"                           # stored in "accounts": every isolated (non-main) account
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")      # index = datetime.weekday()
_XML_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
DUE_GRACE = timedelta(hours=2)      # the in-app fallback still fires this long after the time
RETRY_DELAY = 45.0                  # a PC that just woke may need a moment for its network
WINDOW = timedelta(hours=5)         # the usage window a warm-up opens
LATE_LOOKBACK = timedelta(days=8)   # a caught-up task run takes the newest slot missed within this
CLOCKS = ("auto", "12", "24")       # how the dialog shows times; auto follows Windows
_KEEP_SLOTS = 40

# result codes: the dialog turns them into translated text, the CLI prints `detail`
OK, SIGNED_OUT, EXPIRED, NO_CLI, TIMEOUT, FAILED, SKIPPED = (
    "ok", "signed_out", "expired", "no_cli", "timeout", "failed", "skipped")

# Names that would make the CLI use something other than this account's subscription, or leak
# the calling session's identity into the child.
_DROP_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "ANTHROPIC_MODEL",
             "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK",
             "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")
_SECRET_RE = re.compile(r"sk-ant-[A-Za-z0-9_\-]+|[A-Za-z0-9_\-+/=]{40,}")


# --- settings ------------------------------------------------------------------ #
def default_settings() -> dict:
    return {"enabled": False, "time": DEFAULT_TIME, "days": list(DAYS), "accounts": [ALL],
            "wake": False, "message": DEFAULT_MESSAGE, "model": DEFAULT_MODEL,
            "per_account": False, "times": {}, "clock": "auto"}


def parse_time(text: str) -> tuple[int, int]:
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(text or ""))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError(f"Time must be HH:MM (24-hour), not '{text}'.")
    return int(m.group(1)), int(m.group(2))


def parse_days(text: str) -> list[str]:
    """'daily' | 'weekdays' | 'weekend' | 'mon,wed,fri' -> ordered day names."""
    low = str(text or "").strip().lower()
    if low in ("", "daily", "all", "every"):
        return list(DAYS)
    if low == "weekdays":
        return list(DAYS[:5])
    if low == "weekend":
        return list(DAYS[5:])
    picked = set()
    for part in re.split(r"[,\s]+", low):
        if not part:
            continue
        day = part[:3]
        if day not in DAYS:
            raise ValueError(f"Unknown day '{part}'. Use mon,tue,wed,thu,fri,sat,sun, daily or weekdays.")
        picked.add(day)
    return [d for d in DAYS if d in picked]


def _clean_settings(raw: object) -> dict:
    out = default_settings()
    if not isinstance(raw, dict):
        return out
    out["enabled"] = bool(raw.get("enabled", False))
    try:
        h, m = parse_time(raw.get("time", DEFAULT_TIME))
        out["time"] = f"{h:02d}:{m:02d}"
    except ValueError:
        pass
    days = raw.get("days")
    if isinstance(days, list):
        out["days"] = [d for d in DAYS if d in days]
    accounts = raw.get("accounts")
    if isinstance(accounts, list):
        out["accounts"] = [a for a in accounts if isinstance(a, str) and a]
    out["wake"] = bool(raw.get("wake", False))
    msg = raw.get("message")
    if isinstance(msg, str) and msg.strip():
        out["message"] = msg.strip()[:40]
    model = raw.get("model")
    if isinstance(model, str) and re.fullmatch(r"[A-Za-z0-9.\-_\[\]]{2,60}", model):
        out["model"] = model
    out["per_account"] = bool(raw.get("per_account", False))
    times = raw.get("times")
    if isinstance(times, dict):
        for key, value in times.items():
            try:
                h, m = parse_time(value)
            except ValueError:
                continue
            if isinstance(key, str) and key:
                out["times"][key] = f"{h:02d}:{m:02d}"
    if raw.get("clock") in CLOCKS:
        out["clock"] = raw["clock"]
    return out


def time_for(settings: dict, key: str) -> str:
    """The HH:MM at which account `key` is warmed: its own time when per-account, else the shared one."""
    if settings.get("per_account"):
        return settings.get("times", {}).get(key) or settings["time"]
    return settings["time"]


def schedule_times(settings: dict) -> list[str]:
    """Every distinct HH:MM the schedule fires at (one task trigger each), sorted."""
    if not settings.get("per_account"):
        return [settings["time"]]
    accounts = settings.get("accounts", [])
    own = settings.get("times", {})
    everyone = ALL in accounts
    picked = {own[k] for k in own if k in accounts or (everyone and k != studio_core.MAIN_KEY)}
    needs_shared = everyone or any(k not in own for k in accounts if k != ALL)
    return sorted(picked | ({settings["time"]} if needs_shared or not picked else set()))


def renews_at(hhmm: str) -> str:
    """HH:MM when a window opened at `hhmm` renews (WINDOW later)."""
    h, m = parse_time(hhmm)
    return (datetime(2000, 1, 1, h, m) + WINDOW).strftime("%H:%M")


def spread_times(start: str, count: int, step_minutes: int = 60) -> list[str]:
    """`count` times from `start`, `step_minutes` apart (wrapping past midnight)."""
    h, m = parse_time(start)
    base = datetime(2000, 1, 1, h, m)
    return [(base + timedelta(minutes=step_minutes * i)).strftime("%H:%M") for i in range(count)]


def load_settings() -> dict:
    return _clean_settings(studio_core.get_studio_pref(PREF_KEY, None))


def save_settings(settings: dict) -> dict:
    clean = _clean_settings(settings)
    studio_core.set_studio_pref(PREF_KEY, clean)
    return clean


def last_run() -> dict:
    data = studio_core.get_studio_pref(LAST_KEY, None)
    return data if isinstance(data, dict) else {}


# --- accounts ------------------------------------------------------------------ #
def select_accounts(snaps: list, refs: list[str], *, strict: bool = True) -> list:
    """Snapshots for `refs` (keys, ALL, "all", list numbers or names). The main account only when
    named or numbered on its own: ALL never includes it. With strict=False a ref that matches no
    account (a saved key whose account was since renamed or removed) is skipped instead of raising,
    so one stale entry never stops the others."""
    picked: list = []

    def add(s) -> None:
        if s not in picked:
            picked.append(s)

    for ref in refs:
        ref = str(ref).strip()
        if not ref:
            continue
        low = ref.casefold()
        if ref == ALL or low == "all":
            for s in snaps:
                if not s.is_main:
                    add(s)
            continue
        if low == "main" or ref == studio_core.MAIN_KEY:
            main = next((s for s in snaps if s.is_main), None)
            if main is not None:
                add(main)
            continue
        if ref.isdigit() and 1 <= int(ref) <= len(snaps):
            add(snaps[int(ref) - 1])
            continue
        hit = next((s for s in snaps if s.key == ref), None)
        if hit is None:
            hit = next((s for s in snaps if low in (s.display_name.casefold(),
                                                     studio_core.short_account_label(s).casefold())), None)
        if hit is None:
            found = [s for s in snaps if low in s.display_name.casefold()]
            hit = found[0] if len(found) == 1 else None
        if hit is None:
            if not strict:
                continue
            raise ValueError(f"No account matches '{ref}'. Run: cladx list")
        add(hit)
    return picked


def parse_account_refs(text: str | None) -> list[str]:
    if not text:
        return []
    return [p.strip() for p in str(text).split(",") if p.strip()]


# --- the CLI ------------------------------------------------------------------- #
def _version_key(name: str) -> tuple:
    return tuple(int(p) if p.isdigit() else 0 for p in re.split(r"[.\-]", name))


def _real_exe(found: str | None) -> str | None:
    """A runnable claude.exe for what `which` found. npm installs a claude.cmd shim: running it
    goes through cmd.exe, which mangles quotes and non-ASCII text, so use the exe it points at."""
    if not found:
        return None
    path = Path(found)
    if path.suffix.lower() == ".exe":
        return str(path)
    exe = path.parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
    return str(exe) if exe.is_file() else None


def find_claude_cli(snap=None) -> str | None:
    """The Claude Code CLI as a real .exe: the user's own install first (PATH, the native
    installer's ~/.local/bin), else the copy Claude Desktop keeps inside the account's profile."""
    pinned = studio_core.get_studio_pref("warmup_cli", "")
    if isinstance(pinned, str) and pinned and Path(pinned).is_file():
        return pinned
    found = _real_exe(shutil.which("claude"))
    if found:
        return found
    native = Path.home() / ".local" / "bin" / "claude.exe"
    if native.is_file():
        return str(native)
    roots = []
    for attr in ("userdata_dir", "profile_dir"):
        d = getattr(snap, attr, None) if snap is not None else None
        if d is not None:
            roots.append(Path(d) / "claude-code")
    for root in roots:
        try:
            versions = sorted((v for v in root.iterdir() if v.is_dir()), key=lambda v: _version_key(v.name),
                              reverse=True)
        except OSError:
            continue
        for ver in versions:
            for exe in sorted(ver.glob("*/claude.exe")) + [ver / "claude.exe"]:
                if exe.is_file():
                    return str(exe)
    return None


def config_dir_for(key: str) -> Path:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    return engine.RUNTIME_DIR / "warmup" / "cfg" / digest


def build_command(cli: str, message: str, model: str = DEFAULT_MODEL) -> list[str]:
    system = f'Reply with exactly "{message}" and nothing else.'
    return [cli, "-p", message, "--model", model, "--system-prompt", system, "--tools", "",
            "--strict-mcp-config", "--no-session-persistence", "--max-turns", "1",
            "--output-format", "json"]


def child_env(token: str, config_dir: Path, base: dict | None = None) -> dict[str, str]:
    env = dict(os.environ if base is None else base)
    studio_core.sanitize_inherited_env(env)
    for name in list(env):
        if name.upper() in _DROP_ENV:
            del env[name]
    env["CLAUDE_CODE_OAUTH_TOKEN"] = token
    env["CLAUDE_CONFIG_DIR"] = str(config_dir)
    env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
    env["DISABLE_AUTOUPDATER"] = "1"
    return env


def scrub(text: object, limit: int = 160) -> str:
    """One short line safe to show or store: no token-like strings."""
    line = " ".join(str(text or "").split())
    line = _SECRET_RE.sub("…", line)
    return line[:limit]


@dataclass
class WarmResult:
    key: str
    name: str
    ok: bool
    code: str
    detail: str = ""
    reply: str = ""
    at: str = ""
    seconds: float = 0.0


def _token_state(snap) -> tuple[str | None, str]:
    """(token, problem code). Read in memory only."""
    ud = snap.userdata_dir
    if ud is None or not Path(ud).is_dir():
        return None, SIGNED_OUT
    entry = studio_core._read_oauth_entry(Path(ud))
    if not entry:
        return None, SIGNED_OUT
    token = entry.get("token") or entry.get("accessToken")
    if not isinstance(token, str) or not token:
        return None, SIGNED_OUT
    exp = entry.get("expiresAt")
    if isinstance(exp, (int, float)) and 0 < exp / 1000.0 < time.time():
        return None, EXPIRED
    return token, ""


def _parse_cli_output(proc: subprocess.CompletedProcess) -> tuple[bool, str, str]:
    """(ok, reply, detail) from `--output-format json`."""
    out = (proc.stdout or "").strip()
    data = None
    for line in reversed(out.splitlines()):
        try:
            data = json.loads(line)
            break
        except ValueError:
            continue
    if isinstance(data, dict):
        reply = scrub(data.get("result", ""), 60)
        if not data.get("is_error") and proc.returncode == 0:
            return True, reply, ""
        return False, "", scrub(data.get("result") or data.get("subtype") or "error")
    err = (proc.stderr or "").strip().splitlines()
    return False, "", scrub(err[-1] if err else f"exit code {proc.returncode}")


def warm_one(snap, *, message: str = DEFAULT_MESSAGE, model: str = DEFAULT_MODEL,
             timeout: float = DEFAULT_TIMEOUT, runner=subprocess.run) -> WarmResult:
    started = time.monotonic()
    res = WarmResult(key=snap.key, name=snap.display_name, ok=False, code=FAILED,
                     at=datetime.now().isoformat(timespec="seconds"))
    token, problem = _token_state(snap)
    if token is None:
        res.code = problem
        res.detail = {SIGNED_OUT: "signed out: sign in to this account first",
                      EXPIRED: "sign-in expired: open this account once to renew it"}[problem]
        return res
    cli = find_claude_cli(snap)
    if not cli:
        res.code, res.detail = NO_CLI, "Claude Code CLI not found (install it or open the account's Code tab once)"
        return res
    cfg = config_dir_for(snap.key)
    cfg.mkdir(parents=True, exist_ok=True)
    try:
        proc = runner(build_command(cli, message, model), env=child_env(token, cfg), cwd=str(cfg),
                      capture_output=True, text=True, encoding="utf-8", errors="replace",
                      timeout=timeout, stdin=subprocess.DEVNULL, creationflags=engine.NO_WINDOW)
    except subprocess.TimeoutExpired:
        res.code, res.detail = TIMEOUT, f"no answer within {int(timeout)} s"
    except OSError as exc:
        res.code, res.detail = NO_CLI, scrub(exc)
    else:
        ok, reply, detail = _parse_cli_output(proc)
        res.ok, res.reply, res.detail = ok, reply, detail
        res.code = OK if ok else FAILED
        if not ok and re.search(r"401|unauthori|invalid.*token|log ?in", detail, re.I):
            res.code = EXPIRED
    res.seconds = round(time.monotonic() - started, 1)
    return res


def warm_up(keys: list[str], message: str = DEFAULT_MESSAGE, timeout: float = DEFAULT_TIMEOUT, *,
            model: str = DEFAULT_MODEL, snaps: list | None = None, runner=subprocess.run,
            retry_delay: float = 0.0, sleep=time.sleep, record: bool = True,
            strict: bool = True) -> list[WarmResult]:
    """Send `message` once from each account in `keys` (refs as in select_accounts).

    Results carry ok / code / a short safe detail, never secrets. With `retry_delay` > 0, failures
    that are not about sign-in are tried once more after that many seconds (network after wake).
    """
    if snaps is None:
        snaps = studio_core.list_account_snapshots(fetch_usage=False, use_disk_cache=False)
    targets = select_accounts(snaps, keys, strict=strict)
    if not targets:
        return []

    def run(s):
        return warm_one(s, message=message, model=model, timeout=timeout, runner=runner)

    with ThreadPoolExecutor(max_workers=min(4, len(targets))) as pool:
        results = list(pool.map(run, targets))
    retry = [i for i, r in enumerate(results) if r.code in (FAILED, TIMEOUT)]
    if retry and retry_delay > 0:
        sleep(retry_delay)
        for i in retry:
            results[i] = run(targets[i])
    if record:
        record_results(results)
    return results


def record_results(results: list[WarmResult], slot: str = "") -> None:
    def _apply(meta: dict) -> None:
        prefs = meta.setdefault("prefs", {})
        if not isinstance(prefs, dict):
            prefs = meta["prefs"] = {}
        last = prefs.get(LAST_KEY) if isinstance(prefs.get(LAST_KEY), dict) else {}
        per = last.get("results") if isinstance(last.get("results"), dict) else {}
        for r in results:
            per[r.key] = {k: v for k, v in asdict(r).items() if k != "key"}
        last["results"] = per
        last["at"] = datetime.now().isoformat(timespec="seconds")
        if slot:
            last["slot"] = slot
        prefs[LAST_KEY] = last

    studio_core._mutate_studio_meta(_apply)


# --- when --------------------------------------------------------------------- #
def _occurrences(settings: dict, start: datetime, end: datetime) -> list[datetime]:
    out = []
    for hhmm in schedule_times(settings):
        h, m = parse_time(hhmm)
        day = start.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
        while day <= end:
            at = day.replace(hour=h, minute=m)
            if DAYS[at.weekday()] in settings["days"] and start <= at <= end:
                out.append(at)
            day += timedelta(days=1)
    return sorted(out)


def _slot(at: datetime) -> str:
    return at.strftime("%Y-%m-%d %H:%M")


def next_due(now: datetime | None = None, settings: dict | None = None) -> datetime | None:
    """The next scheduled warm-up strictly after `now`, or None when off / no day picked."""
    settings = load_settings() if settings is None else _clean_settings(settings)
    now = now or datetime.now()
    if not settings["enabled"] or not settings["days"]:
        return None
    hits = _occurrences(settings, now + timedelta(seconds=1), now + timedelta(days=8))
    return hits[0] if hits else None


def next_due_for(key: str, now: datetime | None = None, settings: dict | None = None) -> datetime | None:
    """The next warm-up of one account (its own time when per-account)."""
    settings = load_settings() if settings is None else _clean_settings(settings)
    one = dict(settings, per_account=False, time=time_for(settings, key))
    return next_due(now, one)


def due_slots(now: datetime | None = None, settings: dict | None = None,
              grace: timedelta = DUE_GRACE) -> list[str]:
    """'YYYY-MM-DD HH:MM' of every scheduled time that passed within `grace`, oldest first."""
    settings = load_settings() if settings is None else _clean_settings(settings)
    now = now or datetime.now()
    if not settings["enabled"] or not settings["days"]:
        return []
    return [_slot(at) for at in _occurrences(settings, now - grace, now)]


def current_slot(now: datetime | None = None, settings: dict | None = None,
                 grace: timedelta = DUE_GRACE) -> str:
    """The newest scheduled time that is due now (passed within `grace`), else ''."""
    slots = due_slots(now, settings, grace)
    return slots[-1] if slots else ""


def _claimed(last: dict) -> list[str]:
    slots = last.get("slots") if isinstance(last.get("slots"), list) else []
    if last.get("slot") and last["slot"] not in slots:
        slots = [*slots, last["slot"]]
    return [x for x in slots if isinstance(x, str)]


def claim_slot(slot: str) -> bool:
    """Mark `slot` as taken under the meta lock. False when another runner already took it."""
    won = {"v": False}

    def _apply(meta: dict) -> None:
        prefs = meta.setdefault("prefs", {})
        if not isinstance(prefs, dict):
            prefs = meta["prefs"] = {}
        last = prefs.get(LAST_KEY) if isinstance(prefs.get(LAST_KEY), dict) else {}
        taken = _claimed(last)
        if slot in taken:
            return
        last["slots"] = [*taken, slot][-_KEEP_SLOTS:]
        last["slot"] = slot
        prefs[LAST_KEY] = last
        won["v"] = True

    studio_core._mutate_studio_meta(_apply)
    return won["v"]


def is_due(now: datetime | None = None, settings: dict | None = None) -> bool:
    taken = _claimed(last_run())
    return any(slot not in taken for slot in due_slots(now, settings))


def slot_accounts(settings: dict, slot: str, snaps: list) -> list[str]:
    """Keys of the saved accounts whose warm-up time is the time of `slot`."""
    hhmm = slot.split()[1] if " " in slot else slot
    return [s.key for s in select_accounts(snaps, settings["accounts"], strict=False)
            if time_for(settings, s.key) == hhmm]


def run_scheduled(now: datetime | None = None, *, require_slot: bool = False, **kw) -> list[WarmResult] | None:
    """Warm the accounts of every due, unclaimed slot. None when nothing was due / already done.

    The scheduled task calls this with require_slot=False: it fires at the right time, and a late,
    caught-up run past the grace still takes the newest slot it missed, once. The tray timer uses
    run_if_due().
    """
    settings = load_settings()
    if not settings["enabled"]:
        return None
    now = now or datetime.now()
    taken = _claimed(last_run())
    slots = [x for x in due_slots(now, settings) if x not in taken]
    if not slots and not require_slot:            # caught up late: the night's missed times, else the newest
        newest = max(taken, default="")             # never reach back past a slot already warmed
        missed = [_slot(at) for at in _occurrences(settings, now - LATE_LOOKBACK, now)
                  if _slot(at) not in taken and _slot(at) > newest]
        recent = [x for x in missed if x >= _slot(now - timedelta(days=1))]
        slots = recent or missed[-1:]
    snaps = kw.pop("snaps", None)
    if snaps is None:
        snaps = studio_core.list_account_snapshots(fetch_usage=False, use_disk_cache=False)
    kw.setdefault("retry_delay", RETRY_DELAY)
    results: list[WarmResult] = []
    ran = False
    for slot in slots:
        if not claim_slot(slot):
            continue
        ran = True
        keys = slot_accounts(settings, slot, snaps)
        if not keys:
            continue
        got = warm_up(keys, settings["message"], model=settings["model"], snaps=snaps, record=False, **kw)
        record_results(got, slot)
        results += got
    return results if ran else None


def run_if_due(now: datetime | None = None, **kw) -> list[WarmResult] | None:
    """For a tray app's timer (every minute or so; call it off the UI thread)."""
    return run_scheduled(now, require_slot=True, **kw)


# --- Windows Task Scheduler ------------------------------------------------------ #
def cladx_launch() -> tuple[str, str, str]:
    """(program, arguments, folder) that run `cladx` without a console where possible.

    Built app: cladx.exe beside CladxSwitcher.exe. From source: pythonw.exe + cladx.py.
    """
    if getattr(sys, "frozen", False):
        folder = Path(sys.executable).resolve().parent
        return str(folder / "cladx.exe"), "", str(folder)
    here = paths.ROOT
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    target = pythonw if pythonw.is_file() else Path(sys.executable)
    return str(target), f'"{here / "cladx.py"}"', str(here)


def task_xml(settings: dict, *, now: datetime | None = None) -> str:
    settings = _clean_settings(settings)
    if not settings["days"]:
        raise ValueError("Pick at least one day.")
    program, args, folder = cladx_launch()
    args = " ".join(p for p in (args, "warmup now --scheduled") if p)
    days = "".join(f"<{_XML_DAYS[DAYS.index(d)]} />" for d in settings["days"])
    user = os.environ.get("USERNAME", "")
    domain = os.environ.get("USERDOMAIN", "")
    user_id = f"<UserId>{_xml_escape(domain + chr(92) + user if domain else user)}</UserId>" if user else ""
    wake = "true" if settings["wake"] else "false"
    triggers = ""
    for hhmm in schedule_times(settings):
        h, m = parse_time(hhmm)
        start = (now or datetime.now()).replace(hour=h, minute=m, second=0, microsecond=0)
        triggers += f"""
    <CalendarTrigger>
      <StartBoundary>{start.strftime("%Y-%m-%dT%H:%M:%S")}</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByWeek>
        <DaysOfWeek>{days}</DaysOfWeek>
        <WeeksInterval>1</WeeksInterval>
      </ScheduleByWeek>
    </CalendarTrigger>"""
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>{_xml_escape(studio_core.APP_NAME)}: send one short message per account to start its 5-hour usage window.</Description>
  </RegistrationInfo>
  <Triggers>{triggers}
  </Triggers>
  <Principals>
    <Principal id="Author">
      {user_id}
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <WakeToRun>{wake}</WakeToRun>
    <ExecutionTimeLimit>PT15M</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{_xml_escape(program)}</Command>
      <Arguments>{_xml_escape(args)}</Arguments>
      <WorkingDirectory>{_xml_escape(folder)}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def _schtasks(*args: str, runner=subprocess.run) -> subprocess.CompletedProcess:
    return runner(["schtasks", *args], capture_output=True, text=True, errors="replace",
                  creationflags=engine.NO_WINDOW, timeout=30)


def create_task(settings: dict | None = None, *, runner=subprocess.run) -> None:
    """Register (or replace) the scheduled task for `settings` (default: the saved ones)."""
    settings = load_settings() if settings is None else _clean_settings(settings)
    xml = task_xml(settings)
    fd, tmp = tempfile.mkstemp(suffix=".xml", prefix="cladx-warmup-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(xml.encode("utf-16"))
        proc = _schtasks("/Create", "/TN", TASK_NAME, "/XML", tmp, "/F", runner=runner)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    if proc.returncode != 0:
        raise RuntimeError(scrub(proc.stderr or proc.stdout or "schtasks failed", 300))


def remove_task(*, runner=subprocess.run) -> bool:
    """Delete the task. False when it was not there."""
    if not task_exists(runner=runner):
        return False
    proc = _schtasks("/Delete", "/TN", TASK_NAME, "/F", runner=runner)
    if proc.returncode != 0:
        raise RuntimeError(scrub(proc.stderr or proc.stdout or "schtasks failed", 300))
    return True


def task_exists(*, runner=subprocess.run) -> bool:
    return _schtasks("/Query", "/TN", TASK_NAME, runner=runner).returncode == 0


_TASK_INFO_PS = (
    "$ErrorActionPreference='Stop';"
    "$t=Get-ScheduledTask -TaskName '{name}';$i=$t|Get-ScheduledTaskInfo;"
    "[pscustomobject]@{{state=[string]$t.State;next=if($i.NextRunTime){{$i.NextRunTime.ToString('s')}}else{{''}};"
    "last=if($i.LastRunTime -and $i.LastRunTime.Year -gt 2000){{$i.LastRunTime.ToString('s')}}else{{''}};"
    "result=[int64]$i.LastTaskResult;wake=[bool]$t.Settings.WakeToRun}}|ConvertTo-Json -Compress"
)


def task_status(*, runner=subprocess.run) -> dict:
    """{'exists', 'state', 'next', 'last', 'result', 'wake'}: language-independent (PowerShell)."""
    proc = runner(["powershell", "-NoProfile", "-NonInteractive", "-Command", _TASK_INFO_PS.format(name=TASK_NAME)],
                  capture_output=True, text=True, errors="replace", creationflags=engine.NO_WINDOW, timeout=30)
    if proc.returncode != 0:
        return {"exists": False}
    try:
        data = json.loads((proc.stdout or "").strip() or "{}")
    except ValueError:
        return {"exists": True}
    if not isinstance(data, dict):
        return {"exists": True}
    data["exists"] = True
    return data


def apply_schedule(settings: dict, *, runner=subprocess.run) -> dict:
    """Save `settings` and make the scheduled task match: created when enabled, removed when not."""
    clean = save_settings(settings)
    if clean["enabled"]:
        create_task(clean, runner=runner)
    else:
        remove_task(runner=runner)
    return clean
