---
id: capture_netparts
order: 08
kind: tool
title: capture_netparts
summary: ANSWER 'how many <footprint> parts sit on net <name>' -- and any other filtered net-to-part question -- against the open design
tags: mcp-tool
---

## Description

ANSWER 'how many <footprint> parts sit on net <name>' -- and any other filtered net-to-part question -- against the open design. Walks schematics/pages/parts/pins like capture_inspect what=pins, but FILTERS DURING THE WALK and returns the count instead of making you count rows. Use this instead of what=pins whenever the question names a net, a footprint, a value or a refdes.
WHY NOT what=pins: it emits one row per pin of every part on every page. Measured live 2026-08-03 on a large user design (about a hundred pages, a few thousand part instances, connectors with hundreds of pins EACH), that question is roughly two hundred thousand rows -- it blows the row cap and the iteration budget long before the answer appears, and what comes back is a truncated table that LOOKS like an answer.
FILTER ORDER IS THE POINT: page, then refdes/value/footprint on the placed instance, and only then net -- the one filter that needs a pin. Naming ANY part-level filter means the walk never opens a pin iterator on a connector with hundreds of pins. Naming ONLY net= has no such shortcut and must read every pin in the design; that is bounded by max_iter, but it is slow and it freezes Capture's UI thread while it runs, so prefer to give a footprint or value too. The reply says in a note when the walk had no part-level filter.
COUNTING RULE: a part is counted ONCE per net it touches, however many pins land there -- a decoupling cap with both pads on one rail is one cap. The pin count is reported separately so the two never get conflated. Pins whose net name is EMPTY (unconnected) are skipped and counted in a note; without that, the default net=* would sweep every floating pin into the answer, because Tcl's `string match * ""` is true.
ALL FILTERS ARE GLOBS (`*`, `?`, `[a-z]`), CASE-INSENSITIVE, and default to `*`. They are forwarded as quoted Tcl literals, so a pattern cannot inject script. The filters actually used are echoed back in a note -- read it, because a count only means something next to the question it answered.
Read the `#status` line the same way as capture_inspect: `truncated` means the budget ran out and THE COUNT IS A FLOOR, not the answer; `degraded` means a part or a pin iterator failed and that part is missing from the counts, which also reads as a number that is too small. Neither is a complete answer.

## Schema

````json
{
  "type": "object",
  "properties": {
    "net": {
      "type": "string",
      "default": "*",
      "description": "Net-name glob, e.g. 'VDD_CORE' or '*VDD*'. This is the only filter that requires reading pins, so it is applied last."
    },
    "footprint": {
      "type": "string",
      "default": "*",
      "description": "PCB Footprint glob, e.g. 'C0201' or 'C0*'. Cheapest useful narrowing: it is tested before the part's pins are read at all."
    },
    "value": {
      "type": "string",
      "default": "*",
      "description": "Part Value glob, e.g. '0.1u*'."
    },
    "refdes": {
      "type": "string",
      "default": "*",
      "description": "Reference-designator glob, e.g. 'C1*'."
    },
    "page": {
      "type": "string",
      "default": "*",
      "description": "Page-name glob. The cheapest filter of all -- it skips a page's entire part iterator rather than its rows."
    },
    "mode": {
      "type": "string",
      "enum": [
        "tally",
        "parts"
      ],
      "default": "tally",
      "description": "tally = one row per net x footprint x value with columns net/footprint/value/parts/pins/pages; this IS the count and it stays inside the row cap. parts = one row per part-on-net (net/schematic/page/refdes/value/footprint/pins_on_net), the evidence behind the tally."
    },
    "max_rows": {
      "type": "number",
      "default": 100,
      "description": "Rows to print, clamped to 1..400."
    },
    "max_iter": {
      "type": "number",
      "default": 50000,
      "description": "ONE SHARED iteration budget for the whole request, spent by every loop at every level. Clamped to 1..50,000, and unlike capture_inspect it DEFAULTS to the cap, because this view is meant to sweep a whole design and a truncated count reads as a smaller true count. If the answer still says `truncated`, narrow the filters rather than raising this -- there is nothing left to raise it to."
    },
    "timeout": {
      "type": "number",
      "default": 120,
      "description": "Seconds, clamped to 3..600. Higher default than capture_inspect: a full-design walk on a real board takes longer than a single-page view, and Capture's UI thread is blocked for the duration."
    }
  }
}
````
