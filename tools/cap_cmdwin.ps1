# cap_cmdwin.ps1 - an attempt to run a Tcl command in the OrCAD Capture Command
# Window; it did not work reliably (see guide/gotchas.md).
#
# WARNING: this drives a REAL, running Capture. Without -ProcessId it picks the
# first running Capture that has a main window, restores that window and brings
# it to the foreground, opens its Command Window (WM_COMMAND), types -Cmd into it
# and presses Enter with SendInput. Treat -Cmd as if it will run in that session:
# nothing here proves that it does not.
#
# Do not touch the desktop while it runs. The focus is checked ONCE, shortly
# before Enter; if another window comes to the front in between, the Enter goes
# to that window. -Cmd replaces whatever the input line already held.
#
#   powershell -File cap_cmdwin.ps1 -Cmd 'source {<repo>/capbridge.tcl}'
#
# How it works / what was learned probing Capture 17.2:
#  * The Command Window is a #32770 dialog child of OrCaptureFrame, created
#    hidden; menu command id 51003 (View > Toolbar > Command Window) toggles it.
#  * Its only child is a multiline Edit (ctrl id 7002).
#  * WM_SETTEXT is swallowed by Capture's subclass; EM_REPLACESEL, used here,
#    updates the visible text only. cap_type.ps1 found that Enter then runs
#    nothing. Both scripts are kept as records of attempts that did not work (see
#    guide/gotchas.md): do not rely on either one to run a command.
#  * Enter cannot be faked with PostMessage/WM_COMMAND - Capture executes the
#    line from PreTranslateMessage on real keyboard input, so the Enter key has
#    to go through SendInput. That needs the frame foreground and the edit
#    focused, both of which this script sets up and verifies first.
param(
    [Parameter(Mandatory=$true)][string]$Cmd,
    [int]$ProcessId = 0
)

$sig = @'
using System;
using System.Text;
using System.Runtime.InteropServices;
public class CapCmdWin {
    public delegate bool EnumProc(IntPtr hWnd, IntPtr lParam);
    [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr p, EnumProc cb, IntPtr l);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassNameW(IntPtr h, StringBuilder s, int m);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowTextW(IntPtr h, StringBuilder s, int m);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr SendMessageW(IntPtr h, uint m, IntPtr w, string l);
    [DllImport("user32.dll", CharSet=CharSet.Unicode, EntryPoint="SendMessageW")] public static extern IntPtr SendMessageSB(IntPtr h, uint m, IntPtr w, StringBuilder l);
    [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
    [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
    [DllImport("user32.dll")] public static extern IntPtr SetFocus(IntPtr h);
    [DllImport("user32.dll")] public static extern IntPtr GetFocus();
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern bool AttachThreadInput(uint a, uint b, bool t);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);
    [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId();
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int n);
    [DllImport("user32.dll")] public static extern uint SendInput(uint n, INPUT[] i, int cb);

    [StructLayout(LayoutKind.Sequential)]
    public struct KEYBDINPUT { public ushort wVk, wScan; public uint dwFlags, time; public IntPtr dwExtraInfo; }
    [StructLayout(LayoutKind.Explicit, Size=40)]
    public struct INPUT { [FieldOffset(0)] public uint type; [FieldOffset(8)] public KEYBDINPUT ki; }

    public const uint WM_COMMAND = 0x0111;
    public const uint EM_SETSEL = 0x00B1, EM_REPLACESEL = 0x00C2, WM_GETTEXT = 0x000D;
    public const int  ID_COMMAND_WINDOW = 51003;
    public const ushort VK_RETURN = 0x0D;
    public const uint KEYEVENTF_KEYUP = 0x0002;

    public static IntPtr Dlg = IntPtr.Zero, Edit = IntPtr.Zero;
    public static void Find(IntPtr frame) {
        Dlg = IntPtr.Zero; Edit = IntPtr.Zero;
        EnumChildWindows(frame, delegate(IntPtr h, IntPtr x) {
            StringBuilder t = new StringBuilder(256); GetWindowTextW(h, t, 256);
            StringBuilder c = new StringBuilder(256); GetClassNameW(h, c, 256);
            if (t.ToString() == "Command Window" && c.ToString() == "#32770") { Dlg = h; return false; }
            return true;
        }, IntPtr.Zero);
        if (Dlg == IntPtr.Zero) return;
        EnumChildWindows(Dlg, delegate(IntPtr h, IntPtr x) {
            StringBuilder c = new StringBuilder(256); GetClassNameW(h, c, 256);
            if (c.ToString() == "Edit") { Edit = h; return false; }
            return true;
        }, IntPtr.Zero);
    }

    public static void PressEnter() {
        INPUT[] inp = new INPUT[2];
        inp[0].type = 1; inp[0].ki.wVk = VK_RETURN;
        inp[1].type = 1; inp[1].ki.wVk = VK_RETURN; inp[1].ki.dwFlags = KEYEVENTF_KEYUP;
        SendInput(2, inp, Marshal.SizeOf(typeof(INPUT)));
    }
}
'@
Add-Type -TypeDefinition $sig

if ($ProcessId -eq 0) {
    $p = Get-Process Capture -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
    if ($null -eq $p) { Write-Error "no running Capture process found"; exit 1 }
    $ProcessId = $p.Id
}
$frame = (Get-Process -Id $ProcessId).MainWindowHandle

[CapCmdWin]::Find($frame)
if ([CapCmdWin]::Dlg -eq [IntPtr]::Zero) {
    [void][CapCmdWin]::PostMessage($frame, [CapCmdWin]::WM_COMMAND, [IntPtr][CapCmdWin]::ID_COMMAND_WINDOW, [IntPtr]::Zero)
    Start-Sleep -Milliseconds 1200
    [CapCmdWin]::Find($frame)
}
if ([CapCmdWin]::Edit -eq [IntPtr]::Zero) { Write-Error "Command Window edit control not found"; exit 1 }

$edit = [CapCmdWin]::Edit
[void][CapCmdWin]::ShowWindow($frame, 9)   # SW_RESTORE
[void][CapCmdWin]::SetForegroundWindow($frame)
Start-Sleep -Milliseconds 300

$tid  = [CapCmdWin]::GetWindowThreadProcessId($edit, [ref]$null)
$self = [CapCmdWin]::GetCurrentThreadId()
[void][CapCmdWin]::AttachThreadInput($self, $tid, $true)
try {
    [void][CapCmdWin]::SetFocus($edit)
    Start-Sleep -Milliseconds 150

    $fg = [CapCmdWin]::GetForegroundWindow()
    $fc = [CapCmdWin]::GetFocus()
    if ($fg -ne $frame -or $fc -ne $edit) {
        Write-Error ("cannot take focus safely (foreground={0} expected={1}, focus={2} expected={3}) - aborting so keystrokes do not land elsewhere" -f $fg, $frame, $fc, $edit)
        exit 2
    }

    [void][CapCmdWin]::SendMessage($edit, [CapCmdWin]::EM_SETSEL, [IntPtr]0, [IntPtr](-1))
    [void][CapCmdWin]::SendMessageW($edit, [CapCmdWin]::EM_REPLACESEL, [IntPtr]1, $Cmd)
    Start-Sleep -Milliseconds 150

    [CapCmdWin]::PressEnter()
    Start-Sleep -Milliseconds 900

    $sb = New-Object System.Text.StringBuilder 4096
    [void][CapCmdWin]::SendMessageSB($edit, [CapCmdWin]::WM_GETTEXT, [IntPtr]4096, $sb)
    $left = $sb.ToString()
    if ($left -eq "") { Write-Output "input line cleared after Enter -- this does NOT show that the command ran" }
    else { Write-Output ("WARN: input line still holds: '{0}'" -f $left) }
} finally {
    [void][CapCmdWin]::AttachThreadInput($self, $tid, $false)
}
