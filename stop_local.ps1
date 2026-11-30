$ErrorActionPreference = "SilentlyContinue"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$allProcesses = @(Get-CimInstance Win32_Process)
$processes = @($allProcesses | Where-Object {
    $_.ProcessId -ne $PID -and $_.CommandLine -and $_.CommandLine.Contains($root)
})
$ids = [System.Collections.Generic.HashSet[int]]::new()
foreach ($process in $processes) {
    $ids.Add([int]$process.ProcessId) | Out-Null
}
do {
    $added = $false
    foreach ($process in $allProcesses) {
        if ($ids.Contains([int]$process.ParentProcessId) -and $ids.Add([int]$process.ProcessId)) {
            $added = $true
        }
    }
} while ($added)
foreach ($id in ($ids | Sort-Object -Descending)) {
    Stop-Process -Id $id -Force
}

docker stop adminhelp-livekit | Out-Null
Write-Host "AdminHelp services stopped."
