#!/usr/bin/env python3
"""caparray_type_test.py - offline guard for the part-type change (VERSION 10; RES added in VERSION 15).

WHAT CHANGED.  ::ccbp::caparray gained an optional 6th spec field, `type`
(CAP | TRI | RES), so one net can carry ordinary 2-pin caps, 4-pad feed-through
caps and resistors at the same time.  The CAP and TRI geometries differ in three numbers --
rows per column, row pitch, and the power-rail-to-ground-rail gap -- and those
three now live in ::ccbp::_rowsFor / _rowYFor / _railGapFor.

WHAT THIS TEST IS FOR.  Most of it is a REGRESSION GUARD, not a test of the new
feature: the CAP path has many live runs behind it and must come out
byte-identical.  So the CAP branch of every helper is checked against the literal
VERSION 9 expression, and the ground-symbol origin is checked to still reduce to
the old hard-coded 50+200c+10.

WHAT IT CANNOT REACH, and why that is worth stating.  caparray looks the session
and design up BEFORE it parses the spec, so its spec validation -- including the
new "type must be CAP, TRI or RES" -- is not reachable without Capture.  (::ccbt::mixarray
validates first and IS fully offline-testable; see mock/tricap_test.py.)  The type
validation here is therefore covered by the live run only.
"""
import os
import sys
import tkinter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TCL = os.path.join(ROOT, "capbridge_caparray.tcl")

fails = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail and not cond else ""))
    if not cond:
        fails.append(name)


# NOTE on the codepage rule: caparray allows non-ASCII in COMMENTS (it has used
# star and warning glyphs there since 2026-08-03) and forbids it only in strings
# that get returned.  That scan already exists as
# caparray_math_test.py::check_ascii_runtime_strings and is not duplicated here
# -- a second implementation of the same rule is how the two drift apart.  An
# earlier draft of this file scanned the whole thing for non-ASCII and failed on
# a comment, which is the wrong rule for this file.

print("TEST 2: sources, and the version was bumped")
tcl = tkinter.Tcl()
try:
    tcl.eval(f'source {{{TCL}}}')
    ok = True
except tkinter.TclError as exc:
    ok = False
    print("   ", exc)
check("source succeeds without Capture", ok)
if not ok:
    sys.exit(1)
ver = int(tcl.eval("::ccbp::version"))
check("VERSION >= 10 (behaviour changed, so it must be bumped)", ver >= 10, str(ver))
check("HOME resolved from the sourced file", os.path.normcase(
    os.path.normpath(tcl.eval("set ::ccbp::HOME"))) == os.path.normcase(ROOT),
    tcl.eval("set ::ccbp::HOME"))

print("\nTEST 3: REGRESSION -- the CAP branch must equal the VERSION 9 literals")
same = all(int(tcl.eval(f"::ccbp::_rowYFor CAP {r}")) == 140 + 20 * r + 20 * (r // 10)
           for r in range(90))
check("CAP row y == 140+20r+20*(r/10) for r=0..89", same)
check("CAP rows per column == 60", tcl.eval("::ccbp::_rowsFor CAP") == "60")
check("CAP rail gap == 30", tcl.eval("::ccbp::_railGapFor CAP") == "30")
# The ground symbol origin used to be the hard-coded 50+200c+10. It is now
# 50+200c+gap-20, which must still land on the same spot for CAP.
gap = int(tcl.eval("::ccbp::_railGapFor CAP"))
check("CAP ground-symbol origin still 50+200c+10", gap - 20 == 10, f"gap={gap}")

print("\nTEST 4: the TRI branch matches the live-measured symbol")
check("TRI rows per column == 24", tcl.eval("::ccbp::_rowsFor TRI") == "24")
check("TRI rail gap == 100", tcl.eval("::ccbp::_railGapFor TRI") == "100")
check("TRI row 0 y == 200", tcl.eval("::ccbp::_rowYFor TRI 0") == "200")
check("TRI row pitch == 80", int(tcl.eval("::ccbp::_rowYFor TRI 1")) -
      int(tcl.eval("::ccbp::_rowYFor TRI 0")) == 80)
# TRI pins sit at rowY+10 and rowY+30, and its ground symbol goes 80 below the
# last origin, so the whole column must still fit an A1 sheet (23.386").
last = int(tcl.eval(f"::ccbp::_rowYFor TRI {int(tcl.eval('::ccbp::_rowsFor TRI')) - 1}"))
check("a full TRI column plus its ground symbol fits A1 height",
      (last + 80) / 100.0 < 23.386, f"bottom = {(last + 80) / 100.0}in")
# and a full CAP column too, unchanged
lastc = int(tcl.eval(f"::ccbp::_rowYFor CAP {int(tcl.eval('::ccbp::_rowsFor CAP')) - 1}"))
check("a full CAP column plus its ground symbol fits A1 height",
      (lastc + 30) / 100.0 < 23.386, f"bottom = {(lastc + 30) / 100.0}in")

print("\nTEST 5: every place that BUILDS a group record carries the type")
# THE BUG THIS EXISTS FOR (live, 2026-08-06).  Group records are lists and the
# type was appended last, on the theory that `lassign $g pre num qty val fp`
# ignores extras -- true for every READER, false for the auto-numbering block,
# which REBUILDS the record.  It dropped the type, so the feed-through caps were
# placed as ordinary CAP NP with the correct count and the correct refdes.  The
# only visible symptom was a column count of 3 where 4 was right; nothing failed,
# nothing warned.  A dynamic test cannot see this without Capture, so the guard
# is a source check on the two construction sites.
with open(TCL, encoding="utf-8") as fh:
    src_lines = fh.readlines()
builders = [(i + 1, l.strip()) for i, l in enumerate(src_lines)
            if ("lappend groups(" in l or "lappend newgroups " in l)]
check("found both group-record construction sites", len(builders) == 2,
      f"found {len(builders)}: {builders}")
for ln, text in builders:
    check(f"line {ln} passes $type into the record", "$type" in text, text[:100])
# and the rebuild must unpack it too, or it would append an empty string
unpacks = [(i + 1, l.strip()) for i, l in enumerate(src_lines)
           if "lassign $g pre num qty val fp type" in l]
check("the auto-numbering block unpacks the type", len(unpacks) >= 1,
      "no `lassign $g pre num qty val fp type` found")

print("\nTEST 6: unknown types fall back to the CAP geometry, never to nothing")
# _rowsFor/_railGapFor use a two-way expr, so anything that is not exactly "TRI"
# behaves as CAP. That is deliberate: an empty type field on a legacy spec must
# mean "ordinary capacitor".
for t in ("", "cap", "Cap", "XX"):
    check(f"type '{t}' uses the CAP geometry",
          tcl.eval(f'::ccbp::_rowsFor "{t}"') == "60" and
          tcl.eval(f'::ccbp::_railGapFor "{t}"') == "30")

print("\nTEST 7: the RES type (VERSION 15) -- helper values and the new helpers")
check("RES rows per column == 60", tcl.eval("::ccbp::_rowsFor RES") == "60")
check("RES rail gap == 50 (R rot 1: pin2 at origin+40, pin1 at origin-10)",
      tcl.eval("::ccbp::_railGapFor RES") == "50")
check("RES row y == the CAP formula for r=0..59",
      all(tcl.eval(f"::ccbp::_rowYFor RES {r}") == tcl.eval(f"::ccbp::_rowYFor CAP {r}")
          and int(tcl.eval(f"::ccbp::_rowYFor RES {r}")) == 140 + 20 * r + 20 * (r // 10)
          for r in range(60)))
# RES ground symbol origin = 50+200c+gap-20: 30 right of the power rail
gap_res = int(tcl.eval("::ccbp::_railGapFor RES"))
check("RES ground-symbol origin is rail+30 (GND_EARTH hot spot = origin+20)", gap_res - 20 == 30)
for typ, drop, top, bot in (("CAP", "30", "1.40", "0"), ("RES", "30", "1.40", "0"),
                            ("TRI", "80", "2.00", "50")):
    check(f"{typ}: ground-symbol drop == {drop}", tcl.eval(f"::ccbp::_gndDropFor {typ}") == drop)
    check(f"{typ}: ground wire top == {top} (text, two decimals)",
          tcl.eval(f"::ccbp::_gndWireTopFor {typ}") == top)
    check(f"{typ}: power-wire bottom offset == {bot}", tcl.eval(f"::ccbp::_powerWireBotOffFor {typ}") == bot)
check("CAP origin: rot 1, 10 above the row", tcl.eval("::ccbp::_placeFor CAP 3 340") == "660 330 1")
check("RES origin: same as CAP (rot 1, 10 above the row)", tcl.eval("::ccbp::_placeFor RES 3 340") == "660 330 1")
check("TRI origin: rot 0, AT the row", tcl.eval("::ccbp::_placeFor TRI 3 340") == "660 340 0")
check("tags: CAP none, TRI ' TRI', RES ' RES'",
      tcl.eval('::ccbp::_tagFor CAP') == "" and tcl.eval('::ccbp::_tagFor TRI') == " TRI"
      and tcl.eval('::ccbp::_tagFor RES') == " RES")
for t in ("", "cap", "XX"):
    check(f"type '{t}': every new helper answers with the CAP value",
          tcl.eval(f'::ccbp::_gndDropFor "{t}"') == "30" and tcl.eval(f'::ccbp::_gndWireTopFor "{t}"') == "1.40"
          and tcl.eval(f'::ccbp::_powerWireBotOffFor "{t}"') == "0"
          and tcl.eval(f'::ccbp::_placeFor "{t}" 0 140') == "60 130 1" and tcl.eval(f'::ccbp::_tagFor "{t}"') == "")

print()
if fails:
    print(f"{len(fails)} FAILED: {fails}")
    sys.exit(1)
print("all offline checks passed")
