# capmdi.ps1 -- enumerate Capture's MDI children, optionally activate one.
#
# WARNING: the listing covers the first running Capture found. -Activate sends
# WM_MDIACTIVATE to the PARENT of the window you name, without checking that
# either window belongs to Capture. For a Capture page window that changes the
# active page under the user; with a wrong handle the message goes to some other
# program's window, and the reply still calls it "MDIClient".
#
#   .\capmdi.ps1                        -> list top-level windows, MDIClient and its children
#   .\capmdi.ps1 -Activate <childHwndHex>
param([string]$Activate = "")

$src = @'
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public class CapMdi {
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr h, EnumProc cb, IntPtr l);
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowTextW(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassNameW(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] public static extern IntPtr SendMessageW(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern IntPtr GetParent(IntPtr h);

  static uint targetPid;
  static List<IntPtr> tops = new List<IntPtr>();
  static List<IntPtr> kids = new List<IntPtr>();
  static string Txt(IntPtr h){ var s=new StringBuilder(1024); GetWindowTextW(h,s,1024); return s.ToString(); }
  static string Cls(IntPtr h){ var s=new StringBuilder(256);  GetClassNameW(h,s,256);  return s.ToString(); }

  static bool TopCb(IntPtr h, IntPtr l){
    uint pid; GetWindowThreadProcessId(h, out pid);
    if (pid == targetPid) tops.Add(h);
    return true;
  }
  static bool KidCb(IntPtr h, IntPtr l){ kids.Add(h); return true; }

  public static string Dump(uint pid){
    targetPid = pid; tops.Clear();
    EnumWindows(TopCb, IntPtr.Zero);
    var sb = new StringBuilder();
    foreach (var t in tops){
      sb.AppendLine("TOP  hwnd=0x" + t.ToInt64().ToString("X8") + " vis=" + IsWindowVisible(t) + " class=" + Cls(t) + " text=" + Txt(t));
      kids.Clear();
      EnumChildWindows(t, KidCb, IntPtr.Zero);
      foreach (var k in kids){
        string c = Cls(k);
        if (c == "MDIClient"){
          sb.AppendLine("  MDICLIENT hwnd=0x" + k.ToInt64().ToString("X8"));
          var sub = new List<IntPtr>();
          kids2.Clear();
          EnumChildWindows(k, Kid2Cb, IntPtr.Zero);
          foreach (var m in kids2){
            if (GetParent(m) == k)
              sb.AppendLine("    MDICHILD hwnd=0x" + m.ToInt64().ToString("X8") + " vis=" + IsWindowVisible(m) + " class=" + Cls(m) + " text=" + Txt(m));
          }
        }
      }
    }
    return sb.ToString();
  }
  static List<IntPtr> kids2 = new List<IntPtr>();
  static bool Kid2Cb(IntPtr h, IntPtr l){ kids2.Add(h); return true; }

  public static string Activate(IntPtr child){
    IntPtr mdiClient = GetParent(child);
    // WM_MDIACTIVATE = 0x0222
    SendMessageW(mdiClient, 0x0222, child, IntPtr.Zero);
    return "sent WM_MDIACTIVATE to MDIClient 0x" + mdiClient.ToInt64().ToString("X8") + " for child 0x" + child.ToInt64().ToString("X8");
  }
}
'@
if (-not ("CapMdi" -as [type])) { Add-Type -TypeDefinition $src -Language CSharp }

$proc = Get-Process -Name Capture -ErrorAction SilentlyContinue | Select-Object -First 1
if ($null -eq $proc) { "Capture.exe is not running"; exit }

if ($Activate -ne "") {
    [CapMdi]::Activate([IntPtr]([Convert]::ToInt64($Activate, 16)))
    Start-Sleep -Milliseconds 600
}
[CapMdi]::Dump([uint32]$proc.Id)
