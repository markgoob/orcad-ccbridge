
proc ::esp_cs {s} { DboTclHelper_sMakeCString $s }
proc ::esp_pt {x y} { DboTclHelper_sMakeCPoint $x $y }
proc ::esp_rc {a b c d} { DboTclHelper_sMakeCRect $a $b $c $d }

if {[info exists ::esp(S)]} { catch { delete_DboSession $::esp(S) } }
unset -nocomplain ::esp
array set ::esp {}
set ::esp(S) [DboTclHelper_sCreateSession]
set ::esp(ST) [DboState]
set S $::esp(S); set ST $::esp(ST)
set LIB [DboSession_CreateLib $S [esp_cs {<DESIGN_DIR>/ESP32_PICO_DCDC.OLB}] $ST]
set fR [$LIB GetDefaultFont $::DboLib_DEFAULT_FONT_PARTREFERENCE $ST]
set fV [$LIB GetDefaultFont $::DboLib_DEFAULT_FONT_PARTVALUE $ST]
set bad 0
set CELL [$LIB NewCell [esp_cs {ESP32-PICO-D4}] $ST]
set PART [$LIB NewPart [esp_cs {ESP32-PICO-D4.Normal}] $ST]
$CELL AddPart $PART
set PKG [$LIB NewPackage [esp_cs {ESP32-PICO-D4}] $ST]
set DEV [$PKG NewDevice [esp_cs {}] 0 $CELL $ST]
$PART SetPackagePtr $PKG; $PART SetCellPtr $CELL
$PART SetReference [esp_cs {U}]; $PART SetPartValue [esp_cs {ESP32-PICO-D4}]
$PART SetPinNamesAreVisible 1; $PART SetPinNumbersAreVisible 1
$PKG SetReferenceTemplate [esp_cs {U}]
$PKG SetPCBFootprint [esp_cs {qfn-48_h0p94_p0p50_ep}]
$PART NewSymbolPinScalar $ST [esp_cs {VDDA_1}] 4 [esp_pt 30 20] [esp_pt 0 20]
$PART NewSymbolPinScalar $ST [esp_cs {VDDA_43}] 4 [esp_pt 30 40] [esp_pt 0 40]
$PART NewSymbolPinScalar $ST [esp_cs {VDDA_46}] 4 [esp_pt 30 60] [esp_pt 0 60]
$PART NewSymbolPinScalar $ST [esp_cs {VDDA3P3_3}] 4 [esp_pt 30 80] [esp_pt 0 80]
$PART NewSymbolPinScalar $ST [esp_cs {VDDA3P3_4}] 4 [esp_pt 30 100] [esp_pt 0 100]
$PART NewSymbolPinScalar $ST [esp_cs {VDD3P3_RTC}] 4 [esp_pt 30 120] [esp_pt 0 120]
$PART NewSymbolPinScalar $ST [esp_cs {VDD3P3_CPU}] 4 [esp_pt 30 140] [esp_pt 0 140]
$PART NewSymbolPinScalar $ST [esp_cs {VDD_SDIO}] 4 [esp_pt 30 160] [esp_pt 0 160]
$PART NewSymbolPinScalar $ST [esp_cs {EN}] 0 [esp_pt 30 200] [esp_pt 0 200]
$PART NewSymbolPinScalar $ST [esp_cs {LNA_IN}] 1 [esp_pt 30 240] [esp_pt 0 240]
$PART NewSymbolPinScalar $ST [esp_cs {XTAL_N_NC}] 4 [esp_pt 30 280] [esp_pt 0 280]
$PART NewSymbolPinScalar $ST [esp_cs {XTAL_P_NC}] 4 [esp_pt 30 300] [esp_pt 0 300]
$PART NewSymbolPinScalar $ST [esp_cs {CAP2_NC}] 4 [esp_pt 30 320] [esp_pt 0 320]
$PART NewSymbolPinScalar $ST [esp_cs {CAP1_NC}] 4 [esp_pt 30 340] [esp_pt 0 340]
$PART NewSymbolPinScalar $ST [esp_cs {GND_EPAD}] 4 [esp_pt 30 380] [esp_pt 0 380]
$PART NewSymbolPinScalar $ST [esp_cs {IO0}] 1 [esp_pt 390 20] [esp_pt 420 20]
$PART NewSymbolPinScalar $ST [esp_cs {U0TXD/IO1}] 1 [esp_pt 390 40] [esp_pt 420 40]
$PART NewSymbolPinScalar $ST [esp_cs {IO2}] 1 [esp_pt 390 60] [esp_pt 420 60]
$PART NewSymbolPinScalar $ST [esp_cs {U0RXD/IO3}] 1 [esp_pt 390 80] [esp_pt 420 80]
$PART NewSymbolPinScalar $ST [esp_cs {IO4}] 1 [esp_pt 390 100] [esp_pt 420 100]
$PART NewSymbolPinScalar $ST [esp_cs {IO5}] 1 [esp_pt 390 120] [esp_pt 420 120]
$PART NewSymbolPinScalar $ST [esp_cs {MTDI/IO12}] 1 [esp_pt 390 140] [esp_pt 420 140]
$PART NewSymbolPinScalar $ST [esp_cs {MTCK/IO13}] 1 [esp_pt 390 160] [esp_pt 420 160]
$PART NewSymbolPinScalar $ST [esp_cs {MTMS/IO14}] 1 [esp_pt 390 180] [esp_pt 420 180]
$PART NewSymbolPinScalar $ST [esp_cs {MTDO/IO15}] 1 [esp_pt 390 200] [esp_pt 420 200]
$PART NewSymbolPinScalar $ST [esp_cs {IO18}] 1 [esp_pt 390 220] [esp_pt 420 220]
$PART NewSymbolPinScalar $ST [esp_cs {IO19}] 1 [esp_pt 390 240] [esp_pt 420 240]
$PART NewSymbolPinScalar $ST [esp_cs {IO21}] 1 [esp_pt 390 260] [esp_pt 420 260]
$PART NewSymbolPinScalar $ST [esp_cs {IO22}] 1 [esp_pt 390 280] [esp_pt 420 280]
$PART NewSymbolPinScalar $ST [esp_cs {IO23}] 1 [esp_pt 390 300] [esp_pt 420 300]
$PART NewSymbolPinScalar $ST [esp_cs {IO25}] 1 [esp_pt 390 320] [esp_pt 420 320]
$PART NewSymbolPinScalar $ST [esp_cs {IO26}] 1 [esp_pt 390 340] [esp_pt 420 340]
$PART NewSymbolPinScalar $ST [esp_cs {IO27}] 1 [esp_pt 390 360] [esp_pt 420 360]
$PART NewSymbolPinScalar $ST [esp_cs {IO32}] 1 [esp_pt 390 380] [esp_pt 420 380]
$PART NewSymbolPinScalar $ST [esp_cs {IO33}] 1 [esp_pt 390 400] [esp_pt 420 400]
$PART NewSymbolPinScalar $ST [esp_cs {IO34}] 0 [esp_pt 390 420] [esp_pt 420 420]
$PART NewSymbolPinScalar $ST [esp_cs {IO35}] 0 [esp_pt 390 440] [esp_pt 420 440]
$PART NewSymbolPinScalar $ST [esp_cs {SENSOR_VP/IO36}] 0 [esp_pt 390 460] [esp_pt 420 460]
$PART NewSymbolPinScalar $ST [esp_cs {SENSOR_CAPP/IO37}] 0 [esp_pt 390 480] [esp_pt 420 480]
$PART NewSymbolPinScalar $ST [esp_cs {SENSOR_CAPN/IO38}] 0 [esp_pt 390 500] [esp_pt 420 500]
$PART NewSymbolPinScalar $ST [esp_cs {SENSOR_VN/IO39}] 0 [esp_pt 390 520] [esp_pt 420 520]
$PART NewSymbolPinScalar $ST [esp_cs {IO16/FLASH_CS}] 1 [esp_pt 390 560] [esp_pt 420 560]
$PART NewSymbolPinScalar $ST [esp_cs {IO17/FLASH_SIO1}] 1 [esp_pt 390 580] [esp_pt 420 580]
$PART NewSymbolPinScalar $ST [esp_cs {SD2/IO9}] 1 [esp_pt 390 600] [esp_pt 420 600]
$PART NewSymbolPinScalar $ST [esp_cs {SD3/IO10}] 1 [esp_pt 390 620] [esp_pt 420 620]
$PART NewSymbolPinScalar $ST [esp_cs {CMD/IO11}] 1 [esp_pt 390 640] [esp_pt 420 640]
$PART NewSymbolPinScalar $ST [esp_cs {CLK/IO6}] 1 [esp_pt 390 660] [esp_pt 420 660]
$PART NewSymbolPinScalar $ST [esp_cs {SD0/IO7}] 1 [esp_pt 390 680] [esp_pt 420 680]
$PART NewSymbolPinScalar $ST [esp_cs {SD1/IO8}] 1 [esp_pt 390 700] [esp_pt 420 700]
if {![[$DEV NewPinNumber [esp_cs {1}] [DboTclHelper_sMakeInt 0]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {43}] [DboTclHelper_sMakeInt 1]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {46}] [DboTclHelper_sMakeInt 2]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {3}] [DboTclHelper_sMakeInt 3]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {4}] [DboTclHelper_sMakeInt 4]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {19}] [DboTclHelper_sMakeInt 5]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {37}] [DboTclHelper_sMakeInt 6]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {26}] [DboTclHelper_sMakeInt 7]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {9}] [DboTclHelper_sMakeInt 8]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {2}] [DboTclHelper_sMakeInt 9]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {44}] [DboTclHelper_sMakeInt 10]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {45}] [DboTclHelper_sMakeInt 11]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {47}] [DboTclHelper_sMakeInt 12]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {48}] [DboTclHelper_sMakeInt 13]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {49}] [DboTclHelper_sMakeInt 14]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {23}] [DboTclHelper_sMakeInt 15]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {41}] [DboTclHelper_sMakeInt 16]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {22}] [DboTclHelper_sMakeInt 17]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {40}] [DboTclHelper_sMakeInt 18]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {24}] [DboTclHelper_sMakeInt 19]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {34}] [DboTclHelper_sMakeInt 20]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {18}] [DboTclHelper_sMakeInt 21]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {20}] [DboTclHelper_sMakeInt 22]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {17}] [DboTclHelper_sMakeInt 23]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {21}] [DboTclHelper_sMakeInt 24]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {35}] [DboTclHelper_sMakeInt 25]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {38}] [DboTclHelper_sMakeInt 26]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {42}] [DboTclHelper_sMakeInt 27]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {39}] [DboTclHelper_sMakeInt 28]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {36}] [DboTclHelper_sMakeInt 29]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {14}] [DboTclHelper_sMakeInt 30]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {15}] [DboTclHelper_sMakeInt 31]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {16}] [DboTclHelper_sMakeInt 32]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {12}] [DboTclHelper_sMakeInt 33]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {13}] [DboTclHelper_sMakeInt 34]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {10}] [DboTclHelper_sMakeInt 35]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {11}] [DboTclHelper_sMakeInt 36]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {5}] [DboTclHelper_sMakeInt 37]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {6}] [DboTclHelper_sMakeInt 38]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {7}] [DboTclHelper_sMakeInt 39]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {8}] [DboTclHelper_sMakeInt 40]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {25}] [DboTclHelper_sMakeInt 41]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {27}] [DboTclHelper_sMakeInt 42]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {28}] [DboTclHelper_sMakeInt 43]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {29}] [DboTclHelper_sMakeInt 44]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {30}] [DboTclHelper_sMakeInt 45]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {31}] [DboTclHelper_sMakeInt 46]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {32}] [DboTclHelper_sMakeInt 47]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {33}] [DboTclHelper_sMakeInt 48]] OK]} {incr bad}
$PART NewBox $ST [esp_pt 30 0] [esp_pt 390 720]
$PART NewDisplayProp $ST [esp_cs {Part Reference}] [esp_pt 30 -14] $::DboValue_NOROTATION $fR $::DboValue_DEFAULT_OBJECT_COLOR
$PART NewDisplayProp $ST [esp_cs Value] [esp_pt 30 724] $::DboValue_NOROTATION $fV $::DboValue_DEFAULT_OBJECT_COLOR
$PART MarkModified; $PKG MarkModified; $CELL MarkModified
lappend ::esp(libparts) [list {ESP32-PICO-D4} 49 [$DEV GetPinCount $ST]]
set CELL [$LIB NewCell [esp_cs {TPS61201}] $ST]
set PART [$LIB NewPart [esp_cs {TPS61201.Normal}] $ST]
$CELL AddPart $PART
set PKG [$LIB NewPackage [esp_cs {TPS61201}] $ST]
set DEV [$PKG NewDevice [esp_cs {}] 0 $CELL $ST]
$PART SetPackagePtr $PKG; $PART SetCellPtr $CELL
$PART SetReference [esp_cs {U}]; $PART SetPartValue [esp_cs {TPS61201}]
$PART SetPinNamesAreVisible 1; $PART SetPinNumbersAreVisible 1
$PKG SetReferenceTemplate [esp_cs {U}]
$PKG SetPCBFootprint [esp_cs {vson-10_h1p00_p0p50_ep}]
$PART NewSymbolPinScalar $ST [esp_cs {VIN}] 7 [esp_pt 30 20] [esp_pt 0 20]
$PART NewSymbolPinScalar $ST [esp_cs {L}] 4 [esp_pt 30 40] [esp_pt 0 40]
$PART NewSymbolPinScalar $ST [esp_cs {EN}] 0 [esp_pt 30 60] [esp_pt 0 60]
$PART NewSymbolPinScalar $ST [esp_cs {UVLO}] 0 [esp_pt 30 80] [esp_pt 0 80]
$PART NewSymbolPinScalar $ST [esp_cs {PS}] 0 [esp_pt 30 100] [esp_pt 0 100]
$PART NewSymbolPinScalar $ST [esp_cs {GND}] 7 [esp_pt 30 140] [esp_pt 0 140]
$PART NewSymbolPinScalar $ST [esp_cs {VOUT}] 7 [esp_pt 230 20] [esp_pt 260 20]
$PART NewSymbolPinScalar $ST [esp_cs {FB}] 0 [esp_pt 230 40] [esp_pt 260 40]
$PART NewSymbolPinScalar $ST [esp_cs {VAUX}] 7 [esp_pt 230 60] [esp_pt 260 60]
$PART NewSymbolPinScalar $ST [esp_cs {PGND}] 7 [esp_pt 230 140] [esp_pt 260 140]
$PART NewSymbolPinScalar $ST [esp_cs {EP_PGND}] 7 [esp_pt 230 160] [esp_pt 260 160]
if {![[$DEV NewPinNumber [esp_cs {5}] [DboTclHelper_sMakeInt 0]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {3}] [DboTclHelper_sMakeInt 1]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {6}] [DboTclHelper_sMakeInt 2]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {7}] [DboTclHelper_sMakeInt 3]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {8}] [DboTclHelper_sMakeInt 4]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {9}] [DboTclHelper_sMakeInt 5]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {2}] [DboTclHelper_sMakeInt 6]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {10}] [DboTclHelper_sMakeInt 7]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {1}] [DboTclHelper_sMakeInt 8]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {4}] [DboTclHelper_sMakeInt 9]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {11}] [DboTclHelper_sMakeInt 10]] OK]} {incr bad}
$PART NewBox $ST [esp_pt 30 0] [esp_pt 230 180]
$PART NewDisplayProp $ST [esp_cs {Part Reference}] [esp_pt 30 -14] $::DboValue_NOROTATION $fR $::DboValue_DEFAULT_OBJECT_COLOR
$PART NewDisplayProp $ST [esp_cs Value] [esp_pt 30 184] $::DboValue_NOROTATION $fV $::DboValue_DEFAULT_OBJECT_COLOR
$PART MarkModified; $PKG MarkModified; $CELL MarkModified
lappend ::esp(libparts) [list {TPS61201} 11 [$DEV GetPinCount $ST]]
set CELL [$LIB NewCell [esp_cs {2450AT18A100E}] $ST]
set PART [$LIB NewPart [esp_cs {2450AT18A100E.Normal}] $ST]
$CELL AddPart $PART
set PKG [$LIB NewPackage [esp_cs {2450AT18A100E}] $ST]
set DEV [$PKG NewDevice [esp_cs {}] 0 $CELL $ST]
$PART SetPackagePtr $PKG; $PART SetCellPtr $CELL
$PART SetReference [esp_cs {ANT}]; $PART SetPartValue [esp_cs {2450AT18A100E}]
$PART SetPinNamesAreVisible 1; $PART SetPinNumbersAreVisible 1
$PKG SetReferenceTemplate [esp_cs {ANT}]
$PKG SetPCBFootprint [esp_cs {ant_3p20x1p60xh1p30_smd_2p}]
$PART NewSymbolPinScalar $ST [esp_cs {FEED}] 1 [esp_pt 30 20] [esp_pt 0 20]
$PART NewSymbolPinScalar $ST [esp_cs {NC}] 4 [esp_pt 130 20] [esp_pt 160 20]
if {![[$DEV NewPinNumber [esp_cs {1}] [DboTclHelper_sMakeInt 0]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {2}] [DboTclHelper_sMakeInt 1]] OK]} {incr bad}
$PART NewBox $ST [esp_pt 30 0] [esp_pt 130 40]
$PART NewDisplayProp $ST [esp_cs {Part Reference}] [esp_pt 30 -14] $::DboValue_NOROTATION $fR $::DboValue_DEFAULT_OBJECT_COLOR
$PART NewDisplayProp $ST [esp_cs Value] [esp_pt 30 44] $::DboValue_NOROTATION $fV $::DboValue_DEFAULT_OBJECT_COLOR
$PART MarkModified; $PKG MarkModified; $CELL MarkModified
lappend ::esp(libparts) [list {2450AT18A100E} 2 [$DEV GetPinCount $ST]]
set CELL [$LIB NewCell [esp_cs {U.FL-R-SMT-1}] $ST]
set PART [$LIB NewPart [esp_cs {U.FL-R-SMT-1.Normal}] $ST]
$CELL AddPart $PART
set PKG [$LIB NewPackage [esp_cs {U.FL-R-SMT-1}] $ST]
set DEV [$PKG NewDevice [esp_cs {}] 0 $CELL $ST]
$PART SetPackagePtr $PKG; $PART SetCellPtr $CELL
$PART SetReference [esp_cs {J}]; $PART SetPartValue [esp_cs {U.FL-R-SMT-1}]
$PART SetPinNamesAreVisible 1; $PART SetPinNumbersAreVisible 1
$PKG SetReferenceTemplate [esp_cs {J}]
$PKG SetPCBFootprint [esp_cs {ufl_2p60x3p00xh1p25_smd_3p}]
$PART NewSymbolPinScalar $ST [esp_cs {SIG}] 1 [esp_pt 30 20] [esp_pt 0 20]
$PART NewSymbolPinScalar $ST [esp_cs {GND_2}] 7 [esp_pt 150 20] [esp_pt 180 20]
$PART NewSymbolPinScalar $ST [esp_cs {GND_3}] 7 [esp_pt 150 40] [esp_pt 180 40]
if {![[$DEV NewPinNumber [esp_cs {1}] [DboTclHelper_sMakeInt 0]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {2}] [DboTclHelper_sMakeInt 1]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {3}] [DboTclHelper_sMakeInt 2]] OK]} {incr bad}
$PART NewBox $ST [esp_pt 30 0] [esp_pt 150 60]
$PART NewDisplayProp $ST [esp_cs {Part Reference}] [esp_pt 30 -14] $::DboValue_NOROTATION $fR $::DboValue_DEFAULT_OBJECT_COLOR
$PART NewDisplayProp $ST [esp_cs Value] [esp_pt 30 64] $::DboValue_NOROTATION $fV $::DboValue_DEFAULT_OBJECT_COLOR
$PART MarkModified; $PKG MarkModified; $CELL MarkModified
lappend ::esp(libparts) [list {U.FL-R-SMT-1} 3 [$DEV GetPinCount $ST]]
set CELL [$LIB NewCell [esp_cs {TP}] $ST]
set PART [$LIB NewPart [esp_cs {TP.Normal}] $ST]
$CELL AddPart $PART
set PKG [$LIB NewPackage [esp_cs {TP}] $ST]
set DEV [$PKG NewDevice [esp_cs {}] 0 $CELL $ST]
$PART SetPackagePtr $PKG; $PART SetCellPtr $CELL
$PART SetReference [esp_cs {TP}]; $PART SetPartValue [esp_cs {TP}]
$PART SetPinNamesAreVisible 1; $PART SetPinNumbersAreVisible 1
$PKG SetReferenceTemplate [esp_cs {TP}]
$PKG SetPCBFootprint [esp_cs {tp_1p00_smd}]
$PART NewSymbolPinScalar $ST [esp_cs {1}] 4 [esp_pt 30 20] [esp_pt 0 20]
if {![[$DEV NewPinNumber [esp_cs {1}] [DboTclHelper_sMakeInt 0]] OK]} {incr bad}
$PART NewBox $ST [esp_pt 30 0] [esp_pt 80 40]
$PART NewDisplayProp $ST [esp_cs {Part Reference}] [esp_pt 30 -14] $::DboValue_NOROTATION $fR $::DboValue_DEFAULT_OBJECT_COLOR
$PART NewDisplayProp $ST [esp_cs Value] [esp_pt 30 44] $::DboValue_NOROTATION $fV $::DboValue_DEFAULT_OBJECT_COLOR
$PART MarkModified; $PKG MarkModified; $CELL MarkModified
lappend ::esp(libparts) [list {TP} 1 [$DEV GetPinCount $ST]]
set CELL [$LIB NewCell [esp_cs {CONN_2X10}] $ST]
set PART [$LIB NewPart [esp_cs {CONN_2X10.Normal}] $ST]
$CELL AddPart $PART
set PKG [$LIB NewPackage [esp_cs {CONN_2X10}] $ST]
set DEV [$PKG NewDevice [esp_cs {}] 0 $CELL $ST]
$PART SetPackagePtr $PKG; $PART SetCellPtr $CELL
$PART SetReference [esp_cs {J}]; $PART SetPartValue [esp_cs {CONN_2X10}]
$PART SetPinNamesAreVisible 1; $PART SetPinNumbersAreVisible 1
$PKG SetReferenceTemplate [esp_cs {J}]
$PKG SetPCBFootprint [esp_cs {header_2x10_p2p54_dip_180m}]
$PART NewSymbolPinScalar $ST [esp_cs {1}] 4 [esp_pt 30 20] [esp_pt 0 20]
$PART NewSymbolPinScalar $ST [esp_cs {3}] 4 [esp_pt 30 40] [esp_pt 0 40]
$PART NewSymbolPinScalar $ST [esp_cs {5}] 4 [esp_pt 30 60] [esp_pt 0 60]
$PART NewSymbolPinScalar $ST [esp_cs {7}] 4 [esp_pt 30 80] [esp_pt 0 80]
$PART NewSymbolPinScalar $ST [esp_cs {9}] 4 [esp_pt 30 100] [esp_pt 0 100]
$PART NewSymbolPinScalar $ST [esp_cs {11}] 4 [esp_pt 30 120] [esp_pt 0 120]
$PART NewSymbolPinScalar $ST [esp_cs {13}] 4 [esp_pt 30 140] [esp_pt 0 140]
$PART NewSymbolPinScalar $ST [esp_cs {15}] 4 [esp_pt 30 160] [esp_pt 0 160]
$PART NewSymbolPinScalar $ST [esp_cs {17}] 4 [esp_pt 30 180] [esp_pt 0 180]
$PART NewSymbolPinScalar $ST [esp_cs {19}] 4 [esp_pt 30 200] [esp_pt 0 200]
$PART NewSymbolPinScalar $ST [esp_cs {2}] 4 [esp_pt 110 20] [esp_pt 140 20]
$PART NewSymbolPinScalar $ST [esp_cs {4}] 4 [esp_pt 110 40] [esp_pt 140 40]
$PART NewSymbolPinScalar $ST [esp_cs {6}] 4 [esp_pt 110 60] [esp_pt 140 60]
$PART NewSymbolPinScalar $ST [esp_cs {8}] 4 [esp_pt 110 80] [esp_pt 140 80]
$PART NewSymbolPinScalar $ST [esp_cs {10}] 4 [esp_pt 110 100] [esp_pt 140 100]
$PART NewSymbolPinScalar $ST [esp_cs {12}] 4 [esp_pt 110 120] [esp_pt 140 120]
$PART NewSymbolPinScalar $ST [esp_cs {14}] 4 [esp_pt 110 140] [esp_pt 140 140]
$PART NewSymbolPinScalar $ST [esp_cs {16}] 4 [esp_pt 110 160] [esp_pt 140 160]
$PART NewSymbolPinScalar $ST [esp_cs {18}] 4 [esp_pt 110 180] [esp_pt 140 180]
$PART NewSymbolPinScalar $ST [esp_cs {20}] 4 [esp_pt 110 200] [esp_pt 140 200]
if {![[$DEV NewPinNumber [esp_cs {1}] [DboTclHelper_sMakeInt 0]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {3}] [DboTclHelper_sMakeInt 1]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {5}] [DboTclHelper_sMakeInt 2]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {7}] [DboTclHelper_sMakeInt 3]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {9}] [DboTclHelper_sMakeInt 4]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {11}] [DboTclHelper_sMakeInt 5]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {13}] [DboTclHelper_sMakeInt 6]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {15}] [DboTclHelper_sMakeInt 7]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {17}] [DboTclHelper_sMakeInt 8]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {19}] [DboTclHelper_sMakeInt 9]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {2}] [DboTclHelper_sMakeInt 10]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {4}] [DboTclHelper_sMakeInt 11]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {6}] [DboTclHelper_sMakeInt 12]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {8}] [DboTclHelper_sMakeInt 13]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {10}] [DboTclHelper_sMakeInt 14]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {12}] [DboTclHelper_sMakeInt 15]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {14}] [DboTclHelper_sMakeInt 16]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {16}] [DboTclHelper_sMakeInt 17]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {18}] [DboTclHelper_sMakeInt 18]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {20}] [DboTclHelper_sMakeInt 19]] OK]} {incr bad}
$PART NewBox $ST [esp_pt 30 0] [esp_pt 110 220]
$PART NewDisplayProp $ST [esp_cs {Part Reference}] [esp_pt 30 -14] $::DboValue_NOROTATION $fR $::DboValue_DEFAULT_OBJECT_COLOR
$PART NewDisplayProp $ST [esp_cs Value] [esp_pt 30 224] $::DboValue_NOROTATION $fV $::DboValue_DEFAULT_OBJECT_COLOR
$PART MarkModified; $PKG MarkModified; $CELL MarkModified
lappend ::esp(libparts) [list {CONN_2X10} 20 [$DEV GetPinCount $ST]]
set CELL [$LIB NewCell [esp_cs {USB_C_24P}] $ST]
set PART [$LIB NewPart [esp_cs {USB_C_24P.Normal}] $ST]
$CELL AddPart $PART
set PKG [$LIB NewPackage [esp_cs {USB_C_24P}] $ST]
set DEV [$PKG NewDevice [esp_cs {}] 0 $CELL $ST]
$PART SetPackagePtr $PKG; $PART SetCellPtr $CELL
$PART SetReference [esp_cs {J}]; $PART SetPartValue [esp_cs {USB_C_24P}]
$PART SetPinNamesAreVisible 1; $PART SetPinNumbersAreVisible 1
$PKG SetReferenceTemplate [esp_cs {J}]
$PKG SetPCBFootprint [esp_cs {usb-24_dx07s024jj2}]
$PART NewSymbolPinScalar $ST [esp_cs {VBUS_A4}] 7 [esp_pt 30 20] [esp_pt 0 20]
$PART NewSymbolPinScalar $ST [esp_cs {VBUS_A9}] 7 [esp_pt 30 40] [esp_pt 0 40]
$PART NewSymbolPinScalar $ST [esp_cs {VBUS_B4}] 7 [esp_pt 30 60] [esp_pt 0 60]
$PART NewSymbolPinScalar $ST [esp_cs {VBUS_B9}] 7 [esp_pt 30 80] [esp_pt 0 80]
$PART NewSymbolPinScalar $ST [esp_cs {CC1}] 1 [esp_pt 30 120] [esp_pt 0 120]
$PART NewSymbolPinScalar $ST [esp_cs {CC2}] 1 [esp_pt 30 140] [esp_pt 0 140]
$PART NewSymbolPinScalar $ST [esp_cs {DP1}] 1 [esp_pt 30 180] [esp_pt 0 180]
$PART NewSymbolPinScalar $ST [esp_cs {DP2}] 1 [esp_pt 30 200] [esp_pt 0 200]
$PART NewSymbolPinScalar $ST [esp_cs {DN1}] 1 [esp_pt 30 220] [esp_pt 0 220]
$PART NewSymbolPinScalar $ST [esp_cs {DN2}] 1 [esp_pt 30 240] [esp_pt 0 240]
$PART NewSymbolPinScalar $ST [esp_cs {SBU1}] 1 [esp_pt 30 280] [esp_pt 0 280]
$PART NewSymbolPinScalar $ST [esp_cs {SBU2}] 1 [esp_pt 30 300] [esp_pt 0 300]
$PART NewSymbolPinScalar $ST [esp_cs {H1}] 4 [esp_pt 30 340] [esp_pt 0 340]
$PART NewSymbolPinScalar $ST [esp_cs {H2}] 4 [esp_pt 30 360] [esp_pt 0 360]
$PART NewSymbolPinScalar $ST [esp_cs {GND_A1}] 7 [esp_pt 170 20] [esp_pt 200 20]
$PART NewSymbolPinScalar $ST [esp_cs {GND_A12}] 7 [esp_pt 170 40] [esp_pt 200 40]
$PART NewSymbolPinScalar $ST [esp_cs {GND_B1}] 7 [esp_pt 170 60] [esp_pt 200 60]
$PART NewSymbolPinScalar $ST [esp_cs {GND_B12}] 7 [esp_pt 170 80] [esp_pt 200 80]
$PART NewSymbolPinScalar $ST [esp_cs {SHELL_G1}] 4 [esp_pt 170 100] [esp_pt 200 100]
$PART NewSymbolPinScalar $ST [esp_cs {SHELL_G1_1}] 4 [esp_pt 170 120] [esp_pt 200 120]
$PART NewSymbolPinScalar $ST [esp_cs {SHELL_G2}] 4 [esp_pt 170 140] [esp_pt 200 140]
$PART NewSymbolPinScalar $ST [esp_cs {SHELL_G2_1}] 4 [esp_pt 170 160] [esp_pt 200 160]
$PART NewSymbolPinScalar $ST [esp_cs {SHELL_G3}] 4 [esp_pt 170 180] [esp_pt 200 180]
$PART NewSymbolPinScalar $ST [esp_cs {SHELL_G4}] 4 [esp_pt 170 200] [esp_pt 200 200]
$PART NewSymbolPinScalar $ST [esp_cs {TX1P}] 1 [esp_pt 170 240] [esp_pt 200 240]
$PART NewSymbolPinScalar $ST [esp_cs {TX1N}] 1 [esp_pt 170 260] [esp_pt 200 260]
$PART NewSymbolPinScalar $ST [esp_cs {TX2P}] 1 [esp_pt 170 280] [esp_pt 200 280]
$PART NewSymbolPinScalar $ST [esp_cs {TX2N}] 1 [esp_pt 170 300] [esp_pt 200 300]
$PART NewSymbolPinScalar $ST [esp_cs {RX1P}] 1 [esp_pt 170 320] [esp_pt 200 320]
$PART NewSymbolPinScalar $ST [esp_cs {RX1N}] 1 [esp_pt 170 340] [esp_pt 200 340]
$PART NewSymbolPinScalar $ST [esp_cs {RX2P}] 1 [esp_pt 170 360] [esp_pt 200 360]
$PART NewSymbolPinScalar $ST [esp_cs {RX2N}] 1 [esp_pt 170 380] [esp_pt 200 380]
if {![[$DEV NewPinNumber [esp_cs {A4}] [DboTclHelper_sMakeInt 0]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {A9}] [DboTclHelper_sMakeInt 1]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {B4}] [DboTclHelper_sMakeInt 2]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {B9}] [DboTclHelper_sMakeInt 3]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {A5}] [DboTclHelper_sMakeInt 4]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {B5}] [DboTclHelper_sMakeInt 5]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {A6}] [DboTclHelper_sMakeInt 6]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {B6}] [DboTclHelper_sMakeInt 7]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {A7}] [DboTclHelper_sMakeInt 8]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {B7}] [DboTclHelper_sMakeInt 9]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {A8}] [DboTclHelper_sMakeInt 10]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {B8}] [DboTclHelper_sMakeInt 11]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {H1}] [DboTclHelper_sMakeInt 12]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {H2}] [DboTclHelper_sMakeInt 13]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {A1}] [DboTclHelper_sMakeInt 14]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {A12}] [DboTclHelper_sMakeInt 15]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {B1}] [DboTclHelper_sMakeInt 16]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {B12}] [DboTclHelper_sMakeInt 17]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {G1}] [DboTclHelper_sMakeInt 18]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {G1_1}] [DboTclHelper_sMakeInt 19]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {G2}] [DboTclHelper_sMakeInt 20]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {G2_1}] [DboTclHelper_sMakeInt 21]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {G3}] [DboTclHelper_sMakeInt 22]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {G4}] [DboTclHelper_sMakeInt 23]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {A2}] [DboTclHelper_sMakeInt 24]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {A3}] [DboTclHelper_sMakeInt 25]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {B2}] [DboTclHelper_sMakeInt 26]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {B3}] [DboTclHelper_sMakeInt 27]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {B11}] [DboTclHelper_sMakeInt 28]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {B10}] [DboTclHelper_sMakeInt 29]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {A11}] [DboTclHelper_sMakeInt 30]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {A10}] [DboTclHelper_sMakeInt 31]] OK]} {incr bad}
$PART NewBox $ST [esp_pt 30 0] [esp_pt 170 400]
$PART NewDisplayProp $ST [esp_cs {Part Reference}] [esp_pt 30 -14] $::DboValue_NOROTATION $fR $::DboValue_DEFAULT_OBJECT_COLOR
$PART NewDisplayProp $ST [esp_cs Value] [esp_pt 30 404] $::DboValue_NOROTATION $fV $::DboValue_DEFAULT_OBJECT_COLOR
$PART MarkModified; $PKG MarkModified; $CELL MarkModified
lappend ::esp(libparts) [list {USB_C_24P} 32 [$DEV GetPinCount $ST]]
set CELL [$LIB NewCell [esp_cs {CH340C}] $ST]
set PART [$LIB NewPart [esp_cs {CH340C.Normal}] $ST]
$CELL AddPart $PART
set PKG [$LIB NewPackage [esp_cs {CH340C}] $ST]
set DEV [$PKG NewDevice [esp_cs {}] 0 $CELL $ST]
$PART SetPackagePtr $PKG; $PART SetCellPtr $CELL
$PART SetReference [esp_cs {U}]; $PART SetPartValue [esp_cs {CH340C}]
$PART SetPinNamesAreVisible 1; $PART SetPinNumbersAreVisible 1
$PKG SetReferenceTemplate [esp_cs {U}]
$PKG SetPCBFootprint [esp_cs {soic-16_h1p75_p1p27}]
$PART NewSymbolPinScalar $ST [esp_cs {VCC}] 7 [esp_pt 30 20] [esp_pt 0 20]
$PART NewSymbolPinScalar $ST [esp_cs {V3}] 7 [esp_pt 30 40] [esp_pt 0 40]
$PART NewSymbolPinScalar $ST [esp_cs {GND}] 7 [esp_pt 30 60] [esp_pt 0 60]
$PART NewSymbolPinScalar $ST [esp_cs {UD+}] 1 [esp_pt 30 100] [esp_pt 0 100]
$PART NewSymbolPinScalar $ST [esp_cs {UD-}] 1 [esp_pt 30 120] [esp_pt 0 120]
$PART NewSymbolPinScalar $ST [esp_cs {TXD}] 2 [esp_pt 150 20] [esp_pt 180 20]
$PART NewSymbolPinScalar $ST [esp_cs {RXD}] 0 [esp_pt 150 40] [esp_pt 180 40]
$PART NewSymbolPinScalar $ST [esp_cs {DTR#}] 2 [esp_pt 150 80] [esp_pt 180 80]
$PART NewSymbolPinScalar $ST [esp_cs {RTS#}] 2 [esp_pt 150 100] [esp_pt 180 100]
$PART NewSymbolPinScalar $ST [esp_cs {CTS#}] 0 [esp_pt 150 140] [esp_pt 180 140]
$PART NewSymbolPinScalar $ST [esp_cs {DSR#}] 0 [esp_pt 150 160] [esp_pt 180 160]
$PART NewSymbolPinScalar $ST [esp_cs {RI#}] 0 [esp_pt 150 180] [esp_pt 180 180]
$PART NewSymbolPinScalar $ST [esp_cs {DCD#}] 0 [esp_pt 150 200] [esp_pt 180 200]
$PART NewSymbolPinScalar $ST [esp_cs {OUT#}] 2 [esp_pt 150 240] [esp_pt 180 240]
$PART NewSymbolPinScalar $ST [esp_cs {NC}] 4 [esp_pt 150 260] [esp_pt 180 260]
$PART NewSymbolPinScalar $ST [esp_cs {R232}] 0 [esp_pt 150 280] [esp_pt 180 280]
if {![[$DEV NewPinNumber [esp_cs {16}] [DboTclHelper_sMakeInt 0]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {4}] [DboTclHelper_sMakeInt 1]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {1}] [DboTclHelper_sMakeInt 2]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {5}] [DboTclHelper_sMakeInt 3]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {6}] [DboTclHelper_sMakeInt 4]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {2}] [DboTclHelper_sMakeInt 5]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {3}] [DboTclHelper_sMakeInt 6]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {13}] [DboTclHelper_sMakeInt 7]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {14}] [DboTclHelper_sMakeInt 8]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {9}] [DboTclHelper_sMakeInt 9]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {10}] [DboTclHelper_sMakeInt 10]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {11}] [DboTclHelper_sMakeInt 11]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {12}] [DboTclHelper_sMakeInt 12]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {8}] [DboTclHelper_sMakeInt 13]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {7}] [DboTclHelper_sMakeInt 14]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {15}] [DboTclHelper_sMakeInt 15]] OK]} {incr bad}
$PART NewBox $ST [esp_pt 30 0] [esp_pt 150 300]
$PART NewDisplayProp $ST [esp_cs {Part Reference}] [esp_pt 30 -14] $::DboValue_NOROTATION $fR $::DboValue_DEFAULT_OBJECT_COLOR
$PART NewDisplayProp $ST [esp_cs Value] [esp_pt 30 304] $::DboValue_NOROTATION $fV $::DboValue_DEFAULT_OBJECT_COLOR
$PART MarkModified; $PKG MarkModified; $CELL MarkModified
lappend ::esp(libparts) [list {CH340C} 16 [$DEV GetPinCount $ST]]
set CELL [$LIB NewCell [esp_cs {USBLC6-2SC6}] $ST]
set PART [$LIB NewPart [esp_cs {USBLC6-2SC6.Normal}] $ST]
$CELL AddPart $PART
set PKG [$LIB NewPackage [esp_cs {USBLC6-2SC6}] $ST]
set DEV [$PKG NewDevice [esp_cs {}] 0 $CELL $ST]
$PART SetPackagePtr $PKG; $PART SetCellPtr $CELL
$PART SetReference [esp_cs {U}]; $PART SetPartValue [esp_cs {USBLC6-2SC6}]
$PART SetPinNamesAreVisible 1; $PART SetPinNumbersAreVisible 1
$PKG SetReferenceTemplate [esp_cs {U}]
$PKG SetPCBFootprint [esp_cs {sot23-6_h1p45_p0p95}]
$PART NewSymbolPinScalar $ST [esp_cs {IO1_1}] 1 [esp_pt 30 20] [esp_pt 0 20]
$PART NewSymbolPinScalar $ST [esp_cs {IO1_6}] 1 [esp_pt 30 40] [esp_pt 0 40]
$PART NewSymbolPinScalar $ST [esp_cs {IO2_3}] 1 [esp_pt 30 60] [esp_pt 0 60]
$PART NewSymbolPinScalar $ST [esp_cs {IO2_4}] 1 [esp_pt 30 80] [esp_pt 0 80]
$PART NewSymbolPinScalar $ST [esp_cs {VBUS}] 7 [esp_pt 130 20] [esp_pt 160 20]
$PART NewSymbolPinScalar $ST [esp_cs {GND}] 7 [esp_pt 130 40] [esp_pt 160 40]
if {![[$DEV NewPinNumber [esp_cs {1}] [DboTclHelper_sMakeInt 0]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {6}] [DboTclHelper_sMakeInt 1]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {3}] [DboTclHelper_sMakeInt 2]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {4}] [DboTclHelper_sMakeInt 3]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {5}] [DboTclHelper_sMakeInt 4]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {2}] [DboTclHelper_sMakeInt 5]] OK]} {incr bad}
$PART NewBox $ST [esp_pt 30 0] [esp_pt 130 100]
$PART NewDisplayProp $ST [esp_cs {Part Reference}] [esp_pt 30 -14] $::DboValue_NOROTATION $fR $::DboValue_DEFAULT_OBJECT_COLOR
$PART NewDisplayProp $ST [esp_cs Value] [esp_pt 30 104] $::DboValue_NOROTATION $fV $::DboValue_DEFAULT_OBJECT_COLOR
$PART MarkModified; $PKG MarkModified; $CELL MarkModified
lappend ::esp(libparts) [list {USBLC6-2SC6} 6 [$DEV GetPinCount $ST]]
set CELL [$LIB NewCell [esp_cs {NPN_SOT23}] $ST]
set PART [$LIB NewPart [esp_cs {NPN_SOT23.Normal}] $ST]
$CELL AddPart $PART
set PKG [$LIB NewPackage [esp_cs {NPN_SOT23}] $ST]
set DEV [$PKG NewDevice [esp_cs {}] 0 $CELL $ST]
$PART SetPackagePtr $PKG; $PART SetCellPtr $CELL
$PART SetReference [esp_cs {Q}]; $PART SetPartValue [esp_cs {NPN_SOT23}]
$PART SetPinNamesAreVisible 1; $PART SetPinNumbersAreVisible 1
$PKG SetReferenceTemplate [esp_cs {Q}]
$PKG SetPCBFootprint [esp_cs {sot23-3_h1p12_p0p95}]
$PART NewSymbolPinScalar $ST [esp_cs {B}] 0 [esp_pt 30 20] [esp_pt 0 20]
$PART NewSymbolPinScalar $ST [esp_cs {C}] 4 [esp_pt 90 20] [esp_pt 120 20]
$PART NewSymbolPinScalar $ST [esp_cs {E}] 4 [esp_pt 90 40] [esp_pt 120 40]
if {![[$DEV NewPinNumber [esp_cs {1}] [DboTclHelper_sMakeInt 0]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {3}] [DboTclHelper_sMakeInt 1]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {2}] [DboTclHelper_sMakeInt 2]] OK]} {incr bad}
$PART NewBox $ST [esp_pt 30 0] [esp_pt 90 60]
$PART NewDisplayProp $ST [esp_cs {Part Reference}] [esp_pt 30 -14] $::DboValue_NOROTATION $fR $::DboValue_DEFAULT_OBJECT_COLOR
$PART NewDisplayProp $ST [esp_cs Value] [esp_pt 30 64] $::DboValue_NOROTATION $fV $::DboValue_DEFAULT_OBJECT_COLOR
$PART MarkModified; $PKG MarkModified; $CELL MarkModified
lappend ::esp(libparts) [list {NPN_SOT23} 3 [$DEV GetPinCount $ST]]
set CELL [$LIB NewCell [esp_cs {NMOS_SOT23}] $ST]
set PART [$LIB NewPart [esp_cs {NMOS_SOT23.Normal}] $ST]
$CELL AddPart $PART
set PKG [$LIB NewPackage [esp_cs {NMOS_SOT23}] $ST]
set DEV [$PKG NewDevice [esp_cs {}] 0 $CELL $ST]
$PART SetPackagePtr $PKG; $PART SetCellPtr $CELL
$PART SetReference [esp_cs {Q}]; $PART SetPartValue [esp_cs {NMOS_SOT23}]
$PART SetPinNamesAreVisible 1; $PART SetPinNumbersAreVisible 1
$PKG SetReferenceTemplate [esp_cs {Q}]
$PKG SetPCBFootprint [esp_cs {sot23-3_h1p12_p0p95}]
$PART NewSymbolPinScalar $ST [esp_cs {G}] 0 [esp_pt 30 20] [esp_pt 0 20]
$PART NewSymbolPinScalar $ST [esp_cs {D}] 4 [esp_pt 90 20] [esp_pt 120 20]
$PART NewSymbolPinScalar $ST [esp_cs {S}] 4 [esp_pt 90 40] [esp_pt 120 40]
if {![[$DEV NewPinNumber [esp_cs {1}] [DboTclHelper_sMakeInt 0]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {3}] [DboTclHelper_sMakeInt 1]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {2}] [DboTclHelper_sMakeInt 2]] OK]} {incr bad}
$PART NewBox $ST [esp_pt 30 0] [esp_pt 90 60]
$PART NewDisplayProp $ST [esp_cs {Part Reference}] [esp_pt 30 -14] $::DboValue_NOROTATION $fR $::DboValue_DEFAULT_OBJECT_COLOR
$PART NewDisplayProp $ST [esp_cs Value] [esp_pt 30 64] $::DboValue_NOROTATION $fV $::DboValue_DEFAULT_OBJECT_COLOR
$PART MarkModified; $PKG MarkModified; $CELL MarkModified
lappend ::esp(libparts) [list {NMOS_SOT23} 3 [$DEV GetPinCount $ST]]
set CELL [$LIB NewCell [esp_cs {CONN_1X6}] $ST]
set PART [$LIB NewPart [esp_cs {CONN_1X6.Normal}] $ST]
$CELL AddPart $PART
set PKG [$LIB NewPackage [esp_cs {CONN_1X6}] $ST]
set DEV [$PKG NewDevice [esp_cs {}] 0 $CELL $ST]
$PART SetPackagePtr $PKG; $PART SetCellPtr $CELL
$PART SetReference [esp_cs {J}]; $PART SetPartValue [esp_cs {CONN_1X6}]
$PART SetPinNamesAreVisible 1; $PART SetPinNumbersAreVisible 1
$PKG SetReferenceTemplate [esp_cs {J}]
$PKG SetPCBFootprint [esp_cs {header_1x6_p2p54_dip_180m}]
$PART NewSymbolPinScalar $ST [esp_cs {1}] 4 [esp_pt 110 20] [esp_pt 140 20]
$PART NewSymbolPinScalar $ST [esp_cs {2}] 4 [esp_pt 110 40] [esp_pt 140 40]
$PART NewSymbolPinScalar $ST [esp_cs {3}] 4 [esp_pt 110 60] [esp_pt 140 60]
$PART NewSymbolPinScalar $ST [esp_cs {4}] 4 [esp_pt 110 80] [esp_pt 140 80]
$PART NewSymbolPinScalar $ST [esp_cs {5}] 4 [esp_pt 110 100] [esp_pt 140 100]
$PART NewSymbolPinScalar $ST [esp_cs {6}] 4 [esp_pt 110 120] [esp_pt 140 120]
if {![[$DEV NewPinNumber [esp_cs {1}] [DboTclHelper_sMakeInt 0]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {2}] [DboTclHelper_sMakeInt 1]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {3}] [DboTclHelper_sMakeInt 2]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {4}] [DboTclHelper_sMakeInt 3]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {5}] [DboTclHelper_sMakeInt 4]] OK]} {incr bad}
if {![[$DEV NewPinNumber [esp_cs {6}] [DboTclHelper_sMakeInt 5]] OK]} {incr bad}
$PART NewBox $ST [esp_pt 30 0] [esp_pt 110 140]
$PART NewDisplayProp $ST [esp_cs {Part Reference}] [esp_pt 30 -14] $::DboValue_NOROTATION $fR $::DboValue_DEFAULT_OBJECT_COLOR
$PART NewDisplayProp $ST [esp_cs Value] [esp_pt 30 144] $::DboValue_NOROTATION $fV $::DboValue_DEFAULT_OBJECT_COLOR
$PART MarkModified; $PKG MarkModified; $CELL MarkModified
lappend ::esp(libparts) [list {CONN_1X6} 6 [$DEV GetPinCount $ST]]
$S MarkAllLibForSave $LIB
set ok [[$S SaveLib $LIB] OK]
$S RemoveLib $LIB
return "saveLib=$ok badPinNumbers=$bad parts=$::esp(libparts)"