---
id: mixnet
order: 16
kind: cookbook
title: 同一條 net 上放多種電容（欄型分區 + ::ccbt::mixarray）
summary: 不同腳距的零件靠「每欄自己的軌距」共存，再用一條頂端幹線併成同一條 net
tags: recipe, placement, array, mixed
---

## Verified

實測通過 (live, 2026-08-06, Capture 17.2, 以 File > New > Design 新建的設計)，兩次：

1. **手寫版** → 頁 `VDD_MIX`：TRI_CAP(4 pad) 與 CAP NP(2 pin) 各放一批，
   線被自動斷成數百段、**空接腳 0**，而且兩種零件的電源腳都解析到**同一個 net 物件**、
   接地腳也是（以 `$net GetId` 比對，兩種零件全中）。
2. **包裝版 `::ccbt::mixarray`**（`capbridge_tricap.tcl`，VERSION 1）→ 頁 `VDD_MIX2`：
   spec 是一組 TRI 加一組 CAP，全部落位、refdes 接續設計裡既有的最大號、
   3 欄、7 條線被自動斷成數百段、空接 0、兩種零件同 net。
   **expect-design 守衛也實測過**：另一個設計作用中時把 expect 指向 TEST.DSN，
   回 `ABORT` 且**什麼都沒建**。

離線測試 `mock/tricap_test.py`（不需要 Capture）：ASCII 掃描、欄位規劃、列座標、
**每一條 validation ABORT 路徑**，以及在替身上跑的零件庫檢查與存檔結果。

`::ccbt::mixarray` 又在 2026-12-23 跑過（live，17.2，測試設計）：缺零件庫檔時在建頁之前回 `ABORT`，設計不變；
`CAP` 單欄與雙欄都建好，從磁碟重讀存出來的檔，零件與線都在。`TRI` 型別這次沒有測。
⚠ package 或符號缺少時的 `ABORT`，以及 `SAVE FAILED` 這種回覆，仍只有替身證據。
2026-12-24 用 `::ccbt::version` 2 又跑過（live，17.2，測試設計）：上面的結果相同；電源與接地網名空白，或兩者不分大小寫相同，都回 `ABORT`，設計不變。之後加的補零位號處理（C008 之後接 C9、C010 之後接 C11）只用替身測過。

## Signatures

- source {<repo>/capbridge_caparray.tcl} ; source {<repo>/capbridge_tricap.tcl}   # 兩個都要：前者提供 ::ccbp::libDir，沒有它一律 ABORT
- ::ccbt::version                                   # -> 整數；改了行為就要加一
- ::ccbt::activedesign                              # -> design 完整路徑（含 fallback chain）
- ::ccbt::mixarray net spec ?gndnet? ?expect? ?tricaplib?
- spec = list of {type qty value footprint}，type = TRI | CAP
- ::ccbt::_plan spec                                # 純 Tcl，可離線測
- ::ccbt::_rowY type r                              # 純 Tcl，可離線測

## Code

````tcl
# 一頁、一條電源 net、兩種零件並存。分兩段，一次只送一段。
# 第 1 段結尾有 return，整塊一起送出也只會執行第 1 段（只讀）。

# ---- 第 1 段：載入並看清楚目標，只讀 ----
# 一定要先 source caparray：::ccbp::libDir 靠它找到 Discrete.olb 與 capsym.olb。
source {<repo>/capbridge_caparray.tcl}
source {<repo>/capbridge_tricap.tcl}
set ::mx_dir [::ccbp::libDir]
return "active  [::ccbt::activedesign]\nlibs    $::mx_dir\nwhy     $::ccbp::LIBWHY"

# ---- 第 2 段：建頁、接線，並且存進那份設計 ----
# 先複製一份 .DSN；人確認過 active 是目標設計、libs 是正在用的那一版才送。
# 最後一個參數 expect 照抄 active 那一行；省略就不檢查，會建進當下作用中的設計。
# spec 有 TRI 時需要 TRI_CAP.OLB（自己建，見 topic libpart），預設放在 capbridge_tricap.tcl 旁邊。
# footprint 照實際料件填，這裡的 C0402 只是範例。
return [::ccbt::mixarray VDD_MIX2 {{TRI 8 2.2u C0402} {CAP 100 1u C0402}} \
    VSS {<design-dir>\MY_DESIGN.DSN}]
# 示意輸出，非實測（依上面的欄規則推算；在沒有電容的新設計上大致會是這樣）：
# -> VDD_MIX2: placed 108/108 (fails=0), refdes C1-C108, cols=3,
#    wires ok=7 fail=0, A1, saved
#
# 怎麼讀回覆：
#   ABORT: ...                      設計沒有被動到
#   ..., A1, saved                  做過的存檔都成功（OPage 失敗時只存了零件那一次）；
#                                   還要看 fails=0 與 wires fail=0
#   ..., A1, SAVE FAILED (...)      頁面已經在開著的設計裡，但不一定寫進磁碟
#   ... [WARN] OPage failed ...     零件放了，一條線都沒有

# ---- 幾何（1/100 吋），手寫時照這組 ----
# 欄距一律 200。每欄「自己的」軌距，因為兩種符號的腳距不同：
#   TRI 欄：電源軌 x=50+200c，接地軌 x=+100，列距 80
#           instance 原點 (50+200c+10, 200+80r)，rot=0
#           腳 hot 的 x：左 50+200c、右 150+200c
#           腳 hot 的 y 依符號而定：照 libpart 建的是 y+20、y+40，
#           2026-08-06 量的那一顆是 y+10、y+30；軌的長度兩種都蓋得到
#   CAP 欄：電源軌 x=50+200c，接地軌 x=+30，列距 20（每 10 列空一格）
#           instance 原點 (50+200c+10, y-10)，rot=1，y=140+20r+20*(r/10)
#           腳 hot：pin1 (50+200c, y)、pin2 (80+200c, y)
# 併成同一條 net 的兩個機制，同一頁併用：
#   電源：頂端一條 y=1.10" 的橫幹線串起所有欄的電源軌（實體接觸）
#   接地：每欄底部各放一個同名 VSS 的 GND_EARTH（同名 global 自動合併）
````

## Gotchas

- ★★★ **「新欄位加在 list 最後，`lassign` 會忽略多餘元素」對「讀」成立，對「重建」不成立 —— 而重建那一處會靜默吃掉欄位。**
  2026-08-06 把 `type` 加進 `::ccbp::caparray` 的 spec（VERSION 10）時實際踩到：
  八個 `lassign $g pre num qty val fp` 讀取點全部不用改、照常運作，但自動編號那一段是
  **`lappend newgroups [list $pre $num $qty $val $fp]`** —— 它重建記錄，把 type 丟掉。
  結果：**一批穿心電容被當成一般電容擺出來**，數量對、refdes 對、報告顯示成功，
  唯一的徵兆是欄數 3 而不是 4。沒有任何錯誤、沒有任何警告。
  **規則：加欄位時先 `grep` 出所有「重建該記錄」的地方**（`lappend .*\[list `），
  每一處都要同時改 `lassign` 與 `lappend`。
  ⚠ 這個形狀不限 Tcl：用戶端程式複製 group 記錄時漏掉一個欄位，是一模一樣的陷阱，
  測試要對「是不是穿心」這個欄位做 True/False 兩個方向的斷言
  （只測 True 的話，一個把它寫死成 True 的複製函式也會過）。
- ★★ **這種「靜默掉欄位」離線抓得到：靜態掃描原始碼，或在替身 Capture 上跑行為測試。**
  `caparray` 在解析 spec **之前**就先查 session 與 design，所以它的 spec 驗證
  沒有替身時跑不到，要用 `mock/caparray_full_test.tcl` 那種替身 Capture 才測得到（`::ccbt::mixarray` 相反，先驗證後動手，可完整離線測）。
  補救方式是掃原始碼：`mock/caparray_type_test.py` 斷言「所有建構 group 記錄的行都帶 `$type`」，
  並確認自動編號那段真的有 `lassign ... fp type`。這條測試是照著已發生的 bug 寫的。
- ★★ **改產生器要同時做「回歸證明」，不能只證明新功能會動。**
  CAP 那條路有上千顆的實證撐著，所以 VERSION 10 的測試裡有一半是回歸守衛：
  CAP 的列座標公式逐列比對 `140+20r+20*(r/10)`（r=0..89）、rows=90、gap=30、
  以及「接地符號原點 `50+200c+gap-20` 在 gap=30 時仍等於舊的 `50+200c+10`」。
  live 這邊也刻意跑一頁純 CAP（`VDD_PLAIN` 一頁，數量超過兩欄的容量 → 三欄）當對照組。
- ★★ **零件庫路徑不要寫死在產生器裡。** VERSION 10 改成
  `set ::ccbp::HOME [file dirname [file normalize [info script]]]`，預設library 就在
  `.tcl` 旁邊。這讓同一份檔案在開發用的 clone 與部署位置（例如外部程式把
  `.tcl` 與 `.OLB` 一起解到自己的資料夾）都能自己找到路。`.OLB` 是**二進位**，
  部署時要用 bytes 讀寫 —— 用文字讀寫會壞檔，而唯一的症狀是 Capture 說找不到 package。
- ★★★ **不同腳距的零件不必共用軌距，只要共用「那條幹線」。** 這是整條 recipe 的核心：
  TRI_CAP 的電源↔接地距離是 100，CAP NP 是 30，硬要塞進同一組軌一定有一種會空接。
  改成**每欄自己的軌距**、再把所有電源軌接到頂端同一條橫幹線，就得到一條 net。
  接地側則靠**同名 global 合併**，連線都不用拉到一起。
- ★★★ **一欄只放一種 (type, value, footprint)。** 這不只是美觀：欄是唯一能讓
  「軌距」與「列距」同時成立的單位。`::ccbt::_plan` 就是照這個規則切欄的，
  每種規格用完自己的容量才換欄（TRI 24 列/欄、CAP 90 列/欄，都是 A1 下的實測容量）。
- ★★★ **驗證要用 net 物件比對，而且兩種零件要比對「同一組」參考值。**
  正確作法是拿其中一顆 TRI_CAP 的 pin1/pin2 當基準，然後**連 CAP NP 也拿它比** ——
  如果各自用自己那型的第一顆當基準，就算兩條 net 其實是分開的也會全部「通過」。
  這個檢查會失效的方式很安靜，設計時就要想清楚基準取在哪。
- ★★ **兩種零件用腳數分辨最省事**：`NewPinsIter` 數出來 4 隻就是 TRI_CAP、2 隻就是 CAP NP。
  比對 `GetSourceLibName` 便宜也安全得多 —— 後者是 2026-08-06 那批把 Capture
  打掛的可疑呼叫之一（見 `libpart`）。
- ★★ **`.tcl` 一律寫成純 ASCII。** `source` 是用**系統碼頁**（例如繁體中文 Windows 上的 Big5）解碼的，
  不是 UTF-8。中文註解目前沒出事，但一個被誤解碼的位元組對理論上能終止大括號或引號。
  `mock/tricap_test.py` 的第一項測試就是直接讀 **bytes** 掃 >0x7F ——
  讀 bytes 而不是解碼，這樣連「檔案編碼本身壞掉」都還報得出來。中文說明放這裡就好。
- ★★ **驗證要跑在寫入之前，而且要能整批 ABORT。** `mixarray` 的 spec 格式、type、
  qty、value/footprint 非空、欄數上限、頁名衝突、**expect-design 比對**，以及需要的 `.olb` 檔、
  package、part、device 與符號，全部在 `NewPage` 之前跑完，缺任何一項就 `ABORT`。電源與接地的網名空白，或兩者相同（不分大小寫）也會 `ABORT`。設計比對實測有效：指錯設計時回 `ABORT` 且沒有建任何東西。
  ⚠ 這條守衛是**唯一**擋住「寫錯設計」的東西 —— 一個 session 可以同時開多個 design，
  使用者在 GUI 點一下焦點就換人。
- ★★ **`OPage` 失敗要當成失敗，不能因為 placed 數字漂亮就放行。** 它作用在專案管理員
  的作用中設計上，弄錯就是「零件全在、一條線都沒有」而且不報錯。`mixarray` 遇到會在
  回傳字串加 `[WARN] OPage failed ... NO WIRES drawn`（純 ASCII 標記，方便呼叫端比對）。
  最可靠的前置作法是先用 **File > New > Design（command id 2185）** 建新設計，
  PM 焦點自然落在它身上 —— 這次幾頁的 OPage 都是這樣成功的。
  root schematic 也必須叫 `SCHEMATIC1`：改過名的設計，頁面會存檔但沒有接線。
- ★★★ **只有一欄時不要畫橫向幹線。** 只有一欄時，橫幹線的起點和終點相同，
  Capture 17.2 當掉兩次，拿掉那條線後同樣步驟正常（live, 2026-12-23）；單獨畫一條零長度的線沒有另外測。
  `mixarray` 只有一欄時不畫這條線；
  自己寫的時候，畫線前先比對兩端座標。
- ★★★ **用 `PlaceWire` 畫的線，要先 `MarkAllLibForSave` 再 `SaveDesign` 才會寫進檔案**
  （live, 2026-12-23，17.2）。少了前者，`SaveDesign` 照樣回 `OK=1`，檔案裡卻一條線都沒有；補上後線就在。
  驗法是從磁碟重讀那份檔再數線，不要看回傳值，也不要在同一個 session 裡數。
- ★★ **產生完之後頁面視窗還開著，關它時 Capture 可能問 `Save changes to Schematic Page …?`。**
  按「否」時 Capture 當掉過一次（live, 2026-12-23，17.2，當在它自己的關頁流程裡）。
  先在那一頁 `Menu "File::Save"` 再關，就不會問。
- ★ **存兩次**：零件放完先 `MarkAllLibForSave`、`SaveDesign` 一次，拉完線再標記一次、再存一次，
  第二次少了標記，線不會進檔案（見上面那條）。零件放完那次存檔成功之後才當掉，最多丟當頁的線；
  在那之前當掉，當頁的零件也會不見。
  存檔的狀態會讀回來，任何一次失敗，結尾就是 `SAVE FAILED (after parts)` 或 `(after wires)`，不會寫 `saved`。
- ★ **refdes 自動從 root schematic 裡的最大號 +1 起編**，所以連續呼叫 `mixarray` 不會彼此撞號
  （當時連續三次呼叫，refdes 一路接續，那份設計零重零缺）。它只掃 root schematic：其他 schematic
  已有更大的號碼時可能重號，有多個 schematic 的設計要自己先查過最大號。
- ★ 純 Tcl 的部分（`_plan` / `_rowY` / 全部 validation）可以用 `tkinter.Tcl()`
  離線測到 —— proc body 在被呼叫前不求值，所以整個檔案 source 進去也不會碰到 `Dbo*`。
  再往下的部分要有替身：替身提供零件庫時，合法的 spec 不能回 `ABORT`；
  缺任何一個零件庫時一定要回 `ABORT`，而且沒有呼叫過 `NewPage`。
