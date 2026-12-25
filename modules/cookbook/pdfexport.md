---
id: pdfexport
order: 23
kind: cookbook
title: ★★ 17.2 的 design 輸出 PDF：17.2 列印路徑壞掉，改用 25.1 的 XMATIC_DSN2PDF（含 25.1 啟動對話框的順序與不經 bridge 跑腳本的限制）
summary: 17.2 的 CapPdfPrint 實測產出 0 byte 的 CapOutput.ps；複製 .DSN/.OLB 給 25.1，用 XMATIC_DSN2PDF 出 A0 向量 PDF。Capture.exe 帶腳本會被 DDE 送進已在跑的 Capture；25.1 的命令列腳本會在啟動對話框之後遺失，要從 Command Window source；對話框與主視窗可能不在前景：對話框用 PID 的 AppActivate 拉，主視窗再加 Alt、ShowWindow、SetForegroundWindow
tags: recipe, pdf, export, 25.1, gui, dialog, xml, opj
---

## Verified

實測通過 (live, 2026-12-01): 17.2-2016 S083 存的 3 頁 A0 design（公開範例 `esp32_pico_dcdc`，78 顆零件），複製 `.DSN` + `.OLB` 到新資料夾，在 Capture **25.1 S050** 的 Command Window `source` 下面的腳本，`XMATIC_DSN2PDF` 回 `rc=0`，產出 3 頁向量 PDF（MediaBox 3370 x 2384 pt ＝ A0 橫式，不到 2 MB），腳本最後 `Menu "File::Exit"` 把 25.1 收掉。同一流程在產生器的不同版本上共 6 次都成功，每份 PDF 事後都用 PyMuPDF 開過（3 頁、頁面 3370 x 2384 pt）。⚠ 那 6 次的腳本只記了 `rc` 和 `exists`；下面 Code 加上的檢查（先刪舊檔、問 DboState 的 `OK`、要求新產生且檔頭 `%PDF-`）先在 tclsh 用替身指令測過五種情況（正常、沒產生檔、0 byte、殘留舊檔、舊檔刪不掉）；2026-12-17 的匯出第一次在 25.1 S050 裡照 Code 跑，走的是成功那條路：`rc=0`、`OK=1`、`pdf_ok=1`，事後 PyMuPDF 的三項完整性檢查也通過（見坑「補充 Verified 與 Code 的註解」那條）。其他分支（刪掉既有的舊檔、刪不掉就停、`rc` 不是 0、沒產生檔、0 byte、檔頭不對）在 25.1 裡都還沒走過；`OK` 不算分支：Tcl 只把它記進 log，不會因此停下，也不影響 `pdf_ok`，失敗時它回什麼也還不知道。現在的 Code 刪舊檔前先確認目標是一般檔案（不是就停下），刪除不加 `-force`；這兩處只在 tclsh 用替身測過，沒有在 25.1 跑過。那 6 次 17.2 原檔都沒有被 25.1 打開或改寫（只動複本）；之後 2026-12-02 較早的那次匯出是例外：25.1 把 17.2 剛才開著的來源專案載了回來，改寫了來源資料夾的 `.opj`（`.DSN`／`.OLB` 沒變），見坑「25.1 把 17.2 剛才開著的來源專案載了回來」那條。對照組：17.2 的 `::capPdfUtil::printPdf`（GUI 的 PDF Export 對話框同一條路）產出 0 byte 的 `CapOutput.ps`、`CapMark.ps` 不存在，重開 Capture 也一樣。

## Signatures

- `XMATIC_DSN2PDF dsnPath outDir pdfName 1 1 light`   # 25.1；只實測過這 6 個參數、`1 1 light` 這一組（rc=0）。25.1 的 PDF Export 對話框（Cadence 隨附的 Tcl 腳本）呼叫的是 10 參數版：在設計、輸出資料夾、檔名之後，還有列印模式、方向、主題、選頁、紙張大小、variant 模式與一個設定字串（主題在那裡是 `Light` / `Dark` / `Legacy`）。後 4 個不傳時用什麼預設、`1 1` 各對應哪種模式與方向，都沒有驗證
- `load orDB_Dll_Tcl64.dll DboTclWriteBasic`           # 25.1 腳本開頭照抄的 load；回 `can't read "lBuild"` 也不影響後面的 XMATIC_DSN2PDF
- `Menu "File::Exit"`                                  # 腳本最後收掉 25.1
- 啟動：`C:\Cadence\SPB_25.1\tools\bin\Capture.exe`（不帶腳本參數；PowerShell 的啟動與拉前景寫法見 Code，對話框順序見坑）。那段 PowerShell 照註解分段貼到主控台；要存成 .ps1 就存 UTF-8 with BOM：Windows PowerShell 5.1 讀無 BOM 的檔用系統碼頁，在系統碼頁是 cp950 的 Windows 上、換行又是 LF 時，行尾是中文的註解會把下一行程式吃掉（這段實測：存成無 BOM、LF 換行時，開頭的中文註解吃掉 `if ($cap = …)` 那行，剩下的 `}` 對不上，整支剖析失敗、一行都不執行；同樣結構的替身檔執行時只印出剖析錯誤。有 BOM 或換行是 CRLF 時都完整）
- `XMATIC_XML2DSN xml dsn appendMode preserveDbId log tcl`、`XMATIC_XML2OLB xml olb appendMode log tcl` — 25.1 Design XML 匯入對話框背後的呼叫（依 Cadence 隨附的 Tcl 腳本）；17.x 的 Capture Tcl 應用說明把 `XMATIC_XML2DSN` 列成 1~4 個參數（輸入的 XML 路徑必給，輸出的 DSN 路徑、append 模式與 log 路徑可以省略），`XMATIC_XML2OLB` 同理；Cadence 隨附的 Tcl 範例用的是只給 XML 與 DSN 的 2 參數寫法。都沒有實際跑過
- `Capture.exe <script.tcl>`（Capture 使用手冊有寫這種用法）— 跑完會把腳本當文字檔開在編輯模式（doc）

## Code

````tcl
# export_pdf.tcl —— 在 25.1 的 Command Window 打：source {<work>/pdf_out/export_pdf.tcl}
# 前提：pdf_out 裡放的是 17.2 design 的「複本」（.DSN + 同目錄的 .OLB）
# ⚠ 只在專門為匯出啟動的 25.1、專用的新資料夾裡 source。先由人確認這兩件事：
#   1) 這個 Capture 沒有開著任何工作中的設計：最後的 Menu "File::Exit" 不管匯出
#      成不成功都會關掉整個 Capture（只有「目標不是一般檔案」與「舊 PDF 刪不掉」
#      這兩條提早停下的路不會）。
#   2) $dir 裡沒有要留的同名 PDF 與 export_log.txt：PDF 在匯出之前就會先刪掉，匯出失敗也
#      救不回來；export_log.txt 會直接蓋掉。
#   不要經由 bridge（capture_eval）送：那會在使用者正在用的 Capture 裡執行。
set dir {<work>/pdf_out}
set dsn $dir/MY_DESIGN.DSN
set pdf $dir/MY_DESIGN.pdf
set f [open $dir/export_log.txt w]
puts $f "start [clock format [clock seconds]]"
catch { load orDB_Dll_Tcl64.dll DboTclWriteBasic } e1
puts $f "load: $e1"
# 先刪掉舊的輸出：不然 file exists 會把上一次留下的 PDF 當成這次的成果。
# 同名的目標不是一般檔案（例如是資料夾），或刪不掉（例如舊 PDF 還開在檢視器裡）
# 就停下來，不匯出、也不關 25.1
if {[file exists $pdf] && ![file isfile $pdf]} { puts $f "pdf_ok=0 not a regular file: $pdf"; close $f; return }
if {[catch {file delete $pdf} de]} { puts $f "pdf_ok=0 cannot delete old pdf: $de"; close $f; return }
set rc [catch { XMATIC_DSN2PDF $dsn $dir [file tail $pdf] 1 1 light } e2]
puts $f "pdf rc=$rc res=$e2"
# catch 只抓 Tcl 例外。回傳的是 DboState，再問它 OK（17.2 Dbo 的慣例；25.1 S050 成功時實測回 DboState、OK=1（2026-12-17）；失敗時 OK 回什麼，25.1 沒有單獨驗證，所以也包 catch）
if {$rc == 0 && [catch {$e2 OK} ok] == 0} { puts $f "state OK=$ok" } else { puts $f "state OK=?" }
# 驗收：這次新產生、非空、檔頭是 %PDF-
set good 0
if {[file exists $pdf] && [file size $pdf] > 0} {
    set h [open $pdf rb]; set head [read $h 5]; close $h
    set good [expr {$head eq "%PDF-"}]
}
puts $f "pdf_ok=$good size=[expr {[file exists $pdf] ? [file size $pdf] : -1}]"
close $f
Menu "File::Exit"
````

````powershell
# ⚠ 這段會在本機啟動 Capture 25.1，並把它的視窗拉到前景；只在沒有使用者工作開著的 Capture 時使用。
# 啟動 25.1（不帶腳本參數）。前提：沒有任何 Capture 行程（見坑的 DDE 那條）；來源資料夾的 .opj 先備份，而且要在 17.2 結束之前就備好（17.2 正常結束也會改寫它，見坑），要保留產生器寫的那份 .opj，就在執行這段之前把備份還原回去
# 20 秒內行程就結束：剛收掉 17.2 時常見（見坑），整段 if/else 重跑一次
if ($cap = Get-Process Capture -ErrorAction SilentlyContinue) { "Capture is running (PID $($cap.Id -join ', ')): close it first" } else {
    $s = Start-Process 'C:\Cadence\SPB_25.1\tools\bin\Capture.exe' -WorkingDirectory '<work>\pdf_out' -PassThru
    Start-Sleep -Seconds 20; $s.Refresh()
    if ($s.HasExited) { 'process exited: run this if/else block again' }
}

# 對話框或主視窗不在前景時，用 PID 拉到前面（不要為了拉前景再啟動一次 Capture，那會多開一支 25.1）。
(New-Object -ComObject WScript.Shell).AppActivate($s.Id)   # 對話框階段這樣就夠

# 主視窗：AppActivate 回 True 但仍在後面時，改用下面三步（一起呼叫才成功，哪一步必要沒有拆開測）。
# ShowWindow(h, 9) 會把最大化的視窗還原成小視窗，之後要重新確認位置再點。
Add-Type -Namespace W -Name U -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h); [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c); [DllImport("user32.dll")] public static extern void keybd_event(byte v, byte s, uint f, UIntPtr e);'
$h = if ($s) { (Get-Process -Id $s.Id -ErrorAction SilentlyContinue).MainWindowHandle }
if ($null -eq $h -or $h -eq [IntPtr]::Zero) { 'no main window: finish the dialogs first, or the process exited' } else {
    [W.U]::keybd_event(0x12, 0, 0, [UIntPtr]::Zero); [W.U]::keybd_event(0x12, 0, 2, [UIntPtr]::Zero)   # 按下再放開 Alt 一次
    [void][W.U]::ShowWindow($h, 9)
    [W.U]::SetForegroundWindow($h)
}
````

## Gotchas

- ★★★ **Code 的 Tcl 會關掉整個 Capture，不要在工作中的 session 執行。**`Menu "File::Exit"` 不在任何條件裡：除了目標不是一般檔案、舊 PDF 刪不掉這兩條提早停下的路，`rc` 不是 0 或 `pdf_ok=0` 時也會執行；有未存的修改時會不會跳存檔詢問，沒有試過。`capture_eval` 對 `exit` 的掃描看不出這一行，所以送得出去。同名的舊 PDF 在匯出之前就被刪掉。只在專用的資料夾、專門為匯出啟動的 25.1 裡跑。
- ★★★ **17.2 的 PDF 匯出在實測的環境不能用，不是印表機的問題。**`::capPdfUtil::printPdf` → `CapPdfPrint` 走 `OrCADPS_17.2` PostScript 印表機 + Ghostscript：`CapOutput.ps` 是 0 byte 而且被 Capture 鎖到行程結束，`CapMark.ps` 不存在；GUI 的 PDF Export 對話框（`capAutoPDFExport_ExportToPDF`）按 OK 結果一樣。同一台 `OrCADPS_17.2` 印表機用 .NET `PrintDocument` 印到檔案是正常的（檔案非空），壞的是 Capture 的列印路徑。另外 `OrCADPS_17.2` 的紙張清單沒有 A0（最接近 `26 E size sheet`）。
- ★★★ **已經有一個 Capture 在跑時，`Capture.exe <script.tcl>` 的腳本會被送進「已經在跑的那個」**（DDE 單一執行個體），就算執行檔是另一個版本（25.1 → 17.2）。腳本最後的 `Menu "File::Exit"` 因此把開著工作中 design 的 17.2 關掉了；發現方式是 log 裡 `load orDB_Dll_Tcl64.dll` 報的版本字串是 `17.2.2016083`。**啟動 25.1 之前先確定沒有任何 Capture 行程。**
- ★★★ **25.1 命令列帶的腳本會在啟動對話框之後遺失**（第一次啟動時 `Capture.exe <script.tcl>` 卡在 Product Choices，90 秒內腳本一行都沒跑，最後用 `Stop-Process` 收掉自己啟動的那支（2026-12-01）；後來另一次啟動把對話框依序按掉，命令列帶的腳本也沒有執行），所以不帶參數啟動，等主視窗起來再從 Command Window `source`。對話框依序是：
    1. `Capture Custom Launch`（上次沒正常結束才有）→ **No**（Yes 會跳過自訂 Tcl）；
    2. `25.1 Capture CIS Product Choices` → 點 `OrCAD X Capture` → OK，**不要自己勾 `Use as default`**（那是使用者的持久設定；照對話框的設計，勾了以後就不再跳這個框，但這次沒有實測。想省掉這一步要先問使用者）；
    3. `Cadence Login` → 帳號登入頁，交給使用者處理，不要替使用者操作；匯出本身不需要登入。之後 Command Window 最後一行若停在登入腳本的路徑上、打的字接在那行後面，在命令列按一次 Enter：那行會報 `invalid command name`（無害），出現乾淨的 `Capture>` 再打 `source {…}`；
    4. `Capture has detected projects that were not properly closed` → **取消**（不重載舊專案）。按取消後 25.1 不開任何專案，匯出結束後來源資料夾 `.opj` 的 MD5 跟匯出前相同（live, 2026-12-02，較晚的那次匯出）。那次有跳這個詢問，按取消後沒有發生後面「25.1 把 17.2 剛才開著的來源專案載了回來」那條（單次觀察）；沒跳就照那條事後還原 `.opj`。
- ★★★ **25.1 的對話框和主視窗可能不在前景。**2026-12-01 第一次啟動的對話框就不在前景，同一天另一次匯出也要用 `SetForegroundWindow` 拉主視窗；2026-12-02 較晚的那次從背景的 PowerShell `Start-Process` 啟動，對話框出現在桌面上，前景卻一直是桌面 shell。不要為了拉前景再啟動一次 25.1：第二支會停在 Product Choices，要先 `Stop-Process` 收掉自己多開的那支。改用 PID 拉（寫法見 Code）：對話框階段 `WScript.Shell.AppActivate(pid)` 就有效；對話框都按掉以後，主視窗那次 `AppActivate` 回 `True`，前景卻仍是桌面，改成送一次 Alt、`ShowWindow(h, 9)`、`SetForegroundWindow(MainWindowHandle)` 一起呼叫才成功，哪一步是必要的沒有拆開測。`ShowWindow(h, 9)`（SW_RESTORE）把最大化的主視窗還原成小視窗，座標全變。每按掉一個對話框，前景都可能掉回桌面，點之前先確認。（live, 2026-12-02，25.1 S050）
- ★★ **剛 `Stop-Process` 掉 17.2 就馬上啟動 25.1，第一次常常直接結束（沒有視窗），或跳 `This application has quit unexpectedly`。**後者先取消勾選 `Include Design Data` 再按 Close（對話框寫的診斷檔位置是本機 `%TEMP%\Capture_<日期時間>.zip`，那個 zip 會留在本機；有沒有上傳東西沒有驗證），再啟動一次就正常。2026-12-02 又一次：收掉 17.2 後第一次啟動的 25.1，20 秒內沒有視窗，行程也已經結束；第二次啟動先跳 `Capture Custom Launch`（推測是 25.1 把第一次當成「上次沒正常結束」，沒有查證），按 No 之後依序是 Product Choices、`Cadence Login`、`not properly closed` 詢問。
- ★★ **25.1 沒有 bridge**：這份配方測試時，capbridge 的 autoload shim 只裝在 17.2（25.1 的 `capAutoLoad` 裡沒有 `capbridgeInit.tcl`，`capture_launch` 也只挑有 shim 的安裝；要不要把 shim 裝進 25.1 見 topic `deploy`），`capture_*` 工具碰不到 25.1，這條路全程是「人點對話框 + Command Window `source`」。`Capture.exe` 的字串裡也找不到 `-product` 參數，產品選單只能用點的。
- ★ **獨立的 `xml2cap.exe` 直接跑會印 `No Product License selected... Translation cancelled.`** 就結束（獨立轉檔程式也要選產品授權）。要匯入 Design XML 就在 Capture 行程內呼叫上面兩個 `XMATIC_*`。
- ★ **只餵複本。**沒有驗證過 25.1 會不會改寫或升版 17.2 的 .DSN；把 `.DSN` 和同目錄引用的 `.OLB` 複製到輸出資料夾再匯出，原檔完全不碰（來源資料夾的 `.opj` 例外，見後面「25.1 把 17.2 剛才開著的來源專案載了回來」那條）。輸出成功與否看 `export_log.txt` 的 `pdf_ok=1`，不要看畫面（腳本最後會把 25.1 關掉）。`rc=0` 只代表 `XMATIC_DSN2PDF` 沒丟 Tcl 例外，`file exists` 也會接受上一次留下的檔或 0 byte 的檔，所以腳本先刪舊檔，再要求這次新產生、非空、檔頭 `%PDF-` 的檔。
- ★ **驗圖要看 PDF，不能只看 netlist。**這條路就是為了讓人眼審圖：off-page 接反、標籤互壓這類問題 pstswp / netrev 完全抓不到（見 topic `multipage`）。PDF 用 PyMuPDF `page.get_pixmap(dpi=…, clip=Rect(...))` 局部放大檢查很方便。
- ★★ **補充前面「只餵複本」那條：這次 25.1 把 17.2 剛才開著的來源專案載了回來，結束時改寫了來源資料夾的 `.opj`（單次觀察）。**17.2 開著某個專案時被 `Stop-Process` 收掉，接著啟動 25.1：這次沒有跳「not properly closed」詢問，也沒有 `Capture Custom Launch`，直接出 Product Choices。前面的清單說 Custom Launch 是上次沒正常結束才有；這次結束得不正常的是 17.2、不是 25.1，推測兩版分開記錄，沒有查證。關掉登入框後，25.1 已經開著那個 17.2 的來源專案，還跑了 Online DRC（報 footprint 找不到的 `ORCAP-2434` 警告，無害），下方面板被切到 `Online DRCs` 分頁，要點回 `Command Window` 分頁才打得到字。腳本的 `Menu "File::Exit"` 沒有問要不要存；之後來源的 `.DSN`／`.OLB` 跟匯出前的複本逐位元組相同，但**來源資料夾的 `.opj`** 被改寫了（加了 `SoftwareVersion "25.1 …"`、docking 欄位，以及 `Layout`／`PSpice Resources`／`Logs` 資料夾），所以「原檔完全不碰」對 `.opj` 不成立。作法：在 17.2 關掉專案之後，連 17.2 本身也正常結束（啟動 25.1 前不能有任何 Capture 行程，見前面 DDE 那條）；正常關閉能不能讓 25.1 不再載回專案，這次沒有測；後來 2026-12-17 那次試了，25.1 沒有載回專案（單次，有保留，見後面「先讓 17.2 正常結束」那條）。來源的 `.opj` 要在 17.2 結束**之前**備份，因為 17.2 正常結束也會改寫它（見後面「17.2 正常結束時，也會改寫開著的專案 `.opj`」那條）；匯出後比對，必要時還原。（live, 2026-12-02，25.1 S050）
- ★ **反過來從 Capture 的 Print To PDF 讀資料（例如對 pin map）**：PDF 文字層可靠（中英文都在），但粗體字疊印三次要去重；pin name 在符號框內、pin number 在框外的腳線上方；並排的多段符號要用藍色的垂直框線分段，用「最近的標籤」配對曾配錯數千支腳。Windows OCR 若只裝了繁中，英數會讀錯，只拿來看截圖。（live, 2026-10-13，一份近百頁的 PDF）
- ★ **`.DSN` 的版本方向：25.1 開 17.2 存的複本實測可用；17.4 開 17.2 的檔、新版存的檔回到 17.2 開，都沒試過（後者照 Allegro 的行為推論是不行）。產生器固定在 17.2 跑，給新版的只給複本。**補充前面「只餵複本」那條。這條的結論原本沒標證據等級，這裡照觀察加推論分開寫。**觀察：**25.1 S050 開 17.2 存的 `.DSN` 複本並匯出 PDF 是 live 的（見 Verified：共 6 次，加上 2026-12-17 那次）。**推論，沒有實測：**「17.4 也開得了 17.2 存的 `.DSN`」沒找到單獨的紀錄；「新版存的檔 17.2 開不了」沒有在 `.DSN` 上試過，是照 Allegro 的 `.brd`／`.dra` 行為推的（新版開舊檔會在記憶體裡升版，存檔後舊版就開不了，見 `headless`）。「升版」發生在開檔還是存檔也沒分開查：已知的只有 25.1 開著 17.2 的來源專案結束後，來源 `.DSN`／`.OLB` 的位元組沒變、`.opj` 被改寫（見前面「25.1 把 17.2 剛才開著的來源專案載了回來」那條）。實務上方向本來就被限制：bridge 的 autoload shim 只裝在 17.2，產生器用的建圖配方也只在 17.2 驗過。所以別拿 25.1 或 17.4 開過又存檔的 `.DSN` 回頭當產生器的輸入，也別讓新版直接開產生器的原檔。（2026-12-01，觀察加推論）
- ★★ **補充前面「剛 `Stop-Process` 掉 17.2 就馬上啟動 25.1」那條，兩個新細節。**(a) 這時跳出的 `This application has quit unexpectedly` 方塊，屬於**剛啟動的那支 25.1 自己**：它當在 Product Choices（`MainWindowTitle` 是 `Capture`），不是剛被收掉的 17.2 的殘骸。方塊出現時用行程清單的 PID、`MainWindowTitle`、`Path` 核對它屬於哪一支，別因為「剛殺了 17.2」就去處理 17.2。(b) 前面對話框清單的第 4 項（`not properly closed`）**有時在主視窗出現之後才跳**，而且會擋住分頁（tab）切換。點了沒反應時先確認畫面上有沒有這個框，答案照第 4 項。沒有記頻率，兩個都當單次觀察。（live, 2026-12-01，25.1 S050）
- ★★ **「PyMuPDF 打得開」不能當成 PDF 完整。**25.1 匯出的檔只有一個 `%%EOF`，在檔尾。截斷的檔尾端沒有 `%%EOF`，但 PyMuPDF 會自動修復（`Document.is_repaired` 變 `True`），照樣讀出全部頁數。所以 Verified 那句「事後都用 PyMuPDF 開過（3 頁、頁面 3370 x 2384 pt）」只證明頁數與尺寸；Code 裡的驗收（新產生、非空、檔頭 `%PDF-`）只擋得住 0 byte 與不是 PDF 的檔，擋不住截斷。完整性要三項同時成立：(1) 檔尾 1024 位元組內有 `%%EOF`；(2) `is_repaired` 為 `False`；(3) 頁數等於規格的頁數。Code 的 Tcl 沒有做這三項，要在匯出之後另外用 Python 檢查。（live, 2026-12-01：三份真檔與它們的截斷複本；2026-12-07 用 PyMuPDF 1.28.2、一個 3 頁的小 PDF 與它的截斷複本複測，完整檔 `is_repaired=False` 且尾端有 `%%EOF`，截斷複本 `is_repaired=True`、尾端沒有 `%%EOF`、仍讀出 3 頁；不是 25.1 的輸出，只驗判斷方法）
- ★★ **補充前面「25.1 把 17.2 剛才開著的來源專案載了回來」那條留下的問題（正常關閉能不能避免載回）：先讓 17.2 正常結束，這次 25.1 就沒有載回專案（單次觀察）。**作法是透過 bridge 送 `after 500 {Menu "File::Exit"}; return scheduled-exit`：bridge 先回 `scheduled-exit`，半秒後 17.2 才結束，所以不會卡在等回應；8 秒後已經沒有任何 Capture 行程。當時設計已存檔，結束前後 `.DSN`、`.OLB` 的 MD5 相同；有未存的修改時會不會跳存檔詢問，沒試。17.2 開著設計時，同資料夾的 `<name>.DSNlck` 被它獨占，`Get-FileHash "<資料夾>\*"` 在那個檔報讀取錯誤（非終止錯誤），而且排在它後面的檔都被默默跳過：那次只算出 `.DSN`，`.OLB`、`.opj` 都沒有。2026-12-17 在 Windows PowerShell 5.1 用四個小檔複測：獨占鎖住第二個，萬用字元只算出第一個；改成 `Get-ChildItem <資料夾> -File | Get-FileHash` 就算出鎖住那個以外的三個。所以要比對就指名 `.DSN`／`.OLB`／`.opj`，或改用管線；正常結束後 `.DSNlck` 已經不在資料夾裡。接著啟動 25.1：前面對話框清單的第 1、2、4 項（`Capture Custom Launch`、Product Choices、`not properly closed`）都沒有出現，只有第 3 項 `Cadence Login`；它不見之後是起始頁，沒有開任何專案。匯出並讓 25.1 結束後，來源資料夾的 `.opj`、`.DSN`、`.OLB` MD5 都和啟動 25.1 前相同。兩點保留：(1) 啟動 25.1 之前，來源 `.opj` 已經還原成產生器的版本（見下一條），這跟沒載回專案有沒有關係，沒有分開測；(2) Product Choices 為什麼沒跳也沒查（沒看設定檔，也不知道 `Use as default` 有沒有被勾過），下一次還是照前面的對話框清單看畫面處理。（live, 2026-12-17，25.1 S050）
- ★★ **17.2 正常結束時，也會改寫開著的專案 `.opj`，所以要在 17.2 結束「之前」備份。**跟前面 25.1 改寫 `.opj` 那條不同，這次改檔的是 17.2 自己。產生器寫出的 `.opj` 不到 1 KB，用上一條的方法讓 17.2 正常結束後變成兩倍多大：`FileView` 裡兩個設計檔路徑從相對路徑（`.\<name>.dsn`）改成本機的絕對路徑；多了三個 `(Doc (Type "COrSchematicDoc") …)`，記下開過的三頁（頁名、設計檔的絕對路徑、視窗的 `Placement`／`Scroll`／`Zoom`）；還多了 `(PartMRUSelector)`，專案管理員那個 `COrCapturePMDoc` 的 `Placement` 也變了。`.DSN`、`.OLB` 的 MD5 不變，`.opj` 的修改時間就是結束那一刻。所以 `.opj` 不是產生器輸出的固定內容，改寫後還帶著本機路徑，交付或公開前要注意。要保留產生器的版本（拿來比對、交付或重現），在讓 17.2 結束之前先備份，結束後、啟動 25.1 之前還原。在 17.2 結束之後才備份，備到的就已經是 17.2 改寫過的版本；Code 啟動區塊的註解和前面 25.1 改寫 `.opj` 那條的備份步驟都照這個時機寫。（live, 2026-12-17，單次觀察）
- ★ **補充 Verified 與 Code 的註解：Code 的 Tcl 檢查 2026-12-17 第一次在 25.1 裡跑，成功的那條路都對。**那次匯出照 Code 的寫法執行（3 頁 A0），log 是 `pdf rc=0 res=_<十六進位>_p_DboState`、`state OK=1`、`pdf_ok=1 size=<位元組數>`：`XMATIC_DSN2PDF` 回的是 DboState handle，對它呼叫 `OK` 回 1；讀檔頭 5 位元組得到 `%PDF-`；`file delete -force`（當時的寫法）對不存在的檔不報錯。之後照前面「PyMuPDF 打得開」那條做三項檢查：尾端 1024 位元組內有 `%%EOF`（全檔 1 個）、`is_repaired=False`、3 頁、每頁 3370 x 2384 pt。從 log 的開始時間與 PDF 的修改時間推算，匯出本身約 1 秒以內，從送出 `source` 那行到 25.1 結束約 4 秒內。沒驗到的：輸出資料夾是新建的、沒有舊 PDF，所以「刪掉舊檔」與「刪不掉就停」兩支都沒走到；`rc` 不是 0、沒產生檔、0 byte、檔頭不對這幾支也沒走到；`OK` 只記進 log、不算分支，失敗時會不會回 0 仍不知道。（live, 2026-12-17，25.1 S050）
