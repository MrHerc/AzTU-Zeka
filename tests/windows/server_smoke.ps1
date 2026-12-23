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


foreach ($n in 1..6) {
    $old = Worker; $olds = (Get-Process -Id $old).StartTime
    Stop-Process -Id $old -Force
    $t = [Diagnostics.Stopwatch]::StartNew(); $seen = @(); $back = $false
    while ($t.Elapsed.TotalSeconds -lt 150 -and -not $back) {
        Start-Sleep -Seconds 1
        $w = Worker
        $st = if ($w) { (Get-Process -Id $w -ErrorAction SilentlyContinue).StartTime }
        if ($w -and $st -ne $olds) { $back = $true }
    }
    Write-Host ("RESULT crash {0}: back={1} after {2:n0} s old={3} new={4} samepid={5}" -f $n, $back, $t.Elapsed.TotalSeconds, $old, $w, ($w -eq $old))
    if (-not $back) {
        Get-CimInstance Win32_Process -Filter "Name LIKE 'py%' OR Name LIKE 'git%' OR Name LIKE 'powershell%'" | Format-Table ProcessId, ParentProcessId, CreationDate, CommandLine -Wrap | Out-String -Width 220 | Write-Host
        foreach ($f in 'server.log', 'server.err', 'import.log', 'import.err', 'update.err') { Write-Host "--- $f"; Get-Content "$Clone\data\$f" -Tail 40 -ErrorAction SilentlyContinue }
    }
}
