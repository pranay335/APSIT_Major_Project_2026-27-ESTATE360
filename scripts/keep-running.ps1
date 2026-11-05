# Keeps the Estate360 dev stack up: backend (8000), front end (5174), the ngrok tunnel to the backend (emailed links)
# and the Cloudflare tunnel to the front end (the share link). Every 15 seconds each one is checked, and any that has
# died or stopped answering is restarted. While this script runs the computer is also kept from idle-sleeping.
#
#   powershell -ExecutionPolicy Bypass -File scripts\keep-running.ps1
#
# Logs: scripts\logs\keep-running.log   The current share link: scripts\logs\share-url.txt
# Note: a Cloudflare quick tunnel gets a NEW random address each time it is restarted; the file above always has the latest.
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $PSScriptRoot "logs"
New-Item -ItemType Directory -Force $logDir | Out-Null
$log = Join-Path $logDir "keep-running.log"
$urlFile = Join-Path $logDir "share-url.txt"
$cfLog = Join-Path $logDir "cloudflared.log"

# One watchdog only.
$mutex = New-Object System.Threading.Mutex($false, "Global\Estate360KeepRunning")
if (-not $mutex.WaitOne(0)) { Write-Host "Already running."; exit 0 }

Add-Type -Namespace Win -Name Power -MemberDefinition '[System.Runtime.InteropServices.DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint f);'
function Stay-Awake { [void][Win.Power]::SetThreadExecutionState(0x80000001) }   # ES_CONTINUOUS | ES_SYSTEM_REQUIRED

function Say($m) { "$(Get-Date -Format 's')  $m" | Add-Content $log }

function Up-Http($url) {
    try { return (Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 8).StatusCode -lt 500 } catch { return $false }
}
function Kill-Port($port) {
    Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
}

function Start-Backend {
    Say "backend: starting"
    Kill-Port 8000
    Start-Process -FilePath (Join-Path $root "backend\.venv\Scripts\python.exe") -ArgumentList "-m", "uvicorn", "app.main:app", "--port", "8000" `
        -WorkingDirectory (Join-Path $root "backend") -WindowStyle Hidden
}
function Start-Frontend {
    Say "frontend: starting"
    Kill-Port 5174
    Start-Process -FilePath "npm.cmd" -ArgumentList "run", "dev", "--", "--port", "5174" -WorkingDirectory (Join-Path $root "frontend") -WindowStyle Hidden
}
function Start-Ngrok {
    Say "ngrok: starting"
    Get-Process ngrok -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Process -FilePath "ngrok" -ArgumentList "http", "8000", "--log=stdout" -WindowStyle Hidden
}
function Start-Cloudflare {
    Say "cloudflared: starting"
    Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force
    Remove-Item $cfLog -ErrorAction SilentlyContinue
    $exe = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
    if (-not $exe) { $exe = "C:\Program Files (x86)\cloudflared\cloudflared.exe" }
    Start-Process -FilePath $exe -ArgumentList "tunnel", "--url", "http://localhost:5174", "--no-autoupdate", "--logfile", $cfLog -WindowStyle Hidden
    foreach ($i in 1..20) {
        Start-Sleep 1
        $hit = Select-String -Path $cfLog -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($hit) {
            $url = $hit.Matches[0].Value
            Set-Content $urlFile $url
            Say "cloudflared: share link is $url"
            return
        }
    }
    Say "cloudflared: started, link not seen yet"
}

Say "watchdog started (pid $PID)"
$failures = @{ backend = 0; frontend = 0; ngrok = 0; cloudflared = 0 }
while ($true) {
    Stay-Awake

    # A service is restarted after two bad checks in a row, so one slow answer does not cause a restart.
    $ok = @{
        backend     = Up-Http "http://127.0.0.1:8000/openapi.json"
        frontend    = Up-Http "http://127.0.0.1:5174/"
        ngrok       = [bool](Get-Process ngrok -ErrorAction SilentlyContinue)
        cloudflared = [bool](Get-Process cloudflared -ErrorAction SilentlyContinue)
    }
    foreach ($name in @("backend", "frontend", "ngrok", "cloudflared")) {
        if ($ok[$name]) { $failures[$name] = 0; continue }
        $failures[$name]++
        # A dead process is restarted at once; an unresponsive one after two checks.
        $dead = ($name -in @("ngrok", "cloudflared"))
        if ($dead -or $failures[$name] -ge 2) {
            Say "$name`: down ($($failures[$name]) checks), restarting"
            switch ($name) {
                "backend" { Start-Backend }
                "frontend" { Start-Frontend }
                "ngrok" { Start-Ngrok }
                "cloudflared" { Start-Cloudflare }
            }
            $failures[$name] = 0
            Start-Sleep 12
        }
    }
    Start-Sleep 15
}
