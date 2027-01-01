# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Updating Claude Desktop from the app: every window closed first and opened again whatever happens,
nothing opened or moved in the middle, and Claude's session files written only in a known shape."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import claude_hold  # noqa: E402
import claude_update as cu  # noqa: E402
import engine  # noqa: E402
import i18n  # noqa: E402
import session_format as sf  # noqa: E402
import studio_core  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        for p in (mock.patch.object(engine, "RUNTIME_DIR", self.root),
                  mock.patch.object(engine, "PROJECT_DIR", self.root),
                  mock.patch.object(engine, "PROFILES_DIR", self.root / "ClaudeProfiles"),
                  mock.patch.object(studio_core, "STUDIO_META_FILE", self.root / "studio_meta.json"),
                  mock.patch.object(i18n, "_lang", "en")):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(claude_hold.end)


class HoldTests(Base):
    def test_claude_is_not_started_and_nothing_moves_during_an_update(self):
        with mock.patch.object(engine.detached, "spawn") as spawn:
            claude_hold.begin()
            with self.assertRaises(claude_hold.ClaudeUpdating):
                engine.spawn_app(["claude.exe"], app=engine.CLAUDE)
            with mock.patch.object(studio_core, "close_account") as close:
                with self.assertRaises(claude_hold.ClaudeUpdating):
                    studio_core.restart_account("Work")
                close.assert_not_called()                      # refused before the window was closed
            spawn.assert_not_called()
            engine.spawn_app(["ChatGPT.exe"], app=engine.CODEX)      # another app is not held
            claude_hold.end()
            engine.spawn_app(["claude.exe"], app=engine.CLAUDE)
            self.assertEqual(spawn.call_count, 2)

    def test_a_hold_ends_with_its_process_and_with_time(self):
        claude_hold.begin()
        self.assertTrue(claude_hold.held())
        with self.assertRaises(claude_hold.ClaudeUpdating):
            claude_hold.begin()                                # one update at a time
        with mock.patch.object(claude_hold, "_alive", return_value=False):
            self.assertFalse(claude_hold.held())
        with mock.patch.object(claude_hold.time, "time", return_value=time.time() + claude_hold.MAX_AGE + 1):
            self.assertFalse(claude_hold.held())
        claude_hold._file().write_text("not json", encoding="utf-8")
        self.assertFalse(claude_hold.held())

    def test_a_move_already_under_way_finishes_and_is_waited_for(self):
        inside, go, opened = threading.Event(), threading.Event(), []

        @claude_hold.guarded
        def move():
            inside.set()
            go.wait(5)
            claude_hold.check()                                # its own window may still open
            opened.append(True)

        t = threading.Thread(target=move)
        t.start()
        inside.wait(5)
        claude_hold.begin()
        self.assertFalse(claude_hold.wait_idle(0.05))
        go.set()
        self.assertTrue(claude_hold.wait_idle(5))
        t.join()
        self.assertEqual(opened, [True])


class Proc:
    def __init__(self, code):
        self.code = code

    def poll(self):
        return self.code


class UpdateBase(Base):
    def setUp(self):
        super().setUp()
        self.open = ["Work", "Home"]
        self.busy: list[list[str]] = []                        # what each look finds answering
        self.versions = ["1.0"]
        self.log: list = []
        (self.root / "ClaudeProfiles" / "Work").mkdir(parents=True)
        (self.root / "ClaudeProfiles" / "Home").mkdir(parents=True)

        def close(key):
            self.log.append(("close", key, claude_hold.held()))
            self.open.remove(key)

        def launch(key, **_kw):
            self.log.append(("open", key, claude_hold.held()))
            self.open.append(key)

        for name, new in (("open_accounts", lambda: list(self.open)),
                          ("busy_accounts", lambda keys: self.busy.pop(0) if self.busy else []),
                          ("installed_version", lambda: self.versions.pop(0) if len(self.versions) > 1 else self.versions[0]),
                          ("POLL_S", 0.01), ("EXIT_GRACE_S", 0.05)):
            p = mock.patch.object(cu, name, new)
            p.start()
            self.addCleanup(p.stop)
        for name, new in (("close_account", close), ("focus_or_launch_account", launch)):
            p = mock.patch.object(studio_core, name, new)
            p.start()
            self.addCleanup(p.stop)


class UpdateTests(UpdateBase):
    def run_update(self, installer):
        stages: list = []
        self.update = cu.Update(installer, lambda s, k: stages.append(s))
        try:
            return self.update.run(), stages
        finally:
            self.assertFalse(claude_hold.held())
            self.assertIsNone(studio_core.get_studio_pref(cu.REOPEN_PREF))

    def test_closes_everything_installs_and_opens_the_same_accounts(self):
        self.versions = ["1.0", "1.0", "2.0"]

        def install():
            self.assertEqual(self.open, [])                    # nothing is running by then
            self.assertTrue(claude_hold.held())
            self.assertEqual(studio_core.get_studio_pref(cu.REOPEN_PREF)["keys"], ["Work", "Home"])
            return Proc(None)

        with mock.patch.object(cu, "LAST_STEPS_S", 0.02):
            res, stages = self.run_update(install)
        self.assertEqual((res["status"], res["version"], res["failed"]), ("updated", "2.0", []))
        self.assertEqual(self.log, [("close", "Work", True), ("close", "Home", True),
                                    ("open", "Work", False), ("open", "Home", False)])
        self.assertEqual(stages, ["waiting", "closing", "closing", "installing", "reopening"])

    def test_waits_for_sessions_that_answer(self):
        self.busy = [["Work"], ["Work"], [], [], ["Home"], [], [], []]    # "Home" starts just as it begins
        res, stages = self.run_update(lambda: Proc(cu._WINGET_NOTHING_NEWER - (1 << 32)))
        self.assertEqual(res["status"], "nothing")
        self.assertEqual([x[0] for x in self.log], ["close", "close", "open", "open"])   # once, after both waits
        self.assertGreaterEqual(stages.count("waiting"), 2)

    def test_calling_it_off_while_waiting_closes_nothing(self):
        self.busy = [["Work"]] * 10000
        update = cu.Update(lambda: self.fail("installed"), lambda s, k: update.cancel())
        self.assertEqual(update.run()["status"], "cancelled")
        self.assertEqual(self.log, [])
        self.assertFalse(claude_hold.held())

    def test_cancel_does_nothing_once_windows_are_closing(self):
        update = cu.Update(lambda: Proc(0), lambda s, k: update.cancel() if s in ("closing", "installing") else None)
        self.assertEqual(update.run()["status"], "nothing")
        self.assertEqual([x[0] for x in self.log], ["close", "close", "open", "open"])

    def test_a_failed_install_still_opens_the_accounts(self):
        for installer in (lambda: Proc(5), mock.Mock(side_effect=OSError("no")),
                          mock.Mock(side_effect=cu.UpdateFailed("bad file"))):
            self.log.clear()
            self.open[:] = ["Work", "Home"]
            with self.assertRaises(cu.UpdateFailed):
                self.run_update(installer)
            self.assertEqual([x[:2] for x in self.log if x[0] == "open"], [("open", "Work"), ("open", "Home")])

    def test_a_window_that_stays_open_stops_the_update(self):
        with mock.patch.object(studio_core, "close_account", lambda key: None), \
             mock.patch.object(cu.time, "sleep", lambda s: None), \
             mock.patch.object(cu.time, "monotonic", side_effect=iter(range(0, 10**6, 6)).__next__):
            with self.assertRaises(cu.UpdateFailed):
                self.run_update(lambda: self.fail("installed over an open window"))

    def test_a_stuck_install_gives_the_accounts_back_on_request(self):
        with mock.patch.object(cu, "STUCK_S", 0.0):
            update = cu.Update(lambda: Proc(None), lambda s, k: update.cancel() if s == "stuck" else None)
            self.assertEqual(update.run()["status"], "stuck")
        self.assertEqual(self.open, ["Work", "Home"])

    def test_accounts_left_closed_by_a_restart_of_the_pc_open_again_once(self):
        self.open.clear()
        studio_core.set_studio_pref(cu.REOPEN_PREF, {"keys": ["Work", "Deleted"], "at": time.time() - 60})
        self.assertEqual(cu.reopen_left_over(), ["Work", "Deleted"])
        self.assertEqual(self.open, ["Work"])                  # the deleted one is not made again
        self.assertEqual(cu.reopen_left_over(), [])
        studio_core.set_studio_pref(cu.REOPEN_PREF, {"keys": ["Home"], "at": time.time() - 3 * 86400})
        self.assertEqual(cu.reopen_left_over(), [])            # days later it would only surprise


class FinishTests(UpdateBase):
    """An update Windows cannot finish behind open windows (WinError 15616)."""

    def finish(self, key="Work", refusals=0, error=None):
        launch, left, stages, at_first = studio_core.focus_or_launch_account, [refusals], [], []

        def refused(k, **kw):
            if not any(x[0] == "open" for x in self.log):
                at_first.append(list(self.open))
            if left[0]:
                left[0] -= 1
                raise error or engine.AppLaunchDenied(Path("claude.exe"), updating=True)
            launch(k, **kw)

        with mock.patch.object(studio_core, "focus_or_launch_account", refused):
            res = cu.FinishUpdate(key, lambda s, k: stages.append(s)).run()
        self.assertFalse(claude_hold.held())
        self.assertEqual([x for x in at_first if x], [])           # every window closed before the first try
        return res, stages

    def test_closes_every_window_and_opens_them_once_windows_lets_it(self):
        self.versions = ["2.0"]
        res, stages = self.finish("Home", refusals=3)
        self.assertEqual(res, {"status": "updated", "version": "2.0", "failed": []})
        self.assertEqual([x[:2] for x in self.log],
                         [("close", "Work"), ("close", "Home"), ("open", "Home"), ("open", "Work")])
        self.assertEqual(stages[-1], "finishing")
        self.assertIsNone(studio_core.get_studio_pref(cu.REOPEN_PREF))

    def test_claude_missing_for_a_moment_is_part_of_the_update(self):
        self.assertEqual(self.finish(refusals=2, error=engine.AppNotFound(engine.CLAUDE))[0]["status"], "updated")

    def test_an_account_that_was_closed_is_opened_too(self):
        self.open[:] = ["Home"]
        self.finish("Work")
        self.assertEqual(self.open, ["Work", "Home"])

    def test_still_updating_says_restart_and_remembers_the_accounts(self):
        with mock.patch.object(cu, "FINISH_S", 0.03):
            res, _ = self.finish(refusals=10**6)
        self.assertEqual(res["status"], "stuck")
        self.assertEqual(studio_core.get_studio_pref(cu.REOPEN_PREF)["keys"], ["Work", "Home"])

    def test_a_session_that_answers_is_never_cut(self):
        self.busy = [["Work"], [], [], ["Home"], [], [], []]       # "Home" starts just as it begins
        self.finish()
        self.assertEqual([x[0] for x in self.log], ["close", "close", "open", "open"])

    def test_the_error_box_offers_it_and_only_a_yes_closes_anything(self):
        import studio_ui

        for yes in (False, True):
            box, buttons = mock.Mock(), []
            box.addButton.side_effect = lambda *_a: buttons.append(mock.Mock()) or buttons[-1]
            box.clickedButton.side_effect = lambda: buttons[-1] if yes else None
            win = mock.Mock()
            updater = mock.Mock(active=False, _win=win)
            win.claude_updater = mock.Mock(offer_finish=lambda k, e: cu.ClaudeUpdater.offer_finish(updater, k, e))
            with self.subTest(yes=yes), mock.patch.object(studio_ui, "build_brand_box", return_value=box), \
                    mock.patch.object(cu.motion_fx, "run_dialog"):
                exc = engine.AppLaunchDenied(Path("x"), updating=True)
                self.assertTrue(studio_ui.StudioWindow._claude_half_updated(win, "Work", exc))
                self.assertFalse(studio_ui.StudioWindow._claude_half_updated(win, "Work", OSError("x")))
            self.assertEqual(updater._begin.call_count, int(yes))
        self.assertEqual(self.log, [])


class InstallerTests(Base):
    def test_versions(self):
        self.assertTrue(cu.newer("19.40000.1", "19.39161.7.0"))
        self.assertFalse(cu.newer("19.28495.1", "19.39161.7.0"))
        self.assertFalse(cu.newer("19.39161.7", "19.39161.7.0"))        # winget drops the last number
        self.assertFalse(cu.newer("", "1.0"))
        out = "Gefunden Claude [Anthropic.Claude]\r\nVersion: 19.28495.1\r\nHerausgeber: Anthropic, PBC\r\n"
        self.assertEqual(cu.parse_winget_version(out), "19.28495.1")
        self.assertEqual(cu.parse_winget_version("No package found"), "")

    def test_only_a_file_signed_by_anthropic_runs(self):
        for out in ("NotSigned\n\n", 'Valid\nCN=Evil, O="Evil Anthropic"\n', 'HashMismatch\nO="Anthropic, PBC"\n', ""):
            proc = mock.Mock()
            proc.communicate.return_value = (out, None)
            with mock.patch.object(cu.subprocess, "Popen", return_value=proc) as popen:
                with self.assertRaises(cu.UpdateFailed):
                    cu.start_file(self.root / "Claude Setup.exe")
                self.assertEqual(popen.call_count, 1)          # the signature check only
        proc.communicate.return_value = ('Valid\nCN="Anthropic, PBC", O="Anthropic, PBC", C=US\n', None)
        with mock.patch.object(cu.subprocess, "Popen", return_value=proc) as popen:
            cu.start_file(self.root / "Claude Setup.exe")
        self.assertEqual(popen.call_args.args[0], [str(self.root / "Claude Setup.exe")])


def entry(**extra) -> dict:
    cli = str(uuid.uuid4())
    return {"sessionId": f"local_{cli}", "cliSessionId": cli, "cwd": "C:\\x", "title": "t", "isArchived": False,
            "lastActivityAt": 1, "model": "m", "effort": "high", **extra}


class FormatTests(Base):
    def setUp(self):
        super().setUp()
        self.folder = self.root / "ClaudeProfiles" / "Work" / "claude-code-sessions" / "a" / "o"
        self.folder.mkdir(parents=True)
        self.version = ("2.0", time.time() - 100)
        for p in (mock.patch.object(sf, "_installed", lambda: self.version), mock.patch.object(sf, "_enabled", True),
                  mock.patch.object(sf, "RECHECK_SECONDS", 0.0), mock.patch.object(sf, "_tell"),
                  mock.patch.object(engine, "default_slot_dir", return_value=None)):
            p.start()
            self.addCleanup(p.stop)

    def put(self, data: dict, age: float = 0.0, stem: str = "") -> Path:
        path = self.folder / f"{stem or data['sessionId']}.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        os.utime(path, (time.time() - age,) * 2)
        return path

    def test_the_first_look_takes_what_is_there(self):
        self.assertEqual(sf.state(), "ok")                     # no sessions yet: nothing could break

    def test_after_an_update_nothing_is_written_until_its_own_entry_fits(self):
        old = self.put(entry(), age=1000)
        self.assertEqual(sf.state(), "ok")
        self.version = ("3.0", time.time() - 100)
        self.assertEqual(sf.state(), "new")                    # the old entry proves nothing
        before = old.read_bytes()
        with self.assertRaises(sf.FormatChanged):
            studio_core.set_session_archived(old, True)
        self.assertEqual(old.read_bytes(), before)
        self.put(entry())
        self.assertEqual(sf.state(), "ok")
        self.assertTrue(studio_core.set_session_archived(old, True))

    def test_a_changed_entry_stops_the_writing_for_that_version(self):
        self.put(entry(), age=1000)
        sf.state()
        self.version = ("3.0", time.time() - 100)
        bad = entry(lastActivityAt="yesterday")
        self.put(bad)
        self.assertEqual(sf.state(), "changed")
        sf._tell.assert_called_once_with("3.0", ["lastActivityAt"])
        self.put(entry())
        self.assertFalse(sf.writable())                        # settled, not flipped by one good entry
        self.assertEqual(sf._tell.call_count, 1)
        self.version = ("4.0", time.time() + 100)               # installed after every file here
        self.assertEqual(sf.state(), "new")                    # a later version is looked at afresh

    def test_what_counts_as_a_problem(self):
        good = entry()
        self.assertEqual(sf.problems(good["sessionId"], good), [])
        self.assertIsNone(sf.problems("local_x", {"sessionId": "local_x", "cwd": "", "createdAt": 1}))
        self.assertEqual(sf.problems("local_y", good), ["sessionId"])
        self.assertEqual(sf.problems(good["sessionId"], dict(good, cliSessionId=7)), ["cliSessionId"])
        self.assertEqual(sf.problems(good["sessionId"], dict(good, model={"id": "m"})), ["model"])
        self.assertEqual(sf.problems("local_x", []), ["entry"])

    def test_the_archive_index_is_checked_too(self):
        self.put(entry())
        (self.folder / "archived-sessions.idx").write_text('{"v":2,"archived":{}}', encoding="utf-8")
        self.assertEqual(sf.look(0.0)[0], "changed")

    def test_a_copy_leaves_out_fields_of_a_later_version(self):
        data = entry(turnOpenFor="someone", accountSecret="x")
        self.assertEqual(set(data) - set(sf.portable(data)), {"turnOpenFor", "accountSecret"})

    def test_a_waiting_archive_waits_and_can_be_dropped(self):
        path = self.put(entry(), age=1000)
        sf.state()
        self.version = ("3.0", time.time() - 100)
        studio_core._set_pending_archive("Work", path, True)
        with mock.patch.object(studio_core, "account_running", return_value=False):
            self.assertEqual(studio_core.apply_pending_archives(), 0)
        self.assertEqual(len(studio_core.pending_archives()), 1)
        self.assertFalse(studio_core.set_session_archived(path, False))
        self.assertEqual(studio_core.pending_archives(), [])

    def test_off_unless_the_app_switched_it_on(self):
        with mock.patch.object(sf, "_enabled", False), mock.patch.object(sf, "state", side_effect=AssertionError):
            self.assertTrue(sf.writable())
            sf.require()


class BarTests(unittest.TestCase):
    def test_every_bridge_property_can_be_read_before_anything_is_pushed(self):
        """QML reads them all when the window is built: one without a starting value breaks the bar."""
        from PySide6.QtWidgets import QApplication

        import studio_quick

        app = QApplication.instance() or QApplication([])
        self.assertIsNotNone(app)
        bridge = studio_quick.StudioBridge(None)
        meta = bridge.metaObject()
        for i in range(meta.propertyOffset(), meta.propertyCount()):
            name = meta.property(i).name()
            getattr(bridge, name)
        self.assertEqual((bridge.claudeUpdateText, bridge.claudeUpdateAction), ("", ""))


if __name__ == "__main__":
    unittest.main()
