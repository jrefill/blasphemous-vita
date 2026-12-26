# Builds packaging\dist\BlasphemousVitaPatcher.exe and a release zip.
# Needs Python 3.11.4+ with Tkinter (the python.org installer's default) and vita_patcher\kit.zip, made here first when
# missing or with -RebuildKit (that needs .tooling's .NET SDKs).
[CmdletBinding()]
param([string]$Python = "", [string]$Venv = "", [switch]$RebuildKit)

$ErrorActionPreference = "Stop"
$packaging = $PSScriptRoot
$root = Split-Path -Parent $packaging
$venv = if ($Venv) { $Venv } else { Join-Path $root ".tooling\patcher-venv" }
$kit = Join-Path $root "vita_patcher\kit.zip"

$venvPython = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path -LiteralPath $venvPython)) {
    if ($Python -eq "") { $Python = (Get-Command python -ErrorAction Stop).Source }
    & $Python -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw "Creating the build venv failed" }
}
& $venvPython -c "import tkinter"
if ($LASTEXITCODE -ne 0) { throw "The build Python has no Tkinter; pass -Python with one that has it (and delete $venv)" }
& $venvPython -c "import importlib.util as u, sys; sys.exit(u.find_spec('PyInstaller') is None)"
if ($LASTEXITCODE -ne 0) {
    & $venvPython -m pip install --quiet --disable-pip-version-check "pyinstaller>=6.10"
    if ($LASTEXITCODE -ne 0) { throw "Installing PyInstaller failed" }
}
if ($RebuildKit -or -not (Test-Path -LiteralPath $kit)) {
    & $venvPython -X utf8 (Join-Path $packaging "build_kit.py")
    if ($LASTEXITCODE -ne 0) { throw "Making the kit failed" }
}

$dist = Join-Path $packaging "dist"
$exe = Join-Path $dist "BlasphemousVitaPatcher.exe"
# An open patcher window locks its exe against overwriting but not renaming: move it aside, and remove it on a later build.
Get-ChildItem -Path (Join-Path $dist "BlasphemousVitaPatcher.exe.*.old") -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
if (Test-Path -LiteralPath $exe) { Move-Item -LiteralPath $exe -Destination "$exe.$(Get-Date -Format yyyyMMddHHmmss).old" }
& $venvPython -m PyInstaller --noconfirm --clean --distpath $dist --workpath (Join-Path $packaging "build") (Join-Path $packaging "blasphemous_vita_patcher.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

# A windowed exe: PowerShell would not wait for it with "&".
$check = Start-Process -FilePath $exe -ArgumentList "self-check" -Wait -PassThru -WindowStyle Hidden
if ($check.ExitCode -ne 0) { throw "The built patcher failed its self-check (exit $($check.ExitCode))" }

$version = (& $venvPython -c "import sys; sys.path.insert(0, r'$root'); import vita_patcher; print(vita_patcher.__version__)").Trim()
$zip = Join-Path $dist "BlasphemousVitaPatcher-$version-windows-x64.zip"
Remove-Item -LiteralPath $zip -ErrorAction SilentlyContinue
Compress-Archive -LiteralPath $exe, (Join-Path $packaging "README-release.txt"), (Join-Path $root "LICENSE"), (Join-Path $root "DISCLAIMER.md"), (Join-Path $root "THIRD_PARTY_NOTICES.md"), (Join-Path $root "THIRD_PARTY_LICENSES.txt") -DestinationPath $zip
Get-Item -LiteralPath $exe, $zip | Select-Object FullName, Length
