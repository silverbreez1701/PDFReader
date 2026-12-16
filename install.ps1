# Installs PDF Reader for the current user (no admin needed) and registers it as a PDF app,
# so it appears in Settings > Apps > Default apps and in "Open with".
# Usage: .\install.ps1        (run .\build.ps1 first)
$ErrorActionPreference = "Stop"
$src = Join-Path $PSScriptRoot "dist\PDFReader"
if (-not (Test-Path "$src\PDFReader.exe")) { throw "Build first: .\build.ps1" }

# 1. Copy the app
$dest = Join-Path $env:LOCALAPPDATA "Programs\PDFReader"
Get-Process PDFReader -ErrorAction SilentlyContinue | Stop-Process
if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
Copy-Item $src $dest -Recurse
$exe = Join-Path $dest "PDFReader.exe"
$open = "`"$exe`" `"%1`""

function Set-Key($path, $values) {
    if (-not (Test-Path $path)) { New-Item $path -Force | Out-Null }
    foreach ($name in $values.Keys) {
        if ($name -eq "(default)") { Set-Item $path -Value $values[$name] }
        else { New-ItemProperty $path -Name $name -Value $values[$name] -Force | Out-Null }
    }
}

# 2. File type (ProgID) and "Open with" entries
$c = "HKCU:\Software\Classes"
Set-Key "$c\PDFReader.pdf" @{ "(default)" = "PDF Document" }
Set-Key "$c\PDFReader.pdf\DefaultIcon" @{ "(default)" = "`"$exe`",0" }
Set-Key "$c\PDFReader.pdf\shell\open\command" @{ "(default)" = $open }
Set-Key "$c\.pdf\OpenWithProgids" @{ "PDFReader.pdf" = "" }
Set-Key "$c\Applications\PDFReader.exe" @{ "FriendlyAppName" = "PDF Reader" }
Set-Key "$c\Applications\PDFReader.exe\SupportedTypes" @{ ".pdf" = "" }
Set-Key "$c\Applications\PDFReader.exe\shell\open\command" @{ "(default)" = $open }

# 3. Show up in Settings > Default apps
Set-Key "HKCU:\Software\PDFReader\Capabilities" @{
    "ApplicationName" = "PDF Reader"
    "ApplicationDescription" = "A simple, open-source PDF viewer"
    "ApplicationIcon" = "`"$exe`",0"
}
Set-Key "HKCU:\Software\PDFReader\Capabilities\FileAssociations" @{ ".pdf" = "PDFReader.pdf" }
Set-Key "HKCU:\Software\RegisteredApplications" @{ "PDF Reader" = "Software\PDFReader\Capabilities" }

# 4. Start menu shortcut
$lnk = Join-Path ([Environment]::GetFolderPath("Programs")) "PDF Reader.lnk"
$sc = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$sc.TargetPath = $exe; $sc.WorkingDirectory = $dest; $sc.Save()

# Tell Explorer that file associations changed
Add-Type -Namespace Win32 -Name Shell -MemberDefinition '[DllImport("shell32.dll")] public static extern void SHChangeNotify(int e, int f, IntPtr a, IntPtr b);'
[Win32.Shell]::SHChangeNotify(0x08000000, 0, [IntPtr]::Zero, [IntPtr]::Zero)

Write-Host "Installed to $dest"
Write-Host "Windows only lets you pick the default yourself: choose 'PDF Reader' for .pdf in the Settings page that opens now."
Start-Process "ms-settings:defaultapps?registeredAppUser=PDF%20Reader"
