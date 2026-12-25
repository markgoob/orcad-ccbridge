"""Smallest working spec: one A3 page, a header feeding an RC low-pass, and one test pad on an off-page net.

Run it phase by phase, not with 'all': Capture has to be restarted between C and D (SKILL.md section 5, step 4), or
phase D may draw the wires in another open design.

    python scripts/gen_dsn.py A --spec examples/minimal/spec.py --run m1
    python scripts/gen_dsn.py B --spec examples/minimal/spec.py --run m1
    python scripts/gen_dsn.py C --spec examples/minimal/spec.py --run m1
    (restart Capture, SKILL.md section 5, steps 2 and 4)
    python scripts/gen_dsn.py D --spec examples/minimal/spec.py --run m1

Coordinates are Capture DB units (1/100 inch, Y grows downward).  Page size is in mil (A3 landscape).
Connection kinds per pin (conn = {pin name: kind}):
  ("pwr", NET)        stub + VCC_BAR global named NET
  ("gnd",)            stub + GND global
  ("off", NET, TEXT)  stub + off-page connector NET, function TEXT beside it
  ("alias", NET)      stub wire carrying net alias NET
  ("rail", NET)       pins of one part on one side joined by a rail, one VCC_BAR NET at the top
  ("bank", NET, GROUP) decoupling-bank style, see examples/esp32_pico_dcdc/spec.py
  ("nc", TEXT)        no-connect flag on the pin (TEXT shown beside it, may be "")
Footprint names are plain strings: use names that exist in YOUR Allegro library.
"""

PAGE_W_MIL, PAGE_H_MIL = 16535, 11693          # A3 landscape
PAGE_W, PAGE_H = PAGE_W_MIL // 10, PAGE_H_MIL // 10
DESIGN = "MINI_RC"
TITLE = "MINIMAL RC LOW-PASS EXAMPLE"
DOC = "MINI_RC"
REV = "A"
OLB = DESIGN + ".OLB"
PAGES = ["MAIN"]

# custom library parts: pins per side, slot order top to bottom; type IN=0 IO=1 OUT=2 PAS=4 POWER=7
LIBPARTS = {
    "TP": dict(ref="TP", fp="tp_1p00_smd", left=[("1", "1", 4)], right=[], width=50, pitch=20,
               desc="SMD test point"),
}

# built-in 17.2 library parts: package -> (olb, {pin name: (pin number, stub direction)})
BUILTIN = {
    "R": ("Discrete.olb", {"1": ("1", "up"), "2": ("2", "down")}),
    "CAP NP": ("Discrete.olb", {"1": ("1", "up"), "2": ("2", "down")}),
    "HEADER 2": ("Connector.olb", {str(i): (str(i), "right") for i in (1, 2)}),
}


def P(ref, part, page, x, y, value, fp, conn, mpn="", rot=0):
    return dict(ref=ref, part=part, page=page, x=x, y=y, value=value, fp=fp, conn=conn, mpn=mpn, rot=rot)


G = ("gnd",)
PARTS = [
    P("J1", "HEADER 2", "MAIN", 420, 640, "IN", "header_1x2_p2p54_dip_180m", {"1": ("pwr", "VIN"), "2": G}),
    P("R1", "R", "MAIN", 860, 640, "1K", "r0603", {"1": ("pwr", "VIN"), "2": ("alias", "OUT")}),
    P("C1", "CAP NP", "MAIN", 1060, 640, "100nF", "c0603", {"1": ("alias", "OUT"), "2": G}),
    P("TP1", "TP", "MAIN", 1400, 640, "TP", "tp_1p00_smd", {"1": ("off", "OUT", "OUT: filtered output")}),
]

FRAMES = {"MAIN": [(300, 300, 1800, 900, "RC LOW-PASS")]}
NOTES = {"MAIN": (320, 940, ["1. Minimal spec: see SKILL.md section 'How to write a spec'."])}

# BOM: refs -> (LCSC part number, MPN, manufacturer); ASCII only (these strings go into Capture through Tcl)
BOM_BY_REF = {"R1": ("C21190", "0603WAF1001T5E", "UNI-ROYAL"), "C1": ("C14663", "CC0603KRX7R9BB104", "Yageo")}
DNP_REFS = set()


def bom_props(p):
    """User properties written onto the placed instance (ordered)."""
    d = {}
    if p["ref"] in BOM_BY_REF:
        lcsc, mpn, mfr = BOM_BY_REF[p["ref"]]
        d.update(LCSC=lcsc, MPN=mpn, Manufacturer=mfr)
    if p["ref"] in DNP_REFS:
        d["DNP"] = "YES"
    return d
