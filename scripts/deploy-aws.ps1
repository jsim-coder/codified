$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$bash = Get-Command bash -ErrorAction SilentlyContinue
if (-not $bash) {
    throw "Git Bash is required. Install Git for Windows, then run this script again."
}

& bash (Join-Path $root "scripts\deploy-site.sh")
if ($LASTEXITCODE -ne 0) {
    throw "Deploy failed with exit code $LASTEXITCODE."
}
