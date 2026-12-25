
proc ::esp_cs {s} { DboTclHelper_sMakeCString $s }
proc ::esp_pt {x y} { DboTclHelper_sMakeCPoint $x $y }
proc ::esp_rc {a b c d} { DboTclHelper_sMakeCRect $a $b $c $d }

set S $::esp(S); set ST $::esp(ST); set D $::esp(D)
set CS $::esp(lib,capsym)
set VCC [$CS GetGlobalSymbol [esp_cs VCC_BAR] $ST]
set GNDS [$CS GetGlobalSymbol [esp_cs GND] $ST]
set OPL [$CS GetOffPageSymbol [esp_cs OFFPAGELEFT-L] $ST]
proc ::esp_pwr {PG ST VCC name x y nx ny} {
  set g [$PG NewGlobal $ST [esp_cs $name] $VCC [esp_pt [expr {$x-10}] [expr {$y-10}]]]; set hit 0
  set it [$g NewDisplayPropsIter $ST]
  while {1} { set dp [$it NextProp $ST]; if {$dp eq {NULL}} break
    set nm [DboTclHelper_sMakeCString]; $dp GetName $nm
    if {[DboTclHelper_sGetConstCharPtr $nm] eq {Name}} { $dp SetLocation [esp_pt $nx $ny]; incr hit } }
  delete_DboDisplayPropsIter $it
  if {$hit != 1} { error "esp_pwr $name: Name display prop hits=$hit" } }
proc ::esp_offl {PG ST OPL name x y nx} {
  set op [$PG NewOffPageConnector $ST [esp_cs $name] $OPL [esp_pt [expr {$x-10}] [expr {$y-10}]]]
  $op SetMirror 1; set hit 0
  set it [$op NewDisplayPropsIter $ST]
  while {1} { set dp [$it NextProp $ST]; if {$dp eq {NULL}} break
    set nm [DboTclHelper_sMakeCString]; $dp GetName $nm
    if {[DboTclHelper_sGetConstCharPtr $nm] eq {Name}} { $dp SetLocation [esp_pt $nx 5]; incr hit } }
  delete_DboDisplayPropsIter $it
  if {$hit != 1} { error "esp_offl $name: Name display prop hits=$hit" }
  set h [$op GetOffsetHotSpot $ST]
  if {[DboTclHelper_sGetCPointX $h] != $x || [DboTclHelper_sGetCPointY $h] != $y} { error "esp_offl $name: hot spot moved" } }
set TBS [$CS GetTitleBlockSymbol [esp_cs TitleBlock0] $ST]
set fA [$D GetDefaultFont $::DboLib_DEFAULT_FONT_ALIAS $ST]
set fC [$D GetDefaultFont $::DboLib_DEFAULT_FONT_COMMENT $ST]
set n 0
set PG $::esp(pg,POWER)
esp_pwr $PG $ST $VCC {VBAT} 520 660 22 2
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 660 670]
esp_pwr $PG $ST $VCC {VBAT} 900 650 22 2
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 760 650]
esp_pwr $PG $ST $VCC {VBUS} 430 1470 -20 2
esp_pwr $PG $ST $VCC {VIN} 560 1470 22 2
esp_pwr $PG $ST $VCC {VIN} 920 1460 22 2
esp_pwr $PG $ST $VCC {VBAT} 920 1480 22 2
esp_pwr $PG $ST $VCC {VBAT} 1050 1470 -20 2
esp_pwr $PG $ST $VCC {VIN} 1180 1470 22 2
$PG NewGlobal $ST [esp_cs {3V3}] $VCC [esp_pt 520 1700]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 910 1820]
$PG NewGlobal $ST [esp_cs {VBUS}] $VCC [esp_pt 1100 1700]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 1260 1840]
$PG NewGlobal $ST [esp_cs {VIN}] $VCC [esp_pt 1850 460]
esp_pwr $PG $ST $VCC {VIN} 2120 640 -16 2
esp_pwr $PG $ST $VCC {3V3} 2460 640 22 2
esp_pwr $PG $ST $VCC {3V3} 2460 660 22 2
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 2110 760]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 2450 760]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 2450 780]
$PG NewGlobal $ST [esp_cs {VIN}] $VCC [esp_pt 1860 840]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 2660 960]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 2840 980]
$PG NewGlobal $ST [esp_cs {3V3}] $VCC [esp_pt 3600 580]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 3600 710]
$PG NewGlobal $ST [esp_cs {3V3}] $VCC [esp_pt 4060 580]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 4120 910]
esp_pwr $PG $ST $VCC {VIN} 1720 1580 -16 2
esp_pwr $PG $ST $VCC {3V3} 1920 1580 -16 2
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 2110 1580]
esp_pwr $PG $ST $VCC {VBAT} 1720 1780 -20 2
esp_pwr $PG $ST $VCC {VBUS} 1920 1780 -20 2
$PG NewGlobal $ST [esp_cs {VIN}] $VCC [esp_pt 1100 530]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 1130 700]
$PG NewGlobal $ST [esp_cs {3V3}] $VCC [esp_pt 3400 530]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 3430 720]
$PG NewGraphicBoxInst $ST [esp_rc 300 300 1450 1150] [esp_pt 300 300] $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 310 306 1440 322] [esp_pt 310 306] [esp_cs {[ BAT / DC INPUT 1.0V ~ 5.0V (J1 -> VBAT, TVS)  +  VIN FILTER BANK ]}] $fC $::DboValue_NOROTATION
$PG NewGraphicBoxInst $ST [esp_rc 300 1300 1450 2050] [esp_pt 300 1300] $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 310 1306 1440 1322] [esp_pt 310 1306] [esp_cs {[ POWER PATH: USB VBUS (D3) / BATTERY (Q3 NMOS || D4) -> VIN, AUTO-SELECT ]}] $fC $::DboValue_NOROTATION
$PG NewGraphicBoxInst $ST [esp_rc 1600 300 3150 1150] [esp_pt 1600 300] $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 1610 306 3140 322] [esp_pt 1610 306] [esp_cs {[ BUCK-BOOST DC-DC  TPS61201 (boost + down-conversion)  VIN 1.0~5.0V -> 3V3 ]}] $fC $::DboValue_NOROTATION
$PG NewGraphicBoxInst $ST [esp_rc 3250 300 4400 1150] [esp_pt 3250 300] $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 3260 306 4390 322] [esp_pt 3260 306] [esp_cs {[ 3V3 OUTPUT: CERAMIC + 470uF BULK + POWER LED ]}] $fC $::DboValue_NOROTATION
$PG NewGraphicBoxInst $ST [esp_rc 1600 1300 2400 2050] [esp_pt 1600 1300] $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 1610 1306 2390 1322] [esp_pt 1610 1306] [esp_cs {[ TEST POINTS ]}] $fC $::DboValue_NOROTATION
$PG NewGraphicBoxInst $ST [esp_rc 2500 1300 4400 2050] [esp_pt 2500 1300] $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2510 1306 4390 1322] [esp_pt 2510 1306] [esp_cs {[ DESIGN NOTES ]}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2550 1360 5150 1376] [esp_pt 2550 1360] [esp_cs {1. VIN 1.0~5.0V. TPS61201 starts up at 0.5V and regulates 3.3V in boost (VIN<VOUT) and down-conversion (VIN>VOUT).}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2550 1378 5150 1394] [esp_pt 2550 1378] [esp_cs {2. Output current (TI SLVS577E Fig.1): ~300mA @VIN=1.0V, ~500mA @1.5V, >800mA @2.4V.}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2550 1396 5150 1412] [esp_pt 2550 1396] [esp_cs {   ESP32 Wi-Fi TX peak 370mA (802.11b 19.5dBm) -> C15 470uF bulk rides through bursts at low VIN;}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2550 1414 5150 1430] [esp_pt 2550 1414] [esp_cs {   below ~1.5V also consider limiting Wi-Fi TX power in firmware.}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2550 1432 5150 1448] [esp_pt 2550 1432] [esp_cs {3. Down-conversion keeps switching with a high rectifier drop: loss ~ (VIN-3.3V) x IOUT (approx. 0.43W @5V/250mA).}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2550 1450 5150 1466] [esp_pt 2550 1450] [esp_cs {4. PS: R2 fitted = power-save mode. Fit R3 / remove R2 for forced PWM - boost mode only; in down-conversion PS is always power-save (SLVS577E 10.4.2).}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2550 1468 5150 1484] [esp_pt 2550 1468] [esp_cs {5. EN tied to VIN through R1 0R (remove R1 to drive EN externally). UVLO tied to VAUX (unused).}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2550 1486 5150 1502] [esp_pt 2550 1486] [esp_cs {6. No reverse-polarity protection: a series diode drop is not acceptable at 1.0V input.}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2550 1504 5150 1520] [esp_pt 2550 1504] [esp_cs {7. Package rule: passives 0603 / 0805 (10uF) / 1206 (22uF); exceptions by function: C15 polymer bulk (7343),}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2550 1522 5150 1538] [esp_pt 2550 1522] [esp_cs {   L1 XAL4020-222 power inductor (XAL40xx 4x4 mm land; XAL4030 has no 2.2uH), RF matching 0402 (page MCU).}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2550 1540 5150 1556] [esp_pt 2550 1540] [esp_cs {8. Power path: VBUS -> D3 -> VIN. VBAT -> Q3 (high-side NMOS, gate = 3V3 via R13) || D4 -> VIN.}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2550 1558 5150 1574] [esp_pt 2550 1558] [esp_cs {   USB present: Q4 pulls Q3 gate low, no back-feed into VBAT; D4 still conducts if VBAT > VIN + VF. Battery start-up flows through D4}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2550 1576 5150 1592] [esp_pt 2550 1576] [esp_cs {   until 3V3 is up. VBAT <= ~1.8V: Q3 fully on (Vgs = 3.3V - VBAT); VBAT >= ~2.5V: D4 carries it (VF ~0.45V).}] $fC $::DboValue_NOROTATION
set tb [$PG NewTitleBlock $ST $TBS [esp_cs TitleBlock0]]
$tb SetLocation [esp_pt 4281 3181]
$tb SetEffectivePropStringValue [esp_cs Title] [esp_cs {ESP32-PICO-D4 + BUCK-BOOST 1.0~5.0V TO 3V3 - POWER}]
$tb SetEffectivePropStringValue [esp_cs Doc] [esp_cs {ESP32_PICO_DCDC}]
$tb SetEffectivePropStringValue [esp_cs RevCode] [esp_cs {A}]
$PG MarkModified
incr n 67
set PG $::esp(pg,MCU)
$PG NewGlobal $ST [esp_cs {3V3}] $VCC [esp_pt 420 500]
$PG NewGlobal $ST [esp_cs {VDD33A}] $VCC [esp_pt 420 630]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 600 1040]
$PG NewGlobal $ST [esp_cs {VDD33A}] $VCC [esp_pt 420 1540]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 600 1900]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 780 1890]
$PG NewGlobal $ST [esp_cs {VDD33A}] $VCC [esp_pt 1000 1540]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 1160 1890]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 1000 2220]
$PG NewOffPageConnector $ST [esp_cs {IO1}] $OPL [esp_pt 1200 2210]
$PG NewGraphicCommentTextInst $ST [esp_rc 1238 2212 1384 2228] [esp_pt 1238 2212] [esp_cs {IO1: U0TXD (UART0 TX, 499R series)}] $fC $::DboValue_NOROTATION
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 500 2900]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 900 2900]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 1590 2930]
$PG NewGraphicCommentTextInst $ST [esp_rc 2275 2832 2361 2848] [esp_pt 2275 2832] [esp_cs {NC (mechanical pad)}] $fC $::DboValue_NOROTATION
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 2810 2840]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 2810 2860]
$PG NewOffPageConnector $ST [esp_cs {IO0}] $OPL [esp_pt 2460 390]
$PG NewGraphicCommentTextInst $ST [esp_rc 2498 392 2752 408] [esp_pt 2498 392] [esp_cs {IO0: BOOT strap (low=download) / ADC2_CH1 / TOUCH1 / CLK_OUT1}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO2}] $OPL [esp_pt 2460 430]
$PG NewGraphicCommentTextInst $ST [esp_rc 2498 432 2728 448] [esp_pt 2498 432] [esp_cs {IO2: strap (low/float for download) / ADC2_CH2 / TOUCH2}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO3}] $OPL [esp_pt 2460 450]
$PG NewGraphicCommentTextInst $ST [esp_rc 2498 452 2592 468] [esp_pt 2498 452] [esp_cs {IO3: U0RXD (UART0 RX)}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO4}] $OPL [esp_pt 2460 470]
$PG NewGraphicCommentTextInst $ST [esp_rc 2498 472 2596 488] [esp_pt 2498 472] [esp_cs {IO4: ADC2_CH0 / TOUCH0}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO5}] $OPL [esp_pt 2460 490]
$PG NewGraphicCommentTextInst $ST [esp_rc 2498 492 2644 508] [esp_pt 2498 492] [esp_cs {IO5: strap (SDIO timing) / VSPICS0}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO12}] $OPL [esp_pt 2460 510]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 512 2804 528] [esp_pt 2502 512] [esp_cs {IO12: MTDI (JTAG TDI) strap, keep LOW (VDD_SDIO=3.3V) / ADC2_CH5 / TOUCH5}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO13}] $OPL [esp_pt 2460 530]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 532 2676 548] [esp_pt 2502 532] [esp_cs {IO13: MTCK (JTAG TCK) / ADC2_CH4 / TOUCH4}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO14}] $OPL [esp_pt 2460 550]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 552 2716 568] [esp_pt 2502 552] [esp_cs {IO14: MTMS (JTAG TMS) / HSPICLK / ADC2_CH6 / TOUCH6}] $fC $::DboValue_NOROTATION
esp_offl $PG $ST $OPL {EN} 1960 580 -12
$PG NewGraphicCommentTextInst $ST [esp_rc 1740 572 1926 588] [esp_pt 1740 572] [esp_cs {EN: CHIP_PU reset, active low (10K / 1uF RC)}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO15}] $OPL [esp_pt 2460 570]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 572 2700 588] [esp_pt 2502 572] [esp_cs {IO15: MTDO strap (JTAG TDO) / ADC2_CH3 / TOUCH3}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO18}] $OPL [esp_pt 2460 590]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 592 2564 608] [esp_pt 2502 592] [esp_cs {IO18: VSPICLK}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO19}] $OPL [esp_pt 2460 610]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 612 2588 628] [esp_pt 2502 612] [esp_cs {IO19: VSPIQ / U0CTS}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO21}] $OPL [esp_pt 2460 630]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 632 2688 648] [esp_pt 2502 632] [esp_cs {IO21: VSPIHD (I2C SDA by ESP-IDF convention)}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 1967 652 1985 668] [esp_pt 1967 652] [esp_cs {NC}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO22}] $OPL [esp_pt 2460 650]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 652 2720 668] [esp_pt 2502 652] [esp_cs {IO22: VSPIWP / U0RTS (I2C SCL by ESP-IDF convention)}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 1967 672 1985 688] [esp_pt 1967 672] [esp_cs {NC}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO23}] $OPL [esp_pt 2460 670]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 672 2556 688] [esp_pt 2502 672] [esp_cs {IO23: VSPID}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 1967 692 1985 708] [esp_pt 1967 692] [esp_cs {NC}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO25}] $OPL [esp_pt 2460 690]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 692 2596 708] [esp_pt 2502 692] [esp_cs {IO25: DAC1 / ADC2_CH8}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 1967 712 1985 728] [esp_pt 1967 712] [esp_cs {NC}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO26}] $OPL [esp_pt 2460 710]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 712 2596 728] [esp_pt 2502 712] [esp_cs {IO26: DAC2 / ADC2_CH9}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO27}] $OPL [esp_pt 2460 730]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 732 2604 748] [esp_pt 2502 732] [esp_cs {IO27: ADC2_CH7 / TOUCH7}] $fC $::DboValue_NOROTATION
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 1950 760]
$PG NewOffPageConnector $ST [esp_cs {IO32}] $OPL [esp_pt 2460 750]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 752 2640 768] [esp_pt 2502 752] [esp_cs {IO32: ADC1_CH4 / TOUCH9 / 32K_XP}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO33}] $OPL [esp_pt 2460 770]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 772 2640 788] [esp_pt 2502 772] [esp_cs {IO33: ADC1_CH5 / TOUCH8 / 32K_XN}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO34}] $OPL [esp_pt 2460 790]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 792 2620 808] [esp_pt 2502 792] [esp_cs {IO34: ADC1_CH6 (input only)}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO35}] $OPL [esp_pt 2460 810]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 812 2620 828] [esp_pt 2502 812] [esp_cs {IO35: ADC1_CH7 (input only)}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO36}] $OPL [esp_pt 2460 830]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 832 2668 848] [esp_pt 2502 832] [esp_cs {IO36: SENSOR_VP / ADC1_CH0 (input only)}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO37}] $OPL [esp_pt 2460 850]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 852 2676 868] [esp_pt 2502 852] [esp_cs {IO37: SENSOR_CAPP / ADC1_CH1 (input only)}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO38}] $OPL [esp_pt 2460 870]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 872 2676 888] [esp_pt 2502 872] [esp_cs {IO38: SENSOR_CAPN / ADC1_CH2 (input only)}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO39}] $OPL [esp_pt 2460 890]
$PG NewGraphicCommentTextInst $ST [esp_rc 2502 892 2668 908] [esp_pt 2502 892] [esp_cs {IO39: SENSOR_VN / ADC1_CH3 (input only)}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2435 932 2573 948] [esp_pt 2435 932] [esp_cs {NC: in-package flash, do not use}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2435 952 2573 968] [esp_pt 2435 952] [esp_cs {NC: in-package flash, do not use}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2435 972 2589 988] [esp_pt 2435 972] [esp_cs {NC: reserved (flash/PSRAM pin group)}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2435 992 2589 1008] [esp_pt 2435 992] [esp_cs {NC: reserved (flash/PSRAM pin group)}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2435 1012 2573 1028] [esp_pt 2435 1012] [esp_cs {NC: in-package flash, do not use}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2435 1032 2573 1048] [esp_pt 2435 1032] [esp_cs {NC: in-package flash, do not use}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2435 1052 2573 1068] [esp_pt 2435 1052] [esp_cs {NC: in-package flash, do not use}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2435 1072 2573 1088] [esp_pt 2435 1072] [esp_cs {NC: in-package flash, do not use}] $fC $::DboValue_NOROTATION
$PG NewGlobal $ST [esp_cs {VDD33A}] $VCC [esp_pt 1930 350]
$PG NewGlobal $ST [esp_cs {VBUS}] $VCC [esp_pt 3410 300]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 3730 570]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 3500 940]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 3640 940]
esp_pwr $PG $ST $VCC {VBUS} 4040 840 22 2
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 4030 860]
esp_pwr $PG $ST $VCC {3V3} 3520 1170 -16 2
esp_pwr $PG $ST $VCC {3V3} 3520 1190 -16 2
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 3510 1210]
$PG NewGlobal $ST [esp_cs {VDD33A}] $VCC [esp_pt 740 470]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 770 620]
$PG NewGlobal $ST [esp_cs {VBUS}] $VCC [esp_pt 4280 430]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 4310 520]
$PG NewGlobal $ST [esp_cs {3V3}] $VCC [esp_pt 3500 1510]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 3530 1600]
$PG NewGraphicBoxInst $ST [esp_rc 250 250 1450 1300] [esp_pt 250 250] $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 260 256 1440 272] [esp_pt 260 256] [esp_cs {[ ESP32 POWER: 3V3 -> VDD33A (R5 0R) + DECOUPLING ]}] $fC $::DboValue_NOROTATION
$PG NewGraphicBoxInst $ST [esp_rc 250 1400 1450 2450] [esp_pt 250 1400] $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 260 1406 1440 1422] [esp_pt 260 1406] [esp_cs {[ RESET (EN) / BOOT (IO0) / STRAPPING / UART0 TX SERIES R ]}] $fC $::DboValue_NOROTATION
$PG NewGraphicBoxInst $ST [esp_rc 1600 250 3300 1900] [esp_pt 1600 250] $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 1610 256 3290 272] [esp_pt 1610 256] [esp_cs {[ ESP32-PICO-D4 SiP  (all usable IO -> off-page connectors) ]}] $fC $::DboValue_NOROTATION
$PG NewGraphicBoxInst $ST [esp_rc 1600 1950 3300 2500] [esp_pt 1600 1950] $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 1610 1956 3290 1972] [esp_pt 1610 1956] [esp_cs {[ NOTES ]}] $fC $::DboValue_NOROTATION
$PG NewGraphicBoxInst $ST [esp_rc 3400 250 4600 2500] [esp_pt 3400 250] $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 3410 256 4590 272] [esp_pt 3410 256] [esp_cs {[ USB TYPE-C (J6): PROGRAMMING (CH340C + AUTO-PROGRAM) + VBUS POWER ]}] $fC $::DboValue_NOROTATION
$PG NewGraphicBoxInst $ST [esp_rc 250 2600 3100 3200] [esp_pt 250 2600] $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 260 2606 3090 2622] [esp_pt 260 2606] [esp_cs {[ RF: PI-MATCH (Espressif reserve) + JOHANSON MATCH + 2.4GHz CHIP ANTENNA / U.FL OPTION ]}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 1650 2010 4250 2026] [esp_pt 1650 2010] [esp_cs {1. ESP32-PICO-D4 is NRND (Espressif datasheet v1.5).}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 1650 2028 4250 2044] [esp_pt 1650 2028] [esp_cs {2. IO6~IO8, IO11, IO16, IO17 connect to the in-package flash (Table 3); IO9/IO10 kept NC as reserved (PICO-KIT groups them with flash).}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 1650 2046 4250 2062] [esp_pt 1650 2046] [esp_cs {3. Strapping: IO0 pull-up 10K (BOOT pulls low); IO12/MTDI pull-down 10K -> VDD_SDIO 3.3V for flash;}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 1650 2064 4250 2080] [esp_pt 1650 2064] [esp_cs {   IO2 must be low/floating for download mode; IO15/IO5 left at internal defaults.}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 1650 2082 4250 2098] [esp_pt 1650 2082] [esp_cs {4. RF: 0402 parts (high-frequency exception). Johanson eval-board values; re-tune on the real PCB.}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 1650 2100 4250 2116] [esp_pt 1650 2100] [esp_cs {   Keep the antenna area clear of copper/GND on all layers. U.FL path: fit R12, remove R11.}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 1650 2118 4250 2134] [esp_pt 1650 2118] [esp_cs {5. USB-C J6: CC1/CC2 5.1K pull-downs (sink), D+/D- ESD U4. CH340C U5 at 3.3V (VCC = V3 = 3V3).}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 1650 2136 4250 2152] [esp_pt 1650 2136] [esp_cs {   U5 TXD -> R18 1K -> IO3 (J4 can still drive RXD0). Auto-program Q1/Q2 MMBT3904 + R19/R20 10K,}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 1650 2154 4250 2170] [esp_pt 1650 2154] [esp_cs {   wired as Espressif DevKitC V4 / PICO-KIT: Q1 C=EN E=RTS B<-DTR, Q2 C=IO0 E=DTR B<-RTS.}] $fC $::DboValue_NOROTATION
set tb [$PG NewTitleBlock $ST $TBS [esp_cs TitleBlock0]]
$tb SetLocation [esp_pt 4281 3181]
$tb SetEffectivePropStringValue [esp_cs Title] [esp_cs {ESP32-PICO-D4 + BUCK-BOOST 1.0~5.0V TO 3V3 - MCU}]
$tb SetEffectivePropStringValue [esp_cs Doc] [esp_cs {ESP32_PICO_DCDC}]
$tb SetEffectivePropStringValue [esp_cs RevCode] [esp_cs {A}]
$PG MarkModified
incr n 124
set PG $::esp(pg,IO)
esp_pwr $PG $ST $VCC {3V3} 1060 580 -16 2
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 1270 580]
esp_offl $PG $ST $OPL {IO2} 1060 600 -17
$PG NewGraphicCommentTextInst $ST [esp_rc 791 592 1021 608] [esp_pt 791 592] [esp_cs {IO2: strap (low/float for download) / ADC2_CH2 / TOUCH2}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO4}] $OPL [esp_pt 1280 590]
$PG NewGraphicCommentTextInst $ST [esp_rc 1318 592 1416 608] [esp_pt 1318 592] [esp_cs {IO4: ADC2_CH0 / TOUCH0}] $fC $::DboValue_NOROTATION
esp_offl $PG $ST $OPL {IO5} 1060 620 -17
$PG NewGraphicCommentTextInst $ST [esp_rc 875 612 1021 628] [esp_pt 875 612] [esp_cs {IO5: strap (SDIO timing) / VSPICS0}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO12}] $OPL [esp_pt 1280 610]
$PG NewGraphicCommentTextInst $ST [esp_rc 1322 612 1624 628] [esp_pt 1322 612] [esp_cs {IO12: MTDI (JTAG TDI) strap, keep LOW (VDD_SDIO=3.3V) / ADC2_CH5 / TOUCH5}] $fC $::DboValue_NOROTATION
esp_offl $PG $ST $OPL {IO13} 1060 640 -21
$PG NewGraphicCommentTextInst $ST [esp_rc 843 632 1017 648] [esp_pt 843 632] [esp_cs {IO13: MTCK (JTAG TCK) / ADC2_CH4 / TOUCH4}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO14}] $OPL [esp_pt 1280 630]
$PG NewGraphicCommentTextInst $ST [esp_rc 1322 632 1536 648] [esp_pt 1322 632] [esp_cs {IO14: MTMS (JTAG TMS) / HSPICLK / ADC2_CH6 / TOUCH6}] $fC $::DboValue_NOROTATION
esp_offl $PG $ST $OPL {IO15} 1060 660 -21
$PG NewGraphicCommentTextInst $ST [esp_rc 819 652 1017 668] [esp_pt 819 652] [esp_cs {IO15: MTDO strap (JTAG TDO) / ADC2_CH3 / TOUCH3}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO18}] $OPL [esp_pt 1280 650]
$PG NewGraphicCommentTextInst $ST [esp_rc 1322 652 1384 668] [esp_pt 1322 652] [esp_cs {IO18: VSPICLK}] $fC $::DboValue_NOROTATION
esp_offl $PG $ST $OPL {IO19} 1060 680 -21
$PG NewGraphicCommentTextInst $ST [esp_rc 931 672 1017 688] [esp_pt 931 672] [esp_cs {IO19: VSPIQ / U0CTS}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO21}] $OPL [esp_pt 1280 670]
$PG NewGraphicCommentTextInst $ST [esp_rc 1322 672 1508 688] [esp_pt 1322 672] [esp_cs {IO21: VSPIHD (I2C SDA by ESP-IDF convention)}] $fC $::DboValue_NOROTATION
esp_offl $PG $ST $OPL {IO22} 1060 700 -21
$PG NewGraphicCommentTextInst $ST [esp_rc 799 692 1017 708] [esp_pt 799 692] [esp_cs {IO22: VSPIWP / U0RTS (I2C SCL by ESP-IDF convention)}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO23}] $OPL [esp_pt 1280 690]
$PG NewGraphicCommentTextInst $ST [esp_rc 1322 692 1376 708] [esp_pt 1322 692] [esp_cs {IO23: VSPID}] $fC $::DboValue_NOROTATION
esp_offl $PG $ST $OPL {IO0} 1060 720 -17
$PG NewGraphicCommentTextInst $ST [esp_rc 767 712 1021 728] [esp_pt 767 712] [esp_cs {IO0: BOOT strap (low=download) / ADC2_CH1 / TOUCH1 / CLK_OUT1}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {EN}] $OPL [esp_pt 1280 710]
$PG NewGraphicCommentTextInst $ST [esp_rc 1313 712 1499 728] [esp_pt 1313 712] [esp_cs {EN: CHIP_PU reset, active low (10K / 1uF RC)}] $fC $::DboValue_NOROTATION
esp_offl $PG $ST $OPL {IO1} 1060 740 -17
$PG NewGraphicCommentTextInst $ST [esp_rc 927 732 1021 748] [esp_pt 927 732] [esp_cs {IO1: U0TXD (UART0 TX)}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO3}] $OPL [esp_pt 1280 730]
$PG NewGraphicCommentTextInst $ST [esp_rc 1318 732 1412 748] [esp_pt 1318 732] [esp_cs {IO3: U0RXD (UART0 RX)}] $fC $::DboValue_NOROTATION
esp_pwr $PG $ST $VCC {VIN} 1060 760 -16 2
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 1270 760]
esp_pwr $PG $ST $VCC {3V3} 3110 580 -16 2
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 3320 580]
esp_offl $PG $ST $OPL {IO25} 3110 600 -21
$PG NewGraphicCommentTextInst $ST [esp_rc 2973 592 3067 608] [esp_pt 2973 592] [esp_cs {IO25: DAC1 / ADC2_CH8}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO26}] $OPL [esp_pt 3330 590]
$PG NewGraphicCommentTextInst $ST [esp_rc 3372 592 3466 608] [esp_pt 3372 592] [esp_cs {IO26: DAC2 / ADC2_CH9}] $fC $::DboValue_NOROTATION
esp_offl $PG $ST $OPL {IO27} 3110 620 -21
$PG NewGraphicCommentTextInst $ST [esp_rc 2965 612 3067 628] [esp_pt 2965 612] [esp_cs {IO27: ADC2_CH7 / TOUCH7}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO32}] $OPL [esp_pt 3330 610]
$PG NewGraphicCommentTextInst $ST [esp_rc 3372 612 3510 628] [esp_pt 3372 612] [esp_cs {IO32: ADC1_CH4 / TOUCH9 / 32K_XP}] $fC $::DboValue_NOROTATION
esp_offl $PG $ST $OPL {IO33} 3110 640 -21
$PG NewGraphicCommentTextInst $ST [esp_rc 2929 632 3067 648] [esp_pt 2929 632] [esp_cs {IO33: ADC1_CH5 / TOUCH8 / 32K_XN}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO34}] $OPL [esp_pt 3330 630]
$PG NewGraphicCommentTextInst $ST [esp_rc 3372 632 3490 648] [esp_pt 3372 632] [esp_cs {IO34: ADC1_CH6 (input only)}] $fC $::DboValue_NOROTATION
esp_offl $PG $ST $OPL {IO35} 3110 660 -21
$PG NewGraphicCommentTextInst $ST [esp_rc 2949 652 3067 668] [esp_pt 2949 652] [esp_cs {IO35: ADC1_CH7 (input only)}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO36}] $OPL [esp_pt 3330 650]
$PG NewGraphicCommentTextInst $ST [esp_rc 3372 652 3538 668] [esp_pt 3372 652] [esp_cs {IO36: SENSOR_VP / ADC1_CH0 (input only)}] $fC $::DboValue_NOROTATION
esp_offl $PG $ST $OPL {IO37} 3110 680 -21
$PG NewGraphicCommentTextInst $ST [esp_rc 2893 672 3067 688] [esp_pt 2893 672] [esp_cs {IO37: SENSOR_CAPP / ADC1_CH1 (input only)}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO38}] $OPL [esp_pt 3330 670]
$PG NewGraphicCommentTextInst $ST [esp_rc 3372 672 3546 688] [esp_pt 3372 672] [esp_cs {IO38: SENSOR_CAPN / ADC1_CH2 (input only)}] $fC $::DboValue_NOROTATION
esp_offl $PG $ST $OPL {IO39} 3110 700 -21
$PG NewGraphicCommentTextInst $ST [esp_rc 2901 692 3067 708] [esp_pt 2901 692] [esp_cs {IO39: SENSOR_VN / ADC1_CH3 (input only)}] $fC $::DboValue_NOROTATION
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 3320 700]
esp_pwr $PG $ST $VCC {3V3} 3110 720 -16 2
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 3320 720]
esp_pwr $PG $ST $VCC {VIN} 3110 740 -16 2
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 3320 740]
esp_pwr $PG $ST $VCC {3V3} 3110 760 -16 2
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 3320 760]
$PG NewGlobal $ST [esp_cs GND] $GNDS [esp_pt 1070 1920]
esp_pwr $PG $ST $VCC {3V3} 1120 1940 22 2
$PG NewOffPageConnector $ST [esp_cs {IO1}] $OPL [esp_pt 1080 1950]
$PG NewGraphicCommentTextInst $ST [esp_rc 1118 1952 1212 1968] [esp_pt 1118 1952] [esp_cs {IO1: U0TXD (UART0 TX)}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO3}] $OPL [esp_pt 1080 1970]
$PG NewGraphicCommentTextInst $ST [esp_rc 1118 1972 1212 1988] [esp_pt 1118 1972] [esp_cs {IO3: U0RXD (UART0 RX)}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {EN}] $OPL [esp_pt 1080 1990]
$PG NewGraphicCommentTextInst $ST [esp_rc 1113 1992 1299 2008] [esp_pt 1113 1992] [esp_cs {EN: CHIP_PU reset, active low (10K / 1uF RC)}] $fC $::DboValue_NOROTATION
$PG NewOffPageConnector $ST [esp_cs {IO0}] $OPL [esp_pt 1080 2010]
$PG NewGraphicCommentTextInst $ST [esp_rc 1118 2012 1372 2028] [esp_pt 1118 2012] [esp_cs {IO0: BOOT strap (low=download) / ADC2_CH1 / TOUCH1 / CLK_OUT1}] $fC $::DboValue_NOROTATION
$PG NewGraphicBoxInst $ST [esp_rc 300 300 2250 1650] [esp_pt 300 300] $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 310 306 2240 322] [esp_pt 310 306] [esp_cs {[ GPIO HEADER J2 (2x10, 2.54mm) ]}] $fC $::DboValue_NOROTATION
$PG NewGraphicBoxInst $ST [esp_rc 2350 300 4300 1650] [esp_pt 2350 300] $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2360 306 4290 322] [esp_pt 2360 306] [esp_cs {[ GPIO HEADER J3 (2x10, 2.54mm) ]}] $fC $::DboValue_NOROTATION
$PG NewGraphicBoxInst $ST [esp_rc 300 1750 2250 2500] [esp_pt 300 1750] $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 310 1756 2240 1772] [esp_pt 310 1756] [esp_cs {[ UART0 / PROGRAMMING HEADER J4 ]}] $fC $::DboValue_NOROTATION
$PG NewGraphicBoxInst $ST [esp_rc 2350 1750 4300 2500] [esp_pt 2350 1750] $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2360 1756 4290 1772] [esp_pt 2360 1756] [esp_cs {[ NOTES ]}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2400 1810 5000 1826] [esp_pt 2400 1810] [esp_cs {1. Every header signal connects to the ESP32 through an off-page connector of the same name (page MCU); IO1 (TXD0) passes R9 499R first.}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2400 1828 5000 1844] [esp_pt 2400 1828] [esp_cs {2. IO34~IO39 are input only (no pull-up/pull-down).}] $fC $::DboValue_NOROTATION
$PG NewGraphicCommentTextInst $ST [esp_rc 2400 1846 5000 1862] [esp_pt 2400 1846] [esp_cs {3. J4 pin order: GND, 3V3, TXD0(IO1), RXD0(IO3), EN, IO0 (auto-program needs external DTR/RTS circuit).}] $fC $::DboValue_NOROTATION
set tb [$PG NewTitleBlock $ST $TBS [esp_cs TitleBlock0]]
$tb SetLocation [esp_pt 4281 3181]
$tb SetEffectivePropStringValue [esp_cs Title] [esp_cs {ESP32-PICO-D4 + BUCK-BOOST 1.0~5.0V TO 3V3 - IO}]
$tb SetEffectivePropStringValue [esp_cs Doc] [esp_cs {ESP32_PICO_DCDC}]
$tb SetEffectivePropStringValue [esp_cs RevCode] [esp_cs {A}]
$PG MarkModified
incr n 93
set nc 0; set ncbad {}
proc ::esp_nc {ref pname} {
  set ST $::esp(ST); set it [$::esp(inst,$ref) NewPinsIter $ST]; set hit 0
  while {1} { set pin [$it NextPin $ST]; if {$pin eq {NULL}} break
    set nm [DboTclHelper_sMakeCString]; $pin GetPinName $nm
    if {[DboTclHelper_sGetConstCharPtr $nm] eq $pname} { $pin SetIsNoConnect 1; set hit 1 } }
  delete_DboPartInstPinsIter $it; return $hit }
if {[esp_nc ANT1 {NC}]} {incr nc} else {lappend ncbad {ANT1.NC}}
if {[esp_nc U3 {XTAL_N_NC}]} {incr nc} else {lappend ncbad {U3.XTAL_N_NC}}
if {[esp_nc U3 {XTAL_P_NC}]} {incr nc} else {lappend ncbad {U3.XTAL_P_NC}}
if {[esp_nc U3 {CAP2_NC}]} {incr nc} else {lappend ncbad {U3.CAP2_NC}}
if {[esp_nc U3 {CAP1_NC}]} {incr nc} else {lappend ncbad {U3.CAP1_NC}}
if {[esp_nc U3 {IO16/FLASH_CS}]} {incr nc} else {lappend ncbad {U3.IO16/FLASH_CS}}
if {[esp_nc U3 {IO17/FLASH_SIO1}]} {incr nc} else {lappend ncbad {U3.IO17/FLASH_SIO1}}
if {[esp_nc U3 {SD2/IO9}]} {incr nc} else {lappend ncbad {U3.SD2/IO9}}
if {[esp_nc U3 {SD3/IO10}]} {incr nc} else {lappend ncbad {U3.SD3/IO10}}
if {[esp_nc U3 {CMD/IO11}]} {incr nc} else {lappend ncbad {U3.CMD/IO11}}
if {[esp_nc U3 {CLK/IO6}]} {incr nc} else {lappend ncbad {U3.CLK/IO6}}
if {[esp_nc U3 {SD0/IO7}]} {incr nc} else {lappend ncbad {U3.SD0/IO7}}
if {[esp_nc U3 {SD1/IO8}]} {incr nc} else {lappend ncbad {U3.SD1/IO8}}
if {[esp_nc J6 {TX1P}]} {incr nc} else {lappend ncbad {J6.TX1P}}
if {[esp_nc J6 {TX1N}]} {incr nc} else {lappend ncbad {J6.TX1N}}
if {[esp_nc J6 {SBU1}]} {incr nc} else {lappend ncbad {J6.SBU1}}
if {[esp_nc J6 {TX2P}]} {incr nc} else {lappend ncbad {J6.TX2P}}
if {[esp_nc J6 {SBU2}]} {incr nc} else {lappend ncbad {J6.SBU2}}
if {[esp_nc J6 {TX2N}]} {incr nc} else {lappend ncbad {J6.TX2N}}
if {[esp_nc J6 {RX1P}]} {incr nc} else {lappend ncbad {J6.RX1P}}
if {[esp_nc J6 {H1}]} {incr nc} else {lappend ncbad {J6.H1}}
if {[esp_nc J6 {RX1N}]} {incr nc} else {lappend ncbad {J6.RX1N}}
if {[esp_nc J6 {H2}]} {incr nc} else {lappend ncbad {J6.H2}}
if {[esp_nc J6 {RX2P}]} {incr nc} else {lappend ncbad {J6.RX2P}}
if {[esp_nc J6 {RX2N}]} {incr nc} else {lappend ncbad {J6.RX2N}}
if {[esp_nc U5 {CTS#}]} {incr nc} else {lappend ncbad {U5.CTS#}}
if {[esp_nc U5 {DSR#}]} {incr nc} else {lappend ncbad {U5.DSR#}}
if {[esp_nc U5 {RI#}]} {incr nc} else {lappend ncbad {U5.RI#}}
if {[esp_nc U5 {DCD#}]} {incr nc} else {lappend ncbad {U5.DCD#}}
if {[esp_nc U5 {OUT#}]} {incr nc} else {lappend ncbad {U5.OUT#}}
if {[esp_nc U5 {NC}]} {incr nc} else {lappend ncbad {U5.NC}}
if {[esp_nc U5 {R232}]} {incr nc} else {lappend ncbad {U5.R232}}
$S MarkAllLibForSave $D
set ok [[$S SaveDesign $D] OK]
$S RemoveDesign $D
foreach k {custom Discrete.olb Connector.olb capsym} { catch { $S RemoveLib $::esp(lib,$k) } }
delete_DboSession $S; $ST -delete; DboTclHelper_sReleaseAllCreatedPtrs
unset ::esp
return "objects=$n nc=$nc ncbad=$ncbad save=$ok"