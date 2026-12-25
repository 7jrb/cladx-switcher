# Packaging

Templates for the two Windows package managers developers use most. Nothing here is published
automatically: fill the placeholders after the first GitHub release.

Build the release files first:

```powershell
pip install pyinstaller
python tools\build_exe.py
```

It writes `dist\CladxSwitcher\` (`CladxSwitcher.exe` + `cladx.exe`) and
`dist\CladxSwitcher-<version>-win64.zip`, and prints the zip's SHA-256. The build never includes
the local `data\` folder. The PyInstaller spec is `packaging\cladx_switcher_spec.py`.

| Placeholder | Value |
|---|---|
| `7jrb/cladx-switcher` | the published repository, e.g. `you/CladxSwitcher` |
| `SHA256_OF_THE_ZIP` | `Get-FileHash .\v1.0.0.zip -Algorithm SHA256` |
| `SHA256_OF_THE_INSTALLER` | same, for the setup `.exe` attached to the release |

**Scoop** (`scoop/cladx-switcher.json`): host it in your own bucket repository, then
`scoop bucket add cladx https://github.com/7jrb/scoop-bucket` and `scoop install cladx-switcher`.
It installs the `cladx` command and a Start Menu shortcut.

**winget** (`winget/7jrb.CladxSwitcher*.yaml`, package `7jrb.CladxSwitcher`): the three manifest
files of the last version sent to `microsoft/winget-pkgs` (PR #499271). After publishing a new release,
run `python tools\update_packaging.py`: it takes the version from `app/updates.py`, the Setup's SHA-256
from the release's own `SHA256SUMS.txt`, and rewrites the lines that change. Then check it with
`winget validate --manifest packaging\winget` and add the files under
`manifests/7/7jrb/CladxSwitcher/<version>/` in a pull request.
The Setup installs silently with `--silent` and into a chosen folder with `--dir "<path>"`.
People who install through winget usually get no SmartScreen prompt.

Also set `UPDATE_REPO` in `updates.py` to the same `7jrb/cladx-switcher` so the app can tell users about new releases.
