# Packaging

Files for the two Windows package managers developers use most. Nothing here is published
automatically.

Build the release files first:

```powershell
pip install pyinstaller
python tools\build_exe.py
```

It writes `dist\CladxSwitcher\` (`CladxSwitcher.exe` + `cladx.exe`) and
`dist\CladxSwitcher-<version>-win64.zip`, and prints the zip's SHA-256. The build never includes
the local `data\` folder. The PyInstaller spec is `packaging\cladx_switcher_spec.py`.

After publishing a release, run `python tools\update_packaging.py`. It takes the version from
`app/updates.py` and the SHA-256 sums from the release's own `SHA256SUMS.txt`, and rewrites the lines
that change in both folders below.

**Scoop** (`scoop/cladx-switcher.json`): installs the built app from the release zip, with the `cladx`
command and a Start Menu shortcut. The accounts and settings sit in Scoop's `persist` folder, so an
update keeps them. To offer it, copy the file to a bucket repository of your own. To try it from here:
`scoop install packaging\scoop\cladx-switcher.json`.

**winget** (`winget/7jrb.CladxSwitcher*.yaml`, package `7jrb.CladxSwitcher`): the three manifest
files of the last version sent to `microsoft/winget-pkgs` (PR #499271). For a new release, check them
with `winget validate --manifest packaging\winget` and add the files under
`manifests/7/7jrb/CladxSwitcher/<version>/` in a pull request.
The Setup installs silently with `--silent` and into a chosen folder with `--dir "<path>"`.
People who install through winget usually get no SmartScreen prompt.
