---
id: capture_api
order: 03
kind: tool
title: capture_api
summary: Look up a Capture Tcl command: does it exist in THIS build, what are its arguments, and (for a class name) its inheritance chain
tags: mcp-tool
---

## Description

Look up a Capture Tcl command: does it exist in THIS build, what are its arguments, and (for a class name) its inheritance chain. Use this instead of trusting memory or the app note alone -- the app note documents names that are NOT in the 17.2 binaries, and those are reported as such rather than answered with a signature. Existence comes from the shipped binaries cross-checked against the app note; argument names come from the app note only. Many commands are SWIG OVERLOAD SETS and every distinct overload is listed -- picking the wrong one is a common bug. Staticness is asserted only where the index records it; where it does not, both call forms and the one-line probe that settles them are printed instead of a guess. SWIG enum constants (IterDefs_*, *_SCALAR) are flagged as Tcl VARIABLES, and CIS-only names as needing a CIS session. THE DEFAULT LIVE CHECK WRITES GLOBALS: when the pattern matches a name exactly, the check runs at global level in the running Capture and overwrites the global Tcl variables r, n and v there; pass live=false to skip it. The index (api_index.json) does not ship with this repository; generate it locally first (see README).

## Schema

````json
{
  "type": "object",
  "properties": {
    "pattern": {
      "type": "string",
      "description": "Exact command/class name, or a substring."
    },
    "live": {
      "type": "boolean",
      "default": true,
      "description": "Also confirm existence in the running session (bounded at 3s; degrades to a note when the bridge is down)."
    }
  },
  "required": [
    "pattern"
  ]
}
````
