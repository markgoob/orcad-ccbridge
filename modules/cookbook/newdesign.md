---
id: newdesign
order: 18
kind: cookbook
title: ★★ GUI 層的開檔／新建 design，以及它們會叫出的對話框
summary: capNewProject／capOpenProject 會跳 modal dialog；capNewDesign（無參數）不跳框，直接在 cwd 建檔並開啟；含安全模式對話框與按鈕比對規則
tags: recipe, gui, dialog
---

## Verified

實測通過 (live, 2026-09-04): Capture 17.2。`capNewProject` / `capOpenProject` 各跳一個 modal dialog；`capNewDesign` **無參數就在當下 cwd 寫出 `DESIGN1.DSN` + `Design1.opj` + `.DSNlck` 並開啟它**；`CloseProject` 呼叫兩次仍未關掉專案；`QUESTION(ORCAP-2151)` 存檔詢問與「Capture Custom Launch」安全模式對話框都以 `capture_dialog` 讀內文後具名按鈕關掉。三個 `capNew*` / `capOpen*` 都**不在 Cadence 的 Capture Tcl 應用說明裡**（`capture_doc` 查無），存在性由 `info commands` 確認。

## Signatures

- `info commands cap*Project*` → `capNewProject` `capOpenProject` `capGetProjectPath` `capSaveCompleteProject` `capGetProjectType` `capIsPSpiceProject` `capGetProjectString` `capSetProjectString`
- `info commands *NewDesign*` → `capNewDesign` `DboSession_NewDesignsIter`
- `CloseProject()` — 應用說明有列，無參數。**它關的是頁面，不是專案**
- `capture_dialog action='read'` → 每個可見 dialog 的 title、完整內文、每個按鈕的標籤與 hwnd
- `capture_dialog action='dismiss' hwnd=<n> button=<完整標籤>` — 標籤去掉 `&` 之後**整串**比對

## Code

````tcl
# 這一節示範的是「怎麼安全地看」，不是「怎麼呼叫」。
#
# ★★ 不要用「不帶參數呼叫看它抱怨什麼」去問簽名。這三個指令沒有一個會回 usage
# 字串：capNewProject 與 capOpenProject 會跳 modal dialog 把 bridge 擋死，
# capNewDesign 會直接在磁碟上建檔。純列舉名字是安全的，呼叫不是。
list closeish=[info commands *Close*] \
     projectish=[info commands cap*Project*] \
     designish=[info commands *NewDesign*]

# 想知道某個名字是不是 Tcl proc（是的話 info args 就有簽名，零風險）：
foreach c {capNewProject capNewDesign capOpenProject} {
    set kind [expr {[llength [info procs $c]] ? "tcl-proc" : "compiled"}]
    puts "$c : $kind"          ;# 2026-09-04 三個都是 compiled，問不到簽名
}
````

被擋住之後的固定順序（live 2026-09-04 走過四次，每次都成立）：

````tcl
# 1) 先讀，不要按。OrCAD 的錯誤框標題一律是 'OrCAD Capture'，真正的訊息在子 STATIC。
#    capture_dialog action='read'
#
# 2) 具名關掉。button 要傳「去掉 & 之後的完整標籤」：
#    否(&N)  →  傳 '否(N)'      ← 只傳 '否' 會被拒絕
#    取消    →  傳 '取消'
#    按「否」之前，先讀對話框內容並問過使用者：「否」會放棄未存檔的修改。
#    capture_dialog action='dismiss' hwnd=<上一步的 hwnd> button='否(N)'
#
# 3) 關掉之後再讀一次。關掉一個 OrCAD 對話框常常會冒出下一個，
#    而且**被放棄的那個請求會從中斷處繼續跑**（見 Gotchas 第一條）。
#
# 4) capture_status 確認 PID 沒變。PID 變了代表 session 死過又被 auto-launch 換掉，
#    而換掉之後的讀取看起來完全正常。
````

## Gotchas

- ★★★ **一個 request 裡連續呼叫多個會跳 dialog 的指令，會排隊。** live 2026-09-04：一個 `foreach` 迴圈依序呼叫 `capNewProject` / `capNewDesign` / `capOpenProject`。第一個跳 dialog、client 逾時放棄；把 dialog 關掉之後，**那個被放棄的請求從中斷處繼續**，於是 `capNewDesign` 執行、`capOpenProject` 再跳第二個 dialog。逾時不等於取消——`capture_eval` 的錯誤訊息本身就寫著這件事，而它是對的。探測性的呼叫一次只送一個。
- ★★★ **`capNewDesign` 無參數會真的建檔，位置是當下的 cwd。** live 2026-09-04 產出 `DESIGN1.DSN`（9,728 B，存過之後 15,872 B）、`Design1.opj`（209 B）、`DESIGN1.DSNlck`，並把它設成 open design，`IsSchematicViewActive` 從 0 變 1。它**不會**先問你要建在哪。而 cwd 不穩定（失敗的 `Open` 會搬走它，見 topic `useraction`），所以「建在哪裡」實際上是不可預測的。
- ★★ **cwd 會被「取消的檔案對話框」搬走，不只被失敗的 `Open` 搬走。** live 2026-09-04：`capOpenProject` 叫出 `Open Project` 檔案對話框，按「取消」——**一個檔案都沒開**，cwd 卻從 `C:/Cadence/SPB_17.2/tools/bin` 變成該對話框上次停留的目錄。觸發面比失敗的 `Open` 更寬。用 `capture_status` 的 cwd 行在每次可疑操作前後各讀一次。
- ★★ **`CloseProject()` 關的是頁面，不是專案。** live 2026-09-04：第一次呼叫跳出 `QUESTION(ORCAP-2151): Save changes to Schematic Page SCRATCH1?`，答「否」之後頁面關掉；`capture_inspect what=summary` 顯示 `active_design` 仍指向同一個 `.DSN`。**第二次呼叫回 `rc=0`、輸出空字串，設計依然開著。**（`tricap` 2026-08-06 的那一次，`CloseProject` 按否再 `Open`，讀回的是磁碟版本；兩次結果不同，不要假設設計已經關掉。）想真的把設計關掉、好刪掉磁碟上的檔案，目前沒有量到可用的程式化路徑——由人在 GUI 裡 File > Close Project 或正常結束 Capture。
- ★★ **`capture_dialog` 的按鈕比對是整串、不是子字串，而且這是刻意的。** 傳 `否` 會被拒絕並把三個候選列出來（`是(&Y)`、`否(&N)`、`取消`），要傳 `否(N)`。看起來囉唆，但它擋掉的是 `OK` 對上 `OK to All` 這種「差一個字、差全部」的誤按。中文版 Capture 的按鈕標籤是中文，不要假設是 `Yes`/`No`。
- ★★ **「Capture Custom Launch」安全模式對話框：一定按 NO。** 前一次沒有正常結束就會在下次啟動跳出來，內文是「Capture has detected that it did not launch properly in the previous session」。清單裡 **`Skip Custom TCL scripts` 預設就是勾的**，按 YES 會把 autoload 靜默關掉——Capture 開得起來、畫面完全正常、bridge 永遠不回應，而且哪裡都不報錯。按 NO 走預設模式。live 2026-09-04 撞到並確認。
- ★ **`autoload.log` 出現 `loaded from:` 不代表 bridge 起來了。** 那一行是在 source `capbridge.tcl` **之前**寫的，只證明 shim 跑了。source 失敗會多一行 `ERROR sourcing capbridge.tcl:`；兩行都有卻仍然連不上，就往 modal dialog 或行程已死的方向查，不要重裝 shim。
- ★ **`capture_launch` 回報「bridge never answered」時，先查行程還在不在。** live 2026-09-04 第一次啟動：autoload 寫了 log、Capture 卻在等待期間消失，事件記錄裡沒有任何當機紀錄。第二次啟動才跳出安全模式對話框——也就是說第一次的失敗是**因為**有東西擋著而不是 shim 壞掉。
- 純列舉指令名（`info commands`）不會叫出任何對話框，`capture_doc` 只讀使用者自行產生或放置的本機索引與應用說明（見 README）；`capture_api` 讀本機索引，預設還會向執行中的 Capture 查一次名字存不存在（傳 `live=false` 就不查），不會叫出對話框。要確認一個名字存不存在，永遠先走這三條。
- ★★ **`Open {x.DSN}`（旁邊沒有 .opj）會跳多選項的「Select Project Type」（單次觀察，一份設計）。** live 2026-11-17（Capture 17.2-2016）：對一份既有設計的複本（沒有專案檔）下 `Open`，bridge 120 秒沒有回應；`capture_dialog` 讀到標題 `Select Project Type`、內文 `Choose the type of associated project (.opj) to reference this design file.`，按鈕有 `&PC Board Wizard`、`Programmable &Logic Wizard`、`PSpice &Analog or Mixed A/D`、`&Schematic`、`OK`、`Associate Project To`、`Cancel`、`&Help`、`Tip for New Users`。只試過按 `Cancel`：設計**仍然載入**（`what=summary` 的 `active_design` 是它），但 `active_pm_design` 是 NULL，`OPage` 回 `RuntimeError Cannot Obtain ActivePM`，所以走 `OPage`→`PlaceWire` 這條路拉不了線（其他開頁方式沒有試）。pagedelete 也記過同一件事。在 .DSN 旁寫一份 .opj（範本見 `multisection`）再 `Open {x.opj}` 就不會問、`OPage` 正常 —— 同一天先在上面那份既有設計的複本上這樣做成功（`Open` 回 `done`、`OPage` 後 schematic view active），之後 `multisection` 新建的設計也都走這條路（證據見 `multisection` 的 Verified）；不同結構的既有設計沒有再試。但寫 .opj 一樣會在設計資料夾留檔，而且 `multisection` 的範本把專案型別定成 PCB、還列了一筆同名 .olb：對使用者既有的設計要先問，範本的 .olb 那筆換成實際的庫或拿掉。要建哪一種專案是使用者的決定，這個框不要自動按。
- ★★ **「Capture has detected projects that were not properly closed. They will be automatically re-loaded.」（確定／取消）的答案看情境**（live, 2026-12-01，17.2）：要把上次開著的專案重新開回來 → 確定（`caparray` / `winread` 的情境；`caparray` 實測載回的是上次存檔的狀態，沒存的頁不會回來，若接著跳 `ORCAP-1680`，照 `pagedelete` 先問使用者）；要乾淨的 session 跑產生器 → **取消**，否則上一版同名頁的專案全部載回來，`OPage` / `PlaceWire` 會畫進錯的 design 而且不報錯（`multipage`）。⚠ `tools/capwatch.ps1 -Mode auto` 對這個框按的是確定（id 1）：產生器重開 Capture 時不要用 `-Mode auto` 在背景跑它（預設的 report 只記錄、不按），否則它會搶先按下確定，把舊專案載回來。
- ★ **`Menu "File::Close Project"` 回 `No MenuID Found`**（live, 2026-12-01，17.2），跟上面的 `CloseProject()` 一樣關不掉專案。
- ★★ **Capture 25.1 的啟動對話框多兩個**：`Capture Custom Launch`（同樣按 No）之後還有 `25.1 Capture CIS Product Choices`（選 `OrCAD X Capture`，**不要勾 `Use as default`**，那是使用者的持久設定）和 `Cadence Login`（帳號登入頁，交給使用者處理，不要替使用者操作），最後才是 projects not properly closed。25.1 沒有 bridge，PDF 匯出的流程見 `pdfexport`。
- ★★ **測試可能動到使用者設定時，要在「第一次」啟動 Capture 之前就備份（記 hash）。**Capture 會改寫 `Capture.ini`（正常結束時寫回），Start Page 的最近清單在 `spinfo.ini`（不在 Capture.ini）；第一次啟動後才備份就回不到原狀。兩個都備份、測完還原。開測試用的 .dsn 也會進最近開啟清單，測完檢查並清掉指向 scratch 路徑的項目（推論，沒查證寫在哪個檔）。Select Folder、`ORCAP-1045`、Save Files In Project 這類多選項的框只記錄、不替使用者按，按「取消／否」也是一種選擇。（live, 2026-11-16～2026-11-17）
- ★★ **17.2／17.4 在某個帳號下第一次啟動，也會停在 `Cadence Product Choices`（不只 25.1），而且是在 autoload 之前**，所以等 bridge 的 launcher（例如 180 秒）只會逾時。要讓人選產品；17.2 的 `Use as default` 存在 `HKCU/Software/Cadence Design Systems/Interchange/17.2.0` 底下的 `Product Data/Feature_Translation_Capture` 與 `Suite Data/Feature_Translation`（值都是 `Capture`）。這兩個登錄值是使用者的持久設定（同上面「Capture 25.1 的啟動對話框多兩個」那條），替使用者匯入之前要先徵得同意。`capture -product=<name>` 只在 25.1 的文件出現過。（live, 2026-10-22（17.2，從沒開過 Capture 的帳號）、2026-11-24（17.4））
