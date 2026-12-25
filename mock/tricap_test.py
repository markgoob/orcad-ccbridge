#!/usr/bin/env python3
"""tricap_test.py - offline tests for capbridge_tricap.tcl.

WHAT THIS CAN AND CANNOT PROVE.  `::ccbt::mixarray` touches Dbo* only AFTER its
validation block, and Tcl does not evaluate a proc body until it is called, so a
plain `tkinter.Tcl()` interpreter can source the whole file and exercise:

  * the pure planning maths (_plan / _rowY)
  * every validation ABORT path, which all return before the first Dbo* call

TEST 7 to 9 add a stubbed Dbo* layer and a temporary folder of empty .olb files,
and check the ORDER of things: every library file, package, part, device and
symbol is in hand before NewPage, a failure among them ABORTs with no page
created, and the reply says "saved" only when the save calls said so. TEST 11 puts parts
with given references on an existing page and checks the first new number.

CAPBRIDGE_TRICAP in the environment overrides which capbridge_tricap.tcl is
loaded, so this suite can be pointed at an older copy and shown to FAIL there.

It CANNOT prove anything about geometry landing correctly in Capture.  That was
measured live on 2026-08-06 (one page with both part types, 0 floating pins,
both types on the same net object) with the hand-written form of this geometry.

THE ASCII SCAN IS NOT COSMETIC.  `source` decodes the .tcl with the system code
page, so a non-ASCII byte anywhere can corrupt a returned string -- and if it
lands inside a brace or quote it can break parsing outright.  The scan reads
BYTES, not decoded text, so a file whose encoding is already wrong still reports
cleanly instead of blowing up the test itself.
"""
import atexit
import os
import shutil
import sys
import tempfile
import tkinter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TCL = os.path.abspath(os.environ.get("CAPBRIDGE_TRICAP")
                      or os.path.join(ROOT, "capbridge_tricap.tcl"))

fails = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail and not cond else ""))
    if not cond:
        fails.append(name)


print("TEST 1: file is pure ASCII (system-codepage safety)")
with open(TCL, "rb") as fh:
    raw = fh.read()
bad = [(i, b) for i, b in enumerate(raw) if b > 0x7F]
check("no byte > 0x7F anywhere in the file", not bad,
      f"first offending byte at offset {bad[0][0]}" if bad else "")

print("\nTEST 2: sources into a bare Tcl interpreter")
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

version = tcl.eval("::ccbt::version")
check("version is an integer, 2 or higher (2: library checks before the page, no "
      "trunk for one column, SAVE FAILED, net and gndnet checked)",
      version.isdigit() and int(version) >= 2, version)

print("\nTEST 3: column planning splits by capacity and never mixes a column")
# TRI holds 24/col, CAP holds 90/col.
cases = [
    ("{TRI 20 4.7U C0402}", 1),
    ("{TRI 24 4.7U C0402}", 1),
    ("{TRI 25 4.7U C0402}", 2),
    ("{CAP 90 0.1U C0201}", 1),
    ("{CAP 200 0.1U C0201}", 3),
    ("{TRI 20 4.7U C0402} {CAP 200 0.1U C0201}", 4),
]
for spec, want in cases:
    got = int(tcl.eval(f"llength [::ccbt::_plan {{{spec}}}]"))
    check(f"_plan {{{spec}}} -> {want} column(s)", got == want, f"got {got}")

# every planned column must carry exactly one (type,value,footprint)
plan = tcl.eval("::ccbt::_plan {{TRI 20 4.7U C0402} {CAP 200 0.1U C0201}}")
entries = tcl.splitlist(plan)
homogeneous = all(len(tcl.splitlist(e)) == 4 for e in entries)
check("each column entry is {type n value footprint}", homogeneous, plan)
total = sum(int(tcl.splitlist(e)[1]) for e in entries)
check("planned quantities sum to the request (220)", total == 220, str(total))

print("\nTEST 4: row geometry")
check("TRI row 0 y=200", tcl.eval("::ccbt::_rowY TRI 0") == "200")
check("TRI row 9 y=920 (pitch 80)", tcl.eval("::ccbt::_rowY TRI 9") == "920")
check("CAP row 0 y=140", tcl.eval("::ccbt::_rowY CAP 0") == "140")
# CAP inserts a blank line every 10 rows: r=10 -> 140+200+20
check("CAP row 10 y=360 (blank line every 10)", tcl.eval("::ccbt::_rowY CAP 10") == "360")
check("CAP row 49 y=1200", tcl.eval("::ccbt::_rowY CAP 49") == "1200")

print("\nTEST 5: every validation path aborts BEFORE touching the design")
# No Dbo* exists in this interpreter, so anything that reaches the database layer
# raises TclError instead of returning "ABORT: ...". "ABORT:" alone is not enough
# to tell the checks apart: the library check below them ABORTs too, for every
# spec, because nothing here can resolve a library folder. So each row also names
# the reason its own check gives.
aborts = [
    ("empty spec", "::ccbt::mixarray N {}", "empty spec"),
    ("wrong field count (3)", "::ccbt::mixarray N {{TRI 20 4.7U}}", "needs 4 fields"),
    ("wrong field count (5)", "::ccbt::mixarray N {{TRI 20 4.7U C0402 X}}",
     "needs 4 fields"),
    ("bad type", "::ccbt::mixarray N {{XXX 20 4.7U C0402}}",
     "type must be TRI or CAP"),
    ("qty not a number", "::ccbt::mixarray N {{TRI abc 4.7U C0402}}",
     "qty must be a positive integer: abc"),
    ("qty zero", "::ccbt::mixarray N {{TRI 0 4.7U C0402}}",
     "qty must be a positive integer: 0"),
    ("empty value", "::ccbt::mixarray N {{TRI 20 {} C0402}}",
     "value and footprint must be non-empty"),
    ("empty footprint", "::ccbt::mixarray N {{TRI 20 4.7U {}}}",
     "value and footprint must be non-empty"),
    ("too many columns", "::ccbt::mixarray N {{CAP 2000 0.1U C0201}}",
     "columns, page holds"),
    ("empty net", "::ccbt::mixarray {} {{TRI 20 4.7U C0402}}", "net is empty"),
    ("net of blanks", "::ccbt::mixarray {  } {{TRI 20 4.7U C0402}}", "net is empty"),
    ("empty gndnet", "::ccbt::mixarray N {{TRI 20 4.7U C0402}} {}",
     "gndnet is empty"),
    ("gndnet equal to net", "::ccbt::mixarray VDD_A {{TRI 20 4.7U C0402}} VDD_A",
     "are the same net"),
    ("gndnet equal to net but for case and blanks",
     "::ccbt::mixarray VDD_A {{TRI 20 4.7U C0402}} { vdd_a }", "are the same net"),
    ("net equal to the default gndnet", "::ccbt::mixarray VSS {{TRI 20 4.7U C0402}}",
     "are the same net"),
]
for name, cmd, why in aborts:
    try:
        out = tcl.eval(cmd)
    except tkinter.TclError as exc:
        out = f"<TclError: {exc}>"
    check(f"{name} -> ABORT, and for that reason",
          out.startswith("ABORT:") and why in out, out[:120])

print("\nTEST 6: a valid spec without the stock libraries ABORTs")
# capbridge_caparray.tcl is not loaded in this interpreter, so nothing can say
# where Discrete.olb and capsym.olb are. No Dbo* exists here either: an ABORT
# (and not a TclError) also proves that nothing was touched.
try:
    out = tcl.eval("::ccbt::mixarray N {{TRI 20 4.7U C0402}}")
except tkinter.TclError as exc:
    out = f"<TclError: {exc}>"
check("no library directory -> ABORT naming what to source",
      out.startswith("ABORT:") and "capbridge_caparray.tcl" in out, out[:160])

# ---------------------------------------------------------------------------
# A stubbed Dbo* layer. An object is a command aliased to `call <self>`.
# ::inj(<key>) makes one thing fail; ::calls and ::libs record what was asked.
# An iterator ends the way Capture 17.2 ends one: NULL, with OK=0 and Code=1022
# in the DboState it was handed.
STUB = r"""
set ::seq 0 ; set ::saveN 0 ; set ::calls {} ; set ::libs {}
set ::refs {} ; set ::newRefs {}
set ::made 0 ; set ::gone 0 ; set ::wires {} ; set ::marked 0 ; set ::markN 0 ; set ::onDisk 0
proc mk {kind {val {}}} {
    set n "::tobj[incr ::seq]"
    set ::K($n) $kind ; set ::V($n) $val
    interp alias {} $n {} call $n
    return $n
}
proc call {self method args} {
    lappend ::calls $method
    return [::m.$::K($self).$method $self {*}$args]
}
proc inj {key} { if {[info exists ::inj($key)]} { return $::inj($key) } ; return ok }
proc mkstate {ok code} { set s [mk state $ok] ; set ::code($s) $code ; return $s }
proc outcome {how} {
    switch -- $how {
        ok     { return [mkstate 1 0] }
        bad    { return [mkstate 0 9999] }
        unread { return [mkstate raise 0] }
        null   { return NULL }
        raise  { error "stub: raised" }
    }
}
proc DboState {} { return [mkstate 1 0] }
proc ::m.state.OK {s} { if {$::V($s) eq "raise"} { error "stub: OK raised" } ; return $::V($s) }
proc ::m.state.Code {s} { return $::code($s) }
proc ::m.state.-delete {s} { return "" }
proc endwalk {st} { set ::V($st) 0 ; set ::code($st) 1022 ; return NULL }

proc DboTclHelper_sMakeCString {{t ""}} { set c [mk cstr] ; set ::CS($c) $t ; return $c }
proc DboTclHelper_sGetConstCharPtr {c} { return $::CS($c) }
proc DboTclHelper_sMakeCPoint {x y} { return [list pt $x $y] }
proc DboTclHelper_sReleaseAllCreatedPtrs {} { return "" }
proc DboSession {args} { return "" }

proc mkiter {val} { incr ::made ; return [mk iter $val] }
foreach d {delete_DboSchematicPagesIter delete_DboPagePartInstsIter
           delete_DboPackagePartsIter delete_DboPackageDevicesIter} {
    proc $d {it} { incr ::gone ; return "" }
}
# ::refs = references of the parts on the one page the design already has. Empty:
# the design has no page.
proc ::m.iter.NextPage {it st} {
    if {![llength $::V($it)]} { return [endwalk $st] }
    set ::V($it) {}
    return [mk page]
}
proc ::m.iter.NextPartInst {it st} {
    if {![llength $::V($it)]} { return [endwalk $st] }
    set ref [lindex $::V($it) 0]
    set ::V($it) [lrange $::V($it) 1 end]
    return [mk inst $ref]
}
proc ::m.page.GetName {p buf} { set ::CS($buf) OLD ; return [mkstate 1 0] }
proc ::m.page.NewPartInstsIter {p st} { return [mkiter $::refs] }
proc ::m.inst.GetReferenceDesignator {i buf} { set ::CS($buf) $::V($i) ; return [mkstate 1 0] }
proc ::m.iter.NextPart {it st} {
    if {[inj part:$::V($it)] ne "ok"} { return [endwalk $st] }
    return [mk part]
}
proc ::m.iter.NextDevice {it st} {
    if {[inj device:$::V($it)] ne "ok"} { return [endwalk $st] }
    return [mk device]
}

proc ::m.session.GetActiveDesign {s} { return $::design }
proc ::m.session.GetLib {s path st} {
    lappend ::libs $::CS($path)
    if {[inj lib:[file tail $::CS($path)]] ne "ok"} { return NULL }
    return [mk lib]
}
# SaveDesign writes what was marked since the last save, and answers OK=1 either way.
proc ::m.session.MarkAllLibForSave {s d} {
    set ::marked 1 ; incr ::markN ; return [outcome [inj marklib$::markN]]
}
proc ::m.session.SaveDesign {s d} {
    if {$::marked} { set ::onDisk [llength $::wires] }
    set ::marked 0 ; incr ::saveN ; return [outcome [inj save$::saveN]]
}
proc ::m.design.GetName {d buf} { set ::CS($buf) <x>/NEW.DSN ; return [mkstate 1 0] }
proc ::m.design.GetRootSchematic {d st} { return $::sch }
proc ::m.sch.NewPagesIter {s st} { return [mkiter $::refs] }
proc ::m.sch.NewPage {s st name} { return [mk page] }
proc ::m.lib.GetPackage {l name st} {
    if {[inj pkg:$::CS($name)] ne "ok"} { return NULL }
    return [mk pkg $::CS($name)]
}
proc ::m.pkg.NewPartsIter {k st} { return [mkiter $::V($k)] }
proc ::m.pkg.NewDevicesIter {k st} { return [mkiter $::V($k)] }
proc ::m.lib.GetPortSymbol {l name st} { if {[inj port] ne "ok"} { return NULL } ; return [mk sym] }
proc ::m.lib.GetGlobalSymbol {l name st} { if {[inj global] ne "ok"} { return NULL } ; return [mk sym] }
proc ::m.page.SetPageWidth {p w} { return "" }
proc ::m.page.SetPageHeight {p h} { return "" }
proc ::m.page.NewPlacedInst {p st ref pkg part dev loc rot} {
    lappend ::newRefs $::CS($ref) ; return [mk inst]
}
proc ::m.page.NewPort {p args} { return [mk port] }
proc ::m.page.NewGlobal {p args} { return [mk global] }
proc ::m.page.MarkModified {p} { return [outcome [inj markpage]] }
foreach m {SetReference SetPartValue SetPCBFootprint} { proc ::m.inst.$m {i v} { return [mkstate 1 0] } }
proc ::m.inst.MarkModified {i} { return [mkstate 1 0] }
proc OPage {sch page} { if {[inj opage] ne "ok"} { error "Page doesn't Exist" } ; return "" }
proc PlaceWire {x1 y1 x2 y2} { lappend ::wires [list $x1 $y1 $x2 $y2] ; return "" }
proc PlaceText {args} { return "" }

set ::design [mk design] ; set ::sch [mk sch]
set ::DboSession_s_pDboSession [mk session]
namespace eval ::ccbp {}
proc ::ccbp::libDir {} { return $::libdir }
"""

TMP = tempfile.mkdtemp(prefix="tricap_test_")
atexit.register(shutil.rmtree, TMP, ignore_errors=True)
OLBS = ("Discrete.olb", "capsym.olb", "TRI_CAP.OLB")
BOTH = "{TRI 2 4.7U C0402} {CAP 3 0.1U C0201}"
CAPS = "{CAP 3 0.1U C0201}"
_runs = 0


def mix(spec, inject=None, missing=(), expect="", gnd="VSS", refs=()):
    """Run mixarray once on a fresh stub. Returns (reply, what was called)."""
    global _runs
    _runs += 1
    folder = os.path.join(TMP, str(_runs))
    os.mkdir(folder)
    for name in OLBS:
        if name not in missing:
            open(os.path.join(folder, name), "wb").close()
    folder = folder.replace("\\", "/")
    t = tkinter.Tcl()
    t.eval(f"source {{{TCL}}}")
    t.eval(STUB)
    t.setvar("libdir", folder)
    t.setvar("refs", " ".join(refs))
    for key, how in (inject or {}).items():
        t.eval(f"set {{::inj({key})}} {{{how}}}")
    try:
        reply = t.eval(f"::ccbt::mixarray VDD_A {{{spec}}} {{{gnd}}} {{{expect}}} "
                       f"{{{folder}/TRI_CAP.OLB}}")
    except tkinter.TclError as exc:
        reply = f"<TclError: {exc}>"
    seen = {"calls": list(t.splitlist(t.eval("set ::calls"))),
            "libs": [os.path.basename(p) for p in t.splitlist(t.eval("set ::libs"))],
            "iters": (int(t.eval("set ::made")), int(t.eval("set ::gone"))),
            "wires": [tuple(float(v) for v in t.splitlist(w))
                      for w in t.splitlist(t.eval("set ::wires"))],
            "refs": list(t.splitlist(t.eval("set ::newRefs"))),
            "on_disk": int(t.eval("set ::onDisk"))}
    return reply, seen


print("\nTEST 7: with every library in place it runs, and opens only what it needs")
out, seen = mix(BOTH)
check("TRI + CAP: not an ABORT, all 5 placed, saved",
      out.startswith("VDD_A: placed 5/5 (fails=0)") and out.endswith("A1, saved"), out[:200])
check("...one page created, after all three libraries were opened",
      seen["calls"].count("NewPage") == 1
      and seen["calls"].index("NewPage") > max(i for i, c in enumerate(seen["calls"]) if c == "GetLib"),
      str(seen["libs"]))
check("...every iterator deleted exactly once", seen["iters"][0] == seen["iters"][1], str(seen["iters"]))
out, seen = mix(CAPS)
check("a spec without TRI never opens TRI_CAP.OLB",
      out.endswith("A1, saved") and "TRI_CAP.OLB" not in seen["libs"], str(seen["libs"]))
out, seen = mix(CAPS, missing=("TRI_CAP.OLB",))
check("...and runs when that file does not exist", out.endswith("A1, saved")
      and "TRI_CAP.OLB" not in seen["libs"], out[:200])
out, seen = mix(BOTH, expect="<x>/OTHER.DSN")
check("the wrong expect still ABORTs with no page",
      out.startswith("ABORT:") and "NewPage" not in seen["calls"], out[:200])

for gnd in ("vdd_a", ""):
    out, seen = mix(BOTH, gnd=gnd)
    check(f"with every library in place, gndnet {gnd!r} for net VDD_A ABORTs with "
          "nothing touched", out.startswith("ABORT:") and not seen["calls"],
          f"{out[:160]} {seen['calls'][:5]}")

print("\nTEST 8: anything missing from the libraries ABORTs, and no page is created")
for name in OLBS:
    out, seen = mix(BOTH, missing=(name,))
    check(f"{name} does not exist -> ABORT naming it, no NewPage",
          out.startswith("ABORT:") and name in out and "NewPage" not in seen["calls"], out[:200])
    check(f"...and {name} is never handed to GetLib", name not in seen["libs"], str(seen["libs"]))
for label, key in [
    ("Discrete.olb does not open", "lib:Discrete.olb"),
    ("capsym.olb does not open", "lib:capsym.olb"),
    ("TRI_CAP.OLB does not open", "lib:TRI_CAP.OLB"),
    ("package TRI_CAP missing", "pkg:TRI_CAP"),
    ("part of TRI_CAP missing", "part:TRI_CAP"),
    ("device of TRI_CAP missing", "device:TRI_CAP"),
    ("package CAP NP missing", "pkg:CAP NP"),
    ("part of CAP NP missing", "part:CAP NP"),
    ("device of CAP NP missing", "device:CAP NP"),
    ("symbol PORTRIGHT-R missing", "port"),
    ("symbol GND_EARTH missing", "global"),
]:
    out, seen = mix(BOTH, {key: "missing"})
    check(f"{label} -> ABORT, no NewPage",
          out.startswith("ABORT:") and "NewPage" not in seen["calls"], out[:200])
    check("...every iterator deleted exactly once", seen["iters"][0] == seen["iters"][1], str(seen["iters"]))

print("\nTEST 9: the reply says what really happened to the save and to the wires")
for label, key, how, want in [
    ("first SaveDesign OK=0", "save1", "bad", "SAVE FAILED (after parts)"),
    ("first SaveDesign raises", "save1", "raise", "SAVE FAILED (after parts)"),
    ("first SaveDesign state unreadable", "save1", "unread", "SAVE FAILED (after parts)"),
    ("first SaveDesign returns NULL", "save1", "null", "SAVE FAILED (after parts)"),
    ("first MarkAllLibForSave OK=0", "marklib1", "bad", "SAVE FAILED (after parts)"),
    ("page MarkModified OK=0", "markpage", "bad", "SAVE FAILED (after parts)"),
    ("second SaveDesign OK=0", "save2", "bad", "SAVE FAILED (after wires)"),
    ("second SaveDesign raises", "save2", "raise", "SAVE FAILED (after wires)"),
    ("second MarkAllLibForSave OK=0", "marklib2", "bad", "SAVE FAILED (after wires)"),
]:
    out, seen = mix(BOTH, {key: how})
    check(f"{label} -> {want}, not 'saved'",
          want in out and "A1, saved" not in out and "placed 5/5" in out, out[:300])
out, seen = mix(BOTH, {"save1": "bad", "save2": "bad"})
check("both saves failing are both named", "SAVE FAILED (after parts, after wires)" in out, out[:300])
out, seen = mix(BOTH, {"opage": "missing"})
check("OPage failure -> the [WARN] text and its reason, not a Tcl error",
      "[WARN] OPage failed (Page doesn't Exist) -- parts placed but NO WIRES drawn" in out, out[:300])
check("...and the parts were saved before it", "A1, saved" in out, out[:300])

print("\nTEST 10: no wire starts and ends at the same point")
# PlaceWire with two equal points ends Capture 17.2. The horizontal trunk at
# y=1.10 has that shape when there is only one column to join.
for label, spec, columns in [
    ("one CAP column", CAPS, 1),
    ("one CAP", "{CAP 1 0.1U C0201}", 1),
    ("one TRI column", "{TRI 2 4.7U C0402}", 1),
    ("two columns", BOTH, 2),
]:
    out, seen = mix(spec)
    w = seen["wires"]
    check(f"{label}: every wire has a length", w and all(a[:2] != a[2:] for a in w), str(w))
    trunk = [a for a in w if a[1] == a[3]]
    check(f"...{columns - 1 or 'no'} horizontal trunk, two vertical rails per column",
          len(trunk) == (1 if columns > 1 else 0) and len(w) - len(trunk) == 2 * columns, str(w))
    check("...and the reply counts the wires that were drawn",
          f"wires ok={len(w)} fail=0" in out and "A1, saved" in out, out[:200])
    check("...and all of them are in the file when the reply says saved",
          seen["on_disk"] == len(w), f"{seen['on_disk']} of {len(w)}")

print("\nTEST 11: numbering goes on after the highest existing C number")
# Read as octal, C010 counts as 8, and C008 is an error in expr -- raised after
# the page has been created, which leaves an empty page and no ABORT.
for refs, first in [
    (("C12", "C7"), 13),
    (("C001", "C008"), 9),
    (("C009", "C010"), 11),
    (("C2", "C010", "C9"), 11),
    (("C?", "R40", "CA50", "C12A"), 1),
    (("C0",), 1),
    (("C3", "C2147483648"), 2147483649),
    (("C4294967297",), 4294967298),
]:
    out, seen = mix(CAPS, refs=refs)
    want = [f"C{first + i}" for i in range(3)]
    check(f"{' '.join(refs)} on the page -> the new parts are {want[0]} to {want[-1]}",
          seen["refs"] == want and f"refdes {want[0]}-{want[-1]}" in out,
          f"{seen['refs']} {out[:160]}")
    check("...no error, one new page, and it is not left empty",
          out.startswith("VDD_A: placed 3/3 (fails=0)")
          and seen["calls"].count("NewPage") == 1
          and seen["iters"][0] == seen["iters"][1], f"{seen['iters']} {out[:160]}")

print()
if fails:
    print(f"{len(fails)} FAILED: {fails}")
    sys.exit(1)
print("all offline checks passed")
