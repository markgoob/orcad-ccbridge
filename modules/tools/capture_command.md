---
id: capture_command
order: 01
kind: tool
title: capture_command
summary: Run a single user-action (GUI-layer) command such as 'PlaceWire 4.0 1.0 6.0 1.0' or 'ZoomAll'
tags: mcp-tool
---

## Description

Run a single user-action (GUI-layer) command such as 'PlaceWire 4.0 1.0 6.0 1.0' or 'ZoomAll'. Checks IsSchematicViewActive first and explains the failure instead of letting you hit a bare `RuntimeError Command Requires SchematicView` -- with only the Start Page open, the whole Place*/Select* family fails that way. PRECONDITION, AND OPENING A PROJECT DOES NOT SATISFY IT (live 2026-08-01): IsSchematicViewActive must be 1, which means a schematic PAGE must be the active MDI child. Opening a .opj opens the page but leaves the Start Page active, so this stays 0; the page has to be MDI-activated (WM_MDIACTIVATE 0x0222 to the MDIClient with the page's child hwnd as wParam). capture_status reports the current value. capture_inspect and the Dbo* API need no view at all. COORDINATES ARE ASYMMETRIC (live 2026-08-01): user actions take INCHES, the database reads back HUNDREDTHS of an inch. `PlaceWire 4.00 1.00 6.00 1.00` comes back as x1=400 y1=100 x2=600 y2=100. PlacePart's DEVICE argument must be READ FROM THE LIBRARY, never guessed -- a wrong name gives `ERROR(ORCAP-1687): Macro Player. Unable to place object.` in a modal dialog. A single-device package's device name is the EMPTY string, so an empty argument is often correct. Read it from a library opened with GetLib in a PRIVATE session, after checking that the file exists (a path that does not exist can end Capture; see the cookbook topic lib), with `$lLib NewPackagesIter` -> NextPackage -> `$lP GetName <CString out-param>`, and `$lP NewDevicesIter` -> NextDevice (NewCellsIter does NOT exist on DboPackage; NewDevicesIter and NewPartsIter do). Verified end to end 2026-08-01: PlacePart 8.00 1.00 {C:\Cadence\SPB_17.2\tools\capture\library\Discrete.olb} {THERMISTOR} {} {FALSE}. `Open` IS A FILE OPEN, AND IT IS ON THIS TOOL'S ALLOW-LIST -- it is one of the app note's user actions, so it is NOT refused here and there is no warning at the point of use except this one. It is not a way to reach a page: it resolves its argument as a filesystem path relative to cwd, so `Open {/SCHEMATIC1/PAGE1}` is sent as written and answers with a modal `ERROR(ORCAP-19005): c:\SCHEMATIC1\PAGE1 was not found.` that blocks the bridge until somebody clears it -- and every retry costs another dialog. To reach a page use `OPage <schematic> {page}`, which opens it and makes it the active view (live 2026-08-03); it needs a project (.opj) to be open, and with no view active yet it needs require_view=false here, or capture_eval. It works on the ACTIVE project-manager design: if another open project has a page of the same name it opens that one without an error and later Place* commands draw there, so compare the design name from GetActivePMDesign with the one you mean before drawing. The other way is to MDI-activate the page (see the precondition above). PLACE* NET SYMBOLS TAKE THE SYMBOL ORIGIN, NOT THE CONNECTION POINT (live 2026-08-01). PlacePort/PlaceGround/PlacePower/PlaceOffPage position the symbol; what must coincide with the wire is the HOT SPOT, and it is offset -- measured (+0.30, +0.10) inches for CAPSYM PORTRIGHT-R. Placing a port at a wire endpoint's own coordinates therefore leaves it FLOATING while LOOKING attached, and a human spots that on screen before any tool does. To land the hot spot on (X,Y), place at (X-0.30, Y-0.10) for that symbol -- but the offset is per-symbol geometry, so the reliable move is to place, read it back with DboNetSymbolInstance_sGetHotSpotX/Y $obj $status, and correct. The hot spot may sit on a wire END or MID-WIRE (mid-wire splits the segment; electrically identical, both verified). Fixing one already placed does NOT need a delete: $port SetLocation [DboTclHelper_sMakeCPoint <x> <y>] really does establish the connection -- GetWire then returns a DboWire and the net takes the port's name. CHECKING CONNECTIVITY NEEDS THE STATUS ARGUMENT: $port GetWire $status and $port GetNet $status. Omitting it raises a SWIG arity error that a catch will swallow, which makes EVERY object look NULL -- including ones that are demonstrably connected. Judge attachment by GetWire/GetNet, never by the net NAME: a floating port's net name is its own name, which reads as if something is there. A FAILED user action can leave a MODAL DIALOG up, which blocks the whole bridge -- the request that opened it gets no reply, and later calls get no reply or `capbridge: BUSY`. That is recoverable in seconds from outside the process (a visible #32770 window owned by Capture; PostMessage BM_CLICK 0x00F5 to its button, or WM_COMMAND IDOK 1 / IDCANCEL 2 to the dialog; read it and ask the user before pressing anything, because a button press can discard unsaved work), and capture_status tells you whether one is up. SENDS ONLY THE APP NOTE'S USER ACTIONS: the command word is checked against the api_index.json list of user actions (which is empty, so that everything is refused, when the index is missing or was built without the app note) and anything else is refused, INCLUDING every Tcl builtin -- so `eval`, `catch`, `if`, `after`, `uplevel` and `namespace` are not command words this tool will send. That is what makes the verb that was checked the verb that runs; without it `eval exit` slipped past every refusal below and ended Capture. Use capture_eval for Tcl control flow, Dbo* database calls and the app note's CIS commands. EXACTLY ONE command: `;`, newlines and `[...]` are refused, because they would smuggle a second command past the checks below. Refuses Exit/exit (ends Capture), every *WithDialog action plus ShowDialog/AskUserInput/capDisplayMessageBox/capNewProject/capOpenProject/capNewDesign/capOpenDesign (a modal dialog on an unwatched Capture blocks the bridge until somebody dismisses it, and the abandoned request then runs, so a retry stacks a second dialog), and capMoveMouseAndClick/TclSendKeys (blind synthesised input). capSaveCompleteProject is NOT refused, and it writes to disk. These refusals are an ACCIDENT GUARD, not a security boundary: capture_eval sends arbitrary Tcl by design and the bridge port is reachable, unauthenticated, by any local process under any Windows account. A permitted user action can still reach outside Capture (Shell, TclScript).

## Schema

````json
{
  "type": "object",
  "properties": {
    "command": {
      "type": "string",
      "description": "One command word plus arguments."
    },
    "require_view": {
      "type": "boolean",
      "default": true,
      "description": "Check for an active schematic view first."
    },
    "timeout": {
      "type": "number",
      "default": 30,
      "description": "Seconds, clamped to 3..600; also bounds the view precheck. The floor clears the ~2 s a refused connection takes to report, which would otherwise be misdiagnosed as a wedged Capture."
    }
  },
  "required": [
    "command"
  ]
}
````
