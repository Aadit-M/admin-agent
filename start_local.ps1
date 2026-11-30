$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker is not installed or is not available on PATH."
}

$secretLine = Get-Content ".env" | Where-Object { $_ -match "^LIVEKIT_API_SECRET=" } | Select-Object -First 1
if (-not $secretLine) {
    throw "LIVEKIT_API_SECRET is missing from .env."
}
$secret = ($secretLine -replace "^LIVEKIT_API_SECRET=", "").Trim()
if (-not $secret) {
    throw "LIVEKIT_API_SECRET is empty in .env."
}

$containerName = "adminhelp-livekit"
$container = docker ps -a --filter "name=^/$containerName$" --format "{{.Names}}"
$needsCreate = -not $container
if (-not $needsCreate) {
    $inspection = docker inspect $containerName | ConvertFrom-Json
    $command = $inspection[0].Config.Cmd -join " "
    $needsCreate = $command -notmatch "--node-ip\s+127\.0\.0\.1"
    if ($needsCreate) {
        docker rm -f $containerName | Out-Null
    }
}

if ($needsCreate) {
    $envFile = Join-Path $env:TEMP "adminhelp-livekit.env"
    try {
        Set-Content -LiteralPath $envFile -Value ("LIVEKIT_KEYS=devkey: " + $secret) -NoNewline
        docker run -d --name $containerName --env-file $envFile `
            -p 7880:7880 -p 7881:7881 -p 7882:7882/udp `
            livekit/livekit-server --dev --bind 0.0.0.0 --node-ip 127.0.0.1 | Out-Null
    } finally {
        if (Test-Path -LiteralPath $envFile) {
            Remove-Item -LiteralPath $envFile -Force
        }
    }
} else {
    $running = docker inspect -f "{{.State.Running}}" $containerName
    if ($running -ne "true") {
        docker start $containerName | Out-Null
    }
}

function Assert-PortFreeOrOurs($port) {
    $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $conn) { return }
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$($conn.OwningProcess)"
    if ($proc.CommandLine -and -not $proc.CommandLine.Contains($root)) {
        throw "Port $port is already used by another project (PID $($proc.ProcessId): $($proc.CommandLine)). Stop it first, then re-run."
    }
}
Assert-PortFreeOrOurs 8000
Assert-PortFreeOrOurs 5173

$logDir = Join-Path $env:TEMP "adminhelp"
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$python = Join-Path $root "venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    throw "Python environment not found at $python."
}

if (-not (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $python -ArgumentList "-m", "uvicorn", "app:app", "--reload" `
        -WorkingDirectory $root `
        -RedirectStandardOutput (Join-Path $logDir "backend.out.log") `
        -RedirectStandardError (Join-Path $logDir "backend.err.log") `
        -WindowStyle Hidden | Out-Null
}

if (-not (Get-CimInstance Win32_Process | Where-Object {
    $_.CommandLine -and $_.CommandLine.Contains("$root\voice_agent.py")
})) {
    Start-Process -FilePath $python -ArgumentList "voice_agent.py", "dev" `
        -WorkingDirectory $root `
        -RedirectStandardOutput (Join-Path $logDir "worker.out.log") `
        -RedirectStandardError (Join-Path $logDir "worker.err.log") `
        -WindowStyle Hidden | Out-Null
}

$frontend = Join-Path $root "frontend"
if (-not (Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath "npm.cmd" -ArgumentList "run", "dev" `
        -WorkingDirectory $frontend `
        -RedirectStandardOutput (Join-Path $logDir "frontend.out.log") `
        -RedirectStandardError (Join-Path $logDir "frontend.err.log") `
        -WindowStyle Hidden | Out-Null
}

Start-Sleep -Seconds 5
$health = Invoke-RestMethod "http://127.0.0.1:8000/api/health"
if ($health.status -ne "ok") {
    throw "The backend did not become healthy."
}
$frontendResponse = Invoke-WebRequest "http://localhost:5173/" -UseBasicParsing
if ($frontendResponse.StatusCode -ne 200) {
    throw "The frontend did not become ready."
}

Write-Host "AdminHelp is running at http://localhost:5173/"
Write-Host "LiveKit uses fixed localhost WebRTC addressing; no Wi-Fi IP is required."
