# capclosepages.ps1 -- close Capture's open schematic page windows, and WAIT until they are really gone.
#
# WARNING: this acts on a REAL, running Capture. Unless -List is given it posts
# WM_CLOSE to every MDI child window whose title matches -Pattern; the title is
# the only test. Closing a page with unsaved changes can raise a save prompt.
#
# ONE Capture only. With two or more running nothing says which one was meant:
# it closes nothing, lists nothing, says so and exits 3. That does NOT mean that
# no page is open, so do not go on to delete pages after it.
#
# EXIT CODES
#   0  every matching page window that was found is confirmed gone, or none was
#      found, or -List (see below: this is NOT proof that no page is open)
#   1  Capture is not running
#   2  timeout: at least one page window is still open
#   3  more than one Capture is running, nothing was looked at
#
# "MDI children (0)" in the output means that not one MDI window was found, not
# even the project manager: Capture may still be starting, or run in another login
# session. The script then cannot tell whether a page is open and still exits 0.
# Do NOT delete pages after it. A page that is opened while the script waits is
# not noticed either.
#
# WHY
#   Deleting a page whose view is still open crashes Capture (live 2026-09-01,
#   and 2026-08-05 before that).  The fix is to close the page windows FIRST --
#   but WM_CLOSE is asynchronous, so a fixed Start-Sleep is a race.  This polls.
#
#   .\capclosepages.ps1              # close every page window, wait, report
#   .\capclosepages.ps1 -List        # just list the MDI children, close nothing
#
# A page window's title looks like  "/ - (SCHEMATIC1 : PAGE1)".
# With the DEFAULT -Pattern, the Start Page and the project manager do not match
# that shape and are left alone -- closing the project manager would take the
# design down with it. A -Pattern of your own has no such protection ("*" closes
# the project manager too): run it with -List first and read what it matches.
param(
  [switch]$List,
  [int]$TimeoutSec = 30,
  [string]$Pattern = "*(*:*)*"
)

$src = @'
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public class CapPages {
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr h, EnumProc cb, IntPtr l);
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowTextW(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassNameW(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] public static extern IntPtr GetParent(IntPtr h);
  [DllImport("user32.dll")] public static extern bool PostMessageW(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool IsWindow(IntPtr h);

  static uint targetPid;
  static List<IntPtr> tops = new List<IntPtr>();
  static List<IntPtr> kids = new List<IntPtr>();
  static List<IntPtr> kids2 = new List<IntPtr>();
  static string Txt(IntPtr h){ var s=new StringBuilder(1024); GetWindowTextW(h,s,1024); return s.ToString(); }
  static string Cls(IntPtr h){ var s=new StringBuilder(256);  GetClassNameW(h,s,256);  return s.ToString(); }
  static bool TopCb(IntPtr h, IntPtr l){ uint p; GetWindowThreadProcessId(h, out p); if (p==targetPid) tops.Add(h); return true; }
  static bool KidCb(IntPtr h, IntPtr l){ kids.Add(h); return true; }
  static bool Kid2Cb(IntPtr h, IntPtr l){ kids2.Add(h); return true; }

  // HWND<TAB>TITLE per MDI child
  public static string Children(uint pid){
    targetPid = pid; tops.Clear();
    EnumWindows(TopCb, IntPtr.Zero);
    var sb = new StringBuilder();
    foreach (var t in tops){
      kids.Clear(); EnumChildWindows(t, KidCb, IntPtr.Zero);
      foreach (var k in kids){
        if (Cls(k) != "MDIClient") continue;
        kids2.Clear(); EnumChildWindows(k, Kid2Cb, IntPtr.Zero);
        foreach (var m in kids2){
          if (GetParent(m) != k) continue;
          sb.Append(m.ToInt64()); sb.Append("\t"); sb.Append(Txt(m).Replace("\t"," ")); sb.Append("\n");
        }
      }
    }
    return sb.ToString();
  }
  public static bool Close(long h){ return PostMessageW(new IntPtr(h), 0x0010, IntPtr.Zero, IntPtr.Zero); } // WM_CLOSE
  public static bool Alive(long h){ return IsWindow(new IntPtr(h)); }
}
'@
if (-not ("CapPages" -as [type])) { Add-Type -TypeDefinition $src -Language CSharp }

$procs = @(Get-Process Capture -ErrorAction SilentlyContinue)
if ($procs.Count -eq 0) { Write-Output "Capture is not running"; exit 1 }
if ($procs.Count -gt 1) {
  $ids = ($procs | ForEach-Object { $_.Id }) -join ", "
  Write-Output "$($procs.Count) Capture processes are running (PID $ids). This script handles one only and closed nothing."
  Write-Output "Close the others first. Do NOT delete pages: page windows may still be open."
  exit 3
}
$p = $procs[0]

function Get-PageWindows {
  $out = @()
  $raw = [CapPages]::Children([uint32]$p.Id)
  foreach ($line in $raw -split "`n") {
    if ($line.Trim().Length -eq 0) { continue }
    $f = $line -split "`t"
    if ($f.Count -lt 2) { continue }
    $out += [pscustomobject]@{ Hwnd = [long]$f[0]; Title = $f[1] }
  }
  return $out
}

$all = Get-PageWindows
Write-Output "MDI children ($($all.Count)):"
foreach ($w in $all) { Write-Output ("  0x{0:X8}  {1}" -f $w.Hwnd, $w.Title) }

$targets = @($all | Where-Object { $_.Title -like $Pattern })
Write-Output "matching page windows: $($targets.Count)"
if ($List) { exit 0 }
if ($targets.Count -eq 0) { Write-Output "nothing to close"; exit 0 }

foreach ($w in $targets) { [void][CapPages]::Close($w.Hwnd) }

# WM_CLOSE is asynchronous -- poll, never sleep a fixed amount.
$deadline = (Get-Date).AddSeconds($TimeoutSec)
while ((Get-Date) -lt $deadline) {
  $left = @($targets | Where-Object { [CapPages]::Alive($_.Hwnd) })
  if ($left.Count -eq 0) { break }
  Start-Sleep -Milliseconds 250
}
$left = @($targets | Where-Object { [CapPages]::Alive($_.Hwnd) })
if ($left.Count -eq 0) {
  Write-Output "OK: all $($targets.Count) page window(s) closed and confirmed gone"
  exit 0
} else {
  Write-Output "TIMEOUT: $($left.Count) page window(s) still open -- do NOT delete pages"
  foreach ($w in $left) { Write-Output ("  still open 0x{0:X8}  {1}" -f $w.Hwnd, $w.Title) }
  exit 2
}
