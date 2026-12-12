$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
python -m venv .venv
.\.venv\Scripts\python -m pip install -q -e ".[dev]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
if (-not (Test-Path models.json)) { Copy-Item models.example.json models.json }
if (Get-Command npm -ErrorAction SilentlyContinue) { Push-Location frontend; npm install --silent; if ($LASTEXITCODE -ne 0) { throw "npm install failed" }; npm run build; if ($LASTEXITCODE -ne 0) { throw "dashboard build failed" }; Pop-Location } else { Write-Host "npm not found: dashboard not built (API still works)" }
Write-Host "Setup done. Edit .env and models.json, then: .\.venv\Scripts\python -m factoryx  (dashboard + API on http://127.0.0.1:8700)"
