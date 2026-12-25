<#
 Allegro netrev import of the pstswp netlist into a NEW board: the acceptance that every footprint is found
 and every net/pin imports (expect: No error / No oversight / No warning detected).
 Usage: powershell -NoProfile -File run_netrev.ps1 -PstDir <pstswp "allegro" dir> -Brd <new.brd> -OutDir <dir>
          -AllegroHome <private home with pcbenv\env psmpath/padpath> [-WorkDir <cwd>] [-CadenceRoot <17.2 root>]
          [-TimeoutSec 300]
 netrev writes netrev.lst and eco.txt into its CURRENT directory (not next to the board): the script runs it with
 cwd = WorkDir and moves both files into OutDir afterwards.  Old netrev.lst / eco.txt in both folders are deleted
 BEFORE the run, so a stale report can never pass.  Exit 0 only when netrev itself exits 0, a NEW netrev.lst exists,
 and all three "No ... detected" lines are in it.
 WARNING: runs the real netrev.exe of the 17.2 install (kills it on timeout), deletes netrev.lst and eco.txt in
 WorkDir and OutDir, and writes the board given as -Brd: give a new file name, not a board you want to keep.
#>
param(
    [Parameter(Mandatory = $true)][string]$PstDir,
    [Parameter(Mandatory = $true)][string]$Brd,
    [Parameter(Mandatory = $true)][string]$OutDir,
    [Parameter(Mandatory = $true)][string]$AllegroHome,
    [string]$WorkDir = '',
    [string]$CadenceRoot = 'C:\Cadence\Cadence_SPB_17.2-2016',
    [int]$TimeoutSec = 300
)
$ErrorActionPreference = 'Stop'
$exe = Join-Path $CadenceRoot 'tools\bin\netrev.exe'
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
if (-not $WorkDir) { $WorkDir = $OutDir }
New-Item -ItemType Directory -Force -Path $WorkDir | Out-Null
foreach ($d in @($WorkDir, $OutDir)) { foreach ($f in 'netrev.lst', 'eco.txt') {
    $old = Join-Path $d $f
    if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old -Force }
} }
$psi = New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName = $exe
$psi.WorkingDirectory = $WorkDir
$psi.EnvironmentVariables['HOME'] = $AllegroHome
$psi.EnvironmentVariables['CDSROOT'] = $CadenceRoot
$psi.Arguments = '-$ -e -n -i "' + $PstDir + '" "' + $Brd + '"'
$psi.UseShellExecute = $false
$psi.RedirectStandardOutput = $true
$psi.RedirectStandardError = $true
$t0 = Get-Date
$p = [System.Diagnostics.Process]::Start($psi)
$o = $p.StandardOutput.ReadToEndAsync()
$e = $p.StandardError.ReadToEndAsync()
if (-not $p.WaitForExit($TimeoutSec * 1000)) { try { $p.Kill() } catch {}; Write-Output "TIMEOUT after $TimeoutSec s"; exit 9 }
Write-Output ("netrev exit={0} {1}s" -f $p.ExitCode, [int]((Get-Date) - $t0).TotalSeconds)
foreach ($f in 'netrev.lst', 'eco.txt') {
    $src = Join-Path $WorkDir $f
    if (Test-Path -LiteralPath $src) {
        $dst = Join-Path $OutDir $f
        if ([IO.Path]::GetFullPath($src) -ne [IO.Path]::GetFullPath($dst)) { Move-Item -LiteralPath $src -Destination $dst -Force }
    }
}
$lst = Join-Path $OutDir 'netrev.lst'
if (-not (Test-Path -LiteralPath $lst)) { Write-Output 'netrev.lst missing'; exit 2 }
if ((Get-Item -LiteralPath $lst).LastWriteTime -lt $t0.AddSeconds(-2)) { Write-Output 'netrev.lst is older than this run'; exit 3 }
if ($p.ExitCode -ne 0) { Write-Output ('netrev exited with {0}' -f $p.ExitCode); Select-String -LiteralPath $lst -Pattern 'detected' | ForEach-Object { $_.Line.Trim() }; exit 4 }
$sum = Select-String -LiteralPath $lst -Pattern '^\s*No (error|oversight|warning) detected' | ForEach-Object { $_.Line.Trim() }
$sum
if (($sum | Measure-Object).Count -eq 3) { Write-Output 'NETREV 0/0/0'; exit 0 }
Select-String -LiteralPath $lst -Pattern 'detected' | ForEach-Object { $_.Line.Trim() }
Write-Output 'NETREV NOT CLEAN (read netrev.lst)'
exit 1
