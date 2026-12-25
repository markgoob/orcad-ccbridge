---
id: multisection
order: 20
kind: cookbook
title: 多段式連接器（heterogeneous 分段＋每支訊號腳 off-page connector＋GND 分段匯流線）
summary: 一顆連接器拆成數段、腳在右側、訊號腳短線接 OFFPAGELEFT-L、GND 腳接分段匯流線；從零建庫、拉線到存檔，netlist 仍是一個元件
tags: recipe, library, placement, connector
---

## Verified

實測通過 (live, 2026-11-17, Capture 17.2-2016)：當天在 Capture 17.2 共跑了四次（每次是不同的 Capture 行程）。第二到第四次是本主題當時版本的 Code 區塊**照原樣**用 `source -encoding utf-8` 載入，
事先只設定 `::pg_dir`（指向當次新建、列檔為空的資料夾），`::pg_capsym` 指向當時那個 Capture 17.2 的安裝位置（`what=ports` 的 srclib 欄就是它）。
那三次用的範例同樣是 4 段、兩排、每段腳數相同，腳數比 Code 區塊的預設範例多。第四次是這一版的步驟與防呆，單一 request 依序回
`check ok sections=4 …`、`lib saveOK=1 badPinNumbers=0 …`（4 段的腳數都對）、`dsn saveOK=1 insts=4 …`、`opj written`、`wire tclErrors=0 … saveOK=1`；
第 2 步對第一顆 connector、第一個 GND 量到的熱點偏移等於預設的 (0,10)／(10,0)，沒有 ABORT。
第四次的同一個 Capture 再對同一資料夾 `source` 一次，只回 `ABORT <pg_name>.OLB already exists …`，沒有建立任何東西。

第四次的同一個 session 讀回：`what=ports` 每一列都是 `attached wire`（4 個 GND 都是 hot_dx 10、hot_dy 0）；
`what=pins` 每一列都看過，GND 腳（4 段都有）的 net 是 `GND`，其餘是 `P_<腳號>`；`what=parts` 4 列 `J1-1`…`J1-4`、footprint 是 `::pg_fp`。
WM_CLOSE 後 1.7 秒結束、沒有對話框，關閉前後 DSN 的 md5 相同。在暫存資料夾的同名複本上跑 pstswp：
0 ERROR／0 WARNING，一個元件 `J1`、primitive 是 `<pkg>_<footprint>_<pkg>` 的形式、4 個 section `-1`…`-4`，每隻腳的網路跟 Code 的範例規則
逐腳相同，檢查器有任何差異就 exit 1。

第二、三次跑的是較早的版本，磁碟驗收結果都相同：第二次（還沒有第 0 步的檢查與 try/finally）4 個 GND 都是 `attached wire`；
第三次（這一版之前：熱點偏移寫死、庫的查詢在 `CreateDesign` 之後、`Open`／`OPage` 沒有 catch）GUI 記憶體裡第 4 段的 GND 腳讀成 `N01806`，
pstswp 從磁碟讀卻全部在 GND（見 Gotchas）。離線替身測試確認這一版算出的接線、connector 熱點、GND 熱點跟當天第一次實際畫的完全相同。

失敗路徑只在離線替身測試跑過，沒有對活的 Capture 故意製造失敗：第 0 步的 ABORT（同名檔含 `.DSNlck`、`::pg_net` 不完整、版面超出或重疊、
capsym 不存在、段落空、重複的 designator 或腳）什麼都不建；capsym 開不了在 `CreateDesign` 之前就 ABORT；腳號失敗、套了 `::pg::nn` 的呼叫回 NULL（`NewPackage`、`NewCell`、`NewPart`、`NewDevice`、`NewDevicesIter`、`GetCell`、`GetRootSchematic`、`NewPage`、`NewPlacedInst`、`NewOffPageConnector`、`NewGlobal`）、
熱點不符、`Open`／`OPage` 丟錯、焦點不是這份設計、`PlaceWire` 丟錯都回 ABORT 而且不存檔，但第 1 步以後的 ABORT 可能留檔（見 Gotchas）。`NewSymbolPinScalar`、`NewBox`、`NewDisplayProp` 的回傳沒有檢查，圖形與文字要在畫面上用眼睛看。

第一次是同一套呼叫畫另一顆比較大的四段連接器（兩排、4 段，網路名取自一份對照表），pstswp 驗收逐腳的網路跟對照表 0 差異。
那次有截圖：一頁 4 段橫排、左上標 `J1-1`…`J1-4`、腳在右側、訊號腳短線接 `<<` connector、GND 腳接右側匯流線再到 GND 符號，4 段都在頁框內。

⚠ 第二到第四次都沒有截圖；畫面長相的證據只有第一次。Code 區塊的預設範例是一顆合成的連接器（`CONN64`，兩排×32、4 段×16、每 4 支腳一支 GND），
`::pg_dir`、`::pg_capsym` 的預設是佔位與一般的安裝路徑，`.opj` 範本的 `MPSSessionName` 固定寫 `USER`；
這組預設沒有 live 跑過。
⚠ live 照原樣跑過的是整段流程：那幾次的版本 `source` 之後就一口氣做完第 0～4 步。現在的 Code `source` 之後只做第 0 步的檢查、
什麼都不建，由人看過回傳、確認資料夾與名稱，再另外送 `return [::pg::all]` 做完全部步驟。這樣分兩次送沒有重新實測。
現在的第 0 步另外要求 `box_w`、`pin_len`、`stub` 大於 0，回傳也列出會建立的完整路徑與 capsym；這兩項不在那幾次跑過的內容裡，只在 tclsh 上跑過。
capsym 必須是一般檔案（填成資料夾會 ABORT），以及第 2 步 `NewDevicesIter`、`GetCell` 回 NULL 就 ABORT，也只在 tclsh 用替身測過。

## Signatures

- $lib NewPackage nameCStr status / $lib NewCell nameCStr status / $lib NewPart nameCStr status   # part 名＝`<cell 名>.Normal`；這裡 cell＝`<pkg><designator>`（libpart 的同質零件 cell＝pkg，所以寫成 `<PKG>.Normal`）
- $cell AddPart part
- $pkg NewDevice designatorCStr position cell status   # ★ position 是純 int；designator 字串＝`capture_inspect` refdes 欄的後綴（J1-1）＝netlist 的 SECTION
- $dev NewPinNumber pinCStr [DboTclHelper_sMakeInt pos]   # ★ position 用 sMakeInt（見 libpart）
- $pkg NewDevicesIter status / $it NextDevice status / $dev GetDesignator cstrOut / delete_DboPackageDevicesIter $it
- $dev GetCell status / $cell GetPart nameCStr status   # 直查，不用 iterator
- $page NewPlacedInst status nameCStr pkgNameCStr part device location rotation   # 每段用同一個 refdes
- $inst SetReference cstr / SetPartValue cstr / SetPCBFootprint cstr
- $lib GetOffPageSymbol nameCStr status / $page NewOffPageConnector status nameCStr symbol location   # 名字就是 net 名
- $lib GetGlobalSymbol nameCStr status / $page NewGlobal status nameCStr symbol location
- $obj GetLocation status / $obj GetOffsetHotSpot status / DboTclHelper_sGetCPointX cpoint / DboTclHelper_sGetCPointY cpoint   # 第 2 步對第一顆 connector、第一個 GND 量「熱點−原點」；跟 `capture_inspect what=ports` 的 hot_dx／hot_dy 是同一組 getter
- $page SetPageWidth mils / $page SetPageHeight mils
- Open {path.opj} / OPage SCHEMATIC1 {page} / PlaceWire x1 y1 x2 y2   # user action；PlaceWire 收吋；Code 用 catch 包住，丟錯就 ABORT
- GetActivePMDesign / $design GetName cstrOut   # 兩邊都 `file normalize` 後不分大小寫比對
- $sess MarkAllLibForSave design ; $sess SaveDesign design   # 第 1、2 步用 sCreateSession 的私有 session；第 4 步（GUI 開著的設計）用 live session，先 `DboSession -this $::DboSession_s_pDboSession`

## Code

````tcl
# Heterogeneous multi-section connector drawn as a pin-out page:
# pins on the right of each section, a short stub per SIGNAL pin to OFFPAGELEFT-L,
# ground pins on a segmented rail ending in a capsym GND, one component in the netlist.
# Capture 17.2 + capbridge. DB coordinates are 1/100 inch; PlaceWire takes inches.
# Run live in 4 sections with more pins than the default example; read the Gotchas
# before scaling up. The default example below is synthetic.
#
# As written, sourcing this only runs the check (step 0) and creates nothing:
#     source -encoding utf-8 {<this file>}
# When the reply is "check ok ..." and a person has confirmed the folder and the
# names, send this as a separate request. It runs every step (check, library,
# design, .opj, wires) and creates new files:
#     return [::pg::all]
#
# Parameters: set any ::pg_* variable BEFORE `source` to override its default.
# - ::pg_dir must be an existing folder that holds no <pg_name>.OLB/.DSN/.DSNlck/.opj;
#   the run creates them and ABORTs rather than overwrite. An ABORT from step 1
#   or later can leave some of them behind: start again in a new empty folder.
# - ::pg_* stay in Capture's global namespace between requests. Before another
#   run with other parameters in the same Capture, clear them first:
#     unset -nocomplain ::pg_dir ::pg_name ::pg_pkg ::pg_fp ::pg_ref ::pg_page \
#         ::pg_gnd ::pg_capsym ::pg_sections ::pg_net ::pg_lay ::pg_wires
# - ::pg_net must map every pin of ::pg_sections; this is checked before
#   anything is created. ::pg_lay keys may be overridden one by one.
# - ::pg_capsym is install-specific: use the capsym.olb of the Capture you run
#   (capture_inspect what=ports shows it in the srclib column).
# - ::pg_lay(op_hdx op_hdy gnd_hdx gnd_hdy) are the hot-spot offsets of
#   OFFPAGELEFT-L and GND; step 2 measures the first placed one of each and
#   ABORTs before saving if they differ.
namespace eval ::pg {}
proc ::pg::defaults {} {
    foreach {k v} {
        pg_dir    <work>/multisection
        pg_name   CONN64
        pg_pkg    CONN64
        pg_fp     CONN64_FP
        pg_ref    J1
        pg_page   CONN
        pg_gnd    GND
        pg_capsym C:/Cadence/SPB_17.2/tools/capture/library/capsym.olb
    } { if {![info exists ::$k]} { set ::$k $v } }
    # Sections: designator suffix + pins top to bottom (example: 2 rows x 32, 4 x 16).
    if {![info exists ::pg_sections]} {
        set ::pg_sections {}
        foreach {des row lo hi} {-1 A 1 16  -2 A 17 32  -3 B 1 16  -4 B 17 32} {
            set pins {}
            for {set n $lo} {$n <= $hi} {incr n} { lappend pins $row$n }
            lappend ::pg_sections $des $pins
        }
    }
    # Pin -> net. Example rule only; replace with your own complete table, e.g.
    #   array unset ::pg_net ; array set ::pg_net {A1 GND A2 IO45 ...}
    # Pins whose net is ::pg_gnd go to the rail; every other pin gets a connector.
    if {![array exists ::pg_net]} {
        foreach row {A B} {
            for {set n 1} {$n <= 32} {incr n} {
                if {$n % 4 == 1} {
                    set ::pg_net($row$n) $::pg_gnd
                } else {
                    set ::pg_net($row$n) P_$row$n
                }
            }
        }
    }
    # Layout (1/100 inch; page in mils, A3 landscape): body width, pin length,
    # stub to the connector, rail offset, first section origin, section pitch,
    # and the hot spot of each symbol relative to its origin.
    foreach {k v} {box_w 80 pin_len 30 stub 30 rail_dx 280 x0 100 dx 400 y0 200
                   page_w 16535 page_h 11693 op_hdx 0 op_hdy 10 gnd_hdx 10 gnd_hdy 0} {
        if {![info exists ::pg_lay($k)]} { set ::pg_lay($k) $v }
    }
}
::pg::defaults

proc ::pg::cs {s} { return [DboTclHelper_sMakeCString $s] }
proc ::pg::pt {x y} { return [DboTclHelper_sMakeCPoint $x $y] }
# A New* call that returns NULL becomes a Tcl error, which the step turns into ABORT.
proc ::pg::nn {obj what} {
    if {$obj eq "" || $obj eq "NULL"} { error "$what returned NULL" }
    return $obj
}
# Hot spot minus origin of a placed symbol, the same reading as capture_inspect what=ports.
proc ::pg::hot {obj st} {
    set o [$obj GetLocation $st]
    set h [$obj GetOffsetHotSpot $st]
    return [list [expr {[DboTclHelper_sGetCPointX $h] - [DboTclHelper_sGetCPointX $o]}] \
                 [expr {[DboTclHelper_sGetCPointY $h] - [DboTclHelper_sGetCPointY $o]}]]
}

# 0) Pre-flight: nothing is created unless every check passes.
proc ::pg::check {} {
    upvar #0 pg_lay L pg_net NET
    if {![file isdirectory $::pg_dir]} { return "ABORT pg_dir is not an existing folder: $::pg_dir" }
    foreach ext {OLB DSN DSNlck opj} {
        if {[file exists "$::pg_dir/$::pg_name.$ext"]} {
            return "ABORT $::pg_name.$ext already exists in $::pg_dir"
        }
    }
    if {![file isfile $::pg_capsym]} { return "ABORT capsym not found: $::pg_capsym" }
    if {[llength $::pg_sections] == 0 || [llength $::pg_sections] % 2} {
        return "ABORT ::pg_sections must be designator / pin-list pairs, at least one"
    }
    set missing {}
    set nsec 0
    set maxpins 0
    foreach {des pins} $::pg_sections {
        incr nsec
        if {[info exists seenD($des)]} { return "ABORT designator '$des' is used twice" }
        set seenD($des) 1
        if {![llength $pins]} { return "ABORT section '$des' has no pins" }
        if {[llength $pins] > $maxpins} { set maxpins [llength $pins] }
        foreach p $pins {
            if {[info exists seenP($p)]} { return "ABORT pin $p is listed twice" }
            set seenP($p) 1
            if {![info exists NET($p)]} { lappend missing $p }
        }
    }
    if {[llength $missing]} { return "ABORT no ::pg_net entry for: [lrange $missing 0 19]" }
    foreach k {box_w pin_len stub rail_dx x0 dx y0} {
        if {$L($k) % 10} { return "ABORT pg_lay($k)=$L($k) is not a multiple of 10" }
    }
    # zero or negative here gives a zero-length or backwards wire / pin
    foreach k {box_w pin_len stub} {
        if {$L($k) <= 0} { return "ABORT pg_lay($k)=$L($k) must be greater than 0" }
    }
    if {$L(rail_dx) <= $L(box_w) + $L(pin_len) + $L(stub)} {
        return "ABORT rail_dx must exceed box_w+pin_len+stub, or the rail touches the connectors"
    }
    if {$L(dx) <= $L(rail_dx) + 20} { return "ABORT dx must exceed rail_dx+20, or sections overlap" }
    set xmax [expr {$L(x0) + $L(dx) * ($nsec - 1) + $L(rail_dx) + 20}]
    set ymax [expr {$L(y0) + 10 * ($maxpins + 1) + 40}]
    if {$xmax * 10 > $L(page_w) || $ymax * 10 > $L(page_h)} {
        return "ABORT layout reaches ($xmax,$ymax) but the page is ([expr {$L(page_w) / 10}],[expr {$L(page_h) / 10}])"
    }
    set base [file normalize $::pg_dir]/$::pg_name
    set out "check ok sections=$nsec maxPins=$maxpins"
    foreach ext {OLB DSN opj} { append out "\nwill create $base.$ext" }
    append out "\ncapsym [file normalize $::pg_capsym]"
    return $out
}

# 1) Library: one package, one cell/part/device per section (private session).
proc ::pg::lib {} {
    upvar #0 pg_lay L
    set refp [string trimright $::pg_ref 0123456789]
    set S  [DboTclHelper_sCreateSession]
    set ST [DboState]
    set LIB NULL
    try {
        set LIB [DboSession_CreateLib $S [cs "$::pg_dir/$::pg_name.OLB"] $ST]
        if {$LIB eq "NULL"} { return "ABORT CreateLib failed" }
        set PKG [nn [$LIB NewPackage [cs $::pg_pkg] $ST] NewPackage]
        $PKG SetReferenceTemplate [cs $refp]
        $PKG SetPCBFootprint [cs $::pg_fp]
        set fR [$LIB GetDefaultFont $::DboLib_DEFAULT_FONT_PARTREFERENCE $ST]
        set fV [$LIB GetDefaultFont $::DboLib_DEFAULT_FONT_PARTVALUE $ST]
        set bad 0
        set counts {}
        set pos 0
        foreach {des pins} $::pg_sections {
            set name "$::pg_pkg$des"
            set CELL [nn [$LIB NewCell [cs $name] $ST] "NewCell $name"]
            set PART [nn [$LIB NewPart [cs "$name.Normal"] $ST] "NewPart $name.Normal"]
            $CELL AddPart $PART
            set DEV [nn [$PKG NewDevice [cs $des] $pos $CELL $ST] "NewDevice $des"]   ;# position: plain int
            incr pos
            $PART SetPackagePtr $PKG
            $PART SetCellPtr $CELL
            $PART SetReference [cs $refp]
            $PART SetPartValue [cs $::pg_pkg]
            $PART SetPinNamesAreVisible 1
            $PART SetPinNumbersAreVisible 1
            set i 0
            foreach p $pins {
                incr i
                set y [expr {10 * $i}]
                $PART NewSymbolPinScalar $ST [cs $p] $::DboValue_PAS \
                    [pt $L(box_w) $y] [pt [expr {$L(box_w) + $L(pin_len)}] $y]
            }
            set k 0
            foreach p $pins {
                # position: DboTclHelper_sMakeInt (a plain int failed on 2026-11-17)
                if {![[$DEV NewPinNumber [cs $p] [DboTclHelper_sMakeInt $k]] OK]} { incr bad }
                incr k
            }
            set h [expr {10 * ([llength $pins] + 1)}]
            $PART NewBox $ST [pt 0 0] [pt $L(box_w) $h]
            $PART NewDisplayProp $ST [cs {Part Reference}] [pt 0 -14] \
                $::DboValue_NOROTATION $fR $::DboValue_DEFAULT_OBJECT_COLOR
            $PART NewDisplayProp $ST [cs Value] [pt 0 [expr {$h + 6}]] \
                $::DboValue_NOROTATION $fV $::DboValue_DEFAULT_OBJECT_COLOR
            set got [$DEV GetPinCount $ST]
            lappend counts $got
            if {$got != [llength $pins]} { incr bad }
            $PART MarkModified
            $CELL MarkModified
        }
        if {$bad} { return "ABORT badPinNumbers=$bad pinCounts=$counts (library not saved)" }
        $PKG MarkModified
        $S MarkAllLibForSave $LIB
        set ok [[$S SaveLib $LIB] OK]
        return "lib saveOK=$ok badPinNumbers=$bad pinCounts=$counts"
    } on error {msg} {
        return "ABORT lib: $msg (library not saved)"
    } finally {
        if {$LIB ne "NULL"} { $S RemoveLib $LIB }
        delete_DboSession $S
        $ST -delete
        DboTclHelper_sReleaseAllCreatedPtrs
    }
}

# 2) Design: place every section with the same refdes, add connectors and the
#    ground symbol (private session). Wires are only collected here (step 4).
proc ::pg::dsn {} {
    upvar #0 pg_lay L pg_net NET
    set S  [DboTclHelper_sCreateSession]
    set ST [DboState]
    set D NULL
    set LIB NULL
    set CS NULL
    try {
        # Every library lookup comes first, so a failure here leaves no design files.
        set LIB [$S GetLib [cs "$::pg_dir/$::pg_name.OLB"] $ST]
        if {$LIB eq "NULL"} { return "ABORT cannot open $::pg_name.OLB" }
        set CS [$S GetLib [cs $::pg_capsym] $ST]
        if {$CS eq "NULL"} { return "ABORT cannot open $::pg_capsym" }
        set PKG [$LIB GetPackage [cs $::pg_pkg] $ST]
        set OPS [$CS GetOffPageSymbol [cs OFFPAGELEFT-L] $ST]
        set GS  [$CS GetGlobalSymbol [cs GND] $ST]
        if {$PKG eq "NULL" || $OPS eq "NULL" || $GS eq "NULL"} {
            return "ABORT pkg=$PKG offpage=$OPS gnd=$GS"
        }
        # one device per section, so the walk ends after nsec items; the bound
        # only guards against a non-terminating iterator
        set lim [expr {[llength $::pg_sections] / 2 + 1}]
        set found {}
        foreach {des pins} $::pg_sections {
            set DEV NULL
            set it [nn [$PKG NewDevicesIter $ST] "NewDevicesIter $des"]
            for {set n 0} {$n < $lim} {incr n} {
                set d [$it NextDevice $ST]
                if {$d eq "NULL"} break
                set b [DboTclHelper_sMakeCString]
                $d GetDesignator $b
                if {[DboTclHelper_sGetConstCharPtr $b] eq $des} { set DEV $d }
            }
            delete_DboPackageDevicesIter $it
            if {$DEV eq "NULL"} { return "ABORT no device $des" }
            set CELL [nn [$DEV GetCell $ST] "GetCell $des"]
            set PART [$CELL GetPart [cs "$::pg_pkg$des.Normal"] $ST]
            if {$PART eq "NULL"} { return "ABORT no part $des" }
            lappend found $DEV $PART
        }
        set D [DboSession_CreateDesign $S $ST [cs "$::pg_dir/$::pg_name.DSN"] [cs SCHEMATIC1]]
        if {$D eq "NULL"} { return "ABORT CreateDesign failed" }
        set SCH [nn [$D GetRootSchematic $ST] GetRootSchematic]
        set PG  [nn [$SCH NewPage $ST [cs $::pg_page]] NewPage]
        $PG SetPageWidth $L(page_w)
        $PG SetPageHeight $L(page_h)
        set ::pg_wires {}
        set k 0
        set nInst 0
        set nOff 0
        set nGnd 0
        foreach {des pins} $::pg_sections {DEV PART} $found {
            set ox [expr {$L(x0) + $L(dx) * $k}]
            set oy $L(y0)
            incr k
            set inst [nn [$PG NewPlacedInst $ST [cs $::pg_ref] [cs $::pg_pkg] $PART $DEV [pt $ox $oy] 0] \
                "NewPlacedInst $des"]
            $inst SetReference [cs $::pg_ref]
            $inst SetPartValue [cs $::pg_pkg]
            $inst SetPCBFootprint [cs $::pg_fp]
            $inst MarkModified
            incr nInst
            set hx [expr {$ox + $L(box_w) + $L(pin_len)}]
            set rx [expr {$ox + $L(rail_dx)}]
            set gy {}
            set i 0
            foreach p $pins {
                incr i
                set y [expr {$oy + 10 * $i}]
                if {$NET($p) eq $::pg_gnd} {
                    lappend gy $y
                    lappend ::pg_wires [list $hx $y $rx $y]
                } else {
                    set cx [expr {$hx + $L(stub)}]
                    lappend ::pg_wires [list $hx $y $cx $y]
                    # origin = wanted hot spot (cx, y) minus the symbol's hot-spot offset
                    set oc [nn [$PG NewOffPageConnector $ST [cs $NET($p)] $OPS \
                        [pt [expr {$cx - $L(op_hdx)}] [expr {$y - $L(op_hdy)}]]] "NewOffPageConnector $p"]
                    if {$nOff == 0} {
                        lassign [hot $oc $ST] mx my
                        if {$mx != $L(op_hdx) || $my != $L(op_hdy)} {
                            return "ABORT OFFPAGELEFT-L hot spot is origin+($mx,$my), pg_lay has ($L(op_hdx),$L(op_hdy)) (design not saved)"
                        }
                    }
                    incr nOff
                }
            }
            if {[llength $gy]} {
                # rail drawn as segments between ground rows, endpoint to endpoint
                set yb [expr {$oy + 10 * ([llength $pins] + 1) + 20}]
                set prev [lindex $gy 0]
                foreach y [concat [lrange $gy 1 end] $yb] {
                    lappend ::pg_wires [list $rx $prev $rx $y]
                    set prev $y
                }
                # the global's name is the net name; its hot spot lands on (rx, yb)
                set g [nn [$PG NewGlobal $ST [cs $::pg_gnd] $GS \
                    [pt [expr {$rx - $L(gnd_hdx)}] [expr {$yb - $L(gnd_hdy)}]]] "NewGlobal $des"]
                if {$nGnd == 0} {
                    lassign [hot $g $ST] mx my
                    if {$mx != $L(gnd_hdx) || $my != $L(gnd_hdy)} {
                        return "ABORT GND hot spot is origin+($mx,$my), pg_lay has ($L(gnd_hdx),$L(gnd_hdy)) (design not saved)"
                    }
                }
                incr nGnd
            }
        }
        $PG MarkModified
        $S MarkAllLibForSave $D
        set ok [[$S SaveDesign $D] OK]
        return "dsn saveOK=$ok insts=$nInst offpage=$nOff gnd=$nGnd wires=[llength $::pg_wires]"
    } on error {msg} {
        return "ABORT dsn: $msg (design not saved)"
    } finally {
        if {$CS ne "NULL"} { $S RemoveLib $CS }
        if {$LIB ne "NULL"} { $S RemoveLib $LIB }
        if {$D ne "NULL"} { $S RemoveDesign $D }
        delete_DboSession $S
        $ST -delete
        DboTclHelper_sReleaseAllCreatedPtrs
    }
}

# 3) Project file: the GUI needs an .opj; opening a bare .DSN asks "Select Project Type".
proc ::pg::opj {} {
    set n [string tolower $::pg_name]
    set tpl {(ExpressProject ""
  (ProjectVersion "19981106")
  (ProjectType "PCB")
  (Folder "Design Resources"
    (Folder "Library")
    (File ".\%N%.dsn"
      (Type "Schematic Design"))
    (File ".\%N%.olb"
      (Type "Schematic Library"))
    (BuildFileAddedOrDeleted "x")
    (CompileFileAddedOrDeleted "x")
    (NoModify))
  (Folder "Outputs")
  (Folder "Referenced Projects")
  (GlobalState
    (FileView
      (Path "Design Resources")
      (Path "Design Resources" ".\%N%.dsn")
      (Path "Design Resources" ".\%N%.dsn" "SCHEMATIC1")
      (Select "Design Resources"))
    (HierarchyView)
    (Doc
      (Type "COrCapturePMDoc")
      (Frame
        (Placement "44 2 3 -1 -1 -8 -31 0 200 0 230"))
      (Tab 0)))
  (MPSSessionName "USER"))
}
    set f [open "$::pg_dir/$::pg_name.opj" w]
    puts -nonewline $f [string map [list %N% $n] $tpl]
    close $f
    return "opj written"
}

# 4) Wires: user actions need the page open and active; then save via the live session.
proc ::pg::wire {} {
    if {[catch {Open "$::pg_dir/$::pg_name.opj"} e]} { return "ABORT Open: $e" }
    if {[catch {OPage SCHEMATIC1 $::pg_page} e]} { return "ABORT OPage: $e (project left open)" }
    if {[catch {GetActivePMDesign} D] || $D eq "" || $D eq "NULL"} {
        return "ABORT no active project design after Open (project left open)"
    }
    set b [DboTclHelper_sMakeCString]
    $D GetName $b
    set got [DboTclHelper_sGetConstCharPtr $b]
    set want [file normalize "$::pg_dir/$::pg_name.DSN"]
    if {![string equal -nocase [file normalize $got] $want]} {
        DboTclHelper_sReleaseAllCreatedPtrs
        return "ABORT focus is $got, not [file nativename $want] (project left open)"
    }
    set fail 0
    foreach w $::pg_wires {
        lassign $w x1 y1 x2 y2
        if {[catch {PlaceWire [expr {$x1 / 100.0}] [expr {$y1 / 100.0}] \
                              [expr {$x2 / 100.0}] [expr {$y2 / 100.0}]}]} { incr fail }
    }
    if {$fail} {
        # do not save a partly wired design; the page stays open and unsaved
        DboTclHelper_sReleaseAllCreatedPtrs
        return "ABORT wire tclErrors=$fail of [llength $::pg_wires] (design not saved)"
    }
    set S $::DboSession_s_pDboSession
    DboSession -this $S
    $S MarkAllLibForSave $D
    set ok [[$S SaveDesign $D] OK]
    DboTclHelper_sReleaseAllCreatedPtrs
    return "wire tclErrors=$fail of [llength $::pg_wires] saveOK=$ok"
}

proc ::pg::all {} {
    set out {}
    foreach step {check lib dsn opj wire} {
        set r [::pg::$step]
        lappend out $r
        if {[string match ABORT* $r] || [string match {*saveOK=0*} $r]} break
    }
    return [join $out "\n"]
}
# Check only. After a person confirms the reply, send:  return [::pg::all]
return [::pg::check]
````

## Gotchas

- ★★★ **一段一個 cell／part／device，`NewDevice` 的 designator 就是段號。** package 只有一個，每段各自 `NewCell "<pkg><des>"`、`NewPart "<pkg><des>.Normal"`、`NewDevice <des> <k> cell`。2026-11-17 用 designator `-1`…`-4`：`capture_inspect what=parts` 的 refdes 欄是 `J1-1`…`J1-4`，截圖上方框左上也標 `J1-1`…；pstswp 的 pstxprt 只有一個 `PART_NAME J1`，底下 4 個 `SECTION_NUMBER`、`SECTION='-1'`…`'-4'`。各段 `NewPlacedInst` 都用同一個 refdes，netlist 就合成一個元件。
- ★★★ **`NewPinNumber` 一律給 `sMakeInt`；`NewDevice` 的 position 要純 int。** 2026-11-17 `NewPinNumber` 給純 int 失敗一次、改 sMakeInt 成功（2026-08-06 的紀錄是純 int 成功，兩次並陳，見 libpart）；`NewDevice` 給 sMakeInt 會 `TypeError`（libpart）。照抄時這兩行最容易互相套錯，Code 裡各有註解。
- ★★ **netlist 的 primitive 名稱是三段用 `_` 串起來，中段是 JEDEC_TYPE（PCB Footprint）。** 2026-11-17 兩次的 primitive 都是 `<A>_<footprint>_<B>`，pstchip body 分列 `PART_NAME`、`JEDEC_TYPE`、`VALUE`。但兩次的 PART_NAME 跟 VALUE 都是同一個字串（Code 把 value 設成 package 名），所以頭尾哪段是 PART_NAME、哪段是 VALUE，以及 PART_NAME 取自 package 名還是 value，都沒有分辨出來。「要對上既有板子的 device type 才不會被換件」也沒有驗過。
- ★ **footprint 兩處都設。** Code 在 package（`$pkg SetPCBFootprint`）與每個 instance（`$inst SetPCBFootprint`）都設同一個值。對 `NewPlacedInst` 回來的 instance 呼叫沒有 Tcl error，但 netlist 的 JEDEC_TYPE 是哪一處帶進去的**沒有分開驗證**，不要只設其中一處。libpart「instance 上沒有 `SetPCBFootprint`」那條講的是 `PlacePart` 產生的物件，是另一條路徑。
- ★★ **熱點偏移：`OFFPAGELEFT-L` ＝ 原點＋(0,10)、capsym `GND` ＝ 原點＋(10,0)。** 2026-11-17 在 17.2 的 capsym 量到（`what=ports` 的 `hot_dx`／`hot_dy`）；另一份既有設計裡 16.6 版 capsym 的 `OFFPAGELEFT-L` 與 15.7 版的 `GND` 也是同樣偏移。`GND_EARTH` 是 (+20,0)（見 tricap），別混用。這兩組值是 Code 的 `pg_lay(op_hdx op_hdy gnd_hdx gnd_hdy)` 預設，原點放在「要的熱點－偏移」。第 2 步對第一顆 connector 與第一個 GND 讀 `GetOffsetHotSpot`－`GetLocation`（`what=ports` 用的同一組 getter），跟 `pg_lay` 不同就 ABORT、不存檔；換別版 capsym 或別的符號時，照 ABORT 訊息裡量到的值改 `pg_lay`，再到新資料夾重跑。
- ★★★ **GUI 記憶體裡的連線狀態可能跟存到磁碟的不一樣，驗收以 pstswp 為準。** 2026-11-17 第三次：拉線、存檔後 `what=pins` 顯示第 4 段的 GND 腳在 `N01806`、`what=ports` 第 4 個 GND 符號是 `attached net`，看起來那段 rail 沒接上；同一份存檔在暫存複本跑 pstswp，GND 腳全在 GND。第二次（更早的版本）與第四次（現在這一版）都是 4 個 GND `attached wire`，第四次每隻腳也全部讀到正確網路。三次畫圖的座標相同，只差防呆與查詢順序；只有一次出現，成因沒查（推測跟腳本連續 PlaceWire 後立刻存檔、GUI 還沒更新連線有關，未證實）。
- ★★ **`attached` 怎麼讀。** 拉線後 `NO` 是空接。`unknown` 依 `capture_inspect` 的說明是 getter 沒回答，不等於浮空；但 DB 放的 off-page／global 在**拉線前**就讀成 `unknown`（note `ERROR(ORDBDLL-1043): This object is not connected to any Net`，那時本來就還沒有線）。所以拉線後看到 `unknown` 或 `net` 一律當可疑：用 `$obj GetWire $st` 逐一走訪，或直接跑 pstswp（tricap 的判準：`GetWire`／`GetNet` 為 NULL 就是空接）。
- ★★ **逐腳連通看 `what=pins` 的 net 欄或 pstswp，不要只看 ports。** `what=ports` 的 `attached wire` 只證明有線碰到那個 connector／GND 符號；GND 匯流線只有最後一段碰到符號，其他 GND 腳有沒有接上看不出來。Code 只要有一條 `PlaceWire` 丟錯就 ABORT、不存檔；但 `tclErrors=0` 只表示沒有丟錯，線畫歪了一樣是 0。
- ★ **GND 匯流線分段畫、端點對端點。** 每支 GND 腳拉一條橫線到 rail x，rail 畫成相鄰兩支 GND 腳之間的一段段直線，最後一段往下接 GND 符號的熱點。這是這段 Code 的選擇：線端點落在另一條線中段（T 接）在 caparray 已驗證可用，這裡只是不依賴它。
- ★★★ **私有 session 建的設計要在 GUI 拉線，最穩的作法是先寫 .opj。** `PlaceWire` 是 user action，要 `OPage` 開出頁面，`OPage` 又要 Project Manager 的 active design。2026-11-17 對一份既有設計的複本 `Open {x.DSN}`（沒有 .opj）跳了多選項的 Select Project Type，只試過按 Cancel，之後 `OPage` 回 `Cannot Obtain ActivePM`（見 newdesign；pagedelete 也記過同一件事）；私有 session 新建的設計沒有用裸 .DSN 開過。所以 Code 第 3 步用 Tcl 寫出最小 .opj（`.olb` 那筆與 `(Folder "Library")` 同層、放在 `.dsn` 之後，見 libpart）再 `Open {x.opj}`。`Open`／`OPage` 丟錯、`GetActivePMDesign` 是 NULL，或 `GetName` 跟要畫的設計不是同一個檔（兩邊 `file normalize` 後不分大小寫比對；關閉時的存檔框顯示的是 .opj 裡的小寫檔名，例如 `conn64.dsn`），都 ABORT、一條線也不畫，專案可能留在 GUI 裡。範本的 `ProjectType "PCB"` 是因為這顆零件要 netlist 到 Allegro；`MPSSessionName` 固定寫 `USER`，不把 Windows 帳號名稱寫進設計（skill `orcad-schematic-gen` 的 `gen_dsn.py` 也是這個值）；這個值沒有在真機上單獨驗過。Capture 關閉時會改寫 .opj（有看的兩次都是），改寫後會帶本機的絕對路徑（見 `pdfexport`），交付前要檢查。寫 .opj 會在資料夾留檔：`::pg_dir` 要用新的空資料夾，不要指到使用者既有的專案資料夾；Code 第 0 步看到同名 .OLB／.DSN／.DSNlck／.opj 就 ABORT。
- ★★ **參數是全域變數，跨 request 會留著。** capbridge 在全域層執行腳本（`uplevel #0`），`::pg_*` 參數在同一個 Capture 裡一直留著；`::pg::defaults` 只補不存在的值，`array set` 是合併不是取代。同一個 Capture 要換參數重跑前，先 `unset -nocomplain` 那串 `::pg_*`（Code 開頭的註解有完整清單），`::pg_net` 換表也要先 `array unset`。迴圈變數則包在 proc 裡，不留在全域（2026-11-17 第一版在頂層產生預設值，離線替身測試報 `can't set "::pins(o76_dev)": variable isn't array`，就是 Code 留下的全域 `pins` 撞到替身的陣列）。
- ★★ **存檔後的 `IsModified` 與畫面不一致，別拿來當寫進磁碟的證據。** 2026-11-17 第一、二次 live `SaveDesign` 回 OK 後 `$design IsModified $st` 都讀到 0；第一次的截圖上分頁標籤仍顯示 `*`；tricap 2026-08-06 則是存檔後讀到 1。並陳、不下結論。WM_CLOSE 關 Capture：第一、二、四次都直接結束；第三次（做過一次 ABORT 的重跑與 `what=pins` 之後）跳了 `Save Files In Project`（Yes／Yes All／No／No All／Cancel／Help），多選項框要交給使用者決定。寫進磁碟的證據：第 4 步存檔時 Capture 會把第 2 步存的版本留成 `<name>_0.DBK`，DSN 應比它新、也比它大（第三次就是這樣）；或比 md5（pstswp 重存同名複本時大小不變、md5 會變）；最可靠的是關掉 Capture 後讓 pstswp 從磁碟讀。
- ★ **`source` 的編碼：本 Code 是純 ASCII（註解英文）。** 檔內有任何非 ASCII 就用 `source -encoding utf-8`：2026-11-17 用它載入含中文註解的 libpart Code，執行與讀回都正常。不加 `-encoding` 時以系統碼頁（例如 cp950）解碼，pagedelete 記了中文變亂碼，mixnet 也提醒誤解碼的位元組理論上會吃掉大括號或引號；caparray 則記錄中文註解沒出事、回傳字串要 ASCII。
- ★★ **驗收用 pstswp，不要只看畫面或 inspect。** pstswp 會重存 DSN、蓋掉 `_0.DBK`，所以在暫存資料夾的**同名**複本上跑（netlist 內嵌設計檔名，`ROOT_DRAWING` 就是檔名）；`-n` 輸出資料夾要先建好，不存在時 pstswp 會跳 `ERROR(ORCAP-36019)` modal 等人按（2026-09-18 另一次實測）。要對 footprint 腳位時，可以用 extracta `FULL_GEOMETRY` 從 .dra 抽；同一個 .dra 用 `SYMDEF_PIN` view 時 extracta 跳崩潰框（單次觀察）。
- ★★ **腳數往上加要注意 sMake* 的量。** 第 1 步每支腳約 5 個 sMake* 配置（2 個 CString、2 個 CPoint、1 個 sMakeInt），第 2 步每支腳也有數個，都只在該步結尾 `sReleaseAllCreatedPtrs` 一次。這段 Code live 跑過的那個腳數，第 1 步是數百個；caparray 記過單一 request 約 1450×3 個配置時 Capture 直接消失、900×3 沒事。腳數到數百以上，就把段分成幾次執行，或照 caparray 每段 release 並重新取得 handle（本主題沒驗）。
- ★ **範例規則的限制。** 只有 net 名等於 `::pg_gnd`（預設 `GND`）的腳接 rail，其他名字的地也會變成 off-page connector。兩次 live 都是一條訊號網路只有一隻腳；同一個網路名分到好幾隻腳時，會在同一頁放好幾個同名 `OFFPAGELEFT-L`，照名字應該會合併，但沒有跑過，記得用 pstswp 確認。
- ★★ **第 1 步以後的 ABORT 可能留檔，重跑要換新的空資料夾。** 第 0 步的 ABORT 什麼都沒建。第 1 步在 `CreateLib` 之後失敗（腳號、套了 `::pg::nn` 的 New* 回 NULL）可能留下 `.OLB`。第 2 步把所有庫的查詢（自己的 OLB、capsym、package、device、part）都放在 `CreateDesign` 之前，查不到就 ABORT、不會有設計檔；`CreateDesign` 之後的失敗（套了 `::pg::nn` 的呼叫回 NULL、熱點不符）可能留下 `.DSN`／`.DSNlck`（`CreateDesign` 一呼叫就寫出 `.DSNlck`，見 create）。第 4 步的 ABORT 讓專案留在 GUI、設計沒存，關 Capture 時會問要不要存。Code 不刪任何檔；殘檔會讓下一次的第 0 步 ABORT 並指名是哪個檔。第 1、2 步裡任何 Tcl 錯誤（包括套了 `::pg::nn` 的呼叫回 NULL；`NewSymbolPinScalar`、`NewBox`、`NewDisplayProp` 沒有套，回 NULL 不會被發現）都轉成 `ABORT lib: …`／`ABORT dsn: …`，session 照樣收掉，前面幾步的回傳也留著。這些失敗路徑只在離線替身測試跑過，沒有對活的 Capture 故意製造失敗。
- ★ **package 沒有呼叫 `SetDesignator`。** libpart 的 Code 對 package 同時呼叫 `SetReferenceTemplate` 與 `SetDesignator`，這裡只呼叫前者。netlist 的 refdes 由 `NewPlacedInst`／`SetReference` 直接給 `J1`，live 每次都正確；從這個 OLB 用 GUI `PlacePart` 放件時 refdes 前綴會不會不同，沒有試。
- ★ **版面數字**（Code 預設，1/100 吋）：段原點 x＝100＋400k、y＝200；本體 80 寬、腳在右側 start (80,10i)、hotSpot (110,10i)；短線 30 接 connector；GND rail 在段原點＋280；connector 原點＝(熱點x－op_hdx, 熱點y－op_hdy)、GND 原點＝(rail x－gnd_hdx, 匯流線底端 y－gnd_hdy)；頁面 A3 橫式 16535×11693 mils。第 0 步把最右估成 x0＋dx×(段數−1)＋rail_dx＋20、最下估成 y0＋10×(最多腳數＋1)＋40，超出頁面就 ABORT；照這個式子算，預設 4 段×16 腳是 (1600,410)，頁面是 (1653,1169)；第一次的截圖 4 段都在頁框內。
- ★ **腳在左側時不能照抄這裡的 `OFFPAGELEFT-L`**（live, 2026-12-01，`multipage`）：左側要把 `OFFPAGELEFT-L` `SetMirror 1`（熱點 (0,10)→(10,10)，原點放在「要的熱點－(10,10)」），再把 Name 顯示屬性搬到左邊 —— 鏡像不會搬它。改用 `OFFPAGELEFT-R` 雖然電氣上通，但線接在箭頭尾端、名字存在 (-77,6)，離 off-page 符號約 0.7 吋，使用者會看成「接點用反了」。
- ★★ **pstswp 的其他行為（17.2）。**(a) stdout／stderr 接 pipe 又不持續讀，輸出一多就凍住（沒有 CPU、沒有視窗），導到檔案。(b) 缺 footprint：log 先 `ORCAP-36002`、再 `ORCAP-36018 Aborting`，exit 1；DSN 不存在：exit -1、不跳框；`ORCAP-36019` 那個 modal 按掉後 exit -1。(c) 在 DSN 旁先放一個空的假 `<design>.DSNlck`，pstswp 在 stderr 印 `SPSMI-31`，接著跳崩潰框（Archive Project／Close；成因沒確認，真的被 Capture 鎖住時沒試），所以要在乾淨的暫存資料夾跑同名複本。(d) 重跑時 `.dat` 原地覆寫、只留一份 `*.dat,1`；另外會留下 `devices.dml` 與 `signoise.run/`。(e) 十頁以內的設計約 3–4 秒；看起來「冷啟動要好幾分鐘」其實是有 modal 在等人按。(f) 剛關掉 Capture 17.2 就啟動 pstswp，曾在 1.1 秒後跳 `This application has quit unexpectedly`，馬上重跑就好（單次）：當成暫時性，重試一次。（live, 2026-09-18、2026-11-24）
- ★ **多段（heterogeneous）零件在 pstchip.dat 的 `PIN_NUMBER` 是逐段的 tuple**，例如 `'(0,0,N5,0,...)'`，不擁有那支腳的段寫 0。解析 netlist 時取非 0 的那一項。（live, 2026-10-16，17.2）
- ★★ **改 PCB Footprint 就改了 netlist 的 device type**（primitive `<A>_<footprint>_<B>` 的中段），跟既有設計裡同一顆零件的 device type 對不上（2026-11-17 實際看到）；netrev 會不會因此當成換件仍然沒跑過，前面「netlist 的 primitive 名稱是三段」那條說的「沒有驗過」還成立。看過的那份既有設計，footprint 只存在每個 placed instance 上（DSN 裡沒有 cache package 物件），要改就每個 instance 與 OLB 的 package 一起改，並先確認下游的 PCB 會不會受影響。（live, 2026-11-17）
