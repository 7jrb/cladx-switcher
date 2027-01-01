# Code signing policy

> **Status: releases are not signed yet.** We applied to SignPath Foundation on 2026-12-07;
> signing starts only if they accept the project. Until signing starts, Windows may show "Windows protected your PC" for a
> downloaded Setup. Every release has a `SHA256SUMS.txt` to check your download against. The signing
> rules below apply from the first signed release.

Once the application is accepted: free code signing provided by
[SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

## What will be signed

Only programs built from this repository's own source code, by its
[release workflow](.github/workflows/release.yml) on GitHub Actions:

- `CladxSwitcher.exe` and `cladx.exe` inside `CladxSwitcher-<version>-win64.zip`
- `CladxSwitcher-Setup-<version>.exe`

No release file is built or signed on a personal computer, and no third-party program will be signed
with this project's certificate. Libraries the app ships with (Python, Qt / PySide6) are included as their
upstream projects publish them.

## Team roles

| Role | Members |
|---|---|
| Committers and reviewers | [7jrb](https://github.com/7jrb) |
| Approvers | [7jrb](https://github.com/7jrb) |

Every signing request will be approved by hand before a release is signed. All members use multi-factor
authentication for GitHub, and will for SignPath.

## Privacy policy

This program will not transfer any information to other networked systems unless specifically
requested by the user or the person installing or operating it, with the exceptions below. It has no
telemetry and no server of its own.

- **claude.ai**: each Claude account you add talks to claude.ai for itself, exactly as Claude Desktop
  does, to sign in and to read that account's usage limits. Requests name the app
  (`CladxSwitcher/<version>`). Sign-in data stays on your computer and is never logged or exported.
- **chatgpt.com**: only if you add or list ChatGPT accounts. While the app's ChatGPT accounts window is
  open, or when you run `cladx gpt list`, the app asks chatgpt.com for each signed-in ChatGPT account's
  usage limits, with that account's own sign-in. Requests name the app, and the sign-in stays on your computer.
- **GitHub (update check)**: once a day the app asks `api.github.com` for the newest release of this
  repository. Nothing about you or your accounts is sent. Turn it off in **Settings → Check for a new
  version once a day**.
- **GitHub (update)**: only when you click **Update**, the app downloads that release's Setup and its
  `SHA256SUMS.txt` from this repository's releases, and runs the Setup only if its SHA-256 matches.
  Nothing about you or your accounts is sent.
- **Install Claude**: only when you click it, while Claude Desktop is missing, the app runs
  `winget install Anthropic.Claude` in a window you can see; winget asks you to accept the terms.
- **Update Claude**: only when you click it, the app asks winget for the newest Claude version and runs
  `winget upgrade Anthropic.Claude` in a window you can see, or the installer you pick, and only if it
  carries Anthropic's valid signature. Nothing about you or your accounts is sent.
- **Error reports**: only when you press **Send report to the developer** on an error box, or after you
  switch on automatic error reports (off until you say yes). A report holds versions, the error and the
  end of the log, with e-mail addresses, the Windows user name and account names removed, and goes to the
  project's private Discord channel.

Anthropic's own [privacy policy](https://www.anthropic.com/legal/privacy) applies to what Claude Desktop
and claude.ai do with your accounts, and OpenAI's
[privacy policy](https://openai.com/policies/privacy-policy/) to ChatGPT and chatgpt.com.

## Uninstalling

Uninstall from **Windows Settings → Apps → Installed apps → Cladx Switcher**. Your accounts' data is
kept unless you choose to remove it.

## Reporting a problem

See [SECURITY.md](SECURITY.md). Once releases are signed: if you believe a file signed for this project breaks SignPath
Foundation's [code of conduct](https://signpath.org/terms), please tell us and support@signpath.io.
