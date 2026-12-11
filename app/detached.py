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
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

FLAG = "--spawn-detached"
_DETACHED = 0x00000008 | 0x00000200        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP (as before)
_NO_WINDOW = 0x08000000
RELAY_WAIT = 8.0                            # the relay is gone in well under a second

_RELAY = ("import json,subprocess,sys;"
          "a=json.loads(sys.argv[-1]);"
          "subprocess.Popen(a,creationflags=0x208,close_fds=True,"
          "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)")


def relay(payload: str) -> int:
    """The relay's whole job (CladxSwitcher.exe --spawn-detached): start the program, then exit."""
    try:
        args = json.loads(payload)
    except ValueError:
        return 2
    if not isinstance(args, list) or not args or not all(isinstance(a, str) for a in args):
        return 2
    try:
        subprocess.Popen(args, creationflags=_DETACHED, close_fds=True,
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


def spawn(args: list[str], env: dict[str, str] | None = None) -> None:
    """Start `args` (with `env`) as an independent program. If the relay cannot run or fails, the
    program is started directly as before, so a launch never gets lost."""
    args = [str(a) for a in args]
    if os.name == "nt":
        try:
            proc = subprocess.Popen(relay_command(args), env=env, creationflags=_NO_WINDOW | _DETACHED,
                                    close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
            if proc.wait(timeout=RELAY_WAIT) == 0:
                return
        except subprocess.TimeoutExpired:
            return                           # still on its way: starting it here too would start it twice
        except OSError:
            pass
    subprocess.Popen(args, env=env, creationflags=_DETACHED, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
