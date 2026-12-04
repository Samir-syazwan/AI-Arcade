# Developer build: stop and remove the containers. Player data stays in the named volumes.
#   powershell -ExecutionPolicy Bypass -File scripts\stop.ps1          # keep data
#   powershell -ExecutionPolicy Bypass -File scripts\stop.ps1 -Wipe    # also delete the volumes (all accounts and games)
param([switch]$Wipe)
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
  if ($Wipe) { docker compose down --volumes; Write-Host 'Stopped and deleted all data volumes.' }
  else { docker compose down; Write-Host 'Stopped. Data kept (use -Wipe to delete it).' }
} finally { Pop-Location }
