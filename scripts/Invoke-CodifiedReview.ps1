$ErrorActionPreference = "Stop"
$script:CodifiedRoot = Split-Path -Parent $PSScriptRoot

function Invoke-CodifiedReview {
    param(
        [Parameter(Mandatory = $true)]
        [ValidateSet("diff", "design")]
        [string]$Scope,

        [string]$Branch = "main",

        [string]$Base = "",

        [Parameter(Mandatory = $true)]
        [string]$OutputName
    )

    if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
        throw "GitHub CLI (gh) is required. Install it and run gh auth login."
    }

    Set-Location $script:CodifiedRoot

    $local = git rev-parse $Branch 2>$null
    $remote = git rev-parse "origin/$Branch" 2>$null
    if ($local -and $remote -and $local -ne $remote) {
        Write-Warning "Local $Branch differs from origin/$Branch. The review runs against origin/$Branch."
    }

    $started = [DateTimeOffset]::UtcNow
    $runArgs = @(
        "workflow", "run", "code-review.yml",
        "--ref", $Branch,
        "-f", "scope=$Scope"
    )
    if ($Base) {
        $runArgs += @("-f", "base=$Base")
    }
    & gh @runArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Could not start the Code review workflow."
    }

    $run = Wait-CodifiedReviewRun -Started $started -Branch $Branch
    Write-Host "Waiting for $($run.url)"
    & gh run watch $run.databaseId --exit-status
    $reviewExit = $LASTEXITCODE

    $artifact = if ($Scope -eq "design") { "design-review" } else { "code-review" }
    $saved = Save-CodifiedReview -RunId $run.databaseId -Artifact $artifact -OutputName $OutputName
    Write-Host "Saved $saved"
    if ($reviewExit -ne 0) {
        Write-Warning "The review reported findings or did not finish. The markdown was still saved."
        exit $reviewExit
    }
}

function Wait-CodifiedReviewRun {
    param(
        [DateTimeOffset]$Started,
        [string]$Branch
    )

    $deadline = (Get-Date).AddMinutes(3)
    do {
        Start-Sleep -Seconds 4
        $runs = gh run list --workflow code-review.yml --event workflow_dispatch --branch $Branch --limit 8 --json databaseId,createdAt,url,status | ConvertFrom-Json
        foreach ($run in $runs) {
            $created = [DateTimeOffset]::Parse($run.createdAt)
            if ($created -ge $Started.AddSeconds(-20)) {
                return $run
            }
        }
    } while ((Get-Date) -lt $deadline)

    throw "The Code review workflow did not appear. Check Actions for a queued run."
}

function Save-CodifiedReview {
    param(
        [long]$RunId,
        [string]$Artifact,
        [string]$OutputName
    )

    $temp = Join-Path $env:TEMP "codified-review-$RunId"
    if (Test-Path $temp) {
        Remove-Item -Recurse -Force $temp
    }
    New-Item -ItemType Directory -Force -Path $temp | Out-Null
    & gh run download $RunId --name $Artifact --dir $temp
    if ($LASTEXITCODE -ne 0) {
        throw "Could not download the $Artifact artifact from run $RunId."
    }

    $downloaded = Get-ChildItem -Path $temp -Filter *.md -Recurse | Select-Object -First 1
    if (-not $downloaded) {
        throw "Run $RunId did not contain a markdown review."
    }

    $reviews = Join-Path $script:CodifiedRoot "reviews"
    New-Item -ItemType Directory -Force -Path $reviews | Out-Null
    $destination = Join-Path $reviews $OutputName
    Copy-Item -Path $downloaded.FullName -Destination $destination -Force
    return $destination
}
