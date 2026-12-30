---
id: inspect
order: 01
kind: cookbook
title: 用 capture_inspect 取代手寫 marshalling（建議首選）
summary: 用 captureinspect 取代手寫 marshalling（建議首選）
tags: recipe
---

## Verified

**部分實測 (live, 2026-08-01, TEST.opj)**：summary / designs / libs / schematics / pages / wires / parts / pins 八個 what 真的跑過，而且讀回來的值跟畫面一致（wire 座標、refdes、net name 都對得上）。**still NOT exercised live: nets / hier / selection / props / ports** —— 這五個到那一天為止只有 stub 證據；其中 ports 後來在 `multisection` 用過（live, 2026-11-17）。stub 測試通過 (Cadence tclsh 8.6.0, **288/288**, FAIL=0 exit 0 —— 2026-08-01 寫這一行時親自重跑 `mock/lib_test.tcl` 量到的，不是抄的): framing、欄位跳脫、共用 iteration budget、error path 上的 typed destructor、raise/degrade 的分流、CJK 都驗過

## Signatures

- capture_inspect(what='summary')     # 最安全的第一步   [live 2026-08-01]
- capture_inspect(what='designs')     # 開著的 design 路徑 [live 2026-08-01]
- capture_inspect(what='libs')        # 開著的 .olb        [live 2026-08-01]
- capture_inspect(what='schematics')  # schematic + 頁數    [live 2026-08-01]
- capture_inspect(what='pages')       # schematic/page      [live 2026-08-01]
- capture_inspect(what='parts')       # refdes/value/footprint/座標 [live 2026-08-01]
- capture_inspect(what='pins')        # 含 net name         [live 2026-08-01]
- capture_inspect(what='wires')       # 含 scalar/bus 與 alias [live 2026-08-01]
- capture_inspect(what='nets')        # design-level flat nets  ⚠ 未 live 驗證
- capture_inspect(what='hier')        # occurrence 階層          ⚠ 未 live 驗證
- capture_inspect(what='selection')   # 目前選取                 ⚠ 未 live 驗證
- capture_inspect(what='props')       # effective props          ⚠ 未 live 驗證
- capture_inspect(what='ports')       # port / global / off-page 的原點、熱點與是否接上 [live 2026-11-17，見 multisection]

## Code

````tcl
# 這些 helper 幫你處理掉：CString OUT-parameter、CPoint 解碼、
# 每個 iterator 的 typed destructor、sReleaseAllCreatedPtrs 順序，
# 而且每個迴圈都有上限（預設 5000）。上限只限制 iterator 前進的次數，不限制時間，
# 所以不保證 Capture 不會卡住（what=pins 卡死過一次，見坑）。先請使用者存檔再跑。
#
# 先跑 summary：它在只有 Start Page 的情況下也能安全回答，
# 而且會告訴你到底有沒有 design 開著 —— 其他 what 全都依賴這件事。
````

## Gotchas

- ★★★ **（已修，但要知道它長什麼樣）2026-08-01 之前，只要使用者正在看 schematic page，每一個讀設計的 what 都會回 `#status ok` 加零列。**原因是 `GetActiveDesign` 在那個狀態回 NULL（見 `session`），舊的 `::ccbx::activeDesign` 把 NULL 變成空字串，呼叫端就直接 return 了。**零列不是「這個設計沒有東西」的證明。** 現在有 fallback chain，但同樣的形狀還是要提防：拿到零列時，先看 `what=summary` 的 `open_design` 與 `schematic_view_active`，再決定要不要相信那個零。
- ★★ **helper library 現在每個 Capture session 只推一次（2026-08-01 修）。**舊版**每次** `capture_inspect` 都把整個 ~50 KB 的 `capbridge_lib.tcl` 重推一遍再 eval，實測每次呼叫漏 0.18–0.31 MB（private bytes，20 calls×4 rounds）。**關鍵證據是：一個推了 library 卻完全不碰 Capture API 的 request，漏的量跟一次完整 inspect 一樣多** —— 成本跟著 PUSH 走，不是跟著工作走。重複 source 會重定義約 40 個 proc，churn 出來的 Tcl bytecode 與 literal 不會被完全回收。現在用 library **文字**的 sha256 存在 `::ccbx::PUSHED_SIG` 當快取 key（不是用 `::ccbx::version`，這樣改了 .tcl 但沒改版本字串也會失效），cold path 多一次 round trip（約 15 ms）。修完之後 4 rounds 量到 +0.000 MB/call。**方法論的教訓**：頭號嫌犯是那 13 個 typed destructor 名字，量下去發現它們是清白的（`cleanup_commands_missing = none`）。先量再修。
- ★★ **路徑不要再被跳脫成雙反斜線了（2026-08-01 修）。**顯示層舊版無條件跳脫反斜線，於是 `what=designs` 把開著的設計畫成 `C:\\Users\\<user>\\...\\TEST.DSN`，但**線上的值與解析出來的紀錄一直都是正確的單反斜線**。路徑是這個工具最常回傳的東西，照抄那串字的人會拿到一個錯的路徑。現在只有在反斜線後面接著 `n` / `r` / `x` / 另一個反斜線時才跳脫，所以一般路徑原樣通過，而 `C:\new` 仍然會明確畫成 `C:\\new`。（live, 2026-08-01 覆驗：`what=designs` 回單反斜線。）
- ★ 手寫迴圈前先想想能不能用 capture_inspect。手寫最容易錯的就是 iterator 終止條件，而錯的代價是卡死整個 Capture。
- ★★ **第一行的 `#status` 有三種旗標，逗號分隔，三種意思完全不同：**`ok` = 正常；`truncated` = 撞到 budget，**資料不完整**；`degraded` = **新的（2026-08-01）**，答案回來了但**中間掉了東西**，而 note 會**指名**掉的是什麼（例如 `NewPinsIter failed on MIXSCH/MIXPAGE/U7: its pins are MISSING`）。**degraded 的表不是完整資料，不要當成完整資料去回答問題。** 舊版遇到同樣的情況會回 `#status ok` 加一張少了幾列、看起來卻很合理的表 —— 那是最糟的一種輸出，也是這個旗標存在的理由。
- ★★ **第一次用一定要先看 `what=summary` 的 `lib_version` 那一列，而且它現在應該是 `capbridge_lib/4`。** 2026-07-31 之前 `capbridge_lib.tcl` 結尾有一行 top-level `return`，Tcl 的 top-level return 會終止**整個**被 eval 的 script，所以 mcp_server 接在後面的 `set ::ccbx::MAX` 和 `return [<call>]` 從來沒被執行過 —— **當時的** 12 個 what 全部回傳同一句 banner，還標成 status ok（現為 13 個）。已修掉，而 `lib_version` 就是用來一眼確認跑的是哪個版本的。兩次升版的理由不一樣：`/2` 到 `/3`（2026-08-01）改的是 wire 的輸出契約（欄位跳脫 + `#notes` 計數行），所以看到 `/2` 代表 library 比 server 舊、**那個版本不做跳脫**，讀取端會直接拒收；`/3` 到 `/4` 的 framing 沒變（`/3` 的讀取端解得開 `/4` 的 frame），變的是**欄位位置** —— `what=parts` 多了 `occurrences`、`what=hier` 在 index 3 **插入** `designator`、`what=ports` 是新的。按欄位**名字**讀不受影響，按**序號**讀而且假設是 `/3` 的就會整排錯開。
- ★★ **`what=summary` 還有一列 `cleanup_commands_missing`。** 它對 18 個 cleanup 指令（16 個 typed iterator destructor + `delete_DboSession` + `DboTclHelper_sReleaseAllCreatedPtrs`）做 `info commands` 預檢，是**只開 Start Page 就能問**的最便宜真機檢查。答案是 `none` 才正常。**live, 2026-08-01 在這個 build 上是 `none`**，但那次跑的是當時的 15 個；what=ports 之後新增的 `delete_DboPagePortsIter`、`delete_DboPageGlobalsIter`、`delete_DboPageOffPageConnectorsIter` **還沒被 live 檢查過**，下次開真機請先看這一列。⚠ 它只抓得到「名字不存在」，抓不到「名字存在但釋放的不是這個東西」—— 後者只能靠量記憶體（做法見 `guide/verification.md`〈還沒關掉的關卡〉第 2 條）。
- ★ iteration budget 是**所有迴圈共用**一份（`::ccbx::MAX`，預設 5000），不是每層各一份。所以同樣的 max_iter，在 schematic/page 層數多的設計上拿到的資料列會比舊版少 —— 撞到 truncated 就把 max_iter 調大。**上限是 50,000**（2026-08-01 從 1,000,000 降下來）。它限制的是 **iterator 前進次數，不是時間**，而且**一旦開始就取消不了**：調高它等於同意讓 Capture 凍住那麼久，而且可能超過工具自己的 timeout —— 那會變成 client 回報失敗、Capture 還在轉。
- ★ **不合契約的回覆現在是錯誤，不是表格。** 少了 `#status` / `#fields` / `#notes` 任何一行，工具會回 `CONTRACT VIOLATION`（`isError=true`）並回顯原始文字。以前這種回覆會被畫成一張 `status: unknown` 的成功表格 —— 上面那個 banner CRITICAL 就是這樣藏了一整天的。
- 全部都是唯讀，不會 MarkModified、不會存檔。⚠ 但每次收尾都會呼叫 `sReleaseAllCreatedPtrs`，釋放整個直譯器的 `DboTclHelper` 配置：別的腳本手上還沒解成 Tcl 值的 CString、CPoint 會一起失效。
- ★ **（單次觀察，與另一次多腳連接器的結果相反）頁上有 `PlaceWire` 拉的線之後，`capture_inspect what=pins`（接著 what=parts）讓 Capture 17.2 的主執行緒卡死：**沒有對話框、一顆核心 100% 超過 5 分鐘，只能 `taskkill`，沒存的修改一起丟掉，所以跑之前先存檔；砍完後庫的複本旁留下 `<lib>.OLBlck`，下次啟動跳「not properly closed」（多選項框，先問使用者；那次選了取消）。排在後面的 request 全卡在它後面。另一份設計在拉線後對一顆多腳連接器用 what=pins 成功過，原因沒查出來；保守作法是拉線前先讀 pin hotspot，拉完改用 pstswp 在存檔的複本上驗。（live, 2026-11-17）
