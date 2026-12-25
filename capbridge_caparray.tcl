# capbridge_caparray.tcl -- ::ccbp::caparray
#
# One-call decoupling-cap page generator for the LIVE Capture session.
# Everything it does was measured live 2026-08-03 (cookbook topic `caparray`);
# this file only packages that recipe behind up-front validation.
#
# USAGE (via capture_eval, two requests):
#   source {<repo>/capbridge_caparray.tcl}
#   ::ccbp::caparray {
#       {VDD_CORE C1   100 0.22u}
#       {VDD_CORE C101 50  0.01u}
#       {VDD_IO   C151 400 0.01u C0201}
#       {VDD_IO   C551 300 0.22u C0402}
#   } C0201 VSS {<work>\MY_DESIGN.DSN}
#
# The arguments after the spec are the default footprint, the ground net and
# `expect`, the full path of the design to work on, spelled the way
# ::ccbp::activedesign returns it, slash direction included: letter case is
# ignored, but / and \ do not match. Leave `expect` out and NOTHING checks which
# design this runs on: a Capture session holds several designs at once, and the
# pages go into, and are saved in, whichever one is active at that moment.
#
# SPEC: a list of records {netName refdesStart qty value ?footprint?}.
#   * one page set PER NET; records of the same net share pages in spec order
#     (multiple values on one page is fine)
#   * 5th field overrides the per-call default footprint for that record
#   * 6th field is the type: CAP (default), TRI (4-pad feed-through) or RES
#     (VERSION 15: Discrete.olb R between the net and the ground net; it shares
#     the net's pages with the caps but is never counted in a capacitance total)
#   * COLUMN RULE (user, 2026-08-05; replaced the 2026-08-03 row-major fill):
#     caps always fill COLUMN-MAJOR, top to bottom, and a change of value,
#     footprint OR type starts a new column -- one column is always one
#     (value, footprint, type) stack. A column holds ::ccbp::_rowsFor rows:
#     60 for an ordinary CAP (VERSION 14; 90 before), 24 for a TRI, 60 for a
#     RES (VERSION 15).
#   * a net that overflows one page spills to "<net> (2)", "<net> (3)", ...
#     Every page carries its own Port with the SAME net name -- same-named
#     ports are one net in Capture, so the pages connect
#   * refdesStart like C123 or BLK1_C56, OR a bare prefix like "C" or "BLK1_C":
#     a bare prefix is auto-numbered from (max of that prefix in the ROOT
#     schematic) + 1, chaining across auto records. Auto-numbering does not
#     avoid numbers given explicitly in the same spec; an overlap ABORTs. The prefix is
#     everything before the TRAILING run of digits, so "BLK1_C" + 56 reads back as BLK1_C/56. A prefix may carry
#     digits and underscores but must not end in a digit, or the split would be
#     ambiguous. (VERSION 11; before that only [A-Za-z]+ prefixes were accepted.)
#   * fields are trimmed of surrounding whitespace
#   * optional args 2/3/4: default footprint (C0201), ground net (VSS), expect
#     (no default design: empty means unchecked, see USAGE)
#
# CANVAS: A1 landscape (33110 x 23386 mils; user-standardized 2026-08-03,
# previously A4).  Array grid: 15 columns x 60 rows = 900 caps per page
# (VERSION 14; it was 15 x 90 = 1350, which filled the
# canvas). Same pitches and 10-row grouping as the original A4-era 5x30
# grid; the A1 canvas still holds the full 15 columns.
#
# VALIDATION -- all of it runs BEFORE the first write; any failure aborts
# with the full error list and the design untouched:
#   * record shape / positive integer qty / refdes syntax
#   * duplicate refdes inside the spec itself
#   * duplicate refdes against EVERY page of the root schematic
#   * page-name collision for EVERY page the spec would create, spill
#     pages included (column-aware when footprints mix). Two pages that the
#     spec itself would create are not compared with each other: a net named
#     like a spill page, "VDD (2)", is not caught. The continuation pages of a
#     long summary, "SUMMARY (2)" and up, are not checked either
#   * no net may be named SUMMARY (any case): that page name is reserved
#   * the ground net must be non-empty, match ^[A-Za-z0-9_.+/-]+$ and differ
#     (case-insensitively) from every net in the spec
#
# REPLY (VERSION 14): one report line per page plus a line for every counted
# failure, and on every completed run a last line
#     RESULT placed=<n> saved=<n> warn=<n> fail=<n>
# (see "REPLY CONTRACT" below). An ABORT reply is written before any write
# and carries no RESULT line.
#
# KNOWN LIMITS (deliberate):
#   * the root schematic must be named SCHEMATIC1. Pages are created in the root
#     schematic whatever its name, but they are opened for wiring as SCHEMATIC1,
#     so in a design whose root was renamed the pages are created and SAVED with
#     parts and no wires, and the reply says "OPage FAILED"
#   * scans the ROOT schematic only (TEST.DSN has one schematic)
#   * pin-to-rail geometry assumes Discrete.olb "CAP NP" rot=1 hot spots
#     (origin-10,+10)/(origin+20,+10) -- measured live; other symbols need
#     their own offsets. RES (Discrete.olb "R", rot=1, VERSION 15) was measured
#     on Capture 17.2 only: (origin-10,+10)/(origin+40,+10), so its rails are
#     50 apart; other releases' R is not guaranteed to match.
#   * saves after parts and again after wires, per page. A crash after the
#     parts save of a page succeeded loses at most that page's wires; a crash
#     before that loses that page's parts too (lesson: 2026-08-03 crashes).
#     Every save's returned DboState is read (VERSION 14); a failed one is
#     reported.

namespace eval ::ccbp {}

# Version of THIS file. A client that deploys its own copy of this file can
# compare the number against that copy and re-deploy when they differ, so a
# Capture that has an old capbridge_caparray loaded gets refreshed instead of
# silently generating with stale layout rules, and a client can refuse a
# version older than the behaviour it relies on. BUMP THIS on every
# behavioural change.
#
# 11: assigned TWICE, independently, to two different changes. Do not reuse this
#     number, and never trust a bare "VERSION 11" -- ask WHICH 11. Both existed
#     at once and no gate could tell them apart, which is the whole reason 12
#     exists. The two were:
#       * refdes grammar: the prefix is everything before the TRAILING run of
#         digits, so "BLK1_C56" splits as BLK1_C / 56. Before it, only
#         ^([A-Za-z]+)([0-9]+)$ was accepted, which rejects every prefixed
#         refdes of that shape.
#       * library resolution: the pinned C:\Cadence\SPB_17.2 path was
#         replaced by ::ccbp::libDir (cds_root first, release-matched glob
#         second). Behavioural for clients: a session that keeps VERSION 10
#         loaded still opens the pinned path, which does not exist on many
#         machines at all.
# 12: both of the above, reconciled. The two changes never touched the same
#     code -- one is in the spec validator, the other in library lookup -- so
#     this is a merge, not a rewrite. First version number that identifies
#     exactly one file. A client's minimum-version gate has to move to 12 in
#     lock-step: 11 cannot distinguish a generator that understands BLK1_C56
#     from one that hard-ABORTs on it, and neither can a downgrade check.
# 13: the three Dbo scans (designinfo, clearpages, caparray) read the DboState
#     of every iterator advance through ::ccbp::_next, so a failed advance is
#     reported as an error instead of reading as "no pages / no parts", and a
#     scan that hits its runaway cap is reported as INCOMPLETE.
# 14: reply contract for clients. Every write the generator makes is
#     checked (Tcl error, NULL object, or a DboState whose OK is not 1), every
#     SaveDesign included, and every reply ends with a RESULT line that counts
#     warnings and failures (caparray and clearpages alike). Also: 60 rows per
#     ordinary CAP column (900 per page, was 90 / 1350); a net named SUMMARY
#     and a bad or colliding ground net ABORT before the first write; wires and
#     text are written only while the Project Manager's active design is the
#     expected one. A client that relies on the contract needs at least 14.
#     Fixes made before 14 was released, still 14: DeletePage's state is read (a
#     failed delete is not counted as deleted); MarkModified and
#     MarkAllLibForSave are part of every save, so either failing fails that
#     save; SetPageWidth / SetPageHeight are void, so a Tcl error from
#     either is a failure (setters line gains pagesize=<n>); the title,
#     legend and TOTAL PlaceText calls are counted as warnings
#     ("[WARN] <page>: text failed <n>"); the Project-Manager
#     focus check compares names case-insensitively with \ and / treated
#     alike, the way _checkDesign does.
# 15: RES type ("ground resistor"): a 6th spec field of RES
#     places Discrete.olb's 2-pin R between the power net and the ground net,
#     in its own column (rot 1, rail gap 50, 60 rows, CAP row pitch). A spec
#     with RES probes package R / its part / its device before the first write
#     (ABORT, design untouched, when any is missing) and re-fetches them on every
#     page that has a RES column; a spec without RES never touches R. The SUMMARY
#     page sums only CAP and TRI into a net's total (a resistor-only net prints no
#     total), tags resistor lines " RES", and its header reads
#     "(N nets, M caps, K resistors)" when K > 0. A net with resistors reports
#     "total N parts across N pages" instead of "caps". Specs without RES behave
#     exactly as in 14. A client that sends RES needs at least 15.
# 16: clearpages REQUIRES `expect`. A client that calls it without one, or with an
#     empty one, gets an ERR reply and no page is deleted; one that already
#     passes `expect` sees no difference on a design that can be read. clearpages
#     also refuses, with ERR and nothing deleted, when IsSchematicViewActive
#     cannot be read (force 1 still skips that check) and when the page walk ends
#     in a DboState whose OK cannot be read. A spec with TRI probes TRI_CAP's
#     part and device, not only the package, before the first write. A client
#     that calls clearpages without `expect` has to be updated before it moves
#     to 16.
set ::ccbp::VERSION 16

# Directory this file was sourced from.  The default feed-through library path
# (TRI_CAP.OLB) is looked up beside it, so the default is derived rather than
# hard-coded to one machine. The library does not ship: build the 4-pad
# feed-through symbol with the libpart cookbook recipe and either save it
# there or pass its path as caparray's tricaplib argument.
set ::ccbp::HOME [file dirname [file normalize [info script]]]

# ---------------------------------------------------------------------------
# PART TYPES (added VERSION 10).
#
# CAP = the ordinary 2-pin CAP NP from Discrete.olb, placed rot=1 (lying down):
#       pin1 hot = (origin-10, origin+10) on the power rail,
#       pin2 hot = (origin+20, origin+10) on the ground rail -> 30 unit gap.
# TRI = the 4-pad feed-through TRI_CAP, placed rot=0:
#       left  pins hot = x origin-10, right pins hot = x origin+90
#       -> 100 unit gap, and BOTH pins on a side land on the same vertical rail,
#       which is what puts IN+OUT on the power net and G_1+G_2 on ground with no
#       stub wires at all.
#       The pins' y offsets, and which ground pin is the upper one, depend on the
#       symbol: +10/+30 on the one this was measured with, +20/+40 (G_2 above
#       G_1) on the one the libpart cookbook recipe builds. Both rails reach at
#       least 50 below the last row's origin, so they cover either pair.
#
# The three functions below are the ONLY places the two geometries differ, and
# they are plain Tcl so mock/caparray_math_test.py can check them without
# Capture.  A column never mixes types (the column key includes the type), so a
# column always has exactly one of these geometries.

proc ::ccbp::_rowsFor {type} {
    # Rows one column holds on an A1 sheet. This is the ONLY place the page
    # capacity is decided (caparray's MAXROWS is just an initial value).
    # CAP: 60 (0.2" pitch, blank line every 10 -> yLast 14.2"). The sheet has
    #      room for 90 (yLast 20.8"), which is what VERSION 13 and earlier
    #      used; VERSION 14 caps a page at 15 x 60 = 900.
    # TRI: 24 (0.8" pitch; the floor is the Value display prop at y+44, not the
    #      0.6" body -- 0.2" pitch would stack the text of adjacent rows)
    # RES: 60, same as CAP (adjacent Reference/Value text does not overlap at
    #      the 0.2" pitch -- measured live 2026-11-17).
    switch -- $type {
        TRI     { return 24 }
        RES     { return 60 }
        default { return 60 }
    }
}

proc ::ccbp::_rowYFor {type r} {
    # y of row r, in DB units (1/100").
    switch -- $type {
        TRI     { return [expr {200 + 80*$r}] }
        RES     { return [expr {140 + 20*$r + 20*($r/10)}] }
        default { return [expr {140 + 20*$r + 20*($r/10)}] }
    }
}

proc ::ccbp::_railGapFor {type} {
    # Distance from the power rail to the ground rail of the same column.
    # RES: 50 -- Discrete.olb R rot=1 has pin1 at (origin-10,+10) and pin2 at
    # (origin+40,+10) (measured live 2026-11-17), 20 wider than CAP NP.
    switch -- $type {
        TRI     { return 100 }
        RES     { return 50 }
        default { return 30 }
    }
}

# The helpers below hold the other per-type literals the page builder used to
# carry inline. Each has an explicit arm for TRI, RES and CAP; anything else
# gets the CAP value (the spec parser never lets an unknown type this far).
# RES carries the same numbers as CAP today (measured live 2026-11-17:
# R rot 1 is a lying-down 2-pin part like CAP NP).

proc ::ccbp::_gndDropFor {type} {
    # Ground symbol y = (y of the column's last row) + this, in DB units.
    switch -- $type {
        TRI     { return 80 }
        RES     { return 30 }
        default { return 30 }
    }
}

proc ::ccbp::_gndWireTopFor {type} {
    # y, in inches, where a column's ground-rail wire starts.
    # literal text, not an expr result: expr would turn "2.00" into 2.0
    switch -- $type {
        TRI     { return 2.00 }
        RES     { return 1.40 }
        default { return 1.40 }
    }
}

proc ::ccbp::_powerWireBotOffFor {type} {
    # The power-rail wire ends at (y of the last row) + this, in DB units.
    switch -- $type {
        TRI     { return 50 }
        RES     { return 0 }
        default { return 0 }
    }
}

proc ::ccbp::_tagFor {type} {
    # Marker appended to a value in the SUMMARY tree and the page legend. ASCII,
    # like every string that leaves this file; ordinary caps get none.
    switch -- $type {
        TRI     { return " TRI" }
        RES     { return " RES" }
        default { return "" }
    }
}

proc ::ccbp::_placeFor {type c y} {
    # {x y rot} of the instance origin for row y of column c.
    #   TRI: rot 0, origin AT the row y.
    #   CAP and RES: rot 1 (lying down), origin 10 above the row y, so pin1
    #   sits on the power rail at (origin-10, +10).
    set x [expr {50 + 200*$c + 10}]
    switch -- $type {
        TRI     { return [list $x $y 0] }
        RES     { return [list $x [expr {$y - 10}] 1] }
        default { return [list $x [expr {$y - 10}] 1] }
    }
}

# Where Capture's stock libraries live. The install directory is named by the
# installer, not by the release -- a 17.2 tree lands in
# C:/Cadence/Cadence_SPB_17.2-2016 -- so the pinned C:/Cadence/SPB_17.2 path
# this used to carry resolves to nothing on most machines, and the probe below
# then reports "package 'CAP NP' not found" instead of "wrong directory".
# cds_root reports the root of the RUNNING tool, so the libraries always match
# the session's release; the glob is only a fallback.
#
# ★ WHY THE FALLBACK IS RELEASE-MATCHED, NOT "NEWEST".  MEASURED LIVE
# 2026-08-31 on a machine carrying BOTH installs at once:
#     C:/Cadence/Cadence_SPB_17.4-2019/tools/capture/library
#     C:/Cadence/Cadence_SPB_17.2-2016/tools/capture/library
# with the RUNNING tool being 17.2.  The `lsort -decreasing` this used to carry
# returned the 17.4 tree first, so any cds_root failure would have loaded
# 17.4's Discrete.olb into a 17.2 session -- silently, and with parts from the
# wrong release.  That is the SAME class of error this proc exists to remove,
# just wearing a different hat, so a release we know and cannot match now
# ABORTS instead of substituting a neighbour.
#
# The string sort was also wrong on its own terms: "17.10" sorts BELOW "17.2"
# alphabetically, so -decreasing would have picked 17.2 over a newer 17.10.
# _pickLib compares with `package vcompare` instead.

# Release token ("17.2") out of an install root or a library path, or {}.
proc ::ccbp::_release {path} {
    if {[regexp -nocase {SPB[-_]?([0-9]+\.[0-9]+)} $path -> lVer]} { return $lVer }
    return {}
}

# Choose one library dir from CANDIDATES for a tool of release WANT.
#
# PURE -- no exec, no glob, no [file exists].  That is deliberate: the ordering
# bug above was only visible on a machine with two installs, and a bug that
# needs particular hardware to reproduce is a bug that comes back.  Splitting
# the CHOICE out from the I/O lets mock/libdir_test.py pin the exact measured
# pair offline, on any machine, forever.
proc ::ccbp::_pickLib {candidates want} {
    set lRanked {}
    foreach lDir $candidates {
        # Skip the _old copies an upgrade leaves behind.
        if {[string match -nocase {*_old/*} $lDir]} { continue }
        lappend lRanked $lDir
    }
    if {[llength $lRanked] == 0} { return {} }

    # A known release is a REQUIREMENT, not a preference.
    if {$want ne ""} {
        foreach lDir $lRanked {
            if {[::ccbp::_release $lDir] eq $want} { return $lDir }
        }
        return {}
    }

    # Release genuinely unknown (cds_root unavailable AND unparseable root):
    # newest by VERSION, never by string. This is a guess, and libDir records
    # it as one in ::ccbp::LIBWHY.
    set lBest {} ; set lBestVer {}
    foreach lDir $lRanked {
        set lVer [::ccbp::_release $lDir]
        if {$lVer eq ""} { continue }
        if {$lBestVer eq "" || [package vcompare $lVer $lBestVer] > 0} {
            set lBest $lDir ; set lBestVer $lVer
        }
    }
    if {$lBest ne ""} { return $lBest }
    return [lindex $lRanked 0]
}

proc ::ccbp::libDir {} {
    if {[info exists ::ccbp::LIBDIR]} { return $::ccbp::LIBDIR }

    set lRoot ""
    catch {set lRoot [string trim [exec cds_root cds_root]]}
    set lWant [::ccbp::_release $lRoot]

    if {$lRoot ne ""} {
        set lDir [file join [file normalize $lRoot] tools capture library]
        if {[file exists [file join $lDir Discrete.olb]]} {
            set ::ccbp::LIBWHY "cds_root -> $lRoot"
            return [set ::ccbp::LIBDIR $lDir]
        }
    }

    # Search roots: the conventional one, plus the parent of whatever cds_root
    # reported, so a non-default install directory is still reachable when its
    # own tools/capture/library did not resolve.
    set lRoots {C:/Cadence}
    if {$lRoot ne ""} { lappend lRoots [file dirname [file normalize $lRoot]] }
    if {[info exists ::env(CDS_INST_DIR)] && $::env(CDS_INST_DIR) ne ""} {
        lappend lRoots [file dirname [file normalize $::env(CDS_INST_DIR)]]
    }

    set lCand {}
    foreach lSearch [lsort -unique $lRoots] {
        foreach lDir [glob -nocomplain [file join $lSearch * tools capture library]] {
            if {[file exists [file join $lDir Discrete.olb]]} { lappend lCand $lDir }
        }
    }

    set lPick [::ccbp::_pickLib [lsort -unique $lCand] $lWant]
    if {$lPick ne ""} {
        set ::ccbp::LIBWHY [expr {$lWant eq ""
            ? "glob, newest version -- RELEASE UNKNOWN, this is a guess"
            : "glob, matched release $lWant"}]
        return [set ::ccbp::LIBDIR $lPick]
    }

    set ::ccbp::LIBWHY [expr {$lWant eq ""
        ? "no candidate found under [join [lsort -unique $lRoots] {, }]"
        : "running release $lWant found, but NO library tree matches it\
(refusing to substitute another release)"}]
    return {}
}

# ---------------------------------------------------------------------------
# Capacitance maths for the SUMMARY page.
#
# Decoupling caps on one rail are all in PARALLEL, so the net total is a plain
# sum. The work is entirely in getting the units right: "1u" is fifty times
# "0.02u" but sorts before it as a string, so everything is converted to farads
# first and only formatted back at the end.
#
# ASCII ONLY, deliberately -- `source` decodes this file with the system
# codepage, so a literal micro sign would arrive mangled. Values reaching here
# come from the GUI, which restricts input to ASCII.

proc ::ccbp::_multOf {suffix} {
    switch -- [string tolower $suffix] {
        p       { return 1e-12 }
        n       { return 1e-9 }
        u       { return 1e-6 }
        m       { return 1e-3 }
        f       { return 1.0 }
        default { return "" }
    }
}

# Farads, or "" when the value cannot be read. "" is NOT zero: a value we
# cannot parse must be reported, never folded into a total as if it were empty.
proc ::ccbp::_parseFarads {val} {
    set v [string trim $val]
    if {$v eq ""} { return "" }

    # "4u7" == 4.7u. Checked first: it also matches the plain pattern (as 4u)
    # and would otherwise lose the fractional digits.
    if {[regexp -nocase {^([0-9]+)[ \t]*([pnum])[ \t]*([0-9]+)} $v -> a suf b]} {
        set mult [::ccbp::_multOf $suf]
        if {$mult ne ""} {
            set num 0.0
            if {[scan "$a.$b" %f num] == 1} { return [expr {$num * $mult}] }
        }
    }

    # "0.22u-10V" / "100n" / "10pF" -- only the LEADING token is read.
    # The suffix class is ANY letter so an unknown scale ("10x") is rejected
    # rather than skipped and silently read as 10 farads.
    if {![regexp -nocase {^([0-9]+(?:\.[0-9]+)?)[ \t]*([a-z])?} $v -> num suf]} { return "" }
    set n 0.0
    if {[scan $num %f n] != 1} { return "" }
    if {$suf eq ""} { return $n }
    set mult [::ccbp::_multOf $suf]
    if {$mult eq ""} { return "" }
    return [expr {$n * $mult}]
}

proc ::ccbp::_trimNum {v} {
    set s [format %.3f $v]
    if {[string first "." $s] >= 0} {
        set s [string trimright $s "0"]
        set s [string trimright $s "."]
    }
    if {$s eq "" || $s eq "-"} { set s "0" }
    return $s
}

# Farads -> the largest prefix that keeps the number >= 1, e.g. 2.59e-4 -> 259u.
proc ::ccbp::_fmtFarads {f} {
    if {$f <= 0} { return "0" }
    foreach pair {{1.0 F} {1e-3 m} {1e-6 u} {1e-9 n} {1e-12 p}} {
        lassign $pair mult name
        if {$f >= $mult} { return "[::ccbp::_trimNum [expr {$f / $mult}]]$name" }
    }
    return "[::ccbp::_trimNum [expr {$f / 1e-12}]]p"
}

proc ::ccbp::version {} { return $::ccbp::VERSION }

# ---------------------------------------------------------------------------
# ITERATOR ADVANCE -- telling "no more items" apart from "the call failed".
#
# Every Next<Thing> below takes a DboState OUT parameter. Until VERSION 13 this
# file passed one and then NEVER READ IT, so a NULL return meant BOTH "the
# iterator is exhausted" and "the advance FAILED" -- and the second one came
# back as a clean zero. That is not cosmetic here. The three scans in this file
# are the ones every guard is built on:
#   * designinfo's "pages 0 / parts 0" is exactly what a client reads as
#     "brand-new empty design, safe to clear";
#   * caparray's page scan is the "page already exists" guard;
#   * caparray's part scan is the "refdes already used in design" guard and the
#     source of the auto-numbering high-water marks.
# A failed FIRST advance made all of them pass on an answer nobody read.
#
# OBSERVED, 2026-08-01: DboSchematic::NewPagesIter returned an iterator whose
# FIRST NextPage gave NULL with [$st OK] == 0, on a design whose PAGE1 was
# provably present in the saved bytes.
#
# ENDCODE -- MEASURED live 2026-08-03, Capture 17.2, on a design of about a
# hundred pages. This build ends EVERY container iteration by writing a FAILED
# state:
#     fresh / after a successful advance ... OK=1 Code=0    Msg ''
#     NextPage     at normal exhaustion .... OK=0 Code=1022
#     NextPartInst at normal exhaustion .... OK=0 Code=1022
#     NextPart / NextDevice of a package ... OK=0 Code=1022 (Discrete.olb R and
#                                            CAP NP, 17.2, live 2026-11-17)
#     Msg 'ERROR(ORDBDLL-1022): At normal end of iteration'
# So OK alone cannot end a loop: reading OK=0 as failure would make EVERY real
# design report a failed scan. The CODE is the discriminator -- Severity is 2
# for 1022 and for a genuine error alike (ORDBDLL-1043 measured at 2 as well),
# and the message is English prose a service pack can reword.
#
# This is ::ccbx::next from capbridge_lib.tcl, reimplemented here because a
# client may deploy this file on its own, without capbridge_lib.tcl. Keep the
# two in step.
set ::ccbp::ENDCODE 1022

# Detail from the last ::ccbp::_next that came back `fail`.
set ::ccbp::ITERERR ""

# Runaway guards, NOT quotas. Reaching one means the answer is INCOMPLETE, and
# an incomplete page list or refdes set is precisely what the guards above must
# never be handed -- so every site turns a cap hit into a reported error.
# MAXPARTS is per page and applies to both scans; the caparray scan used to
# stop at 20000 while designinfo counted to 50000, which meant caparray could
# silently miss refdes that designinfo had already counted.
set ::ccbp::MAXPAGES 500
set ::ccbp::MAXPARTS 50000

# Advance pIt via pMethod. Returns the object, or "" to stop the loop, and sets
# the variable named by pOutcomeVar in the CALLER's scope to exactly one of:
#     item - a real object, keep going
#     end  - NULL and the state says the walk finished normally
#     fail - NULL and the state says the advance did NOT succeed
#
# IT DOES NOT CATCH. A Tcl-level raise -- wrong arity, an unknown command, a
# SWIG type error -- is a bug in THIS file, not a state of the design, and it
# must reach the bridge rather than be read as end-of-data.
#
# pStrict 1 is for a walk that decides what gets DELETED (clearpages). It adds
# one outcome:
#     unread - NULL and the state's OK cannot be read, so nobody can tell
# Without it that case stays `end`, as the read-only scans have always had it.
proc ::ccbp::_next {pIt pMethod pStatus pOutcomeVar {pStrict 0}} {
    upvar 1 $pOutcomeVar lOut
    set lObj [$pIt $pMethod $pStatus]
    if {$lObj ne "NULL" && $lObj ne ""} { set lOut item ; return $lObj }

    # A DboState that cannot be interrogated at all is read as OK: inventing a
    # failure out of a missing accessor would be its own wrong answer, and
    # "NULL means end" is the conservative reading. Not before a delete, though:
    # there a list that may be short must stop the call.
    set lOk 1
    if {[catch {set lOk [$pStatus OK]} lErr]} {
        if {$pStrict} { set lOut unread ; set ::ccbp::ITERERR $lErr ; return "" }
        set lOk 1
    }
    if {$lOk == 1} { set lOut end ; set ::ccbp::ITERERR "" ; return "" }

    set lCode ""
    catch {set lCode [$pStatus Code]}
    if {[string is integer -strict $lCode] && $lCode == $::ccbp::ENDCODE} {
        set lOut end ; set ::ccbp::ITERERR "" ; return ""
    }
    # Fallback for a build with no Code accessor: the message still says it.
    # Kept narrow on purpose -- it must not swallow a real failure.
    if {![string is integer -strict $lCode]} {
        set lPeek ""
        catch {
            set lB [DboTclHelper_sMakeCString]
            $pStatus Message $lB
            set lPeek [DboTclHelper_sGetConstCharPtr $lB]
        }
        if {[string match "*ORDBDLL-$::ccbp::ENDCODE*" $lPeek]
            || [string match "*At normal end of iteration*" $lPeek]} {
            set lOut end ; set ::ccbp::ITERERR "" ; return ""
        }
    }

    set lOut fail
    set lMsg ""
    catch {
        set lB [DboTclHelper_sMakeCString]
        $pStatus Message $lB
        set lMsg [DboTclHelper_sGetConstCharPtr $lB]
    }
    set lMsg [string map [list "\n" " " "\r" " "] $lMsg]
    if {[string length $lMsg] > 160} { set lMsg "[string range $lMsg 0 159]..." }
    if {$lMsg ne ""} { set lMsg ", Message: $lMsg" }
    set ::ccbp::ITERERR "$pMethod returned NULL but its DboState says the call\
did NOT succeed (OK=$lOk$lMsg)"
    return ""
}

# One wording for every stopped scan, so no site can forget to say which of the
# two things happened. ASCII only, like every other string this file returns.
proc ::ccbp::_scanErr {pStop pMethod pWhat pCap} {
    if {$pStop eq "cap"} {
        return "$pWhat scan hit its $pCap-item cap and is INCOMPLETE: the design\
has more than $pCap. A truncated list is not a short list -- every guard built\
on it would pass on data that was never read."
    }
    if {$pStop eq "unread"} {
        return "$pWhat scan could not be confirmed complete: $pMethod returned NULL\
and the OK of the DboState it was handed could not be read ($::ccbp::ITERERR)."
    }
    return "$pWhat scan FAILED: $pMethod returned NULL and the DboState it was\
handed says the advance did NOT succeed. That is \"I COULD NOT LOOK\", not\
\"there is nothing there\", and reporting it as a count of 0 is what lets an\
unread design be treated as an empty one -- $::ccbp::ITERERR"
}

# ---------------------------------------------------------------------------
# ::ccbp::activedesign -- name (full path) of the design these procs would act
# on, or "ERR ...". A client reads this straight after creating a new design
# and then passes it back as the `expect` argument, so a destructive call can
# never land on the wrong design.
#
# ★ WHY THIS EXISTS: a Capture session holds MANY designs at once (measured
# 2026-08-05 with three open: TEST.DSN, DESIGN1.DSN, DESIGN2.DSN) and every
# proc here targets whichever one is ACTIVE. Without a check, a `clearpages`
# aimed at a fresh scratch design would happily delete every page of the real
# one if focus moved in between.
proc ::ccbp::activedesign {} {
    set lSession $::DboSession_s_pDboSession
    catch {DboSession -this $lSession}
    set lStatus [DboState]
    set lDesign ""
    if {![catch {set lD [$lSession GetActiveDesign]}] && $lD ne "NULL" && $lD ne ""} { set lDesign $lD }
    if {$lDesign eq "" || $lDesign eq "NULL"} { catch {set lDesign [GetActivePMDesign]} }
    if {$lDesign eq "" || $lDesign eq "NULL"} { $lStatus -delete ; return "ERR no design open" }
    set b [DboTclHelper_sMakeCString]
    catch {$lDesign GetName $b}
    set nm [DboTclHelper_sGetConstCharPtr $b]
    $lStatus -delete
    DboTclHelper_sReleaseAllCreatedPtrs
    return $nm
}

# Shared guard: returns "" when the active design matches `expect` (or when
# expect is empty), otherwise the error text the caller should return. An empty
# expect therefore checks nothing; clearpages refuses it before asking here.
proc ::ccbp::_checkDesign {expect} {
    if {$expect eq ""} { return "" }
    set actual [::ccbp::activedesign]
    if {[string match "ERR*" $actual]} { return $actual }
    if {[string equal -nocase [string trim $actual] [string trim $expect]]} { return "" }
    return "ERR wrong design is active.\nexpected: $expect\nactive  : $actual\
\nRefusing to touch it -- a Capture session holds several designs at once and\
this call would have modified the wrong one."
}

# ---------------------------------------------------------------------------
# REPLY CONTRACT (VERSION 14). A client classifies a reply from its counts,
# so every write below is checked and counted, never just caught.
#
# A call FAILED when, and only when, it raised a Tcl error, or returned NULL /
# "" (calls that return an object), or returned a DboState whose [$st OK] is
# not 1 (calls that return a state). A state that cannot be read at all is a
# failure too: "could not tell" must not be reported as success.
#
# caparray counts, and reports with these exact lines:
#   fail  NewPage            "<page>: NewPage FAILED, page skipped"
#                            ("SUMMARY: NewPage FAILED" for a summary page)
#   fail  OPage / PM focus   "[WARN] <page>: OPage FAILED (...)" and
#                            "[WARN] <page>: OPage FAILED (focus)"
#   fail  SaveDesign         "<page>: SAVE FAILED (after parts|after wires|summary)"
#         (a save is failed when SaveDesign, MarkAllLibForSave or the
#         MarkModified made just before it failed)
#   fail  NewPort, NewGlobal, SetReference, SetPartValue, footprint,
#         SetPageWidth / SetPageHeight (void: only a Tcl error is a failure)
#                            "[WARN] <page>: setters failed port=<n> global=<n>
#                             ref=<n> value=<n> footprint=<n> pagesize=<n>"
#                            (one line; a SUMMARY page reports only pagesize,
#                            the other fields are 0 there)
#         footprint counts only when SetPCBFootprint AND the PCB Footprint
#         property fallback both failed
#   fail  RES package fetch  "<page>: package 'R' (part/device) could not be fetched
#                             -- RES parts on this page NOT placed" (per page; the
#                             page's resistors then count as fails=<n> and warn)
#   warn  NewPlacedInst      the page line's "fails=<n>"
#   warn  PlaceWire          the page line's "wires ok=<n> fail=<n>"
#   warn  PlaceText          "[WARN] <page>: text failed <n>" (page title,
#                            legend, TOTAL, SUMMARY title; PlaceText has no
#                            documented return value, so only a Tcl error
#                            counts)
#   warn  legend mismatch    "[WARN] <page>: legend total ..."
#   warn  summary clipped    "... [WARN] <n> line(s) fell outside the sheet ..."
# Each failed call is one event (a page with 3 failed wires adds 3 to warn),
# and the reply always ends with
#   RESULT placed=<n> saved=<successful SaveDesign calls> warn=<n> fail=<n>
# clearpages ends with "RESULT deleted=<n> fail=<n> saved=<0|1>", fail being
# the failed DeletePage calls (raised, or a state whose OK is not 1; listed in
# "FAILED <n>: ...") plus 1 for a failed save, which also prints
# "clearpages: SAVE FAILED". ABORT and ERR replies never carry RESULT.
# Every marker here is ASCII: the caller pattern-matches on them.

# 1 when a call that returns an object returned one.
proc ::ccbp::_objOk {pObj} {
    return [expr {$pObj ne "" && $pObj ne "NULL"}]
}

# 1 when pSt is a DboState that says OK == 1.
proc ::ccbp::_stateOk {pSt} {
    if {$pSt eq "" || $pSt eq "NULL"} { return 0 }
    set lOk ""
    if {[catch {set lOk [$pSt OK]}]} { return 0 }
    return [expr {[string is integer -strict $lOk] && $lOk == 1}]
}

# Run a state-returning call in the CALLER's scope; 1 when it succeeded.
proc ::ccbp::_tryState {pScript} {
    if {[catch {uplevel 1 $pScript} lSt]} { return 0 }
    return [::ccbp::_stateOk $lSt]
}

# Run an object-returning call in the CALLER's scope; 1 when it succeeded.
proc ::ccbp::_tryObj {pScript} {
    if {[catch {uplevel 1 $pScript} lObj]} { return 0 }
    return [::ccbp::_objOk $lObj]
}

# MarkAllLibForSave + SaveDesign; 1 when the whole save succeeded. pMarkOk is
# the caller's result for the MarkModified it made just before (1 when there
# was none). Every returned state is read -- a call that does not raise can
# still fail -- and SaveDesign still runs after an earlier failure, so as much
# as possible reaches disk, but the save is then reported as failed.
proc ::ccbp::_save {pSession pDesign {pMarkOk 1}} {
    set lLibOk  [::ccbp::_tryState {$pSession MarkAllLibForSave $pDesign}]
    set lSaveOk [::ccbp::_tryState {$pSession SaveDesign $pDesign}]
    return [expr {$pMarkOk && $lLibOk && $lSaveOk}]
}

# Design names as _pmFocusOk compares them: trimmed, \ and / alike. Case is
# left alone here; the comparison itself ignores it, as _checkDesign does.
proc ::ccbp::_normName {pName} {
    return [string map {\\ /} [string trim $pName]]
}

# 1 when the Project Manager's active design is `expect` (or expect is empty,
# the same rule as _checkDesign). OPage, PlaceWire and PlaceText act on the
# design the PROJECT MANAGER has focus on, not on the Dbo design object this
# proc holds, so focus moving mid-run would draw wires and text into another
# design. Anything that cannot be read counts as a mismatch. Names compare
# case-insensitively with \ and / treated alike (both sides trimmed).
proc ::ccbp::_pmFocusOk {expect} {
    if {$expect eq ""} { return 1 }
    set lD ""
    if {[catch {set lD [GetActivePMDesign]}] || ![::ccbp::_objOk $lD]} { return 0 }
    set b [DboTclHelper_sMakeCString]
    if {[catch {$lD GetName $b}]} { return 0 }
    set nm [DboTclHelper_sGetConstCharPtr $b]
    if {[string trim $nm] eq ""} { return 0 }
    return [string equal -nocase [::ccbp::_normName $nm] [::ccbp::_normName $expect]]
}

# Gate for one user-action write. Once focus has been lost on a page, every
# later write on that page is skipped too (lostVar stays 1).
proc ::ccbp::_focusGate {expect lostVar} {
    upvar 1 $lostVar lLost
    if {$lLost} { return 0 }
    if {[::ccbp::_pmFocusOk $expect]} { return 1 }
    set lLost 1
    return 0
}

# Sort helper for the legend: order caps by refdes NUMBER, not by string, so
# C9 sorts before C10. Elements are {refdes value footprint}.
proc ::ccbp::_byRefdes {a b} {
    set ra [lindex $a 0] ; set rb [lindex $b 0]
    set na 0 ; set nb 0
    regexp {([0-9]+)$} $ra -> na
    regexp {([0-9]+)$} $rb -> nb
    scan $na %d na ; scan $nb %d nb
    if {$na < $nb} { return -1 }
    if {$na > $nb} { return 1 }
    return [string compare $ra $rb]
}

# ---------------------------------------------------------------------------
# ::ccbp::designinfo -- machine-readable state for a GUI client.
# Emits one key per line so a client can parse it without a Tcl parser:
#   design <name>            (may be empty)
#   pages  <n>
#   parts  <n>
#   max <PREFIX> <highest number in use>      (one line per refdes prefix)
# Read-only.
proc ::ccbp::designinfo {} {
    set lSession $::DboSession_s_pDboSession
    catch {DboSession -this $lSession}
    set lStatus [DboState]
    set lDesign ""
    if {![catch {set lD [$lSession GetActiveDesign]}] && $lD ne "NULL" && $lD ne ""} { set lDesign $lD }
    if {$lDesign eq "" || $lDesign eq "NULL"} { catch {set lDesign [GetActivePMDesign]} }
    if {$lDesign eq "" || $lDesign eq "NULL"} { $lStatus -delete ; return "ERR no design open" }
    set lSch [$lDesign GetRootSchematic $lStatus]
    if {$lSch eq "" || $lSch eq "NULL"} { $lStatus -delete ; return "ERR no root schematic" }

    set nb [DboTclHelper_sMakeCString]
    catch {$lDesign GetName $nb}
    set out [list "design [DboTclHelper_sGetConstCharPtr $nb]"]

    set pages {}
    set lIt [$lSch NewPagesIter $lStatus]
    set n 0
    set lPgStop end
    while {[incr n] <= [expr {$::ccbp::MAXPAGES + 1}]} {
        set p [::ccbp::_next $lIt NextPage $lStatus lOc]
        if {$lOc eq "end"} { break }
        if {$lOc eq "fail"} { set lPgStop fail ; break }
        if {$n > $::ccbp::MAXPAGES} { set lPgStop cap ; break }
        lappend pages $p
    }
    delete_DboSchematicPagesIter $lIt
    unset lIt
    # A caller takes "pages 0" together with "parts 0" as proof of a brand-new
    # empty design. A scan that stopped early must never be able to produce
    # either value.
    if {$lPgStop ne "end"} {
        $lStatus -delete
        DboTclHelper_sReleaseAllCreatedPtrs
        return "ERR [::ccbp::_scanErr $lPgStop NextPage {the page} $::ccbp::MAXPAGES]"
    }
    lappend out "pages [llength $pages]"

    array set mx {}
    set parts 0
    set lPtStop end
    foreach p $pages {
        set it2 [$p NewPartInstsIter $lStatus]
        set k 0
        while {[incr k] <= [expr {$::ccbp::MAXPARTS + 1}]} {
            set inst [::ccbp::_next $it2 NextPartInst $lStatus lOc]
            if {$lOc eq "end"} { break }
            if {$lOc eq "fail"} { set lPtStop fail ; break }
            if {$k > $::ccbp::MAXPARTS} { set lPtStop cap ; break }
            incr parts
            set rb [DboTclHelper_sMakeCString]
            catch {$inst GetReferenceDesignator $rb}
            set rd [DboTclHelper_sGetConstCharPtr $rb]
            if {[regexp {^(.*[^0-9])([0-9]+)$} $rd -> ep en]} {
                scan $en %d en
                if {![info exists mx($ep)] || $en > $mx($ep)} { set mx($ep) $en }
            }
        }
        delete_DboPagePartInstsIter $it2
        unset it2
        if {$lPtStop ne "end"} { break }
    }
    # "parts 0" is the other half of that proof, and `max` is the refdes
    # high-water readout. Neither may be reported off a partial walk.
    if {$lPtStop ne "end"} {
        $lStatus -delete
        DboTclHelper_sReleaseAllCreatedPtrs
        return "ERR [::ccbp::_scanErr $lPtStop NextPartInst {the part} $::ccbp::MAXPARTS]"
    }
    lappend out "parts $parts"
    foreach k [lsort [array names mx]] { lappend out "max $k $mx($k)" }

    $lStatus -delete
    DboTclHelper_sReleaseAllCreatedPtrs
    return [join $out "\n"]
}

# ---------------------------------------------------------------------------
# ::ccbp::clearpages -- delete EVERY page of the root schematic, then save.
#
# ★★★ DELETING A PAGE WHOSE SCHEMATIC VIEW IS STILL OPEN CRASHES CAPTURE.
# Reproduced deliberately 2026-08-05: two pages were generated (so OPage had
# left their views open), clearpages was called without closing them, the reply
# "deleted 2" came back, and then Capture died with its own
# "This application has quit unexpectedly" dialog.
#
# The reliable fix is on the caller's side -- only it can close a window, since
# the bridge runs ON the thread that owns them -- so a client closes every
# schematic MDI child and POLLS until they are actually gone before calling
# this. The guard below is the backstop for when that fails: refuse rather than
# take the process down. It only sees a view that is ACTIVE, which is the
# common case, not every open view; do not treat it as full protection. An
# answer that cannot be read is refused too, never taken as "no view open".
#
# `expect` is REQUIRED (VERSION 16): the full path of the design to empty, as
# ::ccbp::activedesign returns it. This deletes every page of the design and
# writes the result over the .DSN, so it never runs on "whatever is active":
# without expect, or with an empty one, the reply is ERR and nothing is deleted.
# It takes no backup; copy the .DSN first if the pages may still be needed.
proc ::ccbp::clearpages {{force 0} {expect ""}} {
    if {[string trim $expect] eq ""} {
        return "ERR clearpages needs the design it may empty: call\
::ccbp::clearpages <force> <expect>, where expect is the full design path that\
::ccbp::activedesign returns. It deletes EVERY page of that design and saves.\nNOTHING was deleted."
    }
    set chk [::ccbp::_checkDesign $expect]
    if {$chk ne ""} { return $chk }
    if {!$force} {
        if {[catch {set active [IsSchematicViewActive]} lErr]} {
            return "ERR IsSchematicViewActive could not be read ($lErr), so it is\
unknown whether a schematic view is still open.\nNOTHING was deleted."
        }
        if {![string is boolean -strict $active]} {
            return "ERR IsSchematicViewActive answered '$active', so it is unknown\
whether a schematic view is still open.\nNOTHING was deleted."
        }
        if {$active} {
            return "ERR a schematic view is still open -- close every schematic window first.\
Deleting a page whose view is open crashes Capture (measured 2026-08-05).\
Call [list ::ccbp::clearpages 1 $expect] only if you are certain no schematic view is open."
        }
    }
    return [::ccbp::_clearpages_unsafe]
}

proc ::ccbp::_clearpages_unsafe {} {
    set lSession $::DboSession_s_pDboSession
    catch {DboSession -this $lSession}
    set lStatus [DboState]
    set lDesign ""
    if {![catch {set lD [$lSession GetActiveDesign]}] && $lD ne "NULL" && $lD ne ""} { set lDesign $lD }
    if {$lDesign eq "" || $lDesign eq "NULL"} { catch {set lDesign [GetActivePMDesign]} }
    if {$lDesign eq "" || $lDesign eq "NULL"} { $lStatus -delete ; return "ERR no design open" }
    set lSch [$lDesign GetRootSchematic $lStatus]
    if {$lSch eq "" || $lSch eq "NULL"} { $lStatus -delete ; return "ERR no root schematic" }

    # The walk gets a DboState of its own, so nothing an earlier call left in
    # lStatus can be read as how the walk ended.
    set doomed {}
    set lPgSt [DboState]
    set lIt [$lSch NewPagesIter $lPgSt]
    set n 0
    set lPgStop end
    while {[incr n] <= [expr {$::ccbp::MAXPAGES + 1}]} {
        set p [::ccbp::_next $lIt NextPage $lPgSt lOc 1]
        if {$lOc eq "end"} { break }
        if {$lOc ne "item"} { set lPgStop $lOc ; break }
        if {$n > $::ccbp::MAXPAGES} { set lPgStop cap ; break }
        set b [DboTclHelper_sMakeCString]
        catch {$p GetName $b}
        lappend doomed [list $p [DboTclHelper_sGetConstCharPtr $b]]
    }
    delete_DboSchematicPagesIter $lIt
    unset lIt
    $lPgSt -delete
    # Refuse BEFORE the first DeletePage. A short list would delete some pages
    # and answer "deleted N" -- a reply a client reads as success, after which it
    # generates into a design it believes is empty. Deleting nothing and saying
    # why is the only safe answer.
    if {$lPgStop ne "end"} {
        $lStatus -delete
        DboTclHelper_sReleaseAllCreatedPtrs
        return "ERR [::ccbp::_scanErr $lPgStop NextPage {the page} $::ccbp::MAXPAGES]\nNOTHING was deleted."
    }

    set done {} ; set failed {}
    foreach pn $doomed {
        lassign $pn p nm
        # DeletePage returns a DboState: a delete that does not raise can still
        # have failed, and must then not be reported as deleted.
        if {[catch {$lSch DeletePage $p} e]} {
            lappend failed "$nm ($e)"
        } elseif {![::ccbp::_stateOk $e]} {
            lappend failed "$nm (DeletePage state not OK)"
        } else { lappend done $nm }
    }
    set lMarkOk [::ccbp::_tryState {$lSch MarkModified}]
    # The save is what makes the deletion real, and a client generates into
    # this design next believing it is empty -- so its state is read, not
    # caught and forgotten (VERSION 14).
    set lSaved [::ccbp::_save $lSession $lDesign $lMarkOk]
    $lStatus -delete
    DboTclHelper_sReleaseAllCreatedPtrs
    set r "deleted [llength $done]"
    if {[llength $done]}   { append r ": [join $done {, }]" }
    if {[llength $failed]} { append r "\nFAILED [llength $failed]: [join $failed {; }]" }
    if {!$lSaved} { append r "\nclearpages: SAVE FAILED" }
    append r "\nRESULT deleted=[llength $done] fail=[expr {[llength $failed] + ($lSaved ? 0 : 1)}] saved=$lSaved"
    return $r
}

# {package part device} handles of PKGNAME in the library file LIBPATH, or {}
# when ANY step is missing (no library, no package, no part, no device, or a Tcl
# error on the way). The caller owns the handles only until the next
# sReleaseAllCreatedPtrs: they were obtained by handing in sMake* strings.
# pOnlyOne 0 accepts a package with more than one part or device and returns the
# first of each (TRI_CAP, which the user builds).
proc ::ccbp::_fetchPkgPartDev {pSession pLibPath pPkgName pStatus {pOnlyOne 1}} {
    if {[catch {
        set lLib [$pSession GetLib [DboTclHelper_sMakeCString $pLibPath] $pStatus]
        if {![::ccbp::_objOk $lLib]} { error "no library" }
        set lPkg [$lLib GetPackage [DboTclHelper_sMakeCString $pPkgName] $pStatus]
        if {![::ccbp::_objOk $lPkg]} { error "no package" }
        # Exactly one part and exactly one device: a second non-NULL item means
        # the package is not the plain R this generator was measured against.
        # Both advances go through ::ccbp::_next, because Capture answers NULL
        # for normal exhaustion AND for a failed advance: only a second advance
        # that ENDS normally proves there is exactly one. A failed second
        # advance leaves the count unverified, so the package is not usable.
        # Each iterator is deleted exactly ONCE on every path (a double free
        # kills Capture): the delete sits after its own catch, never inside it.
        set lIt [$lPkg NewPartsIter $pStatus]
        set lOut1 fail ; set lOut2 fail
        set lErr [catch {
            set lPart [::ccbp::_next $lIt NextPart $pStatus lOut1]
            if {$lOut1 eq "item" && $pOnlyOne} { ::ccbp::_next $lIt NextPart $pStatus lOut2 }
        } lMsg]
        delete_DboPackagePartsIter $lIt
        if {$lErr} { error $lMsg }
        if {$lOut1 ne "item"} { error "no part ($lOut1)" }
        if {$pOnlyOne && $lOut2 ne "end"} { error "part count not exactly one ($lOut2)" }
        set lIt [$lPkg NewDevicesIter $pStatus]
        set lOut1 fail ; set lOut2 fail
        set lErr [catch {
            set lDev [::ccbp::_next $lIt NextDevice $pStatus lOut1]
            if {$lOut1 eq "item" && $pOnlyOne} { ::ccbp::_next $lIt NextDevice $pStatus lOut2 }
        } lMsg]
        delete_DboPackageDevicesIter $lIt
        if {$lErr} { error $lMsg }
        if {$lOut1 ne "item"} { error "no device ($lOut1)" }
        if {$pOnlyOne && $lOut2 ne "end"} { error "device count not exactly one ($lOut2)" }
    }]} { return {} }
    return [list $lPkg $lPart $lDev]
}

proc ::ccbp::caparray {spec {footprint C0201} {gndnet VSS} {expect ""} {tricaplib ""}} {
    set chk [::ccbp::_checkDesign $expect]
    if {$chk ne ""} { return $chk }
    if {$tricaplib eq ""} { set tricaplib [file join $::ccbp::HOME TRI_CAP.OLB] }
    # ---- constants: A1 canvas (mils), layout grid (DB units = 1/100") ----
    # A1 landscape 841 x 594 mm = 33.110" x 23.386".  Was A4 (11693 x 8268)
    # until 2026-08-03; the user standardized every cap page on A1.
    set PAGE_W 33110 ; set PAGE_H 23386
    # A1-filling grid (user, 2026-08-03: "canvas is A1 but the array is
    # still A4-sized"): same 2.0" column pitch, 0.2" row pitch and 10-row
    # grouping as the approved A4 layout, extended to fill the canvas.
    # 15 cols: last ground rail x = 0.5+2*14+0.3 = 28.8", legend at 29.2".
    # 60 rows (VERSION 14: at most 900 caps per page; was 90 = 1350):
    # yLast = 140+20*59+20*5 = 1420 (14.2"), ground symbols ~14.5", well
    # inside the 23.386" height. MAXROWS is only the planner's initial value;
    # the real per-column capacity comes from ::ccbp::_rowsFor.
    set COLS 15 ; set MAXROWS 60
    set CAP [expr {$COLS * $MAXROWS}]           ;# 900 caps per page

    # Reply counters (see REPLY CONTRACT above).
    set nPlaced 0 ; set nSaved 0 ; set nWarn 0 ; set nFail 0

    set lSession $::DboSession_s_pDboSession
    catch {DboSession -this $lSession}          ;# re-wrap is an error the 2nd time; harmless
    set lStatus [DboState]
    set lDesign ""
    if {![catch {set lD [$lSession GetActiveDesign]}] && $lD ne "NULL" && $lD ne ""} { set lDesign $lD }
    if {$lDesign eq "" || $lDesign eq "NULL"} { catch {set lDesign [GetActivePMDesign]} }
    if {$lDesign eq "" || $lDesign eq "NULL"} { $lStatus -delete ; return "ABORT: no design open" }
    set lSch [$lDesign GetRootSchematic $lStatus]
    if {$lSch eq "" || $lSch eq "NULL"} { $lStatus -delete ; return "ABORT: no root schematic" }

    # ---- parse + validate the spec (no writes yet) ----
    set errs {}
    set nets {}
    array set groups {}
    array set totals {}
    array set gen {}
    set defFp [string trim $footprint]
    set ri 0
    foreach rec $spec {
        incr ri
        if {[llength $rec] < 4 || [llength $rec] > 6} { lappend errs "record $ri: need {net refdesStart qty value ?footprint? ?type?}, got {$rec}" ; continue }
        lassign $rec net ref qty val fp type
        set net [string trim $net] ; set ref [string trim $ref]
        set qty [string trim $qty] ; set val [string trim $val]
        set fp  [string trim $fp]
        # type is optional and defaults to CAP, so every pre-VERSION-10 spec
        # keeps its exact old meaning.
        set type [string toupper [string trim $type]]
        if {$type eq ""} { set type CAP }
        if {$type ne "CAP" && $type ne "TRI" && $type ne "RES"} { lappend errs "record $ri: type must be CAP, TRI or RES, got '$type'" ; continue }
        if {$fp eq ""} { set fp $defFp }
        if {$net eq ""} { lappend errs "record $ri: empty net name" ; continue }
        if {$val eq ""} { lappend errs "record $ri: empty value" ; continue }
        if {![string is integer -strict $qty] || $qty < 1} { lappend errs "record $ri: qty must be a positive integer, got '$qty'" ; continue }
        if {![regexp {^[A-Za-z][A-Za-z0-9_]*$} $ref]} {
            lappend errs "record $ri: refdes '$ref' must start with a letter and use only letters, digits and underscores" ; continue
        }
        if {[regexp {^(.*[^0-9])([0-9]+)$} $ref -> pre num]} {
            scan $num %d num                    ;# kill leading zeros before expr (octal trap)
        } else {
            set pre $ref ; set num ""           ;# prefix only: auto-number after the design scan
        }
        if {![info exists groups($net)]} { lappend nets $net ; set totals($net) 0 }
        # ★ type goes LAST on purpose: every existing
        #   `lassign $g pre num qty val fp`
        # in this proc keeps working unchanged, because lassign ignores extra
        # list elements. Only the places that actually need the type were
        # touched for VERSION 10.
        lappend groups($net) [list $pre $num $qty $val $fp $type]
        incr totals($net) $qty
    }

    # SUMMARY is a reserved page name (VERSION 14): a net called that would
    # share the summary page's name, and wantPages(SUMMARY) below would hide
    # the collision. Refused here, before any write.
    foreach net $nets {
        if {[string equal -nocase $net SUMMARY]} {
            lappend errs "net '$net' is reserved: SUMMARY is the summary page's name"
        }
    }
    # The ground net is written as a global on every page. Empty would shift
    # the caller's Tcl arguments, odd characters have no business in a net
    # name, and a ground net equal to a power net would short that rail to
    # ground (VERSION 14).
    if {$gndnet eq ""} {
        lappend errs "ground net is empty"
    } elseif {![regexp {^[A-Za-z0-9_.+/-]+$} $gndnet]} {
        lappend errs "ground net '$gndnet' may use only letters, digits and _ . + / -"
    } else {
        foreach net $nets {
            if {[string equal -nocase $net $gndnet]} {
                lappend errs "ground net '$gndnet' is also a power net in the spec ('$net')"
            }
        }
    }

    # page-count planner -- must agree exactly with the column builder below.
    # COLUMN BUILD (user, 2026-08-05): caps always fill a column top-to-bottom
    # and a change of EITHER value OR footprint starts a new column, so one
    # column is always one (value, footprint) pair and the page reads as a set
    # of labelled stacks. A column holds _rowsFor rows; a page holds COLS.
    array set wantPages {}
    array set netPages {}
    set wantPages(SUMMARY) "(summary)"
    foreach net $nets {
        # VERSION 10: the run key carries the TYPE too, and the rows-per-column
        # used to close a run is the run's OWN type (TRI holds 24, CAP 60).
        # Getting that wrong under-counts columns, which under-counts pages,
        # which silently drops caps off the end of the last page.
        set nCols 0 ; set runQty 0 ; set runKey "" ; set runRows $MAXROWS
        foreach g $groups($net) {
            lassign $g pre num qty val fp type
            set k "$val|$fp|$type"
            if {$runKey ne "" && $k ne $runKey} {
                incr nCols [expr {($runQty + $runRows - 1) / $runRows}]
                set runQty 0
            }
            set runKey $k
            set runRows [::ccbp::_rowsFor $type]
            incr runQty $qty
        }
        if {$runQty > 0} { incr nCols [expr {($runQty + $runRows - 1) / $runRows}] }
        set nPages [expr {($nCols + $COLS - 1) / $COLS}]
        if {$nPages < 1} { set nPages 1 }
        set netPages($net) $nPages
        for {set pg 0} {$pg < $nPages} {incr pg} {
            if {$pg == 0} { set pname $net } else { set pname "$net ([expr {$pg+1}])" }
            set wantPages($pname) $net
        }
    }

    # ---- scan existing pages: name collisions + design-wide refdes audit ----
    set pageNames {} ; set pageH {}
    set lIt [$lSch NewPagesIter $lStatus]
    set n 0
    set lPgStop end
    while {[incr n] <= [expr {$::ccbp::MAXPAGES + 1}]} {
        set p [::ccbp::_next $lIt NextPage $lStatus lOc]
        if {$lOc eq "end"} { break }
        if {$lOc eq "fail"} { set lPgStop fail ; break }
        if {$n > $::ccbp::MAXPAGES} { set lPgStop cap ; break }
        lappend pageH $p
        set b [DboTclHelper_sMakeCString]
        catch {$p GetName $b}
        lappend pageNames [DboTclHelper_sGetConstCharPtr $b]
    }
    delete_DboSchematicPagesIter $lIt
    unset lIt
    # A page list that is short because the scan stopped is not a page list.
    # BOTH guards below stand on it -- the page-name collision check here and
    # the design-wide refdes audit under it -- so a partial scan makes both
    # pass vacuously. File it as a validation error and let the ABORT below
    # refuse before the first write.
    if {$lPgStop ne "end"} {
        lappend errs [::ccbp::_scanErr $lPgStop NextPage "the existing-page" $::ccbp::MAXPAGES]
    }
    foreach pname [array names wantPages] {
        if {[lsearch -exact $pageNames $pname] >= 0} { lappend errs "page '$pname' already exists" }
    }

    # full existing-refdes set + per-prefix max number (for auto-numbering)
    array set exist {}
    array set maxn {}
    set lPtStop end
    foreach p $pageH {
        set it2 [$p NewPartInstsIter $lStatus]
        set k 0
        while {[incr k] <= [expr {$::ccbp::MAXPARTS + 1}]} {
            set inst [::ccbp::_next $it2 NextPartInst $lStatus lOc]
            if {$lOc eq "end"} { break }
            if {$lOc eq "fail"} { set lPtStop fail ; break }
            if {$k > $::ccbp::MAXPARTS} { set lPtStop cap ; break }
            set rb [DboTclHelper_sMakeCString]
            catch {$inst GetReferenceDesignator $rb}
            set rd [DboTclHelper_sGetConstCharPtr $rb]
            set exist($rd) 1
            if {[regexp {^(.*[^0-9])([0-9]+)$} $rd -> ep en]} {
                scan $en %d en
                if {![info exists maxn($ep)] || $en > $maxn($ep)} { set maxn($ep) $en }
            }
        }
        delete_DboPagePartInstsIter $it2
        unset it2
        if {$lPtStop ne "end"} { break }
    }
    # `exist` is the set the duplicate-refdes guard is checked against and
    # `maxn` is what auto-numbering chains from. A short scan makes the guard
    # pass on refdes that ARE in the design, and restarts auto-numbering at 1
    # on top of them -- so a partial scan must abort, not proceed.
    if {$lPtStop ne "end"} {
        lappend errs [::ccbp::_scanErr $lPtStop NextPartInst "the existing-refdes" $::ccbp::MAXPARTS]
    }

    # assign auto-numbered groups (design max + 1, chaining across records),
    # then check duplicates: inside the spec AND against the design
    set autoinfo {}
    set clash {}
    array set nextauto {}
    foreach net $nets {
        set newgroups {}
        foreach g $groups($net) {
            # ★ This block REBUILDS each group record, so it is the one place
            # where "append new fields at the end and lassign ignores them" does
            # NOT hold. Measured 2026-08-06: forgetting `type` here dropped it
            # silently -- 30 TRI caps were placed as ordinary CAP NP, with the
            # right count and the right refdes, and the only visible symptom was
            # a column count of 3 instead of 4. Any future field must be added
            # to BOTH the lassign and the lappend below.
            lassign $g pre num qty val fp type
            if {$num eq ""} {
                if {![info exists nextauto($pre)]} {
                    if {[info exists maxn($pre)]} { set nextauto($pre) [expr {$maxn($pre) + 1}] } else { set nextauto($pre) 1 }
                }
                set num $nextauto($pre)
                set nextauto($pre) [expr {$num + $qty}]
                lappend autoinfo "$net: auto refdes $pre$num-$pre[expr {$num + $qty - 1}] ($fp, $val, $type)"
            }
            lappend newgroups [list $pre $num $qty $val $fp $type]
            for {set i 0} {$i < $qty} {incr i} {
                set rd "$pre[expr {$num + $i}]"
                if {[info exists gen($rd)]} { lappend errs "duplicate refdes inside spec: $rd" } else { set gen($rd) 1 }
                if {[info exists exist($rd)]} { lappend clash $rd }
            }
        }
        set groups($net) $newgroups
    }
    if {[llength $clash]} { lappend errs "refdes already used in design: [lsort -dictionary [lsort -unique $clash]]" }

    if {[llength $errs]} {
        $lStatus -delete
        DboTclHelper_sReleaseAllCreatedPtrs
        return "ABORT (design untouched):\n - [join $errs "\n - "]"
    }

    # ---- probe the library once, so a bad library aborts before any write ----
    set lLibDir [::ccbp::libDir]
    if {$lLibDir eq ""} {
        $lStatus -delete ; DboTclHelper_sReleaseAllCreatedPtrs
        # LIBWHY carries WHICH step failed. "not found" alone sends the reader
        # looking for a missing file when the real answer may be that the
        # library tree was found and REFUSED for being the wrong release.
        set lWhy "no reason recorded"
        catch {set lWhy $::ccbp::LIBWHY}
        return "ABORT: Capture library directory not resolved -- $lWhy"
    }
    set lLib [$lSession GetLib [DboTclHelper_sMakeCString [file join $lLibDir Discrete.olb]] $lStatus]
    set lPkg [$lLib GetPackage [DboTclHelper_sMakeCString {CAP NP}] $lStatus]
    if {$lPkg eq "" || $lPkg eq "NULL"} { $lStatus -delete ; DboTclHelper_sReleaseAllCreatedPtrs ; return "ABORT: package 'CAP NP' not found in $lLibDir/Discrete.olb" }
    set lCs [$lSession GetLib [DboTclHelper_sMakeCString [file join $lLibDir capsym.olb]] $lStatus]
    set lPortSym [$lCs GetPortSymbol   [DboTclHelper_sMakeCString {PORTRIGHT-R}] $lStatus]
    set lGndSym  [$lCs GetGlobalSymbol [DboTclHelper_sMakeCString {GND_EARTH}]  $lStatus]
    if {$lPortSym eq "" || $lPortSym eq "NULL" || $lGndSym eq "" || $lGndSym eq "NULL"} {
        $lStatus -delete ; DboTclHelper_sReleaseAllCreatedPtrs
        return "ABORT: PORTRIGHT-R / GND_EARTH not found in capsym.olb"
    }
    # Feed-through library, probed only when the spec actually asks for it, and
    # BEFORE the first write so a missing .OLB costs nothing.
    set hasTri 0
    foreach net $nets {
        foreach g $groups($net) {
            if {[lindex $g 5] eq "TRI"} { set hasTri 1 ; break }
        }
        if {$hasTri} { break }
    }
    if {$hasTri} {
        if {![file exists $tricaplib]} {
            $lStatus -delete ; DboTclHelper_sReleaseAllCreatedPtrs
            return "ABORT: type TRI requested but the library file was not found: $tricaplib"
        }
        set lTLib [$lSession GetLib [DboTclHelper_sMakeCString $tricaplib] $lStatus]
        set lTPkg ""
        if {$lTLib ne "" && $lTLib ne "NULL"} {
            set lTPkg [$lTLib GetPackage [DboTclHelper_sMakeCString {TRI_CAP}] $lStatus]
        }
        if {$lTPkg eq "" || $lTPkg eq "NULL"} {
            $lStatus -delete ; DboTclHelper_sReleaseAllCreatedPtrs
            return "ABORT: package 'TRI_CAP' not found in $tricaplib"
        }
        # The package alone is not enough: the library is the user's own, and one
        # without a part or a device would only show up as failed placements after
        # the SUMMARY page is already saved.
        if {[llength [::ccbp::_fetchPkgPartDev $lSession $tricaplib TRI_CAP $lStatus 0]] != 3} {
            $lStatus -delete ; DboTclHelper_sReleaseAllCreatedPtrs
            return "ABORT (design untouched): package 'TRI_CAP' (part/device) not usable in $tricaplib"
        }
    }

    # Ground resistor (RES): Discrete.olb's R. Probed ONLY when the spec asks
    # for it, and fully -- package, part AND device -- BEFORE the first write, so
    # a library without a usable R costs nothing. A spec without RES never
    # touches R (a Discrete.olb that lacks it is fine for capacitors).
    set hasRes 0
    foreach net $nets {
        foreach g $groups($net) {
            if {[lindex $g 5] eq "RES"} { set hasRes 1 ; break }
        }
        if {$hasRes} { break }
    }
    if {$hasRes} {
        set lRProbe [::ccbp::_fetchPkgPartDev $lSession [file join $lLibDir Discrete.olb] R $lStatus]
        if {[llength $lRProbe] != 3} {
            $lStatus -delete ; DboTclHelper_sReleaseAllCreatedPtrs
            return "ABORT (design untouched): package 'R' (part/device) not usable in $lLibDir/Discrete.olb"
        }
    }

    # ★ MEMORY DISCIPLINE -- read this before touching the loop below.
    # sMake* allocations are raw C++ with no GC, and this proc makes ~3 per cap
    # (CPoint + name CString + refdes CString). Holding them all until one
    # release at the very end is what KILLED Capture on 2026-08-05: 900 caps in
    # one request was fine, 1450 in one request took the process down. So the
    # working set is now released ONCE PER PAGE, and everything that is an
    # sMake* allocation -- or a handle obtained by passing one -- is re-fetched
    # at the top of each page. NOTHING allocated before the release may be used
    # after it. Do not hoist these back out of the loop.
    # (And never mix per-item sDelete* with sReleaseAllCreatedPtrs: that is a
    # double free, which crashed Capture on 2026-08-03.)

    # Caps and resistors are counted apart: the SUMMARY header says "caps" for
    # the first and adds "resistors" only when there are some.
    set totalAll 0 ; set totalRes 0
    foreach net $nets {
        incr totalAll $totals($net)
        foreach g $groups($net) {
            if {[lindex $g 5] eq "RES"} { incr totalRes [lindex $g 2] }
        }
    }
    set totalCaps [expr {$totalAll - $totalRes}]

    # ---- SUMMARY page (created FIRST so it is page 1) ----
    # Tree shape the user asked for:
    #   Power Net Name
    #   |- C0201
    #     |- 0.01u x200 (C1~C200)
    # Grouped by footprint (first appearance), then by value within it. The
    # refdes range is computed from the ACTUAL group numbering: when a
    # (footprint,value) pair is spread over non-adjacent groups the ranges are
    # listed separately rather than collapsed into one misleading min~max.
    set sumLines {}
    foreach net $nets {
        # Net total: parallel caps add. Groups whose value cannot be parsed are
        # COUNTED AND REPORTED, never treated as 0 -- a total that quietly omits
        # part of the net is worse than no total at all.
        # Only CAP and TRI groups are capacitance. A resistor value ("10K", "1M",
        # "100") can read as farads, so resistors are excluded BY TYPE, never by
        # a parse failure. A net with no CAP/TRI group has no total to show.
        set netF 0.0 ; set netBad 0 ; set netCapGroups 0
        foreach g $groups($net) {
            lassign $g pre num qty val fp gtype
            if {$gtype eq "RES"} { continue }
            incr netCapGroups
            set f [::ccbp::_parseFarads $val]
            if {$f eq ""} { incr netBad ; continue }
            set netF [expr {$netF + $f * $qty}]
        }
        if {$netCapGroups > 0} {
            set netHdr "$net    total = [::ccbp::_fmtFarads $netF]"
        } else {
            set netHdr $net
        }
        if {$netBad > 0} { append netHdr "  \[WARN\] $netBad group(s) with unreadable value NOT counted" }
        lappend sumLines $netHdr
        set fpOrder {}
        array unset byFp
        foreach g $groups($net) {
            lassign $g pre num qty val fp
            if {[lsearch -exact $fpOrder $fp] < 0} { lappend fpOrder $fp ; set byFp($fp) {} }
            lappend byFp($fp) $g
        }
        foreach fp $fpOrder {
            lappend sumLines "|- $fp"
            set vOrder {}
            array unset byVal
            array unset vShowOf
            array unset vTypeOf
            foreach g $byFp($fp) {
                lassign $g pre num qty val fpx gtype
                if {$gtype eq ""} { set gtype CAP }
                # Key on value AND type: the same value in the same footprint can
                # legitimately exist as both an ordinary and a feed-through cap,
                # and collapsing them into one line would hide that. The display
                # text is kept in a parallel array rather than split back out of
                # the key, because a value is free-form text and may contain the
                # separator.
                set vk "$val\x00$gtype"
                if {[lsearch -exact $vOrder $vk] < 0} {
                    lappend vOrder $vk ; set byVal($vk) {}
                    set vShowOf($vk) $val ; set vTypeOf($vk) $gtype
                }
                lappend byVal($vk) $g
            }
            foreach val $vOrder {
                set tot 0 ; set ranges {}
                foreach g $byVal($val) {
                    lassign $g pre num qty v2 f2
                    incr tot $qty
                    set lo "$pre$num" ; set hi "$pre[expr {$num + $qty - 1}]"
                    # merge with the previous range when they are contiguous
                    if {[llength $ranges]} {
                        set last [lindex $ranges end]
                        if {[lindex $last 2] + 1 == $num} {
                            lset ranges end [list [lindex $last 0] [lindex $last 1] [expr {$num + $qty - 1}]]
                            continue
                        }
                    }
                    lappend ranges [list $pre $num [expr {$num + $qty - 1}]]
                }
                set rtxt {}
                foreach r $ranges {
                    lassign $r p a b
                    lappend rtxt "$p$a~$p$b"
                }
                set vTag [::ccbp::_tagFor $vTypeOf($val)]
                lappend sumLines "  |- $vShowOf($val)$vTag x$tot ([join $rtxt {, }])"
            }
        }
    }

    # Layout with EXPLICIT bounds. Text that runs off an A1 sheet is invisible,
    # not an error, so the geometry is computed rather than hoped for.
    set SUM_X0 0.50 ; set SUM_Y0 0.50 ; set SUM_DY 0.25
    set SUM_COLW 6.20
    set sumMaxRows [expr {int(($PAGE_H/1000.0 - $SUM_Y0 - 0.60) / $SUM_DY)}]
    set sumMaxCols [expr {int(($PAGE_W/1000.0 - $SUM_X0 - 0.40) / $SUM_COLW)}]
    if {$sumMaxRows < 1} { set sumMaxRows 1 }
    if {$sumMaxCols < 1} { set sumMaxCols 1 }
    set sumPerPage [expr {$sumMaxRows * $sumMaxCols}]

    set sumTitle "SUMMARY  ([llength $nets] nets, $totalCaps caps)"
    if {$totalRes > 0} { set sumTitle "SUMMARY  ([llength $nets] nets, $totalCaps caps, $totalRes resistors)" }

    set report {}
    set sumTotal [llength $sumLines]
    set sumPageIdx 0
    for {set off 0} {$off < $sumTotal} {incr off $sumPerPage} {
        set chunk [lrange $sumLines $off [expr {$off + $sumPerPage - 1}]]
        incr sumPageIdx
        if {$sumPageIdx == 1} { set spName "SUMMARY" } else { set spName "SUMMARY ($sumPageIdx)" }
        set sp ""
        catch {set sp [$lSch NewPage $lStatus [DboTclHelper_sMakeCString $spName]]}
        if {![::ccbp::_objOk $sp]} { lappend report "$spName: NewPage FAILED" ; incr nFail ; continue }
        # page size: each failed setter is one fail (REPLY CONTRACT)
        set sfPs 0
        # void per Cadence's Capture Tcl application note (DboPage, no "returns DboState"): Tcl error only
        if {[catch {$sp SetPageWidth $PAGE_W}]}  { incr sfPs }
        if {[catch {$sp SetPageHeight $PAGE_H}]} { incr sfPs }
        if {$sfPs > 0} {
            lappend report "\[WARN\] $spName: setters failed port=0 global=0 ref=0 value=0 footprint=0 pagesize=$sfPs"
            incr nFail $sfPs
        }
        set lMarkOk [::ccbp::_tryState {$sp MarkModified}]
        if {[::ccbp::_save $lSession $lDesign $lMarkOk]} { incr nSaved } else {
            lappend report "$spName: SAVE FAILED (summary)" ; incr nFail
        }

        set placedTxt 0 ; set clipped 0 ; set textFail 0
        # Focus is checked before OPage and before every PlaceText: all of
        # them act on the Project Manager's design, not on lDesign.
        set lost 0
        if {![::ccbp::_focusGate $expect lost]} {
            # reported below, once, with the other focus losses
        } elseif {[catch {OPage SCHEMATIC1 $spName} e]} {
            lappend report "\[WARN\] $spName: OPage FAILED ($e) -- summary page created but NO TEXT written.\
Usually means the target design is not the active one in the Project Manager,\
or its root schematic is not named SCHEMATIC1."
            incr nFail
        } else {
            if {[::ccbp::_focusGate $expect lost]} {
                if {[catch {PlaceText 0.50 0.20 6.00 0.38 $sumTitle}]} { incr textFail }
            }
            set i 0
            foreach line $chunk {
                set col [expr {$i / $sumMaxRows}]
                set row [expr {$i % $sumMaxRows}]
                incr i
                set tx [expr {$SUM_X0 + $SUM_COLW * $col}]
                set ty [expr {$SUM_Y0 + $SUM_DY * $row}]
                # never write outside the sheet
                if {$tx + $SUM_COLW > $PAGE_W/1000.0 || $ty + $SUM_DY > $PAGE_H/1000.0} {
                    incr clipped ; continue
                }
                if {![::ccbp::_focusGate $expect lost]} { break }
                if {[catch {PlaceText [format %.2f $tx] [format %.2f $ty] \
                                      [format %.2f [expr {$tx + $SUM_COLW - 0.20}]] \
                                      [format %.2f [expr {$ty + 0.18}]] $line}]} {
                    incr clipped
                } else { incr placedTxt }
            }
            if {[::ccbp::_save $lSession $lDesign]} { incr nSaved } else {
                lappend report "$spName: SAVE FAILED (summary)" ; incr nFail
            }
        }
        if {$lost} { lappend report "\[WARN\] $spName: OPage FAILED (focus)" ; incr nFail }
        if {$textFail} { lappend report "\[WARN\] $spName: text failed $textFail" ; incr nWarn $textFail }
        incr nWarn $clipped
        # ★ ASCII ONLY in runtime output. `source` decodes this file with the
        # SYSTEM codepage (Big5 on a Traditional Chinese Windows), not UTF-8, so
        # any non-ASCII literal comes back mangled over the bridge -- measured
        # 2026-08-05, the Chinese version of these very lines arrived as
        # "<n> 銵æ閬". Comments are safe
        # (never emitted); STRINGS THAT GET RETURNED MUST BE ASCII, and so must
        # any marker a caller pattern-matches on.
        set note "$spName: $placedTxt summary lines, layout ${sumMaxCols}col x ${sumMaxRows}row, A1, saved"
        if {$clipped} { append note "  \[WARN\] $clipped line(s) fell outside the sheet and were NOT written" }
        lappend report $note
        DboTclHelper_sReleaseAllCreatedPtrs
    }
    if {$sumPageIdx > 1} {
        lappend report "SUMMARY: $sumTotal lines exceed the $sumPerPage-per-page capacity, split across $sumPageIdx pages"
    }

    # ---- build: one page set per net ----
    foreach net $nets {
        # flatten to {refdes value fp} -- PLAIN STRINGS ONLY. CStrings are made
        # per page, because the per-page release invalidates every sMake*.
        set seq {}
        foreach g $groups($net) {
            lassign $g pre num qty val fp type
            for {set i 0} {$i < $qty} {incr i} {
                # type is element 3; everything downstream that reads only
                # {rd val fp} is unaffected.
                lappend seq [list "$pre[expr {$num+$i}]" $val $fp $type]
            }
        }

        # ---- COLUMN BUILD ----
        # Fill each column top-to-bottom; a change of value OR footprint starts
        # a new column, so every column is one (value, footprint) pair. Pages
        # take COLS columns each. This replaced the old row-major fill on
        # 2026-08-05 at the user's request -- one stack per part type is what
        # makes the page readable, and it is also what makes the top-right
        # legend's first/last refdes meaningful.
        set pageCols {}
        set columns {} ; set cur {} ; set curKey ""
        foreach e $seq {
            # VERSION 10: a change of TYPE also starts a new column, and the
            # column's height limit is that type's own capacity. Both matter --
            # one column can only have one rail gap and one row pitch.
            set etype [lindex $e 3]
            if {$etype eq ""} { set etype CAP }
            set k "[lindex $e 1]|[lindex $e 2]|$etype"
            set lim [::ccbp::_rowsFor $etype]
            if {[llength $cur] > 0 && ($k ne $curKey || [llength $cur] >= $lim)} {
                lappend columns $cur ; set cur {}
            }
            lappend cur $e ; set curKey $k
        }
        if {[llength $cur]} { lappend columns $cur }
        for {set i 0} {$i < [llength $columns]} {incr i $COLS} {
            lappend pageCols [lrange $columns $i [expr {$i+$COLS-1}]]
        }

        set pg 0
        foreach cols $pageCols {
            if {$pg == 0} { set pname $net } else { set pname "$net ([expr {$pg+1}])" }
            incr pg
            set colsUsed [llength $cols]
            set cTotal 0
            foreach col $cols { incr cTotal [llength $col] }

            # ★ per-page re-fetch: everything below is either an sMake*
            # allocation or was obtained by handing one in, so it must be
            # rebuilt after the previous page's release.
            set lLib [$lSession GetLib [DboTclHelper_sMakeCString [file join [::ccbp::libDir] Discrete.olb]] $lStatus]
            set lPkg [$lLib GetPackage [DboTclHelper_sMakeCString {CAP NP}] $lStatus]
            set it [$lPkg NewPartsIter $lStatus]
            set lPart [$it NextPart $lStatus]
            delete_DboPackagePartsIter $it
            unset it
            set it [$lPkg NewDevicesIter $lStatus]
            set lDev [$it NextDevice $lStatus]
            delete_DboPackageDevicesIter $it
            unset it
            set lCs [$lSession GetLib [DboTclHelper_sMakeCString [file join [::ccbp::libDir] capsym.olb]] $lStatus]
            set lPortSym [$lCs GetPortSymbol   [DboTclHelper_sMakeCString {PORTRIGHT-R}] $lStatus]
            set lGndSym  [$lCs GetGlobalSymbol [DboTclHelper_sMakeCString {GND_EARTH}]  $lStatus]
            set lPkgC [DboTclHelper_sMakeCString {CAP NP}]
            set lGndC [DboTclHelper_sMakeCString $gndnet]
            # ★ per-page re-fetch for the feed-through part too, and ONLY when
            # this page actually has a TRI column -- an unused GetLib per page
            # would allocate for nothing.
            set pageHasTri 0
            foreach col $cols {
                if {[lindex [lindex $col 0] 3] eq "TRI"} { set pageHasTri 1 ; break }
            }
            set lPartT "" ; set lDevT "" ; set lPkgTC ""
            if {$pageHasTri} {
                set lTLib [$lSession GetLib [DboTclHelper_sMakeCString $tricaplib] $lStatus]
                set lTPkg [$lTLib GetPackage [DboTclHelper_sMakeCString {TRI_CAP}] $lStatus]
                set it [$lTPkg NewPartsIter $lStatus]
                set lPartT [$it NextPart $lStatus]
                delete_DboPackagePartsIter $it
                unset it
                set it [$lTPkg NewDevicesIter $lStatus]
                set lDevT [$it NextDevice $lStatus]
                delete_DboPackageDevicesIter $it
                unset it
                set lPkgTC [DboTclHelper_sMakeCString {TRI_CAP}]
            }
            # ★ and for the ground resistor's R, again only on a page that has a
            # RES column. A failed fetch here is NOT an abort: the design already
            # has pages in it. It is a run failure (fail=), the RES parts of this
            # page are not placed (each counted in fails=), the rest carries on.
            set pageHasRes 0
            foreach col $cols {
                if {[lindex [lindex $col 0] 3] eq "RES"} { set pageHasRes 1 ; break }
            }
            set lPartR "" ; set lDevR "" ; set lPkgR "" ; set resFetchOk 1
            if {$pageHasRes} {
                set lRH [::ccbp::_fetchPkgPartDev $lSession [file join [::ccbp::libDir] Discrete.olb] R $lStatus]
                if {[llength $lRH] == 3} {
                    lassign $lRH lRPkgObj lPartR lDevR
                    set lPkgR [DboTclHelper_sMakeCString {R}]
                } else {
                    set resFetchOk 0
                    incr nFail
                    lappend report "$pname: package 'R' (part/device) could not be fetched -- RES parts on this page NOT placed"
                }
            }
            array unset vCarr ; array set vCarr {}      ;# value  -> CString, this page only
            array unset fpCarr ; array set fpCarr {}    ;# footprint -> CString, this page only

            set page ""
            catch {set page [$lSch NewPage $lStatus [DboTclHelper_sMakeCString $pname]]}
            if {![::ccbp::_objOk $page]} { lappend report "$pname: NewPage FAILED, page skipped" ; incr nFail ; continue }
            # failed setter calls on this page (REPLY CONTRACT: each one is a fail)
            set sfPort 0 ; set sfGlobal 0 ; set sfRef 0 ; set sfVal 0 ; set sfFp 0 ; set sfPs 0
            # void per Cadence's Capture Tcl application note (DboPage, no "returns DboState"): Tcl error only
            if {[catch {$page SetPageWidth $PAGE_W}]}  { incr sfPs }
            if {[catch {$page SetPageHeight $PAGE_H}]} { incr sfPs }

            # place column by column; remember each column's depth AND its type
            # (the type decides the rail gap and the row pitch used by the wire
            # pass below, so it has to survive past this loop)
            set colRows {} ; set colTypes {}
            set placed 0 ; set fails 0
            set c 0
            foreach col $cols {
                lappend colRows [llength $col]
                set ctype [lindex [lindex $col 0] 3]
                if {$ctype eq ""} { set ctype CAP }
                lappend colTypes $ctype
                set r 0
                foreach e $col {
                    lassign $e rd val fp
                    if {![info exists vCarr($val)]}  { set vCarr($val)  [DboTclHelper_sMakeCString $val] }
                    if {![info exists fpCarr($fp)]}  { set fpCarr($fp)  [DboTclHelper_sMakeCString $fp] }
                    set vC  $vCarr($val)
                    set fpC $fpCarr($fp)
                    set y [::ccbp::_rowYFor $ctype $r]
                    # TRI is rot 0 with its origin AT the row y: both pins of a
                    # side sit on one rail (their y offsets depend on the symbol,
                    # see PART TYPES), so a single vertical wire per side catches
                    # IN+OUT (left) and G_1+G_2 (right).
                    lassign [::ccbp::_placeFor $ctype $c $y] px py rot
                    set loc [DboTclHelper_sMakeCPoint $px $py]
                    if {$ctype eq "TRI"} {
                        set usePkg $lPkgTC ; set usePart $lPartT ; set useDev $lDevT
                    } elseif {$ctype eq "RES"} {
                        if {!$resFetchOk} { incr fails ; incr r ; continue }
                        set usePkg $lPkgR ; set usePart $lPartR ; set useDev $lDevR
                    } else {
                        set usePkg $lPkgC  ; set usePart $lPart  ; set useDev $lDev
                    }
                    set inst ""
                    if {[catch {set inst [$page NewPlacedInst $lStatus [DboTclHelper_sMakeCString $rd] $usePkg $usePart $useDev $loc $rot]}] \
                            || $inst eq "" || $inst eq "NULL"} { incr fails ; incr r ; continue }
                    incr placed
                    if {![::ccbp::_tryState {$inst SetReference [DboTclHelper_sMakeCString $rd]}]} { incr sfRef }
                    if {![::ccbp::_tryState {$inst SetPartValue $vC}]} { incr sfVal }
                    if {![::ccbp::_tryState {$inst SetPCBFootprint $fpC}]} {
                        # TRI instances answer SetPCBFootprint with Invalid
                        # method; the property route works for both types.
                        # Only BOTH failing is a failure.
                        if {![::ccbp::_tryState {$inst SetUserPropStringValue [DboTclHelper_sMakeCString {PCB Footprint}] $fpC}]} {
                            incr sfFp
                        }
                    }
                    catch {$inst MarkModified}
                    incr r
                }
                incr c
            }

            # the port carries the NET name on every page -- that is what ties
            # the spill pages into one net
            if {![::ccbp::_tryObj {$page NewPort $lStatus [DboTclHelper_sMakeCString $net] $lPortSym [DboTclHelper_sMakeCPoint 20 100]}]} {
                incr sfPort
            }
            for {set c 0} {$c < $colsUsed} {incr c} {
                set ct [lindex $colTypes $c]
                set rM [expr {[lindex $colRows $c] - 1}]
                set yLastC [::ccbp::_rowYFor $ct $rM]
                set gap [::ccbp::_railGapFor $ct]
                set yG [expr {$yLastC + [::ccbp::_gndDropFor $ct]}]
                # GND_EARTH hot spot = origin + (20,0), so the origin sits 20 to
                # the left of the ground rail. For CAP (gap 30) this is exactly
                # the pre-VERSION-10 expression, 50+200c+10.
                if {![::ccbp::_tryObj {$page NewGlobal $lStatus $lGndC $lGndSym [DboTclHelper_sMakeCPoint [expr {50 + 200*$c + $gap - 20}] $yG]}]} {
                    incr sfGlobal
                }
            }
            set sfAll [expr {$sfPort + $sfGlobal + $sfRef + $sfVal + $sfFp + $sfPs}]
            if {$sfAll > 0} {
                lappend report "\[WARN\] $pname: setters failed port=$sfPort global=$sfGlobal ref=$sfRef value=$sfVal footprint=$sfFp pagesize=$sfPs"
                incr nFail $sfAll
            }
            set lMarkOk [::ccbp::_tryState {$page MarkModified}]
            # save BEFORE wires: crash loses wires only
            if {[::ccbp::_save $lSession $lDesign $lMarkOk]} { incr nSaved } else {
                lappend report "$pname: SAVE FAILED (after parts)" ; incr nFail
            }

            # ---- wires + labels through the user-action layer (INCHES) ----
            # Every OPage / PlaceWire / PlaceText below first checks that the
            # Project Manager's active design is still `expect`; once it is not,
            # nothing more is drawn on this page (reported once, as a fail).
            set wireOK 0 ; set wireFail 0 ; set textFail 0
            set lost 0
            if {![::ccbp::_focusGate $expect lost]} {
                # reported below, with any focus lost mid-page
            } elseif {[catch {OPage SCHEMATIC1 $pname} e]} {
                # ★ This is NOT a cosmetic failure: the caps are placed but no
                # wires exist, so the page looks populated and has ZERO
                # connectivity. Measured 2026-08-05: OPage answers
                # "Page doesn't Exist" when the target design is not the one the
                # Project Manager has focus on, even though the page really is
                # there. Callers must treat ⚠ as failure, not as a note.
                lappend report "\[WARN\] $pname: OPage FAILED ($e).\
Parts were placed but NO WIRES were drawn -- this page has no connectivity.\
Cause: the target design is probably not the active one in the Project Manager,\
or its root schematic is not named SCHEMATIC1.\
Fix: make it active (or create it via File > New > Design) and re-run; the page\
already exists, so delete it first."
                incr nFail
            } else {
                if {$colsUsed > 1 && [::ccbp::_focusGate $expect lost]} {
                    set xr [format %.2f [expr {(50 + 200*($colsUsed-1))/100.0}]]
                    if {[catch {PlaceWire 0.50 1.10 $xr 1.10}]} { incr wireFail } else { incr wireOK }
                }
                for {set c 0} {$c < $colsUsed} {incr c} {
                    set ct [lindex $colTypes $c]
                    set rM [expr {[lindex $colRows $c] - 1}]
                    set yLastC [::ccbp::_rowYFor $ct $rM]
                    set gap [::ccbp::_railGapFor $ct]
                    set xl [format %.2f [expr {(50 + 200*$c)/100.0}]]
                    set xg [format %.2f [expr {(50 + 200*$c + $gap)/100.0}]]
                    # TRI pins sit BELOW the row's origin (+10/+30 or +20/+40,
                    # depending on the symbol), so both of its rails have to run
                    # past the LAST pin, not just to the last origin (that is what
                    # the +50 / +80 offsets and the 2.00 top are).
                    set yB [format %.2f [expr {($yLastC + [::ccbp::_powerWireBotOffFor $ct])/100.0}]]
                    set gTop [::ccbp::_gndWireTopFor $ct]
                    set yG [format %.2f [expr {($yLastC + [::ccbp::_gndDropFor $ct])/100.0}]]
                    if {[::ccbp::_focusGate $expect lost]} {
                        if {[catch {PlaceWire $xl 1.10 $xl $yB}]} { incr wireFail } else { incr wireOK }
                    }
                    if {[::ccbp::_focusGate $expect lost]} {
                        if {[catch {PlaceWire $xg $gTop $xg $yG}]} { incr wireFail } else { incr wireOK }
                    }
                }
                if {[::ccbp::_focusGate $expect lost]} {
                    if {[catch {PlaceText 0.50 0.35 2.50 0.50 $pname}]} { incr textFail }
                }
                # ---- top-right legend: one line per (value, footprint) ----
                # ★ Built from the caps IN REFDES ORDER, not in layout order.
                # It used to walk `cols`, which after the column split visits
                # C1, C16, C31 ... so the "last" refdes it reported was whatever
                # the traversal happened to end on -- the range was wrong even
                # though the count was right (user report, 2026-08-05). Walking
                # the flat page list keeps first/last honest, and the count is
                # cross-checked against the placement tally below.
                set flat {}
                foreach col $cols { foreach e $col { lappend flat $e } }
                set flat [lsort -command ::ccbp::_byRefdes $flat]
                set korder {}
                array unset vt ; array set vt {}
                foreach e $flat {
                    lassign $e rd val fp etype
                    if {$etype eq ""} { set etype CAP }
                    set key "$val|$fp|$etype"
                    if {![info exists vt($key)]} {
                        set vt($key) [list 1 $rd $rd $val $fp $etype]
                        lappend korder $key
                    } else {
                        lassign $vt($key) cnt f l v0 f0 t0
                        set vt($key) [list [expr {$cnt+1}] $f $rd $v0 $f0 $t0]
                    }
                }
                set ty 0.35
                set legendTotal 0
                foreach key $korder {
                    lassign $vt($key) cnt f l v0 f0 t0
                    incr legendTotal $cnt
                    # Marker is ASCII, like every other string that leaves this
                    # file. Ordinary caps keep the exact pre-VERSION-10 wording.
                    set tag [::ccbp::_tagFor $t0]
                    set line "$v0 ($f0)$tag x$cnt ($f-$l)"
                    set ty2 [format %.2f [expr {$ty + 0.15}]]
                    if {[::ccbp::_focusGate $expect lost]} {
                        if {[catch {PlaceText 29.20 [format %.2f $ty] 33.00 $ty2 $line}]} { incr textFail }
                    }
                    set ty [expr {$ty + 0.25}]
                }
                # total line, and a loud marker if it ever disagrees with what
                # was actually placed -- a silently wrong count is the bug we
                # just fixed, so it gets an assertion rather than trust.
                set ty2 [format %.2f [expr {$ty + 0.15}]]
                set totLine "TOTAL x$legendTotal"
                if {$legendTotal != $placed} { append totLine "  (WARNING: placed $placed)" }
                if {[::ccbp::_focusGate $expect lost]} {
                    if {[catch {PlaceText 29.20 [format %.2f $ty] 33.00 $ty2 $totLine}]} { incr textFail }
                }
                if {$legendTotal != $placed} {
                    lappend report "\[WARN\] $pname: legend total $legendTotal != placed $placed"
                    incr nWarn
                }
                if {[::ccbp::_save $lSession $lDesign]} { incr nSaved } else {
                    lappend report "$pname: SAVE FAILED (after wires)" ; incr nFail
                }
            }
            if {$lost} { lappend report "\[WARN\] $pname: OPage FAILED (focus)" ; incr nFail }
            if {$textFail} { lappend report "\[WARN\] $pname: text failed $textFail" ; incr nWarn $textFail }
            lappend report "$pname: placed $placed/$cTotal (fails=$fails), wires ok=$wireOK fail=$wireFail, cols=$colsUsed (column-build), A1, saved"
            incr nPlaced $placed
            incr nWarn [expr {$fails + $wireFail}]

            # ★ bound the working set: drop this page's ~3-per-cap allocations
            # before starting the next one. Everything above is re-fetched at
            # the top of the next iteration; nothing allocated here is read
            # after this line.
            DboTclHelper_sReleaseAllCreatedPtrs
        }
        if {$pg > 1} {
            # "caps" stays word for word unless the net has resistors, which are
            # parts but not caps.
            set noun caps
            foreach g $groups($net) { if {[lindex $g 5] eq "RES"} { set noun parts ; break } }
            lappend report "$net: total [llength $seq] $noun across $pg pages, one port '$net' on each"
        }
    }

    $lStatus -delete
    DboTclHelper_sReleaseAllCreatedPtrs
    # Always the LAST line (REPLY CONTRACT). A reply without it is read as a
    # failure by a client, so a run that dies half-way can never pass as Ok.
    lappend report "RESULT placed=$nPlaced saved=$nSaved warn=$nWarn fail=$nFail"
    return [join [concat $autoinfo $report] "\n"]
}
