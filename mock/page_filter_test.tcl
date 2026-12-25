# page_filter_test.tcl - run tools/page_filter.tcl END TO END on a stubbed
# Capture, with injectable failures.
#
#   tclsh mock/page_filter_test.tcl
#
# Runs under Cadence's own tclsh (Tcl 8.6, the Tcl Capture embeds). It opens no
# socket and never talks to a real Capture: every Dbo* command is a stub.
# CAPBRIDGE_PAGE_FILTER in the environment overrides which page_filter.tcl is
# loaded, so this suite can be pointed at an older copy and shown to FAIL there.
# An older copy without the -design option is driven without it, so it fails for
# the behaviour under test and not for an unknown option.
#
# WHAT IT PINS: when a walk counts as finished (NULL with OK=0 and Code=1022, as
# Capture 17.2 ends every container iteration) and when it is a failure, that an
# unreadable page name, schematic name, design name or view state stops a delete
# before the first DeletePage, that -commit 1 needs a matching -design and only
# ever touches that design, that an option with a bad or missing value is refused
# before anything is read, that pagestats never returns a partial answer, and what
# happens after the delete (MarkModified, the re-scan and its name check, and a
# page whose DeletePage result is unknown).
# TEST N runs the four segments of modules/cookbook/pagedelete.md as they are
# written there: what a user copies has to refuse the same mistakes.
#
# WHAT IT CANNOT PIN: Dbo* semantics. The stubs encode what was measured on
# Capture 17.2 (the 1022 end state) and what the documentation says (DeletePage
# returns a DboState); nothing here has touched a real Capture.

set gPass 0
set gFail 0
set ::gLast ""
proc ok {pWhat pCond} {
    global gPass gFail
    # an assertion that raises is a FAIL, not the end of the suite
    if {[catch {uplevel 1 [list expr $pCond]} lRes]} { set lRes 0 }
    if {$lRes} {
        incr gPass ; puts "  \[PASS\] $pWhat"
    } else {
        incr gFail ; puts "  \[FAIL\] $pWhat"
        foreach l [split $::gLast "\n"] { puts "        | $l" }
    }
}

# ---------------------------------------------------------------------------
# stub object system: an object is a command aliased to `call <self>`
# ---------------------------------------------------------------------------
set ::gSeq 0
set ::gReleases 0
set ::gSaves 0
proc mk {pKind {pProps {}}} {
    set lName "::sobj[incr ::gSeq]"
    set ::K($lName) $pKind
    set ::P($lName) $pProps
    interp alias {} $lName {} call $lName
    return $lName
}
proc prop {pSelf pKey} { return [dict get $::P($pSelf) $pKey] }
proc setprop {pSelf pKey pVal} { dict set ::P($pSelf) $pKey $pVal }
proc call {pSelf pMethod args} {
    set lKind $::K($pSelf)
    lappend ::gCalls [list $lKind $pMethod]
    set lH "::m.$lKind.$pMethod"
    if {[llength [info commands $lH]] == 0} { error "stub: $lKind has no method $pMethod" }
    return [$lH $pSelf {*}$args]
}
proc calls {pMethod} {
    set n 0
    foreach c $::gCalls { if {[lindex $c 1] eq $pMethod} { incr n } }
    return $n
}
proc inj {pKey {pDefault ""}} {
    if {[info exists ::gInj($pKey)]} { return $::gInj($pKey) }
    return $pDefault
}

# --- DboState -----------------------------------------------------------
proc mkstate {args} {
    return [mk state [dict merge {ok 1 code 0 okraise 0 coderaise 0 msg "" dead 0} $args]]
}
proc DboState {} {
    set lS [mkstate]
    lappend ::gStates $lS
    return $lS
}
proc alive {s} { if {[prop $s dead]} { error "stub: DboState used after -delete" } }
proc ::m.state.OK {s} {
    alive $s
    if {[prop $s okraise]} { error "stub: OK raised" }
    return [prop $s ok]
}
proc ::m.state.Code {s} {
    alive $s
    if {[prop $s coderaise]} { error "stub: no Code accessor" }
    return [prop $s code]
}
proc ::m.state.Message {s pBuf} { alive $s ; set ::CS($pBuf) [prop $s msg] ; return "" }
proc ::m.state.-delete {s} {
    if {[prop $s dead]} { lappend ::gTwice $s }
    setprop $s dead 1
    return ""
}

# How a Next* call that returns NULL leaves the state it was handed.
#   end        what Capture 17.2 writes at normal exhaustion: OK=0, Code=1022
#   okend      OK=1, also a normal end
#   nocode     OK=0, no Code accessor, but the message names ORDBDLL-1022
#   fail       a genuine failure: OK=0 with another code
#   nocodefail OK=0, no Code accessor, and the message names another error
#   okraise    the OK accessor itself raises: nobody can tell
proc stopWith {st pHow} {
    switch -- $pHow {
        end        { array set lNew {ok 0 code 1022 msg "ERROR(ORDBDLL-1022): At normal end of iteration"} }
        okend      { array set lNew {ok 1 code 0} }
        nocode     { array set lNew {ok 0 coderaise 1 msg "ERROR(ORDBDLL-1022): At normal end of iteration"} }
        fail       { array set lNew {ok 0 code 1043 msg "ERROR(ORDBDLL-1043): stub failure"} }
        nocodefail { array set lNew {ok 0 coderaise 1 msg "ERROR(ORDBDLL-1043): stub failure"} }
        okraise    { array set lNew {ok 0 code 1022 okraise 1} }
        default    { error "stub: unknown stop $pHow" }
    }
    foreach lK [array names lNew] { setprop $st $lK $lNew($lK) }
    return NULL
}

# --- CString helpers ------------------------------------------------------
proc DboTclHelper_sMakeCString {{pStr ""}} {
    set lC [mk cstr]
    set ::CS($lC) $pStr
    return $lC
}
proc DboTclHelper_sGetConstCharPtr {pC} { return $::CS($pC) }
proc DboTclHelper_sReleaseAllCreatedPtrs {} { incr ::gReleases ; array unset ::CS ; return "" }
proc DboSession {args} { return "" }

# --- iterators ------------------------------------------------------------
# owner is "<level>:<name>", level one of views pages parts wires designs.
# gInj(noiter,<owner>) = raise | null : the New*Iter call fails.
# gInj(stop,<owner>)   = {N how}      : the advance with index N returns NULL
#                                       and leaves the state as `how` says.
proc mkiter {pOwner pItems} {
    switch -- [inj noiter,$pOwner] {
        raise { error "stub: iterator for $pOwner raised" }
        null  { return NULL }
    }
    set lIt [mk iter [dict create owner $pOwner items $pItems idx 0]]
    lappend ::gIters $lIt
    return $lIt
}
proc iterNext {it st} {
    set lOwner [prop $it owner]
    set lItems [prop $it items]
    set lI     [prop $it idx]
    lappend ::gStateUse([lindex [split $lOwner :] 0]) $st
    lassign [inj stop,$lOwner {-1 end}] lAt lHow
    if {$lI == $lAt} { return [stopWith $st $lHow] }
    if {$lI >= [llength $lItems]} { return [stopWith $st end] }
    setprop $it idx [expr {$lI + 1}]
    setprop $st ok 1 ; setprop $st code 0
    return [lindex $lItems $lI]
}
foreach lM {NextView NextPage NextPartInst NextWire NextDesign} {
    proc ::m.iter.$lM {it st} { return [iterNext $it $st] }
}
proc iterDel {it pLevel} {
    dict incr ::gDel $it
    if {[lindex [split [prop $it owner] :] 0] ne $pLevel} { lappend ::gWrongDtor $it }
    return ""
}
foreach {lD lLevel} {
    delete_DboLibViewsIter        views
    delete_DboSchematicPagesIter  pages
    delete_DboPagePartInstsIter   parts
    delete_DboPageWiresIter       wires
    delete_DboSessionDesignsIter  designs
} {
    proc $lD {pIt} "return \[iterDel \$pIt $lLevel\]"
}
# Every iterator deleted exactly once, by its own destructor (a double free
# kills Capture), and every DboState deleted.
proc clean {} {
    foreach lIt $::gIters {
        if {![dict exists $::gDel $lIt] || [dict get $::gDel $lIt] != 1} { return 0 }
    }
    foreach lS $::gStates { if {![prop $lS dead]} { return 0 } }
    return [expr {[llength $::gWrongDtor] == 0 && [llength $::gTwice] == 0}]
}
# 1 when no DboState served two iterator levels.
proc ownStates {} {
    array set lSeen {}
    foreach lLevel [array names ::gStateUse] {
        foreach lS [lsort -unique $::gStateUse($lLevel)] {
            if {[info exists lSeen($lS)]} { return 0 }
            set lSeen($lS) 1
        }
    }
    return 1
}

# --- names ----------------------------------------------------------------
# gInj(name,<kind>:<name>) = raise | empty | nowrite
proc stubName {s pBuf} {
    switch -- [inj name,$::K($s):[prop $s name]] {
        raise   { error "stub: GetName raised" }
        nowrite { return [mkstate ok 0 code 9999] }
        empty   { set ::CS($pBuf) "" ; return [mkstate] }
    }
    set ::CS($pBuf) [prop $s name]
    return [mkstate]
}
foreach lK {design sch page} {
    proc ::m.$lK.GetName {s pBuf} { return [stubName $s $pBuf] }
}

# --- session / design / schematic / page ----------------------------------
set ::IterDefs_SCHEMATICS schematics-only
proc ::m.session.GetActiveDesign {s} {
    incr ::gActiveN
    if {[info exists ::gInj(activeSwitch)] && $::gActiveN > 1} { return $::gInj(activeSwitch) }
    return $::gActive
}
proc GetActivePMDesign {} { return $::gPM }
proc ::m.session.NewDesignsIter {s st} { return [mkiter designs:all [list $::gA $::gB]] }
proc ::m.session.SaveDesign {s d} { incr ::gSaves ; return [mkstate] }

# With the schematics-only argument the iterator hands out schematic views only.
# Without it, every design here has one more view, first, that is no schematic.
# gInj(noconv,<schematic>) = what DboViewToDboSchematic answers for its view.
proc ::m.design.NewViewsIter {d st args} {
    set lViews {}
    if {[llength $args] == 0} { lappend lViews [mk view [dict create sch NULL]] }
    foreach lS [prop $d schs] {
        lappend lViews [mk view [dict create sch [inj noconv,[prop $lS name] $lS]]]
    }
    return [mkiter views:[prop $d name] $lViews]
}
proc DboViewToDboSchematic {pV} { return [prop $pV sch] }
proc ::m.sch.NewPagesIter {s st} { return [mkiter pages:[prop $s name] [prop $s pages]] }
proc ::m.page.NewPartInstsIter {p st} { return [mkiter parts:[prop $p name] [lrepeat [prop $p parts] part]] }
proc ::m.page.NewWiresIter {p st} { return [mkiter wires:[prop $p name] [lrepeat [prop $p wires] wire]] }
proc ::m.sch.MarkModified {s} { lappend ::gMarked [prop $s name] ; return [mkstate] }

# gInj(delete,<page>):
# Whether the page is gone does not follow from how the call answered, so a raised
# call and an unreadable state each come in both kinds.
#   raise    the call raises, the page stays
#   lateraise the page goes, and then the call raises
#   mute     the call raises with an empty message, the page stays
#   bad      OK=0, the page stays
#   unread   the page goes, but the returned state cannot be read
#   unreadstay the page stays, and the returned state cannot be read
#   null     the page goes, and NULL comes back instead of a state
#   rename   the page goes, and KEEP_A becomes KEEP_Z
#   lose     the page goes, and KEEP_A goes with it
#   breakwalk the page goes, and the next walk over SCH1's pages fails
#   unreadbreak  unread and breakwalk together
proc dropPage {pSch pPage} {
    set lPages [prop $pSch pages]
    set lI [lsearch -exact $lPages $pPage]
    if {$lI < 0} { error "stub: page is not in this schematic" }
    setprop $pSch pages [lreplace $lPages $lI $lI]
}
proc pageNamed {pName} {
    foreach lSch [concat [prop $::gA schs] [prop $::gB schs]] {
        foreach lPg [prop $lSch pages] { if {[prop $lPg name] eq $pName} { return [list $lSch $lPg] } }
    }
    error "stub: no page $pName"
}
proc ::m.sch.DeletePage {s p} {
    set lNm [prop $p name]
    lappend ::gDeleted "[prop $s name]/$lNm"
    set lHow [inj delete,$lNm ok]
    if {$lHow eq "raise"} { error "stub: DeletePage raised" }
    if {$lHow eq "mute"}  { error "" }
    if {$lHow eq "bad"}   { return [mkstate ok 0 code 9999] }
    if {$lHow eq "unreadstay"} { return [mkstate okraise 1] }
    dropPage $s $p
    switch -- $lHow {
        lateraise { error "stub: DeletePage raised" }
        unread    { return [mkstate okraise 1] }
        null      { return NULL }
        rename    { setprop [lindex [pageNamed KEEP_A] 1] name KEEP_Z }
        lose      { dropPage {*}[pageNamed KEEP_A] }
        breakwalk { set ::gInj(stop,pages:SCH1) {1 fail} }
        unreadbreak { set ::gInj(stop,pages:SCH1) {1 fail} ; return [mkstate okraise 1] }
    }
    return [mkstate]
}
# gInj(view): raise, or the value IsSchematicViewActive returns
proc IsSchematicViewActive {} {
    set lV [inj view 0]
    if {$lV eq "raise"} { error "stub: IsSchematicViewActive raised" }
    return $lV
}

proc mkdesign {pName pSchs} {
    set lSchs {}
    foreach lS $pSchs {
        lassign $lS lSn lPs
        set lPages {}
        foreach lP $lPs {
            lassign $lP lPn lParts lWires
            lappend lPages [mk page [dict create name $lPn parts $lParts wires $lWires]]
        }
        lappend lSchs [mk sch [dict create name $lSn pages $lPages]]
    }
    return [mk design [dict create name $pName schs $lSchs]]
}
# made-up paths, with both kinds of slash; they are only ever compared
set ALPHA {<x>\Alpha.DSN}
set BETA  {<x>/BETA.DSN}
proc fresh {} {
    array unset ::gInj ; array unset ::CS ; array unset ::gStateUse
    set ::gCalls {} ; set ::gStates {} ; set ::gIters {} ; set ::gDel {} ; set ::gWrongDtor {} ; set ::gTwice {}
    set ::gDeleted {} ; set ::gMarked {} ; set ::gActiveN 0
    set ::gA [mkdesign $::ALPHA {
        {SCH1 {{KEEP_A 3 5} {DROP_A 1 2} {KEEP_B 0 4}}}
        {SCH2 {{DROP_B 2 2} {KEEP_C 7 1}}}
        {SCH3 {{KEEP_D 1 1}}}
    }]
    set ::gB [mkdesign $::BETA {{SCHB {{KEEP_X 1 1} {DROP_X 1 1}}}}]
    set ::gActive $::gA
    set ::gPM     $::gA
    set ::DboSession_s_pDboSession [mk session]
}
proc pagesOf {pDesign} {
    set l {}
    foreach lS [prop $pDesign schs] {
        foreach lP [prop $lS pages] { lappend l "[prop $lS name]/[prop $lP name]" }
    }
    return $l
}
set ALL_A {SCH1/KEEP_A SCH1/DROP_A SCH1/KEEP_B SCH2/DROP_B SCH2/KEEP_C SCH3/KEEP_D}
set ALL_B {SCHB/KEEP_X SCHB/DROP_X}

# ---------------------------------------------------------------------------
set PGF [file join [file dirname [info script]] .. tools page_filter.tcl]
if {[info exists ::env(CAPBRIDGE_PAGE_FILTER)]} { set PGF $::env(CAPBRIDGE_PAGE_FILTER) }
puts "page_filter under test: $PGF"
source -encoding utf-8 $PGF
set HASDESIGN [string match "*-design*" [info body ::pgf::prune]]

# Each returns the catch code; the reply (or the error text) is in ::gLast.
proc run {args} { return [catch {uplevel #0 $args} ::gLast] }
proc prune {args} {
    if {!$::HASDESIGN && [dict exists $args -design]} { set args [dict remove $args -design] }
    return [run ::pgf::prune {*}$args]
}
proc commit {args} { return [prune -pattern {^KEEP_} -design $::ALPHA -commit 1 {*}$args] }
proc said {pPat} { return [string match $pPat $::gLast] }
# stopped with an error, nothing deleted, nothing marked, both designs intact
proc untouched {pCode} {
    return [expr {$pCode == 1 && [llength $::gDeleted] == 0 && [llength $::gMarked] == 0
                  && [pagesOf $::gA] eq $::ALL_A && [pagesOf $::gB] eq $::ALL_B}]
}

# ---------------------------------------------------------------------------
puts "\nTEST A: every level ends with OK=0 Code=1022 -- the walk is complete"
fresh
set c [prune -pattern {^KEEP_}]
ok "dry run returns a report"                         {$c == 0}
ok "dry run lists both pages that do not match"       {[said "*would delete*DROP_A*would delete*DROP_B*"]}
ok "dry run deletes nothing and marks nothing"        {[llength $::gDeleted] == 0 && [llength $::gMarked] == 0}
ok "dry run prints the full path of the design"       {[string first $ALPHA $::gLast] >= 0}
fresh
set c [commit]
ok "commit deletes exactly the two pages that do not match" {$c == 0 && $::gDeleted eq {SCH1/DROP_A SCH2/DROP_B}}
ok "commit keeps every matching page"                 {[pagesOf $::gA] eq {SCH1/KEEP_A SCH1/KEEP_B SCH2/KEEP_C SCH3/KEEP_D}}
ok "commit reports deleted 2, failed 0, four left" {[said "*deleted   : 2 *failed: 0*pages now : 4*"]}
ok "commit prints the full path of the design"        {[string first $ALPHA $::gLast] >= 0}
ok "each iterator level has its own DboState"         {[ownStates]}
ok "every iterator and DboState deleted exactly once" {[clean]}
foreach lHow {okend nocode} {
    fresh
    set ::gInj(stop,views:$ALPHA) [list 3 $lHow]
    set ::gInj(stop,pages:SCH1)   [list 3 $lHow]
    set c [commit]
    ok "a walk that ends as '$lHow' is a normal end too" {$c == 0 && $::gDeleted eq {SCH1/DROP_A SCH2/DROP_B}}
}
fresh
ok "collect counts all six pages"                     {[run ::pgf::collect -pattern {^KEEP_}] == 0 && $::gLast == 6}
ok "keep and drop split them"                         {[::pgf::keep] eq {KEEP_A KEEP_B KEEP_C KEEP_D} && [::pgf::drop] eq {DROP_A DROP_B}}
fresh
ok "main prints the full path of the design"          {[run ::pgf::main {^KEEP_}] == 0 && [string first $ALPHA $::gLast] >= 0}

# ---------------------------------------------------------------------------
puts "\nTEST B: NULL with another code is a failed walk -- stop, delete nothing"
foreach {lOwner lAt lMethod} [list \
    views:$ALPHA 1 NextView   views:$ALPHA 0 NextView \
    pages:SCH1   2 NextPage   pages:SCH2   0 NextPage   pages:SCH3 1 NextPage] {
    foreach lHow {fail nocodefail} {
        fresh
        set ::gInj(stop,$lOwner) [list $lAt $lHow]
        set c [commit]
        ok "commit, $lMethod stops at $lAt on [lindex [split $lOwner :] 0] ($lHow) -> error naming it, untouched" \
            {[untouched $c] && [said "*$lMethod*1043*"]}
        ok "...every iterator and DboState still deleted exactly once" {[clean]}
    }
}
fresh
set ::gInj(stop,pages:SCH2) {1 fail}
ok "collect reports a failed walk as an error, not as a shorter list" {[run ::pgf::collect -pattern {^KEEP_}] == 1 && [said "*NextPage*"]}
fresh
set ::gInj(stop,pages:SCH2) {1 fail}
ok "dry run does the same"                            {[prune -pattern {^KEEP_}] == 1 && [said "*NextPage*"]}

# ---------------------------------------------------------------------------
puts "\nTEST C: the OK accessor raises -- nobody can tell, so stop"
foreach {lOwner lAt lMethod} [list views:$ALPHA 3 NextView  views:$ALPHA 1 NextView \
                                   pages:SCH1 3 NextPage    pages:SCH2 1 NextPage] {
    fresh
    set ::gInj(stop,$lOwner) [list $lAt okraise]
    set c [commit]
    ok "commit, OK unreadable after $lMethod $lAt on [lindex [split $lOwner :] 0] -> error naming it, untouched" \
        {[untouched $c] && [said "*$lMethod*OK*"]}
}
fresh
set ::gInj(stop,pages:SCH1) {3 okraise}
ok "the read-only listing keeps reading it as the end" {[run ::pgf::collect -pattern {^KEEP_}] == 0 && $::gLast == 6}

# ---------------------------------------------------------------------------
puts "\nTEST D: -commit 1 needs -design, and it has to match"
# The process-wide release makes every pointer other scripts hold invalid, so a
# call that is refused for its arguments must not do it either.
fresh
set lRel $::gReleases
set c [run ::pgf::prune -pattern {^KEEP_} -commit 1]
ok "no -design -> refused, names the option, untouched" {[untouched $c] && [said "*-design*"]}
ok "...before anything was read"                      {[llength $::gCalls] == 0}
ok "...and without a process-wide release"            {$::gReleases == $lRel}
fresh
set c [run ::pgf::pruneRun {^KEEP_} {} 20000 1 0 1]
ok "pruneRun called directly without a design -> refused the same way, untouched" {[untouched $c] && [said "*-design*"]}
ok "...before anything was read"                      {[llength $::gCalls] == 0}
fresh
set lRel $::gReleases
set c [prune -pattern {^KEEP_} -design {} -commit 1]
ok "empty -design -> refused, untouched"              {[untouched $c]}
ok "...and without a process-wide release"            {$::gReleases == $lRel}
foreach lWrong [list $BETA {<y>\Alpha.DSN} Alpha.DSN {<x>\Alpha2.DSN}] {
    fresh
    set c [prune -pattern {^KEEP_} -design $lWrong -commit 1]
    ok "-design $lWrong -> refused, untouched"        {[untouched $c] && [said "*-design*"]}
}
foreach lRight [list $ALPHA <x>/Alpha.DSN {<X>\ALPHA.dsn} <X>/alpha.dsn] {
    fresh
    set c [prune -pattern {^KEEP_} -design $lRight -commit 1]
    ok "-design $lRight -> the same design, deleted"  {$c == 0 && $::gDeleted eq {SCH1/DROP_A SCH2/DROP_B}}
}
fresh
set c [prune -pattern {^KEEP_} -design $BETA]
ok "a dry run with the wrong -design is refused too"  {[untouched $c]}

# ---------------------------------------------------------------------------
puts "\nTEST E: two designs open -- only the named one, and never the first by default"
fresh
set c [commit]
ok "ALPHA active and named: BETA keeps every page"    {$c == 0 && [pagesOf $::gB] eq $ALL_B && [llength [pagesOf $::gA]] == 4}
fresh
set ::gActive NULL ; set ::gPM $::gB
set c [prune -pattern {^KEEP_} -design $BETA -commit 1]
ok "BETA active in the Project Manager and named: only BETA loses a page" {$c == 0 && $::gDeleted eq {SCHB/DROP_X} && [pagesOf $::gA] eq $ALL_A}
fresh
set ::gActive NULL ; set ::gPM NULL
set c [commit]
ok "no active design -> refused, the first one in the session is not used" {[untouched $c]}
fresh
set ::gActive NULL ; set ::gPM NULL
ok "the read-only listing does not fall back to the first one either" {[run ::pgf::collect -pattern {^KEEP_}] == 1}
fresh
# the active design changes after the first lookup: everything, the re-scan
# included, must stay on the design that was checked
set ::gInj(activeSwitch) $::gB
set c [commit]
ok "the active design is looked up once, and the re-scan uses the same design" {$c == 0 && [calls GetActiveDesign] == 1 && [said "*pages now : 4*"]}

# ---------------------------------------------------------------------------
puts "\nTEST F: a name that cannot be read, or is empty, stops the delete"
foreach lHow {raise empty nowrite} {
    foreach {lWhat lKey} [list "a page to keep" page:KEEP_B "a page to drop" page:DROP_B \
                               "a schematic" sch:SCH2 "the design" design:$ALPHA] {
        fresh
        set ::gInj(name,$lKey) $lHow
        set c [commit]
        ok "$lWhat: GetName '$lHow' -> error, untouched" {[untouched $c]}
        ok "...every iterator and DboState deleted exactly once" {[clean]}
    }
}

# ---------------------------------------------------------------------------
puts "\nTEST G: pagestats is complete or it is an error"
set STATS {{DROP_A 1 2} {DROP_B 2 2} {KEEP_A 3 5} {KEEP_B 0 4} {KEEP_C 7 1} {KEEP_D 1 1}}
fresh
ok "all levels end with 1022: every page with its counts" {[run ::pgf::pagestats] == 0 && $::gLast eq $STATS}
ok "...each level has its own DboState"               {[ownStates]}
ok "...every iterator and DboState deleted exactly once" {[clean]}
foreach lLevel {parts wires} {
    foreach lHow {raise null} {
        fresh
        set ::gInj(noiter,$lLevel:KEEP_C) $lHow
        ok "$lLevel iterator cannot be created ($lHow) -> error, not a count of 0" {[run ::pgf::pagestats] == 1 && [said "*KEEP_C*"]}
        ok "...what was created is deleted exactly once" {[clean]}
    }
    foreach lHow {fail nocodefail okraise} {
        fresh
        set ::gInj(stop,$lLevel:KEEP_A) [list 2 $lHow]
        ok "$lLevel walk stops as '$lHow' -> error, not a short count" {[run ::pgf::pagestats] == 1 && [said "*KEEP_A*Next*"]}
        ok "...every iterator and DboState deleted exactly once" {[clean]}
    }
}
fresh
set ::gInj(stop,pages:SCH2) {1 fail}
ok "a failed page walk -> error"                      {[run ::pgf::pagestats] == 1 && [said "*NextPage*"]}
foreach lGuard {2 9 20 40} {
    fresh
    ok "limit $lGuard reached -> error, no partial list" {[run ::pgf::pagestats $lGuard] == 1 && [said "*GUARD*$lGuard*"]}
}
fresh
ok "a limit that is large enough changes nothing"     {[run ::pgf::pagestats 200] == 0 && $::gLast eq $STATS}

# ---------------------------------------------------------------------------
puts "\nTEST H: the view check has to answer 0"
foreach {lWhat lV} {"raises" raise "answers 1" 1 "answers nothing" {} "answers something else" maybe} {
    fresh
    set ::gInj(view) $lV
    set c [commit]
    ok "IsSchematicViewActive $lWhat -> refused, untouched" {[untouched $c] && [said "*IsSchematicViewActive*"]}
}
fresh
set ::gInj(view) raise
ok "a dry run does not need it"                       {[prune -pattern {^KEEP_}] == 0 && [calls DeletePage] == 0}

# ---------------------------------------------------------------------------
puts "\nTEST I: DeletePage results and MarkModified"
fresh
set c [commit]
ok "only schematics that lost a page are marked (not SCH3)" {$::gMarked eq {SCH1 SCH2}}
fresh
set c [commit -limit 1]
ok "-limit 1: one page deleted, only its schematic marked" {$c == 0 && $::gDeleted eq {SCH1/DROP_A} && $::gMarked eq {SCH1}}
ok "...the re-scan accepts the candidate that was left alone" {[said "*deleted   : 1 *failed: 0*pages now : 5*"]}
fresh
set c [commit -mark 0]
ok "-mark 0: nothing marked"                          {$c == 0 && [llength $::gMarked] == 0 && [llength $::gDeleted] == 2}
fresh
set ::gInj(delete,DROP_B) bad
set c [commit]
ok "DeletePage says OK=0 -> failed 1, its schematic is not marked" {$c == 0 && [said "*FAILED*DROP_B*deleted   : 1 *failed: 1*"] && $::gMarked eq {SCH1}}
fresh
set ::gInj(delete,DROP_A) bad
set c [commit]
ok "...and the page after it is still deleted"        {$c == 0 && $::gDeleted eq {SCH1/DROP_A SCH2/DROP_B} && $::gMarked eq {SCH2}}
# The call raised, or its result cannot be read: the page may be gone or not.
foreach {lHow lFate} {raise "\u4ecd\u5728" mute "\u4ecd\u5728" unread "\u5df2\u6d88\u5931" null "\u5df2\u6d88\u5931" \
                      lateraise "\u5df2\u6d88\u5931" unreadstay "\u4ecd\u5728"} {
    set lIs [expr {$lFate eq "\u4ecd\u5728" ? "still there" : "gone"}]
    fresh
    set ::gInj(delete,DROP_B) $lHow
    set c [commit]
    ok "DeletePage '$lHow' -> result unknown: an error naming the page, not a normal report" \
        {$c == 1 && [said "*UNKNOWN*DROP_B*deleted   : 1 *failed: 0*unknown   : 1*"]}
    ok "...that says the page is $lIs, and not to save"  {[said "*\u4e0d\u8981\u5b58\u6a94*SCH2 / DROP_B*$lFate*"]}
    ok "...and its schematic is marked too"            {$::gMarked eq {SCH1 SCH2}}
    ok "...every iterator and DboState deleted exactly once" {[clean]}
    fresh
    set ::gInj(delete,DROP_A) $lHow
    set c [commit]
    ok "DeletePage '$lHow' on the first page -> the next page is not deleted" \
        {$c == 1 && $::gDeleted eq {SCH1/DROP_A} && $::gMarked eq {SCH1} && [said "*SCH1 / DROP_A*$lFate*"]}
}
fresh
set ::gInj(delete,DROP_A) unreadbreak
set c [commit]
ok "result unknown and the re-scan fails too -> both are in the error, and nobody claims to know" \
    {$c == 1 && [said "*NextPage*1043*SCH1 / DROP_A*\u67e5\u4e0d\u51fa\u4f86*"] && $::gMarked eq {SCH1}}

# ---------------------------------------------------------------------------
puts "\nTEST J: the re-scan checks the names of the pages that must still be there"
foreach {lWhat lHow} {"a kept page came back under another name" rename "a kept page is gone" lose} {
    fresh
    set ::gInj(delete,DROP_A) $lHow
    set c [commit]
    ok "$lWhat -> error naming it"                    {$c == 1 && [said "*KEEP_A*"]}
    ok "...the error still carries the delete report"   {[said "*deleted   : 2 *failed: 0*"]}
}
fresh
set ::gInj(delete,DROP_A) breakwalk
set c [commit]
ok "the re-scan itself fails -> error, not 'pages now : ?'" {$c == 1 && [said "*NextPage*1043*"] && [said "*deleted   : 2 *"]}
ok "...every iterator and DboState deleted exactly once" {[clean]}
fresh
set ::gInj(delete,DROP_A) lose
set c [commit]
ok "the error says what closing without saving goes back to: the last save" \
    {$c == 1 && [said "*\u4e0d\u8981\u5b58\u6a94*\u4e0a\u6b21\u5b58\u6a94\u7684\u5167\u5bb9*"]}
fresh
set c [commit]
ok "...and so does the NOTE of a normal run"          {$c == 0 && [said "*NOTE*\u4e0a\u6b21\u5b58\u6a94\u7684\u5167\u5bb9*"]}

# ---------------------------------------------------------------------------
puts "\nTEST K: no match, the scan limit and an empty pattern are refused; a truncated listing says so"
fresh
set c [prune -pattern {^NOPE_} -design $ALPHA -commit 1]
ok "a pattern that matches no page -> refused, untouched" {[untouched $c]}
fresh
set c [commit -guard 4]
ok "scan limit reached -> refused, untouched"         {[untouched $c] && [said "*GUARD*"]}
fresh
set c [prune -pattern {} -design $ALPHA -commit 1]
ok "empty pattern -> refused, untouched"              {[untouched $c]}
fresh
ok "a truncated listing still says so"                {[run ::pgf::collect -pattern {^KEEP_} -guard 4] == 0 && [string match "*WARNING*GUARD*" [::pgf::report]]}

# ---------------------------------------------------------------------------
puts "\nTEST L: a view that does not convert to a schematic"
foreach {lWhat lV} {NULL NULL "an empty string" {}} {
    fresh
    set ::gInj(noconv,SCH2) $lV
    set c [commit]
    ok "schematics-only list, DboViewToDboSchematic answers $lWhat: commit -> error naming it, untouched" \
        {[untouched $c] && [calls DeletePage] == 0 && [said "*DboViewToDboSchematic*"]}
    ok "...every iterator and DboState deleted exactly once" {[clean]}
    fresh
    set ::gInj(noconv,SCH2) $lV
    ok "schematics-only list, DboViewToDboSchematic answers $lWhat: pagestats -> error, not a short list" \
        {[run ::pgf::pagestats] == 1 && [said "*DboViewToDboSchematic*"]}
    ok "...every iterator and DboState deleted exactly once" {[clean]}
}
set lSaved $::IterDefs_SCHEMATICS
unset ::IterDefs_SCHEMATICS
fresh
set c [commit]
ok "no IterDefs_SCHEMATICS: a view that is no schematic is skipped, commit works" {$c == 0 && $::gDeleted eq {SCH1/DROP_A SCH2/DROP_B}}
fresh
ok "no IterDefs_SCHEMATICS: pagestats skips it too, every page counted" {[run ::pgf::pagestats] == 0 && $::gLast eq $STATS}
ok "...every iterator and DboState deleted exactly once" {[clean]}
set ::IterDefs_SCHEMATICS $lSaved

# ---------------------------------------------------------------------------
puts "\nTEST M: an option with a bad or missing value is refused before anything is read"
# Unchecked, a -limit that is not a positive number compares as "no limit", and
# every page that does not match would be deleted.
foreach {lOpt lBadValues} {
    -limit  {abc 1x -1 0 1.5 {}}
    -guard  {abc -5 0 {}}
    -mark   {invalid 2 yes {}}
    -commit {abc 2 yes {}}
} {
    foreach lV $lBadValues {
        fresh
        set lArgs [list -pattern {^KEEP_} -design $ALPHA -commit 1]
        set c [prune {*}[dict merge $lArgs [list $lOpt $lV]]]
        ok "$lOpt '$lV' -> refused, names the option, nothing read or deleted" \
            {[untouched $c] && [said "*$lOpt*"] && [llength $::gCalls] == 0}
    }
}
foreach lOpt {-limit -guard -mark} {
    fresh
    set c [prune -pattern {^KEEP_} -design $ALPHA -commit 1 $lOpt]
    ok "$lOpt without a value -> refused, nothing read or deleted" \
        {[untouched $c] && [said "*$lOpt*"] && [llength $::gCalls] == 0}
}
fresh
ok "a dry run checks them too"                        {[prune -pattern {^KEEP_} -limit 0] == 1 && [llength $::gCalls] == 0}
fresh
ok "a dry run with -limit 1 lists one page"           {[prune -pattern {^KEEP_} -limit 1] == 0 && [said "*would delete*DROP_A*"] && ![said "*would delete*DROP_B*"]}
foreach lV {abc -5 0 {}} {
    fresh
    ok "collect -guard '$lV' -> refused, nothing read" {[run ::pgf::collect -pattern {^KEEP_} -guard $lV] == 1 && [said "*-guard*"] && [llength $::gCalls] == 0}
}
fresh
ok "collect -guard without a value -> refused, nothing read" {[run ::pgf::collect -pattern {^KEEP_} -guard] == 1 && [llength $::gCalls] == 0}
fresh
ok "commit with -limit 1 -guard 200 -mark 1 works as before" \
    {[commit -limit 1 -guard 200 -mark 1] == 0 && $::gDeleted eq {SCH1/DROP_A} && $::gMarked eq {SCH1}}

# ---------------------------------------------------------------------------
puts "\nTEST N: the segments of the pagedelete cookbook topic, sent as written"
# Only the two placeholders are replaced. A mistake in between must stop with an
# error: segment 2 deletes for one pattern on one design, the ones previewed last.
set lF [open [file join [file dirname [info script]] .. modules cookbook pagedelete.md]]
fconfigure $lF -encoding utf-8
set lDoc [read $lF]
close $lF
regexp {\n````tcl\n(.*?)\n````} $lDoc -> lCode
set lCode [string map [list <repo>/tools/page_filter.tcl [file normalize $PGF] {<work>\MY_DESIGN.DSN} $ALPHA] $lCode]
set lAt {}
foreach l [regexp -all -inline -indices -line {^# ---- } $lCode] { lappend lAt [lindex $l 0] }
ok "the topic has four segments" {[llength $lAt] == 4}
for {set i 0} {$i < 3} {incr i} {
    set SEG([expr {$i + 1}]) [string range $lCode [lindex $lAt $i] [expr {[lindex $lAt $i+1] - 1}]]
}
# segment pN, with the pairs of pMap replaced first; 0 = it returned, 1 = an error
proc seg {pN {pMap {}}} {
    set lNew [string map $pMap $::SEG($pN)]
    if {$pMap ne "" && $lNew eq $::SEG($pN)} { error "nothing to replace in segment $pN" }
    return [expr {[catch {uplevel #0 $lNew} ::gLast] == 1}]
}
proc afresh {} { fresh ; foreach v [info globals pd_*] { unset ::$v } }
set lOther [list "{^KEEP_}" "{^DROP_}"]
set lKept {SCH1/KEEP_A SCH1/KEEP_B SCH2/KEEP_C SCH3/KEEP_D}
afresh
ok "1, 2, 3: only the two pages that do not match go" {[seg 1] == 0 && [untouched 1] && [seg 2] == 0 && [pagesOf $::gA] eq $::lKept}
ok "...and the check finds nothing changed or missing" {[seg 3] == 0 && [said "changed: \nmissing: \n*"]}
afresh
ok "a trial with -limit 1, then all of segment 2, then 3" \
    {[seg 1] == 0 && [seg 2 {{-commit 1]} {-commit 1 -limit 1]}}] == 0 && [llength $::gDeleted] == 1 && [seg 2] == 0 && [seg 3] == 0 && [pagesOf $::gA] eq $::lKept}
afresh ; seg 1 ; seg 1 $lOther
ok "another pattern previewed in between: segment 2 stops, nothing deleted" {[untouched [seg 2]] && [said "*nothing deleted*"]}
afresh
ok "segment 1 never sent: segment 2 stops, nothing deleted" {[untouched [seg 2]] && [said "*run segment 1 first*"]}
afresh ; seg 1
ok "only segment 2 changed: it stops, nothing deleted" {[untouched [seg 2 $lOther]] && [said "*nothing deleted*"]}
afresh ; set ::gActive $::gB ; set ::gPM $::gB ; seg 1 ; set ::gActive $::gA ; set ::gPM $::gA
ok "the preview was of another design: segment 2 stops, nothing deleted" {[untouched [seg 2]] && [said "*nothing deleted*"]}
afresh ; seg 1 ; set ::gInj(stop,pages:SCH1) {1 fail} ; seg 1 ; unset ::gInj(stop,pages:SCH1)
ok "the last preview failed: segment 2 stops, nothing deleted" {[untouched [seg 2]] && [said "*run segment 1 first*"]}
afresh ; seg 1
ok "segment 3 without segment 2 stops, says do not save" {[seg 3] == 1 && [said "*do not save*"]}
afresh ; seg 1 ; set ::gInj(delete,DROP_A) unread ; seg 2
ok "segment 3 after a segment 2 that failed stops, says do not save" {[seg 3] == 1 && [said "*do not save*"]}
afresh ; seg 1 ; seg 2 {{-commit 1]} {-commit 1 -limit 1]}} ; set ::gInj(delete,DROP_B) unread ; seg 2
ok "segment 3 after a trial that worked and a segment 2 that then failed stops" {[llength $::gDeleted] == 2 && [seg 3] == 1 && [said "*do not save*"]}
afresh ; seg 1 ; seg 2 ; seg 1
ok "segment 3 after segment 1 was sent again stops: nothing left to compare with" {[pagesOf $::gA] eq $::lKept && [seg 3] == 1 && [said "*do not save*"]}
afresh ; seg 1 ; seg 2 ; set ::gActive $::gB ; set ::gPM $::gB
ok "segment 3 with another design active stops, names it" {[seg 3] == 1 && [said "*BETA.DSN*do not save*"]}
set ::gActive $::gA ; set ::gPM $::gA
ok "...and passes when the design is active again"    {[seg 3] == 0 && [said "changed: \nmissing: \n*"]}

ok "SaveDesign was never called in this whole run"    {$::gSaves == 0}

puts ""
puts "PASS=$gPass FAIL=$gFail"
exit [expr {$gFail ? 1 : 0}]
