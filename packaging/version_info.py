# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
# The Windows version resource of each .exe (Properties > Details): product, publisher, version.
# Used by cladx_switcher_spec.py and cladx_setup_spec.py. An .exe without it shows empty details,
# which looks careless and is one more thing antivirus heuristics weigh against unknown files.
from __future__ import annotations

PRODUCT = "Cladx Switcher"
PUBLISHER = "7jrb"
COPYRIGHT = "Copyright (c) 2026 Tevad (github.com/7jrb). GPL-3.0-only."
WEBSITE = "https://github.com/7jrb/cladx-switcher"


def version_info(version: str, description: str, file_name: str):
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct,
                                                     StringTable, VarFileInfo, VarStruct, VSVersionInfo)

    parts = [int(p) for p in version.split(".") if p.isdigit()][:4]
    numbers = tuple(parts + [0] * (4 - len(parts)))
    strings = [
        ("CompanyName", PUBLISHER),
        ("FileDescription", description),
        ("FileVersion", version),
        ("InternalName", file_name.rsplit(".", 1)[0]),
        ("LegalCopyright", COPYRIGHT),
        ("OriginalFilename", file_name),
        ("ProductName", PRODUCT),
        ("ProductVersion", version),
        ("Comments", WEBSITE),
    ]
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers, mask=0x3F, flags=0x0, OS=0x40004,
                          fileType=0x1, subtype=0x0, date=(0, 0)),
        kids=[StringFileInfo([StringTable("040904B0", [StringStruct(k, v) for k, v in strings])]),
              VarFileInfo([VarStruct("Translation", [0x0409, 1200])])])
