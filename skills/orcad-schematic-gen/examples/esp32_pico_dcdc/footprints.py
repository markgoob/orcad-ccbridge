"""Footprint builders of the ESP32-PICO-D4 example: Allegro 17.2 package symbols for parts that a library
usually lacks.  Every dimension comes from the vendor drawing named in SOURCES; units are mm.

Run:   python scripts/build_fp.py --builders examples/esp32_pico_dcdc/footprints.py [name ...]
Check: python scripts/check_fp.py --builders examples/esp32_pico_dcdc/footprints.py

Only the four footprints derived from the vendor datasheets below are provided.  The generic passives and
connectors named in spec.py (r0603, c0402, l0402, header_*, ...) are NOT shipped: they are the names the
example was made with and must be mapped to footprints of yours.
"""

SILK = "PACKAGE GEOMETRY/SILKSCREEN_TOP"
ASSY = "PACKAGE GEOMETRY/ASSEMBLY_TOP"
BOUND = "PACKAGE GEOMETRY/PLACE_BOUND_TOP"
SW = 0.15  # silk width

SOURCES = {
    "qfn-48_h0p94_p0p50_ep": "ESP32-PICO Series Datasheet v1.5, Fig.16 PCB Land Pattern (p.59)",
    "vson-10_h1p00_p0p50_ep": "TI SLVS577E (TPS6120x), DRC0010J Example Board Layout",
    "ant_3p20x1p60xh1p30_smd_2p": "Johanson 2450AT18A100E-AEC datasheet 12/22/2017, Mounting Considerations",
    "ufl_2p60x3p00xh1p25_smd_3p": "Hirose U.FL series catalog Feb.1.2023 p.3, U.FL-R-SMT-1 Recommended PCB Mounting Pattern",
}


def pad_name(w, h):
    f = lambda v: ("%.2f" % v).replace(".", "P")
    return ("SQU_%s_MM" % f(w)) if abs(w - h) < 1e-9 else ("REC_%sX%s_MM" % (f(w), f(h)))


def fp_qfn48():
    n = "qfn-48_h0p94_p0p50_ep"
    L = []
    pa = pad_name(0.68, 0.25)
    # Fig.16 note 1: pins 1-48 copper-defined, pin 49 SOLDER-MASK-defined -> copper 4.70, mask opening 4.50
    pe = "SQU_4P70_SM4P50_MM"
    L += ['fpPad("%s" 0.68 0.25)' % pa, 'fpPadEx("%s" 4.70 4.70 4.50 4.50 4.50 4.50)' % pe]
    # Fig.16: 6.73 is the CENTER-to-center span of opposite pad rows (pads run 3.025..3.705),
    # not the outer extent -- building it as outer extent made the corner pads overlap (DRC).
    c, p0 = 6.73 / 2, 2.75
    for i in range(1, 49):
        if i <= 12:
            x, y, r = -c, p0 - 0.5 * (i - 1), 0
        elif i <= 24:
            x, y, r = -p0 + 0.5 * (i - 13), -c, 90
        elif i <= 36:
            x, y, r = c, -p0 + 0.5 * (i - 25), 0
        else:
            x, y, r = p0 - 0.5 * (i - 37), c, 90
        L.append('fpPin("%s" %.4f %.4f "%d" %d.0)' % (pa, x, y, i, r))
    L.append('fpPin("%s" 0.0 0.0 "49" 0.0)' % pe)
    L.append('fpRect(-3.5 -3.5 3.5 3.5 nil "%s")' % ASSY)
    L.append('fpLine(list(-3.5:3.0 -3.0:3.5) 0.0 "%s")' % ASSY)
    L.append('fpRect(-4.1 -4.1 4.1 4.1 t "%s")' % BOUND)
    s = 3.95
    for sx, sy in ((-1, 1), (1, 1), (1, -1), (-1, -1)):
        L.append('fpLine(list(%.2f:%.2f %.2f:%.2f %.2f:%.2f) %.2f "%s")' % (sx * s, sy * 3.25, sx * s, sy * s, sx * 3.25, sy * s, SW, SILK))
    L.append('fpLine(list(-4.4:3.0 -4.4:2.5) 0.3 "%s")' % SILK)
    L.append('fpLabels(0.0 4.8 "ESP32-PICO-D4 QFN48 7X7 / HEIGHT:0.94 MM" -5.0)')
    return n, L


def fp_vson10():
    n = "vson-10_h1p00_p0p50_ep"
    L = []
    pa = pad_name(0.60, 0.24)
    pe = pad_name(1.65, 2.40)
    L += ['fpPad("%s" 0.60 0.24)' % pa, 'fpPad("%s" 1.65 2.40)' % pe]
    for i in range(1, 11):
        if i <= 5:
            x, y = -1.4, 1.0 - 0.5 * (i - 1)
        else:
            x, y = 1.4, -1.0 + 0.5 * (i - 6)
        L.append('fpPin("%s" %.4f %.4f "%d" 0.0)' % (pa, x, y, i))
    L.append('fpPin("%s" 0.0 0.0 "11" 0.0)' % pe)
    L.append('fpRect(-1.5 -1.5 1.5 1.5 nil "%s")' % ASSY)
    L.append('fpLine(list(-1.5:1.1 -1.1:1.5) 0.0 "%s")' % ASSY)
    L.append('fpRect(-1.95 -1.75 1.95 1.75 t "%s")' % BOUND)
    L.append('fpLine(list(-0.9:1.65 0.9:1.65) %.2f "%s")' % (SW, SILK))
    L.append('fpLine(list(-0.9:-1.65 0.9:-1.65) %.2f "%s")' % (SW, SILK))
    L.append('fpLine(list(-1.7:1.6 -1.3:1.6) %.2f "%s")' % (SW, SILK))   # pin-1 mark above pad 1, inside courtyard
    L.append('fpLabels(0.0 2.4 "TI DRC0010J VSON-10 3X3 / HEIGHT:1.0 MM" -2.6)')
    return n, L


def fp_ant():
    n = "ant_3p20x1p60xh1p30_smd_2p"
    pa = pad_name(0.80, 1.60)
    L = ['fpPad("%s" 0.80 1.60)' % pa,
         'fpPin("%s" -1.7 0.0 "1" 0.0)' % pa,
         'fpPin("%s" 1.7 0.0 "2" 0.0)' % pa,
         'fpRect(-1.6 -0.8 1.6 0.8 nil "%s")' % ASSY,
         'fpRect(-2.35 -1.05 2.35 1.05 t "%s")' % BOUND,
         'fpLine(list(-1.0:1.0 1.0:1.0) %.2f "%s")' % (SW, SILK),
         'fpLine(list(-1.0:-1.0 1.0:-1.0) %.2f "%s")' % (SW, SILK),
         'fpLine(list(-2.55:0.6 -2.55:-0.6) 0.3 "%s")' % SILK,
         'fpText("PIN1=FEED PIN2=NC / KEEP ALL COPPER AND GND OUT UNDER AND AROUND ANTENNA" 0.0 -3.4 "2" "PACKAGE GEOMETRY/DIMENSION")',
         'fpLabels(0.0 1.8 "JOHANSON 2450AT18A100E / HEIGHT:1.3 MM" -2.6)']
    return n, L


def fp_ufl():
    n = "ufl_2p60x3p00xh1p25_smd_3p"
    ps = pad_name(1.00, 1.05)
    pg = pad_name(1.05, 2.20)
    L = ['fpPad("%s" 1.00 1.05)' % ps, 'fpPad("%s" 1.05 2.20)' % pg,
         'fpPin("%s" 0.0 -1.525 "1" 0.0)' % ps,
         'fpPin("%s" -1.475 0.0 "2" 0.0)' % pg,
         'fpPin("%s" 1.475 0.0 "3" 0.0)' % pg,
         'fpRect(-1.3 -1.3 1.3 1.3 nil "%s")' % ASSY,
         'fpRect(-2.2 -2.3 2.2 1.35 t "%s")' % BOUND,
         'fpLine(list(-0.8:1.5 0.8:1.5) %.2f "%s")' % (SW, SILK),
         'fpText("HIROSE U.FL-R-SMT-1 / PIN1=SIG PIN2,3=GND / NO TRACES BETWEEN GND PADS" 0.0 -3.3 "2" "PACKAGE GEOMETRY/DIMENSION")',
         'fpLabels(0.0 2.2 "HEIGHT:1.25 MM" -4.0)']
    return n, L


BUILDERS = [fp_qfn48, fp_vson10, fp_ant, fp_ufl]
