"""The ONE place that talks to the capbridge bridge inside Capture 17.2.

write_tcl() writes the Tcl to a file (ASCII only, LF).  send_tcl() runs an existing file through capbridge.py --file;
in dry mode it sends nothing and returns "".  Every gen_dsn / bom phase goes through here.
"""
import os
import subprocess
import sys


def write_tcl(path, tcl):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="ascii", newline="\n") as f:      # raises on any non-ASCII char
        f.write(tcl)


def send_tcl(cfg, tcl_path, timeout=300, dry=False, label=None):
    """Run the Tcl file through the bridge; return its output text.  Exit on a transport error or 'TCL ERROR'."""
    label = label or os.path.splitext(os.path.basename(tcl_path))[0]
    if dry:
        print("[%s] dry run, not sent" % label)
        return ""
    if not os.path.isfile(cfg.capbridge_py):
        raise SystemExit("capbridge.py not found at %s: set capbridge_dir in config.toml or OSG_CAPBRIDGE_DIR" % cfg.capbridge_py)
    cmd = [sys.executable, "-X", "utf8", cfg.capbridge_py, "--file", tcl_path, "--timeout", str(timeout),
           "--port", str(cfg.port)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (r.stdout + r.stderr).strip()
    print("[%s] rc=%d %s" % (label, r.returncode, out[:600]))
    if r.returncode != 0 or "TCL ERROR" in out:
        raise SystemExit("phase %s failed" % label)
    return out


def ping(cfg, timeout=3):
    r = subprocess.run([sys.executable, cfg.capbridge_py, "--ping", "--timeout", str(timeout), "--port", str(cfg.port)],
                       capture_output=True, text=True, errors="replace")
    return r.returncode == 0
