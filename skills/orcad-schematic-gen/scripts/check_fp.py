"""Read back the footprints built by build_fp.py (headless dump) and compare pins/pads with the builder's spec.

Usage: python check_fp.py --builders <footprints.py> [--out <out_root>] [--config <config.toml>]
Prints one line per footprint (pin count, OK/FAIL, layers) and "ALL OK" only when every pin position, copper size,
solder-mask size (each axis) and paste size matches and no DRC error object is left in any footprint.  Not compared:
pad rotation (a pad that matches turned by 90 degrees is accepted) and silkscreen / assembly / outline graphics.
The builder module is Python code and is executed: use only files you trust.
"""
import argparse
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import skillcfg  # noqa: E402

HERE = skillcfg.fwd(os.path.dirname(os.path.abspath(__file__)))


NUM = r"(-?[\d.]+)"
PAD_RE = re.compile(r'fpPad\("([^"]+)" ([\d.]+) ([\d.]+)\)')
PADEX_RE = re.compile(r'fpPadEx\("([^"]+)" ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+)\)')
FPPIN_RE = re.compile(r'fpPin\("([^"]+)" (-?[\d.]+) (-?[\d.]+) "([^"]+)" (-?[\d.]+)\)')


def pin_key(n):
    """Natural order for pin numbers: 2 < 10, A2 < A10, numbers before letters."""
    return [(0, int(t), "") if t.isdigit() else (1, 0, t) for t in re.findall(r"\d+|\D+", n)]


def builder_spec(mod):
    """{footprint: {pin number: (x, y, w, h, mask_w - w, mask_h - h, paste_w, paste_h)}} from the fpPad / fpPadEx /
    fpPin lines (sizes in the pad's own axes, swapped for a pin rotated by 90 / 270 degrees)."""
    spec = {}
    for b in mod.BUILDERS:
        name, body = b()
        pads = {}
        for l in body:
            m = PAD_RE.match(l)
            if m:       # fpgen.il fpPad: mask +0.05 per side, paste = copper
                w, h = float(m.group(2)), float(m.group(3))
                pads[m.group(1)] = (w, h, w + 0.1, h + 0.1, w, h)
            m = PADEX_RE.match(l)
            if m:
                pads[m.group(1)] = tuple(float(m.group(i)) for i in range(2, 8))
        pins = {}
        for l in body:
            if not l.startswith("fpPin("):
                continue
            m = FPPIN_RE.match(l)
            if not m:
                raise SystemExit("%s: cannot parse %s" % (name, l))
            if m.group(1) not in pads:
                raise SystemExit("%s: pin %s uses padstack %s that no fpPad/fpPadEx line defines" % (name, m.group(4), m.group(1)))
            w, h, mw, mh, pw, ph = pads[m.group(1)]
            if abs(float(m.group(5))) in (90.0, 270.0):
                w, h, mw, mh, pw, ph = h, w, mh, mw, ph, pw
            pins[m.group(4)] = (float(m.group(2)), float(m.group(3)), w, h, mw - w, mh - h, pw, ph)
        spec[name] = pins
    return spec


BOX = r"\(\(%s %s\) \(%s %s\)\)" % (NUM, NUM, NUM, NUM)
PIN_RE = re.compile(r'pin "([^"]+)" xy=\(%s %s\) ps="[^"]+" cu=%s sm=%s pm=%s' % (NUM, NUM, BOX, BOX, BOX))


def pin_matches(got, exp, tol=1e-3):
    """got/exp = (x, y, w, h, dmw, dmh, pw, ph).  The dump reports a rotated pad's boxes in the pad's own axes, so the
    sizes are accepted as given or with every width/height pair swapped together."""
    def close(a, b):
        return all(abs(p - q) < tol for p, q in zip(a, b))
    gx, gy, w, h, dmw, dmh, pw, ph = got
    if not close((gx, gy), exp[:2]):
        return False
    return close((w, h, dmw, dmh, pw, ph), exp[2:]) or close((h, w, dmh, dmw, ph, pw), exp[2:])


def compare(spec, txt):
    ok_all = True
    seen = set()
    for sec in txt.split("==== ")[1:]:
        name = re.match(r'"([^"]+)"', sec).group(1)
        if name not in spec:
            print("%-30s not in the builder list" % name)
            ok_all = False
            continue
        seen.add(name)
        got = {}
        for m in PIN_RE.finditer(sec):
            n = m.group(1)
            v = [float(x) for x in m.groups()[1:]]
            x, y = v[0], v[1]
            cw, ch = v[4] - v[2], v[5] - v[3]
            smw, smh = v[8] - v[6], v[9] - v[7]
            pw, ph = v[12] - v[10], v[13] - v[11]
            got[n] = (x, y, cw, ch, smw - cw, smh - ch, pw, ph)
        exp = spec[name]
        errs = []
        if set(got) != set(exp):
            errs.append("pin set mismatch: missing %s extra %s" % (sorted(set(exp) - set(got), key=pin_key),
                                                                    sorted(set(got) - set(exp), key=pin_key)))
        if not exp:
            errs.append("the builder defines no pins")
        for n in sorted(set(got) & set(exp), key=pin_key):
            if not pin_matches(got[n], exp[n]):
                errs.append("pin %s got %s exp %s" % (n, tuple(round(t, 4) for t in got[n]), exp[n]))
        layers = sorted(set(re.findall(r'layer="([^"]+)"', sec)))
        print("%-30s pins=%d/%d %s | layers: %s" % (name, len(got), len(exp), "OK" if not errs else "FAIL", ", ".join(l.split("/")[1] for l in layers)))
        for e in errs[:8]:
            print("   ", e)
        ok_all &= not errs
    missing = sorted(set(spec) - seen)
    for name in missing:
        print("%-30s NOT DUMPED (its Allegro run failed or produced nothing)" % name)
    ok_all &= not missing
    drc = len(re.findall(r"DRC ERROR", txt))
    print("DRC error objects in all footprints:", drc)
    return ok_all and drc == 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--builders", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--config", default=None)
    a = ap.parse_args(argv)
    cfg = skillcfg.Config(skillcfg.require_config(a.config), {"out_root": a.out})
    mod = skillcfg.load_module(a.builders)
    home = skillcfg.ensure_allegro_home(cfg)            # may stop the script: before the old dump is deleted
    work = cfg.out_root + "/fpcheck"
    os.makedirs(work, exist_ok=True)
    dump = work + "/dump.txt"
    if os.path.exists(dump):
        os.remove(dump)
    spec = builder_spec(mod)
    failed_runs = []
    for name in spec:
        scr = work + "/" + name + ".scr"
        with open(scr, "w", newline="\r\n") as f:
            f.write('skill load("%s/fpdump2.il")\n' % HERE)
            f.write('skill fpDump2("%s")\nexit\n' % dump)
        r = subprocess.run(["powershell", "-NoProfile", "-File", HERE + "/run_allegro172.ps1",
                        "-Script", skillcfg.bs(scr), "-Design", skillcfg.bs(cfg.footprint_dir + "/" + name + ".dra"),
                        "-WorkDir", skillcfg.bs(work), "-AllegroHome", skillcfg.bs(home),
                        "-CadenceRoot", skillcfg.bs(cfg.root172), "-Product", cfg.allegro_product],
                       capture_output=True)
        if r.returncode != 0:
            failed_runs.append(name)
            print("%-30s Allegro dump run failed (rc=%d)" % (name, r.returncode))
    txt = open(dump, encoding="utf-8", errors="replace").read() if os.path.exists(dump) else ""
    ok = compare(spec, txt) and not failed_runs
    print("ALL OK" if ok else "MISMATCH")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
