---
id: capture_cookbook
order: 06
kind: tool
title: capture_cookbook
summary: Curated, provenance-tagged recipes and the traps behind them
tags: mcp-tool
---

## Description

Curated, provenance-tagged recipes and the traps behind them. READ topic='basics' BEFORE writing any Tcl that loops or touches the database -- it covers the two incompatible iterator termination idioms, the CString out-parameter contract, the un-GC'd C++ allocations, and the fact that there is NO execution watchdog. Every recipe states whether it was verified against the live session, only against a stubbed interpreter, or not at all.

## Schema

````json
{
  "type": "object",
  "properties": {
    "topic": {
      "type": "string",
      "description": "Topic slug; omit to list."
    }
  }
}
````
