---
id: transactions
order: 10
kind: cookbook
title: 寫入路徑：transaction / undo（設計建議，**transaction 與 undo marker 還沒有在真機跑過**）
summary: 寫入路徑：transaction / undo（設計建議，transaction 與 undo marker 還沒有在真機跑過）
tags: recipe
---

## Verified

app note only —— 這條是**建議**不是紀錄。沒有任何工具會替寫入包 transaction 或放 undo marker，但**改得動設計的路有好幾條**：`capture_eval` 能執行任意 Tcl，`capture_command` 會送出 `PlaceWire`、`Delete` 這類 user action，用 `capture_eval` 載入的 `::ccbp::caparray` 與 `::ccbt::mixarray` 會建頁並存檔，`::ccbp::clearpages` 會刪頁並存檔。已經 live 跑過的寫入有兩種：user-action 層（2026-08-01，`PlaceWire` / `PlacePort` / `PlacePart` 真的改了 TEST.DSN，File > Save 也真的寫進磁碟），以及資料庫層的 `MarkModified` / `MarkAllLibForSave` / `SaveDesign`（2026-08-03 起，見 `caparray`、`multisection`）。**沒有跑過的是** `StartTransaction`、`PlaceUndoMarker`、`AbortTransactions`，這幾個只有手冊依據（Cadence 的 Capture Tcl 應用說明）

## Signatures

- $page IsTransactionInProgress
- $page StartTransaction EDIT_T
- $page PlaceUndoMarker pCheckForDuplicate
- AbortTransactions
- $obj MarkModified ; $session MarkAllLibForSave $design ; SaveDesign

## Code

````tcl
# ⚠ 說明順序用，不要送出：沒有在真機跑過，而且這一段開了 transaction 卻沒有收掉。
# 順序是重點，尤其是第 3 步。
#
# 1) 先問：已經在別人的 transaction 裡面了嗎？
#    reentrancy 是實際存在的（見 basics 第 7 點），所以 true 代表你可能正巢狀在
#    Capture 自己的編輯裡面 —— 這種時候什麼都不要碰。
if {[$lPage IsTransactionInProgress]} { error "already inside a transaction" }
#
# 2) 開 transaction，並且放一個 undo marker，讓「一次 bridge request」
#    對應「使用者按一次 Ctrl+Z」。
$lPage StartTransaction EDIT_T
$lPage PlaceUndoMarker 1
#
# 3) **在開 transaction 的同一行**把 AbortTransactions 註冊成 deferred cleanup。
#    capbridge_lib.tcl 現在有 ::ccbx::defer / ::ccbx::release / ::ccbx::unwind
#    這組機制，存在的理由就是「丟出錯誤時清理不可以被跳過」——
#    漏掉 abort 會讓 Capture 停在半套編輯 + 一個沒關的 transaction。
#
# 4) 改完才走持久化：$obj MarkModified
#                    -> $session MarkAllLibForSave $design -> SaveDesign
#
# 5) 一個 request 只做一次 mutation，而且 request 之間要序列化。
````

## Gotchas

- ★★ **「bridge 驅動的 Dbo* mutation 到底會不會進 Capture 的 undo stack」是個實證問題，讀手冊讀不出來。**手冊裡 27 個 Transaction 的出現位置**全部**在附錄，教學章節一次都沒有示範過。`DboOccurrenceUndoStack` / `GetOccUndoStack` 同理。
- ★★ 在有人**用手**驗證過以下兩件事之前，不要另外做專門的寫入工具：(1) 改完之後 Ctrl+Z 真的能還原；(2) 畫面真的會重畫，而不是資料庫變了、canvas 還停在舊圖。**部分進展（live, 2026-08-01）**：走 **user-action 層**（`PlaceWire` 等）時 (2) 是成立的 —— 下去的 wire 與零件當場就看得到，連通性也算出來了（五段 wire 加零件 pin 1 同屬 net N00031）。⚠ 但 (1) **兩條路都還沒驗過**，而 (2) 對 **Dbo* 資料庫路徑**也還沒驗過 —— 「user action 會重畫」推不出「直接改資料庫也會重畫」。
- ★ 現在**沒有** dry-run、沒有備份提示、沒有 rollback。持久化照 `MarkModified` → `MarkAllLibForSave` → `SaveDesign` 的順序，這一串在 `caparray` 與 `multisection` live 跑過。
- ★ 序列化不是可選項：timeout 過的 request 有可能稍後才執行（只有「還沒開始跑」的取消得掉），沒有序列化就可能出現「transaction 被開兩次」或「被錯的呼叫者 commit 掉」。MCP 這端已經把所有 tool call 收到單一 worker thread 上，Capture 那端則是直接拒絕並行 request（`capbridge: BUSY`）。
- ★★ **私有 session 的資料庫寫入路徑早已 live 跑過**（`create` 2026-07-31 在記憶體裡建頁、拉 DB wire，沒存檔，2026-12-23 連存檔一起跑過；`multisection` 2026-11-17 建設計並 `SaveDesign`；這次 2026-12-01，17.2，是多頁版本）：`DboTclHelper_sCreateSession` + `DboSession_CreateDesign` + `NewPlacedInst` / `NewOffPageConnector` / `NewGlobal` / `NewGraphicBoxInst` / `NewGraphicCommentTextInst` / `NewTitleBlock` / `SetEffectivePropStringValue` / `SetIsNoConnect` + `MarkModified` + `MarkAllLibForSave` + `SaveDesign`，存出來的檔在 GUI 開過、用 pstswp / netrev 驗過（topic `multipage`）。那是**不連 GUI 的私有 session**，跟本條「bridge 改 GUI 裡開著的設計會不會進 undo stack」是兩件事，undo 仍然沒驗過，也沒用到 `StartTransaction`。同一條路的 `NewWireScalar` 在多頁設計會讓 pstswp 整頁掉件，線要走 `PlaceWire`。
