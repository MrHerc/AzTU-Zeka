# Zəka on a Windows computer behind a Cloudflare Tunnel, demo mode (docs/runbooks/windows-server.md).
#   zeka-server.ps1 -Domain zeka.example.az            run in this window (Ctrl+C stops)
#   zeka-server.ps1 -Domain zeka.example.az -Install   as administrator: start at every boot, keep the PC awake
# The server listens on 127.0.0.1 only; cloudflared brings the domain's visitors to it.
# Like Render, it follows the clone's branch: every minute it fetches, and a new commit (fast-forward only) restarts the
# server on it; a crashed server is started again.
param(
    [Parameter(Mandatory = $true)][string]$Domain,
    [int]$Port = 5070,
    [switch]$Install
)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Data = Join-Path $Root 'data'
$Py = if (Get-Command py -ErrorAction SilentlyContinue) { 'py' } else { 'python' }
$Domain = $Domain -replace '^https?://', '' -replace '/.*$', ''

if ($Install) {
    $arg = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Domain $Domain -Port $Port"
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arg -WorkingDirectory $Root
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U
    $settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
    Register-ScheduledTask -TaskName 'Zeka' -Action $action -Trigger (New-ScheduledTaskTrigger -AtStartup) `
        -Principal $principal -Settings $settings -Force | Out-Null
    powercfg /change standby-timeout-ac 0     # a sleeping server answers nobody
    powercfg /change hibernate-timeout-ac 0
    Start-ScheduledTask -TaskName 'Zeka'
    Write-Host "Quraşdırıldı: tapşırıq 'Zeka' hər açılışda başlayır. Jurnal: $Data\server.log"
    return
}

New-Item -ItemType Directory -Force $Data | Out-Null
$codeFile = Join-Path $Data 'access-code.txt'
if (-not (Test-Path $codeFile)) {   # the demo login is password-less: never serve it without a code
    & $Py -c "import secrets; print(secrets.token_urlsafe(9))" | Set-Content -Encoding ascii $codeFile
}
$env:ZEKA_ACCESS_CODE = (Get-Content $codeFile -Raw).Trim()
if (-not $env:ZEKA_ACCESS_CODE) { throw "Giriş kodu boşdur: $codeFile" }
$env:ZEKA_PROXY_HOPS = '1'       # cloudflared adds the visitor's address to X-Forwarded-For
$env:ZEKA_ACCESS_LOG = '1'
$env:PYTHONUTF8 = '1'
Set-Location $Root

function Run([string[]]$a, [string]$log, [switch]$Wait) {
    Start-Process -FilePath $Py -ArgumentList $a -WorkingDirectory $Root -NoNewWindow -PassThru -Wait:$Wait `
        -RedirectStandardOutput "$Data\$log.log" -RedirectStandardError "$Data\$log.err"
}
function Serve {
    # NIST's NICE file is not in the demo seed; a re-run changes nothing.
    $i = Run @('backend\manage.py', 'import-framework', '--file', 'content\frameworks\nice-components-2.2.0.json') 'import' -Wait
    if ($i.ExitCode -ne 0) { Write-Host "import-framework uğursuz oldu: $Data\import.err" }
    Run @('backend\run.py', '--host', '127.0.0.1', '--port', "$Port", '--public-url', "https://$Domain") 'server'
}

Write-Host "Zəka: https://$Domain  (lokal: http://127.0.0.1:$Port). Giriş kodu: $codeFile"
$server = Serve
$ErrorActionPreference = 'Continue'   # git's messages on stderr must not end the loop (Windows PowerShell 5.1)
while ($true) {
    Start-Sleep -Seconds 60
    git fetch -q 2>&1 | Out-Null
    $head = git rev-parse HEAD
    git merge --ff-only -q '@{u}' 2>&1 | Out-Null
    if ((git rev-parse HEAD) -ne $head) {
        Write-Host "$(Get-Date -Format s) yeni versiya: $(git log -1 --format='%h %s')"
        Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue
        $server.WaitForExit()
        $server = Serve
    } elseif ($server.HasExited) {
        Write-Host "$(Get-Date -Format s) server dayandı (kod $($server.ExitCode)), yenidən başlayır"
        $server = Serve
    }
}
