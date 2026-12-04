"""Silent GUI entrypoint for Cladx Switcher."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "app"))
import studio_ui

if __name__ == "__main__":
    raise SystemExit(studio_ui.main())
