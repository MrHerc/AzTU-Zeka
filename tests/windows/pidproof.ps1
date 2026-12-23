# Can the number of a killed child be taken by another program while the parent still holds its Process object?
param([switch]$Keep)
$ErrorActionPreference = 'Stop'
$py = (Get-Command python).Source
$p = Start-Process -FilePath $py -ArgumentList '-c', '"import time; time.sleep(600)"' -NoNewWindow -PassThru -RedirectStandardOutput "$env:TEMP\o.txt" -RedirectStandardError "$env:TEMP\e.txt"
if ($Keep) { $null = $p.Handle }
$id = $p.Id; Start-Sleep 2; taskkill /F /PID $id | Out-Null; Start-Sleep 3
$t = [Diagnostics.Stopwatch]::StartNew(); $n = 0; $hit = $null
while ($t.Elapsed.TotalSeconds -lt 240 -and -not $hit) {
    $batch = foreach ($i in 1..20) { $q = New-Object Diagnostics.ProcessStartInfo 'ping.exe', '-n 30 127.0.0.1'; $q.UseShellExecute = $false; $q.RedirectStandardOutput = $true; [Diagnostics.Process]::Start($q) }
    $n += 20
    $hit = $batch | Where-Object { $_.Id -eq $id } | Select-Object -First 1
    if ($hit) { Write-Host "RESULT keep=$Keep number $id reused by $($hit.ProcessName) after $n programs, $([int]$t.Elapsed.TotalSeconds) s; HasExited of the killed server says $($p.HasExited)" }
    $batch | ForEach-Object { if (-not $_.HasExited) { $_.Kill() }; $_.WaitForExit(); $_.Dispose() }
}
if (-not $hit) { Write-Host "RESULT keep=$Keep number $id never reused in $n programs; HasExited says $($p.HasExited), code $($p.ExitCode)" }
