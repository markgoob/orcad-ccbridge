# 驗證狀態

[← 回首頁](../README.md)

## 證據等級

這裡和其他分頁裡，每一句「會動」都帶日期與證據等級，三種等級不能混著讀：

| 標記 | 意思 |
|---|---|
| `live` + 日期 | 對真的 Capture session 跑過，而且把結果讀回來對過 |
| `offline` | 在 Cadence tclsh 8.6.0 或 Python 上跑過。語法、控制流程、framing、清理紀律成立，Dbo* 的語意不成立 |
| `索引` / `手冊` | 只從 `api_index.json` 或 app note 推導，沒有執行過 |

這些文件說的 app note，是 Cadence 的 Capture Tcl 應用說明。

stub 是照 app note 寫的，所以對真實 API 的誤解會被 stub 忠實重現然後照樣通過。
離線 suite 全綠的那一輪，bridge 裡有兩個 load-blocking 缺陷，suite 一個都沒看到。

## 現在的狀態

下表是主要的五次真機 session，涵蓋的東西不同。各 cookbook topic 另有其他日期，以該 topic 寫的為準：

| 日期 | 環境 | 涵蓋 |
|---|---|---|
| 2026-07-31 | wire protocol v1 | 對 Dbo* API 的結論仍成立；對 bridge 的結論不成立，協定隨後改寫成 v2 |
| 2026-08-01 | Capture 17.2，小型測試專案，v2 | 首次真機往返。8 個 view 讀回正確，`PlaceWire` / `PlacePort` / `PlacePart` 都生效且讀得回來，File > Save 真的寫進磁碟 |
| 2026-08-03 | Capture 17.2，一份約百頁的真實設計；另在測試專案上建電容頁 | `capture_netparts`、`::ccbp::caparray`、以及兩個把正確答案蓋成 `degraded` 的缺陷 |
| 2026-09-04 | Capture 17.2，全新空設計（暫存資料夾裡的拋棄式專案，跑完已刪） | 一批修正的行為驗證：連線計數回收、tricap 的 source-time `HOME`、`::ccbp::libDir` 的 release 比對、`::ccbt::mixarray` 端對端 |
| 2026-12-23～24 | Capture 17.2，測試設計 | `::ccbp::clearpages` 的 `expect` 規則（VERSION 16）、`tools/page_filter.tcl` 的分段刪頁、`::ccbt::mixarray`、`standalone/` 刪頁工具兩版 |

### 真機驗過的

* **讀取**：`capture_inspect` 的 `summary`、`designs`、`libs`、`schematics`、`pages`、
  `parts`、`pins`、`wires` 八個 view（live 2026-08-01）；`capture_netparts` 在一份約百頁的真實
  設計上答出「某條 net 上有幾顆某 footprint 的零件」（live 2026-08-03）。
* **寫入**：`PlaceWire` / `PlacePort` / `PlacePart` 三個 user action（live 2026-08-01）；
  `NewPage` + `NewPlacedInst` + `SetReference` / `SetPartValue` / `SetPCBFootprint` +
  `NewPort` / `NewGlobal` + `SaveDesign` 的整條資料庫建頁路徑，單頁 150 顆電容跑過兩次，
  之後包成 `::ccbp::caparray`（live 2026-08-03）。
* **連線真的會傳播**：五段 wire 加上放上去那顆零件的 pin 1 全部回報同一條 net，pin 2 回報空
  net（live 2026-08-01）。反面證據同樣是量到的：資料庫路徑的 `NewWireScalar` 只畫幾何、
  不建 connectivity（live 2026-08-03，14 條 DB wire 全部 net 為空）。接線要走 `PlaceWire`。
* **連線計數真的會回收**（live 2026-09-04）。`::ccb::drop` 的遞減在真實 Capture 裡成立，這件事
  離線測不出來：原廠的 `::capCommServer::ClientRequestHandler` 從來不關 socket，所以釋放
  完全靠 client 的 FIN 觸發 readable event，而離線 suite 的 client 跟 server 在同一個
  interpreter 裡。實測用自己寫的原始 socket client，一個 cycle 一條連線、記錄本機埠證明
  是十條**不同**的連線：十次都讀到 `mConnCount = 1`；再 hold 住一條**已收到回覆**的連線
  （它的 read deadline 在 dispatch 時已取消），讀到 `2`，放掉後回到 `1`。
  那個 `2` 是判別法：只看「十次都是 1」無法區分「正常回收」與「計數器根本不會動」。
* **tricap 的 `HOME` 是 source 時抓的**（live 2026-09-04）。`::ccbt::HOME` 讀到
  `<repo>`（clone 的絕對路徑），而同一時刻 `pwd` 是 Cadence 安裝裡的 `tools/bin`，兩者不同；
  舊版會把 `TRI_CAP.OLB` 的預設路徑解析到後者。`::ccbp::libDir` 回 `…/tools/capture/library`，
  `LIBWHY` 讀作 `cds_root -> <Cadence 安裝>`，
  走的是強證據路徑而不是 `glob, newest version -- RELEASE UNKNOWN` 那個猜測分支。
  讀不到執行中的版本時就會走猜測分支，挑最新的那一套，而產生器成功時的回覆不會提這件事。裝了
  多個版本的電腦，放零件之前先用 `capture_eval` 跑一次 `::ccbp::libDir`，再讀 `$::ccbp::LIBWHY`，
  確認符號來自哪一版。
* **`::ccbt::mixarray` 端對端**（live 2026-09-04）。在一個全新空設計上各放一顆 TRI 與 CAP：
  回報 `placed 2/2 (fails=0), refdes C1-C2, cols=2, wires ok=5 fail=0, A1, saved`，
  無 `[WARN]`，代表兩條 `GetLib` 都吃下了 `[file join $libdir …]`。
  **不能只看那行字驗收**：`wires ok=5` 只數 `PlaceWire` 沒拋錯，不代表接上了。要看的是
  讀回 6 個腳位、**每一個都有網路、零浮接**（TRI 的 IN/OUT 進電源網路、G_1/G_2 進地，
  CAP 兩腳各一）。錯 release 的符號腳位偏移對不上，就是在這裡露出來。
* **`SaveDesign` 沒有寫到共用 library**（live 2026-09-04）。`mixarray` 會呼叫
  `MarkAllLibForSave` 再 `SaveDesign`，而當下開著三個 library。跑之前與跑之後各取一次
  `Discrete.olb`、`capsym.olb`、`TRI_CAP.OLB` 的 SHA-256 與 mtime，**三個都完全相同**。
  安裝樹裡的 library 是全機共用的，一旦被寫就影響每一個真實設計。
* **`mixarray` 存檔後從磁碟重讀**（live 2026-12-23、12-24，17.2，測試設計）。`CAP` 單欄與雙欄
  各建一頁，重讀存出來的檔，零件與線都在。缺零件庫檔，或電源與接地的網名空白、相同時，在建頁之前回
  `ABORT`，設計不變。`TRI` 型別沒有測。
* **刪頁**（live 2026-12-23，17.2，測試設計）。`::ccbp::clearpages` 不帶 `expect`、給空白或給錯都回
  `ERR`，一頁都不刪；給對才刪掉全部頁面並存檔。`tools/page_filter.tcl` 照
  `capture_cookbook(topic="pagedelete")` 的四段跑完，只刪掉不符合 pattern 的頁；12-24 用當時的版本又跑過，
  打錯的 `-limit`、`-mark` 在刪除之前就報錯。之後第 1～3 段加的核對只用替身測過。
* **`standalone/` 刪頁工具兩版**（live 2026-12-23、12-24，17.2，測試設計）。正常情況存檔後重開 Capture，從磁碟
  驗收通過。接上既有的 Capture 而另有設計沒存檔時，兩版都不強制關閉、不清鎖檔，回報「已存檔，尚未從
  磁碟驗收」，結束碼 1，那份設計沒存檔的修改還在。

### 沒有真機驗過的

* `capture_inspect` 的 `nets`、`hier`、`selection`、`props` 四個 view 一次都沒跑過。`ports` 只在
  2026-11-17 那天用過（見 `capture_cookbook(topic="multisection")`）。
* 掛著 live 標籤的那 8 個 view，全部是在 2026-08-01 之後的兩次修改（`occurrences` 欄、
  改走 DboState 檢查的 advance）**之前**跑的，所以只在 pre-fix 形狀下被證明過。
  這 8 個還要重跑。
* `capture_inspect` 沒有 ground truth scratch 設計可以對。上面的「結果正確」到目視比對為止，不是對著手寫
  清單核對。2026-12-23、12-24 的刪頁測試例外：測試設計每一頁的零件數與線數事先就知道，逐頁比對過。
* occurrence 與 instance 的語意沒測過。`capture_inspect` 全程讀 instance 層，在有重複階層
  block 的設計上輸出可能安靜地錯。
* MCP 條目沒有被真的 Claude Code client 載入過，至今全部走 subprocess pipe。
* 沒有做過獨立的安全稽核。
* `tools/page_filter.tcl` 在刪頁結果不明時停下來的路徑，只用 stub 測過。
* `::ccbt::mixarray` 因為零件庫裡缺 package 或符號而中止的路徑只用 stub 測過，沒有先 source
  `capbridge_caparray.tcl` 的情況也沒有在真機上走過。這幾種都會在建立頁面之前回 `ABORT`。缺零件庫檔的
  `ABORT` 在 2026-12-23 真機驗過，作用中的設計和 `expect` 不符時的 `ABORT` 在 2026-08-06 真機驗過，
  兩種都沒有建立任何東西。

### 會改設計的指令沒有任何保護

**`Delete`、`Move`、`ReplacePart`、`SetProperty`、`capSaveCompleteProject`、`Shell`、`TclScript`
等 15 個會改東西的 user action 通過 allow-list 會被送出**，資料庫層的建頁與存檔也已經在真機上
跑過。用這些工具做任何編輯，都沒有 transaction、沒有 undo marker、沒有 dry-run、沒有 rollback、
沒有確認步驟。

「Dbo* 層的修改會不會進 `Edit > Undo` 的堆疊」是還沒有人量過的實證問題，而 app note 的 27 個
Transaction 全部出現在附錄、教學章節一次都沒示範過，所以讀更多手冊解決不了。

## 還沒關掉的關卡

原本那份 bring-up 檢查表已經走過一次。到今天為止還沒關掉的是：

1. **ground truth scratch 設計**。專案裡不存在。需要一個小 `.dsn`，記下確切的
   page / part / pin / net / wire 數，外加一個被實例化兩次的階層 block，內容清單要用手讀
   schematic 寫出來而不是用被測工具產生。沒有它，每一個 live 結果都是一個沒有東西可以對照的
   斷言。不要拿使用者的真實設計當 fixture。
2. **destructor 的記憶體量測**（只做完一半）。`cleanup_commands_missing` 只抓得到
   「名字不存在」，抓不到「名字存在但釋放錯東西」。18 個名字目前全部存在於索引的符號表，那是
   索引級證據不是 live 證據。做法是記下 private bytes、跑 20 次某個 view、再記一次，然後換一個
   會配置 iterator 的 view 重做。
3. **獨立的安全稽核**。還沒有做過。
4. **`indexer.py --live`**。跑完之後 7,655 個符號、147 個「手冊有 binary 沒有」、
   231 個 CIS-only、532 筆 staticness 才從推論變成量測。
5. **真的 Claude Code client**。至今全部走 subprocess pipe。

另一項沒有真機驗過的是：一次一個 `what` 走完並對照 ground truth，順便看 DboState 是不是 sticky，
見[沒有真機驗過的](#沒有真機驗過的)。
