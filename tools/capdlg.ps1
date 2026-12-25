# capdlg.ps1 -- list / read / click Capture's modal #32770 dialogs from outside the process.
#
# WARNING: the listing covers the first running Capture found. -Click does not:
# it brings the window given by -Hwnd forward and posts WM_COMMAND <id> to it,
# WITHOUT checking that the window belongs to Capture or is a dialog. On a
# Capture dialog that presses the button, whatever it does to the open design. A
# wrong or outdated -Hwnd sends the same command to some other program's window.
#
# -Hwnd is HEXADECIMAL, as this script prints it (0x...). capture_dialog prints
# decimal handles; convert them first.
#
#   .\capdlg.ps1                          -> dump every visible #32770 of that Capture
#   .\capdlg.ps1 -Click <id> -Hwnd <hex>  -> PostMessage WM_COMMAND <id> to window <hex>
param(
    [int]$Click = 0,
    [string]$Hwnd = ""
)

$src = @'
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public class CapDlg {
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr h, EnumProc cb, IntPtr l);
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowTextW(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassNameW(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern int GetDlgCtrlID(IntPtr h);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);

  static List<IntPtr> found = new List<IntPtr>();
  static uint targetPid;
  static string Txt(IntPtr h){ var s=new StringBuilder(2048); GetWindowTextW(h,s,2048); return s.ToString(); }
  static string Cls(IntPtr h){ var s=new StringBuilder(256);  GetClassNameW(h,s,256);  return s.ToString(); }

  static bool TopCb(IntPtr h, IntPtr l){
    uint pid; GetWindowThreadProcessId(h, out pid);
    if (pid == targetPid && IsWindowVisible(h) && Cls(h) == "#32770") found.Add(h);
    return true;
  }
  static List<string> rows = new List<string>();
  static bool ChildCb(IntPtr h, IntPtr l){
    rows.Add(string.Format("    hwnd=0x{0:X8} id={1,-6} vis={2,-5} class={3,-10} text={4}",
      h.ToInt64(), GetDlgCtrlID(h), IsWindowVisible(h), Cls(h), Txt(h).Replace("\r\n"," | ").Replace("\n"," | ")));
    return true;
  }
  public static string DumpAll(uint pid){
    targetPid = pid; found.Clear(); rows.Clear();
    EnumWindows(TopCb, IntPtr.Zero);
    var sb = new StringBuilder();
    sb.AppendLine("visible #32770 dialogs owned by PID " + pid + ": " + found.Count);
    foreach (var d in found){
      sb.AppendLine("DIALOG hwnd=0x" + d.ToInt64().ToString("X8") + "  TITLE: " + Txt(d));
      rows.Clear();
      EnumChildWindows(d, ChildCb, IntPtr.Zero);
      foreach (var r in rows) sb.AppendLine(r);
    }
    return sb.ToString();
  }
  public static void Push(IntPtr dlg, int id){
    SetForegroundWindow(dlg);
    PostMessage(dlg, 0x0111, (IntPtr)id, IntPtr.Zero);
  }
}
'@
if (-not ("CapDlg" -as [type])) { Add-Type -TypeDefinition $src -Language CSharp }

$proc = Get-Process -Name Capture -ErrorAction SilentlyContinue | Select-Object -First 1
if ($null -eq $proc) { "Capture.exe is not running"; exit }

if ($Click -ne 0 -and $Hwnd -ne "") {
    [CapDlg]::Push([IntPtr]([Convert]::ToInt64($Hwnd, 16)), $Click)
    "posted WM_COMMAND id=$Click to $Hwnd"
    Start-Sleep -Milliseconds 800
}
[CapDlg]::DumpAll([uint32]$proc.Id)
