# capture-editor.ps1 - launch the macro editor, capture ITS window only, close it.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File capture-editor.ps1 -Out <png> [-Macro <macro.json>] [-Script <py>] [-Fresh] [-WaitSec 3] [-Keep]
#
#   -Script run this Python file instead of macro_editor.py. Use it to put the
#           editor into a particular state first (select a node, run a check).
#           It must create the editor window itself and call mainloop().
#
#   -Fresh  start with no saved settings: default window size and panel layout,
#           i.e. what a first-time user sees. Without it the user's own layout
#           is used.
#
# - Captures with PrintWindow, so other windows on the screen never end up in
#   the picture even when they overlap the editor.
# - Closes the editor with WM_CLOSE (CloseMainWindow). Never kills a process.
# - Only touches the editor instance it started itself.
# - Never writes the user's layout.json. The editor saves window size and panel
#   layout when it closes, so it is pointed at a throwaway copy through the
#   OCULIX_EDITOR_SETTINGS environment variable.
# - Content is ASCII on purpose (Windows PowerShell 5.1 reads scripts in the
#   ANSI code page unless they carry a BOM).

param(
    [Parameter(Mandatory = $true)][string]$Out,
    [string]$Macro = "",
    [string]$Script = "",
    [switch]$Fresh,
    [int]$WaitSec = 3,
    [switch]$Keep
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..\..")).Path
$editor = Join-Path $root "Tools\MacroEditor\macro_editor.py"
if ($Script) { $editor = (Resolve-Path $Script).Path }
if (-not (Test-Path $editor)) { Write-Output "ERROR editor not found: $editor"; exit 2 }

Add-Type -AssemblyName System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class EditorShot {
    [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
    [DllImport("user32.dll")] public static extern bool RedrawWindow(IntPtr h, IntPtr rect, IntPtr rgn, uint flags);
}
'@

# This process stays DPI-unaware on purpose, like the editor itself. Then
# GetWindowRect and PrintWindow agree (both logical pixels). Making this
# process DPI-aware gives a physical-size bitmap with the picture drawn small
# in its corner.

$tempSettings = Join-Path ([System.IO.Path]::GetTempPath()) ("oculix-editor-shot-" + [guid]::NewGuid().ToString("N") + ".json")
$realSettings = Join-Path $root "Tools\MacroEditor\layout.json"
if (-not $Fresh -and (Test-Path $realSettings)) { Copy-Item $realSettings $tempSettings }
$env:OCULIX_EDITOR_SETTINGS = $tempSettings

$argList = '"' + $editor + '"'
if ($Macro) { $argList += ' "' + $Macro + '"' }
$proc = Start-Process pythonw -ArgumentList $argList -PassThru

$handle = [IntPtr]::Zero
for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Milliseconds 500
    $proc.Refresh()
    if ($proc.HasExited) { Write-Output "ERROR editor exited early (code $($proc.ExitCode)). See Logs\editor-crash.log"; exit 1 }
    # The Tk root is the main window; its title always starts with "OculiX".
    if ($proc.MainWindowHandle -ne [IntPtr]::Zero -and $proc.MainWindowTitle -like "OculiX*") {
        $handle = $proc.MainWindowHandle
        break
    }
}
if ($handle -eq [IntPtr]::Zero) { Write-Output "ERROR editor window not found within 30s (pid $($proc.Id))"; exit 1 }

Start-Sleep -Seconds $WaitSec     # let panels lay out and thumbnails load

# Repaint everything first. Regions exposed by the startup resize are
# otherwise captured unpainted (white patches).
[EditorShot]::RedrawWindow($handle, [IntPtr]::Zero, [IntPtr]::Zero, 0x0185) | Out-Null   # INVALIDATE|ERASE|ALLCHILDREN|UPDATENOW
Start-Sleep -Milliseconds 400

$rect = New-Object EditorShot+RECT
[EditorShot]::GetWindowRect($handle, [ref]$rect) | Out-Null
$w = $rect.R - $rect.L
$h = $rect.B - $rect.T
$bmp = New-Object System.Drawing.Bitmap $w, $h
$g = [System.Drawing.Graphics]::FromImage($bmp)
$dc = $g.GetHdc()
[EditorShot]::PrintWindow($handle, $dc, 2) | Out-Null    # 2 = PW_RENDERFULLCONTENT
$g.ReleaseHdc($dc)
$g.Dispose()
$dir = Split-Path -Parent $Out
if ($dir -and -not (Test-Path $dir)) { New-Item -ItemType Directory -Force $dir | Out-Null }
$bmp.Save($Out)
$bmp.Dispose()
Write-Output "SAVED $Out (${w}x${h}) pid=$($proc.Id)"

function Remove-TempSettings { if (Test-Path $tempSettings) { Remove-Item $tempSettings -Force } }

if ($Keep) { Write-Output "KEPT editor running (pid $($proc.Id)) - close it yourself with WM_CLOSE"; exit 0 }

$proc.CloseMainWindow() | Out-Null
for ($i = 0; $i -lt 16; $i++) {
    Start-Sleep -Milliseconds 500
    $proc.Refresh()
    if ($proc.HasExited) { Remove-TempSettings; Write-Output "CLOSED"; exit 0 }
}
Write-Output "WARNING editor still running (pid $($proc.Id)) - it may be showing a save prompt. Not killed."
exit 0
