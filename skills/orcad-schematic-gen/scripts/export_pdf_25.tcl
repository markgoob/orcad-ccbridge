# Capture 25.1: native PDF export of a COPY of the 17.2 design (the original stays untouched).
# prepare_pdf.py fills in the design copy, output folder, PDF name and log path, and writes the result as <run>/pdf/export.tcl.
# Run it from the 25.1 Command Window (NOT from the command line):  source {<run>/pdf/export.tcl}
# WARNING: it ends with Menu "File::Exit", which closes the Capture it runs in: use a 25.1 with nothing else open.
set dir {@OUTDIR@}
set pdf [file join $dir {@PDFNAME@}]
set f [open {@LOG@} w]
puts $f "start [clock format [clock seconds]]"
catch { load orDB_Dll_Tcl64.dll DboTclWriteBasic } e1
puts $f "load: $e1"
# delete an old PDF first so that a stale file cannot pass for this run's result; anything there that is not a plain
# file (a folder with that name) is not ours to delete; a link to a file is removed itself, never its target
if {[file exists $pdf] && ![file isfile $pdf]} { puts $f "pdf_ok=0 not a regular file, nothing deleted: $pdf"; close $f; return }
if {[catch {file delete $pdf} de]} { puts $f "pdf_ok=0 cannot delete old pdf: $de"; close $f; return }
set rc [catch { XMATIC_DSN2PDF {@DSN@} $dir {@PDFNAME@} 1 1 light } e2]
puts $f "pdf rc=$rc res=$e2"
set good 0
if {[file exists $pdf] && [file size $pdf] > 0} {
    set h [open $pdf rb]; set head [read $h 5]; close $h
    set good [expr {$rc == 0 && $head eq "%PDF-"}]
}
puts $f "pdf_ok=$good size=[expr {[file exists $pdf] ? [file size $pdf] : -1}]"
close $f
Menu "File::Exit"
