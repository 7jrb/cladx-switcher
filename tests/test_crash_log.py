# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""crash_log: uncaught errors and native crashes end up in data/crash.log."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"


def _run(code: str, log_dir: Path) -> None:
    script = textwrap.dedent(f"""
        import sys; sys.path.insert(0, {str(APP)!r})
        from pathlib import Path
        import crash_log
        crash_log.install(Path({str(log_dir)!r}), "9.9.9")
    """) + textwrap.dedent(code)
    subprocess.run([sys.executable, "-c", script], capture_output=True, timeout=60)


class CrashLogTests(unittest.TestCase):
    def test_uncaught_error_and_thread_error_are_logged(self):
        with tempfile.TemporaryDirectory() as tmp:
            _run("""
                import threading
                t = threading.Thread(target=lambda: 1 / 0, name="worker"); t.start(); t.join()
                raise KeyError("boom")
            """, Path(tmp))
            text = (Path(tmp) / "crash.log").read_text(encoding="utf-8")
        self.assertIn("start v9.9.9", text)
        self.assertIn("uncaught error in thread worker", text)
        self.assertIn("ZeroDivisionError", text)
        self.assertIn("KeyError: 'boom'", text)

    def test_native_crash_is_logged(self):
        with tempfile.TemporaryDirectory() as tmp:
            _run("import faulthandler; faulthandler._sigsegv()", Path(tmp))
            text = (Path(tmp) / "crash.log").read_text(encoding="utf-8")
        self.assertIn("Fatal Python error", text)

    def test_large_log_is_rotated(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "crash.log").write_text("x" * 1_100_000, encoding="utf-8")
            _run("", Path(tmp))
            self.assertTrue((Path(tmp) / "crash.log.1").is_file())
            self.assertLess((Path(tmp) / "crash.log").stat().st_size, 1000)


if __name__ == "__main__":
    unittest.main()
