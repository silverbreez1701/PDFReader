# Builds a standalone Windows app into dist\PDFReader\ (no Python needed to run it).
# Usage: .\build.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { python -m venv .venv }
& $py -m pip install -q -r requirements.txt pyinstaller
& $py -m PyInstaller --noconfirm --clean --windowed --name PDFReader `
    --icon assets\app.ico --add-data "assets\app.ico;assets" pdf_reader.py
Write-Host "Built dist\PDFReader\PDFReader.exe"
