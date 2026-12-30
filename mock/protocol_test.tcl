# protocol_test.tcl - end-to-end test of capbridge.tcl's wire protocol.
#
# Sources the REAL capbridge.tcl in Cadence's tclsh (Tcl 8.6.0, same major as
# Capture), loads the REAL stock capCommServer package from the Cadence install
# tree, opens REAL sockets and does REAL round trips. So the framing, the
# percent-encoding, the frame guards, the reentrancy guard, the read deadline
# and the cancellation-on-hangup rule are all exercised as shipped.
#
# WHICH HANDLER THIS DRIVES, and why it changed.
#   capbridge.tcl registers ::ccb::handleReq only `if {[catch {package require
#   capCommServer}]}`, i.e. only when the stock package is MISSING. It is
#   present in 17.2, so in a real Capture the registered handler is
#   ::capCommServer::ClientRequestHandler and ::ccb::handleReq is dead code.
#   The previous version of this file stubbed CapCommHandleRemoteRequest to
#   call ::ccb::handleReq directly, so every assertion validated the branch
#   that never runs. Now RegisterAction RECORDS registrations the way Capture's
#   does and CapCommHandleRemoteRequest dispatches from that registry, so the
#   suite follows whichever handler capbridge.tcl actually installed -- and
#   TEST 0 asserts that this is the stock one. The fallback gets its own
#   section (TEST 18) driven directly.
#
# The test client is deliberately NON-BLOCKING and event driven, like the real
# Python client. A blocking `gets` here would share this process's single event
# loop with the server and deadlock on any reply bigger than the socket buffer.
#
# What this does NOT prove: that Capture's own C++ CapCommHandleRemoteRequest ->
# _cdnOrTclRemoteRequestHandler marshalling behaves like this dispatch. That
# needs the live app.
#
# WHAT RUNNING IT DOES TO THIS COMPUTER. For the whole run it listens on
# 127.0.0.1:19925 with the real bridge, which has no authentication: any process
# on this computer, under any account, can execute Tcl in this tclsh through that
# port. TEST 25 and 26 also start background tclsh processes, write their scripts
# and results to files named capbridge_flood_* in %TEMP%, and push a large amount
# of loopback traffic for a few seconds. A child that never finishes is not
# killed by this suite.
#
#   tclsh mock/protocol_test.tcl

set gPass 0
set gFail 0
proc ok {pWhat pCond} {
    global gPass gFail
    if {[uplevel 1 [list expr $pCond]]} {
        incr gPass ; puts "  \[PASS\] $pWhat"
    } else {
        incr gFail ; puts "  \[FAIL\] $pWhat"
    }
}

set ::gPort 19925          ;# spare port: the real Capture holds 9925
set ::gLog ""              ;# everything ::ccb::log wrote to the Session Log

# --- stubs for the Capture-only surface ------------------------------------
proc DboTclHelper_sMakeCString {args} { return [lindex $args 0] }
proc DboState_WriteToSessionLog {pS} { append ::gLog "$pS\n" ; return "" }

# RegisterAction RECORDS, the way Capture's does, so the dispatch below can use
# the same registry instead of hard-coding a handler.
array set ::gActions {}
proc RegisterAction {pHook pEnable pA pCallback pB} {
    lappend ::gActions($pHook) $pCallback
    return 1
}
proc CapCommHandleRemoteRequest {pObj} {
    foreach lCb $::gActions(_cdnOrTclRemoteRequestHandler) { $lCb $pObj }
}

# The stock package lives beside the tclsh we are running:
#   .../tools/bin/tclsh.exe -> .../tools/capture/tclscripts/capCommunicationServer/tcl
# Putting it on auto_path BEFORE sourcing capbridge.tcl is what makes the
# `package require` inside it succeed, i.e. what reproduces a real Capture.
set gCapCommDir [file join [file dirname [file dirname [info nameofexecutable]]] \
                     capture tclscripts capCommunicationServer tcl]
if {[file isdirectory $gCapCommDir]} { lappend auto_path $gCapCommDir }

# A verb the drive-by tests look for. If the frame validator ever regresses,
# these fire and the assertions see it.
set ::gDriveBy ""
proc ::TESTMARK {pArg} { set ::gDriveBy $pArg ; return marked }

namespace eval ::ccb {
    variable mPort 19925
    variable mListener 0
}

# CAPBRIDGE_BRIDGE in the environment overrides which bridge file is driven,
# mirroring CAPBRIDGE_LIB in lib_test.tcl and CAPBRIDGE_MCP_SERVER in
# mock/mcp_test.py, and for the same reason: a test that has never been shown to
# FAIL against the pre-fix file has not been shown to test anything.  Until this
# existed, comparing meant editing capbridge.tcl in place, which README.md
# recorded as the reason no baseline had ever been run against this suite.
#
#     (save the pre-fix bridge as %TEMP%\old_bridge.tcl)
#     set CAPBRIDGE_BRIDGE=%TEMP%\old_bridge.tcl
set BRIDGE [file join [file dirname [info script]] .. capbridge.tcl]
if {[info exists ::env(CAPBRIDGE_BRIDGE)] && $::env(CAPBRIDGE_BRIDGE) ne ""} {
    set BRIDGE $::env(CAPBRIDGE_BRIDGE)
}
puts "bridge under test: $BRIDGE"
source $BRIDGE
puts "server: [::ccb::version]"
puts "capCommServer dir: $gCapCommDir"

# --- client helpers ---------------------------------------------------------
proc enc {pStr} { return [::ccb::enc $pStr] }

# Read from a socket until a whole line arrives (pUntil = line) or the peer
# closes (pUntil = eof), without ever blocking the shared event loop.
proc collectEvent {pSock pUntil} {
    set lC ""
    if {[catch {read $pSock} lC]} { set ::gCeof 1 ; set ::gCdone 1 ; return }
    append ::gCbuf $lC
    if {[eof $pSock]} { set ::gCeof 1 ; set ::gCdone 1 ; return }
    if {$pUntil eq "line" && [string first "\n" $::gCbuf] >= 0} { set ::gCdone 1 }
}
proc collect {pSock pTimeoutMs pUntil} {
    set ::gCbuf "" ; set ::gCeof 0 ; set ::gCdone 0
    fileevent $pSock readable [list collectEvent $pSock $pUntil]
    set lT [after $pTimeoutMs {set ::gCdone -1}]
    vwait ::gCdone
    after cancel $lT
    catch {fileevent $pSock readable {}}
    return [list [expr {$::gCdone == -1 ? "TIMEOUT" : "OK"}] $::gCbuf $::gCeof]
}

proc connect {} {
    set lS [socket 127.0.0.1 $::gPort]
    fconfigure $lS -blocking 0 -buffering none -translation lf -encoding iso8859-1
    return $lS
}

# One well-formed line, wait for one reply line.
proc request {pPayload {pTimeoutMs 5000}} {
    set lS [connect]
    puts -nonewline $lS "$pPayload\n" ; flush $lS
    lassign [collect $lS $pTimeoutMs line] lStatus lBuf
    catch {close $lS}
    if {$lStatus eq "TIMEOUT"} { return "TIMEOUT" }
    set lI [string first "\n" $lBuf]
    if {$lI < 0} { return "SEVERED:$lBuf" }
    return [string range $lBuf 0 [expr {$lI - 1}]]
}
proc call {pScript} { return [request "::ccb::ev [enc $pScript]"] }

# Send arbitrary bytes verbatim (no newline appended) and wait for the server to
# hang up. Returns {status buffer sawEof}.
proc rawtalk {pBytes {pTimeoutMs 4000}} {
    set lS [connect]
    puts -nonewline $lS $pBytes ; flush $lS
    lassign [collect $lS $pTimeoutMs eof] lStatus lBuf lEof
    catch {close $lS}
    return [list $lStatus $lBuf $lEof]
}

proc split_reply {pLine} {
    set pLine [string trimright $pLine "\r\n"]
    set lCode [lindex [split $pLine " "] 0]
    set lTok  [string range $pLine [expr {[string first " " $pLine] + 1}] end]
    return [list $lCode [::ccb::dec $lTok]]
}
proc first_line {pBuf} {
    set lI [string first "\n" $pBuf]
    if {$lI < 0} { return $pBuf }
    return [string range $pBuf 0 [expr {$lI - 1}]]
}

# Concurrent requests, for the reentrancy test. Each keeps its own buffer.
array set ::gAsyncBuf {}
set ::gAsyncDone 0
proc asyncEvent {pName pSock} {
    set lC ""
    if {[catch {read $pSock} lC]} { set lC "" }
    append ::gAsyncBuf($pName) $lC
    if {[string first "\n" $::gAsyncBuf($pName)] >= 0 || [eof $pSock]} {
        catch {fileevent $pSock readable {}}
        catch {close $pSock}
        incr ::gAsyncDone
    }
}
proc async {pName pScript} {
    set lS [connect]
    set ::gAsyncBuf($pName) ""
    fileevent $lS readable [list asyncEvent $pName $lS]
    puts -nonewline $lS "::ccb::ev [enc $pScript]\n" ; flush $lS
    return $lS
}

# ===========================================================================
puts "TEST 0: FIXED - the suite drives the SHIPPED handler, not the dead one"
ok "stock capCommServer loaded"     {[package provide capCommServer] ne ""}
ok "shipped handler is registered" \
    {[lsearch -exact $::gActions(_cdnOrTclRemoteRequestHandler) ::capCommServer::ClientRequestHandler] >= 0}
ok "::ccb::handleReq NOT registered (dead branch in 17.2)" \
    {[lsearch -exact $::gActions(_cdnOrTclRemoteRequestHandler) ::ccb::handleReq] < 0}
ok "exit hook registered"           {[info exists ::gActions(_cdnOrAtCaptureExit)]}

puts "TEST 1: basic eval"
lassign [split_reply [call {return "hello"}]] code text
ok "code 0"                    {$code eq "0"}
ok "value returned"            {$text eq "hello"}

lassign [split_reply [call {expr {6*7}}]] code text
ok "expression value"          {$code eq "0" && $text eq "42"}

puts "TEST 2: framing hazards (braces, newlines, quotes, dollars)"
set lTricky "set x {a{b}c}\nset y \"line1\nline2\tTAB\\\\back\"\nreturn \"\$x|\$y\""
lassign [split_reply [call $lTricky]] code text
ok "survives braces/newlines/quotes" {$code eq "0" && [string match "a{b}c|line1*" $text]}

puts "TEST 3: CJK round trip (BMP)"
# Built from \u escapes on purpose. A literal here would be decoded with the
# system encoding when tclsh READS this file (for example cp950 on a
# Traditional Chinese Windows) while the
# file is written as UTF-8, so a literal would test the file's encoding rather
# than the bridge's. Codepoints are unambiguous in any source encoding.
#   U+7E41=32321  U+9AD4=39636  U+4E2D=20013  U+6587=25991   (fan ti zhong wen)
set lCJK [format %c%c%c%c 32321 39636 20013 25991]
set lDIAN [format %c 38651]                      ;# U+96FB
lassign [split_reply [call "return \"$lCJK\""]] code text
ok "CJK exact round trip"      {$text eq $lCJK}
ok "4 characters, not bytes"   {[string length $text] == 4}

lassign [split_reply [call "set s \"$lCJK\"; return \[string length \$s\]"]] code text
ok "inbound CJK decoded"       {$text eq "4"}

# the wire really is UTF-8 percent-encoding: U+96FB must be %E9%9B%BB
ok "wire encoding is UTF-8 %XX" {[::ccb::enc $lDIAN] eq "%E9%9B%BB"}

puts "TEST 4: Tcl error carries errorInfo"
lassign [split_reply [call {expr {1/0}}]] code text
ok "code 1"                    {$code eq "1"}
ok "message present"           {[string match "*divide by zero*" $text]}
ok "errorInfo attached"        {[string match "*errorInfo*" $text]}

puts "TEST 5: `return -code error` must NOT report success"
lassign [split_reply [call {return -code error "explicit failure"}]] code text
ok "reported as FAILURE (was 0)" {$code eq "1"}
ok "message preserved"           {[string match "*explicit failure*" $text]}

puts "TEST 6: plain top-level return is still success"
lassign [split_reply [call {return "plain"}]] code text
ok "code 0"                    {$code eq "0" && $text eq "plain"}

puts "TEST 7: empty script must answer, not hang -- and now hang up"
lassign [rawtalk "::ccb::ev \n" 4000] status buf sawEof
ok "did not time out"          {$status ne "TIMEOUT"}
lassign [split_reply [first_line $buf]] code text
ok "reported as error"         {$code eq "1"}
ok "explains the malformed frame" {[string match "*malformed request frame*" $text]}
ok "FIXED - connection closed, not left readable" {$sawEof == 1}

puts "TEST 8: garbage frame is rejected, server survives"
lassign [rawtalk "totally bogus payload with too many words\n" 4000] status buf sawEof
ok "answered (not hung)"       {$status ne "TIMEOUT"}
ok "connection closed"         {$sawEof == 1}
lassign [split_reply [call {return "still alive"}]] code text
ok "server still serving"      {$code eq "0" && $text eq "still alive"}

puts "TEST 9: large payload"
lassign [split_reply [call {return [string repeat A 200000]}]] code text
ok "200k chars intact"         {[string length $text] == 200000}

puts "TEST 10: NUL byte survives"
lassign [split_reply [call {return "A[format %c 0]B"}]] code text
ok "3 chars incl NUL"          {[string length $text] == 3}

puts "TEST 11: reply frame carries no stray CR (server pins -translation lf)"
set lRaw [call {return "crtest"}]
ok "no CR in the raw reply line" {[string first "\r" $lRaw] == -1}

# ===========================================================================
puts "TEST 12: FIXED (CRITICAL) - the verb is validated, not just the arity"
# v1 checked `llength == 2` and then handed element 0 to the handler as a proc
# name, so ANY 2-element line ran an arbitrary Tcl command on Capture's main
# thread. `exit 0` is the same code path as this marker and terminates
# Capture.exe with the user's unsaved design in it.
set ::gDriveBy ""
lassign [rawtalk "::TESTMARK PWNED\n" 4000] status buf sawEof
ok "arbitrary verb NOT executed"     {$::gDriveBy eq ""}
ok "connection closed on the spot"   {$sawEof == 1}
lassign [split_reply [first_line $buf]] code text
ok "reported as an error"            {$code eq "1"}
ok "names the only accepted verb"    {[string match "*::ccb::ev*" $text]}
ok "says nothing was evaluated"      {[string match "*nothing was evaluated*" $text]}

# The lowercase core builtin is just as fatal and was equally reachable.
set ::gDriveBy ""
lassign [rawtalk "exit 0\n" 4000] status buf sawEof
ok "`exit 0` rejected (this used to kill the process)" {$sawEof == 1}
lassign [split_reply [call {return "survived exit"}]] code text
ok "server survived it"              {$text eq "survived exit"}

puts "TEST 13: FIXED (CRITICAL) - drive-by from a browser-shaped POST"
# The proof that motivated this: v1 drained one connection line by line until
# something parsed as a 2-element list, so a cross-origin
# fetch(url,{mode:'no-cors',method:'POST',body:'...'}) got its BODY executed.
# Port 9925 is not on Chrome's blocked-port list.
set ::gDriveBy ""
set lPost "POST / HTTP/1.1\r\nHost: 127.0.0.1:$::gPort\r\nContent-Type: text/plain\r\nContent-Length: 20\r\n\r\n::TESTMARK DRIVE_BY\n"
lassign [rawtalk $lPost 4000] status buf sawEof
ok "POST body NOT executed"          {$::gDriveBy eq ""}
ok "socket closed, not drained"      {$sawEof == 1}
lassign [split_reply [call {return "alive after post"}]] code text
ok "server survived"                 {$text eq "alive after post"}

# Same shape, delivered one line at a time: the very first line must end it.
set ::gDriveBy ""
set lS [connect]
puts -nonewline $lS "POST / HTTP/1.1\r\n" ; flush $lS
lassign [collect $lS 4000 eof] status buf sawEof
catch {close $lS}
ok "line-at-a-time drive-by dies on line 1" {$sawEof == 1 && $::gDriveBy eq ""}

puts "TEST 14: FIXED (CRITICAL) - a peer that never sends a newline cannot"
puts "         freeze the event loop"
# v1's ::ccb::accept never set -blocking 0, so the `gets` inside the fileevent
# handler was a BLOCKING read on Capture's UI thread. One connection holding an
# unterminated line froze the whole application.
set lStall [socket 127.0.0.1 $::gPort]
fconfigure $lStall -blocking 0 -buffering none -translation lf
puts -nonewline $lStall "::ccb::ev [enc {return stalled}]"   ;# NO newline, ever
flush $lStall
lassign [split_reply [call {return "not frozen"}]] code text
ok "server answers while a peer holds an unterminated frame" {$text eq "not frozen"}
lassign [split_reply [call {expr {2+2}}]] code text
ok "and keeps answering"             {$text eq "4"}
catch {close $lStall}

puts "TEST 15: per-connection read deadline closes a stalled peer"
set ::ccb::mReadMs 800
set lStall2 [socket 127.0.0.1 $::gPort]
fconfigure $lStall2 -blocking 0 -buffering none -translation lf -encoding iso8859-1
puts -nonewline $lStall2 "::ccb::ev PARTIALFRAME" ; flush $lStall2
lassign [collect $lStall2 4000 eof] status buf sawEof
catch {close $lStall2}
ok "deadline fired and closed it"    {$sawEof == 1}
lassign [split_reply [first_line $buf]] code text
ok "and said why"                    {[string match "*no complete request frame*" $text]}
set ::ccb::mReadMs 15000

puts "TEST 16: FIXED (HIGH) - a request arriving mid-request is REFUSED,"
puts "         not run nested"
# Proved on real tclsh against v1: outer script pumping the loop gave
# OUTER_BEGIN -> INNER -> OUTER_END. The damage is not interleaved output: a
# nested ::ccbx::finish calls DboTclHelper_sReleaseAllCreatedPtrs, which frees
# every outstanding allocation process-wide, so it is a use-after-free on the
# outer call's still-live CStrings and iterators.
set ::TRACE {}
set ::gAsyncDone 0
async outer {lappend ::TRACE OUTER_BEGIN
             set ::gPump 0
             after 600 {set ::gPump 1}
             vwait ::gPump
             lappend ::TRACE OUTER_END
             return outer_ok}
after 200 [list async inner {lappend ::TRACE INNER ; return inner_ok}]
set lT [after 8000 {set ::gAsyncDone 99}]
while {$::gAsyncDone < 2} { vwait ::gAsyncDone }
after cancel $lT
ok "both requests answered"           {$::gAsyncDone == 2}
ok "inner did NOT execute nested"     {$::TRACE eq {OUTER_BEGIN OUTER_END}}
lassign [split_reply [first_line $::gAsyncBuf(outer)]] code text
ok "outer completed normally"         {$code eq "0" && $text eq "outer_ok"}
lassign [split_reply [first_line $::gAsyncBuf(inner)]] code text
ok "inner refused with code 1"        {$code eq "1"}
ok "refusal says BUSY"                {[string match "*BUSY*" $text]}
ok "refusal names the use-after-free" {[string match "*sReleaseAllCreatedPtrs*" $text]}
ok "refusal promises nothing ran"     {[string match "*no partial edit*" $text]}
ok "refusal is bridge-prefixed for the client" {[string match "capbridge: *" $text]}
ok "busy flag cleared afterwards"     {$::ccb::mBusy == 0}
lassign [split_reply [call {return "serial again"}]] code text
ok "serial requests still work"       {$text eq "serial again"}

puts "TEST 17: FIXED (MAJOR) - a caller that hung up is not executed later"
# The timeout-then-retry double-apply: v1 read whatever the kernel had buffered
# whenever the event loop next ran, so a request the client had already given
# up on and reported FAILED still ran. This is the bridge's only cancellation.
set ::gAbandoned 0
set lS [socket 127.0.0.1 $::gPort]
fconfigure $lS -blocking 1 -buffering none -translation lf
puts -nonewline $lS "::ccb::ev [enc {set ::gAbandoned 1 ; return oops}]\n"
flush $lS
close $lS
set lT [after 500 {set ::gTick 1}] ; vwait ::gTick
ok "abandoned request was discarded unexecuted" {$::gAbandoned == 0}
lassign [split_reply [call {return "healthy"}]] code text
ok "server unaffected"                {$text eq "healthy"}

puts "TEST 18: one request per connection"
set lS [connect]
puts -nonewline $lS "::ccb::ev [enc {return one}]\n" ; flush $lS
lassign [collect $lS 4000 line] status buf
lassign [split_reply [first_line $buf]] code text
ok "first frame answered"             {$code eq "0" && $text eq "one"}
set ::gSecond 0
puts -nonewline $lS "::ccb::ev [enc {set ::gSecond 1 ; return two}]\n" ; flush $lS
lassign [collect $lS 4000 eof] status buf2 sawEof
catch {close $lS}
ok "second frame not executed"        {$::gSecond == 0}
ok "spent connection closed"          {$sawEof == 1}

puts "TEST 19: corrupt percent-escape is rejected, not silently mis-decoded"
# ::ccb::dec used `scan $lHex %x lV` and left lV at the PREVIOUS character's
# value when the escape was bad, so a corrupt token decoded into a plausible
# but wrong script instead of failing.
lassign [split_reply [request "::ccb::ev %ZZ"]] code text
ok "reported as an error"             {$code eq "1"}
ok "names the escape"                 {[string match "*percent-escape*" $text]}
ok "bridge-prefixed"                  {[string match "capbridge: *" $text]}
lassign [split_reply [request "::ccb::ev abc%4"]] code text
ok "truncated escape at end rejected" {$code eq "1" && [string match "*percent-escape*" $text]}

puts "TEST 20: the FALLBACK handler (only live where capCommServer is absent)"
# Never registered in 17.2, so drive it directly. A file stands in for the
# socket; handleReq only ever does puts/flush on it.
set lPath [file join $::env(TEMP) capbridge_handlereq_[pid].tmp]
set lFh [open $lPath w] ; fconfigure $lFh -translation lf
::ccb::handleReq [list ::ccb::ev [enc {return fallback_ok}] $lFh]
::ccb::handleReq [list ::nosuchproc_at_all xyz $lFh]
close $lFh
set lFh [open $lPath r] ; fconfigure $lFh -translation lf
set lOut [read $lFh] ; close $lFh
file delete $lPath
set lLines [split [string trimright $lOut "\n"] "\n"]
lassign [split_reply [lindex $lLines 0]] code text
ok "fallback writes a well formed frame" {$code eq "0" && $text eq "fallback_ok"}
lassign [split_reply [lindex $lLines 1]] code text
ok "fallback names what failed"          {$code eq "1" && [string match "*capbridge handler error*" $text]}

puts "TEST 21: LOW - bgerror is defined and logs instead of popping a dialog"
ok "bgerror exists"                   {[info commands ::bgerror] ne ""}
set ::gLog ""
ok "calling it does not raise"        {[catch {::bgerror "synthetic background error"}] == 0}
ok "it reached the Session Log"       {[string match "*synthetic background error*" $::gLog]}

puts "TEST 22: ::ccb::reset clears a stuck busy flag"
set ::ccb::mBusy 1
ok "reset restarts the listener"      {[string match "*listening*" [::ccb::reset]]}
ok "and clears mBusy"                 {$::ccb::mBusy == 0}
lassign [split_reply [call {return "after reset"}]] code text
ok "bridge works after reset"         {$text eq "after reset"}

puts "TEST 23: FIXED (MEDIUM) - port-in-use explains itself"
# v1 called ::ccb::start unconditionally on the last line with no catch, so
# sourcing the file while the port was held aborted the source with a raw
# socket error naming no port, no PID and no remedy -- and left mListener 0 so
# ::ccb::reset failed identically.
::ccb::stop
proc hogAccept {s a p} { catch {close $s} }
set lHog [socket -server hogAccept -myaddr 127.0.0.1 $::gPort]
set lRc [catch {::ccb::start} lErr]
ok "raises instead of aborting the source" {$lRc == 1}
ok "names the port"                   {[string match "*127.0.0.1:$::gPort*" $lErr]}
ok "gives the netstat remedy"         {[string match "*netstat -ano*" $lErr]}
ok "offers another port"              {[string match "*::ccb::start [expr {$::gPort + 1}]*" $lErr]}
ok "tells the owner how to free it"   {[string match "*::ccb::stop*" $lErr]}
ok "mListener left 0 so reset can retry" {$::ccb::mListener == 0}
catch {close $lHog}
ok "and ::ccb::start works once freed" {[string match "*listening*" [::ccb::start]]}

# ===========================================================================
# Flood harness for TESTs 25 and 26.
#
# WHY A SEPARATE PROCESS, and why TEST 14/15 could not see this defect.
#   TEST 14's peer sends once and then WAITS, and TEST 15's peer sends a partial
#   frame and then waits. That is the sub-case where `read` with no byte count
#   returns anyway, because no more data is available -- so both passed against
#   a server that could still be frozen solid by a peer that never stops
#   writing. A writer inside THIS process cannot reproduce it either: it shares
#   the one event loop with the server, so it cannot be writing while the server
#   is reading. The attacker has to be a real second process with its own
#   scheduler, blocking on a full TCP window rather than on this loop.
# ---------------------------------------------------------------------------
set ::gFloodTmp {}

# WHY THE INNOCENT PEER IS ALSO A SEPARATE PROCESS.
#   The obvious design -- flood from a child, measure round trips from here --
#   cannot work, and the measurements that say so are worth keeping. The freeze
#   begins about 30 ms after the child is launched and lasts the entire flood,
#   so THIS process is inside a single blocked ::ccb::recv for the whole window:
#   it cannot notice the child became ready, cannot issue a probe, and cannot
#   time one. Instrumented against the unfixed file, the suite saw
#   `LAUNCH @0ms / READY @3035ms / one ::ccb::recv call dur=3005ms at=30ms`, and
#   the probe loop that ran afterwards measured a completely idle server: 2446
#   round trips, worst 2 ms, every latency assertion green with the defect wide
#   open. An observer that shares the frozen loop can only ever report on the
#   time after the freeze. So the peer that has to keep being served during the
#   flood gets its own process, and this process measures the freeze directly
#   instead, as the gap between its own heartbeat ticks.
#
# Writes a child to a temp file and launches it detached. pMode is nonewline or
# postframe (attacker) or probe (innocent peer). Returns {resultFile readyFile}.
proc floodChild {pMode pMs} {
    set lTag [pid]_$pMode
    set lRes [file join $::env(TEMP) capbridge_flood_$lTag.txt]
    set lRdy [file join $::env(TEMP) capbridge_flood_$lTag.rdy]
    set lSrc [file join $::env(TEMP) capbridge_flood_$lTag.tcl]
    set lLog [file join $::env(TEMP) capbridge_flood_$lTag.log]
    foreach f [list $lRes $lRdy $lSrc $lLog] { catch {file delete $f} }
    lappend ::gFloodTmp $lRes $lRdy $lSrc $lLog

    set lFh [open $lSrc w]
    puts $lFh {
        lassign $argv gPort gMode gMs gRes gRdy

        # --- innocent peer: ordinary round trips, each one timed -------------
        if {$gMode eq "probe"} {
            proc pread {s} {
                if {[catch {read $s} c]} { set ::pdone 1 ; return }
                append ::pbuf $c
                if {[string first "\n" $::pbuf] >= 0 || [eof $s]} { set ::pdone 1 }
            }
            set n 0 ; set okc 0 ; set mx 0
            set fh [open $gRdy w] ; puts $fh ok ; close $fh
            set t0 [clock milliseconds]
            while {[clock milliseconds] - $t0 < $gMs} {
                set s0 [clock milliseconds]
                set ::pbuf "" ; set ::pdone 0
                set bad [catch {
                    set s [socket 127.0.0.1 $gPort]
                    fconfigure $s -blocking 0 -buffering none -translation lf \
                                  -encoding iso8859-1
                    puts -nonewline $s "::ccb::ev return%20%22probe%22\n"
                    flush $s
                    fileevent $s readable [list pread $s]
                    set tid [after 10000 {set ::pdone -1}]
                    vwait ::pdone
                    after cancel $tid
                    close $s
                }]
                set d [expr {[clock milliseconds] - $s0}]
                incr n
                if {$d > $mx} { set mx $d }
                if {!$bad && $::pdone == 1 && [string match "0 *probe*" $::pbuf]} {
                    incr okc
                }
                # Throttle. Unthrottled this peer opened ~3800 connections in
                # 3.5 s and ~930 of them failed to connect at all -- ephemeral
                # ports in TIME_WAIT, nothing to do with the bridge. A peer that
                # exhausts the machine's port table is not the innocent peer
                # this test is about, and its failures would be read as the
                # server dropping requests.
                after 5
            }
            set fh [open $gRes w]
            puts $fh [list $n $okc $mx]
            close $fh
            exit 0
        }

        # --- attacker --------------------------------------------------------
        set s [socket 127.0.0.1 $gPort]
        # -translation binary IS THE TEST. Measured against the unfixed file:
        # with `-buffering none -translation lf -encoding
        # iso8859-1` this attacker sustains 28.8 MB/s and the server CUT IT OFF
        # at 5.8 MB -- every assertion below went green against a server that
        # was still wide open. The per-write encoding pass leaves a user-space
        # gap of about a millisecond, the reader drains the socket inside it and
        # the unbounded `read` returns, which is the dribble sub-case that was
        # already fixed. With -translation binary there is no conversion pass,
        # the writer sustains 55 MB/s, the socket is never momentarily empty and
        # the unbounded read never returns: 111.8 MB pushed, never disconnected.
        # A real attacker writes raw bytes, so this is also the honest shape.
        fconfigure $s -blocking 1 -buffering full -buffersize 1048576 \
                      -translation binary
        set chunk [string repeat A 65536]
        set pushed 0
        set disc 0
        set fh [open $gRdy w] ; puts $fh ok ; close $fh
        set t0 [clock milliseconds]
        if {$gMode eq "postframe"} {
            # A COMPLETELY WELL FORMED frame: 2 elements, element 0 is literally
            # ::ccb::ev, the token is a valid percent-encoding of `return 1`,
            # newline terminated. Nothing here is a framing test -- this frame
            # is ACCEPTED. What follows it is the point: the post-frame read is
            # a second unbounded read, and no amount of frame validation can
            # protect a read that runs after the frame already passed.
            #
            # The frame and the first flood chunk go out in ONE write, and that
            # is the difference between a test and a decoration. Sent alone, the
            # frame can be dispatched and the connection marked spent before a
            # single flood byte arrives -- the post-frame read then sees nothing,
            # the peer is dropped on the next event, and the test PASSES against
            # the unfixed file. Measured: 0.0 MB pushed, disconnected in 2 ms,
            # every assertion green, defect wide open. Arriving together makes
            # the post-frame read certain to face the flood.
            if {[catch {puts -nonewline $s "::ccb::ev return%201\n$chunk"
                        flush $s}]} {
                set disc 1
            } else {
                incr pushed 65536
            }
        }
        # Write CONTINUOUSLY. Never pause: a pause is what lets an unbounded
        # read return, and it is the only reason the earlier tests passed.
        while {!$disc && [clock milliseconds] - $t0 < $gMs} {
            if {[catch {puts -nonewline $s $chunk ; flush $s}]} {
                set disc 1 ; break
            }
            incr pushed 65536
        }
        catch {close $s}
        set fh [open $gRes w]
        puts $fh [list $pushed $disc [expr {[clock milliseconds] - $t0}]]
        close $fh
    }
    close $lFh
    exec [info nameofexecutable] $lSrc $::gPort $pMode $pMs $lRes $lRdy \
         >& $lLog &
    return [list $lRes $lRdy]
}

# Heartbeat. A 25 ms repeating `after` records when it actually ran, so the
# largest gap between consecutive ticks is exactly how long this event loop was
# unavailable -- which in Capture is how long the application was frozen and
# nothing repainted. This is the defect stated as a number, and unlike a round
# trip issued from here it is armed BEFORE the freeze starts, so it survives it.
proc floodTick {} {
    lappend ::gTicks [clock milliseconds]
    set ::gTickAfter [after 25 floodTick]
}
proc floodTickStart {} {
    set ::gTicks {} ; set ::gTickAfter ""
    floodTick
}
proc floodTickStop {} {
    catch {after cancel $::gTickAfter}
    set lMax 0
    for {set lI 1} {$lI < [llength $::gTicks]} {incr lI} {
        set lD [expr {[lindex $::gTicks $lI] - [lindex $::gTicks [expr {$lI - 1}]]}]
        if {$lD > $lMax} { set lMax $lD }
    }
    return $lMax
}

# vwait rather than `after N; ...` so the server's event loop keeps turning --
# it has to, or the attacker's connection is never even accepted.
proc floodWait {pPath pMs {pTick 100}} {
    set lT0 [clock milliseconds]
    while {[clock milliseconds] - $lT0 < $pMs} {
        if {[file exists $pPath]} {
            set lFh [open $pPath r] ; set lC [read $lFh] ; close $lFh
            if {[string trim $lC] ne ""} { return [string trim $lC] }
        }
        set ::gTickF 0
        after $pTick {set ::gTickF 1}
        vwait ::gTickF
    }
    return ""
}

proc floodReport {pWhat pStats pProbe pStall} {
    lassign $pStats lPushed lDisc lMs
    lassign $pProbe lN lOk lMax
    puts [format "         %s: pushed %.1f MB in %s ms, disconnected=%s;\
 peer %s round trips (%s ok), worst %s ms; event loop stalled %d ms" \
          $pWhat [expr {$lPushed / 1048576.0}] $lMs $lDisc $lN $lOk $lMax $pStall]
}

# One flood variant, three vantage points at once: the attacker in its own
# process, an innocent peer in a third process, and this process timing its own
# heartbeat. Returns {attackerStats peerStats stallMs}.
proc floodRun {pMode pMs} {
    lassign [floodChild probe [expr {$pMs + 1000}]] lPRes lPRdy
    ok "innocent peer process started"    {[floodWait $lPRdy 20000 20] ne ""}
    floodTickStart
    lassign [floodChild $pMode $pMs] lARes lARdy
    set lStats [floodWait $lARes 30000]
    set lStall [floodTickStop]
    set lProbe [floodWait $lPRes 30000]
    return [list $lStats $lProbe $lStall]
}

puts "TEST 24: a frame LARGER than one read chunk still assembles"
# The failure mode a byte count could introduce. mcp_server.py pushes the whole
# of capbridge_lib.tcl ahead of every capture_inspect call and percent-encoding
# roughly doubles it, so a legitimate frame is already tens of KB and growing --
# if a bounded read could not span chunks, capture_inspect would break on the
# day the library crossed 64 KB.
# The recv wrapper is the assertion that the read really is bounded: 1.2 MB
# needs ~19 turns of the event loop at 64 KB each. If the byte count is ever
# deleted this test fails HERE, one line before the flood tests fail.
set ::gRecvCalls 0
rename ::ccb::recv ::ccb::recv_real
proc ::ccb::recv {pSock} { incr ::gRecvCalls ; ::ccb::recv_real $pSock }
set lPad [string repeat . 400000]         ;# non-alnum: 1 byte -> 3 token chars
lassign [split_reply [call "set s {$lPad} ; return \[string length \$s\]"]] code text
rename ::ccb::recv ""
rename ::ccb::recv_real ::ccb::recv
ok "1.2 MB frame arrived intact"      {$text eq "400000"}
ok "code 0"                           {$code eq "0"}
ok "and it took many bounded reads"   {$::gRecvCalls >= 5}
puts "         (assembled in $::gRecvCalls readable events)"

puts "TEST 25: FIXED (CRITICAL) - a peer writing CONTINUOUSLY with no newline"
puts "         cannot freeze the event loop or grow the process"
# ::ccb::recv read with `read $pSock` -- no byte count -- so on the non-blocking
# channel it consumed for as long as data was AVAILABLE. Against the shipped
# file: 199.7 MB pushed in 3.0 s against a 4 MB cap, working set 8.9 -> 205.0 MB
# LINEARLY, one innocent round trip in the whole window at 3556 ms. The cap
# could not fire because it is only tested after read returns, and ::ccb::expire
# could not fire because the loop that runs its timer was the blocked one.
lassign [floodRun nonewline 2500] lStats lProbe lStall
ok "attacker reported back"           {$lStats ne ""}
ok "innocent peer reported back"      {$lProbe ne ""}
floodReport "no-newline" $lStats $lProbe $lStall
lassign $lStats lPushed lDisc lElapsed
lassign $lProbe lN lOk lMax
ok "flood was CUT OFF, not absorbed"  {$lDisc == 1}
ok "bounded well under an unbounded read's 199.7 MB" {$lPushed < 67108864}
ok "event loop never stalled (was 3005 ms)"  {$lStall < 500}
ok "innocent peer kept being served"  {$lN >= 100}
ok "every one of its round trips answered" {$lOk == $lN}
ok "peer's worst round trip under 1 s (was 3556 ms)" {$lMax < 1000}

puts "TEST 26: FIXED (CRITICAL) - the SAME freeze after a perfectly legal frame"
# The second instance, and the reason a one-line fix is not enough. The frame
# below is valid and accepted; the hole is the post-frame read that looks for
# trailing bytes and EOF. Measured with only the first read bounded: still
# 197.8 MB pushed, 203.9 MB peak working set, worst probe 3763 ms.
lassign [floodRun postframe 2500] lStats lProbe lStall
ok "attacker reported back"           {$lStats ne ""}
ok "innocent peer reported back"      {$lProbe ne ""}
floodReport "post-frame" $lStats $lProbe $lStall
lassign $lStats lPushed lDisc lElapsed
lassign $lProbe lN lOk lMax
ok "flood was CUT OFF, not absorbed"  {$lDisc == 1}
ok "bounded well under an unbounded read's 197.8 MB" {$lPushed < 67108864}
ok "event loop never stalled (was 2976 ms)"  {$lStall < 500}
ok "innocent peer kept being served"  {$lN >= 100}
ok "every one of its round trips answered" {$lOk == $lN}
ok "peer's worst round trip under 1 s (was 3763 ms)" {$lMax < 1000}

foreach f $::gFloodTmp { catch {file delete $f} }

lassign [split_reply [call {return "alive after floods"}]] code text
ok "bridge healthy after both floods" {$text eq "alive after floods"}

puts "TEST 27: the bgerror LEAVE-ALONE branch, which had never been executed"
# tclsh has no pre-existing ::bgerror, so sourcing the file only ever ran the
# INSTALL branch (TEST 21). The untested branch is the one that matters in
# Capture: if Tk is loaded, Tk owns ::bgerror and capbridge must not steal it.
# capbridge.tcl factors the decision into ::ccb::installBgerror precisely so
# this can be driven; it is safe to call again.
rename ::bgerror ::bgerror_capbridge_own
set ::gForeignRan 0
proc ::bgerror {pMsg} { set ::gForeignRan 1 ; return }
set ::gLog ""
ok "reports that it kept the existing handler" {[::ccb::installBgerror] eq "kept"}
::bgerror "synthetic foreign background error"
ok "the pre-existing handler still runs (not stolen)" {$::gForeignRan == 1}
ok "and it said so in the Session Log"  {[string match "*left alone*" $::gLog]}
ok "naming the residual modal-dialog risk" {[string match "*modal dialog*" $::gLog]}
rename ::bgerror ""
rename ::bgerror_capbridge_own ::bgerror
ok "install branch still reports 'installed' on a bare session" \
    {[rename ::bgerror ""] eq "" && [::ccb::installBgerror] eq "installed"}
set ::gLog ""
::bgerror "synthetic background error"
ok "and capbridge's own handler is back in place" \
    {[string match "*synthetic background error*" $::gLog]}

puts "TEST 28: an over-cap frame whose NEWLINE arrives in the SAME chunk"
# THE HOLE THIS CLOSES.  The mMaxFrame check above the newline search only runs
# while NO newline has been seen, so a frame that arrived complete -- newline
# included -- inside one 64 KB read skipped it entirely, and up to
# mMaxFrame + 65535 bytes was evaluated at uplevel #0.  The cap the docs promise
# was not the cap that shipped.
#
# mMaxFrame is lowered here rather than pushing 4 MB, the same way TEST 15
# lowers mReadMs.  It MUST be restored explicitly: capbridge.tcl:47-57
# initialises these under `if {![info exists ...]}`, so re-sourcing the file
# does NOT put it back, and neither does ::ccb::reset.
set lRealMax $::ccb::mMaxFrame
set ::ccb::mMaxFrame 500

# Build a request frame of an EXACT encoded length.  ::ccb::enc keeps
# [A-Za-z0-9] one byte for one character (capbridge.tcl:63-75), so a trailing
# run of A's tunes the frame to the byte.
proc frame_exactly {pWant pScript} {
    set lPrefix "::ccb::ev "
    set lBase [expr {[string length $lPrefix] + [string length [enc $pScript]]}]
    if {$lBase > $pWant} { return "" }
    append pScript [string repeat A [expr {$pWant - $lBase}]]
    return "$lPrefix[enc $pScript]"
}

# BOTH SIDES OF THE BOUNDARY.  The guard measures lLine, which EXCLUDES the
# terminating newline (capbridge.tcl:291-292), and the test is `> mMaxFrame`.
# Checking only the reject side would pass just as happily against an
# off-by-one that counted the newline and refused legal frames.
set ::gOversizeRan 0
set lAtCap [frame_exactly 500 {set ::gOversizeRan 1 ; set p A}]
ok "the fixture really is exactly mMaxFrame bytes" {[string length $lAtCap] == 500}
lassign [split_reply [request "$lAtCap"]] code text
ok "a frame of EXACTLY mMaxFrame is accepted"  {$code eq "0"}
ok "...and it really was evaluated"            {$::gOversizeRan == 1}

set ::gOversizeRan 0
set ::gLog ""
set lOver [frame_exactly 501 {set ::gOversizeRan 1 ; set p A}]
ok "the fixture really is mMaxFrame+1 bytes" {[string length $lOver] == 501}
lassign [rawtalk "$lOver\n"] lStatus lBuf lEof
lassign [split_reply [first_line $lBuf]] code text
ok "one byte over the cap is REFUSED"          {$code eq "1"}
ok "...the reply says so, with the byte count" \
    {[string match "*501 bytes exceeds the 500 byte cap*" $text]}
ok "...it was NOT evaluated"                   {$::gOversizeRan == 0}
ok "...and the connection was closed"          {$lEof == 1}
ok "...the Session Log names the same-chunk case" \
    {[string match "*same chunk as its newline*" $::gLog]}

set ::ccb::mMaxFrame $lRealMax
ok "mMaxFrame restored to its shipped default" {$::ccb::mMaxFrame == 4194304}

puts "TEST 29: the connection cap refuses with ZERO bytes, and slots recycle"
# mConnCount only ever moves in two places: `incr` at the end of ::ccb::accept
# and the guarded decrement in ::ccb::drop.  If the decrement does not fire, the
# bridge hard-refuses every connection after the 64th of the session and the
# only recovery is ::ccb::stop or setting the variable by hand.  The first check
# below is therefore worth more than it looks: it says the 27 preceding tests,
# which opened and closed dozens of sockets, left the counter at zero.
proc drain {{pMs 300}} { after $pMs {set ::gTick 1} ; vwait ::gTick }

# A bridge older than the connection cap has neither variable.  Reading one
# directly aborts the suite before the total line, which is the outcome
# guide/testing.md singles out as the worse one when a baseline is being driven -- so
# absence is reported as a value that FAILS a check, and every comparison
# below is a string comparison for that reason.
proc ccbvar {pName} {
    if {![info exists ::ccb::$pName]} { return "<absent>" }
    return [set ::ccb::$pName]
}

drain
ok "the preceding tests left NO connection counted" {[ccbvar mConnCount] eq "0"}

set lRealConn [ccbvar mMaxConn]
ok "the bridge under test HAS a connection cap"    {$lRealConn ne "<absent>"}
set ::ccb::mMaxConn 3

set lHeld {}
for {set i 0} {$i < 3} {incr i} { lappend lHeld [connect] }
drain
ok "three open connections are counted"        {[ccbvar mConnCount] eq "3"}

set ::gLog ""
set lRefused [connect]
lassign [collect $lRefused 2000 eof] lStatus lBuf lEof
catch {close $lRefused}
ok "the over-cap connection reaches EOF"       {$lEof == 1}
ok "...having received ZERO bytes -- not a refusal frame, unlike every other\
 refusal in this file" {$lBuf eq ""}
ok "...and the Session Log names the cap"      \
    {[string match "*refused: 3 connections already open (cap 3)*" $::gLog]}

# A refused connection was never counted, so it must never decrement either --
# otherwise repeated refusals erode the cap until the bridge lets everyone in.
foreach lJunk {a b c} { catch {close [connect]} }
drain
ok "repeated refusals do NOT erode the counter" {[ccbvar mConnCount] eq "3"}

foreach lS $lHeld { catch {close $lS} }
drain
ok "closing them all returns the counter to zero" {[ccbvar mConnCount] eq "0"}
lassign [split_reply [call {return backagain}]] code text
ok "...and the bridge serves a fresh request"  {$code eq "0" && $text eq "backagain"}

if {$lRealConn ne "<absent>"} { set ::ccb::mMaxConn $lRealConn }
ok "mMaxConn restored to its shipped default"  {[ccbvar mMaxConn] eq "64"}

puts ""
puts "PASS=$gPass FAIL=$gFail"
catch {::ccb::stop}
exit [expr {$gFail ? 1 : 0}]
