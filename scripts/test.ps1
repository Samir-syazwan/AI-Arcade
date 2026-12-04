# Run every test. Without -Docker: unit, service and live tests plus the eval gate (practice model, free).
# With -Docker: also start the Docker build and smoke-test it from the outside.
#   powershell -ExecutionPolicy Bypass -File scripts\test.ps1 [-Docker]
param([switch]$Docker)
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $env:USERPROFILE 'anaconda3\envs\arcade\python.exe'
if (-not (Test-Path $py)) { $py = (Get-Command python).Source }
$failed = @()
function Step([string]$name, [scriptblock]$run) {
  Write-Host "`n=== $name ==="
  & $run
  if ($LASTEXITCODE -ne 0) { $script:failed += $name }
}
Push-Location $root
$env:LLM_PROVIDER = 'fake'
Step 'root tests' { & $py -m pytest }
Step 'mystery tests' { Push-Location services\mystery; & $py -m pytest; Pop-Location }
Step 'kitchen tests' { Push-Location services\kitchen; & .\.venv\Scripts\python.exe -m pytest; Pop-Location }
Step 'quiz tests' { Push-Location services\quiz; & .\.venv\Scripts\python.exe -m pytest; Pop-Location }
$env:ARCADE_INTEGRATION = '1'
Step 'live tests' { & $py -m pytest gateway/tests/test_integration.py reporting/tests evals/tests }
Remove-Item Env:ARCADE_INTEGRATION
Step 'eval gate' { & $py evals/run.py --model fake --no-save }
Step 'frontend tests' { Push-Location frontend; npm test; Pop-Location }
if ($Docker) {
  Step 'docker start' { & (Join-Path $PSScriptRoot 'start.ps1') }
  Step 'docker smoke' { & $py scripts/docker_smoke.py }
}
Pop-Location
if ($failed) { Write-Host "`nFAILED: $($failed -join ', ')"; exit 1 }
Write-Host "`nAll test steps passed."
