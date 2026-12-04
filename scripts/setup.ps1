# Developer build, once: make sure .env exists and has what docker compose needs.
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
# No .env yet  -> copies .env.example and fills JWT_SECRET, INTERNAL_SECRET, POSTGRES_PASSWORD with fresh
#                 random values and LLM_PROVIDER=fake. Values are written to .env only, never printed.
# .env exists  -> never edited; lists the settings that are missing or invalid (names only).
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root '.env'

function New-Secret([int]$bytes) {
  $b = New-Object byte[] $bytes
  [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
  -join ($b | ForEach-Object { $_.ToString('x2') })
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Write-Error 'Docker is not installed (Docker Desktop on Windows).' }
cmd /c "docker info >nul 2>&1"  # Windows PowerShell 5.1 turns any stderr line into an error, so ask cmd
if ($LASTEXITCODE -ne 0) { Write-Error 'Docker is installed but not running. Start Docker Desktop and run this again.' }

if (-not (Test-Path $envFile)) {
  $fill = @{ 'JWT_SECRET' = (New-Secret 48); 'INTERNAL_SECRET' = (New-Secret 32); 'POSTGRES_PASSWORD' = (New-Secret 24);
             'LLM_PROVIDER' = 'fake'; 'APP_ENV' = 'development' }
  $lines = Get-Content (Join-Path $root '.env.example') | ForEach-Object {
    $k = ($_ -split '=', 2)[0]
    if ($fill.ContainsKey($k) -and $_ -match '^[A-Z_]+=$') { "$k=$($fill[$k])" } else { $_ }
  }
  Set-Content -Path $envFile -Value $lines -Encoding utf8
  Write-Host 'Created .env with fresh secrets and the practice model (LLM_PROVIDER=fake). Never commit it.'
  exit 0
}

$values = @{}
Get-Content $envFile | Where-Object { $_ -match '^[A-Za-z_][A-Za-z0-9_]*=' } | ForEach-Object {
  $k, $v = $_ -split '=', 2; $values[$k] = $v.Trim().Trim('"').Trim("'")
}
$problems = @()
foreach ($k in 'JWT_SECRET', 'INTERNAL_SECRET', 'POSTGRES_PASSWORD') {
  if (-not $values[$k]) { $problems += "$k is empty" } elseif ($values[$k].Length -lt 32 -and $k -ne 'POSTGRES_PASSWORD') { $problems += "$k is shorter than 32 characters" }
}
$provider = "$($values['LLM_PROVIDER'])".ToLower()
if ($provider -and $provider -notin @('fake', 'real')) { $problems += "LLM_PROVIDER must be fake or real" }
if ($provider -eq 'real' -and (-not $values['LLM_MODEL'] -or -not $values['LLM_API_KEY'])) { $problems += 'LLM_PROVIDER=real needs LLM_MODEL and LLM_API_KEY' }
if ($problems) {
  Write-Host '.env exists but needs attention (it was not changed):'
  $problems | ForEach-Object { Write-Host "  - $_" }
  exit 1
}
Write-Host ".env is ready (model: $(if ($provider) { $provider } else { 'fake (default)' }))."
