# PDF Reader

A deliberately tiny, open-source PDF viewer: one Python file (~250 lines).

- Open a PDF (button, `Ctrl+O`, or pass a path on the command line)
- Scroll continuously through all pages
- Jump between pages (◀ ▶ buttons, type a page number, `PgUp`/`PgDn`, `Home`/`End`)
- Zoom (− / + buttons, `Ctrl` + mouse wheel, `Ctrl` `+` / `-`, `Ctrl+0` for 100%, **Fit width**)

Only the pages on screen are rendered, so large PDFs open quickly.

## Run it (Windows)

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

```powershell
.\install.ps1
```

`build.ps1` makes a standalone `dist\PDFReader\PDFReader.exe` with PyInstaller (no Python needed to run it). `install.ps1` copies it to `%LOCALAPPDATA%\Programs\PDFReader`, adds a Start menu shortcut, registers it for `.pdf` files for your user only (no admin), and opens Settings > Default apps so you can pick **PDF Reader** for `.pdf`. Windows requires that last click to be yours. `.\uninstall.ps1` removes everything.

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
