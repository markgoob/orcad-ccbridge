---
id: capture_status
order: 02
kind: tool
title: capture_status
summary: Triage: is Capture running, is its main thread responding, is the bridge answering, IS A MODAL DIALOG UP, is a schematic view active, are the local in
tags: mcp-tool
---

## Description

Triage: is Capture running, is its main thread responding, is the bridge answering, IS A MODAL DIALOG UP, is a schematic view active, are the local indexes present. Call this FIRST whenever anything misbehaves. Uses a bounded round trip, because a successful TCP connect proves nothing -- a wedged Capture still accepts connections in ~15 ms and never replies, so this distinguishes 'wedged' from 'not listening'. THREE causes of silence are IDENTICAL on the socket: a modal dialog (clears in seconds from outside the process), a script that is still running (answers when it finishes), and a runaway Tcl loop (unrecoverable). When no reply comes back the bridge line reads `WEDGED or DIALOG --`, whichever of the three it is. With a dialog up it can also read `BUSY`, because the request that opened the dialog is still running and a later one may be refused; if `BUSY` does not go away, stop resending and use capture_dialog to see whether a dialog is up. The dialogs line picks out the first cause; with no dialog up, only time separates the other two, so wait and call this again. Ending the process discards every unsaved change and is the user's decision. The schem view line answers the precondition every capture_command user action needs. Read-only: it lists windows, it never clicks one.

## Schema

````json
{
  "type": "object",
  "properties": {}
}
````
