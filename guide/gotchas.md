# 常見的坑與已知限制

[← 回首頁](../README.md)

日期標記（例如 `live 2026-08-01`）的意思見[驗證狀態](verification.md#證據等級)；app note 指 Cadence 的 Capture Tcl 應用說明。

## 動手之前要知道的六件事

細節都在 `capture_cookbook`，這裡只列六件不先知道就會付出代價的事。

**1. user action 需要 schematic view 是 active，光把專案打開不會給你這個。**
`IsSchematicViewActive` 是 0 的時候，每個 `Place*` 都丟 `Command Requires SchematicView`，
而畫面看起來完全正常。最省的做法是 `OPage SCHEMATIC1 {頁名}`，一個呼叫同時開頁並讓它變成
active MDI child；從行程外面走 Win32 訊息的四步流程在 `topic="gui"`。

**2. bridge 不回話有三種原因，從 client 看起來一模一樣。** 等不到回覆時，`capture_status` 寫
`WEDGED or DIALOG --`，不分是哪一種。對話框開著時也可能回 `BUSY`：前一個 request 還停在對話框那一行，
之後的可能拿到 `BUSY`，也可能等不到回覆。`BUSY` 一直不消失就別再重送，用 `capture_dialog` 看有沒有對話框。

* **腳本還在跑。** 大型走訪本來就慢，跑完就會回話。
* **Capture 彈了 modal dialog。** 這是重入而不是 deadlock，從行程外面
  `PostMessage BM_CLICK (0x00F5)` 給按鈕、或對 `#32770` 送 `WM_COMMAND` 帶 `IDOK (1)` /
  `IDCANCEL (2)`，十五毫秒就恢復；按之前先讀對話框內容、問過使用者，按錯按鈕可能丟掉還沒存的修改。
* **送進去的 Tcl 有不會結束的迴圈。** 這個沒救，事件迴圈本身就是被卡住的東西，`after` 排的 watchdog
  不會觸發，只能結束 process，那個 session 裡還沒存的修改會一起丟掉。

先找有沒有一個可見的、屬於 Capture 行程的 `#32770` 視窗，有就是對話框。沒有的話只能等，過一陣子再用
`capture_status` 複查；腳本慢和迴圈卡死從外面分不出來，要不要結束 process 由使用者決定。

對話框的情況 2026-08-01 那天發生四次，四次都這樣恢復，不用重開，也沒有丟掉工作。現在這一整套包在
`capture_dialog` 裡：`action='read'` 把每個對話框的標題、內文與每個按鈕的 hwnd 列出來，
`action='dismiss'` 要同時指名 hwnd 與按鈕才動手。先讀內文再按，是因為「無害的通知」和
「即將覆寫東西的確認」在標題上長得一樣。

**3. 指令吃英吋，資料庫回百分之一英吋。** `PlaceWire 4.00 1.00 6.00 1.00` 讀回來是
`x1=400 y1=100 x2=600 y2=100`。`capture_inspect` 的所有座標欄位都是 1/100 英吋，直接餵回
`Place*` 會差 100 倍。

**4. `PlacePart` 的 device 參數要從資料庫讀出來，不能猜。** 猜錯的下場是
`ERROR(ORCAP-1687)` 加一個 modal dialog。單一 device 的 package，device 名字是空字串。
`Open` 吃的是檔案路徑不是物件路徑，`Open {/SCHEMATIC1/PAGE1}` 只會換來另一個對話框。

**5. 絕對不要對 CEF 承載的對話框送 `WM_CLOSE`。** Tools > Utilities > Communication Server
（menu id 19043）開出來的 `#32770`，唯一的子視窗是 `CefBrowserWindow`，沒有 UIA tree，
訊息驅動不了。對它 `PostMessage WM_CLOSE` 會讓 Capture 當掉，下次啟動還會跳出安全模式
對話框，答 YES 就沒有自動載入了，見[安裝第 3 步](install.md#3-讓-capture-端載入-bridge)。

**6. double free 會讓 Capture 直接消失，`catch` 擋不住。** 同一個 iterator handle 呼叫兩次
typed destructor、或者手動 `sDeleteCPoint` 過的東西又被 `sReleaseAllCreatedPtrs` 掃一次，
兩種都是 process 沒了而不是卡住（live 2026-08-03，各實測一次）。兩種釋放方式只能選一種。

## 已知限制

排在前面的是會讓人做出錯誤決定的。

* **port 9925 沒有任何認證。** 見[信任邊界](security.md#信任邊界port-9925-沒有任何認證)。
* **已經開始跑的 request 沒有 watchdog。** 寫錯迴圈就是 Capture 永久卡死。寫任何迴圈之前先讀
  `capture_cookbook(topic="basics")`。v2 能擋的只有還沒開始跑的部分。
* **`capbridge.py` 會把「沒人在聽」誤診成「Capture WEDGED」。** `Bridge.tcl()` 用同一個
  `except socket.timeout` 包住 `socket.create_connection` 與後面的 recv 迴圈，訊息卻斷言連線
  已被接受。在測試用的電腦上，連關閉的 loopback 埠要大約兩秒才回 WSAECONNREFUSED，所以任何小於
  它的 deadline 都會拿到反過來的診斷。兩個補救方向完全相反：卡死要去找 modal dialog，沒人在聽只要
  `source capbridge.tcl`。`mcp_server.py` 把工具 timeout 下限拉到 3.0 秒當緩解，CLI 與其他呼叫者
  仍然會中，而最會發作的時機正是 bring-up。認 `def tcl` 底下那個
  `except socket.timeout:`，不要認行號。
* **兩種 iterator 終止條件不同。** 物件型測 `NULL`；名稱型的 `NextName` 回的是 DboState 物件，
  要測 `[$st Failed]`。用 `== 0` 測名稱型永遠不會成立，這就是弄死 session 的那一行，而正確版本
  至今沒有在真機上跑過。
* **`DboTclHelper_sReleaseAllCreatedPtrs` 是 process 級的破壞。** 它會釋放整個 interpreter 裡所有
  未回收的 DboTclHelper 配置，包含使用者自己 script 持有的 CString。`::ccbx::unwind` 會呼叫它，
  所以唯讀的 `capture_inspect` 與 `capture_netparts` 每次收尾也會；`tools/page_filter.tcl` 連掃描與
  dry run 都一樣。不呼叫就每次都洩漏。單一序列化請求下兩害相權選了這個，不代表安全。
* **走訪結束的代碼只在 Capture 17.2 量過。** `::ccbp::clearpages`、`tools/page_filter.tcl` 與
  `standalone/` 的刪頁工具，靠 DboState 的代碼 1022 分辨「走完了」和「中途失敗」。別的版本若用別的
  代碼，它們會在刪頁之前中止，不會誤刪。2026-12-23 這三者在 17.2 的測試設計上都
  走完並照常刪頁，沒有把走完誤判成失敗。
* **索引的解析有已知的缺口，而離線測試照現況通過。** 寫在同一行的簽名不驗參數，預設值裡有逗號就會切錯；
  少數簽名會漏掉，例如 `CapCustomDRCElectricalAddItem`；找不到附錄標題時會改用寫死的行號（見[安裝第 5 步](install.md#5-本機的-cadence-材料)）。`mock/indexer_test.py` 把這些行為寫成斷言，全綠不代表沒有這些缺口。
* **`capture_status` 可能被前一個工具呼叫擋住。** 工具呼叫由單一 worker 序列化，一個用預設 60 秒的
  `capture_inspect` 會把 status 擋 60 秒，而最需要看狀態的就是那個時候。
* **沒有 namespace 隔離。** `uplevel #0` 表示所有呼叫者共用 global namespace。並行 request 會被
  拒絕，但依序的呼叫之間共用 global 變數仍然會互相覆蓋，用穩定的前綴。
* **non-BMP 字元會壞**（emoji、CJK ext-B），雙向都是。這是 Capture 自己的 Tcl 8.6 build 的限制。
  BMP 繁體中文正常。
* **`capbridge.tcl` 與 `capbridge_lib.tcl` 裡刻意沒有任何中文字。** Capture 用系統編碼
  （例如繁體中文 Windows 的 cp950）source 它們，而檔案存的是 UTF-8。中文說明放在 `cookbook.py` 與 `modules/`，
  由 Python 以 UTF-8 讀。
* **Session Log 每筆 request 一行**，整包帶著 percent-encoded 的 frame，由 stock 的
  `::capCommServer::ClientRequestHandler` 寫出。順帶確認了出貨走的是 stock dispatch 路徑，
  不是 `::ccb::handleReq`（live 2026-08-01）。
* **Command Window 沒辦法從外部程式化驅動**（`tools/cap_cmdwin.ps1` 與 `tools/cap_type.ps1` 是
  失敗紀錄）：`WM_SETTEXT` 被 subclass 吃掉，`EM_REPLACESEL` 只改顯示的字，真實按鍵被繁中輸入法
  攔截。正解是 socket 加 autoload。
