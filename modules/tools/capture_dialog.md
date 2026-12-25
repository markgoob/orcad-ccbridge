---
id: capture_dialog
order: 10
kind: tool
title: capture_dialog
summary: Read what a modal dialog blocking the bridge actually SAYS, and dismiss it only by naming its button
tags: mcp-tool
---

## Description

WARNING: action='dismiss' presses a real button in the user's running Capture, and what that button does (save, overwrite, discard) cannot be undone from here.
Read the modal dialogs that block the bridge, INCLUDING THEIR MESSAGE TEXT, and dismiss one only by naming the button to press. WHY THIS IS SEPARATE FROM capture_status: a modal dialog, a script that is still running and a runaway Tcl loop all make Capture stop answering, they are indistinguishable on the socket (connect succeeds and no reply comes; a later request may instead be refused with BUSY), and they need different responses -- the dialog is a ten-second fix from outside the process, the slow script only needs time, and the loop means the session is gone. capture_status can already tell you a dialog is UP, because it walks the window list for a visible #32770 owned by Capture. What it cannot tell you is what the dialog SAYS: an OrCAD error dialog is titled just "OrCAD Capture" and carries the actual complaint -- "ERROR(ORCAP-19005): c:\SCHEMATIC1\PAGE1 was not found." -- in a child STATIC control that a title-only probe never reads. That gap matters because it is exactly the difference between a harmless notice and a confirmation that is about to overwrite or delete something, and therefore between a dialog that is safe to dismiss and one that is not. action='read' (the default) returns every visible dialog owned by Capture with its title, its full static text, and every button with its hwnd; it is strictly read-only and posts nothing. When Capture has no dialog up, or its process cannot be identified, it returns every visible dialog on the desktop instead, including those of OTHER programs, so their titles and text end up in the reply. action='dismiss' requires BOTH `hwnd` (which dialog -- more than one can be up and they are not interchangeable) and `button` (which button, matched exactly after stripping the Windows accelerator ampersand). An ambiguous or unmatched label is REFUSED with the dialog's text attached rather than resolved by guessing, because "OK" versus "OK to All" is the difference between one action and every action. There is no default button and no dismiss-the-only-dialog shortcut: pressing a button in a window nobody has read is the blind confirmation this codebase refuses everywhere else, and reading the text first is what earns the right to press it. ONE CALL CAN PRESS TWICE: if the dialog is still there 1.5 seconds after the click, the same button's command is sent to it once more, so a slow dialog, or one that does not close on that button, can get it twice. Hidden and disabled buttons are not filtered out. After a click it re-enumerates and reports whether the dialog is really gone, since dismissing one OrCAD dialog frequently opens the next. If Capture has no dialog up and the bridge is still silent, either a script is still running or previously submitted Tcl is in a non-terminating loop, which has no server-side timeout, no cancel channel, and no recovery through this bridge. They cannot be told apart from outside: wait, then check again with capture_status, and leave the decision to end the process to the user, because that discards every unsaved change.

## Schema

````json
{
  "type": "object",
  "properties": {
    "action": {
      "type": "string",
      "enum": [
        "read",
        "dismiss"
      ],
      "default": "read",
      "description": "read = list every visible dialog with its message text and buttons (read-only). dismiss = press one named button on one named dialog."
    },
    "hwnd": {
      "type": "integer",
      "description": "Which dialog to dismiss, from a prior action='read'. Required for dismiss; there is no 'the dialog'."
    },
    "button": {
      "type": "string",
      "description": "Exact button label to press, e.g. \"OK\" or \"Cancel\". Required for dismiss. Matched case-insensitively after stripping '&'; ambiguous matches are refused."
    }
  }
}
````
