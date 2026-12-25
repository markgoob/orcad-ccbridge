---
id: winread
order: 14
kind: cookbook
title: 從行程外面「讀」Capture 的視窗（對話框內容 / MDI 子視窗 / 專案樹 / 選單）
summary: gui 那條是按下去，這條是先看清楚再按 — 三支現成 PowerShell 工具
tags: recipe, win32, gui, pinvoke
---

## Verified

實測通過 (live, 2026-08-06, Capture 17.2，兩個不同的行程)：
四種讀取全部在真機上跑過並用來做決策 ——
(1) 讀 `#32770` 對話框的完整文字與按鈕 id；
(2) 列舉 `MDIClient` 底下的 MDI 子視窗並用 `WM_MDIACTIVATE` 切換，
之後 `IsSchematicViewActive` 由 0 變 1；
(3) 用跨行程 `TVM_GETITEMW` 讀出專案管理員樹狀圖的節點文字，
藉此證明一筆 `.opj` 修改**沒有**被 Capture 吃進去；
(4) 用 `GetMenu`/`GetMenuState` 讀出 `Edit > Undo` 的 command id 與 grayed 狀態。

工具檔在 `tools/`：`capdlg.ps1`（列出／讀取／按下所有對話框）、
`capmdi.ps1`（列舉並啟用 MDI 子視窗）、`captree.ps1`（讀 SysTreeView32）。

## Signatures

- EnumWindows / EnumChildWindows + GetClassNameW    # 對話框 class 是 `#32770`
- GetWindowTextW hwnd buf n                          # Static 控制項的文字＝對話框內容
- GetDlgCtrlID hwnd                                  # 按鈕的 command id（是(&Y)=6 否(&N)=7 取消=2 確定=1）
- PostMessage dlg WM_COMMAND(0x0111) id 0            # 按下按鈕；比 BM_CLICK 可靠
- SendMessage mdiClient WM_MDIACTIVATE(0x0222) child 0
- GetMenu(frame) / GetSubMenu / GetMenuItemID / GetMenuState(MF_BYPOSITION=0x400)
- TVM_GETNEXTITEM(0x110A) TVGN_ROOT=0 TVGN_NEXT=1 TVGN_CHILD=4
- TVM_GETITEMW(0x113E) + TVM_EXPAND(0x1102, TVE_EXPAND=2)
- OpenProcess / VirtualAllocEx / WriteProcessMemory / ReadProcessMemory   # TVITEMW 要放在對方行程
- PostMessage parent WM_COMMAND(0x0111) MAKEWPARAM(id, BN_CLICKED=0) btnHwnd   # WinForms 按鈕；id 就是 hwnd、低 16 位會被截掉，靠 lParam
- AccessibleObjectFromWindow(hwnd, OBJID_CLIENT=0xFFFFFFFC, IID_IAccessible)   # WinForms 核取方塊：accState & 0x10、accDoDefaultAction(0)，寫在 C# 裡

## Code

````tcl
# ⚠ 這一段是 PowerShell，不是 Tcl（cookbook 的 Code 區塊一律標 tcl）。
# 讀「Capture 現在跳了什麼對話框」——按之前一定要先讀，這是本專案的硬規則。
#
#   .\tools\capdlg.ps1                          # 列出每個可見 #32770 與它的所有子控制項
#   .\tools\capdlg.ps1 -Click 7 -Hwnd <0x...>   # 對該對話框送 WM_COMMAND id=7（否）
#   # -Hwnd 收十六進位，照抄上一行印出的 0x…；capture_dialog 印的是十進位，要先換算。
#   # 它不檢查視窗屬於誰：填錯或過期的 hwnd，會把別的程式的視窗叫到前景並送出同一個指令。
#   # ⚠ 先讀內容、問過使用者再按：按錯可能丟掉使用者還沒存的修改。
#
# 讀到的東西長這樣（實際輸出，頁名換成 PAGE1，hwnd 換成佔位字）：
#   DIALOG hwnd=0x00XXXXXX  TITLE: Allegro Design Entry CIS
#       hwnd=... id=6  class=Button  text=是(&Y)
#       hwnd=... id=7  class=Button  text=否(&N)
#       hwnd=... id=2  class=Button  text=取消
#       hwnd=... id=65535 class=Static text=QUESTION(ORCAP-2151): Save changes to Schematic Page PAGE1?
#
# 把電路圖頁面切成 active（PlaceWire / PlacePart 的前提）：
#   .\tools\capmdi.ps1                       # 列出 MDI 子視窗，找 text 是 "/ - (SCHEMATIC1 : PAGE)" 那個
#   .\tools\capmdi.ps1 -Activate <hwnd>      # SendMessage WM_MDIACTIVATE 給它的 MDIClient
#   之後 capture_status 的 schem view 會變成 ACTIVE
#
# 讀專案管理員樹狀圖（驗證 .opj 的修改有沒有真的被吃進去）：
#   .\tools\captree.ps1 -Hwnd <hwnd>
#   - Design Resources
#     - .\test.dsn
#     - .\tri_cap.olb
#       - TRI_CAP
#       - Library Cache
#     - Library
````

## Gotchas

- ★★★ **按之前先讀。** 這一輪四個對話框各自要不同的答案：崩潰通知只能 `Close`；
  「projects were not properly closed, will be automatically re-loaded」要按**確定**；
  `QUESTION(ORCAP-1680) … Do you want to save them?` 與
  `QUESTION(ORCAP-2151): Save changes to Schematic Page …?` 都是**會覆寫使用者檔案**的問句，
  必須讓使用者決定。盲按 IDOK 有一半機率是錯的那一半。
- ★★★ **`BM_CLICK` 對崩潰對話框沒有作用，`WM_COMMAND` 才有。** live 2026-08-06：
  對 `&Close` 按鈕 `PostMessage BM_CLICK (0x00F5)` 送出去回 True，3 秒後對話框還在；
  改成 `SetForegroundWindow(dlg)` + `PostMessage(dlg, WM_COMMAND, id, btnHwnd)` 立刻關閉。
  `basics` 1b 只寫了 BM_CLICK，**那條在崩潰對話框上不成立**，用 `WM_COMMAND` 當預設。
- ★★ **按鈕的 `GetDlgCtrlID` 就是要送的 wParam**，不必猜 IDOK/IDCANCEL：
  中文版 Capture 的「是」是 6、「否」是 7、「取消」是 2、「確定」是 1。
  直接讀 id 比記對應表可靠。
- ★★ **`GetMenu(frame)` 讀到的選單不能拿來判斷「哪個 MDI 子視窗在前景」。**
  live 實測：電路圖頁面作用中時，選單列**同時**有 `Design` 和 `Place` —— 只看到 `Design`
  就推論「專案管理員在前景」是錯的，我因此誤判過一次。前景狀態一律以
  `IsSchematicViewActive`（`capture_status` 有）為準。
- ★★ **專案管理員樹是標準 `SysTreeView32`，可以讀，但要跨行程配記憶體。**
  `TVITEMW` 的 `pszText` 是指標，必須指向**對方行程**的位址，所以要
  `OpenProcess` + `VirtualAllocEx` + `WriteProcessMemory`，再 `ReadProcessMemory` 讀回。
  x64 的 `TVITEMW` 是 56 bytes，`mask` 在 0、`hItem` 在 8、`pszText` 在 24、`cchTextMax` 在 32。
- ★★ **子節點要先 `TVM_EXPAND` 才讀得到。** 未展開的節點 `TVGN_CHILD` 回 0，
  看起來就像「Library 資料夾是空的」—— 而那正是我要判斷的事情本身。
  走訪時每個節點先送一次 `TVE_EXPAND`，**而且要走兩趟**（第一趟展開、第二趟才讀得完整）。
- ★ **Capture 有幾十個 `tooltips_class32` 的 top-level 視窗**，列舉時會洗版。
  過濾條件用 class 名稱，不要用「可見的第一個」。
- ★ **主視窗 class 是 `OrCaptureFrame`**，標題會跟著 active MDI child 變 ——
  `Allegro Design Entry CIS - [/ - (SCHEMATIC1 : PAGE1)]` 就是頁面在前景，
  `… - [<專案資料夾>\TEST.opj]` 就是專案管理員在前景。這是最便宜的視覺確認。
- ★ 不要對 CEF 承載的對話框送 `WM_CLOSE`（會讓 Capture 直接當掉，見 `gui`）。
  這裡講的全部是傳統 Win32 `#32770`，兩者不能混用。
- ⚠ **上面「projects were not properly closed … 要按確定」有例外**（live, 2026-12-01）：確定會把上次開著的專案全部載回來。要把上次開著的專案重新開回來就按確定（載回的是上次存檔的狀態，沒存的頁不會回來，見 `caparray`）；要乾淨的 session 跑產生器（磁碟上有上一版同名頁的設計）就按**取消**，否則 `OPage` / `PlaceWire` 可能畫進錯的 design 而且不報錯。見 `newdesign`、`multipage`。
- ★★ **只有一顆按鈕的錯誤／崩潰框，那顆「確定」常常是 id 2（IDCANCEL），不是 1。**上面的對照表是一般問句框；單鈕通知框一樣先讀 `GetDlgCtrlID` 再送（實例：dbdoctor 的崩潰框、Allegro 17.2 的 `SPMHDB-212` MessageBox 都是 2）。（live, 2026-09-18、2026-10-20）
- ★★ **PowerShell 5.1 的編碼雷**：沒有 BOM 的 UTF-8 `.ps1` 會被當系統碼頁（例如 cp950）讀，中文字串（例如按鈕文字 `是(&Y)`、中文路徑）變亂碼——存成有 BOM 的 UTF-8，或用字元碼組字；console stderr 也是同一個碼頁，Python driver 要強制 UTF-8 輸出才不會在 print 時當掉；`-NoProfile` 子行程用 `*>` 重新導向寫出的檔是 UTF-16，除非先設 `$PSDefaultParameterValues['Out-File:Encoding']='utf8'`。（live, 2026-09-19～2026-10-23）
- ★ **防毒可能擋掉這幾支工具的 `Add-Type`。**曾經有一次 `Add-Type` 編譯含 `EnumWindows` callback delegate 的 C# 被防毒擋下（Temp 底下的 DLL access denied），只有單純 `DllImport` 的 `Add-Type` 還能用；`capdlg.ps1`／`capmdi.ps1` 用的正是 delegate 版。遇到這個 access denied 是環境問題，不是 Capture 的問題。（live, 2026-11-25，單次）
- ★★★ **Git Bash 隨附的 `grep -i`（GNU grep 3.0）只要搭配 `-F` 或多個樣式（`-f <清單>`、多個 `-e`）就會 abort（exit 134），輸出是空的，看起來像「0 筆命中」。**拿它掃 diff 裡有沒有不該出現的字串（例如機密）、「沒命中就當乾淨」的流程，會把壞掉的掃描當成通過。2026-12-07 在 Git Bash（`/usr/bin/grep`，GNU grep 3.0）用假清單與假檔複測：`grep -c -i -F -f 清單 檔` 印 `Aborted`、`$?` 是 134，正負對照都一樣；`grep -i -F x 檔`（單一樣式）、`grep -i -E -f 清單 檔`、`grep --ignore-case -F -f 清單 檔`、對 `/dev/null` 也都 abort，`LC_ALL=C` 沒用。不會 abort 的：`grep -F -f 清單 檔`（不帶 `-i`）、`grep -i 單一樣式 檔`、`grep -i -E 'a|b' 檔`。修法有幾種，複測下來三種都能用：(1) `git grep --no-index -n -i -F -f 清單 -- 檔`：要在檔案所在的目錄樹裡跑，對目錄樹外的絕對路徑印 `fatal: ... is outside the directory tree`、exit 128，不是 0 或 1；(2) Python 逐條比，兩邊轉小寫、子字串，命中印行號、沒命中 exit 1；(3) 兩邊轉小寫、不帶 `-i`：`tr 'A-Z' 'a-z' < 檔 | grep -n -F -f 小寫清單`（`tr` 只轉 ASCII，英文字串夠用）。不管用哪一種，**先跑正對照（清單裡放一條一定會命中的字串）與負對照（不含任何清單字串的檔），而且只有 exit 0（有命中）與 1（沒命中）才算掃描有跑**；134、128 一律當失敗，不是「沒有命中」。（live, 2026-12-01、2026-12-02；2026-12-07 用假資料複測）
- ★ **Windows PowerShell 5.1 的 `Tee-Object` 沒有 `-Encoding` 參數。**背景啟動的命令寫成 `... | Tee-Object -FilePath x.log -Encoding utf8`，會立刻報 `A parameter cannot be found that matches parameter name 'Encoding'`，整個命令根本沒有開始跑；如果接著就去等那個背景工作，等的是一個不存在的東西。5.1 的 `Tee-Object` 除了 `-InputObject` 與通用參數，只有 `-FilePath`／`-LiteralPath`／`-Append`／`-Variable`（2026-12-07 用 `(Get-Command Tee-Object).Parameters.Keys` 列過）。只要寫檔就改用 `Out-File -Encoding utf8`（5.1 的 `utf8` 帶 BOM：`中文` 加換行存出來 11 bytes）；既要主控台輸出又要 UTF-8 檔，就先 `Tee-Object` 到檔案、再另外轉碼（`Tee-Object` 寫檔用什麼編碼沒查）。背景啟動後先確認輸出檔或行程真的出現，再開始等。跟前面「PowerShell 5.1 的編碼雷」那條是同一族。（live, 2026-12-07）
- ★ **`Get-Process` 一次給好幾個名字，只要有一個沒在跑，整個呼叫就以 exit 1 結束**，其他找到的照樣印出來。實例：狀態檢查 `Get-Process 程式甲, 程式乙` 只因為乙沒開，工具就回報失敗。`-ErrorAction SilentlyContinue` 只壓掉錯誤文字，**exit code 仍是 1**（2026-12-07 在一個代理用的 PowerShell 工具上驗過：`Get-Process -Name explorer, NoSuchProc1 -ErrorAction SilentlyContinue` 當最後一句時仍回 exit 1，推測工具看的是最後一句的成敗）。做法：先把結果收進變數，用內容判斷，而不是用 exit code：`$p = @(Get-Process -Name a, b -ErrorAction SilentlyContinue); if ($p.Count -eq 0) { 'none running' } else { ... }`；或改用 `Get-CimInstance Win32_Process -Filter "Name='a.exe' OR Name='b.exe'"`，查不到只是回空、exit 0（兩種都驗過）。（live, 2026-12-07）
- ★★ **掛載或轉址的磁碟代號（`<代號>:`）在 agent 的 shell 行程裡可能看不到，先複製到本機再處理。**看不到時，Git Bash 的 `ls` 回 `No such file or directory`，PowerShell 回 `Cannot find drive. A drive with the name '<代號>' does not exist.`，對代號根目錄的 `Test-Path` 是 False，`Get-PSDrive -PSProvider FileSystem` 也不列出它，所以這些訊息不代表檔案不存在。原因沒有查證。Allegro 對轉址磁碟的行為見 `headless` 的「轉址磁碟」那條。（live, 2026-12-07）
- ★ **`python -I` 會忽略 `PYTHONIOENCODING`（`-I` 隱含 `-E`、`-s`，3.11 起還有 `-P`；`-E` 讓所有 `PYTHON*` 環境變數都不讀），所以「先設 `PYTHONIOENCODING=utf-8` 再跑 `python -I`」不會讓輸出變 UTF-8。**主控台碼頁是 cp950（繁體中文 Windows）時，stdout 接到管線時 Python 退回 cp950 編碼：2026-12-07 量到 `sys.stdout.encoding`，設了變數、不帶 `-I` 是 `utf-8`，帶 `-I` 是 `cp950`，`-I -X utf8` 是 `utf-8`。cp950 裡沒有的字元（例如打勾符號）一印就丟 `UnicodeEncodeError: 'cp950' codec can't encode character`；常見的說法是「印中文會當」，複測時常用的中文字 cp950 編得了、不會丟錯，只是在 UTF-8 的主控台上變亂碼，所以崩潰的多半是 cp950 沒有的字元。修法三選一：`python -I -X utf8`（`-X` 不受 `-I` 影響）；腳本開頭 `sys.stdout.reconfigure(encoding="utf-8")`（`-I` 下複測可用）；輸出直接寫進 UTF-8 檔，再用工具讀檔。跟前面「PowerShell 5.1 的編碼雷」說的「Python driver 要強制 UTF-8 輸出」是同一件事，這條補上 `-I` 為什麼擋不住。（live, 2026-12-03、2026-12-07 複測）
- ★★ **從外面操作 WinForms 視窗（不動滑鼠、不送鍵盤）：按鈕對父視窗送 `WM_COMMAND`，核取方塊走 MSAA，UI Automation 幾乎幫不上忙。**這條是對 WinForms 的具體做法，在 .NET Framework 的 WinForms 視窗上、從 Windows PowerShell 5.1 量到。(a) 找控制項：按鈕、核取方塊、選項按鈕在 UI Automation 裡都是 `ControlType.Pane`、類別 `WindowsForms10.BUTTON.*`，用 `ControlType.Button` 找到 0 個，要用 Name 加類別找；.NET Framework 的 UIAutomationClient 對它們沒有任何 pattern（沒有 Invoke、Toggle），連 `LegacyIAccessiblePattern` 這個型別都沒有，一引用就報「找不到類型」。(b) 按鈕：用 `GetParent` 取父視窗，對父視窗 `PostMessage(WM_COMMAND, MAKEWPARAM(id, BN_CLICKED=0), 按鈕 hwnd)`，就會觸發按鈕的 Click。WinForms 控制項的 `GetDlgCtrlID` 回的是它的 hwnd，放進 wParam 的低 16 位會被截掉（示意，非實測值：`0x00AB1234` 只剩 `0x1234`），照樣按得到，可見 WinForms 是照 lParam 找按鈕。要用 `PostMessage`：按鈕會開模態視窗，`SendMessage` 要等那個視窗關掉才回來。`BM_CLICK` 這次也有作用，但上面崩潰對話框那條就是它沒作用的例子，預設還是用 `WM_COMMAND`。(c) 核取方塊、選項按鈕：`WM_COMMAND` 不會切換勾選（WinForms 只有 Button 會處理轉回來的 `BN_CLICKED`）。WinForms 的 BUTTON 類別一律是 owner-draw，`BS_STYLE` 讀出來全是 11，連一般按鈕也是，所以用樣式分不出核取方塊，`BM_GETCHECK` 也不能拿來讀勾選（依樣式判斷，沒有實際送過）。改用 MSAA：`AccessibleObjectFromWindow(hwnd, OBJID_CLIENT=0xFFFFFFFC, IID_IAccessible)` 拿到的是 WinForms 自己的 AccessibleObject，`accState(0)` 的 0x10（`STATE_SYSTEM_CHECKED`）是勾選（實測 0x100010 與 0x100000），`accDoDefaultAction(0)` 切換一次；中文 Windows 上 `accDefaultAction` 勾著時是「取消核取」、沒勾時是「核取」。(d) MSAA 的呼叫要寫在 `Add-Type` 的 C# 靜態方法裡：PowerShell 5.1 的 COM 轉接層看不到 `IAccessible` 的方法，直接呼叫 `$acc.get_accState(0)` 會報 `[System.__ComObject] 未包含名為 'get_accState' 的方法`。(e) 按鈕開出來的模態視窗與 MessageBox 是被擁有的頂層視窗，UI Automation 把它們掛在擁有者底下，不是 `RootElement` 的直接子元件。只查 `RootElement` 的 Children 會一直等不到，擁有者又因為模態變成 `IsEnabled=False`，看起來就像按了沒反應。改用 `EnumWindows` 找同一個 PID 的可見頂層視窗。(f) MessageBox（`#32770`）先核對標題，再對對話框 `PostMessage(WM_COMMAND, 按鈕 ID, 按鈕 hwnd)`；用 ID（6 是、7 否），不要比按鈕文字。(g) 判斷「有沒有跳出意外的視窗」不能只找 `#32770`：WinForms 未處理例外的視窗是一般的 Form。同一個 PID 的可見頂層視窗，除了預期會出現的與 `tooltips_class32`，都當成意外，先停下來，不要按。(h) WinForms 文字框的 UIA Name 就是它的內容，可能含有敏感資料：只需要標籤時只讀 STATIC 類別的 Name，輸出交給別人或別的工具之前先遮蔽。（live, 2026-12-10；(g) 是推論，沒有實際觸發）
- ★★ **Windows PowerShell 5.1 子行程的輸出被重導時，中文是用主控台字碼頁（例如 cp950）編碼的，`Write-Output`、`Write-Host`、`[Console]::Out` 都一樣；在子行程一開頭把 `[Console]::OutputEncoding` 設成 UTF-8 就解決。**2026-12-11 用一支只印兩個中文字的小腳本，從 Git Bash 以 `powershell -NoProfile -File x.ps1 > out.txt` 重導比對：(1) 什麼都不設，三種輸出都是 cp950；(2) 改成 `powershell -NoProfile -Command "[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false); & 'x.ps1'"`，三種都是 UTF-8；(3) 外面包一層 `cmd /c "chcp 65001 >nul & powershell -NoProfile -File x.ps1"`，三種也都是 UTF-8；(4) 子行程自己 `& 'x.ps1' *>&1 | ForEach-Object { [string]$_ } | Out-File -Encoding utf8` 寫檔，`Write-Output` 與 `Write-Host` 都進了檔案（帶 BOM 的 UTF-8），`[Console]::Out.WriteLine` 不經過管線，沒有進檔案。父行程用 `ProcessStartInfo` 接輸出時，`StandardOutputEncoding` 也要設成 UTF-8，兩邊對上才讀得對。⚠ 檢查結果時不要用 `python -I -c "print(...)"` 把檔案印出來看：`-I` 會忽略 `PYTHONIOENCODING`，Python 自己就用 cp950 印（見上面 `python -I` 那條），不管哪一種修法看起來都「還是亂碼」。2026-12-10 就因為這樣把 (2)、(3) 都當成沒用，最後直接用 `cat` 讀檔，才發現檔案本來就是對的。（live, 2026-12-10、2026-12-11 重測）
- ★★ **Windows PowerShell 5.1 的 `Get-Content` 沒帶 `-Encoding` 時，沒有 BOM 的檔案照 ANSI 字碼頁（例如 cp950）讀；UTF-8 的 JSON 裡有中文時，`ConvertFrom-Json` 可能整份失敗，也可能「成功」但字串是錯的。**失敗時 `Get-Content -Raw | ConvertFrom-Json` 可能報 `Unterminated string passed in.`，加上 `-Encoding UTF8` 就正常；錯誤訊息會把 JSON 原文印出來，檔案裡有機密就一起印出去。用小檔測：字串以 1 或 3 個中文字結尾時剖析失敗（是另一種剖析錯誤，訊息一樣帶著 JSON 原文），2 或 4 個字、或中文後面還有 ASCII 字元時剖析「成功」，但讀到的字串和 `-Encoding UTF8` 讀的不一樣。看起來是每個中文字的 3 個 UTF-8 位元組被當成 cp950 的雙位元組來解，落單的那個位元組把下一個位元組（常常是收尾的引號）一起吃掉，這點沒有逐位元組查證。做法：讀 UTF-8 檔一律帶 `-Encoding UTF8`（或用 `[IO.File]::ReadAllText(路徑, [Text.Encoding]::UTF8)`）；要給別人用 PowerShell 讀的檔，寫的時候加 BOM。和上面「PowerShell 5.1 的編碼雷」是同一族，那條講 `.ps1` 本身，這條講資料檔。（live, 2026-12-11）
- ★★ **Windows PowerShell 5.1 的 `Move-Item` 搬資料夾時，只要裡面有檔案被別的程式開著，就會把資料夾拆成兩半，而且看起來像搬成功了。**在同一顆磁碟上用測試資料夾重現：資料夾裡有一個檔案以 `ReadWrite`、只讓別人讀的方式開著，`Move-Item -Destination <目的地> -PassThru` 只出一段非終止的 `IOException`，管線照樣往下跑，`-PassThru` 照樣把那個資料夾輸出；結果目的地有一個資料夾（搬得動的檔案），原處也還留一個（被開著的那個檔）。要「整個搬走，不然完全不動」，改用 `[IO.Directory]::Move(來源, 目的地)`：同一顆磁碟上它是改名，裡面有檔案被開著時丟 `Access to the path ... is denied`，目的地已有同名資料夾時也丟例外，兩種情況都整個不動（同一天測過）；跨磁碟它不能用（.NET 文件的說法，沒有實測），所以目的地要放在同一顆磁碟。同一批測試的另外兩個坑：`Get-Content -ErrorAction SilentlyContinue` 讀一個被獨占開著（`FileShare.None`）的檔，回 `$null`、不出聲，拿它當 `Where-Object` 的條件就會默默跳過那個資料夾；`Get-ChildItem -Directory` 不加 `-Force` 列不出隱藏資料夾，`[IO.Directory]::GetDirectories` 列得出來，混用這兩種列法，看到的資料夾就不一樣。沒有檔案被開著時，`Move-Item` 可以跨磁碟搬資料夾。（live, 2026-12-10 重現；隱藏資料夾那點 2026-12-11 用小資料夾複測）
- ★ **用標準輸入餵 Windows PowerShell 5.1（`powershell -Command -`）時，多行的區塊（例如 `& { ... }`）後面要再多一個空行才會執行；少了那個空行，整段不跑、也沒有錯誤訊息，結束碼是 0。**單行的敘述不受影響。2026-12-11 複測：`printf '& {\n  "x"\n}\n' | powershell -NoProfile -Command -` 什麼都不印、exit 0，最後多一個 `\n` 就印出 `x`。拿這個方式做測試時記得補空行。真的貼進互動主控台會不會立刻執行，要看貼上的方式與主控台，沒有實測；所以給人貼的指令一律寫「先改好再貼」，不要寫「貼上後再改」。（live, 2026-12-10、2026-12-11 複測）
- ★★ **PowerShell 呼叫 P/Invoke 時，`$null` 傳進 `string` 參數會變成空字串 `""`，不是 NULL。**所以 `FindWindowW($null, '<標題>')` 等於找「類別名稱是空字串」的視窗，對任何視窗都回 0，很容易誤讀成「視窗不在」或「這種視窗找不到」。要傳 NULL 就用 `[NullString]::Value`。2026-12-17 用 Windows PowerShell 5.1 複測（`CharSet=CharSet.Unicode` 的 `FindWindowW(string c, string t)`，三個有主視窗的行程，用各自的 `MainWindowTitle` 找）：傳 `$null` 三個都回 0；傳 `[NullString]::Value` 三個都找到，hwnd 與 `MainWindowHandle` 相同。同一天就有一次因此把 `FindWindowW` 回 0 誤讀成「找不到那個視窗」。PowerShell 7 沒測。（live, 2026-12-17）
