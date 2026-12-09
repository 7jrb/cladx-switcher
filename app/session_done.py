# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Notice when a Claude Code session finishes answering or stops to wait for you, so the studio can
say so itself, with the account's name and icon.

Claude Desktop's own notification shows only "Claude": it does not say which account the session is
in. Claude Code keeps a registry of its running sessions (~/.claude/sessions/*.json) whose "status"
is "busy" while it works, "waiting" while it needs you (a permission, a question, a dialog) and
"idle" when the answer is done. The studio reads it every few seconds (local files only, no network).
"""
from __future__ import annotations

from dataclasses import dataclass

POLL_MS = 3000            # how often the registry is read
MIN_BUSY_SECONDS = 20.0   # a quick reply is no news
SETTLE_SECONDS = 2.5      # "idle" must hold this long: a stop on the limit writes its notice first,
                          # and an answer that goes on by itself (a hook, a queued message) is not done

DONE, WAITING = "done", "waiting"


@dataclass(frozen=True)
class Notice:
    kind: str             # DONE or WAITING
    cli_session_id: str
    key: str              # account key, or "" for a `claude` started in a terminal
    name: str             # the session's name in the registry ("" when it has none yet)
    busy_seconds: float = 0.0


class Watcher:
    """Feed it the registry every few seconds; it returns what just happened worth telling.

    Each process is followed on its own: one conversation can be open in two (moved to another
    account while the old one still has it, or Desktop plus a terminal). A stale row in one process
    then never speaks for the other, and a process that closes mid-answer is never "finished"."""

    def __init__(self, min_busy: float = MIN_BUSY_SECONDS, settle: float = SETTLE_SECONDS):
        self.min_busy = min_busy
        self.settle = settle
        self._busy_since: dict[tuple, float] = {}   # (conversation, account) in a turn since
        self._idle_since: dict[tuple, float] = {}   # turn over, not told yet
        self._status: dict[tuple, str] = {}         # last status seen

    def step(self, states: list[tuple[str, str, str, str]], now: float) -> list[Notice]:
        """`states`: (conversation id, account key, status, name) for each open session.

        The first look at a process only learns its state. A process that went away (closed,
        crashed) is forgotten without a notice."""
        out: list[Notice] = []
        open_now: set[tuple] = set()
        for cli, key, status, name in states:
            if not cli:
                continue
            proc = (cli, key)
            open_now.add(proc)
            before = self._status.get(proc)
            self._status[proc] = status
            if status in ("busy", WAITING):
                self._idle_since.pop(proc, None)
                self._busy_since.setdefault(proc, now)
                if status == WAITING and before not in (None, WAITING):
                    out.append(Notice(WAITING, cli, key, name, now - self._busy_since[proc]))
                continue
            since = self._busy_since.get(proc)
            if since is None:
                continue
            idle = self._idle_since.setdefault(proc, now)
            if now - idle < self.settle:
                continue                             # tell it on a later look, if it is still idle
            del self._busy_since[proc], self._idle_since[proc]
            if idle - since >= self.min_busy:
                out.append(Notice(DONE, cli, key, name, idle - since))
        for gone in [p for p in self._status if p not in open_now]:
            for table in (self._status, self._busy_since, self._idle_since):
                table.pop(gone, None)
        seen: set[tuple] = set()                     # one notice per conversation and kind per look
        return [n for n in out if (n.cli_session_id, n.kind) not in seen and not seen.add((n.cli_session_id, n.kind))]
