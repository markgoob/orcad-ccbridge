<#
 pstswp (Capture 17.2 packager) on a COPY of a .DSN, producing the Allegro netlist (pstchip/pstxprt/pstxnet.dat).
 Usage: powershell -NoProfile -File run_pstswp.ps1 -Dsn <design.DSN> -Work <new empty work dir> [-CadenceRoot <17.2 root>]
 The work dir must not exist.  Output: <Work>\allegro\pst*.dat and netlist.log.  check_nl.py calls this.
 Exit code: pstswp's own exit code (0 = packaged), 1 when this wrapper itself fails (timeout, work dir exists).
 WARNING: runs the real pstswp.exe of the 17.2 install on the copy (kills it on timeout); the original .DSN is
 only read.
#>
param(
    [Parameter(Mandatory = $true)][string]$Dsn,
    [Parameter(Mandatory = $true)][string]$Work,
    [string]$CadenceRoot = 'C:\Cadence\Cadence_SPB_17.2-2016',
    [int]$TimeoutSec = 180
)
$ErrorActionPreference = 'Stop'
$pstswp = Join-Path $CadenceRoot 'tools\bin\pstswp.exe'
$cfg = Join-Path $CadenceRoot 'tools\capture\allegro.cfg'
if (Test-Path -LiteralPath $Work) { throw "work dir exists: $Work" }
$alg = Join-Path $Work 'allegro'
New-Item -ItemType Directory -Path $alg | Out-Null
$copy = Join-Path $Work (Split-Path -Leaf $Dsn)
Copy-Item -LiteralPath $Dsn -Destination $copy
[string[]]$pstArgs = @('-pst', '-d', ('"' + $copy + '"'), '-n', ('"' + $alg + '"'), '-c', ('"' + $cfg + '"'),
             '-v', '3', '-l', '254', '-s', '""', '-j', '"PCB Footprint"', '-hpath', 'HPathForCollision')
$t0 = Get-Date
$p = Start-Process -FilePath $pstswp -ArgumentList $pstArgs -WorkingDirectory $Work -NoNewWindow -PassThru `
        -RedirectStandardOutput (Join-Path $Work 'pstswp_stdout.log') -RedirectStandardError (Join-Path $Work 'pstswp_stderr.log')
$null = $p.Handle
"pstswp pid=$($p.Id) start=$($t0.ToString('HH:mm:ss'))"
if (-not $p.WaitForExit($TimeoutSec * 1000)) {
    try { $p.Kill() } catch {}
    throw "pstswp timed out after $TimeoutSec s (modal dialog?)"
}
"pstswp exit=$($p.ExitCode) end=$((Get-Date).ToString('HH:mm:ss'))"
$log = Join-Path $alg 'netlist.log'
if (Test-Path $log) {
    "netlist.log ERROR=" + (Select-String -LiteralPath $log -SimpleMatch 'ERROR(' | Measure-Object).Count +
    " WARNING=" + (Select-String -LiteralPath $log -SimpleMatch 'WARNING(' | Measure-Object).Count
}
Get-ChildItem $alg | Select-Object Name, Length | Format-Table -AutoSize | Out-String
exit $p.ExitCode
