# /////////////////////////////////////////////////////////////////////////////
#  capbridge_lib.tcl - read-only inspection helpers for the Capture Dbo* API.
#
#  The MCP server pushes this file into the Capture session ONCE, and needs no
#  install step inside Capture.  ::ccb::ev evaluates at `uplevel #0`, so
#  redefining these procs is idempotent -- but it is NOT free, which is why the
#  push is no longer per-request:
#
#    (was) prepended to every capture_inspect request .... +0.18 MB/call, forever
#    (now) pushed once per Capture session ............... +0.000 MB/call
#
#  Measured on live Capture 17.2 on 2026-08-01, 20 calls per round, 4 rounds.
#  The cost tracked the PUSH, not the Dbo* work: a request that pushed this file
#  and then called only ::ccbx::version leaked MORE (+0.26..0.31 MB/call) than a
#  full inspect, while a plain `return 1` through the bridge leaked nothing.
#  Re-sourcing ~53 KB that redefines ~40 procs churns Tcl bytecode and literals
#  that are never fully reclaimed.  mcp_server.py now probes ::ccbx::PUSHED_SIG
#  against a sha256 of this file's TEXT and pushes only when it differs, so
#  editing this file still invalidates the cache -- but a Capture restart or an
#  edit here are the only two things that trigger a re-push.
#
#  Wire cost when it does push: ~53 KB on disk becomes ~93 KB percent-encoded
#  (about 1.77x; re-measure rather than trusting this, it drifts as the file
#  grows).
#
#  THERE MUST NEVER BE A TOP-LEVEL `return` IN THIS FILE.  The reason is spelled
#  out at the bottom; it silently disabled every capture_inspect call for the
#  whole first day of this project.
#
#  WHY THIS FILE EXISTS
#  The Capture database API is SWIG-wrapped C++ and four things about it are
#  both non-obvious and unforgiving:
#
#    1. Strings are CString, not Tcl strings.  A getter does NOT return text --
#       it writes into a buffer you allocate and returns a DboState.  Getting
#       this wrong silently yields a DboState handle where you expected a name.
#
#    2. Iterators come in TWO shapes with DIFFERENT termination tests, and
#       using the wrong one is catastrophic rather than merely wrong:
#          object iterators  -> terminate on NULL, BUT SEE BELOW
#          name iterators    -> return a DboState, terminate on [$st Failed]
#       NULL ALONE IS NOT A TERMINATION TEST.  An object iterator's advance
#       also takes a DboState, and NULL means "no more items" only when that
#       state says the call succeeded; otherwise it means the call FAILED.
#       Every advance in this file goes through ::ccbx::next, which keeps the
#       two apart -- reading NULL as "the end" regardless is how a schematic
#       with a provable PAGE1 reported zero pages and `#status ok`.
#       Testing a name iterator with `== 0` never matches (a SWIG handle is a
#       string like _5f3c.._p_DboState), so the loop never ends.  During recon
#       exactly that mistake pinned Capture's single main thread and leaked
#       until most of the machine's memory was gone.  There is no watchdog and
#       no way to cancel it through the bridge; the session was lost.
#
#    3. Every DboTclHelper_sMake* is a raw C++ allocation with no GC, and so is
#       every iterator.  Each has its OWN typed destructor.
#
#    4. Tcl 8.5 has no try/finally, so cleanup written as straight-line code
#       after a loop is skipped entirely by any raised error.  Errors are the
#       NORMAL case while the semantics are still being learnt, so that is the
#       leak path that actually gets taken.
#
#  Two rules follow, and every proc below obeys both:
#
#    * ONE SHARED ITERATION BUDGET.  Every loop -- outer as well as inner --
#      spends from the same counter via ::ccbx::step.  The first cut counted
#      only the innermost loop, so a view iterator that never returned NULL (or
#      whose schematics yielded zero pages) spun forever while allocating a
#      CString per turn: unbounded loop plus unbounded un-GC'd allocation on
#      the single main thread, which is exactly the shape that wedged Capture.
#      A cap cannot make a wrong termination test right, but it converts "wedge
#      Capture forever" into "return a truncated answer".
#
#    * REGISTER EVERY ALLOCATION AT THE POINT OF ALLOCATION.  ::ccbx::defer
#      pushes the exact typed destructor onto a stack; ::ccbx::run unwinds that
#      stack on the error path as well as the normal one.  Per-iteration
#      allocations are released with ::ccbx::release at the end of their own
#      iteration, so the stack does not grow with the size of the design.
#
#  OUTPUT CONTRACT (parsed POSITIONALLY by mcp_server.py):
#      line 1          #status <flag>[,<flag>]   flags: ok | truncated | degraded
#      line 2          #fields <name> <name> ...
#      line 3          #notes <n>
#      lines 4..3+n    one note per line, escaped
#      everything else one record per line, fields joined by \x1f
#
#  \x1f separates fields rather than tab or comma because Capture data
#  legitimately contains both, and rather than a Tcl list because Tcl list
#  quoting is a parsing hazard on the Python side.
#
#  EVERY value emitted here is escaped by ::ccbx::esc, and the reader MUST
#  unescape.  The escape is \\ for a backslash, \n for a newline, \r for a
#  carriage return and \u for \x1f itself.  Without it, ONE field value
#  containing a newline fabricates rows, deletes rows, and can forge the
#  #status line -- a wrong answer stamped success, which is the exact failure
#  class this project exists to prevent.  mcp_server.py's unescape_field() is
#  the other half of this and the two halves must never be changed apart:
#  escaping on one side only corrupts every value containing a backslash.
#  The reader is positional as well (line 1 IS the status line, whatever it
#  says), so a field value that happens to read "#status ok" cannot become one.
#
#  A Tcl error is NOT folded into this contract: it is re-raised after cleanup
#  so ::ccb::ev reports catchCode 1 and mcp_server.py surfaces it as
#  "Tcl error inside Capture" with isError=true.  A half-populated table that
#  says `#status ok` would be worse than an error.  Concretely:
#     * a failure that empties the WHOLE view (the top-level iterator will not
#       open OR ITS FIRST ADVANCE FAILS, the root occurrence cannot be read,
#       the user-action layer does not answer) RAISES -- "ok, 0 rows" is
#       indistinguishable from a design that genuinely has none, and that is
#       the answer people act on.  ::ccbx::iterStop applies this to advances;
#       once rows exist it degrades instead, because throwing away a good
#       partial answer is worse than returning it flagged.
#     * a failure that costs ONE object (this part's pin iterator, this
#       occurrence's children) records a note through ::ccbx::degrade, which
#       sets the `degraded` flag and NAMES what was dropped.  Silently missing
#       rows in an otherwise plausible table are the worst outcome available.
#     * a cleanup failure degrades too.  The typed destructor names in this
#       file have never run against the real SWIG bindings; if one is wrong the
#       leak this machinery exists to close comes back at full rate, and a
#       swallowed `catch` would make that invisible forever.
# /////////////////////////////////////////////////////////////////////////////

namespace eval ::ccbx {
    variable FS  "\x1f"
    variable MAX 5000
    # DboState::Code value that MEANS "there is nothing left", not "I failed".
    #
    # MEASURED live 2026-08-03, Capture 17.2, on a design of about a hundred
    # pages.
    # This build ends EVERY container iteration by writing a FAILED state:
    #     fresh / after a successful advance ... OK=1 Code=0    Msg ''
    #     NextView  at normal exhaustion ....... OK=0 Code=1022 Msg 'ERROR(ORDBDLL-1022): At normal end of iteration'
    #     NextPage  at normal exhaustion ....... OK=0 Code=1022 (same)
    #     NextPartInst at normal exhaustion .... OK=0 Code=1022 (same)
    # ::ccbx::next used to read that as `fail`, so EVERY view degraded on EVERY
    # real design and every note claimed rows were MISSING when none were.  A
    # warning light that is always on is not a warning light.
    #
    # Why the CODE and not the message: `Severity` is 2 for this AND for a real
    # error (ORDBDLL-1043 measured at Severity 2 as well), so severity cannot
    # tell them apart; the message is an English sentence that a service pack
    # can reword. Code is a number and 1022 is documented by its own text as
    # "At normal end of iteration".
    variable ENDCODE 1022
    # A design with 5000 broken parts must not answer with 5000 notes; the
    # first few name the problem and the counter proves the scale.
    variable NOTEMAX 25
    variable mRecs   [list]
    variable mFields ""
    variable mTrunc  0
    variable mBudget 0
    variable mDefer  [list]
    variable mNotes  [list]
    variable mMore   0
    variable mDeg    0
    # Detail from the LAST ::ccbx::next that came back `fail`, so the call site
    # can name the cause without every site re-deriving it.
    variable mIterErr ""
    # A DboState reserved for GETTERS, created on first use per request.  See
    # ::ccbx::gstate -- it exists so that no getter can ever write its outcome
    # into a state that an ITERATOR is also using.
    variable mGState ""
    # Every cleanup command this file can issue.  Kept as data so `what=summary`
    # can answer the question no offline test can: do these names EXIST in this
    # build?  SWIG generates them from the C++ class names, so one wrong guess
    # here is a silent unbounded leak on every call -- and `info commands`
    # settles it in one round trip, before anything has been allocated.
    #
    # PROVENANCE, and it is NOT uniform across this list.  The live pre-flight
    # on 2026-08-01 reported cleanup_commands_missing = none, but that run
    # covered the names as they stood THEN.  The three page net-symbol
    # destructors on the last two lines were added with what=ports afterwards
    # and have NEVER been checked against a live build -- they are SWIG's
    # expected spelling of the iterator class names api_index.json lists
    # (DboPagePortsIter, DboPageGlobalsIter, DboPageOffPageConnectorsIter),
    # which is a derivation, not a measurement.  Re-run what=summary on a live
    # session before trusting the whole list again; the counts quoted in the
    # README and the cookbook predate these three and are now low.
    variable DTORS {
        delete_DboSessionDesignsIter delete_DboSessionLibsIter
        delete_DboLibViewsIter delete_DboSchematicPagesIter
        delete_DboPagePartInstsIter delete_DboPageWiresIter
        delete_DboPartInstPinsIter delete_DboWireAliasesIter
        delete_DboDesignFlatNetsIter delete_DboEffectivePropsIter
        delete_DboOccurrenceChildrenIter delete_DboLibPackagesIter
        delete_DboLibPartsIter delete_DboSession
        delete_DboPagePortsIter delete_DboPageGlobalsIter
        delete_DboPageOffPageConnectorsIter
        DboTclHelper_sReleaseAllCreatedPtrs
    }
}

# --- output accumulation ---------------------------------------------------
proc ::ccbx::begin {pFields} {
    variable MAX
    variable mRecs
    variable mFields
    variable mTrunc
    variable mBudget
    variable mDefer
    variable mNotes
    variable mMore
    variable mDeg
    variable mIterErr
    variable mGState
    # Cleared, not reused: the handle from the previous request was deleted by
    # that request's unwind, and a stale one would be a use-after-free.
    set mGState ""
    set mRecs   [list]
    set mFields $pFields
    set mTrunc  0
    set mDefer  [list]
    set mNotes  [list]
    set mMore   0
    set mDeg    0
    set mIterErr ""
    # A cap of 0 would report "truncated, 0 rows" for every design, which reads
    # as "the design is empty" rather than "you asked for no work".
    set mBudget [expr {$MAX < 1 ? 1 : $MAX}]
}

# Escape the two framing separators, and the escape character itself, so that a
# value can never manufacture a record boundary or a header line.  Capture text
# fields are user-entered and CAN hold a newline (a multi-line property value),
# and \x1f is not reserved anywhere in the database -- neither separator is
# safe to assume absent, which is the same reasoning the file header already
# applies to tab and comma.  mcp_server.py's unescape_field() reverses exactly
# this map; the pair is a single contract.
proc ::ccbx::esc {pVal} {
    return [string map [list "\\" "\\\\" "\n" "\\n" "\r" "\\r" "\x1f" "\\u"] $pVal]
}

# One line of diagnostic text, safe to put in a note: collapse the newlines a
# Tcl error message carries so a note stays one line even before escaping, and
# bound the length so a 4 KB SWIG complaint cannot crowd out the table.
proc ::ccbx::brief {pText} {
    set lT [string map [list "\n" " " "\r" " "] $pText]
    if {[string length $lT] > 200} { set lT "[string range $lT 0 199]..." }
    return $lT
}

# An informational note: something the caller needs in order to read the table
# correctly (why it is empty), but nothing was lost.  Does NOT set `degraded`.
proc ::ccbx::note {pText} {
    variable mNotes
    variable mMore
    variable NOTEMAX
    if {[lsearch -exact $mNotes $pText] >= 0} { return }
    if {[llength $mNotes] >= $NOTEMAX} { incr mMore ; return }
    lappend mNotes $pText
}

# A DEGRADATION: a caught failure that cost the answer something -- a dropped
# object, a blank column, a destructor that did not run.  Sets the `degraded`
# flag so the reply can never be read as a complete `ok` table, and mirrors the
# text into Capture's Session Log, which is the only record that survives the
# request and the only place a wrong destructor name can be seen at all.
proc ::ccbx::degrade {pText} {
    variable mDeg
    set mDeg 1
    ::ccbx::note $pText
    ::ccbx::log $pText
}

# ::ccb::log is capbridge.tcl's Session Log writer.  It is deliberately a soft
# dependency: this library is also sourced by mock/lib_test.tcl and by anyone
# reading it in a bare tclsh, where ::ccb does not exist.
proc ::ccbx::log {pText} {
    catch {::ccb::log "capbridge_lib: $pText"}
}

proc ::ccbx::rec {args} {
    variable mRecs
    variable FS
    set lOut [list]
    foreach lV $args { lappend lOut [::ccbx::esc $lV] }
    lappend mRecs [join $lOut $FS]
}

proc ::ccbx::trunc {} {
    variable mTrunc
    set mTrunc 1
}

# Spend one unit of the shared iteration budget.  Returns 1 while there is
# budget left, 0 once it is gone (and flags the answer truncated).  EVERY loop
# in this file is written `while {[::ccbx::step]} { ... }` so that the total
# number of iterator advances across all nesting levels is bounded by MAX --
# not MAX per innermost loop, and certainly not unbounded in the outer ones.
proc ::ccbx::step {} {
    variable mBudget
    variable mTrunc
    if {[incr mBudget -1] < 0} {
        set mTrunc 1
        return 0
    }
    return 1
}

# --- object-iterator advance -----------------------------------------------
# EVERY object iterator in this file advances through here.
#
# `NextThing` takes a DboState OUT parameter.  Every call site in this file
# passed one and then NEVER READ IT, so a NULL return meant BOTH "no more
# items" and "the call failed" -- and the second one rendered as `#status ok`
# with zero rows.  That is the same shape as the activeDesign bug this library
# exists to close, and it was observed directly on 2026-08-01 before the
# session was lost: DboSchematic::NewPagesIter returned an iterator whose FIRST
# NextPage gave NULL with [$st OK] == 0, on a design whose PAGE1 was provably
# present in the saved bytes.
#
# Returns the object, or "" to stop the loop.  pOutcomeVar, in the CALLER's
# scope, is set to exactly one of:
#     item - a real object, keep going
#     end  - NULL and the status is OK: the iterator is genuinely exhausted
#     fail - NULL and the status is NOT OK
#
# IT DOES NOT CATCH.  A Tcl-level raise from the advance -- wrong arity, an
# invalid command name, a SWIG type error -- is a BUG IN THIS FILE, not a
# condition of the design, and it propagates so ::ccbx::run re-raises it after
# cleanup.  Swallowing it here is the exact mistake that cost this project a
# day: GetNet was called without its status argument, SWIG raised on arity, a
# catch absorbed it, and EVERY object read back NULL -- including a part pin
# that was demonstrably connected.  A malformed call must be loud.  The two
# sites that genuinely have to survive a raise (what=summary, which is the
# triage call, and the hierarchy walk, where one bad subtree must not take the
# tree) keep their OWN catch around this call, exactly as they did before.
#
# `end` and `fail` are the two answers this proc exists to keep apart.  The
# THIRD state -- ::ccbx::step's truncation -- is deliberately not expressible
# here: a truncated walk stops before it ever calls this, so a truncated answer
# can never be mistaken for either an exhausted or a failed one.
#
# TWO ASSUMPTIONS, NEITHER MEASURED (Capture was not running when this was
# written), both chosen so that being wrong is loud rather than silent:
#   1. A Dbo* call writes ITS OWN outcome into the DboState it is handed.  The
#      state is shared across a whole view here, so if the real API instead
#      leaves a stale not-OK value behind, a later advance inherits it and the
#      view reports a degrade it should not.  That is a false alarm, which is
#      recoverable; the reverse default -- ignoring the state, as before --
#      is the silent wrong answer.
#
#      THE SHARP EDGE OF THIS, AND IT LANDS ON what=ports.  If the state is
#      STICKY, the FIRST failure anywhere in the view poisons it, and from that
#      point every net symbol's GetWire/GetNet is read as "did not answer".
#      Every `attached` cell after the first failure collapses from NO to
#      unknown -- and NO is the single answer that view exists to produce, the
#      floating-port finding a human had to catch from a screenshot.  The view
#      does not go silent (each affected symbol still files its own degrade
#      note, so the answer is loud), but it stops being useful.
#      REPRODUCED OFFLINE by making the stub's DboState sticky; see the
#      sticky-state case in mock/lib_test.tcl.  WHETHER THE REAL API IS STICKY
#      IS UNMEASURED.  It is cheap to settle on a live session: run what=ports
#      on a page with one known-bad symbol followed by known-good ones, and see
#      whether the good ones come back NO/wire or all unknown.  If they are all
#      unknown, this assumption is wrong and ::ccbx::next must reset the state
#      before each call rather than trusting the callee to overwrite it.
#   2. Running out of items is a SUCCESS, so exhaustion leaves the state OK.
#      If this build instead marks exhaustion not-OK, every view would degrade.
#      Whether that is so is the first thing to check on a live session (the
#      ENDCODE measurement above answers it for 17.2).
# A DboState that cannot be interrogated at all is treated as OK: inventing a
# failure out of a missing accessor would be its own wrong answer, and "NULL
# means end" is the conservative reading.
proc ::ccbx::next {pIt pMethod pStatus pOutcomeVar} {
    variable mIterErr
    variable ENDCODE
    upvar 1 $pOutcomeVar lOut
    set lObj [$pIt $pMethod $pStatus]
    if {$lObj ne "NULL" && $lObj ne ""} {
        set lOut item
        return $lObj
    }
    set lOk 1
    if {[catch {set lOk [$pStatus OK]}]} { set lOk 1 }
    if {$lOk == 1} {
        set lOut end
        set mIterErr ""
        return ""
    }

    # NULL *and* a not-OK state.  Assumption 2 above said that combination
    # means the call failed -- on THIS build it usually does not.  It is how
    # every container iterator here reports NORMAL EXHAUSTION: OK=0 with
    # Code 1022, "At normal end of iteration" (see ENDCODE for the measurement).
    #
    # WHY READING A POSSIBLY-STALE CODE IS SOUND HERE, since the getter-state
    # measurement below (see ::ccbx::gstate) showed the MESSAGE on a failed
    # advance can be left over from an earlier call:
    #   * a SUCCESSFUL advance resets the state to OK=1 / Code=0 (measured), so
    #     a code can never survive across an advance that returned an object;
    #   * the three container advances WRITE their outcome at exhaustion
    #     (measured), so when they report 1022 it is theirs;
    #   * NextPin is the one advance measured NOT to write at exhaustion -- and
    #     a pin loop is always entered right after a successful NextPartInst,
    #     which just set Code=0, so a pin loop's state cannot be holding 1022.
    # RESIDUAL, stated rather than hidden: an advance that genuinely fails,
    # writes NOTHING, and runs on a state still holding 1022 would be read as
    # end-of-data and would truncate silently.  No such advance has been
    # observed -- the ones that fail do write -- but it is not proven absent.
    set lCode ""
    catch {set lCode [$pStatus Code]}
    if {[string is integer -strict $lCode] && $lCode == $ENDCODE} {
        set lOut end
        set mIterErr ""
        return ""
    }
    # Fallback for a build with no Code accessor: the message still says it.
    # Kept narrow on purpose -- it must not swallow a real failure.
    if {![string is integer -strict $lCode]} {
        set lPeek ""
        catch {
            set lB [::ccbx::buf]
            $pStatus Message $lB
            set lPeek [::ccbx::gs $lB]
        }
        if {[string match "*ORDBDLL-$ENDCODE*" $lPeek]
            || [string match "*At normal end of iteration*" $lPeek]} {
            set lOut end
            set mIterErr ""
            return ""
        }
    }

    set lOut fail
    # Diagnostic only, and deliberately NOT ::ccbx::str1: this is already the
    # failure path, and str1 would degrade a second time just because this
    # build does not expose DboState::Message the way the app note shows it.
    set lMsg ""
    catch {
        set lB [::ccbx::buf]
        $pStatus Message $lB
        set lMsg [::ccbx::gs $lB]
    }
    if {$lMsg ne ""} { set lMsg ", Message: [::ccbx::brief $lMsg]" }
    set mIterErr "$pMethod returned NULL but its DboState says the call did NOT\
                  succeed (OK=$lOk$lMsg)"
    return ""
}

# Deal with a `fail` outcome from ::ccbx::next.
#
# pScope is `view` for the iterator that DRIVES the whole answer, `object` for
# one that costs a single object's worth of rows.  This is the header's
# whole-view / per-object split, applied to advances instead of only to
# iterator creation:
#   * a view-scope failure that has produced NO ROWS AT ALL raises.  "ok, 0
#     rows" from the driving iterator is indistinguishable from a design that
#     genuinely has none, and it is the answer people act on.
#   * once rows exist, throwing them away is worse than returning them
#     flagged, so the walk degrades and names where it stopped.
#   * a per-object failure always degrades and names the object, because a
#     silently absent object looks exactly like an object with nothing in it.
proc ::ccbx::iterStop {pScope pMethod pWhere} {
    variable mRecs
    variable mIterErr
    set lDetail [expr {$mIterErr eq "" ? "no detail available" : $mIterErr}]
    if {$pScope eq "view" && ![llength $mRecs]} {
        error "$pMethod failed on $pWhere and this view has NO rows: $lDetail\n\
               The iterator was given a DboState and that state reports the\
               advance did not succeed, so this is \"I COULD NOT LOOK\", NOT\
               \"there is nothing there\". Those are different answers, and\
               reporting the first one as an empty table is the exact failure\
               this library exists to prevent. Check the design is expanded and\
               the page is open, then read what=summary."
    }
    ::ccbx::degrade "$pMethod stopped early on $pWhere: its DboState reports the\
                     advance did not succeed, so the remaining rows there are\
                     MISSING (this is not the same as reaching the end) --\
                     $lDetail"
}

proc ::ccbx::finish {} {
    variable mRecs
    variable mFields
    variable mTrunc
    variable mNotes
    variable mMore
    variable mDeg
    set lNotes $mNotes
    if {$mMore > 0} {
        lappend lNotes "$mMore further failure(s) of the kinds above were not listed"
    }
    set lFlags [list]
    if {$mTrunc} { lappend lFlags truncated }
    if {$mDeg}   { lappend lFlags degraded }
    if {![llength $lFlags]} { set lFlags [list ok] }

    # Positional, in this exact order -- the reader counts lines rather than
    # pattern-matching them, so nothing a value contains can impersonate a
    # header.  The note COUNT is what makes the note block unspoofable: without
    # it a record whose first field began "#notes" would end the block early.
    set lOut "#status [join $lFlags ,]\n#fields $mFields\n#notes [llength $lNotes]"
    foreach lN $lNotes { append lOut "\n[::ccbx::esc $lN]" }
    if {[llength $mRecs]} { append lOut "\n[join $mRecs \n]" }
    return $lOut
}

# --- deferred cleanup ------------------------------------------------------
# Push a cleanup command; returns a token identifying it.  Call this on the
# line that allocates, never later: everything between the allocation and the
# push is a window in which an error leaks the object for the life of the
# Capture process.
proc ::ccbx::defer {pCmd} {
    variable mDefer
    lappend mDefer $pCmd
    return [llength $mDefer]
}

# Run and DISCARD every cleanup from pTok onwards, most recent first.  Used at
# the end of each loop iteration so a per-page iterator is freed on the spot
# instead of being held until the whole design has been walked -- and discarded
# rather than merely run, so the final unwind cannot double-delete it (a
# double delete of a C++ object is a crash, not a catchable Tcl error).
#
# A cleanup that FAILS is reported, never swallowed.  A wrong name raises
# `invalid command name delete_Dbo...` -- so
# a bare `catch` here would hide the one failure that matters most: the leak
# this whole machinery exists to close, coming back at full rate, on every
# call, with `#status ok` and nothing in the Session Log.  Cleanup continues
# past a failure (the remaining objects still have to be freed), but the answer
# is marked degraded and the failing command is named.
proc ::ccbx::release {pTok} {
    variable mDefer
    set lIdx [expr {$pTok - 1}]
    for {set i [expr {[llength $mDefer] - 1}]} {$i >= $lIdx} {incr i -1} {
        set lCmd [lindex $mDefer $i]
        if {[catch {uplevel #0 $lCmd} lErr]} {
            ::ccbx::degrade "CLEANUP FAILED: [lindex $lCmd 0] -- [::ccbx::brief $lErr]\
                             (this object was NOT freed; if the destructor name is\
                             wrong, every call leaks)"
        }
    }
    set mDefer [lrange $mDefer 0 [expr {$lIdx - 1}]]
}

proc ::ccbx::unwind {} {
    variable mGState
    ::ccbx::release 1
    # The getter state is owned by the REQUEST, not by any loop -- see
    # ::ccbx::gstate for why it must not be in the defer list at all.  Freed
    # here, after every loop-scoped token is already gone, and cleared so a
    # later request cannot resurrect a deleted handle.
    if {$mGState ne ""} {
        if {[catch {$mGState -delete} lErr]} {
            ::ccbx::degrade "CLEANUP FAILED: getter DboState --\
                             [::ccbx::brief $lErr] (it was NOT freed)"
        }
        set mGState ""
    }
    # Decode-then-release: sReleaseAllCreatedPtrs invalidates every sMake*
    # allocation at once, so it must run AFTER all text has been pulled out
    # into plain Tcl strings (which rec/join already did) and after the typed
    # iterator destructors above.
    #
    # KNOWN HAZARD, deliberately accepted: this frees every outstanding
    # DboTclHelper allocation in the whole interpreter, including CStrings held
    # by the user's own scripts and by any other request running concurrently.
    # Nothing in this project serialises bridge requests, so two overlapping
    # capture_inspect calls can free each other's live pointers.  The fix
    # belongs in the server (one request at a time), not here.
    if {[catch {DboTclHelper_sReleaseAllCreatedPtrs} lErr]} {
        ::ccbx::degrade "CLEANUP FAILED: DboTclHelper_sReleaseAllCreatedPtrs --\
                         [::ccbx::brief $lErr] (every CString allocated by this\
                         request is still held)"
    }
}

# The only way a view proc should be entered.  Guarantees that the deferred
# destructors run whether the body returns, exits early, or raises.
#
# catch codes: 0 = ran to the end, 2 = the body used `return` as an early exit
# (an empty design, no active view).  Both mean "emit what we have".  Only a
# real error (1) is re-raised, and it is re-raised with its original options
# dict so the errorInfo stack survives.
proc ::ccbx::run {pFields pBody} {
    ::ccbx::begin $pFields
    set lRc [catch {uplevel 1 $pBody} lErr lOpts]
    ::ccbx::unwind
    if {$lRc == 1} { return -options $lOpts $lErr }
    return [::ccbx::finish]
}

# --- marshalling shorthand -------------------------------------------------
# cs  : Tcl string -> CString (INPUT).
# buf : empty CString OUT-parameter for a getter to fill.
# gs  : CString -> Tcl string.
proc ::ccbx::cs   {pVal} { return [DboTclHelper_sMakeCString $pVal] }
proc ::ccbx::buf  {}     { return [DboTclHelper_sMakeCString] }
proc ::ccbx::gs   {pC}   { return [DboTclHelper_sGetConstCharPtr $pC] }

# Read one optional scalar into a cell, recording a failure instead of hiding
# it.  Use this wherever an empty cell would be READ AS A VALUE: an empty net
# name says "this pin is unconnected", a missing HasChildren says "this block
# is a leaf".  The plain `catch {set lX ...}` calls left in this file are the
# ones where the cell is a coordinate, an id or a rotation -- there an empty
# cell is visibly empty and cannot be mistaken for a measurement, and noting
# every one of them would bury the notes that matter.
proc ::ccbx::opt {pWhat pScript} {
    if {[catch {uplevel 1 $pScript} lRes]} {
        ::ccbx::degrade "$pWhat failed, cell left empty -- [::ccbx::brief $lRes]"
        return ""
    }
    return $lRes
}

# Call a zero-argument user-action command that reports GUI state.  A raise
# from one of these is not "the answer is empty", it is "the user-action layer
# did not answer", which is a whole-view failure and propagates.
proc ::ccbx::userAction {pCmd} {
    if {[catch {$pCmd} lRes]} {
        error "$pCmd failed: $lRes\n\
               This is the user-action layer, not the database API.\
               If it is unavailable the GUI-state views (selection, props)\
               cannot be answered at all -- they are NOT empty."
    }
    return $lRes
}

# Read one string property off an object in a single step.  This is the call
# that people get wrong: `set v [$obj GetName]` returns a DboState, not text.
#
# A failure here still yields "" -- callers (notably ::ccbx::selection) use the
# empty string as a signal and a raise would take out a whole table for one bad
# cell -- but it is RECORDED.  An empty cell that means "the getter threw" and
# an empty cell that means "this property is blank" are different answers, and
# before this the reply could not tell them apart.
proc ::ccbx::str1 {pObj pMethod} {
    set lB [::ccbx::buf]
    if {[catch {$pObj $pMethod $lB} lErr]} {
        ::ccbx::degrade "$pMethod failed, cell left empty -- [::ccbx::brief $lErr]"
        return ""
    }
    return [::ccbx::gs $lB]
}

# A DboState whose deletion is already registered.
proc ::ccbx::state {} {
    set lSt [DboState]
    ::ccbx::defer [list $lSt -delete]
    return $lSt
}

# THE GETTER STATE.  Every getter that takes a DboState must be handed THIS
# one, never the state an iterator is walking with.
#
# Measured live 2026-08-03: `DboPortInst_sGetNetName` on an
# unconnected pin writes OK=0 / Code 1043 into the state it is given.  The pins
# and netparts views were handing it the SAME state their pin iterator used, so
# an unconnected pin left the iteration state failed -- and because NextPin does
# not write at exhaustion, ::ccbx::next then read that leftover and reported the
# ADVANCE as failed, quoting an error about net connectivity that had nothing to
# do with it.  On one real query that produced hundreds of notes, every one of
# them wrong, on an answer that was afterwards proven complete.
#
# The general rule this encodes: a getter's outcome is about the getter.  It
# must never be readable as an iterator's outcome.  Lazily created so a view
# that calls no getter allocates nothing; deletion is registered on creation.
# ★ ITS CLEANUP IS DELIBERATELY *NOT* REGISTERED WITH ::ccbx::defer, and that
# is a correctness requirement, not a style choice.
#
# ::ccbx::release runs and DISCARDS every deferred cleanup from a token onwards.
# The first version of this proc deferred the delete on first use -- and first
# use is inside the innermost pin loop, so its token landed AFTER the pin
# iterator's.  `::ccbx::release $lTokN` at the end of that part therefore freed
# the getter state too, while mGState still pointed at it; the next part then
# handed a DELETED C++ object to a getter.  A use-after-free is a crash in
# Capture, not a catchable Tcl error, and the stub cannot see it because a
# stubbed `-delete` leaves the object's Tcl proc callable.
#
# So this object is owned by the REQUEST, and ::ccbx::unwind frees it once,
# after every loop-scoped token has already been released.
proc ::ccbx::gstate {} {
    variable mGState
    if {$mGState eq ""} { set mGState [DboState] }
    return $mGState
}

# --- SWIG enum globals -----------------------------------------------------
# $::IterDefs_SCHEMATICS and $::IterDefs_INSTS are SWIG enum globals from
# orDb_Dll_Tcl64.dll.  The app note's own examples use both of them verbatim.
#
# CORRECTED 2026-08-01: this comment used to say api_index.json does not list
# them.  It does.  The index rebuilt on 2026-08-01 carries 576 enumGlobals and
# IterDefs_SCHEMATICS, IterDefs_INSTS, IterDefs_ALL and IterDefs_TOP are all
# among them -- which is what the ::ccbx::newNetSymIter comment at line 1216
# already said, so the file was contradicting itself.
#
# WHAT THE INDEX DOES AND DOES NOT SETTLE.  It is built from this install's
# binaries, so a name appearing there means the symbol exists in the DLL.  It
# does NOT mean the SWIG global is DEFINED IN THE TCL INTERPRETER at the moment
# this proc runs -- that depends on the package being loaded -- and reading an
# undefined Tcl global RAISES rather than returning empty.  So the [info exists]
# guard below stays exactly as it is; it is now guarding a narrower and better
# understood risk, not an unknown one.
#
# Both methods have a documented one-argument overload with
# mode defaulting to ALL (DboLib::NewViewsIter and
# DboInstOccurrence::NewChildrenIter, per the app note), and both call sites
# already skip
# anything whose downcast comes back NULL -- so dropping the filter degrades to
# "iterate everything, keep what casts" instead of failing the whole request.
proc ::ccbx::newViewsIter {pObj pStatus} {
    if {[info exists ::IterDefs_SCHEMATICS]} {
        return [$pObj NewViewsIter $pStatus $::IterDefs_SCHEMATICS]
    }
    return [$pObj NewViewsIter $pStatus]
}

proc ::ccbx::newChildrenIter {pObj pStatus} {
    if {[info exists ::IterDefs_INSTS]} {
        return [$pObj NewChildrenIter $pStatus $::IterDefs_INSTS]
    }
    return [$pObj NewChildrenIter $pStatus]
}

# --- session attach --------------------------------------------------------
# The global holds a RAW pointer; without `DboSession -this` the SWIG wrapper
# has not registered it and object-form method dispatch fails.
proc ::ccbx::session {} {
    if {![info exists ::DboSession_s_pDboSession]} {
        error "no Capture session global (::DboSession_s_pDboSession missing)"
    }
    set lS $::DboSession_s_pDboSession
    catch {DboSession -this $lS}
    return $lS
}

# DboSession::GetActiveDesign IS NOT ENOUGH ON ITS OWN, and this was measured
# against live Capture 17.2 on 2026-08-01, not reasoned about:
#
#     project manager / Start Page is the active MDI child
#         $session GetActiveDesign -> a valid DboDesign
#     a SCHEMATIC PAGE is the active MDI child   (the normal working state)
#         $session GetActiveDesign -> NULL
#         GetActivePMDesign        -> the same valid DboDesign
#
# It tracks the project-manager window, not "which design is loaded". The first
# cut returned "" on NULL and every caller treated that as `return` with no rows,
# so schematics/pages/parts/pins/wires/nets/hier/props all answered
# `#status ok` with ZERO ROWS whenever the user was actually looking at a
# schematic -- a wrong answer stamped success, in exactly the situation you
# would run these tools. Confirmed by placing three wires with PlaceWire,
# seeing them on screen, and getting `wires -> 0 rows, status ok` back.
#
# So: try each source in turn, and make "no design is open" reportable as
# something DIFFERENT from "I could not find the design", because a caller has
# to be able to tell those apart.
proc ::ccbx::activeDesign {pStatus} {
    set lS [::ccbx::session]

    if {![catch {set lD [$lS GetActiveDesign]}] && $lD ne "NULL" && $lD ne ""} {
        return $lD
    }
    if {![catch {set lD [GetActivePMDesign]}] && $lD ne "NULL" && $lD ne ""} {
        return $lD
    }

    # Last resort: the session's first open design. Flagged, because with more
    # than one design open "the first" is a guess and the caller must know it.
    set lFirst ""
    set lCount 0
    if {![catch {set lIt [$lS NewDesignsIter $pStatus]}]} {
        set lTok [::ccbx::defer [list delete_DboSessionDesignsIter $lIt]]
        while {[::ccbx::step]} {
            # This is a LOOKUP, not a view, and it runs before any view has
            # emitted a row -- so ::ccbx::iterStop's view scope would raise for
            # every caller.  A failed scan here degrades and says the count is
            # a floor, because "$lCount designs are open" is about to be used
            # to decide whether picking the first one is a guess.
            set lD [::ccbx::next $lIt NextDesign $pStatus lOc]
            if {$lOc eq "end"} { break }
            if {$lOc eq "fail"} {
                ::ccbx::degrade "the fallback scan of open designs stopped\
                                 early, so '$lCount design(s) open' is a\
                                 MINIMUM, not a count -- $::ccbx::mIterErr"
                break
            }
            incr lCount
            if {$lFirst eq ""} { set lFirst $lD }
        }
        ::ccbx::release $lTok
    }
    if {$lFirst ne ""} {
        if {$lCount > 1} {
            ::ccbx::degrade "neither GetActiveDesign nor GetActivePMDesign\
                             named an active design, and $lCount designs are\
                             open -- these rows are from the FIRST one, which\
                             may not be the one you meant"
        } else {
            ::ccbx::degrade "GetActiveDesign returned NULL (it tracks the\
                             project-manager window, so it does that whenever a\
                             schematic page is the active window); fell back to\
                             the single open design"
        }
        return $lFirst
    }
    return ""
}

# ---------------------------------------------------------------------------
# summary - the safe first call.  Works with only the Start Page open, which is
# the state the bridge is usually found in, and answers the question every
# other tool depends on: is there actually a design loaded?
# ---------------------------------------------------------------------------
proc ::ccbx::summary {} {
    ::ccbx::run {key value} {
        set lSt [::ccbx::state]

        ::ccbx::rec tcl_version $::tcl_version
        ::ccbx::rec cwd [pwd]
        ::ccbx::rec commands [llength [info commands]]
        ::ccbx::rec lib_version [::ccbx::version]

        set lHasSession [expr {[info exists ::DboSession_s_pDboSession] ? 1 : 0}]
        ::ccbx::rec session_global $lHasSession

        # THE pre-flight check.  Every leak this library's cleanup machinery
        # exists to prevent comes back if one of these names is wrong, and no
        # offline test can catch that because the mocks define the names they
        # call.  Asking the live interpreter costs nothing and answers it
        # outright, with only the Start Page open.
        set lMissing [list]
        foreach lD $::ccbx::DTORS {
            if {[llength [info commands $lD]] == 0} { lappend lMissing $lD }
        }
        if {[llength $lMissing]} {
            ::ccbx::degrade "CLEANUP COMMANDS NOT PRESENT in this build:\
                             [join $lMissing ,] -- every object they were meant\
                             to free LEAKS, on every request, for the life of\
                             the process. Fix the names before reading anything\
                             else from this bridge."
        }
        ::ccbx::rec cleanup_commands_missing \
            [expr {[llength $lMissing] ? [join $lMissing ,] : "none"}]

        if {$lHasSession} {
            set lS [::ccbx::session]
            set lD [$lS GetActiveDesign]
            ::ccbx::rec active_design \
                [expr {$lD eq "NULL" ? "NULL" : [::ccbx::str1 $lD GetName]}]
            if {$lD ne "NULL"} {
                ::ccbx::rec root_name [::ccbx::str1 $lD GetRootName]
            }
            # open designs / libs, both spending the shared budget
            foreach {lMeth lNext lDtor lLabel} {
                NewDesignsIter NextDesign delete_DboSessionDesignsIter open_design
                NewLibsIter    NextLib    delete_DboSessionLibsIter    open_lib
            } {
                # summary is the triage call and must answer with whatever it
                # can reach, so a failure here degrades rather than raising --
                # but "no open designs" and "I could not ask" are different
                # answers and the reader now gets to see which one this is.
                if {[catch {set lIt [$lS $lMeth $lSt]} lErr]} {
                    ::ccbx::degrade "$lMeth failed, $lLabel rows are MISSING --\
                                     [::ccbx::brief $lErr]"
                    continue
                }
                set lTok [::ccbx::defer [list $lDtor $lIt]]
                while {[::ccbx::step]} {
                    # summary is the triage call and must answer with whatever
                    # it can reach, so it keeps its OWN catch around the
                    # advance -- this is the ONE view where even a raise has to
                    # come back as a readable table, because it is what you
                    # call to find out that something is wrong.  Everywhere
                    # else a raise propagates; see ::ccbx::next.
                    if {[catch {set lO [::ccbx::next $lIt $lNext $lSt lOc]} lErr]} {
                        ::ccbx::degrade "$lNext raised mid-iteration, the\
                                         remaining $lLabel rows are MISSING --\
                                         [::ccbx::brief $lErr]"
                        break
                    }
                    if {$lOc eq "end"} { break }
                    if {$lOc eq "fail"} {
                        ::ccbx::degrade "$lNext failed mid-iteration, the\
                                         remaining $lLabel rows are MISSING --\
                                         $::ccbx::mIterErr"
                        break
                    }
                    ::ccbx::rec $lLabel [::ccbx::str1 $lO GetName]
                }
                ::ccbx::release $lTok
            }
        }

        # user-action layer availability
        if {![catch {set lV [IsSchematicViewActive]}]} {
            ::ccbx::rec schematic_view_active $lV
        }
        if {![catch {set lPM [GetActivePMDesign]}]} {
            ::ccbx::rec active_pm_design $lPM
        }
    }
}

# ---------------------------------------------------------------------------
# designs / libs
# ---------------------------------------------------------------------------
proc ::ccbx::designs {} {
    ::ccbx::run {name} {
        set lSt [::ccbx::state]
        set lS  [::ccbx::session]
        set lIt [$lS NewDesignsIter $lSt]
        ::ccbx::defer [list delete_DboSessionDesignsIter $lIt]
        while {[::ccbx::step]} {
            set lD [::ccbx::next $lIt NextDesign $lSt lOc]
            if {$lOc eq "end"} { break }
            if {$lOc eq "fail"} { ::ccbx::iterStop view NextDesign "the session" ; break }
            ::ccbx::rec [::ccbx::str1 $lD GetName]
        }
    }
}

proc ::ccbx::libs {} {
    ::ccbx::run {name} {
        set lSt [::ccbx::state]
        set lS  [::ccbx::session]
        set lIt [$lS NewLibsIter $lSt]
        ::ccbx::defer [list delete_DboSessionLibsIter $lIt]
        while {[::ccbx::step]} {
            set lL [::ccbx::next $lIt NextLib $lSt lOc]
            if {$lOc eq "end"} { break }
            if {$lOc eq "fail"} { ::ccbx::iterStop view NextLib "the session" ; break }
            ::ccbx::rec [::ccbx::str1 $lL GetName]
        }
    }
}

# ---------------------------------------------------------------------------
# schematics / pages
# NewViewsIter is INHERITED from DboLib, so the destructor is
# delete_DboLibViewsIter -- the iterator's class, not the owner's.  This is the
# single most common leak in hand-written Capture Tcl.
# ---------------------------------------------------------------------------
proc ::ccbx::schematics {} {
    ::ccbx::run {schematic pages} {
        set lSt [::ccbx::state]
        set lD  [::ccbx::activeDesign $lSt]
        if {$lD eq ""} { return }

        set lIt [::ccbx::newViewsIter $lD $lSt]
        ::ccbx::defer [list delete_DboLibViewsIter $lIt]
        while {[::ccbx::step]} {
            set lV [::ccbx::next $lIt NextView $lSt lOc]
            if {$lOc eq "end"} { break }
            if {$lOc eq "fail"} {
                ::ccbx::iterStop view NextView "the active design"
                break
            }
            set lSch [DboViewToDboSchematic $lV]
            if {$lSch eq "NULL"} { continue }
            set lCnt ""
            catch {set lCnt [$lSch GetPageCount $lSt]}
            ::ccbx::rec [::ccbx::str1 $lSch GetName] $lCnt
        }
    }
}

proc ::ccbx::pages {} {
    ::ccbx::run {schematic page} {
        set lSt [::ccbx::state]
        set lD  [::ccbx::activeDesign $lSt]
        if {$lD eq ""} { return }

        set lSIt [::ccbx::newViewsIter $lD $lSt]
        ::ccbx::defer [list delete_DboLibViewsIter $lSIt]
        while {[::ccbx::step]} {
            set lV [::ccbx::next $lSIt NextView $lSt lOc]
            if {$lOc eq "end"} { break }
            if {$lOc eq "fail"} {
                ::ccbx::iterStop view NextView "the active design"
                break
            }
            set lSch [DboViewToDboSchematic $lV]
            if {$lSch eq "NULL"} { continue }
            set lSchName [::ccbx::str1 $lSch GetName]

            set lPIt [$lSch NewPagesIter $lSt]
            set lTokP [::ccbx::defer [list delete_DboSchematicPagesIter $lPIt]]
            while {[::ccbx::step]} {
                # THE ADVANCE THAT WAS SEEN TO FAIL LIVE.  NewPagesIter gave an
                # iterator whose first NextPage returned NULL with the state
                # not OK, on a schematic that provably had a PAGE1.
                set lPg [::ccbx::next $lPIt NextPage $lSt lOc]
                if {$lOc eq "end"} { break }
                if {$lOc eq "fail"} {
                    ::ccbx::iterStop object NextPage "schematic $lSchName"
                    break
                }
                ::ccbx::rec $lSchName [::ccbx::str1 $lPg GetName]
            }
            ::ccbx::release $lTokP
        }
    }
}

# ---------------------------------------------------------------------------
# parts - the workhorse.  design -> schematics -> pages -> part instances.
# DboPartInstToDboPlacedInst returning NULL is how you tell a real component
# from a hierarchical block; that NULL is load-bearing, not an error.
# ---------------------------------------------------------------------------
proc ::ccbx::parts {} {
    ::ccbx::run {schematic page refdes value footprint srclib srcpart x y rot occurrences} {
        set lSt [::ccbx::state]
        set lD  [::ccbx::activeDesign $lSt]
        if {$lD eq ""} { return }

        set lSIt [::ccbx::newViewsIter $lD $lSt]
        ::ccbx::defer [list delete_DboLibViewsIter $lSIt]
        while {[::ccbx::step]} {
            set lV [::ccbx::next $lSIt NextView $lSt lOc]
            if {$lOc eq "end"} { break }
            if {$lOc eq "fail"} {
                ::ccbx::iterStop view NextView "the active design"
                break
            }
            set lSch [DboViewToDboSchematic $lV]
            if {$lSch eq "NULL"} { continue }
            set lSchName [::ccbx::str1 $lSch GetName]

            set lPIt [$lSch NewPagesIter $lSt]
            set lTokP [::ccbx::defer [list delete_DboSchematicPagesIter $lPIt]]
            while {[::ccbx::step]} {
                set lPg [::ccbx::next $lPIt NextPage $lSt lOc]
                if {$lOc eq "end"} { break }
                if {$lOc eq "fail"} {
                    ::ccbx::iterStop object NextPage "schematic $lSchName"
                    break
                }
                set lPgName [::ccbx::str1 $lPg GetName]

                set lIIt [$lPg NewPartInstsIter $lSt]
                set lTokI [::ccbx::defer [list delete_DboPagePartInstsIter $lIIt]]
                while {[::ccbx::step]} {
                    set lInst [::ccbx::next $lIIt NextPartInst $lSt lOc]
                    if {$lOc eq "end"} { break }
                    if {$lOc eq "fail"} {
                        ::ccbx::iterStop object NextPartInst \
                            "page $lSchName/$lPgName"
                        break
                    }
                    set lP [DboPartInstToDboPlacedInst $lInst]
                    if {$lP eq "NULL"} { continue }

                    set lX ""
                    set lY ""
                    if {![catch {set lLoc [$lP GetLocation $lSt]}]} {
                        catch {set lX [DboTclHelper_sGetCPointX $lLoc]}
                        catch {set lY [DboTclHelper_sGetCPointY $lLoc]}
                    }
                    set lRot ""
                    catch {set lRot [$lP GetRotation $lSt]}

                    # This is DERIVED FROM THE SIGNATURE SURFACE, NOT
                    # MEASURED.  `refdes` here is the INSTANCE-level designator
                    # (DboPlacedInst::GetReferenceDesignator).  A block placed
                    # twice has ONE instance and TWO occurrences, and the
                    # occurrence level is where a per-occurrence designator
                    # lives: GetDesignator/SetDesignator exist on exactly three
                    # classes in api_index.json -- DboDevice, DboPackage and
                    # DboInstOccurrence -- and on NONE of DboPartInst,
                    # DboPlacedInst or DboDrawnInst.  DboRefDesManager likewise
                    # keeps GetInstanceRefDesMap() and GetOccRefDesMap() apart.
                    # So this column CANNOT be the whole story when it reads
                    # >1, and that is the only honest thing to say about it
                    # until a live fixture produces the differing pair (the run
                    # that would have was lost to the crash on 2026-08-01).
                    # DboPartInst inherits DboInstOccMapper, so the count is
                    # reachable on the very object this loop already holds; it
                    # takes NO arguments, unlike almost everything else here.
                    set lOccN [::ccbx::opt GetOccurrencesCount \
                        {$lInst GetOccurrencesCount}]

                    ::ccbx::rec $lSchName $lPgName \
                        [::ccbx::str1 $lP GetReferenceDesignator] \
                        [::ccbx::str1 $lP GetPartValue] \
                        [::ccbx::str1 $lP GetPCBFootprint] \
                        [::ccbx::str1 $lP GetSourceLibName] \
                        [::ccbx::str1 $lP GetSourcePartName] \
                        $lX $lY $lRot $lOccN
                }
                ::ccbx::release $lTokI
            }
            ::ccbx::release $lTokP
        }
    }
}

# ---------------------------------------------------------------------------
# pins - per placed instance, walk DboPortInst pins and report the net.
# ---------------------------------------------------------------------------
proc ::ccbx::pins {} {
    ::ccbx::run {schematic page refdes pinname pinnumber pintype net x y} {
        set lSt [::ccbx::state]
        set lD  [::ccbx::activeDesign $lSt]
        if {$lD eq ""} { return }

        set lSIt [::ccbx::newViewsIter $lD $lSt]
        ::ccbx::defer [list delete_DboLibViewsIter $lSIt]
        while {[::ccbx::step]} {
            set lV [::ccbx::next $lSIt NextView $lSt lOc]
            if {$lOc eq "end"} { break }
            if {$lOc eq "fail"} {
                ::ccbx::iterStop view NextView "the active design"
                break
            }
            set lSch [DboViewToDboSchematic $lV]
            if {$lSch eq "NULL"} { continue }
            set lSchName [::ccbx::str1 $lSch GetName]

            set lPIt [$lSch NewPagesIter $lSt]
            set lTokP [::ccbx::defer [list delete_DboSchematicPagesIter $lPIt]]
            while {[::ccbx::step]} {
                set lPg [::ccbx::next $lPIt NextPage $lSt lOc]
                if {$lOc eq "end"} { break }
                if {$lOc eq "fail"} {
                    ::ccbx::iterStop object NextPage "schematic $lSchName"
                    break
                }
                set lPgName [::ccbx::str1 $lPg GetName]

                set lIIt [$lPg NewPartInstsIter $lSt]
                set lTokI [::ccbx::defer [list delete_DboPagePartInstsIter $lIIt]]
                while {[::ccbx::step]} {
                    set lInst [::ccbx::next $lIIt NextPartInst $lSt lOc]
                    if {$lOc eq "end"} { break }
                    if {$lOc eq "fail"} {
                        ::ccbx::iterStop object NextPartInst \
                            "page $lSchName/$lPgName"
                        break
                    }
                    set lP [DboPartInstToDboPlacedInst $lInst]
                    if {$lP eq "NULL"} { continue }
                    set lRef [::ccbx::str1 $lP GetReferenceDesignator]

                    # Per-object failure: this part loses its pins, the rest of
                    # the table is still correct.  Naming the refdes is the
                    # whole point -- a silently absent part looks exactly like
                    # a part with no pins.
                    if {[catch {set lPinIt [$lP NewPinsIter $lSt]} lErr]} {
                        ::ccbx::degrade "NewPinsIter failed on\
                                         $lSchName/$lPgName/$lRef: its pins are\
                                         MISSING -- [::ccbx::brief $lErr]"
                        continue
                    }
                    set lTokN [::ccbx::defer [list delete_DboPartInstPinsIter $lPinIt]]
                    while {[::ccbx::step]} {
                        set lPin [::ccbx::next $lPinIt NextPin $lSt lOc]
                        if {$lOc eq "end"} { break }
                        if {$lOc eq "fail"} {
                            ::ccbx::iterStop object NextPin \
                                "$lSchName/$lPgName/$lRef"
                            break
                        }

                        set lType [::ccbx::opt GetPinType \
                            {$lPin GetPinType [::ccbx::gstate]}]
                        # An empty net column is the one cell in this table that
                        # a reader will act on as a fact ("that pin is not
                        # connected"), so its failure must never be silent.
                        set lNet [::ccbx::opt DboPortInst_sGetNetName \
                            {::ccbx::gs [DboPortInst_sGetNetName $lPin [::ccbx::gstate]]}]
                        set lX ""
                        set lY ""
                        if {![catch {set lHot [$lPin GetOffsetHotSpot $lSt]}]} {
                            catch {set lX [DboTclHelper_sGetCPointX $lHot]}
                            catch {set lY [DboTclHelper_sGetCPointY $lHot]}
                        }
                        ::ccbx::rec $lSchName $lPgName $lRef \
                            [::ccbx::str1 $lPin GetPinName] \
                            [::ccbx::str1 $lPin GetPinNumber] \
                            $lType $lNet $lX $lY
                    }
                    ::ccbx::release $lTokN
                }
                ::ccbx::release $lTokI
            }
            ::ccbx::release $lTokP
        }
    }
}

# ---------------------------------------------------------------------------
# netparts - FILTERED net <-> part connectivity, and the counting answer.
#
# WHY THIS IS NOT JUST what=pins WITH A GREP.  what=pins emits one row per pin
# of every part on every page.  The question this proc exists to answer --
# "how many C0201 caps sit on net VDD_CORE" -- costs on the order of a
# hundred thousand rows or more that way on a large design, so it blows both
# the row cap and the shared iteration budget long before the count appears,
# and what comes back is a truncated table that looks like an answer.
# Measured live on 2026-08-03 against a design of about a hundred pages and a
# few thousand part instances, more than half of them small caps, where a few
# large connector parts carry hundreds of pins EACH.  Walking every pin of
# every part is the expensive path; walking the pins of only the parts that
# already matched a footprint is not.
#
# SO THE FILTER ORDER IS THE WHOLE POINT, not an optimisation detail:
#   page   -> tested before the page's part iterator is opened at all
#   refdes -> tested on the placed instance
#   value  -> tested on the placed instance
#   footprint -> tested on the placed instance
#   net    -> the ONLY filter that needs a pin, so it is tested last
# A query naming any part-level filter never opens NewPinsIter on a 400-pin
# connector.  A query naming ONLY a net pattern has no such shortcut and must
# read every pin in the design.  That cost is real, it is bounded by
# ::ccbx::MAX like every other loop in this file, and the caller is TOLD so in
# a note rather than discovering it as a frozen Capture.
#
# COUNTING RULE, stated because this is a counting tool and an off-by-one here
# IS the answer: a part is counted ONCE per net it touches, however many of its
# pins land on that net.  A decoupling cap with both pads on the same rail is
# one cap, not two.  The pin count is carried separately in `pins_on_net` /
# `pins` so the distinction stays visible instead of being silently chosen for
# the reader.
#
# EMPTY NET NAMES ARE SKIPPED, and this is load-bearing: Tcl's
# `string match * ""` is TRUE, so the default net pattern `*` would otherwise
# sweep every unconnected pin into the answer and inflate every count.  They
# are counted and reported in a note -- an unconnected pin on a part you asked
# about is worth knowing about; it is just not a net.  Note that
# ::ccbx::opt ALSO returns "" when DboPortInst_sGetNetName fails, and that path
# degrades the answer, so an empty cell here never passes silently either way.
#
# MODES.  `tally` (default) is one row per net x footprint x value with the
# counts -- that IS the answer to "how many", and it stays inside the row cap.
# `parts` is one row per part-on-net, the evidence behind the tally.  The field
# list differs between them, which is why the mode is read BEFORE ::ccbx::run
# is entered: the header is part of the framing contract and cannot be decided
# halfway through.
# ---------------------------------------------------------------------------

# Read one caller-supplied filter global, falling back to pDefault when it was
# never set (a direct capture_eval caller, or lib_test.tcl) or was set empty.
# Deliberately NOT `variable`: these are set from outside by mcp_server.py
# between the library push and the call, exactly the way ::ccbx::MAX is.
proc ::ccbx::qpat {pName pDefault} {
    set lFull ::ccbx::$pName
    if {![info exists $lFull]} { return $pDefault }
    set lV [set $lFull]
    if {$lV eq ""} { return $pDefault }
    return $lV
}

proc ::ccbx::netparts {} {
    set lMode [string tolower [::ccbx::qpat Q_MODE tally]]
    if {$lMode ne "parts"} { set lMode tally }
    if {$lMode eq "parts"} {
        set lFields {net schematic page refdes value footprint pins_on_net}
    } else {
        set lFields {net footprint value parts pins pages}
    }

    ::ccbx::run $lFields {
        set lSt [::ccbx::state]
        set lD  [::ccbx::activeDesign $lSt]
        if {$lD eq ""} { return }

        set lQNet  [::ccbx::qpat Q_NET  *]
        set lQFp   [::ccbx::qpat Q_FP   *]
        set lQVal  [::ccbx::qpat Q_VAL  *]
        set lQRef  [::ccbx::qpat Q_REF  *]
        set lQPage [::ccbx::qpat Q_PAGE *]
        set lPartFiltered [expr {$lQFp ne "*" || $lQVal ne "*" || $lQRef ne "*"
                                 || $lQPage ne "*"}]

        # Tally accumulators, keyed by [list net footprint value] so Tcl's own
        # list quoting does the escaping and the key can be lassign'd back
        # apart -- no separator character to collide with a value.
        array set lTP {}    ;# key -> distinct parts
        array set lTN {}    ;# key -> pins
        array set lTG {}    ;# key -> distinct page names
        set lPairs 0
        set lUnconn 0

        # DEFERRED VIEW-SCOPE FAILURE, and this is NOT a stylistic difference
        # from the other views -- it is the only shape that is CORRECT here.
        #
        # ::ccbx::iterStop decides between raising and degrading by asking
        # whether any row has been emitted yet: no rows means "I could not
        # look", which must never be served as an empty table.  Every other
        # view emits as it walks, so by the time the driving iterator fails
        # that question has a truthful answer.  THIS view in `tally` mode emits
        # nothing until the walk is over, because a tally row is an aggregate
        # of the whole walk -- so calling iterStop from inside the loop asks
        # the question while the answer is guaranteed to be "no rows" and turns
        # a COMPLETE, CORRECT COUNT into a hard error.
        #
        # Measured live 2026-08-03 on Capture 17.2: that is not hypothetical.
        # This build sets DboState OK=0 on the advance that ENDS the view
        # iteration, with Message "ERROR(ORDBDLL-1022): At normal end of
        # iteration" -- exactly the case ::ccbx::next's header flags as
        # unverified.  Every capture_inspect view already degrades on this
        # design for that reason; netparts instead RAISED on a walk that had
        # just counted its parts correctly.  So: remember the failure, flush the
        # rows, and only then let iterStop judge -- same rule, asked once the
        # answer means something.
        set lViewFail 0

        set lSIt [::ccbx::newViewsIter $lD $lSt]
        ::ccbx::defer [list delete_DboLibViewsIter $lSIt]
        while {[::ccbx::step]} {
            set lV [::ccbx::next $lSIt NextView $lSt lOc]
            if {$lOc eq "end"} { break }
            if {$lOc eq "fail"} { set lViewFail 1 ; break }
            set lSch [DboViewToDboSchematic $lV]
            if {$lSch eq "NULL"} { continue }
            set lSchName [::ccbx::str1 $lSch GetName]

            set lPIt [$lSch NewPagesIter $lSt]
            set lTokP [::ccbx::defer [list delete_DboSchematicPagesIter $lPIt]]
            while {[::ccbx::step]} {
                set lPg [::ccbx::next $lPIt NextPage $lSt lOc]
                if {$lOc eq "end"} { break }
                if {$lOc eq "fail"} {
                    ::ccbx::iterStop object NextPage "schematic $lSchName"
                    break
                }
                set lPgName [::ccbx::str1 $lPg GetName]
                # The cheapest filter available: it skips the page's ENTIRE
                # part iterator, not merely its rows.
                if {![string match -nocase $lQPage $lPgName]} { continue }

                set lIIt [$lPg NewPartInstsIter $lSt]
                set lTokI [::ccbx::defer [list delete_DboPagePartInstsIter $lIIt]]
                while {[::ccbx::step]} {
                    set lInst [::ccbx::next $lIIt NextPartInst $lSt lOc]
                    if {$lOc eq "end"} { break }
                    if {$lOc eq "fail"} {
                        ::ccbx::iterStop object NextPartInst \
                            "page $lSchName/$lPgName"
                        break
                    }
                    set lP [DboPartInstToDboPlacedInst $lInst]
                    if {$lP eq "NULL"} { continue }

                    # Part-level filters first, cheapest-to-read first, and
                    # each one short-circuits before the next property is even
                    # marshalled out of C++.
                    set lRef [::ccbx::str1 $lP GetReferenceDesignator]
                    if {![string match -nocase $lQRef $lRef]} { continue }
                    set lFp [::ccbx::str1 $lP GetPCBFootprint]
                    if {![string match -nocase $lQFp $lFp]} { continue }
                    set lVal [::ccbx::str1 $lP GetPartValue]
                    if {![string match -nocase $lQVal $lVal]} { continue }

                    # Per-object failure: this part loses its pins, the rest of
                    # the table is still correct.  Naming the refdes is the
                    # whole point -- a silently absent part looks exactly like
                    # a part with no pins, and in a COUNTING tool that reads as
                    # a smaller number rather than as a missing row.
                    if {[catch {set lPinIt [$lP NewPinsIter $lSt]} lErr]} {
                        ::ccbx::degrade "NewPinsIter failed on\
                                         $lSchName/$lPgName/$lRef: its pins are\
                                         MISSING, so this part is absent from\
                                         the counts -- [::ccbx::brief $lErr]"
                        continue
                    }
                    set lTokN [::ccbx::defer [list delete_DboPartInstPinsIter $lPinIt]]
                    array unset lOn
                    array set lOn {}
                    while {[::ccbx::step]} {
                        set lPin [::ccbx::next $lPinIt NextPin $lSt lOc]
                        if {$lOc eq "end"} { break }
                        if {$lOc eq "fail"} {
                            ::ccbx::iterStop object NextPin \
                                "$lSchName/$lPgName/$lRef"
                            break
                        }
                        set lNet [::ccbx::opt DboPortInst_sGetNetName \
                            {::ccbx::gs [DboPortInst_sGetNetName $lPin [::ccbx::gstate]]}]
                        if {$lNet eq ""} { incr lUnconn ; continue }
                        if {![string match -nocase $lQNet $lNet]} { continue }
                        if {[info exists lOn($lNet)]} {
                            incr lOn($lNet)
                        } else {
                            set lOn($lNet) 1
                        }
                    }
                    ::ccbx::release $lTokN

                    # One entry per DISTINCT net this part touches -- the
                    # counting rule in the header, applied.
                    foreach lN [lsort [array names lOn]] {
                        incr lPairs
                        if {$lMode eq "parts"} {
                            ::ccbx::rec $lN $lSchName $lPgName $lRef $lVal \
                                $lFp $lOn($lN)
                            continue
                        }
                        set lK [list $lN $lFp $lVal]
                        if {[info exists lTP($lK)]} {
                            incr lTP($lK)
                            incr lTN($lK) $lOn($lN)
                        } else {
                            set lTP($lK) 1
                            set lTN($lK) $lOn($lN)
                            set lTG($lK) [list]
                        }
                        if {[lsearch -exact $lTG($lK) $lPgName] < 0} {
                            lappend lTG($lK) $lPgName
                        }
                    }
                }
                ::ccbx::release $lTokI
            }
            ::ccbx::release $lTokP
        }

        if {$lMode eq "tally"} {
            foreach lK [lsort [array names lTP]] {
                lassign $lK lKNet lKFp lKVal
                set lPgs $lTG($lK)
                if {[llength $lPgs] > 4} {
                    set lCell "[join [lrange $lPgs 0 3] {, }], +[expr\
                               {[llength $lPgs] - 4}] more"
                } else {
                    set lCell [join $lPgs ", "]
                }
                ::ccbx::rec $lKNet $lKFp $lKVal $lTP($lK) $lTN($lK) $lCell
            }
        }

        # Now the rows exist, so iterStop's raise-or-degrade question has a
        # truthful answer.  A first-advance failure still reaches it with an
        # empty table and still RAISES, which is the case the guard is for.
        if {$lViewFail} {
            ::ccbx::iterStop view NextView "the active design"
        }

        # Echo the filters back. A count is only interpretable next to the
        # question it answers, and a client that silently defaulted one of
        # these would otherwise read the number as covering more than it does.
        ::ccbx::note "filters (glob, case-insensitive): net=$lQNet\
                      footprint=$lQFp value=$lQVal refdes=$lQRef page=$lQPage"
        ::ccbx::note "$lPairs part-on-net pair(s) matched"
        if {$lUnconn} {
            ::ccbx::note "$lUnconn pin(s) on matching parts reported an EMPTY\
                          net name and were skipped -- unconnected, or the name\
                          could not be read. They are in NO row and NO count."
        }
        if {!$lPartFiltered} {
            ::ccbx::note "no part-level filter was given, so every pin in the\
                          design had to be read. If this answer is truncated,\
                          narrow it with footprint= / value= / refdes= / page=\
                          rather than raising max_iter."
        }
    }
}

# ---------------------------------------------------------------------------
# wires - endpoints, net name, scalar/bus, and attached aliases (net labels).
# Nested iterators, each with its OWN typed destructor.
# ---------------------------------------------------------------------------
proc ::ccbx::wires {} {
    ::ccbx::run {schematic page kind net x1 y1 x2 y2 aliases} {
        set lSt [::ccbx::state]
        set lD  [::ccbx::activeDesign $lSt]
        if {$lD eq ""} { return }

        set lSIt [::ccbx::newViewsIter $lD $lSt]
        ::ccbx::defer [list delete_DboLibViewsIter $lSIt]
        while {[::ccbx::step]} {
            set lV [::ccbx::next $lSIt NextView $lSt lOc]
            if {$lOc eq "end"} { break }
            if {$lOc eq "fail"} {
                ::ccbx::iterStop view NextView "the active design"
                break
            }
            set lSch [DboViewToDboSchematic $lV]
            if {$lSch eq "NULL"} { continue }
            set lSchName [::ccbx::str1 $lSch GetName]

            set lPIt [$lSch NewPagesIter $lSt]
            set lTokP [::ccbx::defer [list delete_DboSchematicPagesIter $lPIt]]
            while {[::ccbx::step]} {
                set lPg [::ccbx::next $lPIt NextPage $lSt lOc]
                if {$lOc eq "end"} { break }
                if {$lOc eq "fail"} {
                    ::ccbx::iterStop object NextPage "schematic $lSchName"
                    break
                }
                set lPgName [::ccbx::str1 $lPg GetName]

                set lWIt [$lPg NewWiresIter $lSt]
                set lTokW [::ccbx::defer [list delete_DboPageWiresIter $lWIt]]
                while {[::ccbx::step]} {
                    set lW [::ccbx::next $lWIt NextWire $lSt lOc]
                    if {$lOc eq "end"} { break }
                    if {$lOc eq "fail"} {
                        ::ccbx::iterStop object NextWire \
                            "page $lSchName/$lPgName"
                        break
                    }

                    # "other" is a CLASSIFICATION, not a blank, so a failed
                    # GetObjectType silently mislabels a bus as `other`.
                    set lKind other
                    if {![catch {set lOT [$lW GetObjectType]} lErr]} {
                        # ObjectTypeT is a numeric enum on both sides, so this
                        # stays `==`; `eq` is reserved for SWIG handles, where
                        # a numeric-looking pointer string must not be coerced.
                        if {[info exists ::DboBaseObject_WIRE_SCALAR]
                            && $lOT == $::DboBaseObject_WIRE_SCALAR} {
                            set lKind scalar
                        } elseif {[info exists ::DboBaseObject_WIRE_BUS]
                                  && $lOT == $::DboBaseObject_WIRE_BUS} {
                            set lKind bus
                        }
                    } else {
                        ::ccbx::degrade "GetObjectType failed, this wire is\
                                         labelled 'other' by DEFAULT, not by\
                                         measurement -- [::ccbx::brief $lErr]"
                    }
                    set lX1 ""
                    set lY1 ""
                    set lX2 ""
                    set lY2 ""
                    if {![catch {set lS [$lW GetStartPoint $lSt]}]} {
                        catch {set lX1 [DboTclHelper_sGetCPointX $lS]}
                        catch {set lY1 [DboTclHelper_sGetCPointY $lS]}
                    }
                    if {![catch {set lE [$lW GetEndPoint $lSt]}]} {
                        catch {set lX2 [DboTclHelper_sGetCPointX $lE]}
                        catch {set lY2 [DboTclHelper_sGetCPointY $lE]}
                    }

                    set lAliases [list]
                    if {![catch {set lAIt [$lW NewAliasesIter $lSt]}]} {
                        set lTokA [::ccbx::defer [list delete_DboWireAliasesIter $lAIt]]
                        # 64 is a per-wire sanity bound on top of the shared
                        # budget: one pathological wire must not consume the
                        # whole request's allowance.
                        set lK 0
                        while {[::ccbx::step]} {
                            if {[incr lK] > 64} { break }
                            set lA [::ccbx::next $lAIt NextAlias $lSt lOc]
                            if {$lOc eq "end"} { break }
                            if {$lOc eq "fail"} {
                                # An alias is a net LABEL, so a dropped one
                                # makes a named net look unnamed.
                                ::ccbx::iterStop object NextAlias \
                                    "a wire on $lSchName/$lPgName"
                                break
                            }
                            lappend lAliases [::ccbx::str1 $lA GetName]
                        }
                        ::ccbx::release $lTokA
                    }
                    ::ccbx::rec $lSchName $lPgName $lKind \
                        [::ccbx::str1 $lW GetNetName] \
                        $lX1 $lY1 $lX2 $lY2 [join $lAliases ","]
                }
                ::ccbx::release $lTokW
            }
            ::ccbx::release $lTokP
        }
    }
}

# ---------------------------------------------------------------------------
# ports - hierarchical ports, power/ground globals and off-page connectors.
#
# WHY THIS VIEW EXISTS.  Until it was added, NOT ONE of the views here read a
# DboNetSymbolInstance, so a floating hierarchical port appeared in NO tool
# output anywhere.  PlacePort put ports 0.1 inch off the wire; they LOOKED
# attached, they were not, and a HUMAN caught it from a screenshot while every
# capture_inspect view reported success.  The three things that made it
# invisible are the three things this view is built around:
#
#   1. ORIGIN AND HOT SPOT ARE DIFFERENT POINTS.  The origin is what PlacePort
#      positions; the hot spot is what actually has to touch the wire.  Both
#      are reported, and so is their difference -- which is READ, never
#      hard-coded, because it is a property of the symbol and differs per
#      symbol.  To land the hot spot on (X,Y), place the ORIGIN at
#      (X - hot_dx, Y - hot_dy) -- and remember the user actions take INCHES
#      while every number here is DATABASE HUNDREDTHS.
#
#   2. ATTACHMENT IS DECIDED BY GetWire / GetNet, NEVER BY THE NET NAME.  A
#      floating port's net name is ITS OWN NAME, so the `net` column reads
#      exactly like a connected one.  That is precisely what fooled the
#      previous investigation, so `attached` sits IMMEDIATELY BEFORE `net`:
#      the trap has to be visible, not inferable.
#
#   3. Both getters need the STATUS argument.  Omitting it raises a SWIG arity
#      error, and a catch around that turns EVERY object into an apparent NULL
#      -- which is how a demonstrably connected part pin once read as floating.
#
# WHAT THE OBJECT MODEL ACTUALLY DISTINGUISHES, checked in api_index.json
# rather than assumed: a page yields DboPort, DboGlobal and
# DboOffPageConnector, all three derived from DboNetSymbolInstance.  POWER AND
# GROUND ARE NOT SEPARATE CLASSES at page level -- both are DboGlobal, and only
# DboSchematicGlobal (a different class, reached from the schematic, not the
# page) carries IsPower.  So `kind` is port/global/offpage and the srcsym
# column is what tells VCC from GND.
# ---------------------------------------------------------------------------

# Open one of the page's three net-symbol iterators.
#
# CHECKED IN api_index.json, NOT ASSUMED, and THE THREE ARE NOT UNIFORM:
#     NewPortsIter(status, mode)             | NewPortsIter(status)
#     NewOffPageConnectorsIter(status, mode) | NewOffPageConnectorsIter(status)
#     NewGlobalsIter(status)                 <- NO mode overload AT ALL
# so the file header's "pass the IterDefs mode explicitly" CANNOT be applied
# uniformly here: handing NewGlobalsIter a mode is an arity error, which a
# catch would then turn into "this page has no power symbols".  Where a mode IS
# accepted it is passed, because the one-argument overload defaults to TOP and
# an inspection lens that silently drops whatever TOP excludes is the same
# class of wrong answer this view was written to catch.
proc ::ccbx::newNetSymIter {pPage pKind pStatus} {
    switch -- $pKind {
        port    { set lMeth NewPortsIter }
        offpage { set lMeth NewOffPageConnectorsIter }
        global  {
            # No mode overload exists, so there is nothing to choose and
            # nothing to fall back to.
            return [$pPage NewGlobalsIter $pStatus]
        }
        default { error "::ccbx::newNetSymIter: unknown net-symbol kind '$pKind'" }
    }

    # $::IterDefs_ALL has NOT been confirmed to be the mode these two methods
    # want -- api_index.json lists the enum global and lists the (status, mode)
    # overload, but nothing offline can say the value is accepted here.  So the
    # wrong guess must not cost the whole kind: fall back to the one-argument
    # overload and SAY the answer is now whatever its default mode gives, which
    # the file header records as TOP.  A degraded-but-present table beats a
    # third of the page silently missing, which is the failure this view exists
    # to catch in the first place.
    if {[info exists ::IterDefs_ALL]} {
        if {![catch {set lIt [$pPage $lMeth $pStatus $::IterDefs_ALL]}]} {
            return $lIt
        }
        ::ccbx::degrade "$lMeth would not accept \$::IterDefs_ALL, so it was\
                         reopened on its ONE-ARGUMENT overload, whose mode\
                         DEFAULTS TO TOP -- any $pKind symbol that TOP excludes\
                         is MISSING from this table"
    } else {
        ::ccbx::note "\$::IterDefs_ALL is not defined in this build, so $lMeth\
                      was opened on its one-argument overload, whose mode\
                      DEFAULTS TO TOP -- anything TOP excludes is not here"
    }
    return [$pPage $lMeth $pStatus]
}

proc ::ccbx::ports {} {
    # ONE LINE, and it has to stay one line: ::ccbx::finish emits this verbatim
    # as the `#fields` header, so a newline wrapped for readability splits the
    # frame and the reader's line 3 stops being `#notes`.
    ::ccbx::run {schematic page kind name srclib srcsym origin_x origin_y hot_x hot_y hot_dx hot_dy attached net} {
        set lSt [::ccbx::state]
        set lD  [::ccbx::activeDesign $lSt]
        if {$lD eq ""} { return }

        # Informational, not a degradation: the reader cannot use this table
        # correctly without it, but nothing has been lost.  ::ccbx::note dedupes,
        # so this costs one line per request however many symbols are found.
        ::ccbx::note "coordinates are DATABASE HUNDREDTHS of an inch, while\
                      PlacePort and the other user actions take INCHES. origin =\
                      GetLocation (what PlacePort positions); hot spot =\
                      GetOffsetHotSpot (what must touch the wire); hot_dx/hot_dy\
                      is hot spot MINUS origin, measured per symbol here, never\
                      assumed. `attached` comes from GetWire/GetNet, NOT from\
                      `net` -- a FLOATING port reports its OWN name as its net,\
                      so read the two columns together."

        set lSIt [::ccbx::newViewsIter $lD $lSt]
        ::ccbx::defer [list delete_DboLibViewsIter $lSIt]
        while {[::ccbx::step]} {
            set lV [::ccbx::next $lSIt NextView $lSt lOc]
            if {$lOc eq "end"} { break }
            if {$lOc eq "fail"} {
                ::ccbx::iterStop view NextView "the active design"
                break
            }
            set lSch [DboViewToDboSchematic $lV]
            if {$lSch eq "NULL"} { continue }
            set lSchName [::ccbx::str1 $lSch GetName]

            set lPIt [$lSch NewPagesIter $lSt]
            set lTokP [::ccbx::defer [list delete_DboSchematicPagesIter $lPIt]]
            while {[::ccbx::step]} {
                set lPg [::ccbx::next $lPIt NextPage $lSt lOc]
                if {$lOc eq "end"} { break }
                if {$lOc eq "fail"} {
                    ::ccbx::iterStop object NextPage "schematic $lSchName"
                    break
                }
                set lPgName [::ccbx::str1 $lPg GetName]

                # Each kind is ONE THIRD of this view.  One failing still
                # leaves a real answer about the other two, so it degrades and
                # NAMES the kind that is missing -- a ports table that silently
                # omits every off-page connector is a wrong answer about a
                # page, which is the whole failure class here.
                foreach {lKind lNext lDtor} {
                    port    NextPort              delete_DboPagePortsIter
                    global  NextGlobal            delete_DboPageGlobalsIter
                    offpage NextOffPageConnector  delete_DboPageOffPageConnectorsIter
                } {
                    if {[catch {set lNIt [::ccbx::newNetSymIter $lPg $lKind $lSt]} lErr]} {
                        ::ccbx::degrade "the $lKind iterator would not open on\
                                         $lSchName/$lPgName: every $lKind row\
                                         for that page is MISSING (this is NOT\
                                         'the page has none') --\
                                         [::ccbx::brief $lErr]"
                        continue
                    }
                    set lTokN [::ccbx::defer [list $lDtor $lNIt]]
                    while {[::ccbx::step]} {
                        set lObj [::ccbx::next $lNIt $lNext $lSt lOc]
                        if {$lOc eq "end"} { break }
                        if {$lOc eq "fail"} {
                            ::ccbx::iterStop object $lNext \
                                "$lKind symbols on $lSchName/$lPgName"
                            break
                        }
                        ::ccbx::netSymRec $lSchName $lPgName $lKind $lObj $lSt
                    }
                    ::ccbx::release $lTokN
                }
            }
            ::ccbx::release $lTokP
        }
    }
}

# One attachment probe (GetWire or GetNet) on ONE net symbol, with the failure
# detail captured AT THE CALL SITE and returned, not left in a global.
#
# WHY THIS EXISTS.  ::ccbx::mIterErr is VIEW-WIDE: ::ccbx::next writes it on a
# `fail` outcome, clears it on `end`, and -- the part that matters -- cannot
# touch it at all when the call RAISES, because the caller's catch swallows the
# raise before next returns.  Reading that global after the fact gave two
# separate wrong answers, both of them the house failure mode of a confident
# sentence about the wrong object:
#
#   * A RAISE (wrong arity, bad command name, SWIG type error) left the
#     PREVIOUS symbol's message standing, so this symbol's degrade note named
#     someone else's failure.  That is the swallowed-arity bug that cost this
#     project a day, wearing a new coat: the evidence pointed at an innocent
#     object while the real error was discarded unread.
#   * In the reachable (GetWire fails, GetNet ends) pair, the second call
#     CLEARED the first call's detail, and the note ended in an empty "()".
#
# So each probe saves the view-wide value, runs on a cleared one, reads back
# only what THIS call produced, and restores what it found.  The iterator
# diagnostic is left exactly as it was -- these two getters are not iterator
# advances and have no business editing that global.
#
# Returns a detail string ("" when the call answered), and sets pOutcomeVar in
# the caller's scope to item/end/fail exactly as ::ccbx::next would.
proc ::ccbx::attProbe {pObj pMethod pStatus pOutcomeVar} {
    variable mIterErr
    upvar 1 $pOutcomeVar lOut
    set lSaved $mIterErr
    set mIterErr ""
    set lOut fail
    set lDet ""
    if {[catch {::ccbx::next $pObj $pMethod $pStatus lOut} lErr]} {
        # ::ccbx::next never returned, so it set neither the outcome nor the
        # global.  The raise text is the ONLY evidence this failure ever had.
        set lOut fail
        set lDet "$pMethod raised: [::ccbx::brief $lErr]"
    } elseif {$lOut eq "fail"} {
        set lDet [expr {$mIterErr eq "" ? "$pMethod did not answer, no detail\
                        available" : $mIterErr}]
    }
    set mIterErr $lSaved
    return $lDet
}

# One row of the ports table.  Split out because the three kinds share every
# column: DboPort, DboGlobal and DboOffPageConnector all inherit the geometry
# and the connectivity from DboNetSymbolInstance, and having one body means the
# GetWire/GetNet rule cannot drift between them.
proc ::ccbx::netSymRec {pSch pPage pKind pObj pStatus} {
    # Read ONCE and reused for both the row and any note.  Calling str1 twice
    # would allocate a second CString per symbol and, if GetName failed, would
    # file the same degrade note twice for one object.
    set lName [::ccbx::str1 $pObj GetName]
    set lWhere "$pSch/$pPage $pKind $lName"

    # ORIGIN: DboGraphicInstance::GetLocation, inherited.  This is the point
    # PlacePort sets, and the point that is NOT on the wire.
    set lOX ""
    set lOY ""
    if {![catch {set lLoc [$pObj GetLocation $pStatus]}]} {
        catch {set lOX [DboTclHelper_sGetCPointX $lLoc]}
        catch {set lOY [DboTclHelper_sGetCPointY $lLoc]}
    }
    # HOT SPOT: the point that must coincide with a wire endpoint.
    # GetOffsetHotSpot rather than GetHotSpot, for the same reason ::ccbx::pins
    # uses it -- the offset form is the one comparable with the wire endpoints
    # what=wires reports.  If a live session ever shows hot_dx/hot_dy coming
    # back page-sized instead of symbol-sized, THAT is this choice being wrong,
    # and GetHotSpot is the other candidate.
    set lHX ""
    set lHY ""
    if {![catch {set lHot [$pObj GetOffsetHotSpot $pStatus]}]} {
        catch {set lHX [DboTclHelper_sGetCPointX $lHot]}
        catch {set lHY [DboTclHelper_sGetCPointY $lHot]}
    }
    # THE MEASUREMENT.  Computed from the two points just read, per symbol.
    # It was (+30,+10) hundredths for CAPSYM PORTRIGHT-R on one symbol on one
    # day; hard-coding that anywhere would make every other symbol wrong.
    set lDX ""
    set lDY ""
    if {$lOX ne "" && $lHX ne ""} { catch {set lDX [expr {$lHX - $lOX}]} }
    if {$lOY ne "" && $lHY ne ""} { catch {set lDY [expr {$lHY - $lOY}]} }

    # ATTACHMENT.  ::ccbx::next is reused deliberately: a NULL from GetWire
    # means "not attached" ONLY when the DboState says the call succeeded, and
    # that is the identical distinction it draws for iterator advances.  Read
    # `end` here as "a legitimate NULL"; `fail` means the question was not
    # answered, which must never be rendered as a floating port.
    #
    # These two DO survive a raise, unlike the iterator advances, and the
    # reason is that the failure has a VISIBLE value here: it lands in the
    # `attached` cell as the word `unknown` plus a degrade note naming the
    # getter and quoting the raise, which nobody can mistake for a measurement.
    # The catch that cost this project a day was dangerous because it produced
    # NULL, which reads as the perfectly plausible answer `not connected`, and
    # because it threw the error text away.  ::ccbx::attProbe keeps the text.
    set lAtt unknown
    set lWOc fail
    set lNOc fail
    # Each probe returns ITS OWN detail.  See ::ccbx::attProbe for why this is
    # not `catch {::ccbx::next ...}` plus a read of the mIterErr global: that
    # form reported another object's failure when the call raised, and blanked
    # the detail entirely in the (fail, end) pair.
    set lWDet [::ccbx::attProbe $pObj GetWire [::ccbx::gstate] lWOc]
    set lNDet [::ccbx::attProbe $pObj GetNet  [::ccbx::gstate] lNOc]
    if {$lWOc eq "item"} {
        set lAtt wire
    } elseif {$lNOc eq "item"} {
        set lAtt net
    } elseif {$lWOc eq "end" && $lNOc eq "end"} {
        # Both getters answered, and both said NULL.  THIS IS THE BUG SHAPE:
        # nothing is connected, however plausible the `net` column looks.
        set lAtt NO
    } else {
        # Built from THIS object's two probes only.  Both are named when both
        # failed, so the note can never be read as describing a single call,
        # and it can never come back empty.
        set lDet [join [lsearch -all -inline -not -exact \
                           [list $lWDet $lNDet] ""] "; "]
        if {$lDet eq ""} { set lDet "no detail available" }
        ::ccbx::degrade "GetWire/GetNet did not answer for $lWhere, so its\
                         `attached` cell is 'unknown' -- do NOT read that as\
                         connected, and do NOT fall back to the net name, which\
                         is the port's own name when it is floating\
                         ($lDet)"
    }

    # The net name AS THE API GIVES IT -- including the case where it is the
    # port's own name and means nothing.  It is the column next door to
    # `attached` so the two can be read together, which is the only way this
    # value is safe to use.
    set lNet [::ccbx::opt DboNetSymbolInstance_sGetNetName \
        {::ccbx::gs [DboNetSymbolInstance_sGetNetName $pObj [::ccbx::gstate]]}]

    ::ccbx::rec $pSch $pPage $pKind $lName \
        [::ccbx::str1 $pObj GetSourceLibName] \
        [::ccbx::str1 $pObj GetSourceSymbolName] \
        $lOX $lOY $lHX $lHY $lDX $lDY $lAtt $lNet
}

# ---------------------------------------------------------------------------
# nets - design-level flattened nets (what the board tools see).
# Only exist once the design has been expanded.
# ---------------------------------------------------------------------------
proc ::ccbx::nets {} {
    ::ccbx::run {name id global} {
        set lSt [::ccbx::state]
        set lD  [::ccbx::activeDesign $lSt]
        if {$lD eq ""} { return }

        # WHOLE-VIEW failure: this raises.  Swallowing it returned "ok, 0 rows",
        # which on a real board is indistinguishable from a correct answer and
        # is exactly what someone reads when deciding whether the Dbo* calls in
        # this file are right.
        if {[catch {set lIt [$lD NewFlatNetsIter $lSt]} lErr]} {
            error "NewFlatNetsIter failed on the active design: $lErr\n\
                   This is NOT the same as a design with no nets. Flat nets\
                   exist only once the design has been expanded/annotated; if\
                   that is the situation, expand it in Capture first, or read\
                   connectivity with what=wires / what=pins instead."
        }
        ::ccbx::defer [list delete_DboDesignFlatNetsIter $lIt]
        while {[::ccbx::step]} {
            set lNet [::ccbx::next $lIt NextFlatNet $lSt lOc]
            if {$lOc eq "end"} { break }
            if {$lOc eq "fail"} {
                ::ccbx::iterStop view NextFlatNet "the active design"
                break
            }
            set lId ""
            catch {set lId [$lNet GetId $lSt]}
            set lG ""
            catch {set lG [$lNet GetIsGlobal $lSt]}
            ::ccbx::rec [::ccbx::str1 $lNet GetName] $lId $lG
        }
    }
}

# ---------------------------------------------------------------------------
# selection - what the user has highlighted, decoded to text.
# Never hand a raw Dbo* handle back to the client: it is meaningless outside
# Capture's interpreter and goes stale between requests.
# ---------------------------------------------------------------------------
proc ::ccbx::selection {} {
    ::ccbx::run {type name} {
        # A user-action command that RAISES is a whole-view failure (the layer
        # is not answering) and must not be reported as "nothing selected".
        # A view that is simply not active is a legitimate state, so it is a
        # note rather than an error -- but it is still stated, because "0 rows"
        # alone reads as "the user has selected nothing".
        set lV [::ccbx::userAction IsSchematicViewActive]
        if {$lV != 1} {
            ::ccbx::note "no schematic view is active (IsSchematicViewActive =\
                          $lV), so there is nothing to report -- this is not the\
                          same as an empty selection"
            return
        }
        if {[catch {set lSel [GetSelectedObjects]} lErr]} {
            error "GetSelectedObjects failed: $lErr"
        }
        foreach lObj $lSel {
            if {![::ccbx::step]} { break }
            # GetTypeString(strType) : returns DboState, strType is `CString &`
            # (per the app note) -- an OUT parameter, exactly the contract
            # ::ccbx::str1 exists to honour.  Calling it with no argument fails
            # on arity, and because the failure was swallowed by a catch the
            # fallback below ran every time, so this column was ALWAYS the raw
            # ObjectTypeT integer.
            set lType [::ccbx::str1 $lObj GetTypeString]
            if {$lType eq ""} {
                catch {set lType [DboBaseObject_GetObjectType $lObj]}
            }
            ::ccbx::rec $lType [::ccbx::str1 $lObj GetName]
        }
    }
}

# ---------------------------------------------------------------------------
# props - effective properties of the FIRST selected object.
# Status-driven iterator: loops while [$st OK] == 1, NOT on NULL.
# ---------------------------------------------------------------------------
proc ::ccbx::props {} {
    ::ccbx::run {name value editable} {
        set lV [::ccbx::userAction IsSchematicViewActive]
        if {$lV != 1} {
            ::ccbx::note "no schematic view is active (IsSchematicViewActive =\
                          $lV), so no object could be read -- this is not an\
                          object with no properties"
            return
        }
        if {[catch {set lSel [GetSelectedObjects]} lErr]} {
            error "GetSelectedObjects failed: $lErr"
        }
        if {[llength $lSel] == 0} {
            ::ccbx::note "nothing is selected in Capture; props reads the FIRST\
                          selected object, so select one and call again"
            return
        }
        set lObj [lindex $lSel 0]
        set lSt  [::ccbx::state]
        # WHOLE-VIEW failure: props reports on exactly one object, so if its
        # property iterator will not open there is no partial answer to give --
        # "0 rows" would say the object has no properties, which is a different
        # and wrong claim.
        if {[catch {set lIt [$lObj NewEffectivePropsIter $lSt]} lErr]} {
            error "NewEffectivePropsIter failed on the selected object: $lErr"
        }
        ::ccbx::defer [list delete_DboEffectivePropsIter $lIt]

        set lNameB [::ccbx::buf]
        set lValB  [::ccbx::buf]
        set lType  [DboTclHelper_sMakeDboValueType]
        set lEdit  [DboTclHelper_sMakeInt]

        while {[::ccbx::step]} {
            if {[catch {set lIs [$lIt NextEffectiveProp $lNameB $lValB $lType $lEdit]} lErr]} {
                ::ccbx::degrade "NextEffectiveProp failed mid-iteration, the\
                                 remaining properties are MISSING --\
                                 [::ccbx::brief $lErr]"
                break
            }
            # status-shaped iterator: stop when the state stops being OK
            if {[catch {set lOk [$lIs OK]}] || $lOk != 1} { break }
            set lE ""
            catch {set lE [DboTclHelper_sGetInt $lEdit]}
            ::ccbx::rec [::ccbx::gs $lNameB] [::ccbx::gs $lValB] $lE
        }
    }
}

# ---------------------------------------------------------------------------
# hier - recursive occurrence walk.  Occurrences carry the per-instance refdes
# in a hierarchical design; instances alone do not.
# ---------------------------------------------------------------------------
proc ::ccbx::hierWalk {pOcc pDepth pStatus} {
    # Depth 0 IS the whole view: if the root's children iterator will not open
    # there is no tree at all, and "ok, 0 rows" would claim a flat design.
    # Deeper down, one failed iterator costs one subtree, so the answer is
    # degraded and the path that was cut off is named.
    if {[catch {set lIt [::ccbx::newChildrenIter $pOcc $pStatus]} lErr]} {
        if {$pDepth == 0} {
            error "NewChildrenIter failed on the root occurrence: $lErr\n\
                   The occurrence tree could not be opened at all. This is NOT\
                   a design with no hierarchy."
        }
        ::ccbx::degrade "NewChildrenIter failed at depth $pDepth under\
                         [::ccbx::str1 $pOcc GetPathName]: that whole SUBTREE is\
                         MISSING -- [::ccbx::brief $lErr]"
        return
    }
    set lTok [::ccbx::defer [list delete_DboOccurrenceChildrenIter $lIt]]
    while {[::ccbx::step]} {
        # Keeps its own catch, as it had before: one bad subtree must not take
        # out the whole tree.  ::ccbx::next itself does not catch.
        if {[catch {set lChild [::ccbx::next $lIt NextOccurrence $pStatus lOc]} lErr]} {
            ::ccbx::degrade "NextOccurrence raised at depth $pDepth, the\
                             remaining children are MISSING --\
                             [::ccbx::brief $lErr]"
            break
        }
        if {$lOc eq "end"} { break }
        if {$lOc eq "fail"} {
            # Depth 0 IS the whole view, same reasoning as the creation failure
            # above: a root walk that yields nothing because the advance failed
            # would claim a flat design.  Deeper down it costs one subtree.
            ::ccbx::iterStop [expr {$pDepth == 0 ? "view" : "object"}] \
                NextOccurrence "depth $pDepth under\
                [::ccbx::str1 $pOcc GetPathName]"
            break
        }
        set lIO [DboOccurrenceToDboInstOccurrence $lChild]
        if {$lIO eq "NULL"} { continue }

        set lPrim ""
        catch {set lPrim [$lIO IsPrimitive $pStatus]}
        # The reachable half of the instance-versus-occurrence designator split
        # described in ::ccbx::parts.  `refdes` is GetReferenceDesignator and
        # `designator` is GetDesignator -- two different getters on
        # DboInstOccurrence, and this is the ONE level in the whole library
        # where the occurrence-level designator can be read at all.  When they
        # disagree, the instance-level refdes that what=parts reports cannot be
        # right for every occurrence of a multiply-instantiated block.  DERIVED
        # from the signature surface; no live fixture has produced a differing
        # pair yet.
        ::ccbx::rec $pDepth \
            [::ccbx::str1 $lIO GetPathName] \
            [::ccbx::str1 $lIO GetReferenceDesignator] \
            [::ccbx::str1 $lIO GetDesignator] \
            [::ccbx::str1 $lIO GetPartValue] \
            $lPrim

        # A failed HasChildren does not blank a cell, it SKIPS A SUBTREE: the
        # occurrence is reported as a leaf and everything under it disappears
        # from the answer with no other trace.
        set lHas [::ccbx::opt HasChildren {$lIO HasChildren [::ccbx::gstate]}]
        if {$lHas eq ""} { set lHas 0 }
        # The depth bound is independent of the iteration budget: a cyclic
        # occurrence graph would otherwise recurse until the C stack blew.
        if {$lHas == 1 && $pDepth < 32} {
            ::ccbx::hierWalk $lIO [expr {$pDepth + 1}] $pStatus
        }
    }
    ::ccbx::release $lTok
}

proc ::ccbx::hier {} {
    ::ccbx::run {depth path refdes designator value primitive} {
        set lSt [::ccbx::state]
        set lD  [::ccbx::activeDesign $lSt]
        if {$lD eq ""} { return }

        if {[catch {set lHasRoot [$lD IsRootOccurrenceExisting]} lErr]} {
            error "IsRootOccurrenceExisting failed on the active design: $lErr"
        }
        if {$lHasRoot != 1} {
            ::ccbx::note "this design has NO root occurrence yet\
                          (IsRootOccurrenceExisting = $lHasRoot). The occurrence\
                          tree is built when the design is expanded/annotated,\
                          so this is not a design without hierarchy"
            return
        }

        # WHOLE-VIEW failure: without the root there is nothing to walk.
        if {[catch {set lRoot [$lD GetRootOccurrence $lSt]} lErr]} {
            error "GetRootOccurrence failed although IsRootOccurrenceExisting\
                   reported 1: $lErr"
        }
        ::ccbx::hierWalk $lRoot 0 $lSt
    }
}

# ---------------------------------------------------------------------------
# lib - enumerate an .olb (or .dsn) from a PRIVATE session, so the GUI session
# is untouched.  Read-only: no MarkModified, no SaveLib.
#
# NOT reachable from capture_inspect today: mcp_server.py's INSPECT_CALLS maps
# every `what` to a zero-argument proc, and this one needs a path.  It is kept
# rather than deleted because a private session is the only way to read a
# library WITHOUT disturbing the user's open design, and because it is now
# covered by mock/lib_test.tcl.  Wiring it up needs a one-line map entry plus a
# `path` argument in the tool schema.
#
# NextPackage/NextPart are the OBJECT-iterator shape and terminate on NULL
# (per the app note).  The status-shaped NAME iterators that wedged Capture
# during recon are the neighbouring NewPackageNamesIter /
# NewPartNamesIter + NextName, which this proc deliberately
# does not use.  An earlier comment here claimed the opposite about the code
# directly beneath it.
# ---------------------------------------------------------------------------
proc ::ccbx::lib {pPath} {
    ::ccbx::run {kind name detail} {
        if {$pPath eq ""} { error "::ccbx::lib needs a library path" }
        set lSess [DboTclHelper_sCreateSession]
        ::ccbx::defer [list delete_DboSession $lSess]
        set lSt   [::ccbx::state]
        set lNm   [::ccbx::cs $pPath]
        set lLib  [$lSess GetLib $lNm $lSt]
        if {$lLib eq "NULL"} {
            ::ccbx::rec error "cannot open" $pPath
            return
        }
        ::ccbx::defer [list $lSess RemoveLib $lLib]

        # Each iterator is HALF this view.  One failing still leaves a real
        # answer for the other half, so it degrades rather than raising -- but
        # a library listing that silently omits every package is a wrong answer
        # about a library, so the missing half is named.
        if {[catch {set lPIt [$lLib NewPackagesIter $lSt]} lErr]} {
            ::ccbx::degrade "NewPackagesIter failed on $pPath: the PACKAGE rows\
                             are MISSING -- [::ccbx::brief $lErr]"
        } else {
            set lTok [::ccbx::defer [list delete_DboLibPackagesIter $lPIt]]
            while {[::ccbx::step]} {
                set lPkg [::ccbx::next $lPIt NextPackage $lSt lOc]
                if {$lOc eq "end"} { break }
                if {$lOc eq "fail"} {
                    # Each iterator is HALF this view, so this degrades for the
                    # same reason its creation failure does.
                    ::ccbx::iterStop object NextPackage $pPath
                    break
                }
                ::ccbx::rec package [::ccbx::str1 $lPkg GetName] \
                                    [::ccbx::str1 $lPkg GetPCBFootprint]
            }
            ::ccbx::release $lTok
        }

        if {[catch {set lRIt [$lLib NewPartsIter $lSt]} lErr]} {
            ::ccbx::degrade "NewPartsIter failed on $pPath: the PART rows are\
                             MISSING -- [::ccbx::brief $lErr]"
        } else {
            set lTok [::ccbx::defer [list delete_DboLibPartsIter $lRIt]]
            while {[::ccbx::step]} {
                set lPart [::ccbx::next $lRIt NextPart $lSt lOc]
                if {$lOc eq "end"} { break }
                if {$lOc eq "fail"} {
                    ::ccbx::iterStop object NextPart $pPath
                    break
                }
                ::ccbx::rec part [::ccbx::str1 $lPart GetName] ""
            }
            ::ccbx::release $lTok
        }
    }
}

# ---------------------------------------------------------------------------
# NO TOP-LEVEL `return` BELOW THIS LINE -- OR ANYWHERE ABOVE IT.
#
# mcp_server.py builds one script as
#     <this whole file>\nset ::ccbx::MAX <n>\nreturn [<::ccbx::proc>]
# and capbridge.tcl evaluates it with `uplevel #0`.  In Tcl a top-level return
# terminates the ENTIRE evaluated script, so the file used to end with
#     return "capbridge_lib loaded"
# and the two appended lines never ran: no ::ccbx proc was ever called, max_iter
# was silently ignored, and ::ccb::ev coerced the resulting TCL_RETURN into
# success.  Every one of the 12 `what` values answered the literal string
# "capbridge_lib loaded" with status ok.  Anything this file needs to expose to
# a caller must be a proc, like the one below.
# ---------------------------------------------------------------------------
#
# /3, not /2: the OUTPUT CONTRACT changed in that revision (escaped values, the
# #notes block, comma-joined status flags), so a reader written for /2 would
# mis-parse a /3 frame and vice versa.  mcp_server.py detects the skew by
# requiring the #notes line, but the version row in `what=summary` is what a
# HUMAN reads, and leaving it at /2 would have made the two indistinguishable.
#
# /4: the FRAMING is unchanged -- a /3 reader parses a /4 frame correctly -- but
# the COLUMNS moved, and a reader that indexes them positionally does not.
# what=parts gained `occurrences` (appended, index 10) and what=hier gained
# `designator` (INSERTED at index 3, so value and primitive both shifted right).
# what=ports is new.  Anything reading columns by name is unaffected; anything
# reading them by number and expecting /3 is now wrong, which is why this moved.
proc ::ccbx::version {} { return "capbridge_lib/4" }
