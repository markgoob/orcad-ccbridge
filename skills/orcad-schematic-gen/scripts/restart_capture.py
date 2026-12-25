"""Restart OrCAD Capture 17.2 with NO projects loaded, bridge up.

WARNING: force-ends (Stop-Process -Force, no save, no question asked) EVERY process this account can see whose program
lies anywhere under the 17.2 install folder and has a file name ending in Capture.exe; unsaved work in any of them is
lost.  Run it only where Capture 17.2 serves this generator alone, after checking that nothing unsaved is open.
It does not check that the old processes are really gone: if ending one failed, it still deletes the lock files and
starts another Capture.  Check afterwards that no old Capture process is left.

Why: OPage acts on the active PM design; leftover open projects with the same page names
make PlaceWire land in the wrong design silently.  Restart answers the two startup dialogs the safe way:
  'Capture Custom Launch'  -> No   (Yes skips custom TCL = no bridge)
  'projects were not properly closed ... re-loaded' -> Cancel (no reload, writes nothing)
Between the force-end and the new start it deletes ALL *lck files in the given folders, without checking whether
one is still in use.
'bridge up' only means that some Capture answers on capbridge_port, not that it is the one started here.
A cadence_172_root that contains [ ] * ? a backtick or a single quote (straight or curly) is refused before anything is ended, deleted or started.
Usage: python restart_capture.py [--run r1] [--out <out_root>] [--config <config.toml>] [lock_dir ...]
Without folders the run's design folder is cleaned.
"""
import argparse
import glob
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bridge  # noqa: E402
import skillcfg  # noqa: E402


def capture172_pids(cfg):
    """PIDs of every process under the 17.2 install whose file name ends in Capture.exe (the pattern main kills by)."""
    ps = "Get-Process | Where-Object { $_.Path -like '%s\\*Capture.exe' } | ForEach-Object { $_.Id }" % skillcfg.bs(cfg.root172)
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, errors="replace").stdout
    return {int(t) for t in out.split() if t.isdigit()}


def own_dialogs(dialogs, pids):
    """Only the dialogs of a process in pids (capture172_pids: its program lies under the 17.2 install folder and has
    a file name ending in Capture.exe): a 25.1 Capture or another tool can show a dialog with the same title, and it
    must not be answered from here."""
    return [d for d in dialogs if d.get("pid") in pids]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    skillcfg.add_common_args(ap, need_spec=False)
    ap.add_argument("dirs", nargs="*",
                    help="folders in which every *lck file is deleted, in use or not (default: the run's design folder)")
    a = ap.parse_args(argv)
    cfg, paths, _ = skillcfg.resolve(a, need_spec=False)
    if not os.path.isfile(cfg.capbridge_dir + "/capture_host.py"):
        raise SystemExit("capture_host.py not found in %s: set capbridge_dir in config.toml or OSG_CAPBRIDGE_DIR" % cfg.capbridge_dir)
    sys.path.insert(0, cfg.capbridge_dir)
    import capture_host as h  # noqa: E402  (from the orcad-ccbridge repo)

    # root172 goes into a quoted PowerShell -like pattern: these characters would select another install or break it
    # (PowerShell reads the curly single quotes U+2018 to U+201B as ' too)
    if any(c in cfg.root172 for c in "[]*?'`\u2018\u2019\u201a\u201b"):
        raise SystemExit("cadence_172_root (config.toml or OSG_CADENCE_172_ROOT) is %s: with [ ] * ? a backtick or a single "
                         "quote (straight or curly) in it, the Captures to end cannot be told apart safely.  Nothing was ended, deleted or started."
                         % cfg.root172)
    exe = cfg.capture172
    # every *Capture.exe that runs from the 17.2 install (the launcher may differ from the exe we start)
    ps = ("Get-Process | Where-Object { $_.Path -like '%s\\*Capture.exe' } | "
          "ForEach-Object { $_.Id; Stop-Process -Id $_.Id -Force }") % skillcfg.bs(cfg.root172)
    print("force-end requested for PIDs (not verified):",
          subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, errors="replace").stdout.split())
    time.sleep(2)
    for d in (a.dirs or [paths.design]):
        for f in glob.glob(os.path.join(glob.escape(d), "*lck")):       # [ ] in a folder name is not a pattern
            os.remove(f)
            print("removed lock file", f)
    os.makedirs(cfg.out_root, exist_ok=True)
    subprocess.Popen([exe], cwd=cfg.out_root)
    for i in range(60):
        time.sleep(2)
        ds, _ = h.dialogs_detailed()
        mine = capture172_pids(cfg)
        for dlg in own_dialogs(ds, mine):
            btn = None
            if dlg["title"] == "Capture Custom Launch":
                btn = [b for b in dlg["buttons"] if b["text"] in ("No", "否")]
            elif "not properly closed" in dlg.get("body", ""):
                btn = [b for b in dlg["buttons"] if b["text"] in ("Cancel", "取消")]
            if btn:
                print(dlg["title"], "->", btn[0]["text"], h.click(btn[0]["hwnd"], dlg["hwnd"]))
        if bridge.ping(cfg):
            print("bridge up after %ds" % (2 * (i + 1)))
            break
    else:
        raise SystemExit("bridge did not come up")


if __name__ == "__main__":
    main()
