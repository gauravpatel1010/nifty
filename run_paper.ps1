param([switch]$Reload)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

if (-not (Test-Path -LiteralPath '.env')) {
    throw 'Missing .env. Copy .env.example to .env and fill in your Upstox credentials first.'
}

$pythonCommand = Get-Command python -ErrorAction Stop
$pythonExe = $pythonCommand.Source
$versionText = & $pythonExe --version 2>&1
if ($LASTEXITCODE -ne 0) { throw 'Could not run the Python executable found on PATH.' }
$version = [version](($versionText -split '\s+')[-1])
if ($version -lt [version]'3.10') {
    throw "Python 3.10 or newer is required. Found $versionText at $pythonExe"
}

if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
    & $pythonExe -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create .venv using $pythonExe." }
}

& '.venv\Scripts\python.exe' -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }

$uvicornArgs = @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000')
if ($Reload) {
    $uvicornArgs += @('--reload', '--reload-dir', 'app',
        '--reload-include=*.py', '--reload-include=*.html')
    Write-Host 'Auto-reload enabled for app Python files and dashboard HTML.'
}
& '.venv\Scripts\python.exe' @uvicornArgs
