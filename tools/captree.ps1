# captree.ps1 -- read a SysTreeView32 that lives in ANOTHER process (Capture's
# Project Manager tree), by writing a TVITEMW into that process and reading the
# text buffer back out.
#
# WARNING: this acts on a REAL, running Capture (the first one found). It opens
# that process with VM read/write rights, allocates memory inside it
# (VirtualAllocEx), WRITES into it (WriteProcessMemory) and expands every tree
# node it visits (TVM_EXPAND). It changes what the Project Manager shows.
#
# DO NOT USE IT WHILE MORE THAN ONE CAPTURE IS RUNNING. The memory is always
# allocated in the first Capture found, but -Hwnd is not checked against it. If
# the tree belongs to another process, that process is handed an address that is
# not valid there; it may crash and lose its unsaved changes. The item layout is
# the 64-bit one, so a 32-bit target is not supported either.
#
# -Hwnd is HEXADECIMAL, as this script prints it (0x...).
#
#   .\captree.ps1                  # find every SysTreeView32 in Capture and dump each
#   .\captree.ps1 -Hwnd <hex>      # dump just this one
#
# WHY THIS EXISTS.  It is the only way to answer "did Capture actually accept my
# .opj edit?" without asking a human to look.  A library entry that Capture
# silently ignored looks IDENTICAL in the file on disk to one it accepted -- and
# on the next CloseProject the ignored one is quietly stripped.  The tree is the
# only readable place where Capture's own model is visible.  Measured 2026-08-06:
# the nested-in-(Folder "Library") spelling produced an empty Library node in a
# 17.2 session, which is what proved it wrong.
#
# TWO PASSES ARE DELIBERATE.  An unexpanded node answers TVGN_CHILD with 0, i.e.
# "no children", which is indistinguishable from an empty folder -- exactly the
# thing being measured.  The walk sends TVE_EXPAND to every node it visits, and
# runs twice so nodes revealed by the first pass are read by the second.
param([string]$Hwnd = "")

$src = @'
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public class CapTree {
  const int TVM_GETNEXTITEM = 0x110A, TVM_GETITEMW = 0x113E, TVM_EXPAND = 0x1102;
  const int TVGN_ROOT = 0, TVGN_NEXT = 1, TVGN_CHILD = 4, TVE_EXPAND = 0x0002;
  const uint TVIF_TEXT = 0x0001;
  const uint PROCESS_VM = 0x0008 | 0x0010 | 0x0020 | 0x0400;
  const uint MEM_COMMIT = 0x1000, MEM_RESERVE = 0x2000, PAGE_RW = 0x04, MEM_RELEASE = 0x8000;

  [DllImport("user32.dll")] static extern IntPtr SendMessageW(IntPtr h, int m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr h, EnumProc cb, IntPtr l);
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassNameW(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowTextW(IntPtr h, StringBuilder s, int n);
  [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(uint a, bool i, uint p);
  [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
  [DllImport("kernel32.dll")] static extern IntPtr VirtualAllocEx(IntPtr p, IntPtr a, IntPtr s, uint t, uint pr);
  [DllImport("kernel32.dll")] static extern bool VirtualFreeEx(IntPtr p, IntPtr a, IntPtr s, uint t);
  [DllImport("kernel32.dll")] static extern bool WriteProcessMemory(IntPtr p, IntPtr a, byte[] b, IntPtr n, out IntPtr w);
  [DllImport("kernel32.dll")] static extern bool ReadProcessMemory(IntPtr p, IntPtr a, byte[] b, IntPtr n, out IntPtr r);

  // x64 TVITEMW: mask@0, hItem@8, state@16, stateMask@20, pszText@24,
  // cchTextMax@32, iImage@36, iSelectedImage@40, cChildren@44, lParam@48 -> 56 bytes
  const int ITEMSIZE = 56, TEXTBYTES = 1024;
  static IntPtr hp, remote, remoteText;

  static string Cls(IntPtr h){ var s = new StringBuilder(64); GetClassNameW(h, s, 64); return s.ToString(); }
  static string Txt(IntPtr h){ var s = new StringBuilder(256); GetWindowTextW(h, s, 256); return s.ToString(); }

  static uint pidT;
  static List<IntPtr> tops = new List<IntPtr>();
  static List<IntPtr> trees = new List<IntPtr>();
  static bool TopCb(IntPtr h, IntPtr l){ uint p; GetWindowThreadProcessId(h, out p); if (p == pidT) tops.Add(h); return true; }
  static bool KidCb(IntPtr h, IntPtr l){ if (Cls(h) == "SysTreeView32") trees.Add(h); return true; }

  public static List<IntPtr> Find(uint pid){
    pidT = pid; tops.Clear(); trees.Clear();
    EnumWindows(TopCb, IntPtr.Zero);
    foreach (var t in tops) EnumChildWindows(t, KidCb, IntPtr.Zero);
    return trees;
  }

  static string ItemText(IntPtr tree, IntPtr item){
    var b = new byte[ITEMSIZE];
    BitConverter.GetBytes((uint)TVIF_TEXT).CopyTo(b, 0);
    BitConverter.GetBytes((long)item).CopyTo(b, 8);
    BitConverter.GetBytes((long)remoteText).CopyTo(b, 24);
    BitConverter.GetBytes((int)(TEXTBYTES / 2)).CopyTo(b, 32);
    IntPtr w; WriteProcessMemory(hp, remote, b, (IntPtr)ITEMSIZE, out w);
    SendMessageW(tree, TVM_GETITEMW, IntPtr.Zero, remote);
    var t = new byte[TEXTBYTES]; IntPtr r;
    ReadProcessMemory(hp, remoteText, t, (IntPtr)TEXTBYTES, out r);
    string s = Encoding.Unicode.GetString(t);
    int z = s.IndexOf('\0');
    return z >= 0 ? s.Substring(0, z) : s;
  }

  static void Walk(IntPtr tree, IntPtr item, int depth, StringBuilder sb, int[] budget){
    while (item != IntPtr.Zero && budget[0]-- > 0){
      SendMessageW(tree, TVM_EXPAND, (IntPtr)TVE_EXPAND, item);
      sb.AppendLine(new string(' ', depth * 2) + "- " + ItemText(tree, item));
      IntPtr child = SendMessageW(tree, TVM_GETNEXTITEM, (IntPtr)TVGN_CHILD, item);
      if (child != IntPtr.Zero) Walk(tree, child, depth + 1, sb, budget);
      item = SendMessageW(tree, TVM_GETNEXTITEM, (IntPtr)TVGN_NEXT, item);
    }
  }

  public static string Dump(IntPtr tree, uint pid){
    hp = OpenProcess(PROCESS_VM, false, pid);
    if (hp == IntPtr.Zero) return "OpenProcess failed (err " + Marshal.GetLastWin32Error() + ")";
    remote = VirtualAllocEx(hp, IntPtr.Zero, (IntPtr)(ITEMSIZE + TEXTBYTES), MEM_COMMIT | MEM_RESERVE, PAGE_RW);
    if (remote == IntPtr.Zero){ CloseHandle(hp); return "VirtualAllocEx failed"; }
    remoteText = (IntPtr)(remote.ToInt64() + ITEMSIZE);
    var sb = new StringBuilder();
    IntPtr root = SendMessageW(tree, TVM_GETNEXTITEM, (IntPtr)TVGN_ROOT, IntPtr.Zero);
    if (root != IntPtr.Zero){
      Walk(tree, root, 0, new StringBuilder(), new int[]{400});   // pass 1: expand
      Walk(tree, root, 0, sb, new int[]{400});                    // pass 2: read
    }
    VirtualFreeEx(hp, remote, IntPtr.Zero, MEM_RELEASE);
    CloseHandle(hp);
    return sb.Length == 0 ? "(tree is empty or unreadable)" : sb.ToString();
  }
}
'@
if (-not ("CapTree" -as [type])) { Add-Type -TypeDefinition $src -Language CSharp }

$proc = Get-Process -Name Capture -ErrorAction SilentlyContinue | Select-Object -First 1
if ($null -eq $proc) { "Capture.exe is not running"; exit }

if ($Hwnd -ne "") {
    [CapTree]::Dump([IntPtr]([Convert]::ToInt64($Hwnd, 16)), [uint32]$proc.Id)
} else {
    foreach ($t in [CapTree]::Find([uint32]$proc.Id)) {
        "===== SysTreeView32 0x{0:X8} =====" -f $t.ToInt64()
        [CapTree]::Dump($t, [uint32]$proc.Id)
    }
}
