# cap_type.ps1 - an attempt to run a Tcl command in the OrCAD Capture Command
# Window; it did not work reliably (see guide/gotchas.md).
#
# WARNING: this drives a REAL, running Capture. Without -ProcessId it picks the
# first running Capture that has a main window, brings it to the foreground,
# opens its Command Window (WM_COMMAND), switches the IME off for the duration,
# types -Cmd with SendInput keystrokes and presses Enter unless -NoEnter is
# given. Treat -Cmd as if it will run in that session: nothing here proves that it
# does not.
#
# Do not touch the desktop while it runs. The focus is checked ONCE, before the
# typing starts; if another window comes to the front after that, the remaining
# keystrokes and the Enter go to that window. Anything already typed in the
# Command Window's input line is cleared first. Before Enter the line is compared
# with -Cmd WITHOUT regard to case, so a command typed with the wrong case (Caps
# Lock on, for example) is still run.
#
#   powershell -File cap_type.ps1 -Cmd 'source {<repo>/capbridge.tcl}'
#
# What had to be worked out (probed against a live Capture 17.2):
#  * The Command Window is a #32770 dialog child of OrCaptureFrame, created
#    hidden; menu command id 51003 (View > Toolbar > Command Window) shows it.
#    Its input control is a multiline Edit (ctrl id 7002).
#  * WM_SETTEXT is swallowed by Capture's subclass. EM_REPLACESEL does update
#    the visible text, but Enter then runs nothing: the control keeps its own
#    input buffer that only real input-queue events feed. So the command has
#    to be typed for real.
#  * Plain VK keystrokes get eaten by the Traditional Chinese IME (they come
#    out as hanzi), and KEYEVENTF_UNICODE injection is swallowed entirely.
#    The fix is to close the IME (WM_IME_CONTROL / IMC_SETOPENSTATUS) for the
#    duration, then restore the user's original IME state.
param(
    [Parameter(Mandatory=$true)][string]$Cmd,
    [int]$ProcessId = 0,
    [switch]$NoEnter
)

$sig = @'
using System;
using System.Text;
using System.Runtime.InteropServices;
public class CapType {
    public delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr p, EnumProc cb, IntPtr l);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassNameW(IntPtr h, StringBuilder s, int m);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowTextW(IntPtr h, StringBuilder s, int m);
    [DllImport("user32.dll", CharSet=CharSet.Unicode, EntryPoint="SendMessageW")] public static extern IntPtr GetTxt(IntPtr h, uint m, IntPtr w, StringBuilder l);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr SendMessageW(IntPtr h, uint m, IntPtr w, string l);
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
    [DllImport("user32.dll", SetLastError=true)] public static extern uint SendInput(uint n, INPUT[] i, int cb);
    [DllImport("user32.dll")] public static extern short VkKeyScanExW(char c, IntPtr hkl);
    [DllImport("user32.dll")] public static extern IntPtr GetKeyboardLayout(uint tid);
    [DllImport("imm32.dll")] public static extern IntPtr ImmGetDefaultIMEWnd(IntPtr h);

    [StructLayout(LayoutKind.Sequential)] public struct KEYBDINPUT { public ushort wVk, wScan; public uint dwFlags, time; public IntPtr dwExtraInfo; }
    [StructLayout(LayoutKind.Explicit, Size=40)] public struct INPUT { [FieldOffset(0)] public uint type; [FieldOffset(8)] public KEYBDINPUT ki; }

    public const uint KEYEVENTF_KEYUP = 0x0002;
    public const ushort VK_SHIFT = 0x10, VK_CONTROL = 0x11, VK_MENU = 0x12;
    public const uint WM_IME_CONTROL = 0x0283;
    public const int IMC_GETOPENSTATUS = 0x0005, IMC_SETOPENSTATUS = 0x0006;
    public const int ID_COMMAND_WINDOW = 51003;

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

    static void Key(ushort vk, bool up) {
        INPUT[] a = new INPUT[1];
        a[0].type = 1; a[0].ki.wVk = vk; a[0].ki.dwFlags = up ? KEYEVENTF_KEYUP : 0;
        SendInput(1, a, Marshal.SizeOf(typeof(INPUT)));
    }
    public static void Tap(ushort vk) { Key(vk, false); Key(vk, true); }

    public static bool TypeString(string s, IntPtr hkl) {
        foreach (char c in s) {
            short vs = VkKeyScanExW(c, hkl);
            if (vs == -1) return false;
            ushort vk = (ushort)(vs & 0xFF);
            int st = (vs >> 8) & 0xFF;
            if ((st & 1) != 0) Key(VK_SHIFT, false);
            if ((st & 2) != 0) Key(VK_CONTROL, false);
            if ((st & 4) != 0) Key(VK_MENU, false);
            Key(vk, false); Key(vk, true);
            if ((st & 4) != 0) Key(VK_MENU, true);
            if ((st & 2) != 0) Key(VK_CONTROL, true);
            if ((st & 1) != 0) Key(VK_SHIFT, true);
            System.Threading.Thread.Sleep(4);
        }
        return true;
    }

    public static int ImeOpen(IntPtr edit) {
        IntPtr ime = ImmGetDefaultIMEWnd(edit);
        if (ime == IntPtr.Zero) return -1;
        return (int)SendMessage(ime, WM_IME_CONTROL, (IntPtr)IMC_GETOPENSTATUS, IntPtr.Zero);
    }
    public static void ImeSet(IntPtr edit, int open) {
        IntPtr ime = ImmGetDefaultIMEWnd(edit);
        if (ime != IntPtr.Zero) SendMessage(ime, WM_IME_CONTROL, (IntPtr)IMC_SETOPENSTATUS, (IntPtr)open);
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

[CapType]::Find($frame)
if ([CapType]::Dlg -eq [IntPtr]::Zero) {
    [void][CapType]::PostMessage($frame, 0x0111, [IntPtr][CapType]::ID_COMMAND_WINDOW, [IntPtr]::Zero)
    Start-Sleep -Milliseconds 1200
    [CapType]::Find($frame)
}
if ([CapType]::Edit -eq [IntPtr]::Zero) { Write-Error "Command Window edit control not found"; exit 1 }
$edit = [CapType]::Edit

[void][CapType]::ShowWindow($frame, 9)
[void][CapType]::SetForegroundWindow($frame)
Start-Sleep -Milliseconds 400
$tid  = [CapType]::GetWindowThreadProcessId($edit, [ref]$null)
$self = [CapType]::GetCurrentThreadId()
$hkl  = [CapType]::GetKeyboardLayout($tid)
[void][CapType]::AttachThreadInput($self, $tid, $true)

$imeWas = -1
try {
    [void][CapType]::SetFocus($edit)
    Start-Sleep -Milliseconds 250
    if ([CapType]::GetForegroundWindow() -ne $frame -or [CapType]::GetFocus() -ne $edit) {
        Write-Error "could not focus the Command Window input - aborting so keystrokes do not land elsewhere"
        exit 2
    }

    $imeWas = [CapType]::ImeOpen($edit)
    if ($imeWas -gt 0) {
        [CapType]::ImeSet($edit, 0)
        Start-Sleep -Milliseconds 250
        Write-Output ("IME temporarily closed (was open={0}, now open={1})" -f $imeWas, [CapType]::ImeOpen($edit))
    }

    # clear the visible line without keystrokes (no hotkey can misfire this way)
    [void][CapType]::SendMessage($edit, 0x00B1, [IntPtr]0, [IntPtr](-1))
    [void][CapType]::SendMessageW($edit, 0x00C2, [IntPtr]0, "")
    Start-Sleep -Milliseconds 100

    if (-not [CapType]::TypeString($Cmd, $hkl)) {
        Write-Error "command contains a character the active keyboard layout cannot type"
        exit 3
    }
    Start-Sleep -Milliseconds 300

    $sb = New-Object System.Text.StringBuilder 8192
    [void][CapType]::GetTxt($edit, 0x000D, [IntPtr]8192, $sb)
    $shown = $sb.ToString()
    Write-Output ("typed  : '{0}'" -f $shown)
    if ($shown -ne $Cmd) {
        Write-Error "input line does not match the command - not pressing Enter"
        exit 4
    }

    if (-not $NoEnter) {
        [CapType]::Tap(0x0D)
        Start-Sleep -Milliseconds 1000
        $sb2 = New-Object System.Text.StringBuilder 8192
        [void][CapType]::GetTxt($edit, 0x000D, [IntPtr]8192, $sb2)
        $left = $sb2.ToString()
        if ($left -eq "") { Write-Output "input line cleared after Enter -- this does NOT show that the command ran" }
        else { Write-Output ("after Enter still: '{0}'" -f $left) }
    }
} finally {
    if ($imeWas -gt 0) { [CapType]::ImeSet($edit, $imeWas) }
    [void][CapType]::AttachThreadInput($self, $tid, $false)
}
