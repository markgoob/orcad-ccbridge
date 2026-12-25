---
id: pagedelete
order: 17
kind: cookbook
title: ★★★ 批次刪 schematic page（可用，但兩個坑會殺掉整個 session）
summary: ★★★ 批次刪 schematic page（可用，但兩個坑會殺掉整個 session）
tags: recipe
---

## Verified

實測通過 (live, 2026-09-01, Capture 17.2, 一份使用者專案設計的複本，數十頁、數十 MB 等級)：**批次刪頁走 Dbo 層是可行的，而且端到端驗收過。**同一天為了查清楚，在複本上做了完整的對照實驗，過程中弄死 Capture 四次。

**最終驗收（全部在複本上，使用者原檔 md5 全程未變）：**

| 步驟 | 結果 |
|---|---|
| 開整份設計、開一個頁面 view、跑 `prune -commit 1` | 安全閥拒絕（`IsSchematicViewActive=1`） |
| `capclosepages.ps1` 關掉頁面視窗並輪詢確認 | 1 個關掉，專案管理員與 Start Page 留著 |
| `prune -commit 1` | **不符合 pattern 的頁全刪，0 失敗**，重掃只剩保留頁 |
| 刪除後 `capture_inspect what=pages` | 正常，列數等於保留頁數 |
| `MarkAllLibForSave` + `SaveDesign` | 兩個都 OK=1，檔案大約縮成一半 |
| 重開 Capture、從磁碟重讀存好的檔 | 只剩保留頁，全部符合 pattern，沒有不符合的頁 |
| 保留頁逐頁比對 parts/wires 與 pristine | **保留頁全部完全相同**，無多餘頁、無遺漏頁 |

⚠ 上表的 `prune` 是 2026-09-01 的版本。現在的 `prune` 另外要求 `-design`、會判別走訪是不是正常結束、刪完會核對頁名，連同下面 Code 的四段流程，在 2026-12-23 真機跑過（live，17.2，測試設計）：不帶 `-design` 或給錯都拒絕，三頁刪掉、三頁保留，保留頁的零件數與線數不變，第 4 段存檔回 `OK=1`。四段流程存出來的檔沒有另外從磁碟重讀；同一天 `standalone/` 的刪頁工具兩版重讀過，正好剩保留的三頁，零件數與線數不變。走訪中途失敗、刪後頁名不符這些錯誤路徑，仍只在替身上測過（`mock/page_filter_test.tcl`）。2026-12-24 用當時的 Code 又跑過一次（live，17.2，測試設計）：四段流程結果相同，`changed` 與 `missing` 都是空的；`-limit abc`、`-limit 0`、`-limit` 沒給值、`-mark yes` 都在刪除之前就報錯，六頁都還在。`missing` 真的列出缺頁的情況，以及「刪頁結果不明就停」，只在替身上測過。那次之後，第 1～3 段加了核對：第 1 段要在報表裡找得到 design 那一行，第 2 段的 pattern 與設計要和最近一次預覽相同，第 3 段要接在沒有報錯的第 2 段之後（`failed` 不是 0 不會被擋，要自己看），而且讀到的是同一份設計。這些核對只在 tclsh 用替身測過，沒有在真機跑過；核對通過時，送給 Capture 的呼叫與順序沒有變。

**兩個會殺掉 session 的坑，都在下面的 Gotchas。第一個跟刪頁完全無關，卻害我把三次崩潰誤診成 `DeletePage` 的錯，寫錯 cookbook 兩次。**

## Signatures

- `$sch DeletePage $pg`                      # (self, pPage) → DboState。乾淨環境下真的可用
- `$session MarkAllLibForSave $design`       # 存檔前必要
- `$session SaveDesign $design`              # 兩個都要 OK=1
- `IsSchematicViewActive`                    # 0 才可以刪；1 一定要先關視窗，查不到也不要刪
- `OPage SCHEMATIC1 {頁名}`                  # 開頁 + 變 active，需要專案管理員（沒有 .opj 會 `Cannot Obtain ActivePM`）
- `QUESTION(ORCAP-1680)`                     # 崩潰後重開會問要不要存回，是=6 否=7，**先問使用者**（見坑）
- `source -encoding utf-8 {path}`            # 例如繁體中文 Windows 上 Capture 的 [encoding system] 是 cp950

工具（`tools/`，2026-09-01 實測過當時的版本；`page_filter.tcl` 在 2026-12-23 又實測過）。⚠ 這三支都作用在執行中的 Capture 上：`capwatch.ps1 -Mode auto` 會按對話框、`capclosepages.ps1` 會關視窗、`prune -commit 1` 會刪頁。只對複本或可以丟掉的 session 使用：

- `page_filter.tcl`   — regex 篩頁（要保留的頁名 pattern 必須自己給）、`prune` 刪頁（預設 dry run；`-commit 1` 必須帶 `-design <設計的完整路徑>`，和作用中的設計不同就拒絕）、`pagestats` 驗收。參數不成對、`-commit`／`-mark` 不是 0 或 1、`-limit`／`-guard` 不是正整數，都會在讀設計之前報錯；不給 `-limit` 就沒有上限。刪頁結果不明時停止刪後面的頁、列出該頁已消失或仍在，並以錯誤結束
- `capwatch.ps1`      — 每 N 秒掃一次 `#32770`，**預設只記錄，不按任何鈕**；加 `-Mode auto` 才會按允許清單上的框。存檔詢問與 `ORCAP-1680` 在兩種模式都只標 BLOCKED，留給人決定。只支援同時開著一個 Capture
- `capclosepages.ps1` — 關掉頁面 MDI 視窗並**輪詢到真的關完**（WM_CLOSE 是非同步的，固定 sleep 是 race）。只支援同時開著一個 Capture：有兩個以上時會說明原因並以 exit 3 結束，不動任何視窗，這時頁面可能還開著，不要接著刪頁。印出 `MDI children (0)` 時它判斷不了有沒有頁面開著，雖然是 exit 0 也不要接著刪頁

## Code

````tcl
# =====================================================================
# 分四段，一次只送一段：看完這一段的結果、由人確認之後，才送下一段。
# 每段結尾都有 return，所以整塊一起送出也只會執行第 1 段（只讀）。
# =====================================================================
# 事前準備，在 Capture 外面做：
#   a) 先把自己要留的修改存檔，再備份 .DSN，而且用 md5sum 量過。「我有備份」跟
#      「備份跟原檔一樣」是兩件事。刪完之後「關掉設計不存」回到的是上次存檔的
#      內容，執行前還沒存的修改也會一起不見。
#   b) 把頁面視窗關乾淨：
#          .\tools\capclosepages.ps1
#      輸出是 MDI children (0) 時它判斷不了，雖然 exit 0 也不要往下做。
#      它預設只關標題長得像 "/ - (SCHEMATIC1 : 頁名)" 的 MDI child，
#      專案管理員與 Start Page 不動（關掉專案管理員會把設計一起帶走）。
#      prune 自己也會檢查 IsSchematicViewActive，不是 0 或查不到就拒絕。

# ---- 第 1 段：預覽，只讀 ----
# pattern 是「要保留」的頁名 regex，這裡的 ^KEEP_ 是範例。改了這一行，第 2 段也要照抄一次。
set ::pd_keep {^KEEP_}
unset -nocomplain ::pd_seen ::pd_done       ;# 這次預覽跑完之前，第 2、3 段都不能送
source -encoding utf-8 {<repo>/tools/page_filter.tcl}
set ::pd_before [::pgf::pagestats]          ;# 刪之前每一頁的 {頁名 零件數 wire數}
set ::pd_text [::pgf::prune -pattern $::pd_keep]
if {![regexp -line {^design +: (.*)$} $::pd_text -> ::pd_name]} { error "no design line in the preview" }
set ::pd_seen [list $::pd_keep $::pd_name]  ;# 給第 2 段核對：預覽用的 pattern 與設計
return "$::pd_text\n\nbefore: $::pd_before"

# ---- 第 2 段：刪除，只改記憶體、不存檔 ----
# 人要先確認第 1 段印出的 design 是目標設計，而且 would delete 列出的每一頁都不要了。
# 下面兩行照抄第 1 段印出的 pattern 與 design。和最近一次預覽的不同就報錯，這一次一頁都不刪。
# 報錯時先看訊息列出的兩組值：這兩行抄錯，就改這兩行、重送第 2 段。預覽才是錯的，而且還沒刪過
# 任何一頁，才重跑第 1 段；已經刪過，就關掉設計不存，重開後從第 1 段開始。
set ::pd_pat {^KEEP_}
set ::pd_dsn {<work>\MY_DESIGN.DSN}
if {![info exists ::pd_seen]} { error "no finished preview in this Capture -- run segment 1 first" }
if {$::pd_pat ne [lindex $::pd_seen 0] || ![::pgf::sameDesign $::pd_dsn [lindex $::pd_seen 1]]} {
    error "segment 2 says $::pd_pat on $::pd_dsn, the last preview was [lindex $::pd_seen 0] on [lindex $::pd_seen 1]\
        -- nothing deleted this time. If segment 2 is wrong, correct its two lines and send it again.\
        Only if the preview is the wrong one and no page has been deleted yet, run segment 1 again."
}
unset -nocomplain ::pd_done
# 想先試刪一頁就在這一行再加 -limit 1；看過結果後拿掉它、重送第 2 段，不要重跑第 1 段
# （重跑的話，before 就不是刪之前的數字了）。
set ::pd_text [::pgf::prune -pattern $::pd_pat -design $::pd_dsn -commit 1]
set ::pd_done [list $::pd_pat $::pd_dsn]    ;# 沒有報錯才記下來，給第 3 段核對
return $::pd_text

# ---- 第 3 段：驗收，只讀 ----
# 第 2 段要是 failed: 0，沒有報錯。這裡再比每一頁的內容：頁數對不代表頁沒壞。
# changed（現在有、刪之前沒有的列）與 missing（該保留、現在找不到原樣的列）
# 都要是空的；任一個不是空的就不要存檔，關掉設計不存。
# 這一段報錯就是沒有驗收，先不要存檔。訊息說作用中的是別份設計時，在專案管理員點回目標設計，
# 再送一次第 3 段（不要去關別份設計）。
if {![info exists ::pd_done] || $::pd_keep ne [lindex $::pd_done 0]} {
    error "segment 2 has not finished since the last preview -- not checked, do not save yet"
}
set ::pd_now [::pgf::pagestats]
set ::pd_changed {}
foreach ::pd_row $::pd_now {
    if {[lsearch -exact $::pd_before $::pd_row] < 0} { lappend ::pd_changed $::pd_row }
}
set ::pd_missing {}
set ::pd_left $::pd_now                 ;# 比中一列就拿掉一列，同名的頁才不會互相頂替
foreach ::pd_row $::pd_before {
    if {![regexp -- $::pd_keep [lindex $::pd_row 0]]} continue
    set ::pd_i [lsearch -exact $::pd_left $::pd_row]
    if {$::pd_i < 0} {
        lappend ::pd_missing $::pd_row
    } else {
        set ::pd_left [lreplace $::pd_left $::pd_i $::pd_i]
    }
}
set ::pd_text [::pgf::main $::pd_keep]
if {![::pgf::sameDesign $::pgf::dsn [lindex $::pd_done 1]]} {
    error "active design is $::pgf::dsn, not [lindex $::pd_done 1] -- not checked, do not save yet"
}
return "changed: $::pd_changed\nmissing: $::pd_missing\n$::pd_text"

# ---- 第 4 段：存檔，會覆寫磁碟上的原檔 ----
# 人確認過第 3 段的結果才送。在這一段之前 Capture 當掉或不存檔關閉，原檔都不會變。
set ::pd_want {<work>\MY_DESIGN.DSN}
set ::pd_s [::pgf::session]
set ::pd_d [::pgf::design]                  ;# 沒有作用中的設計就報錯，不會改挑別份
set ::pd_name [::pgf::getName $::pd_d design]
if {![::pgf::sameDesign $::pd_name $::pd_want]} {
    ::pgf::release
    error "active design is $::pd_name, not $::pd_want -- not saved"
}
if {[[$::pd_s MarkAllLibForSave $::pd_d] OK] != 1} {
    ::pgf::release
    error "MarkAllLibForSave failed -- not saved"
}
set ::pd_ok [[$::pd_s SaveDesign $::pd_d] OK]
::pgf::release
return "SaveDesign OK=$::pd_ok"             ;# 要是 1

# 最後：重開 Capture、從磁碟重讀，再跑一次 pagestats，保留頁的數字要和第 1 段的 before 相同。
# 「存檔回報 OK」不是驗收，「重讀之後內容一樣」才是。
````

## Gotchas

- ★★★ **坑一，而且它跟刪頁一點關係都沒有：手寫腳本呼叫 `DboTclHelper_sDeleteCString` 會下毒給整個行程。**`sDeleteCString` 釋放了 CString 卻沒把它從行程層級的「已建立指標」清單移除，之後任何 `sReleaseAllCreatedPtrs` 都會 double free。而 `capture_inspect` **每次收尾都呼叫 `sReleaseAllCreatedPtrs`** —— 所以腳本跑過一次就等於下一個 `capture_inspect` 必死，中間隔幾個 request 都一樣。逐步探測（全程不碰資料庫）：`A1 make → A2 got handle → A3 deleted individually → [程序死亡]`，A4 從沒寫出來。**全部交給 `sReleaseAllCreatedPtrs`，個別的 `sDelete*` 一次都不要碰。**詳見 `basics` 第 4 點（同日改寫）。
- ★★★ **這個坑的診斷形狀是本專案最貴的一種：崩潰發生在一個完全無辜的唯讀呼叫上，真正下毒的那行早就跑完了。**2026-09-01 因此把三次崩潰誤歸給 `DboSchematic::DeletePage`，並且**把錯的結論寫進 cookbook 兩次**。破解的方法只有一個：做一次「完全不碰目標 API」的對照實驗。當「沒刪任何東西也照樣崩潰」的那一次跑出來，歸因立刻就清楚了。**懷疑 X 的時候，先證明「沒有 X 就不會發生」。**
- ★★★ **坑二，這個才是刪頁真正的坑：刪掉「view 還開著」的那一頁，Capture 會死。**live 2026-09-01 T4：用**已經修好 CString 紀律**的腳本，`OPage` 把其中一頁開起來（`IsSchematicViewActive=1`），對那一頁 `DeletePage` → 回 `OK=1`、request 正常返回 → **然後 Capture 就死了**。這獨立確認了 `caparray` 2026-08-05 的那條坑，兩者是不同的原因。`page_filter.tcl` 的 `prune` 因此在 commit 前檢查 `IsSchematicViewActive`，不是 0 或查不到就拒絕；它只看得到作用中的 view，所以還是要先把頁面視窗全部關掉。
- ★★★ **`capture_*` 工具會自動重啟 Capture，於是崩潰可以偽裝成一次成功的讀取。**T4 之後 `capture_inspect what=pages` 回了一份看起來很正常的頁面清單，我差點據此下結論說「`DeletePage` 靜默失敗、頁沒被刪掉」。真相是 Capture 在 T4 之後就死了（對話框守衛的紀錄顯示它在 `[Capture]` 的 quit unexpectedly 框上按下 id 2），auto-launch 開了一個**新行程**、從磁碟重讀，那些列是新行程讀到的檔案內容。**PID 變了就不是同一個 session** —— 破壞性實驗的每一步前後都要看 `capture_status` 的 PID，不要只看回傳值。
- ★★ **驗收要比對內容，不要只數頁數。**`pagestats` 回每頁的 `{零件數 wire數}`，跟 pristine 逐頁比對才叫驗收。這次保留頁的零件數與 wire 數全部逐頁吻合，頁數相同但內容壞掉是完全可能的。
- ★★ **存檔前的「不呼叫 SaveDesign」是最有價值的護欄。**2026-09-01 四次崩潰、零損失，靠的就是改動只在記憶體裡，崩潰等於自動 rollback。加上事前 md5 量過的 byte-identical 備份，兩層。`$design IsModified $st` 呼叫得到，但存檔後有時讀到 1、有時讀到 0（見 `tricap`、`multisection`），不能拿來判斷有沒有寫進磁碟，要看磁碟檔的 md5。
- ★★ **崩潰後重開的 `QUESTION(ORCAP-1680)`「要不要存回」，先問使用者再按。**按「是」(6) = 把復原出來的狀態寫回 .DSN，如果崩潰當下那份已經改壞，前面所有保護一次作廢；按「否」(7) = 磁碟上的檔不動，但放棄復原的內容，使用者崩潰前還沒存的修改也跟著沒了。在可以丟掉的複本上做刪頁實驗時才適合直接按否。`capwatch.ps1` 不回答這一類，只標 BLOCKED —— 會決定使用者檔案內容的問句不應該有自動化捷徑。
- ★★ **`Select Project Type` 會建 `.opj`，不是「偵測框」。**沒有 .opj 的設計每次 `Open` 都會問。按 Cancel 設計照樣開得起來，但**沒有專案管理員**，於是 `OPage` 會失敗（`Cannot Obtain ActivePM`）。要用 `OPage` 就得建 .opj —— 那是會在使用者資料夾留檔的決定。
- ★ **存檔會自動產生 `<設計名>_0.DBK`**，內容是存檔前的舊版。它可能是修改前唯一的一份，不要當成垃圾順手刪：先重開新存的 .DSN 確認內容沒問題，再由使用者決定要不要清。
- ★ **`.DSNlck` 不會自己消失**，崩潰後留在原地。一定要先確認 process 真的不在了再刪 —— Capture 崩潰時會停在對話框上，`Get-Process` 還看得到它。
- ★ **`source` 沒加 `-encoding utf-8` 會讓中文訊息變亂碼**（例如繁體中文 Windows 上 `[encoding system]` 是 cp950）。安全閥的錯誤訊息看不懂，等於沒有安全閥。
- ★ **大量刪頁的速度依版本差很多**：約百頁的設計，17.2 整個 prune 不到一分鐘，17.4 要十分鐘上下，bridge／client 的 timeout 要依版本設。`SaveDesign` 會把開著的設計直接寫回原檔（上面 Verified 的檔案縮小就是寫回的結果；文件只有 `SaveDesignAs` 寫了 Replace 旗標），寫回後就沒有舊版，所以動手前自己備份：Capture 開著該 .DSN 時一般的檔案複製（`File.Copy`）照樣成功，可以在刪頁（`prune`／`clearpages`）前做一份時間戳備份。（live, 2026-09-01、2026-11-17、2026-11-24）
