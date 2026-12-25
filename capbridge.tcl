# capbridge.tcl - localhost TCP <-> Tcl bridge for OrCAD Capture (server side)
#
# Load inside Capture (Command Window, or via capAutoLoad):
#     source {<repo>/capbridge.tcl}
#
# Listens on 127.0.0.1:9925 only. Wire protocol, one request per connection:
#     client -> server :  ::ccb::ev <token>\n
#     server -> client :  <catchCode> <token>\n
# <token> is the percent-encoded UTF-8 of the script / result (every byte
# outside [A-Za-z0-9] as %XX), so newlines, braces and CJK never break the
# framing, and the token is always a safe Tcl list element.
#
# Requests run on Capture's main thread via CapCommHandleRemoteRequest, the
# same path the stock Communication Server uses. Three things block the bridge:
# a script that is still running (it answers when it finishes), a script that
# never returns (unrecoverable -- there is no execution timeout, because the
# event loop itself is what is stuck) and a modal dialog (recoverable by
# pressing its button from another process). What this file
# does bound is enforced before anything is evaluated: frame arrival time,
# frame size, and how much one connection may read per event.
#
# The port has no authentication. Any process on this computer, under ANY Windows
# account, can execute arbitrary Tcl inside Capture, as the user who runs it,
# while the bridge is listening: loopback does not separate accounts. The
# loopback bind only keeps other computers out. Run ::ccb::stop when done.
#
# Sourcing this file also installs a global ::bgerror when the session has none;
# it writes background errors to the Session Log instead of raising a dialog.
# ::ccb::stop does not remove it; restarting Capture does.
#
# Requires Tcl 8.5+ (Capture 17.2 ships 8.6). Keep this file ASCII: Capture
# sources it with the system encoding (cp950), so literal CJK arrives as
# mojibake.

namespace eval ::ccb {
    variable mListener
    variable mPort
    variable mVersion 2
    variable mBusy
    variable mStartMsg
    variable mConn          ;# per-connection state, keys "<sock>,buf|spent|timer"
    variable mMaxFrame      ;# max bytes buffered for ONE request line
    variable mReadMs        ;# ms allowed for a complete request frame to arrive
    variable mConnCount     ;# connections currently open (accepted, not yet dropped)
    variable mMaxConn       ;# reject a NEW connection once this many are open

    if {![info exists mListener]} { set mListener 0 }
    if {![info exists mPort]}     { set mPort 9925 }
    if {![info exists mBusy]}     { set mBusy 0 }
    if {![info exists mStartMsg]} { set mStartMsg "" }
    # A legitimate frame can be tens of KB (clients push whole libraries per
    # request); the cap only has to stop unbounded buffering, so keep it generous.
    if {![info exists mMaxFrame]} { set mMaxFrame 4194304 }
    if {![info exists mReadMs]}   { set mReadMs 15000 }
    if {![array exists mConn]}    { array set mConn {} }
    if {![info exists mConnCount]} { set mConnCount 0 }
    # This bridge serves ONE request per connection and expects at most a
    # handful of clients (the MCP server, a script client, an occasional manual
    # probe) to ever be mid-request at once. 64 is generous headroom over that,
    # not a real usage ceiling -- it exists so a peer that opens connections
    # faster than mReadMs expires them cannot grow mConn (and each entry's
    # buffer, up to mMaxFrame) without bound.
    if {![info exists mMaxConn]}   { set mMaxConn 64 }
}

# ---------------------------------------------------------------------------
# percent-encoding helpers (ASCII-safe token <-> UTF-8 string)
# ---------------------------------------------------------------------------
proc ::ccb::enc {pStr} {
    set lBytes [encoding convertto utf-8 $pStr]
    set lOut ""
    foreach lC [split $lBytes ""] {
        if {[regexp {[A-Za-z0-9]} $lC]} {
            append lOut $lC
        } else {
            scan $lC %c lV
            append lOut [format %%%02X $lV]
        }
    }
    return $lOut
}

proc ::ccb::dec {pTok} {
    # Reject malformed escapes up front: on a bad escape `scan %x` leaves lV
    # from the previous character, so a corrupt token would decode into a
    # plausible but wrong script instead of failing.
    if {[regexp -indices {%(?![0-9A-Fa-f]{2})} $pTok lBad]} {
        error "capbridge: malformed percent-escape in token at offset\
[lindex $lBad 0] (expected %XX with two hex digits)"
    }
    set lBytes ""
    set lN [string length $pTok]
    for {set lI 0} {$lI < $lN} {incr lI} {
        set lC [string index $pTok $lI]
        if {$lC == "%"} {
            set lHex [string range $pTok [expr {$lI + 1}] [expr {$lI + 2}]]
            scan $lHex %x lV
            append lBytes [format %c $lV]
            incr lI 2
        } else {
            append lBytes $lC
        }
    }
    return [encoding convertfrom utf-8 $lBytes]
}

# ---------------------------------------------------------------------------
# remote eval entry point, invoked by the request handler as: ::ccb::ev <tok>
# returns "<catchCode> <resultToken>", which the handler writes to the socket
#
# The script is evaluated verbatim at `uplevel #0`, so error line numbers match
# the caller's script. Every error raised by the bridge itself, as opposed to
# the caller's script, starts with "capbridge: " so clients can tell them apart.
# ---------------------------------------------------------------------------
proc ::ccb::ev {pTok} {
    variable mBusy

    # Not reentrant: a concurrent request is refused, not queued. The event
    # loop only turns inside an in-flight request, so a queue drained from it
    # would re-enter just the same, and one drained afterwards would run an
    # edit the client has already timed out on.
    if {$mBusy} {
        return "1 [::ccb::enc [::ccb::busyMsg]]"
    }

    set mBusy 1
    set lRc [catch {::ccb::evRun $pTok} lOut]
    set mBusy 0

    if {$lRc} {
        # dec or enc failed, i.e. the token itself was corrupt.
        if {[catch {set lFrame "1 [::ccb::enc "capbridge: $lOut"]"}]} {
            set lFrame "1 [::ccb::enc "capbridge: request rejected"]"
        }
        return $lFrame
    }
    return $lOut
}

proc ::ccb::evRun {pTok} {
    set lScript [::ccb::dec $pTok]
    set lCode [catch {uplevel #0 $lScript} lResult lOpts]

    if {$lCode == 2} {
        # TCL_RETURN: a plain top-level `return value` is success, but
        # `return -code error ...` is a failure. Check the -code option.
        set lInner 0
        catch {set lInner [dict get $lOpts -code]}
        if {$lInner == 1} {
            set lCode 1
        } else {
            set lCode 0
        }
    }
    if {$lCode == 1} {
        catch {append lResult "\n----- errorInfo -----\n$::errorInfo"}
    }
    return "$lCode [::ccb::enc $lResult]"
}

proc ::ccb::busyMsg {} {
    return "capbridge: BUSY -- another request is already executing on\
Capture's main thread, so this one was REFUSED rather than run nested inside\
it.\n\nNesting is reachable, not theoretical: anything that pumps the message\
loop lets a second request start while the first is still on the stack --\
update, vwait, after+vwait, Tk tkwait/grab, and on Windows EVERY modal dialog.\
capbridge_lib's ::ccbx::finish calls DboTclHelper_sReleaseAllCreatedPtrs, which\
frees every outstanding allocation process-wide, so a nested request that\
finished would invalidate the still-running outer request's CStrings and\
iterators. That is a use-after-free inside Capture, not merely a wrong\
answer.\n\nWait for the in-flight request to finish and send this one again.\
Nothing was evaluated, so no partial edit was applied.\nIf you are certain\
nothing is running (a previous request can leave the flag set only if Capture\
itself unwound past this proc), run ::ccb::reset in Capture's Command Window."
}

# ---------------------------------------------------------------------------
# localhost-only socket server; dispatch goes through Capture's remote-request
# action, the same entry point the stock Communication Server uses
# ---------------------------------------------------------------------------
proc ::ccb::accept {pSock pAddr pPort} {
    variable mConn
    variable mReadMs
    variable mConnCount
    variable mMaxConn

    # Reject BEFORE this connection is counted or configured -- a peer opening
    # connections faster than mReadMs expires stale ones is exactly what
    # mMaxConn exists to stop, and admitting "just one more" while over the cap
    # to explain why would defeat the point.
    if {$mConnCount >= $mMaxConn} {
        catch {close $pSock}
        ::ccb::log "(::ccb::accept) refused: $mConnCount connections already open (cap $mMaxConn)"
        return
    }

    # Everything here is caught: an error escaping a fileevent handler goes to
    # bgerror, which is a modal dialog when Tk is loaded (see installBgerror).
    if {[catch {
        # -blocking 0 is required: recv runs on the UI thread, and a blocking
        # gets against a peer that never sends its newline freezes Capture.
        # -encoding iso8859-1 makes one byte one character, so every string
        # length below counts bytes; under cp950 a double-byte pair collapses
        # into one character and the caps would admit twice what they name.
        fconfigure $pSock -blocking 0 -buffering line -translation lf \
                          -encoding iso8859-1
        set mConn($pSock,buf)   ""
        set mConn($pSock,spent) 0
        set mConn($pSock,timer) [after $mReadMs [list ::ccb::expire $pSock]]
        fileevent $pSock readable [list ::ccb::recv $pSock]
        incr mConnCount
    } lErr]} {
        ::ccb::log "(::ccb::accept) $lErr"
        catch {close $pSock}
    }
}

# Tear a connection down: cancel its deadline, forget its buffer, unregister
# the handler, close. Safe to call twice.
proc ::ccb::drop {pSock {pWhy ""}} {
    variable mConn
    variable mConnCount
    # Guard against double-decrement: only a socket ::ccb::accept actually
    # counted (mConn($pSock,buf) exists) was ever added to mConnCount. A
    # connection ::ccb::accept refused for being over mMaxConn never reaches
    # here through that path, but drop is called from several places and must
    # stay correct even if one of them is handed an already-dropped socket.
    if {[info exists mConn($pSock,buf)]} {
        set mConnCount [expr {max(0, $mConnCount - 1)}]
    }
    if {[info exists mConn($pSock,timer)] && $mConn($pSock,timer) ne ""} {
        catch {after cancel $mConn($pSock,timer)}
    }
    array unset mConn $pSock,*
    catch {fileevent $pSock readable {}}
    catch {close $pSock}
    if {$pWhy ne ""} { ::ccb::log "(::ccb::drop) $pWhy" }
}

# Per-connection read deadline. Bounds arrival of a frame only; it is cancelled
# the moment one is dispatched, so a large reply is never cut off mid-flush.
proc ::ccb::expire {pSock} {
    variable mConn
    variable mReadMs
    if {![info exists mConn($pSock,buf)]} { return }
    set mConn($pSock,timer) ""
    catch {
        puts $pSock "1 [::ccb::enc "capbridge: no complete request frame within\
${mReadMs} ms -- closing. A frame is one line ending in \\n; a connection that\
never sends the newline is exactly the shape that used to freeze Capture."]"
        flush $pSock
    }
    ::ccb::drop $pSock "read deadline expired with an incomplete frame"
}

proc ::ccb::recv {pSock} {
    variable mConn
    variable mMaxFrame

    if {![info exists mConn($pSock,buf)]} { ::ccb::drop $pSock ; return }

    # One request per connection. After dispatch a further readable event is
    # either the client hanging up or an attempt to pipeline a second command;
    # both end here.
    if {$mConn($pSock,spent)} { ::ccb::drop $pSock ; return }

    # The byte count is required. An unbounded read on a non-blocking channel
    # does not return while the peer keeps writing, which freezes the event
    # loop and makes the mMaxFrame check and the read deadline unreachable.
    # A frame larger than one chunk still assembles: Tcl re-fires the readable
    # event while input remains buffered.
    set lChunk ""
    if {[catch {read $pSock 65536} lChunk]} {
        ::ccb::drop $pSock
        return
    }
    append mConn($pSock,buf) $lChunk
    set lBuf $mConn($pSock,buf)

    # Find the terminator ourselves rather than using gets: on EOF gets hands
    # back a partial line as though it were complete, and a peer that died
    # mid-frame would have delivered a truncated script for evaluation.
    set lIdx [string first "\n" $lBuf]
    if {$lIdx < 0} {
        if {[eof $pSock]} {
            ::ccb::drop $pSock
            return
        }
        if {[string length $lBuf] > $mMaxFrame} {
            catch {
                puts $pSock "1 [::ccb::enc "capbridge: request frame exceeded\
$mMaxFrame bytes with no terminating newline -- closing."]"
                flush $pSock
            }
            ::ccb::drop $pSock "oversized frame from a peer that sent no newline"
        }
        return
    }
    set lLine [string range $lBuf 0 [expr {$lIdx - 1}]]
    set lRest [string range $lBuf [expr {$lIdx + 1}] end]
    set mConn($pSock,buf) ""

    # The mMaxFrame check above only runs while no newline has been seen, so a
    # newline arriving in the SAME 64 KB chunk that pushes lBuf past mMaxFrame
    # skips it entirely. Without this, mMaxFrame + up to 65536 bytes is accepted
    # as a complete frame, which is not the cap the docs promise. Check lLine,
    # the same quantity the other branch checks -- not lBuf, which may still
    # hold bytes past the newline.
    if {[string length $lLine] > $mMaxFrame} {
        catch {
            puts $pSock "1 [::ccb::enc "capbridge: request frame [string length $lLine]\
bytes exceeds the $mMaxFrame byte cap -- closing without evaluating it."]"
            flush $pSock
        }
        ::ccb::drop $pSock "oversized frame accepted in the same chunk as its newline"
        return
    }

    # Second read, also bounded. One read() can return the buffered bytes
    # without observing a FIN that has already arrived; the second one sets
    # eof. This read is reachable with a perfectly legal frame followed by a
    # flood, so frame validation alone does not protect it. 64 KB is enough:
    # any non-empty result ends the connection below.
    # (Measured with only the FIRST read bounded: 197.8 MB pushed, 203.9 MB peak
    # working set, probe latency 3763 ms. Both reads have to be bounded.)
    set lMore ""
    catch {read $pSock 65536} lMore
    append lRest $lMore
    set lGone [eof $pSock]

    if {$lRest ne ""} {
        # Anything after the frame's newline ends the connection. This is what
        # keeps a browser's cross-origin POST (request line, headers, body)
        # from ever being executed.
        catch {
            puts $pSock "1 [::ccb::enc "capbridge: [string length $lRest] bytes\
followed the request frame. This is one request per connection: nothing may\
follow the frame's newline. Connection closed, nothing was evaluated."]"
            flush $pSock
        }
        ::ccb::drop $pSock "trailing bytes after frame -- connection closed"
        return
    }

    # Validate the frame before handing it to the handler, which calls element
    # 0 as a proc with element 1 as its argument. Requiring the literal verb is
    # what makes this port a bridge rather than a shell. The arity check has
    # its own reason: an empty script yields a one-element list, and the socket
    # handle would then become the script argument.
    set lBad ""
    if {[catch {llength $lLine} lN]} {
        set lBad "the request line is not a well formed Tcl list"
    } elseif {$lN != 2} {
        set lBad "expected exactly 2 elements (::ccb::ev\
<percent-encoded-token>), got $lN. An empty script produces this."
    } elseif {[lindex $lLine 0] ne "::ccb::ev"} {
        set lBad "element 0 must be literally ::ccb::ev, got\
\"[string range [lindex $lLine 0] 0 39]\". This port is a bridge, not a Tcl\
shell: it will not dispatch an arbitrary command name."
    }
    if {$lBad ne ""} {
        catch {
            puts $pSock "1 [::ccb::enc "capbridge: malformed request frame --\
$lBad Connection closed, nothing was evaluated."]"
            flush $pSock
        }
        # Closing is the point: keep reading and a hostile stream gets drained
        # line by line until one line happens to parse.
        ::ccb::drop $pSock
        return
    }

    if {$lGone} {
        # The caller already hung up: discard the request unexecuted. Otherwise
        # a request that sat in the kernel buffer during a wedge would run after
        # the client timed out and retried, applying a mutating edit twice.
        # Clients must therefore hold the connection open until the reply
        # arrives; a half-close is indistinguishable from giving up. Nothing
        # can cancel a request that has already started.
        ::ccb::drop $pSock "caller hung up before this request ran -- discarded\
unexecuted (this is the only cancellation the bridge has)"
        return
    }

    set mConn($pSock,spent) 1
    if {$mConn($pSock,timer) ne ""} {
        catch {after cancel $mConn($pSock,timer)}
        set mConn($pSock,timer) ""
    }

    lappend lLine $pSock
    CapCommHandleRemoteRequest $lLine
}

proc ::ccb::start {{pPort ""}} {
    variable mListener
    variable mPort
    if {$pPort != ""} { set mPort $pPort }
    if {$mListener != 0} {
        return "capbridge already listening on 127.0.0.1:$mPort"
    }
    if {[catch {socket -server ::ccb::accept -myaddr 127.0.0.1 $mPort} lSock]} {
        set mListener 0
        return -code error "capbridge could not listen on 127.0.0.1:$mPort:\
$lSock\nAlmost always this means another Capture, or an earlier copy of this\
bridge, still holds the port.\n  find the owner   :  netstat -ano | findstr\
:$mPort      then  tasklist /FI \"PID eq <pid>\"\n  use another port :\
 ::ccb::start [expr {$mPort + 1}]        then start the client with --port\
 [expr {$mPort + 1}]\n  or free it       :  run ::ccb::stop in the Capture\
 instance that owns it, or close that instance"
    }
    set mListener $lSock
    ::ccb::log "(::ccb::start) capbridge v$::ccb::mVersion listening on 127.0.0.1:$mPort"
    return "capbridge listening on 127.0.0.1:$mPort"
}

proc ::ccb::stop {} {
    variable mListener
    variable mConn
    # Drop live connections too, or their fileevents and deadlines outlive the
    # listener.
    foreach lKey [array names mConn *,buf] {
        ::ccb::drop [string range $lKey 0 end-4]
    }
    if {$mListener == 0} { return "capbridge not running" }
    catch {close $mListener}
    set mListener 0
    ::ccb::log "(::ccb::stop) capbridge stopped"
    return "capbridge stopped"
}

# Rebuild the listener and clear the busy flag without restarting Capture.
# Type ::ccb::reset in the Command Window.
proc ::ccb::reset {} {
    variable mBusy
    catch {::ccb::stop}
    set mBusy 0
    return [::ccb::start]
}

proc ::ccb::version {} {
    return "capbridge wire protocol v$::ccb::mVersion, port $::ccb::mPort"
}

proc ::ccb::log {pMsg} {
    if {[catch {
        set lStr [DboTclHelper_sMakeCString $pMsg]
        DboState_WriteToSessionLog $lStr
    }]} {
        catch {puts $pMsg}
    }
}

# ---------------------------------------------------------------------------
# main-thread request handler: prefer the stock capCommServer one, fall back to
# a self-contained equivalent if the package is unavailable
# ---------------------------------------------------------------------------
proc ::ccb::capTrue {args} { return 1 }

# Fallback only. Capture 17.2 registers capCommServer 1.0, so the package
# require below succeeds and this never runs; it is kept for a stripped install.
#
# Interface (fixed by Capture's remote-request action): one argument, a list of
# {command argument channel}. ::ccb::recv builds it as the validated frame
# {::ccb::ev <token>} with the socket appended. The command is called with that
# single argument and its result is the reply line. If the call throws, the
# reply is a bridge error frame that carries the message, so the client learns
# what failed instead of getting a generic failure. Writing the reply must not
# throw either: the peer may already be gone.
proc ::ccb::handleReq {pObj} {
    lassign $pObj lCmd lArg lChan
    if {[catch {$lCmd $lArg} lReply]} {
        set lReply "1 [::ccb::enc "capbridge handler error: $lReply"]"
    }
    catch {puts $lChan $lReply}
    catch {flush $lChan}
}

if {[catch {package require capCommServer}]} {
    # stock package missing - register our own handler on the official action
    RegisterAction "_cdnOrTclRemoteRequestHandler" "::ccb::capTrue" "" "::ccb::handleReq" ""
    ::ccb::log "(capbridge) stock capCommServer unavailable, using built-in handler"
}
catch {RegisterAction "_cdnOrAtCaptureExit" "::ccb::capTrue" "" "::ccb::stop" ""}

# ---------------------------------------------------------------------------
# background error handler
#
# Errors raised inside a fileevent/after handler go to bgerror, and with Tk
# loaded the default bgerror is a modal dialog -- which looks exactly like a
# wedged bridge. The handlers above catch their own errors; on top of that,
# install a logging bgerror if the session has none. An existing handler is
# left alone: Tk or a Cadence dashboard sharing this interpreter owns the
# session's error policy. A proc rather than an inline `if` so that both
# branches can be exercised; safe to call twice.
# ---------------------------------------------------------------------------
proc ::ccb::installBgerror {} {
    if {[info commands ::bgerror] ne ""} {
        ::ccb::log "(capbridge) a bgerror handler already exists and was left\
alone; if Tk is loaded, a background error will still raise a modal dialog"
        return "kept"
    }
    proc ::bgerror {pMsg} {
        catch {::ccb::log "(bgerror) $pMsg"}
        catch {::ccb::log "(bgerror) $::errorInfo"}
        return
    }
    return "installed"
}
::ccb::installBgerror

# Do not abort the source if the port is taken: leave ::ccb::ev defined and
# ::ccb::start <otherPort> available, and report.
if {[catch {::ccb::start} ::ccb::mStartMsg]} {
    ::ccb::log "(capbridge) $::ccb::mStartMsg"
    ::ccb::log "(capbridge) capbridge.tcl IS loaded but NOT listening -- fix the\
port above and run ::ccb::start, or ::ccb::start <port>"
}
set ::ccb::mStartMsg
