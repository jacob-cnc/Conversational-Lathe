<#
.SYNOPSIS
  Install Conversational Lathe for the current Windows user (offline CAM).

.DESCRIPTION
  Creates %LOCALAPPDATA%\ConversationalLathe\venv on Python 3.13 (3.11 or 3.12
  accepted, reported as unqualified), installs the package with the GUI extra,
  adds Start menu and desktop shortcuts (app icon and AppUserModelID, so the
  taskbar pins Conversational Lathe rather than Python), and writes an install record.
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
    [switch]$NoDesktopShortcut,  # UX22: desktop and Start menu shortcuts by default
    [switch]$DesktopShortcut     # accepted for older instructions; desktop is now the default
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
# UX22: the app sets AppUserModelID jacob-cnc.ConversationalLathe at start-up
# (convlathe/gui/app.py); the shortcuts carry the same id and the app icon, so
# Windows groups the running window with the shortcut and a pinned taskbar
# button relaunches the app instead of pythonw.exe.
$AppId = "jacob-cnc.ConversationalLathe"
$gui = Join-Path $Venv "Scripts\convlathe-gui.exe"
$icon = ""
try { $icon = "$(& $vpy -c "import convlathe.gui, pathlib; print(pathlib.Path(convlathe.gui.__file__).parent / 'resources' / 'convlathe.ico')")".Trim() } catch { $icon = "" }
$aumidCode = @"
using System;
using System.Runtime.InteropServices;
public static class ConvLatheLnk {
  [StructLayout(LayoutKind.Sequential, Pack = 4)]
  public struct PROPERTYKEY { public Guid fmtid; public uint pid; }
  [StructLayout(LayoutKind.Explicit)]
  public struct PROPVARIANT { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr p; [FieldOffset(16)] public IntPtr p2; }
  [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IPropertyStore {
    void GetCount(out uint c);
    void GetAt(uint i, out PROPERTYKEY k);
    void GetValue(ref PROPERTYKEY k, out PROPVARIANT v);
    void SetValue(ref PROPERTYKEY k, ref PROPVARIANT v);
    void Commit();
  }
  [ComImport, Guid("0000010b-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IPersistFile {
    void GetClassID(out Guid c);
    [PreserveSig] int IsDirty();
    void Load([MarshalAs(UnmanagedType.LPWStr)] string f, uint mode);
    void Save([MarshalAs(UnmanagedType.LPWStr)] string f, bool remember);
    void SaveCompleted([MarshalAs(UnmanagedType.LPWStr)] string f);
    void GetCurFile([MarshalAs(UnmanagedType.LPWStr)] out string f);
  }
  [ComImport, Guid("00021401-0000-0000-C000-000000000046")] class ShellLink {}
  public static void SetAppId(string lnk, string id) {
    object link = new ShellLink();
    IPersistFile pf = (IPersistFile)link;
    pf.Load(lnk, 2);
    IPropertyStore ps = (IPropertyStore)link;
    PROPERTYKEY key = new PROPERTYKEY();
    key.fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3");
    key.pid = 5;
    PROPVARIANT pv = new PROPVARIANT();
    pv.vt = 31;
    pv.p = Marshal.StringToCoTaskMemUni(id);
    try { ps.SetValue(ref key, ref pv); ps.Commit(); pf.Save(lnk, true); }
    finally { Marshal.FreeCoTaskMem(pv.p); }
  }
}
"@
$canSetId = $true
try { Add-Type -TypeDefinition $aumidCode -Language CSharp -ErrorAction Stop } catch { $canSetId = $false }
$shell = New-Object -ComObject WScript.Shell
$targets = @([Environment]::GetFolderPath("Programs"))
if (-not $NoDesktopShortcut) { $targets += [Environment]::GetFolderPath("Desktop") }
foreach ($dir in $targets) {
    $path = Join-Path $dir "Conversational Lathe.lnk"
    $lnk = $shell.CreateShortcut($path)
    $lnk.TargetPath = $gui
    $lnk.WorkingDirectory = [Environment]::GetFolderPath("MyDocuments")
    $lnk.Description = "Two-axis conversational turning"
    if (Test-Path $icon) { $lnk.IconLocation = "$icon,0" }
    $lnk.Save()
    if ($canSetId) {
        try { [ConvLatheLnk]::SetAppId($path, $AppId) }
        catch { Write-Warning "Could not set the taskbar id on $path ($_). Pinning may group under Python." }
    } else {
        Write-Warning "Could not load the shortcut helper; pinning may group under Python."
    }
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
