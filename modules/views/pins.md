---
id: pins
kind: view
title: ::ccbx::pins
summary: ::ccbx::pins
tags: view, ccbx
---

## Fields

schematic page refdes pinname pinnumber pintype net x y

## Notes

Executable source: `capbridge_lib.tcl`, `proc ::ccbx::pins`. This module is the source of truth for the FIELD LIST and the prose; the Tcl itself stays in the library because it is shared machinery, and mock/modules_test.py fails if the two disagree.
