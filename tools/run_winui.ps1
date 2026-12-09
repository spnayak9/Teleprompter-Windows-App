param(
    [int]$Port = 8765,
    [ValidateSet("x64", "x86", "ARM64")]
    [string]$Platform = "x64"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    $python = "python"
}

$project = Join-Path $root "winui\Teleprompter.WinUI\Teleprompter.WinUI.csproj"
if (-not (Test-Path -LiteralPath $project)) {
    throw "WinUI project was not found: $project"
}

$env:TELEPROMPTER_IPC_PORT = $Port
$backend = Start-Process -FilePath $python -ArgumentList "-m teleprompter_app.main --bridge-only" -WorkingDirectory $root -PassThru -WindowStyle Hidden
try {
    # Discovery can take longer than a fixed delay (especially for the
    # Windows-native backend).  Wait for the actual IPC health endpoint so
    # WinUI never opens against a dead or still-initialising bridge.
    $healthUrl = "http://127.0.0.1:$Port/health"
    $ready = $false
    for ($attempt = 0; $attempt -lt 40; $attempt++) {
        if ($backend.HasExited) {
            throw "Python bridge exited before becoming ready (exit code $($backend.ExitCode))."
        }
        try {
            $health = Invoke-RestMethod -Uri $healthUrl -Method Get -TimeoutSec 1
            if ($health.ok -eq $true) {
                $ready = $true
                break
            }
        }
        catch {
            # The listener may not exist until device discovery has completed.
        }
        Start-Sleep -Milliseconds 250
    }
    if (-not $ready) {
        throw "Python IPC bridge did not become ready at $healthUrl."
    }

    $msbuild = Get-ChildItem "${env:ProgramFiles(x86)}\Microsoft Visual Studio" -Recurse -Filter MSBuild.exe -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -match "\\MSBuild\\Current\\Bin\\amd64\\MSBuild\.exe$" } |
        Select-Object -First 1
    if ($msbuild) {
        & $msbuild.FullName $project /restore /t:Build "/p:Configuration=Debug" "/p:Platform=$Platform"
        if ($LASTEXITCODE -ne 0) { throw "Visual Studio MSBuild failed with exit code $LASTEXITCODE" }
        $output = Join-Path $root "winui\Teleprompter.WinUI\bin\$Platform\Debug\net8.0-windows10.0.19041.0\Teleprompter.WinUI.exe"
        if (-not (Test-Path -LiteralPath $output)) { throw "WinUI output was not produced: $output" }
        Start-Process -FilePath $output -Wait
    }
    else {
        dotnet run --project $project --configuration Debug --framework net8.0-windows10.0.19041.0 -p:Platform=$Platform
    }
}
finally {
    if ($backend -and -not $backend.HasExited) {
        Stop-Process -Id $backend.Id -Force
    }
}
