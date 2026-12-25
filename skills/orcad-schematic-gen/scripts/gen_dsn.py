"""Generate a multi-page OrCAD Capture 17.2 schematic (.OLB + .DSN) from a Python spec, through capbridge.

Phases (each one capbridge request, session objects kept in Tcl globals ::esp(...)):
  A  custom .OLB          B  design, pages, place parts + BOM properties, dump pin hot spots
  C  power + off-page symbols / NC flags / frames / notes / title blocks (NO DB wires), save, close;
     writes <run>/wires.json (wires + aliases, DB units)
  D  write .opj; GUI: open, OPage each page, PlaceWire every wire, PlaceNetAlias, File::Save PER PAGE
     (File::Save writes only the ACTIVE page; OPage acts on the active PM design -> keep only this project open)
  (DB wires from NewWireScalar all fail to read in the GUI -- 'Wire read failure' + autocorrection --
   and the autocorrected pages then break pstswp packaging; GUI PlaceWire is the reliable path.)
Also writes <run>/expected_nets.json for the pstswp comparison (check_nl.py).

Usage:
  python gen_dsn.py [A|B|C|D|all] --spec <spec.py> --run r1 [--out <out_root>] [--config <config.toml>]
                    [--dry] [--pins <pins.txt>] [--pages "P1 P2"]
For a live run send A, B and C, restart Capture (restart_capture.py), then send D: 'all' does not restart it.
--dry generates every Tcl file under <run>/tcl/ without touching Capture (no bridge needed).  It also writes
<run>/expected_nets.json, and phases C and D write wires.json and the .opj: give it a --run name of its own.  Phase C
needs the phase B pin dump: a live run writes <run>/pins.txt, a dry run takes it from --pins (e.g. a recorded dump).
Once <run>/design holds a .DSN, phases A, B and all, and every --dry, are refused before any file is written.
WARNING: without --dry it sends Tcl to whichever Capture listens on capbridge_port; it does not check that this is the
17.2 you just started, so close every other Capture first.  Phase A deletes an existing .OLB of the run, the phases
create and save the .OLB/.DSN under <run>/design, and phase D draws and saves in the GUI's active design (keep only
this project open, see restart_capture.py).
"""
import argparse
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bridge  # noqa: E402
import skillcfg  # noqa: E402


class Ctx:
    """Everything a phase needs: the spec module, resolved config and run paths, dry flag."""

    def __init__(self, S, cfg, paths, dry=False, pins=None, pages=None):
        self.S, self.cfg, self.paths, self.dry = S, cfg, paths, dry
        self.pins_file = pins or paths.pins
        self.pages = pages or list(S.PAGES)
        self.libdir = cfg.capture_library
        self.ddir = paths.design

    def send(self, tcl, name, timeout=300):
        """Bridge call: the single function through which every phase reaches Capture."""
        path = self.paths.tcl + "/" + name + ".tcl"
        bridge.write_tcl(path, tcl)
        return bridge.send_tcl(self.cfg, path, timeout=timeout, dry=self.dry, label=name)


def tq(s):
    """Tcl brace-quote (strings here are ASCII without braces)."""
    assert "{" not in s and "}" not in s, s
    return "{%s}" % s


PRELUDE = r"""
proc ::esp_cs {s} { DboTclHelper_sMakeCString $s }
proc ::esp_pt {x y} { DboTclHelper_sMakeCPoint $x $y }
proc ::esp_rc {a b c d} { DboTclHelper_sMakeCRect $a $b $c $d }
"""


# ------------------------------------------------------------------ phase A: library
def libpart_geometry(lp):
    """Pin list [(name, num, type, side, start, hot)] and body box for a custom part."""
    w, pitch = lp["width"], lp["pitch"]
    pins = []
    for side, lst in (("L", lp["left"]), ("R", lp["right"])):
        for slot, e in enumerate(lst):
            if e is None:
                continue
            y = 20 + pitch * slot
            if side == "L":
                pins.append((e[0], e[1], e[2], side, (30, y), (0, y)))
            else:
                pins.append((e[0], e[1], e[2], side, (30 + w, y), (60 + w, y)))
    rows = max(len(lp["left"]), len(lp["right"]))
    h = 20 + pitch * (rows - 1) + 20
    return pins, (30, 0, 30 + w, h)


def phase_a(ctx):
    S = ctx.S
    olb = ctx.ddir + "/" + S.OLB
    if not ctx.dry and os.path.exists(olb):
        os.remove(olb)
    t = [PRELUDE, "if {[info exists ::esp(S)]} { catch { delete_DboSession $::esp(S) } }", "unset -nocomplain ::esp", "array set ::esp {}",
         "set ::esp(S) [DboTclHelper_sCreateSession]", "set ::esp(ST) [DboState]",
         "set S $::esp(S); set ST $::esp(ST)",
         "set LIB [DboSession_CreateLib $S [esp_cs %s] $ST]" % tq(olb),
         "set fR [$LIB GetDefaultFont $::DboLib_DEFAULT_FONT_PARTREFERENCE $ST]",
         "set fV [$LIB GetDefaultFont $::DboLib_DEFAULT_FONT_PARTVALUE $ST]",
         "set bad 0"]
    for name, lp in S.LIBPARTS.items():
        pins, (bx1, by1, bx2, by2) = libpart_geometry(lp)
        t += ["set CELL [$LIB NewCell [esp_cs %s] $ST]" % tq(name),
              "set PART [$LIB NewPart [esp_cs %s] $ST]" % tq(name + ".Normal"),
              "$CELL AddPart $PART",
              "set PKG [$LIB NewPackage [esp_cs %s] $ST]" % tq(name),
              "set DEV [$PKG NewDevice [esp_cs {}] 0 $CELL $ST]",
              "$PART SetPackagePtr $PKG; $PART SetCellPtr $CELL",
              "$PART SetReference [esp_cs %s]; $PART SetPartValue [esp_cs %s]" % (tq(lp["ref"]), tq(name)),
              "$PART SetPinNamesAreVisible 1; $PART SetPinNumbersAreVisible 1",
              "$PKG SetReferenceTemplate [esp_cs %s]" % tq(lp["ref"]),
              "$PKG SetPCBFootprint [esp_cs %s]" % tq(lp["fp"])]
        for (pn, num, ty, side, st, hot) in pins:
            t.append("$PART NewSymbolPinScalar $ST [esp_cs %s] %d [esp_pt %d %d] [esp_pt %d %d]" % (tq(pn), ty, st[0], st[1], hot[0], hot[1]))
        for pos, (pn, num, ty, side, st, hot) in enumerate(pins):
            t.append("if {![[$DEV NewPinNumber [esp_cs %s] [DboTclHelper_sMakeInt %d]] OK]} {incr bad}" % (tq(num), pos))
        t += ["$PART NewBox $ST [esp_pt %d %d] [esp_pt %d %d]" % (bx1, by1, bx2, by2),
              "$PART NewDisplayProp $ST [esp_cs {Part Reference}] [esp_pt %d -14] $::DboValue_NOROTATION $fR $::DboValue_DEFAULT_OBJECT_COLOR" % bx1,
              "$PART NewDisplayProp $ST [esp_cs Value] [esp_pt %d %d] $::DboValue_NOROTATION $fV $::DboValue_DEFAULT_OBJECT_COLOR" % (bx1, by2 + 4),
              "$PART MarkModified; $PKG MarkModified; $CELL MarkModified",
              "lappend ::esp(libparts) [list %s %d [$DEV GetPinCount $ST]]" % (tq(name), len(pins))]
    t += ["$S MarkAllLibForSave $LIB",
          "set ok [[$S SaveLib $LIB] OK]",
          "$S RemoveLib $LIB",
          'return "saveLib=$ok badPinNumbers=$bad parts=$::esp(libparts)"']
    return ctx.send("\n".join(t), "A_lib")


# ------------------------------------------------------------------ phase B: design + placement
def phase_b(ctx):
    S = ctx.S
    dsn = ctx.ddir + "/" + S.DESIGN + ".DSN"
    if not ctx.dry:
        for f in (dsn, dsn + "lck"):
            if os.path.exists(f):
                raise SystemExit("design exists, use a clean folder: " + f)
    dump = ctx.paths.pins
    t = [PRELUDE, "set S $::esp(S); set ST $::esp(ST)",
         "set ::esp(D) [DboSession_CreateDesign $S $ST [esp_cs %s] [esp_cs SCHEMATIC1]]" % tq(dsn),
         "set SCH [$::esp(D) GetRootSchematic $ST]"]
    for pg in S.PAGES:
        t += ["set ::esp(pg,%s) [$SCH NewPage $ST [esp_cs %s]]" % (pg, pg),
              "$::esp(pg,%s) SetPageWidth %d; $::esp(pg,%s) SetPageHeight %d" % (pg, S.PAGE_W_MIL, pg, S.PAGE_H_MIL)]
    t += ["set ::esp(lib,custom) [$S GetLib [esp_cs %s] $ST]" % tq(ctx.ddir + "/" + S.OLB),
          "set ::esp(lib,Discrete.olb) [$S GetLib [esp_cs %s] $ST]" % tq(ctx.libdir + "/Discrete.olb"),
          "set ::esp(lib,Connector.olb) [$S GetLib [esp_cs %s] $ST]" % tq(ctx.libdir + "/Connector.olb"),
          "set ::esp(lib,capsym) [$S GetLib [esp_cs %s] $ST]" % tq(ctx.libdir + "/capsym.olb"),
          "proc ::esp_place {lib pkgname ref val fp pg x y rot} {",
          "  set ST $::esp(ST)",
          "  set pkg [$::esp(lib,$lib) GetPackage [esp_cs $pkgname] $ST]",
          "  if {$pkg eq {NULL}} { error \"no package $pkgname in $lib\" }",
          "  set it [$pkg NewPartsIter $ST]; set p [$it NextPart $ST]; delete_DboPackagePartsIter $it",
          "  set it [$pkg NewDevicesIter $ST]; set d [$it NextDevice $ST]; delete_DboPackageDevicesIter $it",
          "  set inst [$::esp(pg,$pg) NewPlacedInst $ST [esp_cs $ref] [esp_cs $pkgname] $p $d [esp_pt $x $y] $rot]",
          "  $inst SetReference [esp_cs $ref]; $inst SetPartValue [esp_cs $val]; $inst SetPCBFootprint [esp_cs $fp]",
          "  $inst MarkModified",
          "  set ::esp(inst,$ref) $inst",
          "}",
          # BOM properties (user properties on the placed instance; read back after save by bom.py).
          # pstswp does NOT carry them into the Allegro netlist -- the BOM comes from the DSN itself.
          "proc ::esp_prop {ref k v} {",
          "  set st [$::esp(inst,$ref) SetEffectivePropStringValue [esp_cs $k] [esp_cs $v]]",
          "  if {[$st OK] != 1} { error \"prop $ref.$k failed\" }",
          "  $::esp(inst,$ref) MarkModified",
          "}"]
    nprop = 0
    for p in S.PARTS:
        lib = "custom" if p["part"] in S.LIBPARTS else S.BUILTIN[p["part"]][0]
        t.append("esp_place %s %s %s %s %s %s %d %d %d" % (lib, tq(p["part"]), tq(p["ref"]), tq(p["value"]), tq(p["fp"]), p["page"], p["x"], p["y"], p.get("rot", 0)))
        for k, v in S.bom_props(p).items():
            t.append("esp_prop %s %s %s" % (tq(p["ref"]), tq(k), tq(v)))
            nprop += 1
    print("BOM properties to write:", nprop)
    refs = " ".join(p["ref"] for p in S.PARTS)
    t += ["set f [open %s w]" % tq(dump),
          "foreach ref {%s} {" % refs,
          "  set inst $::esp(inst,$ref)",
          "  set it [$inst NewPinsIter $ST]; set k 0",
          "  while {[incr k] < 80} {",
          "    set pin [$it NextPin $ST]; if {$pin eq {NULL}} break",
          "    set nm [DboTclHelper_sMakeCString]; $pin GetPinName $nm",
          "    puts $f \"$ref\\t[DboTclHelper_sGetConstCharPtr $nm]\\t[DboPortInst_sGetHotSpotX $pin $ST]\\t[DboPortInst_sGetHotSpotY $pin $ST]\"",
          "  }",
          "  delete_DboPartInstPinsIter $it",
          "}",
          "close $f",
          'return "placed=[llength {%s}]"' % refs]
    return ctx.send("\n".join(t), "B_place")


# ------------------------------------------------------------------ phase C: drawing
DIRV = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
CW = 4   # comment-font character width in DB units (measured on screen ~3.8)


def pin_dir(S, part, pname):
    if part["part"] in S.BUILTIN:
        return S.BUILTIN[part["part"]][1][pname][1]
    lp = S.LIBPARTS[part["part"]]
    for e in lp["left"]:
        if e and e[0] == pname:
            return "left"
    return "right"


def pin_num(S, part, pname):
    if part["part"] in S.BUILTIN:
        return S.BUILTIN[part["part"]][1][pname][0]
    lp = S.LIBPARTS[part["part"]]
    for e in lp["left"] + lp["right"]:
        if e and e[0] == pname:
            return e[1]
    raise KeyError(pname)


def net_of(c):
    k = c[0]
    if k == "gnd":
        return "GND"
    if k in ("pwr", "alias", "off", "rail", "bank"):
        return c[1]
    return None


def expected_nets(S):
    nets = {}
    for p in S.PARTS:
        for pname, c in p["conn"].items():
            n = net_of(c) if c[0] != "nc" else "NC"
            if n:
                nets.setdefault(n.upper(), set()).add("%s.%s" % (p["ref"], pin_num(S, p, pname)))
    return {k: sorted(v) for k, v in sorted(nets.items())}


def write_expected_nets(S, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(expected_nets(S), f, indent=1)


def read_pins(path):
    pins = {}
    for line in open(path, encoding="ascii"):
        ref, nm, x, y = line.rstrip("\n").split("\t")
        pins[(ref, nm)] = (int(x), int(y))
    return pins


def phase_c(ctx):
    S = ctx.S
    pins = read_pins(ctx.pins_file)
    # every connected pin must have been read back
    for p in S.PARTS:
        for pname in p["conn"]:
            if (p["ref"], pname) not in pins:
                raise SystemExit("pin not placed: %s.%s" % (p["ref"], pname))
    cmds = {pg: [] for pg in S.PAGES}

    wires = {pg: [] for pg in S.PAGES}
    aliases = {pg: [] for pg in S.PAGES}

    def W(pg, x1, y1, x2, y2, alias=None, aloc=None):
        wires[pg].append((x1, y1, x2, y2))
        if alias:
            # PlaceNetAlias draws the name starting AT the given point, which must lie on the wire
            aliases[pg].append(aloc if aloc else ((x1 + x2) // 2, (y1 + y2) // 2, alias))

    def TXT(pg, x1, y1, x2, y2, s):
        cmds[pg].append("$PG NewGraphicCommentTextInst $ST [esp_rc %d %d %d %d] [esp_pt %d %d] [esp_cs %s] $fC $::DboValue_NOROTATION" % (x1, y1, x2, y2, x1, y1, tq(s)))

    def PWR(pg, net, x, y, side=None):
        # VCC_BAR stores its Name at (0,-10) = above the bar. On a horizontal pin stub that label lands on the
        # row above (20 pitch) whatever the stub length, so for left/right pins put it BESIDE the bar
        # (bar spans x 0..20 of the symbol; y=2 keeps the glyphs between the row above and the own wire).
        if side == "left":
            cmds[pg].append("esp_pwr $PG $ST $VCC %s %d %d %d 2" % (tq(net), x, y, -2 - NW(net)))
        elif side == "right":
            cmds[pg].append("esp_pwr $PG $ST $VCC %s %d %d 22 2" % (tq(net), x, y))
        else:
            cmds[pg].append("$PG NewGlobal $ST [esp_cs %s] $VCC [esp_pt %d %d]" % (tq(net), x - 10, y - 10))

    def GND(pg, x, y):
        cmds[pg].append("$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt %d %d]" % (x - 10, y))

    def NW(name):
        # off-page Name text width in DB units (measured: ~4.5 per char for caps/underscore)
        return int(math.ceil(4.5 * len(name)))

    def OFF(pg, net, x, y, d):
        # Wire always meets the TIP of the chevrons (found in review: OFFPAGELEFT-R on the left side put the
        # wire on the tail, arrows pointing away, and its stored Name offset (-77,6) parked the name 0.77"
        # away on top of the function text). Left side = OFFPAGELEFT-L mirrored: SetMirror flips the body
        # about its 10-unit width (hot spot (0,10) -> (10,10)) but NOT the Name display prop, so move it.
        if d == "left":
            cmds[pg].append("esp_offl $PG $ST $OPL %s %d %d %d" % (tq(net), x, y, -(3 + NW(net))))
        else:
            cmds[pg].append("$PG NewOffPageConnector $ST [esp_cs %s] $OPL [esp_pt %d %d]" % (tq(net), x, y - 10))

    nc_list = []
    banks = {}
    for p in S.PARTS:
        pg = p["page"]
        is_hdr = p["part"].startswith("HEADER")
        side_count = {}
        prev_end = {}
        rails = {}
        # walk pins top-to-bottom so stub staggering follows the drawing order
        for pname, c in sorted(p["conn"].items(), key=lambda kv: pins[(p["ref"], kv[0])][1]):
            hx, hy = pins[(p["ref"], pname)]
            d = pin_dir(S, p, pname)
            dx, dy = DIRV[d]
            k = c[0]
            if k == "nc":
                nc_list.append((pg, p["ref"], pname))
                if c[1]:
                    if d == "right":
                        TXT(pg, hx + 15, hy - 8, hx + 15 + CW * len(c[1]) + 10, hy + 8, c[1])
                    else:
                        TXT(pg, hx - 15 - CW * len(c[1]) - 10, hy - 8, hx - 15, hy + 8, c[1])
                continue
            if k == "rail":
                rails.setdefault((d, c[1]), []).append((hx, hy))
                continue
            if k == "bank":
                banks.setdefault((pg, c[2], c[1]), []).append((hx, hy))
                continue
            L = 40
            if is_hdr:
                i = side_count.get(d, 0)
                side_count[d] = i + 1
                L = 40 if i % 2 == 0 else 190
            elif k == "alias" and d == "left":
                L = max(40, NW(c[1]) + 8)
            elif k == "pwr" and dy == 0:
                # a GND symbol hangs ~17 below its stub end: a power T on the next pin (20 pitch) at the same
                # x would be drawn into it, so push that one out
                pv = prev_end.get(d)
                if pv and pv[0] == "gnd" and abs(hy - pv[1]) <= 30 and pv[2] == 40:
                    L = 80
            prev_end[d] = (k, hy, L)
            ex, ey = hx + dx * L, hy + dy * L
            if k == "alias":
                # left pins: name starts at the OUTER end so it never runs into the pin number;
                # other directions: wire midpoint (name runs away from the part)
                aloc = (ex + 4, hy, c[1]) if d == "left" else None
                W(pg, hx, hy, ex, ey, c[1], aloc)
                continue
            W(pg, hx, hy, ex, ey)
            if k == "pwr":
                PWR(pg, c[1], ex, ey, d if dy == 0 else None)
            elif k == "gnd":
                GND(pg, ex, ey)
            elif k == "off":
                if dy != 0:
                    # vertical pin: jog right so the connector (and its text) sit horizontally at the stub end
                    W(pg, ex, ey, ex + 30, ey)
                    ex, d = ex + 30, "right"
                OFF(pg, c[1], ex, ey, d)
                txt = c[2]
                if d == "left":
                    x2 = ex - 10 - 3 - NW(c[1]) - 12
                    TXT(pg, x2 - CW * len(txt) - 10, ey - 8, x2, ey + 8, txt)
                else:
                    x1 = ex + 12 + NW(c[1]) + 12
                    TXT(pg, x1, ey - 8, x1 + CW * len(txt) + 10, ey + 8, txt)
        for (d, net), pts in rails.items():
            dx = DIRV[d][0]
            rx = pts[0][0] + dx * 60
            pts.sort(key=lambda q: q[1])
            for (hx, hy) in pts:
                W(pg, hx, hy, rx, hy)
            for (a, b) in zip(pts, pts[1:]):
                W(pg, rx, a[1], rx, b[1])
            if net == "GND":
                bot = pts[-1][1] + 40
                W(pg, rx, pts[-1][1], rx, bot)
                GND(pg, rx, bot)
            else:
                top = pts[0][1] - 40
                W(pg, rx, pts[0][1], rx, top)
                PWR(pg, net, rx, top)
    # decoupling banks: one straight rail through all pins (PlaceWire breaks at each pin), one symbol
    for (pg, grp, net), pts in banks.items():
        xs = {x for x, _ in pts}
        if len(xs) != 1:
            raise SystemExit("bank %s %s pins not aligned: %s" % (grp, net, sorted(pts)))
        x = xs.pop()
        ys = sorted(y for _, y in pts)
        if net == "GND":
            W(pg, x, ys[0], x, ys[-1] + 30)
            GND(pg, x, ys[-1] + 30)
        else:
            W(pg, x, ys[0] - 30, x, ys[-1])
            PWR(pg, net, x, ys[0] - 30)
    # frames, notes, title blocks
    for pg in S.PAGES:
        for (x1, y1, x2, y2, title) in S.FRAMES[pg]:
            cmds[pg].append("$PG NewGraphicBoxInst $ST [esp_rc %d %d %d %d] [esp_pt %d %d] $::DboValue_NOROTATION" % (x1, y1, x2, y2, x1, y1))
            TXT(pg, x1 + 10, y1 + 6, x2 - 10, y1 + 22, "[ " + title + " ]")
        nx, ny, lines = S.NOTES[pg]
        for i, s in enumerate(lines):
            TXT(pg, nx, ny + 18 * i, nx + 2600, ny + 18 * i + 16, s)
        cmds[pg] += ["set tb [$PG NewTitleBlock $ST $TBS [esp_cs TitleBlock0]]",
                     "$tb SetLocation [esp_pt %d %d]" % (S.PAGE_W - 400, S.PAGE_H - 130),
                     "$tb SetEffectivePropStringValue [esp_cs Title] [esp_cs %s]" % tq(S.TITLE + " - " + pg),
                     "$tb SetEffectivePropStringValue [esp_cs Doc] [esp_cs %s]" % tq(S.DOC),
                     "$tb SetEffectivePropStringValue [esp_cs RevCode] [esp_cs %s]" % tq(S.REV)]
    t = [PRELUDE, "set S $::esp(S); set ST $::esp(ST); set D $::esp(D)",
         "set CS $::esp(lib,capsym)",
         "set VCC [$CS GetGlobalSymbol [esp_cs VCC_BAR] $ST]",
         "set GNDS [$CS GetGlobalSymbol [esp_cs GND] $ST]",
         "set OPL [$CS GetOffPageSymbol [esp_cs OFFPAGELEFT-L] $ST]",
         "proc ::esp_pwr {PG ST VCC name x y nx ny} {",
         "  set g [$PG NewGlobal $ST [esp_cs $name] $VCC [esp_pt [expr {$x-10}] [expr {$y-10}]]]; set hit 0",
         "  set it [$g NewDisplayPropsIter $ST]",
         "  while {1} { set dp [$it NextProp $ST]; if {$dp eq {NULL}} break",
         "    set nm [DboTclHelper_sMakeCString]; $dp GetName $nm",
         "    if {[DboTclHelper_sGetConstCharPtr $nm] eq {Name}} { $dp SetLocation [esp_pt $nx $ny]; incr hit } }",
         "  delete_DboDisplayPropsIter $it",
         "  if {$hit != 1} { error \"esp_pwr $name: Name display prop hits=$hit\" } }",
         "proc ::esp_offl {PG ST OPL name x y nx} {",
         "  set op [$PG NewOffPageConnector $ST [esp_cs $name] $OPL [esp_pt [expr {$x-10}] [expr {$y-10}]]]",
         "  $op SetMirror 1; set hit 0",
         "  set it [$op NewDisplayPropsIter $ST]",
         "  while {1} { set dp [$it NextProp $ST]; if {$dp eq {NULL}} break",
         "    set nm [DboTclHelper_sMakeCString]; $dp GetName $nm",
         "    if {[DboTclHelper_sGetConstCharPtr $nm] eq {Name}} { $dp SetLocation [esp_pt $nx 5]; incr hit } }",
         "  delete_DboDisplayPropsIter $it",
         "  if {$hit != 1} { error \"esp_offl $name: Name display prop hits=$hit\" }",
         "  set h [$op GetOffsetHotSpot $ST]",
         "  if {[DboTclHelper_sGetCPointX $h] != $x || [DboTclHelper_sGetCPointY $h] != $y} { error \"esp_offl $name: hot spot moved\" } }",
         "set TBS [$CS GetTitleBlockSymbol [esp_cs TitleBlock0] $ST]",
         "set fA [$D GetDefaultFont $::DboLib_DEFAULT_FONT_ALIAS $ST]",
         "set fC [$D GetDefaultFont $::DboLib_DEFAULT_FONT_COMMENT $ST]",
         "set n 0"]
    for pg in S.PAGES:
        t.append("set PG $::esp(pg,%s)" % pg)
        t += cmds[pg]
        t.append("$PG MarkModified")
        t.append("incr n %d" % len(cmds[pg]))
    # no-connect flags on instance pins
    t += ["set nc 0; set ncbad {}",
          "proc ::esp_nc {ref pname} {",
          "  set ST $::esp(ST); set it [$::esp(inst,$ref) NewPinsIter $ST]; set hit 0",
          "  while {1} { set pin [$it NextPin $ST]; if {$pin eq {NULL}} break",
          "    set nm [DboTclHelper_sMakeCString]; $pin GetPinName $nm",
          "    if {[DboTclHelper_sGetConstCharPtr $nm] eq $pname} { $pin SetIsNoConnect 1; set hit 1 } }",
          "  delete_DboPartInstPinsIter $it; return $hit }"]
    for (pg, ref, pname) in nc_list:
        t.append("if {[esp_nc %s %s]} {incr nc} else {lappend ncbad %s}" % (ref, tq(pname), tq(ref + "." + pname)))
    t += ["$S MarkAllLibForSave $D",
          "set ok [[$S SaveDesign $D] OK]",
          "$S RemoveDesign $D",
          "foreach k {custom Discrete.olb Connector.olb capsym} { catch { $S RemoveLib $::esp(lib,$k) } }",
          "delete_DboSession $S; $ST -delete; DboTclHelper_sReleaseAllCreatedPtrs",
          "unset ::esp",
          'return "objects=$n nc=$nc ncbad=$ncbad save=$ok"']
    os.makedirs(os.path.dirname(ctx.paths.wires), exist_ok=True)
    with open(ctx.paths.wires, "w") as f:
        json.dump({"wires": wires, "aliases": aliases}, f)
    print("wires:", {k: len(v) for k, v in wires.items()}, "aliases:", {k: len(v) for k, v in aliases.items()})
    return ctx.send("\n".join(t), "C_draw", timeout=600)


# ------------------------------------------------------------------ phase D: project + GUI pass
OPJ = r"""(ExpressProject "%(N)s"
  (ProjectVersion "19981106")
  (ProjectType "PCB")
  (Folder "Design Resources"
    (Folder "Library")
    (File ".\%(n)s.dsn"
      (Type "Schematic Design"))
    (File ".\%(n)s.olb"
      (Type "Schematic Library"))
    (BuildFileAddedOrDeleted "x")
    (CompileFileAddedOrDeleted "x")
    (NoModify))
  (Folder "Outputs")
  (Folder "Referenced Projects")
  (GlobalState
    (FileView
      (Path "Design Resources")
      (Path "Design Resources" ".\%(n)s.dsn")
      (Path "Design Resources" ".\%(n)s.dsn" "SCHEMATIC1")
      (Select "Design Resources"))
    (HierarchyView)
    (Doc
      (Type "COrCapturePMDoc")
      (Frame
        (Placement "44 2 3 -1 -1 -8 -31 0 200 0 230"))
      (Tab 0)))
  (MPSSessionName "USER"))
"""


def phase_d(ctx):
    S = ctx.S
    os.makedirs(ctx.ddir, exist_ok=True)
    opj = ctx.ddir + "/" + S.DESIGN + ".opj"
    with open(opj, "w", newline="\r\n") as f:
        f.write(OPJ % {"N": S.DESIGN, "n": S.DESIGN.lower()})
    wj = json.load(open(ctx.paths.wires))
    # Every abort is a Tcl ERROR (bridge.send_tcl turns it into a non-zero exit); a plain `return "..."`
    # would be reported as success.  Per page: any rejected PlaceWire / PlaceNetAlias / save, or fewer wires
    # on the page than were placed (PlaceWire splits at pins, so onpage >= placed), marks the run failed.
    t = ["if {[catch {Open %s} e]} { error \"D_gui FAILED: OPEN ERR [string range $e 0 200]\" }" % tq(opj),
         "set r {}; set fail 0"]
    pages = ctx.pages
    t += ["proc ::esp_pagewires {pg} {",
          "  set ST [DboState]; set D [GetActivePMDesign]; set SCH [$D GetRootSchematic $ST]; set n -1",
          "  set pit [$SCH NewPagesIter $ST]",
          "  while {1} { set PG [$pit NextPage $ST]; if {$PG eq {NULL}} break",
          "    set pn [DboTclHelper_sMakeCString]; $PG GetName $pn",
          "    if {[DboTclHelper_sGetConstCharPtr $pn] eq $pg} { set n 0; set it [$PG NewWiresIter $ST]; while {[$it NextWire $ST] ne {NULL}} {incr n}; delete_DboPageWiresIter $it } }",
          "  delete_DboSchematicPagesIter $pit; $ST -delete; return $n }",
          "proc ::esp_activedsn {} { set dn [DboTclHelper_sMakeCString]; [GetActivePMDesign] GetName $dn; return [DboTclHelper_sGetConstCharPtr $dn] }"]
    want = (ctx.ddir + "/" + S.DESIGN + ".DSN").replace("/", "\\").upper()
    for pg in pages:
        t.append("if {[catch {OPage SCHEMATIC1 %s} e]} { error \"D_gui FAILED: OPAGE %s ERR [string range $e 0 120]\" }" % (pg, pg))
        t.append("if {[string toupper [esp_activedsn]] ne %s} { error \"D_gui FAILED: WRONG ACTIVE DESIGN [esp_activedsn] before %s\" }" % (tq(want), pg))
        t.append("set w0 [esp_pagewires %s]" % pg)
        t.append("set ok 0; set bad {}")
        for (x1, y1, x2, y2) in wj["wires"][pg]:
            t.append("if {[catch {PlaceWire %.2f %.2f %.2f %.2f} e]} {lappend bad [string range $e 0 60]} else {incr ok}" % (x1 / 100, y1 / 100, x2 / 100, y2 / 100))
        t.append("set aok 0")
        for (x, y, nm) in wj["aliases"][pg]:
            t.append("if {[catch {PlaceNetAlias %.2f %.2f %s} e]} {lappend bad [string range $e 0 60]} else {incr aok}" % (x / 100, y / 100, tq(nm)))
        t.append("if {[catch {Menu \"File::Save\"} e]} { lappend bad \"SAVE [string range $e 0 60]\" }")
        t.append("set onpage [expr {[esp_pagewires %s] - $w0}]" % pg)
        t.append('lappend r "%s placed=$ok aliases=$aok bad=[llength $bad] onpage=$onpage/%d [lrange $bad 0 2]"' % (pg, len(wj["wires"][pg])))
        t.append("if {[llength $bad] > 0 || $ok != %d || $aok != %d || $onpage < %d} { set fail 1 }"
                 % (len(wj["wires"][pg]), len(wj["aliases"][pg]), len(wj["wires"][pg])))
    t += ["if {[catch {Menu \"File::Save\"} e]} { lappend r \"SAVE ERR [string range $e 0 120]\"; set fail 1 } else { lappend r saved }",
          "if {$fail} { error \"D_gui FAILED: [join $r { | }]\" }",
          "join $r { | }"]
    return ctx.send("\n".join(t), "D_gui", timeout=300)


PHASES = (("A", phase_a), ("B", phase_b), ("C", phase_c), ("D", phase_d))


def check_result(phase, out):
    """A Tcl phase that ends normally still reports failures in its return text; turn those into an exit.
    Returns the list of problems (empty = good); dry runs return "" and are not checked."""
    if not out:
        return []
    probs = []
    if phase == "A":
        m = re.search(r"saveLib=(\S+) badPinNumbers=(\S+)", out)
        if not m:
            probs.append("no saveLib / badPinNumbers in the result")
        else:
            if m.group(1) != "1":
                probs.append("SaveLib failed (saveLib=%s)" % m.group(1))
            if m.group(2) != "0":
                probs.append("%s pin number(s) could not be set" % m.group(2))
    elif phase == "C":
        m = re.search(r"ncbad=(.*?) save=(\S+)", out)
        if not m:
            probs.append("no ncbad / save in the result")
        else:
            if m.group(1).strip():
                probs.append("no-connect flag not set on: " + m.group(1).strip())
            if m.group(2) != "1":
                probs.append("SaveDesign failed (save=%s)" % m.group(2))
    return probs


def check_pages(S, pages):
    """--pages must name pages of the spec (exact spelling), each once: an unknown name would crash phase D after the
    page list was recorded, and a repeated one would draw that page twice."""
    if not pages:
        return
    unknown = [p for p in pages if p not in S.PAGES]
    if unknown:
        raise SystemExit("--pages: unknown page(s) %s; the spec has %s" % (unknown, list(S.PAGES)))
    twice = sorted({p for p in pages if pages.count(p) > 1})
    if twice:
        raise SystemExit("--pages: %s listed more than once" % twice)


def d_started_path(paths):
    return paths.root + "/D_pages_started.txt"


def existing_designs(ddir):
    """Names of the .DSN files in the design folder of a run (whatever the design is called)."""
    try:
        return sorted(f for f in os.listdir(ddir) if f.upper().endswith(".DSN"))
    except FileNotFoundError:
        return []
    except OSError as e:
        raise SystemExit("cannot check %s for an existing design: %s" % (ddir, e))


def guard_rerun(ctx, phase):
    """Refuse the re-runs that damage a run folder; main calls this before it writes any file.
    A run that already has a design: phases A, B and all (A would delete its .OLB before B notices), and every dry run
    (it would replace the expected_nets.json, wires.json and .opj that belong to the design).
    Live phase D on a page that a previous D already drew: PlaceWire would add a second copy of every wire."""
    if ctx.dry or phase in ("A", "B", "all"):
        dsn = existing_designs(ctx.ddir)
        if dsn:
            raise SystemExit("design exists, use a new --run: %s/%s" % (ctx.ddir, dsn[0]))
    if ctx.dry:
        return
    if phase in ("D", "all"):
        p = d_started_path(ctx.paths)
        done = open(p).read().split() if os.path.exists(p) else []
        again = [pg for pg in (ctx.pages or ctx.S.PAGES) if pg in done]
        if again:
            raise SystemExit("phase D already drew %s in this run; wires would be doubled.  Rebuild with a new --run." % again)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("phase", nargs="?", default="all", choices=["A", "B", "C", "D", "all"])
    skillcfg.add_common_args(ap)
    ap.add_argument("--dry", action="store_true",
                    help="generate the files only, do not contact Capture; refused when the run already has a .DSN")
    ap.add_argument("--pins", default=None, help="phase B pin dump to use instead of <run>/pins.txt (dry runs)")
    ap.add_argument("--pages", default=None, help='phase D: only these pages, e.g. "MCU IO" (default: all)')
    a = ap.parse_args(argv)
    cfg, paths, S = skillcfg.resolve(a)
    pages = a.pages.split() if a.pages else None
    check_pages(S, pages)
    ctx = Ctx(S, cfg, paths, dry=a.dry, pins=a.pins, pages=pages)
    guard_rerun(ctx, a.phase)
    os.makedirs(paths.root, exist_ok=True)
    os.makedirs(paths.design, exist_ok=True)
    write_expected_nets(S, paths.expected)
    for ph, fn in PHASES:
        if a.phase in (ph, "all"):
            if ph == "D" and not ctx.dry:
                with open(d_started_path(paths), "a") as f:     # before sending: a D that dies half-way still counts
                    f.write(" ".join(ctx.pages or S.PAGES) + "\n")
            probs = check_result(ph, fn(ctx))
            if probs:
                raise SystemExit("phase %s failed: %s" % (ph, "; ".join(probs)))


if __name__ == "__main__":
    main()
