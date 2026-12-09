param([int]$Port = 8765)

$ErrorActionPreference = "Stop"
$base = "http://127.0.0.1:$Port"
$health = Invoke-RestMethod "$base/health"
if (-not $health.ok) { throw "IPC health check failed." }

$state = Invoke-RestMethod "$base/state"
if (-not $state.script_text) { throw "IPC state does not contain script_text." }
if (-not $state.settings) { throw "IPC state does not contain settings." }

$payload = @{ name = "set_preview"; args = @{ preview_background_mode = "color"; preview_resolution = "360p" } } | ConvertTo-Json
$result = Invoke-RestMethod "$base/command" -Method Post -ContentType "application/json" -Body $payload
if (-not $result.accepted) { throw "IPC command was not accepted." }

Write-Output ("PASS: bridge health, state, and command endpoints responded. Backend={0}; ScriptWords={1}" -f $state.backend_label, (($state.script_text -split "\s+").Count))
