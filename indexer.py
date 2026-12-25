#!/usr/bin/env python3
"""indexer.py - build api_index.json for capbridge.

Three independent sources, in descending authority:

  1. LIVE      `info commands` inside the running Capture (ground truth for
               THIS build, but needs a healthy bridge).
  2. BINARY    NUL-terminated identifier literals in the Capture modules that
               actually implement the Tcl layer.  SWIG writes every command
               name it registers into the binary as a C string, so this is real
               data from the exact install on disk.  It is a SUPERSET: it also
               catches SWIG enum globals (DboBaseObject_WIRE_SCALAR is a Tcl
               *variable*, not a command) and C++ method names that were never
               bound.  Treat counts from this source as upper bounds.
  3. APPNOTE   Appendix A (user-action commands), Appendix B (Dbo* classes) and
               Appendix C (CIS classes -- Part Manager, BOM, variants, refdes)
               of the Cadence "OrCAD Capture TCL/Tk Extensions" app note.  This
               is the only source that carries ARGUMENT NAMES and RETURN TYPES,
               but it is 16.3-era so it can list things this build dropped.

All three appendices use the SAME "START class X(Base):" / "END class X" block
grammar, so one parser covers them.  Declarations that the PDF-to-Markdown
conversion broke across several lines are reassembled first -- see match_signature
and the WRAPPED DECLARATIONS block; parsing them line-at-a-time silently lost 130
signatures, biased toward the widest overload of each command.  Appendix A is not purely a flat command
list -- it ends with eight class blocks (InstWithOcc, COrFindFilterDlg,
COrCapPMIter and the six COrPM*Iter Part Manager iterators) whose
methods are NOT user actions, so those blocks are routed to the class parser and
skipped by the user-action parser.

Strictly read-only over every source: binaries are opened "rb", the app note is
decoded from a copy, and the only file written is the output JSON.

WHICH install supplies source 2 is PROBED, never assumed -- the install
directory is named by the installer, not by the release, and pinning a name
produced an index that was empty, exit-0 and still tagged "binary+appnote".
See the WHICH INSTALL block below; it is the reason --release exists.

    python indexer.py --stats                 # binary + appnote, no bridge
    python indexer.py --release 17.2 --stats  # when more than one is installed
    python indexer.py --live --stats          # add live reconciliation
    python indexer.py --out other_index.json
"""

from __future__ import annotations

import argparse
import json
import ntpath
import os
import re
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import capture_host  # noqa: E402

DEFAULT_OUT = os.path.join(HERE, "api_index.json")
APPNOTE = os.path.join(HERE, "docs", "OrCAD_Capture_TclTk_Script.md")

# There is no BIN_DIR constant and there must not be one -- see WHICH INSTALL
# below.  `release` in the published index is derived from the directory that
# was actually read, by release_tag().

# Modules that were confirmed loaded in a live Capture process
# via Get-Process -Module.  orDb_Dll_Tcl64.dll is the SWIG binding layer and
# carries essentially the whole Dbo* surface; Capture.exe carries the
# user-action commands (PlaceWire, SelectObject, ...).
MODULES = [
    "orDb_Dll_Tcl64.dll",
    "Capture.exe",
    "orTclAutomation64.dll",
    "orCommonTcl64.dll",
    "orTCLShellDll64.dll",
]

# The CIS half of the product lives in a module that was NOT in that live
# module list, and its absence is why 138 Appendix C commands would otherwise be
# reported as "documented but absent from the 17.2 binaries" -- CPMgtCfg_AddDb,
# CISAddSearchQuery, LinkPartNumber, SetCISRowColor and the rest of Part Manager
# / BOM / part-number linking.  Located by searching all 1,097 binaries under
# tools\bin for those literals; orddlinkx64.dll is the only file that carries
# them.  PROVENANCE CAVEAT, and it is a real one: this module was found on disk,
# not observed loaded, and CIS is edition- and licence-gated (17.2 ships plain
# OrCAD Capture as well as Capture CIS).  A name reachable only through this
# module is listed in cisOnlySymbols so a caller can say "present in the install,
# but only if this session is CIS with a checked-out licence".
CIS_MODULES = [
    "orddlinkx64.dll",
]


# ---------------------------------------------------------------------------
# WHICH INSTALL
# ---------------------------------------------------------------------------
# This file used to pin
#
#     RELEASE = "SPB_17.2"
#     BIN_DIR = r"C:\Cadence\SPB_17.2\tools\bin"
#
# and that directory does not exist.  THE INSTALL DIRECTORY IS NAMED BY THE
# INSTALLER, NOT BY THE RELEASE: a 17.2 tree lands in Cadence_SPB_17.2-2016.
# Measured 2026-09-04 on a machine that carries both, each
# holding all six modules this file reads:
#
#     C:\Cadence\Cadence_SPB_17.2-2016\tools\bin
#     C:\Cadence\Cadence_SPB_17.4-2019\tools\bin
#
# WHY THE PIN WAS WORSE THAN A CRASH.  Every module simply failed to open, so
# extract_binary recorded idents=-1 for all six, `symbols` came out EMPTY,
# `count` was 0 and `documentedButAbsent` swelled to 4,458 -- while
# `provenance` still read "binary+appnote" and the process exited 0.
# capture_api then answered "absent from the 17.2 binaries" about commands that
# are in the install.  The only signal anywhere was the -1 sentinel buried in
# sources.binary.modules.  An index that is authoritative and silently wrong is
# this project's worst failure mode, and a stale path is the cheapest possible
# way to reach it.
#
# THE SHAPE IS BORROWED, NOT INVENTED.  ::ccbp::libDir / ::ccbp::_pickLib in
# capbridge_caparray.tcl answer this for the library tree, find_installs() /
# pick_install() in capture_host.py answer it for the launcher, and
# mock/libdir_test.py pins the rules.  The same four hold here:
#
#   * PROBE for the directory, never assume its name;
#   * a wanted release is a REQUIREMENT -- a release we know and cannot match
#     ABORTS rather than substituting a neighbour;
#   * more than one candidate and nothing saying which -> REFUSE.  Picking
#     "newest" between a 17.2 and a 17.4 tree is how you publish an index
#     labelled 17.2 that was built from 17.4 binaries, and nothing downstream
#     could tell.  This is the one place the rules differ from _pickLib, which
#     does fall back to newest-by-version: _pickLib runs INSIDE a session that
#     knows its own release and only guesses when cds_root failed, whereas
#     nothing here knows which install the caller meant.  --release names one.
#   * the _old copies an upgrade leaves behind are skipped.
#
# capture_host is imported rather than reimplemented: the launcher and the
# indexer must agree about which installs exist and what release each carries,
# and a second copy of that glob and that regex is how they stop agreeing.

# A tools\bin only counts as a candidate if it carries the modules this file
# actually reads.  Capture.exe alone is not enough: it holds the user-action
# commands, but orDb_Dll_Tcl64.dll is the SWIG binding layer carrying
# essentially the whole Dbo* surface, so a tree with one and not the other
# would index to a half-empty result that still looked like a success.
REQUIRED_MODULES = ("Capture.exe", "orDb_Dll_Tcl64.dll")


def release_tag(bin_dir: str | None) -> str:
    """"SPB_17.2" out of an install's tools\\bin, or "unknown".

    "unknown" rather than a plausible-looking default: mcp_server.py already
    uses that exact token for an index it could not read, and a release field
    that guesses is the field that made the pinned path invisible.
    """
    rel = capture_host.release_of(bin_dir or "")
    return f"SPB_{rel}" if rel else "unknown"


def _is_old_tree(path: str) -> bool:
    """True for the *_old copies a Cadence upgrade leaves behind.

    Component-wise, not a substring test: "Cadence_SPB_17.4-2019_old" is one
    and "Cadence_SPB_17.4-2019_older_backup" would not be caught by a naive
    endswith on the whole path.
    """
    norm = os.path.normpath(path).replace("/", "\\")
    return any(p.lower().endswith("_old") for p in norm.split("\\"))


def pick_bin_dir(candidates: list, want_release: str = "") -> tuple:
    """Choose one tools\\bin. Returns (dir_or_None, why, kind).

    PURE -- no filesystem, no glob, no environment.  Deliberately: the
    two-install case that makes any of this necessary needs particular
    hardware to reproduce, and a bug that needs particular hardware is a bug
    that comes back.  Splitting the CHOICE out from the I/O is what lets
    mock/indexer_test.py pin the measured pair offline, on any machine, the
    same way mock/libdir_test.py does for ::ccbp::_pickLib.

    `why` is returned on SUCCESS too -- "which install did you index, and why
    that one" is the first thing anyone auditing a published index needs, and
    reconstructing it afterwards is guesswork.  It is the twin of
    ::ccbp::LIBWHY.

    `kind` is returned because the two refusals are not the same refusal:
      * "none"      -- nothing here.  A caller may knowingly override this and
                       build an appnote-only index.
      * "ambiguous" -- too many here.  Never overridable by "carry on anyway";
                       it is resolved by NAMING one.
      * "unmatched" -- a release was demanded and no install carries it.
                       Substituting a neighbour is the error this refuses.
    """
    usable = sorted(d for d in candidates if not _is_old_tree(d))
    if not usable:
        skipped = len(candidates) - len(usable)
        extra = f" ({skipped} _old tree(s) skipped)" if skipped else ""
        return None, (f"no Cadence install carrying "
                      f"{' and '.join(REQUIRED_MODULES)} was found{extra}"), "none"

    if want_release:
        matched = [d for d in usable
                   if capture_host.release_of(d) == want_release]
        if not matched:
            have = ", ".join(sorted(capture_host.release_of(d) or "?"
                                    for d in usable))
            return None, (f"no install matches release {want_release} "
                          f"(have: {have}); refusing to substitute another "
                          f"release"), "unmatched"
        usable = matched

    if len(usable) > 1:
        where = "\n  ".join(f"{capture_host.release_of(d) or '?':>6}  {d}"
                            for d in usable)
        return None, (f"{len(usable)} Capture installs are present and nothing "
                      f"says which one this index would be OF:\n  {where}\n"
                      f"Name one with --release (e.g. --release 17.2), or point "
                      f"--bin-dir straight at its tools\\bin."), "ambiguous"

    only = usable[0]
    rel = capture_host.release_of(only) or "unknown"
    why = (f"probed, matched release {want_release}" if want_release
           else f"probed, the only install present (release {rel})")
    return only, why, "ok"


def find_bin_dirs() -> list:
    """Every install's tools\\bin that carries the modules this file reads.

    Built on capture_host.find_installs() rather than a second glob of its
    own, so the launcher and the indexer can never disagree about which
    installs exist; that function already honours CDS_INST_DIR and dedupes by
    install root.  The autoload shim it also reports is irrelevant here --
    indexing reads bytes off disk and needs no bridge -- but REQUIRED_MODULES
    is not.
    """
    out = []
    for inst in capture_host.find_installs():
        bin_dir = os.path.dirname(inst["exe"])
        if all(os.path.isfile(os.path.join(bin_dir, m))
               for m in REQUIRED_MODULES):
            out.append(bin_dir)
    return sorted(out)


def resolve_bin_dir(explicit: str | None = None,
                    want_release: str = "") -> tuple:
    """(dir_or_None, why, kind), probing only when nothing was named.

    An explicit --bin-dir is honoured EXACTLY as given, including when it does
    not exist: overriding the probe is the whole point of the flag, and a path
    that turns out to be empty is caught downstream by binaryVerified rather
    than second-guessed here.
    """
    if explicit:
        return explicit, f"--bin-dir, as given: {explicit}", "explicit"
    return pick_bin_dir(find_bin_dirs(), want_release)


# A Tcl command name.  Length floor of 3 kills the huge tail of 1-2 char
# fragments that are not commands.
IDENT = re.compile(rb"[A-Za-z_][A-Za-z0-9_]{2,80}")

# SWIG writes this into every wrapper it generates, so it is a second, entirely
# independent witness that a name is a REGISTERED command rather than a stray
# string.  It also survives the one failure mode of the NUL scan: the linker
# pools adjacent literals, so CPMgtCfg_GetTransferBlankProperties sits in
# orddlinkx64.dll as "MACRCPMgtCfg_GetTransferBlankProperties\0" and the NUL scan
# reads it as one long identifier.  Agreement between the two sources is 7,445 of
# 7,446, which is the strongest existence evidence available without a live
# `info commands`.
SWIG_WRAPPER = re.compile(rb"in method '([A-Za-z_][A-Za-z0-9_]*)'")

ENCODINGS = ("utf-8", "cp950", "latin-1")


def read_text(path: str) -> str:
    """Decode a text file without trusting its declared encoding."""
    with open(path, "rb") as fh:
        raw = fh.read()
    for enc in ENCODINGS:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", "replace")


# ---------------------------------------------------------------------------
# source 2: binary literals
# ---------------------------------------------------------------------------
def extract_binary(bin_dir: str | None) -> dict:
    """Pull command names out of the Capture Tcl modules.

    Requiring the NUL terminator is what makes this precise enough to be
    useful: it selects C string literals rather than arbitrary byte runs that
    happen to look like text.  SWIG's own wrapper error text is read as a
    second witness -- see SWIG_WRAPPER.

    Returns {"names", "swig", "cisOnly", "perModule"}; "names" is the union.

    DEGRADES, NEVER RAISES, and that is a contract two callers depend on: an
    unreadable module is recorded as idents=-1 ("never scanned"), never as 0
    ("scanned, found nothing"), and bin_dir=None -- no install at all -- puts
    every module in that state rather than throwing.  Distinguishing the two
    is what lets build() refuse to call the result "binary+appnote".  Same
    contract capture_host.running_pids() keeps for an empty PID list.
    """
    names: set[str] = set()
    swig: set[str] = set()
    core: set[str] = set()
    cis: set[str] = set()
    per_module: dict[str, dict] = {}
    for mod in MODULES + CIS_MODULES:
        path = os.path.join(bin_dir, mod) if bin_dir else ""
        is_cis = mod in CIS_MODULES
        if not path or not os.path.exists(path):
            per_module[mod] = {"idents": -1, "swigWrappers": -1, "cis": is_cis}
            continue
        with open(path, "rb") as fh:
            blob = fh.read()
        found = set()
        for m in IDENT.finditer(blob):
            end = m.end()
            if end < len(blob) and blob[end] == 0:
                found.add(m.group().decode("ascii"))
        wrapped = {m.group(1).decode("ascii") for m in SWIG_WRAPPER.finditer(blob)}
        per_module[mod] = {"idents": len(found), "swigWrappers": len(wrapped),
                           "cis": is_cis}
        names |= found
        swig |= wrapped
        (cis if is_cis else core).update(found | wrapped)
    return {"names": names | swig, "swig": swig, "cisOnly": cis - core,
            "perModule": per_module}


# ---------------------------------------------------------------------------
# shared appendix grammar
# ---------------------------------------------------------------------------
SIG_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\((.*)\)\s*$")
RET_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\((.*)\)\s*:\s*returns\s+(.+?)\s*$")

# A parameter line is exactly "name: type".  The old test -- any line containing
# a colon -- also swallowed the TAIL of a signature that the PDF-to-Markdown
# conversion wrapped across two lines, and then kept going into the NEXT
# method's parameters: DboLib_UpdateCache ended up documenting 21 parameters for
# a 3-argument call, and DboSchematic_sGetName listed eight arguments belonging
# to a different method.  Every one of the 275 offending lines contains a ")",
# and no genuine parameter line does, so a tail also ends the scan.
PARAM_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\s*:")

# Appendix B/C write class headers in a C++ declaration style, and 260 of the
# 372 of them carry an inheritance suffix:
#     START class DboLib(DboBaseObject):
#     START class DBProp(DbBaseProp):
# Capturing the base class is not a nicety: `info commands <Class>_*` does NOT
# follow inheritance, so answering "what can I call on a DboSchematic" requires
# walking DboView -> DboLibObject -> DboBaseObject too (as the app note
# describes for the class hierarchy).
START_CLS = re.compile(r"^START class\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(([^)]*)\))?\s*:?\s*$")
END_CLS = re.compile(r"^END class\s+([A-Za-z_][A-Za-z0-9_]*)")


# ---------------------------------------------------------------------------
# WRAPPED DECLARATIONS
# ---------------------------------------------------------------------------
# SIG_RE/RET_RE are single-line anchors, so every declaration the PDF-to-
# Markdown conversion broke across lines was silently DROPPED -- 126 of them,
# across 55 command names.  The loss is not uniform: the conversion wrapped
# whatever was WIDEST, so what went missing is systematically the fullest
# overload of each command.  capBatchAnnotate's headless 11-argument form and
# most of the New* object-creation surface at full arity were absent while their
# degenerate 0- and 2-argument forms were indexed, which is the worst possible
# shape of error for a tool whose job is to tell a caller how to call something.
#
# Four line shapes have to be absorbed, all observed in the document:
#   1. a plain argument-list wrap                        (e.g. capBatchAnnotate)
#   2. a wrap with the page-header artifact "Class : X(Base):" interleaved
#      BETWEEN the fragments                             (e.g. ReplaceCache)
#   3. a wrap with a blank line interleaved
#   4. a BALANCED signature ending in a bare ':' whose "returns T" clause landed
#      on the next line                                  (e.g. NewWireScalar)
#
# NOT LOOSENING THE PARSER IS THE WHOLE POINT.  This index's value is that it
# does not claim things exist that do not, so a false positive is worse than a
# miss.  Accumulation is therefore gated four ways, and the gate is STRICTER
# than the single-line path it supplements, never weaker:
#   * the first line must be `identifier(` with no space -- prose that merely
#     contains a call ("The routine PlaceWire(x1, y1,") cannot start one;
#   * accumulation ABORTS, rather than skipping, on any line that belongs to
#     another structure: START/END class, "Parameters:", a `name: type` param
#     line, or another signature opening.  Only blank and "Class :" lines are
#     skipped, because only those two were observed interleaved;
#   * it is bounded at MAX_CONT continuation lines (the widest real case uses 8)
#     and must reach balance exactly -- so a runaway can never swallow a chapter;
#   * every argument of the JOINED result must satisfy ARG_TOK, a real parameter
#     grammar: `name`, or `name = <literal|scoped name|ctor call>`.  Prose
#     fields ("c d e", "well-formed", a bare "42") fail it.
#
# Measured against this document: it recovers 126 of 126 wrapped declarations
# and rejects 0; run over the 4,086 lines of NARRATIVE prose that precede the
# appendices it accepts nothing at all; and ARG_TOK accepts all 5,528 signatures
# the single-line path already found, so the new gate rejects nothing the parser
# previously trusted.  That last number is why ARG_TOK admits a constructor-call
# default: `ptOffset = CPoint(0,0)` and `VariantName = CString("")` are real
# documented defaults (12 of them), and a grammar that rejected those would have
# been a grammar that disagreed with the manual.
SIG_OPEN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\(")
CLASS_TAG = re.compile(r"^Class\s*:")
SIG_COLON_END = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\((.*)\)\s*:\s*$")
RETURNS_ONLY = re.compile(r"^:?\s*returns\s+([A-Za-z_][A-Za-z0-9_]*"
                          r"(?:\s*[:<>,\w\s]*)?[\*&]?)\s*$")

_NAME = r"[A-Za-z_][A-Za-z0-9_]*"
_SCOPED = rf"{_NAME}(?:::{_NAME})*"
_LIT = rf"(?:-?\d+(?:\.\d+)?|\"[^\"]*\"|'[^']*'|{_SCOPED})"
_CTOR = rf"{_NAME}\s*\(\s*(?:{_LIT}(?:\s*,\s*{_LIT})*)?\s*\)"
ARG_TOK = re.compile(rf"^{_NAME}(?:\s*=\s*(?:{_CTOR}|{_LIT}))?$")

# The widest genuine wrap in the document spans 8 continuation lines
# (DboSchematic::ExpandMinimal).  Double it and stop.
MAX_CONT = 16


def split_args(s: str) -> list[str] | None:
    """Split an argument list on TOP-LEVEL commas only.

    `ptOffset = CPoint(0,0)` is ONE argument; a naive split on "," turns it into
    two malformed ones and the whole signature then fails validation.  Returns
    None if the parens or quotes do not balance, which is itself a rejection.
    """
    out: list[str] = []
    buf: list[str] = []
    depth = 0
    quote: str | None = None
    for ch in s:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
            buf.append(ch)
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return None
        if ch == "," and depth == 0:
            out.append("".join(buf))
            buf = []
            continue
        buf.append(ch)
    if depth != 0 or quote:
        return None
    out.append("".join(buf))
    return out


def args_ok(argstr: str) -> bool:
    """Does every field of this argument list look like a real parameter?

    This is the anti-prose gate.  An empty list is legal (`capBatchAnnotate()`).
    """
    s = argstr.strip()
    if not s:
        return True
    fields = split_args(s)
    if fields is None:
        return False
    return all(f.strip() and ARG_TOK.match(f.strip()) for f in fields)


def join_wrapped(lines: list[str], i: int, end: int) -> tuple[str, int] | None:
    """Accumulate a declaration that wraps, until its parens balance.

    Returns (joined text, index of the first line AFTER it), or None when line
    `i` does not start a wrapped declaration -- including every case where the
    accumulation would have had to cross another structure to reach balance.
    """
    s = lines[i].strip()
    if not SIG_OPEN.match(s):
        return None
    depth = s.count("(") - s.count(")")
    if depth <= 0:
        return None                      # balanced already: not our business
    parts = [s]
    j = i + 1
    steps = 0
    while j < end and steps < MAX_CONT:
        t = lines[j].strip()
        if not t or CLASS_TAG.match(t):
            # the only two interleavings the conversion actually produces
            j += 1
            steps += 1
            continue
        if (START_CLS.match(t) or END_CLS.match(t) or t.startswith("Parameters")
                or PARAM_RE.match(t) or SIG_OPEN.match(t)):
            return None                  # ran into other structure -> not a wrap
        parts.append(t)
        depth += t.count("(") - t.count(")")
        steps += 1
        j += 1
        if depth <= 0:
            break
    else:
        return None                      # hit the cap without balancing
    if depth != 0:
        return None                      # overshot: unbalanced, reject
    return " ".join(parts), j


def join_returns(lines: list[str], j: int, end: int) -> tuple[str, int] | None:
    """Absorb a ': returns T' clause that wrapped onto its own line."""
    k = j
    steps = 0
    while k < end and steps < 4:
        t = lines[k].strip()
        if not t or CLASS_TAG.match(t):
            k += 1
            steps += 1
            continue
        m = RETURNS_ONLY.match(t)
        return (m.group(1), k + 1) if m else None
    return None


def match_signature(lines: list[str], i: int, end: int):
    """The single entry point for 'is there a declaration at line i?'.

    Returns (name, args, returns, next_index) or None.  Tries, in order:
      1. the single-line forms, UNCHANGED -- so nothing the old parser accepted
         can be lost, and no new validation is imposed on it;
      2. a wrapped declaration, gated by args_ok;
      3. a balanced signature whose ': returns T' wrapped, likewise gated.
    """
    line = lines[i].strip()
    m = RET_RE.match(line) or SIG_RE.match(line)
    if m:
        args = [a.strip() for a in m.group(2).split(",") if a.strip()]
        ret = m.group(3) if m.re is RET_RE else None
        return m.group(1), args, ret, i + 1

    txt, j = None, i + 1
    got = join_wrapped(lines, i, end)
    if got:
        txt, j = got
    else:
        # shape 4: the signature itself did not wrap, only its returns clause
        mc = SIG_COLON_END.match(line)
        if mc:
            txt = line
    if txt is None:
        return None

    m = RET_RE.match(txt) or SIG_RE.match(txt)
    if not m:
        mc = SIG_COLON_END.match(txt)
        if not mc:
            return None
        rr = join_returns(lines, j, end)
        if not rr:
            return None
        txt = f"{mc.group(1)}({mc.group(2)}) : returns {rr[0]}"
        j = rr[1]
        m = RET_RE.match(txt)
        if not m:
            return None

    if not args_ok(m.group(2)):
        return None
    args = [a.strip() for a in split_args(m.group(2)) if a.strip()]
    ret = m.group(3) if m.re is RET_RE else None
    return m.group(1), args, ret, j


def norm_class(raw: str) -> str:
    """'DBProp(DbBaseProp):' -> 'DBProp'."""
    return re.split(r"[(:\s]", raw.strip(), maxsplit=1)[0]


def sig_key(over: dict) -> tuple:
    """Identity of an overload for dedupe purposes.

    Deliberately EXCLUDES the manual line number.  Every appendix prints each
    class twice -- once as a class block, once as a flat restatement, and the
    PDF-to-Markdown conversion repeats some entries again -- so keying on the
    whole dict (which is what the first version did) stored the identical
    signature two or three times and inflated the "overload set" count ~2.5x.
    The line numbers are still kept, as a list, on the surviving row.
    """
    return (tuple(over["args"]), over["returns"], tuple(over["params"]))


def add_overload(entry: dict, over: dict) -> None:
    key = sig_key(over)
    for have in entry["overloads"]:
        if sig_key(have) == key:
            if over["line"] not in have["lines"]:
                have["lines"].append(over["line"])
            return
    over = dict(over)
    over["lines"] = [over["line"]]
    entry["overloads"].append(over)


# ---------------------------------------------------------------------------
# source 3a: Appendix A - user-action commands
# ---------------------------------------------------------------------------
def parse_appendix_a(lines: list[str], start: int, end: int) -> dict[str, dict]:
    """Appendix A entries look like:

        SelectObject(x, y, boolvalue3)
        Parameters:
        x: double

    Signatures inside a START/END class block are NOT user actions -- they are
    class methods that happen to be printed in this appendix (COrCapPMIter and
    the COrPM*Iter family).  Feeding them in as user actions was what put
    sNewPMPageIter and friends on the "documented but absent" list: the real
    command is COrPMPageIter_sNewPMPageIter, which IS in the binaries.
    """
    out: dict[str, dict] = {}
    i = start
    in_class = False
    while i < end:
        line = lines[i].strip()
        if START_CLS.match(line):
            in_class = True
            i += 1
            continue
        if END_CLS.match(line):
            in_class = False
            i += 1
            continue

        sig = match_signature(lines, i, end)
        if sig:
            name, args, ret, after = sig
            if in_class:
                i = after
                continue
            params: list[str] = []
            # Start AFTER the signature, which may have spanned several lines.
            j = after
            while j < end:
                s = lines[j].strip()
                if (match_signature(lines, j, end)
                        or START_CLS.match(s) or END_CLS.match(s)):
                    break
                if PARAM_RE.match(s) and not s.startswith("Parameters"):
                    if s not in params:
                        params.append(s)
                elif ")" in s:
                    break
                j += 1
            over = {"args": args, "returns": ret, "params": params, "line": i + 1}
            ent = out.setdefault(name, {"kind": "user-action", "overloads": []})
            add_overload(ent, over)
            i = j
            continue
        i += 1
    return out


# ---------------------------------------------------------------------------
# source 3b: Appendix A class blocks + Appendix B (Dbo*) + Appendix C (CIS*)
# ---------------------------------------------------------------------------
def parse_class_blocks(lines: list[str], start: int, end: int, appendix: str,
                       classes: dict, methods: dict,
                       top_level: bool = True) -> None:
    """Walk 'START class X' .. 'END class X' blocks, accumulating into
    `classes` / `methods` so A, B and C land in one namespace.

    Produces both the object-form methods (X::Method) and the flat command name
    (X_Method), because the two calling conventions are interchangeable and
    callers reach for either.

    STATICNESS.  The app note never marks a method `static`.  What it does do is
    reprint, immediately after each `END class X`, the subset of that class's
    members that are callable as a free function -- sometimes prefixed
    (`DboLib_sGetName(obj, status)`), sometimes bare (`sGetConstCharPtr(pVal)`,
    a transcription slip).  That flat region is the only staticness signal the
    document carries.  So a member reprinted there gets static=True plus the
    flat call's REAL argument list in `flatForms` (note DboLib_sGetName takes the
    object explicitly while DboTclHelper_sMakeCPoint does not -- there is no
    universal "static form takes the object first" rule, and asserting one is
    wrong).  Everything else gets static=None, meaning NOT STATED, not
    "instance".

    The binaries agree with this reading in all 143 out-of-block cases: the 18
    bare names re-attributed to their class all exist as `Class_name` and never
    as the bare name, while the 125 left alone (the DboXToDboY upcast helpers,
    the top-level CIS commands) all exist under exactly the bare name.

    `top_level=False` harvests only the class blocks and ignores signatures
    outside them -- used for Appendix A, whose out-of-block signatures are user
    actions and belong to parse_appendix_a.
    """
    cur: str | None = None
    last_closed: str | None = None
    i = start
    while i < end:
        line = lines[i].strip()

        ms = START_CLS.match(line)
        if ms:
            cur = ms.group(1)
            base = (ms.group(2) or "").strip() or None
            ent = classes.setdefault(cur, {"methods": [], "line": i + 1,
                                           "base": base, "appendix": appendix})
            if base and not ent.get("base"):
                ent["base"] = base
            i += 1
            continue
        me = END_CLS.match(line)
        if me:
            last_closed = cur or me.group(1)
            cur = None
            i += 1
            continue

        sig = match_signature(lines, i, end)
        if not sig:
            i += 1
            continue
        name, args, ret, after = sig
        if cur is None and not top_level:
            i = after
            continue

        params: list[str] = []
        owner = cur
        # Start AFTER the signature, which may have spanned several lines.
        j = after
        while j < end:
            s = lines[j].strip()
            if match_signature(lines, j, end) or START_CLS.match(s) or END_CLS.match(s):
                break
            if s.startswith("Class :"):
                # 'Class : DBProp(DbBaseProp):' -> 'DBProp'
                owner = norm_class(s.split(":", 1)[1])
            elif PARAM_RE.match(s) and not s.startswith("Parameters"):
                # C++ forbids two parameters with the same name, so an exact
                # repeat is the conversion echoing a line that wrapped on a
                # template type (DboSchematic::ExpandMinimal, CMap<...>).
                if s not in params:
                    params.append(s)
            elif ")" in s:
                break
            j += 1

        over = {"args": args, "returns": ret, "params": params, "line": i + 1}

        def touch(key: str, kind: str, cls: str | None) -> dict:
            ent = methods.setdefault(key, {"kind": kind, "class": cls,
                                           "appendix": appendix,
                                           "static": None,
                                           "staticEvidence": "not-stated",
                                           "flatForms": [],
                                           "overloads": []})
            if cls and not ent.get("class"):
                ent["class"] = cls
            return ent

        def mark_flat(key: str, cls: str) -> None:
            """Record the flat/free-function restatement of a class member."""
            ent = touch(key, "db-static", cls)
            ent["static"] = True
            ent["staticEvidence"] = "appnote-flat-listing"
            fk = sig_key(over)
            for have in ent["flatForms"]:
                if sig_key(have) == fk:
                    if over["line"] not in have["lines"]:
                        have["lines"].append(over["line"])
                    return
            f = dict(over)
            f["lines"] = [over["line"]]
            ent["flatForms"].append(f)

        if cur and owner:
            # inside a class block -> object form, plus the flat alias
            if name not in classes[cur]["methods"]:
                classes[cur]["methods"].append(name)
            add_overload(touch(f"{owner}_{name}", "db-static", owner), over)
            add_overload(touch(f"{owner}::{name}", "db-method", owner), over)
            i = j
            continue

        # ---- outside any class block: the flat restatement region ----------
        # Longest matching class prefix wins, so DboBaseObject_GetName resolves
        # to DboBaseObject and not to some shorter accidental match.
        pfx = None
        for k in range(len(name) - 1, 0, -1):
            if name[k] == "_" and name[:k] in classes:
                pfx = name[:k]
                break
        if pfx:
            mark_flat(name, pfx)
        elif last_closed and name in classes.get(last_closed, {}).get("methods", []):
            # bare restatement, e.g. 'sGetConstCharPtr(pVal)' printed after
            # 'END class DboTclHelper'.  The real command is the qualified one;
            # publishing the bare name is what made capture_api call
            # sMakeCPoint/sMakeCRect "absent from the 17.2 binaries" while the
            # cookbook was using DboTclHelper_sMakeCPoint successfully.
            mark_flat(f"{last_closed}_{name}", last_closed)
        else:
            # Genuinely global: the 112 DboXToDboY SWIG upcast helpers that
            # capbridge_lib.tcl depends on (DboViewToDboSchematic), plus the 13
            # top-level CIS commands (LinkPartNumber, SetCISRowColor).  All 125
            # are in the binaries under exactly this bare name, so keeping them
            # bare is right and re-attributing them would be the mirror-image
            # mistake.
            add_overload(touch(name, "db-static", None), over)
        i = j


def find_line(lines: list[str], marker: str, default: int) -> int:
    for n, ln in enumerate(lines):
        if ln.startswith(marker):
            return n
    return default


# ---------------------------------------------------------------------------
# SWIG enum globals
# ---------------------------------------------------------------------------
# SWIG binds a C++ enum constant as a Tcl VARIABLE, not a command, so
# `info commands IterDefs_SCHEMATICS` is legitimately empty and it must be read
# as $::IterDefs_SCHEMATICS.  The first index dropped them entirely, which made
# capture_api answer "does not exist" for the two globals capbridge_lib.tcl
# dereferences at six call sites and that the app note's own examples use.
#
# The rule below is narrow on purpose, because a false "this name exists" is the
# failure this whole index is built to prevent:
#   name  = <Scope>_<ALL_CAPS_VALUE>, Scope carrying no underscore
#   Scope = a class documented in Appendix A/B/C, OR a scope the app note itself
#           dereferences as $::Scope_VALUE (this is what admits IterDefs, which
#           is an enum scope with no class block anywhere)
#   Scope must also exist as a bare literal in the binaries
#   the full name must not be a documented method or user action -- a
#           documented callable always wins over the enum reading
# Anchoring Scope to documented classes is what keeps OpenSSL's ASN1_*, the
# AMZN_* strings and 1,700 other ALL_CAPS literals in these DLLs out.
ENUM_GLOBAL = re.compile(r"^([A-Za-z][A-Za-z0-9]*)_([A-Z][A-Z0-9_]*)$")
ENUM_SCOPE_REF = re.compile(r"\$(?:::)?([A-Za-z][A-Za-z0-9]*)_[A-Z][A-Z0-9_]*\b")


def find_enum_globals(binary: set[str], classes: dict, appnote_text: str,
                      callables: set[str]) -> tuple[list[str], list[str]]:
    """Returns (enum global names, the scopes they were admitted under)."""
    refd = set(ENUM_SCOPE_REF.findall(appnote_text))
    scopes = {s for s in (set(classes) | refd) if s in binary}
    out = []
    used = set()
    for n in binary:
        m = ENUM_GLOBAL.match(n)
        if not m or m.group(1) not in scopes or n in callables:
            continue
        out.append(n)
        used.add(m.group(1))
    return sorted(out), sorted(used)


# ---------------------------------------------------------------------------
# source 1: live enumeration
# ---------------------------------------------------------------------------
def live_symbols(timeout: float = 30.0) -> tuple[list[str], str | None]:
    """Ask the running Capture for its own command list.

    Returns (symbols, error).  Never raises -- a dead or wedged bridge simply
    means this source is unavailable, and the caller falls back to the binary.
    """
    try:
        from capbridge import Capture, BridgeError, CaptureError
    except ImportError as exc:
        return [], f"cannot import capbridge: {exc}"
    try:
        cap = Capture(timeout=timeout)
        # 'info commands' with no pattern returns every command in the global
        # namespace.  Returned as a Tcl list, which is whitespace separated for
        # these names (no command name contains a space or brace).
        res = cap.tcl("return [join [lsort [info commands]] \\n]")
        return [s for s in res.split("\n") if s.strip()], None
    except (OSError, BridgeError, CaptureError) as exc:
        return [], f"{type(exc).__name__}: {exc}"


# ---------------------------------------------------------------------------
def build(use_live: bool = False, bin_dir: str | None = None,
          bin_why: str = "") -> dict:
    """Assemble the index.  bin_dir=None means NO binary half was available.

    The default is None, not a probe: build() stays free of "which install"
    I/O so the offline suite can drive it, and main() -- the only caller that
    has a user to refuse -- does the resolving.  bin_why is recorded verbatim
    in sources.binary.why so a published index says how its directory was
    chosen.
    """
    ev = extract_binary(bin_dir)
    binary, per_module = ev["names"], ev["perModule"]

    # THE CONDITION THAT MATTERS is "the binary half contributed nothing", and
    # it is wider than "the directory was missing": an explicit --bin-dir
    # pointed at the wrong tree, or an install stripped of its Tcl modules,
    # land in exactly the same place.  Everything derived from `binary` below
    # is then UNANSWERABLE, which is not the same as empty, and the published
    # index has to say so rather than quietly reporting zeroes.
    #
    # bool(binary) IS NOT THAT CONDITION, and the gap is the whole reason this
    # flag exists.  A --bin-dir holding only Capture.exe yields thousands of
    # identifiers, so bool(binary) is true and the index publishes provenance
    # "binary+appnote" -- while orDb_Dll_Tcl64.dll, which carries every Dbo*
    # binding, went unread.  Every one of those commands then lands on
    # documentedButAbsent and capture_api answers "absent from the 17.2
    # binaries" about the entire database API.  That is the half-empty
    # authoritative index this flag was added to prevent, reached through the
    # flag itself.  Verified therefore means EVERY module was scanned, not that
    # SOME module answered.  A genuinely partial tree is still indexable --
    # that is what --allow-no-binary is for -- but it may not call itself
    # verified.
    modules_missing = sorted(m for m, v in per_module.items()
                             if v["idents"] < 0)
    binary_ok = bool(binary) and not modules_missing
    # The same fact in words, for the notes of an index that is not verified.
    modules_read = len(per_module) - len(modules_missing)
    modules_said = (
        "no Capture module was read" if not modules_read else
        f"only {modules_read} of {len(per_module)} Capture modules were read"
        if modules_missing else "the Capture modules held no names")

    appnote_a: dict = {}
    classes: dict = {}
    methods: dict = {}
    appnote_lines = 0
    appnote_text = ""
    spans: dict = {}
    if os.path.exists(APPNOTE):
        appnote_text = read_text(APPNOTE)
        lines = appnote_text.splitlines()
        appnote_lines = len(lines)
        a0 = find_line(lines, "## 18 Appendix A", 4086)
        b0 = find_line(lines, "## 19 Appendix B", 5479)
        c0 = find_line(lines, "## 20 Appendix C", 33697)
        spans = {"A": [a0 + 1, b0], "B": [b0 + 1, c0], "C": [c0 + 1, appnote_lines]}
        appnote_a = parse_appendix_a(lines, a0, b0)
        # Appendix A's trailing class blocks are class methods, not user
        # actions, so only the blocks are harvested here.
        parse_class_blocks(lines, a0, b0, "A", classes, methods, top_level=False)
        parse_class_blocks(lines, b0, c0, "B", classes, methods)
        # Appendix C is the CIS half of the product -- Part Manager, BOM,
        # variants, ambiguous parts, refdes.  Same grammar as B; the first
        # index used c0 only as B's end boundary and threw these 4,007 lines
        # away, publishing 402 CIS* names with a signature for none of them.
        parse_class_blocks(lines, c0, appnote_lines, "C", classes, methods)

    live: list[str] = []
    live_err: str | None = "not attempted (--live not passed)"
    if use_live:
        live, live_err = live_symbols()

    # ---- curate the published command surface --------------------------------
    # Publishing all 43,026 binary literals would be actively harmful: it is ~5x
    # the live command count, so "does X exist" would answer yes for enum
    # globals, C++ method names and resource strings.  A false "exists" is the
    # exact failure this tool is supposed to prevent.  So we publish the
    # intersection of evidence instead, and keep what each source saw.
    SWIG_PREFIXES = ("Dbo", "CIS", "CPart", "CRefDes", "CVariant", "CNewBOm",
                     "CPMgtCfg", "CAmbiguous", "CBOMODBC", "QUInt", "QProperty",
                     "StatusInfo", "COrPM", "delete_", "new_")
    swig_shaped = {n for n in binary if n.startswith(SWIG_PREFIXES)}

    appnote_names = set(appnote_a) | {k for k in methods if "::" not in k}
    cross = appnote_names & binary          # documented AND present in this build
    # "documented but NOT in these binaries" is a claim about binaries that
    # were READ.  With none read the subtraction returns the whole app note --
    # 4,458 names -- and that list is what capture_api turns into "absent from
    # the 17.2 binaries" for commands that are in the install.  Unanswerable,
    # so answered with nothing; notes.documentedButAbsent says why.
    absent = sorted(appnote_names - binary) if binary_ok else []

    enum_globals, enum_scopes = find_enum_globals(
        binary, classes, appnote_text, appnote_names)

    if live:
        symbols = sorted(set(live))
        provenance = "live"
    elif binary_ok:
        # Enum globals are published alongside the commands so that
        # capture_api can answer at all -- see enumGlobals below for the
        # is-it-a-command distinction.
        symbols = sorted(swig_shaped | cross | set(enum_globals))
        # The app note is local material the user places, so a build without it
        # is ordinary.  It must then not claim a cross-check nobody made.
        provenance = "binary+appnote" if appnote_names else "binary-only"
    else:
        # NOT "binary+appnote".  Both halves of that tag have to have
        # contributed for it to be true, and the existence half here has no
        # evidence behind it at all.  A caller reading provenance is the only
        # thing standing between an empty index and a confident wrong answer.
        symbols = []
        provenance = "appnote-only"

    enum_set = set(enum_globals)
    dbo = [s for s in symbols if s.startswith("Dbo") and s not in enum_set]
    cis = [s for s in symbols if s.startswith("CIS") and s not in enum_set]
    cis_only = sorted(set(symbols) & ev["cisOnly"])
    static_known = sum(1 for v in methods.values() if v.get("static"))
    overload_sets = sum(1 for k, v in methods.items()
                        if "::" not in k and len(v["overloads"]) > 1)

    return {
        "release": release_tag(bin_dir),
        "provenance": provenance,
        "liveVerified": bool(live),
        "binaryVerified": binary_ok,
        "extracted": date.today().isoformat(),
        "notes": {
            # The live list wins over everything below: `symbols` is that list,
            # whatever else was or was not read.
            "provenance": (
                "`symbols` is the command list of the Capture that was running "
                "when this index was built; nothing in the binaries or the app "
                "note was used to decide what exists. " + (
                    "The user actions, argument names and return types come "
                    "from the app note." if appnote_names else
                    "No app note was read, so there are no user actions, "
                    "argument names or return types here.")
                if live else
                "Existence comes from NUL-terminated literals in this install's "
                "binaries only. No app note was read, so nothing was checked "
                "against it, and there are no user actions, argument names or "
                "return types here. NOTHING here has been confirmed against a "
                "running Capture unless liveVerified is true."
                if binary_ok and not appnote_names else
                "Existence comes from NUL-terminated literals in this install's "
                "binaries, cross-checked against the app note. NOTHING here has "
                "been confirmed against a running Capture unless liveVerified is "
                "true -- rebuild with `indexer.py --live` once the bridge is up."
                if binary_ok else
                f"APPNOTE-ONLY. binaryVerified is false: {modules_said}, and "
                "existence is only decided from all of them. This index carries "
                "no existence evidence and `symbols` is empty by construction, "
                "not by measurement. Every documented name is UNVERIFIED -- "
                "neither present nor absent. Rebuild against a real install "
                "before trusting any existence answer drawn from it."
                if appnote_names else
                "NO SOURCE AT ALL. binaryVerified is false: the Capture modules "
                "were not all read, no app note was read and no command list came "
                "from a running Capture, so `symbols` and the user-action list "
                "are empty by "
                "construction, not by measurement. The tag still says "
                "appnote-only because the binaries were not verified; it does "
                "not mean that an app note was used. Rebuild against a real "
                "install before trusting any existence answer drawn from it."),
            "documentedButAbsent": (
                "Documented in the app note and NOT found in this install's "
                "binaries, so most likely removed since 16.3."
                if binary_ok else
                "EMPTY BECAUSE IT IS UNANSWERABLE, not because everything is "
                f"present: {modules_said}, so nothing can be reported as "
                "absent from them. The stale pinned BIN_DIR this indexer used "
                "to carry published all 4,458 documented names here instead, "
                "and capture_api repeated them as 'absent from the 17.2 "
                "binaries' about commands that are in the install."),
            "kind": (
                "`kind` is a CALLING FORM, not a C++ storage class. db-static = "
                "the flat `Class_Method` command name; db-method = the "
                "`$obj Method` form; user-action = an Appendix A command. Read "
                "the `static` field for staticness."),
            "staticness": (
                "The app note does not mark methods static. static=true means "
                "the manual reprints the member in the flat free-function region "
                "after `END class X`, and `flatForms` then carries that call's "
                "real argument list. static=null means NOT STATED -- it does not "
                "mean the method is an instance method. There is no universal "
                "'the flat form takes the object as the first argument' rule: "
                "DboLib_sGetName(obj, status) does, DboTclHelper_sMakeCPoint(x, y) "
                "does not. Use flatForms rather than inferring."),
            "enumGlobals": (
                "SWIG binds C++ enum constants as Tcl VARIABLES, not commands. "
                "Names listed in enumGlobals appear in `symbols` so they can be "
                "looked up, but they must be read as $::NAME and "
                "`info commands NAME` correctly reports them as absent. Derived "
                "from the binaries under a Scope_ALL_CAPS shape restricted to "
                "documented classes plus app-note-dereferenced scopes."),
            "overloads": (
                "Overloads are deduped on (args, returns, params); `lines` lists "
                "every app-note line the same signature was printed at, and "
                "`line` is the first of them. overloadSets counts flat entries "
                "with more than one DISTINCT signature."),
            "cisOnlySymbols": (
                "Reachable only through the CIS module orddlinkx64.dll, which "
                "was found on disk rather than observed loaded. 17.2 ships plain "
                "OrCAD Capture as well as Capture CIS, so these names are "
                "present in the INSTALL but only callable in a CIS session with "
                "a checked-out CIS licence. Nothing here distinguishes the two "
                "-- that needs a live probe."),
        },
        "sources": {
            "binary": {
                "dir": bin_dir,
                "why": bin_why,
                "available": binary_ok,
                "modules": per_module,
                "modulesMissing": modules_missing,
                "count": len(binary),
                "swigWrapperNames": len(ev["swig"]),
                "note": ("NUL-terminated C string literals, plus the names SWIG "
                         "writes into its own wrapper error text. SUPERSET of the "
                         "real command set: also contains SWIG enum globals (which "
                         "are Tcl variables, not commands) and unbound C++ method "
                         "names. Modules flagged cis:true were located on disk, "
                         "not observed loaded -- see notes.cisOnlySymbols."),
            },
            "appnote": {
                "path": APPNOTE,
                "lines": appnote_lines,
                "spans": spans,
                "userActions": len(appnote_a),
                "dbClasses": len(classes),
                "dbMethods": len(methods),
                "note": ("16.3-era Cadence app note. Only source with argument "
                         "names and return types. May list commands this build "
                         "no longer has. Appendices A, B and C are all parsed."),
            },
            "live": {
                "count": len(live),
                "error": live_err,
                "note": ("`info commands` inside the running Capture. Ground "
                         "truth for this build when available."),
            },
        },
        "count": len(symbols),
        "dboCount": len(dbo),
        "cisCount": len(cis),
        "cisOnlySymbols": cis_only,
        "enumGlobalCount": len(enum_globals),
        "enumScopes": enum_scopes,
        "staticKnown": static_known,
        "overloadSets": overload_sets,
        "crossValidated": sorted(cross),
        "documentedButAbsent": absent,
        "enumGlobals": enum_globals,
        "symbols": symbols,
        "userActions": appnote_a,
        "dbClasses": classes,
        "dbMethods": methods,
    }


# A guard path decides its OWN flavour, because os.path decides the HOST's.
_WINDOWSISH = re.compile(r"^[A-Za-z]:[\\/]|^\\\\")


def _guard_contains(guard: str, target: str) -> bool:
    """Is `target` inside `guard`?  Judged with the flavour the GUARD implies.

    `C:\\Cadence` is a Windows path LITERAL; `os.path` is whatever the host
    happens to run.  On a POSIX host `os.path` reads it as an ordinary
    filename with no separators, so every containment test silently answers
    False and the refusals in main() never fire.  That is not a cosmetic
    difference: mock/indexer_test.py's guard cases then let main() reach
    open() and CREATE the files they assert are refused -- reproduced on
    Linux, with three assertions failing and three untracked files appearing
    in the repo.

    So the flavour comes from the guard, not from the host.  Anything
    drive-lettered or UNC is judged by ntpath on every platform; anything else
    keeps the host's own rules, which is what a resolved --bin-dir wants.
    Paths of different flavours are not comparable and that is the honest
    answer: commonpath raises, and a path that cannot be shown to be inside is
    not inside.
    """
    flavour = ntpath if _WINDOWSISH.match(guard) else os.path
    g = flavour.normcase(flavour.abspath(guard))
    t = flavour.normcase(flavour.abspath(target))
    try:
        return flavour.commonpath([t, g]) == g
    except ValueError:
        return False          # different drives, or mixed flavours


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build capbridge api_index.json")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--live", action="store_true",
                    help="also enumerate commands from the running Capture")
    ap.add_argument("--bin-dir", default=None,
                    help="skip the probe and read this tools\\bin exactly as "
                         "given")
    ap.add_argument("--release", default="",
                    help='name the install by release ("17.2") when more than '
                         'one is installed')
    ap.add_argument("--allow-no-binary", action="store_true",
                    help="write an APPNOTE-ONLY index even though the Capture "
                         "modules were not all read. provenance says "
                         "appnote-only and "
                         "binaryVerified is false; existence answers drawn "
                         "from it are worthless")
    ap.add_argument("--stats", action="store_true")
    args = ap.parse_args(argv)

    # WHICH INSTALL, decided before anything is read -- see the WHICH INSTALL
    # block above.  Both refusals are hard, and only one of them is
    # overridable: "nothing here" is a state a caller may knowingly publish an
    # appnote-only index from, while "too many here" is resolved by naming one
    # and never by carrying on.
    bin_dir, bin_why, kind = resolve_bin_dir(args.bin_dir, args.release.strip())
    if bin_dir is None and not (kind == "none" and args.allow_no_binary):
        hint = ("\nPass --allow-no-binary to build an appnote-only index anyway."
                if kind == "none" else "")
        ap.error(f"cannot decide which Capture install to index -- "
                 f"{bin_why}{hint}")

    # An indexer must never write into a tree it reads.  The Cadence install is
    # explicitly off limits for this project.
    #
    # commonpath, not startswith: a STRING prefix match treats "C:\Cadence" as
    # a prefix of "C:\Cadence_backup\foo.json" too, since one string literally
    # starts with the other -- but that is a sibling directory, not a
    # subdirectory, and this check wrongly refused to write there. commonpath
    # compares actual PATH COMPONENTS, so "C:\Cadence_backup" and "C:\Cadence"
    # share only "C:\", never each other.
    for guard in (bin_dir, r"C:\Cadence"):
        if not guard:
            continue                      # nothing was resolved to read
        if _guard_contains(guard, args.out):
            ap.error(f"refusing to write inside {guard}")

    data = build(use_live=args.live, bin_dir=bin_dir, bin_why=bin_why)

    # The app note is local material the user places; say so when it is absent.
    if not os.path.exists(APPNOTE):
        print(f"note: the app note is not set up ({APPNOTE} is absent), so this "
              f"index carries no user-action list, argument names or return "
              f"types; its provenance is {data.get('provenance')}. "
              f"See README, install step 5 (local Cadence material).",
              file=sys.stderr)

    # THE SECOND REFUSAL, and the one with the teeth: resolving a directory is
    # not the same as reading anything out of it.  An explicit --bin-dir, or an
    # install stripped of its modules, gets this far with an index that has NO
    # existence evidence at all -- and writing that over api_index.json is the
    # act that reaches capture_api.  Refusing BEFORE the open() is what keeps a
    # bad run from replacing a good index.
    if not (data.get("binaryVerified") or data.get("liveVerified")) \
            and not args.allow_no_binary:
        missing = data["sources"]["binary"]["modulesMissing"]
        total = len(MODULES) + len(CIS_MODULES)
        lead = (f"the modules in {bin_dir} were not all read"
                if 0 < len(missing) < total else
                f"nothing was read out of {bin_dir or 'any binary'}")
        ap.error(
            f"{lead} -- "
            f"{len(missing)} of {total} modules could "
            f"not be opened ({', '.join(missing)}).\n"
            f"The index this would write has provenance={data['provenance']!r} "
            f"and 0 symbols, so every existence answer drawn from it would be "
            f"wrong. Refusing to write {args.out}.\n"
            f"Point --bin-dir at a real tools\\bin, or pass --allow-no-binary "
            f"to publish an appnote-only index deliberately.")

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)

    if args.stats:
        s = data["sources"]
        cls = data["dbClasses"]
        by_ap = {a: sum(1 for v in cls.values() if v.get("appendix") == a)
                 for a in ("A", "B", "C")}
        print(f"release      : {data['release']}")
        print(f"install      : {s['binary']['dir'] or '(none)'}")
        print(f"               ^ {s['binary']['why']}")
        print(f"provenance   : {data['provenance']}   "
              f"liveVerified={str(data['liveVerified']).lower()}  "
              f"binaryVerified={str(data['binaryVerified']).lower()}")
        if not (data["binaryVerified"] or data["liveVerified"]):
            print("               ^ The binaries were not all read and no "
                  "command list came from a running Capture, so this "
                  "index carries NO existence evidence.")
        print(f"symbols      : {data['count']:,}  (Dbo* {data['dboCount']:,}, "
              f"CIS* {data['cisCount']:,})")
        print(f"enum globals : {data['enumGlobalCount']:,}  Tcl VARIABLES, read as "
              f"$::NAME  (scopes: {len(data['enumScopes'])})")
        print(f"CIS-only     : {len(data['cisOnlySymbols']):,}  present in the "
              f"install, callable only in a licensed CIS session")
        print(f"binary       : {s['binary']['count']:,} identifiers "
              f"({s['binary']['swigWrapperNames']:,} corroborated by a SWIG wrapper)")
        for mod, info in s["binary"]["modules"].items():
            tag = "  [CIS, on disk only]" if info["cis"] else ""
            if info["idents"] < 0:
                print(f"   {mod:<26} MISSING{tag}")
            else:
                print(f"   {mod:<26} {info['idents']:>7,}{tag}")
        print(f"appnote      : {s['appnote']['lines']:,} lines, "
              f"{s['appnote']['userActions']} user-actions, "
              f"{s['appnote']['dbClasses']} classes "
              f"(A {by_ap['A']} / B {by_ap['B']} / C {by_ap['C']}), "
              f"{s['appnote']['dbMethods']:,} db methods")
        print(f"staticness   : {data['staticKnown']:,} methods documented in a "
              f"flat free-function listing; the rest are NOT STATED")
        print(f"overload sets: {data['overloadSets']:,} "
              f"(flat entries with >1 DISTINCT signature)")
        print(f"cross-valid. : {len(data['crossValidated']):,} "
              f"(documented AND in this build's binaries)")
        print(f"doc-only     : {len(data['documentedButAbsent']):,} "
              f"(documented, absent from binaries -- likely removed)")
        print(f"live         : {s['live']['count']:,}  ({s['live']['error']})")
        if not data["liveVerified"]:
            print("               ^ NOT verified against a running Capture."
                  + (" Existence is binary-derived only."
                     if data["binaryVerified"] else ""))
        print(f"written      : {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
