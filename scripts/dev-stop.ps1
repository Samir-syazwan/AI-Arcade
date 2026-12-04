# Stops everything scripts\dev.ps1 started, in one go:
#   powershell -ExecutionPolicy Bypass -File scripts\dev-stop.ps1
# Only arcade processes are stopped: a process listening on 3100 or 8300-8303 is stopped only if its command
# line is one of ours (uvicorn gateway/mystery/kitchen/quiz, or Nuxt in this folder). Other programs are left alone.
# Then the "arcade: ..." windows that dev.ps1 opened are closed. Data in runtime\dev is kept.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$ports = 3100, 8300, 8301, 8302, 8303
$ours = 'uvicorn (gateway|mystery|kitchen|quiz)\.main:app|nuxt|nuxi'

$stopped = 0
$listeners = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $ports -contains $_.LocalPort }
foreach ($procId in ($listeners | Select-Object -ExpandProperty OwningProcess -Unique)) {
  $p = Get-CimInstance Win32_Process -Filter "ProcessId=$procId" -ErrorAction SilentlyContinue
  if (-not $p) { continue }
  $cmd = [string]$p.CommandLine
  $isOurs = ($cmd -match $ours) -and (($cmd -match 'uvicorn') -or ($cmd -like "*$root*"))
  if ($isOurs) {
    # Stop the whole tree (npm -> node -> nuxt, or the uvicorn reloader and its worker).
    & taskkill.exe /PID $procId /T /F | Out-Null
    $stopped++
  } else {
    Write-Warning "Port in use by another program (PID $procId), left running: $($p.Name)"
  }
}

$windows = Get-Process powershell, pwsh -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -like 'arcade:*' }
foreach ($w in $windows) { Stop-Process -Id $w.Id -Force -ErrorAction SilentlyContinue }

Write-Host "Stopped $stopped arcade server(s) and closed $(@($windows).Count) window(s)."
