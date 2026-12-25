---
id: hier
kind: view
title: ::ccbx::hier
summary: ::ccbx::hier
tags: view, ccbx
---

## Fields

depth path refdes designator value primitive

## Notes

Executable source: `capbridge_lib.tcl`, `proc ::ccbx::hier`. This module is the source of truth for the FIELD LIST and the prose; the Tcl itself stays in the library because it is shared machinery, and mock/modules_test.py fails if the two disagree.
