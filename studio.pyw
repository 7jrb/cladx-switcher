# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Silent GUI entrypoint for Cladx Switcher."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "app"))
if len(sys.argv) >= 3 and sys.argv[1] == "--spawn-detached":     # the launch relay: nothing else loads
    import detached

    raise SystemExit(detached.relay(sys.argv[2]))
if len(sys.argv) >= 3 and sys.argv[1] == "--open-account":       # an account's shortcut or taskbar pin
    import open_account

    raise SystemExit(open_account.main(sys.argv[2]))
import studio_ui  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(studio_ui.main())
