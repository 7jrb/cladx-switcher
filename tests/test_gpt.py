# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""ChatGPT accounts: each in its own window, their usage read under the app's own name, and chats
and projects moved between them (add-only, the main ChatGPT only read, the last move undone)."""
from __future__ import annotations

import base64
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import engine  # noqa: E402
import gpt_accounts as ga  # noqa: E402
import gpt_move as gm  # noqa: E402
import usage  # noqa: E402

REAL_RUNNING = ga.running
STATE_SQL = """
CREATE TABLE _sqlx_migrations (version BIGINT PRIMARY KEY, description TEXT NOT NULL);
CREATE TABLE threads (id TEXT PRIMARY KEY, rollout_path TEXT NOT NULL, created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL, source TEXT NOT NULL, cwd TEXT NOT NULL, title TEXT NOT NULL,
  archived INTEGER NOT NULL DEFAULT 0, name TEXT, is_pinned INTEGER NOT NULL DEFAULT 0,
  thread_section_id TEXT REFERENCES thread_sections(id) ON DELETE SET NULL, section_position INTEGER,
  project_id TEXT REFERENCES projects(id) ON DELETE SET NULL, creator_account_id TEXT);
CREATE TABLE thread_sections (id TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE thread_spawn_edges (parent_thread_id TEXT NOT NULL, child_thread_id TEXT NOT NULL PRIMARY KEY,
  status TEXT NOT NULL);
CREATE TABLE thread_dynamic_tools (thread_id TEXT NOT NULL, position INTEGER NOT NULL, name TEXT NOT NULL,
  PRIMARY KEY(thread_id, position), FOREIGN KEY(thread_id) REFERENCES threads(id) ON DELETE CASCADE);
CREATE TABLE projects (id TEXT PRIMARY KEY, name TEXT NOT NULL, metadata TEXT NOT NULL DEFAULT '{}',
  position INTEGER NOT NULL, created_at_ms INTEGER NOT NULL, updated_at_ms INTEGER NOT NULL);
CREATE TABLE project_roots (project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  position INTEGER NOT NULL, path TEXT NOT NULL, PRIMARY KEY (project_id, position));
"""
HISTORY_SQL = """
CREATE TABLE _sqlx_migrations (version BIGINT PRIMARY KEY, description TEXT NOT NULL);
CREATE TABLE thread_turns (thread_id TEXT NOT NULL, turn_id TEXT NOT NULL, rollout_ordinal INTEGER NOT NULL,
  PRIMARY KEY (thread_id, turn_id));
CREATE TABLE thread_history_projection_state (thread_id TEXT PRIMARY KEY, next_rollout_byte_offset INTEGER NOT NULL);
"""


def _auth(email: str, account: str, user: str, plan: str = "plus") -> str:
    claims = {"email": email, "https://api.openai.com/auth": {"chatgpt_plan_type": plan,
                                                             "chatgpt_account_id": account, "chatgpt_user_id": user}}
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return json.dumps({"tokens": {"id_token": f"x.{body}.y", "access_token": "a", "refresh_token": "r",
                                  "account_id": account}})


class GptBase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "CodexProfiles"
        self.main = self.tmp / "home" / ".codex"
        self.main.mkdir(parents=True)
        self.root.mkdir()
        self.open: dict[str, list[int]] = {}
        for p in (mock.patch.object(ga, "profiles_root", return_value=self.root),
                  mock.patch.object(ga, "main_home", return_value=self.main),
                  mock.patch.object(ga, "running", side_effect=lambda: dict(self.open)),
                  mock.patch.object(engine, "RUNTIME_DIR", self.tmp / "data")):
            p.start()
            self.addCleanup(p.stop)
        (self.tmp / "data").mkdir()

    def make_home(self, home: Path, *, history: bool = True) -> None:
        home.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(home / gm.STATE_DB)) as con:
            con.executescript(STATE_SQL)
            con.execute("INSERT INTO _sqlx_migrations VALUES (1, 'init')")
            con.commit()
        if history:
            with closing(sqlite3.connect(home / gm.HISTORY_DB)) as con:
                con.executescript(HISTORY_SQL)
                con.execute("INSERT INTO _sqlx_migrations VALUES (1, 'init')")
                con.commit()

    def add_thread(self, home: Path, tid: str, cwd: str, *, source: str = "vscode", body: str = "hello\n",
                   updated: int = 1000, title: str = "", section: str | None = None) -> Path:
        rollout = home / "sessions" / "2026" / "12" / "16" / f"rollout-2026-12-16T00-00-00-{tid}.jsonl"
        rollout.parent.mkdir(parents=True, exist_ok=True)
        rollout.write_text(body, encoding="utf-8")
        with closing(sqlite3.connect(home / gm.STATE_DB)) as con:
            con.execute("INSERT INTO threads (id, rollout_path, created_at, updated_at, source, cwd, title, "
                        "thread_section_id, creator_account_id) VALUES (?,?,?,?,?,?,?,?,?)",
                        (tid, "\\\\?\\" + str(rollout), updated, updated, source, "\\\\?\\" + cwd,
                         title or f"chat {tid}", section, "acct-src"))
            con.execute("INSERT INTO thread_dynamic_tools VALUES (?, 0, 'tool')", (tid,))
            con.commit()
        if (home / gm.HISTORY_DB).is_file():
            with closing(sqlite3.connect(home / gm.HISTORY_DB)) as con:
                con.execute("INSERT INTO thread_turns VALUES (?, 't1', 0)", (tid,))
                con.execute("INSERT INTO thread_history_projection_state VALUES (?, ?)", (tid, len(body)))
                con.commit()
        with open(home / gm.INDEX_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps({"id": tid, "thread_name": f"chat {tid}", "updated_at": "x"}) + "\n")
        return rollout

    def add_project(self, home: Path, pid: str, name: str, root: str, *, online: bool = False) -> None:
        meta = {"codex.chatGptBacking": "{\"projectId\":\"g-p-1\"}", "codex.other": "keep"} if online else {}
        with closing(sqlite3.connect(home / gm.STATE_DB)) as con:
            con.execute("INSERT INTO projects VALUES (?,?,?,?,?,?)", (pid, name, json.dumps(meta), 0, 1, 1))
            con.execute("INSERT INTO project_roots VALUES (?, 0, ?)", (pid, root))
            con.commit()

    def rows(self, home: Path, sql: str, db: str = gm.STATE_DB) -> list:
        with closing(sqlite3.connect(home / db)) as con:
            return con.execute(sql).fetchall()


class AccountTests(GptBase):
    def test_identity_reads_the_sign_in_without_printing_it(self):
        home = self.root / "Work" / ".codex"
        home.mkdir(parents=True)
        self.assertFalse(ga.identity(home)["signed_in"])
        (home / "auth.json").write_text(_auth("a@b.c", "acct-1", "user-1", "team"), encoding="utf-8")
        who = ga.identity(home)
        self.assertTrue(who["signed_in"])
        self.assertEqual((who["plan"], who["account_id"], who["user_id"]), ("team", "acct-1", "user-1"))
        self.assertNotIn("a@b.c", repr(ga.GptAccount("Work", "Work", home, False, True, email="a@b.c")))

    def test_create_lists_and_refuses_a_second_account_of_the_same_name(self):
        ga.create_account("Work")
        self.assertTrue((self.root / "Work" / ".codex").is_dir())
        self.assertTrue((self.root / "Work" / "electron").is_dir())
        self.assertEqual(ga.account_keys(), ["Work"])
        with self.assertRaises(ga.GptError):
            ga.create_account("work")
        with self.assertRaises(ga.GptError):
            ga.create_account("a/b")

    def test_duplicate_sign_in_is_noticed(self):
        for key in ("A", "B"):
            (self.root / key / ".codex").mkdir(parents=True)
            (self.root / key / ".codex" / "auth.json").write_text(_auth("x@y.z", "acct", "u"), encoding="utf-8")
        self.assertEqual(ga.duplicate_of("A"), "B")
        self.main.joinpath("auth.json").write_text(_auth("x@y.z", "acct", "u"), encoding="utf-8")
        (self.root / "B" / ".codex" / "auth.json").unlink()
        self.assertIsNone(ga.duplicate_of("A"))                 # the same login as Main is fine

    def test_main_is_never_deleted_and_an_open_window_blocks_a_delete(self):
        with self.assertRaises(ga.GptError):
            ga.delete_account(ga.MAIN_KEY)
        ga.create_account("Work")
        self.open["Work"] = [1]
        with self.assertRaises(ga.GptError):
            ga.delete_account("Work")
        self.assertTrue((self.root / "Work").is_dir())

    def test_window_of_each_account_is_told_from_main(self):
        ga.create_account("Work")
        rows = [
            (engine.CODEX, 10, r"C:\Program Files\WindowsApps\OpenAI.Codex_1_x64__p\app\ChatGPT.exe",
             '"ChatGPT.exe" --codex-update-attempt=1'),
            (engine.CODEX, 11, r"C:\Program Files\WindowsApps\OpenAI.Codex_1_x64__p\app\ChatGPT.exe",
             f'"ChatGPT.exe" --user-data-dir={self.root / "work" / "electron"}'),
            (engine.CODEX, 12, r"C:\Program Files\WindowsApps\OpenAI.Codex_1_x64__p\app\ChatGPT.exe",
             f'"ChatGPT.exe" --type=renderer --user-data-dir="{self.root / "Work" / "electron"}"'),
            (engine.CODEX, 13, r"C:\Program Files\WindowsApps\OpenAI.Codex_1_x64__p\app\ChatGPT.exe",
             '"ChatGPT.exe" --user-data-dir=C:\\elsewhere\\electron'),
        ]
        mock.patch.stopall()                                   # the real scan, on these rows
        with mock.patch.object(ga, "profiles_root", return_value=self.root), \
                mock.patch.object(engine, "_processes", return_value=rows):
            self.assertEqual(ga.running(), {ga.MAIN_KEY: [10], "Work": [11]})

    def test_a_window_chatgpt_hid_comes_back_through_its_tray_icon(self):
        import studio_core

        shown: list[int] = []
        sent: list[tuple] = []

        def send(hwnd, msg, wparam, lparam, timeout):
            sent.append((hwnd, wparam, lparam))
            if wparam == 3 and lparam == 0x0202:               # the icon's own id: ChatGPT shows its window
                shown.append(50)

        with mock.patch.object(studio_core, "_windows_of_pids", return_value=[40, 50]),                 mock.patch.object(ga, "_class_of", side_effect=lambda h: {40: "OwlElectron_NotifyIconHostWindow"}.get(h, "")),                 mock.patch.object(ga, "_main_windows", side_effect=lambda pids, shown_=None, **kw: list(shown) if kw.get("shown") else [50]),                 mock.patch.object(studio_core, "_send_message", side_effect=send),                 mock.patch.object(studio_core, "focus_hwnd", return_value=True) as focus,                 mock.patch.object(ga, "TRAY_WAIT", 0.01):
            ga._tray_icon.clear()
            self.assertTrue(ga.focus_account("Work", [1]))
            focus.assert_called_once_with(50)
            self.assertEqual({w for _h, w, _l in sent}, {1, 2, 3})   # ids tried in turn until it showed
            shown.clear()
            sent.clear()
            self.assertTrue(ga.focus_account("Work", [1]))
            self.assertEqual(sent[0][1], 3)                          # the next time, its id first

    def test_launch_runs_in_the_accounts_own_folders_and_drops_another_sessions_codex(self):
        with mock.patch.dict(os.environ, {"CODEX_HOME": "C:\\other", "CODEX_THREAD_ID": "t"}):
            env = ga.launch_env("Work")
            main_env = ga.launch_env(ga.MAIN_KEY)
        self.assertEqual(env["CODEX_HOME"], str(self.root / "Work" / ".codex"))
        self.assertEqual(env["CODEX_ELECTRON_USER_DATA_PATH"], str(self.root / "Work" / "electron"))
        self.assertNotIn("CODEX_THREAD_ID", env)
        self.assertFalse([k for k in main_env if k.upper().startswith("CODEX_")])
        exe = Path("C:/x/ChatGPT.exe")
        self.assertEqual(ga.launch_args("Work", exe), [str(exe), f"--user-data-dir={self.root / 'Work' / 'electron'}"])
        self.assertEqual(ga.launch_args(ga.MAIN_KEY, exe, "abc"), [str(exe), "codex://threads/abc"])

    def test_windows_are_titled_only_once_there_is_an_added_account_and_get_chatgpts_title_back(self):
        import window_titles

        self.assertEqual(ga.title_labels(), {})                 # one ChatGPT: its own title stays
        ga.create_account("Work")
        labels = ga.title_labels()
        self.assertEqual(sorted(labels), sorted([ga.MAIN_KEY, "Work"]))
        self.assertTrue(labels["Work"][0].endswith("Work"))
        with mock.patch.object(window_titles, "title_of", return_value=labels["Work"][0]):
            before, titled = window_titles.rename({"Work": [7]}, {"Work": labels["Work"][0]}, {},
                                                  default_title="ChatGPT", is_app_window=lambda h: True)
        self.assertEqual((before, titled), ({7: "ChatGPT"}, {7}))   # cut short last time: back to "ChatGPT"

    def _signed_in_with_settings(self, key: str, rows: list[tuple] = ()) -> Path:
        home = (self.root / key / ".codex") if key != ga.MAIN_KEY else self.main
        home.mkdir(parents=True, exist_ok=True)
        (home / "auth.json").write_text(_auth("a@b.c", "acct-1", "user-1"), encoding="utf-8")
        with closing(sqlite3.connect(home / ga.GLOBAL_STATE)) as con:
            con.execute("CREATE TABLE settings (scope TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, "
                        "PRIMARY KEY (scope, key)) WITHOUT ROWID")
            con.executemany("INSERT INTO settings VALUES (?, ?, ?)", rows)
            con.commit()
        return home

    def _mode(self, home: Path):
        with closing(sqlite3.connect(home / ga.GLOBAL_STATE)) as con:
            row = con.execute("SELECT value FROM settings WHERE scope = ? AND key = 'agent-mode-by-host-id'",
                              (ga.owner_scope(home),)).fetchone()
        return json.loads(row[0]) if row else None

    def test_owner_scope_is_named_the_way_chatgpt_names_it(self):
        import hashlib

        home = self._signed_in_with_settings("Work")
        want = hashlib.sha256(b'["user-1","acct-1"]').hexdigest()
        self.assertEqual(ga.owner_scope(home), "electron-owner-atoms:" + want)

    def test_full_access_is_set_only_when_asked_and_never_over_a_mode_picked_in_the_window(self):
        import studio_core

        prefs: dict = {}
        with mock.patch.object(studio_core, "get_studio_pref", side_effect=lambda k, d=None: prefs.get(k, d)),                 mock.patch.object(studio_core, "set_studio_pref", side_effect=prefs.__setitem__):
            work = self._signed_in_with_settings("Work")
            self.assertFalse(ga.apply_default_mode("Work"))              # off until the owner turns it on
            self.assertIsNone(self._mode(work))
            ga.set_full_access_default(True)                             # closed accounts get it at once
            self.assertEqual(self._mode(work), {"local": "full-access"})
            dev = self._signed_in_with_settings("Dev")
            with closing(sqlite3.connect(dev / ga.GLOBAL_STATE)) as con:
                con.execute("INSERT INTO settings VALUES (?, 'agent-mode-by-host-id', '{\"local\":\"auto\"}')",
                            (ga.owner_scope(dev),))
                con.commit()
            self.assertFalse(ga.apply_default_mode("Dev"))               # its own choice stays
            self.assertEqual(self._mode(dev), {"local": "auto"})
            main = self._signed_in_with_settings(ga.MAIN_KEY)
            self.assertFalse(ga.apply_default_mode(ga.MAIN_KEY))         # the main ChatGPT is never written
            self.assertIsNone(self._mode(main))

    def test_usage_is_read_sparingly_and_keeps_its_last_numbers_on_an_error(self):
        home = self.root / "Work" / ".codex"
        home.mkdir(parents=True)
        (home / "auth.json").write_text(_auth("a@b.c", "acct", "u"), encoding="utf-8")
        ok = usage.ProfileUsage(name="Work", ok=True, rows=[("5h", 20.0, "2030-01-01T00:00:00+00:00")])
        with mock.patch.object(usage, "_fetch_codex", return_value=ok) as fetch:
            first = ga.fetch_usage("Work")
            ga.fetch_usage("Work")
            self.assertEqual(fetch.call_count, 1)              # the second read reuses the first
        self.assertEqual(ga.left_pct(first), 80.0)
        bad = usage.ProfileUsage(name="Work", ok=False, error="HTTP 500", temporary_error=True)
        with mock.patch.object(usage, "_fetch_codex", return_value=bad), \
                mock.patch.object(time, "time", return_value=time.time() + 3600):
            after = ga.fetch_usage("Work")
        self.assertEqual(after["rows"], first["rows"])
        self.assertEqual(after["error"], "HTTP 500")
        saved = json.loads((self.tmp / "data" / "gpt_usage.json").read_text("utf-8"))
        self.assertNotIn("a@b.c", json.dumps(saved))

    def test_the_usage_request_names_the_app_not_a_browser(self):
        seen = {}

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b"{}"

        def opener(req, timeout=0):
            seen.update(req.header_items())
            seen.update(req.unredirected_hdrs)
            return Resp()

        with mock.patch("urllib.request.urlopen", side_effect=opener):
            usage._codex_get(usage._CODEX_USAGE_URL, "tok", "acct")
        agent = next(v for k, v in seen.items() if k.lower() == "user-agent")
        self.assertTrue(agent.startswith("CladxSwitcher/"), agent)
        self.assertNotIn("Mozilla", agent)


class MoveTests(GptBase):
    def setUp(self) -> None:
        super().setUp()
        self.src = self.root / "Work" / ".codex"
        self.dst = self.root / "Dev" / ".codex"
        (self.root / "Work" / "electron").mkdir(parents=True)
        (self.root / "Dev" / "electron").mkdir(parents=True)
        self.make_home(self.src)
        self.make_home(self.dst)
        self.proj = str(self.tmp / "code" / "site")
        self.add_project(self.src, "p1", "Site", self.proj, online=True)
        self.add_thread(self.src, "t1", self.proj, body="one\n")
        self.add_thread(self.src, "t2", str(self.tmp / "code" / "other"), body="two\n")
        self.add_thread(self.src, "kid", self.proj, source='{"subagent":{}}', body="kid\n")
        self.add_thread(self.src, "ex", self.proj, source="exec")
        with closing(sqlite3.connect(self.src / gm.STATE_DB)) as con:
            con.execute("INSERT INTO thread_spawn_edges VALUES ('t1', 'kid', 'done')")
            con.commit()

    def test_lists_what_chatgpt_lists(self):
        ids = [t.id for t in gm.list_threads("Work")]
        self.assertEqual(sorted(ids), ["t1", "t2"])              # no helper chats, no `codex exec` runs
        t1 = next(t for t in gm.list_threads("Work") if t.id == "t1")
        self.assertEqual((t1.project_id, t1.children), ("p1", ["kid"]))
        self.assertEqual([(p.name, p.chats, p.online) for p in gm.list_projects("Work")], [("Site", 1, True)])

    def test_a_project_moves_with_its_chats_helpers_and_history_and_without_its_online_link(self):
        res = gm.move("Work", "Dev", [], ["p1"])
        self.assertEqual(sorted(res.copied), ["kid", "t1"])
        self.assertEqual(res.projects, ["p1"])
        meta = json.loads(self.rows(self.dst, "SELECT metadata FROM projects")[0][0])
        self.assertEqual(meta, {"codex.other": "keep"})
        path = self.rows(self.dst, "SELECT rollout_path FROM threads WHERE id='t1'")[0][0]
        self.assertTrue(path.startswith("\\\\?\\" + str(self.dst)), path)
        self.assertEqual(Path(path[4:]).read_text("utf-8"), "one\n")
        self.assertEqual(self.rows(self.dst, "SELECT * FROM thread_spawn_edges"), [("t1", "kid", "done")])
        self.assertEqual(len(self.rows(self.dst, "SELECT * FROM thread_dynamic_tools")), 2)
        self.assertEqual(sorted(r[0] for r in self.rows(self.dst, "SELECT thread_id FROM thread_turns", gm.HISTORY_DB)),
                         ["kid", "t1"])
        index = (self.dst / gm.INDEX_FILE).read_text("utf-8")
        self.assertIn('"t1"', index)
        self.assertNotIn('"t2"', index)

    def test_a_pinned_chat_arrives_unpinned_so_the_target_lists_it(self):
        for home in (self.src, self.dst):
            with closing(sqlite3.connect(home / gm.STATE_DB)) as con:
                con.execute("INSERT INTO thread_sections VALUES ('pinned', 'Pinned')")   # one id in every account
                con.commit()
        with closing(sqlite3.connect(self.src / gm.STATE_DB)) as con:
            con.execute("UPDATE threads SET thread_section_id='pinned', section_position=5, is_pinned=1 WHERE id='t1'")
            con.commit()
        gm.move("Work", "Dev", ["t1"])
        self.assertEqual(self.rows(self.dst, "SELECT DISTINCT thread_section_id, section_position, is_pinned FROM threads"),
                         [(None, None, 0)])                         # the chat and the helper it started
        self.assertEqual(self.rows(self.src, "SELECT thread_section_id FROM threads WHERE id='t1'"), [("pinned",)])

    def test_moving_again_adds_nothing_and_a_known_folder_keeps_the_targets_project(self):
        self.add_project(self.dst, "mine", "My site", self.proj.upper())
        first = gm.move("Work", "Dev", ["t1"])
        self.assertEqual(first.projects, [])
        self.assertEqual(first.projects_known, ["mine"])
        again = gm.move("Work", "Dev", ["t1", "t2"])
        self.assertEqual(again.copied, ["t2"])
        self.assertIn("t1", again.already)
        self.assertEqual(len(self.rows(self.dst, "SELECT id FROM projects")), 1)

    def test_a_chat_that_went_on_in_the_source_replaces_the_older_copy_in_the_target(self):
        gm.move("Work", "Dev", ["t2"])
        old = Path(self.rows(self.dst, "SELECT rollout_path FROM threads WHERE id='t2'")[0][0][4:])
        src = Path(self.rows(self.src, "SELECT rollout_path FROM threads WHERE id='t2'")[0][0][4:])
        with open(src, "a", encoding="utf-8") as f:
            f.write("went on\n")
        with closing(sqlite3.connect(self.src / gm.STATE_DB)) as con:
            con.execute("UPDATE threads SET updated_at = 5000 WHERE id='t2'")
            con.commit()
        res = gm.move("Work", "Dev", ["t2"])
        self.assertEqual((res.updated, res.already), (["t2"], []))
        self.assertEqual(old.read_text("utf-8"), "two\nwent on\n")
        self.assertEqual(self.rows(self.dst, "SELECT updated_at FROM threads WHERE id='t2'"), [(5000,)])
        self.assertEqual([b.read_text("utf-8") for b in old.parent.glob(old.name + ".before-*")], ["two\n"])
        self.assertEqual(gm.move("Work", "Dev", ["t2"]).already, ["t2"])     # now the same: nothing to do

    def _went_on(self, home: Path, tid: str, text: str, updated: int) -> Path:
        """Work done in one account's copy of a chat, as ChatGPT writes it: rollout, row and history."""
        rollout = Path(self.rows(home, f"SELECT rollout_path FROM threads WHERE id='{tid}'")[0][0][4:])
        with open(rollout, "a", encoding="utf-8") as f:
            f.write(text)
        with closing(sqlite3.connect(home / gm.STATE_DB)) as con:
            con.execute("UPDATE threads SET updated_at = ? WHERE id = ?", (updated, tid))
            con.commit()
        with closing(sqlite3.connect(home / gm.HISTORY_DB)) as con:
            con.execute("INSERT INTO thread_turns VALUES (?, ?, 1)", (tid, f"turn-{updated}"))
            con.execute("UPDATE thread_history_projection_state SET next_rollout_byte_offset = ? WHERE thread_id = ?",
                        (rollout.stat().st_size, tid))
            con.commit()
        return rollout

    def _everything(self, home: Path) -> tuple:
        """What a target holds: its files under sessions, and every row of both databases."""
        files = {str(p.relative_to(home)): p.read_bytes() for p in (home / "sessions").rglob("*") if p.is_file()}
        tables = {(db, t): sorted(map(repr, self.rows(home, f'SELECT * FROM "{t}"', db)))
                  for db, names in ((gm.STATE_DB, ("threads", "thread_dynamic_tools", "thread_spawn_edges")),
                                    (gm.HISTORY_DB, ("thread_turns", "thread_history_projection_state"))) for t in names}
        return files, tables

    def test_work_done_in_the_targets_copy_is_never_replaced(self):
        gm.move("Work", "Dev", ["t1", "t2"])
        self._went_on(self.dst, "t1", "an hour in Dev\n", 4000)
        self._went_on(self.dst, "t2", "an hour in Dev\n", 4000)
        self._went_on(self.src, "t1", "a longer line in Work\n", 5000)
        self._went_on(self.src, "kid", "its helper went on\n", 5000)
        self._went_on(self.src, "t2", "ok\n", 5000)                  # shorter than what was done in Dev
        before = self._everything(self.dst)
        res = gm.move("Work", "Dev", ["t1", "t2"])
        self.assertEqual((sorted(res.went_on), res.copied, res.updated, res.missing), (["t1", "t2"], [], [], []))
        self.assertEqual(self._everything(self.dst), before)
        self.assertIsNone(res.record)

    def test_a_compressed_copy_that_grew_counts_as_work_done(self):
        gm.move("Work", "Dev", ["t2"])
        rollout = self._went_on(self.dst, "t2", "archived there\n", 4000)
        rollout.rename(rollout.with_name(rollout.name + ".zst"))
        self._went_on(self.src, "t2", "went on\n", 5000)
        before = self._everything(self.dst)
        self.assertEqual(gm.move("Work", "Dev", ["t2"]).went_on, ["t2"])
        self.assertEqual(self._everything(self.dst), before)

    def test_a_copy_that_did_not_go_on_is_updated_even_when_the_source_was_rewritten(self):
        gm.move("Work", "Dev", ["t2"])                                # e.g. a message edited in the source
        src = self._went_on(self.src, "t2", "", 5000)
        src.write_text("another start\n", encoding="utf-8")
        self.assertEqual(gm.move("Work", "Dev", ["t2"]).updated, ["t2"])

    def test_a_source_without_its_file_never_takes_the_targets_copy_away(self):
        gm.move("Work", "Dev", ["t2"])
        self._went_on(self.src, "t2", "went on\n", 5000).unlink()
        before = self._everything(self.dst)
        res = gm.move("Work", "Dev", ["t2"])
        self.assertEqual((res.missing, res.copied, res.updated), (["t2"], [], []))
        self.assertEqual(self._everything(self.dst), before)

    def test_a_file_in_the_way_never_takes_the_targets_copy_away(self):
        gm.move("Work", "Dev", ["t2"])
        plain = self._went_on(self.dst, "t2", "", 1000)
        elsewhere = self.dst / "archived_sessions" / plain.name       # its row points here, and a stray
        elsewhere.parent.mkdir()                                      # file has the name the move would use
        plain.replace(elsewhere)
        plain.write_text("something else\n", encoding="utf-8")
        with closing(sqlite3.connect(self.dst / gm.STATE_DB)) as con:
            con.execute("UPDATE threads SET rollout_path = ? WHERE id = 't2'", ("\\\\?\\" + str(elsewhere),))
            con.commit()
        self._went_on(self.src, "t2", "went on\n", 5000)
        before = self._everything(self.dst)
        self.assertEqual(gm.move("Work", "Dev", ["t2"]).missing, ["t2"])
        self.assertEqual(self._everything(self.dst), before)
        self.assertEqual(elsewhere.read_text("utf-8"), "two\n")

    def test_undo_puts_the_older_copy_back(self):
        gm.move("Work", "Dev", ["t1", "t2"])
        with closing(sqlite3.connect(self.dst / gm.STATE_DB)) as con:
            con.execute("UPDATE threads SET title = 'named in Dev', name = X'00FF' WHERE id = 't2'")
            con.commit()
        before = self._everything(self.dst)
        for tid in ("t1", "t2"):
            self._went_on(self.src, tid, "went on\n", 5000)
        res = gm.move("Work", "Dev", ["t1", "t2"])
        self.assertEqual(sorted(res.updated), ["t1", "t2"])
        self.assertNotEqual(self._everything(self.dst), before)
        self.assertEqual(gm.undo(gm.last_undoable()), (2, []))
        self.assertEqual(self._everything(self.dst), before)
        self.assertEqual(gm.undo(gm.last_undoable()), (3, []))        # and the first move after it, as ever
        self.assertEqual(self.rows(self.dst, "SELECT id FROM threads"), [])

    def test_a_copy_whose_file_is_lost_comes_back_with_the_undo_too(self):
        gm.move("Work", "Dev", ["t2"])
        self._went_on(self.dst, "t2", "in Dev\n", 4000).unlink()
        self._went_on(self.src, "t2", "went on\n", 5000)
        before = self._everything(self.dst)
        with mock.patch.object(gm, "_insert", side_effect=sqlite3.IntegrityError("boom")):
            with self.assertRaises(sqlite3.IntegrityError):
                gm.move("Work", "Dev", ["t2"])
        self.assertEqual(self._everything(self.dst), before)
        self.assertEqual(gm.move("Work", "Dev", ["t2"]).updated, ["t2"])
        self.assertEqual(gm.undo(gm.last_undoable()), (1, []))
        self.assertEqual(self._everything(self.dst), before)

    def test_undo_keeps_an_updated_copy_that_went_on(self):
        gm.move("Work", "Dev", ["t2"])
        self._went_on(self.src, "t2", "went on\n", 5000)
        gm.move("Work", "Dev", ["t2"])
        rollout = self._went_on(self.dst, "t2", "and on in Dev\n", 6000)
        self.assertEqual(gm.undo(gm.last_undoable()), (0, ["t2"]))
        self.assertEqual(rollout.read_text("utf-8"), "two\nwent on\nand on in Dev\n")

    def test_a_failed_update_leaves_the_older_copy_as_it_was(self):
        gm.move("Work", "Dev", ["t2"])
        self._went_on(self.src, "t2", "went on\n", 5000)
        before = self._everything(self.dst)
        with mock.patch.object(gm, "_insert", side_effect=sqlite3.IntegrityError("boom")):
            with self.assertRaises(sqlite3.IntegrityError):
                gm.move("Work", "Dev", ["t2"])
        self.assertEqual(self._everything(self.dst), before)

    def test_the_result_says_which_chats_stayed_as_they_are(self):
        import gpt_dialog
        import i18n

        win = mock.MagicMock()
        win._pending = ("Work", "Dev", True)
        with mock.patch.object(gpt_dialog, "_ui") as ui, mock.patch.object(i18n, "_lang", "en"):
            gpt_dialog.GptMoveDialog._on_moved(win, gm.MoveResult(went_on=["t1", "t2"]))
        self.assertIn(i18n.EN["بقيت لأنك أكملت فيها بعد النقل: {0}"].format(2), ui.return_value.notify.call_args.args[2])

    def test_the_source_is_never_written(self):
        before = {p.name: p.read_bytes() for p in self.src.rglob("*") if p.is_file()}
        gm.move("Work", "Dev", ["t1", "t2"], ["p1"])
        after = {p.name: p.read_bytes() for p in self.src.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_main_is_only_a_source_and_an_open_target_is_refused(self):
        with self.assertRaises(gm.GptError):
            gm.move("Work", ga.MAIN_KEY, ["t1"])
        self.open["Dev"] = [5]
        with self.assertRaises(gm.TargetOpen):
            gm.move("Work", "Dev", ["t1"])
        self.assertEqual(self.rows(self.dst, "SELECT id FROM threads"), [])

    def test_a_target_never_opened_is_refused(self):
        (self.root / "New" / ".codex").mkdir(parents=True)
        with self.assertRaises(gm.GptError):
            gm.move("Work", "New", ["t1"])

    def test_a_target_without_a_history_database_gets_one(self):
        (self.dst / gm.HISTORY_DB).unlink()
        gm.move("Work", "Dev", ["t1"])
        self.assertEqual(self.rows(self.dst, "SELECT thread_id FROM thread_turns ORDER BY 1", gm.HISTORY_DB),
                         [("kid",), ("t1",)])                     # its helper chat comes along
        self.assertEqual(self.rows(self.dst, "SELECT version FROM _sqlx_migrations", gm.HISTORY_DB), [(1,)])

    def test_a_failed_write_leaves_the_target_as_it_was(self):
        with mock.patch.object(gm, "_append_index", side_effect=AssertionError), \
                mock.patch.object(gm, "_insert", side_effect=sqlite3.IntegrityError("boom")):
            with self.assertRaises(sqlite3.IntegrityError):
                gm.move("Work", "Dev", ["t1"])
        self.assertEqual(self.rows(self.dst, "SELECT id FROM threads"), [])
        self.assertFalse((self.dst / "sessions").exists() and any((self.dst / "sessions").rglob("*.jsonl")))

    def _sidebar_db(self, home: Path, projects: dict) -> None:
        with closing(sqlite3.connect(home / gm.GLOBAL_DB)) as con:
            con.execute("CREATE TABLE settings (scope TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, "
                        "PRIMARY KEY (scope, key)) WITHOUT ROWID")
            con.execute("INSERT INTO settings VALUES ('global', 'local-projects', ?)", (json.dumps(projects),))
            con.commit()

    def _sidebar_of(self, home: Path) -> dict:
        return json.loads(self.rows(home, "SELECT value FROM settings WHERE key='local-projects'", gm.GLOBAL_DB)[0][0])

    def test_a_moved_project_shows_in_the_targets_sidebar_once_and_leaves_on_undo(self):
        self._sidebar_db(self.src, {"legacy-1": {"id": "legacy-1", "name": "Site", "rootPaths": [self.proj],
                                                 "createdAt": 1, "updatedAt": 1, "chatGptBacking": {"projectId": "g-p"}}})
        self._sidebar_db(self.dst, {"mine": {"id": "mine", "name": "Other", "rootPaths": ["C:/other"]}})
        res = gm.move("Work", "Dev", ["t1"])
        self.assertEqual(res.sidebar, ["legacy-1"])
        bar = self._sidebar_of(self.dst)
        self.assertEqual(sorted(bar), ["legacy-1", "mine"])
        self.assertEqual((bar["legacy-1"]["name"], bar["legacy-1"]["rootPaths"]), ("Site", [self.proj]))
        self.assertNotIn("chatGptBacking", bar["legacy-1"])                 # the source's online link stays there
        self.assertEqual(gm.move("Work", "Dev", ["t1"]).sidebar, [])        # its folder is listed: nothing twice
        gm.undo(gm.last_undoable())
        self.assertEqual(sorted(self._sidebar_of(self.dst)), ["mine"])

    def test_undo_takes_the_move_back_but_keeps_a_chat_that_went_on(self):
        gm.move("Work", "Dev", ["t1", "t2"], ["p1"])
        grown = Path(self.rows(self.dst, "SELECT rollout_path FROM threads WHERE id='t2'")[0][0][4:])
        with open(grown, "a", encoding="utf-8") as f:
            f.write("more\n")
        entry = gm.last_undoable()
        removed, kept = gm.undo(entry)
        self.assertEqual((removed, kept), (2, ["t2"]))
        self.assertEqual(self.rows(self.dst, "SELECT id FROM threads"), [("t2",)])
        self.assertEqual(self.rows(self.dst, "SELECT id FROM projects"), [])
        self.assertTrue(grown.is_file())
        self.assertNotIn('"t1"', (self.dst / gm.INDEX_FILE).read_text("utf-8"))
        self.assertIsNone(gm.last_undoable())


if __name__ == "__main__":
    unittest.main()
