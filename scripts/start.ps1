# Developer build: start everything (8 containers) and wait until all are healthy.
#   powershell -ExecutionPolicy Bypass -File scripts\start.ps1
$ErrorActionPreference = 'Continue'  # docker writes progress to stderr; success is read from exit codes
$root = Split-Path -Parent $PSScriptRoot
& (Join-Path $PSScriptRoot 'setup.ps1'); if ($LASTEXITCODE -ne 0) { exit 1 }
Push-Location $root
try {
  docker compose up -d --build --wait --wait-timeout 300
  if ($LASTEXITCODE -ne 0) { docker compose ps; Write-Host 'Some containers are not healthy: see docker compose logs <service>.'; exit 1 }
  docker compose ps --format 'table {{.Service}}\t{{.Status}}\t{{.Ports}}'
  Write-Host "`nOpen http://localhost:3100   (password-reset mails: http://localhost:8025)"
} finally { Pop-Location }
