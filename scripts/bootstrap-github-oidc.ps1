$ErrorActionPreference = "Stop"
if (Get-Variable -Name PSNativeCommandUseErrorActionPreference -ErrorAction SilentlyContinue) {
    $PSNativeCommandUseErrorActionPreference = $false
}
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$roleName = "codified-github-deploy"
$providerHost = "token.actions.githubusercontent.com"
$providerUrl = "https://$providerHost"

aws sts get-caller-identity --output text | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "AWS credentials are not available. Sign in with an identity that can create IAM roles, then run this script again."
}
$account = (aws sts get-caller-identity --query Account --output text).Trim()
if ($LASTEXITCODE -ne 0 -or $account -notmatch "^\d{12}$") {
    throw "Could not read the AWS account id."
}

$remote = git remote get-url origin
if ($remote -notmatch "github\.com[:/](?<owner>[^/]+)/(?<repo>[^/.]+)") {
    throw "origin is not a GitHub repository URL, so a GitHub Actions trust policy cannot be written."
}
$repository = "$($Matches.owner)/$($Matches.repo)"

$zoneName = if ($env:CODIFIED_DOMAIN) { "$($env:CODIFIED_DOMAIN)." } else { "codified.com.au." }
$zonesJson = aws route53 list-hosted-zones-by-name --dns-name $zoneName --output json
if ($LASTEXITCODE -ne 0) {
    throw "Route 53 lookup failed for $zoneName"
}
$zone = ($zonesJson | ConvertFrom-Json).HostedZones |
    Where-Object { $_.Name -eq $zoneName -and -not $_.Config.PrivateZone } |
    Select-Object -First 1
if (-not $zone) {
    throw "No public hosted zone named $zoneName in this account. Create nothing until that zone exists."
}
$zoneId = $zone.Id -replace "^/hostedzone/", ""

$providerArn = "$(aws iam list-open-id-connect-providers --query "OpenIDConnectProviderList[?ends_with(Arn, '$providerHost')].Arn" --output text)".Trim()
if ($LASTEXITCODE -ne 0) {
    throw "Could not list IAM OIDC providers."
}
if (-not $providerArn -or $providerArn -eq "None") {
    aws iam create-open-id-connect-provider `
        --url $providerUrl `
        --client-id-list sts.amazonaws.com `
        --thumbprint-list 6938fd4d98bab03faadb97b34396831e3780aea1 1c58a3a8518e8759bf075b76b750d4f2df264fcd | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Could not create the GitHub OIDC provider."
    }
    $providerArn = "arn:aws:iam::${account}:oidc-provider/$providerHost"
    Write-Host "Created GitHub OIDC provider."
} else {
    Write-Host "GitHub OIDC provider already exists."
}

$trust = @{
    Version = "2012-10-17"
    Statement = @(
        @{
            Effect = "Allow"
            Principal = @{ Federated = $providerArn }
            Action = "sts:AssumeRoleWithWebIdentity"
            Condition = @{
                StringEquals = @{
                    "$providerHost`:aud" = "sts.amazonaws.com"
                    "$providerHost`:sub" = "repo:${repository}:ref:refs/heads/main"
                }
            }
        }
    )
} | ConvertTo-Json -Depth 6

$policyTemplate = Get-Content -Raw (Join-Path $root "infrastructure\github-deploy-policy.json")
$policy = $policyTemplate.Replace("__ACCOUNT_ID__", $account).Replace("__HOSTED_ZONE_ID__", $zoneId)
if ($policy -match "__ACCOUNT_ID__|__HOSTED_ZONE_ID__") {
    throw "Deploy policy still contains placeholders."
}

$tempTrust = Join-Path $env:TEMP "codified-trust.json"
$tempPolicy = Join-Path $env:TEMP "codified-deploy-policy.json"
$trustUri = "file://" + ($tempTrust -replace "\\", "/")
$policyUri = "file://" + ($tempPolicy -replace "\\", "/")
try {
    Set-Content -Path $tempTrust -Value $trust -Encoding ascii
    Set-Content -Path $tempPolicy -Value $policy -Encoding ascii

    $savedPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    aws iam get-role --role-name $roleName --query "Role.Arn" --output text 2>$null | Out-Null
    $roleExists = $LASTEXITCODE -eq 0
    $ErrorActionPreference = $savedPreference
    if (-not $roleExists) {
        aws iam create-role `
            --role-name $roleName `
            --assume-role-policy-document $trustUri `
            --description "GitHub Actions deploy for codified main" `
            --max-session-duration 3600 | Out-Null
        if ($LASTEXITCODE -ne 0) {
            throw "Could not create $roleName."
        }
        Write-Host "Created role $roleName."
    } else {
        aws iam update-assume-role-policy --role-name $roleName --policy-document $trustUri | Out-Null
        if ($LASTEXITCODE -ne 0) {
            throw "Could not update the trust policy for $roleName."
        }
        Write-Host "Updated trust policy for $roleName."
    }

    aws iam put-role-policy `
        --role-name $roleName `
        --policy-name deploy `
        --policy-document $policyUri | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Could not attach the deploy policy to $roleName."
    }
} finally {
    Remove-Item -Force -ErrorAction SilentlyContinue $tempTrust, $tempPolicy
}

$roleArn = "arn:aws:iam::${account}:role/${roleName}"
Write-Host "GitHub repository: $repository"
Write-Host "Deploy role: $roleArn"
Write-Host "In GitHub, open Settings, Secrets and variables, Actions, Variables, and set AWS_DEPLOY_ROLE_ARN to that role ARN."
Write-Host "Only pushes and manual runs on main can assume it. No access keys were created."
