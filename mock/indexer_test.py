#!/usr/bin/env python3
"""indexer_test.py - offline guard for the api_index.json BUILDER.

WHY THIS EXISTS.  indexer.py produces api_index.json, and api_index.json is
what every answer about the Capture API is drawn from: capture_api's existence
verdict, capture_doc's signatures and return types, and capture_command's
user-action allow-list.  A parser regression here does not crash and does not
print a warning.  It publishes a SMALLER index that is still structurally
valid, and the MCP layer then answers "that command does not exist" about a
command that does, or prints a 0-argument signature for a call that takes
eleven.  That is this project's worst failure mode -- authoritative and
silently wrong -- reached through the one file that had no suite at all: before
this file, mock/ held nine suites and none of them imported indexer.py.

WHAT WAS MEASURED, AND AGAINST WHAT.  Every number pinned below was produced
by running the parser in-process against the app note
(docs/OrCAD_Capture_TclTk_Script.md), with bin_dir pointed at a directory that
does not exist:

    current        userActions 220   dbClasses 372   dbMethods 8,361
                   overloadSets 391  staticKnown 532   parse 0.07 s

    before the     userActions 217   dbClasses 372   dbMethods 8,335
    wrap fix       overloadSets 386  staticKnown 532

The earlier indexer predates the WRAPPED DECLARATIONS work, so it carries no
match_signature, no join_wrapped and no split_args at all.  Pointed at it, this
suite goes RED -- which is the only evidence that the wrap assertions test
anything.  The three commands the difference is visible in were measured on
both files:

    capBatchAnnotate            before [0]         now [0, 11]
    DboLib_ReplaceCache         before ABSENT      now [5, 6]
    DboSchematic_ExpandMinimal  before [2, 3]      now [2 ... 10]

The app note and api_index.json are local material: neither ships, both are
made from the user's own Cadence install (see README).  When the app note is
absent, every check that needs it is SKIPPED with the reason printed, and the
synthetic checks still run.  The pinned numbers are what that document yields;
a different copy of it moves them.

CAPBRIDGE_INDEXER in the environment overrides which indexer is loaded, the
same way CAPBRIDGE_LIB, CAPBRIDGE_MCP_SERVER and CAPBRIDGE_MODULES do
elsewhere here and for the same stated reason: a test that has never been shown
to FAIL against the pre-fix file has not been shown to test anything.

    (save the pre-fix indexer as %TEMP%\\old_indexer.py)
    set CAPBRIDGE_INDEXER=%TEMP%\\old_indexer.py

Because an older indexer is MISSING whole functions, every call below goes
through call(), which turns "absent" and "raised" into a failing check rather
than a traceback.  A red suite is the useful outcome; an aborted one is not.

WHAT THIS CANNOT PROVE.  The BINARY half is not exercised against real Capture
modules: which install exists, and where, is particular to each machine.  So
extract_binary is tested on a SYNTHETIC directory of hand-built files, which
proves the NUL scan and the missing-file contract and nothing about the real
DLLs; count, dboCount, crossValidated and the real symbol set are unreachable
here and come only from an index built against a real install.

No test may open a live connection: live_symbols opens a socket to a running
Capture.  TEST 17 replaces it with a stub that records any call and requires that
a build without --live never makes one.  TEST 22 does run the --live branch, with
live_symbols replaced by a stub that answers from a list, so nothing connects.

    python mock/indexer_test.py
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import posixpath
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# CAPBRIDGE_INDEXER points the suite at a COPY of indexer.py -- see the
# docstring.  os.environ.get(...) or <default>, never a two-argument get, so an
# empty string also falls back.
INDEXER = os.path.abspath(os.environ.get("CAPBRIDGE_INDEXER")
                          or os.path.join(ROOT, "indexer.py"))

# The document is NOT overridable.  Comparing a candidate parser against a
# different app note would compare two things at once and prove neither.
APPNOTE = os.path.join(ROOT, "docs", "OrCAD_Capture_TclTk_Script.md")
GOLDEN = os.path.join(ROOT, "api_index.json")
APPNOTE_PRESENT = os.path.exists(APPNOTE)
APPNOTE_SKIP = ("the app note is local material and is not set up "
                "(docs/OrCAD_Capture_TclTk_Script.md is absent); see README")

fails: list[str] = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}"
          + (f"   {detail}" if detail and not cond else ""))
    if not cond:
        fails.append(name)


class _Absent:
    def __repr__(self):
        return "<not in the indexer under test>"


MISSING = _Absent()


class Raised:
    def __init__(self, exc):
        self.exc = exc

    def __repr__(self):
        return f"<raised {type(self.exc).__name__}: {self.exc}>"


def call(name, *args, **kw):
    """Call I.<name>, turning absence and exceptions into failing VALUES.

    This file is meant to be pointed at older indexers, which do not have every
    function and do not always accept the same arguments.  Comparisons against
    MISSING and Raised are simply false, so the check goes red and the run
    continues to the next one.
    """
    fn = getattr(I, name, None)
    if fn is None:
        return MISSING
    try:
        return fn(*args, **kw)
    except Exception as exc:                                      # noqa: BLE001
        return Raised(exc)


def const(name):
    return getattr(I, name, MISSING)


def arities(entry):
    """The distinct argument counts an index entry documents.

    split_args returns [''] for an empty argument list, so an empty field is
    not an argument -- that is why capBatchAnnotate() is arity 0 and not 1.
    """
    if not isinstance(entry, dict):
        return entry
    return sorted({len([a for a in o["args"] if a.strip()])
                   for o in entry["overloads"]})


print(f"indexer under test: {INDEXER}")
print(f"app note          : {APPNOTE}")
print()

print("TEST 1: the indexer loads WITHOUT deciding which install to read")
# Importing must not touch the Cadence tree and must not resolve an install:
# if it did, the whole offline half of this suite would be untestable on a
# machine without one, and loading BY PATH -- which is what makes
# CAPBRIDGE_INDEXER work -- would already be over.
loaded = None
try:
    _spec = importlib.util.spec_from_file_location("indexer_under_test", INDEXER)
    I = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(I)
    loaded = True
except Exception as exc:                                          # noqa: BLE001
    loaded = False
    print("   ", exc)
check("indexer imports without touching the Cadence tree", bool(loaded))
if not loaded:
    print()
    print(f"{len(fails)} FAILED: {fails}")
    sys.exit(1)
check("no pinned install directory survives in the module",
      const("BIN_DIR") is MISSING,
      f"BIN_DIR={const('BIN_DIR')!r} -- a pinned name is the bug TEST 18 covers")
check("...and a PROBE replaces it",
      callable(getattr(I, "find_bin_dirs", None))
      and callable(getattr(I, "pick_bin_dir", None)),
      f"find_bin_dirs={getattr(I, 'find_bin_dirs', MISSING)!r}, "
      f"pick_bin_dir={getattr(I, 'pick_bin_dir', MISSING)!r}")
if APPNOTE_PRESENT:
    check("the app note this suite parses is present", True)
else:
    print(f"  [SKIP] every check that parses the app note: {APPNOTE_SKIP}")
# README: everything derives its location from its own file, so the
# clone can live anywhere.  Only assertable when the repo file is under test.
if INDEXER == os.path.join(ROOT, "indexer.py"):
    check("APPNOTE is derived from indexer.py's own location, not hardcoded",
          os.path.abspath(const("APPNOTE")) == os.path.abspath(APPNOTE),
          f"got {const('APPNOTE')!r}")
else:
    print("  [info] CAPBRIDGE_INDEXER is set; APPNOTE is repointed at the "
          "repo document so both parsers read the same bytes")
I.APPNOTE = APPNOTE

print("\nTEST 2: split_args tracks PARENTHESES and QUOTES, and nothing else")
# The gate below it (args_ok) rejects malformed fields, so anything this splits
# wrongly is not mis-parsed, it is DROPPED.  Both halves are silent.
for src, want in [
    ("", [""]),                                    # not [] -- arity 0, not 1
    ("a, b", ["a", " b"]),                         # fields are NOT stripped
    ("p = CPoint(0,0), f", ["p = CPoint(0,0)", " f"]),
    ('v = CString(""), n', ['v = CString("")', " n"]),
    ("x = CMap<A, B>", ["x = CMap<A", " B>"]),     # <> not tracked
    ("a[1, 2]", ["a[1", " 2]"]),                   # [] not tracked
    ("a)", None),
    ("(a", None),
    ("don't", None),                               # a lone apostrophe opens a quote
]:
    got = call("split_args", src)
    check(f"split_args({src!r}) -> {want!r}", got == want, f"got {got!r}")

print("\nTEST 3: args_ok is the ANTI-PROSE GATE, and it must stay narrow")
# indexer.py's own words: this index's value is that it does not claim things
# exist that do not, so a false positive is worse than a miss.  Loosening this
# admits narrative sentences as signatures; tightening it drops the real
# constructor defaults the manual documents.
for src, want in [
    ("", True),
    ("name", True),
    ("n = 42", True),
    ("ptOffset = CPoint(0,0)", True),
    ('VariantName = CString("")', True),
    ("a, b, c", True),
    ("c d e", False),                              # prose
    ("the name of the object", False),
    ("42", False),
    ("char const * name", False),
    ("x = CMap<A,B>", False),
    ("a,", False),
]:
    got = call("args_ok", src)
    check(f"args_ok({src!r}) is {want}", got is want, f"got {got!r}")

print("\nTEST 4: the four WRAPPED shapes reassemble -- the 126 lost declarations")
# indexer.py:180-224.  SIG_RE/RET_RE are single-line anchors, so every
# declaration the PDF-to-Markdown conversion broke across lines was silently
# DROPPED, and the conversion wrapped whatever was WIDEST -- so what went
# missing was systematically the FULLEST overload of each command.  The index
# kept the degenerate form and lost the useful one.  Each shape below is a real
# document artifact, named by the command it was found on.
for label, lines, want in [
    ("shape 1: plain argument-list wrap (capBatchAnnotate)",
     ["capBatchAnnotate(a, b,", "c, d)"],
     ("capBatchAnnotate", ["a", "b", "c", "d"], None, 2)),
    ("shape 2: 'Class :' page header interleaved (ReplaceCache)",
     ["ReplaceCache(a, b,", "Class : DboLib(DboBaseObject):", "c)"],
     ("ReplaceCache", ["a", "b", "c"], None, 3)),
    ("shape 3: blank line interleaved (NewGraphicArcInst)",
     ["Foo(a, b,", "", "c)"],
     ("Foo", ["a", "b", "c"], None, 3)),
    ("shape 4: bare ':' with the return type on the next line "
     "(NewWireScalar)",
     ["NewWireScalar(ptOffset) :", "returns DboWireScalar *"],
     ("NewWireScalar", ["ptOffset"], "DboWireScalar *", 2)),
]:
    got = call("match_signature", lines, 0, len(lines))
    check(label, got == want, f"got {got!r}")

print("\nTEST 5: join_wrapped REFUSES rather than guesses")
# Every refusal here is a real signature LOST, not a bug -- the block comment is
# explicit that a false positive is worse than a miss.  They are pinned so that
# a future loosening is a deliberate, visible act.
for label, lines, end in [
    ("a continuation opening with a constructor default is refused",
     ["Foo(a,", "CPoint(0,0), b)"], 2),
    ("a continuation that is a typed parameter is refused",
     ["Foo(a,", "status: int)"], 2),
    ("a string literal holding an unbalanced paren defeats it",
     ['Foo(a = "x(y",', "b)"], 2),
    ("the continuation cap stops a runaway",
     ["Foo(a,"] + ["b,"] * 20 + ["z)"], 22),
    ("...and SKIPPED lines still spend the budget",
     ["Foo(a,"] + [""] * 16 + ["b)"], 18),
]:
    got = call("join_wrapped", lines, 0, end)
    check(label, got is None, f"got {got!r}")
check("the continuation cap is exactly 16 -- double the widest measured real "
      "wrap (8 lines, DboSchematic::ExpandMinimal)",
      const("MAX_CONT") == 16, f"got {const('MAX_CONT')!r}")
check("prose that merely contains an open paren never starts an accumulation",
      call("join_wrapped", ["The routine PlaceWire(x1, y1,", "is used to"],
           0, 2) is None)

print("\nTEST 6: the single-line path is LOOSER than the wrapped path")
# This is NOT the contract anyone wants; it is the one that ships.  The
# single-line branch (indexer.py:358-362) splits on "," with no split_args and
# no args_ok gate, so the SAME declaration reports a different arity depending
# on where the PDF happened to break the line.  Pinned in both directions: if
# the two paths are ever unified, these three checks go red and must be
# UPDATED, not deleted -- that is what tells a reader the asymmetry is gone.
one = call("match_signature", ["NewWireScalar(ptOffset = CPoint(0,0))"], 0, 1)
two = call("match_signature",
           ["NewWireScalar(ptOffset = CPoint(0,0),", "flag)"], 0, 2)
check("a constructor default on ONE line is split at the comma inside it",
      one == ("NewWireScalar", ["ptOffset = CPoint(0", "0)"], None, 1),
      f"got {one!r}")
check("...and the SAME default survives intact when the line was wrapped",
      two == ("NewWireScalar", ["ptOffset = CPoint(0,0)", "flag"], None, 2),
      f"got {two!r}")
check("...so prose ending in ')' is accepted by the single-line path",
      call("match_signature", ["GetName(the name of the object)"], 0, 1)
      == ("GetName", ["the name of the object"], None, 1),
      f"got {call('match_signature', ['GetName(the name of the object)'], 0, 1)!r}")

print("\nTEST 7: the app note is the ONLY source of return types")
got = call("match_signature", ["Foo(a) :", "returns int the number of pins"],
           0, 2)
check("trailing prose is captured INTO the return type, verbatim",
      got == ("Foo", ["a"], "int the number of pins", 2), f"got {got!r}")

print("\nTEST 8: sig_key dedupes on SHAPE, not on where the line was printed")
# indexer.py:402-410.  Every appendix prints each class twice, so keying on the
# whole dict stored the identical signature two or three times and inflated the
# overload-set count ~2.5x.  An inflated count reads as authoritative and is
# wrong; a coarse key drops a real overload.  Both directions are silent.
entry = {"overloads": []}
o1 = {"args": ["a"], "returns": None, "params": ["a: int"], "line": 10}
o2 = {"args": ["a"], "returns": None, "params": ["a: double"], "line": 20}
o3 = {"args": ["a"], "returns": None, "params": ["a: int"], "line": 30}
for over in (o1, o2, o3):
    call("add_overload", entry, dict(over))
rows = entry["overloads"]
check("the same signature seen twice is ONE row", len(rows) == 2,
      f"got {len(rows)} rows: {rows!r}")
if len(rows) == 2:
    check("...keeping the FIRST sighting as 'line'", rows[0]["line"] == 10,
          f"got {rows[0]['line']!r}")
    check("...and recording BOTH sightings in 'lines'",
          rows[0]["lines"] == [10, 30], f"got {rows[0]['lines']!r}")
    check("...while a different parameter list is a DISTINCT overload",
          rows[1]["lines"] == [20], f"got {rows[1]['lines']!r}")
check("sig_key excludes the line number",
      call("sig_key", o1) == (("a",), None, ("a: int",)),
      f"got {call('sig_key', o1)!r}")

print("\nTEST 9: Appendix A's class blocks are ROUTED, never published as verbs")
# indexer.py:437-441.  userActions IS capture_command's allow-list.  Feeding
# these blocks in as user actions put the bare name sNewPMPageIter on the
# "documented but absent" list while the real command,
# COrPMPageIter_sNewPMPageIter, went unindexed -- so capture_api declared a
# working command missing and capture_command offered one that does not exist.
BLOCK = [
    "SelectObject(x, y)",
    "Parameters:",
    "x: double",
    "START class COrPMPageIter(CObject):",
    "sNewPMPageIter(pDb)",
    "Parameters:",
    "pDb: DboLib *",
    "END class COrPMPageIter",
    "PlaceWire(x1, y1)",
]
ua = call("parse_appendix_a", BLOCK, 0, len(BLOCK))
check("the in-block method is NOT a user action",
      isinstance(ua, dict) and sorted(ua) == ["PlaceWire", "SelectObject"],
      f"got {sorted(ua) if isinstance(ua, dict) else ua!r}")
cls, meth = {}, {}
call("parse_class_blocks", BLOCK, 0, len(BLOCK), "A", cls, meth,
     top_level=False)
check("...and IS produced by the class parser, under its QUALIFIED name",
      "COrPMPageIter_sNewPMPageIter" in meth and
      "COrPMPageIter::sNewPMPageIter" in meth, f"got {sorted(meth)!r}")
check("...with the class tagged to the appendix it was found in",
      cls.get("COrPMPageIter", {}).get("appendix") == "A",
      f"got {cls.get('COrPMPageIter')!r}")
# START_CLS is anchored to end-of-line, so one stray character reclassifies a
# whole class's methods.  Pinned as a known fragility, not as a wish.
STRAY = list(BLOCK)
STRAY[3] = "START class COrPMPageIter(CObject): (iterator)"
ua2 = call("parse_appendix_a", STRAY, 0, len(STRAY))
check("a stray character on the class header defeats the routing entirely",
      isinstance(ua2, dict) and "sNewPMPageIter" in ua2,
      f"got {sorted(ua2) if isinstance(ua2, dict) else ua2!r}")

print("\nTEST 10: class rows, the base chain, and the flat-restatement rule")
# `info commands <Class>_*` does NOT follow inheritance (indexer.py:169-176), so
# a dropped base silently truncates "what can I call on a DboSchematic" and the
# answer still looks complete.
cls, meth = {}, {}
call("parse_class_blocks", ["START class InstWithOcc", "END class InstWithOcc"],
     0, 2, "A", cls, meth)
check("a class with no base and no colon yields base=None and methods=[]",
      cls.get("InstWithOcc") == {"methods": [], "line": 1, "base": None,
                                 "appendix": "A"},
      f"got {cls.get('InstWithOcc')!r}")
cls, meth = {}, {}
call("parse_class_blocks", ["START class X(A, B):", "END class X"], 0, 2, "B",
     cls, meth)
check("a multiple base is stored verbatim, not truncated at the comma",
      cls.get("X", {}).get("base") == "A, B", f"got {cls.get('X')!r}")
for src, want in [
    ("DBProp(DbBaseProp):", "DBProp"),
    ("  DboLib ", "DboLib"),
    ("", ""),
]:
    got = call("norm_class", src)
    check(f"norm_class({src!r}) -> {want!r}", got == want, f"got {got!r}")

print("\nTEST 11: find_enum_globals admits NARROWLY")
# indexer.py:645-664.  Dropping enum globals made capture_api answer "does not
# exist" for the two globals capbridge_lib.tcl dereferences at six call sites.
# Admitting too many turns well over a thousand ALL_CAPS literals in these
# DLLs -- OpenSSL's ASN1_*, Amazon's AMZN_* -- into commands that do not exist.
got = call("find_enum_globals",
           {"DboLib", "DboLib_WIRE_SCALAR", "DboLib_GetName",
            "IterDefs", "IterDefs_SCHEMATICS",
            "ASN1", "ASN1_ITEM_EXP", "AMZN_FOO"},
           {"DboLib": {}},
           "set s $::IterDefs_SCHEMATICS",
           {"DboLib_GetName"})
check("a documented class scope present in the binary is admitted",
      got == (["DboLib_WIRE_SCALAR", "IterDefs_SCHEMATICS"],
              ["DboLib", "IterDefs"]), f"got {got!r}")
check("a name that is already a documented CALLABLE is never relabelled a "
      "variable",
      isinstance(got, tuple) and "DboLib_GetName" not in got[0],
      f"got {got!r}")
for src, want in [
    ("DboBaseObject_WIRE_SCALAR", ("DboBaseObject", "WIRE_SCALAR")),
    ("Dbo_Base_OK", None),                       # a scope may not contain '_'
    ("COrPMPageIter_sNewPMPageIter", None),      # a method is not an enum
]:
    m = const("ENUM_GLOBAL")
    hit = None if m is MISSING else m.match(src)
    check(f"ENUM_GLOBAL({src!r}) -> {want!r}",
          (hit.groups() if hit else None) == want,
          f"got {hit.groups() if hit else None!r}")

print("\nTEST 12: find_line's fallback is INVISIBLE on the real document")
# In the shipped app note the three hardcoded fallbacks (4086/5479/33697) are
# EXACTLY the correct indices, so a total marker failure changes nothing and
# no check on the real file could ever see it.  Only a synthetic document
# proves the lookup ran at all.
check("the marker is found at its own index",
      call("find_line", ["a", "## 18 Appendix A", "b"], "## 18 Appendix A",
           4086) == 1)
check("a missing marker falls back SILENTLY to the caller's default",
      call("find_line", ["a", "b"], "## 18 Appendix A", 4086) == 4086)
check("...and a single leading space is enough to miss it",
      call("find_line", ["  ## 18 Appendix A"], "## 18 Appendix A", 4086)
      == 4086)

print("\nTEST 13: a missing binary is recorded as -1, NEVER as 0")
# 0 means "scanned and found nothing"; -1 means "never scanned".  Conflating
# them is what turned a stale pinned BIN_DIR into an index that reported 4,458
# documented commands as absent from the install -- with provenance still
# reading "binary+appnote" and the exit code still 0.  Same contract
# host_test.py TEST 11 pins for running_pids.
#
# extract_binary DEGRADES here rather than raising, and that is deliberate and
# load-bearing: TEST 14 drives the whole app-note parser through build() on a
# machine with no install, so an exception at this level would take the
# parser's only offline test with it.  The refusal lives one layer up -- in
# build()'s provenance and in main()'s write guard (TEST 14, TEST 18).
b = call("extract_binary", os.path.join(tempfile.gettempdir(), "no_such_cadence"))
check("a missing directory returns the full shape, no exception",
      isinstance(b, dict) and sorted(b) == ["cisOnly", "names", "perModule",
                                            "swig"], f"got {b!r}")
if isinstance(b, dict):
    check("...every module reads idents=-1, not 0",
          all(v["idents"] == -1 for v in b["perModule"].values()),
          str({k: v["idents"] for k, v in b["perModule"].items()}))
    check("...and the name set is EMPTY rather than absent",
          b["names"] == set(), f"got {len(b['names'])} names")
    check("...with the CIS-only module still flagged cis=True",
          b["perModule"].get("orddlinkx64.dll", {}).get("cis") is True,
          str(b["perModule"].get("orddlinkx64.dll")))
# NO install at all is a state the probe can legitimately return, so it has to
# reach the same place as a wrong directory rather than an os.path.join crash.
b0 = call("extract_binary", None)
check("bin_dir=None -- no install found anywhere -- degrades identically",
      isinstance(b0, dict) and b0["names"] == set()
      and all(v["idents"] == -1 for v in b0["perModule"].values()),
      f"got {b0!r}")
# The NUL scan on hand-built bytes.  Linker literal POOLING is its documented
# single failure mode and the reason SWIG_WRAPPER exists as a second witness:
# a pooled run reads as one long identifier and the real name never appears.
tmp = tempfile.mkdtemp(prefix="indexer_test_bin_")
try:
    blob = (b"ab\x00PlaceWire\x00xxDboLib_Foo\x00"
            b"in method 'DboLib_Wrapped'\x00Trailing")
    for mod in list(const("MODULES")) + list(const("CIS_MODULES")):
        with open(os.path.join(tmp, mod), "wb") as fh:
            fh.write(blob)
    b2 = call("extract_binary", tmp)
    names = b2["names"] if isinstance(b2, dict) else set()
    check("a NUL-terminated identifier is collected", "PlaceWire" in names)
    check("a POOLED literal is read as one name...", "xxDboLib_Foo" in names)
    check("...so the real name inside it is LOST", "DboLib_Foo" not in names)
    check("a run that hits EOF without a NUL is dropped",
          "Trailing" not in names)
    check("the SWIG wrapper is the second witness that catches pooling",
          "DboLib_Wrapped" in names,
          f"swig={sorted(b2['swig']) if isinstance(b2, dict) else b2!r}")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\nTEST 14: the appnote-parse FINGERPRINT (measured)")
# These five numbers are the whole parser in one line.  Any regression in the
# wrap handling, the class routing, the appendix boundaries or the dedupe moves
# at least one of them, and nothing else in this repo would notice.  They need
# the app note; the checks on what an index with no binary claims do not.
d = call("build", use_live=False,
         bin_dir=os.path.join(tempfile.gettempdir(), "no_such_cadence"))
if not isinstance(d, dict):
    check("build() returns an index offline", False, f"got {d!r}")
else:
    check("build() returns all 22 top-level keys", len(d) == 22,
          f"got {len(d)}: {sorted(d)}")
    if APPNOTE_PRESENT:
        for key, want in [
            ("userActions", 220), ("dbClasses", 372), ("dbMethods", 8361),
        ]:
            check(f"{key} == {want}", len(d[key]) == want, f"got {len(d[key])}")
        for key, want in [("overloadSets", 391), ("staticKnown", 532)]:
            check(f"{key} == {want!r}", d.get(key, MISSING) == want,
                  f"got {d.get(key, MISSING)!r}")
    else:
        print(f"  [SKIP] the parse fingerprint: {APPNOTE_SKIP}")
    # release and provenance are the two fields the stale pinned path got
    # WRONG while everything around them looked fine.  Neither may be inherited
    # from a constant now: with nothing read, "SPB_17.2" is a claim about an
    # install this build never opened, and "binary+appnote" is a claim about
    # evidence that does not exist.
    for key, want in [
        ("release", "unknown"),
        ("provenance", "appnote-only"), ("liveVerified", False),
        ("binaryVerified", False), ("count", 0),
    ]:
        # .get, not [] -- an older indexer has no binaryVerified at all, and
        # this suite is meant to go RED against one, never to abort on it.
        check(f"{key} == {want!r}", d.get(key, MISSING) == want,
              f"got {d.get(key, MISSING)!r}")
    bsrc = d.get("sources", {}).get("binary", {})
    check("sources.binary says it is unavailable and names every module it "
          "could not open",
          bsrc.get("available") is False
          and len(bsrc.get("modulesMissing") or []) == 6,
          f"available={bsrc.get('available', MISSING)!r} "
          f"missing={bsrc.get('modulesMissing', MISSING)!r}")
    if APPNOTE_PRESENT:
        ap_src = d["sources"]["appnote"]
        # Line numbers depend on how the PDF was converted, so they are read
        # from the document instead of being pinned.  Each heading has to be
        # there exactly once: find_line falls back to a constant without it.
        with open(APPNOTE, encoding="utf-8", errors="replace") as fh:
            doc = fh.read().splitlines()
        at = [[n for n, ln in enumerate(doc) if ln.startswith(h)]
              for h in ("## 18 Appendix A", "## 19 Appendix B",
                        "## 20 Appendix C")]
        check("the document has each appendix heading once",
              [len(hits) for hits in at] == [1, 1, 1], f"got {at!r}")
        a0, b0, c0 = [hits[0] if hits else -1 for hits in at]
        check("the three appendix spans are contiguous and in order",
              a0 < b0 < c0 < len(doc) and ap_src["lines"] == len(doc)
              and ap_src["spans"] == {"A": [a0 + 1, b0], "B": [b0 + 1, c0],
                                      "C": [c0 + 1, len(doc)]},
              f"got {ap_src!r}")
        check("Appendix C really is parsed -- 21 classes, not thrown away as a "
              "boundary marker",
              sum(1 for v in d["dbClasses"].values() if v["appendix"] == "C") == 21,
              str({a: sum(1 for v in d["dbClasses"].values()
                          if v["appendix"] == a) for a in "ABC"}))
    # THE DEFECT, pinned in the direction it was wrong.  This used to read
    # 4,458 -- the whole app note, published as "documented but absent from the
    # binaries" on a machine that had read no binary at all, which capture_api
    # then repeated back as "absent from the 17.2 binaries" about commands that
    # ARE in the install.  Absence is a claim about something you looked at.
    check("a machine with no install claims NOTHING is absent -- the question "
          "is unanswerable, not answered zero",
          d["documentedButAbsent"] == [],
          f"got {len(d['documentedButAbsent'])}")
    check("...and the note says why it is empty, so it cannot be read as "
          "'everything is present'",
          "UNANSWERABLE" in d["notes"].get("documentedButAbsent", ""),
          repr(d["notes"].get("documentedButAbsent"))[:120])

    if APPNOTE_PRESENT:
        print()
        print("  the three commands the WRAPPED fix is visible in:")
        for name, table, want in [
            ("capBatchAnnotate", "userActions", [0, 11]),
            ("DboLib_ReplaceCache", "dbMethods", [5, 6]),
            ("DboSchematic_ExpandMinimal", "dbMethods",
             [2, 3, 4, 5, 6, 7, 8, 9, 10]),
            ("DboPage_NewGraphicArcInst", "dbMethods", [2, 3, 7]),
        ]:
            got = arities(d[table][name]) if name in d[table] else "ABSENT"
            check(f"{name} arities {want}", got == want, f"got {got!r}")

        print()
        print("  the re-attribution rules, on the real document:")
        check("a Part Manager iterator is not a user action",
              "sNewPMPageIter" not in d["userActions"])
        check("...its qualified form is indexed instead",
              "COrPMPageIter_sNewPMPageIter" in d["dbMethods"])
        check("a bare flat restatement is re-attributed to its class",
              "sGetConstCharPtr" not in d["dbMethods"] and
              "DboTclHelper_sGetConstCharPtr" in d["dbMethods"])
        check("...but an upcast helper that belongs to NO class stays bare",
              d["dbMethods"].get("DboViewToDboSchematic", {}).get("class") is None,
              str(d["dbMethods"].get("DboViewToDboSchematic", {}).get("class")))
        check("the parameter scan stops at the end of ITS OWN method "
              "(UpdateCache documents 4 params, not 21)",
              max(len(o["params"])
                  for o in d["dbMethods"]["DboLib_UpdateCache"]["overloads"]) <= 4,
              str([len(o["params"])
                   for o in d["dbMethods"]["DboLib_UpdateCache"]["overloads"]]))
    bad = [k for k, v in d["dbMethods"].items()
           if v["static"] is True and not v["flatForms"]]
    check("no method is marked STATIC without a flat listing to prove it",
          not bad, str(bad[:5]))
    check("...and static is never False -- it is True or NOT STATED",
          not [k for k, v in d["dbMethods"].items() if v["static"] is False])
    enums = set(d["enumGlobals"])
    check("every enum global is a symbol and never also a command",
          enums <= set(d["symbols"]) and not (enums & set(d["dbMethods"]))
          and not (enums & set(d["userActions"])),
          f"{len(enums)} enum globals")

    print()
    print("  cross-check against a LOCAL api_index.json:")
    # The binary half of a local index needs the install that built it and
    # cannot be reproduced here.  Only the appendix-derived half is comparable
    # -- which is exactly the half this suite tests.  Both files are local
    # material, so without either one there is nothing to compare.
    if not APPNOTE_PRESENT:
        print(f"  [SKIP] the cross-check: {APPNOTE_SKIP}")
    elif not os.path.exists(GOLDEN):
        print("  [SKIP] the cross-check: api_index.json is local material and "
              "is not set up (it is built with indexer.py; see README)")
    else:
        try:
            with open(GOLDEN, encoding="utf-8") as fh:
                g = json.load(fh)
        except OSError as exc:
            g = None
            print("   ", exc)
        check("the local api_index.json is readable", g is not None)
        if g is not None:
            for key in ("userActions", "dbClasses", "dbMethods"):
                check(f"a fresh parse reproduces the local index's {key} count",
                      len(g[key]) == len(d[key]),
                      f"local {len(g[key])} vs fresh {len(d[key])}")
            for key in ("overloadSets", "staticKnown"):
                check(f"a fresh parse reproduces the local index's {key}",
                      g[key] == d[key], f"local {g[key]} vs fresh {d[key]}")

print("\nTEST 15: the write guard compares PATH COMPONENTS, not string prefixes")
# An earlier version of the guard used startswith, which treats C:\Cadence as a
# prefix of the SIBLING C:\Cadence_backup and wrongly refused to write there.
# It fails CLOSED, so the bug was a wrong refusal, never a wrong write -- and
# the fix is only visible if the ALLOW direction is tested too.
#
# NO REAL INSTALL IS EVER THE TARGET HERE.  A refusal test drives main() with
# an output path it expects to be refused; if the guard ever regressed, that
# path would be WRITTEN.  So every main()-driven refusal below points at a
# TEMPORARY folder that the guard is told is the install, through --bin-dir --
# the same argument main() already guards -- and a broken guard could only
# write into that temporary folder.  The fixed C:\Cadence guard is checked
# without main(): in the source, and through _guard_contains, which is pure.
_real_build = getattr(I, "build", None)
built: list = []
tmp = tempfile.mkdtemp(prefix="indexer_test_out_")
try:
    # build is stubbed so an ALLOWED path is detectable without reading the
    # install or writing a full index.  It returns binaryVerified=True
    # because main() now refuses to write an index with no existence evidence
    # (TEST 18) -- a stub that returned {} would trip THAT guard and the run
    # would never reach the path check this test is about.
    I.build = lambda **kw: (built.append(kw), {"binaryVerified": True})[1]

    def guard(argv):
        """Run main(argv) and report whether the guard refused."""
        err = io.StringIO()
        _stderr, sys.stderr = sys.stderr, err
        try:
            I.main(argv)
            return None
        except SystemExit:
            return err.getvalue()
        except Exception as exc:                                  # noqa: BLE001
            return f"UNEXPECTED {type(exc).__name__}: {exc}"
        finally:
            sys.stderr = _stderr

    NOWHERE = os.path.join(tempfile.gettempdir(), "no_such_cadence")
    # A temporary stand-in for an install's tools\bin, shaped like one.
    INSTALL = os.path.join(tmp, "Cadence", "SPB_17.2", "tools", "bin")
    os.makedirs(INSTALL)
    inside = os.path.join(INSTALL, "api_index.json")
    msg = guard(["--out", inside, "--bin-dir", INSTALL])
    check("writing inside the install it reads is refused",
          bool(msg) and "refusing to write inside" in msg, repr(msg)[:160])
    check("...and it did NOT build anyway", not built, str(built))
    check("...and nothing was written there", not os.path.exists(inside))

    # Case-folding is a property of Windows paths; on a case-sensitive host a
    # differently-cased path is a different path and the check does not apply.
    if os.path.normcase("A") == os.path.normcase("a"):
        msg = guard(["--out", inside.swapcase(), "--bin-dir", INSTALL])
        check("...case-folded too",
              bool(msg) and "refusing to write inside" in msg, repr(msg)[:160])
    else:
        print("  [SKIP] case-folded refusal: this host's paths are "
              "case-sensitive")

    # The fixed install root stays among main()'s guards.  Asserted on the
    # SOURCE, never by asking main() to write into a real install.
    try:
        with open(INDEXER, encoding="utf-8") as fh:
            _msrc = fh.read()
        _mbody = _msrc[_msrc.index("def main"):]
    except (OSError, ValueError):
        _mbody = ""
    check("main() still guards the fixed install root, not just --bin-dir",
          'r"C:\\Cadence"' in _mbody and "_guard_contains(guard" in _mbody,
          "the C:\\Cadence guard is gone from main()")

    # The regression the commonpath change fixed, in both its shapes.  These
    # are asserted against _guard_contains rather than driven through main(),
    # and the reason is a defect this test used to HAVE: an ALLOWED Windows
    # path reaches open(), and on a POSIX host `C:\Cadence_backup\api_index.json`
    # is not a path at all, it is a FILENAME -- so the run created untracked
    # files in the repo, reproduced on Linux. The containment rule is what
    # that change fixed and it is directly testable; making main() write a
    # file to prove a string comparison never was.
    for label, out, want in [
        ("a SIBLING directory is NOT inside the guard (startswith said it was)",
         r"C:\Cadence_backup\api_index.json", False),
        ("...nor is a file whose NAME merely starts with the guard",
         r"C:\CadenceFoo.json", False),
        ("...while a real subdirectory still is",
         r"C:\Cadence\SPB_17.2\api_index.json", True),
    ]:
        got = call("_guard_contains", r"C:\Cadence", out)
        check(label, got is want, f"got {got!r}")

    # The under-documented half of the same change.  When the output is on a
    # different drive from the guard (C:\Cadence), commonpath raises
    # ValueError; delete the try/except and the tool does not refuse wrongly,
    # it crashes before building anything.
    built.clear()
    out = os.path.join(tmp, "ok.json")
    msg = guard(["--out", out, "--bin-dir", NOWHERE])
    check("a normal output path is allowed", msg is None, repr(msg)[:160])
    check("...and cross-drive comparison never escapes as a ValueError",
          not (msg and "ValueError" in msg), repr(msg)[:160])
    check("...and the allowed run really did reach build()", bool(built),
          str(built))
finally:
    if _real_build is not None:
        I.build = _real_build
    shutil.rmtree(tmp, ignore_errors=True)

print("\nTEST 16: the KNOWN GAP stays named, so a fix is never mistaken for a "
      "no-op")
# A FIFTH wrap shape none of the four branches catches -- a balanced signature
# ending in a bare ': returns' with the type alone on the next line.  Two real
# commands fall out of the index entirely.  This check asserts the CURRENT,
# WRONG behaviour on purpose: the day someone handles shape 5 it goes red, and
# the right response
# is to update it, not to delete it.  Without it, "126 of 126 wraps handled" is
# quietly re-read as "all wraps are handled".
# Without the app note every name is "missing", which proves nothing.
if isinstance(d, dict) and APPNOTE_PRESENT:
    for name in ("CapCustomDRCElectricalAddItem", "CapCustomDRCPhysicalAddItem"):
        check(f"KNOWN GAP: {name} is still missing",
              name not in d["userActions"],
              "it is now indexed -- update this check")
elif not APPNOTE_PRESENT:
    print(f"  [SKIP] the known-gap check: {APPNOTE_SKIP}")

print("\nTEST 17: --live is not merely unused here, it is UNREACHABLE")
# live_symbols opens a socket to a running Capture.  An offline suite that can
# reach a real Capture is not offline; it is a remote control with assertions
# attached.  So this does not assume the offline path avoids it -- it replaces
# live_symbols with a recorder and requires the recording to stay empty.
_real_live = getattr(I, "live_symbols", None)
touched: list = []
try:
    I.live_symbols = lambda timeout=30.0: (touched.append(timeout),
                                           ([], "stub"))[1]
    d2 = call("build", use_live=False,
              bin_dir=os.path.join(tempfile.gettempdir(), "no_such_cadence"))
    check("build(use_live=False) never calls live_symbols", not touched,
          str(touched))
    check("...and still reports liveVerified false with a live count of 0",
          isinstance(d2, dict) and d2["liveVerified"] is False
          and d2["sources"]["live"]["count"] == 0,
          str(d2.get("sources", {}).get("live") if isinstance(d2, dict) else d2))
finally:
    if _real_live is not None:
        I.live_symbols = _real_live

print("\nTEST 18: WHICH INSTALL -- the probe refuses to guess")
# WHAT WAS MEASURED.  A machine with BOTH installs, each holding
# all six modules indexer.py reads:
#
#     C:\Cadence\Cadence_SPB_17.2-2016\tools\bin
#     C:\Cadence\Cadence_SPB_17.4-2019\tools\bin
#
# while indexer.py pinned C:\Cadence\SPB_17.2\tools\bin, which is not there.
# THE INSTALL DIRECTORY IS NAMED BY THE INSTALLER, NOT BY THE RELEASE.  Same
# finding mock/libdir_test.py pins for ::ccbp::_pickLib on the Tcl side, and
# the same reason for splitting the CHOICE out of the I/O: the bug needs a
# two-install machine to reproduce, and a bug that needs particular hardware
# is a bug that comes back.  Everything below is the PURE half, so it holds on
# any machine.
#
# find_bin_dirs() is NOT called here on purpose -- it globs the real
# filesystem, so its answer is whatever this machine happens to have, and an
# assertion about that is an assertion about the hardware.
B22 = r"C:\Cadence\Cadence_SPB_17.2-2016\tools\bin"
B42 = r"C:\Cadence\Cadence_SPB_17.4-2019\tools\bin"
B42_OLD = r"C:\Cadence\Cadence_SPB_17.4-2019_old\tools\bin"
B10 = r"C:\Cadence\Cadence_SPB_17.10-2024\tools\bin"
PINNED = r"C:\Cadence\SPB_17.2\tools\bin"          # the shape that did not exist


def pick(cands, want=""):
    got = call("pick_bin_dir", list(cands), want)
    return got if isinstance(got, tuple) and len(got) == 3 else (got, got, got)


print("  the release token comes out of the INSTALL DIRECTORY name:")
for path, want in [
    (B22, "SPB_17.2"), (B42, "SPB_17.4"), (B10, "SPB_17.10"),
    (PINNED, "SPB_17.2"),
    (r"C:\Cadence\NoVersionHere\tools\bin", "unknown"),
    (None, "unknown"), ("", "unknown"),
]:
    got = call("release_tag", path)
    check(f"release_tag({path!r}) == {want!r}", got == want, f"got {got!r}")

print()
print("  THE MEASURED CASE -- both installs present, nothing says which:")
d18, why18, kind18 = pick([B42, B22])
check("two installs and no --release -> REFUSE", d18 is None and kind18 == "ambiguous",
      f"got {d18!r} kind={kind18!r}")
check("...it does NOT quietly take the newest", d18 != B42, f"got {d18!r}")
check("...and the refusal names both releases and the flag that resolves it",
      isinstance(why18, str) and "17.2" in why18 and "17.4" in why18
      and "--release" in why18, repr(why18)[:200])
check("candidate order does not decide the answer",
      pick([B22, B42])[0] is None, f"got {pick([B22, B42])[0]!r}")

print()
print("  naming the release resolves it, and a release we cannot match aborts:")
check("--release 17.2 -> the 17.2 tree", pick([B42, B22], "17.2")[:1] == (B22,),
      f"got {pick([B42, B22], '17.2')!r}")
check("--release 17.4 -> the 17.4 tree", pick([B42, B22], "17.4")[:1] == (B42,),
      f"got {pick([B42, B22], '17.4')!r}")
# Substituting a neighbouring release is the error this exists to remove --
# ::ccbp::_pickLib refuses the same way, for the same reason.
_d, _w, _k = pick([B42, B22], "17.5")
check("--release 17.5 with only 17.4/17.2 present -> ABORT, never a substitute",
      _d is None and _k == "unmatched", f"got {_d!r} kind={_k!r}")
check("...and it says what it DID find", "17.2" in str(_w) and "17.4" in str(_w),
      repr(_w)[:160])
_d, _w, _k = pick([], "")
check("no candidates at all -> kind 'none', which is the only overridable one",
      _d is None and _k == "none", f"got {_d!r} kind={_k!r}")

print()
print("  the _old copies an upgrade leaves behind are skipped:")
check("an _old tree is never returned", pick([B42_OLD, B22])[0] == B22,
      f"got {pick([B42_OLD, B22])!r}")
check("...even when it is the only tree of the wanted release",
      pick([B42_OLD], "17.4")[0] is None, f"got {pick([B42_OLD], '17.4')!r}")
check("...and a name that merely CONTAINS _old is not skipped",
      call("_is_old_tree", r"C:\Cadence\Cadence_SPB_17.4-2019_older\tools\bin")
      is False)

print()
print("  the release token is a VERSION, not a string:")
# "17.10" sorts BELOW "17.2" alphabetically. libdir_test.py TEST 6 pins the
# same pair for _pickLib, which resolves it with `package vcompare`; here the
# ordering never arises, because two candidates are refused rather than ranked
# -- but the token still has to survive two digits after the dot.
check("--release 17.10 picks the 17.10 tree, not 17.2",
      pick([B22, B10], "17.10")[0] == B10, f"got {pick([B22, B10], '17.10')!r}")
check("--release 17.2 still picks 17.2 when 17.10 is also installed",
      pick([B22, B10], "17.2")[0] == B22, f"got {pick([B22, B10], '17.2')!r}")
check("...and with neither named it refuses rather than ranking them",
      pick([B22, B10])[0] is None, f"got {pick([B22, B10])!r}")

print()
print("  --bin-dir overrides the probe and is honoured EXACTLY as given:")
# Including when it does not exist. Overriding is the whole point of the flag,
# and a directory that turns out to be empty is caught by binaryVerified, not
# second-guessed here. This branch does no filesystem work, so it is safe to
# call offline -- resolve_bin_dir(None, ...) would glob the real machine.
NOWHERE = os.path.join(tempfile.gettempdir(), "no_such_cadence")
r18 = call("resolve_bin_dir", NOWHERE, "")
check("an explicit --bin-dir is returned verbatim, absent or not",
      isinstance(r18, tuple) and r18[0] == NOWHERE and r18[2] == "explicit",
      f"got {r18!r}")
check("...and the index records HOW the directory was chosen",
      isinstance(r18, tuple) and "--bin-dir" in str(r18[1]), repr(r18)[:160])

print()
print("  the pure half really is pure (no I/O smuggled in):")
# Same guard libdir_test.py TEST 8 keeps over ::ccbp::_pickLib.
try:
    with open(INDEXER, encoding="utf-8") as fh:
        _src = fh.read()
    _body = _src[_src.index("def pick_bin_dir"):_src.index("def find_bin_dirs")]
    # The DOCSTRING is cut out first: it says in prose that this function does
    # no glob and no filesystem, and a scan that read that sentence as evidence
    # of a glob would be testing the comment instead of the code.
    _q = _body.find('"""')
    if _q != -1:
        _body = _body[:_q] + _body[_body.index('"""', _q + 3) + 3:]
except (OSError, ValueError):
    _body = None
check("pick_bin_dir is present and separable from find_bin_dirs",
      _body is not None)
for forbidden in ("glob", "os.path.exists", "os.path.isfile", "os.environ",
                  "open("):
    check(f"pick_bin_dir body contains no {forbidden!r}",
          _body is not None and forbidden not in _body)

print()
print("  and main() REFUSES to write an index with no existence evidence:")
# The teeth. build() marking the index appnote-only is what keeps it honest;
# refusing before the open() is what keeps a bad run from replacing a good
# api_index.json.  Both halves matter, and only this one has a file in it.
_tmp18 = tempfile.mkdtemp(prefix="indexer_test_refuse_")
try:
    _out18 = os.path.join(_tmp18, "should_not_appear.json")
    _err = io.StringIO()
    _stderr, sys.stderr = sys.stderr, _err
    try:
        rc = call("main", ["--out", _out18, "--bin-dir", NOWHERE])
        msg = f"returned {rc!r} without refusing"
    except SystemExit:
        msg = _err.getvalue()
    finally:
        sys.stderr = _stderr
    check("a --bin-dir that yields nothing is refused, loudly",
          "nothing was read out of" in msg, repr(msg)[:200])
    check("...naming the modules it could not open",
          "orDb_Dll_Tcl64.dll" in msg, repr(msg)[:200])
    check("...and the output file is NOT created", not os.path.exists(_out18))
    check("...while --allow-no-binary is offered as the deliberate way through",
          "--allow-no-binary" in msg, repr(msg)[:200])

    # The override has to actually work, or it is not an override.
    _err = io.StringIO()
    _stderr, sys.stderr = sys.stderr, _err
    try:
        rc = call("main", ["--out", _out18, "--bin-dir", NOWHERE,
                           "--allow-no-binary"])
    except SystemExit:
        rc = f"REFUSED: {_err.getvalue()}"
    finally:
        sys.stderr = _stderr
    check("--allow-no-binary writes the index anyway", rc == 0, repr(rc)[:200])
    if os.path.exists(_out18):
        with open(_out18, encoding="utf-8") as fh:
            w = json.load(fh)
        check("...and what it wrote is tagged appnote-only, never binary+appnote",
              w.get("provenance") == "appnote-only"
              and w.get("binaryVerified") is False
              and w.get("release") == "unknown",
              f"provenance={w.get('provenance', MISSING)!r} "
              f"binaryVerified={w.get('binaryVerified', MISSING)!r} "
              f"release={w.get('release', MISSING)!r}")
        check("...with an empty symbol table and nothing claimed absent",
              w.get("count") == 0 and w.get("documentedButAbsent") == [],
              f"count={w.get('count', MISSING)!r} "
              f"absent={len(w.get('documentedButAbsent') or [])}")
    else:
        check("...and what it wrote is tagged appnote-only", False,
              "no file was written")
finally:
    shutil.rmtree(_tmp18, ignore_errors=True)

print("\nTEST 19: the write guard uses WINDOWS semantics for a Windows guard")
# os.path is whatever the HOST runs.  On a POSIX host it reads "C:\Cadence" as
# an ordinary filename with no separators, so every containment test answers
# False, the refusals in main() never fire, and the ALLOWED path reaches
# open().  Measured on Linux: three of TEST 15's
# assertions failed and three untracked files appeared in the repo.
#
# So these cases must hold IDENTICALLY on Windows and on Linux.  Running this
# file on Windows alone cannot show that -- the discriminator below is what
# does, by demonstrating that the host-flavoured form gets it wrong.
for guard, target, want in [
    (r"C:\Cadence", r"C:\Cadence\SPB_17.2\api_index.json", True),
    (r"C:\Cadence", r"c:\cadence\spb_17.2\a.json", True),        # case-folded
    (r"C:\Cadence", r"C:\Cadence", True),                        # the dir itself
    (r"C:\Cadence", r"C:\Cadence_backup\api_index.json", False),  # sibling
    (r"C:\Cadence", r"C:\CadenceFoo.json", False),               # name prefix
    (r"C:\Cadence", r"D:\work\api_index.json", False),           # other drive
    (r"C:\Cadence", "/tmp/api_index.json", False),               # other flavour
]:
    got = call("_guard_contains", guard, target)
    check(f"_guard_contains({guard!r}, {target!r}) is {want}", got is want,
          f"got {got!r}")

# THE DISCRIMINATOR.  posixpath stands in for what os.path IS on a Linux host.
# If this ever reports True, the bug being guarded against has gone away on its
# own and the ntpath dispatch is no longer load-bearing -- but it does not.
_g = posixpath.normcase(posixpath.abspath(r"C:\Cadence"))
_t = posixpath.normcase(posixpath.abspath(r"C:\Cadence\SPB_17.2\api_index.json"))
try:
    _naive = posixpath.commonpath([_t, _g]) == _g
except ValueError:
    _naive = False
check("...and a HOST-flavoured commonpath would have missed it on POSIX",
      _naive is False,
      f"posix-flavoured said {_naive!r}; the ntpath dispatch may be redundant now")

print("\nTEST 20: a PARTIAL Cadence tree is not 'verified'")
# bool(binary) was the old test, and one readable module satisfied it.  A
# directory holding only Capture.exe therefore published provenance
# "binary+appnote" while orDb_Dll_Tcl64.dll -- every Dbo* binding -- went
# unread, and every one of those commands landed on documentedButAbsent.  That
# is the half-empty authoritative index the flag exists to prevent, reached
# through the flag itself.
_blob = b"ab\x00PlaceWire\x00DboLib_Foo\x00in method 'DboLib_Wrapped'\x00"


def _build_with(mods):
    """build() against a tmp dir holding exactly `mods`."""
    d = tempfile.mkdtemp(prefix="indexer_test_partial_")
    try:
        for m in mods:
            with open(os.path.join(d, m), "wb") as fh:
                fh.write(_blob)
        return call("build", use_live=False, bin_dir=d)
    finally:
        shutil.rmtree(d, ignore_errors=True)


_ALL = list(const("MODULES")) + list(const("CIS_MODULES"))
for label, mods, want_ok in [
    ("only Capture.exe is NOT verified", ["Capture.exe"], False),
    ("...nor is a tree missing just the Dbo binding module",
     [m for m in _ALL if m != "orDb_Dll_Tcl64.dll"], False),
    ("...while every module present IS verified", _ALL, True),
]:
    d = _build_with(mods)
    got = d.get("binaryVerified") if isinstance(d, dict) else d
    check(label, got is want_ok, f"got {got!r}")
    if isinstance(d, dict) and not want_ok:
        # The consequence, not just the flag: an unverified index must not
        # claim the commands it could not look for are absent.
        check("...and it claims NOTHING is absent, rather than everything",
              d["documentedButAbsent"] == [],
              f"{len(d['documentedButAbsent'])} names called absent")
        check("...and says so in provenance",
              d["provenance"] == "appnote-only", f"got {d['provenance']!r}")

print("\nTEST 21: an index built without the app note does not claim it")
# The app note is local material and does not ship, so building without it is
# the default for a new user.  "binary+appnote" then says something nobody did.
# APPNOTE is replaced for the two builds below: once by a path that does not
# exist, once by a few synthetic lines in the app note's own layout.
_real_appnote = const("APPNOTE")
_tmp21 = tempfile.mkdtemp(prefix="indexer_test_appnote_")
try:
    I.APPNOTE = os.path.join(_tmp21, "absent.md")
    d = _build_with(_ALL)
    got = d.get("provenance") if isinstance(d, dict) else d
    check("binaries read, no app note -> provenance is binary-only",
          got == "binary-only", f"got {got!r}")
    check("...and it is still verified against the binaries",
          isinstance(d, dict) and d.get("binaryVerified") is True)
    check("...and the note beside it does not speak of a cross-check",
          isinstance(d, dict)
          and "cross-checked against" not in d["notes"]["provenance"],
          d["notes"]["provenance"][:200] if isinstance(d, dict) else repr(d))

    I.APPNOTE = os.path.join(_tmp21, "synthetic.md")
    with open(I.APPNOTE, "w", encoding="utf-8") as fh:
        fh.write("## 18 Appendix A\nPlaceWire(x1, y1, x2, y2)\n"
                 "Parameters:\nx1: double\n"
                 "## 19 Appendix B\n## 20 Appendix C\n")
    d = _build_with(_ALL)
    got = d.get("provenance") if isinstance(d, dict) else d
    check("binaries and app note both read -> provenance stays binary+appnote",
          got == "binary+appnote", f"got {got!r}")
    d = _build_with(["Capture.exe"])
    got = d.get("provenance") if isinstance(d, dict) else d
    check("a partial tree with the app note stays appnote-only",
          got == "appnote-only", f"got {got!r}")
    # Some bytes WERE read here, so neither note may say that none were.
    _n = d["notes"] if isinstance(d, dict) else {}
    _said = f"only 1 of {len(_ALL)} Capture modules were read"
    check("...and the note says how many modules were read, not that none was",
          _said in _n.get("provenance", "") and "APPNOTE-ONLY" in _n["provenance"]
          and "NOT ONE BYTE" not in _n["provenance"],
          _n.get("provenance", repr(d))[:240])
    check("...and so does the note on documentedButAbsent",
          _said in _n.get("documentedButAbsent", "")
          and "no binary was read" not in _n["documentedButAbsent"],
          _n.get("documentedButAbsent", repr(d))[:240])
    d = _build_with([])
    _n = d["notes"] if isinstance(d, dict) else {}
    check("with no module at all both notes say that none was read",
          all("no Capture module was read" in _n.get(k, "")
              for k in ("provenance", "documentedButAbsent")),
          str(_n.get("provenance", d))[:240])

    # main() on the same trees: the refusal, and what --stats prints.
    for what, mods, lead, derived in (
            ("one module", ["Capture.exe"], "were not all read --", False),
            ("no module", [], "nothing was read out of", False),
            ("every module", _ALL, None, True)):
        _bins = tempfile.mkdtemp(prefix="bin_", dir=_tmp21)
        for _m in mods:
            with open(os.path.join(_bins, _m), "wb") as fh:
                fh.write(_blob)
        _args = ["--out", os.path.join(_tmp21, "o.json"), "--bin-dir", _bins]
        if lead:
            _err = io.StringIO()
            _stderr, sys.stderr = sys.stderr, _err
            try:
                call("main", _args)
            except SystemExit:
                pass
            finally:
                sys.stderr = _stderr
            check(f"{what} readable: refused, and the reason is the right one",
                  lead in _err.getvalue(), _err.getvalue()[-400:])
        _out = io.StringIO()
        _stdout, sys.stdout = sys.stdout, _out
        try:
            rc = call("main", _args + ["--allow-no-binary", "--stats"])
        except SystemExit as exc:
            rc = f"SystemExit {exc.code}"
        finally:
            sys.stdout = _stdout
        check(f"{what} readable: --stats {'says' if derived else 'does not say'} "
              "that existence is binary-derived",
              rc == 0 and "NOT verified against a running Capture" in _out.getvalue()
              and ("binary-derived" in _out.getvalue()) == derived,
              repr(rc) + " " + _out.getvalue()[-300:])
finally:
    I.APPNOTE = _real_appnote
    shutil.rmtree(_tmp21, ignore_errors=True)

print("\nTEST 22: the provenance note names the sources that were really used")
# `live` replaces the binaries as the source of `symbols`, and an index can be
# built from no source at all.  live_symbols is a stub here: nothing connects.
_tmp22 = tempfile.mkdtemp(prefix="indexer_test_prov_")
_real_live = getattr(I, "live_symbols", None)
_nobin = os.path.join(_tmp22, "no_such_cadence")


def _note22(use_live, bin_dir):
    d = call("build", use_live=use_live, bin_dir=bin_dir)
    if not isinstance(d, dict):
        return repr(d), repr(d), []
    return d["provenance"], d["notes"]["provenance"], d["symbols"]


try:
    _bins = os.path.join(_tmp22, "bin")
    os.makedirs(_bins)
    for _m in _ALL:
        with open(os.path.join(_bins, _m), "wb") as fh:
            fh.write(_blob)
    _note = os.path.join(_tmp22, "synthetic.md")
    with open(_note, "w", encoding="utf-8") as fh:
        fh.write("## 18 Appendix A\nPlaceWire(x1, y1, x2, y2)\n"
                 "Parameters:\nx1: double\n"
                 "## 19 Appendix B\n## 20 Appendix C\n")
    # DboLib_Foo is only in the binaries, LiveOnlyCommand only in the running
    # Capture, so the symbol table shows which of the two was used.
    I.live_symbols = lambda timeout=30.0: (["PlaceWire", "LiveOnlyCommand"], None)
    for what, note, bins in (
            ("live with the app note", _note, _bins),
            ("live without the app note",
             os.path.join(_tmp22, "absent.md"), _bins),
            ("live with no binaries and no app note",
             os.path.join(_tmp22, "absent.md"), _nobin)):
        I.APPNOTE = note
        prov, text, syms = _note22(True, bins)
        check(f"{what} -> provenance is live", prov == "live", f"got {prov!r}")
        check("...and `symbols` is exactly the command list of that Capture",
              syms == ["LiveOnlyCommand", "PlaceWire"], repr(syms)[:200])
        check("...and the note says `symbols` came from the running Capture",
              "command list of the Capture that was running" in text
              and "Existence comes from" not in text
              and "APPNOTE-ONLY" not in text, text[:240])
        check("...and it follows whether the app note was read",
              ("come from the app note" in text) == (note == _note)
              and ("No app note was read" in text) == (note != _note),
              text[:240])

    I.APPNOTE = os.path.join(_tmp22, "absent.md")
    prov, text, _ = _note22(False, _nobin)
    check("no binaries and no app note -> the tag is still appnote-only",
          prov == "appnote-only", f"got {prov!r}")
    check("...and the note does not say the app note was used",
          "no app note was read" in text and "NO SOURCE AT ALL" in text
          and "APPNOTE-ONLY" not in text, text[:240])
    I.APPNOTE = _note
    prov, text, _ = _note22(False, _nobin)
    check("no binaries but an app note -> the note says APPNOTE-ONLY",
          prov == "appnote-only" and "APPNOTE-ONLY" in text, text[:240])

    # main()'s message about the missing app note prints the tag it wrote.
    I.APPNOTE = os.path.join(_tmp22, "absent.md")
    for what, argv, want in (
            ("--allow-no-binary", ["--bin-dir", _nobin, "--allow-no-binary"],
             "appnote-only"),
            ("--live", ["--bin-dir", _bins, "--live"], "live"),
            ("binaries only", ["--bin-dir", _bins], "binary-only")):
        _err = io.StringIO()
        _stderr, sys.stderr = sys.stderr, _err
        try:
            rc = call("main", ["--out", os.path.join(_tmp22, "o.json")] + argv)
        except SystemExit as exc:
            rc = f"SystemExit {exc.code}"
        finally:
            sys.stderr = _stderr
        check(f"without the app note, {what}: stderr names provenance {want}",
              rc == 0 and f"its provenance is {want}." in _err.getvalue(),
              repr(rc) + " " + _err.getvalue()[:300])
finally:
    I.APPNOTE = _real_appnote
    if _real_live is not None:
        I.live_symbols = _real_live
    shutil.rmtree(_tmp22, ignore_errors=True)

print()
if fails:
    print(f"{len(fails)} FAILED: {fails}")
    sys.exit(1)
print("all offline checks passed")
