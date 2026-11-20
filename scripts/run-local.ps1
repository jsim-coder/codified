$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$venvPython = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    python -m venv .venv
}

& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install -e ".\backend[dev]"

Write-Host "HTML and CSS refresh when the browser reloads. Python auto-reload is not used."
& $venvPython -m codified.static_site
