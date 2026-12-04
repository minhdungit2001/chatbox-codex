param(
    [string]$AuthPath
)

$ErrorActionPreference = 'Stop'
if (-not $AuthPath) {
    $codexHomePath = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
    $AuthPath = Join-Path $codexHomePath 'auth.json'
}

$authFile = Get-Item -LiteralPath $AuthPath
if ($authFile.PSIsContainer -or $authFile.Length -eq 0) {
    throw 'Provide a nonempty Codex CLI auth.json file.'
}

$startInfo = [System.Diagnostics.ProcessStartInfo]::new()
$startInfo.FileName = (Get-Command docker.exe -ErrorAction Stop).Source
$startInfo.Arguments = 'compose run --rm -T --entrypoint python app /app/docker/import_auth.py'
$startInfo.WorkingDirectory = Split-Path -Parent $PSScriptRoot
$startInfo.UseShellExecute = $false
$startInfo.RedirectStandardInput = $true
$process = [System.Diagnostics.Process]::Start($startInfo)
try {
    $inputFile = [System.IO.File]::OpenRead($authFile.FullName)
    try {
        $inputFile.CopyTo($process.StandardInput.BaseStream)
    } finally {
        $inputFile.Dispose()
        $process.StandardInput.Close()
    }
    $process.WaitForExit()
    if ($process.ExitCode -ne 0) {
        throw "Codex authentication import failed (exit $($process.ExitCode))."
    }
} finally {
    $process.Dispose()
}
