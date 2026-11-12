# Builds the release folder that runs without Python installed.
#
#   powershell -ExecutionPolicy Bypass -File Tools\Build\build-release.ps1
#
# What it does
#   1. Creates a virtual environment OUTSIDE the repository and installs the
#      pinned PyInstaller and the pinned PySide6 (Tools\MacroEditorQt\requirements.txt) from PyPI into it. PyInstaller is a build-time tool
#      only; PySide6 is the one package the editor itself uses.
#   2. Freezes the Qt editor, Tools\MacroEditorQt\app.py, as a folder build
#      (onedir, no console). tkinter is left out on purpose: the Qt editor does
#      not use it, and one leftover lazy import would otherwise pull in Tcl/Tk.
#   3. Puts the files the editor needs at run time next to the exe: the engine
#      scripts (Java reads them from disk), examples and documents.
#   4. Zips the folder.
#
# Output:  dist\OculixMacroEditor\            the release folder
#          dist\OculixMacroEditor-<date>.zip
#
# Not included on purpose: the JDK and the OculiX JAR. The recipient downloads
# those from the official sources and drops them into Runtime\ (see README).
# Macros\ (the author's private macros) and Logs\ contents are never copied.
#
# Kept ASCII on purpose: Windows PowerShell 5.1 reads a script without a BOM in
# the ANSI code page. The Korean exe name is taken from the launcher .bat.

param(
    [string]$Venv = (Join-Path $env:LOCALAPPDATA 'OculixMacroEditor\build-venv'),
    [string]$Python = 'python',
    [switch]$NoZip
)

$ErrorActionPreference = 'Stop'
$PyInstallerVersion = '6.22.3'      # see Docs\Environment.md before changing

$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$work = Join-Path $root 'build'
$dist = Join-Path $root 'dist'
$name = 'OculixMacroEditor'
$out = Join-Path $dist $name
$frozenName = 'MacroEditor'

function Step($text) { Write-Host "== $text" }

function Check-Exit($what) {
    if ($LASTEXITCODE -ne 0) { throw "$what failed with exit code $LASTEXITCODE" }
}

# The launcher is the only .bat in the project root; the exe gets the same name.
$launcher = @(Get-ChildItem -LiteralPath $root -Filter '*.bat')
if ($launcher.Count -ne 1) { throw "Expected exactly one launcher .bat in $root" }
$exeName = $launcher[0].BaseName + '.exe'

# ---------------------------------------------------------------- 1. tools
$venvPython = Join-Path $Venv 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venvPython)) {
    Step "Creating build environment: $Venv"
    & $Python -m venv $Venv
    Check-Exit 'python -m venv'
}
Step "Installing PyInstaller $PyInstallerVersion and the pinned PySide6 from PyPI"
& $venvPython -m pip install --disable-pip-version-check --quiet "pyinstaller==$PyInstallerVersion" `
    -r (Join-Path $root 'Tools\MacroEditorQt\requirements.txt')
Check-Exit 'pip install'

# ---------------------------------------------------------------- 2. freeze
Step 'Freezing the editor'
$pyiDist = Join-Path $work 'pyi-dist'
& $venvPython -m PyInstaller --noconfirm --clean --windowed --onedir `
    --name $frozenName `
    --paths (Join-Path $root 'Tools\MacroEditorQt') `
    --paths (Join-Path $root 'Tools\MacroEditor') `
    --paths (Join-Path $root 'Scripts\Common') `
    --exclude-module tkinter `
    --exclude-module _tkinter `
    --distpath $pyiDist `
    --workpath (Join-Path $work 'pyi-work') `
    --specpath $work `
    --log-level WARN `
    (Join-Path $root 'Tools\MacroEditorQt\app.py')
Check-Exit 'PyInstaller'

# ---------------------------------------------------------------- 3. assemble
Step "Assembling $out"
if (Test-Path -LiteralPath $out) {
    # Only ever removes the folder this script created on a previous run.
    Remove-Item -LiteralPath $out -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $out | Out-Null
Copy-Item -Path (Join-Path $pyiDist "$frozenName\*") -Destination $out -Recurse
Rename-Item -LiteralPath (Join-Path $out "$frozenName.exe") -NewName $exeName

function Copy-Files($relativeDir, $filter) {
    $source = Join-Path $root $relativeDir
    $target = Join-Path $out $relativeDir
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    Get-ChildItem -LiteralPath $source -Filter $filter -File |
        Where-Object { $_.Name -notlike '*.bak-*' -and $_.Name -notlike 'env-backup-*' } |
        ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination $target }
}

# The engine runs inside the OculiX JVM and is read from disk, so it ships as
# plain files. Only the two helper scripts the editor calls come from Tests.
Copy-Files 'Scripts\Common' '*.py'
Copy-Files 'Scripts\Runner\RunMacro.sikuli' '*.py'
Copy-Files 'Scripts\Tests\CaptureRegion.sikuli' '*.py'
Copy-Files 'Scripts\Tests\ReadPixel.sikuli' '*.py'
Copy-Files 'Docs' '*.md'

Get-ChildItem -LiteralPath (Join-Path $root 'Examples') -Directory | ForEach-Object {
    $target = Join-Path $out (Join-Path 'Examples' $_.Name)
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    Get-ChildItem -LiteralPath $_.FullName -File |
        Where-Object { $_.Extension -in '.json', '.png' } |
        ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination $target }
}

New-Item -ItemType Directory -Force -Path (Join-Path $out 'Logs') | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $out 'Runtime') | Out-Null
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'release-files\README.txt') -Destination $out
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'release-files\THIRD-PARTY-NOTICES.txt') -Destination $out
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'release-files\Runtime-README.txt') `
    -Destination (Join-Path $out 'Runtime\README.txt')

$required = @($exeName, '_internal', '_internal\PySide6', 'THIRD-PARTY-NOTICES.txt',
              'Scripts\Common\macro_engine.py',
              'Scripts\Common\graph_model.py',
              'Scripts\Runner\RunMacro.sikuli\RunMacro.py',
              'Scripts\Tests\CaptureRegion.sikuli\CaptureRegion.py',
              'Scripts\Tests\ReadPixel.sikuli\ReadPixel.py',
              'Examples\FirstMacro\macro.json', 'Docs\Macro-Format.md')
foreach ($item in $required) {
    if (-not (Test-Path -LiteralPath (Join-Path $out $item))) {
        throw "Release folder is missing: $item"
    }
}

# Trim what the editor never loads. Everything removed here sits inside the
# folder this script has just assembled.
#   opengl32sw.dll  software OpenGL fallback (20 MB). The editor draws with the
#                   raster engine only - no QtQuick, no OpenGL widgets.
#   translations    keep Korean; the editor installs qtbase_ko and nothing else.
$qt = Join-Path $out '_internal\PySide6'
$softwareGl = Join-Path $qt 'opengl32sw.dll'
if (Test-Path -LiteralPath $softwareGl) { Remove-Item -LiteralPath $softwareGl -Force }
$translations = Join-Path $qt 'translations'
if (Test-Path -LiteralPath $translations) {
    Get-ChildItem -LiteralPath $translations -File |
        Where-Object { $_.Name -notlike '*_ko.qm' } |
        ForEach-Object { Remove-Item -LiteralPath $_.FullName -Force }
    if (-not (Test-Path -LiteralPath (Join-Path $translations 'qtbase_ko.qm'))) {
        throw 'Release folder is missing the Korean Qt translation (qtbase_ko.qm)'
    }
}

# The Qt editor must not drag Tcl/Tk along (see the header).
$leftover = @(Get-ChildItem -LiteralPath (Join-Path $out '_internal') |
    Where-Object { $_.Name -match '^(_tcl_data|_tk_data|tcl|tk|tcl8|_tkinter.*|tcl\d+t?\.dll|tk\d+t?\.dll)$' })
if ($leftover.Count -gt 0) {
    throw "Tcl/Tk was bundled: $($leftover.Name -join ', ')"
}

# ---------------------------------------------------------------- 4. zip
if (-not $NoZip) {
    $zip = Join-Path $dist ("{0}-{1}.zip" -f $name, (Get-Date -Format 'yyyyMMdd'))
    Step "Zipping to $zip"
    if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
    Compress-Archive -Path $out -DestinationPath $zip
}

Step 'Done'
Write-Host "Release folder: $out"
