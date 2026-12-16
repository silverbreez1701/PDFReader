# Builds the app (dist\PDFReader\PDFReader.exe) and its installer (dist\PDFReader-Setup.exe).
# Usage: .\build.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { python -m venv .venv }
& $py -m pip install -q -r requirements.txt -r requirements-build.txt

# 1. The app itself
& $py -m PyInstaller --noconfirm --clean --windowed --name PDFReader `
    --icon assets\app.ico --add-data "assets\app.ico;assets" pdf_reader.py

# 2. The installer, with the app zipped inside it
New-Item build -ItemType Directory -Force | Out-Null
Compress-Archive -Path dist\PDFReader\* -DestinationPath build\payload.zip -Force
& $py -m PyInstaller --noconfirm --onefile --windowed --name PDFReader-Setup `
    --icon assets\app.ico --add-data "build\payload.zip;." installer\setup.py

Write-Host "Built dist\PDFReader-Setup.exe"
