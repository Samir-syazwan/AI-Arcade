# Start the whole arcade on this computer, without Docker: gateway, three game services and the Nuxt site.
#
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1            # practice model, SQLite (free)
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1 -RealModel # uses LLM_PROVIDER/key from .env (PAID calls)
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1 -Https     # built site on https://localhost:3100 (TLS,
#        Secure cookies, http://localhost:3180 redirects). Needs runtime\certs: python scripts\make_dev_cert.py
#
# Each part opens in its own window; close the windows to stop. Settings set here override .env for this run
# only (.env is never edited):
#   DATABASE_URL  -> SQLite under runtime\dev  (.env points at the Docker host "postgres", which only exists in Docker)
#   INTERNAL_SECRET -> a fresh random value shared by gateway and services for this run (never printed)
#   LLM_PROVIDER  -> fake (practice model) unless -RealModel
# Then open http://localhost:3100
param([switch]$RealModel, [switch]$Https)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$data = Join-Path $root 'runtime\dev'
New-Item -ItemType Directory -Force $data | Out-Null

$conda = Join-Path $env:USERPROFILE 'anaconda3\envs\arcade\python.exe'
if (-not (Test-Path $conda)) { $conda = (Get-Command python).Source }
$kitchenPy = Join-Path $root 'services\kitchen\.venv\Scripts\python.exe'
$quizPy = Join-Path $root 'services\quiz\.venv\Scripts\python.exe'
foreach ($p in @($conda, $kitchenPy, $quizPy)) {
  if (-not (Test-Path $p)) { Write-Error "Missing Python environment: $p" }
}

$busy = @(3100, 8300, 8301, 8302, 8303) | Where-Object { Get-NetTCPConnection -LocalPort $_ -State Listen -ErrorAction SilentlyContinue }
if ($busy) { Write-Error "Port(s) already in use: $($busy -join ', '). Close whatever is using them first." }

$bytes = New-Object byte[] 32
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$env:INTERNAL_SECRET = -join ($bytes | ForEach-Object { $_.ToString('x2') })

$sqlitePath = ($data -replace '\\', '/')
$env:PYTHONPATH = "$root;$root\services"
$env:PYTHONIOENCODING = 'utf-8'
$env:APP_ENV = 'development'
$env:DATABASE_URL = "sqlite:///$sqlitePath/arcade.db"
$env:MYSTERY_DB = "$sqlitePath/mystery.db"
$env:KITCHEN_DB = "$sqlitePath/kitchen.db"
$env:RATE_LIMIT_BACKEND = 'memory'
# Password-reset mail: through a local Mailpit (inbox at http://localhost:8025) when one is listening on 1025,
# otherwise kept in memory (reset links cannot be opened then). Start one with:
#   docker run -d --name arcade-mailpit -p 127.0.0.1:1025:1025 -p 127.0.0.1:8025:8025 axllent/mailpit:v1.27
# A real mail server in .env (for example Gmail with an app password) wins: the services then read MAIL_* from .env.
$envMailHost = ''
$envFile = Join-Path $root '.env'
if (Test-Path $envFile) {
  $line = Get-Content $envFile | Where-Object { $_ -match '^\s*MAIL_HOST\s*=' } | Select-Object -Last 1
  if ($line) { $envMailHost = ($line -split '=', 2)[1].Trim().Trim('"').Trim("'") }
}
if ($envMailHost -and $envMailHost -notin @('127.0.0.1', 'localhost', '::1', 'mailpit')) {
  foreach ($k in 'MAIL_BACKEND', 'MAIL_HOST', 'MAIL_PORT', 'MAIL_USERNAME', 'MAIL_PASSWORD', 'MAIL_USE_TLS', 'MAIL_FROM') {
    Remove-Item "Env:$k" -ErrorAction SilentlyContinue
  }
  Write-Host "Reset mails use the mail server from .env ($envMailHost)"
} elseif (Get-NetTCPConnection -LocalPort 1025 -State Listen -ErrorAction SilentlyContinue) {
  $env:MAIL_BACKEND = 'smtp'; $env:MAIL_HOST = '127.0.0.1'; $env:MAIL_PORT = '1025'
  $env:MAIL_USERNAME = ''; $env:MAIL_PASSWORD = ''; $env:MAIL_USE_TLS = 'false'
  Write-Host 'Reset mails go to Mailpit: http://localhost:8025'
} else {
  $env:MAIL_BACKEND = 'memory'
  Write-Host 'No Mailpit on port 1025: reset mails stay in memory. See the comment in scripts\dev.ps1 to start one.'
}
$site = $(if ($Https) { 'https://localhost:3100' } else { 'http://localhost:3100' })
$env:COOKIE_SECURE = $(if ($Https) { 'true' } else { 'false' })
$env:TRUSTED_PROXIES = '127.0.0.1,::1'
$env:ALLOWED_ORIGINS = $site
$env:SITE_URL = $site
$env:NUXT_GATEWAY_URL = 'http://127.0.0.1:8300'
$env:NUXT_TRUSTED_PROXIES = ''
if ($RealModel) {
  Write-Warning 'Real model selected: every game action makes PAID model calls (harness caps: see HARNESS.md).'
} else {
  $env:LLM_PROVIDER = 'fake'
  $env:FAKE_MODE = 'ok'
}

function Start-Part([string]$title, [string]$dir, [string]$command) {
  $cmd = "`$host.UI.RawUI.WindowTitle = 'arcade: $title'; Set-Location '$dir'; $command"
  Start-Process powershell -ArgumentList '-NoExit', '-Command', $cmd | Out-Null
}

Start-Part 'mystery' $root "& '$conda' -m uvicorn mystery.main:app --host 127.0.0.1 --port 8301"
Start-Part 'kitchen' $root "& '$kitchenPy' -m uvicorn kitchen.main:app --host 127.0.0.1 --port 8302"
Start-Part 'quiz' $root "& '$quizPy' -m uvicorn quiz.main:app --host 127.0.0.1 --port 8303"
Start-Part 'gateway' $root "& '$conda' -m uvicorn gateway.main:app --host 127.0.0.1 --port 8300"
if ($Https) {
  if (-not (Test-Path (Join-Path $root 'runtime\certs\localhost.pem'))) {
    throw 'No TLS certificate yet. Run: python scripts\make_dev_cert.py (from the repository root).'
  }
  Start-Part 'site' (Join-Path $root 'frontend') 'npx nuxt build; npm run start:https'
} else {
  Start-Part 'site' (Join-Path $root 'frontend') 'npm run dev'
}

Write-Host "Started. Open $site (the site window shows when Nuxt is ready)."
Write-Host ("Model: " + ($(if ($RealModel) { 'REAL (paid)' } else { 'practice (free)' })) + "   Data: $data")
