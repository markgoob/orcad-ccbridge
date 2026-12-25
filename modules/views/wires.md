---
id: wires
kind: view
title: ::ccbx::wires
summary: ::ccbx::wires
tags: view, ccbx
---

## Fields

schematic page kind net x1 y1 x2 y2 aliases

## Notes

Executable source: `capbridge_lib.tcl`, `proc ::ccbx::wires`. This module is the source of truth for the FIELD LIST and the prose; the Tcl itself stays in the library because it is shared machinery, and mock/modules_test.py fails if the two disagree.
