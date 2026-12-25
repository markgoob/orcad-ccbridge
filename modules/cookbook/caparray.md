---
id: caparray
order: 11
kind: cookbook
title: 整頁去耦電容陣列（NewPage + NewPlacedInst ×N + Port/Global + PlaceWire 接線）
summary: 建一頁整排水平去耦電容（範例為 5 欄 × 30 列）：DB 路徑放件、user-action 路徑接線，兩層各做各的；spec 第 6 欄型別 CAP／TRI／RES（對地電阻）
tags: recipe
---

## Verified

實測通過 (live, 2026-08-03, Capture 17.2, TEST.opj)：本 recipe 全流程跑過兩次（Power 1 = VDD_CORE/0.22U、Power 2 = VDD_IO/0.01U），每次整頁全部落位、SetReference/SetPartValue/SetPCBFootprint 零失敗，capture_netparts 讀回每頁電源 net 與 VSS 上的 parts 數都等於放置數，兩頁的 refdes 全設計唯一。同一天也實測了兩種會**讓 Capture 整個 crash**（不是卡住，是 process 消失）的寫法，見坑 1、坑 2。整套流程已包成 `::ccbp::caparray`（capbridge_caparray.tcl，同日 live 驗證：各種 validation abort、雙 net 混 value 同頁、超過一頁容量自動溢出成兩頁、DeletePage 清理，全部量過）。⚠ 那次跑的手寫流程是先建頁再開零件庫；下面 Code 第 3 部分寫成先檢查檔案、先開庫才建頁，這個順序沒有在真機跑過。2026-12-23 又驗過兩件事（live，17.2，測試設計）：`::ccbp::clearpages` 不帶 `expect`、給空白或給錯都回 `ERR`，一頁都不刪，檔案不變，給對才刪掉全部頁面並存檔；`::ccbp::caparray` 用單欄的小規格跑過，從磁碟重讀，零件與線都在檔案裡。

## Signatures

- $schematic NewPage status nameCStr                          # 回 DboPage
- $session GetLib pathCStr status                             # 開 .olb，路徑當名字
- $lib GetPackage nameCStr status                             # 直查，不用 iterator
- $page NewPlacedInst status nameC pkgNameC part device loc rot   # rot=1 → 橫放
- $inst SetReference refC / SetPartValue valC / SetPCBFootprint fpC
- $lib GetPortSymbol nameC status / GetGlobalSymbol nameC status
- $page NewPort status nameC portSym loc                      # port 名 = net 名
- $page NewGlobal status nameC gndSym loc                     # global 名 = net 名
- $page SetPageWidth mils / SetPageHeight mils                # ★ 新頁預設 1100x850！
- $page AddJunctionToWire point status                        # (point, status) 這個順序
- $session MarkAllLibForSave design ; $session SaveDesign design
- OPage SCHEMATIC1 {Power 1}                                  # user action：開頁+作用 view
- PlaceWire x1 y1 x2 y2  /  PlaceText x1 y1 x2 y2 txt        # INCHES
- $sch DeletePage pageHandle / RemovePage pageHandle          # (self, pPage)，arity error 試出來的
- source capbridge_caparray.tcl ; ::ccbp::caparray $spec ?footprint? ?gndnet? ?expect? ?tricaplib?   # 包裝好的一鍵版；expect = 目標設計的完整路徑，省略就不檢查設計
- spec 記錄：{net refdesStart|前綴 qty value ?footprint? ?type?}   # 前綴（如 C）= 自動接號；頁名=net、續頁=net (2)；右上角 value 統計

## Code

````tcl
# 要產生頁面，用包裝好的 ::ccbp::caparray（第 1、2 段）：它在寫入之前先檢查設計、
# 頁名、refdes 與零件庫。第 3 部分只說明它內部怎麼做，不要照抄執行。
# 一次只送一段。每段結尾都有 return，整塊一起送出也只會執行第 1 段（只讀）。

# ---- 第 1 段：載入並看清楚目標，只讀 ----
source {<repo>/capbridge_caparray.tcl}
return "version [::ccbp::version]\nactive  [::ccbp::activedesign]\n[::ccbp::designinfo]"

# ---- 第 2 段：建頁、接線，並且存進那份設計 ----
# 先複製一份 .DSN；人確認過第 1 段的 active 是目標設計、spec 也對了才送。
# 裝了多個 Capture 版本時，送之前先照 topic mixnet 第 1 段讀 ::ccbp::libDir 與
# $::ccbp::LIBWHY，確認零件庫是正在用的那一版。
# 最後一個參數 expect 照抄 active 那一行（/ 與 \ 視為不同），設計不同就回 ERR，不動手。
return [::ccbp::caparray {
    {VDD_CORE C 150 0.22u}
} C0201 VSS {<work>\MY_DESIGN.DSN}]
# 回覆最後一行 RESULT 要 fail=0 而且 warn=0 才算完成，見坑。

# =====================================================================
# 第 3 部分：手寫流程，說明用，不要執行。它不檢查作用中的是哪一份設計、
# 有沒有同名頁、refdes 有沒有重複，也不看 SaveDesign 的結果。
# =====================================================================
return "illustration only: use ::ccbp::caparray"

# 這段手寫範例的佈局（DB 單位 = 1/100"）：5 欄 × 30 列，每 10 列空一段。
# ::ccbp::caparray 的格局不同，見坑裡的「欄優先建法」。
#   欄 c：power rail x=50+200c，ground rail x=該欄+30
#   列 r：y = 140 + 20r + 20*(r/10)
#   CAP NP rot=1（橫放）在 origin(ox,oy) 的兩腳 hot spot：
#     pin1 = (ox-10, oy+10) 接 power，pin2 = (ox+20, oy+10) 接 ground
#   → origin = (railX+10, railY-10) 兩腳就正好落在兩條 rail 上
set sess $::DboSession_s_pDboSession
DboSession -this $sess
set st [DboState]
set des ""
if {![catch {set d [$sess GetActiveDesign]}] && $d ne "NULL" && $d ne ""} { set des $d }
if {$des eq "" || $des eq "NULL"} { catch {set des [GetActivePMDesign]} }
set sch [$des GetRootSchematic $st]

# 開庫全部放在建頁之前，而且先確認檔案存在：
# GetLib 收到不存在的路徑會讓 Capture 卡住後結束（見 topic lib）
set olbD {<install>/tools/capture/library/Discrete.olb}
set olbC {<install>/tools/capture/library/capsym.olb}
foreach f [list $olbD $olbC] { if {![file isfile $f]} { error "not found: $f" } }
set lib [$sess GetLib [DboTclHelper_sMakeCString $olbD] $st]
set pkg [$lib GetPackage [DboTclHelper_sMakeCString {CAP NP}] $st]
set it [$pkg NewPartsIter $st]
set part [$it NextPart $st]
delete_DboPackagePartsIter $it
set it [$pkg NewDevicesIter $st]
set dev [$it NextDevice $st]
delete_DboPackageDevicesIter $it
# net symbol：名字就是 net 名。GND_EARTH hot spot = origin+(20,0)（頂端中央）
set symLib [$sess GetLib [DboTclHelper_sMakeCString $olbC] $st]
set portSym [$symLib GetPortSymbol   [DboTclHelper_sMakeCString {PORTRIGHT-R}] $st]
set gndSym  [$symLib GetGlobalSymbol [DboTclHelper_sMakeCString {GND_EARTH}]  $st]
foreach o [list $lib $pkg $part $dev $symLib $portSym $gndSym] {
    if {$o eq "" || $o eq "NULL"} { error "library, package or symbol not available" }
}

set pg [$sch NewPage $st [DboTclHelper_sMakeCString {Power 1}]]
$pg SetPageWidth 33110 ; $pg SetPageHeight 23386  ;# ★ A1 橫式；不設就是 1.1"x0.85"

set valC [DboTclHelper_sMakeCString {0.22u}]
set fpC  [DboTclHelper_sMakeCString {C0201}]
set pkgC [DboTclHelper_sMakeCString {CAP NP}]
for {set r 0} {$r < 30} {incr r} {
    set y [expr {140 + 20*$r + 20*($r/10)}]
    for {set c 0} {$c < 5} {incr c} {
        set ref "C[expr {$r*5 + $c + 1}]"          ;# row-major：跨欄遞增
        set loc [DboTclHelper_sMakeCPoint [expr {50+200*$c+10}] [expr {$y-10}]]
        set inst [$pg NewPlacedInst $st \
            [DboTclHelper_sMakeCString $ref] $pkgC $part $dev $loc 1]
        $inst SetReference [DboTclHelper_sMakeCString $ref]
        $inst SetPartValue $valC
        $inst SetPCBFootprint $fpC
        $inst MarkModified
    }
}

$pg NewPort $st [DboTclHelper_sMakeCString {VDD_CORE}] $portSym \
    [DboTclHelper_sMakeCPoint 20 100]        ;# PORTRIGHT-R hot = origin+(30,10)
set gndC [DboTclHelper_sMakeCString {VSS}]
for {set c 0} {$c < 5} {incr c} {
    $pg NewGlobal $st $gndC $gndSym \
        [DboTclHelper_sMakeCPoint [expr {50+200*$c+10}] 790]
}
$pg MarkModified
$sess MarkAllLibForSave $des
$sess SaveDesign $des
$st -delete
DboTclHelper_sReleaseAllCreatedPtrs          ;# 只在最後一次，見坑 2

# ---- 接線走 user-action 層（INCHES）。它畫在專案管理員作用中的那份設計上 ----
OPage SCHEMATIC1 {Power 1}                    ;# 開頁 + IsSchematicViewActive=1
PlaceWire 0.50 1.10 8.50 1.10                 ;# 頂端 power 幹線
foreach xl {0.50 2.50 4.50 6.50 8.50} { PlaceWire $xl 1.10 $xl 7.60 }
foreach xg {0.80 2.80 4.80 6.80 8.80} { PlaceWire $xg 1.40 $xg 7.90 }
PlaceText 0.50 0.35 2.00 0.50 {Power 1}
PlaceText 0.50 0.60 2.00 0.75 {VDD_CORE}
PlaceText 0.50 0.85 2.00 1.00 {1.0V 3A}
# 存檔後用 capture_netparts page=... footprint=... 驗證兩條 net 的 parts 數都等於放置數
````

## Gotchas

- ★★★ **crash 實錄 1：同一個 iterator handle 呼叫兩次 typed destructor = double-free，Capture 直接消失**（live, 2026-08-03，ConnectionResetError，process 沒了）。`catch` 擋不住 C++ 層的 crash。每個 `New*Iter` 配**恰好一次** destructor，用完就 `unset` 變數。
- ★★★ **crash 實錄 2：`DboTclHelper_sDeleteCPoint` 手動釋放過的東西，再被 `sReleaseAllCreatedPtrs` 掃一次 = double-free，一樣直接 crash**（live, 2026-08-03）。兩種釋放方式**只能選一種**：迴圈很多次就全部不手動釋放、最後一次 `sReleaseAllCreatedPtrs`；要手動釋放就不要再呼叫 bulk release。
- ★★★ **`NewWireScalar` 只畫幾何、不建 connectivity**（live, 2026-08-03：DB wire 全部 net 為空、所有 pin 都 unconnected；PAGE1 上 PlaceWire 畫的 wire 有 net）。要 netlist 正確，**接線一定走 `PlaceWire`**（user action、吃 inches）。PlaceWire 會自動在每個 pin 接觸點斷線（十來條線變成數百段）＋自動加 junction，是 connectivity 有算的直接證據。
- ★★ **`NewPage` 出來的頁預設 1100×850 mils（1.1"×0.85"），不是 A size**。內容放在頁界外時 ZoomAll/Zoom 看起來「完全沒反應」，畫面停在左上角一小塊 —— 看起來像 view 壞掉，其實是頁太小。`SetPageWidth`/`SetPageHeight`（單位 **mils**，跟座標的 1/100" 差 10 倍）設對後 ZoomAll 立刻正常。本工作流程的標準畫布 = **A1 橫式 33110×23386**（2026-08-03 定案；同日已把既有頁面就地改成 A1 並 live 驗證讀回）。
- ★★ crash 後重啟 Capture：連續兩個 recovery dialog（「projects not properly closed…will be re-loaded」按 確定(id=1)；`ORCAP-1680` 問要不要存 → 先問使用者：「否」（id 7）保住磁碟上的版本、放棄復原的內容，「是」（id 6）把復原的狀態寫回 .DSN；那次按的是否）。**重載進來的是上次存檔的狀態，沒存的頁就沒了** —— 所以每完成一段就 `SaveDesign`。
- ★★ `GetLib` 簽名是 `(pathCStr, status)`，名字就是完整路徑。**session 的 `NewLibsIter` 在剛重啟、還沒開過 lib 時是空的** —— 列舉不到不代表拿不到，直接 `GetLib` 就會載入。`GetPackage`/`GetPortSymbol`/`GetGlobalSymbol` 都是直查，不用掃 iterator。
- ★ `NewPlacedInst` 的 rot 參數：`1` = 90°（CAP NP 變橫放，refdes/value 文字仍水平）。回來的 handle 直接 `SetReference`/`SetPartValue`/`SetPCBFootprint`（三個都在 handle 上以 method 形式存在；`info commands` 查不到 `DboPlacedInst_SetReference` 這種 flat 拼法，那不是不存在的證據）。
- ★ `NewPort`/`NewGlobal` 的第一個 CString 參數**就是 net 名**；symbol 用 `GetPortSymbol {PORTRIGHT-R}`、`GetGlobalSymbol {GND_EARTH}` 拿。symbol 名拼錯只是回 NULL，不彈 dialog（跟 PlacePart 拼錯 device 名會彈 ORCAP-1687 不同）。hot spot 各 symbol 不同（PORTRIGHT-R = origin+(30,10)、GND_EARTH = origin+(20,0)），先放一顆量 `GetOffsetHotSpot` 再算 origin，不要用猜的。
- ★ `AddJunctionToWire` 的順序是 `(point, status)` —— 跟大多數 `(status, ...)` 開頭的 New* 相反，live 用 arity error 試出來的。（PlaceWire 路徑其實會自動補 junction，只有純 DB 接線才需要它。）
- ★ 同一設計已有同名頁時 `NewPage {Power 1}` 不會擋你 —— 會生出第二個「Power 1」。建頁前先 `capture_inspect what=pages` 查重。
- refdes 跨頁必須唯一：第二頁接著第一頁的最後一號起編，收尾用 iterator 掃全設計驗證 unique（連 PAGE1 原有的零件一起掃，NONE duplicated）。
- `OPage SCHEMATIC1 {頁名}` 一個 call 同時做到「開頁 + 變成 active MDI child」，比 gui topic 的 WM_MDIACTIVATE 四步簡單得多；但 view 已開又被外力弄糊時，直接對 MDI child 送 WM_CLOSE 關掉再 OPage 重開最乾淨（設計要先存）。
- **包裝版 `::ccbp::caparray`（capbridge_caparray.tcl）**：spec = `{net refdesStart qty value ?footprint? ?type?}` 列表，同 net 多筆共頁、一頁放滿 15 欄就自動溢出到「net (2)」續頁（每頁都放同名 Port —— 同名 port 本來就是同一條 net，跨頁就這樣接起來）；畫布 **A1 橫式**（SetPageWidth 33110 / SetPageHeight 23386；2026-08-03 定案，原為 A4 11693×8268）。所有檢查（格式、spec 內重號、對 root schematic 全部頁面的 refdes 重號、要建的頁和現有頁的頁名衝突，含溢出頁）都在**第一個寫入之前**跑完，任何一項失敗就整批 ABORT 不動設計。⚠ 頁名檢查有兩種情況抓不到：網名剛好像 `VDD (2)` 這種溢出頁名稱時，兩個要建的頁互相同名不會被發現；摘要頁的續頁 `SUMMARY (2)`、`SUMMARY (3)`… 沒有檢查。refdes 只掃 root schematic，其他 schematic 裡的重號不會被發現。每頁放完零件先存一次、拉完線再存一次（本頁兩次 crash 的教訓）。零件放完那次存檔成功之後才當掉，最多丟當頁的線；在那之前當掉，當頁的零件也會不見。
- **編排規則（2026-08-03 定案，照此維持）**：(1) **頁名 = Net 名**，溢出續頁 = 「`Net (2)`」「`Net (3)`」…，讓 Project Manager 樹一眼看出每頁是哪條電源、第幾頁；(2) **每頁右上角放該頁的 Value 統計** —— value、footprint、型別都相同的合成一行 `value (footprint) xN (C首-C尾)`（A1 格局下 PlaceText 於 x=29.20，y 從 0.35 每行 +0.25），這兩點都要保留。溢出頁的統計只列**該頁**的範圍，不是整條 net 的總量。
- **A1 格局**：每頁 15 欄，欄距 2.0"（第 15 欄 ground rail x=28.8"）。一欄的列數看型別：`CAP` 60 列、`RES` 60 列、`TRI` 24 列，整頁都是 `CAP` 時就是 15 × 60。`CAP` 與 `RES` 列距 0.2"、每 10 列一個間隔，`TRI` 列距 0.8"。`CAP` 的 60 列是 `::ccbp::VERSION` 14 起的上限，之前是 90 列。✅ **live 量測 2026-08-05，用的是當時的舊規則**（一欄 90 列；單一 footprint 的 net 逐列編號，混用 footprint 的才逐欄填，現在一律逐欄填，見下面「欄優先建法」）：清空全部頁面後從零重建四個 net —— 三個 net 各一頁，第四個 net 混兩種 footprint，也是單頁（C0201 與 C0402 各占幾欄）；netparts 每組 footprint×value 全中，refdes 從 C1 起連號、全設計零重零缺。空設計（0 頁）下 NewPage→OPage→PlaceWire 全流程照常動作。
- **不同 footprint 換欄**：spec 第 5 欄可指定該筆的 footprint（省略 = 呼叫時給的預設 footprint，再省略就是 C0201）。footprint 改變就換新欄，value 或型別改變也一樣，一欄只會有一種組合。live 量測（2026-08-03，當時是 5×30 的舊格局，而且 value 改變還不會換欄）：一條 net 三組（C0201 一組、C0402 兩種 value）跨好幾頁，中間有一頁沒放滿，正是 footprint 換欄的證據；netparts 讀回三組數量全中、同 net 跨頁。（那幾頁隨後刪除，待新格局重建。）
- **refdes 可只給前綴**（如 `C`）：自動從 root schematic 裡該前綴的最大號 +1 起編（其他 schematic 不掃，那裡有更大的號碼就可能重號），同前綴多筆 auto 會接續不重疊；但不會避開同一份 spec 裡明確指定的號碼，撞號就整批 `ABORT`。欄位前後空白自動 trim。live 2026-08-03：只給前綴的一筆（形如 `{VDD_IO C <qty> 0.22u}`）在已用到 C300 的設計上自動從 C301 接續編號、超過一頁就溢出成兩頁，全部讀回同一 net，全設計零重號。
- 驗證 script 的坑（這次真踩到）：capture_eval 是 `uplevel #0`，**`array set seen {}` 不會清空上一個 request 留下的同名 global array**（它是 merge 不是 reset），舊資料全變假重號。要用 `array unset seen` 再 `array set seen {}`。這是 basics 坑 7「用穩定前綴、別亂共用 global 變數」的實例。
- ★★★ **刪除「view 還開著」的頁面會讓 Capture 直接當掉（2026-08-05 實測，症狀是清理頁面時閃退）**：`caparray` 內部會 `OPage` 開頁拉線，所以產生完頁面的 view 是開著的；此時直接 `DeletePage`，回覆「deleted N」會正常送出，**接著 Capture 就死了**，跳自己的 `This application has quit unexpectedly`。修法兩層：(1) 呼叫端（外部 GUI 程式）用 Win32 對每個 schematic MDI child 送 WM_CLOSE **並輪詢到真的關完為止**才呼叫 clearpages —— WM_CLOSE 是非同步的，舊版固定 sleep 1.2 秒是 race；(2) `::ccbp::clearpages` 自己先看 `IsSchematicViewActive`，是 1 或查不到答案都回 `ERR` 拒絕執行（要略過這項檢查才把第一個參數 `force` 傳 `1`）。注意第二層只看得到「作用中」的 view，不是所有開著的 view，別當成完整保護。
- **欄優先建法（column build，2026-08-05 定案，取代原本的 row-major）**：一律由上往下填滿一欄再換下一欄，**value、footprint 或型別任一改變就換新欄**，所以一欄永遠只有一種 (value, footprint, 型別)，方便對照。planner 與實際建欄程式是同一套規則（每段 run 各自 `ceil(qty/該型別的列數)` 欄），改一邊一定要改另一邊，否則會少開頁。
- **右上角 legend 數量／範圍的坑**：legend 舊版是走 `cols`（版面順序）統計的，欄拆完之後遍歷順序變成 C1、C16、C31…，**數量是對的但「起訖 refdes」是錯的**（結尾落在遍歷剛好停住的那顆）。改成把該頁的電容**攤平後依 refdes 數字排序**再統計，並多印一行 `TOTAL xN`；程式內另外斷言 `legendTotal == placed`，不一致會在回傳字串加 `⚠` 並印在圖上，不再靜靜給錯數字。
- ★★★ **單一 request 的 sMake* 配置量會把 Capture 撐爆（2026-08-05 實測）**：sMake* 是裸 C++、沒有 GC，本 proc 每顆電容約 3 個配置（CPoint + 名稱 CString + refdes CString）。**約一千顆一個 request 沒事，再多五成放進一個 request 就直接讓 process 消失**（ConnectionReset，不是卡住）。之前同樣的數量能成功，是因為分成兩個 request，各自結尾 release。修法：**每頁做一次 `sReleaseAllCreatedPtrs`**，並在每頁開頭**重新取得**所有 sMake* 配置與「靠傳入 sMake* 取得的 handle」（GetLib/GetPackage/NewPartsIter/NewDevicesIter/GetPortSymbol/GetGlobalSymbol、value 與 footprint 的 CString cache）。`seq` 只存**純字串**，CString 在每頁內才建。修完同一份多筆 spec 單一 request 一次過（跨數頁，零失敗），netparts 每組全中。⚠ 別把那些取得動作再搬回迴圈外 —— 那正是 crash 的成因。⚠ 也別改成「每顆 sDelete」：那跟結尾的 bulk release 併用就是 double free（2026-08-03 的另一次 crash）。二選一，這裡選 per-page bulk。
- ★★★ **回傳字串一律只能用 ASCII（2026-08-05 實測）**：`source` 讀這個檔案時是用**系統碼頁**（例如繁體中文 Windows 上的 Big5）解碼，不是 UTF-8。**註解**用中文沒關係（不會被輸出），但**任何會回傳出去的字串用了非 ASCII 就會變亂碼** —— 當天 `445 行摘要, 版面 5欄x89列` 透過 bridge 回來是 `445 銵æ閬, çé¢ 5甈x89å`。更危險的是**呼叫端會 pattern-match 的標記**：原本用 `⚠⚠` 當「這頁沒畫線」的警示標記，一旦亂碼，呼叫端的比對就永遠不成立，錯誤被安靜吞掉。改用 `[WARN]` 這種純 ASCII 標記。
- ★★ **`OPage` 失敗 = 零件放好了但一條線都沒有**（頁面看起來有東西，實際上完全沒有連線）。原因：`OPage` 作用在 **Project Manager 目前作用中的設計**上，如果目標設計不是那一個，就回 `RuntimeError Page doesn't Exist` —— **即使那一頁真的存在**（2026-08-05 實測：`NewPagesIter` 列得出 `SUMMARY`/`VDD_CORE`，root schematic 也真的叫 `SCHEMATIC1`，OPage 照樣說不存在）。root schematic 改過名也會這樣：頁面建在 root schematic，開頁卻固定用 `SCHEMATIC1`，頁面會存檔但沒有接線。所以 caparray 遇到這個狀況會回 `[WARN] ... NO WIRES were drawn`，呼叫端**必須把它當失敗處理**，不能因為「placed N/N」就當成功。可靠的作法是**產生前先用 File > New > Design 建一個新設計**，PM 焦點自然在它身上。
- **每條 net 的總容值（2026-08-05）**：摘要頁的 net 名稱旁邊直接標 `total = 33u`。去耦電容全部並聯，所以總容值就是各群組 `容值 x 數量` 相加；單位一律先換算成法拉再算，最後才挑「讓數字 >= 1 的最大字首」印回去（p→n→u→m→F），例如 1000 顆 1n 會進位成 `1u`、1000 顆 1u 進位成 `1m`。⚠ **解析不出來的值會被計數並標記，絕不當成 0 併進總和** —— 少算一部分卻印出一個看起來權威的數字，比不印還糟；有這種情況會在該行後面加 `[WARN] N group(s) with unreadable value NOT counted`。這幾個純 Tcl 函式（`::ccbp::_parseFarads` / `_fmtFarads`）有離線測試 `mock/caparray_math_test.py`。
- ★ **純 Tcl 的東西可以完全離線測**：`tkinter.Tcl()` 就是一個現成的 Tcl 直譯器，`source` 進來直接呼叫即可，**不必開 Capture、不必裝 tclsh**。本檔的 proc body 在被呼叫前不會求值，所以整個檔案 source 進去也不會碰到 `Dbo*`。這讓這類函式**每次都測得到**，而不是「剛好有 live session 時才測」。
- ⚠ 但要知道這個測試**測不到什麼**：它用 `source -encoding utf-8` 讀檔，解碼是**正確的**，所以**抓不到上面那條 codepage 亂碼問題**——測試環境比正式環境仁慈。那個缺口由同一支測試裡的**靜態掃描**補上（掃「非註解行是否含有非 ASCII 位元組」，直接讀 bytes 不解碼，這樣連檔案本身編碼壞掉都能乾淨回報）。已用注入一行中文字串做過反向驗證：會正確指出行號並 FAIL。
- ⚠ 浮點數不能用字串比對：`0.22 * 1e-6` 是 `2.1999999999999998e-07`，那是**正確**的值，錯的是斷言方式。容值比較要用相對誤差，只有**格式化後的字串**才該精確比對。
- **SUMMARY 摘要頁（第一頁，2026-08-05 加入）**：樹狀列出 `net → footprint → value xN (C起~C迄)`，refdes 範圍取自實際編號；同一組 (footprint,value) 若分散在不相鄰的群組，會分別列出區間而不是合併成會誤導的 min~max。版面容量是**從頁面尺寸算出來的**，不是猜的：`欄數 = (頁寬 - 邊界) / 6.20"`、`列數 = (頁高 - 邊界) / 0.25"`，A1 下是 5 欄 × 89 列 = 445 行/頁，超過就開 `SUMMARY (2)`；每一行寫入前還會再檢查一次是否落在紙張內，被裁掉的行數會明確回報。實測超過一頁容量的摘要分成兩頁、零裁切。
- **外部 GUI 用戶端的版本契約**：檔案開頭有 `set ::ccbp::VERSION <n>`，用戶端每次操作前比對「檔案裡的版本」與「Capture 內 `::ccbp::version` 回的版本」，沒載入就 `source`、不同就重 `source`、一樣就跳過，部署後再讀一次確認生效。**改了本檔的行為就要把 VERSION 加一**，否則 Capture 會沿用舊的排版規則而且完全沒有徵兆。對外的三個入口是 `::ccbp::caparray`（建圖）、`::ccbp::designinfo`（唯讀狀態）、`::ccbp::clearpages`（刪頁）。`designinfo` 沒有參數；另外兩個收 `expect`（目標設計的完整路徑，照 `::ccbp::activedesign` 回的寫），和作用中的設計不同就不動手。`caparray` 可以省略 `expect`，省略就不檢查；`clearpages` 不行，見下一條。
- ★★★ **`::ccbp::clearpages <force> <expect>` 會刪掉那份設計 root schematic 的全部頁面，並直接存回原檔，不會先備份。** 動手前自己複製一份 .DSN。`expect` 是必填（`::ccbp::VERSION` 16 起）：沒帶或給空字串就回 `ERR`，一頁都不刪。所以還在用 `clearpages` 或 `clearpages 1` 的舊用戶端，載入 16 之後會收到 `ERR`，不會刪頁，要先改成帶 `expect` 才能用。列頁時走訪沒有正常結束，或讀不到走訪狀態，也回 `ERR`，一頁都不刪。`force` 為 `1` 只略過 view 檢查，不略過 `expect`。
- ★★ **`caparray` 的回覆要看最後一行 `RESULT placed=<n> saved=<n> warn=<n> fail=<n>`，`fail=0` 而且 `warn=0` 才算完成。** 零件沒放上去、線沒接上都只計入 `warn`，所以 `fail=0` 的頁仍可能缺零件或缺線；建頁、開頁或存檔失敗，Port／Global 沒放上去，設定 refdes／value／footprint 或頁面大小失敗，以及 `RES` 的零件取不到，才計入 `fail`。`ABORT` 與 `ERR` 的回覆沒有這一行，代表寫入之前就停了。`clearpages` 的最後一行是 `RESULT deleted=<n> fail=<n> saved=<0|1>`。
- **輪詢型用戶端要跟 bridge 的單執行緒相處**：bridge 一次只接一個請求，第二個可能回 `capbridge: BUSY`，也可能等不到回覆（前一個還在跑、事件迴圈沒有轉動時）。收到 `BUSY` 代表一個字都沒被 evaluate，重送是安全的；等不到回覆不能這樣判斷，見 topic `traps`。做「每 N 秒更新狀態」的 UI 時，輪詢與長時間的建圖**必須共用一把鎖**，而且輪詢要用**零等待取鎖、搶不到就跳過這一輪**——排隊的輪詢正好會在建圖途中打到 bridge，害使用者的建圖收到 BUSY。輪詢也要放在背景執行緒，否則 Capture 卡住時 3 秒的 ping timeout 會一起凍住視窗。
- ⚠ **讀不到 comment graphic 的文字內容（已知缺口，別再花時間）**：`$page NewCommentGraphicsIter` 拿得到物件，但 `GetName` 回的是 instance id（形如 `I123456`）不是文字。往下走 `GetDefiningGraphicObject` 得到 `DboGraphicObject`（有 `NewVectorsIter`，簽名是 `(status, mode)` 不是只有 status），再 `NextVector` 拿到的物件也沒有 `GetText`/`GetString`。2026-08-05 追到這裡放棄。**驗證 legend 請改用程式內的斷言**（`legendTotal == placed`，不符會把 `⚠` 印在圖上並回報），或直接看畫面，不要再嘗試從資料庫讀回文字。
- 刪頁：`$sch DeletePage $pageHandle`（live 2026-08-03，(self,pPage) 簽名用無參數 arity error 讀出來的）。刪之前先把該頁的 MDI view 從行程外 WM_CLOSE 掉 —— 對開著 view 的頁做 DeletePage 沒試過，不要當第一個試的人。
- ★★★ **上一條「對開著 view 的頁做 DeletePage 沒試過」已經有人試了，而且這條坑成立**（live 2026-09-01，一份數十頁真實設計的複本）：用**已修好 CString 紀律**的腳本，`OPage` 把一頁開起來（`IsSchematicViewActive=1`）再對那一頁 `DeletePage` → 回 `OK=1`、request 正常返回 → **然後 Capture 就死了**。這是對 2026-08-05 這條坑的獨立確認。⚠ 但同一天也證明了另一件事：**把頁面視窗全部關掉之後，Dbo 層批次刪頁是完全可用的** —— 除了保留頁全部刪掉、走訪正常、存檔重讀後保留頁的 parts/wires 與原檔逐頁相同。所以正確的說法不是「不要用 DeletePage」，而是「先關乾淨視窗再刪」。⚠⚠ 還有一個**跟刪頁無關**、但會讓人把崩潰誤診到 DeletePage 頭上的坑：手寫腳本呼叫 `DboTclHelper_sDeleteCString` 會讓之後任何 `sReleaseAllCreatedPtrs` double free，而 `capture_inspect` 每次都呼叫它。完整流程、工具與兩個坑的分辨方式，見 topic **pagedelete**。
- **spec 的第 6 欄是型別（`::ccbp::VERSION` 10 起）：`CAP`（預設）、`TRI`（4 pad 穿心，需要使用者自備的穿心符號：程式庫路徑是 `::ccbp::caparray` 的 `tricaplib` 參數，省略時找 bridge 資料夾裡的 `TRI_CAP.OLB`，裡面要有名為 `TRI_CAP` 的 package；本專案不附這個程式庫，建法見 `libpart`）、`RES`（15 起，對地電阻）。** 其他值整份 ABORT（`type must be CAP, TRI or RES`），第一次寫入之前。型別不同、value 或 footprint 不同都換新欄，所以電阻永遠自成一欄，與同一電源的電容共用「每頁 15 欄、滿了續 `Net (2)`」。
- **`RES` = Discrete.olb 的 `R`，接在該電源 net 與地網路之間（Capture 17.2 實測，2026-11-17）：** package `R` 一個 part、一個 device；rot 1 放，原點 `(50+200c+10, y-10)` 與 CAP 相同，但腳位是 pin1 = 原點+(-10,+10)（電源軌）、pin2 = 原點+(+40,+10)，所以**軌距 `_railGapFor RES` = 50**（CAP 是 30），接地符號 x = `50+200c+gap-20`、y = 最後一列 y + 30，導線的垂直幾何與 CAP 完全相同。`_rowsFor RES` = 60、`_rowYFor RES` 同 CAP 公式（相鄰列的 Reference／Value 文字不重疊，但 Value 文字會橫過接地軌，純外觀）。`SetReference`、`SetPartValue`、`SetPCBFootprint` 對 `R` 都直接成功。
- **`RES` 的程式庫探測：** spec 含 RES 時，第一次寫入之前探 `GetPackage {R}` → `NewPartsIter` 取到 part → `NewDevicesIter` 取到 device，任一步取不到就 `ABORT (design untouched): package 'R' (part/device) not usable in <dir>/Discrete.olb`；spec 沒有 RES 就完全不碰 `R`。每個有 RES 欄的頁面開頭**重新取得** package／part／device（`sReleaseAllCreatedPtrs` 之後舊 handle 作廢，與 CAP NP 同一條紀律）；頁中途取不到不是 ABORT（設計裡已經有頁了），而是計入 `fail=` 的執行失敗，該頁的電阻不放、各算一筆 `fails`。
- **`RES` 與 SUMMARY 頁：** 每個電源的 `total =` 只加總 CAP 與 TRI（**依型別判斷，不是依解析成功與否**：電阻值有些會被讀成「法拉」——`1M` 讀成 1 mF、純數字 `100` 讀成 100 F——有些讀不出來，如 `10K`，但不論讀不讀得出來，電阻都因型別被排除）；`unreadable value NOT counted` 的警告也只算 CAP／TRI；沒有任何 CAP／TRI 群組的電源只印電源名稱、沒有 `total =`。樹狀行與頁面右上 legend 的電阻加 ` RES` 標記（比照 ` TRI`），legend 的 `TOTAL` 仍是全部零件。頁首 `SUMMARY  (N nets, M caps)` 在有電阻時變成 `SUMMARY  (N nets, M caps, K resistors)`（M 只算電容）；有電阻的電源，多頁回覆行是 `<net>: total N parts across N pages`，沒有電阻時仍是 `... caps across ...`。
- ⚠ **兩條要配合 `multipage` 一起讀（live, 2026-12-01，17.2，數頁的 A0 設計）。**(1) 上面「`NewWireScalar` 只畫幾何、不建 connectivity」是**存檔前**在 live session 量的；單頁設計存檔重開後 pstswp 反而連得上，但**多頁**設計的 DB wire 會讓 pstswp 整頁掉件 —— 結論不變，接線一律 `PlaceWire`。(2) 「projects not properly closed」按確定是把上次開著的專案重新開回來的情境（載回的是上次存檔的狀態，見上面 crash 後重啟那條）；跑產生器、而上一版同名頁的專案還在清單裡時要按**取消**，不然 `OPage` 會開到舊專案的同名頁，`PlaceWire` 畫錯 design 而且不報錯。
