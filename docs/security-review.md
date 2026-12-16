# Security review: 2026-12-16

Scope: `pdf_reader.py` (the viewer), `installer/setup.py` (Setup.exe and uninstaller), `build.ps1`, and all third-party dependencies.

## Summary

| # | Finding | Severity | Status |
|---|---|---|---|
| 1 | A PDF with a huge page size made the viewer try to allocate ~85 GB and crash | Medium (denial of service) | Fixed |
| 2 | Installer ran `taskkill`, `powershell` and `cmd` by bare name, so a same-named exe planted next to the installer (for example in Downloads) could run instead | Medium (binary planting) | Fixed |
| 3 | One page that fails to render stopped all later pages from showing | Low | Fixed |
| 4 | Dependencies were unpinned (`>=`), so a build could pick up an unreviewed release | Low (supply chain) | Fixed |
| 5 | Executables are unsigned, so SmartScreen warns and users can't verify the publisher | Low | Planned (SignPath) |

No known vulnerabilities were found in any dependency.

## What was checked

**Dependencies.** `pip-audit` against the PyPI/OSV advisory databases for the runtime requirements and the full build environment (pypdfium2 5.15.2 with PDFium 159.0.8149.0, Pillow 13.0.0, PyInstaller 6.22.3): no known vulnerabilities. All packages were at their latest versions. Versions are now pinned in `requirements.txt` and `requirements-build.txt`.

**Static analysis.** Bandit over all Python code. Every finding was low severity. The meaningful ones (B607, partial executable paths) were fixed as finding 2. The rest are expected for an installer: use of `subprocess` with fixed arguments (no user input reaches a command line), `os.startfile` with a fixed `ms-settings:` URI, and a deliberate `try/except/pass` around an optional Windows DPI call.

**Hostile input testing.** The viewer was run against malformed and extreme PDFs, checking for crashes, hangs and memory use:

| File | Result before | Result after |
|---|---|---|
| Empty file, random bytes, truncated, header only, bit-flipped | Clean "could not open" message | Same |
| Zero pages | Clean message | Same |
| 1 x 1 pt page | OK | OK |
| 3,000 pages | OK, 1.4 s | OK, 0.5 s |
| 200 x 200 inch page, zoomed in | **Crash after 50 s, 85 GB requested** | OK, 0.9 s, 90 MB peak |

**Manual review.**

- *Active content:* PDFium's form and JavaScript support is never initialised (`init_forms` is not called), so PDF JavaScript, form actions and links are not executed. The viewer never opens URLs, launches programs or writes files.
- *Untrusted files:* the viewer refuses files without a `%PDF-` header (so non-PDF data never reaches PDFium), and asks before opening a file that Windows has marked as downloaded from the internet (Mark-of-the-Web, ZoneId 3 or 4). The default answer is No.
- *Memory limits:* page sizes are clamped to the PDF maximum (14,400 pt), and zoom is capped so no single rendered page exceeds 30 million pixels (~120 MB). Only pages near the viewport are kept in memory.
- *Installer:* installs per user to `%LOCALAPPDATA%\Programs\PDFReader` with no elevation. The bundled payload is built by us, so archive path traversal does not apply. The `.pdf` open command quotes both the exe path and `"%1"`. Registry writes are limited to HKCU keys the app owns, plus the standard `OpenWithProgids` and `RegisteredApplications` values, all removed on uninstall. System tools are now called by full `System32` path.
- *Uninstall:* removes all registry entries, the Start menu shortcut and the install folder (deleted by a delayed `cmd` after the uninstaller exits). Verified by installing, uninstalling and checking each item.

## Sandboxed rendering (added 2026-12-16)

The viewer window never parses PDF data. It checks the file, reads its bytes, and sends them over a pipe to a separate renderer process (`sandbox.py`), which runs PDFium and returns plain RGB pixels.

In the installed app, the renderer runs:

- in an **AppContainer with no capabilities** (`PDFReader.Renderer`), at low integrity;
- inside a **Job object**: one process only, 2 GB memory cap, killed when the viewer closes or dies, no access to the clipboard or global UI settings;
- with process mitigations: **no child processes**, no remote or low-integrity DLLs, no legacy extension points.

The viewer treats the renderer as hostile: messages are fixed binary records (never pickle), every reply is size-checked before use, and a renderer that hangs (30 s per page, 60 s to open) or crashes is killed and replaced.

Verified by running a probe program inside the same sandbox:

| Action from inside the sandbox | Result |
|---|---|
| Read a file in the user's folders | blocked |
| List Documents | blocked |
| Write to Desktop | blocked |
| Write to HKCU registry | blocked |
| Network access | blocked |
| Start another program | blocked |
| Write to its own private temp folder | allowed (`%LOCALAPPDATA%\Packages\pdfreader.renderer\AC\Temp`) |
| See that other windows exist | allowed (it can't use or message them; full UI isolation would need a separate desktop) |

**Printing** keeps the same boundary: pages are rendered to plain images by the sandboxed renderer and drawn on the printer with Windows GDI, so the PDF itself never reaches the print system.

When run from source (`python pdf_reader.py`) the renderer is still a separate process but not sandboxed, because Python's own install folder isn't readable from an AppContainer. Release builds are always sandboxed.

## Accepted risks

- **PDFium is the attack surface.** A memory-safety bug in PDFium could take over the renderer, but the renderer is sandboxed (see above). Mitigation: PDFium is Chromium's heavily fuzzed engine, and pypdfium2 ships current builds. Keep `pypdfium2` updated and re-run `pip-audit` before each release.
- **Per-user install location is user-writable.** Anything already running as the user could modify the installed files. This is the norm for per-user apps (VS Code's user installer works the same way) and needs no admin rights.
- **PyInstaller one-file installer** unpacks to `%TEMP%` while it runs. Standard PyInstaller behaviour.

## Before each release

```powershell
.\.venv\Scripts\pip-audit.exe -r requirements.txt -r requirements-build.txt
```

```powershell
.\.venv\Scripts\bandit.exe -q pdf_reader.py sandbox.py printing.py installer\setup.py
```
