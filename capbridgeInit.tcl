# /////////////////////////////////////////////////////////////////////////////
#  capbridgeInit.tcl - Capture autoload hook for the capbridge IPC server.
#
#  Verified end to end on Capture 17.2 (2026-08-01): with the shim below
#  installed and Capture restarted, this file wrote its "loaded from:" line to
#  autoload.log and the bridge answered on 127.0.0.1:9925 without anyone
#  typing a `source` command into the Command Window.
#
#  ///  THE LOCATION THAT WORKS  ///
#
#      <install>\tools\capture\tclscripts\capAutoLoad\
#
#  It is the only location known to work. Cadence's Capture Tcl application
#  documentation names this directory for Tcl applications that load at
#  startup, which is why it was the one tried.
#
#  <install> is the Cadence install root, and the installer usually names it by
#  release AND year, for example:
#
#      C:\Cadence\Cadence_SPB_17.2-2016\tools\capture\tclscripts\capAutoLoad\
#
#  Each release has its own tree. A Capture started from a release whose
#  capAutoLoad has no shim runs, looks healthy, and never answers the bridge.
#
#  Capture.exe is at <install>\tools\bin\Capture.exe, NOT under tools\capture.
#  capture_launch reads both of those facts off the disk rather than trusting
#  any path written down here, and refuses to launch an install with no shim;
#  see capture_host.pick_install and mock/host_test.py.
#
#  WHAT GOES THERE IS A SHIM, NOT THIS FILE. The installed capbridgeInit.tcl is
#  a few lines long and its only executable line is
#      catch { source {<repo>/capbridgeInit.tcl} }
#  where <repo> is the absolute path of this clone, with forward slashes. That
#  is why the log line names the clone: [info script] reports the file being
#  sourced, which is this one. Keeping the install tree's footprint to one
#  small shim means uninstalling is a single delete and editing the real logic
#  never means editing anything inside the Cadence install.
#
#  ///  LOCATIONS THAT DID NOT FIRE  ///
#
#  Recorded so nobody re-runs them. Every attempt used the same criterion that
#  eventually succeeded above: does autoload.log get a "loaded from:" line.
#
#  User-owned locations (2026-07-31): this file was placed in six plausible
#  user-owned locations, including <HOME>\capture\tclscripts\capAutoLoad, and
#  written before Capture was started. None fired: ::capbridge_source never
#  existed in the live interpreter and the log was never created.
#
#  CDS_SITE layouts (2026-08-01), with CDS_SITE set on the launched process,
#  none fired:
#      <site>\capAutoLoad
#      <site>\tclscripts\capAutoLoad
#      <site>\capture\tclscripts\capAutoLoad
#      <site>\tools\capture\tclscripts\capAutoLoad
#
#  ///  MECHANISM  ///
#
#   * Capture.exe does carry the directory name "capAutoLoad" (and
#     "capinit.tcl"), but only as UTF-16 strings; an ASCII-only scan of the
#     binary finds neither. The string alone does not say which root the name
#     is joined to; the experiments above settle that.
#   * Cadence's documentation says these startup scripts are found through the
#     standard Cadence (CSF) file search, and the stock capinit.tcl leaves its
#     search-precedence override disabled, so the default ordering applies.
#     Search does happen; the user-owned roots above are simply not among the
#     places it looks, and the install tree is.
#
#  INSTALL (needs write access to the install tree):
#
#      <install>\tools\capture\tclscripts\capAutoLoad\capbridgeInit.tcl
#      containing:  catch { source {<repo>/capbridgeInit.tcl} }
#
#  VERIFY, in this order, every time: install it, restart Capture, then confirm
#  autoload.log has a FRESH timestamped "loaded from:" line. Its absence is
#  exactly what ruled out every location listed above.
#
#  ONE TRAP ON THE WAY BACK IN. If Capture ever crashes, its next start shows a
#  "Capture Custom Launch" safe-mode dialog whose checkboxes include "Skip
#  Custom TCL scripts". Answering YES silently disables this autoload, and the
#  symptom is simply that the bridge is not listening with no error anywhere.
#  Answer NO (button id 2).
#
#  Remove the shim to disable it again. Everything is wrapped in catch: an
#  autoload script must never be able to block Capture startup, so it should
#  do no heavy or blocking work.
#
#  ///  WHAT INSTALLING THIS ACTUALLY COMMITS YOU TO  ///
#  Every Capture start opens port 9925, whether or not you intended to use the
#  bridge that day. That port has NO AUTHENTICATION: any process on this
#  computer, under any Windows account, can send a well-formed frame carrying
#  `exit 0` and terminate Capture with unsaved work in it (see the
#  authentication note in the header of capbridge.tcl). Sourcing capbridge.tcl by
#  hand when you want it keeps the window in which that is true down to the
#  session you are actually using.
#
#  Every Capture start also runs whatever is in the clone at that moment, for
#  every account that uses this install. Keep the clone in a folder that only
#  you can write to.
# /////////////////////////////////////////////////////////////////////////////

# Resolved from this file's own location. The shim under capAutoLoad sources
# this file by absolute path, so [info script] is that path and the clone can
# live anywhere.
set ::capbridge_home   [file dirname [file normalize [info script]]]
set ::capbridge_source [file join $::capbridge_home capbridge.tcl]
set ::capbridge_log    [file join $::capbridge_home autoload.log]

# Proof-of-life marker: if this file runs, the log says where from.
# Its absence ruled out every candidate location listed in the header; its
# presence is what verified the install-tree shim.
# Do not remove this write -- it is the only externally visible evidence that
# autoload fired, and every autoload conclusion in this project rests on it.
catch {
    set lF [open $::capbridge_log a]
    puts $lF "[clock format [clock seconds]] loaded from: [info script]"
    close $lF
}

if {[file exists $::capbridge_source]} {
    if {[catch {source $::capbridge_source} lErr]} {
        catch {
            set lF [open $::capbridge_log a]
            puts $lF "  ERROR sourcing capbridge.tcl: $lErr"
            close $lF
        }
        catch {
            set lMsg [DboTclHelper_sMakeCString "(capbridgeInit) failed to load capbridge: $lErr"]
            DboState_WriteToSessionLog $lMsg
        }
    }
} else {
    catch {
        set lMsg [DboTclHelper_sMakeCString "(capbridgeInit) capbridge.tcl not found at $::capbridge_source"]
        DboState_WriteToSessionLog $lMsg
    }
}
