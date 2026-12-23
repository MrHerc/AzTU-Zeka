# infra/windows/zeka-server.ps1 on a real Windows machine, the way docs/runbooks/windows-server.md installs it:
# the scheduled task, the health check, the access code, a crash, a new commit, stop and start. Run as administrator by
# .github/workflows/windows-server.yml on a throwaway runner (it registers the task 'Zeka' and writes C:\zeka-smoke).
param([int]$Port = 3500)
$ErrorActionPreference = 'Stop'
$Work = 'C:\zeka-smoke'; $Clone = "$Work\Zeka"; $Base = "http://127.0.0.1:$Port"
$script:failed = @()

# PowerShell ignores case: 'git' is this function too, git.exe is the program itself
function Git { $ErrorActionPreference = 'Continue'; & git.exe -c safe.directory=* @args 2>&1 | ForEach-Object { "$_" }; if ($LASTEXITCODE) { throw "git $args" } }
function Status([string]$url, [hashtable]$more = @{}) {
    try { [int](Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 -MaximumRedirection 0 -Uri $url @more).StatusCode }
    catch { if ($_.Exception.Response) { [int]$_.Exception.Response.StatusCode } else { 0 } }
}
function Worker { try { (Invoke-RestMethod -TimeoutSec 5 "$Base/healthz").worker } catch { 0 } }
function Wait-For([string]$what, [int]$seconds, [scriptblock]$test) {
    $t = [Diagnostics.Stopwatch]::StartNew()
    while ($t.Elapsed.TotalSeconds -lt $seconds) {
        if (& $test) { Write-Host ("ok    {0} ({1:n0} s)" -f $what, $t.Elapsed.TotalSeconds); return }
        Start-Sleep -Seconds 1
    }
    Check $what $false
}
function Check([string]$what, [bool]$ok) {
    if ($ok) { Write-Host "ok    $what" } else { Write-Host "FAIL  $what"; $script:failed += $what }
}
function Listeners { @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) }

New-Item -ItemType Directory -Force $Work | Out-Null
Git clone -q --bare . "$Work\origin.git" | Out-Null
Git -C "$Work\origin.git" update-ref refs/heads/main HEAD | Out-Null
Git clone -q --branch main "$Work\origin.git" $Clone | Out-Null
# GitHub's image turns git's ownership check off for the whole machine; the owner's computer has it on
$ErrorActionPreference = 'Continue'
git.exe config --system --unset-all safe.directory; git.exe config --global --unset-all safe.directory
$ErrorActionPreference = 'Stop'
# a clone made in an administrator's window belongs to somebody else than the task's user: git refuses it by default
icacls $Clone /setowner 'NT AUTHORITY\LOCAL SERVICE' /Q | Out-Null
icacls "$Clone\.git" /setowner 'NT AUTHORITY\LOCAL SERVICE' /Q | Out-Null
$ErrorActionPreference = 'Continue'; git.exe -C $Clone status 2>&1 | Out-Null; $refused = $LASTEXITCODE; $ErrorActionPreference = 'Stop'
Check 'git refuses the foreign clone (the test means something)' ($refused -ne 0)

powershell -NoProfile -ExecutionPolicy Bypass -File "$Clone\infra\windows\zeka-server.ps1" -Domain zeka.example.az -Port $Port -Install
if ($LASTEXITCODE) { throw 'install failed' }

Wait-For 'the task starts the server' 240 { Worker }
$l = @(Listeners)
Check 'it listens once, on 127.0.0.1 only' ($l.Count -eq 1 -and $l[0].LocalAddress -eq '127.0.0.1')

$code = (Get-Content "$Clone\data\access-code.txt" -Raw).Trim()
$login = { param($c) @{ Method = 'Post'; ContentType = 'application/json'; Body = (@{ role = 'student'; code = $c } | ConvertTo-Json)
        Headers = @{ 'X-Forwarded-For' = '203.0.113.7'; Origin = 'https://zeka.example.az' } } }
Check 'the page opens' ((Status "$Base/") -eq 200)
Check 'a wrong code is refused' ((Status "$Base/api/auth/demo" (& $login 'wrong')) -eq 403)
Check 'the access code signs in' ((Status "$Base/api/auth/demo" (& $login $code)) -eq 200)

Add-Type -Namespace Smoke -Name Win -MemberDefinition '[DllImport("kernel32.dll")] public static extern IntPtr OpenProcess(uint a, bool i, int pid);
[DllImport("kernel32.dll")] public static extern bool CloseHandle(IntPtr h);'
function Reserved([int]$id) { $h = [Smoke.Win]::OpenProcess(0x1000, $false, $id); if ($h -eq [IntPtr]::Zero) { return $false }; [void][Smoke.Win]::CloseHandle($h); $true }
$old = Worker
Stop-Process -Id $old -Force
Start-Sleep -Seconds 10
Check 'the number of a crashed server is not given to another program' (Reserved $old)
Wait-For 'a crashed server is started again' 150 { $w = Worker; $w -and $w -ne $old }

$old = Worker
Git -C $Clone -c user.name=smoke -c user.email=smoke@example.invalid commit -q --allow-empty -m 'smoke: a new version' | Out-Null
Git -C $Clone push -q origin main | Out-Null
$new = Git -C $Clone rev-parse HEAD
Git -C $Clone reset -q --hard HEAD~1 | Out-Null
Wait-For 'a new commit on the branch is served' 180 { $w = Worker; $w -and $w -ne $old -and (Git -C $Clone rev-parse HEAD) -eq $new }
Check 'one server after the update' (@(Listeners).Count -eq 1)

$old = Worker
Stop-ScheduledTask Zeka
Start-ScheduledTask Zeka
Wait-For 'the task stopped and started: a new server' 120 { $w = Worker; $w -and $w -ne $old }
Check 'one server after the restart' (@(Listeners).Count -eq 1)
powershell -NoProfile -ExecutionPolicy Bypass -File "$Clone\infra\windows\zeka-server.ps1" -Stop
Wait-For '-Stop stops the server' 30 { -not (Listeners) }
Start-Sleep -Seconds 70
Check 'it stays stopped' (-not (Listeners))

# the port taken by another program: the server gives up instead of sharing it, and comes up when it is free
$other = Start-Process python -ArgumentList '-c', "`"import socket,time; s=socket.socket(); s.bind(('127.0.0.1',$Port)); s.listen(); time.sleep(600)`"" -PassThru
Wait-For 'another program holds the port' 20 { Listeners }
Start-ScheduledTask Zeka
Start-Sleep -Seconds 45
Check 'the port is not shared' (@(Listeners).Count -eq 1 -and @(Listeners)[0].OwningProcess -eq $other.Id)
Stop-Process -Id $other.Id -Force
Wait-For 'the server comes up once the port is free' 150 { Worker }

powershell -NoProfile -ExecutionPolicy Bypass -File "$Clone\infra\windows\zeka-server.ps1" -Domain zeka.example.az -Port $Port -Install
Wait-For 'installed again over a running one' 120 { Worker }
Check 'one server after the second install' (@(Listeners).Count -eq 1)
Check 'the access code is kept' ((Get-Content "$Clone\data\access-code.txt" -Raw).Trim() -eq $code)

Write-Host "`n--- task"; Get-ScheduledTask Zeka | Get-ScheduledTaskInfo | Format-List LastRunTime, LastTaskResult
foreach ($f in 'server.err', 'import.err', 'update.err') { Write-Host "--- $f"; Get-Content "$Clone\data\$f" -Tail 30 -ErrorAction SilentlyContinue }
if (Test-Path "$Clone\logs\errors.log") { Write-Host '--- errors.log'; Get-Content "$Clone\logs\errors.log" -Tail 30 -Encoding UTF8 }
if ($script:failed) { Write-Host "`n$($script:failed.Count) failed"; exit 1 }
Write-Host "`nall passed"
