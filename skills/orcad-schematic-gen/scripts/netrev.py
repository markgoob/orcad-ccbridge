"""Allegro netrev acceptance of a pstswp netlist (run check_nl.py first: it creates <run>/nl_<tag>).

Usage: python netrev.py <tag> --run r1 [--out <out_root>] [--config <config.toml>]
Imports <run>/nl_<tag>/allegro into the board <run>/netrev/t.brd with netrev.exe -$ -e -n -i, under the private
Allegro home (psmpath/padpath from the config) and CDSROOT of 17.2.  netrev writes netrev.lst and eco.txt into its
cwd; run_netrev.ps1 moves them into <run>/netrev/.  Exit 0 only for "0 errors / 0 oversights / 0 warnings".
WARNING: the board is always the same <run>/netrev/t.brd, whatever the tag.  A repeated run does not check for an
earlier board and may reuse or overwrite it: do not lay out in t.brd, copy it first, and use a new --run when you need
a new board.  In the Allegro home (config allegro_home) pcbenv/env and allegro.ilinit are replaced when these scripts
wrote them; when somebody else did, the script stops and netrev is not started.  Files without the marker line count as
theirs in one case only: allegro.ilinit is exactly what these scripts write, and env is missing, has the marker, or has
only the four lines they write (the paths in those lines are not checked: they are replaced by the configured ones).
"""
import argparse
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import skillcfg  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tag", nargs="?", default="x")
    skillcfg.add_common_args(ap, need_spec=False)
    a = ap.parse_args(argv)
    cfg, paths, _ = skillcfg.resolve(a, need_spec=False)
    pst = paths.nl(a.tag) + "/allegro"
    if not os.path.isfile(pst + "/pstxnet.dat"):
        raise SystemExit("no pstswp output in %s (run check_nl.py %s first)" % (pst, a.tag))
    home = skillcfg.ensure_allegro_home(cfg)
    cmd = ["powershell", "-NoProfile", "-File", HERE + "/run_netrev.ps1",
           "-PstDir", skillcfg.bs(pst), "-Brd", skillcfg.bs(paths.netrev + "/t.brd"),
           "-OutDir", skillcfg.bs(paths.netrev), "-AllegroHome", skillcfg.bs(home),
           "-WorkDir", skillcfg.bs(paths.root), "-CadenceRoot", skillcfg.bs(cfg.root172)]
    os.makedirs(paths.root, exist_ok=True)
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    print((r.stdout + r.stderr).strip())
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
