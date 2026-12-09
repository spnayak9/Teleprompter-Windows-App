param(
    [int]$Port = 8765,
    [switch]$UseExisting
)

$ErrorActionPreference = "Stop"
$base = "http://127.0.0.1:$Port"
$bridge = $null
$stdout = Join-Path $env:TEMP "teleprompter-winui-bridge.out.log"
$stderr = Join-Path $env:TEMP "teleprompter-winui-bridge.err.log"
if (-not $UseExisting) {
    $root = Split-Path -Parent $PSScriptRoot
    $python = Join-Path $root ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $python)) { $python = "python" }
    $env:TELEPROMPTER_IPC_PORT = $Port
    $bridge = Start-Process -FilePath $python -ArgumentList "-m teleprompter_app.main --bridge-only" -WorkingDirectory $root -PassThru -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr
}
try {
    $health = $null
    for ($attempt = 0; $attempt -lt 40; $attempt++) {
        if ($bridge -and $bridge.HasExited) {
            $details = if (Test-Path $stderr) { Get-Content $stderr -Raw } else { "" }
            throw "Python bridge exited with code $($bridge.ExitCode). $details"
        }
        try { $health = Invoke-RestMethod "$base/health" -TimeoutSec 1; break } catch { Start-Sleep -Milliseconds 250 }
    }
    if (-not $health -or -not $health.ok) { throw "IPC health check failed at $base/health." }

$state = Invoke-RestMethod "$base/state"
if (-not $state.script_text) { throw "IPC state does not contain script_text." }
if (-not $state.settings) { throw "IPC state does not contain settings." }

$payload = @{ name = "set_preview"; args = @{ preview_background_mode = "color"; preview_resolution = "360p" } } | ConvertTo-Json
$result = Invoke-RestMethod "$base/command" -Method Post -ContentType "application/json" -Body $payload
if (-not $result.accepted) { throw "IPC command was not accepted." }

    Write-Output ("PASS: bridge health, state, and command endpoints responded. Backend={0}; ScriptWords={1}" -f $state.backend_label, (($state.script_text -split "\s+").Count))
}
finally {
    if ($bridge -and -not $bridge.HasExited) { Stop-Process -Id $bridge.Id -Force }
}
