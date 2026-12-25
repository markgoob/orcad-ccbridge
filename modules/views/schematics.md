---
id: schematics
kind: view
title: ::ccbx::schematics
summary: ::ccbx::schematics
tags: view, ccbx
---

## Fields

schematic pages

## Notes

Executable source: `capbridge_lib.tcl`, `proc ::ccbx::schematics`. This module is the source of truth for the FIELD LIST and the prose; the Tcl itself stays in the library because it is shared machinery, and mock/modules_test.py fails if the two disagree.
