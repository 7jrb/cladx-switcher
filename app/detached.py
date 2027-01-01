# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Start each account's Claude Desktop as a program of its own, never as a child of the studio.

Windows ties a process to the one that started it. When the studio started Claude directly, every
account's Claude hung under the studio's process: Task Manager showed them all inside one group,
and "End task" on it ended every account at once (and the studio with them). Here the studio starts
a relay that starts Claude and exits at once, so each Claude is left with no living parent: its own
entry in Task Manager, like one opened from a shortcut. Ending it ends that account only, and
closing the studio closes none of them.

The relay is the app itself: `CladxSwitcher.exe --spawn-detached …` when built, `pythonw -c …` from
source. It receives the command line as JSON and the environment as the process environment (each
account has its own LOCALAPPDATA), starts it with the same flags as before, and leaves. This module
imports nothing heavy: the relay starts in a fraction of a second.

Leaving the caller's job. A program started from inside a Claude Code session (an agent running
`cladx relay`, or the studio started from such a session's terminal) belongs to that session's
Windows job, and so does everything it starts: when the Claude window that hosts the session closes
(a move restarts it), Windows ends all of it, every account's Claude included. The relay therefore
starts with CREATE_BREAKAWAY_FROM_JOB; when the job refuses that, the relay is opened through the
Windows shell instead (a shortcut handed to explorer.exe), which starts it as explorer's child,
outside any job. Its command line and environment changes then travel in a small JSON file the relay
claims (renames) before reading, so a launch can never happen twice.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

FLAG = "--spawn-detached"
_DETACHED = 0x00000008 | 0x00000200        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP (as before)
_NO_WINDOW = 0x08000000
_BREAKAWAY = 0x01000000                     # CREATE_BREAKAWAY_FROM_JOB
RELAY_WAIT = 8.0                            # the relay is gone in well under a second
SHELL_WAIT = 10.0                           # explorer opens the shortcut in about a second
OUTCOME_WAIT = 5.0                          # the relay says how its start went right after taking it

_RELAY = ("import json,subprocess,sys;"
          "a=json.loads(sys.argv[-1]);"
          "subprocess.Popen(a,creationflags=0x208,close_fds=True,"
          "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)")


def _claim(path: str) -> str | None:
    """Take a launch file for this process (rename it), so only one side ever acts on it."""
    taken = path + ".taken"
    try:
        os.replace(path, taken)
    except OSError:
        return None
    try:
        with open(taken, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None
    finally:
        try:
            os.remove(taken)
        except OSError:
            pass


def relay(payload: str) -> int:
    """The relay's whole job (CladxSwitcher.exe --spawn-detached): start the program, then exit.
    `payload` is the command line as JSON, or "@<file>" holding {"args": [...], "env": {...}}
    (the environment changes) when the relay was opened through the shell. Nobody sees the exit code of
    such a relay, so it leaves "<file>.ok" or "<file>.failed" beside it (spawn_via_shell reads it)."""
    code = _relay(payload)
    if payload.startswith("@") and code != 3:
        try:
            with open(payload[1:] + (".failed" if code else ".ok"), "w", encoding="utf-8"):
                pass
        except OSError:
            pass
    return code


def _relay(payload: str) -> int:
    env = None
    if payload.startswith("@"):
        text = _claim(payload[1:])
        if text is None:
            return 3                          # claimed by the other side already: nothing to do
        try:
            data = json.loads(text)
        except ValueError:
            return 2
        if not isinstance(data, dict):
            return 2
        args, changes = data.get("args"), data.get("env") or {}
        if not isinstance(changes, dict) or not all(isinstance(v, str) for v in changes.values()):
            return 2
        env = dict(os.environ, **changes)
    else:
        try:
            args = json.loads(payload)
        except ValueError:
            return 2
    if not isinstance(args, list) or not args or not all(isinstance(a, str) for a in args):
        return 2
    try:
        subprocess.Popen(args, env=env, creationflags=_DETACHED, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return 1
    return 0


def _pythonw() -> str:
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return exe if os.path.isfile(exe) else sys.executable


def relay_command(args: list[str]) -> list[str]:
    payload = json.dumps([str(a) for a in args])
    if getattr(sys, "frozen", False):
        return [sys.executable, FLAG, payload]
    return [_pythonw(), "-I", "-S", "-c", _RELAY, payload]


def _shell_relay(path: str) -> tuple[str, str]:
    """(program, arguments) of a relay that reads its launch from the file at `path`."""
    import subprocess as _sp

    if getattr(sys, "frozen", False):
        # the windowed app relays, also for cladx.exe: a console exe opened by the shell flashes a console
        gui = os.path.join(os.path.dirname(sys.executable), "CladxSwitcher.exe")
        return (gui if os.path.isfile(gui) else sys.executable), _sp.list2cmdline([FLAG, "@" + path])
    return _pythonw(), _sp.list2cmdline(["-I", "-S", os.path.abspath(__file__), FLAG, "@" + path])


def spawn_via_shell(args: list[str], env: dict[str, str] | None = None, *, wait: float = SHELL_WAIT,
                    opener=None) -> bool:
    """Start `args` through the Windows shell, outside the caller's job. True once the relay started
    it; False (and nothing started) when it did not take the launch within `wait` seconds, or took it
    and Windows refused the program: the caller's own try then says why."""
    import tempfile
    import time

    import shell_link

    changes = {k: v for k, v in (env or {}).items() if os.environ.get(k) != v}
    fd, path = tempfile.mkstemp(prefix="cladx-spawn-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"args": args, "env": changes}, f)
    lnk = path[:-5] + ".lnk"
    try:
        program, arguments = _shell_relay(path)
        shell_link.write_shortcut(lnk, program, args=arguments, workdir=os.path.dirname(program))
        (opener or (lambda target: subprocess.Popen(["explorer.exe", target], close_fds=True)))(lnk)
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            if not os.path.exists(path):
                return _started(path)        # the relay claimed it
            time.sleep(0.1)
        return _claim(path) is None and _started(path)     # ours again: not started
    except OSError:
        return _claim(path) is None and _started(path)
    finally:
        for left in (lnk, path + ".ok", path + ".failed"):
            try:
                os.remove(left)
            except OSError:
                pass


def _started(path: str) -> bool:
    """What the relay that claimed `path` says of its start. No word in time counts as started, so a
    slow one is never doubled."""
    import time

    deadline = time.monotonic() + OUTCOME_WAIT
    while time.monotonic() < deadline:
        if os.path.exists(path + ".failed"):
            return False
        if os.path.exists(path + ".ok"):
            return True
        time.sleep(0.05)
    return True


def spawn(args: list[str], env: dict[str, str] | None = None) -> None:
    """Start `args` (with `env`) as an independent program, outside the caller's job. If the relay
    cannot run or fails, the program is started directly as before, so a launch never gets lost."""
    args = [str(a) for a in args]
    if os.name == "nt":
        try:
            proc = subprocess.Popen(relay_command(args), env=env,
                                    creationflags=_NO_WINDOW | _DETACHED | _BREAKAWAY,
                                    close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
            if proc.wait(timeout=RELAY_WAIT) == 0:
                return
        except subprocess.TimeoutExpired:
            return                           # still on its way: starting it here too would start it twice
        except PermissionError:
            # inside a job that keeps its programs (a Claude Code session): what starts here dies
            # with the window that hosts it, so start it through the shell instead
            try:
                if spawn_via_shell(args, env):
                    return
            except Exception:  # noqa: BLE001 - the direct start below still runs
                pass
        except OSError:
            pass
    subprocess.Popen(args, env=env, creationflags=_DETACHED, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":                   # the relay run from source by path (spawn_via_shell)
    if len(sys.argv) >= 3 and sys.argv[1] == FLAG:
        sys.exit(relay(sys.argv[2]))
