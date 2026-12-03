# Review the repository as a system: design, scale, deployment, secrets, docs, and security.
# Saves reviews/design-review.md. That file is gitignored.
param(
    [string]$Branch = "main"
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "Invoke-CodifiedReview.ps1")
Invoke-CodifiedReview -Scope design -Branch $Branch -OutputName "design-review.md"
