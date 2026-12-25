---
id: capture_eval
order: 00
kind: tool
title: capture_eval
summary: Evaluate arbitrary Tcl inside the running OrCAD Capture CIS session and return its value
tags: mcp-tool
---

## Description

Evaluate arbitrary Tcl inside the running OrCAD Capture CIS session and return its value. This is the raw channel: both the user-action command layer (PlaceWire, SelectObject) and the Dbo* database API are reachable. Prefer capture_inspect for reading the design -- it wraps the CString/CPoint marshalling and the iterator destructors that are easy to get wrong. READ capture_cookbook topic='basics' BEFORE writing any loop: a non-terminating iterator wedges Capture's single main thread PERMANENTLY, with no timeout, no cancel and no recovery through this bridge. That is not theoretical -- it happened on 2026-07-31. A script that is merely slow looks the same from here and answers once it finishes. A MODAL DIALOG blocks the bridge the same way and looks identical (the call just times out), but is NOT the same problem: it clears in seconds from outside the process -- find the visible #32770 window owned by Capture, then PostMessage BM_CLICK (0x00F5) to its button, or WM_COMMAND with IDOK (1) / IDCANCEL (2) to the dialog (live 2026-08-01: the bridge answered again 15 ms later). Read the dialog and ask the user before pressing anything: a button press can discard unsaved work. capture_status reports whether one is up; if none is, wait and check again before concluding that it is a loop, and leave the decision to end the process to the user. `Open` IS A FILE OPEN, not a way to reach a page: it resolves its argument as a filesystem path relative to cwd, so `Open {/SCHEMATIC1/PAGE1}` answers with a modal `ERROR(ORCAP-19005): c:\SCHEMATIC1\PAGE1 was not found.` -- and every failed attempt costs another dialog. Error line numbers are accurate (no wrapper offset). UNFILTERED except for one thing: a script with `exit`/`Exit` in command position (or handed straight to eval/catch/uplevel/after/namespace eval) is refused, because that ends Capture.exe and the user's unsaved work with it. That scan is an ACCIDENT GUARD over text, not a boundary -- one indirection (`set c exit; $c`) defeats it and always will. Everything else -- including the modal dialogs capture_command refuses -- will be sent as written.

## Schema

````json
{
  "type": "object",
  "properties": {
    "code": {
      "type": "string",
      "description": "Tcl script."
    },
    "timeout": {
      "type": "number",
      "default": 30,
      "description": "Seconds, clamped to 3..600. The floor clears the ~2 s a refused connection takes to report, which would otherwise be misdiagnosed as a wedged Capture."
    }
  },
  "required": [
    "code"
  ]
}
````
