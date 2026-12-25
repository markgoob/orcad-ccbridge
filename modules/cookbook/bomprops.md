---
id: bomprops
order: 24
kind: cookbook
title: ★★ 料號進設計：在 szlcsc 查 LCSC 料號、寫成零件 property、從 DSN 匯出 BOM（pstswp 不帶自訂屬性）
summary: szlcsc 搜尋頁用瀏覽器擷取（查詢會送到外部網站，未公開的設計先問使用者）；選料對原廠表、footprint、庫存；LCSC/MPN/Manufacturer/DNP 用 SetEffectivePropStringValue 寫在 placed instance，存檔重開讀得回、之後 GUI 拉線存檔也還在；BOM 從 DSN 讀（平坦設計），多段式零件先合併，再依料號＋footprint＋DNP 分組，另出嘉立創格式
tags: recipe, bom, lcsc, property, write, browser
---

## Verified

實測通過 (live, 2026-12-01): Capture 17.2-2016 S083。(1) 探針設計放兩顆 `R`，在私有 session 對 placed instance `SetEffectivePropStringValue` 寫 `LCSC` / `MPN` / `Manufacturer`，每次回 `OK=1`；`SaveDesign` 後用**新的**私有 session `GetDesignAndSchematics` 開，`GetEffectivePropStringValue` 讀回原值，`NewEffectivePropsIter` 列出的名字含這三個。(2) 一份數頁、約百顆零件的設計寫入料號屬性（有料號的零件各寫三個，不上件的零件寫 `DNP=YES`），經過 GUI `PlaceWire` 與逐頁 `File::Save` 後，從 DSN 複本讀回的全部零件與 spec 0 差異（重做兩次都一樣）。(3) 對同一份設計跑 `pstswp`，pstxprt.dat / pstchip.dat 裡沒有 `LCSC` 也沒有料號字串。(4) 整份 BOM 逐行在 szlcsc.com 用 Claude in Chrome 查料號；之後以原廠 datasheet、footprint dump、szlcsc 庫存逐行驗證，換掉其中幾顆（見坑）。

## Signatures

- `$placedInst SetEffectivePropStringValue nameCStr valueCStr` → DboState（`[$st OK]` 為 1 才算寫入）；之後 `$placedInst MarkModified`
- `$partInst GetEffectivePropStringValue nameCStr outCStr` — 讀回；`Part Reference`、`Value`、`PCB Footprint` 也用同一個方法讀
- `$session GetDesignAndSchematics pathCStr $st` → DboDesign — 私有 session 開既有 .DSN（唯讀用途）
- `$design NewViewsIter $st $::IterDefs_SCHEMATICS` → `$it NextView $st` → `DboViewToDboSchematic $view` → `delete_DboLibViewsIter $it`
- `$schematic NewPagesIter $st` → `NextPage` → `delete_DboSchematicPagesIter`
- `$page NewPartInstsIter $st` → `NextPartInst` → `delete_DboPagePartInstsIter`
- szlcsc 搜尋：`https://so.szlcsc.com/global.html?k=<型號或 C 編號>`（搜 C 編號會直接回那一顆）。⚠ 查詢內容會送到外部網站，見坑

## Code

````tcl
# ⚠ 第 1 段會把型號逐筆送到外部網站：設計還沒公開時，先問過使用者再查。
# ---- 1) 查料號（瀏覽器端 JavaScript，不是 Tcl；用 Claude in Chrome 的 javascript_tool 在搜尋結果頁執行）----
# (() => {
#   const r = document.querySelector('main'); if (!r) return 'not loaded';   // 還沒載完：等 2 秒再跑一次
#   const L = r.innerText.split('\n').map(s => s.trim()).filter(Boolean); const o = [];
#   for (let i = 0; i < L.length; i++) {
#     if (L[i] === '编号' && /^C\d+$/.test(L[i+1] || '')) {
#       let j = i; while (j > 0 && L[j] !== '品牌') j--;
#       const k = L.indexOf('封装', j);
#       o.push({model: L[j-1], brand: L[j+1], pkg: (k > 0 && k < i) ? L[k+1] : '',
#               c: L[i+1], params: L.slice(i+2, i+12).join(' / ')});
#       if (o.length >= 5) break; } }
#   return JSON.stringify(o);          // 只回需要的欄位，見坑
# })()

# ---- 2) 寫屬性（私有 session，放零件之後、存檔之前）----
proc ::cs {s} { DboTclHelper_sMakeCString $s }
proc ::setProp {inst k v} {
    set st [$inst SetEffectivePropStringValue [cs $k] [cs $v]]
    if {[$st OK] != 1} { error "prop $k failed" }
    $inst MarkModified
}
# setProp $inst LCSC C25804; setProp $inst MPN 0603WAF1002T5E; setProp $inst Manufacturer UNI-ROYAL
# 不上件的零件：setProp $inst DNP YES
# ... $page MarkModified; $session MarkAllLibForSave $design; $session SaveDesign $design

# ---- 3) 讀回（對 .DSN 的「複本」，新的私有 session）----
set ST [DboState]
set S  [DboTclHelper_sCreateSession]
set D  [$S GetDesignAndSchematics [cs {<project>/out/bom/MY_DESIGN.DSN}] $ST]
if {$D eq {NULL}} {                 ;# 路徑錯或檔案不在：開不起來回 NULL
    delete_DboSession $S; $ST -delete; DboTclHelper_sReleaseAllCreatedPtrs
    error "cannot open the DSN copy"
}
set out {}
set rc [catch {
set vit [$D NewViewsIter $ST $::IterDefs_SCHEMATICS]
while {1} {
    set v [$vit NextView $ST]; if {$v eq {NULL}} break
    set pit [[DboViewToDboSchematic $v] NewPagesIter $ST]
    while {1} {
        set pg [$pit NextPage $ST]; if {$pg eq {NULL}} break
        set iit [$pg NewPartInstsIter $ST]
        while {1} {
            set pi [$iit NextPartInst $ST]; if {$pi eq {NULL}} break
            set row {}
            foreach k {{Part Reference} Value {PCB Footprint} LCSC MPN Manufacturer DNP} {
                set o [DboTclHelper_sMakeCString]
                $pi GetEffectivePropStringValue [cs $k] $o
                lappend row [DboTclHelper_sGetConstCharPtr $o]
            }
            lappend out [join $row "\t"]
        }
        delete_DboPagePartInstsIter $iit
    }
    delete_DboSchematicPagesIter $pit
}
delete_DboLibViewsIter $vit
} err]
$S RemoveDesign $D; delete_DboSession $S; $ST -delete; DboTclHelper_sReleaseAllCreatedPtrs   ;# 成功、失敗都要清
if {$rc} { error $err }
return [join $out "\n"]
# 之後在外部程式：先把多段式零件併成一顆（見坑），再依 (LCSC, PCB Footprint, DNP) 分組；
# 沒有料號的以 Value 代替 LCSC，PCB Footprint 與 DNP 一樣是分組鍵（不然 0402 與 0603 的 10K 會併成一行）。
# 嘉立創上傳欄位：Comment, Designator, Footprint, LCSC Part #（只放有料號、非 DNP 的列）。
````

## Gotchas

- ★★★ **在外部網站查料，等於把 BOM 告訴別人。**逐行搜尋會把整份設計用的型號送到 szlcsc，瀏覽器有登入帳號時還可能跟那個帳號連在一起。設計還沒公開、或有保密約定時，先問過使用者可不可以查、可以查哪些，再動手；不能外送的料號由使用者自己找。
- ★★★ **`pstswp` 不會把零件的自訂屬性帶進 Allegro netlist**（live, 2026-12-01）：`LCSC`、`MPN`、`Manufacturer` 寫進設計、存檔、重開都讀得到，但 pstxprt.dat / pstchip.dat 裡完全沒有。BOM 要從 .DSN 本身讀（上面第 3 段），不要從 netlist 撈。
- ★★ **寫入路徑可用，而且 GUI 存檔不會洗掉**（live, 2026-12-01）：私有 session 寫在 placed instance 的屬性，經過 GUI 的 `PlaceWire` 與逐頁 `Menu "File::Save"` 之後還在（全部零件的屬性 0 差異）。**測過的順序是：GUI 還沒開這份設計時由私有 session 寫入並存檔，之後 GUI 才開檔拉線存檔。** GUI 已經開著同一份 .DSN 時再由私有 session 寫入，GUI 記憶體裡是舊的那份，之後 GUI 存檔可能把新屬性蓋掉；這個情況沒有測，寫入前先在 GUI 關掉那份設計。
- ★★ **讀回時開 .DSN 的複本**：GUI 可能還開著同一份設計；把檔案複製到輸出資料夾，再用新的私有 session `GetDesignAndSchematics` 開複本，讀完 `RemoveDesign`。
- ★★ **從搜尋頁只取回需要的欄位**（型號、品牌、封裝、C 編號、參數），用 `JSON.stringify(物件)` 回傳，欄位分得清楚也好解析。不要回傳網址參數、cookie 或整頁內容；瀏覽器工具擋下某個結果時，先看擋的是什麼，不需要的欄位就拿掉。
- ★★ **szlcsc 搜尋結果怎麼判讀**（live, 2026-12-01）：依「品牌 / 封裝 / 编号 C\d+」切欄位最穩；結果出現「型号与搜索内容不一致」代表是模糊匹配到別的型號（例如搜某個電感型號，回的是同系列另一個尺寸的型號），要當成「沒找到」；直接搜 C 編號會回那一顆，可拿來確認；頁面偶爾還沒載完，`main` 是 null，等 2 秒再讀（上面的腳本這時回 `not loaded`；不要退而讀 `document.body`，那樣回的是空陣列，會被當成「查無此料」）。庫存數字大的會縮寫成 `11K+`、`3KK+`（K＝千），只認 `^\d+$` 的解析會把它們當成空白，要另外處理。
- ★★ **找不到料時**：先當成沒找到 → 用料號家族或規格關鍵字再搜（例如「轻触开关 3.9x2.9」）→ 對原廠料表確認 → 還是沒有就讓 `LCSC` 留空。BOM 匯出要把沒有料號、又沒被列為例外（純測試點、未定值的 DNP）的零件列出來，不要默默漏掉。
- ★★ **選料要對原廠表、footprint 與庫存，不能只對 footprint 上的文字**（live, 2026-12-01 驗證）：spec 寫的電感型號在原廠料表裡根本不存在（那個系列沒有這個感值，同感值的是另一個尺寸、同一個 land 的系列）；同一顆料不同包裝字尾庫存差很多（一個字尾只能訂貨，另一個有現貨）；某顆鉭電容只剩個位數庫存，同系列換一個 ESR 字尾就有數百顆；某顆晶片天線在 szlcsc 標「商品已停售」，原廠有接替料號。逐行把封裝尺寸、腳位順序、極性標記對過 footprint dump（作法見 `headless`）。
- ★ **值字串要跟著實際料號改**：選到額定電壓較高的電容（例如 0.1µF 選 50V 的料），schematic 上的 Value 也改成 50V，不然 BOM 的 Comment 跟料號對不上。料號相同、Value 寫法不同的零件（例如 `10K` 與 `10K 1%`）依料號分組時會併成一行，但 Comment 會變成 `10K / 10K 1%`，統一寫法。
- ★ **BOM 依「料號 + footprint + DNP」分組，不要依 Value 分組**：RESET 與 BOOT 兩顆開關 Value 不同但是同一個料號，依 Value 分會變兩行。沒有料號的零件以 Value 代替料號，footprint 與 DNP 仍是分組鍵。
- ★★ **多段式零件每一段都是一個 placed instance，讀回會有多列**：一顆多腳連接器放成四段（作法見 `multisection`），讀回是 `J1-1`…`J1-4` 四列，netlist 裡卻只有一顆 `J1`。照列數計數，BOM 會把它算成四顆。計數前先依不含 section 後綴的編號合併；官方 Tcl 文件把兩者分成 `GetReference`（`J1`）與 `GetReferenceDesignator`（含 section）。上面的設計沒有多段式零件，這個合併沒有實測。（推論，依多段式零件的讀回與 Cadence 的 Capture Tcl 應用說明）
- ★★ **這個讀法只適用平坦設計**：它逐頁走 schematic 的 page，同一份 child schematic 被兩個 hierarchical block 引用時，裡面的零件只會讀到一次，而 refdes 與屬性在階層設計裡是 occurrence 層級的，各 occurrence 的 DNP 也會不見。有 hierarchical block 時要改走 occurrence，這裡沒有寫也沒有測。（推論）
- ★ **DNP 用屬性標，不要只寫在 Value 裡**：`DNP=YES` 讓 BOM 程式可以把它們排除在嘉立創上傳檔之外，又保留在完整 BOM 裡（附料號，日後要上件時可以直接訂）。
