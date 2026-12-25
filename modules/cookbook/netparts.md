---
id: netparts
order: 02
kind: cookbook
title: 數「某條 net 上有幾顆某 footprint 的零件」（capture_netparts）
summary: 數「某條 net 上有幾顆某 footprint 的零件」（capturenetparts）
tags: recipe
---

## Verified

**實測 (live, 2026-08-03, Capture 17.2)**：在一份使用者的大型設計上，以一條電源 net 加一個 footprint 查詢，回兩組 value 的列，合計與同一輪用手寫 Tcl 獨立掃出來的零件逐一相符；設計裡幾組結構相同的電路分別查詢，數字也彼此一致。stub 測試 `mock/lib_test.tcl` TEST 22 共 9 組情境全過 (325/325, FAIL=0)。

## Signatures

- capture_netparts net=<glob> footprint=<glob> value=<glob> refdes=<glob> page=<glob> mode=tally|parts
- ::ccbx::netparts                  # 底層 view，讀 ::ccbx::Q_* 全域
- set ::ccbx::Q_NET / Q_FP / Q_VAL / Q_REF / Q_PAGE / Q_MODE

## Code

````tcl
# 問題：「VDD_CORE 上有幾顆 C0201 的電容？」
#
# 用 MCP 工具（正常路徑）:
#     capture_netparts net="VDD_CORE" footprint="C0201"
# 回（示意，非實測）：
#     net       footprint  value  parts  pins  pages
#     VDD_CORE  C0201      0.1u   12     12    POWER
#     VDD_CORE  C0201      1u     4      4     POWER
#
# 要證據而不是數字，就加 mode=parts（一列一顆零件）。
#
# --- 直接從 capture_eval 呼叫底層 view（沒有 mcp_server 推 library 時）-----
# ⚠ capture_eval 不會附上 preamble，所以要自己把 library 弄進去。
source {<repo>/capbridge_lib.tcl}
set ::ccbx::MAX    50000
set ::ccbx::Q_NET  "VDD_CORE"
set ::ccbx::Q_FP   "C0201"
set ::ccbx::Q_VAL  "*"
set ::ccbx::Q_REF  "*"
set ::ccbx::Q_PAGE "*"
set ::ccbx::Q_MODE "tally"
#  是欄位分隔字元，換成看得懂的東西再看
return [string map [list  "  |  "] [::ccbx::netparts]]
````

## Gotchas

- ★★ **不要用 `capture_inspect what=pins` 幹這件事。** 它一顆零件一支腳一列，在一份約百頁、上千個 part instance 的設計上，列數會到十萬以上 —— row cap 跟 iteration budget 都會在答案出現之前先爆掉，而回來的**截斷表格看起來像個答案**。
- ★★ **filter 的順序就是效能本身。** page → refdes/value/footprint 都在 placed instance 上判掉，**pin iterator 根本不會被打開**；`net=` 是唯一需要讀 pin 的條件，所以排最後。**只給 `net=` 而不給任何零件層條件**，就得讀完設計裡每一支腳 —— 會慢、而且整段期間 Capture UI 是凍住的。回覆的 note 會講明這一趟有沒有零件層 filter。
- ★★ **數法：一顆零件在同一條 net 上只算一次**，不管它有幾支腳落在上面。兩隻腳都在同一條電源上的去耦電容是**一顆**，不是兩顆。腳數另外放在 `pins` / `pins_on_net` 欄，兩個數字永遠分開。
- ★ **空的 net 名字會被跳過**，而且這是必要的：Tcl 的 `string match * ""` 是 **true**，預設 `net=*` 會把每一支沒接的腳都掃進來，把每個數字都灌大。被跳過幾支會寫在 note 裡。
- ★ 所有 filter 都是 **glob**（`*`、`?`、`[a-z]`）而且**不分大小寫**。注意 `C02*` **不會**匹配 `C0402`（開頭是 C04），要一起抓請用 `C0*` —— 這是寫測試時自己先踩過的一次。
- ★ pattern 是用 `mcp_server.py` 的 `tcl_str()` 包成 Tcl 雙引號字面值再送進去的，所以 `[exit]` 這種東西會以**文字**抵達 `string match`，不會被執行。已用真的 tclsh 對 16 種 pattern 做過 round-trip 比對。
- ★★ **看到 `degraded` 就要當真，並且讀 note。** 2026-08-03 量到這個 build 正常走完迭代時會寫 `OK=0`、Code 1022（Message 是 `ERROR(ORDBDLL-1022): At normal end of iteration`），當時每個 view 都因此亮 `degraded`。現在 1022 已當成正常結束，不會再亮。所以 `degraded` 代表真的出了狀況，通常是有東西沒讀到、數字會偏小；也可能是讀不到作用中的設計而改用別的開著的設計，或是清理沒成功。是哪一種，note 會寫明。`truncated` 一樣要當真：那代表 budget 用完，**這個數字是下限，不是答案**。
- ★★ **手寫 pin 迴圈時，迭代和 getter 不要共用同一顆 DboState。** 2026-08-03 量到：對沒接的腳呼叫 `sGetNetName` 會在 state 寫下 `OK=0`、Code 1043（`ERROR(ORDBDLL-1043): This object is not connected to any Net`），而 `NextPin` 走完時不寫 state，於是上一支腳的 1043 被讀成 `NextPin` 失敗，印出一堆不成立的 degrade note。現在這個 view 的 getter 用自己的一顆 state（`::ccbx::gstate`），不會再這樣。同一次也量到：成功的 advance 會把 state 寫回 OK=1（**不是 sticky**）。
- ★ `tally` 模式是走完才吐列的（列是整趟的彙總），所以 view-scope 的 `iterStop` 不能在迴圈裡問 raise-或-degrade —— 那個時刻答案必定是「還沒有列」，會把一個已經數對的結果變成硬錯誤。2026-08-03 真的發生過，已改成「先 flush 列、再讓 iterStop 判」，回歸測試在 `lib_test.tcl` TEST 22(i)。
- ★ **跟 netlist 對數字時注意：`pstswp` 把沒接的 pin 和設了 no-connect 的 pin 都放進一條叫 `'NC'` 的 net**（`C_SIGNAL='NC'`，live, 2026-12-01；使用者既有專案的 pstxnet.dat 也有）。這裡的查詢把沒接的 pin（空 net 名）跳過、只在 note 裡記支數，不會有 `NC` 那樣的一列；跟 netlist 比對時要另外算。
