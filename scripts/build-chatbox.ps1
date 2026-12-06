param([Parameter(Mandatory)][ValidateSet('Backend', 'Frontend')][string]$Component)

$ErrorActionPreference = 'Stop'
try {
    Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
    Write-Host "Building ChatBox after $Component changes (backend and frontend share one image)..."
    & docker.exe compose up -d --build
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose failed (exit $LASTEXITCODE)." }
    & (Join-Path $PSScriptRoot 'start-chatbox.ps1') -NoBrowser
    if ($LASTEXITCODE -ne 0) { throw 'ChatBox readiness check failed.' }
} catch {
    Write-Host "ChatBox build failed. $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
