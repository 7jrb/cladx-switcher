# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Move ChatGPT chats and projects from one account to another.

ChatGPT for Windows keeps an account's chats and projects on this PC, in its CODEX_HOME:

    sessions\\YYYY\\MM\\DD\\rollout-<time>-<id>.jsonl   a chat, as it happened (the source of truth)
    state_5.sqlite        threads (the chat list), projects + project_roots (named folders)
    thread_history_1.sqlite   the chat's history in pages, read from the rollout (offsets into it)
    session_index.jsonl   the chat names the command line shows

A move copies those to the other account:
  - the source is only read (its window may stay open; Main, the user's own ChatGPT, is never written),
  - the target is written while its window is closed (ChatGPT reads its database when it starts),
  - the rollout is copied byte for byte, so the history rows keep pointing at the right places,
  - it adds: a project the target already has stays as it is, and so does a chat, unless the
    target's copy is only an older one. That one is brought up to date (the older copy is kept beside
    it, and the undo puts it back). A copy that went on in the target too is never touched,
  - a project's link to its project on chatgpt.com belongs to the source's sign-in and is left out,
  - the chat stays in the source too (nothing is ever deleted there), and the last moves can be undone.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sqlite3
import time
import uuid
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

import engine
import gpt_accounts as ga
from gpt_accounts import GptError

STATE_DB = "state_5.sqlite"
HISTORY_DB = "thread_history_1.sqlite"
INDEX_FILE = "session_index.jsonl"
_THREAD_TABLES = ("thread_dynamic_tools", "thread_attachments", "thread_read_receipts", "guardian_review_feedback")
_HISTORY_TABLES = ("thread_turns", "thread_items", "thread_history_projection_state", "thread_realtime_items")
_ONLINE_PREFIX = "codex.chatGptBacking"      # a project's link to its project on chatgpt.com (per sign-in)
GLOBAL_DB = ".codex-global-state.sqlite"       # the window's own settings: the sidebar's projects among them
SIDEBAR_KEY = "local-projects"                 # {id: {id, name, rootPaths, createdAt, updatedAt, chatGptBacking…}}
HISTORY_KEEP = 30


class TargetOpen(GptError):
    """The target account's ChatGPT is open: it has to be closed while its chats database is written."""

    def __init__(self, key: str):
        from i18n import tr

        self.key = key
        super().__init__(tr('نافذة {0} مفتوحة. أغلقها أولاً، ثم انقل.', ga.display_name(key)))


@dataclass
class GptProject:
    id: str
    name: str
    roots: list[str] = field(default_factory=list)
    chats: int = 0
    online: bool = False


@dataclass
class GptThread:
    id: str
    title: str
    cwd: str
    updated_at: float
    archived: bool
    source: str
    project_id: str = ""
    children: list[str] = field(default_factory=list)


@dataclass
class MoveResult:
    copied: list[str] = field(default_factory=list)
    already: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)   # the target had an older copy: now the newest
    went_on: list[str] = field(default_factory=list)   # went on in the target too: its copy stays as it is
    missing: list[str] = field(default_factory=list)
    projects: list[str] = field(default_factory=list)       # added to the target
    projects_known: list[str] = field(default_factory=list)  # the target had a project for the same folder
    sidebar: list[str] = field(default_factory=list)          # projects added to the target's sidebar
    record: dict | None = None


# --- reading ---------------------------------------------------------------------- #
def _ro(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    return con


def _rw(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(str(path), timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def _tables(con: sqlite3.Connection) -> set[str]:
    return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _cols(con: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in con.execute(f'PRAGMA table_info("{table}")')]


def _plain(path: str) -> str:
    """A path as Windows shows it: without the \\\\?\\ long-path prefix ChatGPT writes."""
    return path[4:] if path.startswith("\\\\?\\") else path


def _key(path: str) -> str:
    return ga._norm(path)


def _online(metadata: str) -> bool:
    return _ONLINE_PREFIX in (metadata or "")


def _clean_metadata(metadata: str) -> str:
    """The project's own settings without its link to the source sign-in's project on chatgpt.com."""
    try:
        data = json.loads(metadata or "{}")
    except ValueError:
        return "{}"
    if not isinstance(data, dict):
        return "{}"
    return json.dumps({k: v for k, v in data.items() if not str(k).startswith(_ONLINE_PREFIX)},
                      ensure_ascii=False, separators=(",", ":"))


def _listed(source: str, *, with_exec: bool) -> bool:
    """A chat ChatGPT lists: not a helper chat another one started, and (unless asked) not a
    `codex exec` run from a terminal."""
    if source.startswith("{"):
        return False
    return with_exec or source != "exec"


def _project_of(cwd: str, roots: dict[str, str]) -> str:
    """The project whose folder holds `cwd` (the deepest one), "" if none."""
    here = _key(cwd)
    best, best_len = "", -1
    for root, project_id in roots.items():
        if (here == root or here.startswith(root + os.sep)) and len(root) > best_len:
            best, best_len = project_id, len(root)
    return best


def _read_projects(con: sqlite3.Connection) -> tuple[dict[str, GptProject], dict[str, str]]:
    projects: dict[str, GptProject] = {}
    roots: dict[str, str] = {}
    if "projects" not in _tables(con):
        return projects, roots
    for row in con.execute("SELECT id, name, metadata FROM projects ORDER BY position"):
        projects[row["id"]] = GptProject(row["id"], row["name"] or "", online=_online(row["metadata"]))
    for row in con.execute("SELECT project_id, path FROM project_roots ORDER BY project_id, position"):
        project = projects.get(row["project_id"])
        if project is not None:
            project.roots.append(_plain(row["path"]))
            roots.setdefault(_key(row["path"]), project.id)
    return projects, roots


def _read_threads(con: sqlite3.Connection, roots: dict[str, str], *, archived: bool,
                  with_exec: bool) -> list[GptThread]:
    cols = set(_cols(con, "threads"))
    name = "COALESCE(NULLIF(name, ''), title)" if "name" in cols else "title"
    rows = con.execute(f"SELECT id, {name} AS shown, cwd, updated_at, archived, source FROM threads "
                       f"{'' if archived else 'WHERE archived = 0'} ORDER BY updated_at DESC")
    children: dict[str, list[str]] = {}
    if "thread_spawn_edges" in _tables(con):
        for edge in con.execute("SELECT parent_thread_id, child_thread_id FROM thread_spawn_edges"):
            children.setdefault(edge[0], []).append(edge[1])
    out = []
    for row in rows:
        if not _listed(row["source"] or "", with_exec=with_exec):
            continue
        out.append(GptThread(id=row["id"], title=" ".join((row["shown"] or "").split()), cwd=_plain(row["cwd"] or ""),
                             updated_at=float(row["updated_at"] or 0), archived=bool(row["archived"]),
                             source=row["source"] or "", project_id=_project_of(row["cwd"] or "", roots),
                             children=children.get(row["id"], [])))
    return out


def list_projects(key: str) -> list[GptProject]:
    db = ga.home_of(key) / STATE_DB
    if not db.is_file():
        return []
    with closing(_ro(db)) as con:
        projects, roots = _read_projects(con)
        for thread in _read_threads(con, roots, archived=False, with_exec=False):
            if thread.project_id in projects:
                projects[thread.project_id].chats += 1
    # ChatGPT can keep a second project for the same folder written in another case; the chats
    # count under the first, so the empty twin is left out
    owner = set(roots.values())
    return [p for p in projects.values() if p.id in owner or not p.roots]


def list_threads(key: str, *, archived: bool = False, with_exec: bool = False) -> list[GptThread]:
    """The chats ChatGPT lists for this account, newest first."""
    db = ga.home_of(key) / STATE_DB
    if not db.is_file():
        return []
    with closing(_ro(db)) as con:
        _projects, roots = _read_projects(con)
        return _read_threads(con, roots, archived=archived, with_exec=with_exec)


# --- writing ---------------------------------------------------------------------- #
def _rollout_file(raw: str) -> Path | None:
    """The chat's file. An archived chat's rollout is kept compressed (.jsonl.zst)."""
    path = Path(_plain(raw))
    for candidate in (path, path.with_name(path.name + ".zst")):
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def _target_file(source_file: Path, src_home: Path, dst_home: Path) -> Path:
    """The same place under the target: sessions\\2026\\12\\16\\rollout-….jsonl stays where it was."""
    src = os.path.normpath(_plain(str(source_file)))
    home = os.path.normpath(_plain(str(src_home)))
    if os.path.normcase(src).startswith(os.path.normcase(home) + os.sep):
        return dst_home / src[len(home) + 1:]
    return dst_home / "sessions" / source_file.name


def _ensure_history_db(src_home: Path, dst_home: Path) -> Path | None:
    """The target's history database. An account that has not had a chat yet has none: it is made
    the way ChatGPT makes it (the source's own tables and its list of applied steps), so the copied
    chats open on their pages at once."""
    target = dst_home / HISTORY_DB
    if target.is_file():
        return target
    source = src_home / HISTORY_DB
    if not source.is_file():
        return None
    with closing(_ro(source)) as src:
        schema = [r[0] for r in src.execute(
            "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' "
            "ORDER BY CASE type WHEN 'table' THEN 0 WHEN 'index' THEN 1 ELSE 2 END")]
        steps = [dict(r) for r in src.execute("SELECT * FROM _sqlx_migrations")] \
            if "_sqlx_migrations" in _tables(src) else []
    pending = target.with_name(target.name + ".new")
    pending.unlink(missing_ok=True)
    try:
        with closing(sqlite3.connect(str(pending))) as con:
            con.execute("PRAGMA journal_mode=WAL")
            for sql in schema:
                con.execute(sql)
            for step in steps:
                _insert(con, "_sqlx_migrations", step)
            con.commit()
        for side in ("-wal", "-shm"):
            Path(str(pending) + side).unlink(missing_ok=True)
        os.replace(pending, target)
    except BaseException:
        pending.unlink(missing_ok=True)
        raise
    return target


def _is_start_of(older: Path, newer: Path) -> bool:
    """Whether `newer` begins with everything `older` holds (a rollout only grows)."""
    if older.stat().st_size > newer.stat().st_size:
        return False
    with open(older, "rb") as a, open(newer, "rb") as b:
        while chunk := a.read(1 << 20):
            if b.read(len(chunk)) != chunk:
                return False
    return True


def _went_on_in(copy: Path, source: Path, moved_size: int) -> bool:
    """Whether the target's copy holds something the source's does not: work done in the target since
    the chat was moved. No, when it is still as long as the move left it (`moved_size`, the undo's own
    check), or when the source starts with all of it. A compressed rollout (.zst) that is neither
    cannot be compared here, so it counts as work done."""
    return copy.stat().st_size != moved_size and not _is_start_of(copy, source)


def _drop_thread(state: sqlite3.Connection, hist: sqlite3.Connection | None, tid: str) -> dict:
    """Delete a chat's rows and return them, as `_put_thread` puts them back."""
    out: dict = {"state": {}, "history": {}}
    places = [("state", state, table, "thread_id") for table in _THREAD_TABLES]
    places += [("state", state, "thread_spawn_edges", "child_thread_id"), ("state", state, "threads", "id")]
    if hist is not None:
        places += [("history", hist, table, "thread_id") for table in _HISTORY_TABLES]
    known = {"state": _tables(state), "history": _tables(hist) if hist is not None else set()}
    for part, con, table, column in places:
        if table in known[part]:
            out[part][table] = [dict(r) for r in con.execute(f'SELECT * FROM "{table}" WHERE {column} = ?', (tid,))]
    for part, con, table, column in places:
        if table in known[part]:
            con.execute(f'DELETE FROM "{table}" WHERE {column} = ?', (tid,))
    return out


def _put_thread(state: sqlite3.Connection, hist: sqlite3.Connection | None, rows: dict) -> None:
    for part, con in (("state", state), ("history", hist)):
        tables = rows.get(part) or {}
        for table in sorted(tables, key=lambda name: name != "threads"):      # the chat itself first
            if con is not None and table in _tables(con):
                cols = set(_cols(con, table))
                for row in tables[table]:
                    _insert(con, table, {k: v for k, v in row.items() if k in cols}, ignore=table != "threads")


def _save_rows(path: Path, rows: dict) -> None:
    text = json.dumps(rows, default=lambda blob: {"base64": base64.b64encode(blob).decode("ascii")})
    path.write_text(text, encoding="utf-8")


def _load_rows(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"),
                      object_hook=lambda d: base64.b64decode(d["base64"]) if set(d) == {"base64"} else d)


def _beside(file: Path) -> Path:
    """A free name beside a rollout for the older copy it is about to give way to."""
    now = int(time.time())
    while (path := file.with_name(f"{file.name}.before-{now}")).exists() \
            or path.with_name(path.name.replace(".before-", ".rows-")).exists():
        now += 1
    return path


def _db_path(raw: str, written: Path) -> str:
    """The path the target's database keeps, written the way ChatGPT wrote the source's."""
    text = str(written)
    if text.lower().endswith(".zst") and not raw.lower().endswith(".zst"):
        text = text[:-4]
    return ("\\\\?\\" + text) if raw.startswith("\\\\?\\") else text


def _insert(con: sqlite3.Connection, table: str, values: dict, *, ignore: bool = False) -> None:
    names = ", ".join(f'"{k}"' for k in values)
    marks = ", ".join("?" for _ in values)
    con.execute(f'INSERT {"OR IGNORE " if ignore else ""}INTO "{table}" ({names}) VALUES ({marks})',
                list(values.values()))


def _closure(chosen: set[str], children: dict[str, list[str]]) -> list[str]:
    """The chosen chats and every helper chat they started, parents first."""
    order, seen, todo = [], set(), sorted(chosen)
    while todo:
        tid = todo.pop(0)
        if tid in seen:
            continue
        seen.add(tid)
        order.append(tid)
        todo.extend(children.get(tid, []))
    return order


def _check_target(src: str, dst: str) -> tuple[Path, Path]:
    from i18n import tr

    if src == dst:
        raise GptError(tr('اختر حساباً آخر للنقل إليه.'))
    if dst == ga.MAIN_KEY:
        raise GptError(tr('الحساب الأساسي للقراءة فقط: انقل منه إلى حساب مضاف، لا إليه.'))
    if not ga.exists(src) or not ga.exists(dst):
        raise GptError(tr('الحساب غير موجود.'))
    src_home, dst_home = ga.home_of(src), ga.home_of(dst)
    if not (src_home / STATE_DB).is_file():
        raise GptError(tr('لا توجد محادثات في هذا الحساب بعد.'))
    ready = (dst_home / STATE_DB).is_file()
    if ready:
        with closing(_ro(dst_home / STATE_DB)) as con:
            ready = "threads" in _tables(con)
    if not ready:
        raise GptError(tr('افتح الحساب الهدف مرة وسجّل دخوله أولاً، ثم انقل إليه.'))
    if ga.running().get(dst):
        raise TargetOpen(dst)
    return src_home, dst_home


def move(src: str, dst: str, thread_ids=(), project_ids=()) -> MoveResult:
    """Copy the chosen chats, and every chat of the chosen projects, from `src` to `dst` (with the
    helper chats they started and the projects they belong to). See the module notes."""
    src_home, dst_home = _check_target(src, dst)
    result = MoveResult()

    # 1. read everything from the source first (its history rows, then its files: they only grow)
    with closing(_ro(src_home / STATE_DB)) as s:
        s_tables = _tables(s)
        projects, roots = _read_projects(s)
        project_rows = {r["id"]: dict(r) for r in s.execute("SELECT * FROM projects")} if "projects" in s_tables else {}
        children: dict[str, list[str]] = {}
        if "thread_spawn_edges" in s_tables:
            for edge in s.execute("SELECT parent_thread_id, child_thread_id FROM thread_spawn_edges"):
                children.setdefault(edge[0], []).append(edge[1])
        chosen = set(thread_ids)
        wanted_projects = {p for p in project_ids if p in projects}
        if wanted_projects:
            for t in _read_threads(s, roots, archived=False, with_exec=False):
                if t.project_id in wanted_projects:
                    chosen.add(t.id)
        order = _closure(chosen, children)
        rows: dict[str, dict] = {}
        for tid in order:
            row = s.execute("SELECT * FROM threads WHERE id = ?", (tid,)).fetchone()
            if row is not None:
                rows[tid] = dict(row)
        extra = {t: {table: [dict(r) for r in s.execute(f'SELECT * FROM "{table}" WHERE thread_id = ?', (t,))]
                     for table in _THREAD_TABLES if table in s_tables} for t in rows}
        edges = [dict(r) for r in s.execute("SELECT * FROM thread_spawn_edges")
                 if r["child_thread_id"] in rows] if "thread_spawn_edges" in s_tables else []
        root_rows = {pid: [dict(r) for r in s.execute(
            "SELECT * FROM project_roots WHERE project_id = ? ORDER BY position", (pid,))] for pid in projects}
    pages: dict[str, dict[str, list[dict]]] = {}
    if (src_home / HISTORY_DB).is_file():
        with closing(_ro(src_home / HISTORY_DB)) as h:
            h_tables = _tables(h)
            for tid in rows:
                pages[tid] = {table: [dict(r) for r in h.execute(f'SELECT * FROM "{table}" WHERE thread_id = ?', (tid,))]
                                for table in _HISTORY_TABLES if table in h_tables}
    for tid in rows:
        wanted_projects.add(_project_of(rows[tid].get("cwd") or "", roots))
    wanted_projects.discard("")

    # 2. write the target, all or nothing
    created: dict[str, Path] = {}
    replaced: dict[str, dict] = {}                  # an older copy in the target, kept beside its update
    moved_sizes: dict[str, int] = {}                # how long each chat was when it was last moved here
    for entry in reversed(history()):
        if entry.get("dst") == dst and not entry.get("undone"):
            moved_sizes.update(entry.get("sizes") or {})
    kept_with: set[str] = set()                     # the helper chats of a chat that stays as it is
    sizes: dict[str, int] = {}
    history_db = _ensure_history_db(src_home, dst_home) if pages else None
    state = _rw(dst_home / STATE_DB)
    hist = _rw(history_db) if history_db is not None else None
    try:
        state.execute("BEGIN IMMEDIATE")
        if hist is not None:
            hist.execute("BEGIN IMMEDIATE")
        d_tables = _tables(state)
        h_tables = _tables(hist) if hist is not None else set()
        project_map: dict[str, str | None] = {}
        if wanted_projects and {"projects", "project_roots"} <= d_tables:
            have = {_key(r["path"]): r["project_id"] for r in state.execute("SELECT project_id, path FROM project_roots")}
            have_ids = {r[0] for r in state.execute("SELECT id FROM projects")}
            p_cols = set(_cols(state, "projects"))
            r_cols = set(_cols(state, "project_roots"))
            position = state.execute("SELECT COALESCE(MAX(position), -1) FROM projects").fetchone()[0]
            for pid in sorted(wanted_projects, key=lambda p: list(projects).index(p)):
                known = next((have[_key(r)] for r in projects[pid].roots if _key(r) in have), None)
                if known is not None:
                    project_map[pid] = known
                    result.projects_known.append(known)
                    continue
                new_id = pid if pid not in have_ids else str(uuid.uuid4())
                values = {k: v for k, v in project_rows[pid].items() if k in p_cols}
                position += 1
                values.update(id=new_id, metadata=_clean_metadata(values.get("metadata", "{}")), position=position)
                if "updated_at_ms" in values:
                    values["updated_at_ms"] = int(time.time() * 1000)
                _insert(state, "projects", values)
                for root in root_rows.get(pid, []):
                    root_values = {k: v for k, v in root.items() if k in r_cols}
                    root_values["project_id"] = new_id
                    _insert(state, "project_roots", root_values)
                    have[_key(root["path"])] = new_id
                have_ids.add(new_id)
                project_map[pid] = new_id
                result.projects.append(new_id)

        t_cols = set(_cols(state, "threads"))
        present = {tid: r for tid in rows
                   if (r := state.execute("SELECT updated_at, rollout_path FROM threads WHERE id = ?", (tid,)).fetchone())}
        for tid in order:
            row = rows.get(tid)
            if row is None or tid in kept_with:
                continue
            if tid in present and float(row.get("updated_at") or 0) <= float(present[tid]["updated_at"] or 0):
                result.already.append(tid)
                continue
            # Everything that can keep this chat from being written is looked at before the target's own
            # copy is touched: a chat that turns out not to move leaves that copy where it is.
            source_file = _rollout_file(row.get("rollout_path") or "")
            if source_file is None:
                result.missing.append(tid)
                continue
            old_file = _rollout_file(present[tid]["rollout_path"] or "") if tid in present else None
            if old_file is not None and _went_on_in(old_file, source_file, int(moved_sizes.get(tid, -1))):
                result.went_on.append(tid)
                kept_with.update(t for t in _closure({tid}, children) if t not in chosen)
                continue
            target = _target_file(source_file, src_home, dst_home)
            if target.exists() and not (old_file is not None and target.samefile(old_file)) \
                    and target.stat().st_size != source_file.stat().st_size:
                result.missing.append(tid)                    # never overwrite a file the target has
                continue
            if tid in present:
                # The same chat went on in the source once it was copied: the copy here is only older,
                # so it is brought up to date (its own file and rows kept beside it for the undo)
                old_rows = _drop_thread(state, hist, tid)
                before = _beside(old_file or target)          # its file may be lost: then only rows are kept
                before.parent.mkdir(parents=True, exist_ok=True)
                kept = replaced[tid] = {"file": str(old_file or ""), "before": str(before) if old_file else "",
                                        "rows": str(before.with_name(before.name.replace(".before-", ".rows-")))}
                _save_rows(Path(kept["rows"]), old_rows)
                if old_file is not None:
                    old_file.replace(before)
                result.updated.append(tid)
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_file, target)
                created[tid] = target
            sizes[tid] = target.stat().st_size
            values = {k: v for k, v in row.items() if k in t_cols}
            values["rollout_path"] = _db_path(row.get("rollout_path") or "", target)
            if "project_id" in values:
                values["project_id"] = project_map.get(values["project_id"]) if values.get("project_id") else None
            # A pin belongs to the source's sidebar: ChatGPT lists a chat of the "Pinned" section (the
            # same id in every account) only from each account's own pin order, and never under its
            # project or Recents. Carried over, the chat would be in no list at all, so it arrives unpinned.
            for name, empty in (("thread_section_id", None), ("section_position", None),
                                ("section_entered_at_ms", None), ("is_pinned", 0)):
                if name in values:
                    values[name] = empty
            _insert(state, "threads", values)
            for table, table_rows in extra.get(tid, {}).items():
                if table in d_tables:
                    cols = set(_cols(state, table))
                    for r in table_rows:
                        _insert(state, table, {k: v for k, v in r.items() if k in cols}, ignore=True)
            if hist is not None:
                for table, table_rows in pages.get(tid, {}).items():
                    if table in h_tables:
                        cols = set(_cols(hist, table))
                        for r in table_rows:
                            _insert(hist, table, {k: v for k, v in r.items() if k in cols}, ignore=True)
            result.copied.append(tid)
        if "thread_spawn_edges" in d_tables:
            cols = set(_cols(state, "thread_spawn_edges"))
            done = set(result.copied)
            for edge in edges:
                if edge["child_thread_id"] in done:
                    _insert(state, "thread_spawn_edges", {k: v for k, v in edge.items() if k in cols}, ignore=True)
        state.execute("COMMIT")
        if hist is not None:
            hist.execute("COMMIT")
    except BaseException:
        for con in (state, hist):
            if con is not None and con.in_transaction:
                con.execute("ROLLBACK")
        for path in created.values():
            path.unlink(missing_ok=True)
        for kept in replaced.values():                        # the older copy goes back where it was
            if kept["before"] and Path(kept["before"]).exists():
                Path(kept["before"]).replace(kept["file"])
            Path(kept["rows"]).unlink(missing_ok=True)
        raise
    finally:
        state.close()
        if hist is not None:
            hist.close()

    names = _append_index(src_home, dst_home, result.copied)
    try:
        result.sidebar = _add_sidebar_projects(src_home, dst_home, [projects[p] for p in wanted_projects if p in projects])
    except (sqlite3.Error, OSError, ValueError):
        result.sidebar = []                 # the chats are there; only the project's place in the sidebar is not
    added = [t for t in result.copied if t not in result.updated]
    if added or replaced or result.projects or result.sidebar:
        result.record = _remember({"at": time.time(), "src": src, "dst": dst, "threads": added, "replaced": replaced,
                                   "projects": result.projects, "files": {t: str(p) for t, p in created.items()},
                                   "sizes": sizes, "index": names, "sidebar": result.sidebar})
    return result


def _sidebar(con: sqlite3.Connection) -> dict:
    row = con.execute("SELECT value FROM settings WHERE scope = 'global' AND key = ?", (SIDEBAR_KEY,)).fetchone()
    try:
        data = json.loads(row[0]) if row else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _add_sidebar_projects(src_home: Path, dst_home: Path, wanted: list[GptProject]) -> list[str]:
    """Put the moved projects in the target window's sidebar. ChatGPT lists its projects from its own
    settings (local-projects), not from the chats database, and files a chat under the project whose
    folder holds it. The source's entry for the same folder is copied (its id and name), without its
    link to a chatgpt.com project; a folder the target lists already is left as it is."""
    target = dst_home / GLOBAL_DB
    if not wanted or not target.is_file():
        return []
    source: dict = {}
    if (src_home / GLOBAL_DB).is_file():
        with closing(_ro(src_home / GLOBAL_DB)) as con:
            source = _sidebar(con)
    by_root = {_key(root): entry for entry in source.values() if isinstance(entry, dict)
               for root in entry.get("rootPaths") or []}
    con = _rw(target)
    added: list[str] = []
    try:
        con.execute("BEGIN IMMEDIATE")
        data = _sidebar(con)
        have = {_key(r) for e in data.values() if isinstance(e, dict) for r in e.get("rootPaths") or []}
        now = int(time.time() * 1000)
        for project in wanted:
            if not project.roots or any(_key(r) in have for r in project.roots):
                continue
            base = next((by_root[_key(r)] for r in project.roots if _key(r) in by_root), None) or {}
            entry = {k: v for k, v in base.items() if not str(k).startswith("chatGptBacking")}
            ident = entry.get("id") if entry.get("id") and entry["id"] not in data else str(uuid.uuid4())
            entry.update(id=ident, name=entry.get("name") or project.name,
                         rootPaths=entry.get("rootPaths") or list(project.roots), updatedAt=now)
            entry.setdefault("createdAt", now)
            data[ident] = entry
            added.append(ident)
            have |= {_key(r) for r in entry["rootPaths"]}
        if added:
            con.execute("INSERT OR REPLACE INTO settings (scope, key, value) VALUES ('global', ?, ?)",
                        (SIDEBAR_KEY, json.dumps(data, ensure_ascii=False, separators=(",", ":"))))
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()
    return added


def _drop_sidebar_projects(home: Path, ids: list[str]) -> None:
    target = home / GLOBAL_DB
    if not ids or not target.is_file():
        return
    con = _rw(target)
    try:
        con.execute("BEGIN IMMEDIATE")
        data = _sidebar(con)
        if any(i in data for i in ids):
            for i in ids:
                data.pop(i, None)
            con.execute("UPDATE settings SET value = ? WHERE scope = 'global' AND key = ?",
                        (json.dumps(data, ensure_ascii=False, separators=(",", ":")), SIDEBAR_KEY))
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def _append_index(src_home: Path, dst_home: Path, ids: list[str]) -> list[str]:
    """The chats' names for the command line (`codex resume`), added to the target's index."""
    if not ids:
        return []
    wanted, lines = set(ids), []
    try:
        with open(src_home / INDEX_FILE, encoding="utf-8") as f:
            for line in f:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict) and entry.get("id") in wanted:
                    lines.append(line.rstrip("\n"))
    except OSError:
        return []
    if not lines:
        return []
    target = dst_home / INDEX_FILE
    known = set()
    try:
        for line in target.read_text("utf-8").splitlines():
            try:
                known.add(json.loads(line).get("id"))
            except (ValueError, AttributeError):
                continue
    except OSError:
        pass
    fresh = [l for l in lines if json.loads(l).get("id") not in known]
    if fresh:
        with open(target, "a", encoding="utf-8", newline="\n") as f:
            if target.stat().st_size and not target.read_bytes().endswith(b"\n"):
                f.write("\n")
            f.write("\n".join(fresh) + "\n")
    return sorted({json.loads(l)["id"] for l in fresh})


# --- history and undo ------------------------------------------------------------- #
def _history_file() -> Path:
    return engine.RUNTIME_DIR / "gpt_moves.json"


def history() -> list[dict]:
    """The moves, newest first."""
    try:
        data = json.loads(_history_file().read_text("utf-8"))
    except (OSError, ValueError):
        return []
    return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []


def _remember(entry: dict) -> dict:
    entry["id"] = uuid.uuid4().hex[:12]
    with engine.file_lock(_history_file().with_suffix(".lock")):
        items = [entry, *history()][:HISTORY_KEEP]
        engine._write_atomic(_history_file(), json.dumps(items, ensure_ascii=False, indent=1).encode("utf-8"))
    return entry


def _mark_undone(entry_id: str, kept: list[str]) -> None:
    with engine.file_lock(_history_file().with_suffix(".lock")):
        items = history()
        for item in items:
            if item.get("id") == entry_id:
                item["undone"] = time.time()
                item["kept"] = kept
        engine._write_atomic(_history_file(), json.dumps(items, ensure_ascii=False, indent=1).encode("utf-8"))


def last_undoable() -> dict | None:
    return next((e for e in history() if not e.get("undone") and ga.exists(e.get("dst", ""))), None)


def undo(entry: dict) -> tuple[int, list[str]]:
    """Take a move back out of the target; an older copy the move brought up to date comes back as it
    was. A chat that went on there after the move (its file grew) is kept, so no work done since is
    lost. Returns (chats taken back, chats kept)."""
    dst = entry.get("dst", "")
    if not ga.exists(dst) or dst == ga.MAIN_KEY:
        raise GptError("unknown account")
    if ga.running().get(dst):
        raise TargetOpen(dst)
    home = ga.home_of(dst)
    files = entry.get("files") if isinstance(entry.get("files"), dict) else {}
    replaced = entry.get("replaced") if isinstance(entry.get("replaced"), dict) else {}
    removed, kept = [], []
    state = _rw(home / STATE_DB)
    hist = _rw(home / HISTORY_DB) if (home / HISTORY_DB).is_file() else None
    try:
        state.execute("BEGIN IMMEDIATE")
        if hist is not None:
            hist.execute("BEGIN IMMEDIATE")
        for tid in [*entry.get("threads", []), *replaced]:
            row = state.execute("SELECT rollout_path FROM threads WHERE id = ?", (tid,)).fetchone()
            if row is None:
                continue
            file = _rollout_file(row["rollout_path"])
            if file is not None and file.stat().st_size != int(entry.get("sizes", {}).get(tid, -1)):
                kept.append(tid)
                continue
            older = None
            if tid in replaced:
                try:
                    older = _load_rows(Path(replaced[tid]["rows"]))
                except (OSError, ValueError):
                    pass
                before = replaced[tid]["before"]
                if older is None or (before and not Path(before).is_file()):
                    kept.append(tid)                     # the older copy is not there any more: this one stays
                    continue
            _drop_thread(state, hist, tid)
            if older is not None:
                _put_thread(state, hist, older)
            removed.append(tid)
        for pid in entry.get("projects", []):
            in_use = "project_id" in _cols(state, "threads") and state.execute(
                "SELECT 1 FROM threads WHERE project_id = ? LIMIT 1", (pid,)).fetchone()
            if in_use:
                continue
            state.execute("DELETE FROM project_roots WHERE project_id = ?", (pid,))
            state.execute("DELETE FROM projects WHERE id = ?", (pid,))
        state.execute("COMMIT")
        if hist is not None:
            hist.execute("COMMIT")
    except BaseException:
        for con in (state, hist):
            if con is not None and con.in_transaction:
                con.execute("ROLLBACK")
        raise
    finally:
        state.close()
        if hist is not None:
            hist.close()
    gone = set(removed)
    for tid in gone:
        if files.get(tid):
            Path(files[tid]).unlink(missing_ok=True)
        if tid in replaced:
            if replaced[tid]["before"]:
                Path(replaced[tid]["before"]).replace(replaced[tid]["file"])
            Path(replaced[tid]["rows"]).unlink(missing_ok=True)
    _drop_index(home, gone & set(entry.get("index", [])))
    try:
        _drop_sidebar_projects(home, entry.get("sidebar") or [])
    except (sqlite3.Error, OSError, ValueError):
        pass
    _mark_undone(entry.get("id", ""), kept)
    return len(removed), kept


def _drop_index(home: Path, ids: set[str]) -> None:
    if not ids:
        return
    target = home / INDEX_FILE
    try:
        lines = target.read_text("utf-8").splitlines()
    except OSError:
        return
    keep = []
    for line in lines:
        try:
            if json.loads(line).get("id") in ids:
                continue
        except (ValueError, AttributeError):
            pass
        keep.append(line)
    engine._write_atomic(target, ("\n".join(keep) + ("\n" if keep else "")).encode("utf-8"))
