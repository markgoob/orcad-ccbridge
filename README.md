# orcad-ccbridge — 從 Claude Code 操作 OrCAD Capture CIS

Capture 內建 Cadence 官方的 Communication Server（Tcl socket 伺服器，Cadence 的 Capture Tcl 應用說明有專章介紹）。
orcad-ccbridge 把這條官方管道包成 MCP server，讓 Claude Code 讀寫正在執行的 Capture session。
Capture 端的 Tcl bridge 與它的檔案沿用 `capbridge` 這個名字：`capbridge.tcl`、`CAPBRIDGE_*` 環境變數、
`capbridge:` 錯誤前綴都是。

Capture 有現成的 socket server 框架，所以走 TCP。同屬 Cadence 的 Allegro 沒有對應的 ipc* SKILL family，
那邊只能走命令列加檔案輪詢。

這個 repo 不含任何 Cadence 的文件或檔案。少數功能需要 Cadence 的材料（API 索引、應用說明查詢、vendor
模組），由你從自己的 Cadence 安裝在本機產生或放置，步驟見〈安裝〉第 5 步。這些檔案不能散布，工具的
回覆也會把手冊與設計內容送進模型，見〈Cadence 內容與設計資料〉。授權見文末〈授權〉。

另有一個架在這條 bridge 上的 Claude Code skill：[`skills/orcad-schematic-gen/`](skills/orcad-schematic-gen/SKILL.md)。它把「從 Python spec 產生多頁 Capture 17.2 設計（.OLB + .DSN）、pstswp／netrev 驗收、Capture 25.1 匯出 PDF、帶 LCSC 料號的 BOM、選用的 Allegro 17.2 headless footprint」整條流程包成腳本與離線測試，附 ESP32-PICO-D4 範例；放在 repo 裡直接用，複製到 `~/.claude/skills/` 的話要在 `scripts/config.toml` 設 `capbridge_dir`。

---

## 讀這份文件的規矩

每一句「會動」都帶日期與證據等級，三種等級不能混著讀：

| 標記 | 意思 |
|---|---|
| `live` + 日期 | 對真的 Capture session 跑過，而且把結果讀回來對過 |
| `offline` | 在 Cadence tclsh 8.6.0 或 Python 上跑過。語法、控制流程、framing、清理紀律成立，Dbo* 的語意不成立 |
| `索引` / `手冊` | 只從 `api_index.json` 或 app note 推導，沒有執行過 |

這份文件說的 app note，是 Cadence 的 Capture Tcl 應用說明。

stub 是照 app note 寫的，所以對真實 API 的誤解會被 stub 忠實重現然後照樣通過。
離線 suite 全綠的那一輪，bridge 裡有兩個 load-blocking 缺陷，suite 一個都沒看到。

---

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
  `<repo>`（clone 的絕對路徑），而同一時刻 `pwd` 是 Cadence 安裝裡的 `tools/bin`——兩者不同
  正是重點，舊版會把 `TRI_CAP.OLB` 的預設路徑解析到後者。`::ccbp::libDir` 回 `…/tools/capture/library`，
  `LIBWHY` 讀作 `cds_root -> <Cadence 安裝>`，
  走的是強證據路徑而不是 `glob, newest version -- RELEASE UNKNOWN` 那個猜測分支。
  讀不到執行中的版本時就會走猜測分支，挑最新的那一套，而產生器成功時的回覆不會提這件事。裝了
  多個版本的電腦，放零件之前先用 `capture_eval` 跑一次 `::ccbp::libDir`，再讀 `$::ccbp::LIBWHY`，
  確認符號來自哪一版。
* **`::ccbt::mixarray` 端對端**（live 2026-09-04）。在一個全新空設計上各放一顆 TRI 與 CAP：
  回報 `placed 2/2 (fails=0), refdes C1-C2, cols=2, wires ok=5 fail=0, A1, saved`，
  無 `[WARN]`，代表兩條 `GetLib` 都吃下了 `[file join $libdir …]`。
  **驗收不是那行字**：`wires ok=5` 只數 `PlaceWire` 沒拋錯，不代表接上了。真正的證據是
  讀回 6 個腳位、**每一個都有網路、零浮接**（TRI 的 IN/OUT 進電源網路、G_1/G_2 進地，
  CAP 兩腳各一）。錯 release 的符號腳位偏移對不上，就是在這裡露出來。
* **`SaveDesign` 沒有寫到共用 library**（live 2026-09-04）。`mixarray` 會呼叫
  `MarkAllLibForSave` 再 `SaveDesign`，而當下開著三個 library。跑之前與跑之後各取一次
  `Discrete.olb`、`capsym.olb`、`TRI_CAP.OLB` 的 SHA-256 與 mtime，**三個都完全相同**。
  這是量出來的，不是推論——安裝樹裡的 library 是全機共用的，一旦被寫就影響每一個真實設計。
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
  下一次開機第一件事是重跑它們。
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

### 寫入路徑已經在出貨，而且沒有護欄

**`Delete`、`Move`、`ReplacePart`、`SetProperty`、`capSaveCompleteProject`、`Shell`、`TclScript`
等 15 個會改東西的 user action 通過 allow-list 會被送出**，資料庫層的建頁與存檔也已經在真機上
跑過。用這些工具做任何編輯，都沒有 transaction、沒有 undo marker、沒有 dry-run、沒有 rollback、
沒有確認步驟。

「Dbo* 層的修改會不會進 `Edit > Undo` 的堆疊」是還沒有人量過的實證問題，而 app note 的 27 個
Transaction 全部出現在附錄、教學章節一次都沒示範過，所以讀更多手冊解決不了。

---

## 安裝

### 1. 取得 repo

```bash
git clone https://github.com/markgoob/orcad-ccbridge.git
```

底下每一處寫成 `<repo>` 的地方，都換成你自己的 clone 位置；工具訊息裡的路徑也一樣。
`<Cadence 安裝>` 指你的 Cadence SPB 安裝目錄，例如 `C:\Cadence\SPB_17.2`。

程式碼本身不需要你告訴它裝在哪。`capbridge.py`、`capbridgeInit.tcl` 與
`mock/caparray_math_test.py` 都從自己的檔案位置推導（Python 用 `__file__`，Tcl 用
`[info script]`），所以 clone 放哪裡都能跑。要寫實際路徑的只有三個進入點：`.mcp.json` 的
`args`、在 Command Window 手動 `source` 的那一行，以及安裝樹裡的 shim。

### 2. 註冊 MCP server

寫進專案的 `.mcp.json`：

```json
{
  "mcpServers": {
    "capture": { "command": "<python>",
                 "args": ["<repo>\\mcp_server.py"] }
  }
}
```

`<python>` 要是直譯器的絕對路徑（測試時用的是 Python 3.13）。或 `claude mcp add capture -- python
<repo>\mcp_server.py`。要重開 Claude Code 才生效。純標準庫，沒有 venv、沒有 pip 步驟。

`CAPBRIDGE_PORT` 覆蓋預設的 9925，只讀環境變數、不接受 per-call 參數，免得一個壞參數把 bridge
指到別的本機服務。9925 被沒退乾淨的 Capture 佔住時，在 Capture 裡 `::ccb::start 9926`，然後在
`.mcp.json` 的 `capture` 條目加 `"env": {"CAPBRIDGE_PORT": "9926"}`。

值不是 1 到 65535 的數字時會被忽略，而且沒有任何訊息：server 照樣連 9925；沒有設
`CAPBRIDGE_NO_LAUNCH` 時，也照樣會自動啟動 Capture。設好之後用 `capture_status` 確認，它只在用的不是預設埠時印出 `using port` 那一行，沒看到
就表示實際用的是 9925。

### 3. 讓 Capture 端載入 bridge

手動，當下 session 立即可用，在 Capture 的 Command Window 貼一行：

```tcl
source {<repo>/capbridge.tcl}
```

自動載入（live 2026-08-01 端對端驗過），唯一有效的位置是安裝樹（使用者自有目錄與幾種 `CDS_SITE`
佈局都實測過，Capture 不會從那裡 autoload）：

```
<Cadence 安裝>\tools\capture\tclscripts\capAutoLoad\capbridgeInit.tcl
```

⚠ 這一步會寫進 Cadence 的安裝樹。通常需要系統管理員權限，而且那個資料夾對這台電腦上每一個使用者
啟動的 Capture 都生效；多人共用的電腦上不要裝，也不要手動開 bridge，原因見〈信任邊界〉。寫入前先確認同名檔不存在、必要時先備份那個資料夾；
移除時只刪 `capbridgeInit.tcl` 這一個檔。

每次啟動 Capture 都會執行 clone 裡當下的內容，不管是哪個帳號啟動的。所以 clone 要放在只有你自己能
寫入的資料夾：別人改得了那裡的檔，就能讓每個用這套 Capture 的人執行他寫的 Tcl。

裝進去的是一支很小的 shim，唯一一行可執行的是
`catch { source {<repo>/capbridgeInit.tcl} }`，所以改邏輯永遠不用動 Cadence 安裝樹
裡的東西，移除整合只要刪那一個檔。`autoload.log` 出現 `loaded from:` 只代表 shim 跑到了；重開 Capture 之後，`capture_status` 顯示 bridge
有回應，而且聽 127.0.0.1:9925 的是剛開的那個 Capture（`netstat -ano | findstr :9925` 的 PID 和它相同），才算成功。
shim 用絕對路徑 source，`capbridgeInit.tcl` 再由 `[info script]` 認出自己在哪，clone 因此可以
放在任何地方。

兩件會卡住人的事：

* **shim 只裝在其中一個 install，起錯的那個看起來完全正常。** 同一台電腦裝了兩套 Capture（例如
  17.2 與 17.4）而 shim 只在其中一套時，起另一套會得到一個開得起來、畫面正常、但永遠不回應
  bridge 的 Capture，症狀讀起來像「bridge 壞了」，其實是「起錯 Capture」。`capture_launch` 只把
  帶 shim 的 install 當候選，就是為了這件事。
* **Capture 當掉之後，autoload 會被安靜關掉。** 下一次啟動會跳「Capture Custom Launch」安全
  模式對話框，裡面的 `Skip Custom TCL scripts` 答 YES 就沒有 autoload 了，而且哪裡都不會報錯，
  症狀只是 bridge 沒在聽。答 NO（button id 2）。

⚠ 裝了 autoload 就是每次開 Capture 都自動開 9925，而那個埠沒有任何認證（見〈信任邊界〉）。
保守的做法是手動 `source`，用完 `::ccb::stop`。

`::ccb::stop` 會關掉埠與連線，但不會還原全域的 `::bgerror`。session 裡原本沒有這個 proc 時，載入
bridge 會裝一個只寫 Session Log 的版本，其他 Tcl 的背景錯誤之後也只會出現在那裡，重開 Capture 才會
還原。

### 4. 確認它真的活著

```
capture_status
capture_inspect(what="summary")
```

`summary` 有兩列是給人看的：`lib_version` 必須讀作 **`capbridge_lib/4`**，`cleanup_commands_missing`
應該是 `none`（18 個 cleanup 指令在這個 build 裡一個都不缺）。版本對不上就是 library 沒推進去，
或者 server 與 library 版本 skew，不要繼續往下做。

### 5. 本機的 Cadence 材料

bridge 本身、`capture_status`、`capture_inspect`、`capture_netparts`、`capture_eval` 與
`capture_cookbook` 不需要這一步。下面三樣由你從自己的 Cadence 安裝在本機產生或放置，`.gitignore`
已經把它們排除在版本控制之外。這些檔案含有 Cadence 的內容，處理方式見
〈Cadence 內容與設計資料〉。

索引與 app note 只在 server 第一次用到時讀一次，連讀取失敗也會記住。所以建好或更新之後，都要重新
啟動 MCP server。

| 路徑 | 怎麼來 | 缺少時 |
|---|---|---|
| `docs/OrCAD_Capture_TclTk_Script.md` | Cadence 的 Capture Tcl 應用說明，由你自己轉成 Markdown 放在這個路徑。repo 沒有附轉換工具，三個附錄的標題列要照表格下面的寫法 | `capture_doc`、`capture_guide` 無法使用；建出來的索引沒有參數名與回傳型別，也沒有 user action 名單，所以 `capture_command` 一律拒絕 |
| `api_index.json` | 在 repo 根目錄執行 `python indexer.py --stats`，讀 Capture 安裝裡的模組與上面那份 Markdown | `capture_api` 無法回答；`capture_command` 一律拒絕（fail closed，不會退化成 deny-list）；`capture_doc` 靠它找條目，會回答沒有 app note 條目，即使手冊裡有 |
| `modules/vendor/*.md` | `python modules_build.py`（不帶 `--index`）會把 `modules_build.py` 裡 `VENDOR` 表列出的 Cadence 安裝 doc 資料夾轉成模組；資料夾不存在就印 `SKIP` 跳過，路徑跟你的安裝不同時改那張表 | 少一層參考資料，其他工具照常運作 |

`indexer.py` 靠標題列找出三個附錄的範圍，行首要正好是 `## 18 Appendix A`、`## 19 Appendix B`、
`## 20 Appendix C`，前面不能有空白。找不到時它會改用寫死的行號，不會警告：可能解析到錯的段落，文件
比較短時還會直接以 `IndexError` 結束。建完先用 `capture_doc` 抽查幾個指令，確認內容對得上。

`indexer.py` 的選項：

* `--stats`：寫完印出摘要。
* `--release <版號>`：裝了不只一套時指定要哪一套（例如 `17.2`）；不指定會被擋下來。
* `--bin-dir <tools\bin>`：跳過探測，照給的目錄讀。
* `--live`：用執行中 Capture 的命令清單，取代從執行檔讀到的那一份，不是附加。所以列舉常數，以及
  當時還沒載入的命令，之後都會查不到。bridge 要活著，連的固定是 9925，不讀 `CAPBRIDGE_PORT`。
  執行中的 Capture 必須和 `--release` 是同一版；程式不檢查這一點，不同版就會得到標錯版本的索引。
* `--allow-no-binary`：模組沒有全部讀到也照樣寫出只有 app note 的索引。這種索引的存在性答案不可信。
* `--out <檔名>`：寫到別的檔名，預設是 repo 根目錄的 `api_index.json`，MCP server 也只讀那一個。它
  只拒絕寫進正在讀的 `tools\bin` 與 `C:\Cadence` 底下，不解析 junction 或符號連結；Cadence 裝在別處
  時，`tools\bin` 以外的安裝目錄都不擋。

`python modules_build.py` 不帶 `--index` 時，除了轉出 vendor，也會重新產生 `modules/` 底下的 tools、
cookbook 與 views；已經存在而內容不同的檔一律略過（印 `SKIP`），除非加 `--force`。改過 module 之後不需要
這樣跑，只要 `python modules_build.py --index`：

* tools 與 cookbook 的內容就是從 `modules/` 現有的檔讀來的。資料夾遺失時這支建不回來，要用 git 還原。
* tools 與 cookbook 的檔都有手寫的 `order`，重新產生的沒有，所以不加 `--force` 時全部略過，內容不變。
* `--force` 會丟掉手寫的 `order`、`tags` 與摘要，工具與 topic 的順序也會跟著變；tools 與 cookbook 的
  內文保留，views 手改過的文字會被蓋掉。
* 要重新轉一份 vendor 文件，刪掉 `modules/vendor/` 裡那個檔再跑，不要用 `--force`。

---

## 工具

server name 是 `capture`，所以工具叫 `mcp__capture__capture_*`。十一個工具的完整說明在
`modules/tools/*.md`，那些檔案就是執行期真正送給模型的描述與 schema。

| Tool | 用途 |
|---|---|
| `capture_status` | 分診：Capture 在不在、主執行緒回不回應、bridge 通不通、有沒有 modal dialog、schematic view 是不是 active。出問題先叫這個 |
| `capture_launch` | ⚠ 會在你的電腦上啟動真的 Capture。沒有 Capture 行程時把它起起來，等到 bridge 真的會回話為止。只挑裝了 shim 的 install，符合的不只一個就拒絕並列出來，不猜。偵測到已經有 Capture 在跑就只報 PID 與 bridge 狀態，不再啟動；兩個 MCP server 幾乎同時呼叫時無法保證，可能各起一個 |
| `capture_dialog` | ⚠ 會按下真實 Capture 對話框上的按鈕。讀擋住 bridge 的 modal dialog，**含內文**，並且只用指名按鈕的方式關掉一個。`capture_status` 只知道有對話框，不知道它說什麼。Capture 沒有對話框時，讀到的會是桌面上其他程式的對話框 |
| `capture_inspect` | 唯讀讀取設計，包掉所有 marshalling。13 個 view。收尾時會釋放整個 interpreter 的 DboTclHelper 配置，見〈已知限制〉 |
| `capture_netparts` | 回答「某條 net 上有幾顆某 footprint 的零件」這一類過濾式問題 |
| `capture_eval` | 送任意 Tcl。錯誤行號準確，沒有 wrapper offset |
| `capture_command` | 送單一 user-action 指令，先擋 `IsSchematicViewActive`，指令字必須在索引的 Appendix A 名單內。需要第 5 步的 `api_index.json`，而且建索引時要有 app note |
| `capture_api` | 這個 build 有沒有這個命令、參數是什麼、class 的繼承鏈。需要第 5 步的 `api_index.json` |
| `capture_doc` | app note 的該命令參考條目，所有 overload 加型別。需要第 5 步的 app note 與 `api_index.json` |
| `capture_guide` | app note 的長篇章節。需要第 5 步的 app note |
| `capture_cookbook` | 有出處標記的 recipe 與坑 |

`capture_launch` 還會**自己跑**：任何需要 bridge 的工具發現一個 Capture 行程都沒有時，它不必被
呼叫就會啟動一個。這個自動啟動只在預設埠成立（所以離線 suite 永遠起不了真的 Capture），
`CAPBRIDGE_NO_LAUNCH=1` 可以整個關掉。`capture_status` 刻意不觸發它 —— 會改變自己所報狀態的
分診不是分診。

一輪典型的用法：

```
capture_status                                    # 先分診
capture_cookbook(topic="basics")                  # 寫任何迴圈之前先讀
capture_inspect(what="summary")                   # 有沒有設計開著、lib_version 對不對
capture_inspect(what="parts", max_rows=50)        # refdes / value / footprint / 座標
capture_netparts(net="VDD_CORE", footprint="C0402")
capture_api(pattern="DboSession_CreateDesign")    # 三組 overload 都列出來
capture_doc(name="PlaceWire")
capture_eval(code="return [info commands DboTclHelper_sMake*]")
```

### `capture_inspect`

13 個 `what`：`summary`（從這個開始）、`designs`、`libs`、`schematics`、`pages`、`parts`、
`pins`、`wires`、`ports`、`nets`、`hier`、`selection`、`props`。

它幫忙處理掉 CString OUT-parameter、CPoint 解碼、兩種不同的 iterator 終止條件、每個 iterator
專屬的 typed destructor、`sReleaseAllCreatedPtrs` 的先後順序，而且錯誤路徑上也會跑完清理
（Tcl 8.5 沒有 try/finally，用的是 defer/release/unwind 這組堆疊）。

回傳格式：

```
#status <flags>          第 1 行，永遠是。flags 是 ok / truncated / degraded 的逗號串接
#fields <name> <name>…   第 2 行
#notes <n>               第 3 行
<n 行 note>
<一列一筆 record，欄位以 \x1f 分隔>
```

三個 flag 是三個不同的答案，不是一個布林：

* `ok` 加零列是「這個設計裡沒有這種東西」的正面陳述。
* `truncated` 是撞到 budget，資料不完整，數字只是下限。
* `degraded` 是答案回來了但中間掉了東西，note 會指名掉的是什麼。degraded 的表不是完整資料。

驅動 iterator 在還沒有任何列的時候失敗，整個呼叫會 error 並說「我看不了」，不會回一張空表。
每個欄位值在 wire 上都跳脫（`\\`、`\n`、`\r`，以及 `\u` 代表 `\x1f`），讀取端逐位置解析；不合
契約的回覆會變成 `CONTRACT VIOLATION` 錯誤並回顯原始文字，不會被畫成一張看起來成功的表。

迭代上限是所有迴圈共用一份 budget（`max_iter`，預設 5000，上限 50,000），不是每層各一份。
它限制的是 iterator 前進次數而不是時間，而且一旦開始就取消不了，調高它等於同意讓 Capture
凍住那麼久。

⚠ `props` 讀的是 **effective property**（`NewEffectivePropsIter`），不是 user property。
被抹平的是「哪個值是 instance override」，不是繼承值。

### `capture_netparts`

`what=pins` 每個 part 的每個 pin 都吐一列。live 2026-08-03 在一份約百頁、數千個 part instance
的真實設計上量過：那個問題是約二十萬列，會在答案出現之前就撞爆 row cap 與 iteration budget，
而回來的東西看起來像個答案。

`capture_netparts` 在走訪途中就過濾，過濾順序是重點：page，然後 refdes / value / footprint，
最後才是 net（唯一需要開 pin iterator 的條件）。給任何一個 part 層的條件，走訪就永遠不會對一顆
幾百 pin 的連接器開 pin iterator。計數規則是一顆零件在同一條 net 上只算一次，pin 數另外報。

### `capture_command` 擋掉什麼

它是防呆，不是安全邊界。`capture_eval` 依設計就是不過濾的原始管道，而 9925 是個普通的 TCP
listener，任何本機行程都能繞過整個 MCP 層。這一層買到的是「模型不小心打出來的呼叫不會就這樣
送出去」。

保證只有一句：**送出去的指令字必定是 `api_index.json` 列為 Appendix A user action 的名字。**
它成立的理由是 `eval`、`catch`、`if`、`while`、`uplevel`、`after`、`namespace`、`source`、`exec`
這些會把參數當 script 跑的 Tcl builtin 根本不在允許名單裡，所以不可能當指令字，也就沒有東西可以
夾帶被拒絕的 verb。舊版寫的理由是「分隔字元被禁」，那個理由不成立，`eval exit` 曾經真的終止過
一個 Capture 行程。

執行順序：只送一個命令（`;`、換行、`\r`、`[`、`]` 一律拒絕）→ 指令字必須是裸識別字 →
`Exit` 大小寫不分全擋 → `*WithDialog` 用 pattern 擋 → 34 個 script-evaluating builtin 精確
大小寫拒絕 → allow-list。索引讀不到就 fail closed，不會安靜退化成 deny-list。

2026-08-04 以出貨的 `refuse_command()` 對索引裡 220 個 user action 全掃：**203 個會送出、
17 個被拒絕、0 個誤拒**。被拒的 17 個是 11 個 `*WithDialog`、`Exit`、`ShowDialog`、
`AskUserInput`、`capDisplayMessageBox`、`TclSendKeys`、`capMoveMouseAndClick`。

邊界要一起讀：

1. 它只管 Tcl 的指令字派送，不是「被允許的 user action 就安全」。`Shell(strAppName, strArgument)`
   啟動任意 OS 行程、`TclScript(fileName)` source 任意檔案、`OpenURL` 開任意 URL，三個都是貨真
   價實的 Appendix A user action，三個都不會被拒絕。`capSaveCompleteProject` 也在送得出去的那
   203 個裡面，那是索引裡唯一一個會寫進磁碟的 save 動作。
2. 它只約束這一個 client，對任何直接跟 socket 講話的東西完全無關。
3. `capture_eval` 的 `exit` 掃描是對任意 Tcl 做文字掃描，一次間接就打穿（`set c exit; $c`），
   而且永遠會是這樣：要判斷一段 script 會執行什麼，就得先執行它。
4. allow-list 的品質等於索引的品質，而索引的 `liveVerified` 是 `false`。漏挖的 user action 會被
   拒絕而不是安靜送出，方向是安全的。

---

## `modules/` 是執行期的真實來源

2026-08-03 之後，工具描述、schema 與 cookbook 內容都從 `modules/` 底下的 Markdown 讀取，
不再寫死在 Python 裡。改一個 module 就是改 server 下次啟動的行為。

| 目錄 | 誰在用 | 內容 |
|---|---|---|
| `modules/tools/*.md` | `mcp_server.load_tools()` | 11 個工具。`## Description` 是工具描述，`## Schema` 那塊 JSON 就是執行期的 inputSchema |
| `modules/cookbook/*.md` | `capture_cookbook` | 每個 topic 一個檔，清單見 `modules/index.md`。各有 `## Verified`（出處）、`## Signatures`、`## Code`、`## Gotchas` |
| `modules/views/*.md` | 欄位清單的真實來源 | 13 個 `::ccbx::` view，Tcl 本體在 `capbridge_lib.tcl`，drift test 顧著兩邊一致。含 `netparts`，但 `ports` 還沒有對應的 module |
| `modules/vendor/*.md` | `capture_guide` 之外的參考 | 不隨 repo 提供。由 `modules_build.py` 從你本機的 Cadence 文件轉出（見〈安裝〉第 5 步），本專案未驗證 |

`modules/catalog.tsv` 是機器可讀的目錄，`modules/index.md` 是人看的索引。加或改 module 之後要
重建：

```bash
python modules_build.py --index
```

`capture_cookbook` 的 `basics` topic 仍然寫在 `cookbook.py` 裡，其餘 recipe 從 modules 載入；
載入失敗會 raise，因為「沒有這條 recipe」跟「我讀不到 recipe」是兩個不同的答案。

兩個模組彼此矛盾時的採信順序：`## Verified` 寫 live 加日期的 cookbook 條目 → `capture_api` 對
執行中的 Capture 的探測 → view module 的欄位清單 → vendor 模組。

---

## `::ccbp::caparray`：整頁去耦電容陣列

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

---

## 動手之前要知道的六件事

細節都在 `capture_cookbook`，這裡只列會讓人白白付出代價的部分。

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
  `IDCANCEL (2)`，十五毫秒就救回來；按之前先讀對話框內容、問過使用者，按錯按鈕可能丟掉還沒存的修改。
* **送進去的 Tcl 有不會結束的迴圈。** 這個沒救，事件迴圈本身就是被卡住的東西，`after` 排的 watchdog
  不會觸發，只能結束 process，那個 session 裡還沒存的修改會一起丟掉。

先找有沒有一個可見的、屬於 Capture 行程的 `#32770` 視窗，有就是對話框。沒有的話只能等，過一陣子再用
`capture_status` 複查；腳本慢和迴圈卡死從外面分不出來，要不要結束 process 由使用者決定。

對話框的情況 2026-08-01 那天發生四次，四次都這樣救回來，不用重開也沒掉工作。現在這一整套包在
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
訊息驅動不了。對它 `PostMessage WM_CLOSE` 會讓 Capture 當掉，接著就是上面安全模式對話框那個
第二層陷阱。

**6. double free 會讓 Capture 直接消失，`catch` 擋不住。** 同一個 iterator handle 呼叫兩次
typed destructor、或者手動 `sDeleteCPoint` 過的東西又被 `sReleaseAllCreatedPtrs` 掃一次，
兩種都是 process 沒了而不是卡住（live 2026-08-03，各實測一次）。兩種釋放方式只能選一種。

---

## 信任邊界：port 9925 沒有任何認證

這是已知並且刻意接受的風險，寫在這裡是因為接受一個風險的前提是知道它存在。

* 任何能連上 `127.0.0.1:<port>` 的東西，都能在 Capture 裡執行任意 Tcl，而且是在使用者的設計
  開著的狀態下。
* v2 的四條 frame 規則是框架衛生，不是授權。它們擋掉的是本來就不該是 request 的位元組流
  （瀏覽器 POST、port scanner、pipeline 進來的第二個命令），擋不掉任何刻意做成 request 形狀的
  東西。一個帶著 `exit 0` percent-encoding 的 frame 格式完全正確、完全被授權，它會關掉
  `Capture.exe`，連同裡面沒存檔的東西。
* 真正限制暴露面的只有 `::ccb::start` 裡的 `-myaddr 127.0.0.1`。這個埠從網路上打不到，但同一台
  電腦上的每一個行程都打得到，不分 Windows 帳號：其他登入的使用者、以服務身分跑的程式都算，送進來的
  Tcl 一律用開 Capture 的那個人的身分執行。
* `mcp_server.py` 的那些拒絕只約束那一個 client 決定送什麼，對直接跟 socket 講話的東西完全無關。

沒有 shared secret 是決定不是疏漏：以你的身分執行的行程，讀得到 secret 必須存放的任何檔案，secret 擋
不住它，卻會在導入的那一刻弄壞所有現有 client。代價是同一台電腦上的其他帳號也沒有東西擋著。

實際該做的：多人共用的電腦上不要開 bridge，也不要裝 autoload；bridge 在聽的時候不要跑你不願意用
自己身分跑的程式；用完 `::ccb::stop`；手動 `source` 而不裝 autoload，就是把暴露的時間縮到你真的在用
的那個 session。這一節是文字不是機制，它讓風險找得到，不會讓風險變小。

---

## Cadence 內容與設計資料

### 本機產生的檔案

〈安裝〉第 5 步產生或放置的檔案含有 Cadence 的內容，不在本專案的 Apache-2.0 授權範圍內，不要提交，也
不要散布：

* `docs/`：Cadence 的應用說明。
* `modules/vendor/`：Cadence 安裝裡的 HTML 文件轉成的 Markdown，內容是 Cadence 的原文。
* `api_index.json`，以及用 `--out` 寫到別的檔名的索引：從 Cadence 執行檔與應用說明取出的名稱和簽名，
  另外還有安裝目錄與 app note 在你電腦上的完整路徑。

`.gitignore` 已經排除上面這些。索引換檔名時，要以 `_index.json` 結尾，或是放在 repo 根目錄、檔名裡有
`index` 而且副檔名是 `.json`，才會被排除。

有 `modules/vendor/` 的時候不要重建目錄再提交：`modules_build.py` 不管帶不帶 `--index`，都會把 vendor
模組寫進有版本控制的 `modules/catalog.tsv` 與 `modules/index.md`，別人的 clone 裡就會多出打不開的連結。

`indexer.py` 會讀 Cadence 的執行檔，`modules_build.py` 會讀 Cadence 的文件，只對你自己合法取得的安裝
執行。授權條款允不允許這樣使用，請自行確認。

另外，`skills/orcad-schematic-gen/` 範例裡四個 footprint 的尺寸取自零件廠商的 datasheet，出處寫在範例的
`footprints.py`；datasheet 本身沒有附在 repo 裡。

### 會送進模型的內容

工具的回覆會進到你使用的模型。設計或手冊有保密要求時，先確認可以這樣用：

* `capture_doc`、`capture_guide`：手冊的原文段落。
* `capture_inspect`、`capture_netparts`、`capture_eval`：設計的路徑、頁名、零件、net 與屬性。
* `capture_status`、`capture_dialog`：對話框的標題或內文，可能含設計名稱與路徑。`capture_dialog` 在
  Capture 沒有對話框時，會改列桌面上其他程式的對話框。

---

## Wire protocol v2

```
client -> server :  ::ccb::ev <token>\n
server -> client :  <catchCode> <token>\n
```

`<token>` 是 UTF-8 的 percent-encoding，所有非 `[A-Za-z0-9]` 的 byte 都編成 `%XX`，所以換行、
大括號、CJK 都不會破壞 line/list framing。

**四條 frame 規則，違反任一條都關閉連線**：element 0 必須字面上是 `::ccb::ev`；frame 壞掉就
關連線，不是回個錯誤繼續讀下一行；換行後面不准有任何東西；一條連線只能送一個 frame。後三條
合起來是「這條 bridge 不再能從網頁驅動」的原因，v1 會把一條連線逐行讀到某行剛好 parse 成功
為止，於是 `fetch(url, {mode:'no-cors', method:'POST', body:'...'})` 的 body 會被執行。
（協定層兩種送法都測過，但沒有真的開瀏覽器打過。）

**兩處 `read $pSock` 都帶 65536 的位元組數，那個數字是承重的。** 沒有位元組數時，非阻塞
channel 上的 `read` 會一直讀到讀不動為止，一個持續寫入而不送換行的 peer 因此讓事件迴圈整段
凍住，4 MB 上限完全繞過。修正前實測 3 秒推進 199.7 MB、探針延遲 3556 ms；只修第一處仍然推進
197.8 MB，因為抽出 frame 之後那次檢查 eof 的 read 是第二個同樣的洞，用一個完全合法的 frame
就打得到。兩處都改之後是 4.1–7.1 MB 就斷線、26/26 與 27/27 個並行探針全部有回應、最差 25.6 ms
（offline，Cadence tclsh 8.6.0；事件迴圈同時在驅動 Windows UI 時的曲線離線答不出來）。

**並行是拒絕不是排隊**：已經有 request 在執行時，第二個可能回 `capbridge: BUSY`，也可能等不到回覆
（事件迴圈沒有轉動的時候）。收到 `BUSY` 代表一個字都沒有被 evaluate，重送是安全的；等不到回覆則不能這樣
判斷，要照逾時處理。排隊會讓從事件迴圈裡排空的佇列以完全一樣的方式重入，或者去執行一個
client 早就 timeout 並回報失敗的編輯，那是把重入 bug 換成更糟的 double-apply bug。

**取消只涵蓋還沒開始跑的**：抽出完整 frame 之後 server 再做一次非阻塞 read 並檢查 `eof`，peer
已經掛斷就丟棄不執行。已經開始執行的取消不了。client 送完之後不要 `shutdown(SHUT_WR)`，在這一層
半關跟「我放棄了」無法區分。

這只適用 bridge 這一層。MCP client 關掉連線之後，`mcp_server.py` 裡已經排隊的工具呼叫仍會照順序送進
Capture，包括會改設計的，server 最多等約 630 秒才結束。所以關掉 client 不等於取消，要停手就先確認沒有
未完成的呼叫。

其他：所有由 bridge 自己產生的失敗都以 `capbridge: ` 開頭，client 據此丟 `BridgeError` 而不是
`CaptureError`；request frame 要在 15 秒內到齊；frame 上限 4 MB（percent-encoding 約 1.77 倍
膨脹，`capbridge_lib.tcl` 編碼後大約只佔上限的二十分之一，2026-08-04 量；這個檔案會長，要用的時候
重量不要抄）；helper library 一個 Capture session 只推
一次，用 library 文字的 sha256 當守衛，所以改了 `capbridge_lib.tcl` 就算版本字串沒動也會讓快取
失效；埠被佔住時 `source` 不再中斷，會給出 `netstat` / `tasklist` 指令與替代埠寫法。

---

## `api_index.json`

在你的電腦上以 `python indexer.py --stats` 產生（見〈安裝〉第 5 步），三個來源：

裝了不只一套 Cadence 的電腦要多帶一個 `--release`，例如 `python indexer.py --release 17.2
--stats`；不帶就會被擋下來，不會自己挑一個。原因見下面「哪一套 install」。

| 來源 | 內容 | 數量 |
|---|---|---|
| binary | 六個模組裡 NUL 結尾的 C 字串，加上 SWIG 寫在自己 wrapper 錯誤訊息裡的名字 | 43,026 identifiers，7,446 個有 SWIG wrapper 佐證 |
| appnote | Appendix A（user action）+ B（Dbo* class）+ C（CIS class）。唯一有參數名與回傳型別的來源 | 220 user action / 372 class / 8,361 method |
| live | 跑在 Capture 裡的 `info commands` | 從未跑過，`liveVerified: false` |

發佈的 `symbols` 是交叉驗證後的 **7,655** 個，不是 binary 全量：全量 43,026 裡混了 SWIG enum
全域變數和沒被 bind 的 C++ method 名，把那些當成「命令存在」正是這個工具要防的錯。

索引另外帶了 576 個 SWIG enum 全域變數（19 個 scope，它們是 Tcl 變數不是命令，`info commands`
回 NOT FOUND 是正確的）、260/372 個 class 的繼承鏈（`info commands <Class>_*` 不會跟著繼承走，
`capture_api` 會自動走完）、391 組真正不同的 overload、532 筆有手冊證據的 staticness（其餘明確
標成 NOT STATED，沒有「平鋪形式一定要把物件當第一個參數」這種通則）、以及 231 個只有
`orddlinkx64.dll` 提供的 CIS 符號。

`documentedButAbsent` 有 147 筆是手冊記載但 17.2 binary 裡找不到的名字，其中 140 筆是
`TBase*Iter` 這類 SWIG template base。

> 上面每個數字是 2026-08-04 從一份用 17.2 建出的 `api_index.json` 直接讀出來的。你自己建的索引
> 會隨安裝版本與 app note 轉換方式而不同，引用之前讀你自己的那一份，不要抄這一段。

`provenance` 欄寫明索引用了哪些來源：`binary+appnote`；沒有 app note 時是 `binary-only`，存在性只來自
執行檔，沒有跟手冊比對，也沒有簽名；用 `--live` 建的是 `live`；`appnote-only` 見下一節。

### 哪一套 install

binary 那一半讀哪個目錄是**探測**出來的，不是寫死的。裝目錄的名字是安裝時決定的，跟版號不
是同一件事，不一定是 `SPB_17.2` 這種形式。早期版本的 `indexer.py` 寫死一個 install 路徑，
而真實環境常見兩套並存、六個模組兩邊都齊：

```
<Cadence 安裝根>\<17.2 的安裝目錄>\tools\bin
<Cadence 安裝根>\<17.4 的安裝目錄>\tools\bin
```

寫死路徑的後果比當掉還糟。路徑不存在時六個模組全都開不起來，`extract_binary` 每個都記 `idents=-1`，
`symbols` 是空的、`count` 是 0、`documentedButAbsent` 膨脹到 4,458 筆，而 `provenance` 照樣
寫著 `binary+appnote`，行程照樣 exit 0。接著 `capture_api` 就會對著明明裝在電腦上的命令回答
「17.2 的 binary 裡沒有」。整個過程唯一的訊號，是埋在 `sources.binary.modules` 裡的那個 `-1`。

規則有四條：探測目錄不猜名字；指定了版號就是硬性條件，找不到就中止而不是拿隔壁版頂替；升級留下的
`_old` 樹跳過；**找到不只一套而沒人說要哪一套，就拒絕**。
在 17.2 和 17.4 之間挑「比較新的那個」，等於發佈一份標著 17.2、實際是 17.4 binary 建出來的
索引，而下游沒有任何東西看得出來。

Tcl 那邊的 `::ccbp::libDir` / `::ccbp::_pickLib` 與 `capture_host.py` 的 `find_installs()` /
`pick_install()` 是同一個想法，但各有一點不同：

* `capture_host.py` 不會跳過 `_old`。舊的那一套還留著 shim 時，`capture_launch` 與自動啟動可能起的就是
  它，所以不再使用的安裝要把 shim 刪掉。
* `::ccbp::libDir` 讀不到執行中的版本時會挑最新的，不會拒絕，見〈真機驗過的〉`LIBWHY` 那一段。

第二道拒絕在寫檔之前：挑到目錄不等於讀到東西。`--bin-dir` 指到空目錄、或 install 被拆掉了
模組，都會走到「模組沒有全部讀到」，這時 `binaryVerified` 是 `false`、`provenance` 改成
`appnote-only`、`documentedButAbsent` 是空的（無法回答，不是答零），而 `main()` 直接拒絕寫檔 —— 
不讓一次壞的執行蓋掉一份好的索引。真的要一份只有手冊的索引，得自己加 `--allow-no-binary`。

查證順序：`capture_doc`（app note 的函式頁，唯一有參數名與回傳型別）→ `capture_api`（本 build
的索引，存在性以這個為準）→ `capture_cookbook`（非權威，但每條都標了出處等級）。

bridge 活著的時候可以把索引換成執行中 Capture 的命令清單，前提與限制見〈安裝〉第 5 步的 `--live`。這一步
從來沒跑過：

```powershell
<python> <repo>\indexer.py --live --release 17.2 --stats
```

---

## 測試

### 先把 `CAPBRIDGE_PORT` 指到一個死埠

live 2026-08-01 實際踩到：Capture 在跑的時候用預設埠跑 `mock/mcp_test.py`，它把自己的
allow-case（`info commands *exit*`、`set exitCode 1`、`puts "exit"`）真的派送進活的 session，
而且有 5 條斷言失敗，因為它們假設沒人在聽。`mcp_test.py` 現在會替它起的每個 server 另外指定埠，先設好
這個變數是多一層保險：

```powershell
$env:CAPBRIDGE_PORT='19099'
```

那次踩坑帶出一個意外結果：同一次執行把 24 個 fatal / laundering payload 對著活的 Capture 打過
guard，而 `Capture.exe` 活下來了，這是「拒絕真的成立」的第一份真機證據。

### 核心 suite

```powershell
$env:CAPBRIDGE_PORT='19099'
$tclsh = 'C:\Cadence\SPB_17.2\tools\bin\tclsh.exe'   # 換成你的 Cadence 安裝裡的 tclsh.exe

# wire protocol（真 socket、真 capbridge.tcl、真 capCommServer 套件）
& $tclsh <repo>\mock\protocol_test.tcl

# helper library（stub Dbo* API）
& $tclsh <repo>\mock\lib_test.tcl

# caparray 在 stub Capture 上端對端跑（可注入失敗）
& $tclsh <repo>\mock\caparray_full_test.tcl

# tools/page_filter.tcl 在 stub Capture 上端對端跑：走訪結束的判別、刪頁前的檢查、刪後核對
& $tclsh <repo>\mock\page_filter_test.tcl

# 其餘都是 Python，純離線
<python> <repo>\mock\mcp_test.py            # MCP server（真 stdio JSON-RPC 子行程）
<python> <repo>\mock\modules_test.py        # modules 樹：每個模組都能解析、格式不能說謊、view 欄位不能漂移、目錄列數要等於模組數
<python> <repo>\mock\caparray_math_test.py  # SUMMARY 總容值的 _parseFarads / _fmtFarads
<python> <repo>\mock\caparray_type_test.py  # 第 6 欄 type（CAP / TRI / RES）幾何
<python> <repo>\mock\host_test.py           # capture_host 的純決策：起哪個 install、對話框怎麼讀；capwatch.ps1 用假視窗跑
<python> <repo>\mock\libdir_test.py         # ::ccbp::libDir 挑到哪一個 release 的 Discrete.olb
<python> <repo>\mock\tricap_test.py         # capbridge_tricap.tcl 的驗證區塊
<python> <repo>\mock\indexer_test.py        # indexer.py：app note 解析、換行宣告、挑 install、寫入守衛
<python> <repo>\mock\caparray_refdes_test.py # refdes 文法：帶底線前綴的 refdes（例如 A_C56）怎麼拆
```

預期結果：每一支都是 FAIL=0、exit 0。有幾支印 `PASS=n FAIL=m` 總計行，有幾支印的是
`all offline checks passed`。需要本機 Cadence 材料（第 5 步的 app note，或 Cadence 安裝裡的
tclsh、`capCommServer` 套件）的檢查，材料不在時會印出原因並略過，略過不算通過。

⚠ `protocol_test.tcl` 執行期間會在 `127.0.0.1:19925` 開真的 bridge，沒有認證，這台電腦上任何帳號的行程
都能在那個 tclsh 裡執行 Tcl。它也會起背景 tclsh、在 `%TEMP%` 寫檔，並灌幾秒大量的 loopback 流量。它不
檢查自己有沒有監聽成功，19925 已經被別的程式佔用時（例如某個 Capture 的 bridge 用了這個埠），測試請求會
送給那個程式執行。跑之前先用 `netstat -ano | findstr :19925` 確認沒有人佔用。

`lib_test.tcl`、`caparray_full_test.tcl` 與 `page_filter_test.tcl` 一個 socket 都不開。

`indexer_test.py` 是唯一碰 `indexer.py` 的 suite，而整個 `capture_api` / `capture_doc` /
`capture_command` 的答案都是從那份索引撈出來的。

規矩只有一條：要嘛自己跑完再寫、並且說是自己跑的，要嘛就寫「未經查證」。

### 刪頁工具的 suite

`standalone/` 底下的刪頁工具（Python 版與 VB.NET 版）另有一組測試：

```powershell
<python> <repo>\mock\page_tool_root_test.py      # prune --root 與 --ephemeral 的驗收情境
<python> <repo>\mock\page_tool_security_test.py  # 路徑與外部指令的防護
<python> <repo>\mock\page_tool_once_tcl_test.py  # 一次性 autoload 檔的 Tcl 行為（PAGE_TOOL_TCLSH 指定 tclsh.exe）
<python> <repo>\mock\page_tool_netlist_test.py   # --netlist：用 mock\fake_pstswp.py 代替真的 pstswp
<python> <repo>\mock\page_tool_parity_test.py    # Python 版與 VB.NET 版逐位元組比對
```

VB.NET 版還有自己的測試執行檔 `OrcadPageTool.Tests.exe`，建置方式見
`standalone/page-tool-vbnet/README.md`；`page_tool_parity_test.py` 也需要先建好的 Release 執行檔。

⚠ 下面三支只在沒有 Capture 在用、也不介意桌面被打斷的時候跑：

* `page_tool_netlist_test.py` 與 `OrcadPageTool.Tests.exe` 會在桌面跳出對話框、搶走焦點。
* `page_tool_parity_test.py` 會連 `127.0.0.1:9925`，也會執行兩版真正的命令列程式，其中第 4、5、10 部分
  看得到真實的 Cadence 安裝。參數檢查正常時，這些呼叫在安裝或啟動之前就結束；檢查被改壞時，可能對
  `C:\Cadence` 的安裝寫入 shim 並啟動 Capture。

測試輸出（核心 suite 也一樣）含有本機路徑與帳號名稱，貼到公開的地方之前先遮掉。

### 拿舊檔當「修正前」基準

幾支 suite 支援環境變數覆寫，可以拿現在的測試去打舊的檔案，用來證明新測試真的有鑑別力：
`CAPBRIDGE_LIB`、`CAPBRIDGE_MCP_SERVER`、`CAPBRIDGE_MODULES`、`CAPBRIDGE_INDEXER`、
`CAPBRIDGE_BRIDGE`、`CAPBRIDGE_CAPARRAY`、`CAPBRIDGE_TRICAP`、`CAPBRIDGE_PAGE_FILTER`、
`CAPBRIDGE_CAPWATCH`。舊版用 `git show <rev>:<path>` 取出到暫存資料夾：

```powershell
cmd /c 'git show <rev>:indexer.py > "%TEMP%\old_indexer.py"'
$env:CAPBRIDGE_INDEXER = "$env:TEMP\old_indexer.py"
<python> <repo>\mock\indexer_test.py
```

取檔那一行要交給 `cmd` 做：Windows PowerShell 5.1 自己的 `>` 會把輸出存成 UTF-16，Python 讀不了。

指向舊檔時 `APPNOTE` 會被重新指回本 repo 的 app note，否則兩邊讀的是不同文件，比出來的差異
沒有意義。舊 indexer 少掉的函式不會讓 suite 中止：它們走 `call()`，缺的算 FAIL 不算 traceback。

`protocol_test.tcl` 用 `CAPBRIDGE_BRIDGE` 指向舊版 `capbridge.tcl`。對修正前的 bridge，最有份量的
紅燈是 TEST 28 的「...it was NOT evaluated」——舊 bridge 真的把超出 `mMaxFrame` 的 frame 執行掉了，
只要那個 frame 的換行跟本體落在同一個 64 KB chunk 裡。TEST 29 在缺 `mConnCount` 的舊版走
`ccbvar` 回報 `<absent>` 而不是中止，所以總計行仍然產得出來。

`caparray_refdes_test.py` 證得了什麼要說清楚：它從已載入的 proc body 用 `info body` 取出
**真正在跑的** pattern 來驅動，不是把 pattern 抄一份進測試；但 `::ccbp::caparray` 是先
`_checkDesign` 再查 design 才輪到解析 spec，所以那條路沒有替身時到不了，這支不驅動 `caparray` 本身。

用完記得把環境變數清掉。

⚠ 離線 suite 全綠不是可以載入的證據。曾經有一次離線 suite 全部通過，bridge 裡卻有兩個 load-blocking
缺陷；`GetActiveDesign` 那個缺陷讓每一個 view 都回「成功、零列」，而當時全綠的 lib suite 不只
沒抓到，它的 TEST 14 還把錯的合約寫成了斷言，等於在保護那個 bug。

---

## 檔案

| 檔案 | 說明 |
|---|---|
| `LICENSE` | Apache License 2.0 全文 |
| `NOTICE` | 著作權聲明、與 Cadence 無關的聲明、授權不涵蓋的本機檔案、商標 |
| `mcp_server.py` | MCP server，stdio JSON-RPC，純標準庫。工具清單從 `modules/tools/*.md` 建 |
| `capbridge.py` | client 與 transport，也是獨立 CLI（`--ping`、`--port`） |
| `capture_host.py` | bridge 的 Windows 主機側，回答同一個根問題的三件事：有哪些 install、哪一個起得動 bridge、它不回話時對話框到底寫了什麼。`capture_launch` 與 `capture_dialog` 的實作在這裡（⚠ 這兩個會啟動真的 Capture、按真的對話框） |
| `capbridge.tcl` | Capture 端，在 Capture 裡 source |
| `capbridge_lib.tcl` | 唯讀查詢 helper，49 個 `::ccbx::` proc，`::ccbx::version` 回 `capbridge_lib/4`。每個 session 推一次 |
| `capbridge_caparray.tcl` | `::ccbp::caparray`，電容陣列產生器。不經 MCP 註冊，用 `capture_eval` 手動 source |
| `capbridge_tricap.tcl` | `::ccbt::mixarray`，把 2 pin 電容與 4 pad 饋通電容排在同一條電源網上。兩者的 rail 間距不同（30 對 100），不能共用欄位幾何，所以每筆 spec 各佔自己的欄。要先 source `capbridge_caparray.tcl`，不然一律 `ABORT`；零件庫、package 或符號缺任何一項，也會在建立頁面之前 `ABORT`。饋通電容的符號庫 `TRI_CAP.OLB` 不隨 repo 提供，要用 `TRI` 型別得自己建一個放在這個檔旁邊，建法見 `capture_cookbook(topic="libpart")` |
| `capbridgeInit.tcl` | autoload 掛勾。安裝樹裡放的是指向它的 shim |
| `indexer.py` | 在本機產生 `api_index.json`（見〈安裝〉第 5 步） |
| `cookbook.py` | `capture_cookbook` 的進入點：`basics` topic 寫在裡面，其餘 recipe 從 `modules/cookbook/` 載入 |
| `modules_io.py` | module 檔案格式的讀與寫，兩個方向放在同一個檔，讓來回轉換測試有意義 |
| `modules_build.py` | 重建 `catalog.tsv` 與 `index.md`，並在本機轉出 `modules/vendor/`。也能重寫 `modules/` 現有的模組，但遺失的 tools 與 cookbook 建不回來（見〈安裝〉第 5 步） |
| `modules/` | 執行期真實來源，見上面那一節 |
| `mock/` | 離線 suite，見〈測試〉 |
| `tools/*.ps1` | 幾類，不要混著讀。⚠ 對象都是執行中的 Capture 視窗，每一支會動到什麼、有哪些限制，寫在各自的檔頭，用之前先讀。`capdlg.ps1` / `capmdi.ps1` / `capmenu.ps1` / `captree.ps1` 是能用的行程外 Win32 工具，分別讀寫對話框、MDI 子視窗、選單 id 與 Project Manager 樹；`capclosepages.ps1` 關掉開著的頁面視窗並等它們真的關掉，同時開著兩個以上的 Capture 時會說明原因並以 exit 3 結束，不動任何視窗；`capwatch.ps1` 輪詢 Capture 的 modal dialog，預設只記錄，加 `-Mode auto` 才會把對話框拉到前景、替你按下允許清單上的按鈕，存檔問句與當機復原（`ORCAP-1680`）一律留給你回答；`cap_cmdwin.ps1` / `cap_type.ps1` 是驅動 Command Window 的失敗紀錄，保留當反面教材，但執行起來一樣會搶前景、清掉輸入列原有的內容、送按鍵並執行 Tcl，中途切換視窗的話按鍵與 Enter 會落到別的程式 |
| `tools/page_filter.tcl` | 依 regex 篩選 schematic page 名稱。掃描與報表不改設計，`::pgf::csv` 會直接覆寫指定的檔。⚠ `::pgf::prune -commit 1` 會刪掉不符合 pattern 的頁（不存檔），必須帶 `-design <設計的完整路徑>`，和作用中的設計不同就拒絕。參數不成對、`-commit`／`-mark` 不是 0 或 1、`-limit`／`-guard` 不是正整數，都會在讀設計之前報錯；不給 `-limit` 就沒有上限，所以先不帶 `-commit` 看過清單再刪。刪頁結果不明時會停止刪後面的頁、列出該頁已消失或仍在，並以錯誤結束 |
| `standalone/page-tool/` | 批次刪頁工具（Python 版）。⚠ `install` 會把 shim 寫進 Cadence 安裝樹，`prune` 會刪真實設計裡的頁，機器上沒有 shim 時連 dry run 都會先自動安裝。刪頁前有資料讀不到就中止，一頁都不刪。接上你原本開著的 Capture 時，只會溫和關閉它；沒關掉就不重開驗收，回報「已存檔，尚未從磁碟驗收」。`install` 的驗證不會關掉別套 Capture。完整規則見該資料夾的 README |
| `standalone/page-tool-vbnet/` | 同一個刪頁工具的 VB.NET 版，行為與 Python 版一致。⚠ 同上 |
| `skills/orcad-schematic-gen/` | Claude Code skill，見開頭。⚠ `scripts/restart_capture.py` 會強制結束 17.2 安裝目錄底下的每一個 Capture，不詢問也不存檔；它不確認舊行程是否真的結束，就刪掉指定資料夾裡所有的 `*lck`，再啟動新的 Capture |

---

## 已知限制

排在前面的是會讓人做出錯誤決定的。

* **port 9925 沒有任何認證。** 見〈信任邊界〉。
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
  dry run 都一樣。不呼叫就每次都洩漏。單一序列化請求下這是兩害相權，不是「安全」。
* **走訪結束的代碼只在 Capture 17.2 量過。** `::ccbp::clearpages`、`tools/page_filter.tcl` 與
  `standalone/` 的刪頁工具，靠 DboState 的代碼 1022 分辨「走完了」和「中途失敗」。別的版本若用別的
  代碼，它們會在刪頁之前中止，不會誤刪。2026-12-23 這三者在 17.2 的測試設計上都
  走完並照常刪頁，沒有把走完誤判成失敗。
* **索引的解析有已知的缺口，而離線測試照現況通過。** 寫在同一行的簽名不驗參數，預設值裡有逗號就會切錯；
  少數簽名會漏掉，例如 `CapCustomDRCElectricalAddItem`；找不到附錄標題時會改用寫死的行號（見〈安裝〉
  第 5 步）。`mock/indexer_test.py` 把這些行為寫成斷言，全綠不代表沒有這些缺口。
* **`capture_status` 在最需要它的時候叫不出來。** 工具呼叫由單一 worker 序列化，一個用預設 60 秒的
  `capture_inspect` 會把 status 擋 60 秒，而文件寫的分診流程正好要在那個時候叫它。
* **沒有 namespace 隔離。** `uplevel #0` 表示所有呼叫者共用 global namespace。並行 request 會被
  拒絕，但依序的呼叫之間共用 global 變數仍然會互相覆蓋，用穩定的前綴。
* **non-BMP 字元會壞**（emoji、CJK ext-B），雙向都是。這是 Capture 自己的 Tcl 8.6 build 的限制。
  BMP 繁體中文正常。
* **`capbridge.tcl` 與 `capbridge_lib.tcl` 裡刻意沒有任何中文字。** Capture 用系統編碼
  （例如繁體中文 Windows 的 cp950）source 它們，而檔案存的是 UTF-8。中文散文放在 `cookbook.py`、`modules/` 與
  這份 README，那些由 Python 以 UTF-8 讀。
* **Session Log 每筆 request 一行**，整包帶著 percent-encoded 的 frame，由 stock 的
  `::capCommServer::ClientRequestHandler` 寫出。順帶確認了出貨走的是 stock dispatch 路徑，
  不是 `::ccb::handleReq`（live 2026-08-01）。
* **Command Window 沒辦法從外部程式化驅動**（`tools/cap_cmdwin.ps1` 與 `tools/cap_type.ps1` 是
  失敗紀錄）：`WM_SETTEXT` 被 subclass 吃掉，`EM_REPLACESEL` 只改顯示的字，真實按鍵被繁中輸入法
  攔截。正解是 socket 加 autoload。

---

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
見〈沒有真機驗過的〉。

---

## 授權

以 Apache License 2.0 釋出，全文見 [LICENSE](LICENSE)，另見 [NOTICE](NOTICE)。單獨把 `standalone/` 或
`skills/` 裡的資料夾交給別人時，請一併附上這兩個檔，這是符合授權條款最簡單的做法。你在本機產生的 Cadence 衍生檔案不在授權範圍內，見
〈Cadence 內容與設計資料〉。

本專案與 Cadence Design Systems, Inc. 沒有任何關係，也沒有經過它的贊助或背書。repo 不含 Cadence
的文件；需要的部分請依〈安裝〉第 5 步，從你自己的 Cadence 安裝在本機產生。
