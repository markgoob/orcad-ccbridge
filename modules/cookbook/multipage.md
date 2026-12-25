---
id: multipage
order: 21
kind: cookbook
title: ★★★ 多頁 design 從零產生：DB 建零件與符號、GUI 畫線、逐頁存檔，以及讓圖「看起來對」的 off-page／電源／別名擺法
summary: 私有 session 的 DB wire 在多頁設計會讓 pstswp 整頁掉件；DB 放零件/off-page/global/文字/框/title block/NC，線用 PlaceWire、別名用 PlaceNetAlias，每頁 OPage 後各自 File::Save。左側 off-page 用 OFFPAGELEFT-L 鏡像，電源標籤放橫槓旁，別名從外端寫
tags: recipe, create, write, netlist, multipage, offpage, drawing
---

## Verified

實測通過 (live, 2026-12-01): Capture 17.2-2016 S083，3 頁 A0 橫式（POWER / MCU / IO）、78 顆零件（自建 .OLB 12 種 + Discrete/Connector 內建）、58 條 net（含 pstswp 的 `NC`）的 ESP32-PICO-D4 + TPS61201 設計（公開範例 `esp32_pico_dcdc`），整份由產生器重建多次。私有 session 建 .OLB、放零件、off-page（左側為鏡像的 `OFFPAGELEFT-L`）、global（水平 pin 的標籤搬到橫槓旁）、comment text、graphic box、title block、no-connect 旗標並存檔；GUI 開 .opj 後每頁 `OPage` → 驗 active design → `PlaceWire`（256 條）→ `PlaceNetAlias`（75 個）→ `Menu "File::Save"`。最後一版：`pstswp` 0 error / 0 warning，58 條 net 與規格檔逐 net 相同；`netrev -e -n` 匯入新板 0 error / 0 oversight / 0 warning；PDF（topic `pdfexport`）逐區放大目視，off-page 方向、標籤互壓都已排除。對照組（較早、零件較少的一版，頁名同樣是 POWER / MCU / IO）：線改用 `NewWireScalar` 建，GUI 讀每一頁都噴 `Page Read Error: Wire read failure`（條數＝該頁全部的線），存檔後 `pstswp` 對某些頁丟 `ERROR(SPCODD-53) null object ID` / `SPCODD-228`，那些頁的零件整個從 netlist 消失。⚠ 實際跑過的是完整產生器；下面 Code 是節錄的骨架，它的分段、路徑檢查、「先開符號庫再建檔」的順序與第 2 段失敗時的收尾沒有單獨在真機跑過。

## Signatures

- `$page NewPlacedInst $st refCStr pkgCStr $libPart $device $pt rot` — rot 0..3；旋轉後 pin 位置不要自己算，放完用 `DboPortInst_sGetHotSpotX/Y $pin $st` 讀回
- `$page NewOffPageConnector $st nameCStr $sym $pt` — 名字就是 net 名；17.2 capsym：`OFFPAGELEFT-L` hot=(0,10)＝箭頭尖端，`OFFPAGELEFT-R` hot=(10,10)＝箭頭尾端，兩個都畫 `<<`
- `$offpage SetMirror 1` — 以符號 10 單位寬左右翻轉：`OFFPAGELEFT-L` 的 hot spot (0,10)→(10,10)，畫成 `>>`、尖端在 hot spot；**display property 不跟著翻**
- `$offpage GetOffsetHotSpot $st` — 放完讀回絕對 hot spot（鏡像後也正確）
- `$page NewGlobal $st nameCStr $sym $pt` — `GND` hot=(10,0) 本體在下；`VCC_BAR` hot=(10,10) 本體在上、橫槓佔 x 0..20、Name 存在 (0,-10)
- `$obj NewDisplayPropsIter $st` → `$it NextProp $st`（NULL 結束）→ `$dp GetName $cstr` / `$dp GetLocation $st` / `$dp SetLocation $pt` → `delete_DboDisplayPropsIter $it` — 搬 off-page / global 的 `Name` 文字；位置是相對於物件 location 的 DB 單位
- `$page NewGraphicBoxInst $st [DboTclHelper_sMakeCRect x1 y1 x2 y2] $pt rot` — rect 是頁面絕對座標，`$pt` 沒作用
- `$page NewGraphicCommentTextInst $st $rect $pt textCStr $logfont rot` — `$logfont` = `[$design GetDefaultFont $::DboLib_DEFAULT_FONT_COMMENT $st]`；rect 同樣是絕對座標
- `$page NewTitleBlock $st [$capsym GetTitleBlockSymbol [cs TitleBlock0] $st] [cs TitleBlock0]` → `$tb SetLocation $pt`（DB 單位）、`$tb SetEffectivePropStringValue [cs Title|Doc|RevCode] [cs ...]`；TitleBlock0 是 360x90
- `$portInst SetIsNoConnect 1` — instance pin 的 no-connect 旗標
- `$page SetPageWidth/SetPageHeight <mil>` — A0 橫式 46811 x 33110；物件座標是 1/100 吋（A0 頁寬 4681）
- user action（英吋 = DB/100）：`OPage SCHEMATIC1 <page>`、`PlaceWire x1 y1 x2 y2`、`PlaceNetAlias x y name`（字從 (x,y) 開始往右寫，點要落在線上）、`ZoomArea x1 y1 x2 y2`、`Menu "File::Save"`
- `[GetActivePMDesign] GetName $cstr` — `OPage` 作用的 design

## Code

````tcl
# 分工骨架（完整產生器：skill orcad-schematic-gen 的 scripts/gen_dsn.py，phase A~D）
# 分三段，一次只送一段。每段結尾都有 return，整塊一起送出也只會執行第 1 段。
# 這裡只建 MCU 一頁；POWER、IO 兩頁與 .opj 的建立步驟省略了（.opj 範本見 topic multisection）。

# ---- 第 1 段：設定、檢查與輔助 proc，不建立任何檔 ----
# ★ mp_dsn 必須是還不存在的新路徑，不要填既有的設計：第 2 段會在這個路徑建檔並存檔。
set ::mp_dsn {<work>/MY_DESIGN.DSN}
set ::mp_opj {<work>/MY_DESIGN.opj}
set ::mp_sym {<install>/tools/capture/library/capsym.olb}   ;# 換成實際的完整路徑
proc ::mp_check {} {
    # GetLib 收到不存在的路徑會讓 Capture 卡住後結束（topic lib），所以先檢查檔案
    if {![file isfile $::mp_sym]} { error "not found: $::mp_sym" }
    if {![file isdirectory [file dirname $::mp_dsn]]} { error "folder not found: [file dirname $::mp_dsn]" }
    foreach f [list $::mp_dsn ${::mp_dsn}lck] {
        if {[file exists $f]} { error "already exists: $f" }
    }
    return "ok, segment 2 will create $::mp_dsn"
}
proc ::cs {s} { DboTclHelper_sMakeCString $s }
proc ::pt {x y} { DboTclHelper_sMakeCPoint $x $y }

# 把某物件的 Name 顯示屬性搬到 (nx,ny)（相對物件 location）；找不到剛好一個就報錯
proc ::moveName {obj nx ny} {
    set ST [DboState]; set hit 0
    set it [$obj NewDisplayPropsIter $ST]
    while {1} { set dp [$it NextProp $ST]; if {$dp eq {NULL}} break
        set nm [DboTclHelper_sMakeCString]; $dp GetName $nm
        if {[DboTclHelper_sGetConstCharPtr $nm] eq {Name}} { $dp SetLocation [pt $nx $ny]; incr hit } }
    delete_DboDisplayPropsIter $it; $ST -delete
    if {$hit != 1} { error "Name display prop hits=$hit" }
}
# 右側 pin 的 stub 末端 (x,y)：OFFPAGELEFT-L 原樣，尖端在 (x,y)，名字在右邊
proc ::offRight {PG ST OPL net x y} {
    $PG NewOffPageConnector $ST [cs $net] $OPL [pt $x [expr {$y-10}]]
}
# 左側 pin 的 stub 末端 (x,y)：OFFPAGELEFT-L 鏡像 -> ">>"，尖端仍在 (x,y)；名字搬到左邊
# （名字寬度估 4.5 DB 單位/字元，大寫加底線實測）
proc ::offLeft {PG ST OPL net x y} {
    set op [$PG NewOffPageConnector $ST [cs $net] $OPL [pt [expr {$x-10}] [expr {$y-10}]]]
    $op SetMirror 1
    moveName $op [expr {-(3 + int(ceil(4.5*[string length $net])))}] 5
    set h [$op GetOffsetHotSpot $ST]
    if {[DboTclHelper_sGetCPointX $h] != $x || [DboTclHelper_sGetCPointY $h] != $y} { error "hot spot moved" }
}
# 水平 pin 的電源符號：標籤放在橫槓旁邊（左側 pin 放左邊、右側 pin 放右邊）
proc ::pwrSide {PG ST VCC net x y side} {
    set g [$PG NewGlobal $ST [cs $net] $VCC [pt [expr {$x-10}] [expr {$y-10}]]]
    if {$side eq "left"} { moveName $g [expr {-2 - int(ceil(4.5*[string length $net]))}] 2 } \
    else                 { moveName $g 22 2 }
}
return [::mp_check]

# ---- 第 2 段：私有 session（不碰 GUI），建檔並存檔。人確認過第 1 段印出的路徑才送 ----
# 零件 / 符號 / 文字 / 框 / title block / NC，沒有任何 wire
proc ::mp_build {} {
    ::mp_check
    set S  [DboTclHelper_sCreateSession]
    set ST [DboState]
    set CS NULL
    set D  NULL
    set rc [catch {
        # 符號先拿到手才建檔，拿不到就停，不會留下半份設計
        set CS [$S GetLib [cs $::mp_sym] $ST]
        if {$CS eq "NULL"} { error "cannot open $::mp_sym" }
        set OPL [$CS GetOffPageSymbol [cs OFFPAGELEFT-L] $ST]
        set VCC [$CS GetGlobalSymbol [cs VCC_BAR] $ST]
        if {$OPL eq "NULL" || $VCC eq "NULL"} { error "OFFPAGELEFT-L or VCC_BAR not found" }
        set D [DboSession_CreateDesign $S $ST [cs $::mp_dsn] [cs SCHEMATIC1]]
        if {$D eq "NULL"} { error "CreateDesign returned NULL" }
        set SCH [$D GetRootSchematic $ST]
        if {$SCH eq "NULL"} { error "GetRootSchematic returned NULL" }
        set PG [$SCH NewPage $ST [cs MCU]]
        if {$PG eq "NULL"} { error "NewPage returned NULL" }
        $PG SetPageWidth 46811; $PG SetPageHeight 33110
        # ... NewPlacedInst / offLeft / offRight / pwrSide / NewGraphicBoxInst / NewTitleBlock ...
        # 讀回每顆零件每支 pin 的絕對 hot spot，交給外部程式算 stub 端點、符號位置與線段
        $PG MarkModified
        if {[[$S MarkAllLibForSave $D] OK] != 1} { error "MarkAllLibForSave failed" }
        if {[[$S SaveDesign $D] OK] != 1} { error "SaveDesign failed" }
    } msg]
    # 成功、失敗都照這個順序收掉：庫、設計、session、DboState，最後一次釋放
    if {$CS ne "NULL"} { catch {$S RemoveLib $CS} }
    if {$D ne "NULL"} { catch {$S RemoveDesign $D} }
    delete_DboSession $S
    $ST -delete
    DboTclHelper_sReleaseAllCreatedPtrs
    if {$rc} { error "$msg (design not completed; $::mp_dsn or ${::mp_dsn}lck may be left behind)" }
    return "saved $::mp_dsn"
}
return [::mp_build]

# ---- 第 3 段：GUI 畫線並逐頁存檔 ----
# 先把省略的 POWER、IO 兩頁與 .opj 補齊；人確認過 Capture 只開著這一個專案才送。
# 每頁 OPage -> 驗 active design -> 畫線 -> 別名 -> 存這一頁
foreach f [list $::mp_dsn $::mp_opj] { if {![file isfile $f]} { error "not found: $f" } }
Open $::mp_opj
set want [string toupper [file nativename $::mp_dsn]]   ;# GetName 回的是 .DSN 全路徑（反斜線），比對前轉大寫
foreach pg {POWER MCU IO} {
    OPage SCHEMATIC1 $pg
    set n [DboTclHelper_sMakeCString]; [GetActivePMDesign] GetName $n
    if {[string toupper [DboTclHelper_sGetConstCharPtr $n]] ne $want} { error "wrong active design" }
    PlaceWire 20.00 4.00 20.40 4.00          ;# 英吋 = DB/100；從 pin hot spot 拉到符號 hot spot
    PlaceNetAlias 20.04 4.00 DCDC_SW          ;# 字從這點往右寫；左側 pin 放在 stub 外端 +0.04 吋
    Menu "File::Save"                         ;# ★ 只存 active 這一頁，所以每頁都要存
}
DboTclHelper_sReleaseAllCreatedPtrs
return done
````

## Gotchas

- ★★★ **多頁設計不要用私有 session 的 `NewWireScalar` 拉線。**多頁時每一條 DB wire 在 GUI 讀頁都是 `Page Read Error: Wire read failure` + `INFO(ORDBDLL-1191) Page … has database errors; autocorrection in progress`，修正後存檔，`pstswp` 仍會對某些頁丟 `SPCODD-53 null object ID` / `SPCODD-228 Cannot package ... primitive instance`，整頁零件從 netlist 消失；哪一頁壞沒有規律（同一份設計存檔前 MCU 好、POWER/IO 壞，存檔後換 IO 壞）。換成 GUI `PlaceWire` 之後 0 error。⚠ 單頁的小測試（3 顆零件、3 條 net）存檔重開後 `pstswp` 反而全對。`caparray` 記的「DB wire 沒有 connectivity」是存檔前在 live session 裡量的，量的時間點不同，所以和這裡不衝突，結論一樣：**線一律走 `PlaceWire`**。
- ★★★ **`Menu "File::Save"` 只寫「目前 active 的那一頁」。**多頁畫完只在最後存一次，沒有在 active 狀態下存過的頁就不會上磁碟：這次 POWER 頁在 GUI 裡 `GetNet` 全對、磁碟上卻一條線都沒有，症狀是 `pstswp` 把那頁所有 pin 放進 `NC` net（`OPage POWER` 補存後 45/45）。每頁畫完就 `OPage` 那頁再存。
- ★★★ **`OPage` 作用在 active PM design；同時開著別的專案（而且頁名相同，例如上一版產生的 POWER/MCU/IO）時，`PlaceWire` 會畫到別的 design 而且不報錯。**只開目標專案（必要時重開 Capture——只限專門給產生器用、沒有使用者未存工作的那個；先用 `capture_inspect what=summary` 看開著哪些設計並問過使用者，`Stop-Process` 不會問要不要存，不要對使用者正在用的 Capture 下手），每頁 `OPage` 後比對 `GetActivePMDesign` 的路徑，畫完用 `NewWiresIter` 數線（`PlaceWire` 會在 pin 處自動斷線，所以頁上的線數 ≥ 畫的條數）。
- ★★★ **左側 pin 不要接 `OFFPAGELEFT-R`。**它跟 `-L` 一樣畫 `<<`，只是 hot spot 在尾端：接在左側 pin 上變成「線接在尾巴、箭頭朝外」，跟右側（線接尖端、箭頭朝 pin）不對稱；而且它存的 Name 位置是 **(-77,6)**（相對於符號 location），短名字會離 off-page 符號約 0.7 吋、壓到旁邊的功能文字。使用者看 PDF 一眼就問「那側的接點是不是用反了」，**pstswp / netrev 完全抓不到**（電氣上是通的）。左側改用 `OFFPAGELEFT-L` + `SetMirror 1`，放在 (x-10, y-10)，hot spot 正好落在 (x,y)；**鏡像不會搬 Name**（還在 (12,5) ＝ 線的那一側），要自己 `SetLocation (-(3+名字寬), 5)`。`SetRotation 2` 一樣：hot spot 會移、文字不轉。
- ★★ **`VCC_BAR` 的 Name 在橫槓正上方 (0,-10)。**接在水平 stub 末端時，標籤剛好落在上一列（20 單位 pitch）的線、off-page 或名字上；改 stub 長度沒有用（上一列整排都被佔滿）。水平 pin 把 Name 搬到橫槓旁（左側 `(-2-名字寬, 2)`、右側 `(22, 2)`），標籤夾在上一列和自己的線中間，相鄰 pin 也不用錯開。另外 `GND` 符號從 hot spot 往下垂約 17 單位：下一支 pin 的 `VCC_BAR` 電源符號放在同一個 x 會畫進它裡面，那一支的 stub 要拉長（實作用 80）。
- ★★ **`PlaceNetAlias x y name` 的字從 (x,y) 開始往右寫，(x,y) 必須在線上。**放在 stub 中點時，左側 pin 的名字往右跑進 pin number（畫出來像 `DCDC_SW3`、`VDD_SDIO26`）。左側改放在 stub 外端 +4 DB 單位（`PlaceNetAlias` 座標 +0.04 吋），stub 長度至少「名字寬 + 8 DB 單位」；右側與垂直 stub 放中點沒問題。
- ★★ **垂直 pin（直立電阻的下端等）接 off-page：先往旁邊拐 30 單位再放 off-page 符號。**不拐的話 `<<` 橫掛在直線末端，功能文字還會留在 pin 的高度、跟 off-page 符號不同高。拐出去之後文字 y 對齊 off-page 符號，並檢查文字有沒有超出功能框。
- ★★ **殺掉 Capture 重開會跳 `Capture has detected projects that were not properly closed. They will be automatically re-loaded.`（確定／取消）。**產生器流程要按**取消**：按確定會把上一版同名頁的專案全部載回來，直接踩上面 `OPage` 那條。`caparray` / `winread` 寫按確定，是「把上次開著的專案重新開回來」的情境（載回的是上次存檔的狀態，沒存的頁不會回來），兩者不衝突，按之前先想清楚要哪一種。⚠ `tools/capwatch.ps1 -Mode auto` 對這個框按的是確定（id 1）：產生器重開 Capture 時不要用 `-Mode auto` 在背景跑它（預設的 report 只記錄、不按），否則它會搶先按下確定，把舊專案載回來。上次沒正常結束也會跳 `Capture Custom Launch`，照 `newdesign` 按 No。
- ★★ **`pstswp` 把沒接的 pin 和設了 no-connect 的 pin 都放進一條叫 `'NC'` 的 net（`C_SIGNAL='NC'`）**，使用者既有專案的 pstxnet.dat 也一樣，是常態；netlist 驗收要把 NC pin 算進 `NC`，「整頁 pin 都在 NC」就是那頁沒線。
- ★★ **graphic box / comment text 的 rect 是頁面絕對座標，location 參數被忽略。**給 rect (0,0,400,350) + location (50,50)，畫在 (0,0)。
- ★★ **單位混用**：頁面尺寸 mil、物件 1/100 吋、user action 英吋。title block 放 (7700,7300) 會跑到頁外 77 吋（A0 橫式換成 DB 單位頁寬只有 4681）。A0 橫式的 title block 放在 `(頁寬/10 - 400, 頁高/10 - 130)`，落在右下角、離頁框約 0.4 吋（TitleBlock0 是 360x90，右下角在 `(頁寬/10 - 40, 頁高/10 - 40)`；頁寬、頁高以 mil 計）。
- ★★ **hot spot 與內建零件 pin 座標要讀回，不要算。**17.2 capsym 量到：`OFFPAGELEFT-L` +(0,10)、`OFFPAGELEFT-R` +(10,10)、`GND` +(10,0)、`VCC_BAR` +(10,10)、`PORTLEFT-L` +(0,10)、`PORTRIGHT-R` +(30,10)。內建零件（原點為符號原點）：`R` 1@(10,-10) 2@(10,40)；`CAP NP` 1@(10,-10) 2@(10,20)；`CAPACITOR POL` 1@(10,-10) 2@(10,30)；`INDUCTOR` 1@(0,-10) 2@(0,50)；`LED` ANODE#2@(-10,10) CATHODE#1@(50,10)；`SW TACT-SPST-C` 1@(0,30) 2@(30,30)；`DIODE ZENER` ANODE#2@(-10,10) CATHODE#1@(40,10)；`HEADER 6` 1..6@(50,20..70)；`HEADER 10X2` 奇數@(70,20..110) 偶數@(-30,20..110)；`CONNECTOR COAX` A#1@(50,10) B#2@(-30,10)（`DIODE ZENER`、`HEADER 6`、`CONNECTOR COAX` 這三項補自同一份 live, 2026-12-01 的量測，原本漏列）。旋轉後（`CAP NP` rot=1：(10,-10)→(-10,10)、(10,20)→(20,10)）不是一般旋轉公式能直接套的，放完一律讀回。
- ★ **pstswp 會改寫它拿到的 DSN。**跑 pstswp 的包裝會先把 .DSN 複製到工作資料夾，跑完之後那份複本的雜湊就跟來源不同了（連續兩版都是這樣），所以不要直接對來源 .DSN 跑。要證明某份 netlist 出自哪一版 DSN，不能拿工作資料夾裡的複本比雜湊：把來源 DSN 再複製到一個新的工作資料夾，對那份新複本跑 pstswp，再比 net。（live, 2026-12-02）
- ★★ **驗收要看圖，不能只看 netlist。**off-page 接反、標籤互壓、文字離 off-page 符號太遠（使用者回饋「字跑太遠了」）這類問題 pstswp / netrev 都是 0 error。每一版都輸出 PDF（topic `pdfexport`）局部放大檢查。字寬估算：comment 字型約 4 DB 單位/字元，off-page / global 名字約 4.5（大寫、底線）。
- ★ **內建 `HEADER 10X2` / `HEADER 6` 是 0.1" pitch**：每支 pin 掛 off-page 再加名字與功能文字會疊在一起；錯開 stub 長度又讓功能文字離 pin 太遠。改用自建 0.2" pitch 的接頭符號（左奇右偶），footprint 沿用既有的 footprint 庫，並 dump footprint 確認奇偶排列對得上（topic `headless`）。
- ★ **去耦電容的業界畫法（使用者指定）**：`CAP NP` rot=1 橫放、0.2" 一顆往下疊，所有 pin1 在一條 power rail、所有 pin2 在一條 GND rail，各只放一個符號；rail 用「一條」`PlaceWire` 從頭拉到尾穿過每個 pin，GUI 會在 pin 處自動斷線加 junction。`CAP NP` rot=1 原點 (x,y) 的兩腳 = (x-10,y+10)、(x+20,y+10)；`CAPACITOR POL` 腳距 40 對不齊同一組 rail，要另外放。
- ★ **呼叫不存在的方法，錯誤訊息會列出該類別「全部」方法（上萬字元）**：`$lib NewOffPageSymbolsIter` 這種猜名字一錯就灌爆輸出。`catch` 後 `string range $e 0 200`；capsym 沒有分型別的 `NewOffPageSymbolsIter`，通用的 `$lib NewSymbolsIter` 有（依 Cadence 的 Capture Tcl 應用說明與隨附的 Tcl 範例腳本，未 live）；只要確認存在，逐名 `Get*Symbol` 看是不是 `NULL`。
- ★ **從 shell 串接產生器時用 `set -o pipefail`。**`python gen.py A | tail -1 && python gen.py B …` 的 exit code 是 `tail` 的：bridge 沒起來時每一步都「失敗但繼續」，還在設計資料夾留下 .opj；之後的 `Open` 跳出標題 `Capture`、按鈕 `&Archive Project ...` / `&Close` 的框——那是 Capture 的崩潰通知（`This application has quit unexpectedly`，見 `tools/capwatch.ps1`），不是一般提示，bridge 跟著卡住。按 Close，不要按 Archive Project；沒存的東西已經沒了。
