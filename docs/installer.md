# Installer reference (for Microsoft Store / Partner Center)

`PDFReader-Setup.exe` installs per user (no administrator rights) and needs no network.

## Switches

| Switch | Meaning |
|---|---|
| `/S` | Silent install (use this as the Store's silent install parameter) |
| `/S /F` | Silent reinstall even if the same version is already installed |
| `uninstall.exe --uninstall /S` | Silent uninstall (also listed in Settings > Apps) |

## Exit codes

| Scenario | Code | Notes |
|---|---|---|
| Installation successful | `0` | |
| Installation cancelled by user | `1602` | User answered No |
| Application already exists | `1638` | Same or newer version installed (silent mode) |
| Installation already in progress | `1618` | Another PDF Reader setup is running |
| Disk space is full | `112` | Checked before copying, and on write errors |
| Reboot required | `3010` | Never returned: no restart is ever needed |
| Network failure | `1612` | Never returned: setup makes no network access |
| Package rejected by security policy | `1625` | Blocked by policy or access denied |
| Any other failure | `1603` | |

## Store package URL

GitHub release downloads redirect, which Partner Center rejects. Each release's installer is also added to the
`downloads` branch, served directly (HTTP 200, no redirect) at:

`https://raw.githubusercontent.com/silverbreez1701/PDFReader/downloads/<version>/PDFReader-Setup.exe`

for example `.../downloads/v1.3.1/PDFReader-Setup.exe`. A version's file is never replaced, as the Store requires.
