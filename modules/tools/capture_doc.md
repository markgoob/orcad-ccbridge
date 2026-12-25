---
id: capture_doc
order: 04
kind: tool
title: capture_doc
summary: Show the Cadence app note's own reference entry for one command: every overload, parameter types, return type, plus the surrounding manual text
tags: mcp-tool
---

## Description

Show the Cadence app note's own reference entry for one command: every overload, parameter types, return type, plus the surrounding manual text. This is the top of the authority ladder for SIGNATURES (it is the only source with argument names and types), but it is 16.3-era: the entry is prefixed with a loud warning when the name is documented here yet absent from this build's binaries, and names the class-qualified form when that is what actually exists. It needs TWO local files, neither of which ships with this repository: the app note itself, and an api_index.json built from it, which is where entries and line numbers are looked up. Without that index the answer is 'has no app-note entry' even for a documented name. Set both up first and restart the MCP server afterwards (see README). The reply quotes the manual's own text.

## Schema

````json
{
  "type": "object",
  "properties": {
    "name": {
      "type": "string"
    }
  },
  "required": [
    "name"
  ]
}
````
