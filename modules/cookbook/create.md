---
id: create
order: 06
kind: cookbook
title: 純資料庫路徑建 design（不碰 GUI、不彈 dialog）
summary: 純資料庫路徑建 design（不碰 GUI、不彈 dialog）
tags: recipe
---

## Verified

實測通過 (live, 2026-07-31): CreateDesign → GetRootSchematic → NewPage → NewWireScalar ×3 → NewWiresIter 讀回座標完全一致。那次只在記憶體裡建，沒有存檔。下面 Code 的兩段在 2026-12-23 照原樣跑過（live，17.2，只換掉路徑）：第 1 段只檢查，不建立東西；第 2 段建檔並存檔；檔案已存在時再送第 1 段會拒絕；GUI 裡開著的設計沒有被動到。存出來的檔沒有另外重開讀回

## Signatures

- DboTclHelper_sCreateSession
- DboSession_CreateDesign self status Name RootName   # ← live 實際簽名
- $design GetRootSchematic status
- $schematic NewPage status nameCStr
- $page NewWireScalar status p1 p2
- $session MarkAllLibForSave $design ; $session SaveDesign $design   # 都回 DboState，OK 要是 1
- $session RemoveDesign $design ; delete_DboSession $session

## Code

````tcl
# 建一份全新的設計檔：一頁、兩條線。只用私有 session，不碰 GUI 裡開著的設計。
# 分兩段，一次只送一段。每段結尾都有 return，整塊一起送出也只會執行第 1 段。

# ---- 第 1 段：檢查，什麼都不建立 ----
set ::mk_dsn {<work>/SCRATCH.DSN}           ;# 換成還不存在的新路徑，不要填既有的設計
proc ::mk_check {dsn} {
    if {![file isdirectory [file dirname $dsn]]} { error "folder not found: [file dirname $dsn]" }
    foreach f [list $dsn ${dsn}lck] {
        if {[file exists $f]} { error "already exists: $f" }
    }
    return "ok, segment 2 will create $dsn"
}
return [::mk_check $::mk_dsn]

# ---- 第 2 段：建檔並存檔。人確認過第 1 段印出的路徑才送 ----
proc ::mk_design {dsn} {
    ::mk_check $dsn
    set S  [DboTclHelper_sCreateSession]
    set ST [DboState]
    set D  NULL
    set rc [catch {
        set D [DboSession_CreateDesign $S $ST [DboTclHelper_sMakeCString $dsn] \
                   [DboTclHelper_sMakeCString {SCHEMATIC1}]]
        if {$D eq "NULL"} { error "CreateDesign returned NULL" }
        set SCH [$D GetRootSchematic $ST]
        if {$SCH eq "NULL"} { error "GetRootSchematic returned NULL" }
        set PG [$SCH NewPage $ST [DboTclHelper_sMakeCString {PAGE1}]]
        if {$PG eq "NULL"} { error "NewPage returned NULL" }
        # 這兩條線在 NewPage 的預設頁（1100×850 mil）之外，只示範呼叫；要在畫面上
        # 看得到，先用 SetPageWidth／SetPageHeight 把頁面放大，見坑
        foreach {x1 y1 x2 y2} {100 100 500 100  500 100 500 400} {
            # CPoint 不要逐一 sDeleteCPoint：最後的 sReleaseAllCreatedPtrs 會再釋放一次
            set w [$PG NewWireScalar $ST [DboTclHelper_sMakeCPoint $x1 $y1] \
                       [DboTclHelper_sMakeCPoint $x2 $y2]]
            if {$w eq "NULL"} { error "NewWireScalar returned NULL" }
        }
        set wires [$PG GetWireCount $ST]
        $PG MarkModified
        if {[[$S MarkAllLibForSave $D] OK] != 1} { error "MarkAllLibForSave failed" }
        if {[[$S SaveDesign $D] OK] != 1} { error "SaveDesign failed" }
    } msg]
    # 成功、失敗都照這個順序收掉
    if {$D ne "NULL"} { catch {$S RemoveDesign $D} }
    delete_DboSession $S
    $ST -delete
    DboTclHelper_sReleaseAllCreatedPtrs
    if {$rc} { error "$msg (design not completed; $dsn or ${dsn}lck may be left behind)" }
    return "saved $dsn, wires=$wires"
}
return [::mk_design $::mk_dsn]
````

## Gotchas

- ★★★ **CPoint 與 CString 不要逐一用 `sDeleteCPoint`／`sDeleteCString` 釋放。**手動釋放過的東西，再被 `DboTclHelper_sReleaseAllCreatedPtrs` 掃一次就是 double free，Capture 直接消失（live, 2026-08-03，見 `caparray`）；而 `capture_inspect` 每次收尾都會呼叫它，中間隔幾個 request 都一樣。全部留給最後那一次 `sReleaseAllCreatedPtrs`。它釋放的是整個 interpreter 的配置，別的腳本跨 request 留著的 CString、CPoint 也會失效。
- ★ `DboSession_CreateDesign` 是 **overload set**（3 種簽名）。live 實際可用的是 `(self, status, Name, RootName)`；Cadence 的 Capture Tcl 應用說明還列了 `(Name, status)`。用 `capture_api` 看全部。
- ★ `CreateDesign` **一被呼叫就立刻**在磁碟寫出 `.DSNlck` 鎖檔，還沒存檔就會有。
- ★ page 的內部單位是 **100 per inch**，資料庫路徑（`NewWireScalar` 等）收的就是這個單位。⚠ **user-action 路徑不是** —— `PlaceWire` 收的是 inch。live, 2026-08-01：`PlaceWire 4.00 1.00 6.00 1.00` 讀回 `x1=400 y1=100 x2=600 y2=100`。兩條路混用差 100 倍，見 topic `useraction`。
- `GetStartPoint`/`GetEndPoint`/`GetLocation` 是**回傳** CPoint（給 status），不是 OUT-parameter style —— 跟大多數 API 相反。
- 很多看起來沒參數的 getter 其實要 status：`GetPageCount status`、`GetWireCount status`、`IsModified status`。
- ★★★ **多頁設計不要用這條的 `NewWireScalar` 接線（live, 2026-12-01，17.2）。**一份數頁 A0 設計的每一條 DB wire 在 GUI 開頁時都噴 `Page Read Error: Wire read failure`，自動修正後存檔，`pstswp` 仍對某幾頁丟 `SPCODD-53` / `SPCODD-228`，那幾頁的零件整個從 netlist 消失。單頁小測試存檔重開後反而連線正確，所以「單頁 OK」不能外推。這條 recipe 的 CreateDesign / NewPage 照用；零件、off-page、global、文字用 DB 建（作法見 `multipage`），線改走 `PlaceWire`。
- ★★ **`SetPageWidth` / `SetPageHeight` 吃 mil，其他座標是 1/100 吋**（A0 橫式 = 46811 x 33110 mil，換成 DB 單位頁寬只有 4681）。混用的結果是東西落在頁外：title block 放 (7700,7300) 會在 77 吋外。`NewPage` 的預設頁很小，見 `caparray`。
- ★ **私有 session 建的頁，GUI 第一次開時可能噴 `Page Read Error` + `INFO(ORDBDLL-1191) Page … has database errors; autocorrection in progress`**（live, 2026-12-01，頁上有 DB wire 時）。單頁小測試（7 條線）的處理：GUI 裡逐頁 `OPage` → `Menu "File::Save"`，再把 .DSN 複製成新檔名、配一份新的 .opj 重開，Session Log 就不再噴錯。⚠ Session Log 乾淨不代表 netlist 對，最後一律跑 `pstswp` 驗收；這個流程只在單頁驗過，多頁設計的 DB wire 見上面「多頁設計不要用這條的 `NewWireScalar` 接線」那條，線改走 `PlaceWire`。⚠ 複本跟原設計頁名相同，`Open` 之後 active PM design 可能變成複本，接著的 `OPage` / `PlaceWire` 會畫進複本而且不報錯（見 `useraction`），所以這個檢查放在所有頁都畫完、存完之後做。
- ★ **`DboPage SetPageWidth`／`SetPageHeight` 沒有回傳值（void）**；同一段的 `SetPinToPin`、`SetIsMetric`、`SetPageSizeInfo` 在 Capture Tcl 應用說明裡也沒有 `returns DboState`。`DeletePage`、`MarkModified`、`MarkAllLibForSave`、`SaveDesign` 才回 DboState。其他 setter 回不回 status 要逐一查 Capture Tcl 應用說明，不要一律當 status 判斷，沒有回傳的就讀回值確認。（doc／API 索引，2026-10-12；未對真機驗證）
