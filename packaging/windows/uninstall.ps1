# Remove a per-user install made by install.ps1. Jobs, NGC files and the
# recovery folder (%USERPROFILE%\.convlathe) are left alone.
$ErrorActionPreference = "Stop"
$AppDir = Join-Path $env:LOCALAPPDATA "ConversationalLathe"
foreach ($dir in [Environment]::GetFolderPath("Programs"), [Environment]::GetFolderPath("Desktop")) {
    $lnk = Join-Path $dir "Conversational Lathe.lnk"
    if (Test-Path $lnk) { Remove-Item -Force $lnk }
}
if (Test-Path $AppDir) { Remove-Item -Recurse -Force $AppDir }
Write-Host "removed Conversational Lathe (user data in $env:USERPROFILE\.convlathe kept)"
