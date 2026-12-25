---
id: lib
order: 08
kind: cookbook
title: 唯讀列舉 .olb / .dsn（用私有 session，不動 GUI）
summary: 唯讀列舉 .olb / .dsn（用私有 session，不動 GUI）
tags: recipe
---

## Verified

部分實測 (live, 2026-07-31): DboSession_GetLib 開 Discrete.olb 成功、NewPartNamesIter 有界列舉成功。⚠ NextName 的正確終止式 [$st Failed] 是從 Capture Tcl 應用說明推得，**尚未對真機執行**。下面 Code 的檔案檢查與失敗時的收尾沒有在真機跑過；`NewPackagesIter` 回 `NULL` 或空字串就停的檢查，只在 tclsh 用替身測過

## Signatures

- DboTclHelper_sCreateSession
- DboSession_GetLib self Name status
- $lib NewPackagesIter status   # -> delete_DboLibPackagesIter
- $lib NewPartNamesIter status  # 名稱型！測 [$st Failed]

## Code

````tcl
# 只讀：列出一個 .olb 裡的 package 名稱。用私有 session，檔案在 GUI 開著也一樣用這個寫法。
set lb_olb {<install>/tools/capture/library/Discrete.olb}   ;# 換成實際的完整路徑
# ★ GetLib 收到不存在的路徑會讓 Capture 卡住後結束（見坑），所以先檢查檔案
if {![file isfile $lb_olb]} { return "not found: $lb_olb" }

set lb_sess [DboTclHelper_sCreateSession]
set lb_st   [DboState]
set lb_lib  NULL
set lb_it   NULL
set lb_out  {}
set lb_rc [catch {
    set lb_lib [$lb_sess GetLib [DboTclHelper_sMakeCString $lb_olb] $lb_st]
    if {$lb_lib eq "NULL"} { error "cannot open $lb_olb" }

    # 物件型 iterator：測 NULL
    set lb_it [$lb_lib NewPackagesIter $lb_st]
    if {$lb_it eq "" || $lb_it eq "NULL"} { set lb_it NULL ; error "no package iterator for $lb_olb" }
    set lb_n 0
    while {1} {
        if {[incr lb_n] > 5000} {            ;# ★ 一定要有上限
            lappend lb_out "(stopped at 5000, list is incomplete)"
            break
        }
        set lb_pkg [$lb_it NextPackage $lb_st]
        if {$lb_pkg eq "NULL"} break
        set lb_b [DboTclHelper_sMakeCString]
        $lb_pkg GetName $lb_b
        lappend lb_out [DboTclHelper_sGetConstCharPtr $lb_b]
    }
} lb_msg]

# 成功、失敗都要收：iterator、library、session、DboState，最後才是 sMake* 的配置
if {$lb_it  ne "NULL"} { delete_DboLibPackagesIter $lb_it }
if {$lb_lib ne "NULL"} { $lb_sess RemoveLib $lb_lib }
delete_DboSession $lb_sess
$lb_st -delete
DboTclHelper_sReleaseAllCreatedPtrs
if {$lb_rc} { error $lb_msg }
return $lb_out
````

## Gotchas

- ★★ **名稱型** iterator（NewPartNamesIter / NewPackageNamesIter）的 `NextName` 回的是 **DboState 物件**，不是整數。用 `== 0` 測 → 永遠不成立 → 無窮迴圈 + 洩漏 → Capture 永久卡死。這就是 2026-07-31 弄死 session 的那一行。正確寫法：`set st [$it NextName $s] ; if {[$st Failed]} break`。
- ★ 每個迴圈都要加硬上限。上限不能讓錯的終止式變對，但能把「永久卡死」變成「回傳截斷結果」。
- ★★ **`DboPackage` 上有 `NewDevicesIter` 與 `NewPartsIter`，沒有 `NewCellsIter`**。⚠ **provenance 更正**：這一條先前掛的是「live, 2026-08-01 確認」，但那個標籤是從 brief 抄來的、沒有人在真機上驗過 —— 而 live 標籤存在的意義正是為了擋這種事。**事實本身是對的**，2026-08-01 用兩個互相獨立的靜態來源各查一次：(1) `capture_api` 的 API 索引（`api_index.json`）裡 `dbClasses.DboPackage.methods` 共 29 個，其中 `New*Iter` 只有 `NewAliasesIter` / `NewDevicesIter` / `NewPartsIter`；(2) Cadence 的 Capture Tcl 應用說明裡 `class DboPackage(DboLibObject)` 區塊只宣告 `NewDevicesIter` 與 `NewPartsIter`，而 `NewCellsIter` 出現在 **`DboLib`** 的區塊裡（回傳 `DboLibCellsIter`）—— 是 class 認錯，不是方法不存在。所以正確的標籤是**索引 + 手冊核對**，不是 live。會需要往下走到 device 這一層，最常見的理由是 `PlacePart` 的 device 參數 —— 那個參數猜錯就是一個 modal dialog，而且**單一 device 的 package 它的 device 名字是空字串**。取名字的形狀跟 package 一樣，`$lD GetName <CString out-param>`。完整用法見 topic `useraction`。
- DboDesign 繼承自 DboLib，所以同一組呼叫對 .dsn 也適用（拿到的是設計的 cache 內容）。
- ★★★ **檔案已經在 GUI 開著，也一樣用私有 session 讀，不要改用 live session 的 `GetOpenLib`。**對 `GetOpenLib` 拿到的物件跑 `NewPackagesIter`，曾讓 Capture 當場閃退；同一天用私有 session 掃過幾十個 .olb 沒有出事（live, 2026-08-06，見 `libpart`）。私有 session 讀的是磁碟上的版本，GUI 裡還沒存檔的修改看不到；它只用來讀，不要拿它存檔。
- ★★★ **`DboSession GetLib` 給一個不存在的 .olb 路徑（打錯字也算），Capture 會先卡住、再自己跳 quit unexpectedly 結束**，沒有 WER 紀錄也沒有 dump，使用者的 session 就沒了。呼叫前一律先檢查檔案在不在（上面 Code 用 `file isfile`；`<install>` 換成實際的安裝資料夾，名稱不一定是 `SPB_17.2`），腳本邏輯先用離線的 `tkinter.Tcl()` 測；也不要拿故意錯的輸入去探活的 Capture 的 Dbo API。故意讓 GUI 跳框倒是可以（例如 `Open` 不存在的路徑得 `ORCAP-1240`，用 `capture_dialog` 按掉）。（live, 2026-08-31、2026-09-01）
- ★ **package 的 `NextPart`／`NextDevice` 走完時回 NULL、status 是 `OK=0`、Code 1022（`ORDBDLL-1022`，正常結束）。**「第二次 NextPart 回 NULL」這類檢查要把 1022 當成清單結束，其他代碼才是失敗（同一個 build 的怪癖見 `netparts` 的 degraded）。（live, 2026-11-17）上面 Code 沒有檢查 `NextPackage` 回 NULL 時的代碼，清單可能不完整；`NextPackage` 的結束代碼沒有量過。
