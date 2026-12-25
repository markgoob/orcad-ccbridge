#!/usr/bin/env python3
"""caparray_refdes_test.py - offline guard for the VERSION 12 refdes grammar.

WHAT CHANGED.  Before this, a refdes had to be `^([A-Za-z]+)([0-9]+)$` or a bare
`^[A-Za-z]+$`; anything else was a hard ABORT.  That rejects every prefixed
board-style refdes -- `BLK1_C56` was refused outright.  VERSION 12
replaces the pair with a CHARSET GATE, `^[A-Za-z][A-Za-z0-9_]*$`, followed by a
SPLIT, `^(.*[^0-9])([0-9]+)$`, whose prefix is everything before the TRAILING run
of digits.  So `BLK1_C56` reads back as `BLK1_C` / 56, and a bare `BLK1_C` auto-numbers
from the design-wide max of that prefix.

WHY THIS EXISTS.  The prefix and the number decide what `caparray` names every
part it places, and the same split runs in `::ccbp::designinfo`, which is what
reports the design-wide max the auto-numbering chains off.  Get it wrong in the
generous direction and two runs silently reuse a refdes; get it wrong in the
strict direction and a legal spec ABORTs.  Neither raises.  Nothing in `mock/`
covered this file's refdes handling at all before this suite -- `libdir_test.py`
covers library resolution and `caparray_type_test.py` covers geometry, and the
grammar sat between them untested.

WHAT THIS CAN AND CANNOT PROVE.  `::ccbp::caparray` calls `::ccbp::_checkDesign`
and then looks the session and design up BEFORE it parses the spec, so the
validation block is NOT reachable in a bare interpreter -- the same limit
`caparray_type_test.py` records for the type field.  So this suite does not drive
`caparray`.  It sources the file, pulls the SHIPPING patterns out of the loaded
proc bodies with `info body`, and drives those.  That is stronger than copying
the patterns into a test (a copy cannot drift silently, but it also cannot catch
the file changing) and weaker than an end-to-end run: it proves the patterns
classify refdes as documented and that both call sites carry the SAME pattern.
It proves nothing about what `caparray` does with the result, which needs Capture.

The file carries a raw NUL byte at offset 37073 (`set vk "$val\\x00$gtype"`, the
SUMMARY key separator).  It is read here as UTF-8, where a NUL is a valid
codepoint, so no special handling is needed -- but any TEXT-mode tool that
copies, diffs or embeds this file must be binary-safe, and `grep` reports it as
a binary file without `-a`.

CAPBRIDGE_CAPARRAY in the environment overrides which generator is loaded,
mirroring CAPBRIDGE_LIB, CAPBRIDGE_MCP_SERVER and CAPBRIDGE_MODULES elsewhere
here and for the same reason: a test that has never been shown to FAIL against
the pre-change file has not been shown to test anything.

    (save the pre-change generator as %TEMP%\\old_caparray.tcl)
    set CAPBRIDGE_CAPARRAY=%TEMP%\\old_caparray.tcl

    python mock/caparray_refdes_test.py
"""
from __future__ import annotations

import os
import sys
import tkinter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CAPARRAY = os.path.abspath(os.environ.get("CAPBRIDGE_CAPARRAY")
                           or os.path.join(ROOT, "capbridge_caparray.tcl"))
TCL = CAPARRAY.replace("\\", "/")

# The pre-change literals, quoted from the pre-change generator. They are
# here so their ABSENCE can be asserted -- a file still carrying them is the old
# grammar no matter what its VERSION says.
OLD_SPLIT = r"^([A-Za-z]+)([0-9]+)$"
OLD_BARE = r"^[A-Za-z]+$"

NEW_GATE = r"^[A-Za-z][A-Za-z0-9_]*$"
NEW_SPLIT = r"^(.*[^0-9])([0-9]+)$"

fails: list[str] = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}"
          + (f"   {detail}" if detail and not cond else ""))
    if not cond:
        fails.append(name)


print(f"generator under test: {CAPARRAY}")
print()

print("TEST 1: sources into a bare Tcl interpreter")
# Tcl does not evaluate a proc body until it is called, so the whole file loads
# without a single Dbo* symbol existing. If this fails nothing below means
# anything.
tcl = tkinter.Tcl()
try:
    tcl.eval(f"source {{{TCL}}}")
    sourced = True
except tkinter.TclError as exc:
    sourced = False
    print("   ", exc)
check("source succeeds without Capture", sourced)
if not sourced:
    print()
    print(f"{len(fails)} FAILED: {fails}")
    sys.exit(1)


def body(proc):
    """The body of a loaded proc, or "" if this generator has no such proc."""
    try:
        return tcl.eval(f"info body {proc}")
    except tkinter.TclError:
        return ""


def patterns_in(text):
    """Every {braced} regexp pattern used on a refdes in a proc body."""
    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("if {") or "regexp {" not in s:
            continue
        i = s.index("regexp {") + len("regexp {")
        j = s.index("}", i)
        out.append(s[i:j])
    return out


CAP_BODY = body("::ccbp::caparray")
INFO_BODY = body("::ccbp::designinfo")
CAP_PATS = patterns_in(CAP_BODY)
INFO_PATS = patterns_in(INFO_BODY)

print("\nTEST 2: the VERSION says WHICH generator this is")
# 11 was assigned twice, independently, to two different changes -- the refdes
# grammar and the library resolution -- and no downstream gate could tell them
# apart. That ambiguity is the entire reason 12 exists, so the number is load
# bearing, not decorative.
#
# The check is >= 12, NOT == 12, and the difference matters. The repo's rule is
# to bump this on every behavioural change, so pinning the exact value turns
# every legitimate bump into a red suite -- which is how a test stops being read
# as a measurement and starts being read as an obstacle. What must never happen
# is going BACKWARDS below 12: that is the ambiguous 11 returning, and every
# assertion below about the refdes grammar would then be describing a different
# file.
ver = tcl.eval("set ::ccbp::VERSION")
check("::ccbp::VERSION is an integer", ver.isdigit(), f"got {ver!r}")
check("...and is at or past the 11-was-ambiguous reconciliation (>= 12)",
      ver.isdigit() and int(ver) >= 12, f"got {ver!r}")
src = open(CAPARRAY, encoding="utf-8").read()
check("...and the file records that 11 was assigned TWICE",
      "assigned TWICE" in src)
check("...and names the downstream gate that has to move with it",
      "minimum-version gate" in src)

print("\nTEST 3: the SHIPPING patterns are the documented ones")
# Pulled out of the loaded proc bodies, not copied into this file: a pattern
# that drifts in the generator drifts here too, which is the point.
check("caparray carries the charset gate", NEW_GATE in CAP_PATS,
      str(CAP_PATS))
check("caparray carries the trailing-digits split", NEW_SPLIT in CAP_PATS,
      str(CAP_PATS))
check("designinfo carries the SAME split", NEW_SPLIT in INFO_PATS,
      str(INFO_PATS))
# Drift between the two call sites is silent and expensive: designinfo reports
# the design-wide max that caparray's auto-numbering chains off, so two
# different splits mean the max is computed for a prefix nobody is numbering.
check("the two call sites agree, so the max and the numbering share a grammar",
      NEW_SPLIT in CAP_PATS and NEW_SPLIT in INFO_PATS)
check("the OLD alpha-only split is gone from caparray",
      OLD_SPLIT not in CAP_PATS, str(CAP_PATS))
check("...and from designinfo", OLD_SPLIT not in INFO_PATS, str(INFO_PATS))
check("the OLD bare-prefix branch is gone", OLD_BARE not in CAP_PATS,
      str(CAP_PATS))
check("the rejection message is the new wording",
      "must start with a letter and use only letters, digits and underscores"
      in src)
check("...and the old wording is gone",
      "is not like C123 or a bare prefix like C" not in src)

# Drive the extracted patterns through the interpreter that loaded them, in the
# order caparray applies them: gate first, split second, bare prefix otherwise.
tcl.eval("""
    proc classify {gate split ref} {
        if {![regexp $gate $ref]} { return REJECT }
        if {[regexp $split $ref -> pre num]} {
            scan $num %d num
            return [list $pre $num]
        }
        return [list $ref ""]
    }
""")


def classify(ref, gate=NEW_GATE, split=NEW_SPLIT):
    return tcl.eval(f"classify {{{gate}}} {{{split}}} {{{ref}}}")


print("\nTEST 4: the charset gate REJECTS what cannot be a refdes")
for ref in ["1C", "123", "_C1", "C-1", "C.1", "BLK1 C", "", "C1;rm"]:
    check(f"classify({ref!r}) -> REJECT", classify(ref) == "REJECT",
          f"got {classify(ref)!r}")

print("\nTEST 5: a board-style refdes splits at the TRAILING run of digits")
# The case the whole change exists for. Under the old grammar every row here
# except the last two was a hard ABORT.
for ref, want in [
    ("BLK1_C56", "BLK1_C 56"),
    ("BLK1_C", "BLK1_C {}"),
    ("BLK12_C7", "BLK12_C 7"),
    ("C12_34", "C12_ 34"),
    ("A_1", "A_ 1"),
    ("C123", "C 123"),
    ("C", "C {}"),
]:
    got = classify(ref)
    check(f"classify({ref!r}) -> {want}", got == want, f"got {got!r}")

print("\nTEST 6: leading zeros are killed before the number is used")
# scan %d, not expr: "0402" through expr is OCTAL, and 0408 would not even
# parse. The comment in the generator says so; this is the check.
for ref, want in [("C0402", "C 402"), ("C007", "C 7"), ("C0408", "C 408")]:
    got = classify(ref)
    check(f"classify({ref!r}) -> {want}", got == want, f"got {got!r}")

print("\nTEST 7: the OLD grammar's own shapes are UNCHANGED")
# The invariance claim, and the only reason the change is safe to ship: for
# every refdes the old grammar ACCEPTED, the new one must produce the identical
# prefix and number. Anything else silently renumbers existing designs.
for ref in ["C1", "C123", "C0402", "R7", "AB12", "C", "ABC", "U1"]:
    # The old grammar's own two-branch shape, replicated exactly: split first,
    # then bare-prefix, else reject.
    tcl.eval(f"""
        set ::oldres REJECT
        if {{[regexp {{{OLD_SPLIT}}} {{{ref}}} -> p n]}} {{
            scan $n %d n ; set ::oldres [list $p $n]
        }} elseif {{[regexp {{{OLD_BARE}}} {{{ref}}}]}} {{
            set ::oldres [list {{{ref}}} ""]
        }}
    """)
    old = tcl.eval("set ::oldres")
    new = classify(ref)
    check(f"{ref!r}: old {old!r} == new {new!r}", old == new)

print("\nTEST 8: what the new grammar accepts that the old one REFUSED")
# Recorded, not celebrated. The gate is wider than the docstring's BLK1_C56
# example: a digit anywhere but the end is now legal, so C1A2 is accepted and
# splits as C1A/2. That is a deliberate consequence of "everything before the
# trailing digits", and it is pinned here so it is a decision rather than a
# discovery.
for ref, want in [("BLK1_C56", "BLK1_C 56"), ("C1A2", "C1A 2"), ("A1B", "A1B {}")]:
    tcl.eval(f"""
        set ::oldres REJECT
        if {{[regexp {{{OLD_SPLIT}}} {{{ref}}} -> p n]}} {{
            scan $n %d n ; set ::oldres [list $p $n]
        }} elseif {{[regexp {{{OLD_BARE}}} {{{ref}}}]}} {{
            set ::oldres [list {{{ref}}} ""]
        }}
    """)
    check(f"{ref!r} was REJECTED by the old grammar",
          tcl.eval("set ::oldres") == "REJECT")
    check(f"...and is now {want}", classify(ref) == want,
          f"got {classify(ref)!r}")

print()
if fails:
    print(f"{len(fails)} FAILED: {fails}")
    sys.exit(1)
print("all offline checks passed")
