---
id: useraction
order: 04
kind: cookbook
title: user-action 指令（PlaceWire / PlacePart / SelectObject）與它們的前提
summary: user-action 指令（PlaceWire / PlacePart / SelectObject）與它們的前提
tags: recipe
---

## Verified

**實測通過 (live, 2026-08-01, TEST.opj)**：PlaceWire / PlacePort / PlacePart 三個都真的下去了，而且用 `capture_inspect` 讀得回來（座標、refdes、value、net 全對）；連通性也有傳播（五段 wire 加上零件 pin 1 都報同一個 net N00031，pin 2 正確地是空 net）。File > Save 也真的寫進磁碟了。另 實測通過 (live, 2026-07-31): 只開 Start Page 時 GetActivePage 丟 `RuntimeError Command Requires SchematicView`（可 catch，不會 crash）。下面 Code 的第 1、2 段在 2026-12-23 跑過（live，17.2，測試設計；當時只換掉路徑）：第 1 段印出作用中的設計與頁名，第 2 段用私有 session 讀回 device 名字（`THERMISTOR` 是空字串）。現在多了幾個檢查：拿到空字串或 `NULL` 就報錯（`NextDevice` 除外：當成清單走完，沒有看它的狀態，中途讀取失敗時清單會少），device 超過 100 筆也報錯。加了檢查的這兩段在 2026-12-24 又跑過（live，17.2，測試設計），結果相同；報錯的情況只在 tclsh 用替身測過，例外是下面讀 port hotspot 的範例：在沒有 port 的頁面上跑，回 Tcl 錯誤，Capture 沒有當掉。⚠ 第 3 段動手前的設計與頁面比對沒有在真機跑過；`PlaceWire` 那一行是 2026-08-01 跑過的寫法，`PlacePart` 那一行現在改用 `::ua_pkg`、`::ua_dev` 變數，預設值代入後的參數和 2026-08-01 跑過的相同；第 3 段在 `PlaceWire` 之前還會核對零件庫與 package 是不是第 2 段查過的那一組，這個核對只在 tclsh 用替身測過

## Signatures

- PlaceWire x1 y1 x2 y2                       # 單位是 INCH（見坑）
- PlacePart x y libName pkgName device boolvalue6   # device 要從資料庫讀，別猜
- PlacePort x y libName symbolName boolvalue5
- SelectObject x y boolvalue3
- GetSelectedObjects
- IsSchematicViewActive                       # ★ 每個 user action 的前提
- Open fileName                               # ⚠ 是「開檔案」，不是「開頁面」

## Code

````tcl
# 分三段，一次只送一段。每段結尾都有 return，整塊一起送出也只會執行第 1 段。

# ---- 第 1 段：看清楚作用中的是哪份設計、哪一頁，不改設計 ----
# ★★ 前提：IsSchematicViewActive 必須是 1。
#    「專案開著」不足以讓它變 1 —— Start Page 還是 active MDI child 的話它是 0。
#    怎麼把它弄成 1（Win32 訊息那一段）見 capture_cookbook topic='gui'。
# 注意：::ua_where 結束時會釋放直譯器裡所有 DboTclHelper_sMake* 緩衝區，先前配置的也會失效；
# 要用的字串先解成 Tcl 值。
# 它只比設計與頁名：不同 schematic 有同名頁時分不出來，送第 3 段之前先看頁面視窗標題的 (SCHEMATIC : 頁名)。
proc ::ua_where {} {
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
    return [list $name $page]
}
# 選取只動畫面上的選取狀態：UnSelectAll ; SelectObject 5.00 1.00 FALSE ; GetSelectedObjects
return [::ua_where]

# ---- 第 2 段：device 名字從資料庫讀（不要猜，猜錯就是一個 modal dialog）----
# 只讀。用私有 session，不要在 live session 的 GetOpenLib 上走訪（見 topic lib、libpart）。
# 注意：結束時會釋放直譯器裡所有 DboTclHelper_sMake* 緩衝區，先前配置的也會失效；
# 要用的字串先解成 Tcl 值。
set ::ua_olb {<install>/tools/capture/library/Discrete.olb}   ;# 換成實際的完整路徑
set ::ua_pkg {THERMISTOR}   ;# 改了這一行，第 3 段也要照抄一次
unset -nocomplain ::ua_seen ;# 這次查完之前，第 3 段不能送
proc ::ua_devices {olb pkg} {
    if {![file isfile $olb]} { error "not found: $olb" }     ;# GetLib 收到不存在的路徑會讓 Capture 結束
    set s [DboTclHelper_sCreateSession]
    set st [DboState]
    set lib NULL ; set it NULL ; set names {}
    set rc [catch {
        set lib [$s GetLib [DboTclHelper_sMakeCString $olb] $st]
        # NULL 在 Capture 裡是真的指令，對它呼叫方法會當掉、catch 攔不住，所以每次都先擋
        if {$lib eq "" || $lib eq "NULL"} { set lib NULL ; error "cannot open $olb" }
        set p [$lib GetPackage [DboTclHelper_sMakeCString $pkg] $st]     ;# 指名要的那一個，不是取第一個
        if {$p eq "" || $p eq "NULL"} { error "package not found: $pkg" }
        set it [$p NewDevicesIter $st]
        if {$it eq "" || $it eq "NULL"} { set it NULL ; error "no device iterator for $pkg" }
        for {set i 0} {1} {incr i} {
            set d [$it NextDevice $st]
            if {$d eq "" || $d eq "NULL"} break
            if {$i >= 100} { error "more than 100 devices in $pkg, list would be incomplete" }
            set b [DboTclHelper_sMakeCString] ; $d GetName $b
            lappend names [DboTclHelper_sGetConstCharPtr $b]
        }
    } msg]
    if {$it  ne "NULL"} { delete_DboPackageDevicesIter $it }
    if {$lib ne "NULL"} { $s RemoveLib $lib }
    delete_DboSession $s
    $st -delete
    DboTclHelper_sReleaseAllCreatedPtrs
    if {$rc} { error $msg }
    return $names
}
# 單一 device 的 package，device 名字是 **空字串**，這裡會印成 {}，那就是對的。
set ::ua_names [::ua_devices $::ua_olb $::ua_pkg]
set ::ua_seen [list $::ua_olb $::ua_pkg]    ;# 沒有報錯才記下來，給第 3 段核對
return "devices: $::ua_names"

# ---- 第 3 段：動手。會改設計，不會存檔。人確認過前兩段的結果才送 ----
set ::ua_want [list {<work>\MY_DESIGN.DSN} {PAGE1}]           ;# 照抄第 1 段印出的設計與頁
if {[::ua_where] ne $::ua_want} { error "active design / page is [::ua_where], not $::ua_want" }
set ::ua_pkg {THERMISTOR}   ;# 照抄第 2 段用的 package；和第 2 段查過的不同就報錯，線也不會畫
if {![info exists ::ua_seen]} { error "segment 2 has not finished -- nothing placed, run segment 2 first" }
if {[list $::ua_olb $::ua_pkg] ne $::ua_seen} {
    error "segment 3 says $::ua_pkg in $::ua_olb, segment 2 looked up [lindex $::ua_seen 1] in [lindex $::ua_seen 0]\
        -- nothing placed. Correct the ua_pkg line here, or run segment 2 again for the library and package you want."
}
if {![file isfile $::ua_olb]} { error "not found: $::ua_olb" }
set ::ua_dev {}     ;# 照抄第 2 段印出的 device；單一 device 的 package 是空字串
# 座標單位：user action 收 INCH，資料庫回 1/100 inch。live, 2026-08-01：
#   PlaceWire 4.00 1.00 6.00 1.00
#   -> capture_inspect what=wires 讀回 x1=400 y1=100 x2=600 y2=100
PlaceWire 4.00 1.00 6.00 1.00
# live, 2026-08-01 真的成功的寫法（注意 device 是 **空字串**）：
PlacePart 8.00 1.00 $::ua_olb $::ua_pkg $::ua_dev {FALSE}
# 讀回來：refdes RT? / value THERMISTOR /
#         srcpart THERMISTOR.Normal / x=800 y=100 rot=0 / 2 pins
return "placed, not saved"
````

## Gotchas

- ★★★ **`IsSchematicViewActive` 是硬前提，而且「開了專案」不會給你它。**live, 2026-08-01：用選單開完 .opj、頁面已經是 MDI child 了，`IsSchematicViewActive` 還是 0，因為 **Start Page 才是 active child**。要 `SendMessage WM_MDIACTIVATE (0x0222)` 給 MDIClient、wParam 帶 schematic child 的 hwnd，它才變 1。完整順序見 topic `gui`。只開 Start Page 時整組 Place*/Select* 都會丟 `RuntimeError Command Requires SchematicView`。先用 `capture_inspect what=summary` 的 `schematic_view_active` 確認狀態。
- ★★ **座標單位：user-action 指令吃 INCH，資料庫回 1/100 inch。**live, 2026-08-01：`PlaceWire 4.00 1.00 6.00 1.00` 讀回來是 `x1=400 y1=100 x2=600 y2=100`。`PlacePart 8.00 1.00 ...` 讀回來是 `x=800 y=100`。所以「送 4.00 卻讀到 400」不是 bug，而拿資料庫的數字直接餵回 Place* 會差 100 倍。（`create` recipe 講的 `NewWireScalar` 走的是資料庫路徑，那邊本來就是 1/100 inch，兩者不衝突。）
- ★★★ **`PlaceWire` 的起點和終點不要相同；畫完的線要先 `MarkAllLibForSave` 再 `SaveDesign` 才會寫進檔案**（live, 2026-12-23，17.2）。前一項的依據：`mixarray` 只有一欄時，橫幹線的起點和終點相同，Capture 當掉兩次，拿掉那條線後同樣步驟正常；單獨畫一條零長度的線沒有另外測。細節見 topic `mixnet`。
- ★★ **`PlacePart` 的 device 參數必須從資料庫讀出來，猜不得。**猜錯的回報是一個 **modal dialog**：`ERROR(ORCAP-1687): Macro Player. Unable to place object.`（live, 2026-08-01，當天踩了兩次）。**單一 device 的 package，device 名字是空字串 `{}`**，這跟直覺相反，也是猜不到的。正確做法（`$lLib` 用私有 session 的 `GetLib` 開，見上面 Code 第 2 段）：`$lLib NewPackagesIter` → `NextPackage` → `$lP GetName <CString out-param>`，再 `$lP NewDevicesIter` → `NextDevice` → `$lD GetName <CString out-param>`。⚠ **`NewCellsIter` 在 `DboPackage` 上不存在**；存在的是 `NewDevicesIter` 與 `NewPartsIter`。
- ★★ **`Open` 收的是「檔案路徑」，不是「物件路徑」，而且每次失敗要付一個 dialog。**live, 2026-08-01：`Open {/SCHEMATIC1/PAGE1}` → modal `ERROR(ORCAP-19005): c:\SCHEMATIC1\PAGE1 was not found.` —— 它把參數當成相對於 cwd 的檔案系統路徑去解。**它不是打開 schematic page 的方法**，而且它「每呼叫一次彈一個對話框」，所以重試迴圈會堆出一疊要一個一個按掉的視窗。
- ★★ **會彈 modal dialog 的東西，仍然不要從 bridge 呼叫 —— 但它是「代價」，不是「不歸點」（live, 2026-08-01）。**名單：整個 `*WithDialog` 家族（`PlacePartWithDialog` 只要兩個座標，看起來比 `PlacePart` 好用，這是最可能發生的週一意外）、`ShowDialog` / `AskUserInput` / `capDisplayMessageBox`、以及 `capNewProject` / `capOpenProject` / `capOpenDesign`。`capNewDesign` 無參數時不跳框，但會在當下的 cwd 直接建檔並開啟，一樣不要從 bridge 呼叫（見 topic `newdesign`）。modal dialog 不是「deadlock」，它是在主執行緒上**繼續轉 message loop** —— 所以它會讓別的 request 巢狀進來（v1 實測），而 v2 有 busy guard 之後的實際症狀是：第一個 request **永遠不會回來**，之後的可能拿到 `capbridge: BUSY`，也可能等不到回覆。⚠ **這個狀態可以從行程外面解除。**2026-08-01 實測四次：找到屬於 Capture 行程的可見 `#32770`（先讀內容、問過使用者再按），`PostMessage BM_CLICK (0x00F5)` 給按鈕 hwnd，或 `PostMessage WM_COMMAND` 帶 `IDOK (1)` / `IDCANCEL (2)` 給 dialog，bridge **15 ms 內就恢復**，不用重開、沒掉工作。bridge 自己仍然既不能取消它、也不能替你按掉 —— 救援一定來自行程外面。`capture_command` 已用 pattern（不是白名單）擋掉整個家族。（跟「不會結束的迴圈」的差別見 basics 第 1b 點，那個真的沒救。）
- `Exit`（以及 Tcl 自己的 `exit`）會直接關掉 Capture，連同使用者沒存檔的東西。`capture_command` 與 `capture_eval` 兩邊都擋，大小寫不分。永遠不要送。
- ★★ **`capture_command` 的保證，以及它的邊界（2026-08-01 改過）。**它**只會送出本機 `api_index.json`（使用者自行產生，見 README）列為 user action 的指令字**（寫這條時的索引是 217 個）。這句話讓「被檢查的 verb 就是會跑的 verb」成立 —— 而在此之前那句話是**假的**：`eval`／`catch`／`if`／`while`／`uplevel`／`after`／`namespace` 這些會把參數當 script 跑的 builtin 本身就是純識別字，被拒絕的 verb 只要坐到參數位置就穿過去了。`capture_command(command="eval exit")` **真的終止過一個 Capture 行程**，`eval PlacePartWithDialog 1.0 2.0` 也同樣繞過整個 dialog 拒絕。⚠ **邊界一**：這只管 Tcl 指令字派送，**不代表被允許的 user action 就安全** —— `Shell(strAppName, strArgument)` 啟動任意 OS 行程、`TclScript(fileName)` source 任意檔案、`OpenURL` 開任意 URL，三個都是應用說明列出的、貨真價實的 user action，**三個都不會被拒絕**。（`Shell` 會不會 block 到子行程結束、進而像 modal dialog 一樣卡住 bridge，手冊答不出來。）⚠ **邊界二**：`capture_eval` 的 `exit` 掃描是**防呆，不是邊界**，它對任意 Tcl 做文字掃描，**一次間接就打穿**（`set c exit; $c`）。⚠ **邊界三**：這一切只約束這個 MCP client。9925 是普通的 TCP listener，**沒有任何認證**，任何本機行程都能直接送 `exit 0` 進去。
- 座標單位（**另一組**，別跟上面那條混在一起）：`GetLastMouseClickPointOnPage` 回的是 USER 單位，但 DboDisplayProp 用的是 DOCUMENT 單位，要 `round(GetPhysicalGranularity * user + 0.5)` 換算。⚠ 這條出自 Cadence 的 Capture Tcl 應用說明，**未對真機驗證**；上面那條「Place* 吃 inch、資料庫回 1/100 inch」才是 live 量到的。
- ★★★ **`PlacePort` 的座標是符號「原點」，不是「接點」—— 照導線端點的座標放，會得到一個看起來貼著線、實際上空接的 port。**live, 2026-08-01：`PlacePort 4.00 1.00 ... PORTRIGHT-R IN_A` 之後量到 `origin=(400,100)` 但 `hotspot=(430,110)`，**偏移 (+30,+10) 百分之一吋**。導線走在 y=100，接點在 y=110，差 0.1 吋，永遠碰不到。使用者是從畫面上看出來的（port 掛在線下面），不是從資料裡。
  **要讓接點落在 (X,Y)，就把符號放在 (X - 0.30, Y - 0.10)。**但那個偏移是**這個符號**的幾何，換個 port 符號就不一樣 —— 正確做法是**放完之後把 hotspot 讀回來對答案**：
  沒有頁面或頁上沒有 port 時，這些呼叫回 `NULL`，對 `NULL` 呼叫方法會讓 Capture 當掉（見 topic `props`），所以先擋：
  ```tcl
  set st [DboState]
  set pg [GetActivePage]
  if {$pg eq "" || $pg eq "NULL"} { $st -delete ; error "no active page" }
  set it [$pg NewPortsIter $st]
  if {$it eq "" || $it eq "NULL"} { $st -delete ; error "no port iterator on this page" }
  set p  [$it NextPort $st]
  if {$p eq "" || $p eq "NULL"} {
      delete_DboPagePortsIter $it
      $st -delete
      error "no port on this page"
  }
  set loc [$p GetLocation $st]
  puts "origin  = ([DboTclHelper_sGetCPointX $loc],[DboTclHelper_sGetCPointY $loc])"
  puts "hotspot = ([DboNetSymbolInstance_sGetHotSpotX $p $st],\
                   [DboNetSymbolInstance_sGetHotSpotY $p $st])"
  delete_DboPagePortsIter $it
  $st -delete
  ```
  同一件事適用於 `PlaceGround` / `PlacePower` / `PlaceOffPage` —— 它們都是 `DboNetSymbolInstance`，都有 hotspot。**接點可以落在導線的自由端，也可以落在線的中段**（中段會把該段切成兩段，電氣上等價，live 兩種都驗過）。
- ★★ **`SetLocation` 搬 net symbol 會真的建立連接**（live, 2026-08-01）。把一個空接的 port 用 `$p SetLocation [DboTclHelper_sMakeCPoint 370 190]` 移到 hotspot 剛好落在導線端點的位置之後，`GetWire` 回傳真的 `DboWire`、`GetNet` 回傳跟其他物件**同一個** `DboNet` handle，整條網路也被 port 改名（`N00031` → `IN_A`）。所以修一個放歪的 net symbol **不需要**刪掉重放。
- ★★★ **診斷連通性時，`GetNet` / `GetWire` 一定要帶 status 參數 —— 少給的話 SWIG 會丟 arity 錯誤，被 `catch` 吞掉就變成「看起來沒接」。**2026-08-01 我就是這樣誤判的：用 `catch {$p GetNet}`（少 status）去問，**每一個物件都回 NULL**，包括一顆已知接好、`capture_inspect what=pins` 明明顯示 `net=N00031` 的零件接腳。差點據此回報「全部空接」。
  正確寫法（三個都要 status）：
  ```tcl
  $port GetWire $st                                  ;# DboWire 或 NULL
  $port GetNet  $st                                  ;# DboNet  或 NULL
  set cs [DboNetSymbolInstance_sGetNetName $port $st] ;# CString
  DboTclHelper_sGetConstCharPtr $cs                   ;# 才是網路名稱
  ```
  接腳那側是 `DboPortInst_sGetNetName $pin $st`（`::ccbx::pins` 用的就是這個）。**判斷「有沒有接上」看 `GetWire`／`GetNet` 是不是 NULL，不要看網路名稱** —— 空接的 port 網路名稱會等於它自己的名字，看起來很像有東西。
- ⚠⚠ **未量過的風險：DboState 可能是 sticky，而代價正好落在 `what=ports`。**`::ccbx::next` 有一條假設（假設 1）：**每個 Dbo* 呼叫都會把自己的結果寫進它收到的那個 DboState**。整個 view 共用同一個 state，所以萬一真實 API 是「失敗之後把 not-OK 留在原地」，**第一個失敗就會毒到後面全部** —— 之後每個回 NULL 的 getter 都被讀成「沒有回答」。
  `NO`（浮空 port）需要 state 是 OK 才成立，所以它會整片塌成 `unknown`；而那正是這個 view 存在的唯一理由。
  **好消息是它不會安靜**：回覆會是 `degraded`，每個受影響的 symbol 都有 note，而且 getter 回傳**真實物件**的 symbol 不受影響（非 NULL 直接算 `item`）。
  **要盯的形狀：一個真實失敗之後，後面每個 port 都 `unknown`、一個 `NO` 都沒有。**看到這個形狀，**不要下結論說這個設計沒有浮空 port** —— 先回報，那可能代表 state 是 sticky；如果是，`::ccbx::next` 就要改成每次呼叫前自己重設。
  這已經**離線用刻意 sticky 的 stub 重現過**（`mock/lib_test.tcl` TEST 19d），**真機是不是這樣沒有量過**（量法見 `guide/verification.md` 的〈還沒關掉的關卡〉）。
- ★★ **`SelectObject x y` 會選中「那個點上的所有東西」，接著 `Delete` 全刪。**live, 2026-08-01 的實際損害：想刪掉壓在導線上的 port，對著 hotspot `SelectObject 5.00 1.00 FALSE` → `GetSelectedObjects` 回 **2 個**（導線 + port），`Delete` 把**導線**刪掉了，五段變兩段。
  **要選到符號本身，對著它的 origin 點（那裡沒有導線），而且刪之前先用 `capture_inspect what=selection` 確認型別與名稱。**（對 origin 點選：`selected 1`、`type=Port name=PORT_C`，這時候刪才安全。）
- ★★ **刪錯了可以救：Edit > Undo 走 bridge 有效。**沒有 Tcl 的 `Undo` 指令，但選單 command id **57643** 可以用 `SendMessage WM_COMMAND` 送。live, 2026-08-01：連送三次把誤刪的三段導線全部救回來（一次一段，每次之間用 `capture_inspect what=wires` 確認）。⚠ 但 `SetLocation` 這種**資料庫層**的改動不一定進 undo stack —— 沒驗過。⚠ 也不是每次都有效：`tricap` 2026-08-06 那次對 `PlacePart` 加 `PlaceWire` 的批次擺放送 Undo，數量完全沒變。送完一定要讀回確認。
- ⚠ **`::ccb::ev` 在 `uplevel #0` 執行，所以全域變數會跨 request 殘留。**live, 2026-08-01：前一次呼叫留下的 `$r` 被下一次的 `lappend` 接著往上疊，輸出裡混進了上一題的答案。診斷腳本開頭加 `unset -nocomplain r out sel`，或一律用 `set x {}` 而不是 `lappend`。
- ★★ **`PlaceNetAlias x y name`：字從 (x,y) 開始往右寫，(x,y) 必須落在線上**（live, 2026-12-01，17.2）。放在 stub 中點時，左側 pin 的名字會往右跑進 pin number（畫出來像 `DCDC_SW3`）；左側改放在 stub 外端 +0.04"，stub 長度至少「名字寬 + 0.08"」。見 topic `multipage`。
- ★★★ **`OPage SCHEMATIC1 <page>` 開的是 active PM design 裡的那一頁。**另一個開著的專案有同名頁時，之後的 `PlaceWire` 全部畫進那個專案，**不報錯**（live, 2026-12-01：上一版產生的專案還開著，新版存檔後 POWER / MCU 都是 0 條線）。每頁 `OPage` 後比對 `[GetActivePMDesign] GetName`，畫完用 `NewWiresIter` 數線。
- ★★★ **`Menu "File::Save"` 只存 active 的那一頁**（live, 2026-12-01：多頁畫完只在最後存一次，POWER 頁在 GUI 裡 net 全對、磁碟上卻沒有線，pstswp 把整頁 pin 放進 `NC` net；`OPage POWER` 補存後 45/45）。多頁一定逐頁 `OPage` + 存。
