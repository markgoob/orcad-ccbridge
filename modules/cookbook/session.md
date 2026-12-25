---
id: session
order: 00
kind: cookbook
title: 接上 session、拿到「現在這個」design（★ GetActiveDesign 不可信）
summary: 接上 session、拿到「現在這個」design（★ GetActiveDesign 不可信）
tags: recipe
---

## Verified

實測通過 (live, 2026-08-01, Capture 17.2, TEST.opj 開著)：schematic page 是 active MDI child 時 GetActiveDesign 回 **NULL**、GetActivePMDesign 回有效 handle、IsSchematicViewActive 回 1，三者同時成立。**修正**：舊版這裡寫「GetActiveDesign 回 NULL（只開 Start Page 時）」，那個括號是錯的 —— 它在正常工作狀態下也回 NULL。Code 裡 `NewDesignsIter` 回 `NULL` 或空字串就報錯的檢查，只在 tclsh 用替身測過

## Signatures

- $::DboSession_s_pDboSession            # 全域 raw pointer
- DboSession -this $lSession             # 必須先 re-wrap 才能用物件語法
- $lSession GetActiveDesign              # ⚠ 不可信，見坑；回 DboDesign 或 NULL
- GetActivePMDesign                      # ★ 這個才穩；user-action 層的指令
- $lSession NewDesignsIter status        # -> delete_DboSessionDesignsIter
- $lSession NewLibsIter status           # -> delete_DboSessionLibsIter

## Code

````tcl
# ★★ 永遠用 fallback chain，不要單押 GetActiveDesign。
#    這是 capbridge_lib.tcl 的 ::ccbx::activeDesign 實際在做的事。
# 注意：結束時會釋放直譯器裡所有 DboTclHelper_sMake* 緩衝區，先前配置的也會失效；
# 要用的字串先解成 Tcl 值。
set lSession $::DboSession_s_pDboSession
DboSession -this $lSession          ;# 少這行，物件語法會 dispatch 失敗
set lStatus [DboState]

set lDesign ""
# 1) 先問 GetActiveDesign。它「有值就是對的」，只是常常沒值。
if {![catch {set lD [$lSession GetActiveDesign]}] && $lD ne "NULL" && $lD ne ""} {
    set lDesign $lD
}
# 2) 沒值就問 GetActivePMDesign。schematic page 在前景時只有這個有答案。
if {$lDesign eq ""} {
    if {![catch {set lD [GetActivePMDesign]}] && $lD ne "NULL" && $lD ne ""} {
        set lDesign $lD
    }
}
# 3) 都沒有，才退到「session 裡的第一個 design」。
#    ⚠ 開著不只一個 design 時，「第一個」是猜的 —— 一定要讓呼叫端知道。
#    capbridge_lib.tcl 在這裡呼叫 ::ccbx::degrade，讓回覆的 #status 帶上
#    `degraded` 並指名發生了什麼；手寫時請自己回報，不要安靜地猜。
if {$lDesign eq ""} {
    set lIt [$lSession NewDesignsIter $lStatus]
    if {$lIt eq "" || $lIt eq "NULL"} {
        $lStatus -delete
        error "cannot list the open designs"      ;# ← 不是「沒有 design 開著」
    }
    set lN 0
    while {[incr lN] <= 5000} {
        set lD [$lIt NextDesign $lStatus]
        if {$lD eq "NULL"} { break }
        if {$lDesign eq ""} { set lDesign $lD }
    }
    delete_DboSessionDesignsIter $lIt
}

if {$lDesign eq ""} {
    $lStatus -delete
    return "no design open at all"      ;# ← 跟「找不到 active design」不是同一件事
}
set lName [DboTclHelper_sMakeCString]
$lDesign GetName $lName
set lOut [DboTclHelper_sGetConstCharPtr $lName]
$lStatus -delete
DboTclHelper_sReleaseAllCreatedPtrs
return $lOut
````

## Gotchas

- ★★★ **一個 session 可以同時開很多個 design，而 fallback chain 只會給你「作用中」那一個。**live 2026-08-05 實測同時開著三個（`TEST.DSN` / `DESIGN1.DSN` / `DESIGN2.DSN`），`NewDesignsIter` 三個都列得出來，但 `GetActiveDesign`/`GetActivePMDesign` 只回其中一個 —— **而且使用者在 GUI 點一下就會換人**。
  這對唯讀查詢只是「看錯設計」，對**破壞性操作就是刪錯設計**。所以任何會改內容的程序都應該收一個「期望的設計名稱」參數，動手前先比對：

  ````tcl
  # 比對的作法同 ::ccbp::_checkDesign：不符就回錯誤，不做事。
  # 會刪東西的 proc 連「沒給 expect」也要拒絕，::ccbp::clearpages 就是這樣。
  proc myproc {args expect} {
      if {[string trim $expect] eq ""} { return "ERR expect is required" }
      set actual [::ccbp::activedesign]          ;# 回 design 的完整路徑
      if {![string equal -nocase [string trim $actual] [string trim $expect]]} {
          return "ERR wrong design is active. expected: $expect / active: $actual"
      }
      # ... 這裡才安全 ...
  }
  ````

  呼叫端（GUI）在建立/選定設計後把名字記下來，之後每一個 mutating 呼叫都把它傳回去。
  對抗式驗證過：`DESIGN2.DSN` 作用中時，把 `clearpages`/`caparray` 指向 `TEST.DSN`，兩個都拒絕執行，`TEST.DSN` 毫髮無傷。
  ⚠ 用**完整路徑**比對，不要用檔名 —— 不同資料夾下同名的 `DESIGN1.DSN` 很常見。
  ⚠ 路徑要傳進 Tcl 就用 `{...}` 大括號字面值。大括號內反斜線是字面保留的，所以 Windows 路徑**本來就安全**；真正會出事的只有「未成對的大括號」與「**結尾**的反斜線」（後者會跳脫掉右大括號）。2026-08-05 有一版把所有反斜線都當危險字元擋掉，結果每一條真實設計路徑都被拒絕。

- ★★★ **`GetActiveDesign` 追的是 project-manager 視窗，不是「哪個 design 載入了」。它在最正常的工作狀態下回 NULL。**live, 2026-08-01 實測，同一個 session、同一個 design：
    - schematic page 是 active MDI child（＝一般在畫圖的狀態）→ **NULL**
    - project manager / Start Page 是 active → 有效 handle
    - `GetActivePMDesign` → **兩種情況都有效**
    
    所以任何「NULL 就當作沒 design」的寫法，在使用者真的在看 schematic 時會全數失效。
- ★★★ **這個坑造成過本專案最糟的一次輸出，值得記住它的形狀：**`::ccbx::activeDesign` 舊版在 NULL 時回 `""`，而每個呼叫端都把 `""` 當成「就 return 吧」—— 於是 schematics / pages / parts / pins / wires / nets / hier / props **全部**回 `#status ok` 加 **零列**，而畫面上明明有三條 wire，直接對 GetActivePage 下 NewWiresIter 也找得到。**錯的答案被蓋上成功的章。** 這比報錯糟得多，因為沒有任何跡象叫你去懷疑它。已於 2026-08-01 用上面的 fallback chain 修掉。
- ★★ **「沒有 design 開著」跟「我找不到 design」必須分開回報。** 前者是事實，後者是本工具的失敗。混成同一個空回覆，就是上面那個 bug 的成因。fallback 走到第 3 步時 `capbridge_lib.tcl` 會發 `degrade` note，而且開著超過一個 design 時 note 會**明講這是猜的**。
- ★ 少了 `DboSession -this` 就會失敗：全域裡是 raw pointer，SWIG wrapper 還沒註冊它。
- 在 Capture 裡**不可以** delete 這個 session；那是 GUI 的。自己用 `DboTclHelper_sCreateSession` 開的才要 delete。
- ★★ **只開 Start Page 時 `GetActivePMDesign` 回 NULL、`IsSchematicViewActive` 回 0 —— 這是 bridge 最常見的狀態。** 這是本專案最早記下來的一條坑，**跟上面 `GetActiveDesign` 那條是兩件事**，要合起來讀才不會把它們搞混：
    - **完全沒有設計開著**（只有 Start Page）：`GetActiveDesign` 與 `GetActivePMDesign` **兩個都回 NULL**，`IsSchematicViewActive` = 0。這時候「status ok、零列」是**正確答案**，不是故障。（此半條沿用舊有的離線推導，**沒有**真機重量 —— 要量它得把設計關掉，而這一輪不准動使用者的 session。）
    - **設計開著、但 active 的是 schematic page**：只有 `GetActiveDesign` 回 NULL，`GetActivePMDesign` **有效**，`IsSchematicViewActive` = 1。這時候回零列就是**錯的** —— 那正是 2026-08-01 修掉的缺陷。（此半條 live, 2026-08-01 量到。）
    所以 **`active_design` 是 NULL 這件事本身不帶資訊**：它可能代表「沒東西」，也可能代表「有東西但我看錯窗」。一定要配 `active_pm_design` 與 `open_design` 一起判讀。
- ★ 最便宜的狀態檢查是 `capture_inspect what=summary`：它同時給你 `active_design`（可能是 NULL）、`active_pm_design`、`open_design`、`schematic_view_active`。live, 2026-08-01 這四列分別是 `NULL` / 有效 handle / `<design-dir>\TEST.DSN`（設計檔的完整路徑）/ `1` —— **第一列跟第四列同時成立**，這就是這條坑的整個樣子。
- ★★ **`OPage` 也吃 active PM design，而且開錯了不報錯**（live, 2026-12-01）：上一版產生的專案還開著、頁名一樣時，`OPage` 開到它，接著的 `PlaceWire` 全部畫進去。產生器流程乾脆重開 Capture、只開目標專案（只限沒有使用者未存工作的 Capture，先問過使用者，`Stop-Process` 不會問要不要存；重開時「projects not properly closed」按取消），見 `multipage`。
