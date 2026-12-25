---
id: netparts
kind: view
title: ::ccbx::netparts
summary: ::ccbx::netparts
tags: view, ccbx
---

## Fields

tally: net footprint value parts pins pages | parts: net schematic page refdes value footprint pins_on_net

## Notes

Executable source: `capbridge_lib.tcl`, `proc ::ccbx::netparts`. This module is the source of truth for the FIELD LIST and the prose; the Tcl itself stays in the library because it is shared machinery, and mock/modules_test.py fails if the two disagree.
