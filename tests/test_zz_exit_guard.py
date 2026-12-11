# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Keep the suite's exit code the tests' own.

Once every test has run, Python tears down the Qt objects the window tests created (QML engines,
the QApplication), and that teardown sometimes aborts with an access violation (about one run in
eight on Windows), after "OK" is already printed. CI then fails a good build. unittest ends with
sys.exit(<the result>); this module, imported during discovery like every test module, makes that
call leave at once with the same code, before the teardown. A failing test still fails the run.
"""
from __future__ import annotations

import os
import sys
import unittest
import unittest.mock

_exit = sys.exit


def _leave_with(code=0):
    """unittest.main's sys.exit(<result>): leave now with that result, before Qt's teardown."""
    if code is None or code is False:
        code = 0
    elif code is True or not isinstance(code, int):
        code = 1
    sys.stdout.flush()
    sys.stderr.flush()
    if os.name == "nt":
        # os._exit still runs every DLL's unload code, Qt's included, and that is what crashes;
        # TerminateProcess ends the process with the code and runs none of it
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        kernel32.TerminateProcess(kernel32.GetCurrentProcess(), code)
    os._exit(code)


if os.environ.get("CLADX_KEEP_QT_TEARDOWN") != "1":
    sys.exit = _leave_with


class ExitGuardTest(unittest.TestCase):
    def test_the_result_decides_the_exit_code(self):
        with unittest.mock.patch.object(os, "_exit") as leave, unittest.mock.patch.object(os, "name", "posix"):
            for given, code in ((False, 0), (None, 0), (0, 0), (True, 1), (2, 2)):
                _leave_with(given)
                self.assertEqual(leave.call_args.args, (code,))
