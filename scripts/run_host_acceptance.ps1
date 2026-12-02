param(
    [string]$OutputDir = "artifacts/local-validation"
)
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot
Write-Host "EUV Workbench host acceptance"
Write-Host "Repository: $RepoRoot"
python --version
node --version
python -m pip install --upgrade pip
python -m pip install -r requirements-host-acceptance.txt
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python scripts/validate_workbench.py --output-dir $OutputDir
exit $LASTEXITCODE
