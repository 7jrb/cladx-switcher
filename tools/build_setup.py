"""Build the one-file installer CladxSwitcher-Setup-<version>.exe around a release zip.

    python tools/build_setup.py [--out DIR] [--zip CladxSwitcher-<version>-win64.zip]

Without --zip it first runs tools/build_exe.py into DIR. Prints the SHA-256 of every release file.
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
    lines = [f"{sha256(p)}  {p.name}" for p in (setup, payload)]
    (out / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSetup: {setup} ({setup.stat().st_size / 1e6:.0f} MB)\n" + "\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
