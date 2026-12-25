# capwatch.ps1 -- poll for Capture's modal dialogs, log them, and with -Mode auto answer ONLY the ones on the allow list.
#
# The DEFAULT mode is report: it logs what it sees and presses nothing.
#
# WARNING: -Mode auto presses buttons in the dialogs of a REAL, running Capture
# for the whole -DurationSec, without asking (see the allow list below). Before
# every press it brings the dialog to the foreground, and it presses again every
# round for as long as the dialog stays up, so it can take the focus away from
# you every -IntervalSec seconds. A press that could not be delivered is still
# logged as PRESSED: check that the dialog is really gone. The last line of the log
# counts attempts, not dialogs: one dialog that stays up is counted every round.
#
# ONE Capture only. With two or more running from the start, reading the dialogs
# fails and no dialog is handled. If a second Capture starts during the run, the
# reading fails too, but the loop goes on with the dialogs it read in the round
# before: -Mode auto may press for them again, and the log can no longer be
# trusted. Stop the script and start again with a single Capture.
#
# LOG. Every run appends to %TEMP%\capwatch.log, in both modes (-LogPath picks
# another file). A dialog that is left up is logged with its title, buttons and
# text (Select Project Type without the text); one that is answered, or would be,
# with its title or the action only. That can contain design names and paths. The
# file is never trimmed or deleted.
#
# WHY THIS EXISTS
#   Every Capture restart costs a blocked bridge: capture_launch waits up to
#   120 s by default while a #32770 sits there waiting for a human.  Polling from
#   outside shows what is up, and with -Mode auto clears the benign ones in
#   seconds.
#
# THE HARD RULE
#   A dialog whose title or text contains "Do you want to save", "Save changes",
#   ORCAP-2151 or ORCAP-1680 is never answered: it is logged as BLOCKED and left
#   up, and so is any dialog not on the allow list (logged as UNKNOWN).  Silence
#   is the safe default: a dialog left up costs a timeout, a dialog wrongly
#   clicked costs the design.
#
#   The match is a substring search in the title and in the Static controls of the
#   dialog (up to 4095 characters each), nothing more: text in any other kind of
#   control is not read, and a save question worded another way is not recognised
#   as one.  Such a dialog is then left up for not being on the allow list, unless
#   it also contains a phrase from that list.
#   Two answers do have an effect: OK on the "not properly closed" notice loads
#   the last projects again, and -ProjectType Schematic creates a .opj.
#
#   ORCAP-1680 asks, after a crash, whether to save the RECOVERED project.  "Yes"
#   writes the recovered state over the .DSN; "No" keeps the file on disk and
#   gives up what was recovered.  Only the user can choose between the two.
#
# Buttons are pressed by CONTROL ID, not by label, so this file stays pure
# ASCII and does not depend on PowerShell 5.1's ANSI .ps1 decoding.  The ids on
# a Chinese-locale Capture are the standard ones (live 2026-09-01):
#     1 = OK      2 = Cancel      6 = Yes      7 = No
#
#   .\capwatch.ps1                                  # 5 min, 3 s interval, only logs
#   .\capwatch.ps1 -Mode auto                       # also answers the allow list
#   .\capwatch.ps1 -Mode auto -ProjectType Cancel   # ... and Select Project Type with Cancel
#   .\capwatch.ps1 -Mode auto -ProjectType Schematic   # ... or picks Schematic, then OK (CREATES a .opj)
#
# -ProjectType Schematic presses OK even when the dialog has no Schematic option
# it recognises, and the log does not warn about it: the .opj can then be of
# another type.
param(
  [int]$IntervalSec  = 3,
  [int]$DurationSec  = 300,
  [ValidateSet("auto","report")] [string]$Mode = "report",
  [ValidateSet("Cancel","Schematic","leave")] [string]$ProjectType = "leave",
  [string]$LogPath = ""
)

$src = @'
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public class CapWatch {
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr h, EnumProc cb, IntPtr l);
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowTextW(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassNameW(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern bool IsWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] public static extern int GetDlgCtrlID(IntPtr h);
  [DllImport("user32.dll")] public static extern bool PostMessageW(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);

  static uint targetPid;
  static List<IntPtr> found = new List<IntPtr>();
  static List<IntPtr> kids  = new List<IntPtr>();
  static string Txt(IntPtr h){ var s=new StringBuilder(4096); GetWindowTextW(h,s,4096); return s.ToString(); }
  static string Cls(IntPtr h){ var s=new StringBuilder(256);  GetClassNameW(h,s,256);  return s.ToString(); }

  static bool TopCb(IntPtr h, IntPtr l){
    uint pid; GetWindowThreadProcessId(h, out pid);
    if (pid == targetPid && IsWindowVisible(h) && Cls(h) == "#32770") found.Add(h);
    return true;
  }
  static bool KidCb(IntPtr h, IntPtr l){ kids.Add(h); return true; }

  // One line per dialog:  HWND<TAB>TITLE<TAB>TEXT<TAB>id:label|id:label...
  // TEXT is every Static concatenated with " / " so a rule can match on it.
  public static string Scan(uint pid){
    targetPid = pid; found.Clear();
    EnumWindows(TopCb, IntPtr.Zero);
    var sb = new StringBuilder();
    foreach (var d in found){
      kids.Clear();
      EnumChildWindows(d, KidCb, IntPtr.Zero);
      var statics = new List<string>();
      var buttons = new List<string>();
      foreach (var k in kids){
        string c = Cls(k), t = Txt(k);
        if (c == "Static" && t.Trim().Length > 0) statics.Add(t.Replace("\r"," ").Replace("\n"," ").Trim());
        if (c == "Button" && t.Trim().Length > 0) buttons.Add(GetDlgCtrlID(k) + ":" + t.Replace("&","").Trim());
      }
      sb.Append(d.ToInt64()); sb.Append("\t");
      sb.Append(Txt(d).Replace("\t"," ")); sb.Append("\t");
      sb.Append(string.Join(" / ", statics.ToArray()).Replace("\t"," ")); sb.Append("\t");
      sb.Append(string.Join("|", buttons.ToArray()));
      sb.Append("\n");
    }
    return sb.ToString();
  }

  // WM_COMMAND is the reliable route; BM_CLICK does not move the crash dialog
  // (cookbook winread, live 2026-08-06).
  public static bool Press(long dlg, int ctrlId){
    IntPtr d = new IntPtr(dlg);
    if (!IsWindow(d)) return false;
    SetForegroundWindow(d);
    return PostMessageW(d, 0x0111, new IntPtr(ctrlId), IntPtr.Zero);
  }
  public static bool Alive(long h){ return IsWindow(new IntPtr(h)); }
}
'@
if (-not ("CapWatch" -as [type])) { Add-Type -TypeDefinition $src -Language CSharp }

if ($LogPath -eq "") {
  $LogPath = Join-Path $env:TEMP "capwatch.log"
}

# --- rules -----------------------------------------------------------------
# BLOCK first, always.  These are the questions whose answer decides what
# happens to the user's design.
$BLOCK = @(
  "Do you want to save",
  "Save changes",
  "ORCAP-2151",
  "ORCAP-1680"        # save the recovered project after a crash? Yes writes, No gives it up
)
# Allow list: text pattern -> control id to press.  Order matters.
$ALLOW = @(
  @{ Match = "quit unexpectedly";        Id = $null; Label = "Close" },   # by label: Close, NOT Archive Project
  @{ Match = "not properly closed";      Id = 1;     Label = $null  },    # OK = re-load
  @{ Match = "About OrCAD Capture";      Id = 1;     Label = $null  }     # matched on TITLE too
)

function Write-Log([string]$line) {
  $stamp = (Get-Date).ToString("HH:mm:ss")
  $msg = "$stamp  $line"
  Add-Content -Path $LogPath -Value $msg -Encoding UTF8
  Write-Output $msg
}

Write-Log "=== capwatch start mode=$Mode interval=${IntervalSec}s duration=${DurationSec}s projectType=$ProjectType ==="

$deadline = (Get-Date).AddSeconds($DurationSec)
$seen = @{}
$acted = 0

while ((Get-Date) -lt $deadline) {
  $p = Get-Process Capture -ErrorAction SilentlyContinue
  if ($null -eq $p) { Start-Sleep -Seconds $IntervalSec; continue }

  $raw = [CapWatch]::Scan([uint32]$p.Id)
  if ($raw.Trim().Length -gt 0) {
    foreach ($line in $raw -split "`n") {
      if ($line.Trim().Length -eq 0) { continue }
      $f = $line -split "`t"
      if ($f.Count -lt 4) { continue }
      $hwnd = [long]$f[0]; $title = $f[1]; $text = $f[2]; $btns = $f[3]
      $hay = "$title / $text"

      $blocked = $false
      foreach ($b in $BLOCK) { if ($hay -like "*$b*") { $blocked = $true } }
      if ($blocked) {
        if (-not $seen.ContainsKey("B$hwnd")) {
          $seen["B$hwnd"] = $true
          Write-Log "BLOCKED (decides what happens to the design, left up for a human): [$title] $text  buttons=$btns"
        }
        continue
      }

      # Select Project Type needs an explicit decision -- it CREATES a .opj.
      if ($hay -like "*Select Project Type*" -or $hay -like "*associated project*") {
        if ($ProjectType -eq "leave") {
          if (-not $seen.ContainsKey("P$hwnd")) {
            $seen["P$hwnd"] = $true
            Write-Log "LEFT UP (creates a .opj, needs a decision): [$title] buttons=$btns  -- rerun with -Mode auto -ProjectType Cancel|Schematic"
          }
          continue
        }
        if ($Mode -eq "report") { Write-Log "would answer Select Project Type with $ProjectType"; continue }
        if ($ProjectType -eq "Cancel") {
          [void][CapWatch]::Press($hwnd, 2)
          Write-Log "PRESSED Cancel (id 2) on Select Project Type"
        } else {
          $radio = ($btns -split "\|") | Where-Object { $_ -like "*:Schematic" } | Select-Object -First 1
          if ($radio) {
            $rid = [int]($radio -split ":")[0]
            [void][CapWatch]::Press($hwnd, $rid)
            Start-Sleep -Milliseconds 300
            Write-Log "PRESSED Schematic radio (id $rid)"
          }
          [void][CapWatch]::Press($hwnd, 1)
          Write-Log "PRESSED OK (id 1) on Select Project Type -- a .opj will be created"
        }
        $acted++
        continue
      }

      $handled = $false
      foreach ($rule in $ALLOW) {
        if ($hay -notlike "*$($rule.Match)*") { continue }
        $id = $rule.Id
        if ($null -eq $id -and $rule.Label) {
          $hit = ($btns -split "\|") | Where-Object { $_ -like "*:$($rule.Label)" } | Select-Object -First 1
          if ($hit) { $id = [int]($hit -split ":")[0] }
        }
        if ($null -eq $id) { break }
        if ($Mode -eq "report") {
          if (-not $seen.ContainsKey("R$hwnd")) { $seen["R$hwnd"] = $true; Write-Log "would press id $id on [$title]" }
          $handled = $true; break
        }
        [void][CapWatch]::Press($hwnd, $id)
        Write-Log "PRESSED id $id on [$title] ($($rule.Match))"
        $acted++
        $handled = $true
        break
      }
      if (-not $handled -and -not $seen.ContainsKey("U$hwnd")) {
        $seen["U$hwnd"] = $true
        Write-Log "UNKNOWN (left up): [$title] $text  buttons=$btns"
      }
    }
  }
  Start-Sleep -Seconds $IntervalSec
}
Write-Log "=== capwatch end, tried to answer $acted time(s), results not checked ==="
