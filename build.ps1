# Builds the app (dist\PDFReader\PDFReader.exe) and its installer (dist\PDFReader-Setup.exe).
# Usage: .\build.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { python -m venv .venv }
& $py -m pip install -q -r requirements.txt -r requirements-build.txt
New-Item build -ItemType Directory -Force | Out-Null

# The version lives in one place: VERSION in installer\setup.py
$version = [regex]::Match((Get-Content installer\setup.py -Raw), 'VERSION = "(\d+)\.(\d+)\.(\d+)"')
if (-not $version.Success) { throw "VERSION not found in installer\setup.py" }
$v = $version.Groups[1..3].Value
$ver = $v -join "."

# Product name and version on every .exe (SignPath requires consistent metadata)
function Write-VersionInfo($path, $description, $fileName) {
    $t = "($($v[0]), $($v[1]), $($v[2]), 0)"
    @"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=$t, prodvers=$t),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'PDF Reader contributors'),
      StringStruct('FileDescription', '$description'),
      StringStruct('FileVersion', '$ver'),
      StringStruct('InternalName', '$fileName'),
      StringStruct('LegalCopyright', 'Copyright (c) 2026 PDF Reader contributors. MIT License.'),
      StringStruct('OriginalFilename', '$fileName'),
      StringStruct('ProductName', 'PDF Reader'),
      StringStruct('ProductVersion', '$ver')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@ | Set-Content $path -Encoding utf8
}
Write-VersionInfo build\version_app.txt "PDF Reader" "PDFReader.exe"
Write-VersionInfo build\version_setup.txt "PDF Reader Setup" "PDFReader-Setup.exe"

# 1. The app itself
& $py -m PyInstaller --noconfirm --clean --windowed --name PDFReader `
    --version-file build\version_app.txt `
    --icon assets\app.ico --add-data "assets\app.ico;assets" pdf_reader.py

# 2. The installer, with the app zipped inside it
Compress-Archive -Path dist\PDFReader\* -DestinationPath build\payload.zip -Force
& $py -m PyInstaller --noconfirm --onefile --windowed --name PDFReader-Setup `
    --version-file build\version_setup.txt `
    --icon assets\app.ico --add-data "build\payload.zip;." installer\setup.py

Write-Host "Built dist\PDFReader-Setup.exe (version $ver)"
