# capmenu.ps1 -- send a menu command to Capture's main frame from outside the
# process, and list the menu ids so you never have to guess one.
#
# WARNING: this acts on a REAL, running Capture (the first one found). With -Id
# it brings the frame to the foreground and posts WM_COMMAND <id> to it -- the
# same as choosing that menu item, including any dialog it opens.
#
#   .\capmenu.ps1                    # dump File/Edit/Design menu ids + grayed state
#   .\capmenu.ps1 -Id 2185           # File > New > Design
#   .\capmenu.ps1 -Id 13928          # File > Open > Project...
#
# WHY.  Some things have no Tcl route at all.  `capOpenProject` opens a modal and
# is refused by the bridge; there is no `capNewDesign`.  File > New > Design
# (id 2185) is the ONLY way to get a fresh design that the Project Manager is
# focused on -- and that focus is what `OPage` acts on, so getting it wrong means
# caparray places every part and draws no wires at all, silently.
#
# ALWAYS CHECK FOR A DIALOG AFTERWARDS (tools\capdlg.ps1).  A menu command that
# opens one blocks the bridge until somebody clears it.
param(
    [int]$Id = 0
)

$src = @'
using System;
using System.Text;
using System.Runtime.InteropServices;
public class CapMenu {
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassNameW(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] static extern IntPtr GetMenu(IntPtr h);
  [DllImport("user32.dll")] static extern int GetMenuItemCount(IntPtr m);
  [DllImport("user32.dll")] static extern IntPtr GetSubMenu(IntPtr m, int i);
  [DllImport("user32.dll")] static extern uint GetMenuItemID(IntPtr m, int i);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetMenuStringW(IntPtr m, uint id, StringBuilder s, int n, uint f);
  [DllImport("user32.dll")] static extern uint GetMenuState(IntPtr m, uint id, uint f);
  const uint MFBP = 0x400;

  static uint pidT; public static IntPtr Frame = IntPtr.Zero;
  static string Cls(IntPtr h){ var s = new StringBuilder(64); GetClassNameW(h, s, 64); return s.ToString(); }
  static bool Cb(IntPtr h, IntPtr l){
    uint p; GetWindowThreadProcessId(h, out p);
    if (p == pidT && IsWindowVisible(h) && Cls(h) == "OrCaptureFrame") Frame = h;
    return true;
  }
  public static IntPtr Find(uint pid){ pidT = pid; Frame = IntPtr.Zero; EnumWindows(Cb, IntPtr.Zero); return Frame; }

  public static void Send(IntPtr frame, int id){
    SetForegroundWindow(frame);
    PostMessage(frame, 0x0111, (IntPtr)id, IntPtr.Zero);   // WM_COMMAND
  }

  public static string Dump(IntPtr frame){
    IntPtr bar = GetMenu(frame);
    if (bar == IntPtr.Zero) return "no menu bar on the frame";
    var sb = new StringBuilder();
    int n = GetMenuItemCount(bar);
    for (int i = 0; i < n; i++){
      var t = new StringBuilder(128); GetMenuStringW(bar, (uint)i, t, 128, MFBP);
      string top = t.ToString();
      if (top.Length == 0) continue;
      IntPtr sub = GetSubMenu(bar, i);
      if (sub == IntPtr.Zero) continue;
      sb.AppendLine("MENU [" + top + "]");
      int m = GetMenuItemCount(sub);
      for (int j = 0; j < m; j++){
        var t2 = new StringBuilder(128); GetMenuStringW(sub, (uint)j, t2, 128, MFBP);
        if (t2.Length == 0) continue;
        uint st = GetMenuState(sub, (uint)j, MFBP);
        string flags = ((st & 0x1) != 0 ? "GRAYED " : "") + ((st & 0x2) != 0 ? "DISABLED " : "");
        IntPtr s2 = GetSubMenu(sub, j);
        sb.AppendLine("   id=" + (int)GetMenuItemID(sub, j) + "  " + flags + "'" +
                      t2.ToString().Replace("\t", " | ") + "'" + (s2 != IntPtr.Zero ? "  [submenu]" : ""));
        if (s2 != IntPtr.Zero){
          int k = GetMenuItemCount(s2);
          for (int q = 0; q < k; q++){
            var t3 = new StringBuilder(128); GetMenuStringW(s2, (uint)q, t3, 128, MFBP);
            if (t3.Length == 0) continue;
            sb.AppendLine("        id=" + (int)GetMenuItemID(s2, q) + "  '" +
                          t3.ToString().Replace("\t", " | ") + "'");
          }
        }
      }
    }
    return sb.ToString();
  }
}
'@
if (-not ("CapMenu" -as [type])) { Add-Type -TypeDefinition $src -Language CSharp }

$proc = Get-Process -Name Capture -ErrorAction SilentlyContinue | Select-Object -First 1
if ($null -eq $proc) { "Capture.exe is not running"; exit }
$frame = [CapMenu]::Find([uint32]$proc.Id)
if ($frame -eq [IntPtr]::Zero) { "no visible OrCaptureFrame window"; exit }

if ($Id -ne 0) {
    [CapMenu]::Send($frame, $Id)
    "posted WM_COMMAND id=$Id to frame 0x{0:X8}" -f $frame.ToInt64()
    Start-Sleep -Milliseconds 2500
    "--- dialogs now up (a menu command that opens one blocks the bridge) ---"
    & (Join-Path $PSScriptRoot "capdlg.ps1")
} else {
    [CapMenu]::Dump($frame)
}
