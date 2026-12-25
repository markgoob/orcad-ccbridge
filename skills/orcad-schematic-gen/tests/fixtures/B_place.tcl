
proc ::esp_cs {s} { DboTclHelper_sMakeCString $s }
proc ::esp_pt {x y} { DboTclHelper_sMakeCPoint $x $y }
proc ::esp_rc {a b c d} { DboTclHelper_sMakeCRect $a $b $c $d }

set S $::esp(S); set ST $::esp(ST)
set ::esp(D) [DboSession_CreateDesign $S $ST [esp_cs {<DESIGN_DIR>/ESP32_PICO_DCDC.DSN}] [esp_cs SCHEMATIC1]]
set SCH [$::esp(D) GetRootSchematic $ST]
set ::esp(pg,POWER) [$SCH NewPage $ST [esp_cs POWER]]
$::esp(pg,POWER) SetPageWidth 46811; $::esp(pg,POWER) SetPageHeight 33110
set ::esp(pg,MCU) [$SCH NewPage $ST [esp_cs MCU]]
$::esp(pg,MCU) SetPageWidth 46811; $::esp(pg,MCU) SetPageHeight 33110
set ::esp(pg,IO) [$SCH NewPage $ST [esp_cs IO]]
$::esp(pg,IO) SetPageWidth 46811; $::esp(pg,IO) SetPageHeight 33110
set ::esp(lib,custom) [$S GetLib [esp_cs {<DESIGN_DIR>/ESP32_PICO_DCDC.OLB}] $ST]
set ::esp(lib,Discrete.olb) [$S GetLib [esp_cs {<CAPTURE_LIB>/Discrete.olb}] $ST]
set ::esp(lib,Connector.olb) [$S GetLib [esp_cs {<CAPTURE_LIB>/Connector.olb}] $ST]
set ::esp(lib,capsym) [$S GetLib [esp_cs {<CAPTURE_LIB>/capsym.olb}] $ST]
proc ::esp_place {lib pkgname ref val fp pg x y rot} {
  set ST $::esp(ST)
  set pkg [$::esp(lib,$lib) GetPackage [esp_cs $pkgname] $ST]
  if {$pkg eq {NULL}} { error "no package $pkgname in $lib" }
  set it [$pkg NewPartsIter $ST]; set p [$it NextPart $ST]; delete_DboPackagePartsIter $it
  set it [$pkg NewDevicesIter $ST]; set d [$it NextDevice $ST]; delete_DboPackageDevicesIter $it
  set inst [$::esp(pg,$pg) NewPlacedInst $ST [esp_cs $ref] [esp_cs $pkgname] $p $d [esp_pt $x $y] $rot]
  $inst SetReference [esp_cs $ref]; $inst SetPartValue [esp_cs $val]; $inst SetPCBFootprint [esp_cs $fp]
  $inst MarkModified
  set ::esp(inst,$ref) $inst
}
proc ::esp_prop {ref k v} {
  set st [$::esp(inst,$ref) SetEffectivePropStringValue [esp_cs $k] [esp_cs $v]]
  if {[$st OK] != 1} { error "prop $ref.$k failed" }
  $::esp(inst,$ref) MarkModified
}
esp_place Connector.olb {HEADER 2} {J1} {BAT/DC IN 1.0~5.0V} {header_1x2_p2p54_dip_180m} POWER 420 640 0
esp_prop {J1} {LCSC} {C492401}
esp_prop {J1} {MPN} {PZ254V-11-02P}
esp_prop {J1} {Manufacturer} {XFCN}
esp_place Discrete.olb {DIODE TS} {D1} {SMF5.0A} {sod123f_1p60x2p70xh1p20_smd_2p} POWER 820 640 0
esp_prop {D1} {LCSC} {C151296}
esp_prop {D1} {MPN} {SMF5.0A}
esp_prop {D1} {Manufacturer} {Littelfuse}
esp_place Discrete.olb {DIODE} {D3} {B140S1F} {sod123f_1p60x2p70xh1p20_smd_2p} POWER 480 1460 0
esp_prop {D3} {LCSC} {C6863506}
esp_prop {D3} {MPN} {B140S1F-7}
esp_prop {D3} {Manufacturer} {Diodes Inc}
esp_place custom {NMOS_SOT23} {Q3} {SI2312CDS} {sot23-3_h1p12_p0p95} POWER 760 1440 0
esp_prop {Q3} {LCSC} {C142518}
esp_prop {Q3} {MPN} {SI2312CDS-T1-GE3}
esp_prop {Q3} {Manufacturer} {Vishay}
esp_place Discrete.olb {DIODE} {D4} {B140S1F} {sod123f_1p60x2p70xh1p20_smd_2p} POWER 1100 1460 0
esp_prop {D4} {LCSC} {C6863506}
esp_prop {D4} {MPN} {B140S1F-7}
esp_prop {D4} {Manufacturer} {Diodes Inc}
esp_place Discrete.olb {R} {R13} {100K} {r0603} POWER 520 1760 0
esp_prop {R13} {LCSC} {C25803}
esp_prop {R13} {MPN} {0603WAF1003T5E}
esp_prop {R13} {Manufacturer} {UNI-ROYAL}
esp_place custom {NPN_SOT23} {Q4} {MMBT3904} {sot23-3_h1p12_p0p95} POWER 760 1780 0
esp_prop {Q4} {LCSC} {C20526}
esp_prop {Q4} {MPN} {MMBT3904}
esp_prop {Q4} {Manufacturer} {CJ}
esp_place Discrete.olb {R} {R14} {10K 1%} {r0603} POWER 1100 1760 0
esp_prop {R14} {LCSC} {C25804}
esp_prop {R14} {MPN} {0603WAF1002T5E}
esp_prop {R14} {Manufacturer} {UNI-ROYAL}
esp_place Discrete.olb {R} {R15} {100K} {r0603} POWER 1260 1760 0
esp_prop {R15} {LCSC} {C25803}
esp_prop {R15} {MPN} {0603WAF1003T5E}
esp_prop {R15} {Manufacturer} {UNI-ROYAL}
esp_place Discrete.olb {CAP NP} {C1} {1nF/50V C0G} {c0603} POWER 1120 560 1
esp_prop {C1} {LCSC} {C163508}
esp_prop {C1} {MPN} {CL10C102JB8NNNC}
esp_prop {C1} {Manufacturer} {Samsung}
esp_place Discrete.olb {CAP NP} {C2} {10nF/50V X7R} {c0603} POWER 1120 580 1
esp_prop {C2} {LCSC} {C57112}
esp_prop {C2} {MPN} {0603B103K500NT}
esp_prop {C2} {Manufacturer} {FH}
esp_place Discrete.olb {CAP NP} {C3} {0.1uF/50V X7R} {c0603} POWER 1120 600 1
esp_prop {C3} {LCSC} {C14663}
esp_prop {C3} {MPN} {CC0603KRX7R9BB104}
esp_prop {C3} {Manufacturer} {Yageo}
esp_place Discrete.olb {CAP NP} {C4} {1uF/16V X7R} {c0603} POWER 1120 620 1
esp_prop {C4} {LCSC} {C59782}
esp_prop {C4} {MPN} {CL10B105KO8NNNC}
esp_prop {C4} {Manufacturer} {Samsung}
esp_place Discrete.olb {CAP NP} {C5} {10uF/25V X5R} {c0805} POWER 1120 640 1
esp_prop {C5} {LCSC} {C15850}
esp_prop {C5} {MPN} {CL21A106KAYNNNE}
esp_prop {C5} {Manufacturer} {Samsung}
esp_place Discrete.olb {CAP NP} {C6} {22uF/25V X5R} {c1206} POWER 1120 660 1
esp_prop {C6} {LCSC} {C12891}
esp_prop {C6} {MPN} {CL31A226KAHNNNE}
esp_prop {C6} {Manufacturer} {Samsung}
esp_place Discrete.olb {INDUCTOR} {L1} {2.2uH XAL4020-222} {l_4p00x4p00xh3p10_smd_2p} POWER 1860 520 0
esp_prop {L1} {LCSC} {C3151182}
esp_prop {L1} {MPN} {XAL4020-222MEC}
esp_prop {L1} {Manufacturer} {Coilcraft}
esp_place custom {TPS61201} {U1} {TPS61201DRCR} {vson-10_h1p00_p0p50_ep} POWER 2160 620 0
esp_prop {U1} {LCSC} {C2867532}
esp_prop {U1} {MPN} {TPS61201DRCR}
esp_prop {U1} {Manufacturer} {TI}
esp_place Discrete.olb {R} {R1} {0R} {r0603} POWER 1860 900 0
esp_prop {R1} {LCSC} {C21189}
esp_prop {R1} {MPN} {0603WAF0000T5E}
esp_prop {R1} {Manufacturer} {UNI-ROYAL}
esp_place Discrete.olb {CAP NP} {C7} {1uF/16V X7R} {c0603} POWER 2660 900 0
esp_prop {C7} {LCSC} {C59782}
esp_prop {C7} {MPN} {CL10B105KO8NNNC}
esp_prop {C7} {Manufacturer} {Samsung}
esp_place Discrete.olb {R} {R2} {0R} {r0603} POWER 2840 900 0
esp_prop {R2} {LCSC} {C21189}
esp_prop {R2} {MPN} {0603WAF0000T5E}
esp_prop {R2} {Manufacturer} {UNI-ROYAL}
esp_place Discrete.olb {R} {R3} {0R (DNP)} {r0603} POWER 2980 900 0
esp_prop {R3} {LCSC} {C21189}
esp_prop {R3} {MPN} {0603WAF0000T5E}
esp_prop {R3} {Manufacturer} {UNI-ROYAL}
esp_prop {R3} {DNP} {YES}
esp_place Discrete.olb {CAP NP} {C8} {1nF/50V C0G} {c0603} POWER 3420 560 1
esp_prop {C8} {LCSC} {C163508}
esp_prop {C8} {MPN} {CL10C102JB8NNNC}
esp_prop {C8} {Manufacturer} {Samsung}
esp_place Discrete.olb {CAP NP} {C9} {10nF/50V X7R} {c0603} POWER 3420 580 1
esp_prop {C9} {LCSC} {C57112}
esp_prop {C9} {MPN} {0603B103K500NT}
esp_prop {C9} {Manufacturer} {FH}
esp_place Discrete.olb {CAP NP} {C10} {0.1uF/50V X7R} {c0603} POWER 3420 600 1
esp_prop {C10} {LCSC} {C14663}
esp_prop {C10} {MPN} {CC0603KRX7R9BB104}
esp_prop {C10} {Manufacturer} {Yageo}
esp_place Discrete.olb {CAP NP} {C11} {1uF/16V X7R} {c0603} POWER 3420 620 1
esp_prop {C11} {LCSC} {C59782}
esp_prop {C11} {MPN} {CL10B105KO8NNNC}
esp_prop {C11} {Manufacturer} {Samsung}
esp_place Discrete.olb {CAP NP} {C12} {10uF/25V X5R} {c0805} POWER 3420 640 1
esp_prop {C12} {LCSC} {C15850}
esp_prop {C12} {MPN} {CL21A106KAYNNNE}
esp_prop {C12} {Manufacturer} {Samsung}
esp_place Discrete.olb {CAP NP} {C13} {22uF/25V X5R} {c1206} POWER 3420 660 1
esp_prop {C13} {LCSC} {C12891}
esp_prop {C13} {MPN} {CL31A226KAHNNNE}
esp_prop {C13} {Manufacturer} {Samsung}
esp_place Discrete.olb {CAP NP} {C14} {22uF/25V X5R} {c1206} POWER 3420 680 1
esp_prop {C14} {LCSC} {C12891}
esp_prop {C14} {MPN} {CL31A226KAHNNNE}
esp_prop {C14} {Manufacturer} {Samsung}
esp_place Discrete.olb {CAPACITOR POL} {C15} {470uF/6.3V POLYMER} {EIA_7343_31} POWER 3600 640 0
esp_prop {C15} {LCSC} {C156460}
esp_prop {C15} {MPN} {T520D477M006ATE025}
esp_prop {C15} {Manufacturer} {KEMET}
esp_place Discrete.olb {R} {R4} {1K} {r0603} POWER 4060 640 0
esp_prop {R4} {LCSC} {C21190}
esp_prop {R4} {MPN} {0603WAF1001T5E}
esp_prop {R4} {Manufacturer} {UNI-ROYAL}
esp_place Discrete.olb {LED} {D2} {LED GREEN} {led0603_g} POWER 4040 900 0
esp_prop {D2} {LCSC} {C87326}
esp_prop {D2} {MPN} {NCD0603G2}
esp_prop {D2} {Manufacturer} {NationStar}
esp_place custom {TP} {TP1} {TP} {tp_1p00_smd} POWER 1760 1560 0
esp_place custom {TP} {TP2} {TP} {tp_1p00_smd} POWER 1960 1560 0
esp_place custom {TP} {TP3} {TP} {tp_1p00_smd} POWER 2160 1560 0
esp_place custom {TP} {TP4} {TP} {tp_1p00_smd} POWER 1760 1760 0
esp_place custom {TP} {TP5} {TP} {tp_1p00_smd} POWER 1960 1760 0
esp_place Discrete.olb {R} {R5} {0R} {r0805} MCU 420 560 0
esp_prop {R5} {LCSC} {C17477}
esp_prop {R5} {MPN} {0805W8F0000T5E}
esp_prop {R5} {Manufacturer} {UNI-ROYAL}
esp_place Discrete.olb {CAP NP} {C16} {0.1uF/50V X7R} {c0603} MCU 760 500 1
esp_prop {C16} {LCSC} {C14663}
esp_prop {C16} {MPN} {CC0603KRX7R9BB104}
esp_prop {C16} {Manufacturer} {Yageo}
esp_place Discrete.olb {CAP NP} {C17} {0.1uF/50V X7R} {c0603} MCU 760 520 1
esp_prop {C17} {LCSC} {C14663}
esp_prop {C17} {MPN} {CC0603KRX7R9BB104}
esp_prop {C17} {Manufacturer} {Yageo}
esp_place Discrete.olb {CAP NP} {C18} {0.1uF/50V X7R} {c0603} MCU 760 540 1
esp_prop {C18} {LCSC} {C14663}
esp_prop {C18} {MPN} {CC0603KRX7R9BB104}
esp_prop {C18} {Manufacturer} {Yageo}
esp_place Discrete.olb {CAP NP} {C19} {0.1uF/50V X7R} {c0603} MCU 760 560 1
esp_prop {C19} {LCSC} {C14663}
esp_prop {C19} {MPN} {CC0603KRX7R9BB104}
esp_prop {C19} {Manufacturer} {Yageo}
esp_place Discrete.olb {CAP NP} {C20} {10uF/25V X5R} {c0805} MCU 760 580 1
esp_prop {C20} {LCSC} {C15850}
esp_prop {C20} {MPN} {CL21A106KAYNNNE}
esp_prop {C20} {Manufacturer} {Samsung}
esp_place Discrete.olb {CAP NP} {C21} {1uF/16V X7R} {c0603} MCU 600 980 0
esp_prop {C21} {LCSC} {C59782}
esp_prop {C21} {MPN} {CL10B105KO8NNNC}
esp_prop {C21} {Manufacturer} {Samsung}
esp_place Discrete.olb {R} {R6} {10K 1%} {r0603} MCU 420 1600 0
esp_prop {R6} {LCSC} {C25804}
esp_prop {R6} {MPN} {0603WAF1002T5E}
esp_prop {R6} {Manufacturer} {UNI-ROYAL}
esp_place Discrete.olb {CAP NP} {C22} {1uF/16V X7R} {c0603} MCU 600 1840 0
esp_prop {C22} {LCSC} {C59782}
esp_prop {C22} {MPN} {CL10B105KO8NNNC}
esp_prop {C22} {Manufacturer} {Samsung}
esp_place Discrete.olb {SW TACT-SPST-C} {SW1} {RESET} {sw-2_2p90x3p90xh2p10_p4p15_smd} MCU 760 1820 0
esp_prop {SW1} {LCSC} {C115357}
esp_prop {SW1} {MPN} {SKRKAEE020}
esp_prop {SW1} {Manufacturer} {ALPS}
esp_place Discrete.olb {R} {R7} {10K 1%} {r0603} MCU 1000 1600 0
esp_prop {R7} {LCSC} {C25804}
esp_prop {R7} {MPN} {0603WAF1002T5E}
esp_prop {R7} {Manufacturer} {UNI-ROYAL}
esp_place Discrete.olb {SW TACT-SPST-C} {SW2} {BOOT} {sw-2_2p90x3p90xh2p10_p4p15_smd} MCU 1140 1820 0
esp_prop {SW2} {LCSC} {C115357}
esp_prop {SW2} {MPN} {SKRKAEE020}
esp_prop {SW2} {Manufacturer} {ALPS}
esp_place Discrete.olb {R} {R8} {10K 1%} {r0603} MCU 1000 2140 0
esp_prop {R8} {LCSC} {C25804}
esp_prop {R8} {MPN} {0603WAF1002T5E}
esp_prop {R8} {Manufacturer} {UNI-ROYAL}
esp_place Discrete.olb {R} {R9} {499R 1%} {r0603} MCU 1160 2140 0
esp_prop {R9} {LCSC} {C23065}
esp_prop {R9} {MPN} {0603WAF4990T5E}
esp_prop {R9} {Manufacturer} {UNI-ROYAL}
esp_place Discrete.olb {CAP NP} {C23} {DNP} {c0402} MCU 500 2840 0
esp_prop {C23} {DNP} {YES}
esp_place Discrete.olb {R} {R10} {0R} {r0402} MCU 700 2840 0
esp_prop {R10} {LCSC} {C17168}
esp_prop {R10} {MPN} {0402WGF0000TCE}
esp_prop {R10} {Manufacturer} {UNI-ROYAL}
esp_place Discrete.olb {CAP NP} {C24} {DNP} {c0402} MCU 900 2840 0
esp_prop {C24} {DNP} {YES}
esp_place Discrete.olb {R} {R11} {0R} {r0402} MCU 1100 2840 0
esp_prop {R11} {LCSC} {C17168}
esp_prop {R11} {MPN} {0402WGF0000TCE}
esp_prop {R11} {Manufacturer} {UNI-ROYAL}
esp_place Discrete.olb {R} {R12} {0R (DNP)} {r0402} MCU 1100 3040 0
esp_prop {R12} {LCSC} {C17168}
esp_prop {R12} {MPN} {0402WGF0000TCE}
esp_prop {R12} {Manufacturer} {UNI-ROYAL}
esp_prop {R12} {DNP} {YES}
esp_place Discrete.olb {CAP NP} {C25} {1.0pF C0G} {c0402} MCU 1400 2840 0
esp_prop {C25} {LCSC} {C1550}
esp_prop {C25} {MPN} {0402CG1R0C500NT}
esp_prop {C25} {Manufacturer} {FH}
esp_place Discrete.olb {INDUCTOR} {L2} {2.7nH} {l0402} MCU 1600 2840 0
esp_prop {L2} {LCSC} {C77108}
esp_prop {L2} {MPN} {LQG15HS2N7S02D}
esp_prop {L2} {Manufacturer} {Murata}
esp_place Discrete.olb {INDUCTOR} {L3} {3.9nH} {l0402} MCU 1800 2840 0
esp_prop {L3} {LCSC} {C77109}
esp_prop {L3} {MPN} {LQG15HS3N9S02D}
esp_prop {L3} {Manufacturer} {Murata}
esp_place custom {2450AT18A100E} {ANT1} {2450AT18A100E} {ant_3p20x1p60xh1p30_smd_2p} MCU 2100 2820 0
esp_prop {ANT1} {LCSC} {C17430588}
esp_prop {ANT1} {MPN} {2450AT18A0100001E}
esp_prop {ANT1} {Manufacturer} {Johanson}
esp_place custom {U.FL-R-SMT-1} {J5} {U.FL (DNP)} {ufl_2p60x3p00xh1p25_smd_3p} MCU 2600 2820 0
esp_prop {J5} {LCSC} {C88374}
esp_prop {J5} {MPN} {U.FL-R-SMT-1(80)}
esp_prop {J5} {Manufacturer} {Hirose}
esp_prop {J5} {DNP} {YES}
esp_place custom {ESP32-PICO-D4} {U3} {ESP32-PICO-D4} {qfn-48_h0p94_p0p50_ep} MCU 2000 380 0
esp_prop {U3} {LCSC} {C193707}
esp_prop {U3} {MPN} {ESP32-PICO-D4}
esp_prop {U3} {Manufacturer} {Espressif}
esp_place custom {USB_C_24P} {J6} {USB-C DX07S024JJ2} {usb-24_dx07s024jj2} MCU 3480 330 0
esp_prop {J6} {LCSC} {C2977282}
esp_prop {J6} {MPN} {DX07S024JJ2R1300}
esp_prop {J6} {Manufacturer} {JAE}
esp_place Discrete.olb {R} {R16} {5.1K 1%} {r0603} MCU 3500 860 0
esp_prop {R16} {LCSC} {C23186}
esp_prop {R16} {MPN} {0603WAF5101T5E}
esp_prop {R16} {Manufacturer} {UNI-ROYAL}
esp_place Discrete.olb {R} {R17} {5.1K 1%} {r0603} MCU 3640 860 0
esp_prop {R17} {LCSC} {C23186}
esp_prop {R17} {MPN} {0603WAF5101T5E}
esp_prop {R17} {Manufacturer} {UNI-ROYAL}
esp_place custom {USBLC6-2SC6} {U4} {USBLC6-2SC6} {sot23-6_h1p45_p0p95} MCU 3840 820 0
esp_prop {U4} {LCSC} {C7519}
esp_prop {U4} {MPN} {USBLC6-2SC6}
esp_prop {U4} {Manufacturer} {ST}
esp_place Discrete.olb {CAP NP} {C26} {0.1uF/50V X7R} {c0603} MCU 4300 460 1
esp_prop {C26} {LCSC} {C14663}
esp_prop {C26} {MPN} {CC0603KRX7R9BB104}
esp_prop {C26} {Manufacturer} {Yageo}
esp_place Discrete.olb {CAP NP} {C27} {10uF/25V X5R} {c0805} MCU 4300 480 1
esp_prop {C27} {LCSC} {C15850}
esp_prop {C27} {MPN} {CL21A106KAYNNNE}
esp_prop {C27} {Manufacturer} {Samsung}
esp_place custom {CH340C} {U5} {CH340C} {soic-16_h1p75_p1p27} MCU 3560 1150 0
esp_prop {U5} {LCSC} {C84681}
esp_prop {U5} {MPN} {CH340C}
esp_prop {U5} {Manufacturer} {WCH}
esp_place Discrete.olb {CAP NP} {C28} {0.1uF/50V X7R} {c0603} MCU 3520 1540 1
esp_prop {C28} {LCSC} {C14663}
esp_prop {C28} {MPN} {CC0603KRX7R9BB104}
esp_prop {C28} {Manufacturer} {Yageo}
esp_place Discrete.olb {CAP NP} {C29} {0.1uF/50V X7R} {c0603} MCU 3520 1560 1
esp_prop {C29} {LCSC} {C14663}
esp_prop {C29} {MPN} {CC0603KRX7R9BB104}
esp_prop {C29} {Manufacturer} {Yageo}
esp_place Discrete.olb {R} {R18} {1K} {r0603} MCU 4000 1160 0
esp_prop {R18} {LCSC} {C21190}
esp_prop {R18} {MPN} {0603WAF1001T5E}
esp_prop {R18} {Manufacturer} {UNI-ROYAL}
esp_place Discrete.olb {R} {R19} {10K 1%} {r0603} MCU 3760 1660 0
esp_prop {R19} {LCSC} {C25804}
esp_prop {R19} {MPN} {0603WAF1002T5E}
esp_prop {R19} {Manufacturer} {UNI-ROYAL}
esp_place custom {NPN_SOT23} {Q1} {MMBT3904} {sot23-3_h1p12_p0p95} MCU 3960 1680 0
esp_prop {Q1} {LCSC} {C20526}
esp_prop {Q1} {MPN} {MMBT3904}
esp_prop {Q1} {Manufacturer} {CJ}
esp_place Discrete.olb {R} {R20} {10K 1%} {r0603} MCU 3760 1960 0
esp_prop {R20} {LCSC} {C25804}
esp_prop {R20} {MPN} {0603WAF1002T5E}
esp_prop {R20} {Manufacturer} {UNI-ROYAL}
esp_place custom {NPN_SOT23} {Q2} {MMBT3904} {sot23-3_h1p12_p0p95} MCU 3960 1980 0
esp_prop {Q2} {LCSC} {C20526}
esp_prop {Q2} {MPN} {MMBT3904}
esp_prop {Q2} {Manufacturer} {CJ}
esp_place custom {CONN_2X10} {J2} {HDR 2x10 2.54mm} {header_2x10_p2p54_dip_180m} IO 1100 560 0
esp_prop {J2} {LCSC} {C492427}
esp_prop {J2} {MPN} {PZ254V-12-20P}
esp_prop {J2} {Manufacturer} {XFCN}
esp_place custom {CONN_2X10} {J3} {HDR 2x10 2.54mm} {header_2x10_p2p54_dip_180m} IO 3150 560 0
esp_prop {J3} {LCSC} {C492427}
esp_prop {J3} {MPN} {PZ254V-12-20P}
esp_prop {J3} {Manufacturer} {XFCN}
esp_place custom {CONN_1X6} {J4} {UART0 / PROG} {header_1x6_p2p54_dip_180m} IO 900 1900 0
esp_prop {J4} {LCSC} {C492405}
esp_prop {J4} {MPN} {PZ254V-11-06P}
esp_prop {J4} {Manufacturer} {XFCN}
set f [open {<RUN_DIR>/pins.txt} w]
foreach ref {J1 D1 D3 Q3 D4 R13 Q4 R14 R15 C1 C2 C3 C4 C5 C6 L1 U1 R1 C7 R2 R3 C8 C9 C10 C11 C12 C13 C14 C15 R4 D2 TP1 TP2 TP3 TP4 TP5 R5 C16 C17 C18 C19 C20 C21 R6 C22 SW1 R7 SW2 R8 R9 C23 R10 C24 R11 R12 C25 L2 L3 ANT1 J5 U3 J6 R16 R17 U4 C26 C27 U5 C28 C29 R18 R19 Q1 R20 Q2 J2 J3 J4} {
  set inst $::esp(inst,$ref)
  set it [$inst NewPinsIter $ST]; set k 0
  while {[incr k] < 80} {
    set pin [$it NextPin $ST]; if {$pin eq {NULL}} break
    set nm [DboTclHelper_sMakeCString]; $pin GetPinName $nm
    puts $f "$ref\t[DboTclHelper_sGetConstCharPtr $nm]\t[DboPortInst_sGetHotSpotX $pin $ST]\t[DboPortInst_sGetHotSpotY $pin $ST]"
  }
  delete_DboPartInstPinsIter $it
}
close $f
return "placed=[llength {J1 D1 D3 Q3 D4 R13 Q4 R14 R15 C1 C2 C3 C4 C5 C6 L1 U1 R1 C7 R2 R3 C8 C9 C10 C11 C12 C13 C14 C15 R4 D2 TP1 TP2 TP3 TP4 TP5 R5 C16 C17 C18 C19 C20 C21 R6 C22 SW1 R7 SW2 R8 R9 C23 R10 C24 R11 R12 C25 L2 L3 ANT1 J5 U3 J6 R16 R17 U4 C26 C27 U5 C28 C29 R18 R19 Q1 R20 Q2 J2 J3 J4}]"