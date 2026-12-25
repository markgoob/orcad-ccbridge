"""ESP32-PICO-D4 + TPS61201 buck-boost (VIN 1.0~5.0 V -> 3V3) -- single source of truth.

Example spec for the orcad-schematic-gen scripts.  Run it phase by phase, not with 'all': Capture has to be restarted
between C and D (SKILL.md section 5, step 4), or phase D may draw the wires in another open design.
    python scripts/gen_dsn.py A --spec <this file> --run r1      then B, then C with the same options
    (restart Capture, SKILL.md section 5, steps 2 and 4)
    python scripts/gen_dsn.py D --spec <this file> --run r1
Footprint names are plain strings.  Names such as r0603 / header_2x10_p2p54_dip_180m are the names this example
was made with; no footprints are shipped for them: map every name in FP / LIBPARTS to a footprint of YOUR library
(or build the four datasheet-derived ones with examples/esp32_pico_dcdc/footprints.py).

Module attributes the scripts read (see examples/minimal/spec.py for the smallest working spec):
  PAGE_W_MIL, PAGE_H_MIL, PAGE_W, PAGE_H, DESIGN, TITLE, DOC, REV, OLB, PAGES,
  LIBPARTS (custom symbols), BUILTIN (17.2 library packages + pin map), PARTS, FRAMES, NOTES, bom_props(part)

Coordinates are Capture DB units (1/100 inch, Y grows downward). Page = A0 landscape.
Connection kinds per pin:
  ("pwr", NET)        stub + VCC_BAR global named NET
  ("gnd",)            stub + GND global
  ("off", NET, TEXT)  stub + off-page connector NET, function TEXT beside it
  ("alias", NET)      stub wire carrying net alias NET
  ("rail", NET)       pins of one part on one side joined by a rail, one VCC_BAR NET at the top
  ("nc", TEXT)        no-connect flag on the pin (TEXT shown beside it, may be "")
"""

PAGE_W_MIL, PAGE_H_MIL = 46811, 33110          # A0 landscape
PAGE_W, PAGE_H = PAGE_W_MIL // 10, PAGE_H_MIL // 10
DESIGN = "ESP32_PICO_DCDC"
TITLE = "ESP32-PICO-D4 + BUCK-BOOST 1.0~5.0V TO 3V3"
DOC = "ESP32_PICO_DCDC"
REV = "A"

# ---------------------------------------------------------------- custom library parts
# side: L/R ; slot: row index (pitch below) ; type: IN=0 IO=1 OUT=2 PAS=4 POWER=7
ESP_LEFT = [
    ("VDDA_1", "1", 4), ("VDDA_43", "43", 4), ("VDDA_46", "46", 4), ("VDDA3P3_3", "3", 4),
    ("VDDA3P3_4", "4", 4), ("VDD3P3_RTC", "19", 4), ("VDD3P3_CPU", "37", 4), ("VDD_SDIO", "26", 4),
    None, ("EN", "9", 0), None, ("LNA_IN", "2", 1), None,
    ("XTAL_N_NC", "44", 4), ("XTAL_P_NC", "45", 4), ("CAP2_NC", "47", 4), ("CAP1_NC", "48", 4),
    None, ("GND_EPAD", "49", 4),
]
ESP_RIGHT = [
    ("IO0", "23", 1), ("U0TXD/IO1", "41", 1), ("IO2", "22", 1), ("U0RXD/IO3", "40", 1),
    ("IO4", "24", 1), ("IO5", "34", 1), ("MTDI/IO12", "18", 1), ("MTCK/IO13", "20", 1),
    ("MTMS/IO14", "17", 1), ("MTDO/IO15", "21", 1), ("IO18", "35", 1), ("IO19", "38", 1),
    ("IO21", "42", 1), ("IO22", "39", 1), ("IO23", "36", 1), ("IO25", "14", 1),
    ("IO26", "15", 1), ("IO27", "16", 1), ("IO32", "12", 1), ("IO33", "13", 1),
    ("IO34", "10", 0), ("IO35", "11", 0), ("SENSOR_VP/IO36", "5", 0), ("SENSOR_CAPP/IO37", "6", 0),
    ("SENSOR_CAPN/IO38", "7", 0), ("SENSOR_VN/IO39", "8", 0), None,
    ("IO16/FLASH_CS", "25", 1), ("IO17/FLASH_SIO1", "27", 1), ("SD2/IO9", "28", 1), ("SD3/IO10", "29", 1),
    ("CMD/IO11", "30", 1), ("CLK/IO6", "31", 1), ("SD0/IO7", "32", 1), ("SD1/IO8", "33", 1),
]
TPS_LEFT = [("VIN", "5", 7), ("L", "3", 4), ("EN", "6", 0), ("UVLO", "7", 0), ("PS", "8", 0), None, ("GND", "9", 7)]
TPS_RIGHT = [("VOUT", "2", 7), ("FB", "10", 0), ("VAUX", "1", 7), None, None, None, ("PGND", "4", 7), ("EP_PGND", "11", 7)]

LIBPARTS = {
    "ESP32-PICO-D4": dict(ref="U", fp="qfn-48_h0p94_p0p50_ep", left=ESP_LEFT, right=ESP_RIGHT, width=360, pitch=20,
                          desc="Espressif ESP32-PICO-D4 SiP, 4MB flash, 40MHz xtal (NRND)"),
    "TPS61201": dict(ref="U", fp="vson-10_h1p00_p0p50_ep", left=TPS_LEFT, right=TPS_RIGHT, width=200, pitch=20,
                     desc="TI TPS61201DRCR boost w/ down-conversion, fixed 3.3V, VIN 0.3~5.5V"),
    "2450AT18A100E": dict(ref="ANT", fp="ant_3p20x1p60xh1p30_smd_2p", left=[("FEED", "1", 1)], right=[("NC", "2", 4)],
                          width=100, pitch=20, desc="Johanson 2.4GHz chip antenna"),
    "U.FL-R-SMT-1": dict(ref="J", fp="ufl_2p60x3p00xh1p25_smd_3p", left=[("SIG", "1", 1)],
                         right=[("GND_2", "2", 7), ("GND_3", "3", 7)], width=120, pitch=20,
                         desc="Hirose U.FL receptacle"),
    "TP": dict(ref="TP", fp="tp_1p00_smd", left=[("1", "1", 4)], right=[], width=50, pitch=20,
               desc="SMD test point"),
    # 0.2" pitch header symbols: the built-in HEADER 10X2 / HEADER 6 are 0.1" pitch, too tight for an
    # off-page connector + function text on every pin. Footprints stay the header_* names used in this example.
    "CONN_2X10": dict(ref="J", fp="header_2x10_p2p54_dip_180m",
                      left=[(str(i), str(i), 4) for i in range(1, 20, 2)],
                      right=[(str(i), str(i), 4) for i in range(2, 21, 2)], width=80, pitch=20,
                      desc="2x10 2.54mm header (odd pins left, even pins right)"),
    "USB_C_24P": dict(ref="J", fp="usb-24_dx07s024jj2",
                      left=[("VBUS_A4", "A4", 7), ("VBUS_A9", "A9", 7), ("VBUS_B4", "B4", 7), ("VBUS_B9", "B9", 7), None,
                            ("CC1", "A5", 1), ("CC2", "B5", 1), None,
                            ("DP1", "A6", 1), ("DP2", "B6", 1), ("DN1", "A7", 1), ("DN2", "B7", 1), None,
                            ("SBU1", "A8", 1), ("SBU2", "B8", 1), None, ("H1", "H1", 4), ("H2", "H2", 4)],
                      right=[("GND_A1", "A1", 7), ("GND_A12", "A12", 7), ("GND_B1", "B1", 7), ("GND_B12", "B12", 7),
                             ("SHELL_G1", "G1", 4), ("SHELL_G1_1", "G1_1", 4), ("SHELL_G2", "G2", 4),
                             ("SHELL_G2_1", "G2_1", 4), ("SHELL_G3", "G3", 4), ("SHELL_G4", "G4", 4), None,
                             ("TX1P", "A2", 1), ("TX1N", "A3", 1), ("TX2P", "B2", 1), ("TX2N", "B3", 1),
                             ("RX1P", "B11", 1), ("RX1N", "B10", 1), ("RX2P", "A11", 1), ("RX2N", "A10", 1)],
                      width=140, pitch=20, desc="JAE DX07S024JJ2 USB Type-C receptacle (24P); pad names must match your footprint"),
    "CH340C": dict(ref="U", fp="soic-16_h1p75_p1p27",
                   left=[("VCC", "16", 7), ("V3", "4", 7), ("GND", "1", 7), None, ("UD+", "5", 1), ("UD-", "6", 1)],
                   right=[("TXD", "2", 2), ("RXD", "3", 0), None, ("DTR#", "13", 2), ("RTS#", "14", 2), None,
                          ("CTS#", "9", 0), ("DSR#", "10", 0), ("RI#", "11", 0), ("DCD#", "12", 0), None,
                          ("OUT#", "8", 2), ("NC", "7", 4), ("R232", "15", 0)],
                   width=120, pitch=20, desc="WCH CH340C USB-UART, SOP-16, internal clock (CH340DS1 v3C)"),
    "USBLC6-2SC6": dict(ref="U", fp="sot23-6_h1p45_p0p95",
                        left=[("IO1_1", "1", 1), ("IO1_6", "6", 1), ("IO2_3", "3", 1), ("IO2_4", "4", 1)],
                        right=[("VBUS", "5", 7), ("GND", "2", 7)], width=100, pitch=20,
                        desc="ST USBLC6-2SC6 USB ESD (DS4260 rev7): 1&6=I/O1, 3&4=I/O2, 2=GND, 5=VBUS"),
    "NPN_SOT23": dict(ref="Q", fp="sot23-3_h1p12_p0p95", left=[("B", "1", 0)], right=[("C", "3", 4), ("E", "2", 4)],
                      width=60, pitch=20, desc="NPN SOT-23 (MMBT3904: 1=B 2=E 3=C)"),
    "NMOS_SOT23": dict(ref="Q", fp="sot23-3_h1p12_p0p95", left=[("G", "1", 0)], right=[("D", "3", 4), ("S", "2", 4)],
                       width=60, pitch=20, desc="N-MOSFET SOT-23 (1=G 2=S 3=D)"),
    "CONN_1X6": dict(ref="J", fp="header_1x6_p2p54_dip_180m", left=[],
                     right=[(str(i), str(i), 4) for i in range(1, 7)], width=80, pitch=20,
                     desc="1x6 2.54mm header"),
}
OLB = DESIGN + ".OLB"

# ---------------------------------------------------------------- built-in parts (17.2 library, measured)
# (the folder of Discrete.olb / Connector.olb / capsym.olb comes from the config: capture_library)
BUILTIN = {   # package -> (olb, {pin name: (pin number, stub direction)})
    "R": ("Discrete.olb", {"1": ("1", "up"), "2": ("2", "down")}),
    "CAP NP": ("Discrete.olb", {"1": ("1", "up"), "2": ("2", "down")}),
    "CAPACITOR POL": ("Discrete.olb", {"1": ("1", "up"), "2": ("2", "down")}),
    "INDUCTOR": ("Discrete.olb", {"1": ("1", "up"), "2": ("2", "down")}),
    "LED": ("Discrete.olb", {"ANODE": ("2", "left"), "CATHODE": ("1", "right")}),
    "DIODE": ("Discrete.olb", {"A": ("2", "left"), "K": ("1", "right")}),
    "DIODE TS": ("Discrete.olb", {"ANODE": ("2", "left"), "CATHODE": ("1", "right")}),
    "SW TACT-SPST-C": ("Discrete.olb", {"1": ("1", "down"), "2": ("2", "down")}),
    "HEADER 2": ("Connector.olb", {str(i): (str(i), "right") for i in (1, 2)}),
    "HEADER 6": ("Connector.olb", {str(i): (str(i), "right") for i in range(1, 7)}),
    "HEADER 10X2": ("Connector.olb", {str(i): (str(i), "right" if i % 2 else "left") for i in range(1, 21)}),
}

# ---------------------------------------------------------------- footprints (names this example was made with unless custom; map to your library)
FP = dict(R0402="r0402", R0603="r0603", R0805="r0805", C0402="c0402", C0603="c0603", C0805="c0805", C1206="c1206",
          C7343="EIA_7343_31", L4040="l_4p00x4p00xh3p10_smd_2p", SOD123F="sod123f_1p60x2p70xh1p20_smd_2p", L0402="l0402", LED="led0603_g",
          TVS="sod123f_1p60x2p70xh1p20_smd_2p", SW="sw-2_2p90x3p90xh2p10_p4p15_smd",
          H2="header_1x2_p2p54_dip_180m", H6="header_1x6_p2p54_dip_180m", H20="header_2x10_p2p54_dip_180m")

PAGES = ["POWER", "MCU", "IO"]


def P(ref, part, page, x, y, value, fp, conn, mpn="", rot=0):
    return dict(ref=ref, part=part, page=page, x=x, y=y, value=value, fp=fp, conn=conn, mpn=mpn, rot=rot)


def bank(group, net):
    """Decoupling-bank style (a drawing convention of this example): CAP NP rotated 90 deg, stacked at BANK_PITCH;
    every pin 1 on one vertical NET rail (one power symbol on top), every pin 2 on one GND rail
    (one GND symbol at the bottom). CAP NP rot=1 at origin (x,y): pin1=(x-10,y+10), pin2=(x+20,y+10)."""
    return {"1": ("bank", net, group), "2": ("bank", "GND", group)}


BANK_PITCH = 20


G = ("gnd",)
def pwr(n): return ("pwr", n)
def al(n): return ("alias", n)

PARTS = [
    # ===== POWER page =====
    P("J1", "HEADER 2", "POWER", 420, 640, "BAT/DC IN 1.0~5.0V", FP["H2"], {"1": pwr("VBAT"), "2": G}),
    P("D1", "DIODE TS", "POWER", 820, 640, "SMF5.0A", FP["TVS"], {"CATHODE": pwr("VBAT"), "ANODE": G}, "SMF5.0A"),
    # power path: USB VBUS -> D3 -> VIN ; VBAT -> Q3 (high-side NMOS, gate from 3V3) || D4 -> VIN ; VBUS on -> Q4 kills Q3
    P("D3", "DIODE", "POWER", 480, 1460, "B140S1F", FP["SOD123F"], {"A": pwr("VBUS"), "K": pwr("VIN")}, "B140S1F-7"),
    P("Q3", "NMOS_SOT23", "POWER", 760, 1440, "SI2312CDS", "sot23-3_h1p12_p0p95", {"G": al("PP_GATE"), "D": pwr("VIN"), "S": pwr("VBAT")}, "SI2312CDS-T1-GE3"),
    P("D4", "DIODE", "POWER", 1100, 1460, "B140S1F", FP["SOD123F"], {"A": pwr("VBAT"), "K": pwr("VIN")}, "B140S1F-7"),
    P("R13", "R", "POWER", 520, 1760, "100K", FP["R0603"], {"1": pwr("3V3"), "2": al("PP_GATE")}),
    P("Q4", "NPN_SOT23", "POWER", 760, 1780, "MMBT3904", "sot23-3_h1p12_p0p95", {"B": al("PP_BASE"), "C": al("PP_GATE"), "E": G}, "MMBT3904"),
    P("R14", "R", "POWER", 1100, 1760, "10K 1%", FP["R0603"], {"1": pwr("VBUS"), "2": al("PP_BASE")}),
    P("R15", "R", "POWER", 1260, 1760, "100K", FP["R0603"], {"1": al("PP_BASE"), "2": G}),
    P("C1", "CAP NP", "POWER", 1120, 560, "1nF/50V C0G", FP["C0603"], bank("B_VIN", "VIN"), rot=1),
    P("C2", "CAP NP", "POWER", 1120, 580, "10nF/50V X7R", FP["C0603"], bank("B_VIN", "VIN"), rot=1),
    P("C3", "CAP NP", "POWER", 1120, 600, "0.1uF/50V X7R", FP["C0603"], bank("B_VIN", "VIN"), rot=1),
    P("C4", "CAP NP", "POWER", 1120, 620, "1uF/16V X7R", FP["C0603"], bank("B_VIN", "VIN"), rot=1),
    P("C5", "CAP NP", "POWER", 1120, 640, "10uF/25V X5R", FP["C0805"], bank("B_VIN", "VIN"), rot=1),
    P("C6", "CAP NP", "POWER", 1120, 660, "22uF/25V X5R", FP["C1206"], bank("B_VIN", "VIN"), rot=1),
    P("L1", "INDUCTOR", "POWER", 1860, 520, "2.2uH XAL4020-222", FP["L4040"], {"1": pwr("VIN"), "2": al("DCDC_SW")}, "XAL4020-222MEC"),
    P("U1", "TPS61201", "POWER", 2160, 620, "TPS61201DRCR", LIBPARTS["TPS61201"]["fp"], {
        "VIN": pwr("VIN"), "L": al("DCDC_SW"), "EN": al("DCDC_EN"), "UVLO": al("DCDC_VAUX"), "PS": al("DCDC_PS"),
        "GND": G, "VOUT": pwr("3V3"), "FB": pwr("3V3"), "VAUX": al("DCDC_VAUX"), "PGND": G, "EP_PGND": G}, "TPS61201DRCR"),
    P("R1", "R", "POWER", 1860, 900, "0R", FP["R0603"], {"1": pwr("VIN"), "2": al("DCDC_EN")}),
    P("C7", "CAP NP", "POWER", 2660, 900, "1uF/16V X7R", FP["C0603"], {"1": al("DCDC_VAUX"), "2": G}),
    P("R2", "R", "POWER", 2840, 900, "0R", FP["R0603"], {"1": al("DCDC_PS"), "2": G}),
    P("R3", "R", "POWER", 2980, 900, "0R (DNP)", FP["R0603"], {"1": al("DCDC_VAUX"), "2": al("DCDC_PS")}),
    P("C8", "CAP NP", "POWER", 3420, 560, "1nF/50V C0G", FP["C0603"], bank("B_3V3", "3V3"), rot=1),
    P("C9", "CAP NP", "POWER", 3420, 580, "10nF/50V X7R", FP["C0603"], bank("B_3V3", "3V3"), rot=1),
    P("C10", "CAP NP", "POWER", 3420, 600, "0.1uF/50V X7R", FP["C0603"], bank("B_3V3", "3V3"), rot=1),
    P("C11", "CAP NP", "POWER", 3420, 620, "1uF/16V X7R", FP["C0603"], bank("B_3V3", "3V3"), rot=1),
    P("C12", "CAP NP", "POWER", 3420, 640, "10uF/25V X5R", FP["C0805"], bank("B_3V3", "3V3"), rot=1),
    P("C13", "CAP NP", "POWER", 3420, 660, "22uF/25V X5R", FP["C1206"], bank("B_3V3", "3V3"), rot=1),
    P("C14", "CAP NP", "POWER", 3420, 680, "22uF/25V X5R", FP["C1206"], bank("B_3V3", "3V3"), rot=1),
    P("C15", "CAPACITOR POL", "POWER", 3600, 640, "470uF/6.3V POLYMER", FP["C7343"], {"1": pwr("3V3"), "2": G}, "T520D477M006ATE025"),
    P("R4", "R", "POWER", 4060, 640, "1K", FP["R0603"], {"1": pwr("3V3"), "2": al("LED_PWR")}),
    P("D2", "LED", "POWER", 4040, 900, "LED GREEN", FP["LED"], {"ANODE": al("LED_PWR"), "CATHODE": G}),
    P("TP1", "TP", "POWER", 1760, 1560, "TP", LIBPARTS["TP"]["fp"], {"1": pwr("VIN")}),
    P("TP2", "TP", "POWER", 1960, 1560, "TP", LIBPARTS["TP"]["fp"], {"1": pwr("3V3")}),
    P("TP3", "TP", "POWER", 2160, 1560, "TP", LIBPARTS["TP"]["fp"], {"1": G}),
    P("TP4", "TP", "POWER", 1760, 1760, "TP", LIBPARTS["TP"]["fp"], {"1": pwr("VBAT")}),
    P("TP5", "TP", "POWER", 1960, 1760, "TP", LIBPARTS["TP"]["fp"], {"1": pwr("VBUS")}),

    # ===== MCU page =====
    P("R5", "R", "MCU", 420, 560, "0R", FP["R0805"], {"1": pwr("3V3"), "2": pwr("VDD33A")}),
    P("C16", "CAP NP", "MCU", 760, 500, "0.1uF/50V X7R", FP["C0603"], bank("B_VDD33A", "VDD33A"), rot=1),
    P("C17", "CAP NP", "MCU", 760, 520, "0.1uF/50V X7R", FP["C0603"], bank("B_VDD33A", "VDD33A"), rot=1),
    P("C18", "CAP NP", "MCU", 760, 540, "0.1uF/50V X7R", FP["C0603"], bank("B_VDD33A", "VDD33A"), rot=1),
    P("C19", "CAP NP", "MCU", 760, 560, "0.1uF/50V X7R", FP["C0603"], bank("B_VDD33A", "VDD33A"), rot=1),
    P("C20", "CAP NP", "MCU", 760, 580, "10uF/25V X5R", FP["C0805"], bank("B_VDD33A", "VDD33A"), rot=1),
    P("C21", "CAP NP", "MCU", 600, 980, "1uF/16V X7R", FP["C0603"], {"1": al("VDD_SDIO"), "2": G}),
    P("R6", "R", "MCU", 420, 1600, "10K 1%", FP["R0603"], {"1": pwr("VDD33A"), "2": al("EN")}),
    P("C22", "CAP NP", "MCU", 600, 1840, "1uF/16V X7R", FP["C0603"], {"1": al("EN"), "2": G}),
    P("SW1", "SW TACT-SPST-C", "MCU", 760, 1820, "RESET", FP["SW"], {"1": al("EN"), "2": G}),
    P("R7", "R", "MCU", 1000, 1600, "10K 1%", FP["R0603"], {"1": pwr("VDD33A"), "2": al("IO0")}),
    P("SW2", "SW TACT-SPST-C", "MCU", 1140, 1820, "BOOT", FP["SW"], {"1": al("IO0"), "2": G}),
    P("R8", "R", "MCU", 1000, 2140, "10K 1%", FP["R0603"], {"1": al("IO12"), "2": G}),
    P("R9", "R", "MCU", 1160, 2140, "499R 1%", FP["R0603"], {
        "1": al("U0TXD_SOC"), "2": ("off", "IO1", "IO1: U0TXD (UART0 TX, 499R series)")}),
    # RF chain (0402 = high-frequency exception)
    P("C23", "CAP NP", "MCU", 500, 2840, "DNP", FP["C0402"], {"1": al("RF_LNA"), "2": G}),
    P("R10", "R", "MCU", 700, 2840, "0R", FP["R0402"], {"1": al("RF_LNA"), "2": al("RF_50")}),
    P("C24", "CAP NP", "MCU", 900, 2840, "DNP", FP["C0402"], {"1": al("RF_50"), "2": G}),
    P("R11", "R", "MCU", 1100, 2840, "0R", FP["R0402"], {"1": al("RF_50"), "2": al("RF_ANT")}),
    P("R12", "R", "MCU", 1100, 3040, "0R (DNP)", FP["R0402"], {"1": al("RF_50"), "2": al("RF_UFL")}),
    P("C25", "CAP NP", "MCU", 1400, 2840, "1.0pF C0G", FP["C0402"], {"1": al("RF_ANT"), "2": al("RF_M1")}),
    P("L2", "INDUCTOR", "MCU", 1600, 2840, "2.7nH", FP["L0402"], {"1": al("RF_M1"), "2": G}),
    P("L3", "INDUCTOR", "MCU", 1800, 2840, "3.9nH", FP["L0402"], {"1": al("RF_M1"), "2": al("ANT_FEED")}),
    P("ANT1", "2450AT18A100E", "MCU", 2100, 2820, "2450AT18A100E", LIBPARTS["2450AT18A100E"]["fp"],
      {"FEED": al("ANT_FEED"), "NC": ("nc", "NC (mechanical pad)")}, "2450AT18A100E"),
    P("J5", "U.FL-R-SMT-1", "MCU", 2600, 2820, "U.FL (DNP)", LIBPARTS["U.FL-R-SMT-1"]["fp"],
      {"SIG": al("RF_UFL"), "GND_2": G, "GND_3": G}, "U.FL-R-SMT-1(80)"),
]

# ESP32 connections (MCU page)
IO_FUNC = {
    "IO0": "IO0: BOOT strap (low=download) / ADC2_CH1 / TOUCH1 / CLK_OUT1",
    "IO2": "IO2: strap (low/float for download) / ADC2_CH2 / TOUCH2",
    "IO3": "IO3: U0RXD (UART0 RX)",
    "IO4": "IO4: ADC2_CH0 / TOUCH0",
    "IO5": "IO5: strap (SDIO timing) / VSPICS0",
    "IO12": "IO12: MTDI (JTAG TDI) strap, keep LOW (VDD_SDIO=3.3V) / ADC2_CH5 / TOUCH5",
    "IO13": "IO13: MTCK (JTAG TCK) / ADC2_CH4 / TOUCH4",
    "IO14": "IO14: MTMS (JTAG TMS) / HSPICLK / ADC2_CH6 / TOUCH6",
    "IO15": "IO15: MTDO strap (JTAG TDO) / ADC2_CH3 / TOUCH3",
    "IO18": "IO18: VSPICLK",
    "IO19": "IO19: VSPIQ / U0CTS",
    "IO21": "IO21: VSPIHD (I2C SDA by ESP-IDF convention)",
    "IO22": "IO22: VSPIWP / U0RTS (I2C SCL by ESP-IDF convention)",
    "IO23": "IO23: VSPID",
    "IO25": "IO25: DAC1 / ADC2_CH8",
    "IO26": "IO26: DAC2 / ADC2_CH9",
    "IO27": "IO27: ADC2_CH7 / TOUCH7",
    "IO32": "IO32: ADC1_CH4 / TOUCH9 / 32K_XP",
    "IO33": "IO33: ADC1_CH5 / TOUCH8 / 32K_XN",
    "IO34": "IO34: ADC1_CH6 (input only)",
    "IO35": "IO35: ADC1_CH7 (input only)",
    "IO36": "IO36: SENSOR_VP / ADC1_CH0 (input only)",
    "IO37": "IO37: SENSOR_CAPP / ADC1_CH1 (input only)",
    "IO38": "IO38: SENSOR_CAPN / ADC1_CH2 (input only)",
    "IO39": "IO39: SENSOR_VN / ADC1_CH3 (input only)",
    "EN": "EN: CHIP_PU reset, active low (10K / 1uF RC)",
}
ESP_CONN = {"VDD_SDIO": al("VDD_SDIO"), "EN": ("off", "EN", IO_FUNC["EN"]), "LNA_IN": al("RF_LNA"),
            "GND_EPAD": G, "U0TXD/IO1": al("U0TXD_SOC")}
for nm in ("VDDA_1", "VDDA_43", "VDDA_46", "VDDA3P3_3", "VDDA3P3_4", "VDD3P3_RTC", "VDD3P3_CPU"):
    ESP_CONN[nm] = ("rail", "VDD33A")
for nm in ("XTAL_N_NC", "XTAL_P_NC", "CAP2_NC", "CAP1_NC"):
    ESP_CONN[nm] = ("nc", "NC")
for nm in ("IO16/FLASH_CS", "IO17/FLASH_SIO1", "CMD/IO11", "CLK/IO6", "SD0/IO7", "SD1/IO8"):
    ESP_CONN[nm] = ("nc", "NC: in-package flash, do not use")
for nm in ("SD2/IO9", "SD3/IO10"):   # not in datasheet Table 3 flash map; PICO-KIT groups them with flash
    ESP_CONN[nm] = ("nc", "NC: reserved (flash/PSRAM pin group)")
for e in ESP_RIGHT:
    if e is None or e[0] in ESP_CONN:
        continue
    net = "IO" + e[0].split("IO")[-1]
    ESP_CONN[e[0]] = ("off", net, IO_FUNC[net])
# local strap nets share the ESP32 off-page names
PARTS.append(P("U3", "ESP32-PICO-D4", "MCU", 2000, 380, "ESP32-PICO-D4", LIBPARTS["ESP32-PICO-D4"]["fp"], ESP_CONN, "ESP32-PICO-D4"))


# ===== MCU page: USB Type-C programming + VBUS power (CH340C + Espressif auto-program) =====
_NC = ("nc", "")
PARTS += [
    P("J6", "USB_C_24P", "MCU", 3480, 330, "USB-C DX07S024JJ2", LIBPARTS["USB_C_24P"]["fp"], dict(
        [(n, ("rail", "VBUS")) for n in ("VBUS_A4", "VBUS_A9", "VBUS_B4", "VBUS_B9")] +
        [(n, ("rail", "GND")) for n in ("GND_A1", "GND_A12", "GND_B1", "GND_B12", "SHELL_G1", "SHELL_G1_1",
                                        "SHELL_G2", "SHELL_G2_1", "SHELL_G3", "SHELL_G4")] +
        [("CC1", al("CC1")), ("CC2", al("CC2")), ("DP1", al("USB_DP")), ("DP2", al("USB_DP")),
         ("DN1", al("USB_DN")), ("DN2", al("USB_DN")), ("SBU1", _NC), ("SBU2", _NC), ("H1", _NC), ("H2", _NC)] +
        [(n, _NC) for n in ("TX1P", "TX1N", "TX2P", "TX2N", "RX1P", "RX1N", "RX2P", "RX2N")]), "DX07S024JJ2"),
    P("R16", "R", "MCU", 3500, 860, "5.1K 1%", FP["R0603"], {"1": al("CC1"), "2": G}),
    P("R17", "R", "MCU", 3640, 860, "5.1K 1%", FP["R0603"], {"1": al("CC2"), "2": G}),
    P("U4", "USBLC6-2SC6", "MCU", 3840, 820, "USBLC6-2SC6", LIBPARTS["USBLC6-2SC6"]["fp"],
      {"IO1_1": al("USB_DP"), "IO1_6": al("USB_DP"), "IO2_3": al("USB_DN"), "IO2_4": al("USB_DN"),
       "VBUS": pwr("VBUS"), "GND": G}, "USBLC6-2SC6"),
    P("C26", "CAP NP", "MCU", 4300, 460, "0.1uF/50V X7R", FP["C0603"], bank("B_VBUS", "VBUS"), rot=1),
    P("C27", "CAP NP", "MCU", 4300, 480, "10uF/25V X5R", FP["C0805"], bank("B_VBUS", "VBUS"), rot=1),
    P("U5", "CH340C", "MCU", 3560, 1150, "CH340C", LIBPARTS["CH340C"]["fp"],
      {"VCC": pwr("3V3"), "V3": pwr("3V3"), "GND": G, "UD+": al("USB_DP"), "UD-": al("USB_DN"),
       "TXD": al("CH_TXD"), "RXD": al("IO1"), "DTR#": al("CH_DTR"), "RTS#": al("CH_RTS"),
       "CTS#": _NC, "DSR#": _NC, "RI#": _NC, "DCD#": _NC, "OUT#": _NC, "NC": _NC, "R232": _NC}, "CH340C"),
    P("C28", "CAP NP", "MCU", 3520, 1540, "0.1uF/50V X7R", FP["C0603"], bank("B_CH340", "3V3"), rot=1),
    P("C29", "CAP NP", "MCU", 3520, 1560, "0.1uF/50V X7R", FP["C0603"], bank("B_CH340", "3V3"), rot=1),
    P("R18", "R", "MCU", 4000, 1160, "1K", FP["R0603"], {"1": al("CH_TXD"), "2": al("IO3")}),
    P("R19", "R", "MCU", 3760, 1660, "10K 1%", FP["R0603"], {"1": al("CH_DTR"), "2": al("Q1_B")}),
    P("Q1", "NPN_SOT23", "MCU", 3960, 1680, "MMBT3904", "sot23-3_h1p12_p0p95",
      {"B": al("Q1_B"), "C": al("EN"), "E": al("CH_RTS")}, "MMBT3904"),
    P("R20", "R", "MCU", 3760, 1960, "10K 1%", FP["R0603"], {"1": al("CH_RTS"), "2": al("Q2_B")}),
    P("Q2", "NPN_SOT23", "MCU", 3960, 1980, "MMBT3904", "sot23-3_h1p12_p0p95",
      {"B": al("Q2_B"), "C": al("IO0"), "E": al("CH_DTR")}, "MMBT3904"),
]
# ===== IO page: headers, every signal pin -> off-page connector =====
def hdr_conn(nets):
    c = {}
    for i, n in enumerate(nets, start=1):
        if n == "GND":
            c[str(i)] = G
        elif n in ("3V3", "VIN"):
            c[str(i)] = pwr(n)
        else:
            c[str(i)] = ("off", n, IO_FUNC.get(n, {"IO1": "IO1: U0TXD (UART0 TX)"}.get(n, n)))
    return c


J2_NETS = ["3V3", "GND", "IO2", "IO4", "IO5", "IO12", "IO13", "IO14", "IO15", "IO18",
           "IO19", "IO21", "IO22", "IO23", "IO0", "EN", "IO1", "IO3", "VIN", "GND"]
J3_NETS = ["3V3", "GND", "IO25", "IO26", "IO27", "IO32", "IO33", "IO34", "IO35", "IO36",
           "IO37", "IO38", "IO39", "GND", "3V3", "GND", "VIN", "GND", "3V3", "GND"]
J4_NETS = ["GND", "3V3", "IO1", "IO3", "EN", "IO0"]
PARTS += [
    P("J2", "CONN_2X10", "IO", 1100, 560, "HDR 2x10 2.54mm", FP["H20"], hdr_conn(J2_NETS)),
    P("J3", "CONN_2X10", "IO", 3150, 560, "HDR 2x10 2.54mm", FP["H20"], hdr_conn(J3_NETS)),
    P("J4", "CONN_1X6", "IO", 900, 1900, "UART0 / PROG", FP["H6"], hdr_conn(J4_NETS)),
]

# ---------------------------------------------------------------- frames + notes (x1, y1, x2, y2, title)
FRAMES = {
    "POWER": [(300, 300, 1450, 1150, "BAT / DC INPUT 1.0V ~ 5.0V (J1 -> VBAT, TVS)  +  VIN FILTER BANK"),
              (300, 1300, 1450, 2050, "POWER PATH: USB VBUS (D3) / BATTERY (Q3 NMOS || D4) -> VIN, AUTO-SELECT"),
              (1600, 300, 3150, 1150, "BUCK-BOOST DC-DC  TPS61201 (boost + down-conversion)  VIN 1.0~5.0V -> 3V3"),
              (3250, 300, 4400, 1150, "3V3 OUTPUT: CERAMIC + 470uF BULK + POWER LED"),
              (1600, 1300, 2400, 2050, "TEST POINTS"),
              (2500, 1300, 4400, 2050, "DESIGN NOTES")],
    "MCU": [(250, 250, 1450, 1300, "ESP32 POWER: 3V3 -> VDD33A (R5 0R) + DECOUPLING"),
            (250, 1400, 1450, 2450, "RESET (EN) / BOOT (IO0) / STRAPPING / UART0 TX SERIES R"),
            (1600, 250, 3300, 1900, "ESP32-PICO-D4 SiP  (all usable IO -> off-page connectors)"),
            (1600, 1950, 3300, 2500, "NOTES"),
            (3400, 250, 4600, 2500, "USB TYPE-C (J6): PROGRAMMING (CH340C + AUTO-PROGRAM) + VBUS POWER"),
            (250, 2600, 3100, 3200, "RF: PI-MATCH (Espressif reserve) + JOHANSON MATCH + 2.4GHz CHIP ANTENNA / U.FL OPTION")],
    "IO": [(300, 300, 2250, 1650, "GPIO HEADER J2 (2x10, 2.54mm)"),
           (2350, 300, 4300, 1650, "GPIO HEADER J3 (2x10, 2.54mm)"),
           (300, 1750, 2250, 2500, "UART0 / PROGRAMMING HEADER J4"),
           (2350, 1750, 4300, 2500, "NOTES")],
}
NOTES = {
    "POWER": (2550, 1360, [
        "1. VIN 1.0~5.0V. TPS61201 starts up at 0.5V and regulates 3.3V in boost (VIN<VOUT) and down-conversion (VIN>VOUT).",
        "2. Output current (TI SLVS577E Fig.1): ~300mA @VIN=1.0V, ~500mA @1.5V, >800mA @2.4V.",
        "   ESP32 Wi-Fi TX peak 370mA (802.11b 19.5dBm) -> C15 470uF bulk rides through bursts at low VIN;",
        "   below ~1.5V also consider limiting Wi-Fi TX power in firmware.",
        "3. Down-conversion keeps switching with a high rectifier drop: loss ~ (VIN-3.3V) x IOUT (approx. 0.43W @5V/250mA).",
        "4. PS: R2 fitted = power-save mode. Fit R3 / remove R2 for forced PWM - boost mode only; in down-conversion PS is always power-save (SLVS577E 10.4.2).",
        "5. EN tied to VIN through R1 0R (remove R1 to drive EN externally). UVLO tied to VAUX (unused).",
        "6. No reverse-polarity protection: a series diode drop is not acceptable at 1.0V input.",
        "7. Package rule: passives 0603 / 0805 (10uF) / 1206 (22uF); exceptions by function: C15 polymer bulk (7343),",
        "   L1 XAL4020-222 power inductor (XAL40xx 4x4 mm land; XAL4030 has no 2.2uH), RF matching 0402 (page MCU).",
        "8. Power path: VBUS -> D3 -> VIN. VBAT -> Q3 (high-side NMOS, gate = 3V3 via R13) || D4 -> VIN.",
        "   USB present: Q4 pulls Q3 gate low, no back-feed into VBAT; D4 still conducts if VBAT > VIN + VF. Battery start-up flows through D4",
        "   until 3V3 is up. VBAT <= ~1.8V: Q3 fully on (Vgs = 3.3V - VBAT); VBAT >= ~2.5V: D4 carries it (VF ~0.45V).",
    ]),
    "MCU": (1650, 2010, [
        "1. ESP32-PICO-D4 is NRND (Espressif datasheet v1.5).",
        "2. IO6~IO8, IO11, IO16, IO17 connect to the in-package flash (Table 3); IO9/IO10 kept NC as reserved (PICO-KIT groups them with flash).",
        "3. Strapping: IO0 pull-up 10K (BOOT pulls low); IO12/MTDI pull-down 10K -> VDD_SDIO 3.3V for flash;",
        "   IO2 must be low/floating for download mode; IO15/IO5 left at internal defaults.",
        "4. RF: 0402 parts (high-frequency exception). Johanson eval-board values; re-tune on the real PCB.",
        "   Keep the antenna area clear of copper/GND on all layers. U.FL path: fit R12, remove R11.",
        "5. USB-C J6: CC1/CC2 5.1K pull-downs (sink), D+/D- ESD U4. CH340C U5 at 3.3V (VCC = V3 = 3V3).",
        "   U5 TXD -> R18 1K -> IO3 (J4 can still drive RXD0). Auto-program Q1/Q2 MMBT3904 + R19/R20 10K,",
        "   wired as Espressif DevKitC V4 / PICO-KIT: Q1 C=EN E=RTS B<-DTR, Q2 C=IO0 E=DTR B<-RTS.",
    ]),
    "IO": (2400, 1810, [
        "1. Every header signal connects to the ESP32 through an off-page connector of the same name (page MCU); IO1 (TXD0) passes R9 499R first.",
        "2. IO34~IO39 are input only (no pull-up/pull-down).",
        "3. J4 pin order: GND, 3V3, TXD0(IO1), RXD0(IO3), EN, IO0 (auto-program needs external DTR/RTS circuit).",
    ]),
}


# ------------------------------------------------------------------ BOM: LCSC (szlcsc.com) part numbers
# Looked up on szlcsc.com 2026-12-01 and verified against datasheets / footprint
# dumps / szlcsc stock the same day.  Swaps after verification: C15 ATE015 (stock 1) -> ATE025;
# L1 XAL4020-222MEB (order-only) -> -MEC (in stock, same part); ANT1 C89334 (discontinued on szlcsc)
# -> Johanson successor P/N 2450AT18A0100001E (order-only).
# Part numbers and stock change: re-check every line before ordering.
# One row per BOM line: refs, LCSC C-number, manufacturer part number, manufacturer (ASCII only:
# these strings go into Capture through Tcl).  Written onto every placed instance as the user
# properties LCSC / MPN / Manufacturer by gen_dsn.py phase B; bom.py reads them back.
BOM_TABLE = [
    ("J1", "C492401", "PZ254V-11-02P", "XFCN"),
    ("D1", "C151296", "SMF5.0A", "Littelfuse"),
    ("D3,D4", "C6863506", "B140S1F-7", "Diodes Inc"),   # order-only on szlcsc (1-3 days); in-stock alt C52754459 B140S1F-7-HXY (Vf 550mV)
    ("Q3", "C142518", "SI2312CDS-T1-GE3", "Vishay"),
    ("Q1,Q2,Q4", "C20526", "MMBT3904", "CJ"),
    ("R13,R15", "C25803", "0603WAF1003T5E", "UNI-ROYAL"),
    ("R6,R7,R8,R14,R19,R20", "C25804", "0603WAF1002T5E", "UNI-ROYAL"),
    ("R4,R18", "C21190", "0603WAF1001T5E", "UNI-ROYAL"),
    ("R1,R2,R3", "C21189", "0603WAF0000T5E", "UNI-ROYAL"),
    ("R5", "C17477", "0805W8F0000T5E", "UNI-ROYAL"),
    ("R10,R11,R12", "C17168", "0402WGF0000TCE", "UNI-ROYAL"),
    ("R9", "C23065", "0603WAF4990T5E", "UNI-ROYAL"),
    ("R16,R17", "C23186", "0603WAF5101T5E", "UNI-ROYAL"),
    ("C1,C8", "C163508", "CL10C102JB8NNNC", "Samsung"),
    ("C2,C9", "C57112", "0603B103K500NT", "FH"),
    ("C3,C10,C16,C17,C18,C19,C26,C28,C29", "C14663", "CC0603KRX7R9BB104", "Yageo"),
    ("C4,C7,C11,C21,C22", "C59782", "CL10B105KO8NNNC", "Samsung"),
    ("C5,C12,C20,C27", "C15850", "CL21A106KAYNNNE", "Samsung"),
    ("C6,C13,C14", "C12891", "CL31A226KAHNNNE", "Samsung"),
    ("C25", "C1550", "0402CG1R0C500NT", "FH"),
    ("L1", "C3151182", "XAL4020-222MEC", "Coilcraft"),
    ("L2", "C77108", "LQG15HS2N7S02D", "Murata"),
    ("L3", "C77109", "LQG15HS3N9S02D", "Murata"),
    ("U1", "C2867532", "TPS61201DRCR", "TI"),
    ("C15", "C156460", "T520D477M006ATE025", "KEMET"),
    ("D2", "C87326", "NCD0603G2", "NationStar"),
    ("SW1,SW2", "C115357", "SKRKAEE020", "ALPS"),
    ("ANT1", "C17430588", "2450AT18A0100001E", "Johanson"),
    ("J5", "C88374", "U.FL-R-SMT-1(80)", "Hirose"),
    ("U3", "C193707", "ESP32-PICO-D4", "Espressif"),
    ("J6", "C2977282", "DX07S024JJ2R1300", "JAE"),
    ("U4", "C7519", "USBLC6-2SC6", "ST"),
    ("U5", "C84681", "CH340C", "WCH"),
    ("J2,J3", "C492427", "PZ254V-12-20P", "XFCN"),
    ("J4", "C492405", "PZ254V-11-06P", "XFCN"),
]
DNP_REFS = {"R3", "R12", "C23", "C24", "J5"}          # not populated by default (RF / option parts)
NO_PART_REFS = {"TP1", "TP2", "TP3", "TP4", "TP5"}    # bare test pads: no component to buy
BOM_BY_REF = {}
for _refs, _lcsc, _mpn, _mfr in BOM_TABLE:
    for _r in _refs.split(","):
        assert _r not in BOM_BY_REF, _r
        BOM_BY_REF[_r] = (_lcsc, _mpn, _mfr)


def bom_props(p):
    """User properties written onto the placed instance (ordered)."""
    d = {}
    if p["ref"] in BOM_BY_REF:
        lcsc, mpn, mfr = BOM_BY_REF[p["ref"]]
        d.update(LCSC=lcsc, MPN=mpn, Manufacturer=mfr)
    if p["ref"] in DNP_REFS:
        d["DNP"] = "YES"
    return d


# every placed part is accounted for: has a part number, or is a bare pad, or is a DNP with no value yet
_refs_all = {p["ref"] for p in PARTS}
assert set(BOM_BY_REF) <= _refs_all, sorted(set(BOM_BY_REF) - _refs_all)
assert _refs_all - set(BOM_BY_REF) - NO_PART_REFS == {"C23", "C24"}, sorted(_refs_all - set(BOM_BY_REF) - NO_PART_REFS)
