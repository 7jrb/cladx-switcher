# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""No test ever writes to the owner's own data folder.

Discovery imports test modules in name order, so this one comes first: before any test runs it
points every data file the app keeps under data/ (the studio settings with the move history, the
usage cache and history, the token cache, state.json) at a throwaway folder. A test that forgets to
patch one of them (or the .lock, .bak and .damaged files kept beside it) then writes there, not into the owner's real move history (one did: test moves
"Work -> Dev" turned up in a real relay log). Tests that patch a path themselves still win.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import engine  # noqa: E402
import studio_core  # noqa: E402
import token_usage  # noqa: E402
import usage  # noqa: E402
import usage_history  # noqa: E402

REAL_DATA = engine.RUNTIME_DIR
SANDBOX = Path(tempfile.mkdtemp(prefix="cladx-tests-"))

engine.RUNTIME_DIR = SANDBOX
engine.STATE_FILE = SANDBOX / "state.json"
studio_core.STUDIO_META_FILE = SANDBOX / "studio_meta.json"
usage._CACHE_FILE = SANDBOX / "usage_cache.json"
usage_history.HISTORY_FILE = SANDBOX / "usage_history.json"
token_usage.CACHE_FILE = SANDBOX / "token_usage_cache.json"


class DataGuardTest(unittest.TestCase):
    def test_every_data_file_points_away_from_the_real_folder(self):
        import gpt_accounts
        import gpt_move

        for path in (engine.STATE_FILE, studio_core.STUDIO_META_FILE, usage._CACHE_FILE,
                     usage_history.HISTORY_FILE, token_usage.CACHE_FILE,
                     gpt_accounts._usage_file(), gpt_move._history_file()):
            self.assertNotEqual(path.parent, REAL_DATA, path)
