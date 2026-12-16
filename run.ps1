# Starts PDF Reader. First run creates a local .venv and installs the two dependencies.
# Usage: .\run.ps1 [path\to\file.pdf]
$here = $PSScriptRoot
$py = Join-Path $here ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    python -m venv (Join-Path $here ".venv")
    & $py -m pip install -q -r (Join-Path $here "requirements.txt")
}
& (Join-Path $here ".venv\Scripts\pythonw.exe") (Join-Path $here "pdf_reader.py") @args
