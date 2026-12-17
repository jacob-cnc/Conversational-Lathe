<#
.SYNOPSIS
  Install Conversational Lathe for the current Windows user (offline CAM).

.DESCRIPTION
  Creates %LOCALAPPDATA%\ConversationalLathe\venv on Python 3.13 (3.11 or 3.12
  accepted, reported as unqualified), installs the package with the GUI extra,
  adds Start menu (and optionally desktop) shortcuts, and writes an install record.
  No administrator rights are needed.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File packaging\windows\install.ps1
.EXAMPLE
  # offline: a folder holding the convlathe wheel plus PyQt5, PyQt5-Qt5 and PyQt5-sip wheels
  powershell -ExecutionPolicy Bypass -File install.ps1 -From conversational_lathe-0.3.0-py3-none-any.whl -Wheelhouse .\wheels
#>
[CmdletBinding()]
param(
    [string]$From = "",          # wheel file; default = the source checkout two levels up
    [string]$Wheelhouse = "",    # folder of wheels for an offline install (pip --no-index)
    [string]$Python = "",        # explicit python.exe; default = py launcher, 3.13 first
    [switch]$Editable,           # development install that tracks the checkout
    [switch]$DesktopShortcut
)
$ErrorActionPreference = "Stop"

$AppDir = Join-Path $env:LOCALAPPDATA "ConversationalLathe"
$Venv = Join-Path $AppDir "venv"
$Src = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path

# Windows PowerShell 5.1 turns any stderr line from a native program into a
# terminating NativeCommandError under "Stop" when stderr is redirected or the
# host captures it (py.exe prints "No suitable Python runtime found" for a
# missing version; pip prints warnings). Native calls run with "Continue" and
# are judged by their exit code only.
function Invoke-Native {
    param([string]$Exe, [string[]]$ArgList, [switch]$Quiet)
    $ErrorActionPreference = "Continue"
    if ($Quiet) { & $Exe @ArgList 2>&1 | Out-Null } else { & $Exe @ArgList 2>&1 | ForEach-Object { "$_" } }
    return
}

function Find-Python {
    if ($Python) { return @($Python) }
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($v in "3.13", "3.11", "3.12") {
            Invoke-Native py @("-$v", "-c", "import sys") -Quiet
            if ($LASTEXITCODE -eq 0) { return @("py", "-$v") }
        }
    }
    if (Get-Command python -ErrorAction SilentlyContinue) { return @("python") }
    throw "No Python found. Install Python 3.13 from python.org (tick 'py launcher'), then rerun."
}

$py = Find-Python
$pyExe = $py[0]; $pyArgs = @($py | Select-Object -Skip 1)
& $pyExe @pyArgs -c "import sys; sys.exit(sys.version_info < (3, 11))"
if ($LASTEXITCODE -ne 0) { throw "Python 3.11 or newer is required." }
Write-Host ("python: " + (& $pyExe @pyArgs -c "import sys; print(sys.version.split()[0], sys.executable)"))

if ($From) {
    if ($Editable) { throw "-Editable needs a source checkout, not -From." }
    $target = (Resolve-Path $From).Path
} elseif (Test-Path (Join-Path $Src "pyproject.toml")) {
    $target = $Src
} else {
    # Release bundle layout: <bundle>\windows\install.ps1 next to <bundle>\*.whl
    $whl = Get-ChildItem (Join-Path $PSScriptRoot "..") -Filter "conversational_lathe-*.whl" | Select-Object -Last 1
    if (-not $whl) { throw "Run from a source checkout or a release bundle, or pass -From <wheel>." }
    if ($Editable) { throw "-Editable needs a source checkout." }
    $target = $whl.FullName
    $wh = Join-Path $PSScriptRoot "..\wheels"
    if (-not $Wheelhouse -and (Test-Path $wh)) { $Wheelhouse = $wh }
}

# Fresh venv each time so a Python upgrade never leaves a stale one behind.
New-Item -ItemType Directory -Force -Path $AppDir | Out-Null
if (Test-Path $Venv) { Remove-Item -Recurse -Force $Venv }
Invoke-Native $pyExe ($pyArgs + @("-m", "venv", $Venv))
if ($LASTEXITCODE -ne 0) { throw "venv creation failed." }
$vpy = Join-Path $Venv "Scripts\python.exe"

$pipArgs = @("-m", "pip", "install", "--disable-pip-version-check", "--no-input")
if ($Wheelhouse) { $pipArgs += @("--no-index", "--find-links", (Resolve-Path $Wheelhouse).Path) }
if ($Editable) { $pipArgs += "-e" }
$pipArgs += ($target + "[gui]")
Invoke-Native $vpy $pipArgs
if ($LASTEXITCODE -ne 0) { throw "pip install failed (offline? pass -Wheelhouse with PyQt5 wheels)." }

# Shortcuts point at the gui-script launcher, which opens no console window.
$gui = Join-Path $Venv "Scripts\convlathe-gui.exe"
$shell = New-Object -ComObject WScript.Shell
$targets = @([Environment]::GetFolderPath("Programs"))
if ($DesktopShortcut) { $targets += [Environment]::GetFolderPath("Desktop") }
foreach ($dir in $targets) {
    $lnk = $shell.CreateShortcut((Join-Path $dir "Conversational Lathe.lnk"))
    $lnk.TargetPath = $gui
    $lnk.WorkingDirectory = [Environment]::GetFolderPath("MyDocuments")
    $lnk.Description = "Two-axis conversational turning"
    $lnk.Save()
}

$record = Join-Path $AppDir "install-record.json"
$cli = Join-Path $Venv "Scripts\convlathe.exe"
$ErrorActionPreference = "Continue"
# UTF-8 without a BOM: Windows PowerShell's Out-File -Encoding utf8 adds one,
# which Python's json.load rejects.
$json = (& $cli doctor --json) -join "`n"
[IO.File]::WriteAllText($record, $json + "`n", (New-Object System.Text.UTF8Encoding $false))
& $cli doctor
$ErrorActionPreference = "Stop"
Write-Host ""
Write-Host "installed: Start menu > Conversational Lathe"
Write-Host "command line: $Venv\Scripts\convlathe.exe"
Write-Host "record: $record"
