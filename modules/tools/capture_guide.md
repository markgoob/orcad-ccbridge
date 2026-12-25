---
id: capture_guide
order: 05
kind: tool
title: capture_guide
summary: Retrieve a prose section of the Cadence 'OrCAD Capture TCL/Tk Extensions' app note by heading (the scripting model, the database API tutorial, the wor
tags: mcp-tool
---

## Description

Retrieve a prose section of the Cadence 'OrCAD Capture TCL/Tk Extensions' app note by heading (the scripting model, the database API tutorial, the worked example chapters, the Communication Server chapter). Call with no argument to list sections. Use when the terse capture_doc entry is not enough. The app note does not ship with this repository; place a local copy first (see README). The reply quotes the manual's own text.

## Schema

````json
{
  "type": "object",
  "properties": {
    "name": {
      "type": "string",
      "description": "Section heading or substring."
    }
  }
}
````
