#!/usr/bin/env python3
"""capture_host.py - the Windows host side of the bridge.

Three questions live here, and they are together because they share one root:
WHICH Capture install are we talking about?

  1. Which installs exist, and which one can actually serve the bridge?
  2. How do we start it, and how do we know it came up?
  3. When it stops answering, what does the modal dialog actually SAY?

WHY "WHICH INSTALL" IS NOT A DETAIL.  Measured 2026-08-31 on a machine where
TWO installs are present,

    C:\\Cadence\\Cadence_SPB_17.2-2016     <- the one that was running
    C:\\Cadence\\Cadence_SPB_17.4-2019

and the autoload shim that starts the bridge is installed in 17.2 ONLY.
Launching 17.4 therefore produces a Capture that looks perfectly healthy and
never answers the bridge -- a failure that reads as "the bridge is broken" when
it is really "the wrong Capture is running".  pick_install() refuses to guess
between installs for exactly that reason.

THE SPLIT.  Everything above the PURE marker is decision logic with no
filesystem, no subprocess and no Win32 in it, so mock/host_test.py can pin the
measured two-install case offline, on any machine.  The measurement that found
the bug needed particular hardware; the test that keeps it fixed must not.
"""
from __future__ import annotations

import glob
import os
import re
import subprocess
import sys
import time

# The conventional install root. Cadence's installer defaults here; a
# non-default location is picked up from CDS_INST_DIR instead.
CADENCE_ROOTS = (r"C:\Cadence",)

# Relative to an install root.
EXE_REL = os.path.join("tools", "bin", "Capture.exe")
AUTOLOAD_REL = os.path.join("tools", "capture", "tclscripts", "capAutoLoad")
SHIM_NAME = "capbridgeInit.tcl"

_RELEASE_RE = re.compile(r"SPB[-_]?(\d+\.\d+)", re.IGNORECASE)


# ===========================================================================
# PURE -- no filesystem, no subprocess, no Win32.
# ===========================================================================
def release_of(path: str) -> str:
    """Release token ("17.2") out of an install path, or "".

    The install DIRECTORY is named by the installer, not by the release: a 17.2
    tree lands in Cadence_SPB_17.2-2016.  This is the Python twin of
    ::ccbp::_release in capbridge_caparray.tcl; the two must agree, because
    they answer the same question on either side of the bridge.
    """
    m = _RELEASE_RE.search(path or "")
    return m.group(1) if m else ""


def pick_install(installs: list, want_release: str = "") -> tuple:
    """Choose the install to launch. Returns (install_or_None, reason).

    The reason is returned on SUCCESS too, because "which Capture did you
    start, and why that one" is the first thing anyone debugging a silent
    bridge needs, and reconstructing it afterwards is guesswork.

    Rules, in order:
      * only installs that carry the shim are candidates -- without it the
        bridge never starts and the launch is a lie
      * a wanted release is a REQUIREMENT, not a preference
      * exactly one candidate -> that one
      * more than one -> REFUSE. Guessing which Capture the user meant is how
        you end up with two running and neither doing what was asked.
    """
    if not installs:
        return None, "no Capture.exe found under any known Cadence root"

    with_shim = [i for i in installs if i.get("has_shim")]
    if not with_shim:
        where = ", ".join(sorted(i["root"] for i in installs))
        return None, (
            f"found {len(installs)} Capture install(s) ({where}) but NONE "
            f"carries the autoload shim {SHIM_NAME}. Launching one would give "
            f"a Capture that runs and never answers the bridge. Install the "
            f"shim into <install>\\{AUTOLOAD_REL}\\{SHIM_NAME} first.")

    if want_release:
        matched = [i for i in with_shim if i["release"] == want_release]
        if not matched:
            have = ", ".join(sorted(i["release"] or "?" for i in with_shim))
            return None, (f"no install with the shim matches release "
                          f"{want_release} (have: {have}); refusing to "
                          f"substitute another release")
        with_shim = matched

    if len(with_shim) > 1:
        where = "\n  ".join(f"{i['release'] or '?'}  {i['exe']}"
                            for i in sorted(with_shim, key=lambda x: x["root"]))
        return None, (
            f"{len(with_shim)} installs carry the shim and nothing says which "
            f"one you meant:\n  {where}\n"
            f"Name one with the `release` argument (e.g. release=\"17.2\").")

    only = with_shim[0]
    return only, (f"the only install carrying {SHIM_NAME} "
                  f"(release {only['release'] or 'unknown'})")


def parse_dialog(title: str, children: list) -> dict:
    """Turn a raw child-control list into a readable dialog record.

    PURE so the shape can be tested without a live dialog on screen.

    `children` is [(class, text, hwnd, visible)].  Static controls carry the
    MESSAGE -- which is the part the old title-only probe could not see, and
    the part that decides whether a dialog is safe to dismiss.
    """
    body, buttons = [], []
    for cls, text, hwnd, visible in children:
        low = (cls or "").lower()
        text = (text or "").strip()
        if low.startswith("button"):
            if text:
                buttons.append({"text": text, "hwnd": hwnd, "visible": visible})
        elif low.startswith("static") and text:
            body.append(text)
    return {
        "title": (title or "").strip(),
        "body": "\n".join(body),
        "buttons": buttons,
    }


def find_button(dialog: dict, label: str) -> tuple:
    """Locate the button to click. Returns (button_or_None, reason).

    Match is EXACT after stripping, then case-insensitive, and an ambiguous
    label is refused rather than resolved.  Windows button labels carry an
    accelerator ampersand ("&Yes"), so that is stripped for comparison but the
    original is what gets reported back.

    Refusing ambiguity matters more here than usual: the caller is about to
    press a button in a dialog it cannot see, and "OK" versus "OK to All" is
    the difference between one action and every action.
    """
    if not label or not label.strip():
        return None, ("no button named. Dismissing a dialog requires naming "
                      "the button explicitly -- there is no default.")
    want = label.strip().replace("&", "").casefold()
    hits = [b for b in dialog.get("buttons", [])
            if b["text"].replace("&", "").strip().casefold() == want]
    if not hits:
        have = ", ".join(repr(b["text"]) for b in dialog.get("buttons", []))
        return None, f"no button matches {label!r}; this dialog has: {have or 'none'}"
    if len(hits) > 1:
        return None, (f"{len(hits)} buttons match {label!r}; refusing to guess "
                      f"which one")
    return hits[0], f"matched button {hits[0]['text']!r}"


# ===========================================================================
# IMPURE -- filesystem, subprocess, Win32.
# ===========================================================================
def _search_roots() -> list:
    roots = list(CADENCE_ROOTS)
    inst = (os.environ.get("CDS_INST_DIR") or "").strip()
    if inst:
        # CDS_INST_DIR points AT an install; its parent is the search root.
        roots.append(os.path.dirname(os.path.normpath(inst)))
    out, seen = [], set()
    for r in roots:
        key = os.path.normcase(os.path.normpath(r))
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def find_installs() -> list:
    """Every Cadence install carrying a Capture.exe, newest release first."""
    found: dict = {}
    for root in _search_roots():
        for exe in glob.glob(os.path.join(root, "*", EXE_REL)):
            inst_root = os.path.dirname(os.path.dirname(os.path.dirname(exe)))
            key = os.path.normcase(inst_root)
            if key in found:
                continue
            shim = os.path.join(inst_root, AUTOLOAD_REL, SHIM_NAME)
            found[key] = {
                "root": inst_root,
                "exe": exe,
                "release": release_of(inst_root),
                "has_shim": os.path.isfile(shim),
                "shim": shim,
            }
    def sort_key(i):
        try:
            return [int(p) for p in i["release"].split(".")] if i["release"] else [-1]
        except ValueError:
            return [-1]
    return sorted(found.values(), key=sort_key, reverse=True)


def running_pids() -> tuple:
    """(PIDs of running Capture.exe, error). Toolhelp snapshot via ctypes.

    ctypes rather than a PowerShell probe: this can be called on the hot path
    before every bridge client, and spawning powershell.exe there would put a
    ~1 s tax on operations that are otherwise milliseconds.

    ★ IT RETURNS THE ERROR BECAUSE AN EMPTY LIST IS AMBIGUOUS.  This used to
    return a bare list and swallow every failure into `[]`, which reads as "no
    Capture is running" -- and the caller's response to that is to START one.
    A probe that cannot see is not the same as a machine with nothing on it,
    and conflating them turns a broken probe into a second Capture holding the
    same design. Callers must treat a non-empty error as "unknown", never as
    "none".

    ON THE ANSI ENTRY POINTS, so nobody has to re-litigate it: kernel32 exports
    Process32First/Process32Next (ANSI) alongside the W pair -- both resolve on
    this build, checked 2026-09-01 -- and PROCESSENTRY32 below is the matching
    ANSI layout (szExeFile as c_char). Verified against Get-Process the same
    day: identical PID. The A variant mangles non-ASCII image names, which does
    not reach "Capture.exe".
    """
    if not sys.platform.startswith("win"):
        return [], "not Windows"
    try:
        import ctypes
        import ctypes.wintypes as wt

        TH32CS_SNAPPROCESS = 0x00000002
        INVALID = ctypes.c_void_p(-1).value

        class ENTRY(ctypes.Structure):
            _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD),
                        ("th32ProcessID", wt.DWORD),
                        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                        ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                        ("th32ParentProcessID", wt.DWORD),
                        ("pcPriClassBase", ctypes.c_long),
                        ("dwFlags", wt.DWORD), ("szExeFile", ctypes.c_char * 260)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
        snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if not snap or snap == INVALID:
            return [], f"CreateToolhelp32Snapshot failed (err {ctypes.get_last_error()})"
        try:
            e = ENTRY()
            e.dwSize = ctypes.sizeof(ENTRY)
            out = []
            if not k32.Process32First(ctypes.c_void_p(snap), ctypes.byref(e)):
                return [], f"Process32First failed (err {ctypes.get_last_error()})"
            while True:
                if e.szExeFile.decode("latin-1").lower() == "capture.exe":
                    out.append(int(e.th32ProcessID))
                if not k32.Process32Next(ctypes.c_void_p(snap), ctypes.byref(e)):
                    break
            return out, ""
        finally:
            k32.CloseHandle(ctypes.c_void_p(snap))
    except Exception as exc:  # noqa: BLE001 - triage that dies is worthless
        return [], f"{type(exc).__name__}: {exc}"


def start(exe: str) -> tuple:
    """Start Capture detached. Returns (ok, message).

    Detached and with stdin on the null device: this server's own stdin carries
    JSON-RPC traffic and must never be inherited by a GUI child, and a child
    that dies with the server would defeat the point of starting it.
    """
    if not os.path.isfile(exe):
        return False, f"not a file: {exe}"
    try:
        flags = 0
        if sys.platform.startswith("win"):
            flags = (getattr(subprocess, "DETACHED_PROCESS", 0)
                     | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        subprocess.Popen(
            [exe], cwd=os.path.dirname(exe), stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=flags, close_fds=True)
        return True, f"started {exe}"
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"


def wait_for_bridge(ping, deadline_s: float, poll_s: float = 1.5) -> tuple:
    """Poll `ping` until it reports healthy or the deadline passes.

    Capture takes tens of seconds to reach the point where the autoload hook
    has run, so the caller's normal short timeout is not the right budget here.
    `ping` is passed in rather than imported so this stays testable without a
    socket.
    """
    started = time.monotonic()
    last = "never polled"
    while time.monotonic() - started < deadline_s:
        try:
            good, last = ping()
            if good:
                return True, f"bridge answered after {time.monotonic()-started:.0f}s"
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"
        time.sleep(poll_s)
    return False, (f"bridge still not answering {deadline_s:.0f}s after launch; "
                   f"last state: {last}")


def dialogs_detailed() -> tuple:
    """Every VISIBLE #32770, WITH the text of its child controls.

    This is the part the title-only probe was missing.  An OrCAD error dialog
    is titled "OrCAD Capture" and carries the actual complaint --
    "ERROR(ORCAP-19005): ... was not found." -- in a child STATIC.  Triage that
    can see only the title knows a dialog is up but not whether it is a
    harmless notice or a confirmation that is about to destroy something, and
    that is precisely the difference that decides whether dismissing it is safe.

    Read-only.  Nothing here posts a message.
    """
    if not sys.platform.startswith("win"):
        return [], "not Windows"
    try:
        import ctypes
        import ctypes.wintypes as wt

        u32 = ctypes.WinDLL("user32", use_last_error=True)
        cb_t = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        u32.EnumWindows.argtypes = [cb_t, wt.LPARAM]
        u32.EnumChildWindows.argtypes = [wt.HWND, cb_t, wt.LPARAM]
        u32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
        u32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
        u32.IsWindowVisible.argtypes = [wt.HWND]
        u32.GetWindowThreadProcessId.argtypes = [wt.HWND,
                                                 ctypes.POINTER(wt.DWORD)]

        def cls_of(hwnd):
            buf = ctypes.create_unicode_buffer(96)
            u32.GetClassNameW(hwnd, buf, 96)
            return buf.value

        def text_of(hwnd):
            buf = ctypes.create_unicode_buffer(1024)
            u32.GetWindowTextW(hwnd, buf, 1024)
            return buf.value

        out: list = []

        def each(hwnd, _lp):
            try:
                if not u32.IsWindowVisible(hwnd) or cls_of(hwnd) != "#32770":
                    return True
                pid = wt.DWORD()
                u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                kids: list = []

                def each_child(ch, _lp2):
                    try:
                        kids.append((cls_of(ch), text_of(ch), int(ch),
                                     bool(u32.IsWindowVisible(ch))))
                    except Exception:  # noqa: BLE001
                        pass
                    return True

                u32.EnumChildWindows(hwnd, cb_t(each_child), 0)
                rec = parse_dialog(text_of(hwnd), kids)
                rec["pid"] = int(pid.value)
                rec["hwnd"] = int(hwnd)
                out.append(rec)
            except Exception:  # noqa: BLE001 - one bad window must not stop the walk
                pass
            return True

        u32.EnumWindows(cb_t(each), 0)
        return out, ""
    except Exception as exc:  # noqa: BLE001
        return [], f"{type(exc).__name__}: {exc}"


def click(hwnd: int, dialog_hwnd: int = 0, settle_s: float = 1.5) -> tuple:
    """Press one button. Returns (ok, message).

    The ONLY function in this module that changes anything on screen, and it
    takes a button hwnd -- never a label -- so choosing WHAT to press is the
    caller's decision, made against text it has read.
    Read the dialog and ask the user first: pressing a button can discard
    unsaved work.

    ★ WHAT settle_s IS FOR, AND THE FALSE NEGATIVE THAT PUT IT HERE.
    PostMessage is ASYNCHRONOUS.  The first version of this function posted
    BM_CLICK and asked whether the dialog had closed in the same breath, which
    reports failure for every success.  Measured 2026-09-01 against a real
    ORCAP-1240 box on Capture 17.2, that misread was compounded by a second
    fact: dismissing an OrCAD dialog OPENS THE NEXT ONE (here, "... contains an
    incorrect path"), so the bridge stayed blocked after the first box really
    had closed.  Together those two looked exactly like "the click does not
    work".  It does.

    BM_CLICK ALONE HAS BEEN SUFFICIENT EVERY TIME IT HAS BEEN MEASURED -- twice
    on 2026-09-01, both reporting "dialog closed" without the fallback firing.

    THE WM_COMMAND FALLBACK IS ALSO MEASURED, not merely written.  On
    2026-09-01 the BM_CLICK post was intercepted and swallowed (reported as
    sent, doing nothing) against a real ORCAP-1240 box, and WM_COMMAND closed
    it on its own.

    ★ AND THAT RUN IS WHY GetDlgCtrlID IS READ RATHER THAN IDOK ASSUMED.  The
    button reads 'OK' -- and its control ID came back as 2, which is IDCANCEL.
    Posting a fixed "WM_COMMAND with IDOK (1)" to an 'OK' button looks
    safe; on this box IDOK would simply have missed. Asking the
    control for its own ID costs one call and removes the guess.

    Both are posts, never sends: SendMessage would block this process on a
    thread that is already blocked.
    """
    if not sys.platform.startswith("win"):
        return False, "not Windows"
    try:
        import ctypes
        import ctypes.wintypes as wt

        BM_CLICK = 0x00F5
        WM_COMMAND = 0x0111
        BN_CLICKED = 0
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        u32.PostMessageW.argtypes = [wt.HWND, ctypes.c_uint,
                                     wt.WPARAM, wt.LPARAM]
        u32.IsWindow.argtypes = [wt.HWND]
        u32.GetDlgCtrlID.argtypes = [wt.HWND]

        def still_there() -> bool:
            probe = dialog_hwnd or hwnd
            return bool(u32.IsWindow(wt.HWND(probe)))

        tried = []
        if not u32.PostMessageW(wt.HWND(hwnd), BM_CLICK, 0, 0):
            tried.append(f"BM_CLICK post failed (err {ctypes.get_last_error()})")
        else:
            tried.append("BM_CLICK posted")
            time.sleep(settle_s)
            if not still_there():
                return True, "BM_CLICK posted; dialog closed"

        # Route two: the dialog procedure's own path.
        ctrl_id = int(u32.GetDlgCtrlID(wt.HWND(hwnd)))
        if not ctrl_id:
            return False, ("; ".join(tried)
                           + "; dialog still up and the button has no control "
                             "ID, so WM_COMMAND cannot be addressed")
        target = dialog_hwnd or 0
        if not target:
            return False, ("; ".join(tried)
                           + "; dialog still up and no dialog hwnd was given, "
                             "so WM_COMMAND has nowhere to go")
        wparam = (BN_CLICKED << 16) | (ctrl_id & 0xFFFF)
        if not u32.PostMessageW(wt.HWND(target), WM_COMMAND, wparam, hwnd):
            return False, ("; ".join(tried)
                           + f"; WM_COMMAND post failed "
                             f"(err {ctypes.get_last_error()})")
        tried.append(f"WM_COMMAND BN_CLICKED id={ctrl_id} posted to dialog")
        time.sleep(settle_s)
        return (not still_there()), "; ".join(tried)
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"
