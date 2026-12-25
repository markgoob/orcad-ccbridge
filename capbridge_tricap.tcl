# capbridge_tricap.tcl -- build ONE schematic page carrying several capacitor
# types on ONE power net, using column partitioning.
#
# WHAT IT DOES.  A 2-pin capacitor (CAP NP) needs 30 units between the power rail
# and the ground rail, a 4-pad feed-through cap (TRI_CAP) needs 100, so the two
# cannot share a column -- but they CAN share a net.  This proc gives every spec
# entry its own columns and ties all the power rails to one horizontal trunk, so
# the resulting page has one power net and one ground net no matter how many part
# types are on it.  ::ccbp::caparray also takes TRI (and RES) records and gives
# each type its own columns; this proc is the smaller one: one net on one page,
# numbered after the highest C reference in the root schematic. Other schematics
# are not scanned.
#
# NUMBERING. Only references that are C and digits, nothing else, count: C12 does,
# C?, C12A and CA12 do not. With none of them numbering starts at C1. Leading zeros
# are ignored and not written back: after C008 comes C9, after C010 comes C11.
# There is no upper limit, a very large number simply goes up by one. The scan
# stops at 500 pages, at 5000 parts on a page and where the walk itself fails,
# WITHOUT saying so: what lies beyond that point is not counted, and its numbers
# can be used a second time.
#
# ASCII ONLY, DELIBERATELY.  `source` decodes this file with the SYSTEM CODE PAGE
# (Big5 on a Traditional Chinese Windows), not UTF-8.  Non-ASCII bytes in a
# returned string come back as mojibake, and -- worse -- a mis-decoded byte pair
# could in principle terminate a brace or quote.  Comments AND returned strings
# are kept ASCII so neither can happen.  Chinese prose lives in the cookbook
# module `tricap`, which Python reads as UTF-8.
#
# LIVE VERIFIED 2026-08-06 (Capture 17.2, a scratch design), twice:
#   1. hand-written form of this geometry -> one page with both part types,
#      0 floating pins, both types on the SAME power net object and the SAME
#      ground net object.
#   2. THIS PROC, called as
#         ::ccbt::mixarray VDD_MIX2 {{TRI 10 2.2U C0402} {CAP 120 1U C0402}} VSS <design>
#      -> every part placed, 0 floating pins, both types on the same two net
#      objects.
#      The expect-design guard was also exercised: pointing it at another open
#      design while the scratch design was active returned ABORT and created
#      nothing.
# Offline coverage (no Capture needed): mock/tricap_test.py -- ASCII scan, column
# planning, row geometry, every validation ABORT path, and the library and save
# checks on a stubbed Capture.
#
# NEEDS capbridge_caparray.tcl SOURCED FIRST: its ::ccbp::libDir finds the stock
# Discrete.olb and capsym.olb. Without it every valid spec ABORTs.
#
# The root schematic must be named SCHEMATIC1. The page is created in the root
# schematic whatever its name, but it is opened for wiring as SCHEMATIC1, so in a
# design whose root was renamed it is saved with parts and no wires (the reply
# then carries "[WARN] OPage failed").
#
# Entry point:
#   ::ccbt::mixarray <net> <spec> ?gndnet? ?expect? ?tricaplib?
#     spec  : list of {type qty value footprint}
#             type = TRI (4-pad feed-through, TRI_CAP.OLB) | CAP (2-pin, CAP NP)
#     expect: full design path; if given and it does not match the active design
#             the whole call ABORTS before touching anything. Left empty, nothing
#             is checked and the page goes into whichever design is active.
#
# Reply: "ABORT: ..." means the design was not touched. Otherwise one line that
# ends in "A1, saved" when every save that was made succeeded, or "A1, SAVE
# FAILED (...)" when one did not: the page then exists in the open design but may
# not be on disk. There are two saves, one before the wiring and one after it.
# " [WARN] OPage failed ..." after it means parts were placed and nothing wired,
# and only the save before the wiring was made.
#
# Example:
#   ::ccbt::mixarray VDD_MIX {{TRI 20 4.7U C0402} {CAP 100 0.1U C0201}} \
#       VSS {<work>\TEST.DSN}

namespace eval ::ccbt {
    # VERSION goes up when the behaviour changes. 2 differs from 1 in this:
    #   - an empty net or gndnet, or the two being the same name (case ignored),
    #     ABORTs: the wires would short the power rail to ground
    #   - a library file, package or symbol that is missing ABORTs before the page
    #     is created
    #   - a page with a single column gets no horizontal trunk (it would start and
    #     end at the same point)
    #   - the design is marked again before the second save, so the wires reach the
    #     file
    #   - a save that did not succeed is reported as SAVE FAILED
    #   - leading zeros in an existing reference do not lower the numbering (C010)
    #     and do not raise an error after the page is created (C008)
    variable VERSION 2

    # ---- layout constants (database units = 1/100 inch) ----
    variable COLPITCH   200   ;# distance between adjacent power rails
    variable TOPBUS     110   ;# y of the horizontal power trunk
    variable PORT_ORG   {20 100}  ;# PORTRIGHT-R origin; its hot spot is +(30,10)

    # TRI columns: 4-pad symbol, pins at instX-10 / instX+90. Their y offsets
    # depend on the symbol: +10/+30 on the one measured here, +20/+40 on the one
    # the libpart cookbook recipe builds. The rails cover either pair.
    variable TRI_GAP    100   ;# power rail -> ground rail
    variable TRI_Y0     200
    variable TRI_PITCH   80   ;# floor is set by the Value display prop (y+44), not the body
    variable TRI_ROWS    24   ;# fits A1 height with the ground rail below

    # CAP columns: CAP NP rot=1, pin1 at instX-10, pin2 at instX+20, both at instY+10
    variable CAP_GAP     30
    variable CAP_ROWS    90   ;# what the A1 canvas holds; caparray itself uses 60

    variable MAXCOLS     15   ;# 15th ground rail still inside A1 width

    variable PAGE_W   33110   ;# A1 landscape, in MILS (10x the coordinate unit)
    variable PAGE_H   23386

    # Directory this file was sourced from. The default TRI_CAP.OLB path is
    # looked up beside it (the library itself does not ship; see mixarray).
    #
    # This MUST be captured here, at FILE scope, and not inside a proc body.
    # [info script] only holds a value while a file is being sourced; read at
    # CALL time it returns "", and [file normalize ""] yields the process cwd --
    # which is not this directory, and is not even stable: a FAILED Capture Open
    # was measured to silently change Capture's cwd. namespace eval runs
    # during source, so [info script] is still set here.
    variable HOME [file dirname [file normalize [info script]]]
}

proc ::ccbt::version {} { variable VERSION ; return $VERSION }

# Active design, using the fallback chain -- GetActiveDesign returns NULL while a
# schematic page is the active MDI child, which is the normal working state.
proc ::ccbt::activedesign {} {
    set s $::DboSession_s_pDboSession
    DboSession -this $s
    set st [DboState]
    set d ""
    if {![catch {set x [$s GetActiveDesign]}] && $x ne "NULL" && $x ne ""} { set d $x }
    if {$d eq ""} { if {![catch {set x [GetActivePMDesign]}] && $x ne "NULL" && $x ne ""} { set d $x } }
    if {$d eq ""} { $st -delete ; return "" }
    set b [DboTclHelper_sMakeCString]
    $d GetName $b
    set out [DboTclHelper_sGetConstCharPtr $b]
    $st -delete
    return $out
}

# Rows a column of this type holds.
proc ::ccbt::_rowsPerCol {type} {
    variable TRI_ROWS ; variable CAP_ROWS
    return [expr {$type eq "TRI" ? $TRI_ROWS : $CAP_ROWS}]
}

# y of row r for a column of this type.
proc ::ccbt::_rowY {type r} {
    variable TRI_Y0 ; variable TRI_PITCH
    if {$type eq "TRI"} { return [expr {$TRI_Y0 + $TRI_PITCH*$r}] }
    return [expr {140 + 20*$r + 20*($r/10)}]      ;# CAP NP: blank line every 10 rows
}

# Plan the columns without touching the design: one column never mixes type,
# value or footprint, so a legend row can always name a whole column.
proc ::ccbt::_plan {spec} {
    set cols {}
    foreach e $spec {
        lassign $e type qty val fp
        set per [::ccbt::_rowsPerCol $type]
        set left $qty
        while {$left > 0} {
            set n [expr {$left > $per ? $per : $left}]
            lappend cols [list $type $n $val $fp]
            incr left -$n
        }
    }
    return $cols
}

# Where Capture's stock libraries (Discrete.olb, capsym.olb) live.
#
# capbridge_caparray.tcl owns the real resolution -- ::ccbp::libDir tries
# cds_root first, then a release-matched glob -- because the install directory
# is named by the INSTALLER, not by the release: a 17.2 tree lands in
# C:/Cadence/Cadence_SPB_17.2-2016. The C:/Cadence/SPB_17.2 path this file used
# to pin therefore resolves to nothing on most machines.
#
# Delegate instead of duplicating that logic. This file is deliberately
# sourceable on its own -- mock/tricap_test.py sources it into a bare
# interpreter and asserts that works -- so ::ccbp:: may legitimately be absent.
# In that case return "" and let mixarray ABORT during validation. Falling back
# to the pinned path would just restore the bug in a quieter form.
proc ::ccbt::_libDir {} {
    if {[llength [info procs ::ccbp::libDir]]} { return [::ccbp::libDir] }
    return ""
}

# 1 when a call that returns an object returned one.
proc ::ccbt::_objOk {pObj} { return [expr {$pObj ne "" && $pObj ne "NULL"}] }

# Run a state-returning call in the CALLER's scope; 1 when the DboState it
# returned says OK == 1. Raising, returning no state, and a state that cannot be
# read are all failures: "could not tell" must not be reported as success.
proc ::ccbt::_tryState {pScript} {
    if {[catch {uplevel 1 $pScript} lSt]} { return 0 }
    if {![::ccbt::_objOk $lSt]} { return 0 }
    if {[catch {set lOk [$lSt OK]}]} { return 0 }
    return [expr {[string is integer -strict $lOk] && $lOk == 1}]
}

# {part device} of package pPkgName in the library file pPath, or an error that
# says which step failed. Each iterator is deleted exactly once on every path (a
# double free kills Capture).
proc ::ccbt::_fetch {pSession pPath pPkgName pStatus} {
    set lLib [$pSession GetLib [DboTclHelper_sMakeCString $pPath] $pStatus]
    if {![::ccbt::_objOk $lLib]} { error "library could not be opened" }
    set lPkg [$lLib GetPackage [DboTclHelper_sMakeCString $pPkgName] $pStatus]
    if {![::ccbt::_objOk $lPkg]} { error "package not found" }
    set lOut {}
    foreach {lNew lNext lDelete lWhat} {
        NewPartsIter   NextPart   delete_DboPackagePartsIter   part
        NewDevicesIter NextDevice delete_DboPackageDevicesIter device
    } {
        set lIt [$lPkg $lNew $pStatus]
        if {![::ccbt::_objOk $lIt]} { error "$lWhat iterator not available" }
        set lErr [catch {set lObj [$lIt $lNext $pStatus]} lMsg]
        $lDelete $lIt
        if {$lErr} { error $lMsg }
        if {![::ccbt::_objOk $lObj]} { error "package has no $lWhat" }
        lappend lOut $lObj
    }
    return $lOut
}

proc ::ccbt::mixarray {net spec {gndnet VSS} {expect ""} {tricaplib ""}} {
    variable COLPITCH ; variable TOPBUS ; variable TRI_GAP ; variable CAP_GAP
    variable MAXCOLS  ; variable PAGE_W ; variable PAGE_H

    # Tcl proc defaults are literal values, not expressions, so the "derive from
    # where this file lives" default has to be computed here rather than in the
    # parameter list -- instead of a path that was true on exactly one
    # development machine and nowhere else. TRI_CAP.OLB does not ship with this
    # project: build the 4-pad feed-through symbol with the libpart cookbook
    # recipe, then either save it as TRI_CAP.OLB beside this file or pass its
    # path as tricaplib.
    #
    # HOME is read here but CAPTURED AT FILE SCOPE (see the namespace block).
    # Computing it here from [info script] was wrong: by the time this proc runs
    # nothing is being sourced, so [info script] is "" and the default resolved
    # against the process cwd.
    variable HOME
    if {$tricaplib eq ""} {
        set tricaplib [file join $HOME TRI_CAP.OLB]
    }

    # ---------- validation: everything before the first write ----------
    if {[llength $spec] == 0} { return "ABORT: empty spec" }
    foreach e $spec {
        if {[llength $e] != 4} { return "ABORT: spec entry needs 4 fields {type qty value footprint}: $e" }
        lassign $e type qty val fp
        if {$type ne "TRI" && $type ne "CAP"} { return "ABORT: type must be TRI or CAP, got '$type'" }
        if {![string is integer -strict $qty] || $qty < 1} { return "ABORT: qty must be a positive integer: $qty" }
        if {$val eq "" || $fp eq ""} { return "ABORT: value and footprint must be non-empty: $e" }
    }
    set cols [::ccbt::_plan $spec]
    if {[llength $cols] > $MAXCOLS} {
        return "ABORT: needs [llength $cols] columns, page holds $MAXCOLS"
    }
    # Both names end up on the same page: one that is empty names no net, and the
    # same name twice (Capture ignores case) shorts the power rails to ground.
    if {[string trim $net] eq ""} { return "ABORT: net is empty" }
    if {[string trim $gndnet] eq ""} { return "ABORT: gndnet is empty" }
    if {[string equal -nocase [string trim $net] [string trim $gndnet]]} {
        return "ABORT: net and gndnet are the same net ('$net' / '$gndnet')"
    }

    # Library files. Checked as FILES before anything is handed to GetLib: a path
    # that does not exist can hang Capture inside GetLib and end the session
    # (cookbook `lib`). TRI_CAP.OLB is looked at only when the spec has a TRI.
    set hasTri 0
    foreach e $spec { if {[lindex $e 0] eq "TRI"} { set hasTri 1 ; break } }
    set libdir [::ccbt::_libDir]
    if {$libdir eq ""} {
        set why "source capbridge_caparray.tcl first, it is what finds it"
        if {[info exists ::ccbp::LIBWHY]} { set why $::ccbp::LIBWHY }
        return "ABORT: Capture library directory not resolved -- $why"
    }
    set olbDiscrete [file join $libdir Discrete.olb]
    set olbCapsym   [file join $libdir capsym.olb]
    set need [list $olbDiscrete $olbCapsym]
    if {$hasTri} { lappend need $tricaplib }
    foreach f $need {
        if {![file isfile $f]} { return "ABORT: library file not found: $f" }
    }

    set actual [::ccbt::activedesign]
    if {$actual eq ""} { return "ABORT: no active design" }
    if {$expect ne "" && ![string equal -nocase [string trim $actual] [string trim $expect]]} {
        return "ABORT: wrong design active. expected: $expect / active: $actual"
    }

    set s $::DboSession_s_pDboSession
    DboSession -this $s
    set st [DboState]
    set d ""
    if {![catch {set x [$s GetActiveDesign]}] && $x ne "NULL" && $x ne ""} { set d $x }
    if {$d eq ""} { catch {set d [GetActivePMDesign]} }
    set sch [$d GetRootSchematic $st]

    # page name clash + highest existing C number, in one traversal
    set maxn 0
    set it [$sch NewPagesIter $st]
    set guard 0
    while {1} {
        if {[incr guard] > 500} break
        set p [$it NextPage $st]
        if {$p eq "NULL"} break
        set b [DboTclHelper_sMakeCString]
        catch {$p GetName $b}
        if {[DboTclHelper_sGetConstCharPtr $b] eq $net} {
            delete_DboSchematicPagesIter $it
            $st -delete
            return "ABORT: page '$net' already exists"
        }
        set pit [$p NewPartInstsIter $st]
        set g2 0
        while {1} {
            if {[incr g2] > 5000} break
            set pi [$pit NextPartInst $st]
            if {$pi eq "NULL"} break
            set rb [DboTclHelper_sMakeCString]
            catch {$pi GetReferenceDesignator $rb}
            if {[regexp {^C(\d+)$} [DboTclHelper_sGetConstCharPtr $rb] -> num]} {
                # Kill leading zeros: Tcl reads 010 as octal 8, and 008 is an error
                # in expr. %lld, not %d: %d cuts a large number off or makes it
                # negative, and the numbering would then start too low.
                scan $num %lld num
                if {$num > $maxn} { set maxn $num }
            }
        }
        delete_DboPagePartInstsIter $pit
    }
    delete_DboSchematicPagesIter $it

    # ---------- libraries: everything is in hand before the first write ----------
    # A failure here ABORTs with the design untouched. NewPage comes after it, so
    # a bad library can never leave an empty or half-built page behind.
    set partT "" ; set devT ""
    set step ""
    if {[catch {
        if {$hasTri} {
            set step "TRI_CAP not available from $tricaplib"
            lassign [::ccbt::_fetch $s $tricaplib {TRI_CAP} $st] partT devT
        }
        set step "CAP NP not available from $olbDiscrete"
        lassign [::ccbt::_fetch $s $olbDiscrete {CAP NP} $st] partC devC
        set step "PORTRIGHT-R / GND_EARTH not available from $olbCapsym"
        set cs [$s GetLib [DboTclHelper_sMakeCString $olbCapsym] $st]
        if {![::ccbt::_objOk $cs]} { error "library could not be opened" }
        set portSym [$cs GetPortSymbol   [DboTclHelper_sMakeCString {PORTRIGHT-R}] $st]
        set gndSym  [$cs GetGlobalSymbol [DboTclHelper_sMakeCString {GND_EARTH}]  $st]
        if {![::ccbt::_objOk $portSym] || ![::ccbt::_objOk $gndSym]} { error "symbol not found" }
    } why]} {
        $st -delete
        DboTclHelper_sReleaseAllCreatedPtrs
        return "ABORT: $step ($why)"
    }

    # ---------- page ----------
    set pg [$sch NewPage $st [DboTclHelper_sMakeCString $net]]
    if {$pg eq "" || $pg eq "NULL"} { $st -delete ; return "ABORT: NewPage '$net' failed" }
    $pg SetPageWidth $PAGE_W
    $pg SetPageHeight $PAGE_H

    set pkgTC [DboTclHelper_sMakeCString {TRI_CAP}]
    set pkgCC [DboTclHelper_sMakeCString {CAP NP}]
    set fpProp [DboTclHelper_sMakeCString {PCB Footprint}]

    # ---------- place ----------
    set ref [expr {$maxn + 1}]
    set first $ref
    set placed 0 ; set fails 0
    set colInfo {}                 ;# per column: {type c yLast}
    set c 0
    foreach e $cols {
        lassign $e type n val fp
        set valC [DboTclHelper_sMakeCString $val]
        set fpC  [DboTclHelper_sMakeCString $fp]
        set yLast 0
        for {set r 0} {$r < $n} {incr r} {
            set y [::ccbt::_rowY $type $r]
            set yLast $y
            if {$type eq "TRI"} {
                set loc [DboTclHelper_sMakeCPoint [expr {50 + $COLPITCH*$c + 10}] $y]
                set rot 0 ; set pk $pkgTC ; set pt $partT ; set dv $devT
            } else {
                set loc [DboTclHelper_sMakeCPoint [expr {50 + $COLPITCH*$c + 10}] [expr {$y - 10}]]
                set rot 1 ; set pk $pkgCC ; set pt $partC ; set dv $devC
            }
            set inst ""
            if {[catch {set inst [$pg NewPlacedInst $st \
                    [DboTclHelper_sMakeCString "C$ref"] $pk $pt $dv $loc $rot]}] \
                    || $inst eq "" || $inst eq "NULL"} {
                incr fails ; incr ref ; continue
            }
            catch {$inst SetReference [DboTclHelper_sMakeCString "C$ref"]}
            catch {$inst SetPartValue $valC}
            if {[catch {$inst SetPCBFootprint $fpC}]} {
                catch {$inst SetUserPropStringValue $fpProp $fpC}
            }
            catch {$inst MarkModified}
            incr placed ; incr ref
        }
        lappend colInfo [list $type $c $yLast]
        incr c
    }
    set last [expr {$ref - 1}]

    # ---------- port + ground globals ----------
    $pg NewPort $st [DboTclHelper_sMakeCString $net] $portSym \
        [DboTclHelper_sMakeCPoint 20 100]
    set gndC [DboTclHelper_sMakeCString $gndnet]
    foreach ci $colInfo {
        lassign $ci type cc yLast
        if {$type eq "TRI"} {
            set gx [expr {50 + $COLPITCH*$cc + $TRI_GAP}]
            set gy [expr {$yLast + 80}]
        } else {
            set gx [expr {50 + $COLPITCH*$cc + $CAP_GAP}]
            set gy [expr {$yLast + 30}]
        }
        # GND_EARTH hot spot is origin + (20,0)
        $pg NewGlobal $st $gndC $gndSym [DboTclHelper_sMakeCPoint [expr {$gx - 20}] $gy]
    }
    # Save BEFORE wiring: a crash then costs only wires. All three states count: a
    # call that does not raise can still have failed, and "saved" in the reply is
    # what tells the user it is safe to close Capture. SaveDesign still runs after
    # an earlier failure, so as much as possible reaches disk.
    set saveBad {}
    set okMark [::ccbt::_tryState {$pg MarkModified}]
    set okLib  [::ccbt::_tryState {$s MarkAllLibForSave $d}]
    set okSave [::ccbt::_tryState {$s SaveDesign $d}]
    if {!($okMark && $okLib && $okSave)} { lappend saveBad "after parts" }
    $st -delete
    DboTclHelper_sReleaseAllCreatedPtrs   ;# exactly one bulk release, never per-item sDelete

    # ---------- wires, through the user-action layer (INCHES) ----------
    set wireOK 0 ; set wireBad 0 ; set wireNote ""
    if {[catch {OPage SCHEMATIC1 $net} e]} {
        # Not cosmetic: the parts exist and NOTHING is connected.  Callers must
        # treat this as failure even though `placed` looks healthy.
        set wireNote " \[WARN\] OPage failed ($e) -- parts placed but NO WIRES drawn"
    } else {
        set lastC [expr {[llength $colInfo] - 1}]
        # The horizontal trunk joins the columns. With one column it would start and
        # end at the same point: Capture 17.2 went down twice on single-column runs
        # that drew it, and the same steps ran normally without it (2026-12-23). A
        # zero-length wire drawn on its own was not tested separately.
        if {$lastC > 0} {
            set xr [format %.2f [expr {(50 + $COLPITCH*$lastC)/100.0}]]
            if {[catch {PlaceWire 0.50 [format %.2f [expr {$TOPBUS/100.0}]] \
                                  $xr  [format %.2f [expr {$TOPBUS/100.0}]]}]} { incr wireBad } else { incr wireOK }
        }
        foreach ci $colInfo {
            lassign $ci type cc yLast
            set xl [format %.2f [expr {(50 + $COLPITCH*$cc)/100.0}]]
            if {$type eq "TRI"} {
                set xg [format %.2f [expr {(50 + $COLPITCH*$cc + $TRI_GAP)/100.0}]]
                set pTop 1.10
                set pBot [format %.2f [expr {($yLast + 50)/100.0}]]
                set gTop 2.00
                set gBot [format %.2f [expr {($yLast + 80)/100.0}]]
            } else {
                set xg [format %.2f [expr {(50 + $COLPITCH*$cc + $CAP_GAP)/100.0}]]
                set pTop 1.10
                set pBot [format %.2f [expr {$yLast/100.0}]]
                set gTop 1.40
                set gBot [format %.2f [expr {($yLast + 30)/100.0}]]
            }
            if {[catch {PlaceWire $xl $pTop $xl $pBot}]} { incr wireBad } else { incr wireOK }
            if {[catch {PlaceWire $xg $gTop $xg $gBot}]} { incr wireBad } else { incr wireOK }
        }
        catch {PlaceText 0.50 0.35 3.00 0.55 $net}
        set y 0.62
        foreach e $spec {
            lassign $e type qty val fp
            catch {PlaceText 0.50 $y 8.00 [expr {$y + 0.20}] "$type $val ($fp) x$qty"}
            set y [expr {$y + 0.25}]
        }
        # Mark again before this save. SaveDesign writes what is marked: without it
        # the call answers OK=1 and the wires are not in the file (measured
        # 2026-12-23: 0 of 10 wires on disk, all 10 with it).
        set okLib  [::ccbt::_tryState {$s MarkAllLibForSave $d}]
        set okSave [::ccbt::_tryState {$s SaveDesign $d}]
        if {!($okLib && $okSave)} { lappend saveBad "after wires" }
    }

    set saved "saved"
    if {[llength $saveBad]} { set saved "SAVE FAILED ([join $saveBad {, }])" }
    return "$net: placed $placed/[expr {$placed + $fails}] (fails=$fails),\
refdes C$first-C$last, cols=[llength $colInfo], wires ok=$wireOK fail=$wireBad,\
A1, $saved$wireNote"
}
