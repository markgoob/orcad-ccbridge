if {[catch {Open {<DESIGN_DIR>/ESP32_PICO_DCDC.opj}} e]} { error "D_gui FAILED: OPEN ERR [string range $e 0 200]" }
set r {}; set fail 0
proc ::esp_pagewires {pg} {
  set ST [DboState]; set D [GetActivePMDesign]; set SCH [$D GetRootSchematic $ST]; set n -1
  set pit [$SCH NewPagesIter $ST]
  while {1} { set PG [$pit NextPage $ST]; if {$PG eq {NULL}} break
    set pn [DboTclHelper_sMakeCString]; $PG GetName $pn
    if {[DboTclHelper_sGetConstCharPtr $pn] eq $pg} { set n 0; set it [$PG NewWiresIter $ST]; while {[$it NextWire $ST] ne {NULL}} {incr n}; delete_DboPageWiresIter $it } }
  delete_DboSchematicPagesIter $pit; $ST -delete; return $n }
proc ::esp_activedsn {} { set dn [DboTclHelper_sMakeCString]; [GetActivePMDesign] GetName $dn; return [DboTclHelper_sGetConstCharPtr $dn] }
if {[catch {OPage SCHEMATIC1 POWER} e]} { error "D_gui FAILED: OPAGE POWER ERR [string range $e 0 120]" }
if {[string toupper [esp_activedsn]] ne {<DESIGN_DIR_UBS>\ESP32_PICO_DCDC.DSN}} { error "D_gui FAILED: WRONG ACTIVE DESIGN [esp_activedsn] before POWER" }
set w0 [esp_pagewires POWER]
set ok 0; set bad {}
if {[catch {PlaceWire 4.80 6.60 5.20 6.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 4.80 6.70 6.70 6.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 8.60 6.50 9.00 6.50} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 8.10 6.50 7.70 6.50} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 4.70 14.70 4.30 14.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 5.20 14.70 5.60 14.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 7.60 14.60 7.20 14.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 8.80 14.60 9.20 14.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 8.80 14.80 9.20 14.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 10.90 14.70 10.50 14.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.40 14.70 11.80 14.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 5.30 17.50 5.30 17.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 5.30 18.00 5.30 18.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 7.60 18.00 7.20 18.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 8.80 18.00 9.20 18.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 8.80 18.20 9.20 18.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.10 17.50 11.10 17.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.10 18.00 11.10 18.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 12.70 17.50 12.70 17.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 12.70 18.00 12.70 18.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 18.60 5.10 18.60 4.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 18.60 5.70 18.60 6.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 21.60 6.40 21.20 6.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 6.40 24.60 6.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 21.60 6.60 21.20 6.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 6.60 24.60 6.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 21.60 6.80 21.20 6.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 6.80 24.60 6.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 21.60 7.00 21.11 7.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 21.60 7.20 21.20 7.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 21.60 7.60 21.20 7.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 7.60 24.60 7.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 7.80 24.60 7.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 18.70 8.90 18.70 8.50} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 18.70 9.40 18.70 9.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 26.70 8.90 26.70 8.50} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 26.70 9.20 26.70 9.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 28.50 8.90 28.50 8.50} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 28.50 9.40 28.50 9.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 29.90 8.90 29.90 8.50} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 29.90 9.40 29.90 9.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 36.10 6.30 36.10 5.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 36.10 6.70 36.10 7.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 40.70 6.30 40.70 5.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 40.70 6.80 40.70 7.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 40.30 9.10 39.90 9.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 40.90 9.10 41.30 9.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 17.60 15.80 17.20 15.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 19.60 15.80 19.20 15.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 21.60 15.80 21.20 15.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 17.60 17.80 17.20 17.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 19.60 17.80 19.20 17.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.10 5.40 11.10 6.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.40 5.70 11.40 7.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 34.10 5.40 34.10 6.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 34.40 5.70 34.40 7.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
set aok 0
if {[catch {PlaceNetAlias 7.24 14.60 {PP_GATE}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 5.30 18.20 {PP_GATE}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 7.24 18.00 {PP_BASE}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 9.00 18.00 {PP_GATE}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 11.10 18.20 {PP_BASE}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 12.70 17.30 {PP_BASE}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 18.60 5.90 {DCDC_SW}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 21.24 6.60 {DCDC_SW}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 21.24 6.80 {DCDC_EN}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 24.40 6.80 {DCDC_VAUX}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 21.15 7.00 {DCDC_VAUX}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 21.24 7.20 {DCDC_PS}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 18.70 9.60 {DCDC_EN}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 26.70 8.70 {DCDC_VAUX}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 28.50 8.70 {DCDC_PS}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 29.90 8.70 {DCDC_VAUX}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 29.90 9.60 {DCDC_PS}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 40.70 7.00 {LED_PWR}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 39.94 9.10 {LED_PWR}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {Menu "File::Save"} e]} { lappend bad "SAVE [string range $e 0 60]" }
set onpage [expr {[esp_pagewires POWER] - $w0}]
lappend r "POWER placed=$ok aliases=$aok bad=[llength $bad] onpage=$onpage/56 [lrange $bad 0 2]"
if {[llength $bad] > 0 || $ok != 56 || $aok != 19 || $onpage < 56} { set fail 1 }
if {[catch {OPage SCHEMATIC1 MCU} e]} { error "D_gui FAILED: OPAGE MCU ERR [string range $e 0 120]" }
if {[string toupper [esp_activedsn]] ne {<DESIGN_DIR_UBS>\ESP32_PICO_DCDC.DSN}} { error "D_gui FAILED: WRONG ACTIVE DESIGN [esp_activedsn] before MCU" }
set w0 [esp_pagewires MCU]
set ok 0; set bad {}
if {[catch {PlaceWire 4.30 5.50 4.30 5.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 4.30 6.00 4.30 6.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 6.10 9.70 6.10 9.30} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 6.10 10.00 6.10 10.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 4.30 15.90 4.30 15.50} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 4.30 16.40 4.30 16.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 6.10 18.30 6.10 17.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 6.10 18.60 6.10 19.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 7.60 18.50 7.60 18.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 7.90 18.50 7.90 18.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 10.10 15.90 10.10 15.50} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 10.10 16.40 10.10 16.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.40 18.50 11.40 18.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.70 18.50 11.70 18.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 10.10 21.30 10.10 20.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 10.10 21.80 10.10 22.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.70 21.30 11.70 20.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.70 21.80 11.70 22.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.70 22.20 12.00 22.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 5.10 28.30 5.10 27.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 5.10 28.60 5.10 29.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 7.10 28.30 7.10 27.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 7.10 28.80 7.10 29.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 9.10 28.30 9.10 27.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 9.10 28.60 9.10 29.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.10 28.30 11.10 27.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.10 28.80 11.10 29.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.10 30.30 11.10 29.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.10 30.80 11.10 31.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 14.10 28.30 14.10 27.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 14.10 28.60 14.10 29.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 16.00 28.30 16.00 27.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 16.00 28.90 16.00 29.30} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 18.00 28.30 18.00 27.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 18.00 28.90 18.00 29.30} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 21.00 28.40 20.56 28.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 26.00 28.40 25.60 28.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 27.80 28.40 28.20 28.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 27.80 28.60 28.20 28.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 4.00 24.60 4.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 4.20 24.60 4.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 4.40 24.60 4.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 4.60 24.60 4.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 4.80 24.60 4.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 5.00 24.60 5.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 5.20 24.60 5.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 20.00 5.40 19.56 5.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 5.40 24.60 5.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 5.60 24.60 5.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 20.00 5.80 19.60 5.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 5.80 24.60 5.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 6.00 24.60 6.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 20.00 6.20 19.60 6.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 6.20 24.60 6.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 6.40 24.60 6.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 6.60 24.60 6.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 6.80 24.60 6.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 7.00 24.60 7.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 7.20 24.60 7.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 7.40 24.60 7.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 20.00 7.60 19.60 7.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 7.60 24.60 7.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 7.80 24.60 7.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 8.00 24.60 8.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 8.20 24.60 8.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 8.40 24.60 8.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 8.60 24.60 8.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 8.80 24.60 8.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 24.20 9.00 24.60 9.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 20.00 4.00 19.40 4.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 20.00 4.20 19.40 4.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 20.00 4.40 19.40 4.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 20.00 4.60 19.40 4.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 20.00 4.80 19.40 4.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 20.00 5.00 19.40 5.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 20.00 5.20 19.40 5.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 19.40 4.00 19.40 4.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 19.40 4.20 19.40 4.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 19.40 4.40 19.40 4.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 19.40 4.60 19.40 4.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 19.40 4.80 19.40 5.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 19.40 5.00 19.40 5.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 19.40 4.00 19.40 3.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 34.80 4.50 34.40 4.50} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 34.80 4.70 34.40 4.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 34.80 5.10 34.40 5.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 34.80 5.30 34.40 5.30} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 34.80 5.50 34.40 5.50} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 34.80 5.70 34.40 5.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 34.80 3.50 34.20 3.50} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 34.80 3.70 34.20 3.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 34.80 3.90 34.20 3.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 34.80 4.10 34.20 4.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 34.20 3.50 34.20 3.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 34.20 3.70 34.20 3.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 34.20 3.90 34.20 4.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 34.20 3.50 34.20 3.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 36.80 3.50 37.40 3.50} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 36.80 3.70 37.40 3.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 36.80 3.90 37.40 3.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 36.80 4.10 37.40 4.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 36.80 4.30 37.40 4.30} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 36.80 4.50 37.40 4.50} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 36.80 4.70 37.40 4.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 36.80 4.90 37.40 4.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 36.80 5.10 37.40 5.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 36.80 5.30 37.40 5.30} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.40 3.50 37.40 3.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.40 3.70 37.40 3.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.40 3.90 37.40 4.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.40 4.10 37.40 4.30} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.40 4.30 37.40 4.50} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.40 4.50 37.40 4.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.40 4.70 37.40 4.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.40 4.90 37.40 5.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.40 5.10 37.40 5.30} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.40 5.30 37.40 5.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 35.10 8.50 35.10 8.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 35.10 9.00 35.10 9.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 36.50 8.50 36.50 8.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 36.50 9.00 36.50 9.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 38.40 8.40 38.00 8.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 40.00 8.40 40.40 8.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 38.40 8.60 38.00 8.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 40.00 8.60 40.40 8.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 38.40 8.80 38.00 8.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 38.40 9.00 38.00 9.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 35.60 11.70 35.20 11.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.40 11.70 37.80 11.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 35.60 11.90 35.20 11.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.40 11.90 37.80 11.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 35.60 12.10 35.20 12.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.40 12.30 37.80 12.30} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 35.60 12.50 35.20 12.50} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.40 12.50 37.80 12.50} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 35.60 12.70 35.20 12.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 40.10 11.50 40.10 11.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 40.10 12.00 40.10 12.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.70 16.50 37.70 16.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.70 17.00 37.70 17.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 39.60 17.00 39.20 17.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 40.80 17.00 41.20 17.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 40.80 17.20 41.20 17.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.70 19.50 37.70 19.10} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 37.70 20.00 37.70 20.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 39.60 20.00 39.20 20.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 40.80 20.00 41.20 20.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 40.80 20.20 41.20 20.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 7.50 4.80 7.50 5.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 7.80 5.10 7.80 6.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 42.90 4.40 42.90 4.90} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 43.20 4.70 43.20 5.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 35.10 15.20 35.10 15.70} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 35.40 15.50 35.40 16.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
set aok 0
if {[catch {PlaceNetAlias 6.10 9.50 {VDD_SDIO}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 4.30 16.60 {EN}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 6.10 18.10 {EN}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 7.60 18.70 {EN}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 10.10 16.60 {IO0}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 11.40 18.70 {IO0}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 10.10 21.10 {IO12}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 11.70 21.10 {U0TXD_SOC}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 5.10 28.10 {RF_LNA}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 7.10 28.10 {RF_LNA}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 7.10 29.00 {RF_50}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 9.10 28.10 {RF_50}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 11.10 28.10 {RF_50}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 11.10 29.00 {RF_ANT}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 11.10 30.10 {RF_50}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 11.10 31.00 {RF_UFL}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 14.10 28.10 {RF_ANT}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 14.10 28.80 {RF_M1}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 16.00 28.10 {RF_M1}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 18.00 28.10 {RF_M1}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 18.00 29.10 {ANT_FEED}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 20.60 28.40 {ANT_FEED}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 25.64 28.40 {RF_UFL}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 24.40 4.20 {U0TXD_SOC}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 19.60 5.40 {VDD_SDIO}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 19.64 6.20 {RF_LNA}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 34.44 4.50 {CC1}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 34.44 4.70 {CC2}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 34.44 5.10 {USB_DP}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 34.44 5.30 {USB_DP}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 34.44 5.50 {USB_DN}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 34.44 5.70 {USB_DN}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 35.10 8.30 {CC1}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 36.50 8.30 {CC2}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 38.04 8.40 {USB_DP}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 38.04 8.60 {USB_DP}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 38.04 8.80 {USB_DN}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 38.04 9.00 {USB_DN}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 37.60 11.70 {CH_TXD}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 37.60 11.90 {IO1}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 37.60 12.30 {CH_DTR}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 35.24 12.50 {USB_DP}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 37.60 12.50 {CH_RTS}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 35.24 12.70 {USB_DN}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 40.10 11.30 {CH_TXD}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 40.10 12.20 {IO3}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 37.70 16.30 {CH_DTR}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 37.70 17.20 {Q1_B}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 39.24 17.00 {Q1_B}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 41.00 17.00 {EN}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 41.00 17.20 {CH_RTS}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 37.70 19.30 {CH_RTS}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 37.70 20.20 {Q2_B}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 39.24 20.00 {Q2_B}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 41.00 20.00 {IO0}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {PlaceNetAlias 41.00 20.20 {CH_DTR}} e]} {lappend bad [string range $e 0 60]} else {incr aok}
if {[catch {Menu "File::Save"} e]} { lappend bad "SAVE [string range $e 0 60]" }
set onpage [expr {[esp_pagewires MCU] - $w0}]
lappend r "MCU placed=$ok aliases=$aok bad=[llength $bad] onpage=$onpage/154 [lrange $bad 0 2]"
if {[llength $bad] > 0 || $ok != 154 || $aok != 56 || $onpage < 154} { set fail 1 }
if {[catch {OPage SCHEMATIC1 IO} e]} { error "D_gui FAILED: OPAGE IO ERR [string range $e 0 120]" }
if {[string toupper [esp_activedsn]] ne {<DESIGN_DIR_UBS>\ESP32_PICO_DCDC.DSN}} { error "D_gui FAILED: WRONG ACTIVE DESIGN [esp_activedsn] before IO" }
set w0 [esp_pagewires IO]
set ok 0; set bad {}
if {[catch {PlaceWire 11.00 5.80 10.60 5.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 12.40 5.80 12.80 5.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.00 6.00 10.60 6.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 12.40 6.00 12.80 6.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.00 6.20 10.60 6.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 12.40 6.20 12.80 6.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.00 6.40 10.60 6.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 12.40 6.40 12.80 6.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.00 6.60 10.60 6.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 12.40 6.60 12.80 6.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.00 6.80 10.60 6.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 12.40 6.80 12.80 6.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.00 7.00 10.60 7.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 12.40 7.00 12.80 7.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.00 7.20 10.60 7.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 12.40 7.20 12.80 7.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.00 7.40 10.60 7.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 12.40 7.40 12.80 7.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 11.00 7.60 10.60 7.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 12.40 7.60 12.80 7.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 31.50 5.80 31.10 5.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 32.90 5.80 33.30 5.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 31.50 6.00 31.10 6.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 32.90 6.00 33.30 6.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 31.50 6.20 31.10 6.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 32.90 6.20 33.30 6.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 31.50 6.40 31.10 6.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 32.90 6.40 33.30 6.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 31.50 6.60 31.10 6.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 32.90 6.60 33.30 6.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 31.50 6.80 31.10 6.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 32.90 6.80 33.30 6.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 31.50 7.00 31.10 7.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 32.90 7.00 33.30 7.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 31.50 7.20 31.10 7.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 32.90 7.20 33.30 7.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 31.50 7.40 31.10 7.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 32.90 7.40 33.30 7.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 31.50 7.60 31.10 7.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 32.90 7.60 33.30 7.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 10.40 19.20 10.80 19.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 10.40 19.40 11.20 19.40} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 10.40 19.60 10.80 19.60} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 10.40 19.80 10.80 19.80} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 10.40 20.00 10.80 20.00} e]} {lappend bad [string range $e 0 60]} else {incr ok}
if {[catch {PlaceWire 10.40 20.20 10.80 20.20} e]} {lappend bad [string range $e 0 60]} else {incr ok}
set aok 0
if {[catch {Menu "File::Save"} e]} { lappend bad "SAVE [string range $e 0 60]" }
set onpage [expr {[esp_pagewires IO] - $w0}]
lappend r "IO placed=$ok aliases=$aok bad=[llength $bad] onpage=$onpage/46 [lrange $bad 0 2]"
if {[llength $bad] > 0 || $ok != 46 || $aok != 0 || $onpage < 46} { set fail 1 }
if {[catch {Menu "File::Save"} e]} { lappend r "SAVE ERR [string range $e 0 120]"; set fail 1 } else { lappend r saved }
if {$fail} { error "D_gui FAILED: [join $r { | }]" }
join $r { | }