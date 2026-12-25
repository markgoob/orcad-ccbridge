---
id: designs
kind: view
title: ::ccbx::designs
summary: ::ccbx::designs
tags: view, ccbx
---

## Fields

name

## Notes

Executable source: `capbridge_lib.tcl`, `proc ::ccbx::designs`. This module is the source of truth for the FIELD LIST and the prose; the Tcl itself stays in the library because it is shared machinery, and mock/modules_test.py fails if the two disagree.
