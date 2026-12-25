---
id: pages
kind: view
title: ::ccbx::pages
summary: ::ccbx::pages
tags: view, ccbx
---

## Fields

schematic page

## Notes

Executable source: `capbridge_lib.tcl`, `proc ::ccbx::pages`. This module is the source of truth for the FIELD LIST and the prose; the Tcl itself stays in the library because it is shared machinery, and mock/modules_test.py fails if the two disagree.
