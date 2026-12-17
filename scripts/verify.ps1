param([string]$BaseUrl = 'http://localhost:8080')
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$script:passed = 0
$script:failed = 0
function Check($Name, [scriptblock]$Action) {
    try {
        & $Action
        $script:passed++
        Write-Host "[PASS] $Name" -ForegroundColor Green
    } catch {
        $script:failed++
        Write-Host "[FAIL] $Name" -ForegroundColor Red
    }
}
function Assert($Condition) { if (-not $Condition) { throw 'Check failed' } }
Check 'Docker Engine available' { docker info 2>$null | Out-Null; Assert ($LASTEXITCODE -eq 0) }
Check 'Compose configuration valid' { docker compose config --quiet 2>$null; Assert ($LASTEXITCODE -eq 0) }
Check 'PostgreSQL running and healthy' {
    $id = docker compose ps -q postgres
    Assert (($LASTEXITCODE -eq 0) -and $id)
    $status = docker inspect --format '{{.State.Status}} {{.State.Health.Status}}' $id
    Assert (($LASTEXITCODE -eq 0) -and ($status -eq 'running healthy'))
}
Check 'Keycloak container running' {
    $id = docker compose ps -q keycloak
    Assert (($LASTEXITCODE -eq 0) -and $id)
    $status = docker inspect --format '{{.State.Status}}' $id
    Assert (($LASTEXITCODE -eq 0) -and ($status -eq 'running'))
}
Check 'OIDC discovery and expected issuer' {
    $issuer = "$($BaseUrl.TrimEnd('/'))/realms/master"
    $metadata = Invoke-RestMethod -Uri "$issuer/.well-known/openid-configuration" -TimeoutSec 15
    Assert (($metadata.issuer -ceq $issuer) -and $metadata.authorization_endpoint -and $metadata.token_endpoint -and $metadata.jwks_uri)
}
Check 'PostgreSQL named volume mounted' {
    $id = docker compose ps -q postgres
    Assert (($LASTEXITCODE -eq 0) -and $id)
    $raw = docker inspect --format '{{json .Mounts}}' $id
    Assert ($LASTEXITCODE -eq 0)
    $mounts = $raw | ConvertFrom-Json
    $match = @($mounts | Where-Object { $_.Type -eq 'volume' -and $_.Destination -eq '/var/lib/postgresql/data' -and $_.Name -like '*postgres_data' -and $_.RW })
    Assert ($match.Count -eq 1)
}
Write-Host "Verification: $script:passed passed, $script:failed failed"
Write-Host 'Manual checks still required: permanent admin login and data persistence after recreation.'
if ($script:failed -gt 0) { exit 1 }
exit 0
