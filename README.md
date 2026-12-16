# PDF Reader

A deliberately tiny, open-source PDF viewer: a few small Python files.

- Open a PDF (button, `Ctrl+O`, or pass a path on the command line)
- Scroll continuously through all pages
- Jump between pages (◀ ▶ buttons, type a page number, `PgUp`/`PgDn`, `Home`/`End`)
- Print (**Print…** button or `Ctrl+P`): choose a printer, page range and copies
- Zoom (Zoom in / Zoom out buttons, `Ctrl` + mouse wheel, `Ctrl` `+` / `-`, `Ctrl+0` for 100%, **Fit width**)
- Copy a page's text (`Ctrl+C`)
- Silent install, switches and exit codes: [docs/installer.md](docs/installer.md)
- Full keyboard and screen-reader access through the menu bar; follows Windows High Contrast and Text size (see [docs/accessibility.md](docs/accessibility.md)). Press `F1` for all shortcuts.

Only the pages on screen are rendered, so large PDFs open quickly.

**Security:** PDFs are parsed only in a separate, sandboxed renderer process (Windows AppContainer with no file, network or registry access). Non-PDF files are refused, and files downloaded from the internet get a warning first. See [docs/security-review.md](docs/security-review.md).

## Download

Get **PDFReader-Setup.exe** from the [latest release](https://github.com/silverbreez1701/PDFReader/releases/latest) and run it. It installs for your user only (no admin rights needed) and can be removed from Settings > Apps.

See the [Code signing policy](#code-signing-policy) below. Until signed builds are available, Windows SmartScreen may warn on first run: choose **More info**, then **Run anyway**.

## Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org). (Application pending: releases are unsigned until it is approved.)

- Committers and reviewers: [@silverbreez1701](https://github.com/silverbreez1701)
- Approvers: [@silverbreez1701](https://github.com/silverbreez1701)

Only installers built by [GitHub Actions](.github/workflows/build.yml) from this repository are signed, and each release is approved by hand. Full details: [CODE_SIGNING_POLICY.md](CODE_SIGNING_POLICY.md).

**Privacy policy:** This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it. The components it uses (Python, Tkinter, PDFium via pypdfium2, Pillow) make no network connections either. Full policy: [PRIVACY.md](PRIVACY.md).

## Run from source (Windows)

Needs Python 3.9+ (with Tkinter, which the python.org installer includes).

```powershell
.\run.ps1
```

```powershell
.\run.ps1 "C:\path\to\file.pdf"
```

The first run creates a `.venv` folder next to the script and installs the two dependencies into it. Nothing is installed system-wide.

## Install as a Windows app (and make it your default PDF viewer)

```powershell
.\build.ps1
```

Then run `dist\PDFReader-Setup.exe` (or share it with anyone on Windows).

`build.ps1` uses PyInstaller to make a standalone app (no Python needed to run it) and a single-file installer, `dist\PDFReader-Setup.exe`. The installer puts PDF Reader in `%LOCALAPPDATA%\Programs\PDFReader` for your user only (no admin), adds a Start menu shortcut, registers it for `.pdf` files, lists it in Installed apps so it can be uninstalled from Settings, and offers to open Settings > Default apps so you can pick **PDF Reader** for `.pdf`. Windows requires that last click to be yours.

Silent install: `PDFReader-Setup.exe /S`.

## Other systems

`python -m venv .venv`, install `requirements.txt` into it, then run `python pdf_reader.py [file.pdf]`.

## Built with

| Part | Library | License |
|---|---|---|
| Window and controls | Tkinter (Python standard library) | PSF |
| PDF rendering | [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) (Google's PDFium engine) | Apache-2.0 / BSD-3-Clause |
| Image conversion | [Pillow](https://python-pillow.org) | MIT-CMU |

## License

MIT, see [LICENSE](LICENSE).
