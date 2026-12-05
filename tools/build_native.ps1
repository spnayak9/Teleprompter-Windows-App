[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$nativeRoot = Join-Path $projectRoot 'native'
$buildRoot = Join-Path $nativeRoot 'build-ninja'
$expectedDll = Join-Path $nativeRoot 'bin\windows_media.dll'
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'

if (-not (Test-Path -LiteralPath $vswhere)) {
    throw 'Visual Studio 2022 Build Tools were not found. Install the Desktop development with C++ workload and a Windows 10/11 SDK.'
}

$installation = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $installation) {
    throw 'The Visual C++ x64 tools are missing. Modify Visual Studio Build Tools and add Desktop development with C++.'
}

$bundledCmake = Join-Path $installation 'Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe'
if (Test-Path -LiteralPath $bundledCmake) {
    $cmake = $bundledCmake
} else {
    $cmakeCommand = Get-Command cmake.exe -ErrorAction SilentlyContinue
    if (-not $cmakeCommand) {
        throw 'CMake was not found. Add the C++ CMake tools for Windows component to Visual Studio Build Tools.'
    }
    $cmake = $cmakeCommand.Source
}

$vcvars = Join-Path $installation 'VC\Auxiliary\Build\vcvars64.bat'
$bundledNinja = Join-Path $installation 'Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe'
if (-not (Test-Path -LiteralPath $vcvars)) {
    throw 'The Visual C++ x64 developer environment is incomplete. Add Desktop development with C++ in Visual Studio Installer.'
}
if (Test-Path -LiteralPath $bundledNinja) {
    $ninja = $bundledNinja
} else {
    $ninjaCommand = Get-Command ninja.exe -ErrorAction SilentlyContinue
    if (-not $ninjaCommand) {
        throw 'Ninja was not found. Add the C++ CMake tools for Windows component to Visual Studio Build Tools.'
    }
    $ninja = $ninjaCommand.Source
}

# Run inside the Visual C++ developer environment. Ninja avoids an MSBuild
# failure seen in launchers that supply both Path and PATH environment keys.
$command = 'call "{0}" && "{1}" -S "{2}" -B "{3}" -G Ninja -DCMAKE_MAKE_PROGRAM="{4}" -DCMAKE_BUILD_TYPE=Release && "{1}" --build "{3}"' -f `
    $vcvars, $cmake, $nativeRoot, $buildRoot, $ninja
& cmd.exe /d /s /c $command
if ($LASTEXITCODE -ne 0) { throw "Native configuration or build failed with exit code $LASTEXITCODE." }

if (-not (Test-Path -LiteralPath $expectedDll)) {
    throw "Build completed but the expected DLL was not created at $expectedDll."
}

Write-Host "Native discovery backend built successfully: $expectedDll" -ForegroundColor Green
