# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Does the installed Claude Desktop still keep its Code sessions the way this app writes them?

Moving a session can write Claude's own files: the small entry each account keeps per session
(claude-code-sessions/<account>/<org>/local_<id>.json) and the list of archived ones. That format is
Claude's, and any update may change it. So after every update the app looks before it writes:

  "ok"       entries the new version wrote itself still have the shape this app relies on;
  "new"      a new version, and it has not written an entry yet: nothing is known;
  "changed"  an entry it wrote no longer fits.

Only "ok" lets the app write (writable()). Otherwise a move uses nothing but Claude's own link
(claude://resume), which keeps working whatever the files look like; the model and effort may then
have to be picked by hand, archives wait, and "move everything" says why it cannot run. "new" ends by
itself: the first session used in any account shows the format.

Reads only, and only entry files; what it keeps is the version and its answer. It is on in the app and
in cladx (enable()); code that uses these modules without it behaves as before.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

import engine

PREF = "claude_session_format"
CONTRACT = 1                    # raise it when problems() or KNOWN_KEYS change: a "changed" is looked at again
RECHECK_SECONDS = 3.0           # while "new", the files are read at most this often
_UUID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", re.IGNORECASE)

# Every entry field seen up to Claude Desktop 19.39161. A copy made for another account carries only
# these (portable()): a field a later version adds may belong to the account or to the running turn,
# and an entry without it is what that version finds in every older session anyway.
KNOWN_KEYS = frozenset("""
adoptedFromOtherSurface alwaysAllowedReasons answerBox appSpokeLast archiveSetAtMs archivedInTerminalAtMs
artifactsMcpVouchedCalls autoArchiveExempt autoChosenInApp autoModeServerFallbackPrompt
backgroundTaskSuggestions bridgeEpoch bridgeSessionId bridgeSessionIds bridgeSessionUrl bypassChosenInApp
chromePermissionMode classifierSummaryEnabled cliMarkClearedAtMs cliMcpAppServerNames cliSessionId
cliSessionIdsLeftSinceAnswer compactSourceCliId completedTurns connectorKeyHolders createdAt cronMade
customTitle cwd distilledEstTokens effort envScopeId error errorAt errorCategory errorRows
firstMessageFromElsewhere folderPlace forkedAtMessageUuid forkedFromSessionId forkedWithBoxAfterAnswer
fromCliTranscript gitAnchors gitAnchorsFolderRealpath gitAnchorsLookupOnly givenUpCliSessionIds indexedAt
interruptedAwaitingPerson isArchived isStarred lastActivityAt lastAssistantCliSessionId lastAssistantUuid
lastFocusedAt lastSpawnRootDetected lastTurnCutShort lastTurnEdgeAt lastTurnReport lastTurnStopped
latestUserFrameAt model originCwd outsideTextSinceAnswer peerMessaged peerReceipts pendingSystemReminder
permissionMode postTurnSummary postTurnSummaryFor previousTitles priorCliSessionIds priorCliSessionLeftAt
priorErrorMark projectPath promptAppendSnapshot prs publishedArtifacts queryCrashes queuedSideSessionNotes
quoteMayBeUnreported recordKind remoteControlAutoEligible remoteMcpServersConfig reportFindingsCard
resolvedBackgroundTaskSuggestions rewindEdges saidFirstParty scratchPromptRecents
sendToProjectRemoteControlOffer sessionId sessionPermissionUpdates sessionSettings setupTools shellFolders
sideSessionNotes sideSessionStartsSinceUserMessage spawnSeed spawnedFrom standingAsk startChain
startedFromEnvironmentId steeredByRemoteClient surfaceNoticeUuid terminalClaudeTabOrdinal title titleSetAtMs
titleSource toolSurfaceSnapshot transcriptModelStates transcriptUnavailable turnBoxDeclared turnBoxMounted
turnOpenAt turnWrapUp usedBeforeMcpScan workedBranches workedElsewhereAt writtenBranches writtenRepositories
""".split())

_enabled = False
_lock = threading.Lock()
_looked: tuple[str, float] = ("", -1e9)      # (version, when) of the last look at a "new" one


class FormatChanged(ValueError):
    """The app does not write Claude's session files for now; the message says why and what helps."""

    def __init__(self, found: str):
        self.found = found
        super().__init__(found)

    def __str__(self) -> str:
        from i18n import tr

        if self.found == "changed":
            return tr('غيّر تحديث Claude شكل ملفات الجلسات، فلا يكتب البرنامج فيها. انقل الجلسات واحدة واحدة، '
                      'وحدّث Cladx Switcher حين يصدر إصدار جديد.')
        return tr('تحدّث Claude ولم يتأكد البرنامج بعد من شكل ملفات الجلسات. أرسل رسالة في أي جلسة Code، '
                  'ثم جرّب مرة ثانية.')


def enable(on: bool = True) -> None:
    global _enabled
    _enabled = on


def problems(stem: str, data: object) -> list[str] | None:
    """What this app relies on that an entry does not have, by field name (never its content). None
    when the entry proves nothing: one that has no conversation yet."""
    if not isinstance(data, dict):
        return ["entry"]
    wrong = []
    if data.get("sessionId") != stem:
        wrong.append("sessionId")
    if not isinstance(data.get("cwd"), str):
        wrong.append("cwd")
    if not isinstance(data.get("isArchived", False), bool):
        wrong.append("isArchived")
    at = data.get("lastActivityAt", data.get("createdAt"))
    if isinstance(at, bool) or not isinstance(at, (int, float)):
        wrong.append("lastActivityAt")
    wrong += [k for k in ("model", "effort", "title") if not isinstance(data.get(k), (str, type(None)))]
    cli = data.get("cliSessionId")
    if cli and not (isinstance(cli, str) and _UUID.match(cli)):
        wrong.append("cliSessionId")
    if wrong:
        return wrong
    return [] if cli else None


def portable(data: dict) -> dict:
    """An entry's fields that may go into another account's copy: the ones this app knows."""
    return {k: v for k, v in data.items() if k in KNOWN_KEYS}


def _folders() -> list[Path]:
    """Every account's session folders, Main's included (read only)."""
    roots = [engine.default_slot_dir(engine.CLAUDE)]
    try:
        roots += [engine.claude_profile_userdata(p)
                  for p in (engine.PROJECT_DIR / engine.CLAUDE.profiles_dirname).iterdir() if p.is_dir()]
    except OSError:
        pass
    out: list[Path] = []
    for root in roots:
        if root is not None:
            out += [p for p in (root / "claude-code-sessions").glob("*/*") if p.is_dir()]
    return out


def look(since: float, folders: list[Path] | None = None) -> tuple[str, list[str]]:
    """("ok" / "new" / "changed", the fields that do not fit), from the files written after `since`."""
    good, wrong = 0, set()
    for folder in _folders() if folders is None else folders:
        for path in folder.glob("local_*.json"):
            try:
                if path.stat().st_mtime < since:
                    continue
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue                         # being written right now: the next look reads it
            found = problems(path.stem, data)
            if found:
                wrong.update(found)
            elif found is not None:
                good += 1
        index = folder / "archived-sessions.idx"
        try:
            if index.stat().st_mtime >= since:
                data = json.loads(index.read_text(encoding="utf-8"))
                if not (isinstance(data, dict) and data.get("v") == 1 and isinstance(data.get("archived"), list)):
                    wrong.add("archived-sessions.idx")
        except (OSError, ValueError):
            pass
    if wrong:
        return "changed", sorted(wrong)
    return ("ok" if good else "new"), []


def _installed() -> tuple[str, float]:
    """(version, when Windows installed it) of Claude Desktop; ("", 0) when it is not known."""
    exe = engine.find_app_exe(app=engine.CLAUDE)
    version = engine.app_version(exe)
    if exe is None or version in ("", "?"):
        return "", 0.0
    try:
        return version, exe.stat().st_ctime
    except OSError:
        return version, 0.0


def state() -> str:
    """"ok", "new" or "changed" for the installed version. Cheap once it is settled."""
    global _looked
    import studio_core

    version, installed_at = _installed()
    if not version:
        return "ok"                              # not a packaged Claude: nothing to compare with
    with _lock:
        saved = studio_core.get_studio_pref(PREF)
        saved = saved if isinstance(saved, dict) else {}
        same = saved.get("version") == version and saved.get("contract") == CONTRACT
        if same and saved.get("state") in ("ok", "changed"):
            return saved["state"]
        now = time.time()
        if same and _looked[0] == version and time.monotonic() - _looked[1] < RECHECK_SECONDS:
            return "new"
        _looked = (version, time.monotonic())
        # The very first look has no older version to compare with: what is on the disk is the format
        # this app has been working with, and a PC without any session has nothing that could break.
        first = not saved
        since = 0.0 if first else (installed_at or float(saved.get("since") or now))
        found, fields = look(since)
        if first and found == "new":
            found = "ok"
        record = {"version": version, "contract": CONTRACT, "state": found, "since": since or now}
        if fields:
            record["fields"] = fields
        if record != saved:
            studio_core.set_studio_pref(PREF, record)
    if found == "changed":
        _tell(version, fields)
    return found


def _tell(version: str, fields: list[str]) -> None:
    """Field names only, and only when the owner switched automatic reports on (auto_report)."""
    try:
        import auto_report
        import crash_log

        line = f"Claude {version} changed its session files: {', '.join(fields)}"
        crash_log.note(line)
        auto_report.submit("problem", line, "session format")
    except Exception:  # noqa: BLE001 - a note must never stop a move
        pass


def writable() -> bool:
    return not _enabled or state() == "ok"


def require() -> None:
    """Raise FormatChanged unless Claude's session files may be written now."""
    if _enabled and (found := state()) != "ok":
        raise FormatChanged(found)
