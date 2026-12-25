<#
 Headless Allegro 17.2 (-nograph) with a private HOME, so the user's or site's allegro.ilinit (which may load
 other SKILL code) is NOT loaded and the footprint search paths come from <AllegroHome>\pcbenv\env.
 WARNING: starts the real Allegro 17.2 (needs a matching Cadence license) and kills it on timeout; when -Extra
 replaces the default -readonly, the script can save the design it opens (build_fp.py does this on purpose).
 17.2 needs -product PCB_librarian_expert (PCB_design_expert exits 2 silently).
 Usage: powershell -NoProfile -File run_allegro172.ps1 -Script <x.scr> -AllegroHome <home> [-Design <x.dra>]
          [-WorkDir <dir>] [-Extra "-symbol package"] [-CadenceRoot <17.2 root>] [-Product <name>] [-TimeoutSec 180]
 Prints "exit=<code> <seconds>s" and the last 25 output lines; exits with Allegro's exit code (9 on timeout).
#>
param(
    [Parameter(Mandatory = $true)][string]$Script,
    [Parameter(Mandatory = $true)][string]$AllegroHome,
    [string]$Design = '',
    [string]$WorkDir = '',
    [string]$Extra = '-readonly',
    [string]$CadenceRoot = 'C:\Cadence\Cadence_SPB_17.2-2016',
    [string]$Product = 'PCB_librarian_expert',
    [int]$TimeoutSec = 180
)
$ErrorActionPreference = 'Stop'
$exe = Join-Path $CadenceRoot 'tools\bin\allegro.exe'
if (-not $WorkDir) { $WorkDir = Split-Path -Parent $Script }
$psi = New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName = $exe
$psi.WorkingDirectory = $WorkDir
$psi.EnvironmentVariables['HOME'] = $AllegroHome
$psi.EnvironmentVariables['CDSROOT'] = $CadenceRoot
$args2 = "-nograph $Extra -product $Product -s `"$Script`""
if ($Design) { $args2 += " `"$Design`"" }
$psi.Arguments = $args2
$psi.UseShellExecute = $false
$psi.RedirectStandardOutput = $true
$psi.RedirectStandardError = $true
$t0 = Get-Date
$p = [System.Diagnostics.Process]::Start($psi)
$o = $p.StandardOutput.ReadToEndAsync()
$e = $p.StandardError.ReadToEndAsync()
if (-not $p.WaitForExit($TimeoutSec * 1000)) { try { $p.Kill() } catch {}; Write-Output "TIMEOUT after $TimeoutSec s"; exit 9 }
$txt = ($o.Result + $e.Result)
Write-Output ("exit={0} {1}s" -f $p.ExitCode, [int]((Get-Date) - $t0).TotalSeconds)
$txt -split "`n" | Where-Object { $_ -match '\S' } | Select-Object -Last 25
exit $p.ExitCode
