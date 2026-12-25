---
id: gui
order: 05
kind: cookbook
title: ★ 從行程外面驅動 Capture 視窗（弄出 schematic view、把 modal dialog 按掉）
summary: ★ 從行程外面驅動 Capture 視窗（弄出 schematic view、把 modal dialog 按掉）
tags: recipe
---

## Verified

實測通過 (live, 2026-08-01, Capture 17.2)：開專案 + WM_MDIACTIVATE 的四步順序真的把 IsSchematicViewActive 從 0 變成 1；modal dialog 的救援當天成功四次（每次 bridge 15 ms 內恢復）；對 CEF 承載的 dialog 送 WM_CLOSE **真的把 Capture 弄當了**。⚠ 選單 command id 是**這個 build 上**確認的，別假設跨版本相同

## Signatures

- WM_COMMAND       0x0111   # 送選單 command id 給 OrCaptureFrame
- WM_MDIACTIVATE   0x0222   # 送給 MDIClient，wParam = 要變 active 的 child hwnd
- WM_SETTEXT       0x000C   # 填檔名到檔案對話框的 Edit
- BM_CLICK         0x00F5   # PostMessage 給按鈕 hwnd
- IDOK 1 / IDCANCEL 2       # WM_COMMAND 的 wParam，送給 dialog 本身
- #32770                    # Win32 dialog 的 window class（找 modal 用這個）
- menu id 13928  File > Open > Project...
- menu id 57603  File > Save
- menu id 51003  View > Toolbar > Command Window
- menu id 19043  Tools > Utilities > Communication Server  ⚠ 見坑，會當機
- menu id 2185   File > New > Design  ★ 不彈對話框、自動變 active、PAGE1 也開好（live 2026-08-05）
- menu id 13926  File > New > Project...（會彈對話框）
- menu id 2186   File > New > Library
- menu id 2187   File > Open > Design...（會彈檔案對話框）
- menu id 57602  File > Close (Ctrl+F4)
- menu id 57604  File > Save As...
- menu id 2133   View > Zoom > All   ⚠ PostMessage 給 frame 常常沒作用，見坑
- menu id 2149 / 2153  View > Zoom > In / Out（快捷鍵 `I` / `O`）
- menu id 2136   View > Zoom > Redraw (F5)
- menu id 2142   View > Grid
- menu id 57643  Edit > Undo（一次救一個動作）

## Code

````tcl
# 這一段不是 Tcl —— 它是從**外面**（PowerShell / Python + user32.dll）對
# Capture 的視窗送 Win32 訊息。bridge 送不出這些，因為 bridge 本身就在
# Capture 的主執行緒上，被 modal dialog 擋住的正是它。
#
# ⚠ 這些訊息直接作用在使用者正在用的 Capture 上：送錯會讓 Capture 當掉，
#   沒存的內容跟著沒（見下面的坑）。動手前先存檔，只在前提設定與救援時用。
#
# =====================================================================
# A. 讓 IsSchematicViewActive 變成 1（每個 user action 的前提）
#    live, 2026-08-01 走通的四步：
# =====================================================================
# 1) 開專案：PostMessage WM_COMMAND，id 13928（File > Open > Project...）
#    給 OrCaptureFrame（主視窗）。
#
# 2) 標準的 #32770 檔案對話框跳出來：
#    WM_SETTEXT 把 .opj 完整路徑填進檔名 Edit（**control id 1148**），
#    再 PostMessage WM_COMMAND wParam=IDOK(1) 給該 dialog。
#
# 3) 頁面會自動以 MDI child 開出來 —— **但 IsSchematicViewActive 還是 0**，
#    因為 active 的 child 仍然是 Start Page。
#    ★ 這一步就是會吃掉第一個小時的地方：畫面看起來完全正常，
#      每個 Place* 卻都丟 `RuntimeError Command Requires SchematicView`。
#
# 4) SendMessage WM_MDIACTIVATE (0x0222) 給 **MDIClient**，
#    wParam = schematic child 的 hwnd
#    -> IsSchematicViewActive 變成 1。
#
# 驗證用 bridge 問一句就好（唯讀）：
#    return [IsSchematicViewActive]
#  或 capture_inspect what=summary 的 schematic_view_active 那一列。
#
# =====================================================================
# B. bridge 不回話、而且找得到可見的 #32770 -> 是 modal dialog，救得回來
# =====================================================================
# 1) 列舉可見的、owner PID = Capture 的 #32770 視窗。
# 2) 先讀內容、問過使用者要按哪個鈕，再二選一：
#      PostMessage BM_CLICK (0x00F5)         給那個按鈕的 hwnd
#      PostMessage WM_COMMAND wParam=1 或 2  給 dialog 本身（IDOK / IDCANCEL）
# 3) bridge 立刻恢復（實測 15 ms）。不用重開 Capture，按對鈕就沒有工作遺失。
#
# 找不到 #32770 的話，可能是腳本還在跑，也可能是「不會結束的迴圈」（那個沒救）。
# 從外面分不出來：先等，再用 capture_status 複查，要不要結束行程由使用者決定。
# 見 capture_cookbook topic='basics' 第 1 與 1b 點。
#
# =====================================================================
# C. 存檔（不彈對話框的那條路）
# =====================================================================
# PostMessage WM_COMMAND id 57603（File > Save）給 OrCaptureFrame。
# live, 2026-08-01：TEST.DSN 從約 10 KB 變成約 13 KB，確實寫進磁碟。
````

## Gotchas

- ★★★ **絕對不要對 CEF 承載的 dialog 送 `WM_CLOSE`。**`Tools > Utilities > Communication Server`（menu id 19043）開出來的 `#32770`，唯一的子視窗是 `CefBrowserWindow` / `Chrome_WidgetWin_0`。它**不暴露 UIA tree**（找到 0 個 button、0 個 edit），所以用訊息驅動不了。live, 2026-08-01：對它 PostMessage `WM_CLOSE` → Capture **直接當掉**（`This application has quit unexpectedly`）。上面 B 段的 BM_CLICK / WM_COMMAND 手法是給**一般** `#32770` 用的，不要套到這種殼上。
- ★★★ **當掉之後的下一次啟動有陷阱。** Capture 會跳一個 「Capture Custom Launch」安全模式對話框，裡面的勾選項包含 `Skip Custom TCL scripts`。**選 YES 會安靜地把 autoload 關掉** —— bridge 就此不會自己載入，而且沒有任何錯誤訊息告訴你為什麼。要選 **NO（button id 2）**。
- ★★ **`IsSchematicViewActive` 是 user action 的前提，而開專案本身給不了你它**（上面 A 的第 3 步）。這是本輪最容易白白浪費時間的一件事，因為失敗的樣子跟「指令壞了」一樣。
- ★ 這些選單 command id 是**在這個 17.2 build 上**確認的。id 是資源檔裡的數字，跨版本沒有保證。要用之前先在目標機器上驗一次，而且**驗的方式要挑不會改東西的**（例如 51003 開 Command Window）。
- ★★ **不要「送出就當成功」——要驗證效果。** id 沒保證跨版本，所以送完必須用 bridge 讀回狀態確認。live 2026-08-05 的 `File > New > Design`（2185）就是這樣做的：送出後輪詢 `::ccbp::activedesign`，**確認真的有一個「不同名字」的設計變成 active** 才往下走；沒變就中止。這條規則讓「選單 id 在別的版本不一樣」從「安靜地做錯事」變成「明確中止」。
- ★★ **`File > New > Design`（2185）是拿到乾淨設計最好的路**（live 2026-08-05）：不彈對話框、自動變成 active design、連 PAGE1 都開好（`IsSchematicViewActive` 直接是 1）、檔名自動遞增 `DESIGN1.DSN`/`DESIGN2.DSN`…。相較之下 `DboSession::CreateDesign` 在 GUI session 裡**沒有驗證過**，而且它是資料庫層的呼叫，不保證新設計會變成 GUI 的 active design —— 而 `OPage`/`PlaceWire` 這些 user action 都是對 active design 動作的，選錯路等於畫到別的設計去。
  - ⚠ 新設計附帶一個空白 `PAGE1`。要刪掉它**必須先關掉它的 view**，否則 Capture 直接當掉（見 `caparray` 的坑）。
- ★ **怎麼找 menu id（不用猜）**：對 `OrCaptureFrame` 呼叫 `GetMenu`，再用 `GetMenuItemCount` / `GetSubMenu` / `GetMenuItemID` / `GetMenuStringW`（flags `MF_BYPOSITION` = `0x400`）遞迴列舉。`GetMenuItemID` 回 `-1` 代表那一項是子選單而不是命令。上表就是這樣列出來的，花不到一分鐘，比試錯安全得多。
- ★★★ **模擬滑鼠點擊不可靠 —— 而且失敗時「回報成功」。**2026-08-05 實測：Chrome 與 Capture 會互相搶前景，只要送點擊的當下前景不是目標視窗，點擊工具照樣回報 `Clicked.`，但**什麼都沒發生**（工具列的 Zoom All 按不動、View 選單打不開）。浪費時間的形狀是「我明明點了，畫面沒反應，於是懷疑功能壞掉」。
  **解法：改用不需要前景焦點的 Win32 訊息**（`WM_COMMAND` 送 menu id、`PostMessage` 送 `BM_CLICK`），本 topic 從頭到尾走的就是這條路，原因就在這裡。真的需要前景時，先把搶焦點的視窗**最小化**再 `SetForegroundWindow`。
- ★★ **驗證 UI 內容用「讀視窗文字」，不要用截圖。**`GetWindowText` / `LB_GETTEXT`（ListBox 用 `LB_GETCOUNT` + `LB_GETTEXT`）拿到的是實際字串，可以直接比對；截圖還要辨識像素，而且**截圖工具可能把沒有授權的程式視窗整個遮蔽**，畫面上只剩桌布。讀文字既準確又不受遮蔽影響。
- ⚠ 這一整個 topic 走的是**行程外**的路徑，它繞過 bridge 的所有保護：沒有 verb 檢查、沒有 reentrancy guard、沒有 `exit` 掃描。送錯訊息的後果是 Capture 當掉（上面就有一個實例），而使用者沒存的東西會跟著沒。只在真的需要（前提設定、救援）時才用。
- ⚠ 只有 A、B、C 三段與那個 CEF 崩潰是 live 實測的。「怎麼列舉視窗」「用哪個函式庫送訊息」本檔不規定，因為那跟你在哪個宿主環境跑有關 —— 這裡只記**要送什麼**。
- ★★ **frame 的 File > Save（`Menu "File::Save"`，menu id 57603）在多頁設計只寫 active 的那一頁**（live, 2026-12-01，17.2）。上面「File > Save 寫入 design」的證據來自單頁的改動；多頁要逐頁 `OPage` 再存，見 `multipage`。
- ★ **`Menu "File::Close Project"` 回 `No MenuID Found`**（live, 2026-12-01，17.2）。要驗證「存出來的檔重開乾不乾淨」不必關專案：把 .DSN 複製成新檔名、配一份新的 .opj 再 `Open`。⚠ 複本跟原設計頁名相同，`Open` 之後 active PM design 可能變成複本，接著的 `OPage` / `PlaceWire` 會畫進複本而且不報錯（見 `useraction`）。這個檢查放在所有頁都畫完、存完之後做；之後還要畫線，就重開 Capture、只開目標專案（`File::Close Project` 用 `Menu` 叫不動）。
- ★★★ **`Capture.exe <script.tcl>` 遇到已經在跑的 Capture，腳本會交給那個執行個體跑（DDE 單一執行個體），版本不同也一樣**（live, 2026-12-01：用 25.1 的執行檔帶腳本，結果在 17.2 裡執行，腳本最後的 `Menu "File::Exit"` 把開著工作的 17.2 關掉；log 裡 `load orDB_Dll_Tcl64.dll` 報的版本是 `17.2.2016083` 才看出來）。用命令列跑腳本前先確定沒有任何 Capture 行程，見 `pdfexport`。
- ★★ **修正上面「File > New > Design（2185）不彈對話框」：只有 `Capture.ini` 已經有 `[Project Wizard] Project Directory` 時才成立。**17.2 的 `<HOME>/cdssetup/OrCAD_Capture/17.2.0/Capture.ini` 沒有這個 key 時，每次都跳 `Select Folder`（資料夾 Edit 的 id 是 1152），按 Cancel 再跳 `QUESTION(ORCAP-1045)`；框開著時 `OrCaptureFrame` 被 disable、bridge 不回應。key 寫在 `[Design]` 底下或換 cwd 都沒用；選好的資料夾要正常結束 Capture 才寫回 ini，同一個 session 只問一次。選定後新設計的 `DESIGNn.DSN`（約 9.5 KB）與 `.opj` 立刻寫出；`DESIGN1.DSN` 已存在但沒有 .opj 時會跳到 `DESIGN2`，不會覆蓋。Help > About（57664）也是 modal，開著時 bridge 一樣不回應，探測用的安全 id 仍是 51003。（live, 2026-11-16～2026-11-17，17.2-2016）
- ★★ **關掉或砍掉 Capture 後馬上重開，會撞上還在結束中的舊行程。**等舊行程的 handle 真的結束（`WaitForExit`）再啟動新的；「正在結束中」的 Capture 也可能被誤報成已關閉。17.4 常常不理 `taskkill /T`；`taskkill /F` 會丟掉未存檔的內容，先問過使用者再用。改 `/F` 之後下次啟動會跳「projects not properly closed」與 `ORCAP-1680`，最後一次關閉還可能卡住或當在 Start Page 的 `orPrmWebCompIE64.dll`；存檔流程後重開的 17.4 可能停在存檔提示，同時抓著 9925 port 和 `tclscripts/orPSpiceModelBrowser/cdn_psp_db.db`。殘留的 Capture 用 `Process.CloseMainWindow()` 收，不要砍：它抓著 PSpice 的資料庫檔（砍掉會怎樣沒試）。（live, 2026-11-24）
- ★★ **遠端桌面（RDP）連線斷開時（`qwinsta` 顯示 `Disc`），所有 GUI 檢查都不可信**：截圖失敗、console 掉到 640x480、模擬的滑鼠輸入沒作用、PowerShell 子行程印出 `InitializeDefaultDrives` 錯誤。先跑 `qwinsta`；斷線期間只用 UIA／視窗訊息驅動、用 `PrintWindow` 擷取單一視窗，或等使用者重新連線。（live, 2026-09-19、2026-10-17）
- ★★ **Vista 樣式（`IFileDialog`）的檔案對話框：對檔名的編輯框送 `WM_SETTEXT`，看得到字、存檔卻不照那個名字。**上面 A 段「`WM_SETTEXT` 填 control id 1148、再送 IDOK」是在 17.2 Capture 的開專案對話框驗過的做法，不能直接搬到這種對話框。live, 2026-12-07，對象是一支 WinForms 測試程式（不是 Capture）的「儲存」對話框：UIA 列出的檔名區是 `Pane`（id `FileNameControlHost`、class `AppControlHost`），裡面的編輯框也列成 `Pane`（id 1001、class `Edit`），用 `ControlType` 為 `Edit` 或 `ComboBox` 篩選時，檔名這一塊找不到 `ComboBox`；這個 Pane 的 `GetCurrentPattern(ValuePattern)` 回 `Unsupported Pattern.`。位址列底下也有一個 id 1001 的 Pane，要從 `FileNameControlHost` 往下找，不要只比 id。按鈕也是 Pane（「存檔」id 1、「取消」id 2，class `Button`）。對那個 id 1001、class `Edit` 的視窗送 `WM_SETTEXT`，讀回來的文字確實是目標路徑，接著 `BM_CLICK` 存檔，檔案卻存在**預設檔名、上次用過的資料夾**，指定的路徑底下沒有檔：看得到字被改，不代表 `IFileDialog` 自己維護的檔名也被改了。實務：(1) 按鈕照用 `BM_CLICK`（0x00F5），那次就是這樣關掉對話框的；(2) 不要相信 `WM_SETTEXT` 填完的結果，存完到磁碟上找**實際存到哪**（預設資料夾與目標資料夾都列），找到再搬；(3) 日誌建議改用輸入模擬把檔名打進真正的編輯框，那次沒有實測。另外兩個找對話框的坑：只用標題找，會先比到同名的按鈕、再比到同標題的舊視窗；改成只找 `ControlType` 為 `Window` 的元素，並用 `ProcessId` 限定屬於哪支行程之後，日誌沒有再記到誤抓。
- ★ **剛啟動的程式，`Get-Process` 的 `MainWindowTitle` 可能有一段時間是空的**，即使 `EnumWindows` 已經列得出該 PID 的可見視窗。找視窗不要靠 `MainWindowTitle`，用 `EnumWindows` 加 `GetWindowThreadProcessId` 照 PID 找；擷取單一視窗用 `PrintWindow`；操作用 UIA 或 Win32 訊息（見 `winread`）。（live, 2026-12-07）
