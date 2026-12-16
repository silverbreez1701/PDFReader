# Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org).

(Application pending: releases are unsigned until it is approved.)

## What is signed

- Only `PDFReader-Setup.exe` and the program files it installs (`PDFReader.exe`, `uninstall.exe`), built by the [GitHub Actions workflow](.github/workflows/build.yml) from the source code in this public repository. Nothing built on a personal machine is signed.
- Third-party open-source components bundled with the app (Python, PDFium, Pillow, Tcl/Tk) are included as published by their projects and are not signed with this project's certificate.
- Every signing request is approved by hand by an approver.

## Team roles

- Committers and reviewers: [@silverbreez1701](https://github.com/silverbreez1701)
- Approvers: [@silverbreez1701](https://github.com/silverbreez1701)

Changes from anyone who is not a committer (for example pull requests) are reviewed by a team member before they are merged. All team members use multi-factor authentication on GitHub and SignPath.

## Privacy policy

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it.

The components it uses (Python, Tkinter, PDFium via pypdfium2, Pillow) make no network connections either. Full privacy policy: [PRIVACY.md](PRIVACY.md).

## Installation and removal

The installer says what it will change before it changes anything: it installs to `%LOCALAPPDATA%\Programs\PDFReader` for the current user only, adds a Start menu shortcut, registers PDF Reader as an app that can open `.pdf` files, and adds an entry to Settings > Apps > Installed apps. It does not make itself the default PDF app; that is the user's choice in Windows Settings. Uninstalling from Settings > Apps removes everything it added.
