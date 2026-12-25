#!/usr/bin/env python3
"""mcp_test.py - drive mcp_server.py over real stdio JSON-RPC.

Runs the server as a subprocess exactly the way Claude Code does, so this
exercises the actual transport rather than calling handlers in-process.

Capture being UNAVAILABLE is ENFORCED, not assumed: child_env() aims every
spawned server at OFFLINE_PORT, a port this process holds bound and never
listen()s on, so the suite behaves identically whether or not a real Capture
is open.  Every tool must still return something useful and must never raise
out of dispatch(), because a dead MCP server looks to the user like a broken
product.

WHAT WAS MISSING FROM *THIS FILE* (2026-07-31), AND WHAT CHANGED
  The old suite claimed "garbage-input survival" while only ever feeding
  INVALID JSON LINES -- which main() has always skipped harmlessly.  It never
  sent a type-wrong tool ARGUMENT, which is what an LLM client actually emits
  by accident, and which killed the whole server process: .strip() on an int
  raised AttributeError, dispatch() did not catch it, main() wrapped nothing,
  the process exited 1 and Claude Code lost the server until a restart.
  TEST 2 and TEST 3 below are that gap: every tool, every wrong type, plus the
  top-level shapes (batch array, bare scalar, positional params) that crashed
  req.get() -- and every one of them ends by proving the server still answers.

  TEST 12 needs a socket that ACCEPTS and never replies.  That is not a mock
  for its own sake: it is the exact observable behaviour of a wedged Capture
  (measured at 15 ms to connect, no reply ever), and it is the only way to hold
  a tool call in flight offline.

  TEST 15-18 cover four defects measured on 2026-07-31 against the files as
  they were then: `eval exit` passed capture_command's guard end to end and
  terminated a Capture process; a field value containing a
  newline rewrote the #status header; the string "capbridge_lib loaded"
  rendered as a successful one-row table; and a 1-2 s tool timeout on a port
  where nothing listens was reported as a WEDGED Capture. Each of those tests
  FAILS against the pre-fix snapshot -- run with CAPBRIDGE_MCP_SERVER pointed
  at a copy to see it.

WHICH SERVER, AND WHICH INDEX.  api_index.json does not ship: it is built
locally from the user's own Capture install (see README).  So every server
this file spawns is a TEMPORARY COPY of mcp_server.py and the files it imports
or reads, with mock/fixtures/api_index_fixture.json placed beside it as
api_index.json.  The fixture holds names in the index format, with argument
lists on a few of them, both following the public Capture Tcl API, and no
descriptions.  The checks that derive names from an index (TEST 13-15) read
the same fixture.  The repository tree is never written to, and the server
code itself is unchanged -- it simply finds an index in its own folder.  TEST 22
runs a second copy with NO index and asserts that capture_command then refuses
everything.  capture_doc and capture_guide read the app note, which is local
material too: when the source tree has none, their checks are SKIPPED with the
reason printed.

NOT PROVED HERE: anything about the real Dbo* API or a live Capture session.
Bridge calls in this file either fail at the transport or are answered by a
LOCAL FAKE that speaks capbridge.tcl's reply framing (fake_bridge below). A
fake reply proves the parsing contract, never Capture's behaviour.

    python mock/mcp_test.py
    CAPBRIDGE_MCP_SERVER=<snapshot>/mcp_server.py python mock/mcp_test.py
"""

from __future__ import annotations

import ast
import atexit
import json
import glob
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
# CAPBRIDGE_MCP_SERVER overrides which server file is driven, mirroring
# CAPBRIDGE_LIB in lib_test.tcl and for the same reason: a test that has never
# been shown to FAIL against the pre-fix file has not been shown to test
# anything.  Point it at a snapshot copy to prove a case discriminates.
SOURCE_SERVER = os.path.abspath(os.environ.get("CAPBRIDGE_MCP_SERVER")
                                or os.path.join(ROOT, "mcp_server.py"))
SOURCE_DIR = os.path.dirname(SOURCE_SERVER)
# The self-written index every server copy reads (see the module docstring).
FIXTURE = os.path.join(HERE, "fixtures", "api_index_fixture.json")
APPNOTE_REL = os.path.join("docs", "OrCAD_Capture_TclTk_Script.md")
# What mcp_server.py imports or reads from its own folder at runtime.  Each is
# taken from beside the server under test when it is there (a snapshot may
# carry its own), and from this repository otherwise.
RUNTIME_FILES = ["cookbook.py", "capture_host.py", "capbridge.py",
                 "modules_io.py", "capbridge_lib.tcl"]
_COPIES: list = []


def _first_existing(rel: str) -> str | None:
    for base in (SOURCE_DIR, ROOT):
        p = os.path.join(base, rel)
        if os.path.exists(p):
            return p
    return None


def server_copy(index: str | None) -> str:
    """A temporary copy of the server under test; returns its mcp_server.py.

    `index` is copied in as api_index.json, or None for a copy with no index.
    The app note is copied only if the source tree has one (local material).
    """
    d = tempfile.mkdtemp(prefix="capbridge_mcp_test_")
    _COPIES.append(d)
    shutil.copyfile(SOURCE_SERVER, os.path.join(d, "mcp_server.py"))
    for rel in RUNTIME_FILES + [APPNOTE_REL]:
        src = _first_existing(rel)
        if src:
            os.makedirs(os.path.dirname(os.path.join(d, rel)), exist_ok=True)
            shutil.copyfile(src, os.path.join(d, rel))
    shutil.copytree(_first_existing("modules"), os.path.join(d, "modules"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    if index:
        shutil.copyfile(index, os.path.join(d, "api_index.json"))
    return os.path.join(d, "mcp_server.py")


atexit.register(lambda: [shutil.rmtree(d, ignore_errors=True) for d in _COPIES])

SERVER = server_copy(FIXTURE)
SERVER_DIR = os.path.dirname(SERVER)
APPNOTE_PRESENT = os.path.exists(os.path.join(SERVER_DIR, APPNOTE_REL))
APPNOTE_SKIP = ("the app note is local material and is not set up "
                f"({APPNOTE_REL} is absent); see README")
PY = sys.executable

PASS = FAIL = 0


def check(what: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {what}")
    else:
        FAIL += 1
        print(f"  [FAIL] {what}" + (f"\n         {detail}" if detail else ""))


# "Capture is UNAVAILABLE" used to be an assumption about the machine, and on
# 2026-08-06 the machine broke it: with a Capture session open, every server
# this file spawned without a CAPBRIDGE_PORT of its own inherited the DEFAULT
# port -- the one the live bridge listens on.  TEST 9's `capture_eval return 1`
# was EVALUATED BY THE USER'S REAL SESSION, TEST 10's ZoomAll precheck asked
# the real Capture whether a schematic view was up, and five expectations
# written for a dead bridge failed against live answers.  An offline suite
# that can reach a real Capture is not offline; it is a remote control with
# assertions attached.
#
# So the default for every child is a port this process HOLDS BOUND and never
# listen()s on: connects are refused (measured 2.04 s on Windows, the
# same SYN-retry floor TEST 18 documents), and holding the socket -- rather
# than TEST 18's bind-then-close -- means the number cannot be handed to
# another process mid-run.  An ambient CAPBRIDGE_PORT in the caller's shell is
# overridden for the same reason the default port was wrong.  Tests that WANT
# a reachable listener still say so per child (wedged_listener, fake_bridge,
# TEST 18's own dead port): **extra outranks the default.
OFFLINE_SOCK = socket.socket()
OFFLINE_SOCK.bind(("127.0.0.1", 0))            # bound, never listen()ed
OFFLINE_PORT = OFFLINE_SOCK.getsockname()[1]


def child_env(**extra) -> dict:
    return {**os.environ, "PYTHONIOENCODING": "utf-8",
            "CAPBRIDGE_PORT": str(OFFLINE_PORT), **extra}


def run_raw(payload: str, timeout: int = 180) -> tuple[list, int, str]:
    """Feed a raw stdin string, return (parsed messages, rc, stderr)."""
    proc = subprocess.run(
        [PY, SERVER], input=payload, capture_output=True, text=True,
        timeout=timeout, encoding="utf-8", env=child_env())
    out = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except ValueError:
                out.append({"_unparsable": line})
    return out, proc.returncode, proc.stderr


def run(requests: list[dict], timeout: int = 180) -> list:
    return run_raw("".join(json.dumps(r) + "\n" for r in requests), timeout)[0]


def by_id(msgs: list) -> dict:
    """Index responses by id.  Responses may arrive out of order now: tool
    calls run on a worker thread so that protocol traffic stays answerable."""
    out = {}
    for m in msgs:
        if isinstance(m, dict) and "id" in m:
            out[m["id"]] = m
    return out


def call(name: str, args: dict, rid: int = 1) -> dict:
    r = run([{"jsonrpc": "2.0", "id": rid, "method": "tools/call",
              "params": {"name": name, "arguments": args}}])
    return r[0] if r else {}


def text_of(resp: dict) -> str:
    try:
        return resp["result"]["content"][0]["text"]
    except (KeyError, IndexError, TypeError):
        return ""


def is_error(resp: dict) -> bool:
    try:
        return resp["result"]["isError"] is True
    except (KeyError, TypeError):
        return False


class Server:
    """A long-lived server subprocess, for tests that need interleaving."""

    def __init__(self, _server: str | None = None, **env_extra):
        self.proc = subprocess.Popen(
            [PY, _server or SERVER], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", bufsize=1, env=child_env(**env_extra))
        self.q: queue.Queue = queue.Queue()
        self.stash: list = []
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            line = line.strip()
            if line:
                try:
                    self.q.put(json.loads(line))
                except ValueError:
                    self.q.put({"_unparsable": line})

    def send(self, obj) -> None:
        self.proc.stdin.write(json.dumps(obj) + "\n")
        self.proc.stdin.flush()

    def get(self, rid, timeout: float = 30.0):
        for m in list(self.stash):
            if isinstance(m, dict) and m.get("id") == rid:
                self.stash.remove(m)
                return m
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                m = self.q.get(timeout=0.05)
            except queue.Empty:
                continue
            if isinstance(m, dict) and m.get("id") == rid:
                return m
            self.stash.append(m)
        return None

    def close(self, timeout: float = 60.0) -> int:
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            return self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            return -1


def wedged_listener() -> tuple[socket.socket, int, list]:
    """A socket that accepts, records the request and never answers.

    That is a wedged Capture exactly: measured at ~15 ms to connect and no
    reply ever.  Recording the frame also makes the wire payload observable
    without a live Capture.
    """
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)
    held: list = []
    got: list = []

    def drain(conn):
        buf = b""
        try:
            while not buf.endswith(b"\n"):
                chunk = conn.recv(65536)
                if not chunk:
                    break
                buf += chunk
        except OSError:
            pass
        got.append(buf)                    # never write a byte back

    def loop():
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            held.append(conn)              # keep it open
            threading.Thread(target=drain, args=(conn,), daemon=True).start()

    threading.Thread(target=loop, daemon=True).start()
    return srv, srv.getsockname()[1], got


def fake_bridge(reply_for) -> tuple[socket.socket, int, list]:
    """A listener that answers the way capbridge.tcl does: `<code> <token>\\n`.

    Not a convenience: it is the only way to exercise the REPLY path offline.
    Everything downstream of a successful round trip -- the framing contract,
    the escaping, the record parser -- is unreachable through a bridge that is
    merely down, which is why those defects survived two rounds of testing.
    `reply_for(script) -> str` sees the decoded script, so a test can also
    assert on what the server actually sent.
    """
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(16)
    seen: list = []

    def serve(conn):
        try:
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = conn.recv(65536)
                if not chunk:
                    return
                buf += chunk
            _verb, _, tok = buf.decode("ascii", "replace").rstrip("\n").partition(" ")
            script = urllib.parse.unquote(tok)
            seen.append(script)
            body = urllib.parse.quote(reply_for(script), safe="")
            conn.sendall(("0 " + body + "\n").encode("ascii"))
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def loop():
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            threading.Thread(target=serve, args=(conn,), daemon=True).start()

    threading.Thread(target=loop, daemon=True).start()
    return srv, srv.getsockname()[1], seen


def frame(status: str, fields: str, recs: list, notes: list | None = None) -> str:
    """Build a reply the way capbridge_lib.tcl's ::ccbx::finish builds one,
    escaping included -- the test's own copy of the emitting half."""
    def esc(v):
        return (v.replace("\\", "\\\\").replace("\n", "\\n")
                 .replace("\r", "\\r").replace("\x1f", "\\u"))
    notes = notes or []
    out = [f"#status {status}", f"#fields {fields}", f"#notes {len(notes)}"]
    out += [esc(n) for n in notes]
    out += ["\x1f".join(esc(v) for v in r) for r in recs]
    return "\n".join(out)


ALL_TOOLS = ["capture_eval", "capture_command", "capture_status", "capture_api",
             "capture_doc", "capture_guide", "capture_cookbook",
             "capture_inspect", "capture_netparts"]

# The string argument each tool reads.  capture_status takes none.
STR_ARG = {"capture_eval": "code", "capture_command": "command",
           "capture_api": "pattern", "capture_doc": "name",
           "capture_guide": "name", "capture_cookbook": "topic",
           "capture_inspect": "what", "capture_netparts": "net"}
GOOD_ARG = {"capture_eval": "return 1", "capture_command": "ZoomAll",
            "capture_api": "PlaceWire", "capture_doc": "PlaceWire",
            "capture_guide": "Appendix A", "capture_cookbook": "basics",
            "capture_inspect": "summary", "capture_status": None,
            "capture_netparts": "*"}


print("TEST 1: protocol basics")
resp = run([
    {"jsonrpc": "2.0", "id": 1, "method": "initialize",
     "params": {"protocolVersion": "2025-06-18"}},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    {"jsonrpc": "2.0", "id": 3, "method": "ping"},
    {"jsonrpc": "2.0", "id": 4, "method": "no/such/method"},
    {"jsonrpc": "2.0", "method": "notifications/initialized"},   # no id -> silent
])
r = by_id(resp)
check("4 responses (notification produced none)", len(resp) == 4, str(len(resp)))
check("initialize echoes client protocolVersion",
      r[1]["result"]["protocolVersion"] == "2025-06-18")
check("serverInfo name is 'capture'",
      r[1]["result"]["serverInfo"]["name"] == "capture")
tools = r[2]["result"]["tools"]
# Counted from modules/tools rather than pinned to a number. A magic count
# fails on every legitimate addition, which trains people to bump it without
# looking -- and a guard nobody reads is not a guard. Comparing against the
# directory asserts the thing that actually matters: every module the server
# ships is advertised, and nothing is advertised that has no module.
_tool_mods = glob.glob(os.path.join(SERVER_DIR, "modules", "tools", "*.md"))
check(f"every modules/tools/*.md is advertised ({len(_tool_mods)})",
      len(tools) == len(_tool_mods), f"advertised {len(tools)}")
check("the original nine are all still there",
      {"capture_eval", "capture_command", "capture_status", "capture_api",
       "capture_doc", "capture_guide", "capture_cookbook", "capture_inspect",
       "capture_netparts"} <= {t["name"] for t in tools},
      str(sorted(t["name"] for t in tools)))
names = {t["name"] for t in tools}
check("all tools use the capture_ prefix",
      all(n.startswith("capture_") for n in names), str(names))
check("every tool has a non-trivial description",
      all(len(t["description"]) > 80 for t in tools))
check("every tool has an object inputSchema",
      all(t["inputSchema"]["type"] == "object" for t in tools))
check("ping returns empty result", r[3]["result"] == {})
check("unknown method -> JSON-RPC -32601",
      r[4].get("error", {}).get("code") == -32601)

print("\nTEST 2: hostile TOP-LEVEL shapes must not kill the server")
# Every line here used to be one of two things: skipped (bad JSON), or fatal
# (anything that is not a JSON object reached req.get()).  A top-level array is
# a JSON-RPC 2.0 batch and is part of the spec, not an attack.
lines = [
    "not json at all",
    "",
    "[]",                                                    # empty batch
    "[1, 2]",                                                # batch of scalars
    '[{"jsonrpc":"2.0","id":11,"method":"ping"},'
    '{"jsonrpc":"2.0","id":12,"method":"tools/list"}]',      # real batch
    '[{"jsonrpc":"2.0","id":13,"method":"ping"},'
    '{"jsonrpc":"2.0","id":14,"method":"tools/call",'
    '"params":{"name":"capture_cookbook","arguments":{}}}]',  # batch w/ tool call
    "42", '"hello"', "null", "true", "3.14",                  # bare scalars
    "[" * 3000 + "]" * 3000,                                  # recursion bomb
    '{"jsonrpc":"2.0","id":15,"method":"tools/call","params":["capture_status"]}',
    '{"jsonrpc":"2.0","id":16,"method":"tools/call",'
    '"params":{"name":"capture_doc","arguments":"PlaceWire"}}',
    '{"jsonrpc":"2.0","id":17,"method":"tools/call","params":{"name":123}}',
    '{"jsonrpc":"2.0","id":18,"method":"tools/call"}',
    '{"jsonrpc":"2.0","id":19,"method":"initialize","params":[1,2,3]}',
    '{"jsonrpc":"2.0","id":20,"method":"ping"}',              # still alive?
]
msgs, rc, err = run_raw("\n".join(lines) + "\n")
r = by_id(msgs)
check("server survived every top-level shape (rc=0)", rc == 0, f"rc={rc} {err[:300]}")
check("still answering after all of it", 20 in r and "result" in r[20],
      json.dumps(msgs)[:400])
batch = [m for m in msgs if isinstance(m, list)]
check("batch array answered as an array", len(batch) >= 2,
      f"{len(batch)} array replies")
check("batch of 2 protocol calls -> 2 responses",
      any(len(b) == 2 and by_id(b).get(11) and by_id(b).get(12) for b in batch),
      json.dumps(batch)[:300])
check("batch containing a tools/call stays one array",
      any(len(b) == 2 and by_id(b).get(14) for b in batch), json.dumps(batch)[:300])
check("empty batch -> -32600",
      any(isinstance(m, dict) and m.get("error", {}).get("code") == -32600
          and "empty batch" in m["error"]["message"] for m in msgs))
check("bare scalar -> -32600 invalid request",
      len([m for m in msgs if isinstance(m, dict)
           and m.get("error", {}).get("code") == -32600
           and "top-level" in m["error"]["message"]]) == 5,
      str([m for m in msgs if isinstance(m, dict) and "error" in m])[:400])
check("positional params on tools/call -> isError, not a crash",
      is_error(r.get(15, {})) and "positional" in text_of(r.get(15, {})),
      text_of(r.get(15, {}))[:200])
check("string 'arguments' -> isError",
      is_error(r.get(16, {})) and "must be a JSON object" in text_of(r.get(16, {})),
      text_of(r.get(16, {}))[:200])
check("non-string tool name -> unknown tool, lists the real ones",
      is_error(r.get(17, {})) and "capture_status" in text_of(r.get(17, {})),
      text_of(r.get(17, {}))[:200])
check("tools/call with no params at all -> isError", is_error(r.get(18, {})))
check("positional params on initialize still initialises",
      "result" in r.get(19, {}), json.dumps(r.get(19, {}))[:200])

print("\nTEST 3: type-wrong ARGUMENTS on every tool (the LLM's routine mistake)")
# int, null, list and dict where a string was declared; junk where a number was.
reqs = []
rid = 100
expect: dict = {}
for tool in ALL_TOOLS:
    key = STR_ARG.get(tool)
    good = {key: GOOD_ARG[tool]} if key else {}
    variants: list[dict] = [{}, {"nonsense": 1}]
    if key:
        variants += [{key: 42}, {key: 3.5}, {key: None}, {key: ["a", "b"]},
                     {key: {"k": "v"}}, {key: True}]
    # Numeric junk goes on top of a VALID primary argument, otherwise the tool
    # rejects the missing name first and the number is never reached.
    variants += [{**good, "timeout": "soon"}, {**good, "timeout": []},
                 {**good, "timeout": None}, {**good, "timeout": -5},
                 {**good, "timeout": 1e309}]
    if tool == "capture_inspect":
        variants += [{"what": "parts", "max_rows": "ten"},
                     {"what": "parts", "max_iter": [1]},
                     {"what": "parts", "max_rows": None}]
    if tool == "capture_netparts":
        # Every filter is optional, so the type-wrong cases have to be spread
        # across them: a suite that only ever mistyped `net` would not notice
        # a footprint= that reached tcl_str() as a list.
        variants += [{"net": "*", "max_rows": "ten"},
                     {"net": "*", "max_iter": [1]},
                     {"footprint": ["C0201"]}, {"value": {"k": "v"}},
                     {"refdes": 42}, {"page": None},
                     {"net": "*", "mode": "bogus"},
                     {"net": "*", "mode": ["tally"]},
                     {"net": "x" * 500}]
    if tool == "capture_api":
        variants += [{"pattern": "PlaceWire", "live": "false"},
                     {"pattern": "PlaceWire", "live": None},
                     {"pattern": "PlaceWire", "live": ["yes"]}]
    if tool == "capture_command":
        variants += [{"command": "ZoomAll", "require_view": "false"},
                     {"command": "ZoomAll", "require_view": ["x"]}]
    for v in variants:
        rid += 1
        expect[rid] = (tool, v)
        reqs.append({"jsonrpc": "2.0", "id": rid, "method": "tools/call",
                     "params": {"name": tool, "arguments": v}})
reqs.append({"jsonrpc": "2.0", "id": 9999, "method": "ping"})
payload = "".join(json.dumps(x) + "\n" for x in reqs)
msgs, rc, err = run_raw(payload, timeout=600)
r = by_id(msgs)
missing = [i for i in expect if i not in r]
check(f"all {len(expect)} type-wrong calls answered", not missing,
      f"missing ids: {missing[:12]} -> {[expect[i] for i in missing[:5]]}")
check("server still answers ping afterwards", 9999 in r and "result" in r[9999])
check("server exited cleanly (it used to exit 1 and close stdout)", rc == 0,
      f"rc={rc} {err[:400]}")
check("no response is empty text",
      all(text_of(r[i]) for i in expect if i in r),
      str([expect[i] for i in expect if i in r and not text_of(r[i])])[:300])
check("no response leaks a bare Python traceback",
      not any("Traceback (most recent call last)" in text_of(r[i])
              for i in expect if i in r))
bad_type = [i for i, (t, v) in expect.items()
            if i in r and STR_ARG.get(t) and isinstance(v.get(STR_ARG.get(t)),
                                                        (list, dict))]
check("list/dict where a string was declared -> named isError",
      all(is_error(r[i]) and "must be a string" in text_of(r[i]) for i in bad_type),
      str([(i, text_of(r[i])[:80]) for i in bad_type if not is_error(r[i])])[:300])
# Only the three tools that DECLARE a timeout read it; the others ignore the
# key entirely, which is right -- an unknown argument is not an error.
TIMED = ("capture_eval", "capture_command", "capture_inspect",
         "capture_netparts")
num_bad = [i for i, (t, v) in expect.items()
           if i in r and ((t in TIMED and v.get("timeout") in ("soon", []))
                          or v.get("max_rows") == "ten" or v.get("max_iter") == [1])]
check(f"junk where a number was declared -> named isError ({len(num_bad)} cases)",
      bool(num_bad) and all(is_error(r[i]) and "must be a" in text_of(r[i])
                            for i in num_bad),
      str([(expect[i], text_of(r[i])[:90]) for i in num_bad
           if not (is_error(r[i]) and "must be a" in text_of(r[i]))])[:400])

print("\nTEST 4: capture_status")
t = text_of(call("capture_status", {}))
check("reports the Capture process", "Capture.exe" in t)
check("reports a bridge line", "bridge" in t)
check("distinguishes WEDGED from not-listening",
      "WEDGED" in t or "NOT LISTENING" in t or "responding" in t, t[:300])
check("reports api index size", "api index" in t and "symbols" in t)
print("        " + t.replace("\n", "\n        ")[:600])

print("\nTEST 5: capture_api")
t = text_of(call("capture_api", {"pattern": "PlaceWire", "live": False}))
check("PlaceWire found", "PlaceWire" in t)
check("shows real arg names", "x1" in t and "y1" in t, t[:200])
check("flags the schematic-view precondition", "schematic view" in t.lower())

t = text_of(call("capture_api", {"pattern": "DboSession_CreateDesign", "live": False}))
check("CreateDesign shows multiple overloads",
      t.count("DboSession_CreateDesign(") >= 3, t[:400])
check("shows the overload recon actually used",
      "status, Name, RootName" in t, t[:400])

t = text_of(call("capture_api", {"pattern": "DboSchematic", "live": False}))
check("class lookup walks inheritance",
      "inheritance chain" in t and "DboBaseObject" in t, t[:300])
check("warns info commands does not follow inheritance",
      "does NOT follow inheritance" in t)

t = text_of(call("capture_api", {"pattern": "axlDBTransactionStart", "live": False}))
check("miss routes to another tool", "info commands" in t, t[:300])

print("\nTEST 6: capture_doc")
if APPNOTE_PRESENT:
    t = text_of(call("capture_doc", {"name": "PlaceWire"}))
    check("returns app-note text", "PlaceWire" in t and "app note" in t.lower())
    check("includes parameter types", "double" in t, t[:400])
    t = text_of(call("capture_doc", {"name": "NoSuchCommandXyz"}))
    check("miss is graceful", "no app-note entry" in t, t[:200])
else:
    print(f"  [SKIP] capture_doc: {APPNOTE_SKIP}")

print("\nTEST 7: capture_guide")
if APPNOTE_PRESENT:
    t = text_of(call("capture_guide", {}))
    check("lists sections", "sections" in t.lower() and len(t) > 200)
    t = text_of(call("capture_guide", {"name": "Appendix A"}))
    check("retrieves a section", len(t) > 100)
    check("section is capped", len(t) <= 12000 + 80, str(len(t)))
else:
    print(f"  [SKIP] capture_guide: {APPNOTE_SKIP}")

print("\nTEST 8: capture_cookbook")
t = text_of(call("capture_cookbook", {}))
check("lists topics", "basics" in t and "authority ladder" in t)
t = text_of(call("capture_cookbook", {"topic": "basics"}))
check("basics warns about the watchdog", "watchdog" in t)
check("basics covers both iterator idioms", "Failed" in t and "NULL" in t)
t = text_of(call("capture_cookbook", {"topic": "nonsense"}))
check("unknown topic degrades to the list", "unknown topic" in t)

print("\nTEST 9: live-dependent tools degrade cleanly (no bridge here)")
r = call("capture_eval", {"code": "return 1", "timeout": 5})
t = text_of(r)
check("capture_eval flags isError", is_error(r), json.dumps(r)[:200])
check("capture_eval explains wedged/bridge state", "bridge error" in t.lower(), t[:300])
check("capture_eval message is actionable",
      "capbridge.tcl" in t or "WEDGED" in t or "ping" in t, t[:300])

r = call("capture_inspect", {"what": "summary", "timeout": 5})
check("capture_inspect flags isError", is_error(r))
check("capture_inspect does not raise", text_of(r) != "")

r = call("capture_inspect", {"what": "bogus"})
check("bad enum value is an isError, not a silent success",
      is_error(r) and "unknown what" in text_of(r), text_of(r)[:200])

print("\nTEST 10: capture_command guard actually guards")
# The old guard compared the first whitespace token to "Exit", case sensitively.
# Every line below defeated it, and `ZoomAll; Exit` really did run Exit.
cases = [
    ("Exit", "terminates Capture.exe"),
    ("exit", "terminates Capture.exe"),
    ("EXIT", "terminates Capture.exe"),
    ("::Exit", "terminates Capture.exe"),
    ("ZoomAll; Exit", "ONE user-action command"),
    ("ZoomAll\nExit", "ONE user-action command"),
    ("ZoomAll [Exit]", "ONE user-action command"),
    ("{Exit}", "not a plain command name"),
    ("$cmd 1 2", "not a plain command name"),
    ("\\x45xit", "not a plain command name"),
    ("PlacePartWithDialog 1.0 2.0", "MODAL"),
    ("PlaceNetAliasWithDialog 1 2", "MODAL"),
    ("PlaceBlockWithDialog 1 2", "MODAL"),
    ("placepartwithdialog 1 2", "MODAL"),
    ("ShowDialog 1", "MODAL"),
    ("AskUserInput a b", "MODAL"),
    ("capDisplayMessageBox a b", "MODAL"),
    ("capOpenProject x", "MODAL"),
    ("capMoveMouseAndClick 1 2", "synthesises raw mouse"),
    ("TclSendKeys a b", "synthesises raw mouse"),
]
reqs = []
for i, (cmd, _) in enumerate(cases):
    reqs.append({"jsonrpc": "2.0", "id": 200 + i, "method": "tools/call",
                 "params": {"name": "capture_command",
                            "arguments": {"command": cmd}}})
reqs.append({"jsonrpc": "2.0", "id": 299, "method": "ping"})
r = by_id(run(reqs))
for i, (cmd, want) in enumerate(cases):
    got = text_of(r.get(200 + i, {}))
    check(f"refused: {cmd!r}",
          "REFUSED" in got and want in got and is_error(r.get(200 + i, {})),
          got[:220])
check("server alive after 20 refusals", 299 in r and "result" in r[299])

t = text_of(call("capture_command", {"command": "PlacePartWithDialog 1 2"}))
check("dialog refusal names the non-dialog sibling and its args",
      "PlacePart x y libName pkgName device boolvalue6" in t, t[:400])
check("dialog refusal explains the stacked-retry failure",
      "stacks a second dialog" in t, t[:400])
check("refusal points at the safe alternative",
      "capture_api" in t or "cookbook" in t.lower(), t[:300])

# ZoomAll is allowed through the guard: it then fails at the transport, and
# that failure must be an isError -- the precheck used to return a plain
# string, which dispatch wrapped as a SUCCESSFUL tool result.
r = call("capture_command", {"command": "ZoomAll", "timeout": 3})
check("transport failure in the view precheck is isError=true", is_error(r),
      json.dumps(r)[:300])
check("...and says the command was NOT sent",
      "was NOT sent" in text_of(r), text_of(r)[:300])

print("\nTEST 11: capture_eval refuses only the unrecoverable one")
kill = ["exit", "Exit", "exit 0", "  exit", "catch {exit}", "if {1} {exit}",
        "puts hi; exit", "return [exit]", "::exit"]
allow = ["info commands *exit*", "set exitCode 1", 'puts "exit"',
         "return $exitStatus", "# exit here\nreturn 1"]
reqs = []
for i, code in enumerate(kill + allow):
    reqs.append({"jsonrpc": "2.0", "id": 300 + i, "method": "tools/call",
                 "params": {"name": "capture_eval",
                            "arguments": {"command": None, "code": code,
                                          "timeout": 3}}})
r = by_id(run(reqs))
for i, code in enumerate(kill):
    got = text_of(r.get(300 + i, {}))
    check(f"eval refuses {code!r}", "REFUSED" in got and "terminates" in got,
          got[:200])
for j, code in enumerate(allow):
    got = text_of(r.get(300 + len(kill) + j, {}))
    check(f"eval does NOT refuse {code!r}", "REFUSED" not in got, got[:200])

print("\nTEST 12: a tool call in flight must not block protocol traffic")
srv_sock, port, frames = wedged_listener()
# The script below starts with two blank lines on purpose: capture_eval
# promises "line N is line N" (no wrapper offset), so the server must not trim
# it -- coercing arguments to strings must not quietly rewrite Tcl source.
EVAL_SRC = "\n\nreturn 1\n"
srv = Server(CAPBRIDGE_PORT=str(port))
try:
    srv.send({"jsonrpc": "2.0", "id": 400, "method": "tools/call",
              "params": {"name": "capture_eval",
                         "arguments": {"code": EVAL_SRC, "timeout": 8}}})
    time.sleep(0.4)                       # let it reach the wedged socket
    t0 = time.monotonic()
    srv.send({"jsonrpc": "2.0", "id": 401, "method": "ping"})
    pong = srv.get(401, timeout=4.0)
    dt = time.monotonic() - t0
    check("ping answered while a tool call is in flight", pong is not None,
          "no ping response within 4 s")
    check(f"...promptly ({dt*1000:.0f} ms, tool call is holding an 8 s timeout)",
          pong is not None and dt < 3.0, f"{dt:.1f}s")
    check("the in-flight call was genuinely still in flight",
          srv.get(400, timeout=0.1) is None)
    slow = srv.get(400, timeout=20.0)
    check("the wedged call eventually returns isError", is_error(slow or {}),
          json.dumps(slow)[:300] if slow else "no response at all")
    check("...and names the wedge", "WEDGED" in text_of(slow or {}),
          text_of(slow or {})[:300])
    srv.send({"jsonrpc": "2.0", "id": 402, "method": "ping"})
    check("server still healthy afterwards", srv.get(402, timeout=10) is not None)
    check("CAPBRIDGE_PORT was honoured (the frame reached this socket)",
          bool(frames), "nothing arrived on the override port")
    if frames:
        wire = frames[0].decode("ascii", "replace")
        verb, _, token = wire.rstrip("\n").partition(" ")
        check("wire frame is `::ccb::ev <token>`", verb == "::ccb::ev", wire[:80])
        check("Tcl source reaches the wire VERBATIM (line numbers intact)",
              urllib.parse.unquote(token) == EVAL_SRC,
              repr(urllib.parse.unquote(token)))
finally:
    rc = srv.close()
    srv_sock.close()
check("clean exit after the wedged run", rc == 0, f"rc={rc}")

print("\nTEST 13: existence claims are gated where the question is asked")
# Targets are DERIVED from the index, never hardcoded, so a name here tests
# this server's gating rather than one index's contents.  The index is the
# fixture the server copy reads (see the module docstring).
with open(FIXTURE, encoding="utf-8-sig") as _fh:
    IDX = json.load(_fh)
_sym = set(IDX["symbols"])
_dbm, _uas = IDX["dbMethods"], IDX["userActions"]
_enums = set(IDX.get("enumGlobals", []))


def pick(pred, pool):
    return next((n for n in pool if pred(n)), None)


absent = pick(lambda n: "::" not in n and n not in _sym
              and not any(s.endswith("_" + n) for s in _sym), sorted(_dbm))
absent_q = pick(lambda n: "::" not in n and n not in _sym
                and any(s.endswith("_" + n) for s in _sym),
                sorted(list(_dbm) + list(_uas)))
objform = pick(lambda n: "::" in n
               and n.replace("::", "_", 1) in _sym, sorted(_dbm))
enum = pick(lambda n: n in _sym, sorted(_enums))
present = pick(lambda n: n in _sym, sorted(_uas))
print(f"        derived: absent={absent!r} absent_with_qualified={absent_q!r}")
print(f"                 object_form={objform!r} enum={enum!r} present={present!r}")

if not APPNOTE_PRESENT:
    print(f"  [SKIP] the capture_doc half of this test: {APPNOTE_SKIP}")
if absent:
    if APPNOTE_PRESENT:
        t = text_of(call("capture_doc", {"name": absent}))
        check(f"capture_doc warns on documented-but-absent {absent!r}",
              "NOT a command in this build" in t, t[:300])
        check("...and tells you how to confirm it", "info commands" in t, t[:300])
    t = text_of(call("capture_api", {"pattern": absent, "live": False}))
    check("capture_api reports it as absent instead of as a hit",
          "NOT a command in this build" in t, t[:300])
    check("...and does not pretend a live probe could confirm it",
          "no live probe" in t, t[:400])
else:
    check("index has no documented-but-absent name to test with", True)

if absent_q:
    if APPNOTE_PRESENT:
        t = text_of(call("capture_doc", {"name": absent_q}))
        check(f"capture_doc names the qualified form of {absent_q!r}",
              "CLASS-QUALIFIED" in t, t[:300])
else:
    check("index has no bare-name/qualified-form pollution left to report", True)

if present and APPNOTE_PRESENT:
    t = text_of(call("capture_doc", {"name": present}))
    check(f"capture_doc does NOT warn on a present command ({present})",
          "NOT a command in this build" not in t, t[:200])

if objform:
    t = text_of(call("capture_api", {"pattern": objform, "live": False}))
    check(f"object form {objform!r} is explained, not called absent",
          "OBJECT form" in t and "NOT a command in this build" not in t, t[:300])
    check("...and names the command spelling",
          objform.replace("::", "_", 1) in t, t[:300])

if enum:
    t = text_of(call("capture_api", {"pattern": enum, "live": False}))
    check(f"enum constant {enum!r} is flagged as a Tcl VARIABLE",
          "VARIABLE" in t and f"$::{enum}" in t, t[:300])
    check("...and pre-empts the misleading `info commands` answer",
          "NOT FOUND and that is CORRECT" in t, t[:300])

print("\nTEST 14: calling-convention advice is asserted only where recorded")
st_true = pick(lambda n: _dbm[n].get("static") is True and "::" not in n,
               sorted(_dbm))
st_null = pick(lambda n: _dbm[n].get("static") is None and "::" not in n
               and _dbm[n].get("kind") == "db-static", sorted(_dbm))
print(f"        derived: static_true={st_true!r} static_not_stated={st_null!r}")
for probe in (st_true, st_null):
    if probe:
        t = text_of(call("capture_api", {"pattern": probe, "live": False}))
        check(f"{probe}: no unconditional object-first claim",
              "static form takes the object as the FIRST arg" not in t, t[:400])
if st_true:
    t = text_of(call("capture_api", {"pattern": st_true, "live": False}))
    check("static=true -> says the argument list is COMPLETE, no object added",
          "do NOT add an object" in t and "static=true" in t, t[:600])
if st_null:
    t = text_of(call("capture_api", {"pattern": st_null, "live": False}))
    check("staticness not recorded -> both forms, no guess",
          "(object FIRST)" in t and "(NO object)" in t
          and "NOT RECORDED" in t, t[:600])
    check("...and hands over the app note's own arity discriminator",
          "Wrong number of arguments" in t and "self" in t, t[:600])

# General property, not a claim about any one entry: no signature line may be
# printed twice in the same answer.
for probe in [n for n in (st_true, st_null, "DboSession_CreateDesign") if n]:
    t = text_of(call("capture_api", {"pattern": probe, "live": False}))
    sigs = [ln.strip() for ln in t.splitlines()
            if ln.startswith("    " + probe + "(")]
    check(f"{probe}: no signature printed twice",
          len(sigs) == len(set(sigs)), str(sigs)[:300])

print("\nTEST 15: capture_command sends ONLY Appendix A user actions")
# THE FAILURE THIS REPRODUCES: the guard checked the command WORD against a
# handful of refused names, so every Tcl builtin that evaluates an argument as
# a script carried the refused verb through untouched. `eval exit` passed every
# check and terminated a Capture process; `eval PlacePartWithDialog 1.0 2.0`
# defeated the dialog refusal the same way. A longer deny-list or a narrower
# regex is not the fix -- the regex is what failed. The command word has to BE
# a user action.
#
# The fake bridge answers "1" to IsSchematicViewActive, so a command that gets
# PAST the guard reports `sent: ...`. That is the discriminator: "REFUSED" vs
# "sent". Against the pre-fix server every line below reports `sent`.
LAUNDER = ["eval exit", "eval Exit", "catch exit", "after 0 exit",
           "uplevel #0 exit", "namespace eval :: exit",
           "eval PlacePartWithDialog 1.0 2.0",
           "if 1 exit", "while 1 exit", "foreach x 1 exit", "apply {{} exit}",
           "interp eval {} exit", "subst [exit]", "rename exit x"]
gsock, gport, gseen = fake_bridge(lambda s: "1")
gsrv = Server(CAPBRIDGE_PORT=str(gport))
try:
    rid = 500
    ids = {}
    for cmd in LAUNDER:
        rid += 1
        ids[rid] = cmd
        gsrv.send({"jsonrpc": "2.0", "id": rid, "method": "tools/call",
                   "params": {"name": "capture_command",
                              "arguments": {"command": cmd, "timeout": 5}}})
    leaked = []
    for i, cmd in ids.items():
        resp = gsrv.get(i, timeout=30) or {}
        t = text_of(resp)
        if not (is_error(resp) and "REFUSED" in t) or "sent:" in t:
            leaked.append((cmd, t[:90]))
    check(f"all {len(LAUNDER)} laundering forms refused, none sent",
          not leaked, str(leaked)[:600])

    # Deliberate refusals must keep their SPECIFIC message: `Exit` is still the
    # exit refusal, not a generic "not a user action".
    for cmd, want in [("Exit", "terminates Capture.exe"),
                      ("PlacePartWithDialog 1 2", "MODAL"),
                      ("TclSendKeys a b", "synthesises raw")]:
        rid += 1
        gsrv.send({"jsonrpc": "2.0", "id": rid, "method": "tools/call",
                   "params": {"name": "capture_command",
                              "arguments": {"command": cmd, "timeout": 5}}})
        t = text_of(gsrv.get(rid, timeout=30) or {})
        check(f"{cmd!r} still gets its specific refusal", want in t, t[:150])

    # Every user action in the index, so the allow-list cannot be quietly
    # refusing legitimate Appendix A commands. The 17 deliberate refusals are
    # subtracted by matching their own wording, not by name.
    ACTIONS = sorted(_uas)
    rid = 600
    ids = {}
    for name in ACTIONS:
        rid += 1
        ids[rid] = name
        gsrv.send({"jsonrpc": "2.0", "id": rid, "method": "tools/call",
                   "params": {"name": "capture_command",
                              "arguments": {"command": name, "timeout": 5}}})
    sent, refused_ok, false_refusal = [], [], []
    for i, name in ids.items():
        t = text_of(gsrv.get(i, timeout=60) or {})
        if "sent:" in t:
            sent.append(name)
        elif ("terminates Capture.exe" in t or "MODAL" in t
              or "synthesises raw" in t):
            refused_ok.append(name)
        else:
            false_refusal.append((name, t[:100]))
    print(f"        {len(ACTIONS)} user actions: {len(sent)} sent, "
          f"{len(refused_ok)} deliberately refused, "
          f"{len(false_refusal)} FALSE refusals")
    check("no legitimate Appendix A action is refused by the allow-list",
          not false_refusal, str(false_refusal[:6])[:600])
    check("a large sample really did go through (>= 100)", len(sent) >= 100,
          str(len(sent)))
    check("ZoomAll is one of them", "ZoomAll" in sent)

    # A name that exists in the index but is NOT a user action (a Dbo* method)
    # belongs in capture_eval, and the refusal has to say so.
    notaction = pick(lambda n: "::" not in n and n not in _uas, sorted(_dbm))
    rid += 1
    gsrv.send({"jsonrpc": "2.0", "id": rid, "method": "tools/call",
               "params": {"name": "capture_command",
                          "arguments": {"command": f"{notaction} 1", "timeout": 5}}})
    t = text_of(gsrv.get(rid, timeout=30) or {})
    check(f"database method {notaction!r} is refused, not sent",
          "REFUSED" in t and "sent:" not in t, t[:200])
    check("...and is routed to capture_eval", "capture_eval" in t, t[:300])

    # Tcl dispatch is case-sensitive, so the wrong case would have failed
    # inside Capture anyway; refusing it with the real spelling is strictly
    # more useful than a `invalid command name` round trip.
    rid += 1
    gsrv.send({"jsonrpc": "2.0", "id": rid, "method": "tools/call",
               "params": {"name": "capture_command",
                          "arguments": {"command": "zoomall", "timeout": 5}}})
    t = text_of(gsrv.get(rid, timeout=30) or {})
    check("wrong case is refused and the right spelling given",
          "REFUSED" in t and "ZoomAll" in t, t[:200])
finally:
    gsrv.close()
    gsock.close()

print("\nTEST 16: capture_inspect reads the framing contract, or refuses to")
# THE TWO FAILURES THIS REPRODUCES:
#  (a) no escaping anywhere: one field value containing a newline fabricated
#      rows, deleted rows and could REWRITE the #status header, all with
#      isError=false.
#  (b) no output-contract check: a reply that was not a library frame at all
#      rendered as a successful table. The literal string "capbridge_lib
#      loaded" -- the output of an earlier defect that hid capture_inspect's total
#      failure for a day -- came back as a plausible one-row table.
HOSTILE = "one\ntwo\x1fthree\\four"
FORGE = "harmless\n#status error\n#fields forged\nFORGED\x1fROW"
CASES = {
    "good": frame("ok", "a b", [["R1", "10k"], ["R2", "4.7k"]]),
    "hostile": frame("ok", "refdes value", [["U1", HOSTILE], ["U2", FORGE]]),
    "truncated": frame("truncated", "a", [["x"]]),
    "degraded": frame("degraded", "a", [["x"]],
                      ["NewPinsIter failed on SCH/PAGE/U7: its pins are MISSING"]),
    "banner": "capbridge_lib loaded",
    "old": "#status ok\n#fields a b\nR1\x1f10k",      # pre-escaping library
    # A raw, UNescaped newline in a value -- i.e. the emitting half failing.
    # The reader must still be unable to have its header rewritten, because it
    # parses by POSITION. Scanning for a line starting "#status " is what made
    # this possible in the first place.
    "raw_inject": "#status ok\n#fields refdes value\n#notes 0\n"
                  "U1\x1fharmless\n#status error\nU2\x1fx",
}


def inspect_against(reply: str, args: dict) -> tuple[dict, list]:
    sock, port, seen = fake_bridge(lambda s: reply)
    srv = Server(CAPBRIDGE_PORT=str(port))
    try:
        srv.send({"jsonrpc": "2.0", "id": 700, "method": "tools/call",
                  "params": {"name": "capture_inspect", "arguments": args}})
        return srv.get(700, timeout=60) or {}, seen
    finally:
        srv.close()
        sock.close()


r, _ = inspect_against(CASES["good"], {"what": "parts", "timeout": 5})
t = text_of(r)
check("a well-formed frame still renders as a table",
      not is_error(r) and "rows: 2" in t and "R1" in t, t[:300])

r, _ = inspect_against(CASES["hostile"], {"what": "parts", "timeout": 5})
t = text_of(r)
check("a value with an embedded newline does not fabricate rows",
      "rows: 2" in t, t[:400])
check("...and does not forge the status line", "status: ok" in t, t[:200])
check("...and is displayed escaped, not as a raw line break",
      "one\\ntwo" in t, t[:400])
check("...and the \\x1f in it did not invent a column",
      "three\\\\four" in t or "three\\four" in t, t[:400])

r, _ = inspect_against(CASES["raw_inject"], {"what": "parts", "timeout": 5})
t = text_of(r)
check("an unescaped newline cannot rewrite the status line",
      "status: ok" in t and "status: error" not in t, t[:300])
check("...the injected text is shown as data instead", "#status error" in t,
      t[:300])

r, _ = inspect_against(CASES["truncated"], {"what": "parts", "timeout": 5})
check("a genuinely truncated answer still shows its INCOMPLETE warning",
      "INCOMPLETE" in text_of(r), text_of(r)[:200])

r, _ = inspect_against(CASES["degraded"], {"what": "pins", "timeout": 5})
t = text_of(r)
check("a degraded answer says so", "DEGRADED" in t, t[:300])
check("...and repeats the note naming what was dropped",
      "U7" in t and "MISSING" in t, t[:300])

r, _ = inspect_against(CASES["banner"], {"what": "summary", "timeout": 5})
t = text_of(r)
check("the library's banner string is an ERROR, not a one-row table",
      is_error(r) and "CONTRACT VIOLATION" in t, t[:300])
check("...and echoes the raw reply so it can be diagnosed",
      "capbridge_lib loaded" in t, t[:300])
check("...and does not render it as rows", "rows: 1" not in t, t[:300])

r, _ = inspect_against(CASES["old"], {"what": "parts", "timeout": 5})
t = text_of(r)
check("a pre-escaping library reply is refused as a version skew",
      is_error(r) and "OLDER than this server" in t, t[:300])

print("\nTEST 17: the iteration budget is bounded where it is documented")
# The budget bounds iterator ADVANCES, not time, and cannot be cancelled once
# the request has started. A ceiling of 1,000,000 was minutes of frozen UI on a
# real design -- and longer than capture_inspect's own default timeout, so the
# client reports FAILED while Capture is still spinning.
r, seen = inspect_against(CASES["good"],
                          {"what": "parts", "max_iter": 1000000, "timeout": 5})
sent_script = seen[0] if seen else ""
m = re.search(r"set ::ccbx::MAX (\d+)", sent_script)
check("max_iter is clamped before it reaches Capture", bool(m), sent_script[-120:])
if m:
    check(f"...to something defensible (got {m.group(1)})",
          0 < int(m.group(1)) <= 100000, m.group(1))
schema = next(t for t in run([{"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list"}])[0]["result"]["tools"]
              if t["name"] == "capture_inspect")
desc = schema["inputSchema"]["properties"]["max_iter"]["description"]
check("the schema no longer calls it a per-loop cap",
      "per-loop" not in desc, desc[:200])
check("...and says it is one shared budget", "SHARED" in desc.upper(), desc[:200])

print("\nTEST 18: a connect timeout is not reported as a wedged Capture")
# capbridge.py wraps create_connection AND the recv loop in one
# `except socket.timeout` whose message asserts that something is listening and
# Capture is WEDGED. A refused connection takes ~2.05 s on Windows, so any
# tool timeout below that inverts the triage and hands the model the wedge
# remedy instead of `source capbridge.tcl` -- during bring-up, when the bridge
# genuinely is not listening yet. The floor is the half of the fix that lives
# in this file.
dead = socket.socket()
dead.bind(("127.0.0.1", 0))
dead_port = dead.getsockname()[1]
dead.close()                                  # nothing listens here now
srv = Server(CAPBRIDGE_PORT=str(dead_port))
try:
    for tmo in (1, 2):
        srv.send({"jsonrpc": "2.0", "id": 800 + tmo, "method": "tools/call",
                  "params": {"name": "capture_eval",
                             "arguments": {"code": "return 1", "timeout": tmo}}})
        t = text_of(srv.get(800 + tmo, timeout=30) or {})
        check(f"timeout={tmo} on a dead port does NOT claim WEDGED",
              "WEDGED" not in t, t[:200])
        check(f"timeout={tmo} says nothing is listening and how to fix it",
              "nothing is listening" in t and "capbridge.tcl" in t, t[:200])
finally:
    srv.close()

print("\nTEST 19: the ports view is reachable, and described honestly")
# The server half of the ports view. ::ccbx has had 12 views and not one read a
# DboNetSymbolInstance, so a floating hierarchical port appeared in NO tool
# output anywhere -- a human had to catch it from a screenshot. A view that
# exists in the library but is not in INSPECT_CALLS is still invisible here,
# which is the failure this checks: mcp_server.py maps every `what` explicitly.
schema = next(t for t in run([{"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list"}])[0]["result"]["tools"]
              if t["name"] == "capture_inspect")
what_enum = schema["inputSchema"]["properties"]["what"]["enum"]
check("'ports' is an accepted what value", "ports" in what_enum, str(what_enum))
r = call("capture_inspect", {"what": "ports", "timeout": 5})
check("...and is not rejected as an unknown view",
      "unknown what" not in text_of(r), text_of(r)[:200])

# The frame a ports call really returns, rendered. `attached` and `net` must
# arrive ADJACENT, because the whole trap is that the net name of a FLOATING
# port is its own name and reads as a connection.
PORTS_FIELDS = ("schematic page kind name srclib srcsym origin_x origin_y "
                "hot_x hot_y hot_dx hot_dy attached net")
# The two rows carry DIFFERENT offsets, and neither is (30,10). The lib-side
# fixture made the same change for a reason recorded there at length: while
# every fixture port shared the (30,10) offset, a library that hard-coded that
# constant passed the whole suite. Nothing here computes dx/dy -- this frame is
# pre-rendered -- but a reader who copies these rows as a template should not be
# handed the one constant the project has said all along must never be reused.
ports_frame = frame("ok", PORTS_FIELDS, [
    ["SCH1", "PAGE1", "port", "IN1", "CAPSYM", "PORTRIGHT-R",
     "55", "75", "100", "100", "45", "25", "wire", "NET_A"],
    ["SCH1", "PAGE1", "port", "OUT1", "CAPSYM", "PORTRIGHT-R",
     "100", "100", "112", "92", "12", "-8", "NO", "OUT1"],
], ["coordinates are DATABASE HUNDREDTHS of an inch; a FLOATING port reports "
    "its OWN name as its net"])
r, _ = inspect_against(ports_frame, {"what": "ports", "timeout": 5})
t = text_of(r)
check("a ports frame renders as a table", not is_error(r) and "rows: 2" in t,
      t[:300])
check("...with origin and hot spot as separate columns",
      "origin_x" in t and "hot_x" in t, t[:300])
# PROXIMITY, NOT TWO SUBSTRING SIGHTINGS. The old form of this check was
# `"NO" in t and "OUT1" in t` -- two independent searches, one of them two
# characters long, which would have passed with `attached` rendered as the
# FIRST column and `net` as the last. The trap this view exists to expose is
# that the two read together; so assert they land together, on the OUT1 row,
# with the word NO immediately before the net name that contradicts it.
out_row = [ln for ln in t.split("\n")
           if "OUT1" in ln and "origin_x" not in ln]
_toks = out_row[0].split() if out_row else []
check("...and the floating port's NO is visible next to its net name",
      len(_toks) >= 2 and _toks[-1] == "OUT1" and _toks[-2] == "NO",
      (out_row[0] if out_row else "(no OUT1 row)"))
hdr = [ln for ln in t.split("\n") if "origin_x" in ln]
check("attached and net are adjacent in the rendered header",
      bool(hdr) and hdr[0].split().index("net")
      == hdr[0].split().index("attached") + 1,
      hdr[0] if hdr else "(no header line)")

desc = schema["description"]
check("the description warns that net name is not attachment",
      "NEVER" in desc and "attached" in desc, desc[:200])
check("...and says a floating port reports its own name",
      "OWN NAME" in desc.upper(), desc[:200])
check("...and gives the units, which differ between the API and the database",
      "HUNDREDTHS" in desc and "INCHES" in desc, desc[:200])
check("...and does NOT hard-code the port offset as a constant to reuse",
      "do not carry that number" in desc.lower(), desc[:200])

print("\nTEST 20: the occurrence/instance ambiguity is stated, not implied")
# The claim is a SIGNATURE-SURFACE argument and must not acquire a live
# provenance tag it has not earned -- this project has shipped that mistake.
check("the description names the occurrence count",
      "occurrences" in desc, desc[:200])
check("...and says plainly it is derived, not measured",
      "NOT A MEASUREMENT" in desc.upper(), desc[:300])
not_live = (desc.split("NOT yet exercised live:")[1].split(".")[0]
            if "NOT yet exercised live:" in desc else "")
check("...and ports is listed among the views NOT verified live",
      "ports" in not_live, not_live or "(no such sentence)")
check("...and points at hier for the occurrence-level designator",
      "designator" in desc and "hier" in desc, desc[:200])

print("\nTEST 21: 'no rows' and 'could not look' are described as different")
# The server half of the failed-advance change: the reader has to be told
# that an empty ok table is now a real claim about the design rather than a
# possible silent failure.
check("the description separates the two answers",
      "COULD NOT LOOK" in desc.upper(), desc[:300])
check("...and keeps truncated as a third, separate state",
      "truncated" in desc and "third" in desc.lower(), desc[:300])

# The failed-advance paragraph used to end on an UNCONDITIONAL guarantee --
# "treat an empty ok table as a real statement that the design has none of
# that object" -- with no provenance tag, in a description where every other major claim
# carries one. That guarantee holds only if a failing Dbo* call writes not-OK
# into the DboState it is handed, which ::ccbx::next records as an ASSUMPTION,
# not a measurement. An unearned guarantee is exactly the shape this project
# keeps shipping, so the tag is asserted here rather than trusted.
empty_ok = desc.split("budget ran out, nothing failed.")[1][:900] \
    if "budget ran out, nothing failed." in desc else ""
check("the empty-ok claim carries a provenance tag",
      "NOT MEASURED" in empty_ok.upper(), empty_ok[:300] or "(no such passage)")
check("...and names the assumption it rests on",
      "DboState" in empty_ok and "assum" in empty_ok.lower(),
      empty_ok[:300] or "(no such passage)")
check("...and is stated as a strong claim, not a guarantee",
      "guarantee" in empty_ok.lower(), empty_ok[:300] or "(no such passage)")

# The designator and failed-advance changes both landed AFTER the live run
# that the 'VERIFIED LIVE' list still names, so parts/pins/wires are
# live-proven only in their PRE-FIX shape.
# The same caveat was already written for the destructors in this file; leaving
# it off here is the discipline being applied in one place and not the other.
check("the live-verified list carries an expiry caveat",
      "CAVEAT ON THAT LIVE RUN" in desc.upper(), desc[:200])
live_caveat = (desc.split("CAVEAT ON THAT LIVE RUN")[1][:700]
               if "CAVEAT ON THAT LIVE RUN" in desc else "")
check("...naming the three views whose iterators were rerouted afterwards",
      all(v in live_caveat for v in ("parts", "pins", "wires")),
      live_caveat[:300] or "(no such passage)")
check("...and naming the occurrences column added afterwards",
      "occurrences" in live_caveat, live_caveat[:300] or "(no such passage)")

# CONTROLS, NOT DISCRIMINATORS, and deliberately on what='pages' rather than
# what='ports'. render_records already kept ok / degraded / truncated apart
# before this change, so these three pass against the pre-fix server too --
# they are regression guards for the rendering half of the failed-advance
# change, and saying so is
# the point. Run on what='ports' they would have "failed" against the pre-fix
# server only because that server rejects the enum value, which proves nothing
# about the renderer.
r, _ = inspect_against(frame("ok", "a", []), {"what": "pages", "timeout": 5})
check("an empty ok frame renders as a real 'no rows' answer",
      not is_error(r) and "(no rows)" in text_of(r), text_of(r)[:200])
r, _ = inspect_against(
    frame("degraded", "a", [],
          ["NextPage stopped early on schematic SCH1: its DboState reports the "
           "advance did not succeed, so the remaining rows there are MISSING"]),
    {"what": "pages", "timeout": 5})
t = text_of(r)
check("a degraded empty frame does NOT read as an empty design",
      "DEGRADED" in t and "MISSING" in t, t[:400])
check("...and names the advance that stopped", "NextPage" in t, t[:400])
r, _ = inspect_against(frame("truncated", "a", [["x"]]),
                       {"what": "pages", "timeout": 5})
t = text_of(r)
check("a truncated frame is still its own third answer",
      "INCOMPLETE" in t and "DEGRADED" not in t, t[:300])

print("\nTEST 22: with NO api_index.json, capture_command refuses everything")
# THE FAIL-CLOSED HALF OF THE FIXTURE ARRANGEMENT.  The allow-list is derived
# from the index, so with no index there is no allow-list -- and a guard that
# quietly became a deny-list when the file is missing would let every command
# through exactly when nothing can be checked.  This copy has no index at all,
# the bridge it talks to answers "1" to everything (so a command that got past
# the guard would report `sent:`), and every user action the fixture knows is
# sent, plus a lower-case spelling and a database method.
NOINDEX_SERVER = server_copy(None)
check("the no-index copy really has no api_index.json",
      not os.path.exists(os.path.join(os.path.dirname(NOINDEX_SERVER),
                                      "api_index.json")))
nsock, nport, nseen = fake_bridge(lambda s: "1")
nsrv = Server(NOINDEX_SERVER, CAPBRIDGE_PORT=str(nport))
try:
    probes = sorted(_uas) + ["zoomall", "AddCISCriteria 1"]
    rid = 900
    ids = {}
    for cmd in probes:
        rid += 1
        ids[rid] = cmd
        nsrv.send({"jsonrpc": "2.0", "id": rid, "method": "tools/call",
                   "params": {"name": "capture_command",
                              "arguments": {"command": cmd, "timeout": 5}}})
    got = {cmd: (nsrv.get(i, timeout=60) or {}) for i, cmd in ids.items()}
    not_refused = [(c, text_of(r)[:90]) for c, r in got.items()
                   if not (is_error(r) and "REFUSED" in text_of(r))
                   or "sent:" in text_of(r)]
    check(f"all {len(probes)} commands refused, none sent", not not_refused,
          str(not_refused[:6])[:600])
    check("...and nothing reached the bridge", not nseen, str(nseen[:3]))
    t = text_of(got.get("ZoomAll", {}))
    check("ZoomAll's refusal says the index is missing and not set up",
          "api_index.json" in t and "not set up" in t, t[:300])
finally:
    nsrv.close()
    nsock.close()

print("\nTEST 23: capture_api does not claim an app note the index was built without")
# indexer.py marks an index built without the app note "binary-only".  The
# provenance line under every capture_api answer has to follow it.  An index
# built with --live is tagged "live" with or without the app note, so there the
# line has to follow the data: userActions and dbMethods come from nowhere else.
# "live" also means the names came from the Capture that was asked, so there the
# line must not say they came from the binaries, app note or not.
with open(FIXTURE, encoding="utf-8") as fh:
    _fixture = json.load(fh)
_tmpdir = tempfile.mkdtemp(prefix="capbridge_mcp_test_idx_")
_COPIES.append(_tmpdir)
for tag, has_note, crossed, signed in (("binary-only", True, False, False),
                                       ("binary+appnote", True, True, True),
                                       ("binary-only", False, False, False),
                                       ("live", False, False, False),
                                       ("live", True, False, True)):
    _idx = dict(_fixture, provenance=tag)
    if not has_note:
        _idx.update(userActions={}, dbMethods={}, dbClasses={},
                    documentedButAbsent=[])
    _path = os.path.join(_tmpdir, "index.json")
    with open(_path, "w", encoding="utf-8") as fh:
        json.dump(_idx, fh)
    psrv = Server(server_copy(_path))
    try:
        psrv.send({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": "capture_api",
                              "arguments": {"pattern": "ZoomAll", "live": False}}})
        t = text_of(psrv.get(1, timeout=60) or {})
    finally:
        psrv.close()
    line = next((s for s in t.splitlines() if s.startswith("index provenance:")), "")
    what = f"provenance {tag}" + ("" if has_note else ", no app-note data")
    check(f"{what}: the answer {'says' if crossed else 'does not say'} "
          f"it was cross-checked with the app note",
          tag in line and ("cross-checked with the app note" in line) == crossed,
          line or t[-300:])
    check(f"{what}: ...and {'says' if signed else 'does not say'} signatures "
          "come from it",
          tag in line and ("signatures come from the app note" in line) == signed,
          line or t[-300:])
    check(f"{what}: ...and existence comes from the "
          + ("running Capture" if tag == "live" else "binaries"),
          tag in line
          and ("existence comes from the running Capture" in line)
          == (tag == "live")
          and ("this build's binaries" in line) == (tag != "live"),
          line or t[-300:])

# The words of each hit and miss, not only the last line.  GoneCommand is in the
# app note and not in `symbols`, BundleReferenceCount_AddReferenceCount the other
# way round.
_gone = {"kind": "user-action", "overloads": [{"args": ["alpha"]}]}


def api_text(tag: str, pattern: str, **change) -> str:
    idx = dict(_fixture, provenance=tag, **change)
    idx["userActions"] = dict(idx["userActions"], GoneCommand=_gone)
    path = os.path.join(_tmpdir, "index.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(idx, fh)
    srv = Server(server_copy(path))
    try:
        srv.send({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                  "params": {"name": "capture_api",
                             "arguments": {"pattern": pattern, "live": False}}})
        return text_of(srv.get(1, timeout=60) or {})
    finally:
        srv.close()


_nosig = "BundleReferenceCount_AddReferenceCount"
_none = {"symbols": [], "enumGlobals": [], "documentedButAbsent": []}
for what, tag, pattern, change, yes, no in (
        ("live, a command without a signature", "live", _nosig, {},
         ["in the command list of the Capture this index was built from"],
         ["binaries"]),
        ("binary+appnote, the same command", "binary+appnote", _nosig, {},
         ["[in binaries; no app-note signature]"], ["running Capture"]),
        ("live, a documented name that is not in the list", "live", "GoneCommand",
         {}, ["was NOT in the command list of the Capture", "GoneCommand(alpha)"],
         ["binaries", "NOT a command in this build",
          "not a command name in this build"]),
        ("binary+appnote, the same name", "binary+appnote", "GoneCommand", {},
         ["absent from the shipped binaries", "GoneCommand(alpha)"],
         ["command list"]),
        ("appnote-only, a documented name", "appnote-only", "GoneCommand", _none,
         ["DOCUMENTED in the app note", "NOT CHECKED", "GoneCommand(alpha)",
          "info commands GoneCommand"],
         ["no symbol matching", "absent from", "not a command name"]),
        ("appnote-only, a name nobody documented", "appnote-only", "NoSuchName",
         _none, ["does NOT mean that the name is missing"], []),
        ("live, a method name that is not in the list", "live", "GoneClass::GetIt",
         {"dbMethods": {"GoneClass::GetIt": {"kind": "dbMethod"}}},
         ["the command list of the Capture this index was built from"],
         ["binaries"]),
        ("appnote-only, a method name", "appnote-only", "GoneClass::GetIt",
         dict(_none, dbMethods={"GoneClass::GetIt": {"kind": "dbMethod"}}),
         ["OBJECT form", "NOT CHECKED"], ["binaries"]),
        ("live, a name that is only there class-qualified", "live",
         "AddReferenceCount",
         {"userActions": {"AddReferenceCount": {"kind": "userAction"}}},
         ["Only CLASS-QUALIFIED names were in the list", _nosig],
         ["binaries", "It exists only"]),
        ("appnote-only without any app-note entry", "appnote-only", "DboSession",
         dict(_none, userActions={}, dbMethods={}),
         ["existence was NOT checked"], ["does not say where"]),
        ("appnote-only, a class name", "appnote-only", "DboSession", _none,
         ["class DboSession", "existence was NOT checked"],
         ["cross-checked", "this build's binaries"])):
    t = api_text(tag, pattern, **change)
    check(f"{what}: the answer names the source it has, and no other",
          all(s in t for s in yes) and not any(s in t for s in no), t[:700])

print("\nTEST 24: capture_status says what to do about the index and a silent bridge")
# The server reads the index once, so building it is not enough: both
# UNAVAILABLE messages have to say that a restart is needed.  And a silent
# bridge has three causes, not two: a script still running, a loop, a dialog.
_broken = os.path.join(_tmpdir, "broken.json")
with open(_broken, "w", encoding="utf-8") as fh:
    fh.write("{")


def status_of(server: str, **env) -> str:
    s = Server(server, **env)
    try:
        s.send({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": "capture_status", "arguments": {}}})
        return text_of(s.get(1, timeout=60) or {})
    finally:
        s.close()


for what, index in (("no api_index.json", None),
                    ("an unreadable api_index.json", _broken)):
    t = status_of(server_copy(index))
    part = t.partition("api index   :")[2].partition("lib helpers :")[0]
    check(f"{what}: UNAVAILABLE, and says to restart the MCP server",
          "UNAVAILABLE" in part and "restart this MCP server" in part,
          part or t[:300])
wsock, wport, _ = wedged_listener()
try:
    t = status_of(SERVER, CAPBRIDGE_PORT=str(wport))
finally:
    wsock.close()
check("a silent bridge: all three causes are named as looking the same",
      "all three (dialog, script still running, runaway loop) are identical"
      in t, t[:1500])

print("\nTEST 25: every text-mode subprocess call decodes with an errors= that "
      "cannot raise")
# Windows tools write their messages in the console code page. In Python's UTF-8
# mode (the default from 3.15) such text fails to decode, and with errors=
# missing or "strict" the reader thread dies and stdout comes back as None.
# Any of these keywords puts a call in text mode, not only text=, unless its value
# is a constant False or None.  A call counts when its name is one of subprocess's
# own, however it was imported (subprocess.run, sp.run, run), or when it has text=
# or universal_newlines= under any name.  Not seen: a function imported under
# another name that is only given encoding= or errors=, and keywords in **kw.
_TEXT_MODE = {"text", "universal_newlines", "encoding", "errors"}
_SPAWNS = {"run", "Popen", "check_output", "check_call", "call"}


def text_mode_calls(source: str) -> list:
    """(line, errors value) of every text-mode subprocess call in source."""
    out = []
    for n in ast.walk(ast.parse(source)):
        if not isinstance(n, ast.Call):
            continue
        f = n.func
        name = f.attr if isinstance(f, ast.Attribute) else \
            f.id if isinstance(f, ast.Name) else ""
        kws = {k.arg: k.value for k in n.keywords}
        on = {k for k, v in kws.items() if k in _TEXT_MODE
              and not (isinstance(v, ast.Constant) and v.value in (False, None))}
        if (name in _SPAWNS and on) or on & {"text", "universal_newlines"}:
            v = kws.get("errors")
            out.append((n.lineno,
                        v.value if isinstance(v, ast.Constant) else None))
    return out


_SAFE = ("replace", "backslashreplace")
_calls = text_mode_calls(open(SERVER, encoding="utf-8").read())
check("every text-mode subprocess call in mcp_server.py has errors='replace' "
      "or 'backslashreplace'",
      _calls and all(e in _SAFE for _, e in _calls), str(_calls))
# The scan itself, on the shapes that must not get through.
for what, src, want in (
        ("errors='strict'", 'subprocess.run(x, text=True, errors="strict")',
         [(1, "strict")]),
        ("encoding= without errors=", 'subprocess.run(x, encoding="utf-8")',
         [(1, None)]),
        ("errors= that is not a constant", 'subprocess.Popen(x, text=True, errors=e)',
         [(1, None)]),
        ("errors='replace'", 'subprocess.run(x, text=True, errors="replace")',
         [(1, "replace")]),
        ("a binary-mode call", 'subprocess.run(x, capture_output=True)', []),
        ("run imported by name", 'run(x, text=True)', [(1, None)]),
        ("call imported by name", 'call(x, encoding="utf-8")', [(1, None)]),
        ("an alias of the module", 'sp.run(x, text=True)', [(1, None)]),
        ("run imported under another name", 'go(x, text=True)', [(1, None)]),
        ("an alias of the module, with errors=",
         'sp.run(x, text=True, errors="replace")', [(1, "replace")]),
        ("text=False", 'subprocess.run(x, text=False)', []),
        ("every text keyword switched off",
         'subprocess.run(x, text=False, universal_newlines=False, encoding=None, '
         'errors=None)', []),
        ("text=False with an encoding, which is text mode",
         'subprocess.run(x, text=False, encoding="utf-8")', [(1, None)])):
    check(f"the scan reports {what} as {want}",
          text_mode_calls(src) == want, str(text_mode_calls(src)))

print("\nTEST 26: a CAPBRIDGE_PORT that is not a port falls back to 9925")
# The module is only imported: no server runs and nothing connects anywhere.
# U+00B2 (superscript two) is a digit to str.isdigit() and not to int().  The full
# width digits of a Chinese or Japanese input method are digits to both.  int()
# refuses a string of thousands of digits with a ValueError.
for value, want in (("\u00b2", "9925"), ("0", "9925"), ("70000", "9925"),
                    ("abc", "9925"), ("9" * 5000, "9925"),
                    ("\uff19\uff19\uff12\uff16", "9926"), ("19931", "19931")):
    res = subprocess.run(
        [PY, "-c", "import mcp_server as m; print('port', m.BRIDGE_PORT)"],
        cwd=os.path.dirname(SERVER), capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=60,
        env=child_env(CAPBRIDGE_PORT=value, CAPBRIDGE_NO_LAUNCH="1"))
    shown = ascii(value) if len(value) < 40 else f"{len(value)} digits"
    check(f"CAPBRIDGE_PORT={shown} -> {want}, and the server loads",
          res.returncode == 0 and f"port {want}" in res.stdout,
          ascii((res.stdout + res.stderr)[-300:]))

print()
print(f"PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
