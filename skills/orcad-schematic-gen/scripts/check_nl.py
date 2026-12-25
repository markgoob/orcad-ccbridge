"""Netlist acceptance: pstswp (Capture 17.2) on a COPY of the .dsn, then compare with <run>/expected_nets.json.

Usage: python check_nl.py <tag> --spec <spec.py> --run r1 [--out <out_root>] [--config <config.toml>]
       -> work folder <out_root>/<run>/nl_<tag> (must not exist)
Exit 0 only if every expected net matches exactly, no extra nets/nodes, footprints present.
"""
import argparse
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import skillcfg  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def parse_nets(nl_text):
    """pstxnet.dat text -> {NET: sorted ['REF.PIN', ...]}"""
    got = {}
    for m in re.finditer(r"NET_NAME\s+'([^']+)'(.*?)(?=NET_NAME|END\.)", nl_text, re.S):
        nodes = re.findall(r"NODE_NAME\s+(\S+)\s+(\S+)", m.group(2))
        got[m.group(1).upper()] = sorted("%s.%s" % (a, b) for a, b in nodes)
    return got


def parse_parts(prt_text):
    """pstxprt.dat text -> {REF: part-name field}"""
    return dict(re.findall(r"PART_NAME\s+(\S+)\s+'([^']+)'", prt_text))


def compare(S, exp, got, parts):
    """Return (mismatch lines, bad count): every net, every spec part with its footprint, and no part the spec lacks."""
    lines = []
    bad = 0
    for n in sorted(set(exp) | set(got)):
        e, g = exp.get(n), got.get(n)
        if e != g:
            bad += 1
            lines.append("NET %-12s expected %s\n                 got      %s" % (n, e, g))
    want = {p["ref"]: p["fp"] for p in S.PARTS}
    for ref, fp in want.items():
        if ref not in parts:
            bad += 1
            lines.append("PART missing in netlist: " + ref)
        elif fp.upper() not in parts[ref].upper():
            bad += 1
            lines.append("PART %s footprint %s not in %s" % (ref, fp, parts[ref]))
    for ref in sorted(set(parts) - set(want)):
        bad += 1
        lines.append("PART in netlist but not in the spec: %s (%s)" % (ref, parts[ref]))
    return lines, bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tag", nargs="?", default="x")
    skillcfg.add_common_args(ap)
    a = ap.parse_args(argv)
    cfg, paths, S = skillcfg.resolve(a)
    work = paths.nl(a.tag)
    dsn = paths.design + "/" + S.DESIGN + ".DSN"
    r = subprocess.run(["powershell", "-NoProfile", "-File", HERE + "/run_pstswp.ps1", "-Dsn", skillcfg.bs(dsn),
                        "-Work", skillcfg.bs(work), "-CadenceRoot", skillcfg.bs(cfg.root172)],
                       capture_output=True, text=True, errors="replace")
    print((r.stdout + r.stderr).strip().splitlines()[:4])
    if r.returncode != 0:
        print("pstswp FAILED (wrapper exit %d): the netlist files are not trusted" % r.returncode)
        return 1
    nl = open(work + "/allegro/pstxnet.dat", encoding="latin-1").read()
    got = parse_nets(nl)
    exp = json.load(open(paths.expected))
    prt = open(work + "/allegro/pstxprt.dat", encoding="latin-1").read()
    parts = parse_parts(prt)
    lines, bad = compare(S, exp, got, parts)
    for l in lines:
        print(l)
    log = open(work + "/allegro/netlist.log", encoding="latin-1").read()
    errs = re.findall(r"(ERROR\(.*|WARNING\(.*)", log)
    print("nets expected=%d got=%d mismatches=%d parts=%d/%d log_err_warn=%d" % (len(exp), len(got), bad, len(parts), len(S.PARTS), len(errs)))
    for e in errs[:10]:
        print("  ", e)
    nerr = sum(1 for e in errs if e.startswith("ERROR("))
    if nerr:
        print("netlist.log has %d ERROR line(s)" % nerr)
    return 0 if bad == 0 and nerr == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
