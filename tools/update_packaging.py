# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Bring packaging/winget/ and packaging/scoop/ to a published release.

    python tools/update_packaging.py              # the version in app/updates.py
    python tools/update_packaging.py 1.0.23       # another one

The SHA-256 sums come from that release's own SHA256SUMS.txt and the date from GitHub, so nothing is
copied by hand. Only the lines that change between releases are rewritten.
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "7jrb/cladx-switcher"
WINGET = ROOT / "packaging" / "winget"
SCOOP = ROOT / "packaging" / "scoop" / "cladx-switcher.json"


def project_version() -> str:
    text = (ROOT / "app" / "updates.py").read_text(encoding="utf-8")
    return re.search(r'^STUDIO_VERSION = "([^"]+)"', text, re.M)[1]


def parse_sums(text: str) -> dict[str, str]:
    """`<sha256>  <file>` lines -> {file: sha256}."""
    return {name: sha.upper() for sha, name in re.findall(r"^([0-9A-Fa-f]{64})\s+\*?(\S+)\s*$", text, re.M)}


def replace_line(text: str, key: str, value: str) -> str:
    """Set the value of the one `key: value` line. A missing or repeated key is an error, not a guess."""
    out, count = re.subn(rf"^(\s*(?:- )?{re.escape(key)}: ).*$", lambda m: m[1] + value, text, flags=re.M)
    if count != 1:
        raise SystemExit(f"expected one '{key}' line, found {count}")
    return out


def update_winget(folder: Path, version: str, date: str, sums: dict[str, str]) -> None:
    setup = f"CladxSwitcher-Setup-{version}.exe"
    if setup not in sums:
        raise SystemExit(f"{setup} is not in SHA256SUMS.txt")
    changes = {
        "7jrb.CladxSwitcher.yaml": {},
        "7jrb.CladxSwitcher.locale.en-US.yaml": {
            "ReleaseNotesUrl": f"https://github.com/{REPO}/releases/tag/v{version}"},
        "7jrb.CladxSwitcher.installer.yaml": {
            "ReleaseDate": date,
            "InstallerUrl": f"https://github.com/{REPO}/releases/download/v{version}/{setup}",
            "InstallerSha256": sums[setup]},
    }
    for name, values in changes.items():
        text = (folder / name).read_text(encoding="utf-8")
        for key, value in {"PackageVersion": version, **values}.items():
            text = replace_line(text, key, value)
        (folder / name).write_text(text, encoding="utf-8", newline="\n")


def update_scoop(manifest: Path, version: str, sums: dict[str, str]) -> None:
    app = f"CladxSwitcher-{version}-win64.zip"
    if app not in sums:
        raise SystemExit(f"{app} is not in SHA256SUMS.txt")
    text = manifest.read_text(encoding="utf-8")
    old = json.loads(text)
    link = old["architecture"]["64bit"]
    for before, after in ((f'"version": "{old["version"]}"', f'"version": "{version}"'),
                          (link["url"], f"https://github.com/{REPO}/releases/download/v{version}/{app}"),
                          (link["hash"], sums[app].lower())):
        text = text.replace(before, after)
    manifest.write_text(text, encoding="utf-8", newline="\n")


def fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "cladx-switcher-packaging"})
    with urllib.request.urlopen(request, timeout=30) as reply:
        return reply.read().decode("utf-8-sig")


def main(argv: list[str]) -> int:
    version = argv[0].lstrip("v") if argv else project_version()
    date = json.loads(fetch(f"https://api.github.com/repos/{REPO}/releases/tags/v{version}"))["published_at"][:10]
    sums = parse_sums(fetch(f"https://github.com/{REPO}/releases/download/v{version}/SHA256SUMS.txt"))
    update_winget(WINGET, version, date, sums)
    update_scoop(SCOOP, version, sums)
    print(f"packaging/ is at {version} ({date})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
