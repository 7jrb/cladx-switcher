# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""One-click update: download the newest release's Setup from GitHub, check it, run it.

Nothing here runs on its own. The daily release check (updates.py) only finds out that a newer
version exists; this module downloads only when the person clicks Update:

  1. SHA256SUMS.txt and CladxSwitcher-Setup-<version>.exe from that release on github.com
     (requests name the app; nothing about the person or their accounts is sent),
  2. the Setup's SHA-256 must match the published sum, or it is deleted and never run,
  3. the Setup starts with --update --dir <this app's folder>: it closes the app, replaces the
     program files (accounts and settings stay), and opens the app again.

A release can also say "Minimum version: 1.0.25" on a line of its notes. An installed app older than
that asks for the update before it is used any further (StudioWindow._require_update): Update, or quit.
Still nothing is downloaded before the click.

Only the built app updates itself. Run from source, the button opens the release page instead.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

import updates
from i18n import tr

SUMS_NAME = "SHA256SUMS.txt"
_SETUP_RE = re.compile(r"^CladxSwitcher-Setup-\d+(\.\d+){1,3}\.exe$")
_MINIMUM_RE = re.compile(r"^\W*Minimum version:\W*v?(\d+(?:\.\d+){1,3})\W*$", re.M | re.I)
_CHUNK = 1 << 16
_MAX_SETUP_BYTES = 600 * 1024 * 1024
DETACHED = 0x00000008 | 0x00000200          # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


class UpdateError(Exception):
    """Shown to the person as it is: what went wrong and that nothing was changed."""


@dataclass(frozen=True)
class Release:
    tag: str
    page: str
    setup_url: str = ""
    setup_name: str = ""
    sums_url: str = ""
    minimum: str = ""               # the oldest version this release lets go on ("" = any)

    @property
    def required(self) -> bool:
        """This app is older than the release allows, and the release itself is new enough to cure it."""
        return bool(self.minimum) and updates.is_newer(self.minimum) and not updates.is_newer(self.minimum, self.tag)

    @property
    def version(self) -> str:
        return self.tag.lstrip("vV")

    def to_pref(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_pref(value) -> "Release | None":
        if not isinstance(value, dict) or not isinstance(value.get("tag"), str) or not value["tag"]:
            return None
        fields = ("tag", "page", "setup_url", "setup_name", "sums_url", "minimum")
        return Release(**{k: str(value.get(k) or "") for k in fields})


def _download_prefix(repo: str) -> str:
    return f"https://github.com/{repo}/releases/download/"


def parse_release(data: dict, repo: str | None = None) -> Release | None:
    """The release from GitHub's API answer. Asset links outside this repository's own release
    downloads are ignored, so the update can only ever come from this project's releases."""
    repo = updates.UPDATE_REPO if repo is None else repo
    tag = str(data.get("tag_name") or "")
    if not tag or data.get("draft") or data.get("prerelease"):
        return None
    page = str(data.get("html_url") or f"https://github.com/{repo}/releases/latest")
    setup_url = setup_name = sums_url = ""
    for asset in data.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        name, url = str(asset.get("name") or ""), str(asset.get("browser_download_url") or "")
        if not url.startswith(_download_prefix(repo)):
            continue
        if _SETUP_RE.match(name):
            setup_url, setup_name = url, name
        elif name == SUMS_NAME:
            sums_url = url
    found = _MINIMUM_RE.search(str(data.get("body") or "").replace("\r", ""))
    return Release(tag, page, setup_url, setup_name, sums_url, found[1] if found else "")


def fetch_latest(timeout: float = 8.0) -> Release | None:
    """The newest release with its Setup and sums (the daily check's one request)."""
    data = updates.latest_release_data(timeout=timeout)
    return parse_release(data) if data else None


def can_self_update() -> bool:
    """Only the built app (CladxSwitcher.exe) replaces itself; from source there is no Setup to run."""
    return os.name == "nt" and bool(getattr(sys, "frozen", False))


def app_folder() -> Path:
    return Path(sys.executable).resolve().parent


def download_dir() -> Path:
    return Path(tempfile.gettempdir()) / "CladxSwitcher-update"


def cleanup() -> None:
    """Remove a Setup downloaded for an update that is now installed (or abandoned)."""
    shutil.rmtree(download_dir(), ignore_errors=True)


def _open(url: str, timeout: float):
    req = urllib.request.Request(url, headers={"User-Agent": f"CladxSwitcher/{updates.STUDIO_VERSION}"})
    return urllib.request.urlopen(req, timeout=timeout)


def expected_sum(sums_text: str, name: str) -> str:
    """The SHA-256 published for `name` in SHA256SUMS.txt ("<hash>  <file name>" per line)."""
    for line in sums_text.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == name and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            return parts[0].lower()
    return ""


def download(release: Release, progress: Callable[[float], None] = lambda f: None,
             folder: Path | None = None, opener=_open) -> Path:
    """Download the release's Setup into `folder` and check its SHA-256. Returns the checked file."""
    if not (release.setup_url and release.setup_name and release.sums_url):
        raise UpdateError(tr('لا يوجد ملف Setup في هذا الإصدار.'))
    folder = folder or download_dir()
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    try:
        with opener(release.sums_url, 30) as resp:
            want = expected_sum(resp.read(64 * 1024).decode("utf-8", "replace"), release.setup_name)
    except OSError as exc:
        raise UpdateError(tr('تعذّر تنزيل {0}: {1}', SUMS_NAME, exc)) from exc
    if not want:
        raise UpdateError(tr('لا توجد بصمة لـ {1} في {0}.', SUMS_NAME, release.setup_name))

    target = folder / release.setup_name
    part = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    try:
        with opener(release.setup_url, 60) as resp, part.open("wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = resp.read(_CHUNK)
                if not chunk:
                    break
                done += len(chunk)
                if done > _MAX_SETUP_BYTES:
                    raise UpdateError(tr('الملف المنزَّل أكبر بكثير من ملف Setup، فأُوقف.'))
                digest.update(chunk)
                out.write(chunk)
                if total:
                    progress(min(1.0, done / total))
    except OSError as exc:
        part.unlink(missing_ok=True)
        raise UpdateError(tr('توقف التنزيل: {0}', exc)) from exc
    except UpdateError:
        part.unlink(missing_ok=True)
        raise
    if digest.hexdigest() != want:
        part.unlink(missing_ok=True)
        raise UpdateError(tr('ملف Setup المنزَّل لا يطابق بصمته المنشورة (SHA-256)، فلم يُشغَّل.'))
    part.replace(target)
    progress(1.0)
    return target


def launch_setup(setup: Path, folder: Path | None = None) -> None:
    """Start the checked Setup in update mode for this app's folder; the caller then quits."""
    folder = folder or app_folder()
    subprocess.Popen([str(setup), "--update", "--dir", str(folder)], cwd=str(setup.parent),
                     creationflags=DETACHED, close_fds=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
