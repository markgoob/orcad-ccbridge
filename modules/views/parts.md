---
id: parts
kind: view
title: ::ccbx::parts
summary: ::ccbx::parts
tags: view, ccbx
---

## Fields

schematic page refdes value footprint srclib srcpart x y rot occurrences

## Notes

Executable source: `capbridge_lib.tcl`, `proc ::ccbx::parts`. This module is the source of truth for the FIELD LIST and the prose; the Tcl itself stays in the library because it is shared machinery, and mock/modules_test.py fails if the two disagree.
