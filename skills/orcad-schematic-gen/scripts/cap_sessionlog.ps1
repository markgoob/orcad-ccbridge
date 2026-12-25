<#
 Print the tail of OrCAD Capture's Session Log (an Edit/RichEdit child of the Capture frame) via WM_GETTEXT.
 It does not recognise the Session Log: the last lines of EVERY Edit/RichEdit control of that Capture process with more
 than 200 characters are printed.  When an AI agent runs it, all of that text goes to the agent's model.
 Usage: powershell -NoProfile -File cap_sessionlog.ps1 [-Tail 60] [-CadenceRoot <17.2 root>]
#>
param(
    [int]$Tail = 60,
    [string]$CadenceRoot = 'C:\Cadence\Cadence_SPB_17.2-2016'
)
$src = @'
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public class CapLog {
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr h, EnumProc cb, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassNameW(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr SendMessageW(IntPtr h, uint m, IntPtr w, StringBuilder l);
  [DllImport("user32.dll")] public static extern IntPtr SendMessageW(IntPtr h, uint m, IntPtr w, IntPtr l);
  public static List<string> Read(uint pid) {
    var outl = new List<string>();
    EnumWindows((t, l) => { uint p; GetWindowThreadProcessId(t, out p); if (p != pid) return true;
      EnumChildWindows(t, (c, l2) => { var cs = new StringBuilder(256); GetClassNameW(c, cs, 256); string k = cs.ToString();
        if (k.StartsWith("RichEdit") || k == "Edit") { int n = (int)SendMessageW(c, 0x000E, IntPtr.Zero, IntPtr.Zero);
          if (n > 200) { var sb = new StringBuilder(n + 1); SendMessageW(c, 0x000D, (IntPtr)(n + 1), sb); outl.Add(k + "|" + n + "|" + sb.ToString()); } }
        return true; }, IntPtr.Zero);
      return true; }, IntPtr.Zero);
    return outl;
  }
}
'@
Add-Type -TypeDefinition $src
$pat = (Join-Path $CadenceRoot '*Capture.exe')
$p = Get-Process | Where-Object { $_.Path -like $pat } | Select-Object -First 1
if (-not $p) { "no Capture running from $CadenceRoot"; exit 1 }
foreach ($t in [CapLog]::Read([uint32]$p.Id)) {
  $parts = $t -split '\|', 3
  "== control $($parts[0]) length $($parts[1])"
  ($parts[2] -split "`r?`n") | Select-Object -Last $Tail
}
