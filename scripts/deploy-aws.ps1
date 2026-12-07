$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$gitBash = @(
    "$env:ProgramFiles\Git\bin\bash.exe",
    "${env:ProgramFiles(x86)}\Git\bin\bash.exe"
) | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
if (-not $gitBash) {
    $command = Get-Command bash -ErrorAction SilentlyContinue
    if ($command -and $command.Source -notmatch '\\WindowsApps\\') {
        $gitBash = $command.Source
    }
}
if (-not $gitBash) {
    throw "Git Bash is required. Install Git for Windows, then run this script again."
}

& $gitBash (Join-Path $root "scripts\deploy-site.sh")
if ($LASTEXITCODE -ne 0) {
    throw "Deploy failed with exit code $LASTEXITCODE."
}
