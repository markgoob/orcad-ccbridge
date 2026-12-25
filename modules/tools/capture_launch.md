---
id: capture_launch
order: 09
kind: tool
title: capture_launch
summary: Start OrCAD Capture when nothing is running, choosing the install that actually carries the bridge autoload shim
tags: mcp-tool
---

## Description

WARNING: this tool acts on the real machine -- it starts an OrCAD Capture process, and it also runs automatically when a bridge tool finds no Capture running (set CAPBRIDGE_NO_LAUNCH=1 to stop that).
Start OrCAD Capture when no Capture process is running, and wait until the bridge actually answers. WHICH INSTALL IS NOT A DETAIL, and this is the whole reason the tool exists rather than being a one-line Popen. Measured 2026-08-31 on a machine with TWO installs (17.2 and 17.4) where the autoload shim capbridgeInit.tcl that starts the bridge was installed in 17.2 ONLY. Launching 17.4 gives a Capture that opens normally, looks completely healthy, and never answers the bridge; that failure reads as "the bridge is broken" when it is really "the wrong Capture is running". So only installs carrying the shim are candidates, and if more than one qualifies this REFUSES and lists them rather than guessing which one you meant -- pass `release` (e.g. "17.2") to name one. Capture.exe lives at <install>\tools\bin\Capture.exe, NOT under tools\capture. DOES NOT START A SECOND INSTANCE WHEN IT SEES ONE: if Capture is already running this reports its PID and the bridge state and does nothing else, because a Capture that is running but not answering is still running a script, stuck in a loop that never ends, or sitting behind a modal dialog, and starting another one fixes none of these while leaving the user with two Captures. This is not guaranteed between processes: the check and the start are two steps with no lock that other processes honour, so two MCP servers called at almost the same moment can each start one. Use capture_dialog to see whether a dialog is up; if none is, wait and check again with capture_status. The wait is long by default (120 s) because Capture takes tens of seconds to reach the point where the autoload hook has run -- the caller's usual short timeout is the wrong budget entirely, and a launch reported as failed while Capture is still starting is worse than no answer. If Capture comes up but the bridge stays silent, the message names the shim path to check and the autoload.log it writes. This tool also runs AUTOMATICALLY, without being called, whenever a tool that needs the bridge finds no Capture process at all; that auto-launch is refused on any port but the default (so the offline test suite can never start a real Capture) and is disabled entirely by setting CAPBRIDGE_NO_LAUNCH=1. capture_status deliberately does NOT trigger it: read-only triage that changes the state it is reporting on is not triage.

## Schema

````json
{
  "type": "object",
  "properties": {
    "release": {
      "type": "string",
      "description": "Release to launch, e.g. \"17.2\". Only needed when more than one install carries the shim; a release with no shim-carrying install is refused rather than substituted."
    },
    "wait_s": {
      "type": "number",
      "default": 120,
      "description": "Seconds to wait for the bridge to answer after starting. Capture needs tens of seconds before the autoload hook has run."
    }
  }
}
````
