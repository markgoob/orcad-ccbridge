# lib_test.tcl - exercise capbridge_lib.tcl on a stubbed Capture database.
#
# Runs under Cadence's own tclsh (C:\Cadence\SPB_17.2\tools\bin\tclsh.exe,
# Tcl 8.6.0 -- the same Tcl major/minor the live Capture reports), so this
# validates syntax, control flow, the iteration caps, the cleanup discipline
# and the output framing.
#
# IT DOES NOT VALIDATE Dbo* SEMANTICS.  Every stub below was written from
# Cadence's Capture Tcl application documentation, so a wrong belief about the
# real API is faithfully reproduced by the stub and passes here.  Where a stub
# encodes a documented contract the comment says so, but a citation is not a
# measurement: nothing in this file has ever touched orDb_Dll_Tcl64.dll.
# Semantics still need a live Capture session.
#
#   tclsh mock/lib_test.tcl
#
# CAPBRIDGE_LIB in the environment overrides which library file is loaded.
# That exists so this suite can be pointed at the pre-fix library and shown to
# FAIL -- a test that has never failed has not been shown to test anything.
#
# The cases that matter most are the ones that reproduce failures that actually
# happened or were proved by the verifiers:
#   TEST 0  the concatenated script mcp_server.py really sends (top-level return)
#   TEST 7  a view iterator that never returns NULL  -- the OUTER-loop runaway
#   TEST 8  an iterator that raises mid-loop         -- the error-path leak
#   TEST 9  GetTypeString's CString OUT-parameter contract
#   TEST 15 a field value that fabricates rows and forges the #status header
#   TEST 16 a Dbo* failure reported as `#status ok` (whole-view vs per-object)
#   TEST 17 a WRONG DESTRUCTOR NAME -- the one thing offline tests can say
#           about the typed destructors, which the stubs structurally cannot
#           verify because they define the names they call
#   TEST 19 the ports view check: origin vs hot spot, and attachment decided by
#           GetWire/GetNet rather than by a net name that lies
#   TEST 20 occurrence vs instance refdes, made visible instead of silent
#   TEST 21 an iterator that FAILED vs one that was EMPTY vs one that was
#           TRUNCATED -- three states that must never collapse into two

set gPass 0
set gFail 0

proc ok {pWhat pCond} {
    global gPass gFail
    # evaluate the condition in the CALLER's scope so tests can be written as
    # brace-quoted expressions referring to their own locals
    if {[uplevel 1 [list expr $pCond]]} {
        incr gPass ; puts "  \[PASS\] $pWhat"
    } else {
        incr gFail ; puts "  \[FAIL\] $pWhat"
    }
}

# A PRE-CONDITION THAT IS ALREADY ASSERTED ELSEWHERE.
#
# This suite is deliberately run against older libraries (CAPBRIDGE_LIB=...),
# and against a library that predates what=ports, EVERY block that calls
# ::ccbx::ports fails at its first line with `invalid command name`. Each such
# failure names something the block never actually got to test -- a rejected
# iterator mode, a page with no net symbols -- while the real finding, that the
# view does not exist, is already owned by "a ports view exists at all".
# Reporting one defect as several is the same accounting error the six "failed
# FIRST advance" assertions were corrected for; this applies that correction to
# the remaining sites.
#
# It does NOT weaken anything: when the view exists, every assertion runs
# exactly as before. When it does not, the reason is printed rather than
# silently swallowed, because an assertion that quietly disappears is worse
# than one that fails loudly.
proc haveView {pProc pWhat} {
    if {[llength [info procs $pProc]]} { return 1 }
    puts "  \[n/a \] $pWhat"
    puts "        -> $pProc does not exist in this library; already reported by\
                  \"a ports view exists at all\", not counted again here"
    return 0
}

# ---------------------------------------------------------------------------
# stub object system: an object is a proc that dispatches on its method name
# ---------------------------------------------------------------------------
set ::gObjSeq 0
proc mkobj {pKind pData} {
    global gObjSeq
    set lName "::obj[incr gObjSeq]"
    set ::gData($lName) $pData
    set ::gKind($lName) $pKind
    proc $lName {args} "return \[dispatch $lName {*}\$args\]"
    return $lName
}

# ::gLive tracks every allocation the LIBRARY is responsible for freeing -- the
# explicit DboState objects, the iterators and the private session.  Anything
# still in here after a call is a leak of the kind that has no GC in Capture.
# Transient DboStates returned BY a getter are not tracked: the library never
# owns those.
array set ::gLive {}
set ::gDoubleFree 0

proc dispatch {pSelf pMethod args} {
    upvar #0 gData($pSelf) d
    switch -- $pMethod {
        -delete   { unset -nocomplain ::gLive($pSelf) ; return "" }
        GetName            -
        GetRootName        -
        GetPathName        -
        GetReferenceDesignator -
        GetDesignator      -
        GetPartValue       -
        GetPCBFootprint    -
        GetSourceLibName   -
        GetSourcePartName  -
        GetSourceSymbolName -
        GetPinName         -
        GetPinNumber       -
        GetNetName         {
            # CString OUT-parameter contract: write into the buffer, return a
            # state, as the app note's examples use it (sMakeCString, then a
            # GetName into that buffer, then sGetConstCharPtr).
            set lKey [string tolower $pMethod]
            set lVal ""
            if {[dict exists $d $lKey]} { set lVal [dict get $d $lKey] }
            set ::gCStr([lindex $args 0]) $lVal
            return [mkstate 1]
        }
        GetTypeString {
            # Per the app note, GetTypeString(strType) returns a DboState and
            # strType is `CString &` -- an OUT parameter, NOT a return value.
            # A zero-argument call is an arity error, and that is exactly what
            # the library used to do; the arity check here is what makes the
            # old behaviour visible instead of silently falling back.
            if {[llength $args] != 1} {
                error "stub: GetTypeString takes 1 arg (CString & strType), got [llength $args]"
            }
            set ::gCStr([lindex $args 0]) [dict get $d typestring]
            return [mkstate 1]
        }
        GetPinType {
            # Returns its value DIRECTLY (not a CString OUT parameter) and takes
            # the DboState.  It was missing from this stub entirely until TEST 24
            # asked the pins view for a clean `ok`: no earlier test asserted the
            # STATUS, so every pins run here had been quietly degrading and
            # nothing said so.
            if {[dict exists $d pintype]} { return [dict get $d pintype] }
            return 0
        }
        GetLocation      { return [mkpoint [dict get $d x] [dict get $d y]] }
        GetStartPoint    { return [mkpoint [dict get $d x1] [dict get $d y1]] }
        GetEndPoint      { return [mkpoint [dict get $d x2] [dict get $d y2]] }
        # ORIGIN vs HOT SPOT.  A net symbol carries hotx/hoty SEPARATELY from
        # x/y so the stub can express the thing that made the port bug
        # invisible: the two points are different, and a fixture where they
        # were forced equal could not fail a test that confuses them.
        GetHotSpot - GetOffsetHotSpot {
            if {[dict exists $d hotx]} {
                return [mkpoint [dict get $d hotx] [dict get $d hoty]]
            }
            return [mkpoint [dict get $d x] [dict get $d y]]
        }
        # Attachment.  A value of FAILNULL means NULL *with the state set
        # not-OK*: the getter did not answer, which must never be rendered as
        # a floating port.
        #
        # NOTE FOR ANYONE EDITING THESE COMMENTS: switch parses this body as a
        # Tcl LIST, so a double-quoted phrase followed by a comma inside a
        # comment is a parse error, not a comment.  Keep quotes out of here.
        GetWire - GetNet {
            set lKey [string tolower $pMethod]
            set lV "NULL"
            if {[dict exists $d $lKey]} { set lV [dict get $d $lKey] }
            if {$lV eq "FAILNULL"} {
                stubStateOk [lindex $args 0] 0
                return "NULL"
            }
            # RAISENOW is the SWIG-arity shape: the call blows up in Tcl and
            # never returns, so it sets neither an outcome nor the library's
            # mIterErr global.  This is the failure that cost this project a
            # day.  The message is deliberately unique so a test can prove the
            # degrade note quotes THIS object and not a previous one.
            if {$lV eq "RAISENOW"} {
                error "stub: $pMethod arity -- SWIGBOOM[dict get $d getname]"
            }
            stubStateOk [lindex $args 0] 1
            return [expr {$lV eq "" ? "NULL" : $lV}]
        }
        # DboInstOccMapper::GetOccurrencesCount takes NO arguments (checked in
        # api_index.json).  Defaults to 1: a part placed once has exactly one
        # occurrence, which is the uninteresting case.
        GetOccurrencesCount {
            if {[llength $args]} {
                error "stub: GetOccurrencesCount takes NO arguments, got [llength $args]"
            }
            if {[dict exists $d occcount]} { return [dict get $d occcount] }
            return 1
        }
        GetRootSchematic {
            # DboDesign::GetRootSchematic(DboState &) -> DboSchematic *.
            # Nothing in capbridge_lib.tcl calls it; it is here for the
            # capbridge_caparray.tcl block at the end of this file, whose
            # ::ccbp::designinfo reaches its page iterator through it.
            stubStateOk [lindex $args 0] 1
            if {![dict exists $d getrootschematic]} { return "NULL" }
            return [dict get $d getrootschematic]
        }
        GetRotation      { return [dict get $d rot] }
        GetPageCount     { return [dict get $d pagecount] }
        GetObjectType    { return [dict get $d objtype] }
        GetActiveDesign  { return $::gActiveDesign }
        IsRootOccurrenceExisting { return [dict get $d hasroot] }
        GetRootOccurrence        { return [dict get $d rootocc] }
        IsPrimitive      { return [dict get $d primitive] }
        HasChildren      { return [dict get $d haschildren] }
        GetLib           { return $::gPrivLib }
        RemoveLib        { incr ::gRemoveLib ; return "" }
        NextDesign - NextLib - NextView - NextPage - NextPartInst -
        NextWire - NextPin - NextAlias - NextFlatNet - NextPackage -
        NextPart - NextOccurrence - NextPort - NextGlobal -
        NextOffPageConnector {
            # The DboState the library passed is now FORWARDED, so the stub can
            # report a failed advance the way the real API does.  Dropping it
            # here is what made the failed-advance case untestable.
            return [iternext $pSelf [lindex $args 0]]
        }
        NewDesignsIter - NewLibsIter - NewViewsIter - NewPagesIter -
        NewPartInstsIter - NewWiresIter - NewPinsIter - NewAliasesIter -
        NewFlatNetsIter - NewPackagesIter - NewPartsIter - NewChildrenIter -
        NewPortsIter - NewGlobalsIter - NewOffPageConnectorsIter {
            # api_index.json: NewPortsIter and NewOffPageConnectorsIter have a
            # (status, mode) overload; NewGlobalsIter has ONLY (status).  The
            # arity check makes the library's asymmetric call visible instead of
            # letting a mode silently reach a method that has no such overload.
            if {$pMethod eq "NewGlobalsIter" && [llength $args] != 1} {
                error "stub: NewGlobalsIter takes 1 arg (DboState &), got\
                       [llength $args] -- it has NO mode overload in this build"
            }
            # Knob for the mode-fallback case.  Nothing offline can confirm
            # that IterDefs_ALL is a value these methods accept, so the library
            # has to survive the guess being wrong; this makes the two-argument
            # form fail on demand so that path is exercised rather than assumed.
            if {$::gRejectIterMode && $pMethod eq "NewPortsIter"
                && [llength $args] == 2} {
                error "stub: this build rejects that IterModeT value"
            }
            set lKey [string tolower $pMethod]
            if {![dict exists $d $lKey]} { return [mkiter {}] }
            set lV [dict get $d $lKey]
            # THROW makes the iterator CREATION fail.  That is a different
            # event from an iterator that yields nothing, and the whole point
            # of TEST 16 is that the library must not report them the same
            # way: a design whose net iterator will not open is not a design
            # with no nets.
            if {$lV eq "THROW"} {
                error "STUB THROW: $pMethod is unavailable on $pSelf"
            }
            return [mkiter $lV]
        }
        default { error "stub: unhandled method $pMethod on $pSelf" }
    }
}

# A DboState is MUTABLE here, and that is the point of the failed-advance tests.
# The old stub baked OK into the generated proc body, so a state could never
# change -- which made it structurally impossible to express the case that
# actually happened: an iterator advance that returns NULL while the state it
# was handed says the call did NOT succeed.  ::gStateOk holds the flag so
# iternext can flip it.
# DboState::Code is modelled because ::ccbx::next's END-OF-ITERATION test is
# built on it, and a stub that answered "" for Code could not tell the fix from
# its absence.  Measured live 2026-08-03 on Capture 17.2 and reproduced here:
#     fresh / after a successful advance ... OK=1  Code=0
#     a container advance at NORMAL EXHAUSTION  OK=0  Code=1022
#     sGetNetName on an unconnected pin ....... OK=0  Code=1043
# 1022 and 1043 share Severity 2, so the CODE is the only discriminator -- that
# is why the stub carries a code per state and not merely an ok flag.
set ::gCodeMsg(0)    ""
set ::gCodeMsg(1022) "ERROR(ORDBDLL-1022): At normal end of iteration"
set ::gCodeMsg(1043) "ERROR(ORDBDLL-1043): This object is not connected to any Net"

# gNoCode drops the Code accessor entirely, so ::ccbx::next's message-text
# fallback can be exercised.  A build without Code is not hypothetical: Code is
# in THIS build's binaries, and nothing promises it is in every one.
set ::gNoCode 0
array set ::gStateFreed {}
set ::gStateUAF 0

proc mkstate {pOk} {
    set lName [mkobj state [dict create ok $pOk]]
    set ::gStateOk($lName) $pOk
    set ::gStateCode($lName) [expr {$pOk ? 0 : 9999}]
    proc $lName {args} [format {
        if {[info exists ::gStateFreed(%s)] && [lindex $args 0] ne "-delete"} {
            incr ::gStateUAF
        }
        switch -- [lindex $args 0] {
            OK       { return $::gStateOk(%s) }
            Failed   { return [expr {$::gStateOk(%s) ? 0 : 1}] }
            Code     {
                if {$::gNoCode} { error "stub: this build has no Code accessor" }
                return $::gStateCode(%s)
            }
            Severity { return [expr {$::gStateOk(%s) ? 0 : 2}] }
            Message  {
                set lC $::gStateCode(%s)
                if {[info exists ::gCodeMsg($lC)]} {
                    set lM $::gCodeMsg($lC)
                } else {
                    set lM "stub: the call did not succeed"
                }
                set ::gCStr([lindex $args 1]) \
                    [expr {$::gStateOk(%s) ? "" : $lM}]
                return ""
            }
            -delete  {
                unset -nocomplain ::gLive(%s)
                incr ::gStateFreed(%s)
                return ""
            }
            default  { return "" }
        }} $lName $lName $lName $lName $lName $lName $lName $lName $lName]
    return $lName
}

# Only a DboState the library allocated ITSELF is tracked as live -- those are
# the ones it has to delete.
proc DboState {} {
    set lS [mkstate 1]
    set ::gLive($lS) state
    return $lS
}

proc mkpoint {pX pY} { return [list PT $pX $pY] }
proc DboTclHelper_sGetCPointX {p} { return [lindex $p 1] }
proc DboTclHelper_sGetCPointY {p} { return [lindex $p 2] }

# CString buffers
set ::gCStrSeq 0
proc DboTclHelper_sMakeCString {args} {
    set lB "::cstr[incr ::gCStrSeq]"
    set ::gCStr($lB) [expr {[llength $args] ? [lindex $args 0] : ""}]
    return $lB
}
proc DboTclHelper_sGetConstCharPtr {pB} {
    if {[info exists ::gCStr($pB)]} { return $::gCStr($pB) }
    return ""
}
proc DboTclHelper_sReleaseAllCreatedPtrs {} { incr ::gReleaseCount ; return "" }
proc DboTclHelper_sMakeDboValueType {} { return "::vt" }
proc DboTclHelper_sMakeInt {} { return "::int1" }
proc DboTclHelper_sGetInt {p} { return 1 }
proc DboTclHelper_sCreateSession {} {
    set ::gLive($::gPrivSess) session
    return $::gPrivSess
}
proc DboBaseObject_GetObjectType {o} { return [dict get $::gData($o) objtype] }

# iterators
#   normal   {objA objB ...}   -> yields each, then NULL, state left OK
#   INF      {INF obj}         -> NEVER returns NULL (see watchdog below)
#   RAISE    {RAISE n obj}     -> yields obj n times, then raises
#   FAILNULL {FAILNULL n obj}  -> yields obj n times, then returns NULL while
#                                 setting the DboState NOT OK.  THE FAILED-
#                                 ADVANCE CASE, and the one the old stub could not
#                                 express: indistinguishable from exhaustion
#                                 unless the library reads the status it passed.
#                                 {FAILNULL 0 {}} is the shape observed live --
#                                 the FIRST advance fails, so the view is empty
#                                 for a reason that is not "nothing is there".
set ::gIterSeq 0
set ::gIterMade 0
proc mkiter {pItems} {
    set lName "::iter[incr ::gIterSeq]"
    set ::gIterItems($lName) $pItems
    set ::gIterPos($lName) 0
    set ::gLive($lName) iter
    incr ::gIterMade
    proc $lName {args} "return \[dispatch $lName {*}\$args\]"
    return $lName
}

# gInfLimit is a TEST ARTEFACT, not API behaviour.  A real iterator whose
# termination test never matches just keeps returning objects until the process
# dies -- that is what pinned Capture's main thread on 2026-07-31.  Raising
# here instead turns "the suite hangs forever" into "the suite fails and says
# which loop was uncapped", which is the only way this case is runnable.
set ::gInfCalls 0
set ::gInfLimit 20000
# pStatus is the DboState the LIBRARY handed to the advance.  Modelling it is
# the whole extension: a Dbo* call writes ITS OWN outcome into the state it is
# given, so a successful advance -- including running out of items, which is a
# success -- leaves it OK, and only a FAILNULL terminal sets it not-OK.  That
# assumption is stated in ::ccbx::next's header too, and neither half has been
# checked against a live Capture.
proc iternext {pIt {pStatus ""}} {
    set lItems $::gIterItems($pIt)
    switch -- [lindex $lItems 0] {
        INF {
            if {[incr ::gInfCalls] > $::gInfLimit} {
                error "TEST WATCHDOG: a non-terminating iterator was advanced\
                       $::gInfCalls times -- the loop driving it is NOT capped"
            }
            stubStateOk $pStatus 1
            return [lindex $lItems 1]
        }
        RAISE {
            set lPos $::gIterPos($pIt)
            if {$lPos >= [lindex $lItems 1]} {
                error "STUB RAISE: iterator failed mid-loop"
            }
            set ::gIterPos($pIt) [expr {$lPos + 1}]
            stubStateOk $pStatus 1
            return [lindex $lItems 2]
        }
        FAILNULL {
            set lPos $::gIterPos($pIt)
            if {$lPos >= [lindex $lItems 1]} {
                # NULL *and* a state that says the call failed.  A library that
                # only tests for NULL cannot tell this from the line below.
                # Code defaults to 9999 -- a GENUINE failure, deliberately not
                # 1022, so the end-of-iteration fix cannot swallow this case.
                stubStateOk $pStatus 0
                return "NULL"
            }
            set ::gIterPos($pIt) [expr {$lPos + 1}]
            stubStateOk $pStatus 1
            return [lindex $lItems 2]
        }
        ENDIT {
            # THIS BUILD's normal exhaustion, measured live 2026-08-03: the
            # advance that ends the walk returns NULL and writes a FAILED state
            # carrying Code 1022 "At normal end of iteration".  Indistinguishable
            # from FAILNULL by OK alone -- which is exactly why the library must
            # read the code, and why both terminals exist here.
            set lPos $::gIterPos($pIt)
            if {$lPos >= [lindex $lItems 1]} {
                stubStateOk $pStatus 0 1022
                return "NULL"
            }
            set ::gIterPos($pIt) [expr {$lPos + 1}]
            stubStateOk $pStatus 1
            return [lindex $lItems 2]
        }
        NOWRITE {
            # NextPin, as measured live: it writes OK=1 on a successful advance
            # and writes NOTHING AT ALL at exhaustion.  So whatever last touched
            # the state is what ::ccbx::next reads -- which is how an unconnected
            # pin's sGetNetName came to be reported as a failed NextPin.
            # Usage: NOWRITE item item ...
            set lPos $::gIterPos($pIt)
            if {$lPos >= [expr {[llength $lItems] - 1}]} { return "NULL" }
            set ::gIterPos($pIt) [expr {$lPos + 1}]
            stubStateOk $pStatus 1
            return [lindex $lItems [expr {1 + $lPos}]]
        }
    }
    set lPos $::gIterPos($pIt)
    stubStateOk $pStatus 1
    if {$lPos >= [llength $lItems]} { return "NULL" }
    set ::gIterPos($pIt) [expr {$lPos + 1}]
    return [lindex $lItems $lPos]
}


# STICKY MODE reproduces the one thing ::ccbx::next's assumption 1 says must
# not happen: a DboState that KEEPS a not-OK value instead of being rewritten
# by the next call. The library shares one state across a whole view, so under
# a sticky API the first failure anywhere poisons every later question.
# Whether the real API is sticky is UNMEASURED -- this switch exists so the
# consequence can be seen offline rather than discovered on a live design.
set ::gStickyState 0
proc stubStateOk {pStatus pOk {pCode ""}} {
    # This writes ::gStateOk directly instead of going through the state's own
    # proc, so the use-after-free check in that proc would never see a write.
    # Record it here too -- otherwise TEST 25's UAF assertion is unfalsifiable,
    # which is worse than not having it.
    if {$pStatus ne "" && [info exists ::gStateFreed($pStatus)]} {
        incr ::gStateUAF
    }
    if {$pStatus ne "" && [info exists ::gStateOk($pStatus)]} {
        if {$::gStickyState && $::gStateOk($pStatus) == 0} { return }
        set ::gStateOk($pStatus) $pOk
        if {$pCode eq ""} { set pCode [expr {$pOk ? 0 : 9999}] }
        set ::gStateCode($pStatus) $pCode
    }
}

# destructors: count them, and notice a free of something not currently live
# (a double delete of a C++ object is a crash in Capture, not a Tcl error, so
# the deferred-cleanup machinery must never be able to cause one)
array set ::gDtor {}
foreach d {delete_DboSessionDesignsIter delete_DboSessionLibsIter
           delete_DboLibViewsIter delete_DboSchematicPagesIter
           delete_DboPagePartInstsIter delete_DboPageWiresIter
           delete_DboPartInstPinsIter delete_DboWireAliasesIter
           delete_DboDesignFlatNetsIter delete_DboEffectivePropsIter
           delete_DboOccurrenceChildrenIter delete_DboLibPackagesIter
           delete_DboLibPartsIter delete_DboSession
           delete_DboPagePortsIter delete_DboPageGlobalsIter
           delete_DboPageOffPageConnectorsIter} {
    proc $d {pObj} [format {
        incr ::gDtor(%s)
        if {![info exists ::gLive($pObj)]} { incr ::gDoubleFree }
        unset -nocomplain ::gLive($pObj)
        return ""
    } $d]
    set ::gDtor($d) 0
}

# casts
proc DboViewToDboSchematic {o} { return $o }
proc DboPartInstToDboPlacedInst {o} {
    if {$::gKind($o) eq "block"} { return "NULL" }
    return $o
}
proc DboOccurrenceToDboInstOccurrence {o} { return $o }
proc DboPortInst_sGetNetName {pPin pSt} {
    set lB [DboTclHelper_sMakeCString $::gData($pPin)]
    set lNet [dict get $::gData($pPin) net]
    set ::gCStr($lB) $lNet
    # MEASURED live 2026-08-03: on an UNCONNECTED pin this getter writes
    # OK=0 / Code 1043 into the state it is handed.  Modelling that is the whole
    # point -- a stub that left the state alone could not fail a library that
    # hands its pin ITERATOR the same state, and that defect produced
    # hundreds of wrong notes on a real query before it was found.
    if {$lNet eq ""} {
        stubStateOk $pSt 0 1043
    } else {
        stubStateOk $pSt 1
    }
    return $lB
}
# THE TRAP, reproduced faithfully: this returns the net name the API reports,
# and for a FLOATING port that is the port's OWN NAME.  The fixtures below rely
# on it -- a stub that returned "" for an unattached port would quietly make the
# bug untestable, because the wrong answer would look wrong.
proc DboNetSymbolInstance_sGetNetName {pObj pSt} {
    set lB [DboTclHelper_sMakeCString]
    set ::gCStr($lB) [dict get $::gData($pObj) netname]
    return $lB
}
proc DboSession {args} { return "" }
proc IsSchematicViewActive {} { return $::gViewActive }
proc GetSelectedObjects {} { return $::gSelection }

set ::IterDefs_SCHEMATICS 1
set ::IterDefs_INSTS 2
set ::DboBaseObject_WIRE_SCALAR 21
set ::DboBaseObject_WIRE_BUS 22
set ::IterDefs_ALL 3
set ::gViewActive 0
set ::gSelection {}
set ::gReleaseCount 0
set ::gRemoveLib 0
set ::gRejectIterMode 0

# ---------------------------------------------------------------------------
# build a small fake design
# ---------------------------------------------------------------------------
set pin1 [mkobj pin [dict create getpinname A getpinnumber 1 net VCC x 10 y 20]]
set pin2 [mkobj pin [dict create getpinname K getpinnumber 2 net GND x 30 y 20]]

set r1 [mkobj part [dict create getname R1 getreferencedesignator R1 getpartvalue 10k \
        getpcbfootprint RES0402 getsourcelibname Discrete getsourcepartname R \
        typestring PART_INST objtype 42 \
        x 100 y 200 rot 0 newpinsiter [list $pin1 $pin2]]]
set r2 [mkobj part [dict create getname R2 getreferencedesignator R2 getpartvalue "4.7k 繁體" \
        getpcbfootprint RES0603 getsourcelibname Discrete getsourcepartname R \
        typestring PART_INST objtype 42 \
        x 300 y 200 rot 1 newpinsiter {}]]
set blk [mkobj block [dict create getreferencedesignator U9 getpartvalue BLOCK \
        getpcbfootprint "" getsourcelibname "" getsourcepartname "" \
        x 0 y 0 rot 0 newpinsiter {}]]

set al1 [mkobj alias [dict create getname NET_A]]
set w1 [mkobj wire [dict create objtype 21 getnetname NET_A \
        x1 100 y1 100 x2 500 y2 100 newaliasesiter [list $al1]]]
set w2 [mkobj wire [dict create objtype 22 getnetname BUS_B \
        x1 500 y1 100 x2 500 y2 400 newaliasesiter {}]]

# --- net symbols ------------------------------------------------------------
# The geometry here is the PORT BUG, in numbers.  Wire w1 runs (100,100)->(500,100).
#
# EVERY SYMBOL HAS A DIFFERENT OFFSET, AND NOT ONE OF THEM IS (+30,+10).
# That is deliberate and it is load-bearing.  (+30,+10) is the offset a live
# CAPSYM PORTRIGHT-R happened to show on one day; it is the single number this
# project has said all along must never be hard-coded.  While every fixture
# carried that same offset, a library that simply assigned `set lDX 30` /
# `set lDY 10` passed the whole suite -- measured against a mutant, the dx/dy
# assertions had ZERO discriminating power.  Offsets that differ per symbol,
# asserted on more than one symbol, are what force the library to SUBTRACT the
# two points it read instead of recalling a constant.
#
#   pOK    origin (55,75)   -> hot spot (100,100)  offset (+45,+25)
#          hot spot is ON the wire end, GetWire set
#   pBad   origin (100,100) -> hot spot (112,92)   offset (+12,-8)
#          the ACTUAL BUG: the origin was placed on the wire end, so the hot
#          spot floats away from it -- and dy is NEGATIVE here, which no
#          hard-coded positive constant can reproduce.
#          Its net name is its OWN NAME, "OUT1", exactly as the real API reports
#          for a floating port -- that is what fooled the investigation.
#   pHuh   origin (200,200) -> hot spot (207,263)  offset (+7,+63)
#          both getters fail, so attachment is UNKNOWN, not "no"
#   gVcc   origin (300,300) -> hot spot (280,335)  offset (-20,+35), dx NEGATIVE
#   opc1   origin (400,400) -> hot spot (490,386)  offset (+90,-14)
# `netname` is what sGetNetName reports; `net`/`wire` are what GetNet/GetWire
# return.  They are SEPARATE keys on purpose -- collapsing them into one would
# make it impossible to build the case that matters, a symbol whose net NAME
# looks connected while both connectivity getters say NULL.
set pOK [mkobj port [dict create getname IN1 netname NET_A \
        getsourcelibname CAPSYM getsourcesymbolname PORTRIGHT-R \
        x 55 y 75 hotx 100 hoty 100 getwire $w1 getnet NULL]]
set pBad [mkobj port [dict create getname OUT1 netname OUT1 \
        getsourcelibname CAPSYM getsourcesymbolname PORTRIGHT-R \
        x 100 y 100 hotx 112 hoty 92 getwire NULL getnet NULL]]
set pHuh [mkobj port [dict create getname MAYBE1 netname MAYBE1 \
        getsourcelibname CAPSYM getsourcesymbolname PORTRIGHT-R \
        x 200 y 200 hotx 207 hoty 263 getwire FAILNULL getnet FAILNULL]]
set gVcc [mkobj global [dict create getname VCC netname VCC \
        getsourcelibname CAPSYM getsourcesymbolname VCC_BAR \
        x 300 y 300 hotx 280 hoty 335 getwire $w1 getnet NULL]]
set opc1 [mkobj offpage [dict create getname OPC_A netname NET_A \
        getsourcelibname CAPSYM getsourcesymbolname OFFPAGELEFT-L \
        x 400 y 400 hotx 490 hoty 386 getwire NULL getnet NULL]]

set pg1 [mkobj page [dict create getname PAGE1 \
        newpartinstsiter [list $r1 $r2 $blk] newwiresiter [list $w1 $w2] \
        newportsiter [list $pOK $pBad] newglobalsiter [list $gVcc] \
        newoffpageconnectorsiter [list $opc1]]]
set sch [mkobj schematic [dict create getname SCHEMATIC1 pagecount 1 \
        newpagesiter [list $pg1]]]

# occurrence tree: ROOT -> U1 (block, has children) -> U1/R1 (primitive)
#
# getdesignator is DELIBERATELY DIFFERENT from getreferencedesignator on the
# leaf.  GetDesignator and GetReferenceDesignator are two different getters on
# DboInstOccurrence, and the fixture asserts nothing about which one Capture
# would return -- only that they CAN disagree, which is the entire reason both
# getters are read.  A fixture that set them equal could not fail a library
# that reported one of them twice, or dropped the occurrence-level one
# altogether.
set occLeaf [mkobj occ [dict create getpathname /U1/R1 getreferencedesignator R1 \
        getdesignator R1_OCC \
        getpartvalue 10k primitive 1 haschildren 0 newchildreniter {}]]
set occMid  [mkobj occ [dict create getpathname /U1 getreferencedesignator U1 \
        getdesignator U1 \
        getpartvalue BLOCK primitive 0 haschildren 1 \
        newchildreniter [list $occLeaf]]]
set occRoot [mkobj occ [dict create getpathname / getreferencedesignator "" \
        getdesignator "" \
        getpartvalue "" primitive 0 haschildren 1 \
        newchildreniter [list $occMid]]]

set dsn [mkobj design [dict create getname TEST.DSN getrootname ROOT \
        newviewsiter [list $sch] newflatnetsiter {} \
        hasroot 1 rootocc $occRoot]]

set ::gActiveDesign $dsn
set ::DboSession_s_pDboSession [mkobj session [dict create \
        newdesignsiter [list $dsn] newlibsiter {}]]

# private-session library, for ::ccbx::lib
set pkg1 [mkobj package [dict create getname RES_PKG getpcbfootprint RES0402]]
set pkg2 [mkobj package [dict create getname CAP_PKG getpcbfootprint CAP0402]]
set lpt1 [mkobj libpart [dict create getname R]]
set ::gPrivLib  [mkobj lib [dict create getname D:/x.olb \
        newpackagesiter [list $pkg1 $pkg2] newpartsiter [list $lpt1]]]
set ::gPrivSess [mkobj privsess [dict create]]

# ---------------------------------------------------------------------------
set LIB [file join [file dirname [info script]] .. capbridge_lib.tcl]
if {[info exists ::env(CAPBRIDGE_LIB)]} { set LIB $::env(CAPBRIDGE_LIB) }
puts "library under test: $LIB"
source $LIB

# The reader half of the output contract, written the way mcp_server.py's
# parse_records() reads it: POSITIONALLY (line 1 is the status line because it
# is line 1, not because it starts with "#status"), with a note COUNT so the
# note block cannot be ended early by a record, and with every value unescaped.
# Pattern-matching for "#status " is what let a field value forge the header.
proc unesc {pVal} {
    if {[string first "\\" $pVal] < 0} { return $pVal }
    set lOut ""
    set lI 0
    set lN [string length $pVal]
    while {$lI < $lN} {
        set lC [string index $pVal $lI]
        if {$lC eq "\\" && $lI + 1 < $lN} {
            switch -- [string index $pVal [expr {$lI + 1}]] {
                n  { append lOut "\n" ; incr lI 2 ; continue }
                r  { append lOut "\r" ; incr lI 2 ; continue }
                u  { append lOut "\x1f" ; incr lI 2 ; continue }
                \\ { append lOut "\\" ; incr lI 2 ; continue }
            }
        }
        append lOut $lC
        incr lI
    }
    return $lOut
}

proc parse {pOut} {
    set lLines [split $pOut \n]
    set lStatus [lindex [split [lindex $lLines 0]] 1]
    set lFields [lrange [split [lindex $lLines 1]] 1 end]
    set lNotes [list]
    set lAt 2
    if {[string match "#notes *" [lindex $lLines 2]]} {
        set lCnt [lindex [split [lindex $lLines 2]] 1]
        for {set i 0} {$i < $lCnt} {incr i} {
            lappend lNotes [unesc [lindex $lLines [expr {3 + $i}]]]
        }
        set lAt [expr {3 + $lCnt}]
    }
    set lRecs [list]
    foreach l [lrange $lLines $lAt end] {
        if {$l ne ""} {
            set lR [list]
            foreach f [split $l \x1f] { lappend lR [unesc $f] }
            lappend lRecs $lR
        }
    }
    return [list $lStatus $lFields $lRecs $lNotes]
}

# Read a key/value row that may be absent.  Reading a missing array element
# RAISES in Tcl, which would abort the whole suite instead of failing one case
# -- and this suite is deliberately run against older libraries that do not
# emit every row.
proc kv {pKey} {
    if {[info exists ::lKV($pKey)]} { return $::lKV($pKey) }
    return "(absent)"
}

# status is a comma-joined flag list now (`truncated,degraded`), so tests ask
# about one flag rather than string-comparing the whole field.
proc hasflag {pStatus pFlag} {
    return [expr {[lsearch -exact [split $pStatus ,] $pFlag] >= 0}]
}

puts "TEST 0: the script mcp_server.py ACTUALLY sends (concatenated, uplevel #0)"
# mcp_server.py:553 builds  <lib>\nset ::ccbx::MAX <n>\nreturn [<call>]
# and capbridge.tcl:89 evaluates the whole thing with `uplevel #0`.  A
# top-level `return` anywhere in the library terminates that ENTIRE script, so
# the two appended lines never run: no ::ccbx proc is called and max_iter is
# discarded.  Reproducing the concatenation is the only way this file can see
# that -- plain `source` above cannot, because `source` treats a top-level
# return as a normal end-of-file.
set lFh [open $LIB r]
fconfigure $lFh -encoding utf-8
set lLibText [read $lFh]
close $lFh

# 0a: the library must not terminate the script it is embedded in.  Nothing is
# appended here that could legitimately return, so completion code 0 is the
# only correct answer.
set ::gT0 UNSET
set lRc [catch {uplevel #0 "$lLibText\nset ::gT0 REACHED"} lRes]
ok "library does not terminate its enclosing script" {$lRc == 0}
ok "text appended after the library runs"            {$::gT0 eq "REACHED"}
if {$lRc != 0} { puts "        -> completion code $lRc, result: $lRes" }

# 0b: the exact concatenation mcp_server.py sends.  Completion code 2 is
# CORRECT here -- it is the appended `return` firing, which is how the result
# gets back to ::ccb::ev.  What must be true is that the result is the record
# frame and that max_iter actually landed.
set ::ccbx::MAX 5000
set lScript "$lLibText\nset ::ccbx::MAX 4242\nreturn \[::ccbx::designs\]"
set lRc [catch {uplevel #0 $lScript} lRes]
ok "only the appended return fires"    {$lRc == 0 || $lRc == 2}
ok "result is a framed record set"     {[string match "#status *" $lRes]}
ok "result is NOT the load banner"     {$lRes ne "capbridge_lib loaded"}
ok "max_iter reached the library"      {$::ccbx::MAX == 4242}
if {![string match "#status *" $lRes]} { puts "        -> result: $lRes" }
set ::ccbx::MAX 5000

puts "TEST 1: framing contract"
lassign [parse [::ccbx::designs]] st fields recs
ok "status is ok"                     {$st eq "ok"}
ok "fields header present"            {$fields eq "name"}
ok "one design returned"              {[llength $recs] == 1}
ok "design name decoded"              {[lindex $recs 0 0] eq "TEST.DSN"}

puts "TEST 2: parts - placed vs hierarchical block"
lassign [parse [::ccbx::parts]] st fields recs
ok "2 placed parts (block excluded)"  {[llength $recs] == 2}
ok "R1 refdes"                        {[lindex $recs 0 2] eq "R1"}
ok "R1 footprint"                     {[lindex $recs 0 4] eq "RES0402"}
ok "R1 location decoded from CPoint"  {[lindex $recs 0 7] == 100 && [lindex $recs 0 8] == 200}
ok "CJK value survives framing"       {[lindex $recs 1 3] eq "4.7k 繁體"}
ok "schematic/page columns"           {[lindex $recs 0 0] eq "SCHEMATIC1" && [lindex $recs 0 1] eq "PAGE1"}

puts "TEST 3: wires - scalar/bus classification + aliases"
lassign [parse [::ccbx::wires]] st fields recs
ok "2 wires"                          {[llength $recs] == 2}
ok "w1 classified scalar"             {[lindex $recs 0 2] eq "scalar"}
ok "w2 classified bus"                {[lindex $recs 1 2] eq "bus"}
ok "endpoints decoded"                {[lindex $recs 0 4] == 100 && [lindex $recs 0 7] == 100}
ok "alias collected"                  {[lindex $recs 0 8] eq "NET_A"}

puts "TEST 4: pins + net names"
lassign [parse [::ccbx::pins]] st fields recs
ok "2 pins from R1"                   {[llength $recs] == 2}
ok "pin net VCC"                      {[lindex $recs 0 6] eq "VCC"}
ok "pin number"                       {[lindex $recs 0 4] eq "1"}

puts "TEST 5: typed destructors actually called, nothing left live"
ok "delete_DboLibViewsIter called"    {$::gDtor(delete_DboLibViewsIter) > 0}
ok "delete_DboSchematicPagesIter"     {$::gDtor(delete_DboSchematicPagesIter) > 0}
ok "delete_DboPagePartInstsIter"      {$::gDtor(delete_DboPagePartInstsIter) > 0}
ok "delete_DboPageWiresIter"          {$::gDtor(delete_DboPageWiresIter) > 0}
ok "delete_DboPartInstPinsIter"       {$::gDtor(delete_DboPartInstPinsIter) > 0}
ok "delete_DboWireAliasesIter"        {$::gDtor(delete_DboWireAliasesIter) > 0}
ok "sReleaseAllCreatedPtrs called"    {$::gReleaseCount > 0}
ok "no allocation left live"          {[array size ::gLive] == 0}
ok "no double free"                   {$::gDoubleFree == 0}

puts "TEST 6: INNER runaway iterator is bounded (part-inst loop)"
# An iterator that NEVER returns NULL.  Without a cap this loops forever and
# pins Capture's single main thread with no way to cancel.
set lEvilPart [mkobj part [dict create getreferencedesignator EVIL getpartvalue x \
        getpcbfootprint "" getsourcelibname "" getsourcepartname "" \
        x 0 y 0 rot 0 newpinsiter {}]]
set lEvilPage [mkobj page [dict create getname EVILPAGE \
        newpartinstsiter [list INF $lEvilPart] newwiresiter {}]]
set lEvilSch [mkobj schematic [dict create getname EVILSCH pagecount 1 \
        newpagesiter [list $lEvilPage]]]
set lEvilDsn [mkobj design [dict create getname EVIL.DSN getrootname R \
        newviewsiter [list $lEvilSch] newflatnetsiter {} hasroot 0 rootocc ""]]
array unset ::gLive
set ::gInfCalls 0
set ::gActiveDesign $lEvilDsn
set ::ccbx::MAX 500
set lT0 [clock milliseconds]
set lRc [catch {::ccbx::parts} lOut]
set lElapsed [expr {[clock milliseconds] - $lT0}]
ok "terminated without the watchdog"  {$lRc == 0}
if {$lRc} { puts "        -> $lOut" }
if {!$lRc} {
    lassign [parse $lOut] st fields recs
    ok "status reported as truncated"     {$st eq "truncated"}
    ok "record count bounded by MAX"      {[llength $recs] <= 501}
    ok "finished quickly (<5s)"           {$lElapsed < 5000}
    ok "nothing left live"                {[array size ::gLive] == 0}
    puts "        -> stopped after [llength $recs] records in ${lElapsed} ms"
}

puts "TEST 7: OUTER runaway iterator is bounded (view loop, zero pages)"
# The shape this catches: the VIEW loop had no counter at all
# because lTotal was only incremented in the innermost loop.  A view iterator
# that never returns NULL whose schematics yield ZERO pages therefore never
# advances the counter -- unbounded loop, one CString allocated per turn.
set lEmptySch [mkobj schematic [dict create getname NOPAGES pagecount 0 \
        newpagesiter {}]]
set lEvilViewDsn [mkobj design [dict create getname EVILVIEW.DSN getrootname R \
        newviewsiter [list INF $lEmptySch] newflatnetsiter {} hasroot 0 rootocc ""]]
array unset ::gLive
set ::gInfCalls 0
set ::gActiveDesign $lEvilViewDsn
set ::ccbx::MAX 300
set lT0 [clock milliseconds]
set lRc [catch {::ccbx::parts} lOut]
set lElapsed [expr {[clock milliseconds] - $lT0}]
ok "view loop terminated (no watchdog)" {$lRc == 0}
if {$lRc} { puts "        -> $lOut" }
if {!$lRc} {
    lassign [parse $lOut] st fields recs
    ok "status reported as truncated"     {$st eq "truncated"}
    ok "view advances bounded by MAX"     {$::gInfCalls <= 301}
    ok "finished quickly (<5s)"           {$lElapsed < 5000}
    ok "nothing left live"                {[array size ::gLive] == 0}
    puts "        -> stopped after $::gInfCalls view advances in ${lElapsed} ms"
}
# same shape through the wires walk, which has the identical uncapped view loop
array unset ::gLive
set ::gInfCalls 0
set lRc [catch {::ccbx::wires} lOut]
ok "wires view loop also bounded"     {$lRc == 0 && $::gInfCalls <= 301}
if {$lRc} { puts "        -> $lOut" }
ok "wires left nothing live"          {[array size ::gLive] == 0}
# and through pins
array unset ::gLive
set ::gInfCalls 0
set lRc [catch {::ccbx::pins} lOut]
ok "pins view loop also bounded"      {$lRc == 0 && $::gInfCalls <= 301}
if {$lRc} { puts "        -> $lOut" }
ok "pins left nothing live"           {[array size ::gLive] == 0}

puts "TEST 8: an error mid-loop still runs every destructor"
# The straight-line cleanup this file used to have sat AFTER the loops, so any
# raised error skipped the iterator destructors, the DboState delete and
# sReleaseAllCreatedPtrs.  Errors are the normal case during bring-up, so this
# was the leak path that actually got taken -- every failed attempt grew the
# Capture process permanently.
set lBoomPage [mkobj page [dict create getname BOOMPAGE \
        newpartinstsiter [list RAISE 3 $r1] newwiresiter {}]]
set lBoomSch [mkobj schematic [dict create getname BOOMSCH pagecount 1 \
        newpagesiter [list $lBoomPage]]]
set lBoomDsn [mkobj design [dict create getname BOOM.DSN getrootname R \
        newviewsiter [list $lBoomSch] newflatnetsiter {} hasroot 0 rootocc ""]]
array unset ::gLive
set ::ccbx::MAX 5000
set ::gActiveDesign $lBoomDsn
set lRel0 [set ::gReleaseCount]
set lRc [catch {::ccbx::parts} lOut]
ok "the error is re-raised, not swallowed" {$lRc == 1}
ok "and it carries the original message"   {[string match "*STUB RAISE*" $lOut]}
ok "every allocation was freed anyway"     {[array size ::gLive] == 0}
ok "sReleaseAllCreatedPtrs ran anyway"     {$::gReleaseCount > $lRel0}
ok "no double free on the error path"      {$::gDoubleFree == 0}
if {[array size ::gLive]} { puts "        -> still live: [array names ::gLive]" }

puts "TEST 9: selection decodes GetTypeString via the CString OUT parameter"
set ::gActiveDesign $dsn
set ::gViewActive 1
set ::gSelection [list $r1]
array unset ::gLive
lassign [parse [::ccbx::selection]] st fields recs
ok "one selected object"              {[llength $recs] == 1}
ok "type is the decoded STRING"       {[lindex $recs 0 0] eq "PART_INST"}
ok "not the raw ObjectTypeT integer"  {[lindex $recs 0 0] ne "42"}
ok "name decoded"                     {[lindex $recs 0 1] eq "R1"}
set ::gViewActive 0
set ::gSelection {}

puts "TEST 10: missing SWIG enum globals degrade instead of raising"
# $::IterDefs_SCHEMATICS / $::IterDefs_INSTS are enum globals from
# orDb_Dll_Tcl64.dll.  They are in the app note's own examples, so they are
# expected to exist, but api_index.json does not list them and reading an
# undefined Tcl global RAISES.  Both methods have a documented one-argument
# overload (per the app note).
unset ::IterDefs_SCHEMATICS
array unset ::gLive
set lRc [catch {::ccbx::schematics} lOut]
ok "schematics survives a missing IterDefs_SCHEMATICS" {$lRc == 0}
if {$lRc} { puts "        -> $lOut" }
if {!$lRc} {
    lassign [parse $lOut] st fields recs
    ok "and still returns the schematic"  {[llength $recs] == 1 && [lindex $recs 0 0] eq "SCHEMATIC1"}
}
set ::IterDefs_SCHEMATICS 1

unset ::IterDefs_INSTS
array unset ::gLive
set lRc [catch {::ccbx::hier} lOut]
ok "hier survives a missing IterDefs_INSTS" {$lRc == 0}
if {$lRc} { puts "        -> $lOut" }
if {!$lRc} {
    lassign [parse $lOut] st fields recs
    ok "occurrence walk recursed"         {[llength $recs] == 2}
    ok "depth column"                     {[lindex $recs 0 0] == 0 && [lindex $recs 1 0] == 1}
    ok "occurrence path decoded"          {[lindex $recs 1 1] eq "/U1/R1"}
    ok "hier left nothing live"           {[array size ::gLive] == 0}
}
set ::IterDefs_INSTS 2

puts "TEST 11: ::ccbx::lib walks a PRIVATE session and tears it down"
array unset ::gLive
set lRemove0 $::gRemoveLib
lassign [parse [::ccbx::lib D:/x.olb]] st fields recs
ok "2 packages + 1 part"              {[llength $recs] == 3}
ok "package name + footprint"         {[lindex $recs 0 0] eq "package" && [lindex $recs 0 2] eq "RES0402"}
ok "part row"                         {[lindex $recs 2 0] eq "part" && [lindex $recs 2 1] eq "R"}
ok "RemoveLib called"                 {$::gRemoveLib > $lRemove0}
ok "delete_DboSession called"         {$::gDtor(delete_DboSession) > 0}
ok "private session left nothing live" {[array size ::gLive] == 0}
ok "empty path is rejected"           {[catch {::ccbx::lib ""}] == 1}

puts "TEST 12: budget of 0 does not silently report an empty design"
set ::gActiveDesign $dsn
set ::ccbx::MAX 0
lassign [parse [::ccbx::designs]] st fields recs
ok "clamped to at least one iteration" {[llength $recs] == 1}
set ::ccbx::MAX 5000

puts "TEST 13: summary - the safe first call"
array unset ::gLive
lassign [parse [::ccbx::summary]] st fields recs
array set lKV {}
foreach r $recs { set lKV([lindex $r 0]) [lindex $r 1] }
ok "status ok"                        {$st eq "ok"}
ok "fields are key/value"             {$fields eq "key value"}
ok "reports the session global"       {[info exists lKV(session_global)] && $lKV(session_global) == 1}
ok "reports the active design"        {[info exists lKV(active_design)] && $lKV(active_design) eq "TEST.DSN"}
ok "reports the root name"            {[info exists lKV(root_name)] && $lKV(root_name) eq "ROOT"}
ok "enumerates open designs"          {[info exists lKV(open_design)] && $lKV(open_design) eq "TEST.DSN"}
ok "an undefined user-action is skipped, not fatal" {![info exists lKV(active_pm_design)]}
ok "summary left nothing live"        {[array size ::gLive] == 0}
# The pre-flight destructor check.  This is the only question about the 13
# typed destructor names that can be answered WITHOUT allocating anything, and
# it is the one worth asking first on a live Capture.
ok "summary reports cleanup-command presence" {[info exists lKV(cleanup_commands_missing)]}
ok "...and finds them all here"       {[kv cleanup_commands_missing] eq "none"}
rename delete_DboWireAliasesIter __dtor_parked2
array unset ::gLive
lassign [parse [::ccbx::summary]] st fields recs notes
array unset lKV
foreach r $recs { set lKV([lindex $r 0]) [lindex $r 1] }
ok "a MISSING destructor is named before anything leaks" \
    {[string match "*delete_DboWireAliasesIter*" [kv cleanup_commands_missing]]}
ok "...and summary is degraded, not ok" {[hasflag $st degraded]}
ok "...and the note says every request leaks" {[string match "*LEAK*" $notes]}
rename __dtor_parked2 delete_DboWireAliasesIter
array unset ::gLive

puts "TEST 14a: GetActiveDesign NULL with a design OPEN falls back, and says so"
# THE LIVE BUG THIS PINS DOWN (2026-08-01, Capture 17.2).
# DboSession::GetActiveDesign tracks the PROJECT MANAGER window, not "which
# design is loaded".  With a schematic page as the active MDI child -- the
# normal working state -- it returns NULL while GetActivePMDesign returns the
# design.  ::ccbx::activeDesign used to return "" on that NULL, every view
# treated it as an early exit, and schematics/pages/parts/pins/wires/nets/hier
# ALL answered "#status ok" with ZERO ROWS while three wires were visibly on
# screen and a direct NewWiresIter on GetActivePage found them.  A wrong answer
# stamped success.
#
# This block used to assert exactly that old behaviour (ok, no rows) and so it
# PASSED while the library was broken.  A test that certifies the bug is worse
# than no test, which is why the assertions are inverted rather than deleted:
# with a design open, the fallback MUST fire, MUST return rows, and MUST NOT
# report plain `ok` -- the reader has to be told the rows came from a fallback.
set ::gActiveDesign NULL
foreach lWhat {schematics pages parts pins wires} {
    array unset ::gLive
    set lRc [catch {::ccbx::$lWhat} lOut]
    ok "$lWhat: fallback is not an error"    {$lRc == 0}
    if {$lRc} {
        puts "        -> $lOut"
    } else {
        lassign [parse $lOut] st fields recs notes
        ok "$lWhat: NOT reported as plain ok" {![hasflag $st ok]}
        ok "$lWhat: degraded, so the reader is told" {[hasflag $st degraded]}
        ok "$lWhat: the note names GetActiveDesign" \
            {[string match "*GetActiveDesign*" $notes]}
        ok "$lWhat: rows are returned, not silently zero" {[llength $recs] > 0}
        ok "$lWhat: nothing left live"        {[array size ::gLive] == 0}
    }
}

puts "TEST 14b: a genuinely EMPTY session still early-exits as ok, no rows"
# The other half, and the one the old assertions were actually describing: when
# there is no design ANYWHERE, "ok with no rows" is the correct answer and must
# not become a degrade.  Distinguishing these two is the whole point -- "I found
# nothing" and "I could not tell what to look at" are different answers.
set lSavedSession $::DboSession_s_pDboSession
set ::DboSession_s_pDboSession [mkobj session [dict create \
        newdesignsiter {} newlibsiter {}]]
foreach lWhat {schematics pages parts pins wires nets hier} {
    array unset ::gLive
    set lRc [catch {::ccbx::$lWhat} lOut]
    ok "$lWhat: early exit is not an error"  {$lRc == 0}
    if {$lRc} {
        puts "        -> $lOut"
    } else {
        lassign [parse $lOut] st fields recs
        ok "$lWhat: framed, ok, no rows"     {$st eq "ok" && [llength $fields] > 0 && [llength $recs] == 0}
        ok "$lWhat: nothing left live"       {[array size ::gLive] == 0}
    }
}
set ::DboSession_s_pDboSession $lSavedSession
set ::gActiveDesign $dsn

puts "TEST 15: a field value cannot fabricate rows or forge the header"
# THE FAILURE THIS REPRODUCES: ::ccbx::rec joined fields with \x1f and
# ::ccbx::finish joined RECORDS with \n, with no escape on either.  One value
# containing a newline therefore split into two rows; a value containing \x1f
# invented columns; and a value whose text began "#status " could REWRITE the
# status line, because the reader matched that prefix on any line.  All of it
# arrived with isError=false -- a wrong answer stamped success.
set lHostile "one\ntwo\x1fthree\\four\rfive"
set lForge   "harmless\n#status error\n#fields forged\nFORGED_ROW"
set hp1 [mkobj part [dict create getreferencedesignator HOSTILE \
        getpartvalue $lHostile getpcbfootprint "" getsourcelibname "" \
        getsourcepartname "" x 0 y 0 rot 0 newpinsiter {}]]
set hp2 [mkobj part [dict create getreferencedesignator FORGER \
        getpartvalue $lForge getpcbfootprint "" getsourcelibname "" \
        getsourcepartname "" x 0 y 0 rot 0 newpinsiter {}]]
set hpg  [mkobj page [dict create getname HPAGE \
        newpartinstsiter [list $hp1 $hp2] newwiresiter {}]]
set hsch [mkobj schematic [dict create getname HSCH pagecount 1 \
        newpagesiter [list $hpg]]]
set hdsn [mkobj design [dict create getname H.DSN getrootname R \
        newviewsiter [list $hsch] newflatnetsiter {} hasroot 0 rootocc ""]]
array unset ::gLive
set ::ccbx::MAX 5000
set ::gActiveDesign $hdsn
set lOut [::ccbx::parts]
lassign [parse $lOut] st fields recs notes
set lRaw [split $lOut \n]
ok "exactly 2 rows, no fabricated ones"  {[llength $recs] == 2}
ok "status is still ok, not forged"      {$st eq "ok"}
ok "fields header is still the real one" {[lindex $fields 3] eq "value"}
ok "embedded newline round-trips"        {[lindex $recs 0 3] eq $lHostile}
ok "forging attempt round-trips as DATA" {[lindex $recs 1 3] eq $lForge}
ok "no value invented a column"          {[llength [lindex $recs 0]] == 11}
ok "...and the column count matches the header" \
    {[llength [lindex $recs 0]] == [llength $fields]}
# 3 header lines (#status/#fields/#notes) + 2 records = 5 lines, whatever the
# values contain.  This is the assertion that actually fails on the old file.
ok "the whole frame is exactly 5 lines"  {[llength $lRaw] == 5}
ok "line 1 is the status line"           {[string match "#status *" [lindex $lRaw 0]]}
ok "no raw newline survived into a record" \
    {[string first "\n" [lindex $lRaw 3]] < 0}
if {[llength $recs] != 2 || $st ne "ok"} {
    puts "        -> raw frame was [llength $lRaw] lines, status '$st'"
}

puts "TEST 16: a Dbo* failure is never reported as `ok`"
# WHOLE-VIEW failure must RAISE.  Returning "ok, 0 rows" for a design whose
# flat-net iterator will not even open is indistinguishable from a correct
# answer about a design that has no nets -- and it is read during bring-up,
# when someone is deciding whether these Dbo* calls are right at all.
set lNoNets [mkobj design [dict create getname NONETS.DSN getrootname R \
        newviewsiter {} newflatnetsiter THROW hasroot 0 rootocc ""]]
array unset ::gLive
set ::gActiveDesign $lNoNets
set lRc [catch {::ccbx::nets} lOut]
ok "nets RAISES instead of reporting ok"   {$lRc == 1}
ok "and the error names the call"          {[string match "*NewFlatNetsIter*" $lOut]}
ok "and says it is not an empty design"    {[string match "*NOT the same*" $lOut]}
ok "cleanup still ran on the raise path"   {[array size ::gLive] == 0}
if {!$lRc} {
    lassign [parse $lOut] st fields recs
    puts "        -> returned status '$st' with [llength $recs] rows instead"
}

# PER-OBJECT failure must DEGRADE and name what was dropped.  The rest of the
# table is still true, so raising would throw away a good answer -- but a
# silently absent part looks exactly like a part with no pins.
set lBadPin [mkobj part [dict create getreferencedesignator U7 getpartvalue x \
        getpcbfootprint "" getsourcelibname "" getsourcepartname "" \
        x 0 y 0 rot 0 newpinsiter THROW]]
set lMixPg [mkobj page [dict create getname MIXPAGE \
        newpartinstsiter [list $r1 $lBadPin] newwiresiter {}]]
set lMixSch [mkobj schematic [dict create getname MIXSCH pagecount 1 \
        newpagesiter [list $lMixPg]]]
set lMixDsn [mkobj design [dict create getname MIX.DSN getrootname R \
        newviewsiter [list $lMixSch] newflatnetsiter {} hasroot 0 rootocc ""]]
array unset ::gLive
set ::gActiveDesign $lMixDsn
set lRc [catch {::ccbx::pins} lOut]
ok "pins does not raise for ONE bad part"  {$lRc == 0}
if {!$lRc} {
    lassign [parse $lOut] st fields recs notes
    ok "status is NOT plain ok"            {$st ne "ok"}
    ok "status carries the degraded flag"  {[hasflag $st degraded]}
    ok "the good part's pins are still there" {[llength $recs] == 2}
    ok "a note was emitted"                {[llength $notes] >= 1}
    ok "and the note NAMES the dropped object" \
        {[string match "*U7*" $notes] && [string match "*NewPinsIter*" $notes]}
    ok "the note reaches the reader intact" {[string match "*MISSING*" $notes]}
    puts "        -> status '$st', notes: $notes"
}

puts "TEST 17: a WRONG DESTRUCTOR NAME is observable, not swallowed"
# The single highest-value case in this file.  Offline tests structurally
# cannot check the typed destructor NAMES, because the stubs define the very
# names they call.
# What CAN be tested is what happens when one is wrong: with a bare `catch` the
# leak the whole cleanup rewrite exists to close returns at full rate, on every
# call, reported as `#status ok` with nothing in the Session Log.
namespace eval ::ccb {}
set ::gLogged [list]
proc ::ccb::log {pMsg} { lappend ::gLogged $pMsg ; return "" }
rename delete_DboLibViewsIter __dtor_parked
array unset ::gLive
set ::gActiveDesign $dsn
set lRc [catch {::ccbx::schematics} lOut]
ok "the request still completes"           {$lRc == 0}
if {!$lRc} {
    lassign [parse $lOut] st fields recs notes
    ok "status is NOT ok"                  {$st ne "ok"}
    ok "status carries the degraded flag"  {[hasflag $st degraded]}
    ok "the rows it did read are still returned" {[llength $recs] == 1}
    ok "a note names the failing destructor" \
        {[string match "*delete_DboLibViewsIter*" $notes]}
    ok "and calls it a cleanup failure"    {[string match "*CLEANUP FAILED*" $notes]}
    ok "and warns that it means a leak"    {[string match "*leak*" $notes]}
    ok "it also reached the Session Log"   {[string match "*delete_DboLibViewsIter*" $::gLogged]}
    puts "        -> $notes"
}
rename __dtor_parked delete_DboLibViewsIter
array unset ::gLive

# Same for the global release, which is the other bare catch in the cleanup
# stack and the one that frees every CString the request allocated.
rename DboTclHelper_sReleaseAllCreatedPtrs __rel_parked
set ::gLogged [list]
array unset ::gLive
set lRc [catch {::ccbx::designs} lOut]
ok "a failing sReleaseAllCreatedPtrs does not abort the request" {$lRc == 0}
if {!$lRc} {
    lassign [parse $lOut] st fields recs notes
    ok "but it IS reported as degraded"    {[hasflag $st degraded]}
    ok "and named"                         {[string match "*sReleaseAllCreatedPtrs*" $notes]}
}
rename __rel_parked DboTclHelper_sReleaseAllCreatedPtrs
array unset ::gLive

puts "TEST 18: notes are bounded, so a broken design cannot flood the answer"
set lManyParts [list]
for {set i 0} {$i < 40} {incr i} {
    lappend lManyParts [mkobj part [dict create getreferencedesignator "U$i" \
            getpartvalue x getpcbfootprint "" getsourcelibname "" \
            getsourcepartname "" x 0 y 0 rot 0 newpinsiter THROW]]
}
set lFloodPg [mkobj page [dict create getname FLOODPAGE \
        newpartinstsiter $lManyParts newwiresiter {}]]
set lFloodSch [mkobj schematic [dict create getname FLOODSCH pagecount 1 \
        newpagesiter [list $lFloodPg]]]
set lFloodDsn [mkobj design [dict create getname FLOOD.DSN getrootname R \
        newviewsiter [list $lFloodSch] newflatnetsiter {} hasroot 0 rootocc ""]]
array unset ::gLive
set ::gActiveDesign $lFloodDsn
lassign [parse [::ccbx::pins]] st fields recs notes
ok "40 failures produce a bounded note list" {[llength $notes] <= 26}
ok "and the overflow is counted, not dropped" \
    {[string match "*further failure*" $notes]}
ok "still degraded"                          {[hasflag $st degraded]}
puts "        -> [llength $notes] notes for 40 failures"
set ::gActiveDesign $dsn
array unset ::gLive

puts "TEST 19: the ports view check -- the view that would have caught the port bug"
# WHAT THIS REPRODUCES.  ::ccbx has had 12 views and NOT ONE of them read a
# DboNetSymbolInstance, so a floating hierarchical port appeared in NO tool
# output anywhere.  PlacePort put ports 0.1 inch off the wire; a HUMAN caught it
# from a screenshot while every capture_inspect view reported success.
#
# Against the PRE-FIX library this whole block fails at the first line, because
# ::ccbx::ports does not exist -- which is exactly the finding.
set ::gActiveDesign $dsn
set ::ccbx::MAX 5000
array unset ::gLive
set lRc [catch {::ccbx::ports} lOut]
ok "a ports view exists at all"           {$lRc == 0}
if {$lRc} {
    puts "        -> $lOut"
} else {
    lassign [parse $lOut] st fields recs notes

    # The three kinds a PAGE can yield.  api_index.json: DboPort, DboGlobal and
    # DboOffPageConnector, all derived from DboNetSymbolInstance.
    ok "all three net-symbol kinds are reported" \
        {[llength $recs] == 4}
    set lKinds [list]
    foreach r $recs { lappend lKinds [lindex $r 2] }
    ok "kinds are port/global/offpage"    {[lsearch -exact $lKinds port] >= 0
                                           && [lsearch -exact $lKinds global] >= 0
                                           && [lsearch -exact $lKinds offpage] >= 0}

    # ORIGIN AND HOT SPOT ARE DIFFERENT THINGS AND BOTH MUST BE SHOWN.
    set lIO [lsearch -exact $fields origin_x]
    set lIH [lsearch -exact $fields hot_x]
    ok "origin and hot spot are SEPARATE columns" {$lIO >= 0 && $lIH >= 0 && $lIO != $lIH}

    # IN1: origin (55,75), hot spot (100,100) -- the hot spot is on the wire
    # end, the origin is not.  A library that reported one point twice cannot
    # pass both of these.
    set lIn1 ""
    foreach r $recs { if {[lindex $r 3] eq "IN1"} { set lIn1 $r } }
    ok "IN1 row found"                    {$lIn1 ne ""}
    if {$lIn1 ne ""} {
        ok "IN1 origin is GetLocation"    {[lindex $lIn1 6] == 55 && [lindex $lIn1 7] == 75}
        ok "IN1 hot spot is a DIFFERENT point" \
            {[lindex $lIn1 8] == 100 && [lindex $lIn1 9] == 100}
        ok "IN1 is attached, via GetWire"  {[lindex $lIn1 12] eq "wire"}
    }

    # =====================================================================
    # THE MEASUREMENT, READ NOT HARD-CODED.  This block is the whole reason
    # hot_dx/hot_dy is allowed to be in the table at all, so it is written to
    # be BREAKABLE: replace the two subtraction lines in the library with any
    # pair of constants and these assertions must go red.
    #
    # The previous version of this test asserted (30,10) on IN1 alone, and
    # every fixture carried that same offset, so `set lDX 30 / set lDY 10`
    # passed 248/248.  Four symbols with four DIFFERENT offsets, two of them
    # with a NEGATIVE component, cannot be satisfied by any constant pair.
    # =====================================================================
    set lExpD [dict create IN1 {45 25} OUT1 {12 -8} VCC {-20 35} OPC_A {90 -14}]
    dict for {lNm lD} $lExpD {
        set lRow ""
        foreach r $recs { if {[lindex $r 3] eq $lNm} { set lRow $r } }
        ok "$lNm row found for the offset check" {$lRow ne ""}
        if {$lRow eq ""} { continue }
        ok "$lNm origin->hotspot offset is REPORTED, not assumed\
            (expect [lindex $lD 0],[lindex $lD 1])" \
            {[lindex $lRow 10] == [lindex $lD 0]
             && [lindex $lRow 11] == [lindex $lD 1]}
        # ...and it really is hot MINUS origin, not some other pair of columns.
        ok "$lNm dx/dy equals hot minus origin, arithmetically" \
            {[lindex $lRow 10] == [lindex $lRow 8] - [lindex $lRow 6]
             && [lindex $lRow 11] == [lindex $lRow 9] - [lindex $lRow 7]}
    }
    # THE GUARD THAT KEEPS THE FIXTURE HONEST.  If someone later edits the
    # geometry back to a single shared offset, the assertions above would once
    # again be satisfiable by a constant.  This fails at that moment, not
    # months later when a mutant is next run by hand.
    set lSeen [list]
    foreach r $recs { lappend lSeen "[lindex $r 10],[lindex $r 11]" }
    ok "every symbol's offset is DISTINCT, so no constant can satisfy them all" \
        {[llength [lsort -unique $lSeen]] == [llength $lSeen]}
    ok "...and not one of them is the (30,10) that must never be hard-coded" \
        {[lsearch -exact $lSeen "30,10"] < 0}
    ok "...and at least one dx and one dy are NEGATIVE" \
        {[lindex $lExpD 0] ne "" && [llength [lsearch -all -regexp $lSeen {^-}]] > 0
         && [llength [lsearch -all -regexp $lSeen {,-}]] > 0}

    # THE TRAP, AND THE WHOLE POINT OF THE VIEW.  OUT1 is FLOATING: GetWire and
    # GetNet both return NULL with the state OK.  Its net NAME is its OWN NAME,
    # so a reader going by the net column would call it connected -- which is
    # exactly what fooled the previous investigation.
    set lOut1 ""
    foreach r $recs { if {[lindex $r 3] eq "OUT1"} { set lOut1 $r } }
    ok "OUT1 row found"                   {$lOut1 ne ""}
    if {$lOut1 ne ""} {
        ok "the net NAME looks like a connection" {[lindex $lOut1 13] eq "OUT1"}
        ok "...but attachment says NO, from GetWire/GetNet" \
            {[lindex $lOut1 12] eq "NO"}
        ok "the two disagree, and the table shows BOTH" \
            {[lindex $lOut1 13] ne "" && [lindex $lOut1 12] eq "NO"}
        ok "OUT1's hot spot is NOT on the wire end it looks attached to" \
            {[lindex $lOut1 8] != 100 || [lindex $lOut1 9] != 100}
    }
    # ADJACENCY IS PART OF THE CONTRACT: the trap has to be visible, not
    # inferable from two columns at opposite ends of a wide table.
    set lIA [lsearch -exact $fields attached]
    set lIN [lsearch -exact $fields net]
    ok "attached and net are ADJACENT columns" {$lIA >= 0 && $lIN == $lIA + 1}
    ok "a note warns that a floating port reports its own name as its net" \
        {[string match "*FLOATING*" $notes]}
    ok "...and states the coordinate units"   {[string match "*HUNDREDTHS*" $notes]}
    # Printed, not just asserted.  The port bug was caught by a HUMAN looking at
    # a picture, so the one thing this view owes a human is a shape that can be
    # read at a glance: attached and net sitting next to each other, with the
    # floating row's plausible-looking net name right beside the word NO.
    puts "        -> kind    name  origin      hotspot     d       attached net"
    foreach r $recs {
        puts [format "           %-7s %-5s (%s,%s)%-4s (%s,%s)%-3s (%s,%s)%-2s %-8s %s" \
            [lindex $r 2] [lindex $r 3] [lindex $r 6] [lindex $r 7] "" \
            [lindex $r 8] [lindex $r 9] "" [lindex $r 10] [lindex $r 11] "" \
            [lindex $r 12] [lindex $r 13]]
    }
    ok "ports left nothing live"          {[array size ::gLive] == 0}
    ok "the port iterator destructor ran" {$::gDtor(delete_DboPagePortsIter) > 0}
    ok "the globals iterator destructor ran" {$::gDtor(delete_DboPageGlobalsIter) > 0}
    ok "the off-page iterator destructor ran" \
        {$::gDtor(delete_DboPageOffPageConnectorsIter) > 0}
}

# NewGlobalsIter has NO (status, mode) overload in this build -- checked in
# api_index.json, and the stub raises on arity if a mode is passed.  The clean
# run above is the proof; this asserts the stub really would have caught it,
# so the check cannot rot into a no-op.
set lRc [catch {$pg1 NewGlobalsIter [DboState] 1} lErr]
ok "passing a mode to NewGlobalsIter IS an arity error" {$lRc == 1}
ok "...and the stub says why"             {[string match "*NO mode overload*" $lErr]}

# A REJECTED ITERATOR MODE must cost accuracy, not rows.  Nothing offline can
# confirm that $::IterDefs_ALL is a value NewPortsIter accepts, so the wrong
# guess must not silently delete every port on the page -- which is the exact
# shape of the bug this whole view exists to catch.
set ::gRejectIterMode 1
array unset ::gLive
if {[haveView ::ccbx::ports "a rejected iterator mode does not lose the view"]} {
set lRc [catch {::ccbx::ports} lOut]
ok "a rejected iterator mode does not lose the view" {$lRc == 0}
if {!$lRc} {
    lassign [parse $lOut] st fields recs notes
    ok "...the port rows are STILL returned" \
        {[llength [lsearch -all -inline -regexp $recs {^port }]] > 0
         || [llength $recs] >= 4}
    ok "...and the answer says it fell back to the default mode" \
        {[hasflag $st degraded] && [string match "*DEFAULTS TO TOP*" $notes]}
    ok "...naming what may be missing"    {[string match "*MISSING*" $notes]}
}
}
set ::gRejectIterMode 0
array unset ::gLive

# Attachment that CANNOT BE DETERMINED is a third answer, and must not collapse
# into either "attached" or "floating".
set lHuhPg [mkobj page [dict create getname HUHPAGE \
        newpartinstsiter {} newwiresiter {} newportsiter [list $pHuh] \
        newglobalsiter {} newoffpageconnectorsiter {}]]
set lHuhSch [mkobj schematic [dict create getname HUHSCH pagecount 1 \
        newpagesiter [list $lHuhPg]]]
set lHuhDsn [mkobj design [dict create getname HUH.DSN getrootname R \
        newviewsiter [list $lHuhSch] newflatnetsiter {} hasroot 0 rootocc ""]]
array unset ::gLive
set ::gActiveDesign $lHuhDsn
if {[haveView ::ccbx::ports "a port whose getters fail does not abort the view"]} {
set lRc [catch {::ccbx::ports} lOut]
ok "a port whose getters fail does not abort the view" {$lRc == 0}
if {!$lRc} {
    lassign [parse $lOut] st fields recs notes
    ok "it is reported as unknown, NOT as floating" \
        {[llength $recs] == 1 && [lindex $recs 0 12] eq "unknown"}
    ok "...and the answer is degraded"    {[hasflag $st degraded]}
    ok "...and the note forbids reading it as connected" \
        {[string match "*GetWire/GetNet*" $notes]}
    ok "...and the note is NOT left with an empty detail" \
        {![string match "*()*" $notes]}
}
}
set ::gActiveDesign $dsn
array unset ::gLive

# TEST 19b: A DEGRADE NOTE MUST DESCRIBE THE OBJECT IT NAMES.
#
# The library's failure detail used to be read out of ::ccbx::mIterErr, a
# VIEW-WIDE global, after the two attachment getters had been called inside a
# bare catch.  Two things went wrong with that, and neither had a test:
#
#   1. CROSS-OBJECT LEAK.  A getter that RAISES never reaches the code that
#      writes the global, so the note for the raising symbol quoted the
#      PREVIOUS symbol's failure.  A confident sentence about the wrong
#      object is this project's oldest and most expensive failure mode.
#   2. BLANKED DETAIL.  ::ccbx::next clears the global on the `end` outcome,
#      so in the reachable (GetWire fails, GetNet ends) pair the second call
#      wiped the first call's message and the note ended in "()".
#
# LEAK1 fails with a message unique to itself; LEAK2 then raises.  If LEAK2's
# note carries LEAK1's marker, the leak is back.
set lLeak1 [mkobj port [dict create getname LEAK1 netname LEAK1 \
        getsourcelibname CAPSYM getsourcesymbolname PORTRIGHT-R \
        x 10 y 20 hotx 33 hoty 44 getwire FAILNULL getnet FAILNULL]]
set lLeak2 [mkobj port [dict create getname LEAK2 netname LEAK2 \
        getsourcelibname CAPSYM getsourcesymbolname PORTRIGHT-R \
        x 11 y 21 hotx 35 hoty 47 getwire RAISENOW getnet RAISENOW]]
set lLeakPg [mkobj page [dict create getname LEAKPAGE \
        newpartinstsiter {} newwiresiter {} \
        newportsiter [list $lLeak1 $lLeak2] \
        newglobalsiter {} newoffpageconnectorsiter {}]]
set lLeakSch [mkobj schematic [dict create getname LEAKSCH pagecount 1 \
        newpagesiter [list $lLeakPg]]]
set lLeakDsn [mkobj design [dict create getname LEAK.DSN getrootname R \
        newviewsiter [list $lLeakSch] newflatnetsiter {} hasroot 0 rootocc ""]]
array unset ::gLive
set ::gActiveDesign $lLeakDsn
if {[haveView ::ccbx::ports "a RAISING attachment getter does not abort the view"]} {
set lRc [catch {::ccbx::ports} lOut]
ok "a RAISING attachment getter does not abort the view" {$lRc == 0}
if {!$lRc} {
    lassign [parse $lOut] st fields recs notes
    ok "both symbols are still reported" {[llength $recs] == 2}
    ok "the raising symbol is unknown, not floating" \
        {[lindex $recs 1 12] eq "unknown"}
    # `parse` returns notes as a Tcl LIST, one element per note.  Judging each
    # symbol's sentence ON ITS OWN is the entire point here: matching against
    # the joined list would let LEAK1's text satisfy a check about LEAK2, which
    # is precisely the confusion this test exists to detect.
    set lN1 ""
    set lN2 ""
    foreach n $notes {
        if {[string match "*LEAK1*" $n]} { set lN1 $n }
        if {[string match "*LEAK2*" $n]} { set lN2 $n }
    }
    ok "each symbol got its OWN note"     {$lN1 ne "" && $lN2 ne ""}
    # THE LEAK ASSERTION.  LEAK1's detail is the DboState message; LEAK2's is
    # the raise text.  LEAK2's note must carry LEAK2's marker and must NOT
    # carry the state-message wording that belongs to LEAK1.
    ok "the RAISING symbol's note quotes ITS OWN raise" \
        {[string match "*SWIGBOOMLEAK2*" $lN2]}
    ok "...and does NOT carry the previous symbol's failure detail" \
        {![string match "*SWIGBOOMLEAK1*" $lN2]
         && ![string match "*DboState says the call did NOT*" $lN2]}
    ok "the FAILING symbol's note still has its own detail" \
        {[string match "*DboState*" $lN1] || [string match "*OK=0*" $lN1]}
    ok "neither note ends with an empty detail" \
        {![string match "*()*" $lN1] && ![string match "*()*" $lN2]}
}
}
set ::gActiveDesign $dsn
array unset ::gLive

# TEST 19c: THE (fail, end) PAIR.  GetWire fails, GetNet legitimately
# reaches the end.  ::ccbx::next CLEARS mIterErr on `end`, so the old code let
# the second call erase the first call's message and printed "()".  The detail
# must survive, and it must name GetWire.
set lWipe [mkobj port [dict create getname WIPE1 netname WIPE1 \
        getsourcelibname CAPSYM getsourcesymbolname PORTRIGHT-R \
        x 12 y 22 hotx 60 hoty 5 getwire FAILNULL getnet NULL]]
set lWipePg [mkobj page [dict create getname WIPEPAGE \
        newpartinstsiter {} newwiresiter {} newportsiter [list $lWipe] \
        newglobalsiter {} newoffpageconnectorsiter {}]]
set lWipeSch [mkobj schematic [dict create getname WIPESCH pagecount 1 \
        newpagesiter [list $lWipePg]]]
set lWipeDsn [mkobj design [dict create getname WIPE.DSN getrootname R \
        newviewsiter [list $lWipeSch] newflatnetsiter {} hasroot 0 rootocc ""]]
array unset ::gLive
set ::gActiveDesign $lWipeDsn
if {[haveView ::ccbx::ports "the (fail, end) pair does not abort the view"]} {
set lRc [catch {::ccbx::ports} lOut]
ok "the (fail, end) pair does not abort the view" {$lRc == 0}
if {!$lRc} {
    lassign [parse $lOut] st fields recs notes
    # GetWire did NOT answer, so this is NOT a floating port.  Reporting NO
    # here would be the wrong answer the whole view exists to prevent.
    ok "a failed GetWire with an ended GetNet is UNKNOWN, not NO" \
        {[llength $recs] == 1 && [lindex $recs 0 12] eq "unknown"}
    ok "the note still carries the GetWire detail" \
        {[string match "*GetWire*" $notes]}
    ok "...and does NOT end in an empty pair of parentheses" \
        {![string match "*()*" $notes]}
}
}
set ::gActiveDesign $dsn
array unset ::gLive

# TEST 19d: A STICKY DboState, AND WHAT IT COSTS THIS VIEW.  Recorded, not
# fixed -- see ::ccbx::next assumption 1.
#
# The library shares ONE DboState across a whole view and trusts every Dbo*
# call to overwrite it. If the real API instead LEAVES a not-OK value behind,
# the first failure poisons the state and every later NULL-returning getter is
# read as "did not answer". That matters here more than anywhere else, because
# the answer this view exists to produce -- NO, the floating port -- is the one
# answer that requires the state to be OK. It would collapse to unknown.
#
# WHAT IS ASSERTED HERE IS THE SAFE HALF, deliberately. This test does NOT bless
# the collapse; it pins down that the collapse is LOUD -- degraded, with a note
# per affected symbol -- rather than a silent downgrade. A test that simply
# asserted "everything becomes unknown" would be certifying the bug, which is
# the mistake this suite has made before.
#
# WHETHER THE REAL API IS STICKY IS UNMEASURED. The live check is described in
# the ::ccbx::next header.
set sPoison [mkobj port [dict create getname POISON1 netname POISON1 \
        getsourcelibname CAPSYM getsourcesymbolname PORTRIGHT-R \
        x 5 y 5 hotx 41 hoty 17 getwire FAILNULL getnet FAILNULL]]
set sFloat [mkobj port [dict create getname FLOAT2 netname FLOAT2 \
        getsourcelibname CAPSYM getsourcesymbolname PORTRIGHT-R \
        x 6 y 6 hotx 28 hoty 71 getwire NULL getnet NULL]]
set sWired [mkobj port [dict create getname WIRED2 netname NET_A \
        getsourcelibname CAPSYM getsourcesymbolname PORTRIGHT-R \
        x 7 y 7 hotx 63 hoty 19 getwire $w1 getnet NULL]]
set lStkPg [mkobj page [dict create getname STICKYPAGE \
        newpartinstsiter {} newwiresiter {} \
        newportsiter [list $sPoison $sFloat $sWired] \
        newglobalsiter {} newoffpageconnectorsiter {}]]
set lStkSch [mkobj schematic [dict create getname STICKYSCH pagecount 1 \
        newpagesiter [list $lStkPg]]]
set lStkDsn [mkobj design [dict create getname STICKY.DSN getrootname R \
        newviewsiter [list $lStkSch] newflatnetsiter {} hasroot 0 rootocc ""]]

# CONTROL FIRST, with the state behaving as the library assumes.
array unset ::gLive
set ::gActiveDesign $lStkDsn
if {[haveView ::ccbx::ports "sticky-state control: a NON-sticky state answers NO"]} {
set lRc [catch {::ccbx::ports} lOut]
ok "sticky-state control: a NON-sticky state answers NO" {$lRc == 0}
if {!$lRc} {
    lassign [parse $lOut] st fields recs notes
    set lF ""
    foreach r $recs { if {[lindex $r 3] eq "FLOAT2"} { set lF $r } }
    ok "...the floating port really does report NO here" \
        {$lF ne "" && [lindex $lF 12] eq "NO"}
}

# NOW STICKY.  Same design, same fixtures, one API behaviour changed.
set ::gStickyState 1
array unset ::gLive
set lRc [catch {::ccbx::ports} lOut]
ok "a sticky DboState does not abort the view" {$lRc == 0}
if {!$lRc} {
    lassign [parse $lOut] st fields recs notes
    set lF ""
    set lW ""
    foreach r $recs {
        if {[lindex $r 3] eq "FLOAT2"} { set lF $r }
        if {[lindex $r 3] eq "WIRED2"} { set lW $r }
    }
    # THE COST, STATED PLAINLY: NO becomes unknown.  This is the finding.
    ok "RECORDED: under a sticky state the floating port's NO becomes unknown" \
        {$lF ne "" && [lindex $lF 12] eq "unknown"}
    # THE SAFE HALF: it is never silently downgraded to a plausible answer.
    ok "...and it is NEVER silently rendered as connected" \
        {$lF ne "" && [lindex $lF 12] ne "wire" && [lindex $lF 12] ne "net"}
    ok "...the answer is degraded, not ok" {[hasflag $st degraded]}
    ok "...and the affected symbol is named in a note" \
        {[string match "*FLOAT2*" $notes]}
    # A symbol whose getter returns a REAL OBJECT is unaffected, because
    # ::ccbx::next takes a non-NULL return as `item` without consulting the
    # state at all.  So a sticky state costs exactly the NO answer, not the
    # whole view -- which is worth knowing before reading a live ports table.
    ok "...but a symbol with a real wire object still reports wire" \
        {$lW ne "" && [lindex $lW 12] eq "wire"}
}
set ::gStickyState 0
}
set ::gActiveDesign $dsn
array unset ::gLive

puts "TEST 20: occurrence vs instance refdes is VISIBLE, not silent"
# DERIVED FROM THE SIGNATURE SURFACE, NOT MEASURED -- the live fixture that
# would have produced a concrete differing pair was never reached (the run
# crashed first). GetDesignator/SetDesignator exist on exactly three classes
# out of 372 -- DboDevice, DboPackage, DboInstOccurrence -- and on NONE of
# DboPartInst/DboPlacedInst/DboDrawnInst, while DboRefDesManager keeps
# GetInstanceRefDesMap() and GetOccRefDesMap() apart. capture_inspect reads the
# INSTANCE level throughout, so it cannot be right for both occurrences of a
# twice-placed block. The requirement is that a READER CAN SEE THAT, which is
# what these assertions check.
set lTwice [mkobj part [dict create getname U5 getreferencedesignator U5 \
        getpartvalue BLOCK2 getpcbfootprint "" getsourcelibname "" \
        getsourcepartname "" typestring PART_INST objtype 42 \
        x 10 y 10 rot 0 occcount 2 newpinsiter {}]]
set lTwicePg [mkobj page [dict create getname TWICEPAGE \
        newpartinstsiter [list $r1 $lTwice] newwiresiter {}]]
set lTwiceSch [mkobj schematic [dict create getname TWICESCH pagecount 1 \
        newpagesiter [list $lTwicePg]]]
set lTwiceDsn [mkobj design [dict create getname TWICE.DSN getrootname R \
        newviewsiter [list $lTwiceSch] newflatnetsiter {} hasroot 0 rootocc ""]]
array unset ::gLive
set ::gActiveDesign $lTwiceDsn
lassign [parse [::ccbx::parts]] st fields recs notes
set lIOcc [lsearch -exact $fields occurrences]
ok "parts reports an occurrence count at all" {$lIOcc >= 0}
if {$lIOcc >= 0} {
    ok "a singly-placed part reports 1"   {[lindex $recs 0 $lIOcc] == 1}
    # THE ROW THAT MAKES THE AMBIGUITY VISIBLE: one instance-level refdes, two
    # occurrences.  Without this column the reader has no way to know that the
    # refdes shown cannot be the whole story.
    ok "a twice-instantiated part reports 2" {[lindex $recs 1 $lIOcc] == 2}
    ok "...while still carrying ONE instance refdes" {[lindex $recs 1 2] eq "U5"}
}
set ::gActiveDesign $dsn
array unset ::gLive

# The occurrence level is reachable in the hierarchy walk, and there the
# occurrence-level designator can actually be read.
lassign [parse [::ccbx::hier]] st fields recs notes
set lIRef [lsearch -exact $fields refdes]
set lIDes [lsearch -exact $fields designator]
ok "hier reports an occurrence designator column" {$lIDes >= 0}
ok "...distinct from the refdes column"   {$lIRef >= 0 && $lIDes != $lIRef}
if {$lIDes >= 0 && $lIRef >= 0} {
    # /U1/R1 carries refdes R1 and designator R1_OCC in the fixture.  A library
    # that reported GetReferenceDesignator into both columns fails here.
    set lLeaf ""
    foreach r $recs { if {[lindex $r 1] eq "/U1/R1"} { set lLeaf $r } }
    ok "the leaf occurrence row is present" {$lLeaf ne ""}
    if {$lLeaf ne ""} {
        ok "refdes and designator are read SEPARATELY" \
            {[lindex $lLeaf $lIRef] eq "R1" && [lindex $lLeaf $lIDes] eq "R1_OCC"}
    }
}
array unset ::gLive

# CONTROL: a page that genuinely has no net symbols must still answer plainly
# ok with no rows.  That is the answer someone acts on when concluding a
# schematic has no ports, so it has to stay trustworthy -- the fix has to make
# FAILURE visible without making EMPTINESS look like failure.
array unset ::gLive
set ::gActiveDesign $lTwiceDsn
if {[haveView ::ccbx::ports "a page with no net symbols is not an error"]} {
set lRc [catch {::ccbx::ports} lOut]
ok "a page with no net symbols is not an error" {$lRc == 0}
if {!$lRc} {
    lassign [parse $lOut] st fields recs notes
    ok "...and answers ok with no rows"   {$st eq "ok" && [llength $recs] == 0}
    ok "...and left nothing live"         {[array size ::gLive] == 0}
}
}
set ::gActiveDesign $dsn
array unset ::gLive

puts "TEST 21: an iterator that FAILS is not an iterator that is EMPTY"
# FOUND LIVE 2026-08-01, IN CODE, BEFORE THE CRASH: every object-iterator site
# passed a DboState to Next<Thing> and then NEVER READ IT, so a NULL return
# meant BOTH "no more items" and "the call failed". It was observed directly:
# DboSchematic::NewPagesIter returned an iterator whose first NextPage gave NULL
# with [$st OK] == 0, on a design whose PAGE1 was provably present in the saved
# bytes. That is the same failure mode as the activeDesign bug, and it renders
# as `#status ok` with zero rows.
#
# THE ARITHMETIC, COUNTED RATHER THAN REMEMBERED.  This number had been written
# down three different ways (19 here, 21 and 26 elsewhere) and none of them was
# right, so it is now MEASURED by the assertion below instead of asserted by a
# comment. Counting the pre-fix library and the current one:
#
#   pre-fix library  22 raw advance sites: 21 of the Next<Thing>(state) shape
#                    that this fix is about, plus 1 status-shaped one.
#                    (This pre-fix pair is the ONE number in this block the
#                    assertion below cannot check, because against the pre-fix
#                    library the counter reports [n/a]. It was itself written
#                    down wrong once -- as 23/22 -- which is exactly the trap
#                    this whole block exists to close, so: measured 2026-08-01
#                    by regex over an earlier copy of capbridge_lib.tcl,
#                    22 bracketed [$var Next<Thing> ...] sites of which one is
#                    NextEffectiveProp. Re-measure, do not copy.)
#   current library  25 sites routed through ::ccbx::next
#                    (pins 4, wires 4, parts 3, ports 3, pages 2, lib 2, and
#                    one each in activeDesign, summary, designs, libs,
#                    schematics, nets, hierWalk)
#                    + 1 status-shaped site = 26 advances in total.
#
# ports contributes THREE sites, not four: NextView, NextPage, and ONE shared
# net-symbol advance that the port/global/offpage kinds all go through.
#
# THE ONE SITE THAT IS NOT A ::ccbx::next SITE, and why that is correct:
# ::ccbx::props advances DboEffectivePropsIter with NextEffectiveProp, which is
# a STATUS-SHAPED iterator -- it returns a DboState directly instead of
# returning an object and writing a state into an out-parameter. ::ccbx::next
# tests "NULL object + what the state says", a question that cannot be put to
# this iterator at all. It is handled in place instead: the call is caught and
# degrades on failure, and the loop stops when the returned state stops being
# OK. So coverage is complete; the shape is simply different, and forcing it
# through ::ccbx::next would be a worse answer, not a tidier one.
#
# Against the PRE-FIX library every assertion below that expects a raise or a
# degrade fails, because the pre-fix code sees only the NULL and reports "ok".

# (a) GENUINELY EMPTY still answers ok with no rows.  This is the control: the
# fix must not turn an empty design into an error.
set lEmptySch2 [mkobj schematic [dict create getname EMPTYSCH pagecount 0 \
        newpagesiter {}]]
set lEmptyDsn2 [mkobj design [dict create getname EMPTY2.DSN getrootname R \
        newviewsiter [list $lEmptySch2] newflatnetsiter {} hasroot 0 rootocc ""]]
array unset ::gLive
set ::gActiveDesign $lEmptyDsn2
set lRc [catch {::ccbx::pages} lOut]
ok "an EMPTY page iterator is not an error" {$lRc == 0}
if {!$lRc} {
    lassign [parse $lOut] st fields recs notes
    ok "...and reports plain ok with no rows" {$st eq "ok" && [llength $recs] == 0}
}

# (b) THE OBSERVED SHAPE: NewPagesIter opens, the FIRST NextPage returns NULL
# with the state NOT OK.  The old library reported ok/0 rows; the whole view is
# empty for a reason that is not "there are no pages".
set lFailSch [mkobj schematic [dict create getname FAILSCH pagecount 1 \
        newpagesiter {FAILNULL 0 {}}]]
set lFailDsn [mkobj design [dict create getname FAILPAGE.DSN getrootname R \
        newviewsiter [list $lFailSch] newflatnetsiter {} hasroot 0 rootocc ""]]
array unset ::gLive
set ::gActiveDesign $lFailDsn
set lRc [catch {::ccbx::pages} lOut]
ok "a FAILING page iterator is NOT reported as ok/0 rows" {$lRc != 0 ||
    ![hasflag [lindex [parse $lOut] 0] ok]}
if {$lRc == 0} {
    lassign [parse $lOut] st fields recs notes
    ok "...it is degraded and names the schematic" \
        {[hasflag $st degraded] && [string match "*FAILSCH*" $notes]}
    ok "...and says it is not the end of the iteration" \
        {[string match "*not the same as reaching the end*" $notes]}
    puts "        -> status '$st', [llength $recs] rows"
} else {
    ok "...it raised, naming the call"    {[string match "*NextPage*" $lOut]}
    ok "...and says I COULD NOT LOOK"     {[string match "*COULD NOT LOOK*" $lOut]}
}
ok "nothing left live either way"         {[array size ::gLive] == 0}

# (b2) THE COUNT ITSELF, READ OUT OF THE LIBRARY SOURCE.
# Three different wrong numbers were written down for this, which is what
# happens when a count lives only in prose. Reading the file makes the number a
# measurement, and makes an unrouted new iterator fail HERE rather than in a
# live session. Counted against the library actually under test, so pointing
# CAPBRIDGE_LIB at an older file reports that file's real shape.
set lLibSrc ""
if {![catch {set lFh [open $LIB r]}]} {
    set lLibSrc [read $lFh]
    close $lFh
}
ok "the library source could be read for counting" {$lLibSrc ne ""}
if {$lLibSrc ne ""} {
    set lAdv 0
    set lProbe 0
    set lStatusShaped 0
    foreach lLine [split $lLibSrc \n] {
        set lT [string trim $lLine]
        if {[string index $lT 0] eq "#"} { continue }
        if {[string match "proc ::ccbx::next*" $lT]} { continue }
        # the attachment probe passes a GETTER, not an iterator advance
        if {[string match "*::ccbx::next \$pObj \$pMethod*" $lT]} {
            incr lProbe ; continue
        }
        if {[string match "*::ccbx::next *" $lT]} { incr lAdv }
        # An ACTUAL CALL, not the method name quoted inside the degrade text
        # that reports it failing -- `[$lIt NextEffectiveProp ...]`.
        if {[string match {*\[$lIt NextEffectiveProp *} $lT]} {
            incr lStatusShaped
        }
    }
    # Only meaningful for a library that HAS the helper; the pre-fix file
    # predates it entirely and would report 0 for a reason already covered.
    # 25 -> 29 and 26 -> 30 when ::ccbx::netparts was added on 2026-08-03: it
    # opens four nested iterators of its own (views, pages, part insts, pins).
    # These numbers are meant to be edited when the library gains a walk -- what
    # they defend is that a NEW advance cannot be added without someone looking
    # at whether it went through ::ccbx::next, which is the check that keeps a
    # raw `$it NextFoo` from silently reading a failed advance as end-of-data.
    if {$lAdv > 0} {
        ok "every object-iterator advance is routed through ::ccbx::next (29)" \
            {$lAdv == 29}
        ok "the attachment probe is NOT counted as an iterator advance" \
            {$lProbe == 1}
        ok "the one status-shaped iterator is accounted for, not forgotten" \
            {$lStatusShaped == 1}
        ok "so the library has 30 advance sites in total" \
            {$lAdv + $lStatusShaped == 30}
        puts "        -> counted $lAdv ::ccbx::next advances + $lStatusShaped\
              status-shaped = [expr {$lAdv + $lStatusShaped}]"
    } else {
        puts "  \[n/a \] iterator-site count"
        puts "        -> this library predates ::ccbx::next; nothing to count"
    }
}

# (c) THE VIEW'S OWN driving iterator failing on its first advance, with no rows
# anywhere: "ok, 0 rows" here is the exact shape of the activeDesign bug, so it
# RAISES rather than returning an empty table.
set lFailViewDsn [mkobj design [dict create getname FAILVIEW.DSN getrootname R \
        newviewsiter {FAILNULL 0 {}} newflatnetsiter {} hasroot 0 rootocc ""]]
foreach lWhat {schematics pages parts pins wires ports} {
    # ports needs the same guard the standalone ports blocks
    # got. Without it these two assertions fail against the pre-fix library for
    # the WRONG REASON -- ::ccbx::ports does not exist there, which is already
    # owned by "a ports view exists at all" -- and a failure counted twice
    # overstates how much of the pre-fix comparison is real.
    if {$lWhat eq "ports"
        && ![haveView ::ccbx::ports "ports: a failed FIRST advance is not an empty design"]} {
        continue
    }
    array unset ::gLive
    set ::gActiveDesign $lFailViewDsn
    set lRc [catch {::ccbx::$lWhat} lOut]
    # BOTH conditions, deliberately.  `$lRc == 1` alone passes vacuously
    # against a library where the view does not exist at all (the pre-fix file
    # has no ::ccbx::ports, so `invalid command name` is also a raise) -- an
    # assertion that passes for the wrong reason is not a test.
    ok "$lWhat: a failed FIRST advance is not an empty design" \
        {$lRc == 1 && [string match "*COULD NOT LOOK*" $lOut]}
    if {$lRc == 1} {
        ok "$lWhat: the error names the advance, not just the view" \
            {[string match "*Next*" $lOut]}
    } else {
        lassign [parse $lOut] st fields recs notes
        puts "        -> returned '$st' with [llength $recs] rows instead"
    }
    ok "$lWhat: cleanup still ran"        {[array size ::gLive] == 0}
}

# (d) A failure AFTER rows exist keeps the rows and degrades.  Throwing away a
# good partial answer would be worse than returning it flagged -- but it must
# never come back as plain ok.
set lPartialDsn [mkobj design [dict create getname PARTIAL.DSN getrootname R \
        newviewsiter [list FAILNULL 1 $sch] newflatnetsiter {} \
        hasroot 0 rootocc ""]]
array unset ::gLive
set ::gActiveDesign $lPartialDsn
set lRc [catch {::ccbx::pages} lOut]
ok "a mid-walk failure keeps the rows it had" {$lRc == 0}
if {!$lRc} {
    lassign [parse $lOut] st fields recs notes
    ok "...rows are returned"             {[llength $recs] > 0}
    ok "...but NOT as plain ok"           {![hasflag $st ok]}
    ok "...it is degraded"                {[hasflag $st degraded]}
    ok "...and the note names the failing advance" \
        {[string match "*NextView*" $notes]}
    puts "        -> status '$st', [llength $recs] rows kept"
}

# (e) TRUNCATION IS A THIRD STATE and must stay distinguishable from both.
# A budget-limited walk is `truncated`, not `degraded`; a failed advance is
# `degraded`, not `truncated`. Collapsing them would make "I ran out of budget"
# and "the call failed" the same answer again, one layer up.
array unset ::gLive
set ::gActiveDesign $dsn
set ::ccbx::MAX 2
lassign [parse [::ccbx::parts]] stTrunc fields recs notes
set ::ccbx::MAX 5000
ok "a budget-limited walk is truncated"   {[hasflag $stTrunc truncated]}
ok "...and NOT degraded"                  {![hasflag $stTrunc degraded]}
array unset ::gLive
set ::gActiveDesign $lPartialDsn
lassign [parse [::ccbx::pages]] stFail fields recs notes
ok "a failed advance is degraded"         {[hasflag $stFail degraded]}
ok "...and NOT truncated"                 {![hasflag $stFail truncated]}
ok "the two states are different answers" {$stTrunc ne $stFail}
set ::gActiveDesign $dsn
array unset ::gLive

# (f) The status is only consulted when the object came back NULL, so a healthy
# walk cannot be turned into a degrade by this fix.
array unset ::gLive
lassign [parse [::ccbx::parts]] st fields recs notes
ok "a healthy walk is still plain ok"     {$st eq "ok"}
ok "...with all its rows"                 {[llength $recs] == 2}
array unset ::gLive

puts "TEST 22: netparts - the COUNTING view, where an off-by-one IS the answer"
# Every other view in this library reports rows and lets the reader count them.
# This one returns the count itself, so the failure mode is different in kind: a
# wrong number arrives looking exactly like a right one.  The fixture below is
# built entirely out of cases that produce a PLAUSIBLE wrong count.
#
#   npC1  C0201 0.1U  pins on VDD and GND      -> 1 part on VDD, 1 pin
#   npC2  C0201 0.1U  BOTH pins on VDD         -> 1 part on VDD, 2 pins
#                     the double-count trap: a cap with both pads on one rail
#                     is ONE cap.  A tally that counts pins reports 5 here.
#   npC3  C0402 0.1U  pin on VDD               -> excluded by footprint=
#   npC4  C0201 1U    pin on VDD               -> its OWN tally row; a tally
#                     keyed on net alone folds it into the 0.1U row and the
#                     value breakdown silently disappears
#   npC5  C0201 0.1U  one pin VDD, one pin ""  -> counted once, and the empty
#                     net must NOT become a row of its own under net=*
#   npC6  C0201 0.1U  pin on VDD, PAGE2        -> proves page= narrows, and
#                     that the tally's `pages` cell accumulates
set npPinV  [mkobj pin [dict create getpinname 1 getpinnumber 1 net VDD]]
set npPinG  [mkobj pin [dict create getpinname 2 getpinnumber 2 net GND]]
set npPinV2 [mkobj pin [dict create getpinname 2 getpinnumber 2 net VDD]]
set npPinX  [mkobj pin [dict create getpinname 2 getpinnumber 2 net ""]]

proc npPart {pRef pFp pVal pPins} {
    return [mkobj part [dict create getreferencedesignator $pRef \
            getpartvalue $pVal getpcbfootprint $pFp typestring PART_INST \
            newpinsiter $pPins]]
}
set npC1 [npPart NPC1 C0201 0.1U [list $npPinV $npPinG]]
set npC2 [npPart NPC2 C0201 0.1U [list $npPinV $npPinV2]]
set npC3 [npPart NPC3 C0402 0.1U [list $npPinV]]
set npC4 [npPart NPC4 C0201 1U   [list $npPinV]]
set npC5 [npPart NPC5 C0201 0.1U [list $npPinV $npPinX]]
set npC6 [npPart NPC6 C0201 0.1U [list $npPinV]]

set npPg1 [mkobj page [dict create getname PAGE1 \
        newpartinstsiter [list $npC1 $npC2 $npC3 $npC4 $npC5]]]
set npPg2 [mkobj page [dict create getname PAGE2 \
        newpartinstsiter [list $npC6]]]
set npSch [mkobj schematic [dict create getname SCHEMATIC1 pagecount 2 \
        newpagesiter [list $npPg1 $npPg2]]]
set npDsn [mkobj design [dict create getname NP.DSN getrootname ROOT \
        newviewsiter [list $npSch] newflatnetsiter {} hasroot 0]]

# Reset every filter global between cases.  They live at ::ccbx:: scope because
# mcp_server.py sets them from outside, which means a value left over from one
# case would silently narrow the next -- and a NARROWER filter produces a
# smaller count that still looks like a real answer.
proc npQ {args} {
    foreach v {Q_NET Q_FP Q_VAL Q_REF Q_PAGE Q_MODE} {
        set ::ccbx::$v ""
    }
    foreach {k v} $args { set ::ccbx::$k $v }
}

set npSaveDsn $::gActiveDesign
set ::gActiveDesign $npDsn
array unset ::gLive

# (a) the headline query: how many C0201 sit on VDD.
npQ Q_NET VDD Q_FP C0201
lassign [parse [::ccbx::netparts]] st fields recs notes
ok "tally status is ok"                   {$st eq "ok"}
ok "tally header is the tally header"     {$fields eq "net footprint value parts pins pages"}
ok "0.1U and 1U are separate rows"        {[llength $recs] == 2}
set npRow ""
foreach r $recs { if {[lindex $r 2] eq "0.1U"} { set npRow $r } }
ok "...4 C0201 0.1U parts on VDD"         {[lindex $npRow 3] == 4}
ok "...carried by 5 pins, not 4"          {[lindex $npRow 4] == 5}
ok "...a two-pad cap counts ONCE"         {[lindex $npRow 3] != [lindex $npRow 4]}
ok "...spanning both pages"               {[lindex $npRow 5] eq "PAGE1, PAGE2"}
foreach r $recs { if {[lindex $r 2] eq "1U"} { set npRow $r } }
ok "...and 1 C0201 1U part on VDD"        {[lindex $npRow 3] == 1}
ok "C0402 never appears"                  {![string match "*C0402*" $recs]}
ok "the empty net is reported, not hidden" {[string match "*EMPTY*" $notes]}
ok "the filters are echoed back"          {[string match "*net=VDD*C0201*" $notes]}

# (b) the same question as evidence rather than as a number.  The two modes
# must agree: if `parts` lists 5 rows the tally cannot say 4 parts.
npQ Q_NET VDD Q_FP C0201 Q_MODE parts
lassign [parse [::ccbx::netparts]] st fields recs notes
ok "parts header differs from tally's"    {$fields eq "net schematic page refdes value footprint pins_on_net"}
ok "5 rows, agreeing with tally's 4+1"    {[llength $recs] == 5}
set npDup ""
foreach r $recs { if {[lindex $r 3] eq "NPC2"} { set npDup $r } }
ok "the two-pad cap is ONE row"           {$npDup ne ""}
ok "...and says so in pins_on_net"        {[lindex $npDup 6] == 2}

# (c) an unmatched net is EMPTY, not an error, and not a fallback to everything.
npQ Q_NET NO_SUCH_NET Q_FP C0201
lassign [parse [::ccbx::netparts]] st fields recs notes
ok "unmatched net -> ok with no rows"     {$st eq "ok" && [llength $recs] == 0}
ok "...and says 0 pairs matched"          {[string match "*0 part-on-net pair*" $notes]}

# (d) the page filter skips the page's part iterator entirely.
npQ Q_NET VDD Q_FP C0201 Q_PAGE PAGE2
lassign [parse [::ccbx::netparts]] st fields recs notes
ok "page= narrows to one page"            {[llength $recs] == 1}
ok "...to exactly the part on it"         {[lindex $recs 0 3] == 1}

# (e) net=* must NOT sweep the unconnected pin into a row of its own.  Tcl's
# `string match * ""` is TRUE, so this is a real hazard and not a hypothetical.
npQ Q_FP C0201
lassign [parse [::ccbx::netparts]] st fields recs notes
set npNets [list]
foreach r $recs { lappend npNets [lindex $r 0] }
ok "net=* finds VDD and GND"              {[lsearch -exact $npNets VDD] >= 0
                                           && [lsearch -exact $npNets GND] >= 0}
ok "...and NO empty-named net row"        {[lsearch -exact $npNets ""] < 0}
ok "a part-filtered walk is not warned about" \
    {![string match "*no part-level filter*" $notes]}

# ...but a walk with NO part filter at all reads every pin in the design, and
# the caller has to be told that before it shows up as a frozen Capture.
npQ Q_NET VDD
lassign [parse [::ccbx::netparts]] st fields recs notes
ok "an unfiltered walk warns about its cost" \
    {[string match "*no part-level filter*" $notes]}

# (f) glob semantics, since every filter is documented as a glob and a client
# that got exact-match instead would silently return zero.  `*DD` matches VDD
# and not GND; `C0*` matches C0201 AND C0402, which is why this is 3 rows -- a
# footprint filter that had quietly become an exact match would return 0 here,
# and one that ignored the pattern entirely would return more.
npQ Q_NET *DD Q_FP C0*
lassign [parse [::ccbx::netparts]] st fields recs notes
ok "globs match on both sides"            {[llength $recs] == 3}
ok "...C0402 arrives only because C0* asked for it" \
    {[string match "*C0402*" $recs]}
ok "...and GND is excluded by *DD"        {![string match "*GND*" $recs]}
npQ Q_NET vdd Q_FP c0201
lassign [parse [::ccbx::netparts]] st fields recs notes
ok "matching is case-insensitive"         {[llength $recs] == 2}

# (g) the budget is shared with every other view, and running out is
# `truncated` -- never a quietly smaller count.
npQ Q_NET VDD Q_FP C0201
set ::ccbx::MAX 3
lassign [parse [::ccbx::netparts]] st fields recs notes
set ::ccbx::MAX 5000
ok "an exhausted budget is truncated"     {[hasflag $st truncated]}
ok "...and NOT reported as plain ok"      {$st ne "ok"}

# (h) destructors: every iterator this view opens must be freed, including the
# per-part pin iterators it opens far more often than any other view does.
npQ Q_NET VDD Q_FP C0201
array unset ::gLive
set npFreeBefore $::gDoubleFree
::ccbx::netparts
ok "nothing left live after netparts"     {[array size ::gLive] == 0}
ok "no double free"                       {$::gDoubleFree == $npFreeBefore}

# (i) THE BUG THIS VIEW SHIPPED WITH, caught on live Capture 17.2 on
# 2026-08-03 and reproduced here.  This build sets DboState OK=0 on the advance
# that ENDS a view iteration -- "ERROR(ORDBDLL-1022): At normal end of
# iteration" -- which ::ccbx::next correctly reports as `fail`.  Every other
# view has already emitted its rows by then, so ::ccbx::iterStop sees a
# non-empty table and DEGRADES.  netparts in `tally` mode emits nothing until
# the walk is over, so iterStop was asked the question while the answer was
# guaranteed to be "no rows" and it RAISED -- destroying a count that was
# already correct.  FAILNULL reproduces exactly that: yield the schematic once,
# then NULL with a not-OK state.
set npFailDsn [mkobj design [dict create getname NPFAIL.DSN getrootname ROOT \
        newviewsiter [list FAILNULL 1 $npSch] newflatnetsiter {} hasroot 0]]
set ::gActiveDesign $npFailDsn
array unset ::gLive
npQ Q_NET VDD Q_FP C0201
set npRc [catch {::ccbx::netparts} npRes]
ok "a not-OK exhaustion does NOT raise"    {$npRc == 0}
if {$npRc == 0} {
    lassign [parse $npRes] st fields recs notes
    ok "...the tally rows survive it"      {[llength $recs] == 2}
    foreach r $recs { if {[lindex $r 2] eq "0.1U"} { set npRow $r } }
    ok "...with the SAME count as a clean walk" {[lindex $npRow 3] == 4}
    ok "...and the answer is degraded, not ok"  {[hasflag $st degraded]}
    ok "...naming the advance that failed"      {[string match "*NextView*" $notes]}
} else {
    ok "...the tally rows survive it"           {0}
    ok "...with the SAME count as a clean walk" {0}
    ok "...and the answer is degraded, not ok"  {0}
    ok "...naming the advance that failed"      {0}
    puts "        -> raised: $npRes"
}

# ...but a FIRST advance that fails still has nothing to report, and that must
# still RAISE.  Deferring the judgement must not have disarmed the guard.
set npDeadDsn [mkobj design [dict create getname NPDEAD.DSN getrootname ROOT \
        newviewsiter [list FAILNULL 0 $npSch] newflatnetsiter {} hasroot 0]]
set ::gActiveDesign $npDeadDsn
array unset ::gLive
ok "a failed FIRST advance still raises"  {[catch {::ccbx::netparts}] == 1}
array unset ::gLive

npQ
set ::gActiveDesign $npSaveDsn
array unset ::gLive

puts "TEST 23: end-of-iteration is not a failure, and the guard survives"
# THE FIX THIS TEST EXISTS FOR.  Live 2026-08-03 measured that this build ends
# every container iteration by writing OK=0 / Code 1022 "At normal end of
# iteration".  ::ccbx::next read that as `fail`, so EVERY view degraded on EVERY
# real design and every note claimed rows were MISSING when none were -- a
# warning light permanently on, which is the same as no warning light.
#
# The danger in fixing it is the opposite error: disarming the guard, so that a
# REAL failed advance is read as end-of-data and the answer is silently short.
# Every case below is here to hold both ends at once.
set a0Pin1 [mkobj pin [dict create getpinname 1 getpinnumber 1 net VDD]]
set a0Pin2 [mkobj pin [dict create getpinname 2 getpinnumber 2 net GND]]
proc a0Part {pRef pPins} {
    return [mkobj part [dict create getreferencedesignator $pRef \
            getpartvalue V getpcbfootprint FP typestring PART_INST \
            getsourcelibname L getsourcepartname P x 0 y 0 rot 0 \
            newpinsiter $pPins]]
}
set a0P1 [a0Part A0R1 [list $a0Pin1 $a0Pin2]]
set a0P2 [a0Part A0R2 [list $a0Pin1]]

# (a) A design whose every container iterator ends the way THIS BUILD ends them.
set a0Pg  [mkobj page [dict create getname PAGE1 \
        newpartinstsiter [list ENDIT 2 $a0P1] newwiresiter {}]]
set a0Sch [mkobj schematic [dict create getname SCHEMATIC1 pagecount 1 \
        newpagesiter [list ENDIT 1 $a0Pg]]]
set a0Dsn [mkobj design [dict create getname A0.DSN getrootname ROOT \
        newviewsiter [list ENDIT 1 $a0Sch] newflatnetsiter {} hasroot 0]]
set a0Save $::gActiveDesign
set ::gActiveDesign $a0Dsn
array unset ::gLive
lassign [parse [::ccbx::parts]] st fields recs notes
ok "normal exhaustion is plain ok"        {$st eq "ok"}
ok "...NOT degraded"                      {![hasflag $st degraded]}
ok "...NOT truncated"                     {![hasflag $st truncated]}
ok "...with every row present"            {[llength $recs] == 2}
ok "...and no note claiming rows MISSING" {![string match "*MISSING*" $notes]}

# (b) THE GUARD MUST STILL FIRE.  Same shape, but the part iterator fails for
# real (Code 9999, not 1022).  If the fix keyed on "OK=0 means maybe-end" this
# would now pass silently -- which is the regression that matters most.
set a0PgF [mkobj page [dict create getname PAGE1 \
        newpartinstsiter [list FAILNULL 1 $a0P1] newwiresiter {}]]
set a0SchF [mkobj schematic [dict create getname SCHEMATIC1 pagecount 1 \
        newpagesiter [list ENDIT 1 $a0PgF]]]
set a0DsnF [mkobj design [dict create getname A0F.DSN getrootname ROOT \
        newviewsiter [list ENDIT 1 $a0SchF] newflatnetsiter {} hasroot 0]]
set ::gActiveDesign $a0DsnF
array unset ::gLive
lassign [parse [::ccbx::parts]] st fields recs notes
ok "a REAL failed advance still degrades" {[hasflag $st degraded]}
ok "...and still names the advance"       {[string match "*NextPartInst*" $notes]}
ok "...keeping the rows it did get"       {[llength $recs] == 1}

# (c) A real failure on the FIRST advance of the driving iterator must still
# RAISE -- "ok, 0 rows" there is indistinguishable from an empty design.
set a0DsnD [mkobj design [dict create getname A0D.DSN getrootname ROOT \
        newviewsiter [list FAILNULL 0 $a0Sch] newflatnetsiter {} hasroot 0]]
set ::gActiveDesign $a0DsnD
array unset ::gLive
ok "a real FIRST-advance failure raises"  {[catch {::ccbx::parts}] == 1}

# (d) ...but a design that is genuinely EMPTY ends on its first advance with
# code 1022, and that is `end`, not a failure: ok, 0 rows, no raise.
set a0DsnE [mkobj design [dict create getname A0E.DSN getrootname ROOT \
        newviewsiter [list ENDIT 0 $a0Sch] newflatnetsiter {} hasroot 0]]
set ::gActiveDesign $a0DsnE
array unset ::gLive
set a0Rc [catch {::ccbx::parts} a0Res]
ok "an empty design does NOT raise"       {$a0Rc == 0}
if {$a0Rc == 0} {
    lassign [parse $a0Res] st fields recs notes
    ok "...it is ok with 0 rows"          {$st eq "ok" && [llength $recs] == 0}
} else {
    ok "...it is ok with 0 rows"          {0}
}

# (e) A build with NO Code accessor must still work, via the message fallback.
set ::gNoCode 1
set ::gActiveDesign $a0Dsn
array unset ::gLive
lassign [parse [::ccbx::parts]] st fields recs notes
ok "no Code accessor -> message fallback" {$st eq "ok"}
ok "...still returns every row"           {[llength $recs] == 2}
# ...and the fallback must not swallow a real failure either.
set ::gActiveDesign $a0DsnF
array unset ::gLive
lassign [parse [::ccbx::parts]] st fields recs notes
ok "...and a real failure still degrades" {[hasflag $st degraded]}
set ::gNoCode 0

puts "TEST 24: a getter cannot fail an ITERATOR any more"
# The shape that produced hundreds of wrong notes on a real query: the pins walk handed
# DboPortInst_sGetNetName the SAME DboState its pin iterator was using.  An
# unconnected pin made that getter write OK=0/Code 1043 -- and because NextPin
# writes NOTHING at exhaustion (NOWRITE here, measured live), ::ccbx::next then
# read the getter's leftover and reported the ADVANCE as failed, quoting an
# error about net connectivity that had nothing to do with it.
set a0PinX [mkobj pin [dict create getpinname 2 getpinnumber 2 net ""]]
set a0PU [mkobj part [dict create getreferencedesignator A0UNC \
        getpartvalue V getpcbfootprint FP typestring PART_INST \
        getsourcelibname L getsourcepartname P x 0 y 0 rot 0 \
        newpinsiter [list NOWRITE $a0Pin1 $a0PinX]]]
set a0PgU [mkobj page [dict create getname PAGE1 \
        newpartinstsiter [list ENDIT 1 $a0PU] newwiresiter {}]]
set a0SchU [mkobj schematic [dict create getname SCHEMATIC1 pagecount 1 \
        newpagesiter [list ENDIT 1 $a0PgU]]]
set a0DsnU [mkobj design [dict create getname A0U.DSN getrootname ROOT \
        newviewsiter [list ENDIT 1 $a0SchU] newflatnetsiter {} hasroot 0]]
set ::gActiveDesign $a0DsnU
array unset ::gLive
lassign [parse [::ccbx::pins]] st fields recs notes
ok "an unconnected pin does not fail the walk" {$st eq "ok"}
ok "...both pins are still reported"      {[llength $recs] == 2}
ok "...the connected one keeps its net"   {[lindex $recs 0 6] eq "VDD"}
ok "...the unconnected one reads empty"   {[lindex $recs 1 6] eq ""}
ok "...and NO note blames NextPin"        {![string match "*NextPin*" $notes]}
ok "...and no ORDBDLL-1043 is quoted"     {![string match "*1043*" $notes]}

# Same shape through netparts, which walks pins far more often than pins does.
npQ Q_NET VDD
array unset ::gLive
lassign [parse [::ccbx::netparts]] st fields recs notes
ok "netparts is clean on the same design" {$st eq "ok"}
ok "...and still counts the one part"     {[llength $recs] == 1 && [lindex $recs 0 3] == 1}
npQ

puts "TEST 25: the getter state outlives every loop that uses it"
# The bug this catches was introduced BY the fix for the NextPin misreport
# described at the NOWRITE stub above.
# ::ccbx::gstate is first called inside the innermost PIN loop, so deferring its
# delete put its token AFTER the pin iterator's -- and `::ccbx::release $lTokN`
# discards every cleanup from a token onwards, so it freed the getter state at
# the end of the FIRST part.  The next part then handed a DELETED C++ object to
# a getter.  In Capture that is a use-after-free (a crash, not a Tcl error); a
# stubbed `-delete` leaves the object's proc callable, so nothing noticed.
#
# The fixture needs MORE THAN ONE part, because with one part the premature
# free happens on the way out and looks identical to correct cleanup.
set a0PA [a0Part A0M1 [list $a0Pin1 $a0Pin2]]
set a0PB [a0Part A0M2 [list $a0Pin1 $a0Pin2]]
set a0PC [a0Part A0M3 [list $a0Pin1 $a0Pin2]]
set a0PgM [mkobj page [dict create getname PAGE1 \
        newpartinstsiter [list ENDIT 3 $a0PA] newwiresiter {}]]
set a0SchM [mkobj schematic [dict create getname SCHEMATIC1 pagecount 1 \
        newpagesiter [list ENDIT 1 $a0PgM]]]
set a0DsnM [mkobj design [dict create getname A0M.DSN getrootname ROOT \
        newviewsiter [list ENDIT 1 $a0SchM] newflatnetsiter {} hasroot 0]]
set ::gActiveDesign $a0DsnM
array unset ::gLive
array unset ::gStateFreed
set ::gStateUAF 0
lassign [parse [::ccbx::pins]] st fields recs notes
ok "multi-part pins walk is ok"           {$st eq "ok"}
ok "...all 6 pins reported"               {[llength $recs] == 6}
ok "★ NO DboState used after it was freed" {$::gStateUAF == 0}
ok "...and nothing is left live"          {[array size ::gLive] == 0}
# Every state the library allocated must be freed EXACTLY once -- never twice,
# which in Capture is the same class of crash from the other direction.
set a0Twice [list]
foreach k [array names ::gStateFreed] {
    if {$::gStateFreed($k) > 1} { lappend a0Twice $k }
}
ok "...and no DboState freed twice"       {![llength $a0Twice]}

set ::gActiveDesign $a0Save
array unset ::gLive
array unset ::gStateFreed
set ::gStateUAF 0

# ---------------------------------------------------------------------------
# TEST 26: ::ccbp::designinfo -- a FAILED iterator advance must not read as an
# EMPTY DESIGN.
#
# THIS IS THE SAME DEFECT ::ccbx::next WAS WRITTEN FOR (TEST 21), in
# the OTHER file. capbridge_caparray.tcl is deployed on its own -- a client can
# ship it beside capbridge.tcl without capbridge_lib.tcl -- so it cannot call
# ::ccbx::next and carries its own
# ::ccbp::_next. Two copies of one rule drift apart unless both are tested, and
# this suite is the only place with a DboState-aware stub, so the second copy
# is tested here.
#
# WHY IT MATTERS MORE THERE THAN HERE. In this library a failed advance costs
# rows in a report a human reads. In the generator it feeds three guards:
#   * "pages 0 / parts 0" is what a client reads as
#     "brand-new empty design, safe to clear and save over";
#   * the page list is the "page already exists" check;
#   * the part list is the "refdes already used in design" check and the
#     auto-numbering high-water mark.
# A first advance that fails made all three pass on an answer nobody read.
#
# The stub does the whole job already: FAILNULL is NULL with OK=0 / Code 9999
# (a genuine failure) and ENDIT is NULL with OK=0 / Code 1022 (this build's
# NORMAL exhaustion, measured live 2026-08-03). Keeping both is the point --
# a fix that reads OK=0 as failure would turn every real design into an error,
# and TEST 26b is what would catch that.
set CAPGEN [file join [file dirname [info script]] .. capbridge_caparray.tcl]
if {[info exists ::env(CAPBRIDGE_CAPARRAY)]} { set CAPGEN $::env(CAPBRIDGE_CAPARRAY) }
puts "generator under test: $CAPGEN"
source $CAPGEN

proc capDesign {pPagesIter} {
    set lSch [mkobj schematic [dict create getname SCHEMATIC1 newpagesiter $pPagesIter]]
    return [mkobj design [dict create getname C:/X/TEST.DSN getrootschematic $lSch]]
}
proc capPage {pName pPartsIter} {
    return [mkobj page [dict create getname $pName newpartinstsiter $pPartsIter]]
}

set capSave $::gActiveDesign

puts "\nTEST 26a: the FIRST NextPage returns NULL with OK=0 (observed 2026-08-01)"
set ::gActiveDesign [capDesign [list FAILNULL 0 {}]]
set capR [::ccbp::designinfo]
ok "it does NOT answer 'pages 0'"      {![string match "*pages 0*" $capR]}
ok "...it reports ERR instead"         {[string match "ERR*" $capR]}
ok "...and names the advance"          {[string match "*NextPage*" $capR]}
ok "...and says I COULD NOT LOOK"      {[string match "*COULD NOT LOOK*" $capR]}

puts "\nTEST 26b: REGRESSION -- a genuinely EMPTY design is still a clean zero"
# OK=0 with Code 1022 is how THIS build ends every container walk. If the fix
# read OK alone, every real design would report a failed scan instead.
set ::gActiveDesign [capDesign [list ENDIT 0 {}]]
set capR [::ccbp::designinfo]
ok "no ERR for an empty design"        {![string match "ERR*" $capR]}
ok "...pages 0"                        {[string match "*pages 0*" $capR]}
ok "...parts 0"                        {[string match "*parts 0*" $capR]}

puts "\nTEST 26c: REGRESSION -- a populated design is still counted, refdes and all"
set capInst [mkobj partinst [dict create getreferencedesignator BLK1_C12]]
set capPg   [capPage PAGE1 [list ENDIT 3 $capInst]]
set ::gActiveDesign [capDesign [list ENDIT 2 $capPg]]
set capR [::ccbp::designinfo]
ok "pages 2"                           {[string match "*pages 2*" $capR]}
ok "parts 6"                           {[string match "*parts 6*" $capR]}
ok "max BLK1_C 12"                     {[string match "*max BLK1_C 12*" $capR]}

puts "\nTEST 26d: a PART scan that fails is not 'parts 0' either"
set ::gActiveDesign [capDesign [list ENDIT 1 [capPage PAGE1 [list FAILNULL 0 {}]]]]
set capR [::ccbp::designinfo]
ok "it does NOT answer 'parts 0'"      {![string match "*parts 0*" $capR]}
ok "...it reports ERR"                 {[string match "ERR*" $capR]}
ok "...and names NextPartInst"         {[string match "*NextPartInst*" $capR]}

puts "\nTEST 26e: hitting the scan CAP is reported, not truncated to 'pages 500'"
# A cap is a runaway guard, not a quota. Silently stopping at it hands the
# guards a page list that is short for a reason the caller never hears about.
set ::gInfCalls 0
set ::gActiveDesign [capDesign [list INF [capPage PAGE1 {}]]]
set capR [::ccbp::designinfo]
ok "it does NOT answer 'pages 500'"    {![string match "*pages 500*" $capR]}
ok "...it reports ERR"                 {[string match "ERR*" $capR]}
ok "...and says the answer is INCOMPLETE" {[string match "*INCOMPLETE*" $capR]}
ok "...having advanced cap+1 times"    {$::gInfCalls == 501}

puts "\nTEST 26f: EXACTLY the cap is a normal end, not a cap hit"
# The loop runs to cap+1 on purpose: a design with exactly MAXPAGES pages must
# still come back clean, or the guard would false-alarm on a legal design.
set ::gActiveDesign [capDesign [list ENDIT 500 [capPage PAGE1 {}]]]
set capR [::ccbp::designinfo]
ok "500 pages, no ERR"                 {![string match "ERR*" $capR] && [string match "*pages 500*" $capR]}

puts "\nTEST 26g: ::ccbp::_next outcomes, including a build with no Code accessor"
# Guarded the way haveView guards the ports blocks. Pointed at a generator that
# predates the fix, the six assertions below raise `invalid command name` and
# take the whole suite down with them -- hiding the 26a/26d/26e failures that
# are the actual finding. One clean failure reports it instead.
ok "the generator carries ::ccbp::_next" {[llength [info procs ::ccbp::_next]]}
if {[llength [info procs ::ccbp::_next]]} {
set capSt [mkstate 1]
set capIt [mkiter [list ENDIT 1 $capInst]]
set capO [::ccbp::_next $capIt NextPage $capSt capOc]
ok "a real object -> item"             {$capOc eq "item"}
set capO [::ccbp::_next $capIt NextPage $capSt capOc]
ok "NULL + OK=0 + Code 1022 -> end"    {$capOc eq "end"}
set capSt [mkstate 1]
set capIt [mkiter [list FAILNULL 0 {}]]
set capO [::ccbp::_next $capIt NextPage $capSt capOc]
ok "NULL + OK=0 + Code 9999 -> fail"   {$capOc eq "fail"}
ok "...and ITERERR names the advance"  {[string match "*NextPage*" $::ccbp::ITERERR]}
set ::gNoCode 1
set capSt [mkstate 1] ; set capIt [mkiter [list ENDIT 0 {}]]
set capO [::ccbp::_next $capIt NextPage $capSt capOc]
ok "no Code accessor: 1022 message still reads as end" {$capOc eq "end"}
set capSt [mkstate 1] ; set capIt [mkiter [list FAILNULL 0 {}]]
set capO [::ccbp::_next $capIt NextPage $capSt capOc]
ok "no Code accessor: a real failure is still fail"    {$capOc eq "fail"}
set ::gNoCode 0
}

set ::gActiveDesign $capSave
array unset ::gLive
array unset ::gStateFreed
set ::gStateUAF 0

puts ""
puts "PASS=$gPass FAIL=$gFail"
exit [expr {$gFail ? 1 : 0}]
