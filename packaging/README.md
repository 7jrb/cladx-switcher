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
| `TevadYt/cladx-switcher` | the published repository, e.g. `you/CladxSwitcher` |
| `SHA256_OF_THE_ZIP` | `Get-FileHash .\v1.0.0.zip -Algorithm SHA256` |
| `SHA256_OF_THE_INSTALLER` | same, for the setup `.exe` attached to the release |

**Scoop** (`scoop/cladx-switcher.json`): host it in your own bucket repository, then
`scoop bucket add cladx https://github.com/TevadYt/scoop-bucket` and `scoop install cladx-switcher`.
It installs the `cladx` command and a Start Menu shortcut.

**winget** (`winget/CladxSwitcher.yaml`): run `winget validate packaging\winget\CladxSwitcher.yaml`,
then open a pull request to `microsoft/winget-pkgs` (or use `wingetcreate submit`). winget needs an
installer `.exe`/`.msi`, so publish the setup file with every release first.

Also set `UPDATE_REPO` in `updates.py` to the same `TevadYt/cladx-switcher` so the app can tell users about new releases.
