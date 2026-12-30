# `::ccbp::caparray`：整頁去耦電容陣列

[← 回首頁](../README.md)

日期標記（例如 `live 2026-08-01`）的意思見[驗證狀態](verification.md#證據等級)；app note 指 Cadence 的 Capture Tcl 應用說明。

![一次呼叫產生 SUMMARY 頁與每條電源網一組的電容頁](images/caparray.svg)

圖裡的位置、編號與文字，取自產生器在離線替身上的實際輸出，只畫出頁面的局部；零件與接地符號是示意。

`capbridge_caparray.tcl` 把 2026-08-03 量出來的建頁 recipe 包成一次呼叫。它不透過 MCP 工具
註冊，用 `capture_eval` 送兩個 request：

```tcl
source {<repo>/capbridge_caparray.tcl}
::ccbp::caparray {
    {VDD_CORE  C1   100 0.1u}
    {VDD_CORE  C101  50 0.01u}
    {VDD_IO    C151 400 0.01u  C0201}
    {VDD_IO    C551 300 1u     C0402}
} C0201 VSS {<work>\MY_DESIGN.DSN}
```

spec 後面依序是預設 footprint、接地 net 與 `expect`，也就是目標設計的完整路徑。作用中的設計和
`expect` 不同就拒絕執行；比對不分大小寫，但 `/` 與 `\` 視為不同，所以照 `::ccbp::activedesign` 回傳的
寫法填。⚠ 省略 `expect` 就完全不檢查，同時開著好幾份設計時，頁面會建進、存進當下作用中的那一份。

spec 是 `{netName refdesStart qty value ?footprint? ?type?}` 的列表，`type` 是 `CAP`（預設）、`TRI`（4 pad 穿心）
或 `RES`（對地電阻）。規則：

* 一條 net 一組頁，頁名就是 net 名，溢出的續頁叫 `Net (2)`、`Net (3)`。每頁都放一個同名 Port，
  同名 port 在 Capture 裡本來就是同一條 net，所以跨頁自動接起來。
* 每頁右上角放該頁的統計，value、footprint 與 type 都相同的合成一行。
* refdes 可以給完整編號（`C123`），也可以只給前綴（`C`），後者從 root schematic 裡該前綴的最大號加 1 起編，
  其他 schematic 不掃。自動編號不會避開同一份 spec 裡明確指定的號碼，兩種寫法混用同一個前綴時可能重號，
  整批就會 `ABORT`。
* 第 5 欄可以指定該筆的 footprint。一律由上往下填滿一欄再換下一欄，value、footprint 或 type 一變就換
  新欄，所以一欄只會有一種組合。
* 所有檢查（記錄格式、qty、refdes 語法、spec 內重號、和 root schematic 現有零件的重號、要建的頁和現有頁的
  頁名衝突，含溢出頁）都在第一個寫入之前跑完，任何一項失敗就整批 ABORT，設計不動。頁名檢查有兩種情況抓不到：
  網名剛好像 `VDD (2)` 這種溢出頁名稱時，兩個要建的頁互相同名不會被發現；摘要超過一頁時，`SUMMARY (2)` 等續頁
  沒有檢查。
* 每頁放完零件存一次、拉完線再存一次。零件放完那次存檔成功之後才當掉，最多丟當頁的線；在那之前當掉，
  當頁的零件也會不見。
* root schematic 必須叫 `SCHEMATIC1`。改過名的設計，頁面與零件照樣會建立並存檔，但不會接線。
* 回覆的最後一行是 `RESULT placed=<n> saved=<n> warn=<n> fail=<n>`，`fail=0` 而且 `warn=0` 才算完成：
  零件沒放上去、線沒接上，都只計入 `warn`。`ABORT` 與 `ERR` 的回覆沒有這一行。

同一個檔裡的 `::ccbp::clearpages <force> <expect>` 會刪掉目標設計 root schematic 的每一頁，直接存回
原檔，不留備份。`expect` 必填，沒帶就回 `ERR`，一頁都不刪。

畫布是 A1 橫式（33110 × 23386 mils）。`NewPage` 出來的頁預設是 1100 × 850 mils，內容放在頁界外
時 ZoomAll 看起來像壞掉，其實是頁太小。

⚠ 目前程式碼裡的每頁欄數與列數寫在 `capbridge_caparray.tcl` 開頭的註解。2026-08-03 live 驗過的
是較早的 5 欄 × 30 列格局：超過一頁的自動編號溢出成兩頁、數百顆混用 footprint 排成多欄多頁、
四種 validation abort、`DeletePage` 清理，都在那次量過。

完整簽名、坑與兩次讓 Capture 直接消失的寫法，在 `capture_cookbook(topic="caparray")`。
