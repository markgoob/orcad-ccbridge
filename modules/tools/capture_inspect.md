---
id: capture_inspect
order: 07
kind: tool
title: capture_inspect
summary: Read the open design without hand-writing marshalling
tags: mcp-tool
---

## Description

Read the open design without hand-writing marshalling. Wraps the CString out-parameter dance, CPoint decoding, the correct (and differing) iterator termination tests, and the exact typed destructor each iterator needs -- and caps every loop so a malformed traversal returns a truncated answer. THE CAP COUNTS ITERATOR ADVANCES, NOT TIME, AND DOES NOT GUARANTEE THAT CAPTURE STAYS RESPONSIVE: once (live 2026-11-17) what='pins' left Capture's main thread stuck for more than 5 minutes and the process had to be ended, which loses every unsaved change. Have the user save the design before running it. Start with what='summary': it is safe with only the Start Page open and tells you whether a design is loaded at all, which every other view depends on. Read-only: never modifies or saves. Every call ends by freeing ALL DboTclHelper allocations in the interpreter, so CStrings and CPoints your own scripts still hold become invalid. VERIFIED LIVE 2026-08-01 against a real design: summary, designs, libs, schematics, pages, parts, pins, wires. NOT yet exercised live: nets, hier, selection, props -- and ports has been used live only on 2026-11-17 (see the cookbook topic multisection); all five are implemented, but an odd answer from any of them may be a bug in the view rather than a fact about the design. CAVEAT ON THAT LIVE RUN, same discipline as the destructor exoneration in this file: the run above happened BEFORE two later changes, and neither has been exercised live. FIX 2 added the `occurrences` column to what='parts', and FIX 3 rerouted every iterator advance in what='parts', what='pins' and what='wires' through the DboState-checking helper. So those three views are live-proven in their PRE-FIX shape only; what is unproven in them is specifically the new column and the new failed-vs-empty distinction, not the rows themselves. Re-run them first on the next live session. PROVENANCE, because this tool has twice shipped a structural argument wearing a live label: 'verified live' above means a human ran it against a real open design. Everything attributed below to the SIGNATURE SURFACE was read out of api_index.json, which is built from this install's binaries plus the app note and carries liveVerified=false. The two are not interchangeable. what='ports' is the ONLY view that reads a net symbol (DboPort / DboGlobal / DboOffPageConnector). Use it whenever a connection LOOKS right on screen but behaves as though it is not, and read its two rules literally. FIRST: origin and hot spot are DIFFERENT POINTS. `origin_x/origin_y` is GetLocation -- what PlacePort positions -- and `hot_x/hot_y` is GetOffsetHotSpot, the point that must actually touch the wire. `hot_dx/hot_dy` is their difference, MEASURED PER SYMBOL by reading both, never assumed: to land the hot spot on (X,Y) place the origin at (X - hot_dx, Y - hot_dy). It was +0.30/+0.10 inch for one CAPSYM PORTRIGHT-R on one day; do not carry that number to another symbol. All coordinates are DATABASE HUNDREDTHS of an inch while PlacePort takes INCHES. SECOND: ATTACHMENT IS `attached`, NEVER `net`. A FLOATING port reports ITS OWN NAME as its net name, so the `net` column reads exactly like a connected one -- that is what fooled a whole investigation. `attached` comes from GetWire/GetNet and is one of: wire (on a wire), net (on a net but not a wire), NO (floating -- the bug), or unknown (the getters did not answer, which is NOT the same as floating). The two columns are deliberately adjacent; read them together. Power and ground are NOT distinguished at page level -- both are DboGlobal, so `kind` is port/global/offpage and `srcsym` is what tells VCC from GND. DERIVED FROM THE SIGNATURE SURFACE. KNOWN RISK, UNMEASURED, AND IT LANDS ON THIS VIEW HARDEST. One DboState is shared across a whole call and the library assumes every Dbo* call overwrites it. If this build instead leaves a not-OK value behind, the FIRST failure poisons the state and every later NULL-returning getter reads as 'did not answer' -- so NO, the one answer this view exists to produce, collapses into unknown from that point on. It stays LOUD (the reply is degraded and a note names each affected symbol) and a symbol whose getter returns a real wire object is unaffected, so the shape to watch for is: one genuine failure, then every later port reading unknown and none reading NO. That was reproduced offline against a deliberately sticky stub; whether the real API behaves this way is NOT KNOWN. If you see that shape, do NOT conclude the design has no floating ports -- say so, because it can mean that the state is sticky, in which case ::ccbx::next has to reset it before each call instead of trusting the callee. what='parts' carries an `occurrences` column and what='hier' carries a `designator` column, both for one unresolved question: capture_inspect reads the INSTANCE level throughout, and an instance-level refdes cannot be right for both occurrences of a block placed twice. GetDesignator/SetDesignator exist on exactly three classes out of 372 (DboDevice, DboPackage, DboInstOccurrence) and on NONE of DboPartInst / DboPlacedInst / DboDrawnInst, and DboRefDesManager exposes GetInstanceRefDesMap() and GetOccRefDesMap() separately. THIS IS A SIGNATURE-SURFACE ARGUMENT, NOT A MEASUREMENT -- the live fixture that would have produced a concrete differing pair of values was attempted on 2026-08-01 and never reached, because the session crashed first. So: when `occurrences` reads greater than 1, treat the `refdes` on that row as ONE of possibly several answers, and read what='hier', where the occurrence-level `designator` is actually reachable. When it reads 1 there is no ambiguity to worry about. An empty `occurrences` cell means the getter failed, and the reply will be flagged degraded and say so. '0 rows' AND 'the call failed' ARE NOW DIFFERENT ANSWERS. Every object iterator reads the DboState it passes, so an advance that returns nothing while that state reports failure is no longer reported as an empty design: if it happens on the view's own driving iterator before any row exists the call ERRORS and says 'I COULD NOT LOOK', and if it happens once rows exist the answer is `degraded` with a note naming where the walk stopped. A `truncated` answer is a third and separate thing -- the iteration budget ran out, nothing failed. So an empty `ok` table is meant to be a real statement that the design has none of that object -- but read the next sentence before you rely on it. THIS IS DERIVED FROM THE SIGNATURE SURFACE, NOT MEASURED, and it rests on one unverified assumption recorded in capbridge_lib.tcl at ::ccbx::next: that a failing Dbo* call writes ITS OWN not-OK outcome into the DboState it is handed. If this build instead leaves the state OK on failure, a failed advance is still indistinguishable from an exhausted one and an empty `ok` table would again be able to mean 'I could not look'. The assumption was chosen so that being wrong is LOUD -- a stale not-OK value produces a false degrade, which is recoverable -- but it has not been confirmed against a live session. Until it is, treat an empty `ok` table as a strong claim rather than a guarantee, and confirm an unexpected empty with what='summary'. In what='summary' the `active_design` row is the RAW DboSession::GetActiveDesign result, and NULL there does NOT mean no design is open: GetActiveDesign tracks the project-manager window, so it returns NULL whenever a schematic page is the active window -- the normal working state. Read `open_design` and `active_pm_design` instead (measured live: active_design NULL, open_design TEST.DSN, schematic_view_active 1, all at once). Every other view works around this by falling back to GetActivePMDesign and then to the session's first open design. The fallback to GetActivePMDesign is SILENT and status stays `ok` -- that is the ordinary case, not a problem. A `degraded` note is raised only when BOTH lookups returned NULL and the rows had to come from an open design the session picked. READ THAT NOTE LITERALLY, because the two wordings differ: with exactly ONE design open it names only GetActiveDesign -- 'GetActiveDesign returned NULL (it tracks the project-manager window, so it does that whenever a schematic page is the active window); fell back to the single open design' -- and it does NOT mention GetActivePMDesign even though that returned NULL too, so do not read its silence as GetActivePMDesign having succeeded. With MORE THAN ONE design open the note names both lookups and says the rows are from the FIRST one, which is a guess. The helper library is pushed into the session ONCE (guarded by a hash of its text), not on every call. Measured live 2026-08-01, 20 calls per round, 4 rounds each: under per-call pushing THIS TOOL leaked 0.18 MB per request, and the control that pushed the library and then touched no Capture API at all leaked MORE, 0.26-0.31 MB per request -- the cost tracked the push, not the Dbo* work. With the guard in place capture_inspect measured 0.000 MB/call. Only the first call after a Capture restart or a library edit pays the extra round trip.

## Schema

````json
{
  "type": "object",
  "properties": {
    "what": {
      "type": "string",
      "enum": [
        "designs",
        "hier",
        "libs",
        "nets",
        "pages",
        "parts",
        "pins",
        "ports",
        "props",
        "schematics",
        "selection",
        "summary",
        "wires"
      ],
      "default": "summary",
      "description": "summary=session+design state (start here); parts=refdes/value/footprint/xy+occurrence count; pins=with net names; wires=endpoints+scalar/bus+aliases; ports=hierarchical ports, power/ground globals and off-page connectors, with origin vs hot spot and whether each is REALLY attached (the only view that can show a floating port); nets=flat nets; hier=occurrence tree, incl. the occurrence-level designator; selection/props=current GUI selection."
    },
    "max_rows": {
      "type": "number",
      "default": 100,
      "description": "Rows to print, clamped to 1..400."
    },
    "max_iter": {
      "type": "number",
      "default": 5000,
      "description": "ONE SHARED iteration budget for the whole request -- every loop at every nesting level spends from the same counter, so it is NOT a separate cap for each loop. Clamped to 1..50,000. It bounds iterator ADVANCES, not time, and the work runs on Capture's single UI thread with no way to cancel it once started, so a large value is a frozen Capture for as long as it takes. Raise it only after a 'truncated' answer, and prefer narrowing the query."
    },
    "timeout": {
      "type": "number",
      "default": 60,
      "description": "Seconds, clamped to 3..600. The floor is not 1: a refused connection takes ~2 s to report on Windows loopback, and a shorter timeout gets misdiagnosed as a wedged Capture when nothing is listening at all."
    }
  }
}
````
