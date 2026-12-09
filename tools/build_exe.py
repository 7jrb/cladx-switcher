# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Build the Windows app folder and its release zip.

    python tools/build_exe.py [--out DIR]

Needs `pip install pyinstaller`. Produces DIR/CladxSwitcher/ (CladxSwitcher.exe + cladx.exe) and
DIR/CladxSwitcher-<version>-win64.zip with its SHA-256 printed, ready for packaging/ (scoop, winget).
The build never contains the local data/ folder, so no accounts, notes or settings leave this PC.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def main() -> int:
    import updates

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "dist")
    args = ap.parse_args()
    out: Path = args.out.resolve()
    work = out / "_build"
    try:
        import studio_core

        studio_core.ensure_studio_app_ico()          # the .exe icon comes from the brand emblem
    except Exception:
        pass
    work.mkdir(parents=True, exist_ok=True)
    spec = work / "cladx_switcher.spec"           # stored as .py: the project's .gitignore skips *.spec
    shutil.copy2(ROOT / "packaging" / "cladx_switcher_spec.py", spec)
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           "--distpath", str(out), "--workpath", str(work / "pyinstaller"), str(spec)]
    if subprocess.run(cmd, cwd=ROOT, env={**os.environ, "CLADX_ROOT": str(ROOT)}).returncode:
        return 1
    folder = out / "CladxSwitcher"
    if (folder / "data").exists():                   # never ship anyone's state
        shutil.rmtree(folder / "data")
    for name in ("LICENSE", "NOTICE.md"):            # GPL-3.0: the license and notices travel with the program
        source = ROOT / "packaging" / "github" / name
        shutil.copy2(source if source.is_file() else ROOT / name, folder / name)   # the public repo has them at its root
    zip_base = out / f"CladxSwitcher-{updates.STUDIO_VERSION}-win64"
    archive = Path(shutil.make_archive(str(zip_base), "zip", out, "CladxSwitcher"))
    shutil.rmtree(work, ignore_errors=True)
    print(f"\nApp folder: {folder}\nZip:        {archive}\nSHA-256:    {sha256(archive)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
