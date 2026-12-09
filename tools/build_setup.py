# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Build the one-file installer CladxSwitcher-Setup-<version>.exe around a release zip.

    python tools/build_setup.py [--out DIR] [--zip CladxSwitcher-<version>-win64.zip]

Without --zip it first runs tools/build_exe.py into DIR. Then it runs the new Setup with --selftest and
a PATH without Python or Qt, and fails if the window would not open on a user's PC. Prints the SHA-256
of every release file.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "tools"))


def _clean_env() -> dict[str, str]:
    """This machine's environment minus every PATH folder holding Python or Qt, like a user's PC."""
    keep = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p and not any(
        (Path(p) / name).is_file() for name in ("Qt6Core.dll", "python3.dll", "python.exe"))]
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "QT_", "QML"))}
    return {**env, "PATH": os.pathsep.join(keep)}


def selftest(setup: Path) -> bool:
    """Load the Setup window off-screen with a clean PATH; False if it would close without a window."""
    try:
        code = subprocess.run([str(setup), "--selftest"], env=_clean_env(), timeout=300).returncode
    except subprocess.TimeoutExpired:
        code = None
    if code != 0:
        print(f"\nSelf-test FAILED (exit {code}): {setup.name} cannot open its window on a clean PC. "
              "A DLL the window needs was probably dropped by packaging/cladx_setup_spec.py.")
    return code == 0


def main() -> int:
    import updates
    from build_exe import sha256

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "dist")
    ap.add_argument("--zip", type=Path)
    args = ap.parse_args()
    out: Path = args.out.resolve()
    version = updates.STUDIO_VERSION
    payload = args.zip or out / f"CladxSwitcher-{version}-win64.zip"
    if not payload.is_file():
        if subprocess.run([sys.executable, str(ROOT / "tools" / "build_exe.py"), "--out", str(out)]).returncode:
            return 1
    work = out / "_setup_build"
    work.mkdir(parents=True, exist_ok=True)
    spec = work / "cladx_setup.spec"
    shutil.copy2(ROOT / "packaging" / "cladx_setup_spec.py", spec)
    env = {**os.environ, "CLADX_ROOT": str(ROOT), "CLADX_PAYLOAD": str(payload.resolve()),
           "CLADX_VERSION": version}
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", str(out),
           "--workpath", str(work / "pyinstaller"), str(spec)]
    if subprocess.run(cmd, cwd=ROOT, env=env).returncode:
        return 1
    shutil.rmtree(work, ignore_errors=True)
    setup = out / f"CladxSwitcher-Setup-{version}.exe"
    if not selftest(setup):
        return 1
    lines = [f"{sha256(p)}  {p.name}" for p in (setup, payload)]
    (out / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSetup: {setup} ({setup.stat().st_size / 1e6:.0f} MB)\n" + "\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
