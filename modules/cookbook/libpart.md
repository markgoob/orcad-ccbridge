---
id: libpart
order: 12
kind: cookbook
title: 從零建一顆零件符號進 .OLB（pin / 圖形 / display property / 掛進專案）
summary: 建 library part 的完整路徑，以及三個會「資料對、畫面錯」的靜默雷區
tags: recipe, library, part
---

## Verified

實測通過 (live, 2026-08-06, Capture 17.2 + TEST.opj)：
`CreateLib` → `NewCell` → `NewPart` → `AddPart` → `NewPackage` → `NewDevice` →
4×`NewSymbolPinScalar` → 4×`NewPinNumber` → `NewBox`/`NewArc`/`NewCommentText` →
2×`NewDisplayProp` → `SaveLib` 全部成功；**把 .OLB 關掉重開**再讀回，package 名稱、
reference template、device 的 position↔腳號對應、4 隻 pin 的名稱／型別／start／hotSpot
全部相符。接著 `PlacePart` 到真實頁面上接線，連通性用 net 物件比對驗證通過。

⚠ **沒有驗過的一件事**：`NewArc` 畫出來的弧線**長相**。座標寫進去了、讀得回來，
但 start/end 的順逆時針語義（Capture 的 Y 軸往下，跟 GDI 的 Arc 慣例相反）
沒有人用眼睛確認過。要用 `NewArc` 就準備好第一次可能是鏡像的。

2026-11-17 補記：Code 裡 `NewPinNumber` 那一行改成 `[DboTclHelper_sMakeInt $pos]`（原因見坑）。改過的整段 Code
已在 live 重跑（Capture 17.2-2016；只把 .OLB 路徑換到另一個沒有舊 .OLB 的資料夾，用 `source -encoding utf-8` 載入）：
回傳 `ok`；另開私有 session 從磁碟重讀這個 .OLB，device 腳數 4、position↔腳號 `0=3 1=1 2=4 3=2`，跟範例一致。
這次只讀回 device 腳數與 position↔腳號；其餘（package 名稱、reference template、pin 名稱／型別／座標、圖形、
display property、後面 `PlacePart` 接線）沒有重驗，仍以 2026-08-06 為準。
Code 開頭「檔案已存在就停」的檢查不在那次跑過的內容裡；`CreateLib` 回 `NULL` 或空字串就停的檢查也不在，
它只在 tclsh 用替身測過。什麼情況下 `CreateLib` 會回 `NULL` 沒有量過，資料夾不存在時會怎樣也沒有量過，所以跑之前先確認資料夾在。

## Signatures

- DboSession_CreateLib self Name status
- $lib NewCell name status                       # -> DboCell
- $lib NewPart name status                       # -> DboLibPart，命名慣例 `<PKG>.Normal`
- $cell AddPart part
- $lib NewPackage name status                    # -> DboPackage
- $pkg NewDevice designator position cell status # ★ position 是純 int，不是 int&
- $pkg SetReferenceTemplate cstr / SetDesignator cstr / SetPCBFootprint cstr
- $part SetPackagePtr pkg / SetCellPtr cell / SetReference cstr / SetPartValue cstr
- $part SetPinNamesAreVisible 0|1 / SetPinNumbersAreVisible 0|1
- $part NewSymbolPinScalar status name type start hotPoint   # 建立順序 = pin position 0,1,2…
- $dev NewPinNumber numberCStr [DboTclHelper_sMakeInt position]   # ★ position 用 sMakeInt（2026-11-17 改，見下方坑）；NewDevice 才是純 int
- $part NewBox status upperLeft lowerRight
- $part NewArc status boundingBoxCRect start end
- $part NewCommentText status text rectBound location font
- $part NewDisplayProp status name location rotation font color   # 繼承自 DboSymbol
- $lib GetDefaultFont nFontType status  # PARTREFERENCE=2 PARTVALUE=9 COMMENT=13
- $sess MarkAllLibForSave lib ; $sess SaveLib lib

## Code

````tcl
# 建一顆 4-pad 三端子電容 TRI_CAP。座標單位 1/100 吋，Y 軸往下。
# 本體 (0,0)-(80,60)；左側 OUT/IN，右側 G_2/G_1；pin 長 10。
# 給 caparray／mixarray 的 TRI 型別用時，存成 bridge 資料夾裡的 TRI_CAP.OLB
# （caparray 與 mixarray 也可以用 tricaplib 參數指定別的路徑）；package 名稱要是 TRI_CAP。
# 這段建出的腳位是 y=20（OUT、G_2）與 y=40（IN、G_1），右側上方是 G_2。tricap 記的 10/30
# 是後來改過的符號；自己照這段建的，以這裡的座標為準。兩支產生器的軌兩種都蓋得到。
set OLB {<work>/TRI_CAP.OLB}                ;# 還不存在的新檔，不要填既有的零件庫；資料夾要先建好
if {[file exists $OLB]} { return "already exists, nothing created: $OLB" }
set S  [DboTclHelper_sCreateSession]        ;# 私有 session：不動 GUI
set ST [DboState]
set LIB [DboSession_CreateLib $S [DboTclHelper_sMakeCString $OLB] $ST]
if {$LIB eq "" || $LIB eq "NULL"} {         ;# 什麼情況會回 NULL 沒有量過；對 NULL 呼叫方法會讓 Capture 當掉
    delete_DboSession $S ; $ST -delete
    DboTclHelper_sReleaseAllCreatedPtrs
    return "CreateLib failed, stopped: $OLB"
}

set CELL [$LIB NewCell [DboTclHelper_sMakeCString {TRI_CAP}] $ST]
set PART [$LIB NewPart [DboTclHelper_sMakeCString {TRI_CAP.Normal}] $ST]
$CELL AddPart $PART
set PKG  [$LIB NewPackage [DboTclHelper_sMakeCString {TRI_CAP}] $ST]
set DEV  [$PKG NewDevice [DboTclHelper_sMakeCString {}] 0 $CELL $ST]   ;# ★ 0 是純 int

$PART SetPackagePtr $PKG
$PART SetCellPtr    $CELL
$PART SetReference  [DboTclHelper_sMakeCString {C}]
$PART SetPartValue  [DboTclHelper_sMakeCString {4.7u}]
$PART SetPinNamesAreVisible   1
$PART SetPinNumbersAreVisible 1
$PKG  SetReferenceTemplate [DboTclHelper_sMakeCString {C}]
$PKG  SetDesignator        [DboTclHelper_sMakeCString {C}]

# pin：start = 本體邊緣，hotSpot = 外側接點。建立順序決定 position 0,1,2,3
foreach {nm sx sy hx hy} {
    OUT   0 20  -10 20
    IN    0 40  -10 40
    G_2  80 20   90 20
    G_1  80 40   90 40
} {
    $PART NewSymbolPinScalar $ST [DboTclHelper_sMakeCString $nm] $::DboValue_PAS \
        [DboTclHelper_sMakeCPoint $sx $sy] [DboTclHelper_sMakeCPoint $hx $hy]
}
# 腳號掛在 DEVICE 上，用 position 對應（position 0 的那隻腳叫 "3"）
foreach {num pos} {3 0   1 1   4 2   2 3} {
    $DEV NewPinNumber [DboTclHelper_sMakeCString $num] [DboTclHelper_sMakeInt $pos]
}

# 圖形
$PART NewBox $ST [DboTclHelper_sMakeCPoint 0 0] [DboTclHelper_sMakeCPoint 80 60]
$PART NewArc $ST [DboTclHelper_sMakeCRect 25 45 55 75] \
      [DboTclHelper_sMakeCPoint 55 60] [DboTclHelper_sMakeCPoint 25 60]
set fC [$LIB GetDefaultFont $::DboLib_DEFAULT_FONT_COMMENT $ST]
$PART NewCommentText $ST [DboTclHelper_sMakeCString {Tri_Cap}] \
      [DboTclHelper_sMakeCRect 22 4 62 16] [DboTclHelper_sMakeCPoint 22 4] $fC

# ★★ display property：不建，refdes / value 讀得到但畫面上一個字都沒有
set fR [$LIB GetDefaultFont $::DboLib_DEFAULT_FONT_PARTREFERENCE $ST]
set fV [$LIB GetDefaultFont $::DboLib_DEFAULT_FONT_PARTVALUE     $ST]
$PART NewDisplayProp $ST [DboTclHelper_sMakeCString {Part Reference}] \
      [DboTclHelper_sMakeCPoint 0 -14] $::DboValue_NOROTATION $fR $::DboValue_DEFAULT_OBJECT_COLOR
$PART NewDisplayProp $ST [DboTclHelper_sMakeCString {Value}] \
      [DboTclHelper_sMakeCPoint 100 15] $::DboValue_NOROTATION $fV $::DboValue_DEFAULT_OBJECT_COLOR

$PART MarkModified ; $PKG MarkModified ; $CELL MarkModified
$S MarkAllLibForSave $LIB
$S SaveLib $LIB
$S RemoveLib $LIB ; delete_DboSession $S ; $ST -delete
DboTclHelper_sReleaseAllCreatedPtrs
# ok 只代表沒有丟出 Tcl 錯誤；SaveLib 回的狀態沒有檢查。使用前另開私有 session
# 重讀這個 .OLB，核對四個腳號。
return ok
````

## Gotchas

- ★★★ **不建 display property，零件放到圖上就是「沒有字」的一顆方塊 —— 而資料庫讀起來完全正常。**
  live 2026-08-06 踩到：`GetReference`／`GetReferenceDesignator`／`GetEffectivePropStringValue {Part Reference}`
  三個都正確回 `C101`，使用者在畫面上卻看不到任何編號。原因是 library part 上沒有
  `Part Reference` / `Value` 這兩個 `DboDisplayProp`。**這是本檔案最該記住的形狀**：
  又一次「讀得到 ≠ 看得到」，而且所有程式化驗證都會給你綠燈。
- ★★★ **display property 是「擺放當下」從零件庫複製的，事後修零件庫救不了已經放下去的實例。**
  同一天實測：補完 .OLB 再存檔，已經在頁面上的那幾顆**完全沒有變化**。已放的要自己補
  `$partInst NewDisplayProp …`（座標是**相對符號原點**的小偏移，不是頁面絕對座標，見下面「instance 的 display property 座標」那條）。
  兩邊都要修，否則不是舊的沒字就是新的沒字。
- ★★ **display property 的位置要配合列距算，不然會跟隔壁列疊在一起。**
  第一版把 Reference 放 `(0,-14)`、Value 放 `(0,66)`，列距 80 → 第 r 列的 Value 落在
  `266+80r`，第 r+1 列的 Reference 也在 `266+80r`，**同一點**。本體 60 高、列距 80，
  中間只有 0.2 吋，容得下一行字而已。解法是把 Value 移到符號右側 `(100,15)`。
- ★★★ **讀零件庫請用「私有 session」，不要對 live GUI session 的 lib 物件手寫走訪。**
  2026-08-06 一天崩潰三次，共同形狀就是後者。對照組非常清楚：
  **私有 session**（`DboTclHelper_sCreateSession` → `GetLib` → `NewPackagesIter`）
  同一天掃過**幾十個 .olb、上萬個 package**，零崩潰；
  而把同一組 `NewPackagesIter` 用在 **`$liveSession GetOpenLib`** 拿到的物件上，當場閃退。
  推測是 GUI 正持有那個 lib 的內部狀態（它同時開在 Part Editor / 專案樹裡），
  但**原因未證實** —— 能證實的是這個相關性，以及私有 session 那條路的大樣本安全紀錄。
  實務規則：**要幾何就讀磁碟上的 .OLB（私有 session）**；
  live session 只用來拿 `GetPackage`（依名稱單點查詢，今天多次成功）與寫入。
  ⚠ 私有 session 讀的是**磁碟版本**，GUI 裡未存檔的修改看不到 —— 讀之前先確認對方存過檔。
- ★★★ **「唯讀」不等於「安全」：2026-08-06 一支純 getter 的盤點腳本把 Capture 打掛了（第二次）。**
  那一批一次引入了四個沒驗過的東西：`$symbol GetBoundingBox $st` 之後接
  `DboTclHelper_sGetCRectTopLeft`、`DboDisplayProp_sGetValue $dp $st`、
  以及對頁面上**全部數百顆** instance 逐一呼叫 `GetSourceLibName` / `GetContentsViewName`。
  **兇手沒有被指認出來** —— 因為四個一起上，崩潰之後沒有任何資訊可以區分。
  這跟同一天早先那次（`NewVectorsIter` 配 `IterDefs_ALL`）是**同一個形狀**：
  把數個未驗證的 typed 存取器塞進一個大迴圈。
  **規則：一次只引入一個沒驗過的呼叫，先在「一個」物件上試出結果，確認之後才放進迴圈。**
  `catch` 擋得住 Tcl error，擋不住壞指標 —— 崩潰不是 error，是 process 沒了。
- ★★★ **`SaveLib` 會把「這段期間 GUI 裡發生的任何編輯」一起寫進磁碟 —— 包括你不知道的那些。**
  live 2026-08-06 實際損壞過一次：符號建好、讀回驗證正確（`G_2` start `(80,20)` hot `(90,20)`）；
  中途使用者在 Part Editor 開過這顆零件；稍後我為了補 display property 呼叫 `SaveLib`，
  **把期間被拖動的兩隻 G 腳一併存進 .OLB** —— 兩隻腳的 x 變成 0，正好疊在 `OUT`/`IN` 上，
  畫面上四隻腳擠成兩隻。**規則：`SaveLib` 之前一定要重新讀一次幾何並比對期望值，不符就不要存。**
  這條比「建立時驗證過」重要得多 —— 建立當下的驗證只證明那一刻是對的。
- ★★★ **在 GUI 雙擊圖上的零件，打開的是「設計快取」那一份，不是 .OLB。**
  live 2026-08-06 量到的真實分歧 —— 使用者在 Part Editor 裡把符號修好、存檔、
  畫面上完全正確，但 `.OLB` **一個位元都沒變**：
  `.OLB` 的 `G_2` 還是 start `(0,20)` hot `(10,20)`，
  而 `.DSN` 快取裡是 start `(70,20)` hot `(80,20)`；連 display property 都不同
  （`.OLB` 是 `(0,-14)`/`(100,15)`，快取是 `(1,-11)`/`(5,63)`）。
  **後果**：畫面看起來全好，但下一次從零件庫 `PlacePart` 會把壞版本帶回來。
  診斷法：比 `$partInst GetDefiningPart $st` 的 pin 座標 vs `$lib GetPackage → NewPartsIter`
  的 pin 座標，不一致就是這個狀況。要同步回零件庫得走 GUI（Design Cache 的
  Update/Export to Library），**Dbo* 這一層沒有安全的圖形寫入路徑** —— 本體矩形與弧線
  只能靠 `NewVectorsIter` 讀寫，那條路 2026-08-06 弄掛 Capture 兩次，不要碰。
- ★★★ **instance 的 display property 座標是「相對符號原點」，不是頁面絕對座標。**
  live 2026-08-06 用三顆位置完全不同、畫面確定正常的既有零件量出來，
  `Part Reference` 儲存值**都是 `(29,0)`**：
  三顆分別在頁面的不同角落，彼此相差好幾吋。
  所以 `$partInst NewDisplayProp` / `$dp SetLocation` 要給的是**跟零件庫同一個座標系**的小偏移，
  給 `(instX+dx, instY+dy)` 會把文字丟到十幾吋外。⚠ 我第一次就是這樣寫錯的。
  這跟 net symbol 的 hot spot 是同一族陷阱：**座標的參考原點要量，不要用猜的。**
- ★★★ **設計裡有一份 CACHE 副本，修 .OLB 不會修好已經放下去的零件。**
  `$partInst GetDefiningPart $st` 拿到的是 **.DSN 內部快取的 `DboLibPart`**，
  跟 .OLB 裡那顆是兩個物件。上面那次損壞兩邊都要修：修 .OLB 讓之後擺放正確，
  修 cache 讓「已經在圖上」的那些正確。修法一樣（`$pin SetStartPoint` / `SetHotSpot`），
  改完給 instance 補 `SetBoundingBoxDirty 1` + `MarkModified` 才會重畫。
  這跟 display property 是同一個形狀：**凡是「擺放當下複製」的東西，改源頭都救不了已放的。**
- ★★ **`NewDevice` 的 position 是純 `int`。** 給 `DboTclHelper_sMakeInt` 會得到
  `TypeError in method 'DboPackage_NewDevice', argument 3 of type 'int'`。
  同一份手冊把它標成 `int &`，別信手冊，用 `capture_api` 讀本 build 的 arity。
- ★★ **`NewPinNumber` 的 position 要用 `DboTclHelper_sMakeInt`，跟 `NewDevice` 剛好相反。**
  以下是另一支多腳連接器腳本的觀察，不是本檔 4 腳 TRI_CAP 的 Code（本檔 Code 的讀回見 Verified 的 2026-11-17 補記）：
  2026-11-17（Capture 17.2-2016，私有 session、新建 .OLB）那支腳本第一次呼叫
  `$dev NewPinNumber [DboTclHelper_sMakeCString A1] $pos`（`$pos` 是用 `set` 設的 0，純 int）就回
  `No matching function for overloaded 'DboDevice_NewPinNumber'`，device 腳數仍是 0；
  同一個 device 改成 `[DboTclHelper_sMakeInt 0]` 立刻成功，其餘腳位也全部成功，
  `GetPinNumber`（position 用純 int 讀）讀回的腳號跟寫入時的 position 一一對應（第一排 A1 起、第二排 B1 起）。
  Cadence 的 Capture Tcl 參考文件裡的範例本身也是先 `DboTclHelper_sMakeInt` 再傳。
  本檔 2026-08-06 的 Code／Signatures 寫的是純 int，但當時沒有留下呼叫原文，無法確認實際跑的是哪一種 ——
  兩份紀錄並存，純 int 什麼時候會被接受**沒有查明，也不再用失敗呼叫去探**。
  結論：**`NewPinNumber` 一律給 sMakeInt；這條只限 `NewPinNumber`，`NewDevice` 的 position 仍是純 int**（見上一條），
  兩個相鄰呼叫型別相反，照抄時最容易套錯。
- ★★ **pin 幾何：`start` 是本體邊緣、`hotSpot` 是外側接點，Y 軸往下。**
  出廠的 `CAPACITOR FEED` 是這樣：左腳 start `(0,10)` hot `(-10,10)`、右腳 start `(20,10)`
  hot `(30,10)`、下腳 start `(10,20)` hot `(10,30)`。要接線的是 **hotSpot**。
- ★★ **pin 的建立順序就是 pin position（0,1,2,…），腳號是另外掛在 DEVICE 上的。**
  `$dev NewPinNumber [DboTclHelper_sMakeCString 3] [DboTclHelper_sMakeInt 0]` 表示「position 0 那隻腳叫 3」。所以腳名與腳號可以完全脫鉤 ——
  這正是做 IN/OUT/G_1/G_2 這種非數字腳名時要的。讀回來用 `$dev GetPinCount $st` +
  `$dev GetPinNumber $position $cstrOut`。
  ⚠ 目前每次都是照 position 0,1,2… 的順序呼叫 `NewPinNumber`；不照順序時 position 參數會不會照給的值生效沒有驗過 ——
  照順序呼叫，或事後用 `GetPinNumber` 逐一讀回比對。
- ★ **pin type 是數字常數**：`DboValue_PAS=4`、`DBO_IN=0`、`IO=1`、`DBO_OUT=2`、`OC=3`、
  `HIZ=5`、`OE=6`、`POWER=7`。出廠電容類零件全部是 4 (PASSIVE)。
- ★ **`sMakeCRect` 只收 0 / 1 / 4 個參數**（2 或 3 個會 `No matching function`）；
  `sMakeCPoint` 收 0～3 個。CRect 沒有 `sGetCRectLeft` 這種存取子，只有
  `sGetCRectTopLeft` / `sGetCRectBottomRight`。
- ★ **所有 `sGet*` 便利存取器都要帶 status**（`DboSymbolPin_sGetPinName $pin $st`），
  而且傳回的是 **CString handle**，要再 `DboTclHelper_sGetConstCharPtr` 才是文字。
  少帶 status 會得到 `Wrong number of arguments : … obj status`。
- ★ **instance 上沒有 `SetPCBFootprint`**（那是 `DboPackage` 與 `DboPlacedInst` 的方法，
  而 `PlacePart` 產生的物件走不到）。實例的 footprint 要用
  `$inst SetUserPropStringValue [cstr {PCB Footprint}] [cstr {C0402}]`，
  讀回用 `$inst GetEffectivePropStringValue [cstr {PCB Footprint}] $out`。
- ★ **把 .OLB 掛進 PCB 專案沒有 API**，只能改 `.opj`，而且順序是
  先存檔並備份 `.opj` → 由人在 GUI 用 File > Close Project 關掉，並用 `capture_inspect what=summary` 確認它已經不是開著的設計（`CloseProject()` 可能只關頁面，見 topic `newdesign`）→ 改檔 → `Open {…\x.opj}`（Capture 關專案時會用自己的模型重寫 .opj）。
  **語法陷阱**：`.olb` 那筆要跟 `(Folder "Library")` **同層**、放在 `.dsn` 之後，
  靠 `(Type "Schematic Library")` 分類；巢狀寫進 `(Folder "Library" …)`（pspice template
  的寫法）在 PCB 專案會**不報錯也不顯示**，下次關檔就被清掉。權威範例是 Cadence 自己的
  `C:\Cadence\SPB_17.2\tools\capture\library\capsym.opj`。驗證要看 Capture 重寫後的檔案，
  不是自己寫進去的那份。
- ★ **`COrSpecificProjectManagerWrapper_*`（含 `SetFiles2Folder`）只對 PSpice 專案初始化。**
  PCB 專案下 `GetProjectType` 回 -1、`GetFilesFromFolder` 一律回空字串 —— 那個空字串
  不是「資料夾是空的」，是「這組 API 在這種專案下沒有上下文」。
- ★ 出廠零件庫裡的穿心／三端子電容只有 `Discrete.olb` 的 **`CAPACITOR FEED`**（3 腳，
  左1/右3/下2）與 `PassiveFilter.olb` 的 `EMIFILTER-ECT` / `EMIFILTER/SM` / `DIGNSFILTER`
  （3 腳，refdes 前綴是 `L`）。掃過幾十個 .olb、上萬個 package，**沒有**任何
  4-pad、接地在右側、腳名 IN/OUT/G_1/G_2 的版本 —— 需要就得自己建。
- ★★ **內建符號的腳號跟 footprint 的極性慣例不一定一致，netlist 驗收抓不到**（pstswp / netrev 只比腳號；live, 2026-12-01，17.2 Discrete.olb）：`LED` 是 CATHODE=1 / ANODE=2，`DIODE SCHOTTKY` 是 ANODE=1，`DIODE` / `DIODE TS` / `DIODE ZENER` 是 CATHODE=1，`MOSFET P/N` 是 G=1 / D=2 / S=3（SOT-23 MOSFET 常見 G=1 / S=2 / D=3）。某個庫的 `led0603` 是 pin1「+」，接內建 `LED` 會反向。有極性的件一律 dump footprint 的 silk 極性標記去對 symbol（作法見 `headless`），對不上就自建符號或換 footprint。
- ★ **內建 `HEADER 10X2` / `HEADER 6` 是 0.1" pitch**，每支 pin 都要接 off-page 加功能文字時會疊在一起（live, 2026-12-01）。自建 0.2" pitch 的接頭符號（`CONN_2X10`：左欄奇數 1..19、右欄偶數 2..20），footprint 照用原本的；建完 dump footprint 確認實體也是奇數一排、偶數一排。
- ★ **存改過的 .OLB 會留下 `<name>_0.OBK`（改之前的 OLB）**，跟存 DSN 留 `_0.DBK` 一樣（見 `pagedelete`）。它是修改前的舊版，先留著：重開新存的 .OLB 確認沒問題，再由使用者決定要不要清。（live, 2026-11-17）
