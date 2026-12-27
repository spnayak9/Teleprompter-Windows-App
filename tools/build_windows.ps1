param(
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot ".." )).Path
Set-Location $root

& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }
& ".\.venv\Scripts\python.exe" tools\create_icon.py
if ($LASTEXITCODE -ne 0) { throw "Icon generation failed." }
& ".\.venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean teleprompter_app.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE." }

if (-not $SkipInstaller) {
    $iscc = Get-Command iscc.exe -ErrorAction SilentlyContinue
    if (-not $iscc) {
        throw "Inno Setup (iscc.exe) was not found. Install Inno Setup, then rerun this script or use -SkipInstaller."
    }
    & $iscc.Source installer\SelfprompterDesktop.iss
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed with exit code $LASTEXITCODE." }
}

Write-Host "Build complete. EXE: $root\dist\Selfprompter Desktop.exe"
