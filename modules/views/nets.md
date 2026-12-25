---
id: nets
kind: view
title: ::ccbx::nets
summary: ::ccbx::nets
tags: view, ccbx
---

## Fields

name id global

## Notes

Executable source: `capbridge_lib.tcl`, `proc ::ccbx::nets`. This module is the source of truth for the FIELD LIST and the prose; the Tcl itself stays in the library because it is shared machinery, and mock/modules_test.py fails if the two disagree.
