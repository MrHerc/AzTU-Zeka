# Zəka on a Windows computer behind a Cloudflare Tunnel, demo mode (docs/runbooks/windows-server.md).
#   zeka-server.ps1 -Domain zeka.example.az            run in this window (Ctrl+C stops)
#   zeka-server.ps1 -Domain zeka.example.az -Install   as administrator: start at every boot, keep the PC awake
#   zeka-server.ps1 -Stop                              as administrator: stop the task and its server
# The server listens on 127.0.0.1 only; cloudflared brings the domain's visitors to it.
# Like Render, it follows the clone's branch: every minute it fetches, and a new commit (fast-forward only) restarts the
# server on it; a crashed server is started again.
param(
    [string]$Domain,
    [int]$Port = 5070,
    [string]$Python,
    [switch]$Install,
    [switch]$Stop
)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Data = Join-Path $Root 'data'
$RunPy = Join-Path $Root 'backend\run.py'

# Ending the task (Stop-ScheduledTask) ends this script only, and the server it started lives on: a new start would then
# meet it on the port. So every start, -Install and -Stop first ends the server of this clone, known by its command line.
function Stop-Server {
    Get-CimInstance Win32_Process -Filter "Name LIKE 'py%'" |
        Where-Object { $_.CommandLine -and $_.CommandLine.Contains($RunPy) } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

if ($Stop) {
    Stop-ScheduledTask -TaskName 'Zeka' -ErrorAction SilentlyContinue
    Stop-Server
    Write-Host 'Zəka dayandırıldı.'
    return
}
if (-not $Domain) { throw '-Domain lazımdır, məs. -Domain zeka.example.az' }
# The interpreter itself, not the launcher py.exe: the process this script stops is then the server, and the task
# needs no user PATH.
$Py = $Python
if (-not $Py) {
    $launcher = if (Get-Command py -ErrorAction SilentlyContinue) { 'py' } else { 'python' }
    $Py = & $launcher -c "import sys; print(sys.executable)"
}
if (-not $Py -or -not (Test-Path $Py)) { throw 'Python tapılmadı (3.10 və ya yeni lazımdır)' }
$Domain = $Domain -replace '^https?://', '' -replace '/.*$', ''

if ($Install) {
    Stop-ScheduledTask -TaskName 'Zeka' -ErrorAction SilentlyContinue
    Stop-Server
    $arg = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Domain $Domain -Port $Port -Python `"$Py`""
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
# git runs unattended here: it never asks (a prompt would hang the loop) and accepts a clone made as administrator,
# which belongs to the Administrators group and not to this user.
$env:GIT_TERMINAL_PROMPT = '0'; $env:GCM_INTERACTIVE = 'never'
$env:GIT_CONFIG_COUNT = '1'; $env:GIT_CONFIG_KEY_0 = 'safe.directory'; $env:GIT_CONFIG_VALUE_0 = $Root -replace '\\', '/'
Set-Location $Root

function Run([string[]]$a, [string]$log, [switch]$Wait) {
    $p = Start-Process -FilePath $Py -ArgumentList $a -WorkingDirectory $Root -NoNewWindow -PassThru `
        -RedirectStandardOutput "$Data\$log.log" -RedirectStandardError "$Data\$log.err"
    # The open handle keeps the process number: without it Windows may give a crashed server's number to another program,
    # which then looks like the running server (no restart) and is the one an update stops.
    $null = $p.Handle
    if ($Wait) { $p.WaitForExit() }
    $p
}
function Serve {
    # NIST's NICE file is not in the demo seed; a re-run changes nothing.
    $i = Run @('backend\manage.py', 'import-framework', '--file', 'content\frameworks\nice-components-2.2.0.json') 'import' -Wait
    if ($i.ExitCode -ne 0) { Write-Host "import-framework uğursuz oldu: $Data\import.err" }
    Run @("`"$RunPy`"", '--host', '127.0.0.1', '--port', "$Port", '--public-url', "https://$Domain") 'server'
}

Write-Host "Zəka: https://$Domain  (lokal: http://127.0.0.1:$Port). Giriş kodu: $codeFile"
Stop-Server
$server = Serve
$ErrorActionPreference = 'Continue'   # git's messages on stderr must not end the loop (Windows PowerShell 5.1)
while ($true) {
    Start-Sleep -Seconds 60
    $head = git rev-parse HEAD
    & { git fetch -q; git merge --ff-only -q '@{u}' } *> "$Data\update.err"     # empty while updates work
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
