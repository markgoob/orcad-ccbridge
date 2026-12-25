#!/usr/bin/env python3
"""host_test.py - offline tests for capture_host.py.

WHAT IS MEASURED HERE AND WHAT IS NOT.  capture_host splits its decisions from
its I/O precisely so the decisions can be tested on any machine.  Everything
below the PURE marker in that module -- which install to launch, what a dialog
says, which button to press -- is real here.  find_installs(), start(),
dialogs_detailed() and click() are NOT exercised: they read the filesystem,
spawn a process and talk to Win32, and a test that needs two Cadence installs
and a modal dialog on screen is a test that never runs.

THE CASE THIS PINS.  Live 2026-08-31, a machine with two installs carried:

    C:\\Cadence\\Cadence_SPB_17.2-2016   shim=yes   <- the one that was running
    C:\\Cadence\\Cadence_SPB_17.4-2019   shim=no

Launching 17.4 would have produced a Capture that runs, looks healthy and never
answers the bridge.  That is the failure pick_install exists to refuse, and it
took a two-install machine to see it once.

THE AUTO-LAUNCH GUARD IS ALSO TESTED, and it matters more than it looks: if
auto-launch ignored the port guard, mock/mcp_test.py -- which spawns dozens of
servers aimed at an offline port -- would START A REAL CAPTURE dozens of times
on any machine running the suite.

TEST 13 runs tools/capwatch.ps1 for one or two rounds against FAKES: its CapWatch helper
class is replaced before the script starts, so no window is enumerated and no
message is posted, and Get-Process answers with a made-up PID.  A running
Capture is neither looked for nor touched.  CAPBRIDGE_CAPWATCH in the
environment points it at another copy of the script.  TEST 14 does the same with
tools/capclosepages.ps1 and CAPBRIDGE_CAPCLOSEPAGES.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import capture_host as H  # noqa: E402

fails: list = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}"
          + (f"   {detail}" if detail and not cond else ""))
    if not cond:
        fails.append(name)


def inst(root, shim, exe=None):
    return {"root": root, "exe": exe or (root + r"\tools\bin\Capture.exe"),
            "release": H.release_of(root), "has_shim": shim,
            "shim": root + r"\tools\capture\tclscripts\capAutoLoad\capbridgeInit.tcl"}


I172 = inst(r"C:\Cadence\Cadence_SPB_17.2-2016", True)
I174 = inst(r"C:\Cadence\Cadence_SPB_17.4-2019", False)

print("TEST 1: release token comes out of the INSTALL DIRECTORY name")
for path, want in [
    (r"C:\Cadence\Cadence_SPB_17.2-2016", "17.2"),
    (r"C:\Cadence\Cadence_SPB_17.4-2019", "17.4"),
    (r"C:\Cadence\SPB_17.2", "17.2"),
    (r"C:\Cadence\Cadence_SPB_17.10-2024", "17.10"),
    ("", ""),
    (r"C:\Cadence\Nothing", ""),
]:
    check(f"release_of({path!r}) -> {want!r}", H.release_of(path) == want,
          f"got {H.release_of(path)!r}")

# The Tcl side answers the same question and must agree; a mismatch means the
# two halves of the bridge disagree about which release is running.
check("agrees with the Tcl _release regex shape (SPB_<maj>.<min>)",
      H.release_of("x/Cadence_SPB_17.2-2016/y") == "17.2")

print("\nTEST 2: THE MEASURED CASE -- 17.2 has the shim, 17.4 does not")
pick, why = H.pick_install([I174, I172])
check("picks the install carrying the shim", pick is not None and pick["root"] == I172["root"],
      f"got {pick and pick['root']!r}")
check("...and specifically not the newer shim-less 17.4",
      pick is not None and pick["root"] != I174["root"])
check("the reason names the shim", "capbridgeInit.tcl" in why, why)
check("candidate order does not change the answer",
      H.pick_install([I172, I174])[0]["root"] == I172["root"])

print("\nTEST 3: no shim anywhere is a REFUSAL, not a launch")
pick, why = H.pick_install([I174])
check("refuses when no install carries the shim", pick is None)
check("...and says a launch would produce a Capture that never answers",
      "never answers the bridge" in why, why)
check("...and names where to install it", "capAutoLoad" in why, why)
check("no installs at all -> refusal", H.pick_install([])[0] is None)

print("\nTEST 4: ambiguity is refused, never resolved by guessing")
both = [I172, inst(r"C:\Cadence\Cadence_SPB_17.4-2019", True)]
pick, why = H.pick_install(both)
check("two shim-carrying installs -> refuse", pick is None)
check("...and lists them so the caller can choose", "17.4" in why and "17.2" in why, why)
check("...and names the argument that resolves it", "release" in why, why)
check("naming the release resolves it",
      H.pick_install(both, "17.2")[0]["root"] == I172["root"])

print("\nTEST 5: a wanted release with no shim-carrying install is refused")
pick, why = H.pick_install([I174, I172], "17.4")
check("want 17.4 (shim-less) -> refuse", pick is None)
check("...and refuses to substitute the release that IS available",
      "substitute" in why, why)

print("\nTEST 6: dialog parsing separates the MESSAGE from the buttons")
kids = [
    ("Static", "ERROR(ORCAP-19005): c:\\SCHEMATIC1\\PAGE1 was not found.", 111, True),
    ("Button", "OK", 222, True),
    ("Button", "&Cancel", 333, True),
    ("Static", "", 444, True),
]
d = H.parse_dialog("OrCAD Capture", kids)
check("the static text becomes the message", "ORCAP-19005" in d["body"], d["body"])
check("empty statics are dropped", d["body"].count("\n") == 0, repr(d["body"]))
check("both buttons are found", len(d["buttons"]) == 2,
      str([b["text"] for b in d["buttons"]]))
check("button hwnds are kept", {b["hwnd"] for b in d["buttons"]} == {222, 333})
check("the title is kept separately", d["title"] == "OrCAD Capture")
check("a dialog with no children still parses",
      H.parse_dialog("x", [])["buttons"] == [])

print("\nTEST 7: choosing a button refuses everything ambiguous")
b, why = H.find_button(d, "OK")
check("exact match works", b is not None and b["hwnd"] == 222, why)
b, why = H.find_button(d, "cancel")
check("match is case-insensitive and strips the accelerator '&'",
      b is not None and b["hwnd"] == 333, why)
b, why = H.find_button(d, "")
check("an empty label is refused", b is None)
check("...and says there is no default", "no default" in why, why)
b, why = H.find_button(d, "Yes")
check("a label matching nothing is refused", b is None)
check("...and lists what the dialog actually has", "'OK'" in why, why)

# "OK" vs "OK to All" is the case that makes this matter.
amb = H.parse_dialog("x", [("Button", "OK", 1, True), ("Button", "OK", 2, True)])
b, why = H.find_button(amb, "OK")
check("two identical labels -> refuse rather than pick one", b is None)
check("...and says so", "refusing to guess" in why, why)

print("\nTEST 8: auto-launch is OFF unless the port is the default")
# This is what stops mock/mcp_test.py from starting real Captures.
def auto_launch_with(env_extra):
    env = {**os.environ, **env_extra}
    out = subprocess.run(
        [sys.executable, "-c",
         "import mcp_server as m; print(m.AUTO_LAUNCH)"],
        cwd=ROOT, capture_output=True, text=True, timeout=120,
        stdin=subprocess.DEVNULL, env=env)
    return out.stdout.strip(), out.stderr


got, err = auto_launch_with({"CAPBRIDGE_PORT": "19099", "CAPBRIDGE_NO_LAUNCH": ""})
check("a non-default CAPBRIDGE_PORT disables auto-launch", got == "False",
      f"got {got!r} err={err[-300:]}")

got, err = auto_launch_with({"CAPBRIDGE_NO_LAUNCH": "1", "CAPBRIDGE_PORT": ""})
check("CAPBRIDGE_NO_LAUNCH=1 disables auto-launch", got == "False",
      f"got {got!r} err={err[-300:]}")

got, err = auto_launch_with({"CAPBRIDGE_NO_LAUNCH": "", "CAPBRIDGE_PORT": ""})
check("...and it IS on by default, so the guard above is meaningful",
      got == "True", f"got {got!r} err={err[-300:]}")

print("\nTEST 9: the cwd guard's Tcl quoting round-trips through a REAL interpreter")
# tcl_quote is an INJECTION BOUNDARY -- its output is pasted into a script that
# gets uplevel'd inside Capture -- so comparing strings would only prove it
# produces what I expected, not that Tcl agrees. tkinter embeds a real Tcl, so
# the check is: does the quoted word evaluate back to exactly the input.
import tkinter                                                    # noqa: E402
import mcp_server as S                                            # noqa: E402

t = tkinter.Tcl()
NASTY = [
    r"C:/Cadence/Cadence_SPB_17.2-2016/tools/bin",   # the ordinary case
    r"C:\Cadence\Cadence_SPB_17.2-2016\tools\bin",   # backslashes
    "C:/has space/dir",
    "C:/has}brace/dir",          # brace quoting would END THE WORD here
    "C:/has{brace/dir",
    'C:/has"quote/dir',
    "C:/has$dollar/dir",
    "C:/has[bracket]/dir",       # would be a command substitution
    "C:/mixed $x [pwd] {} \" \\ end",
]
for raw in NASTY:
    t.eval("set ::probe %s" % S.tcl_quote(raw))
    got = t.eval("set ::probe")
    check(f"round-trips {raw!r}", got == raw, f"got {got!r}")

# And the assembled script must be one command that actually runs.
t.eval("cd [file dirname [info nameofexecutable]]")
here = t.eval("pwd")
check("restore script reports 'same' when nothing moved",
      t.eval(S.restore_cwd_script(here)) == "same")
t.eval("cd [file dirname [pwd]]")
check("...and 'moved' after something moved it",
      t.eval(S.restore_cwd_script(here)) == "moved")
check("...and it really put cwd back", t.eval("pwd") == here, t.eval("pwd"))

# A hostile path must not be able to smuggle a second command.
t.eval("set ::pwned 0")
evil = 'x" ; set ::pwned 1 ; set y "'
t.eval("set ::probe %s" % S.tcl_quote(evil))
check("a quote-and-semicolon path does not execute", t.eval("set ::pwned") == "0")
check("...and survives verbatim", t.eval("set ::probe") == evil)

print("\nTEST 10: the guarded-command set is what was MEASURED, not a guess")
check("Open is guarded", "Open" in S.CWD_MOVING_CMDS)
check("the set is small and explicit (measurement, not speculation)",
      len(S.CWD_MOVING_CMDS) == 1, str(sorted(S.CWD_MOVING_CMDS)))

print("\nTEST 11: running_pids reports FAILURE separately from 'none running'")
# An empty list used to mean both "nothing is running" and "the probe broke",
# and the caller's answer to the first is to START a Capture. Conflating them
# turns a broken probe into a second Capture on the same design.
got = H.running_pids()
check("returns (pids, error), not a bare list",
      isinstance(got, tuple) and len(got) == 2, repr(got)[:80])
check("on this machine the probe works (empty error)", got[1] == "", repr(got[1]))

print("\nTEST 12: dismissal is restricted to CAPTURE's own dialogs")
# `dialogs_detailed` returns every visible #32770 on the desktop, which is
# right for reading and wrong for clicking: "Yes" in an unrelated application
# can mean anything. click is stubbed so this test can never press a button.
CAPTURE_PID, OTHER_PID = 4242, 9999
OWN = {"hwnd": 111, "pid": CAPTURE_PID, "title": "OrCAD Capture",
       "body": "ERROR(ORCAP-1240): nope", "buttons": [{"text": "OK", "hwnd": 11,
                                                       "visible": True}]}
FOREIGN = {"hwnd": 222, "pid": OTHER_PID, "title": "Delete files?",
           "body": "Permanently delete 400 files?",
           "buttons": [{"text": "Yes", "hwnd": 22, "visible": True}]}

_real = (H.dialogs_detailed, H.running_pids, H.click)
clicked: list = []
try:
    H.dialogs_detailed = lambda: ([OWN, FOREIGN], "")
    H.click = lambda hwnd, dialog_hwnd=0, settle_s=0: (clicked.append(hwnd), (True, "stub"))[1]

    H.running_pids = lambda: ([CAPTURE_PID], "")
    try:
        S.tool_dialog({"action": "dismiss", "hwnd": FOREIGN["hwnd"], "button": "Yes"})
        check("a foreign dialog is refused", False, "it was NOT refused")
    except S.ToolError as exc:
        msg = str(exc)
        check("a foreign dialog is refused", True)
        check("...naming the owning PID", str(OTHER_PID) in msg, msg[:120])
        check("...and not pressing anything", not clicked, str(clicked))

    # A blind probe must refuse too -- it cannot tell own from foreign.
    H.running_pids = lambda: ([], "snapshot failed")
    for h in (OWN["hwnd"], FOREIGN["hwnd"]):
        try:
            S.tool_dialog({"action": "dismiss", "hwnd": h, "button": "OK"})
            check(f"refuses hwnd {h} when the PID probe failed", False)
        except S.ToolError as exc:
            check(f"refuses hwnd {h} when the PID probe failed",
                  "could not determine" in str(exc), str(exc)[:100])

    H.running_pids = lambda: ([], "")
    try:
        S.tool_dialog({"action": "dismiss", "hwnd": OWN["hwnd"], "button": "OK"})
        check("refuses when no Capture is running", False)
    except S.ToolError as exc:
        check("refuses when no Capture is running", True)
    check("still pressed nothing across every refusal", not clicked, str(clicked))

    # The permitted case must still work, or the guard has just broken the tool.
    H.running_pids = lambda: ([CAPTURE_PID], "")
    out = S.tool_dialog({"action": "dismiss", "hwnd": OWN["hwnd"], "button": "OK"})
    check("Capture's own dialog is still dismissible", clicked == [11], str(clicked))
    check("...and the reply says what it pressed", "'OK'" in out, out[:100])

    # Reading is NOT restricted -- triage wants to see the whole desktop.
    H.running_pids = lambda: ([CAPTURE_PID], "")
    r = S.tool_dialog({"action": "read"})
    check("read still reports Capture's dialog", "ORCAP-1240" in r, r[:120])
finally:
    H.dialogs_detailed, H.running_pids, H.click = _real

print("\nTEST 13: capwatch only reports by default, and never answers ORCAP-1680")
# ORCAP-1680 asks, after a crash, whether to save the recovered design. Either
# answer can cost the user something, so no mode may press a button on it.
CAPWATCH = os.path.abspath(os.environ.get("CAPBRIDGE_CAPWATCH")
                           or os.path.join(ROOT, "tools", "capwatch.ps1"))
# Dialog 101 is the recovery question, 102 the harmless "re-load" notice that
# auto mode is allowed to confirm (OK, id 1), 103 a save question, 104 the project
# type question that is only answered when -ProjectType says how.  capwatch stops
# on the clock, so an extra round is always possible: the fakes show the dialogs
# for CAPWATCH_TEST_ROUNDS rounds and none after that.
HARNESS = r"""
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
public class CapWatch {
  public static List<string> Pressed = new List<string>();
  static int left = int.Parse(Environment.GetEnvironmentVariable("CAPWATCH_TEST_ROUNDS"));
  public static string Scan(uint pid) {
    if (left-- <= 0) return "";
    return "101\tCapture\tQUESTION(ORCAP-1680): save the recovered design?\t6:Yes|7:No\n"
         + "102\tCapture\tprojects that were not properly closed\t1:OK|2:Cancel\n"
         + "103\tCapture\tDo you want to save the changes?\t6:Yes|7:No\n"
         + "104\tSelect Project Type\t\t1201:Schematic|1:OK|2:Cancel\n";
  }
  public static bool Press(long dlg, int id) { Pressed.Add(dlg + ":" + id); return true; }
}
'@
function Get-Process { [pscustomobject]@{ Id = 4242 } }
$rounds = [int]$env:CAPWATCH_TEST_ROUNDS
$opt = @{ DurationSec = 5 * $rounds - 4; IntervalSec = 1; LogPath = $env:CAPWATCH_TEST_LOG }
if ($env:CAPWATCH_TEST_MODE) { $opt['Mode'] = $env:CAPWATCH_TEST_MODE }
if ($env:CAPWATCH_TEST_TYPE) { $opt['ProjectType'] = $env:CAPWATCH_TEST_TYPE }
& $env:CAPWATCH_TEST_SCRIPT @opt | Out-Null
'PRESSED=' + ([CapWatch]::Pressed -join ',')
"""


def capwatch(mode, project_type="", rounds=1):
    """capwatch on the fakes. Returns (list of dlg:id as pressed, log text)."""
    d = tempfile.mkdtemp(prefix="capwatch_test_")
    try:
        script = os.path.join(d, "harness.ps1")
        log = os.path.join(d, "capwatch.log")
        with open(script, "w", encoding="ascii", newline="\r\n") as fh:
            fh.write(HARNESS)
        env = {**os.environ, "CAPWATCH_TEST_SCRIPT": CAPWATCH,
               "CAPWATCH_TEST_LOG": log, "CAPWATCH_TEST_MODE": mode,
               "CAPWATCH_TEST_TYPE": project_type,
               "CAPWATCH_TEST_ROUNDS": str(rounds)}
        r = subprocess.run(
            [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
             "Bypass", "-File", script], env=env, capture_output=True,
            text=True, errors="replace", timeout=120, stdin=subprocess.DEVNULL)
        text = ""
        if os.path.exists(log):
            with open(log, encoding="utf-8-sig", errors="replace") as fh:
                text = fh.read()
        hit = [ln for ln in r.stdout.splitlines() if ln.startswith("PRESSED=")]
        if not hit:
            return None, f"rc={r.returncode} {r.stdout[-200:]} {r.stderr[-300:]}"
        return [p for p in hit[0][len("PRESSED="):].split(",") if p], text
    finally:
        shutil.rmtree(d, ignore_errors=True)


POWERSHELL = shutil.which("powershell")
if os.name != "nt" or not POWERSHELL:
    print("  [SKIP] capwatch: needs Windows PowerShell")
else:
    pressed, log = capwatch("")
    check("no -Mode: runs, and presses nothing at all", pressed == [],
          f"pressed={pressed} log={log[-300:]}")
    check("...and says it is in report mode", "mode=report" in log, log[-300:])
    pressed, log = capwatch("auto")
    check("-Mode auto: still confirms the harmless re-load notice",
          pressed is not None and "102:1" in pressed, f"pressed={pressed} log={log[-300:]}")
    check("-Mode auto: presses nothing on ORCAP-1680 or on a save question",
          pressed == ["102:1"], f"pressed={pressed}")
    check("...and logs ORCAP-1680 as BLOCKED",
          any("BLOCKED" in ln and "ORCAP-1680" in ln for ln in log.splitlines()), log[-300:])
    check("Select Project Type is left up, and the hint names both options it needs",
          any("LEFT UP" in ln and "-Mode auto -ProjectType Cancel|Schematic" in ln
              for ln in log.splitlines()), log[-400:])
    pressed, log = capwatch("auto", "Schematic")
    check("-ProjectType Schematic: the option first, then OK, each exactly once",
          pressed == ["102:1", "104:1201", "104:1"],
          f"pressed={pressed} log={log[-300:]}")
    check("...the last line counts attempts, two presses on one dialog as one, and "
          "claims no result",
          "tried to answer 2 time(s), results not checked" in log, log[-300:])
    pressed, log = capwatch("auto", "Cancel")
    check("-ProjectType Cancel: Cancel once and nothing else on that dialog",
          pressed == ["102:1", "104:2"], f"pressed={pressed} log={log[-300:]}")
    pressed, log = capwatch("report", "Schematic")
    check("-Mode report with -ProjectType Schematic: only says what it would do",
          pressed == []
          and "would answer Select Project Type with Schematic" in log
          and "tried to answer 0 time(s)" in log,
          f"pressed={pressed} log={log[-400:]}")
    pressed, log = capwatch("auto", rounds=2)
    check("one dialog that stays up for two rounds is pressed twice, and the last "
          "line does not call that two dialogs",
          pressed == ["102:1", "102:1"]
          and "tried to answer 2 time(s), results not checked" in log
          and "2 dialog" not in log, f"pressed={pressed} log={log[-300:]}")

print("\nTEST 14: capclosepages handles one Capture, and says so when there are more")
# With two processes $p.Id would be an array, and listing the windows fails.  A
# script that goes on from there prints "nothing to close" and exits 0 -- which
# reads as "no page is open", the one thing that must be true before pages are
# deleted.
CAPCLOSE = os.path.abspath(os.environ.get("CAPBRIDGE_CAPCLOSEPAGES")
                           or os.path.join(ROOT, "tools", "capclosepages.ps1"))
# CapPages is replaced before the script starts: no window is enumerated and no
# message is posted.  Window 11 is a page, 12 the project manager.
CLOSE_HARNESS = r"""
Add-Type -TypeDefinition @'
using System.Collections.Generic;
public class CapPages {
  public static List<string> Asked = new List<string>();
  public static List<long> Closed = new List<long>();
  public static string Children(uint pid) {
    Asked.Add(pid.ToString());
    return "11\t/ - (SCHEMATIC1 : PAGE1)\n12\tDesign Manager\n";
  }
  public static bool Close(long h) { Closed.Add(h); return true; }
  public static bool Alive(long h) { return !Closed.Contains(h); }
}
'@
function Get-Process {
  foreach ($i in ($env:CAPCLOSE_TEST_PIDS -split ',')) { if ($i) { [pscustomobject]@{ Id = [int]$i } } }
}
$opt = @{ TimeoutSec = 2 }
if ($env:CAPCLOSE_TEST_LIST) { $opt['List'] = $true }
& $env:CAPCLOSE_TEST_SCRIPT @opt
'EXIT=' + $LASTEXITCODE
'ASKED=' + ([CapPages]::Asked -join ',')
'CLOSED=' + ([CapPages]::Closed -join ',')
"""


def capclose(pids, only_list=False):
    """capclosepages on the fakes. Returns (exit, asked pids, closed, output)."""
    d = tempfile.mkdtemp(prefix="capclose_test_")
    try:
        script = os.path.join(d, "harness.ps1")
        with open(script, "w", encoding="ascii", newline="\r\n") as fh:
            fh.write(CLOSE_HARNESS)
        env = {**os.environ, "CAPCLOSE_TEST_SCRIPT": CAPCLOSE,
               "CAPCLOSE_TEST_PIDS": pids,
               "CAPCLOSE_TEST_LIST": "1" if only_list else ""}
        r = subprocess.run(
            [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
             "Bypass", "-File", script], env=env, capture_output=True,
            text=True, errors="replace", timeout=120, stdin=subprocess.DEVNULL)
        got = dict(ln.split("=", 1) for ln in r.stdout.splitlines()
                   if ln.startswith(("EXIT=", "ASKED=", "CLOSED=")))
        return (got.get("EXIT"), got.get("ASKED"), got.get("CLOSED"),
                r.stdout + r.stderr[-300:])
    finally:
        shutil.rmtree(d, ignore_errors=True)


if os.name != "nt" or not POWERSHELL:
    print("  [SKIP] capclosepages: needs Windows PowerShell")
else:
    rc, asked, closed, out = capclose("4242,4343")
    check("two Captures: exit 3, not 0", rc == "3", f"rc={rc} {out[-300:]}")
    check("...it says how many, names both PIDs and says not to delete pages",
          "2 Capture processes" in out and "4242" in out and "4343" in out
          and "Do NOT delete pages" in out and "nothing to close" not in out,
          out[-400:])
    check("...and neither one is looked at or closed", asked == "" and closed == "",
          f"asked={asked} closed={closed}")
    rc, asked, closed, out = capclose("4242,4343", only_list=True)
    check("two Captures with -List: exit 3 too", rc == "3" and closed == "",
          f"rc={rc} {out[-300:]}")
    rc, asked, closed, out = capclose("4242")
    check("one Capture: closes the page window only, and confirms it",
          rc == "0" and asked == "4242" and closed == "11"
          and "OK: all 1 " in out and "page window(s) closed" in out,
          f"rc={rc} asked={asked} closed={closed} {out[-300:]}")
    rc, asked, closed, out = capclose("4242", only_list=True)
    check("one Capture with -List: lists, closes nothing",
          rc == "0" and closed == "" and "Design Manager" in out,
          f"rc={rc} closed={closed} {out[-300:]}")
    rc, asked, closed, out = capclose("")
    check("no Capture: exit 1", rc == "1" and asked == "", f"rc={rc} {out[-300:]}")

print()
if fails:
    print(f"{len(fails)} FAILED: {fails}")
    sys.exit(1)
print("all offline checks passed")
