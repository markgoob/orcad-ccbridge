#!/usr/bin/env python3
"""mcp_server.py - MCP server exposing the live OrCAD Capture CIS session.

Hand-rolled JSON-RPC 2.0 over stdio, newline delimited, Python standard library
only -- no `mcp` SDK, no FastMCP.  The deploy story is "clone and register",
with no venv, no pip step and an absolute interpreter path.

Registration (project scope, <project>\\.mcp.json):

    {"mcpServers": {"capture": {
        "command": "<python>",
        "args": ["<repo>\\\\mcp_server.py"]}}}

or:  claude mcp add capture -- python <repo>\\mcp_server.py
Requires a Claude Code restart to take effect.

WARNING -- THESE ACT ON THE REAL MACHINE, NOT JUST THROUGH THE BRIDGE:
  * capture_launch starts Capture.exe from a Cadence install.  With
    CAPBRIDGE_NO_LAUNCH unset and the default port, the tools that need the
    bridge also start Capture on their own (see Auto-launch below).
  * capture_dialog reads the visible modal dialogs on the desktop and, with
    action=dismiss, presses the named button in a dialog owned by a running
    Capture process (Win32 BM_CLICK / WM_COMMAND) -- whatever that button
    does to the open design.
  Use them only where starting Capture and pressing its dialog buttons is
  acceptable.  A non-default CAPBRIDGE_PORT (what the offline tests use) or
  CAPBRIDGE_NO_LAUNCH=1 turns auto-launch off.

DESIGN NOTES
  * Transport is a TCP socket.  Capture ships a real Tcl socket server
    framework (the Communication Server, described in Cadence's Capture Tcl
    application documentation) and CapCommHandleRemoteRequest marshals onto
    the main thread for us, so there is no request file to write and no
    response file to poll.
  * There is NO wrapper line-number offset.  Nothing is prepended to a script:
    ::ccb::ev runs `uplevel #0 $lScript` verbatim, so line N is line N.
  * capture_eval returns a value for every script -- everything is Tcl -- so
    capture_command exists for a different reason: to enforce the
    IsSchematicViewActive precondition that makes the whole Place*/Select*
    family fail confusingly otherwise.

WHAT THE REFUSALS IN capture_command ARE, AND ARE NOT
  They are an ACCIDENT GUARD, not a security boundary.  capture_eval sends
  arbitrary Tcl by design, and the bridge port is a plain TCP listener with no
  authentication that any local process can reach without going through this
  file at all.  What the guard buys is that the calls a model reaches for BY
  MISTAKE -- Exit, and the *WithDialog family that blocks the bridge on a
  Capture nobody is watching -- do not go out on a normal tool call.  ("Blocks
  forever" is what this used to say and it is wrong: the block lasts until
  somebody dismisses the dialog, and that can be done from outside the process
  in seconds.  Worth avoiding, not worth panicking over -- see tool_status.)

  For that to mean anything the guard has to see the command that will actually
  run.  Two things make that so, and BOTH are needed:
    1. exactly ONE command word goes out; `;`, a newline and `[...]` are
       refused, because each introduces a second command the check never sees.
       `ZoomAll; Exit` used to sail straight through.
    2. that command word must be a name api_index.json lists as an Appendix A
       user action.  Refusing by name alone was not enough and the file used to
       claim otherwise: every Tcl builtin that runs an argument as a script
       (eval, catch, if, while, uplevel, after, namespace, ...) is a bare
       identifier in none of the refusal sets, and carries the refused verb
       through as an argument.  `eval exit` passed every check and terminated a
       Capture process in testing; `eval PlacePartWithDialog 1.0
       2.0` defeated the dialog refusal the same way.  An allow-list is what
       closes that, not a longer deny-list or a cleverer regex -- the regex is
       what failed.

  So the honest statement of the guarantee, and the only one made anywhere in
  this file, is: capture_command dispatches exactly one command, its command
  word is an Appendix A user action, and that word is the one the refusals
  were applied to.  It is NOT a claim that a user action cannot do harm --
  Shell() launches an OS process and TclScript() sources a file, both from
  Appendix A, and neither is refused.

ENV: CAPBRIDGE_PORT overrides 9925.  ::ccb::start takes a port, so when 9925 is
still held by a Capture that has not exited the in-app remedy is to listen on
another one -- hardcoding the port here would make that remedy unreachable.
A value that is not a number from 1 to 65535 is ignored WITHOUT A MESSAGE: the
server then uses 9925, and auto-launch is on again unless CAPBRIDGE_NO_LAUNCH
is set.  To check, call
capture_status: it prints a "using port N" line only when the port is not the
default, so without that line the server is on 9925.
"""

from __future__ import annotations

import hashlib
import json
import os
import queue
import re
import sys
import threading
import time
import traceback

# Claude Code launches this with an arbitrary cwd, so the sibling imports below
# will not resolve without this.  Load-bearing; do not move it.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cookbook  # noqa: E402
import capture_host  # noqa: E402
from capbridge import Capture, BridgeError, CaptureError, DEFAULT_PORT, SOURCE_HINT  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
API_INDEX = os.path.join(HERE, "api_index.json")
LIB_TCL = os.path.join(HERE, "capbridge_lib.tcl")
APPNOTE = os.path.join(HERE, "docs", "OrCAD_Capture_TclTk_Script.md")

# Same reasoning as capbridge.SOURCE_HINT: the command is derived from this
# file's location, so it stays runnable wherever the repo was cloned.
REBUILD_HINT = f"python {os.path.join(HERE, 'indexer.py')} --stats"

# Neither the app note nor api_index.json ships with this project: the user
# places or builds them locally (README, install step 5).  These messages say
# so and point there.
APPNOTE_NOT_SET_UP = (
    "the app note is not set up: docs\\OrCAD_Capture_TclTk_Script.md is "
    "absent. It is local material you convert from your own copy of Cadence's "
    "Capture Tcl application documentation; see README, install step 5 "
    "(local Cadence material). Restart this MCP server after placing it: "
    "capture_guide keeps its first answer for as long as the server runs.")


# load_index() keeps its first answer, a failed read included.
RESTART_HINT = ("Then restart this MCP server: it reads the index once and does "
                "not notice one that is built or rebuilt later.\n")


def index_setup_hint() -> str:
    """How to get api_index.json. Wording only -- the callers still refuse."""
    if os.path.exists(API_INDEX):
        return f"Rebuild it:  {REBUILD_HINT}\n{RESTART_HINT}"
    return ("The API index is not set up: api_index.json does not ship and is "
            "built locally from your own Capture install; see README, install "
            f"step 5 (local Cadence material).\nBuild it:  {REBUILD_HINT}\n"
            f"{RESTART_HINT}")

DEFAULT_PROTOCOL = "2024-11-05"
SERVER_INFO = {"name": "capture", "version": "0.1.0"}

# Output caps.  A tool that dumps a 900 KB manual section destroys the session
# it was meant to help.
GUIDE_SECTION_CAP = 12000
MAX_ROWS = 400
MAX_API_HITS = 40
LIVE_PROBE_CAP = 12

# No tool call may block the client longer than this, whatever it asks for.
# main() waits for an in-flight call to drain at shutdown, so an unbounded
# timeout here would be an unbounded shutdown.
MAX_TIMEOUT = 600.0

# FLOOR, and it is not cosmetic.  On Windows a connect to a closed loopback
# port was measured at ~2.05 s to come back WSAECONNREFUSED.  capbridge.py wraps
# socket.create_connection and the recv loop in ONE `except socket.timeout`
# whose message asserts as fact that the connection was accepted and therefore
# Capture is WEDGED -- so with timeout=1 or 2 the connect times out first and
# the model is handed the wedge remedy (ping, read back state, do not retry)
# when the truth is that nothing is listening and the remedy is
# `source capbridge.tcl`.  That inversion is most likely during bring-up,
# which is exactly when it is most expensive.  3.0 s clears the measured
# refusal latency by ~0.95 s, the same margin that already protects
# capture_status and LIVE_PROBE_TIMEOUT.  The real fix is to split the two
# phases in capbridge.py; this floor is the part reachable from here.
MIN_TIMEOUT = 3.0

# Ceiling for capture_inspect's iteration budget.  It was 1,000,000, which is
# indefensible: the budget bounds iterator ADVANCES, not time, and it cannot be
# cancelled -- capbridge.tcl's hangup does not reach a request that has already
# started.  A test measured 21 s for 1,000,000 advances against a pure-Tcl
# stub whose "advance" is an array lookup; a real NextView is a C++ call plus
# an allocation, so the same number is minutes of frozen UI, and it exceeds
# this tool's own 60 s default timeout -- the client reports FAILED while
# Capture is still spinning, which is precisely the state nobody can diagnose.
# 50,000 is 10x the default, ~1 s of pure Tcl overhead at the measured rate,
# and still bounded well inside a default timeout even if every advance is 100x
# slower than the stub's.
MAX_ITER = 50_000
# capture_api's optional live probe answers "does this name exist in the
# running build".  capture_status bounds the identical question at 3 s; this
# used to sit at a fixed 15 s, so every lookup cost 15 s with the bridge down.
LIVE_PROBE_TIMEOUT = 3.0

# See the module docstring.  Only accepted from the environment, never from a
# tool argument: a per-call port would let one bad argument aim the bridge at
# an arbitrary local service.
_env_port = (os.environ.get("CAPBRIDGE_PORT") or "").strip()
# isdecimal(), not isdigit(): the latter is also true for characters int() cannot
# read.  Full-width digits are decimal, and int() reads them as the same number.
# int() still raises ValueError on a string of thousands of digits.
try:
    _port_n = int(_env_port) if _env_port.isdecimal() else 0
except ValueError:
    _port_n = 0
BRIDGE_PORT = _port_n if 0 < _port_n < 65536 else DEFAULT_PORT

_guide_cache: list | None = None
_index_cache: dict | None = None
_ua_cache: dict | None = None


class ToolError(RuntimeError):
    """A tool failure whose message is already written for the model.

    dispatch() surfaces it verbatim with isError=true.  Refusals and
    argument-type complaints raise this instead of returning prose, because a
    plain string return is wrapped with isError=FALSE -- which is how a total
    transport failure in capture_command's precheck came back looking like a
    successful tool call.
    """


# ---------------------------------------------------------------------------
# Auto-launch
#
# WHY IT IS GUARDED ON THE PORT.  mock/mcp_test.py proves the offline suite can
# never reach a real bridge by aiming every spawned server at a port it holds
# bound and never listens on.  An auto-launch that ignored that would do
# something far worse than reach a real Capture: it would START one, on a
# machine running tests, dozens of times.  So auto-launch is refused on any
# port but the default -- if someone pointed this server somewhere else, they
# are managing the process themselves.
#
# WHY capture_status DOES NOT TRIGGER IT.  capture_status is documented
# read-only triage, and "I asked what the state was and it changed the state"
# is not triage.  It reports that nothing is running and names capture_launch;
# the tools that actually NEED the bridge are the ones that start it.
_AUTO_LAUNCH_OFF = (os.environ.get("CAPBRIDGE_NO_LAUNCH") or "").strip().lower() \
    in ("1", "true", "yes", "on")
AUTO_LAUNCH = (not _AUTO_LAUNCH_OFF) and BRIDGE_PORT == DEFAULT_PORT

# Seconds to wait for the autoload hook to run and the bridge to answer. Capture
# takes tens of seconds to get there, so the caller's own timeout is the wrong
# budget entirely.
LAUNCH_WAIT_S = 120.0
# A failed launch must not be retried on every single call.
LAUNCH_COOLDOWN_S = 90.0

_launch_lock = threading.Lock()
_launch_last: dict = {"when": 0.0, "note": ""}


def ensure_capture() -> str:
    """Start Capture if NO Capture process exists at all. Returns a note.

    "No process at all" is the only condition that triggers this, and that is
    deliberate: a Capture that is running but not answering is still busy with a
    script, stuck in a loop that never ends, or sitting behind a modal dialog,
    and starting a SECOND one fixes none of these while leaving the user with
    two.
    """
    if not AUTO_LAUNCH:
        return ""
    pids, err = capture_host.running_pids()
    # "I could not look" is not "there is nothing there". Launching on a failed
    # probe is how you end up with two Captures holding the same design, so an
    # error means DO NOTHING, exactly as a found process does.
    if pids:
        return ""
    if err:
        return f"auto-launch skipped: could not check for a running Capture ({err})"
    with _launch_lock:
        pids, err = capture_host.running_pids()
        if pids or err:
            return ""
        now = time.monotonic()
        if now - _launch_last["when"] < LAUNCH_COOLDOWN_S:
            return _launch_last["note"]
        _launch_last["when"] = now

        installs = capture_host.find_installs()
        pick, why = capture_host.pick_install(installs)
        if pick is None:
            _launch_last["note"] = f"auto-launch skipped: {why}"
            return _launch_last["note"]

        started, msg = capture_host.start(pick["exe"])
        if not started:
            _launch_last["note"] = f"auto-launch failed: {msg}"
            return _launch_last["note"]

        good, note = capture_host.wait_for_bridge(
            lambda: Capture(port=BRIDGE_PORT, timeout=5.0).ping(timeout=4.0),
            LAUNCH_WAIT_S)
        _launch_last["note"] = (
            f"auto-launched Capture ({why}); {note}" if good
            else f"auto-launched Capture ({why}) but {note}")
        return _launch_last["note"]


def cap_client(timeout: float, autostart: bool = True) -> Capture:
    """Single construction point for the bridge client -- see CAPBRIDGE_PORT.

    autostart=False for callers that must not change the world to answer:
    capture_status (read-only triage) and capture_api's optional live probe,
    which already degrades gracefully when the bridge is absent.
    """
    if autostart:
        ensure_capture()
    return Capture(port=BRIDGE_PORT, timeout=timeout)


# ---------------------------------------------------------------------------
# JSON-RPC plumbing
# ---------------------------------------------------------------------------
def content(text: str, error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": error}


def ok(rid, result) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def rpc_error(rid, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


# ---------------------------------------------------------------------------
# argument coercion
#
# inputSchema is a HINT to the client, not a contract this process can rely on:
# an LLM emits 3 where "3" was declared, null where a string was declared, and
# "false" where a boolean was.  Every tool used to call .strip() straight on
# args.get(...), and the resulting AttributeError was not in dispatch()'s catch
# tuple and main() wrapped nothing -- so one type-wrong argument exited the
# process, closed stdout, and cost the user the server until a Claude Code
# restart.  These three helpers are the fix at the source; dispatch's blanket
# handler is the backstop.
# ---------------------------------------------------------------------------
def sarg(args: dict, key: str, default: str = "", strip: bool = True) -> str:
    # strip=False for Tcl source: ::ccb::ev runs the script verbatim at
    # uplevel #0 and this server promises "line N is line N", so trimming a
    # leading blank line here would silently shift every error line number.
    v = args.get(key)
    if v is None:
        return default
    if isinstance(v, str):
        return v.strip() if strip else v
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        # A number where a name was expected is a client mistake, but coercing
        # it produces a clean "not found" instead of a dead server.
        return str(v)
    raise ToolError(f"argument {key!r} must be a string, got "
                    f"{type(v).__name__}: {v!r}")


def narg(args: dict, key: str, default: float, lo: float, hi: float) -> float:
    v = args.get(key)
    if v is None or v == "":
        return default
    if isinstance(v, bool):
        raise ToolError(f"argument {key!r} must be a number, got a boolean")
    try:
        n = float(v)
    except (TypeError, ValueError):
        raise ToolError(f"argument {key!r} must be a number, got "
                        f"{type(v).__name__}: {v!r}") from None
    if n != n or n in (float("inf"), float("-inf")):
        raise ToolError(f"argument {key!r} must be a finite number, got {v!r}")
    return min(max(n, lo), hi)


def barg(args: dict, key: str, default: bool) -> bool:
    v = args.get(key)
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("true", "1", "yes", "on"):
            return True
        if s in ("false", "0", "no", "off", ""):
            return False
    if isinstance(v, (int, float)):
        return bool(v)
    raise ToolError(f"argument {key!r} must be true or false, got "
                    f"{type(v).__name__}: {v!r}")


# ---------------------------------------------------------------------------
# shared loaders (every one degrades to a useful message, never raises)
# ---------------------------------------------------------------------------
def load_index() -> dict:
    global _index_cache
    if _index_cache is None:
        try:
            with open(API_INDEX, "r", encoding="utf-8-sig") as fh:
                _index_cache = json.load(fh)
        except (OSError, ValueError) as exc:
            _index_cache = {"_error": str(exc), "symbols": [], "userActions": {},
                            "dbMethods": {}, "dbClasses": {},
                            "documentedButAbsent": [], "release": "unknown"}
    return _index_cache


def read_lib_tcl() -> str:
    with open(LIB_TCL, "r", encoding="utf-8") as fh:
        return fh.read()


def read_appnote() -> str:
    for enc in ("utf-8", "cp950", "latin-1"):
        try:
            with open(APPNOTE, "r", encoding=enc) as fh:
                return fh.read()
        except UnicodeDecodeError:
            continue
        except OSError:
            return ""
    return ""


def bridge_hint() -> str:
    return ("\n\nIf the bridge is down: capbridge.tcl must be sourced inside "
            "Capture. In Capture's Command Window run:\n"
            f"  {SOURCE_HINT}\n"
            "Then re-run capture_status.")


# ---------------------------------------------------------------------------
# refusals shared by capture_eval and capture_command
#
# Accident guard, not a security boundary -- see the module docstring.  Each
# entry below is a call whose damage is unrecoverable through this bridge, so
# the cost of a false refusal (retype it through the other tool) is far below
# the cost of a false accept.
# ---------------------------------------------------------------------------
# `exit` is Tcl's own builtin and `Exit` is Appendix A's user action; both end
# Capture.exe and take the user's unsaved design with them.  Matched case
# insensitively for exactly that reason -- the old check compared == "Exit".
FATAL_CMDS = {"exit"}

# Modal: these block on a human on a Capture window nobody is watching.  The
# request never returns, this call times out, and -- because the bridge has no
# cancellation -- the abandoned request still runs when the dialog is finally
# dismissed, so a retry stacks a second dialog.  cap*Project/cap*Design are not
# in Appendix A but were documented by recon as dialog launchers; keep refusing
# them.  ShowDialog/AskUserInput/capDisplayMessageBox are dialogs by their own
# app-note signature in Appendix A.
DIALOG_CMDS = {"showdialog", "askuserinput", "capdisplaymessagebox",
               "capnewproject", "capopenproject", "capnewdesign", "capopendesign"}
DIALOG_PAT = re.compile(r"WithDialog", re.I)

# Synthesised input aimed at whatever happens to be under it: capMoveMouseAndClick
# takes bare coordinates and TclSendKeys bare keystrokes, so on an unattended
# Capture they can confirm a destructive prompt that nobody saw.
BLIND_UI_CMDS = {"capmovemouseandclick", "tclsendkeys"}

# User actions MEASURED to move Capture's process cwd (see capture_command).
#
# This is a list of what has been measured, NOT a claim about what is
# exhaustive -- whether other user actions do it is still unmeasured, and a
# set that pretends otherwise would be confident and wrong.  Adding a name
# here is a one-line change once someone measures one.
CWD_MOVING_CMDS = {"Open"}


def tcl_quote(s: str) -> str:
    """One Tcl word that evaluates back to exactly `s`.

    Brace quoting is the obvious choice and it is WRONG here: `{...}` has no
    escape mechanism, so a path containing an unbalanced brace ends the word
    early -- and `}` is a legal character in a Windows filename.  A
    double-quoted word can escape everything Tcl would otherwise interpret.
    """
    out = s.replace("\\", "\\\\").replace('"', '\\"')
    out = out.replace("$", "\\$").replace("[", "\\[").replace("]", "\\]")
    return '"' + out + '"'


def restore_cwd_script(before: str) -> str:
    """A one-round-trip 'put cwd back if something moved it'."""
    q = tcl_quote(before)
    return (f"if {{[pwd] ne {q}}} {{ cd {q} ; return moved }} ; return same")

# The command word Tcl will actually run, with nothing in it that could be
# substituted into something else.
CMD_WORD = re.compile(r"^(?:::)?[A-Za-z_][A-Za-z0-9_]*$")

# Tcl builtins that EVALUATE AN ARGUMENT AS A SCRIPT.  Every one of them is a
# bare identifier, so `eval exit` used to pass the command-word check with the
# refused verb sitting harmlessly-looking in argument position -- and it really
# did terminate a Capture process in testing.  This list is the
# floor under the allow-list below, not a substitute for it: a deny-list can
# only ever refuse the laundering forms someone thought of, which is why the
# allow-list is what actually carries the guarantee.
# MATCHED EXACT-CASE, and that is load-bearing: Tcl dispatch is case-sensitive,
# so Appendix A's `Open` (open a project) and Tcl's `open` (open a file
# channel) are two different commands and refusing them together would refuse a
# legitimate user action.  Nothing is lost by being exact here -- `Eval` and
# `EVAL` are not Tcl commands either, and the allow-list below refuses them.
SCRIPT_CMDS = {
    # run an argument as a script
    "eval", "catch", "if", "elseif", "else", "while", "for", "foreach", "lmap",
    "switch", "try", "uplevel", "apply", "namespace", "interp", "coroutine",
    "tailcall", "expr", "subst", "time", "timerate", "proc", "trace",
    # run a script from somewhere else, or turn the event loop (which is how a
    # second request re-enters the first one)
    "source", "package", "load", "after", "vwait", "update", "unknown",
    # reach outside the interpreter entirely
    "exec", "open", "socket", "rename",
}

# The command word must be a name the index knows as an Appendix A user action.
# That is what makes "the verb that was checked is the verb that runs" TRUE
# rather than aspirational: a Tcl builtin is not in Appendix A, so it cannot be
# the command word at all, and there is nothing left for a refused verb to be
# laundered through.  The set is derived from api_index.json (217 entries at
# the time of writing) rather than hardcoded, so a rebuilt index cannot leave
# this list silently stale.
def user_actions() -> tuple[set, dict]:
    """(exact names, {lowercased: canonical}) for every Appendix A action."""
    global _ua_cache
    if _ua_cache is None:
        names = {n for n in load_index().get("userActions", {})
                 if isinstance(n, str)}
        _ua_cache = (names, {n.lower(): n for n in names})
    return _ua_cache

# `exit`/`Exit` in COMMAND position anywhere in a script: start of script, after
# a separator, or opening a braced body / bracketed substitution.  Deliberately
# narrow -- `info commands *exit*`, `$exitCode` and `puts "exit"` do not match.
FATAL_EVAL = re.compile(r"(?:^|[;\[{\n\r])\s*(?:::)?[Ee]xit\b")

# The same call handed to a builtin that will evaluate it: `eval exit`,
# `catch exit`, `after 0 exit`, `uplevel #0 exit`, `namespace eval :: exit`.
# `exit` must be the NEXT word, which keeps `catch {info commands *exit*}` out
# of it.
#
# THIS IS AN ACCIDENT GUARD AND NOTHING MORE.  It is a text scan over arbitrary
# Tcl, so it is defeated by one indirection (`set c exit; $c`) and always will
# be -- deciding what a script runs requires running it.  The security-shaped
# claim that used to sit here, that this scan stops capture_command's refusal
# being laundered through capture_eval, was never true and is not what closes
# that hole: capture_command's allow-list is (see SCRIPT_CMDS).  capture_eval
# is the raw channel by design and the port itself has no authentication at
# all, so anything reachable here is reachable by any local process.
FATAL_EVAL_LAUNDER = re.compile(
    r"(?:^|[;\[{\n\r])\s*"
    r"(?:(?:namespace|interp)\s+eval\s+\S+|eval|catch|uplevel(?:\s+\#?\d+)?"
    r"|after\s+\d+|apply)"
    r"\s+\{?\s*(?:::)?[Ee]xit\b")

EXIT_REFUSAL = (
    "REFUSED: `{0}` terminates Capture.exe, discarding whatever the user has "
    "open -- including unsaved work. There is no undo for this and no way to "
    "restart Capture from the bridge, because the bridge dies with it.\n"
    "If Capture really needs to close, ask the user to close it themselves.")


def refuse_command(verb: str) -> str | None:
    """Return a refusal message for a user-action command word, or None."""
    low = verb.lower()
    if low in FATAL_CMDS:
        return EXIT_REFUSAL.format(verb)
    if DIALOG_PAT.search(verb) or low in DIALOG_CMDS:
        msg = [f"REFUSED: `{verb}` opens a MODAL dialog.",
               "Every bridge request runs on Capture's single main UI thread. "
               "The dialog waits for a human on a window nobody is watching, "
               "this call times out, and the request is still queued when the "
               "dialog is dismissed -- so retrying stacks a second dialog. The "
               "bridge cannot cancel it and cannot dismiss it.",
               "It is not unrecoverable, though, and an earlier version of "
               "this text implied it was: a dialog that IS up can be cleared "
               "from outside the process in seconds (find the visible #32770 "
               "owned by Capture, PostMessage BM_CLICK 0x00F5 to its button, "
               "or WM_COMMAND IDOK 1 / IDCANCEL 2 to the dialog -- measured "
               "live 2026-08-01, the bridge answered 15 ms later). That is the "
               "remedy when one has already appeared; it is not a reason to "
               "open one on purpose, because the abandoned request still runs "
               "when the dialog clears. Read the dialog and ask the user "
               "before pressing anything: a button press can discard unsaved "
               "work."]
        m = DIALOG_PAT.search(verb)
        if m:
            sib = verb[:m.start()]
            ent = load_index().get("userActions", {}).get(sib)
            if ent:
                sigs = ", ".join(f"{sib} {' '.join(o.get('args', []))}".strip()
                                 for o in ent.get("overloads", [])[:3])
                msg.append(f"Use the non-dialog form instead: {sigs}\n"
                           f"(capture_api pattern='{sib}' for the exact "
                           "arguments and types.)")
            else:
                msg.append(f"Look for a non-dialog sibling: capture_api "
                           f"pattern='{sib}'.")
        else:
            msg.append("Use the pure-database path instead "
                       "(capture_cookbook topic='create').")
        return "\n".join(msg)
    if low in BLIND_UI_CMDS:
        return (f"REFUSED: `{verb}` synthesises raw mouse/keyboard input at "
                "coordinates or keystrokes it cannot verify, on a Capture "
                "window nobody is looking at -- it can confirm a destructive "
                "prompt that was never seen. Drive the object model instead "
                "(capture_inspect to find the object, then the documented "
                "user action or the Dbo* API).")
    return None


# ---------------------------------------------------------------------------
# tool: capture_eval
# ---------------------------------------------------------------------------
def tool_eval(args: dict) -> str:
    code = sarg(args, "code", strip=False)
    timeout = narg(args, "timeout", 30.0, MIN_TIMEOUT, MAX_TIMEOUT)
    if not code.strip():
        raise ToolError("no code given")
    # capture_eval is the raw channel and is not filtered -- that is the point
    # of it.  The ONE exception is the call that ends the process, refused here
    # because a model reaching for it by accident costs the user every unsaved
    # design in the session.  It is an accident guard, not a boundary: see
    # FATAL_EVAL_LAUNDER.
    m = FATAL_EVAL.search(code) or FATAL_EVAL_LAUNDER.search(code)
    if m:
        raise ToolError(EXIT_REFUSAL.format(m.group().strip(" \t\r\n;[{")) +
                        "\nIf this match is a false positive (the word `exit` "
                        "in command position but not Tcl's `exit`), rename it "
                        "or run the rest of the script without that line.")
    result = cap_client(timeout).tcl(code, timeout=timeout)
    # No wrapper offset note here: ::ccb::ev evaluates the script verbatim at
    # uplevel #0, so reported line numbers are already right.
    return f"--- result ---\n{result}" if result else "--- result ---\n(empty)"


# ---------------------------------------------------------------------------
# tool: capture_command
# ---------------------------------------------------------------------------
def tool_command(args: dict) -> str:
    cmd = sarg(args, "command")
    if not cmd:
        raise ToolError("no command given")
    timeout = narg(args, "timeout", 30.0, MIN_TIMEOUT, MAX_TIMEOUT)

    # The refusals below inspect ONE command word, so this tool has to
    # guarantee that one command word is all that runs.  `;` and a newline
    # start a second command; `[...]` runs a nested one in argument position
    # (`ZoomAll [Exit]` is not an argument, it is a call).  All three used to
    # pass straight through to `uplevel #0`.
    found = [c for c in (";", "\n", "\r", "[", "]") if c in cmd]
    if found:
        raise ToolError(
            "REFUSED: capture_command sends exactly ONE user-action command, "
            "and this one contains " +
            ", ".join(repr(c) for c in found) +
            ".\nA `;`, a newline or a `[...]` substitution introduces a second "
            "command that the refusal check above would never see -- "
            "`ZoomAll; Exit` really did reach Capture and run Exit.\n"
            "Send one command, or use capture_eval if you genuinely need a "
            "script (it is the raw channel and says so).")

    word = cmd.split()[0]
    if not CMD_WORD.match(word):
        raise ToolError(
            f"REFUSED: {word!r} is not a plain command name.\n"
            "Tcl substitutes the command word before dispatching it, so `$c`, "
            r"`\x45xit` and `{Exit}` all name a command this check cannot see. "
            "The command word must be a bare identifier (optionally ::-prefixed): "
            "letters, digits and underscore. Arguments are unrestricted.")
    verb = word[2:] if word.startswith("::") else word

    refusal = refuse_command(verb)
    if refusal:
        raise ToolError(refusal)

    # THE reason this tool's guarantee is now true.  Refusing by name can only
    # ever see the command WORD, so anything that can carry a second command in
    # argument position defeats it: `eval exit`, `catch exit`, `after 0 exit`,
    # `uplevel #0 exit`, `namespace eval :: exit` and `eval
    # PlacePartWithDialog 1.0 2.0` all sailed past the checks above, and
    # `eval exit` terminated a real Capture process in testing.
    # A narrower regex is not the answer -- the regex is what failed.  The
    # answer is that the command word has to BE a user action, so a script
    # evaluator is never eligible to be one.
    if verb in SCRIPT_CMDS:
        raise ToolError(
            f"REFUSED: `{verb}` is a Tcl builtin that runs its argument as a "
            "script (or reaches outside the interpreter). capture_command "
            "checks ONE command word, so this is how a refused verb gets "
            "smuggled past that check -- `eval exit` really did end a Capture "
            "process.\n"
            "capture_command only sends Appendix A user actions. If you need "
            "Tcl control flow, use capture_eval: it is the raw channel, it "
            "says so, and it does not pretend to have checked anything.")

    actions, by_lower = user_actions()
    if not actions:
        # Fail CLOSED.  With no index there is no allow-list, and a guard that
        # quietly becomes a deny-list when a file is missing is worse than one
        # that stops: the failure would be invisible exactly when the guarantee
        # stopped holding.
        raise ToolError(
            "REFUSED: api_index.json could not be read, so the list of valid "
            "user-action commands is unavailable and this tool cannot verify "
            "that what it sends is one.\n"
            + index_setup_hint() +
            "Or use capture_eval, which makes no such promise.")
    if verb not in actions:
        canon = by_lower.get(verb.lower())
        if canon:
            # Tcl dispatch is case-sensitive, so `zoomall` would not have run
            # in Capture either -- it would have raised `invalid command name`.
            raise ToolError(
                f"REFUSED: `{verb}` is not spelled the way Appendix A spells "
                f"it, and Tcl command dispatch is case-sensitive -- Capture "
                f"would answer `invalid command name \"{verb}\"`.\n"
                f"Use `{canon}`.")
        raise ToolError(
            f"REFUSED: `{verb}` is not an Appendix A user action, and "
            "capture_command sends nothing else.\n"
            "That restriction is the whole guarantee of this tool: the verb "
            "that gets checked is the verb that runs, which is only true "
            "while the command word cannot be a Tcl builtin that evaluates "
            "its arguments.\n"
            f"  * check the name:      capture_api pattern='{verb}'\n"
            "  * database / CIS work: capture_eval (Dbo* calls and Appendix C "
            "CIS commands are not user actions and belong there)\n"
            "  * reading the design:  capture_inspect")

    cap = cap_client(timeout)

    # A FAILED `Open` moves the process cwd (measured 2026-09-01 --
    # an absolute path that opened nothing still moved it to %TEMP%), while a
    # successful one does not.  `Open` resolves relative paths against cwd, so
    # the next relative path is then measured from somewhere nobody chose.
    #
    # ★ READ THIS BEFORE TRUSTING THE GUARD.  The case it exists for is the
    # case it CANNOT act on.  A failing `Open` raises a modal dialog, which
    # blocks the bridge, so the send below times out and the restore can never
    # run -- and after someone clears the dialog the abandoned call finishes
    # and leaves cwd moved anyway.  So this does two things of unequal value:
    # it restores cwd after a command that RETURNS (cheap, and correct if some
    # other action turns out to move it), and on the blocked path it says
    # plainly that cwd may have been left somewhere else.  Naming the drift is
    # most of what is on offer here; preventing it is not.
    guard_cwd = verb in CWD_MOVING_CMDS
    cwd_before = ""

    # Guard the precondition that makes this whole family fail confusingly:
    # with only the Start Page open, Place*/Select*/GetActivePage all throw
    # `RuntimeError Command Requires SchematicView`.
    if barg(args, "require_view", True):
        try:
            # The caller's timeout, not a hardcoded 10 s: timeout=2 used to
            # block for 10.  cwd rides along when it is wanted, so the guard
            # costs no extra round trip on the way in.
            probe = cap.tcl(
                'return "[IsSchematicViewActive]\n[pwd]"' if guard_cwd
                else "return [IsSchematicViewActive]", timeout=timeout)
            active, _, cwd_before = probe.partition("\n")
            cwd_before = cwd_before.strip()
        except (BridgeError, CaptureError) as exc:
            # RAISE, do not return: a returned string is wrapped isError=false,
            # and a total transport failure reported as a successful tool call
            # is worse than no tool at all.
            raise ToolError(f"could not check schematic view state, so `{verb}` "
                            f"was NOT sent: {exc}{bridge_hint()}") from None
        if active.strip() != "1":
            raise ToolError(
                "REFUSED: no schematic view is active (IsSchematicViewActive "
                f"= {active.strip()!r}), so `{verb}` would fail with "
                "`RuntimeError Command Requires SchematicView`.\n"
                "User-action commands need an open schematic page. Only the "
                "Start Page appears to be up. Either open a page in Capture, "
                "or use the database API (capture_inspect / capture_eval), "
                "which needs no view.\n"
                "Pass require_view=false to send it anyway.")
    elif guard_cwd:
        # No view precheck to ride along with, so the read costs its own trip.
        # Only for the commands that need it, and failing to get it is not
        # worth refusing the command over -- it just means no guard.
        try:
            cwd_before = cap.tcl("return [pwd]", timeout=timeout).strip()
        except (BridgeError, CaptureError):
            cwd_before = ""

    try:
        result = cap.tcl(cmd, timeout=timeout)
    except (BridgeError, CaptureError) as exc:
        if guard_cwd and cwd_before:
            # Do NOT try to restore here: the usual reason we are in this
            # branch is a modal dialog holding the bridge, and a restore call
            # would just block for another full timeout on top of the one the
            # caller already paid.
            raise ToolError(
                f"{exc}\n\n"
                f"cwd WARNING: `{verb}` can move Capture's working directory "
                f"and this call did not come back, so it could not be put "
                f"back. It was {cwd_before} before the call. Relative paths "
                f"are resolved against it, so check `capture_status` (it "
                f"prints cwd) once the bridge answers again.") from None
        raise

    note = ""
    if guard_cwd and cwd_before:
        try:
            moved = cap.tcl(restore_cwd_script(cwd_before), timeout=timeout)
            if moved.strip() == "moved":
                note = (f"\n--- note ---\ncwd had been moved by `{verb}`; "
                        f"restored to {cwd_before}")
        except (BridgeError, CaptureError) as exc:
            note = (f"\n--- note ---\ncould not check cwd after `{verb}` "
                    f"({type(exc).__name__}); it may have been left somewhere "
                    f"other than {cwd_before}")

    head = f"sent: {cmd}\n--- result ---\n{result}" if result else f"sent: {cmd}"
    return head + note


# ---------------------------------------------------------------------------
# tool: capture_status
# ---------------------------------------------------------------------------
def visible_dialogs() -> tuple[list, str]:
    """Every VISIBLE top-level #32770 window, as [(pid, hwnd, title)].

    Why this is here at all: a script still running, a Tcl loop that never ends
    and a modal dialog all leave the bridge silent, they are INDISTINGUISHABLE
    on the socket (connect succeeds, no reply, in all three cases), and they
    need different responses.  A dialog is a ten-second fix from outside the
    process.  With no dialog up, wait and check again with capture_status: only
    time tells the other two apart, and whether to end the process is the
    user's decision.  Live on 2026-08-01 a dialog held the bridge
    four times (capOpenProject with no args, `Open` given an object path,
    PlacePart with a device name not in the library twice) and each recovery
    was: PostMessage BM_CLICK 0x00F5 to the dialog's button, or WM_COMMAND
    IDOK 1 / IDCANCEL 2 to the dialog; the bridge answered again 15 ms later.
    Read the dialog and ask the user before pressing anything: a button press
    can discard unsaved work.  The window list is the ONLY place that
    distinction is visible, so triage has to look there.

    ctypes rather than a PowerShell/Add-Type probe: measured sub-millisecond
    here versus ~1 s to compile the C# shim, and it needs no subprocess at
    all.  Every call used is a pure query -- EnumWindows, IsWindowVisible,
    GetClassNameW, GetWindowTextW, GetWindowThreadProcessId.  NOTHING here
    posts a message or touches a window: capture_status is read-only and
    stays read-only.  Dismissing a dialog is deliberately left to the caller,
    because clicking a button on a dialog nobody has read is exactly the blind
    confirmation BLIND_UI_CMDS refuses.

    Returns ([], reason) rather than raising -- triage that dies is worthless.
    """
    if not sys.platform.startswith("win"):
        return [], "not Windows"
    try:
        import ctypes
        import ctypes.wintypes as wt

        u32 = ctypes.WinDLL("user32", use_last_error=True)
        cb_t = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        u32.EnumWindows.argtypes = [cb_t, wt.LPARAM]
        u32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
        u32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
        u32.IsWindowVisible.argtypes = [wt.HWND]
        u32.GetWindowThreadProcessId.argtypes = [wt.HWND,
                                                 ctypes.POINTER(wt.DWORD)]
        out: list = []

        def each(hwnd, _lparam):
            try:
                if not u32.IsWindowVisible(hwnd):
                    return True
                cls = ctypes.create_unicode_buffer(64)
                u32.GetClassNameW(hwnd, cls, 64)
                if cls.value != "#32770":       # the generic Win32 dialog class
                    return True
                pid = wt.DWORD()
                u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                txt = ctypes.create_unicode_buffer(256)
                u32.GetWindowTextW(hwnd, txt, 256)
                out.append((int(pid.value), int(hwnd), txt.value))
            except Exception:  # noqa: BLE001 - one bad window must not stop the walk
                pass
            return True

        u32.EnumWindows(cb_t(each), 0)
        return out, ""
    except Exception as exc:  # noqa: BLE001
        return [], f"{type(exc).__name__}: {exc}"


def tool_status(_args: dict) -> str:
    lines: list[str] = []
    capture_pids: list[str] = []

    # probe 1: is a Capture process there at all
    try:
        import subprocess
        NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        ps = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32",
                          "WindowsPowerShell", "v1.0", "powershell.exe")
        # Detached stdin: this server's own stdin carries JSON-RPC traffic and
        # must never be handed to a child process.
        out = subprocess.run(
            [ps, "-NoProfile", "-NonInteractive", "-Command",
             "Get-Process -Name Capture -ErrorAction SilentlyContinue | "
             "ForEach-Object { \"$($_.Id) $($_.Responding) "
             "$([int]($_.PrivateMemorySize64/1MB))\" }"],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
            timeout=20, creationflags=NO_WINDOW)
        txt = out.stdout.strip()
        if txt:
            for row in txt.splitlines():
                parts = row.split()
                if len(parts) >= 3:
                    pid, resp, mb = parts[0], parts[1], parts[2]
                    capture_pids.append(pid)
                    lines.append(f"Capture.exe : PID {pid}, Responding={resp}, "
                                 f"{int(mb):,} MB private")
                    if resp.lower() == "false":
                        lines.append("              ^ NOT responding: the main "
                                     "thread is blocked. Check the dialogs line "
                                     "below FIRST: a modal dialog blocks the "
                                     "bridge and clears in seconds. With no "
                                     "dialog up, a script is still running or "
                                     "is in a loop that never ends (which "
                                     "cannot be cleared through the bridge): "
                                     "wait, then run capture_status again. "
                                     "Ending the process is the user's "
                                     "decision.")
        else:
            lines.append("Capture.exe : NOT running")
    except Exception as exc:  # noqa: BLE001 - diagnostics must never fail hard
        lines.append(f"Capture.exe : could not check ({type(exc).__name__}: {exc})")

    # probe 2: bounded round trip -- the only real liveness evidence
    okp, state = cap_client(3.0, autostart=False).ping(timeout=3.0)
    lines.append(f"bridge      : {state}")
    if BRIDGE_PORT != DEFAULT_PORT:
        lines.append(f"              ^ using port {BRIDGE_PORT} "
                     f"(CAPBRIDGE_PORT override; default is {DEFAULT_PORT})")

    # probe 3: is a modal dialog holding the main thread?
    #
    # This is the line that would have saved hours on 2026-08-01.  It is only
    # meaningful NEXT TO the bridge line above, so read them together:
    #   bridge silent  + a #32770 owned by Capture -> almost certainly the
    #                    dialog, and it clears from outside in seconds
    #   bridge silent  + no #32770                 -> a script still running, or
    #                    a runaway loop; waiting is the only way to tell
    #   bridge answers + a #32770                  -> a MODELESS dialog, or one
    #                    on another thread; it is not blocking anything
    # A #32770 on its own proves nothing: #32770 is the generic Win32 dialog
    # class, so ordinary modeless Capture windows use it too.  Saying "dialog
    # up" and "Capture is blocked" are different claims and this refuses to
    # conflate them.
    # "the bridge did not answer" and "the bridge refused the connection" are
    # different diagnoses and only the FIRST can be a modal dialog: a blocked
    # Capture still has the listening socket open, so the connect succeeds and
    # the silence follows.  ping() reports the blocked case with a leading
    # WEDGED token; anything else (NOT LISTENING, BUSY, a transport error) is
    # not silence and must not be pinned on a window.
    silent = state.startswith("WEDGED")
    dlgs, why = visible_dialogs()
    if why:
        lines.append(f"dialogs     : could not check ({why})")
    else:
        mine = [d for d in dlgs if str(d[0]) in capture_pids]
        if not capture_pids and dlgs:
            # No pid list to filter with -- report rather than guess an owner.
            lines.append(f"dialogs     : {len(dlgs)} visible #32770 window(s) on "
                         "the desktop, but the Capture PID list is unavailable "
                         "so none can be attributed to it")
        elif not mine:
            lines.append("dialogs     : none visible on Capture "
                         "(no #32770 window owned by it)")
        else:
            lines.append(f"dialogs     : {len(mine)} VISIBLE #32770 window(s) "
                         "owned by Capture")
            for pid, hwnd, title in mine[:5]:
                # show_field, not !r.  A dialog title is very often a PATH
                # ("ERROR(ORCAP-19005): c:\\SCHEMATIC1\\PAGE1 was not found")
                # and Python's repr doubles every backslash in it -- the exact
                # display bug that made what=designs print a wrong path on
                # 2026-08-01. show_field escapes only what would be ambiguous.
                lines.append(f'              hwnd 0x{hwnd:08X} (PID {pid}) '
                             f'"{show_field(title)}"')
            if okp:
                lines.append("              ^ the bridge is still answering, so "
                             "this is not blocking it (modeless, or on another "
                             "thread). Leave it alone unless the user asked.")
            elif not silent:
                # Refused or BUSY, not silent.  A dialog cannot cause a refusal --
                # capbridge.tcl simply is not loaded -- and blaming it there
                # would send the reader off dismissing windows while the real
                # remedy is one `source` command.  BUSY is different: the request
                # that holds the interpreter may be the one that raised this
                # dialog, so the message has to cover both.
                lines.append("              ^ the bridge did not time out, so read "
                             "the bridge line above first. If the port was "
                             "refused, this dialog is not the reason: "
                             "capbridge.tcl is not loaded, fix that (see "
                             "below). If it said BUSY and stays BUSY, the "
                             "running request may be waiting for this dialog: "
                             "read it with capture_dialog.")
            else:
                lines.append("              ^ THIS IS THE LIKELY REASON THE "
                             "BRIDGE IS SILENT, and it is recoverable in "
                             "seconds without restarting Capture: PostMessage "
                             "BM_CLICK (0x00F5) to the dialog's button hwnd, or "
                             "PostMessage WM_COMMAND with IDOK (1) or IDCANCEL "
                             "(2) to the dialog. Measured live 2026-08-01: the "
                             "bridge answered again 15 ms later. Read the "
                             "dialog and ask the user before pressing "
                             "anything: a button press can discard unsaved "
                             "work. capture_status will not "
                             "click a dialog for you, because confirming a "
                             "prompt nobody has read is how work gets "
                             "destroyed. Afterwards READ BACK any state you "
                             "were changing: the request that popped this "
                             "dialog resumes when it clears.")

    # probe 4: can user actions run at all?
    #
    # IsSchematicViewActive == 1 is the PRECONDITION for the whole
    # Place*/Select* family, opening a project does NOT establish it (the Start
    # Page stays the active MDI child), and the resulting failure is a bare
    # `RuntimeError Command Requires SchematicView` that reads like a broken
    # command rather than a missing precondition.  Cheap to ask, so ask.
    # Only when the bridge answered: otherwise this just re-pays the timeout.
    if okp:
        try:
            # Both answers in ONE round trip. cwd rides along with the view
            # check rather than costing a second call, because it is only worth
            # having if it is cheap enough to always be there.
            probe = cap_client(3.0, autostart=False).tcl(
                "return \"[IsSchematicViewActive]\\n[pwd]\"", timeout=3.0)
            sv, _, cwd = probe.strip().partition("\n")
            sv, cwd = sv.strip(), cwd.strip()
        except (BridgeError, CaptureError, OSError) as exc:
            lines.append(f"schem view  : could not check "
                         f"({type(exc).__name__}: {str(exc).splitlines()[0]})")
        else:
            # A FAILED `Open` moves the process cwd -- measured
            # 2026-09-01, an absolute path that opened nothing still moved it
            # from the install's tools/bin to %TEMP%. `Open` resolves relative
            # paths against cwd, so after that a relative path is measured from
            # somewhere nobody chose, and the bad case is not a miss but a hit
            # on a different file. It was invisible until now; printing it is
            # the cheap half of the fix.
            if cwd:
                lines.append(f"cwd         : {cwd}")
            if sv == "1":
                lines.append("schem view  : ACTIVE (IsSchematicViewActive = 1) "
                             "-- capture_command user actions can run")
            else:
                lines.append(
                    f"schem view  : NOT active (IsSchematicViewActive = {sv!r}) "
                    "-- every Place*/Select* user action will fail with "
                    "`RuntimeError Command Requires SchematicView`. Opening a "
                    "project does not fix this on its own; a schematic page has "
                    "to be the ACTIVE MDI child. capture_inspect and the Dbo* "
                    "API need no view and work regardless.")

    # probe 5: local artifacts
    idx = load_index()
    if "_error" in idx:
        if os.path.exists(API_INDEX):
            lines.append(f"api index   : UNAVAILABLE ({idx['_error']})\n"
                         f"              rebuild with: {REBUILD_HINT}\n"
                         f"              {RESTART_HINT.strip()}")
        else:
            lines.append("api index   : UNAVAILABLE -- not set up (api_index.json "
                         "is built locally; see README, install step 5)\n"
                         f"              build with: {REBUILD_HINT}\n"
                         f"              {RESTART_HINT.strip()}")
    else:
        lines.append(f"api index   : {idx.get('count', 0):,} symbols "
                     f"({idx.get('release')}, provenance={idx.get('provenance')})")
    lines.append(f"lib helpers : {'present' if os.path.exists(LIB_TCL) else 'MISSING'} "
                 f"({LIB_TCL})")
    lines.append(f"app note    : {'present' if os.path.exists(APPNOTE) else 'MISSING -- not set up (local material; see README, install step 5)'}")

    if not okp:
        lines.append(bridge_hint().strip())
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# tool: capture_launch
# ---------------------------------------------------------------------------
def tool_launch(args: dict) -> str:
    want = str(args.get("release") or "").strip()
    installs = capture_host.find_installs()

    running, run_err = capture_host.running_pids()
    if run_err:
        # Same rule as the auto-launch path: refuse rather than risk a second
        # instance on a probe that could not see.
        raise ToolError(
            f"not launching: could not check whether Capture is already "
            f"running ({run_err}). Starting a second instance on a blind "
            f"probe is worse than not starting one at all -- two Captures "
            f"holding the same design is not a state this bridge can "
            f"untangle.")
    if running:
        # Never a second instance. Two Captures both holding the same design is
        # a worse problem than the one this tool exists to solve.
        okp, state = cap_client(3.0, autostart=False).ping(timeout=3.0)
        return (f"Capture is ALREADY running (PID {', '.join(map(str, running))}) "
                f"-- not launching a second instance.\n"
                f"bridge: {state}\n"
                + ("" if okp else
                   "A running Capture that accepts the connection but does not "
                   "answer is still running a script, stuck in a loop that "
                   "never ends, or behind a modal dialog. capture_dialog shows "
                   "whether a dialog is up. If none is, wait, then check again "
                   "with capture_status. Starting another Capture would fix "
                   "none of these, and ending this one discards every unsaved "
                   "change, so that is the user's decision."))

    inventory = "\n".join(
        f"  {i['release'] or '?':>6}  shim={'yes' if i['has_shim'] else 'NO '}  {i['exe']}"
        for i in installs) or "  (none found)"

    pick, why = capture_host.pick_install(installs, want)
    if pick is None:
        raise ToolError(f"not launching: {why}\n\ninstalls seen:\n{inventory}")

    started, msg = capture_host.start(pick["exe"])
    if not started:
        raise ToolError(f"launch failed: {msg}")

    good, note = capture_host.wait_for_bridge(
        lambda: Capture(port=BRIDGE_PORT, timeout=5.0).ping(timeout=4.0),
        float(args.get("wait_s") or LAUNCH_WAIT_S))
    head = f"launched: {pick['exe']}\nchosen because: {why}\n{note}"
    if good:
        return head
    return (head + "\n\nCapture started but the bridge never answered. The "
            "usual cause is the autoload shim not being sourced -- check "
            f"{pick['shim']} and the autoload.log it writes.")


# ---------------------------------------------------------------------------
# tool: capture_dialog
# ---------------------------------------------------------------------------
def _render_dialogs(dlgs: list) -> str:
    out = []
    for d in dlgs:
        btns = ", ".join(f"{b['text']!r} (hwnd {b['hwnd']})"
                         for b in d["buttons"]) or "(none found)"
        out.append(f"hwnd {d['hwnd']}  pid {d['pid']}\n"
                   f"  title  : {d['title']!r}\n"
                   f"  message: {d['body'] or '(no static text)'}\n"
                   f"  buttons: {btns}")
    return "\n\n".join(out)


def tool_dialog(args: dict) -> str:
    action = str(args.get("action") or "read").strip().lower()
    dlgs, err = capture_host.dialogs_detailed()
    if err:
        raise ToolError(f"could not enumerate dialogs: {err}")

    pid_list, pid_err = capture_host.running_pids()
    pids = set(pid_list)
    mine = [d for d in dlgs if d["pid"] in pids] if pids else []

    if action == "read":
        if not dlgs:
            return ("no visible #32770 dialog anywhere on this desktop.\n"
                    "If the bridge is silent and no dialog is up, a script is "
                    "still running, or previously submitted Tcl is in a loop "
                    "that never ends. Wait, then check again with "
                    "capture_status. A loop is not recoverable through this "
                    "bridge, but ending the process discards every unsaved "
                    "change, so that is the user's decision.")
        body = _render_dialogs(mine or dlgs)
        head = (f"{len(mine)} dialog(s) owned by Capture"
                if mine else
                f"NO dialog owned by Capture; {len(dlgs)} owned by other processes")
        return f"{head}\n\n{body}"

    if action != "dismiss":
        raise ToolError(f"unknown action {action!r}; use 'read' or 'dismiss'")

    # ---- dismiss: only ever a button the caller named, on a dialog it read ----
    hwnd = args.get("hwnd")
    label = str(args.get("button") or "")
    if hwnd is None:
        raise ToolError(
            "dismiss needs `hwnd`, naming WHICH dialog. Call action='read' "
            "first and pass the hwnd it reports. There is no 'the dialog' -- "
            "more than one can be up, and they are not interchangeable.")
    try:
        hwnd = int(hwnd)
    except (TypeError, ValueError):
        raise ToolError(f"hwnd must be an integer, got {args.get('hwnd')!r}")

    # ★ ONLY CAPTURE'S OWN DIALOGS ARE DISMISSIBLE.  `dlgs` is every visible
    # #32770 on the desktop, which is right for READING -- triage wants to see
    # what is on screen -- and wrong for CLICKING. This tool exists to clear
    # dialogs that block Capture's bridge; pressing a button in some other
    # application's dialog is not a smaller version of that, it is a different
    # act, and "Yes" in an unrelated program can mean anything at all.
    if pid_err:
        raise ToolError(
            f"refusing to dismiss: could not determine which dialogs belong to "
            f"Capture ({pid_err}). Without that this tool cannot tell its own "
            f"dialog from another application's, and it will not click blind.")
    if not pids:
        raise ToolError(
            "refusing to dismiss: no Capture process is running, so no visible "
            "dialog belongs to it. Nothing here is this tool's to click.")

    target = next((d for d in mine if d["hwnd"] == hwnd), None)
    if target is None:
        foreign = next((d for d in dlgs if d["hwnd"] == hwnd), None)
        if foreign is not None:
            raise ToolError(
                f"REFUSED: hwnd {hwnd} is a dialog owned by PID "
                f"{foreign['pid']}, which is not Capture "
                f"({', '.join(map(str, sorted(pids)))}).\n"
                f"capture_dialog dismisses Capture's own dialogs, because that "
                f"is what unblocks the bridge. Clicking a button in another "
                f"application is outside what this tool is for, and it cannot "
                f"know what that button does.\n"
                f"It says: {foreign['body'][:200] or foreign['title']!r}")
        raise ToolError(
            f"no visible Capture dialog with hwnd {hwnd} right now. It may "
            f"have been dismissed already; call action='read' again.")

    button, reason = capture_host.find_button(target, label)
    if button is None:
        raise ToolError(
            f"refusing to dismiss: {reason}\n\nthe dialog says:\n"
            f"{_render_dialogs([target])}")

    posted, msg = capture_host.click(button["hwnd"], dialog_hwnd=hwnd)

    after, _ = capture_host.dialogs_detailed()
    gone = not any(d["hwnd"] == hwnd for d in after)
    if not posted and not gone:
        raise ToolError(
            f"could not dismiss hwnd {hwnd}: {msg}\n"
            f"the dialog says: {target['body'] or target['title']}\n"
            f"It is still up and the bridge stays blocked until it clears. "
            f"Clicking it by hand works and costs nothing.")
    state = "gone" if gone else ("STILL UP -- it may have opened another, "
                                 "or the click did not take")
    said = target["body"] or target["title"] or "(no text)"
    others = [d for d in after if d["hwnd"] != hwnd and d["pid"] == target["pid"]]
    tail = ""
    if others:
        # Dismissing one OrCAD dialog routinely opens the next, and the bridge
        # stays blocked until the LAST one clears. Saying so here stops the
        # caller reading "gone" as "recovered".
        tail = (f"\nBUT {len(others)} other dialog(s) are now up on the same "
                f"process -- the bridge stays blocked until they clear. "
                f"Call action='read' again.")
    return (f"clicked {button['text']!r} on hwnd {hwnd}\n"
            f"dialog said: {said}\n"
            f"route: {msg}\n"
            f"dialog is now {state}{tail}")


# ---------------------------------------------------------------------------
# tool: capture_api
# ---------------------------------------------------------------------------
def walk_bases(cls: str, classes: dict, seen: set | None = None) -> list[str]:
    """Follow the inheritance chain.

    `info commands <Class>_*` does NOT follow inheritance, so answering "what
    can I call on a DboSchematic" requires walking its bases too.
    """
    seen = seen or set()
    if cls in seen or cls not in classes:
        return []
    seen.add(cls)
    out = [cls]
    base = classes[cls].get("base") or ""
    for b in [x.strip() for x in base.split(",") if x.strip()]:
        out += walk_bases(b, classes, seen)
    return out


def distinct_overloads(entry: dict) -> list[dict]:
    """Drop overload rows that differ only by the manual line they were read at.

    Printing the same signature twice with nothing to tell the two apart is
    exactly the "which overload do I want" confusion this tool exists to
    remove.  The index now dedupes on (args, returns, params) itself and keeps
    every source line in `lines`, so this is normally a no-op -- it stays as a
    guard, because the rendering must not depend on the index getting it right.
    """
    seen: set = set()
    out: list[dict] = []
    for o in entry.get("overloads", []):
        key = (tuple(o.get("args") or []), o.get("returns"),
               tuple(o.get("params") or []))
        if key in seen:
            continue
        seen.add(key)
        out.append(o)
    return out


def fmt_overloads(entry: dict, name: str) -> list[str]:
    out = []
    for o in distinct_overloads(entry):
        sig = ", ".join(o.get("args", []))
        ret = f" : returns {o['returns']}" if o.get("returns") else ""
        out.append(f"    {name}({sig}){ret}")
        for p in o.get("params", []):
            out.append(f"        {p}")
    return out


def absence_report(name: str, idx: dict) -> list[str]:
    """Say whether a DOCUMENTED name is actually callable in this build.

    The gating is the point.  The old check only ran in the "nothing found"
    branch, but every documentedButAbsent name HAS an app-note entry by
    construction, so the warning fired for none of them and capture_doc
    answered all of them with a confident full signature.  Membership in
    `symbols` is the existence signal, so testing THAT makes the
    warning total, and keeps it right independently of how the index computes
    its own documentedButAbsent list.

    What a missing name means depends on where `symbols` came from.  In a
    "live" index it is the command list of the Capture that was asked, not the
    binaries.  An "appnote-only" index has no existence evidence at all: there
    `symbols` is empty and the only honest answer is that nobody looked.

    Three separate cases, and conflating them is what produced false claims:
      * `Class::Method` is the OBJECT form.  It is not a command and never was
        -- the callable spelling is `Class_Method`.  Reporting it as "absent"
        would be true and useless.
      * a name in enumGlobals is a SWIG enum constant: a Tcl variable, so
        `info commands` correctly says NOT FOUND while `$::NAME` works.
      * anything else that is documented and not in symbols really is missing.
    """
    symbols = idx.get("symbols", [])
    prov = idx.get("provenance")
    if prov == "appnote-only" and not symbols:
        out = [f"{name!r} is DOCUMENTED in the app note, but whether this build "
               "has it was NOT CHECKED: the Capture modules were not all read "
               "when this index was built (provenance=appnote-only), so it "
               "carries no existence evidence."]
        if "::" in name:
            meth = name.partition("::")[2]
            out.append(f"   {name} is the OBJECT form -- call it as `$obj {meth} "
                       "<args>`, not as a command.")
        else:
            out.append("   Confirm with capture_eval "
                       f"`info commands {name}` before relying on it.")
        return out
    if not symbols:
        return []
    live = prov == "live"
    symset = set(symbols)
    if "::" in name:
        cls, _, meth = name.partition("::")
        flat = f"{cls}_{meth}"
        out = [f"{name} is the OBJECT form -- call it as `$obj {meth} <args>`, "
               "not as a command."]
        if flat in symset:
            out.append(f"   The command spelling is {flat} (capture_api "
                       f"pattern='{flat}' for the flat argument list).")
        else:
            out.append(f"   Neither {name} nor {flat} is in "
                       + ("the command list of the Capture this index was "
                          "built from" if live else "this build's binaries")
                       + "; the entry below is app-note only.")
        return out
    if name in symset:
        if name in set(idx.get("enumGlobals", [])):
            return [f"{name} is a SWIG ENUM CONSTANT, not a command: read it as "
                    f"$::{name}. `info commands {name}` correctly reports NOT "
                    "FOUND -- that is not evidence it is missing."]
        return []
    qualified = sorted(s for s in symbols if s.endswith("_" + name))[:6]
    out = [f"!! {name!r} is DOCUMENTED in the app note but was NOT in the "
           "command list of the Capture this index was built from "
           f"({idx.get('release', '?')}). A command that was not loaded at that "
           "moment is missing from the list too."
           if live else
           f"!! {name!r} is DOCUMENTED in the app note but is NOT a command in "
           f"this build ({idx.get('release', '?')}) -- it is absent from the "
           "shipped binaries."]
    if qualified:
        out.append("   " + ("Only CLASS-QUALIFIED names were in the list."
                            if live else "It exists only CLASS-QUALIFIED.")
                   + " Call it as: "
                   + ", ".join(qualified))
        out.append("   (The bare name below is the app note's own heading, not "
                   "a callable command.)")
    else:
        out.append("   The signature below is the app note's, and the app note "
                   "is 16.3-era. Confirm with capture_eval "
                   f"`info commands *{name}*` before relying on it.")
    return out


def calling_convention_note(name: str, entry: dict) -> list[str]:
    """Say how to call an `Class_Method` command WITHOUT overclaiming.

    This used to print "static form takes the object as the FIRST arg" on every
    db-static entry, unconditionally and as fact.  It is not a fact, and `kind`
    never meant what that line assumed: the index defines db-static as the flat
    CALLING SPELLING, not a C++ storage class.  The old line therefore told the
    model to pass an object to the DboTclHelper_s* family, which has none -- on
    the exact API the README calls the most common mistake.

    The index now carries `static` + `staticEvidence`, and its own note is
    blunt about there being no universal rule: DboLib_sGetName(obj, status)
    takes the object, DboTclHelper_sMakeCPoint(x, y) does not.  So: assert only
    what the index positively records, and otherwise hand over the app note's
    own discriminator, which the model can run itself.
    """
    if entry.get("static") is True:
        return ["    STATIC (index: static=true, evidence="
                f"{entry.get('staticEvidence', '?')}). The argument list above "
                "is COMPLETE for this spelling -- do NOT add an object. If an "
                "object is needed it is already listed: DboLib_sGetName takes "
                "(obj, status); DboTclHelper_sMakeCPoint takes (x, y) and no "
                "object at all."]
    return [
        "    CALLING FORM NOT RECORDED (index: staticEvidence="
        f"{entry.get('staticEvidence', 'not-stated')}). Do not guess -- there "
        "is no universal 'object goes first' rule for this spelling:",
        f"      instance method : {name} $obj <args above>   (object FIRST)",
        f"      true static     : {name} <args above>        (NO object)",
        "    Settle it: run the command with NO arguments via capture_eval and "
        f"read the arity error. 'Wrong number of arguments: {name} self ...' "
        "means the object goes first; no `self` means it does not. "
        "(This is the discriminator the app note describes.)"]


def tool_api(args: dict) -> str:
    pattern = sarg(args, "pattern")
    if not pattern:
        raise ToolError("need a pattern")
    idx = load_index()
    if "_error" in idx:
        raise ToolError(
            f"api index unavailable: {idx['_error']}\n"
            + index_setup_hint())

    symbols = idx.get("symbols", [])
    ua = idx.get("userActions", {})
    dbm = idx.get("dbMethods", {})
    classes = idx.get("dbClasses", {})
    enums = set(idx.get("enumGlobals", []))
    cis_only = set(idx.get("cisOnlySymbols", []))
    release = idx.get("release", "?")
    prov = idx.get("provenance")
    low = pattern.lower()

    out: list[str] = []

    # Existence has to be answered BEFORE anything is printed as a hit.  The
    # old code did the opposite: `if not exact and pattern in ua: exact =
    # [pattern]` PROMOTED a name to an exact hit precisely when it was missing
    # from the binaries -- a user action absent from `symbols` is the only case
    # that line could ever fire for.
    doc_only = absence_report(pattern, idx) if (pattern in ua or pattern in dbm) \
        else []
    if doc_only:
        out += doc_only + [""]

    # exact match wins over substring
    exact = [s for s in symbols if s.lower() == low]
    hits = exact or [s for s in symbols if low in s.lower()][:MAX_API_HITS]

    # a class name -> show the inheritance chain, which is the thing people
    # actually get wrong
    cls_key = next((c for c in classes if c.lower() == low), None)
    if cls_key:
        chain = walk_bases(cls_key, classes)
        out.append(f"class {cls_key}  ({release})")
        out.append(f"  inheritance chain: {' -> '.join(chain)}")
        out.append("  NOTE: `info commands {}_*` does NOT follow inheritance -- "
                   "query every class in that chain.".format(cls_key))
        for c in chain:
            ms = classes.get(c, {}).get("methods", [])
            out.append(f"  {c}: {len(ms)} methods")
            if ms:
                out.append("    " + ", ".join(sorted(ms)[:25])
                           + (f" ... (+{len(ms)-25})" if len(ms) > 25 else ""))
        out.append("")

    if not hits and not cls_key:
        if doc_only:
            # Documented but not a command name: the note above IS the answer.
            # Print the app-note signature under it anyway -- for an object
            # form that is the signature you call on the object.
            ent = ua.get(pattern) or dbm.get(pattern) or {}
            what = {"live": "not in the command list this index was built from",
                    "appnote-only": "existence not checked"
                    }.get(prov, "not a command name in this build")
            out.append(f"{pattern}  [app-note entry, kind={ent.get('kind')} -- "
                       f"{what}]")
            out += fmt_overloads(ent, pattern)
            out.append("")
            out.append("(no live probe was made: it only runs for a name the "
                       "index has as a symbol.)"
                       if prov in ("live", "appnote-only") else
                       "(no live probe: `info commands` cannot confirm a name "
                       "that is not a command.)")
            return "\n".join(out)
        near = [s for s in symbols if low[:6] in s.lower()][:15]
        msg = [f"no symbol matching {pattern!r} in the {release} index "
               f"({len(symbols):,} symbols)."]
        if prov == "appnote-only":
            msg.append("This index has no symbol list (provenance=appnote-only: "
                       "the Capture modules were not all read when it was "
                       "built), so this does NOT mean that the name is missing.")
        if near:
            msg.append("Did you mean: " + ", ".join(near))
        msg.append("It may still exist under another name; try capture_eval with "
                   f"`info commands *{pattern}*`.")
        return "\n".join(msg)

    for name in hits[:MAX_API_HITS]:
        if name in ua:
            out.append(f"{name}  [user-action]")
            out += fmt_overloads(ua[name], name)
            out.append("    requires an active schematic view "
                       "(IsSchematicViewActive == 1)")
        elif name in dbm:
            e = dbm[name]
            out.append(f"{name}  [{e.get('kind')}  class={e.get('class')}]")
            out += fmt_overloads(e, name)
            if e.get("kind") == "db-static":
                out += calling_convention_note(name, e)
        elif name in enums:
            # In symbols so it can be looked up, but SWIG binds a C++ enum as a
            # Tcl VARIABLE.  Saying "exists" without saying "variable" is how
            # `info commands IterDefs_SCHEMATICS` gets read as "missing".
            out.append(f"{name}  [SWIG enum constant -- a Tcl VARIABLE]")
            out.append(f"    read it as $::{name}; `info commands {name}` "
                       "reports NOT FOUND and that is CORRECT, not evidence "
                       "of absence.")
        else:
            out.append(f"{name}  ["
                       + ("in the command list of the Capture this index was "
                          "built from" if prov == "live" else "in binaries")
                       + "; no app-note signature]")
        if name in cis_only:
            out.append("    CIS-ONLY: found in the CIS module on disk. 17.2 "
                       "also ships plain OrCAD Capture, so this can be present "
                       "in the install and still absent at runtime without a "
                       "CIS session and licence. Only a live probe settles it.")
        out.append("")

    if len(hits) > MAX_API_HITS:
        out.append(f"... and {len(hits)-MAX_API_HITS} more matches (narrow the pattern)")

    # live probe -- authoritative for this build, but optional.  Bounded at
    # LIVE_PROBE_TIMEOUT: this is a name lookup, and it must not cost 15 s just
    # because the bridge is down.  `probe` is index-derived, never caller text,
    # so interpolating it into Tcl cannot inject.
    if barg(args, "live", True) and exact:
        probe = exact[:LIVE_PROBE_CAP]
        # `info commands` alone is the wrong question for an enum constant --
        # SWIG binds those as variables, so a correct NOT FOUND reads as a
        # contradiction of the index.  Ask both questions and label which one
        # answered.
        tcl = ("set r {}\n"
               "foreach n {%s} {\n"
               "  if {[llength [info commands $n]]} {\n"
               "    set v EXISTS\n"
               "  } elseif {[info exists ::$n]} {\n"
               "    set v {EXISTS (enum variable -- read $::name)}\n"
               "  } else {\n"
               "    set v {NOT FOUND}\n"
               "  }\n"
               "  append r \"$n -> $v\\n\"\n"
               "}\n"
               "return $r" % " ".join(probe))
        try:
            live = cap_client(LIVE_PROBE_TIMEOUT, autostart=False).tcl(
                tcl, timeout=LIVE_PROBE_TIMEOUT)
            out.append("--- live check against the running Capture ---")
            out.append(live.strip())
        except (BridgeError, CaptureError, OSError) as exc:
            out.append(f"(live probe unavailable: {exc.__class__.__name__}: "
                       f"{str(exc).splitlines()[0]})")

    out.append("")
    # The tag alone cannot say whether the app note was read: a "live" index is
    # built with or without it.  The app note is the only source of userActions
    # and dbMethods, so their presence is the evidence.  In a "live" index the
    # existence half never comes from the binaries, app note or not, and an
    # "appnote-only" index has no existence half.
    if prov == "binary-only" or not (ua or dbm):
        source = {"binary-only": "existence comes from this build's binaries "
                                 "alone",
                  "live": "existence comes from the running Capture that was "
                          "asked when the index was built",
                  "appnote-only": "existence was NOT checked, because the "
                                  "Capture modules were not all read when the "
                                  "index was built"
                  }.get(prov, "this index does not say where existence comes "
                              "from")
        out.append(f"index provenance: {prov} -- {source}. The index was built "
                   "without the app note, so nothing was compared with it and "
                   "no signature is available.")
    elif prov == "live":
        out.append(f"index provenance: {prov} -- "
                   "existence comes from the running Capture that was asked when "
                   "the index was built; signatures come from the app note only.")
    elif prov == "appnote-only":
        out.append(f"index provenance: {prov} -- "
                   "existence was NOT checked, because the Capture modules were "
                   "not all read when the index was built; signatures come from "
                   "the app note only.")
    else:
        out.append(f"index provenance: {prov} -- "
                   "existence comes from this build's binaries cross-checked with "
                   "the app note; signatures come from the app note only.")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# tool: capture_doc
# ---------------------------------------------------------------------------
def tool_doc(args: dict) -> str:
    name = sarg(args, "name")
    if not name:
        raise ToolError("need a name")
    idx = load_index()
    ua, dbm = idx.get("userActions", {}), idx.get("dbMethods", {})
    text = read_appnote()
    if not text:
        raise ToolError(APPNOTE_NOT_SET_UP)
    lines = text.splitlines()

    entry = ua.get(name) or dbm.get(name)
    if not entry:
        cand = [k for k in list(ua) + list(dbm) if name.lower() in k.lower()][:15]
        msg = [f"{name!r} has no app-note entry."]
        if cand:
            msg.append("Did you mean: " + ", ".join(cand))
        msg.append("Try capture_api for existence in this build.")
        return "\n".join(msg)

    # The absence check belongs HERE, on the found path.  It used to sit inside
    # the `if not entry:` branch above, where it could never fire: every
    # documented-but-absent name has an app-note entry by construction, so this
    # tool answered all of them with a confident signature and no warning.
    out = absence_report(name, idx)
    if out:
        out.append("")
    out.append(f"{name}  [{entry.get('kind')}]")
    if entry.get("class"):
        out.append(f"class: {entry['class']}")
    out.append("")
    for o in distinct_overloads(entry):
        sig = ", ".join(o.get("args", []))
        ret = f" : returns {o['returns']}" if o.get("returns") else ""
        out.append(f"{name}({sig}){ret}")
        for p in o.get("params", []):
            out.append(f"    {p}")
        ln = o.get("line")
        if ln:
            lo, hi = max(0, ln - 1), min(len(lines), ln + 12)
            out.append(f"  --- app note L{ln} ---")
            out += ["  " + s for s in lines[lo:hi]]
        out.append("")
    out.append("Source: Cadence 'OrCAD Capture TCL/Tk Extensions' app note "
               "(16.3-era). It documents the API, not this exact build -- "
               "use capture_api to confirm the command still exists in 17.2.")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# tool: capture_guide
# ---------------------------------------------------------------------------
def guide_index() -> list:
    """Split the app note into (title, start, end) once, memoised."""
    global _guide_cache
    if _guide_cache is not None:
        return _guide_cache
    text = read_appnote()
    if not text:
        _guide_cache = []
        return _guide_cache
    lines = text.splitlines()
    heads = [(n, ln) for n, ln in enumerate(lines)
             if ln.startswith("## ") or ln.startswith("### ")]
    out = []
    for i, (n, ln) in enumerate(heads):
        end = heads[i + 1][0] if i + 1 < len(heads) else len(lines)
        out.append((ln.lstrip("#").strip(), n, end, lines))
    _guide_cache = out
    return out


def tool_guide(args: dict) -> str:
    name = sarg(args, "name")
    idx = guide_index()
    if not idx:
        raise ToolError(APPNOTE_NOT_SET_UP)
    if not name:
        return ("capture_guide sections (" + str(len(idx)) + "):\n"
                + "\n".join("  " + t for t, _, _, _ in idx[:60])
                + (f"\n  ... and {len(idx)-60} more" if len(idx) > 60 else ""))

    low = name.lower()
    exact = [e for e in idx if e[0].lower() == low
             or e[0].lower().startswith(low + " ")]
    hits = exact or [e for e in idx if low in e[0].lower()]
    if not hits:
        return (f"no section matching {name!r}. Call capture_guide with no "
                "argument to list sections.")
    if len(hits) > 1 and not exact:
        return ("multiple sections match:\n"
                + "\n".join("  " + t for t, _, _, _ in hits[:40])
                + (f"\n  ... and {len(hits)-40} more" if len(hits) > 40 else ""))

    title, start, end, lines = hits[0]
    body = "\n".join(lines[start:end])
    if len(body) > GUIDE_SECTION_CAP:
        body = body[:GUIDE_SECTION_CAP] + \
            f"\n...[truncated at {GUIDE_SECTION_CAP} chars]"
    return body


# ---------------------------------------------------------------------------
# tool: capture_cookbook
# ---------------------------------------------------------------------------
def tool_cookbook(args: dict) -> str:
    topic = sarg(args, "topic")
    return cookbook.render(topic) if topic else cookbook.topics()


# ---------------------------------------------------------------------------
# tool: capture_inspect
# ---------------------------------------------------------------------------
INSPECT_CALLS = {
    "summary": "::ccbx::summary",
    "designs": "::ccbx::designs",
    "libs": "::ccbx::libs",
    "schematics": "::ccbx::schematics",
    "pages": "::ccbx::pages",
    "parts": "::ccbx::parts",
    "pins": "::ccbx::pins",
    "wires": "::ccbx::wires",
    # The only view that reads a DboNetSymbolInstance. Until it existed a
    # floating hierarchical port appeared in NO tool output at all, which is
    # why the 0.1-inch PlacePort bug had to be caught by a human from a
    # screenshot while every other view reported success.
    "ports": "::ccbx::ports",
    "nets": "::ccbx::nets",
    "hier": "::ccbx::hier",
    "selection": "::ccbx::selection",
    "props": "::ccbx::props",
}


def unescape_field(v: str) -> str:
    r"""Reverse ::ccbx::esc.  \\ -> backslash, \n, \r, \u -> \x1f.

    THE OTHER HALF OF THIS LIVES IN capbridge_lib.tcl AND THEY MOVE TOGETHER.
    Escaping on one side only is not a partial fix, it is a corruption: every
    value containing a backslash comes back doubled, or every value containing
    a newline silently splits into two rows.
    An unknown escape is left exactly as it was found rather than guessed at.
    """
    if "\\" not in v:
        return v
    out: list[str] = []
    i, n = 0, len(v)
    while i < n:
        c = v[i]
        if c == "\\" and i + 1 < n:
            d = v[i + 1]
            if d in _UNESC:
                out.append(_UNESC[d])
                i += 2
                continue
        out.append(c)
        i += 1
    return "".join(out)


_UNESC = {"n": "\n", "r": "\r", "u": "\x1f", "\\": "\\"}


def show_field(v: str) -> str:
    r"""Re-escape for DISPLAY.

    The table is aligned by column, so printing a real newline back into a cell
    re-creates the fabricated-row bug one layer further out -- the model reads
    the rendered text, not the wire.  Control characters therefore have to be
    shown as escapes.

    Backslash is escaped only where leaving it alone would make one of those
    escapes ambiguous, i.e. immediately before n, r, x or another backslash.
    Escaping it unconditionally was measured against live Capture on
    2026-08-01 and is far too costly on Windows: EVERY path doubles, so
    what=designs rendered the open design as
        <folder>\\TEST.DSN
    with every separator of the folder doubled, while the value on the wire and in the parsed record was the correct
    single-backslash path.  Paths are the most common cell this tool returns
    and a model copying one verbatim would use a wrong path -- a wrong answer
    stamped `status: ok`, which is the failure class this project exists to
    keep out.  `C:\new` still renders as `C:\\new`, unambiguously distinct
    from a cell containing a real newline.
    """
    out = []
    for i, ch in enumerate(v):
        if ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\x1f":
            out.append("\\x1f")
        elif ch == "\\":
            nxt = v[i + 1] if i + 1 < len(v) else ""
            out.append("\\\\" if nxt in ("n", "r", "x", "\\") else "\\")
        else:
            out.append(ch)
    return "".join(out)


class ContractError(ToolError):
    """The reply is not a capbridge_lib frame at all."""


def contract_error(why: str, raw: str) -> ContractError:
    return ContractError(
        f"CONTRACT VIOLATION from the helper library: {why}\n"
        "capture_inspect only knows how to read a capbridge_lib frame (line 1 "
        "'#status ...', line 2 '#fields ...', line 3 '#notes <n>'), and this "
        "reply is not one, so NOTHING here has been rendered as a table -- an "
        "unrecognised reply displayed as rows is how the library silently "
        "returning its banner string went unnoticed for a day.\n"
        "Most likely causes: capbridge_lib.tcl on disk does not match this "
        "server (check ::ccbx::version), something else in the Capture session "
        "wrote to the same reply, or the script was cut short.\n"
        f"raw reply, first 200 chars: {raw[:200]!r}")


def parse_records(raw: str) -> tuple[list[str], list[str], list[str], list[list[str]]]:
    """(status flags, fields, notes, records) or raise ContractError.

    Parsing is POSITIONAL, not pattern-matched: line 1 is the status line
    because it is line 1.  Scanning for a line that starts with '#status ' let
    any field value containing a newline forge one.
    """
    lines = raw.split("\n")
    if not lines or not lines[0].startswith("#status "):
        raise contract_error("no '#status ' line where line 1 must be", raw)
    flags = [f for f in lines[0][8:].strip().split(",") if f]
    if len(lines) < 2 or not lines[1].startswith("#fields "):
        raise contract_error("no '#fields ' line where line 2 must be", raw)
    fields = lines[1][8:].split()

    # Required, not optional.  A frame without it came from a capbridge_lib.tcl
    # older than this server -- which is the version skew that matters most,
    # because that library does not escape its field values and this reader
    # would unescape data that was never escaped.  Better a loud error than a
    # table with every backslash silently eaten.
    if len(lines) < 3 or not lines[2].startswith("#notes "):
        raise contract_error(
            "no '#notes <n>' line where line 3 must be -- the capbridge_lib.tcl "
            "that answered is OLDER than this server, and its values are not "
            "escaped", raw)
    try:
        count = int(lines[2][7:].strip())
    except ValueError:
        raise contract_error("'#notes' line does not carry a count",
                             raw) from None
    if count < 0 or 3 + count > len(lines):
        raise contract_error(
            f"'#notes {count}' claims more note lines than the reply has", raw)
    notes = [unescape_field(ln) for ln in lines[3:3 + count]]
    at = 3 + count
    # Deliberately unfiltered.  A `if ln.strip()` guard here dropped any record
    # whose fields were all empty, because Python counts \x1f as whitespace, so
    # the line collapsed to "" -- a row deleted from an answer still stamped
    # `#status ok`.  Reachable on what=designs and what=libs, where one untitled
    # object is enough.  Nothing needs filtering: ::ccbx::finish appends the
    # record block only when there is at least one record, so lines[at:] is
    # already empty when there are none.
    recs = [[unescape_field(f) for f in ln.split("\x1f")] for ln in lines[at:]]
    return flags, fields, notes, recs


def render_records(raw: str, limit: int) -> str:
    """Parse the helper library's framing into an aligned table."""
    flags, fields, notes, recs = parse_records(raw)

    status = ",".join(flags) if flags else "(none)"
    head = f"status: {status}   rows: {len(recs)}"
    if "truncated" in flags:
        head += ("\nWARNING: hit the iteration cap -- this answer is INCOMPLETE. "
                 "Raise max_iter, or narrow the query.")
    if "degraded" in flags:
        head += ("\nWARNING: this answer is DEGRADED. Calls into Capture failed "
                 "and were caught, so rows or cells below are MISSING -- what "
                 "is shown is not a complete answer to the question asked:")
    unknown = [f for f in flags if f not in ("ok", "truncated", "degraded")]
    if unknown:
        head += (f"\nWARNING: unrecognised status flag(s) {unknown} -- this "
                 "server and capbridge_lib.tcl may be out of step.")
    for nt in notes:
        head += "\n  - " + show_field(nt)
    if not recs:
        return head + "\n(no rows)"

    shown = [[show_field(v) for v in r] for r in recs[:limit]]
    widths = [len(f) for f in fields]
    for r in shown:
        for i, v in enumerate(r):
            if i < len(widths):
                widths[i] = max(widths[i], len(v))
            else:
                widths.append(len(v))
    def row(vals):
        return "  ".join(str(v).ljust(widths[i]) if i < len(widths) else str(v)
                         for i, v in enumerate(vals))
    body = [row(fields), "  ".join("-" * w for w in widths)]
    body += [row(r) for r in shown]
    if len(recs) > limit:
        # Not "raise max_rows" unconditionally: the server clamps it at
        # MAX_ROWS, so past that the honest advice is to narrow the query.
        more = ("narrow the query" if limit >= MAX_ROWS
                else f"raise max_rows, currently {limit}")
        body.append(f"... and {len(recs)-limit} more rows ({more})")
    return head + "\n" + "\n".join(body)


def tcl_str(s: str) -> str:
    """Encode a Python string as a Tcl DOUBLE-QUOTED literal.

    Every filter pattern this server forwards is caller-supplied text that ends
    up inside a script evaluated at `uplevel #0` in the user's live Capture
    session.  Interpolating it raw is a command-injection hole with an
    unusually bad blast radius -- `[exit]` inside a value would end Capture.exe
    and the user's unsaved work, which is the one outcome capture_eval's own
    guard exists to prevent.

    Only four characters are substitution triggers inside Tcl double quotes:
    backslash, the closing quote, `$` and `[`.  Escaping them (plus `]` for
    symmetry, and the two line terminators so a value cannot end the command)
    is sufficient and, importantly, LOSSLESS FOR GLOBS: the backslash is eaten
    by the Tcl PARSER, so `[a-z]` reaches `string match` as `[a-z]` and keeps
    its character-class meaning, and a user's own `\\*` still reaches it as an
    escaped literal star.  Brace characters have no special meaning inside a
    quoted word, so a pattern containing an unbalanced `{` is safe here in a
    way it would not be if this used braces instead.
    """
    out = []
    for ch in s:
        if ch in '\\"$[]':
            out.append("\\" + ch)
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def lib_call(call: str, cap_iter: int, timeout: float, setup: str = "") -> str:
    """Push capbridge_lib.tcl once per session, then run one ::ccbx:: view.

    `setup` is extra Tcl run AFTER ::ccbx::MAX is set and BEFORE the view is
    called -- the filter globals for capture_netparts arrive that way, for the
    same reason max_iter does: the record protocol has no argument channel, and
    adding one would change the framing contract that mcp_server.py and
    capbridge_lib.tcl implement as a single pair.  It MUST be built with
    tcl_str() for anything caller-supplied.
    """
    try:
        lib = read_lib_tcl()
    except OSError as exc:
        raise ToolError(f"helper library unreadable: {exc}\n"
                        f"expected at {LIB_TCL}") from None

    client = cap_client(timeout)
    body = f"set ::ccbx::MAX {cap_iter}\n"
    if setup:
        body += setup + "\n"
    body += f"return [{call}]"

    # Push the library ONCE per Capture session, not once per request.
    #
    # Measured against live Capture 17.2 on 2026-08-01, 20 calls per
    # round, 4 rounds each:
    #     plain `return 1` through the bridge ......... +0.000 MB/call
    #     push the library, call ::ccbx::version only .. +0.26..0.31 MB/call
    #     capture_inspect what=summary ................ +0.18 MB/call
    #     capture_inspect what=schematics ............. +0.18 MB/call
    # The cost tracks the PUSH, not the Dbo* work: a request that pushes the
    # library and then touches no Capture API at all leaks as much as a full
    # inspect. Re-sourcing ~50 KB that redefines ~40 procs churns Tcl bytecode
    # and literals that are never fully reclaimed, and it is unbounded in a
    # long session -- 1,000 inspect calls was ~200 MB.
    #
    # The guard is a hash of the library TEXT rather than ::ccbx::version, so
    # editing capbridge_lib.tcl invalidates the cache even when its version
    # string does not change. Cold path costs one extra round trip (~15 ms).
    # After this change capture_inspect measured +0.000 MB/call over 4 rounds.
    #
    # EXONERATED, so that nobody re-suspects them: the typed destructor names
    # in capbridge_lib.tcl were the prime suspect for this leak and are NOT the
    # cause. The live pre-flight reported cleanup_commands_missing = none and
    # the leak tracked the push even when no Dbo* call was made at all.
    # CAVEAT ADDED WITH what=ports: that pre-flight ran before the three page
    # net-symbol destructors were added, so it did not cover them. The
    # exoneration is about the LEAK, which is settled; whether every name in
    # the current list exists is a live question again.
    sig = hashlib.sha256(lib.encode("utf-8")).hexdigest()[:16]
    probe = (f'if {{![info exists ::ccbx::PUSHED_SIG] '
             f'|| $::ccbx::PUSHED_SIG ne "{sig}"}} {{ return "#NEEDLIB" }}\n'
             + body)
    raw = client.tcl(probe, timeout=timeout)
    if raw == "#NEEDLIB":
        client.tcl(f'{lib}\nset ::ccbx::PUSHED_SIG "{sig}"\nreturn pushed',
                   timeout=timeout)
        raw = client.tcl(body, timeout=timeout)
    return raw


def tool_inspect(args: dict) -> str:
    what = (sarg(args, "what") or "summary").lower()
    if what not in INSPECT_CALLS:
        raise ToolError(f"unknown what={what!r}. Valid: "
                        + ", ".join(sorted(INSPECT_CALLS)))
    limit = int(narg(args, "max_rows", 100, 1, MAX_ROWS))
    cap_iter = int(narg(args, "max_iter", 5000, 1, MAX_ITER))
    timeout = narg(args, "timeout", 60.0, MIN_TIMEOUT, MAX_TIMEOUT)
    return render_records(
        lib_call(INSPECT_CALLS[what], cap_iter, timeout), limit)


# ---------------------------------------------------------------------------
# capture_netparts - filtered net <-> part connectivity, and the count.
# ---------------------------------------------------------------------------
# Longest pattern accepted. A glob is a question, not a payload; anything this
# long is a client bug and would only be forwarded into Capture's UI thread.
MAX_PATTERN = 200

NETPARTS_FILTERS = (
    ("net", "Q_NET"),
    ("footprint", "Q_FP"),
    ("value", "Q_VAL"),
    ("refdes", "Q_REF"),
    ("page", "Q_PAGE"),
)


def tool_netparts(args: dict) -> str:
    mode = (sarg(args, "mode") or "tally").lower()
    if mode not in ("tally", "parts"):
        raise ToolError(f"unknown mode={mode!r}. Valid: tally, parts")
    limit = int(narg(args, "max_rows", 100, 1, MAX_ROWS))
    # Default is the CAP, not 5000. This view exists to sweep a whole design --
    # measured live 2026-08-03, one large real design (about a hundred pages, a
    # few thousand part instances) spent more advances than the inspect default
    # of 5,000 answering a footprint-filtered question, so that default would
    # have truncated the very query this tool is for, and a truncated COUNT
    # reads as a smaller true count.
    cap_iter = int(narg(args, "max_iter", MAX_ITER, 1, MAX_ITER))
    timeout = narg(args, "timeout", 120.0, MIN_TIMEOUT, MAX_TIMEOUT)

    setup = []
    for key, glob in NETPARTS_FILTERS:
        pat = sarg(args, key) or "*"
        if len(pat) > MAX_PATTERN:
            raise ToolError(f"argument {key!r} is {len(pat)} characters; the "
                            f"limit is {MAX_PATTERN}. Filters are globs, not "
                            f"lists -- match a prefix and narrow with another "
                            f"filter instead.")
        setup.append(f"set ::ccbx::{glob} {tcl_str(pat)}")
    setup.append(f"set ::ccbx::Q_MODE {tcl_str(mode)}")

    return render_records(
        lib_call("::ccbx::netparts", cap_iter, timeout, "\n".join(setup)),
        limit)


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# The advertised tool list is BUILT FROM modules/tools/*.md, which are the
# runtime source of truth: each module's `## Description` is the tool's
# description and its `## Schema` block IS the inputSchema.  Editing a module
# changes what this server advertises on next start -- no Python edit needed.
#
# A BROKEN MODULE STOPS THE SERVER, DELIBERATELY.  The alternatives are worse:
# skipping the broken one silently drops a tool the client was told about last
# session, and substituting {} for an unparseable schema advertises a tool that
# accepts every argument and rejects nothing.  Both are this project's signature
# failure -- a wrong answer wearing a success stamp.  A server that refuses to
# start names the file and the reason, once, where it cannot be missed.
#
# HANDLERS below is the other half of the contract and stays in Python, because
# a handler is code.  load_tools() checks the two agree, so a module without a
# handler (or a handler with no module) is a startup error rather than a tool
# that 404s at call time.
def load_tools() -> list:
    import modules_io
    tools_dir = os.path.join(HERE, "modules", "tools")
    if not os.path.isdir(tools_dir):
        raise RuntimeError(
            f"capbridge: modules/tools is missing at {tools_dir}. "
            f"The tool list is built from those .md files; without them this "
            f"server has nothing to advertise. Restore the modules/ directory "
            f"from version control (git); modules_build.py cannot recreate it, "
            f"because it reads the tools from the same files.")
    out = []
    for mod in modules_io.load_dir(tools_dir, kind="tool"):
        name = mod["meta"].get("id", "")
        desc = mod["sections"].get("description", "")
        if not name.startswith("capture_"):
            raise RuntimeError(f"capbridge: {mod['path']}: tool id {name!r} "
                               f"must start with 'capture_'")
        if len(desc) < 80:
            raise RuntimeError(f"capbridge: {mod['path']}: '## Description' is "
                               f"{len(desc)} chars; a tool the model cannot "
                               f"tell apart from another is not usable")
        out.append({"name": name, "description": desc,
                    "inputSchema": modules_io.schema_of(mod)})
    return out


TOOLS = load_tools()

HANDLERS = {
    "capture_eval": tool_eval,
    "capture_command": tool_command,
    "capture_status": tool_status,
    "capture_api": tool_api,
    "capture_doc": tool_doc,
    "capture_guide": tool_guide,
    "capture_cookbook": tool_cookbook,
    "capture_inspect": tool_inspect,
    "capture_netparts": tool_netparts,
    "capture_launch": tool_launch,
    "capture_dialog": tool_dialog,
}

# The two halves of the contract must agree, and this is checked at STARTUP
# rather than at call time.  A module with no handler is a tool the client is
# told about and that then fails when used; a handler with no module is dead
# code the client can never reach.  Both are silent until someone hits them --
# so they are made loud here instead, naming what is missing on which side.
_adv = {t["name"] for t in TOOLS}
if _adv != set(HANDLERS):
    raise RuntimeError(
        "capbridge: modules/tools and HANDLERS disagree.\n"
        f"  advertised with no handler: {sorted(_adv - set(HANDLERS)) or 'none'}\n"
        f"  handler with no module:     {sorted(set(HANDLERS) - _adv) or 'none'}\n"
        "Add the missing modules/tools/<name>.md, or the missing handler.")


def dispatch(req: dict):
    method = req.get("method")
    rid = req.get("id")
    # `params` is whatever the client sent.  JSON-RPC allows it to be an ARRAY
    # (positional), and the old `req.get("params") or {}` handed that straight
    # to .get() -- an AttributeError that took the process with it.
    raw_params = req.get("params")
    params = raw_params if isinstance(raw_params, dict) else {}

    if method == "initialize":
        return ok(rid, {
            "protocolVersion": params.get("protocolVersion") or DEFAULT_PROTOCOL,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
        })
    if method == "tools/list":
        return ok(rid, {"tools": TOOLS})
    if method == "ping":
        return ok(rid, {})
    if method == "tools/call":
        if raw_params is not None and not isinstance(raw_params, dict):
            return ok(rid, content(
                "'params' must be a JSON object for tools/call; positional "
                f"(array) params are not supported. Got {type(raw_params).__name__}.",
                error=True))
        name = params.get("name")
        handler = HANDLERS.get(name) if isinstance(name, str) else None
        if handler is None:
            return ok(rid, content(
                f"unknown tool: {name!r}. Available: "
                + ", ".join(sorted(HANDLERS)), error=True))
        cargs = params.get("arguments")
        if cargs is None:
            cargs = {}
        if not isinstance(cargs, dict):
            return ok(rid, content(
                f"'arguments' must be a JSON object, got "
                f"{type(cargs).__name__}: {cargs!r}", error=True))
        try:
            text = handler(cargs)
            # Handlers return str.  If one ever does not, coerce rather than
            # emit a content block the client cannot render.
            return ok(rid, content(text if isinstance(text, str) else str(text)))
        except ToolError as exc:
            # Already written for the model -- refusals and argument complaints.
            return ok(rid, content(str(exc), error=True))
        except CaptureError as exc:
            # A Tcl-level error is information, not a transport failure.
            return ok(rid, content(f"Tcl error inside Capture:\n{exc}", error=True))
        except BridgeError as exc:
            return ok(rid, content(f"bridge error: {exc}", error=True))
        except Exception as exc:  # noqa: BLE001
            # Deliberately total.  This used to be a four-name tuple, and the
            # AttributeError from .strip() on an int -- which every tool could
            # raise from a routine client mistake -- escaped it, escaped main(),
            # exited the process and closed stdout, so Claude Code lost the
            # server until a restart.  A tool bug must cost one CALL, never the
            # server.  The location is included because the next person to see
            # this message is debugging it.
            tb = traceback.extract_tb(exc.__traceback__)
            where = (f" at {os.path.basename(tb[-1].filename)}:{tb[-1].lineno}"
                     if tb else "")
            return ok(rid, content(
                f"internal error in {name}{where}: {type(exc).__name__}: {exc}",
                error=True))

    if rid is not None:
        return rpc_error(rid, -32601, f"method not found: {method}")
    return None


def serve(req):
    """dispatch() with a guaranteed answer -- never raises, never exits."""
    try:
        return dispatch(req)
    except Exception as exc:  # noqa: BLE001 - backstop for the backstop
        rid = req.get("id") if isinstance(req, dict) else None
        if rid is None:
            return None
        return rpc_error(rid, -32603,
                         f"internal error: {type(exc).__name__}: {exc}")


def handle(obj):
    """One parsed JSON value -> one response, a batch array, or None.

    A top-level array is a JSON-RPC 2.0 batch and a top-level scalar is simply
    invalid; both used to reach req.get() and kill the process.
    """
    if isinstance(obj, dict):
        return serve(obj)
    if isinstance(obj, list):
        if not obj:
            return rpc_error(None, -32600, "invalid request: empty batch")
        out = []
        for item in obj:
            if isinstance(item, dict):
                r = serve(item)
                if r is not None:
                    out.append(r)
            else:
                out.append(rpc_error(
                    None, -32600,
                    f"invalid request in batch: {type(item).__name__}"))
        return out or None
    return rpc_error(None, -32600,
                     f"invalid request: top-level {type(obj).__name__}, "
                     "expected an object or a batch array")


# ---------------------------------------------------------------------------
# stdio loop
#
# Tool calls run on ONE worker thread; everything else is answered inline on
# the reader thread.  Reason: a tool call can occupy the bridge for its whole
# timeout, and a strictly serial loop cannot answer the client's own ping or
# tools/list during that window -- exactly when the client is most likely to be
# probing, because Capture is wedged.  Responses may therefore come back out of
# order, which JSON-RPC allows (ids correlate).
#
# ONE worker, not a pool: Capture executes on a single main thread and its
# request handler re-enters rather than queueing, so overlapping bridge calls
# corrupt each other's state.  Serialising them here is a feature.
# ---------------------------------------------------------------------------
_out_lock = threading.Lock()
_work: "queue.Queue" = queue.Queue()


def emit(resp) -> None:
    if resp is None:
        return
    try:
        # default=str so an unexpected object in a response can never take the
        # loop down; ensure_ascii keeps the wire pure ASCII whatever the
        # console codepage is.
        line = json.dumps(resp, default=str)
    except (TypeError, ValueError) as exc:
        line = json.dumps(rpc_error(None, -32603, f"unserialisable response: {exc}"))
    with _out_lock:
        try:
            sys.stdout.write(line + "\n")
            sys.stdout.flush()
        except (BrokenPipeError, OSError):
            pass  # client is gone; the reader loop will see EOF


def worker() -> None:
    while True:
        req = _work.get()
        if req is None:
            return
        emit(handle(req))


def has_tool_call(obj) -> bool:
    if isinstance(obj, dict):
        return obj.get("method") == "tools/call"
    if isinstance(obj, list):
        return any(isinstance(x, dict) and x.get("method") == "tools/call"
                   for x in obj)
    return False


def main() -> int:
    for stream in (sys.stdin, sys.stdout):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001 - older/odd streams simply keep theirs
            pass

    thread = threading.Thread(target=worker, name="capture-tools", daemon=True)
    thread.start()

    while True:
        try:
            line = sys.stdin.readline()
        except (KeyboardInterrupt, OSError, ValueError):
            break
        if not line:            # EOF: the client closed the pipe
            break
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except (ValueError, RecursionError):
            continue            # not JSON at all -> nothing to answer
        try:
            if has_tool_call(obj):
                _work.put(obj)
            else:
                emit(handle(obj))
        except Exception:       # noqa: BLE001 - the loop outlives everything
            continue

    # Drain: a client that closes stdin still wants the answer to the call it
    # just made (and the test harness feeds stdin from a string, so without
    # this every tool response would be lost).  Bounded by MAX_TIMEOUT, which
    # is why tool timeouts are clamped.
    _work.put(None)
    thread.join(timeout=MAX_TIMEOUT + 30)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
