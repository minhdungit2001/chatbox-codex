param([switch]$NoBrowser)

$ErrorActionPreference = 'Stop'

function Get-DockerEngineType {
    $ErrorActionPreference = 'SilentlyContinue'
    $engineType = & docker.exe info --format '{{.OSType}}' 2>$null
    if ($LASTEXITCODE -eq 0) { return $engineType }
}

function Invoke-Compose {
    & docker.exe compose @args
    if ($LASTEXITCODE -ne 0) {
        throw "docker compose $($args -join ' ') failed (exit $LASTEXITCODE)."
    }
}

function Wait-ChatBoxStatus {
    $deadline = [DateTime]::UtcNow.AddSeconds(45)
    $status = $null
    do {
        try {
            $status = Invoke-RestMethod "$chatBoxUrl/api/status" -TimeoutSec 8 -UseBasicParsing
            if ($status.codex -in @('ready', 'auth', 'sandbox')) { return $status.codex }
        } catch {
            # The port may not be accepting requests yet.
        }
        Start-Sleep -Seconds 2
    } while ([DateTime]::UtcNow -lt $deadline)

    if ($status.codex -eq 'offline') { return 'offline' }
    throw "ChatBox did not respond on $chatBoxUrl/api/status. Check 'docker compose logs app'."
}

try {
    Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
    if (-not (Get-Command docker.exe -ErrorAction SilentlyContinue)) {
        throw 'Docker CLI was not found. Install Docker Desktop and reopen this file.'
    }

    $engineType = Get-DockerEngineType
    if (-not $engineType) {
        $desktopPath = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
        if (Test-Path -LiteralPath $desktopPath -PathType Leaf) {
            Start-Process -FilePath $desktopPath -WindowStyle Hidden
        }
        Write-Host 'Waiting for Docker Desktop to start...'
        $deadline = [DateTime]::UtcNow.AddMinutes(2)
        do {
            Start-Sleep -Seconds 2
            $engineType = Get-DockerEngineType
        } while (-not $engineType -and [DateTime]::UtcNow -lt $deadline)
    }
    if ($engineType -ne 'linux') {
        throw 'Docker Linux Engine is unavailable. Open Docker Desktop in Linux containers mode and try again.'
    }

    $image = Invoke-Compose config --images
    $imageId = & docker.exe image ls --quiet $image
    if ($LASTEXITCODE -ne 0) { throw 'Unable to check the ChatBox Docker image.' }
    if (-not $imageId) {
        Write-Host 'Building the ChatBox image for first use...'
        Invoke-Compose build
    }

    Invoke-Compose up -d
    $origin = Invoke-Compose port app 8000
    if ($origin -notmatch '^127\.0\.0\.1:\d+$') {
        throw 'ChatBox did not publish the expected loopback port.'
    }
    $chatBoxUrl = "http://$origin"
    Write-Host 'Checking Codex readiness...'
    $codexStatus = Wait-ChatBoxStatus
    if ($codexStatus -eq 'auth') {
        Write-Host 'Importing the current Codex CLI sign-in...'
        & (Join-Path $PSScriptRoot 'import-codex-auth.ps1')
        Invoke-Compose restart app
        $codexStatus = Wait-ChatBoxStatus
    }

    if ($codexStatus -ne 'ready') {
        throw "Codex status is '$codexStatus'. See docs/operations/local-docker.md and 'docker compose logs app'."
    }
    Write-Host "ChatBox is ready at $chatBoxUrl"
    if (-not $NoBrowser) { Start-Process $chatBoxUrl }
} catch {
    Write-Host "ChatBox could not start. $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
