#!/usr/bin/env python3
"""libdir_test.py - offline guard for Capture library RESOLUTION.

WHY THIS EXISTS.  ::ccbp::libDir decides which install's Discrete.olb the
generator opens.  Getting it wrong does not fail loudly: it places parts from
the WRONG RELEASE and stamps the run ok, which is this project's worst failure
mode wearing yet another hat.

WHAT WAS MEASURED, AND WHY IT NEEDS A TEST AT ALL.  Live 2026-08-31, on a
machine carrying BOTH installs while RUNNING 17.2:

    C:/Cadence/Cadence_SPB_17.4-2019/tools/capture/library
    C:/Cadence/Cadence_SPB_17.2-2016/tools/capture/library

The pinned C:/Cadence/SPB_17.2 path the shipped VERSION 10 still carries does
not exist there at all (measured: [file exists] -> 0), and the `lsort
-decreasing` fallback that replaced it returned the 17.4 tree FIRST.  So a
cds_root failure would have loaded 17.4 libraries into a 17.2 session.

That bug needed a two-install machine to reproduce, and a bug that needs
particular hardware is a bug that comes back.  So the CHOICE was split out of
libDir into the pure ::ccbp::_pickLib, and the measured pair is pinned here --
offline, on any machine, forever.

WHAT THIS CANNOT PROVE.  _pickLib is pure, so everything below is real.  But
libDir's I/O half -- `exec cds_root`, the glob, [file exists] -- is NOT
exercised here: it depends on the machine.  That half was verified live on
2026-08-31 (cds_root returned C:\\Cadence\\Cadence_SPB_17.2-2016 inside the
running session, and its tools/capture/library held both Discrete.olb and
capsym.olb).  The GetLib/GetPackage acceptance on top of it is STILL UNPROVEN.
"""
from __future__ import annotations

import os
import sys
import tkinter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Tcl's `source` wants forward slashes even on Windows.
TCL = os.path.join(ROOT, "capbridge_caparray.tcl").replace("\\", "/")

fails: list[str] = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}"
          + (f"   {detail}" if detail and not cond else ""))
    if not cond:
        fails.append(name)


print("TEST 1: sources into a bare Tcl interpreter")
tcl = tkinter.Tcl()
try:
    tcl.eval(f"source {{{TCL}}}")
    sourced = True
except tkinter.TclError as exc:
    sourced = False
    print("   ", exc)
check("source succeeds without Capture", sourced)
if not sourced:
    sys.exit(1)


def pick(candidates, want):
    return tcl.eval(f"::ccbp::_pickLib {{{' '.join(candidates)}}} {{{want}}}")


def release(path):
    return tcl.eval(f"::ccbp::_release {{{path}}}")


L42 = "C:/Cadence/Cadence_SPB_17.4-2019/tools/capture/library"
L42_OLD = "C:/Cadence/Cadence_SPB_17.4-2019_old/tools/capture/library"
L22 = "C:/Cadence/Cadence_SPB_17.2-2016/tools/capture/library"
L10 = "C:/Cadence/Cadence_SPB_17.10-2024/tools/capture/library"

print("\nTEST 2: the release token comes out of the INSTALL DIRECTORY name")
# The directory is named by the installer, not the release, which is the whole
# reason the old pinned path missed.
for path, want in [
    ("C:/Cadence/Cadence_SPB_17.2-2016", "17.2"),
    ("C:/Cadence/Cadence_SPB_17.4-2019", "17.4"),
    (L22, "17.2"),
    (L42, "17.4"),
    ("C:/Cadence/SPB_17.2", "17.2"),          # the old pinned shape
    ("C:/Cadence/Cadence_SPB_17.10-2024", "17.10"),
    ("", ""),
    ("C:/Cadence/NoVersionHere", ""),
]:
    got = release(path)
    check(f"_release {path!r} -> {want!r}", got == want, f"got {got!r}")

print("\nTEST 3: THE MEASURED CASE -- 17.4 present, 17.2 running")
# This is the exact pair read off the live machine on 2026-08-31.
got = pick([L42, L22], "17.2")
check("picks the 17.2 tree, not the alphabetically-larger 17.4", got == L22,
      f"got {got!r}")
check("...and specifically does NOT return the 17.4 tree", got != L42,
      f"got {got!r}")
# Order of the candidate list must not decide the answer.
check("same answer when the glob returns them the other way round",
      pick([L22, L42], "17.2") == L22, f"got {pick([L22, L42], '17.2')!r}")

print("\nTEST 4: a known release that matches NOTHING aborts, never substitutes")
# Refusing is the point. Substituting a neighbouring release is the failure
# this proc exists to remove.
check("want 17.5 with only 17.4/17.2 present -> {} (abort)",
      pick([L42, L22], "17.5") == "", f"got {pick([L42, L22], '17.5')!r}")
check("want 17.2 with only 17.4 present -> {} (abort)",
      pick([L42], "17.2") == "", f"got {pick([L42], '17.2')!r}")
check("no candidates at all -> {}", pick([], "17.2") == "")

print("\nTEST 5: _old copies an upgrade leaves behind are skipped")
check("an _old tree is never returned", pick([L42_OLD, L22], "17.2") == L22,
      f"got {pick([L42_OLD, L22], '17.2')!r}")
check("...even when it is the only tree of the wanted release",
      pick([L42_OLD], "17.4") == "", f"got {pick([L42_OLD], '17.4')!r}")

print("\nTEST 6: release UNKNOWN falls back to newest by VERSION, not by string")
# "17.10" sorts BELOW "17.2" alphabetically. `lsort -decreasing` therefore
# picked 17.2 over the newer 17.10 -- wrong on its own terms, independently of
# the release-matching bug above.
check("17.10 beats 17.2 (string sort would pick 17.2)",
      pick([L22, L10], "") == L10, f"got {pick([L22, L10], '')!r}")
check("17.4 beats 17.2", pick([L22, L42], "") == L42,
      f"got {pick([L22, L42], '')!r}")
check("a known release still wins over 'newest' when one is given",
      pick([L22, L10], "17.2") == L22, f"got {pick([L22, L10], '17.2')!r}")

print("\nTEST 7: runtime output stays ASCII")
# `source` decodes this file with the SYSTEM codepage, not UTF-8, so a
# non-ASCII literal in a RETURNED string comes back mangled over the bridge
# (measured 2026-08-05). Comments are exempt; LIBWHY is not -- it is returned
# inside the caparray ABORT message.
# LIBWHY is set by libDir, whose I/O half cannot run here, so the literals are
# read out of the source -- which is what a caller would actually receive.
whys = []
with open(os.path.join(ROOT, "capbridge_caparray.tcl"), encoding="utf-8") as fh:
    for n, line in enumerate(fh, 1):
        if "LIBWHY" in line and "set " in line:
            whys.append((n, line.rstrip()))
check("libDir sets LIBWHY on every exit path", len(whys) >= 4,
      f"found {len(whys)} assignments")
bad = [(n, l) for n, l in whys if any(ord(c) > 127 for c in l)]
check("every LIBWHY literal is pure ASCII", not bad, str(bad[:2]))

print("\nTEST 8: the pure half really is pure (no I/O smuggled in)")
src = open(os.path.join(ROOT, "capbridge_caparray.tcl"), encoding="utf-8").read()
start = src.index("proc ::ccbp::_pickLib")
end = src.index("proc ::ccbp::libDir")
body = src[start:end]
for forbidden in ("exec ", "glob ", "file exists"):
    check(f"_pickLib body contains no {forbidden.strip()!r}",
          forbidden not in body)

print()
if fails:
    print(f"{len(fails)} FAILED: {fails}")
    sys.exit(1)
print("all offline checks passed")
