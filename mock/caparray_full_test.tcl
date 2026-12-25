# caparray_full_test.tcl - run ::ccbp::caparray and ::ccbp::_clearpages_unsafe
# END TO END on a stubbed Capture, with injectable failures.
#
#   tclsh mock/caparray_full_test.tcl
#
# Runs under Cadence's own tclsh (Tcl 8.6, the Tcl Capture embeds) and sources
# the generator with plain `source`, i.e. with the SYSTEM encoding, the way
# Capture does.  CAPBRIDGE_CAPARRAY in the environment overrides which
# generator file is loaded, so this suite can be pointed at an older copy and
# shown to FAIL there.
#
# WHAT IT PINS: the reply contract (CAP, TRI and RES parts; every write checked
# and counted, a RESULT line last), the reserved SUMMARY net name, ground-net
# validation, the Project-Manager focus gate in front of OPage / PlaceWire /
# PlaceText, the 60-row CAP column (900 per page), and what clearpages refuses:
# a missing or wrong `expect`, a view state it cannot read, and a page walk that
# did not end normally (VERSION 16).
#
# WHAT IT CANNOT PIN: Dbo* semantics.  Every stub here returns what the app
# note says the real call returns (DboState for SaveDesign and the setters, an
# object or NULL for New*), but none of it has touched orDb_Dll_Tcl64.dll.  The
# real SaveDesign state, the real setter failure forms and GetActivePMDesign
# during a run are live-verify items.

set gPass 0
set gFail 0
proc ok {pWhat pCond} {
    global gPass gFail
    # an assertion that raises is a FAIL, not the end of the suite (run against
    # an older generator, several lookups have nothing to find)
    if {[catch {uplevel 1 [list expr $pCond]} lRes]} { set lRes 0 }
    if {$lRes} {
        incr gPass ; puts "  \[PASS\] $pWhat"
    } else {
        incr gFail ; puts "  \[FAIL\] $pWhat"
    }
}

# ---------------------------------------------------------------------------
# stub object system: an object is a command aliased to `call <self>`
# ---------------------------------------------------------------------------
set ::gSeq 0
set ::gReleases 0
proc mk {pKind {pProps {}}} {
    set lName "::sobj[incr ::gSeq]"
    set ::K($lName) $pKind
    set ::P($lName) $pProps
    # the sReleaseAllCreatedPtrs epoch this object was made in (see call)
    set ::E($lName) $::gReleases
    interp alias {} $lName {} call $lName
    return $lName
}
proc prop {pSelf pKey} { return [dict get $::P($pSelf) $pKey] }
proc setprop {pSelf pKey pVal} { dict set ::P($pSelf) $pKey $pVal }

# methods that change the design (or draw into it)
set ::gWriteMethods {NewPage SetPageWidth SetPageHeight NewPlacedInst SetReference
    SetPartValue SetPCBFootprint SetUserPropStringValue NewPort NewGlobal
    MarkModified MarkAllLibForSave SaveDesign DeletePage OPage PlaceWire PlaceText}

proc logcall {pKind pMethod pArgs} {
    lappend ::gCalls [list $pKind $pMethod $::gCurPage $pArgs]
}

# Library handles (lib, pkg, part, device, symbols) die at
# DboTclHelper_sReleaseAllCreatedPtrs, exactly as in Capture: calling a method
# on one made before the latest release, or handing one to NewPlacedInst, is an
# error here. This is what pins the per-page re-fetch.
set ::gStaleKinds {lib pkg part device sym}
proc isStale {pObj} {
    return [expr {[info exists ::K($pObj)] && [lsearch -exact $::gStaleKinds $::K($pObj)] >= 0
                  && $::E($pObj) != $::gReleases}]
}
proc call {pSelf pMethod args} {
    set lKind $::K($pSelf)
    if {[isStale $pSelf]} { error "stub: $lKind handle $pSelf used after sReleaseAllCreatedPtrs" }
    logcall $lKind $pMethod $args
    set lH "::m.$lKind.$pMethod"
    if {[llength [info commands $lH]] == 0} { error "stub: $lKind has no method $pMethod" }
    return [$lH $pSelf {*}$args]
}

# injection: ::gInj(<key>) -> value. outcome words are ok | bad | raise.
proc inj {pKey {pDefault ok}} {
    if {[info exists ::gInj($pKey)]} { return $::gInj($pKey) }
    return $pDefault
}
# A state-returning stub: ok -> OK=1, bad -> OK=0, raise -> Tcl error.
proc stateFor {pOutcome pWhat} {
    switch -- $pOutcome {
        ok    { return [mk state {ok 1 code 0}] }
        bad   { return [mk state {ok 0 code 9999}] }
        raise { error "stub: $pWhat raised" }
        default { error "stub: unknown outcome $pOutcome" }
    }
}
# Outcome for the Nth call of something, from a dict {N outcome ...}.
proc nthOutcome {pKey pN} {
    if {![info exists ::gInj($pKey)]} { return ok }
    if {[dict exists $::gInj($pKey) $pN]} { return [dict get $::gInj($pKey) $pN] }
    if {[dict exists $::gInj($pKey) *]} { return [dict get $::gInj($pKey) *] }
    return ok
}

# --- DboState -----------------------------------------------------------
proc DboState {} { return [mk state {ok 1 code 0}] }
proc ::m.state.OK {s} {
    # okraise: a state whose OK accessor cannot be read
    if {[dict exists $::P($s) okraise]} { error "stub: OK raised" }
    return [prop $s ok]
}
proc ::m.state.Code {s} { return [prop $s code] }
proc ::m.state.Message {s pBuf} { set ::CS($pBuf) "stub message" ; return "" }
proc ::m.state.-delete {s} { return "" }
proc endState {s} { setprop $s ok 0 ; setprop $s code 1022 }

# --- CString / CPoint helpers --------------------------------------------
proc DboTclHelper_sMakeCString {{pStr ""}} {
    set lC [mk cstr]
    set ::CS($lC) $pStr
    return $lC
}
proc DboTclHelper_sGetConstCharPtr {pC} { return $::CS($pC) }
proc DboTclHelper_sMakeCPoint {pX pY} { return [list pt $pX $pY] }
proc DboTclHelper_sReleaseAllCreatedPtrs {} { incr ::gReleases ; return "" }
proc DboSession {args} { error "stub: already wrapped" }
foreach lD {delete_DboSchematicPagesIter delete_DboPagePartInstsIter
            delete_DboPackagePartsIter delete_DboPackageDevicesIter} {
    proc $lD {pIt} { dict incr ::gIterDel $pIt ; return "" }
}

# --- iterators ------------------------------------------------------------
proc mkiter {pItems} { return [mk iter [dict create items $pItems idx 0]] }
proc iterNext {it st} {
    set lItems [prop $it items] ; set lI [prop $it idx]
    if {$lI < [llength $lItems]} { setprop $it idx [expr {$lI + 1}] ; return [lindex $lItems $lI] }
    endState $st
    return NULL
}
foreach lM {NextPage NextPartInst NextPart NextDevice} {
    proc ::m.iter.$lM {it st} { return [iterNext $it $st] }
}
# ::gInj(pageStop) = {N how}: the NextPage call with index N returns NULL.
#   fail     a genuine failure (OK=0, Code 1043)
#   okraise  the state's OK accessor raises, so nobody can tell
proc ::m.iter.NextPage {it st} {
    lassign [inj pageStop {-1 none}] lAt lHow
    if {[prop $it idx] != $lAt} { return [iterNext $it $st] }
    endState $st
    if {$lHow eq "okraise"} { setprop $st okraise 1 } else { setprop $st code 1043 }
    return NULL
}
# ::gInj(raiseNext) = {part|device}: the SECOND Next call of that iterator raises.
# ::gInj(failNext)  = {part|device}: the SECOND Next call returns NULL with a
# GENUINE failure state (OK=0, Code 1043), which Capture reports the same way
# as normal exhaustion except for the code.
foreach {lM lK} {NextPart part NextDevice device} {
    proc ::m.iter.$lM {it st} "
        if {\[lsearch -exact \[inj raiseNext {}\] $lK\] >= 0 && \[prop \$it idx\] >= 1} { error {stub: $lM raised} }
        if {\[lsearch -exact \[inj failNext {}\] $lK\] >= 0 && \[prop \$it idx\] >= 1} { setprop \$st ok 0 ; setprop \$st code 1043 ; return NULL }
        return \[iterNext \$it \$st\]"
}

# --- session / design / schematic ---------------------------------------
proc ::m.session.GetActiveDesign {s} { return $::gDesign }
proc ::m.session.GetLib {s pPath st} {
    if {[inj libfail 0]} { return NULL }
    return [mk lib [dict create path $::CS($pPath)]]
}
proc ::m.session.MarkAllLibForSave {s d} {
    incr ::gMarkLibN
    return [stateFor [nthOutcome marklib $::gMarkLibN] MarkAllLibForSave]
}
proc ::m.session.SaveDesign {s d} {
    incr ::gSaveN
    return [stateFor [nthOutcome save $::gSaveN] SaveDesign]
}
proc ::m.design.GetName {d pBuf} { set ::CS($pBuf) [prop $d name] ; return [mk state {ok 1 code 0}] }
proc ::m.design.GetRootSchematic {d st} { return $::gSch }
proc GetActivePMDesign {} {
    incr ::gPmCalls
    logcall ua GetActivePMDesign {}
    if {[info exists ::gInj(pmAfter)] && $::gPmCalls > $::gInj(pmAfter)} {
        return [mk design [dict create name C:/X/OTHER.DSN]]
    }
    if {[info exists ::gInj(pmName)]} { return [mk design [dict create name $::gInj(pmName)]] }
    return $::gDesign
}

proc ::m.sch.NewPagesIter {sch st} { return [mkiter $::gPages] }
proc ::m.sch.NewPage {sch st pName} {
    set lName $::CS($pName)
    if {[lsearch -exact [inj newpageFail {}] $lName] >= 0} { return NULL }
    set lPg [mk page [dict create name $lName parts {}]]
    lappend ::gPages $lPg
    return $lPg
}
proc ::m.sch.DeletePage {sch p} {
    incr ::gDelN
    set lO [nthOutcome delete $::gDelN]
    if {$lO eq "ok"} {
        set lI [lsearch -exact $::gPages $p]
        set ::gPages [lreplace $::gPages $lI $lI]
    }
    return [stateFor $lO DeletePage]
}
proc ::m.sch.MarkModified {sch} { return [stateFor [inj mark.sch] MarkModified] }

# --- page -----------------------------------------------------------------
proc ::m.page.GetName {p pBuf} { set ::CS($pBuf) [prop $p name] ; return "" }
proc ::m.page.NewPartInstsIter {p st} { return [mkiter [prop $p parts]] }
# SetPageWidth / SetPageHeight are void in the API doc: "" by default, and the
# only failure they can show is a Tcl error (inject "raise").
proc ::m.page.SetPageWidth {p w} {
    if {[inj set.SetPageWidth] eq "raise"} { error "stub: SetPageWidth raised" }
    return ""
}
proc ::m.page.SetPageHeight {p h} {
    if {[inj set.SetPageHeight] eq "raise"} { error "stub: SetPageHeight raised" }
    return ""
}
proc ::m.page.MarkModified {p} { return [stateFor [inj mark.page] MarkModified] }
proc ::m.page.NewPlacedInst {p st pRef pkg part dev loc rot} {
    incr ::gPlaceN
    dict incr ::gPlacedOn [prop $p name]
    switch -- [nthOutcome place $::gPlaceN] {
        bad   { return NULL }
        raise { error "stub: NewPlacedInst raised" }
    }
    foreach lH [list $part $dev] {
        if {[isStale $lH]} { error "stub: stale part/device handle passed to NewPlacedInst" }
    }
    # a part/device must come from the package that is being placed
    if {[prop $part pkg] ne $::CS($pkg) || [prop $dev pkg] ne $::CS($pkg)} {
        error "stub: part/device of '[prop $part pkg]'/'[prop $dev pkg]' placed as package '$::CS($pkg)'"
    }
    # every placement is recorded: {page ref package loc rot}, loc = {pt x y}
    lappend ::gPlaced [list [prop $p name] $::CS($pRef) $::CS($pkg) $loc $rot]
    return [mk inst [dict create ref $::CS($pRef)]]
}
proc ::m.page.NewPort {p st pName sym loc} {
    switch -- [inj port] { bad { return NULL } raise { error "stub: NewPort raised" } }
    return [mk port]
}
proc ::m.page.NewGlobal {p st pName sym loc} {
    lappend ::gGlobalNames $::CS($pName)
    lappend ::gGlobals [list [prop $p name] $::CS($pName) $loc]
    switch -- [inj global] { bad { return NULL } raise { error "stub: NewGlobal raised" } }
    return [mk global]
}

# --- placed instance --------------------------------------------------------
foreach lM {SetReference SetPartValue SetPCBFootprint} {
    proc ::m.inst.$lM {i pVal} "return \[stateFor \[inj set.$lM\] $lM\]"
}
proc ::m.inst.SetUserPropStringValue {i pName pVal} { return [stateFor [inj set.SetUserPropStringValue] SetUserPropStringValue] }
proc ::m.inst.MarkModified {i} { return "" }
proc ::m.inst.GetReferenceDesignator {i pBuf} { set ::CS($pBuf) [prop $i ref] ; return "" }

# --- libraries (the probe succeeds) ---------------------------------------
# Injection: ::gInj(noPkg) / noPart / noDev are lists of package names that
# cannot be had; ::gInj(pkgFailFrom) is a dict {name N}: GetPackage of that name
# fails from its Nth call on (counted since reset).
proc ::m.lib.GetPackage {l pName st} {
    set lN $::CS($pName)
    dict incr ::gGetPkgN $lN
    if {[lsearch -exact [inj noPkg {}] $lN] >= 0} { return NULL }
    if {[dict exists [inj pkgFailFrom {}] $lN] && [dict get $::gGetPkgN $lN] >= [dict get [inj pkgFailFrom {}] $lN]} { return NULL }
    return [mk pkg [dict create name $lN]]
}
proc ::m.lib.GetPortSymbol {l pName st} { return [mk sym] }
proc ::m.lib.GetGlobalSymbol {l pName st} { return [mk sym] }
proc ::m.pkg.NewPartsIter {k st} {
    if {[lsearch -exact [inj noPart {}] [prop $k name]] >= 0} { return [mkiter {}] }
    set lP [mk part [dict create pkg [prop $k name]]]
    if {[lsearch -exact [inj twoPart {}] [prop $k name]] >= 0} { return [mkiter [list $lP [mk part [dict create pkg [prop $k name]]]]] }
    return [mkiter [list $lP]]
}
proc ::m.pkg.NewDevicesIter {k st} {
    if {[lsearch -exact [inj noDev {}] [prop $k name]] >= 0} { return [mkiter {}] }
    set lD [mk device [dict create pkg [prop $k name]]]
    if {[lsearch -exact [inj twoDev {}] [prop $k name]] >= 0} { return [mkiter [list $lD [mk device [dict create pkg [prop $k name]]]]] }
    return [mkiter [list $lD]]
}

# --- user-action layer ------------------------------------------------------
proc OPage {pSchName pPage} {
    logcall ua OPage [list $pPage]
    if {[inj opage] eq "raise"} { error "Page doesn't Exist" }
    set ::gCurPage $pPage
    return ""
}
proc PlaceWire {args} {
    incr ::gWireN
    logcall ua PlaceWire $args
    if {[nthOutcome wire $::gWireN] eq "raise"} { error "stub: PlaceWire failed" }
    return ""
}
proc PlaceText {args} {
    logcall ua PlaceText $args
    # textFail: a glob; PlaceText raises for every text that matches it
    if {[info exists ::gInj(textFail)] && [string match $::gInj(textFail) [lindex $args end]]} {
        error "stub: PlaceText failed"
    }
    return ""
}
# ::gInj(view): raise, or the value it answers
proc IsSchematicViewActive {} {
    if {[inj view 0] eq "raise"} { error "stub: IsSchematicViewActive raised" }
    return [inj view 0]
}

# ---------------------------------------------------------------------------
set CAPGEN [file join [file dirname [info script]] .. capbridge_caparray.tcl]
if {[info exists ::env(CAPBRIDGE_CAPARRAY)]} { set CAPGEN $::env(CAPBRIDGE_CAPARRAY) }
puts "generator under test: $CAPGEN"
source $CAPGEN
puts "VERSION [::ccbp::version]"
# skip the cds_root / glob lookup: the probe below goes through the stub GetLib
set ::ccbp::LIBDIR C:/StubCadence/tools/capture/library

# The feed-through library (TRI_CAP.OLB) does not ship, and caparray refuses a
# TRI spec before any write when the library file it is given does not exist.
# The Dbo* layer is stubbed, so the file's content is never read: an empty
# placeholder made by `file tempfile` in the system temporary folder (named
# explicitly, so it can never land in the current directory or the repository
# tree) is all the existence check needs. Every run passes it as caparray's
# tricaplib argument; it is deleted before the suite exits.
set lTmpDir /tmp
foreach lV {TEMP TMP TMPDIR} {
    if {[info exists ::env($lV)] && [file isdirectory $::env($lV)]} {
        set lTmpDir $::env($lV)
        break
    }
}
set lTriCh [file tempfile ::gTriLib [file join $lTmpDir capbridge_tricap.olb]]
close $lTriCh

set ::gDesignName C:/X/NEWDESIGN.DSN
proc reset {} {
    array unset ::gInj
    array unset ::CS
    set ::gCalls {} ; set ::gCurPage "" ; set ::gPages {}
    set ::gSaveN 0 ; set ::gPlaceN 0 ; set ::gWireN 0 ; set ::gPmCalls 0
    set ::gMarkLibN 0 ; set ::gDelN 0
    set ::gPlacedOn {} ; set ::gGlobalNames {} ; set ::gReleases 0
    set ::gPlaced {} ; set ::gGlobals {} ; set ::gGetPkgN {} ; set ::gIterDel {}
    set ::gSch [mk sch]
    set ::gDesign [mk design [dict create name $::gDesignName]]
    set ::DboSession_s_pDboSession [mk session]
}
proc runcap {pSpec {pGnd VSS} {pExpect __default__}} {
    if {$pExpect eq "__default__"} { set pExpect $::gDesignName }
    if {[catch {::ccbp::caparray $pSpec C0201 $pGnd $pExpect $::gTriLib} lR]} { return "TCLERROR: $lR" }
    return $lR
}
proc calls {pMethod {pPage *}} {
    set n 0
    foreach c $::gCalls {
        if {[lindex $c 1] eq $pMethod && [string match $pPage [lindex $c 2]]} { incr n }
    }
    return $n
}
proc writes {} {
    set n 0
    foreach c $::gCalls { if {[lsearch -exact $::gWriteMethods [lindex $c 1]] >= 0} { incr n } }
    return $n
}
proc lastline {pR} { return [lindex [split $pR "\n"] end] }
# RESULT fields as a dict, or {} when the last line is not a contract RESULT.
proc result {pR} {
    if {[regexp {^RESULT placed=([0-9]+) saved=([0-9]+) warn=([0-9]+) fail=([0-9]+)$} [lastline $pR] -> p s w f]} {
        return [dict create placed $p saved $s warn $w fail $f]
    }
    return {}
}
proc rget {pR pKey} {
    set d [result $pR]
    if {![dict exists $d $pKey]} { return -1 }
    return [dict get $d $pKey]
}
proc hasLine {pR pPat} {
    foreach l [split $pR "\n"] { if {[string match $pPat $l]} { return 1 } }
    return 0
}
proc wires {pPage} {
    set l {}
    foreach c $::gCalls {
        if {[lindex $c 1] eq "PlaceWire" && [lindex $c 2] eq $pPage} { lappend l [lindex $c 3] }
    }
    return $l
}
proc placedOf {pPage} {
    set l {}
    foreach p $::gPlaced { if {[lindex $p 0] eq $pPage} { lappend l [lrange $p 1 end] } }
    return $l
}
proc globalsOf {pPage} {
    set l {}
    foreach g $::gGlobals { if {[lindex $g 0] eq $pPage} { lappend l [lrange $g 1 end] } }
    return $l
}
# PlaceText strings written on one page, in call order
proc textsOf {pPage} {
    set l {}
    foreach c $::gCalls {
        if {[lindex $c 1] eq "PlaceText" && [lindex $c 2] eq $pPage} { lappend l [lindex [lindex $c 3] end] }
    }
    return $l
}
proc show {pR} { foreach l [split $pR "\n"] { puts "        | $l" } }

set SPEC3 {{VDD_A C1 3 0.1u}}

# ---------------------------------------------------------------------------
puts "\nTEST A: a clean run ends with a contract RESULT line"
reset
set r [runcap $SPEC3]
show $r
ok "last line is RESULT placed= saved= warn= fail="   {[llength [result $r]] == 8}
ok "placed=3"                                         {[rget $r placed] == 3}
ok "warn=0 fail=0"                                    {[rget $r warn] == 0 && [rget $r fail] == 0}
ok "saved=4 (summary x2, page x2)"                    {[rget $r saved] == 4}
ok "existing page line unchanged"                     {[hasLine $r "VDD_A: placed 3/3 (fails=0), wires ok=2 fail=0, cols=1 (column-build), A1, saved"]}
ok "ground globals carry the ground net"              {[lsort -unique $::gGlobalNames] eq "VSS"}

# ---------------------------------------------------------------------------
puts "\nTEST B: SaveDesign returning OK=0 is reported on the right page"
reset
set ::gInj(save) {3 bad}
set r [runcap $SPEC3]
show $r
ok "VDD_A: SAVE FAILED (after parts)"                {[hasLine $r "VDD_A: SAVE FAILED (after parts)"]}
ok "RESULT fail>=1"                                   {[rget $r fail] >= 1}
ok "RESULT saved=3"                                   {[rget $r saved] == 3}
reset
set ::gInj(save) {4 raise}
set r [runcap $SPEC3]
ok "a SaveDesign that RAISES after wires -> (after wires)" {[hasLine $r "VDD_A: SAVE FAILED (after wires)"] && [rget $r fail] >= 1}
reset
set ::gInj(save) {1 bad}
set r [runcap $SPEC3]
ok "summary save OK=0 -> SUMMARY: SAVE FAILED (summary)" {[hasLine $r "SUMMARY: SAVE FAILED (summary)"] && [rget $r fail] >= 1}

# ---------------------------------------------------------------------------
puts "\nTEST C: clearpages reads SaveDesign's state"
proc mkExisting {pN} {
    for {set i 1} {$i <= $pN} {incr i} { lappend ::gPages [mk page [dict create name "P$i" parts {}]] }
}
reset ; mkExisting 2
if {[catch {::ccbp::_clearpages_unsafe} r]} { set r "TCLERROR: $r" }
show $r
ok "clean: RESULT deleted=2 fail=0 saved=1"           {[lastline $r] eq "RESULT deleted=2 fail=0 saved=1"}
ok "clean: no SAVE FAILED"                            {![hasLine $r "*SAVE FAILED*"]}
reset ; mkExisting 2 ; set ::gInj(save) {* bad}
if {[catch {::ccbp::_clearpages_unsafe} r]} { set r "TCLERROR: $r" }
show $r
ok "OK=0: clearpages: SAVE FAILED"                    {[hasLine $r "clearpages: SAVE FAILED"]}
ok "OK=0: RESULT deleted=2 fail=1 saved=0"            {[lastline $r] eq "RESULT deleted=2 fail=1 saved=0"}
reset ; mkExisting 1 ; set ::gInj(save) {* raise}
if {[catch {::ccbp::clearpages 1 $::gDesignName} r]} { set r "TCLERROR: $r" }
ok "wrapper path, SaveDesign raises: SAVE FAILED + RESULT fail=1" {[hasLine $r "clearpages: SAVE FAILED"] && [lastline $r] eq "RESULT deleted=1 fail=1 saved=0"}
reset ; mkExisting 1
if {[catch {::ccbp::clearpages 1 C:/X/SOMETHING_ELSE.DSN} r]} { set r "TCLERROR: $r" }
ok "ERR reply (wrong design) keeps its format, no RESULT" {[string match "ERR*" $r] && ![hasLine $r "RESULT*"] && [writes] == 0}

# ---------------------------------------------------------------------------
puts "\nTEST C1: clearpages refuses without a design name, and when it cannot read"
# refused: an ERR reply, no RESULT line, no write call, every page still there
proc refused {pR pPages} {
    return [expr {[string match "ERR*" $pR] && ![hasLine $pR "RESULT*"] && [writes] == 0
                  && [calls DeletePage] == 0 && [llength $::gPages] == $pPages}]
}
proc clear {args} {
    if {[catch {::ccbp::clearpages {*}$args} r]} { set r "TCLERROR: $r" }
    return $r
}
foreach {lWhat lArgs} {"no arguments" {} "force only" {1} "an empty expect" {0 {}} "force and an empty expect" {1 {}}
                       "a blank expect" {0 { }}} {
    reset ; mkExisting 3
    set r [clear {*}$lArgs]
    # the text of this refusal only: "wrong design is active" names expect too
    ok "clearpages with $lWhat -> ERR naming expect, nothing deleted" {[refused $r 3] && [string match "ERR clearpages needs the design it may empty*<expect>*" $r]}
}
reset ; mkExisting 3
set r [clear 0 C:/X/SOMETHING_ELSE.DSN]
ok "clearpages with the wrong expect -> ERR, nothing deleted" {[refused $r 3]}
reset ; mkExisting 3
set r [clear 0 $::gDesignName]
ok "clearpages with the right expect -> every page deleted and saved" {[lastline $r] eq "RESULT deleted=3 fail=0 saved=1" && [llength $::gPages] == 0}
foreach {lWhat lV} {"raises" raise "answers nothing" {} "answers something unreadable" ???} {
    reset ; mkExisting 3 ; set ::gInj(view) $lV
    set r [clear 0 $::gDesignName]
    ok "IsSchematicViewActive $lWhat -> ERR, nothing deleted" {[refused $r 3] && [string match "*IsSchematicViewActive*" $r]}
}
reset ; mkExisting 3 ; set ::gInj(view) 1
set r [clear 0 $::gDesignName]
ok "a view is open -> ERR, nothing deleted"           {[refused $r 3]}
ok "...and the force call it names carries expect"    {[string first "[list ::ccbp::clearpages 1 $::gDesignName] only if" $r] >= 0}
reset ; mkExisting 3 ; set ::gInj(view) raise
set r [clear 1 $::gDesignName]
ok "force 1 still skips the view check"               {[lastline $r] eq "RESULT deleted=3 fail=0 saved=1"}
foreach lAt {0 2 3} {
    foreach lHow {fail okraise} {
        reset ; mkExisting 3 ; set ::gInj(pageStop) [list $lAt $lHow]
        set r [clear 0 $::gDesignName]
        ok "page walk stops at $lAt as '$lHow' -> ERR, nothing deleted" {[refused $r 3] && [hasLine $r "NOTHING was deleted.*"]}
        ok "...the page iterator deleted exactly once" {[dict values $::gIterDel] eq {1}}
    }
}
reset ; mkExisting 3 ; set ::gInj(pageStop) {3 okraise}
if {[catch {::ccbp::designinfo} r]} { set r "TCLERROR: $r" }
ok "designinfo (read-only) still reads an unreadable state as the end" {[hasLine $r "pages 3"]}

# ---------------------------------------------------------------------------
puts "\nTEST D: Project-Manager focus on another design -> nothing drawn"
reset
set ::gInj(pmName) C:/X/SAMPLE.DSN
set r [runcap $SPEC3]
show $r
ok "zero OPage calls"                                 {[calls OPage] == 0}
ok "zero PlaceWire calls"                             {[calls PlaceWire] == 0}
ok "zero PlaceText calls"                             {[calls PlaceText] == 0}
ok {[WARN] VDD_A: OPage FAILED (focus)}              {[hasLine $r "\\\[WARN\\\] VDD_A: OPage FAILED (focus)"]}
ok {[WARN] SUMMARY: OPage FAILED (focus)}             {[hasLine $r "\\\[WARN\\\] SUMMARY: OPage FAILED (focus)"]}
ok "counted as fail (2 pages)"                        {[rget $r fail] == 2}
reset
# focus moves away part-way through the wires of the net page
set ::gInj(pmAfter) 7
set r [runcap {{VDD_A C1 130 0.1u}}]
show $r
set lAfter 0 ; set lSeenSwitch 0 ; set lPm 0
foreach c $::gCalls {
    if {[lindex $c 1] eq "GetActivePMDesign"} { incr lPm ; if {$lPm > 7} { set lSeenSwitch 1 } }
    if {$lSeenSwitch && [lsearch -exact {OPage PlaceWire PlaceText} [lindex $c 1]] >= 0} { incr lAfter }
}
ok "mid-page loss: no OPage/PlaceWire/PlaceText after focus moved" {$lAfter == 0}
ok "mid-page loss: reported once for the page"        {[llength [lsearch -all [split $r "\n"] {\[WARN\] VDD_A: OPage FAILED (focus)}]] == 1}
ok "mid-page loss: it really was mid-page (OPage ran, one wire drawn)" {[calls OPage] == 2 && [calls PlaceWire] == 1}
ok "mid-page loss: the summary page was not affected"   {![hasLine $r "*SUMMARY: OPage FAILED*"]}
ok "mid-page loss: fail=1"                              {[rget $r fail] == 1}

# ---------------------------------------------------------------------------
puts "\nTEST E: footprint counts only when the primary AND the fallback fail"
reset
set ::gInj(set.SetPCBFootprint) bad
set r [runcap {{VDD_A C1 1 0.1u}}]
ok "primary OK=0, fallback ok -> not counted"         {![hasLine $r "*setters failed*"] && [rget $r fail] == 0}
reset
set ::gInj(set.SetPCBFootprint) raise
set r [runcap {{VDD_A C1 1 0.1u}}]
ok "primary raises (TRI's Invalid method), fallback ok -> not counted" {![hasLine $r "*setters failed*"] && [rget $r fail] == 0}
reset
set ::gInj(set.SetPCBFootprint) bad
set ::gInj(set.SetUserPropStringValue) raise
set r [runcap {{VDD_A C1 1 0.1u}}]
show $r
ok "both fail -> footprint=1 in the setters line"     {[hasLine $r "\\\[WARN\\\] VDD_A: setters failed port=0 global=0 ref=0 value=0 footprint=1 pagesize=0"]}
ok "both fail -> exactly one fail"                    {[rget $r fail] == 1}

# ---------------------------------------------------------------------------
puts "\nTEST F: what counts as warn and what counts as fail"
reset
set ::gInj(place) {2 bad}
set r [runcap $SPEC3]
show $r
ok "NewPlacedInst NULL -> fails=1 on the page line"   {[hasLine $r "VDD_A: placed 2/3 (fails=1),*"]}
ok "...counted as warn, not fail"                     {[rget $r warn] >= 1 && [rget $r fail] == 0}
ok "...placed=2"                                      {[rget $r placed] == 2}
reset
set ::gInj(wire) {1 raise}
set r [runcap $SPEC3]
ok "wire failure -> wires fail=1, warn=1, fail=0"     {[hasLine $r "*wires ok=1 fail=1*"] && [rget $r warn] == 1 && [rget $r fail] == 0}
reset
set ::gInj(port) bad
set r [runcap $SPEC3]
show $r
ok "NewPort NULL -> setters failed port=1, fail=1"    {[hasLine $r "\\\[WARN\\\] VDD_A: setters failed port=1 global=0 ref=0 value=0 footprint=0 pagesize=0"] && [rget $r fail] == 1}
reset
set ::gInj(global) raise
set r [runcap $SPEC3]
ok "NewGlobal raises -> global=1, fail=1"             {[hasLine $r "*setters failed port=0 global=1 ref=0*"] && [rget $r fail] == 1}
reset
set ::gInj(set.SetReference) bad
set ::gInj(set.SetPartValue) raise
set r [runcap $SPEC3]
ok "SetReference OK=0 x3, SetPartValue raise x3 -> ref=3 value=3, fail=6" {[hasLine $r "*setters failed port=0 global=0 ref=3 value=3 footprint=0 pagesize=0"] && [rget $r fail] == 6}
reset
set ::gInj(newpageFail) {VDD_A}
set r [runcap $SPEC3]
ok "NewPage NULL -> existing line, counted as fail"   {[hasLine $r "VDD_A: NewPage FAILED, page skipped"] && [rget $r fail] == 1}
reset
set ::gInj(opage) raise
set r [runcap $SPEC3]
ok "OPage raises -> existing OPage FAILED line, fail=2" {[hasLine $r "\\\[WARN\\\] VDD_A: OPage FAILED (Page doesn't Exist).*"] && [rget $r fail] == 2}

# ---------------------------------------------------------------------------
puts "\nTEST G: 900 caps per page"
ok "_rowsFor CAP == 60"                               {[::ccbp::_rowsFor CAP] == 60}
reset
set r [runcap {{VDD_A C1 901 0.1u}}]
show $r
ok "exactly two net pages created"                    {[calls NewPage] == 3 && [hasLine $r "VDD_A (2): placed 1/1*"]}
ok "900 on the first page"                            {[dict get $::gPlacedOn VDD_A] == 900}
ok "1 on the second page"                             {[dict get $::gPlacedOn {VDD_A (2)}] == 1}
ok "RESULT placed=901 fail=0"                         {[rget $r placed] == 901 && [rget $r fail] == 0}
reset
set r [runcap {{VDD_A C1 900 0.1u}}]
ok "900 caps still fit one page"                      {[calls NewPage] == 2}

# ---------------------------------------------------------------------------
puts "\nTEST H: reserved and invalid names ABORT before any write"
foreach {lWhat lSpec lGnd} {
    "net SUMMARY"            {{SUMMARY C1 3 0.1u}}            VSS
    "net summary (any case)" {{VDD_A C1 1 0.1u} {summary C5 2 0.1u}} VSS
    "ground net empty"       {{VDD_A C1 3 0.1u}}             {}
    "ground net bad chars"   {{VDD_A C1 3 0.1u}}             {VSS GND}
    "ground net bad chars 2" {{VDD_A C1 3 0.1u}}             {VSS]}
    "ground net == a net"    {{VDD_A C1 3 0.1u}}             vdd_a
} {
    reset
    set r [runcap $lSpec $lGnd]
    ok "$lWhat -> ABORT"                              {[string match "ABORT*" $r]}
    ok "$lWhat -> zero write calls"                   {[writes] == 0}
    ok "$lWhat -> no RESULT line"                     {![hasLine $r "RESULT*"]}
}
reset
set r [runcap $SPEC3 "VSS_A.1+2/3-x"]
ok "a ground net using every allowed character is accepted" {[rget $r fail] == 0 && [lsort -unique $::gGlobalNames] eq "VSS_A.1+2/3-x"}

# ---------------------------------------------------------------------------
puts "\nTEST I: the SUMMARY value key (NUL separator) still splits CAP from TRI"
reset
set r [runcap {{VDD_A C1 2 0.1u C0402 CAP} {VDD_A C3 2 0.1u C0402 TRI}}]
set lTexts {}
foreach c $::gCalls {
    if {[lindex $c 1] eq "PlaceText" && [lindex $c 2] eq "SUMMARY"} { lappend lTexts [lindex [lindex $c 3] end] }
}
ok "CAP line"                                         {[lsearch -exact $lTexts "  |- 0.1u x2 (C1~C2)"] >= 0}
ok "TRI line kept separate"                           {[lsearch -exact $lTexts "  |- 0.1u TRI x2 (C3~C4)"] >= 0}
ok "one footprint header"                             {[llength [lsearch -all -exact $lTexts "|- C0402"]] == 1}

# ---------------------------------------------------------------------------
puts "\nTEST I1: TRI_CAP, its part, its device unavailable -> ABORT before any write"
foreach {lWhat lKey} {"package TRI_CAP" noPkg "part of TRI_CAP" noPart "device of TRI_CAP" noDev} {
    reset
    set ::gInj($lKey) {TRI_CAP}
    set r [runcap {{VDD_A C1 2 0.1u C0402} {VDD_A C3 2 0.1u C0402 TRI}}]
    ok "$lWhat missing -> ABORT naming TRI_CAP"       {[string match "ABORT*TRI_CAP*" $r]}
    ok "$lWhat missing -> zero write calls, no RESULT line" {[writes] == 0 && ![hasLine $r "RESULT*"]}
    ok "$lWhat missing -> every iterator deleted at most once" {[lsort -unique [dict values $::gIterDel]] in {{} 1}}
    reset
    set ::gInj($lKey) {TRI_CAP}
    set r [runcap $SPEC3]
    ok "$lWhat missing, spec without TRI -> runs clean, never asked for it" {[rget $r placed] == 3 && [rget $r fail] == 0 && ![dict exists $::gGetPkgN TRI_CAP]}
}
foreach {lWhat lKey} {"two parts" twoPart "two devices" twoDev} {
    reset
    set ::gInj($lKey) {TRI_CAP}
    set r [runcap {{VDD_A C1 2 0.1u C0402 TRI}}]
    ok "TRI_CAP with $lWhat is still accepted (the first one is used)" {[rget $r placed] == 2 && [rget $r fail] == 0}
}

# ---------------------------------------------------------------------------
# TESTS J-O pin fixes made before VERSION 14 was released. Every one of them
# fails against an earlier VERSION 14 build, where these calls were caught and
# forgotten.
puts "\nTEST J: clearpages reads DeletePage's state"
reset ; mkExisting 3 ; set ::gInj(delete) {2 bad}
if {[catch {::ccbp::_clearpages_unsafe} r]} { set r "TCLERROR: $r" }
show $r
ok "OK=0 delete not counted: deleted 2: P1, P3"       {[hasLine $r "deleted 2: P1, P3"]}
ok "OK=0 delete listed in the FAILED line"            {[hasLine $r "FAILED 1: P2 (*"]}
ok "OK=0 delete: RESULT deleted=2 fail=1 saved=1"     {[lastline $r] eq "RESULT deleted=2 fail=1 saved=1"}
reset ; mkExisting 1 ; set ::gInj(delete) {* raise}
if {[catch {::ccbp::clearpages 1 $::gDesignName} r]} { set r "TCLERROR: $r" }
ok "raising delete: still FAILED + RESULT deleted=0 fail=1" {[hasLine $r "FAILED 1: P1 (*"] && [lastline $r] eq "RESULT deleted=0 fail=1 saved=1"}

# ---------------------------------------------------------------------------
puts "\nTEST K: MarkAllLibForSave / MarkModified are part of every save"
reset
set ::gInj(marklib) {3 bad}
set r [runcap $SPEC3]
show $r
ok "MarkAllLibForSave OK=0, SaveDesign OK -> VDD_A: SAVE FAILED (after parts)" {[hasLine $r "VDD_A: SAVE FAILED (after parts)"]}
ok "...fail=1 saved=3"                                {[rget $r fail] == 1 && [rget $r saved] == 3}
ok "...SaveDesign itself still ran 4 times"           {[calls SaveDesign] == 4}
reset
set ::gInj(marklib) {4 raise}
set r [runcap $SPEC3]
ok "MarkAllLibForSave raises -> (after wires), fail=1" {[hasLine $r "VDD_A: SAVE FAILED (after wires)"] && [rget $r fail] == 1}
reset
set ::gInj(mark.page) bad
set r [runcap $SPEC3]
show $r
ok "page MarkModified OK=0 -> SUMMARY: SAVE FAILED (summary)" {[hasLine $r "SUMMARY: SAVE FAILED (summary)"]}
ok "page MarkModified OK=0 -> VDD_A: SAVE FAILED (after parts)" {[hasLine $r "VDD_A: SAVE FAILED (after parts)"]}
ok "...fail=2 saved=2"                                {[rget $r fail] == 2 && [rget $r saved] == 2}
reset ; mkExisting 2 ; set ::gInj(marklib) {* bad}
if {[catch {::ccbp::_clearpages_unsafe} r]} { set r "TCLERROR: $r" }
show $r
ok "clearpages, MarkAllLibForSave OK=0 -> SAVE FAILED, RESULT deleted=2 fail=1 saved=0" {[hasLine $r "clearpages: SAVE FAILED"] && [lastline $r] eq "RESULT deleted=2 fail=1 saved=0"}
reset ; mkExisting 2 ; set ::gInj(mark.sch) bad
if {[catch {::ccbp::_clearpages_unsafe} r]} { set r "TCLERROR: $r" }
ok "clearpages, MarkModified OK=0 -> SAVE FAILED, RESULT deleted=2 fail=1 saved=0" {[hasLine $r "clearpages: SAVE FAILED"] && [lastline $r] eq "RESULT deleted=2 fail=1 saved=0"}
reset ; mkExisting 2 ; set ::gInj(mark.sch) raise
if {[catch {::ccbp::_clearpages_unsafe} r]} { set r "TCLERROR: $r" }
ok "clearpages, MarkModified raises -> SAVE FAILED, fail=1" {[hasLine $r "clearpages: SAVE FAILED"] && [lastline $r] eq "RESULT deleted=2 fail=1 saved=0"}

# ---------------------------------------------------------------------------
puts "\nTEST L: SetPageWidth / SetPageHeight are checked"
reset
set ::gInj(set.SetPageWidth) raise
set r [runcap $SPEC3]
show $r
ok "SetPageWidth raises -> net page setters line pagesize=1" {[hasLine $r "\\\[WARN\\\] VDD_A: setters failed port=0 global=0 ref=0 value=0 footprint=0 pagesize=1"]}
ok "SetPageWidth raises -> SUMMARY setters line pagesize=1"  {[hasLine $r "\\\[WARN\\\] SUMMARY: setters failed port=0 global=0 ref=0 value=0 footprint=0 pagesize=1"]}
ok "...fail=2, the run still completes (placed=3)"    {[rget $r fail] == 2 && [rget $r placed] == 3}
reset
set ::gInj(set.SetPageHeight) raise
set ::gInj(set.SetPageWidth) raise
set r [runcap $SPEC3]
ok "both page-size setters raise -> pagesize=2 per page, fail=4" {[hasLine $r "\\\[WARN\\\] VDD_A: setters failed * pagesize=2"] && [rget $r fail] == 4}
reset
# SetPageWidth / SetPageHeight are void: "" with no raise is SUCCESS
set r [runcap $SPEC3]
show $r
ok "void page-size setters (return empty, no raise) -> no setters line" {![hasLine $r "*setters failed*"] && ![hasLine $r "*pagesize=*"]}
ok "void page-size setters -> RESULT fail=0 warn=0"   {[rget $r fail] == 0 && [rget $r warn] == 0}
ok "void page-size setters were really called (2 pages)" {[calls SetPageWidth] == 2 && [calls SetPageHeight] == 2}

# ---------------------------------------------------------------------------
puts "\nTEST M: title / legend / TOTAL PlaceText failures are warnings"
reset
set ::gInj(textFail) "0.1u (C0201)*"
set r [runcap $SPEC3]
show $r
ok {legend PlaceText raises -> [WARN] VDD_A: text failed 1} {[hasLine $r "\\\[WARN\\\] VDD_A: text failed 1"]}
ok "...warn=1, fail unchanged (0)"                    {[rget $r warn] == 1 && [rget $r fail] == 0}
reset
set ::gInj(textFail) "TOTAL x*"
set r [runcap $SPEC3]
ok "TOTAL PlaceText raises -> text failed 1, warn=1"  {[hasLine $r "\\\[WARN\\\] VDD_A: text failed 1"] && [rget $r warn] == 1 && [rget $r fail] == 0}
reset
set ::gInj(textFail) "VDD_A"
set r [runcap $SPEC3]
ok "page-title PlaceText raises -> text failed 1, warn=1" {[hasLine $r "\\\[WARN\\\] VDD_A: text failed 1"] && [rget $r warn] == 1 && [rget $r fail] == 0}
reset
set ::gInj(textFail) "SUMMARY  (*"
set r [runcap $SPEC3]
ok {SUMMARY title PlaceText raises -> [WARN] SUMMARY: text failed 1} {[hasLine $r "\\\[WARN\\\] SUMMARY: text failed 1"] && [rget $r warn] == 1 && [rget $r fail] == 0}

# ---------------------------------------------------------------------------
puts "\nTEST N: focus name comparison (case, slash direction, padding)"
reset
set ::gInj(pmName) { c:\x\newdesign.dsn }
set r [runcap $SPEC3]
show $r
ok "case + backslashes + padding -> accepted, wires drawn" {[calls PlaceWire] == 2 && ![hasLine $r "*OPage FAILED*"] && [rget $r fail] == 0}
foreach lOther {C:/X/NEWDESIGN2.DSN C:/Y/NEWDESIGN.DSN {C:\Y\NEWDESIGN.DSN} NEWDESIGN.DSN {}} {
    reset
    set ::gInj(pmName) $lOther
    set r [runcap $SPEC3]
    ok "PM design '$lOther' -> still OPage FAILED (focus), nothing drawn" {[hasLine $r "\\\[WARN\\\] VDD_A: OPage FAILED (focus)"] && [calls PlaceWire] == 0 && [rget $r fail] == 2}
}

# ---------------------------------------------------------------------------
puts "\nTEST O: a clean full run has no false positives"
reset
set r [runcap {{VDD_A C1 901 0.1u} {VDD_B C2000 2 1u C0402 TRI} {VDD_C C3000 5 10u C0603}}]
show $r
ok "RESULT warn=0 fail=0"                             {[rget $r warn] == 0 && [rget $r fail] == 0}
ok "no WARN line, no FAILED line"                     {![hasLine $r "*\\\[WARN\\\]*"] && ![hasLine $r "*FAILED*"]}
ok "placed=908, every SaveDesign counted"             {[rget $r placed] == 908 && [rget $r saved] == [calls SaveDesign]}
reset ; mkExisting 3
if {[catch {::ccbp::_clearpages_unsafe} r]} { set r "TCLERROR: $r" }
ok "clean clearpages: RESULT deleted=3 fail=0 saved=1" {[lastline $r] eq "RESULT deleted=3 fail=0 saved=1" && ![hasLine $r "*FAILED*"]}

# ---------------------------------------------------------------------------
puts "\nTEST P: the type field -- unknown types refused, RES accepted"
ok "generator is VERSION 16"                          {[::ccbp::version] == 16}
reset
set r [runcap {{VDD_A C1 2 0.1u C0402 XX}}]
ok "unknown type -> ABORT naming CAP, TRI and RES"    {[string match "ABORT*" $r] && [string match "*type must be CAP, TRI or RES*" $r]}
ok "unknown type -> zero write calls"                 {[writes] == 0}
reset
set r [runcap {{VDD_A C1 2 0.1u C0402} {VDD_A R1 4 10K R0402 RES}}]
ok "RES runs: no ABORT, RESULT placed=6 fail=0 warn=0" {![string match "ABORT*" $r] && [rget $r placed] == 6 && [rget $r fail] == 0 && [rget $r warn] == 0}
ok "RES: nothing says 'not implemented'"              {![string match "*not implemented*" $r]}
reset
set r [runcap {{VDD_A R1 2 10K R0402 res} {VDD_A R3 1 1K R0402 Res}}]
ok "the type word is case-insensitive (res, Res)"     {[rget $r placed] == 3 && [rget $r fail] == 0}
reset
set r [runcap {{VDD_A R1 2 10K R0402 RESISTOR}}]
ok "near-miss type RESISTOR -> ABORT, zero writes"    {[string match "ABORT*type must be CAP, TRI or RES*" $r] && [writes] == 0}
reset
set r [runcap {{VDD_A C1 2 0.1u C0402} {VDD_A C3 2 0.1u C0402 TRI}}]
ok "CAP + TRI without RES still runs clean"           {[rget $r fail] == 0 && [rget $r placed] == 4}

# ---------------------------------------------------------------------------
# TEST T8 is a GOLDEN test: the values below are what the generator produced
# BEFORE the per-type literals (ground y offset, wire top, power-wire bottom,
# placement branch) were pulled out into helpers, and they must not move.
puts "
TEST T8: golden geometry of a CAP + TRI + RES page (every placement, global and wire)"
reset
set r [runcap {{VDD_A C1 12 0.1u C0402 CAP} {VDD_A C101 2 1u C0402 TRI} {VDD_A R1 4 10K R0402 RES}}]
ok "T8 run is clean"                                  {[rget $r placed] == 18 && [rget $r fail] == 0 && [rget $r warn] == 0}
set lExpP {
    {C1 {CAP NP} {pt 60 130} 1} {C2 {CAP NP} {pt 60 150} 1} {C3 {CAP NP} {pt 60 170} 1}
    {C4 {CAP NP} {pt 60 190} 1} {C5 {CAP NP} {pt 60 210} 1} {C6 {CAP NP} {pt 60 230} 1}
    {C7 {CAP NP} {pt 60 250} 1} {C8 {CAP NP} {pt 60 270} 1} {C9 {CAP NP} {pt 60 290} 1}
    {C10 {CAP NP} {pt 60 310} 1} {C11 {CAP NP} {pt 60 350} 1} {C12 {CAP NP} {pt 60 370} 1}
    {C101 TRI_CAP {pt 260 200} 0} {C102 TRI_CAP {pt 260 280} 0}
    {R1 R {pt 460 130} 1} {R2 R {pt 460 150} 1} {R3 R {pt 460 170} 1} {R4 R {pt 460 190} 1}
}
ok "T8 NewPlacedInst: refdes, package, loc, rot of every part" {[placedOf VDD_A] eq [list {*}$lExpP]}
ok "T8 ground symbols: CAP column (60,410), TRI column (330,360), RES column (480,230)" {[globalsOf VDD_A] eq {{VSS {pt 60 410}} {VSS {pt 330 360}} {VSS {pt 480 230}}}}
ok "T8 PlaceWire endpoints, in order" {[wires VDD_A] eq [list {*}{
    {0.50 1.10 4.50 1.10}
    {0.50 1.10 0.50 3.80} {0.80 1.40 0.80 4.10}
    {2.50 1.10 2.50 3.30} {3.50 2.00 3.50 3.60}
    {4.50 1.10 4.50 2.00} {5.00 1.40 5.00 2.30}}]}

# ---------------------------------------------------------------------------
puts "\nTEST R1: a CAP + TRI + RES page -- packages, rot, pin geometry, SUMMARY"
reset
set r [runcap {{VDD_A C1 3 0.1u C0402} {VDD_A C4 2 1u C0402 TRI} {VDD_A R1 4 10K R0402 RES}}]
show $r
ok "R1 run is clean: placed=9 fail=0 warn=0"          {[rget $r placed] == 9 && [rget $r fail] == 0 && [rget $r warn] == 0}
ok "R1 page line: three columns, 7 wires"             {[hasLine $r "VDD_A: placed 9/9 (fails=0), wires ok=7 fail=0, cols=3 (column-build), A1, saved"]}
ok "R1 every part: package (CAP NP / TRI_CAP / R), loc and rot" {[placedOf VDD_A] eq [list {*}{
    {C1 {CAP NP} {pt 60 130} 1} {C2 {CAP NP} {pt 60 150} 1} {C3 {CAP NP} {pt 60 170} 1}
    {C4 TRI_CAP {pt 260 200} 0} {C5 TRI_CAP {pt 260 280} 0}
    {R1 R {pt 460 130} 1} {R2 R {pt 460 150} 1} {R3 R {pt 460 170} 1} {R4 R {pt 460 190} 1}}]}
# R rot 1: pin1 hot spot = origin+(-10,+10) = (450, y+0) on the power rail x=450;
# pin2 = origin+(+40,+10) = (500, ..) on the ground rail 50 to the right.
ok "R1 ground symbols: CAP (60,210), TRI (330,360), RES at rail+50-20 = (480,230)" {[globalsOf VDD_A] eq [list {*}{{VSS {pt 60 210}} {VSS {pt 330 360}} {VSS {pt 480 230}}}]}
ok "R1 wires: RES column power rail x=4.50 to 2.00, ground rail x=5.00 (+50) from 1.40 to 2.30" {[wires VDD_A] eq [list {*}{
    {0.50 1.10 4.50 1.10}
    {0.50 1.10 0.50 1.80} {0.80 1.40 0.80 2.10}
    {2.50 1.10 2.50 3.30} {3.50 2.00 3.50 3.60}
    {4.50 1.10 4.50 2.00} {5.00 1.40 5.00 2.30}}]}
set lTx [textsOf SUMMARY]
ok "R1 SUMMARY header: caps only in M, resistors counted apart" {[lsearch -exact $lTx "SUMMARY  (1 nets, 5 caps, 4 resistors)"] >= 0}
ok "R1 net total is caps + feed-through only (0.3u + 2u)" {[lsearch -exact $lTx "VDD_A    total = 2.3u"] >= 0}
ok "R1 tree: RES line tagged, own footprint group" {[lsearch -exact $lTx "|- R0402"] >= 0 && [lsearch -exact $lTx "  |- 10K RES x4 (R1~R4)"] >= 0}
ok "R1 tree: CAP and TRI lines unchanged"             {[lsearch -exact $lTx "  |- 0.1u x3 (C1~C3)"] >= 0 && [lsearch -exact $lTx "  |- 1u TRI x2 (C4~C5)"] >= 0}
set lLg [textsOf VDD_A]
ok "R1 legend: RES tag, TOTAL counts every placed part" {[lsearch -exact $lLg "10K (R0402) RES x4 (R1-R4)"] >= 0 && [lsearch -exact $lLg "TOTAL x9"] >= 0}
reset
set r [runcap $SPEC3]
set lTx [textsOf SUMMARY]
ok "R1 no resistors: header byte-for-byte the old one"  {[lsearch -exact $lTx "SUMMARY  (1 nets, 3 caps)"] >= 0 && [lsearch -exact $lTx "VDD_A    total = 300n"] >= 0}

# ---------------------------------------------------------------------------
puts "\nTEST R2: package R, its part, its device unavailable -> ABORT before any write"
set lAbortR "ABORT (design untouched): package 'R' (part/device) not usable in C:/StubCadence/tools/capture/library/Discrete.olb"
foreach {lWhat lKey} {"package R" noPkg "part of R" noPart "device of R" noDev} {
    reset
    set ::gInj($lKey) {R}
    set r [runcap {{VDD_A C1 2 0.1u C0402} {VDD_A R1 2 10K R0402 RES}}]
    ok "$lWhat missing -> exact ABORT text"           {$r eq $lAbortR}
    ok "$lWhat missing -> zero write calls"           {[writes] == 0}
    ok "$lWhat missing -> no RESULT line"             {![hasLine $r "RESULT*"]}
}

# A package R with two parts, or two devices, is not the plain R: not usable.
# Each probe iterator is deleted exactly once, also when Next raises.
foreach {lWhat lKey} {"two parts" twoPart "two devices" twoDev} {
    reset
    set ::gInj($lKey) {R}
    set r [runcap {{VDD_A C1 2 0.1u C0402} {VDD_A R1 2 10K R0402 RES}}]
    ok "R2 $lWhat -> exact ABORT text"                {$r eq $lAbortR}
    ok "R2 $lWhat -> zero write calls"                {[writes] == 0}
    ok "R2 $lWhat -> every iterator deleted exactly once" {[llength [dict keys $::gIterDel]] > 0 && [lsort -unique [dict values $::gIterDel]] eq {1}}
}
foreach {lWhat lKey} {"NextPart raising" part "NextDevice raising" device} {
    reset
    set ::gInj(raiseNext) $lKey
    set r [runcap {{VDD_A C1 2 0.1u C0402} {VDD_A R1 2 10K R0402 RES}}]
    ok "R2 $lWhat -> exact ABORT text, zero writes"   {$r eq $lAbortR && [writes] == 0}
    ok "R2 $lWhat -> iterator still deleted, once"    {[llength [dict keys $::gIterDel]] > 0 && [lsort -unique [dict values $::gIterDel]] eq {1}}
}
# A second advance that FAILS (NULL with a non-1022 state) leaves the count
# unverified: not usable, even though no second item came back.
foreach {lWhat lKey} {"second NextPart failing" part "second NextDevice failing" device} {
    reset
    set ::gInj(failNext) $lKey
    set r [runcap {{VDD_A C1 2 0.1u C0402} {VDD_A R1 2 10K R0402 RES}}]
    ok "R2 $lWhat -> exact ABORT text, zero writes"   {$r eq $lAbortR && [writes] == 0}
    ok "R2 $lWhat -> no RESULT line"                  {![hasLine $r "RESULT*"]}
    ok "R2 $lWhat -> iterator deleted exactly once"   {[llength [dict keys $::gIterDel]] > 0 && [lsort -unique [dict values $::gIterDel]] eq {1}}
}

# ---------------------------------------------------------------------------
puts "\nTEST R3: a spec without RES never probes R"
foreach lKey {noPkg noPart noDev} {
    reset
    set ::gInj($lKey) {R}
    set r [runcap {{VDD_A C1 2 0.1u C0402} {VDD_A C3 2 0.1u C0402 TRI}}]
    ok "$lKey R + CAP/TRI spec runs clean"            {[rget $r placed] == 4 && [rget $r fail] == 0 && ![string match "ABORT*" $r]}
    ok "$lKey R + CAP/TRI spec never asked for R"     {![dict exists $::gGetPkgN R]}
}
reset
set r [runcap {{VDD_A C1 2 0.1u C0402} {VDD_A R1 2 10K R0402 RES}}]
ok "with RES, R is fetched once for the probe and once for the page" {[dict get $::gGetPkgN R] == 2}

# ---------------------------------------------------------------------------
puts "\nTEST R4: R is re-fetched on every page that has a RES column (handles die at each release)"
reset
set r [runcap {{VDD_A R1 901 10K R0402 RES}}]
show $r
ok "R4 two pages, 901 resistors placed, no stale handle used" {[rget $r placed] == 901 && [rget $r fail] == 0 && [calls NewPage] == 3}
ok "R4 probe + one fetch per page = 3 GetPackage {R}" {[dict get $::gGetPkgN R] == 3}
reset
set r [runcap {{VDD_A C1 900 0.1u C0402} {VDD_A R1 2 10K R0402 RES}}]
ok "R4 a page without a RES column does not fetch R: probe + page 2 only" {[dict get $::gGetPkgN R] == 2 && [rget $r placed] == 902 && [rget $r fail] == 0}

# ---------------------------------------------------------------------------
puts "\nTEST R5: R becomes unfetchable mid-run -> a counted failure, not an abort"
reset
set ::gInj(pkgFailFrom) {R 2}
set r [runcap {{VDD_A C1 900 0.1u C0402} {VDD_A R1 2 10K R0402 RES}}]
show $r
ok "R5 not an abort: RESULT line present, no 'design untouched'" {[llength [result $r]] == 8 && ![string match "*design untouched*" $r]}
ok "R5 the failure is counted in fail="               {[rget $r fail] == 1}
ok "R5 page 1 (caps) still complete, page 2 RES not placed" {[dict get $::gPlacedOn VDD_A] == 900 && ![dict exists $::gPlacedOn {VDD_A (2)}]}
ok "R5 the failure names the page and R"              {[hasLine $r "VDD_A (2): package 'R' (part/device) could not be fetched*"]}
ok "R5 the two unplaced resistors show as fails=2 and as warn" {[hasLine $r "VDD_A (2): placed 0/2 (fails=2),*"] && [rget $r warn] >= 2}
ok "R5 placed counts the caps only"                   {[rget $r placed] == 900}

# ---------------------------------------------------------------------------
puts "\nTEST R6: full page boundary -- 15 full CAP columns + 1 RES group = 2 pages, RES is column 1 of page 2"
reset
set r [runcap {{VDD_A C1 900 0.1u C0402} {VDD_A R1 1 10K R0402 RES}}]
show $r
ok "R6 exactly two net pages (+ SUMMARY)"             {[calls NewPage] == 3}
ok "R6 page 1 holds 900 caps in 15 columns"           {[dict get $::gPlacedOn VDD_A] == 900 && [hasLine $r "VDD_A: placed 900/900 (fails=0), wires ok=31 fail=0, cols=15 *"]}
ok "R6 'VDD_A (2)' has one RES column"               {[hasLine $r "VDD_A (2): placed 1/1 (fails=0), wires ok=2 fail=0, cols=1 (column-build), A1, saved"]}
ok "R6 the resistor is column 1 of page 2: package R at (60,130)" {[placedOf {VDD_A (2)}] eq [list {R1 R {pt 60 130} 1}]}
ok "R6 its ground symbol sits at rail+50: (80,170)"   {[globalsOf {VDD_A (2)}] eq [list {VSS {pt 80 170}}]}
ok "R6 multi-page line says parts, not caps"          {[hasLine $r "VDD_A: total 901 parts across 2 pages, one port 'VDD_A' on each"]}
ok "R6 the planner agrees with the builder (SUMMARY lists both pages' parts)" {[rget $r placed] == 901 && [rget $r fail] == 0}
reset
set r [runcap {{VDD_A C1 901 0.1u C0402}}]
ok "R6 without resistors the line still says caps"    {[hasLine $r "VDD_A: total 901 caps across 2 pages, one port 'VDD_A' on each"]}
reset
set r [runcap {{VDD_A C1 901 0.1u C0402} {VDD_B R1 2 10K R0402 RES}}]
ok "R6 a caps-only multi-page net keeps 'caps' next to a net that has RES" {[hasLine $r "VDD_A: total 901 caps across 2 pages, one port 'VDD_A' on each"] && ![hasLine $r "VDD_A: total 901 parts*"]}
reset
set r [runcap {{VDD_A C1 901 0.1u C0402} {VDD_B R1 901 10K R0402 RES}}]
ok "R6 the RES net says parts, the caps-only net still says caps" {[hasLine $r "VDD_A: total 901 caps across 2 pages*"] && [hasLine $r "VDD_B: total 901 parts across 2 pages*"]}
# The planner must count RES groups when it checks for page-name clashes: an
# existing 'VDD_A (2)' is hit only by the RES group spilling onto page 2.
reset
lappend ::gPages [mk page [dict create name "VDD_A (2)" parts {}]]
set r [runcap {{VDD_A C1 900 0.1u C0402} {VDD_A R1 1 10K R0402 RES}}]
ok "R6 planner counts RES: existing 'VDD_A (2)' -> ABORT naming it" {[string match "ABORT (design untouched)*" $r] && [string match "*'VDD_A (2)'*" $r]}
ok "R6 planner counts RES: zero writes, no RESULT"    {[writes] == 0 && ![hasLine $r "RESULT*"]}

# ---------------------------------------------------------------------------
puts "\nTEST R7: capacitors and resistors on one net -- resistors never enter a capacitance total"
# 200 x 0.01u + 100 x 0.22u + 50 x 4.7u = 259u (the worked example in
# caparray_math_test.py), plus resistors whose values read as farads.
reset
set r [runcap {{VDD_D C1 200 0.01u C0201} {VDD_D C201 100 0.22u C0201} {VDD_D C301 50 4.7u C0402}
               {VDD_D R1 5 10K R0402 RES} {VDD_D R6 3 1M R0402 RES} {VDD_D R9 2 100 R0402 RES}
               {NET_R R20 4 10K R0402 RES}}]
show $r
set lTx [textsOf SUMMARY]
ok "R7 net with caps and 10K/1M/100 resistors: total = 259u, nothing else on the line" {[lsearch -exact $lTx "VDD_D    total = 259u"] >= 0}
ok "R7 no unreadable-value WARN anywhere in the SUMMARY" {[llength [lsearch -all -glob $lTx "*unreadable*"]] == 0}
ok "R7 resistor-only net: header is just the name, no total =" {[lsearch -exact $lTx "NET_R"] >= 0 && [llength [lsearch -all -glob $lTx "NET_R *"]] == 0}
ok "R7 header: 350 caps, 14 resistors"               {[lsearch -exact $lTx "SUMMARY  (2 nets, 350 caps, 14 resistors)"] >= 0}
ok "R7 each resistor value is its own tagged line"   {[lsearch -exact $lTx "  |- 10K RES x5 (R1~R5)"] >= 0 && [lsearch -exact $lTx "  |- 1M RES x3 (R6~R8)"] >= 0 && [lsearch -exact $lTx "  |- 100 RES x2 (R9~R10)"] >= 0}
ok "R7 the run is clean"                              {[rget $r placed] == 364 && [rget $r fail] == 0 && [rget $r warn] == 0}
reset
set r [runcap {{VDD_A C1 2 ??? C0402} {VDD_A R1 2 10K R0402 RES} {VDD_A R3 2 4R7 R0402 RES}}]
set lTx [textsOf SUMMARY]
ok "R7 an unreadable CAP is still flagged, once, and resistors add nothing to it" {[lsearch -exact $lTx "VDD_A    total = 0  \[WARN\] 1 group(s) with unreadable value NOT counted"] >= 0}

catch {file delete $::gTriLib}
puts ""
puts "PASS=$gPass FAIL=$gFail"
exit [expr {$gFail ? 1 : 0}]
