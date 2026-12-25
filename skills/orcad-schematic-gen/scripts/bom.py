"""BOM from the saved design (not from the Allegro netlist: pstswp drops user properties).

Reads a COPY of <run>/design/<DESIGN>.DSN in a private Dbo session through capbridge, collects
Part Reference / Value / PCB Footprint / LCSC / MPN / Manufacturer / DNP of every placed part,
checks them against the spec, and writes
  <run>/bom/bom_<run>.csv        grouped BOM (every part, DNP marked)
  <run>/bom/bom_<run>_jlc.csv    JLCPCB / LCSC upload layout: Comment, Designator, Footprint, LCSC Part #
                                 (populated parts with a part number only)
Usage: python bom.py --spec <spec.py> --run r1 [--out <out_root>] [--config <config.toml>] [--dry --props props.tsv]
Exit 0 only if every part matches the spec.  --dry skips the bridge and reads an existing props.tsv
(the grouping and CSV writers are pure functions, see group_rows / write_bom_csv / write_jlc_csv).
WARNING: without --dry it sends Tcl through the bridge (a private Dbo session that reads a COPY of the .DSN; the design
itself is not changed) and deletes the earlier <run>/bom/props.tsv first.  The Tcl goes to whichever Capture listens on
capbridge_port, without a check that it is the 17.2 you just started: close every other Capture first.
"""
import argparse
import csv
import os
import shutil
import sys
from collections import OrderedDict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bridge  # noqa: E402
import skillcfg  # noqa: E402

KEYS = ["Part Reference", "Value", "PCB Footprint", "LCSC", "MPN", "Manufacturer", "DNP"]

TCL = r"""
proc ::b_cs {s} { DboTclHelper_sMakeCString $s }
set ST [DboState]
set S [DboTclHelper_sCreateSession]
set D [$S GetDesignAndSchematics [b_cs {%(dsn)s}] $ST]
if {$D eq {NULL}} { delete_DboSession $S; return "OPEN FAILED" }
set f [open {%(dump)s} w]
set n 0
set sit [$D NewViewsIter $ST $::IterDefs_SCHEMATICS]
while {1} {
  set v [$sit NextView $ST]; if {$v eq {NULL}} break
  set pit [[DboViewToDboSchematic $v] NewPagesIter $ST]
  while {1} {
    set pg [$pit NextPage $ST]; if {$pg eq {NULL}} break
    set iit [$pg NewPartInstsIter $ST]
    while {1} {
      set pi [$iit NextPartInst $ST]; if {$pi eq {NULL}} break
      set row {}
      foreach k {%(keys)s} {
        set o [DboTclHelper_sMakeCString]
        $pi GetEffectivePropStringValue [b_cs $k] $o
        lappend row [DboTclHelper_sGetConstCharPtr $o]
      }
      puts $f [join $row "\t"]; incr n
    }
    delete_DboPagePartInstsIter $iit
  }
  delete_DboSchematicPagesIter $pit
}
delete_DboLibViewsIter $sit
close $f
$S RemoveDesign $D
delete_DboSession $S; $ST -delete; DboTclHelper_sReleaseAllCreatedPtrs
return "parts=$n"
"""


def read_props(path):
    return [dict(zip(KEYS, l.rstrip("\n").split("\t"))) for l in open(path, encoding="latin-1")]


def check_rows(S, rows):
    """Acceptance: every spec part present with exactly the spec's value / footprint / BOM properties."""
    got = {x["Part Reference"]: x for x in rows}
    bad = []
    for p in S.PARTS:
        g = got.get(p["ref"])
        if not g:
            bad.append("%s missing in design" % p["ref"])
            continue
        want = dict(Value=p["value"], **{"PCB Footprint": p["fp"]})
        want.update({k: "" for k in ("LCSC", "MPN", "Manufacturer", "DNP")})
        want.update(S.bom_props(p))
        for k, v in want.items():
            if g.get(k, "") != v:
                bad.append("%s.%s design=%r spec=%r" % (p["ref"], k, g.get(k, ""), v))
    extra = set(got) - {p["ref"] for p in S.PARTS}
    bad += ["%s in design but not in spec" % e for e in sorted(extra)]
    return bad


def refkey(r):
    a = r.rstrip("0123456789")
    return (a, int(r[len(a):] or 0))


def group_rows(rows):
    """One line per PURCHASED part (same LCSC + footprint + DNP state); parts without a number group by value."""
    groups = OrderedDict()
    for x in sorted(rows, key=lambda x: (x["LCSC"] == "", x["DNP"] != "", refkey(x["Part Reference"]))):
        k = (x["LCSC"] or "value:" + x["Value"], x["PCB Footprint"], x["DNP"])
        groups.setdefault(k, []).append(x)
    return groups


def line(xs):
    refs = ",".join(sorted((x["Part Reference"] for x in xs), key=refkey))
    vals = " / ".join(OrderedDict.fromkeys(x["Value"] for x in xs))
    return refs, vals, xs[0]


def write_bom_csv(groups, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Item", "Quantity", "Designator", "Value", "Footprint", "LCSC", "MPN", "Manufacturer", "DNP"])
        for i, xs in enumerate(groups.values(), 1):
            refs, vals, x = line(xs)
            w.writerow([i, len(xs), refs, vals, x["PCB Footprint"], x["LCSC"], x["MPN"], x["Manufacturer"], x["DNP"]])


def write_jlc_csv(groups, path):
    """Returns the number of populated parts written."""
    njlc = 0
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for xs in groups.values():
            refs, vals, x = line(xs)
            if x["LCSC"] and not x["DNP"]:
                w.writerow([vals, refs, x["PCB Footprint"], x["LCSC"]])
                njlc += len(xs)
    return njlc


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    skillcfg.add_common_args(ap)
    ap.add_argument("--dry", action="store_true", help="do not contact Capture; read --props instead")
    ap.add_argument("--props", default=None, help="props.tsv to use with --dry")
    a = ap.parse_args(argv)
    cfg, paths, S = skillcfg.resolve(a)
    run = a.run
    outd = paths.bom
    os.makedirs(outd, exist_ok=True)
    dump = a.props if a.dry else outd + "/props.tsv"
    if not a.dry:
        src = paths.design + "/" + S.DESIGN + ".DSN"
        copy = outd + "/" + os.path.basename(src)
        shutil.copyfile(src, copy)                      # never read the design the GUI may hold open
        if os.path.exists(dump):
            os.remove(dump)
        tcl = TCL % {"dsn": copy, "dump": dump, "keys": " ".join("{%s}" % k for k in KEYS)}
        tf = outd + "/read_props.tcl"
        bridge.write_tcl(tf, tcl)
        bridge.send_tcl(cfg, tf, timeout=120, label="bridge")
    rows = read_props(dump)
    bad = check_rows(S, rows)
    groups = group_rows(rows)
    out = outd + "/bom_%s.csv" % run
    write_bom_csv(groups, out)
    jlc = outd + "/bom_%s_jlc.csv" % run
    njlc = write_jlc_csv(groups, jlc)
    print("parts read=%d  groups=%d  jlc lines populated parts=%d  mismatches=%d" % (len(rows), len(groups), njlc, len(bad)))
    for b in bad[:20]:
        print("  ", b)
    print(out)
    print(jlc)
    return 0 if not bad and len(rows) == len(S.PARTS) else 1


if __name__ == "__main__":
    sys.exit(main())
