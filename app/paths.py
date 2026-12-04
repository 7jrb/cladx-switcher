"""Where the app's files live.

    ROOT       the repository root when run from source (app/ sits one level below it)
    RESOURCES  qml/, assets/ and locales/: ROOT from source, the unpacked bundle in the built app
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESOURCES = Path(getattr(sys, "_MEIPASS", ROOT))
