# Review the latest commit on main, or pass -Base to start the comparison earlier.
# Saves reviews/code-review.md. That file is gitignored.
param(
    [string]$Branch = "main",
    [string]$Base = ""
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "Invoke-CodifiedReview.ps1")
Invoke-CodifiedReview -Scope diff -Branch $Branch -Base $Base -OutputName "code-review.md"
