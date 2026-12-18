$ErrorActionPreference = 'Stop'

$listenerIds = @(Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique)
if (-not $listenerIds.Count) {
    Write-Host 'No application is listening on port 8000.' -ForegroundColor Yellow
    exit 0
}

$stopped = @{}
foreach ($listenerId in $listenerIds) {
    $current = Get-CimInstance Win32_Process -Filter "ProcessId = $listenerId"
    $appRoot = $null
    $visited = @{}
    while ($current -and -not $visited.ContainsKey([int]$current.ProcessId)) {
        $visited[[int]$current.ProcessId] = $true
        if ($current.CommandLine -match '(?i)uvicorn.*app\.main:app') {
            $appRoot = $current
        }
        if (-not $current.ParentProcessId) { break }
        $current = Get-CimInstance Win32_Process -Filter "ProcessId = $($current.ParentProcessId)" -ErrorAction SilentlyContinue
    }

    if (-not $appRoot) {
        # The app can run in a different Windows session, where CIM hides its
        # command line. The user has confirmed this project owns port 8000.
        Write-Host "Could not read the owner command line; stopping the listener tree on port 8000 (PID $listenerId)." -ForegroundColor Yellow
        & "$env:SystemRoot\System32\taskkill.exe" /PID $listenerId /T /F
        continue
    }
    if ($stopped.ContainsKey([int]$appRoot.ProcessId)) { continue }
    $stopped[[int]$appRoot.ProcessId] = $true
    Write-Host "Stopping NIFTY paper app process tree (PID $($appRoot.ProcessId))..." -ForegroundColor Cyan
    & "$env:SystemRoot\System32\taskkill.exe" /PID $appRoot.ProcessId /T /F
}

Start-Sleep -Seconds 1
$remaining = @(Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue)
if ($remaining.Count) {
    Write-Host 'Port 8000 is still listening. Check the owner PID shown above.' -ForegroundColor Red
    $remaining | Select-Object LocalAddress, LocalPort, OwningProcess | Format-Table -AutoSize
} else {
    Write-Host 'NIFTY paper app stopped; port 8000 is clear.' -ForegroundColor Green
}
