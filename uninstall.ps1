# Removes PDF Reader and its file registrations for the current user.
Get-Process PDFReader -ErrorAction SilentlyContinue | Stop-Process
Remove-Item (Join-Path $env:LOCALAPPDATA "Programs\PDFReader") -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path ([Environment]::GetFolderPath("Programs")) "PDF Reader.lnk") -ErrorAction SilentlyContinue
$c = "HKCU:\Software\Classes"
Remove-Item "$c\PDFReader.pdf", "$c\Applications\PDFReader.exe", "HKCU:\Software\PDFReader" -Recurse -ErrorAction SilentlyContinue
Remove-ItemProperty "$c\.pdf\OpenWithProgids" -Name "PDFReader.pdf" -ErrorAction SilentlyContinue
Remove-ItemProperty "HKCU:\Software\RegisteredApplications" -Name "PDF Reader" -ErrorAction SilentlyContinue
Write-Host "PDF Reader uninstalled. Windows will fall back to another PDF app."
