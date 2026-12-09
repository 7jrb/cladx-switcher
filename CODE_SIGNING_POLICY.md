# Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by
[SignPath Foundation](https://signpath.org/).

## What is signed

Only programs built from this repository's own source code, by its
[release workflow](.github/workflows/release.yml) on GitHub Actions:

- `CladxSwitcher.exe` and `cladx.exe` inside `CladxSwitcher-<version>-win64.zip`
- `CladxSwitcher-Setup-<version>.exe`

Nothing is built or signed on a personal computer, and no third-party program is signed with this
project's certificate. Libraries the app ships with (Python, Qt / PySide6) are included as their
upstream projects publish them.

## Team roles

| Role | Members |
|---|---|
| Committers and reviewers | [7jrb](https://github.com/7jrb) |
| Approvers | [7jrb](https://github.com/7jrb) |

Every signing request is approved by hand before a release is signed. All members use multi-factor
authentication for GitHub and SignPath.

## Privacy policy

This program will not transfer any information to other networked systems unless specifically
requested by the user or the person installing or operating it, with the exceptions below. It has no
telemetry and no server of its own.

- **claude.ai**: each Claude account you add talks to claude.ai for itself, exactly as Claude Desktop
  does, to sign in and to read that account's usage limits. Requests name the app
  (`CladxSwitcher/<version>`). Sign-in data stays on your computer and is never logged or exported.
- **GitHub (update check)**: once a day the app asks `api.github.com` for the newest release of this
  repository. Nothing about you or your accounts is sent. Turn it off in **Settings → Check for a new
  version once a day**.
- **GitHub (update)**: only when you click **Update**, the app downloads that release's Setup and its
  `SHA256SUMS.txt` from this repository's releases, and runs the Setup only if its SHA-256 matches.
  Nothing about you or your accounts is sent.
- **Install Claude**: only when you click it, while Claude Desktop is missing, the app runs
  `winget install Anthropic.Claude` in a window you can see; winget asks you to accept the terms.

Anthropic's own [privacy policy](https://www.anthropic.com/legal/privacy) applies to what Claude Desktop
and claude.ai do with your accounts.

## Uninstalling

Uninstall from **Windows Settings → Apps → Installed apps → Cladx Switcher**. Your accounts' data is
kept unless you choose to remove it.

## Reporting a problem

See [SECURITY.md](SECURITY.md). If you believe a file signed for this project breaks SignPath
Foundation's [code of conduct](https://signpath.org/terms), please tell us and support@signpath.io.
