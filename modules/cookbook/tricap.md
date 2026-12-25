---
id: tricap
order: 15
kind: cookbook
title: 穿心電容並聯陣列（4 pad / 3 net：IN+OUT 上電源、G_1+G_2 下地）
summary: 一欄式擺放、匯流排直接穿過 hotSpot、以 net 物件比對驗證連通性
tags: recipe, placement, array
---

## Verified

實測通過 (live, 2026-08-06, TEST.DSN 裡一頁既有的去耦電容頁)：
10 顆 `TRI_CAP` 以 `PlacePart` 擺成一欄，設好接續既有號段的 refdes、`Value 4.7u`、
`PCB Footprint C0402`，再用 3 條 `PlaceWire` 與 1 個 `PlaceGround` 完成接線。
驗證結果：**40 隻腳空接數 0**；`IN(#1)` 與 `OUT(#3)` 同在電源 net、
`G_1(#2)` 與 `G_2(#4)` 同在接地 net；而且**與頁面上原有的數百顆去耦電容
共用同一個 net 物件**（電源、接地兩個 net id 都 10/10 相符）。

第二輪（符號修正後）重跑並**存檔**：`PartInst` +10、`Wire` +43、
`Global` +1，存檔後再複驗一次仍是 10 顆 / 空接 0 / value+footprint 全對 /
電源 net 10 / 地 net 10。`TEST.DSN` 存檔後變大。

⚠ 「存檔後複驗」驗的是**同一個 session 的記憶體狀態 + 檔案確實被寫出**，
不是關檔重開再讀。要證明落地內容正確，只有 close→reopen→re-read 一途。

⚠ 下面 Code 的分段沒有在真機跑過；擺件與接線的呼叫是當天跑過的那幾行。`::tc_check` 在 2026-12-24 單獨跑過（live，17.2，測試設計）：設計與頁名相符時回 `ok`，頁名不符時報錯；沒有作用中頁面那條路沒有跑過。
那一輪用的符號，腳的 y 偏移是 10／30，和 `libpart` 的 Code 建出來的（20／40）不同。

## Signatures

- PlacePart x y libPath packageName deviceName FALSE   # 吋；deviceName 單 device 是空字串
- PlaceWire x1 y1 x2 y2                                # 吋
- PlaceGround x y libName symbolName GroundName        # 吋，且 x,y 是符號**原點**
- $inst SetReference cstr / SetPartValue cstr
- $inst SetUserPropStringValue [cstr {PCB Footprint}] [cstr {C0402}]
- $inst GetEffectivePropStringValue [cstr {PCB Footprint}] $out
- $pin GetWire status / GetNet status                  # 判斷連通性看這兩個是不是 NULL
- $net GetId status                                    # 比對 net 身分用這個，不要用名稱

## Code

````tcl
# 在作用中的頁面放 10 顆 TRI_CAP 並接線。會改設計，不會存檔。
# 分三段，一次只送一段。每段結尾都有 return，整塊一起送出也只會執行第 1 段（不改設計）。
# 座標都是 2026-08-06 那一頁的，要換成在自己的頁面上量到的值。
#
# 幾何（1/100 吋）：instance 原點 (X,Y)，左腳 x = X-10、右腳 x = X+90。
# 腳的 y 偏移依符號而定，以自己零件庫裡的那一顆為準：
#   照 libpart 的 Code 建的（本體 80x60）：
#     左 (X-10, Y+20) OUT(#3)、(X-10, Y+40) IN(#1)；右 (X+90, Y+20) G_2(#4)、(X+90, Y+40) G_1(#2)
#   2026-08-06 這一輪用的（本體約 80x40）：左右都是 Y+10、Y+30，右側上方是 G_1(#2)
# ★ 動手前先從零件庫量（`DboSymbolPin_sGetHotSpotY`），不要沿用上一版：
#   偏移換了還照舊值畫，匯流排的頭尾就可能漏掉腳。
# 因為同側兩隻腳 x 相同，**一條垂直匯流排直接穿過去就同時接到兩隻腳**，不需要短接線。

# ---- 第 1 段：設定與檢查，不改設計 ----
set ::tc_design {<work>\TEST.DSN}      ;# 要改的設計，完整路徑
set ::tc_page   {PAGE1}                ;# 要改的頁
set ::tc_olb    {<work>/TRI_CAP.OLB}
set ::tc_capsym {<install>/tools/capture/library/capsym.olb}
set ::tc_X    1700     ;# 欄位 x
set ::tc_Y0    200     ;# 第一列 y
set ::tc_PITCH  80     ;# 列距。下限由 display property 決定，不是本體高度：
                       ;# 這一輪的符號 Value 在 (11,44) 往下約到 Y+54，下一列 Reference 在
                       ;# Y+PITCH-11，所以 PITCH 要 > 65。用 20（原本 CAP NP 的列距）會整片疊死
# 注意：::tc_check 結束時會釋放直譯器裡所有 DboTclHelper_sMake* 緩衝區，先前配置的
# 也會失效；要用的字串先解成 Tcl 值。
# 它只比設計與頁名：不同 schematic 有同名頁時分不出來，送第 2 段之前先看頁面視窗標題的
# (SCHEMATIC : 頁名)。
proc ::tc_check {} {
    foreach f [list $::tc_olb $::tc_capsym] {
        if {![file isfile $f]} { error "not found: $f" }
    }
    if {[IsSchematicViewActive] != 1} { error "no schematic view active" }
    set d [GetActivePMDesign]
    if {$d eq "" || $d eq "NULL"} { error "no active design" }
    set pg [GetActivePage]
    if {$pg eq "" || $pg eq "NULL"} { error "no active page" }   ;# 對 NULL 呼叫方法會讓 Capture 當掉
    set b [DboTclHelper_sMakeCString] ; $d GetName $b
    set name [DboTclHelper_sGetConstCharPtr $b]
    set b [DboTclHelper_sMakeCString] ; $pg GetName $b
    set page [DboTclHelper_sGetConstCharPtr $b]
    DboTclHelper_sReleaseAllCreatedPtrs
    if {![string equal -nocase [file normalize $name] [file normalize $::tc_design]]} {
        error "active design is $name, not $::tc_design"
    }
    if {$page ne $::tc_page} { error "active page is $page, not $::tc_page" }
    return "ok: $name / $page"
}
return [::tc_check]

# ---- 第 2 段：擺件（user action 收吋）。人確認過設計、頁面，也確認那一欄是空的才送 ----
::tc_check
for {set ::tc_r 0} {$::tc_r < 10} {incr ::tc_r} {
    PlacePart [format %.2f [expr {$::tc_X/100.0}]] \
        [format %.2f [expr {($::tc_Y0 + $::tc_PITCH*$::tc_r)/100.0}]] \
        $::tc_olb {TRI_CAP} {} {FALSE}
}
return "placed, not saved"
# 接著逐顆設 refdes / value / footprint（DB 層；依 y 排序才對得上編號）
#    找法：抓 page 的 PartInstsIter，過濾 GetLocation 的 x >= 1600
#    $inst SetReference   [DboTclHelper_sMakeCString C101]     ;# 先查設計裡的最大號再接下去
#    $inst SetPartValue   [DboTclHelper_sMakeCString 4.7u]
#    $inst SetUserPropStringValue [DboTclHelper_sMakeCString {PCB Footprint}] [DboTclHelper_sMakeCString {C0402}]

# ---- 第 3 段：接線（user action 收吋）。人確認過第 2 段擺的位置才送 ----
::tc_check
PlaceWire 14.50 1.10 16.90 1.10    ;# 把現有電源軌延伸過來 = 真正的「並聯」
PlaceWire 16.90 1.10 16.90 9.80    ;# 電源匯流排，穿過 20 隻左腳
PlaceWire 17.90 2.00 17.90 10.00   ;# 接地匯流排，穿過 20 隻右腳
# 接地符號：座標是**原點**，GND_EARTH 的 hotSpot 偏移是 (+20, 0)
# 要讓 hotSpot 落在 x=17.90 的匯流排上，原點就放 17.70
PlaceGround 17.70 10.00 $::tc_capsym {GND_EARTH} {VSS}
return "wired, not saved"
# 先照下面的坑驗過連通性，再由人決定要不要存檔。
````

## Gotchas

- ★★★ **驗連通性要比對 net 物件，不要看網路名稱。** 這一輪 10 顆的
  `$net GetName` 全部回**空字串** —— 而它們確實接上了。頁面層的 `DboNet` 常常無名，
  名字是 port / global 在 flat net 那一層給的。正確判準有兩個：
  (a) `GetWire` / `GetNet` 是不是 `NULL`（空接才是 NULL）；
  (b) 要證明「跟某條既有 net 相同」就比 `$net GetId $st`，或直接比 handle 字串。
  只看名稱會得到「10 顆全部沒接上」這個**完全相反**的結論。
- ★★★ **驗證腳本自己會說謊：取參考值與比對寫在同一個迴圈，走訪順序會決定答案。**
  2026-08-06 存檔後複驗回報「電源 net 9/10、地 net 9/10」，看起來像有一顆沒接上 ——
  真相是我把「從某一顆既有電容取參考 net」和「拿參考 net 比對」放進同一趟 `NewPartInstsIter`，
  而**有一顆電容排在那顆參考電容前面**，比對時參考值還是空字串。改成**兩趟**（第一趟只取參考、
  第二趟才比對）立刻回到 10/10。**規則：任何「先找基準、再全體比對」的檢查一律分兩趟走訪。**
  一個會冤枉正確實作的驗證，比沒有驗證更糟 —— 它會讓人去「修」根本沒壞的東西。
- ★★ **`SaveDesign` 回 ok 之後 `IsModified` 仍然是 1；不要拿它當落地證據。**
  2026-08-06 實測：`$sess SaveDesign $design` 回 ok、檔案大小確實變了、
  時間戳更新，但 `$design IsModified $st` 依舊回 1；`multisection` 那幾次存檔後讀到的是 0。這個回傳值的語意本專案沒有驗證過。
  **落地證據請看檔案大小與 mtime**（在 Capture 外面用 PowerShell 讀），
  真要證明內容正確就得 close → reopen → re-read。
- ★★★ **`WireCount` 的增量是「腳真的坐在線上」的獨立證據。** 畫 3 條線，
  `WireCount` 卻多了 42 —— 因為兩條匯流排各被 20 隻腳切成 21 段。
  如果只 +3，就表示線畫在旁邊、沒有切段、也沒有連上。這個數字比任何名稱都誠實。
- ★★ **列距要配合符號大小重算。** 原本那頁 `CAP NP` 的列距是 20（0.2 吋），
  但 `TRI_CAP`（照 `libpart` 建的）本體就 60 高，沿用會整片重疊。用 80，間隙剩 0.2 吋 —— 剛好只夠放**一行**
  display property 文字，所以 Value 要移到符號右側（見 `libpart`）。
- ★★ **同側兩隻腳 x 相同，是這個符號最好用的性質。** 一條垂直匯流排穿過去，
  IN 與 OUT 自動同 net、G_1 與 G_2 自動同 net —— 這正是「穿心電容當旁路電容」要的接法，
  不需要任何短接線。設計符號時把該共接的腳放同一側，後面所有陣列工作都會變簡單。
- ★★ **`PlaceGround` 的 x,y 是符號原點，不是接點。** `GND_EARTH` 的 hotSpot 偏移是
  `(+20, 0)`（`capture_inspect what=ports` 的 `hot_dx/hot_dy` 欄會直接告訴你，不要用猜的）。
  照匯流排座標放 = 看起來貼著線但空接。
- ★★ **兩種「併進既有 net」的機制都成立，而且可以混用。**
  電源側是**實體接觸**（把 y=1.10 的橫軌從 x=14.50 延伸到 16.90）；
  接地側是**同名 global 合併**（新放一個 `VSS` 的 `GND_EARTH`，跟頁上原有的同名 global 合併）。
  兩邊事後比 net id 都跟原有電容相同。
- ★★ **refdes 要自己編，而且要避開既有號段。** `PlacePart` 放出來的是 `C?`。
  先掃一遍現有 refdes 取最大號（例如最大號是 `C100`，就從 `C101` 接下去）；
  依 `GetLocation` 的 y 排序指派，編號才會跟版面順序一致。
  ⚠ 只設 `SetReference` **畫面上還是不會出現號碼** —— 那是 display property 的事，見 `libpart`。
- ★★ **instance 的 footprint 不是 `SetPCBFootprint`。** 那個方法在 `DboPackage` 與
  `DboPlacedInst` 上，`PlacePart` 生出來的物件呼叫會 `Invalid method`。
  用 `SetUserPropStringValue {PCB Footprint} …`，讀回用 `GetEffectivePropStringValue`。
- ★★★ **要撤銷這種批次擺放，不要指望 `Edit > Undo`；用「不存檔關閉」，而且重開後要確認真的還原了。**
  live 2026-08-06：`PlacePart` + 5×`PlaceWire` 之後，Undo（command id **57643**，
  實際查證未 grayed）連送都不改變 `GetPartInstCount` / `GetWireCount`。
  這是那一次的結果，不是通則：`useraction` 記的另一次，同一個 command 救回了三段誤刪的導線。
  那次改用的作法：`CloseProject` → 會跳 `QUESTION(ORCAP-2151): Save changes to …?` → 按**否** →
  `Open {…\x.opj}`。實測完整回到磁碟版本，`.DSN` 時間戳未變。
  ⚠ 按**否**會丟掉這個專案裡所有還沒存的修改，不只是這批擺放：先問過使用者，或先把要留的修改存起來。
  ⚠ `CloseProject` 有時只關頁面，設計仍開著（`newdesign`，live 2026-09-04），那樣重開看到的可能還是改過的那一份。
  重開後先讀回零件清單，確認那批零件已經不在；確認之前不要存檔，不然會把它們寫進磁碟。
- ★★★ **不要用「無參數呼叫、讀 arity 錯誤」去探 user action。** `SelectAll` 與 `Delete`
  的無參數形式**是合法的，會真的執行** —— 2026-08-06 因此刪掉一條線
  （`PlaceWire` 畫完會讓新線保持選取，`Delete` 就把它刪了）。
  這招只對 `Dbo*` 安全（SWIG 會型別檢查）。user action 要查簽名一律用 `capture_doc`。
  安全可探的：`SelectBlock x1 x2 y1 y2 bool`、`SelectObject x y bool`。
- ★ 動手前先量既有版面的佔用範圍（掃 `PartInstsIter` 的 `GetLocation` 取 min/max），
  再挑一塊確定空的 x 區間。本例既有的電容都在 x=1460 以左，所以放在 x=1700 安全。
