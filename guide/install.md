# 安裝

[← 回首頁](../README.md)

證據標記（例如 `live`）的意思見[驗證狀態](verification.md#證據等級)；app note 指 Cadence 的 Capture Tcl 應用說明。

`<repo>` 都換成你自己的 clone 位置，工具訊息裡的路徑也一樣。`<Cadence 安裝>` 指你的 Cadence SPB 安裝目錄，例如 `C:\Cadence\SPB_17.2`。

## 1. 取得 repo

```bash
git clone https://github.com/markgoob/orcad-ccbridge.git
```

程式碼本身不需要你告訴它裝在哪。`capbridge.py`、`capbridgeInit.tcl` 與
`mock/caparray_math_test.py` 都從自己的檔案位置推導（Python 用 `__file__`，Tcl 用
`[info script]`），所以 clone 放哪裡都能跑。

請把它放在你自己的使用者資料夾底下：別的帳號改得了裡面的檔，就能用你的身分執行程式碼；磁碟根目錄
底下新建的資料夾，預設同一台電腦的其他帳號也能修改。

要寫實際路徑的只有三個進入點：`.mcp.json` 的 `args`、在 Command Window 手動 `source` 的那一行，
以及安裝樹裡的 shim。

## 2. 註冊 MCP server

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
<repo>\mcp_server.py`。要重開 Claude Code 才生效。只用標準函式庫，沒有 venv、沒有 pip 步驟。

JSON 裡的反斜線要寫成兩個；嫌麻煩就一律用斜線，例如 `<你的使用者資料夾>/mcp/orcad-ccbridge/mcp_server.py`。

`CAPBRIDGE_PORT` 覆蓋預設的 9925，只讀環境變數、不接受 per-call 參數，免得一個壞參數把 bridge
指到別的本機服務。9925 被沒退乾淨的 Capture 佔住時，在 Capture 裡 `::ccb::start 9926`，然後在
`.mcp.json` 的 `capture` 條目加 `"env": {"CAPBRIDGE_PORT": "9926"}`。

值不是 1 到 65535 的數字時會被忽略，而且沒有任何訊息：server 照樣連 9925；沒有設
`CAPBRIDGE_NO_LAUNCH` 時，也照樣會自動啟動 Capture。設好之後用 `capture_status` 確認，它只在用的不是預設埠時印出 `using port` 那一行，沒看到
就表示實際用的是 9925。

## 3. 讓 Capture 端載入 bridge

**手動載入**，當下的 session 立即可用。在 Capture 的 Command Window 貼一行：

```tcl
source {<repo>/capbridge.tcl}
```

**自動載入**（live 端對端驗過），唯一有效的位置是安裝樹（使用者自有目錄與幾種 `CDS_SITE`
佈局都實測過，Capture 不會從那裡 autoload）：

```
<Cadence 安裝>\tools\capture\tclscripts\capAutoLoad\capbridgeInit.tcl
```

⚠ 這一步會寫進 Cadence 的安裝樹。通常需要系統管理員權限，而且那個資料夾對這台電腦上每一個使用者
啟動的 Capture 都生效；多人共用的電腦上不要裝，也不要手動開 bridge，原因見[信任邊界](security.md#信任邊界port-9925-沒有任何認證)。寫入前先確認同名檔不存在、必要時先備份那個資料夾；
移除時只刪 `capbridgeInit.tcl` 這一個檔。

每次啟動 Capture 都會執行 clone 裡當下的內容，不管是哪個帳號啟動的。所以 clone 要放在只有你自己能
寫入的資料夾：別人改得了那裡的檔，就能讓每個用這套 Capture 的人執行他寫的 Tcl。

在那個位置新增一個 `capbridgeInit.tcl`，內容只有這一行。這種只負責轉接的小檔，下文叫 shim。不要直接複製 repo 裡的
同名檔：它要靠自己的位置找到旁邊的 `capbridge.tcl`，搬走就找不到。

```tcl
catch { source {<repo>/capbridgeInit.tcl} }
```

這樣改邏輯永遠不用動 Cadence 安裝樹裡的東西，移除整合只要刪那一個檔。`<repo>` 裡的 `autoload.log` 出現 `loaded from:` 只代表 shim 跑到了；重開 Capture 之後，`capture_status` 顯示 bridge
有回應，而且聽 127.0.0.1:9925 的是剛開的那個 Capture（`netstat -ano | findstr :9925` 的 PID 和它相同），才算成功。
shim 用絕對路徑 source，`capbridgeInit.tcl` 再由 `[info script]` 認出自己在哪，clone 因此可以
放在任何地方。

兩個容易卡住的地方：

* **shim 只裝在其中一個 install，起錯的那個看起來完全正常。** 同一台電腦裝了兩套 Capture（例如
  17.2 與 17.4）而 shim 只在其中一套時，起另一套會得到一個開得起來、畫面正常、但永遠不回應
  bridge 的 Capture，症狀讀起來像「bridge 壞了」，其實是「起錯 Capture」。`capture_launch` 只把
  帶 shim 的 install 當候選，就是為了這件事。
* **Capture 當掉之後，autoload 會被安靜關掉。** 下一次啟動會跳「Capture Custom Launch」安全
  模式對話框，裡面的 `Skip Custom TCL scripts` 答 YES 就沒有 autoload 了，而且哪裡都不會報錯，
  症狀只是 bridge 沒在聽。答 NO（button id 2）。

⚠ 裝了 autoload 就是每次開 Capture 都自動開 9925，而那個埠沒有任何認證（見[信任邊界](security.md#信任邊界port-9925-沒有任何認證)）。
保守的做法是手動 `source`，用完執行 `::ccb::stop`。

`::ccb::stop` 會關掉埠與連線，但不會還原全域的 `::bgerror`。session 裡原本沒有這個 proc 時，載入
bridge 會裝一個只寫 Session Log 的版本，其他 Tcl 的背景錯誤之後也只會出現在那裡，重開 Capture 才會
還原。

## 4. 確認它真的活著

```
capture_status
capture_inspect(what="summary")
```

看 `summary` 的兩列：`lib_version` 要是 **`capbridge_lib/4`**，`cleanup_commands_missing`
要是 `none`（18 個 cleanup 指令在這個 build 裡一個都不缺）。版本對不上，代表 helper library 沒有送進 Capture，
或 MCP server 和 library 的版本不同，先不要往下做。

連不上，或一直等不到回覆，先看[bridge 不回話的三種原因](gotchas.md#動手之前要知道的六件事)。

## 5. 本機的 Cadence 材料

bridge 本身、`capture_status`、`capture_inspect`、`capture_netparts`、`capture_eval` 與
`capture_cookbook` 不需要這一步。只想知道某個指令怎麼用，可以先看
[指令參考](commands/README.md)，也不需要這一步。下面三樣由你在本機從自己的 Cadence 安裝產生，`.gitignore`
已經把它們排除在版本控制之外。這些檔案含有 Cadence 的內容，處理方式見[Cadence 內容與設計資料](security.md#cadence-內容與設計資料)。

索引與 app note 只在 server 第一次用到時讀一次，連讀取失敗也會記住。所以建好或更新之後，都要重新
啟動 MCP server。

| 路徑 | 怎麼來 | 缺少時 |
|---|---|---|
| `docs/OrCAD_Capture_TclTk_Script.md` | 在 repo 根目錄執行 `python appnote_convert.py`，把 Capture 安裝裡的 Tcl 應用說明 PDF 轉成 Markdown | `capture_doc`、`capture_guide` 無法使用；建出來的索引沒有參數名與回傳型別，也沒有 user action 名單，所以 `capture_command` 一律拒絕 |
| `api_index.json` | 轉好上面那份之後，在 repo 根目錄執行 `python indexer.py --stats`，讀 Capture 安裝裡的模組與那份 Markdown | `capture_api` 無法回答；`capture_command` 一律拒絕（fail closed，不會退化成 deny-list）；`capture_doc` 靠它找條目，手冊裡有的條目也會回報找不到 |
| `modules/vendor/*.md` | 執行 `python modules_build.py`（不帶 `--index`），把 `modules_build.py` 裡 `VENDOR` 表列出的資料夾轉成模組，這些資料夾在 Cadence 安裝目錄的 `doc` 底下。資料夾不存在就印 `SKIP` 跳過，路徑跟你的安裝不同時改那張表 | 少一層參考資料，其他工具照常運作 |

`appnote_convert.py` 讀的是 `<Cadence 安裝>\tools\capture\tclscripts\OrCAD_Capture_TclTk_Extensions.pdf`，
用 `pdftotext` 取出文字。Git for Windows 附有這個程式，不必另外裝。17.2、17.4 與 25.1 附的是同一份
PDF。寫檔之前會先檢查頁碼有沒有缺漏、三個附錄的標題是否各出現一次、順序對不對，以及每個附錄讀不讀得到內容，
有一項不符就什麼都不寫。

* `--release <版號>`：裝了不只一套、附的 PDF 又不相同時，指定要哪一套。
* `--pdf <檔案>`：直接指定 PDF，不能和 `--release` 一起用。
* `--pdftotext <程式>`：找不到 `pdftotext` 時指定它的位置。
* `--force`：蓋掉已經存在的 Markdown；不加就不會蓋。

自己用別的方式轉檔時，注意 `indexer.py` 靠標題列找出三個附錄的範圍，行首要正好是 `## 18 Appendix A`、
`## 19 Appendix B`、`## 20 Appendix C`，前面不能有空白。找不到時它會改用寫死的行號，而且不會警告，所以可能
解析到錯的段落，文件比較短時還會直接以 `IndexError` 結束。建完重新啟動 MCP server，再用 `capture_doc` 抽查幾個
指令，確認內容對得上。

`indexer.py` 的選項：

* `--stats`：寫完印出摘要。
* `--release <版號>`：裝了不只一套時指定要哪一套（例如 `17.2`）；不指定會被擋下來。
* `--bin-dir <tools\bin>`：跳過探測，照給的目錄讀。
* `--live`：用執行中 Capture 的指令清單，取代從執行檔讀到的那一份，兩份不會合併。所以列舉常數，以及
  當時還沒載入的指令，之後都無法從索引查到。bridge 要先在執行，`indexer.py` 固定連 9925 埠，不讀 `CAPBRIDGE_PORT`。
  執行中的 Capture 必須和 `--release` 是同一版；程式不檢查這一點，不同版就會得到標錯版本的索引。
* `--allow-no-binary`：模組沒有全部讀到時，仍然寫出只有 app note 的索引。不能用這種索引判斷某個指令在你那一版存不存在。
* `--out <檔名>`：寫到別的檔名，預設是 repo 根目錄的 `api_index.json`，MCP server 也只讀這個檔。
  `indexer.py` 只拒絕寫進正在讀的 `tools\bin` 與 `C:\Cadence` 底下，不解析 junction 或符號連結；Cadence 裝在別處
  時，`tools\bin` 以外的安裝目錄都不擋。

`python modules_build.py` 不帶 `--index` 時，除了轉出 vendor，也會重新產生 `modules/` 底下的 tools、
cookbook 與 views；已經存在而內容不同的檔一律略過（印 `SKIP`），除非加 `--force`。改過 module 之後不需要
這樣跑，執行 `python modules_build.py --index` 就好。不帶 `--index` 時要注意：

* tools 與 cookbook 的內容就是從 `modules/` 現有的檔讀來的。資料夾遺失時 `modules_build.py` 建不回來，要用 git 還原。
* tools 與 cookbook 的檔都有手寫的 `order`，重新產生的沒有，所以不加 `--force` 時全部略過，內容不變。
* `--force` 會丟掉手寫的 `order`、`tags` 與摘要，工具與 topic 的順序也會跟著變；tools 與 cookbook 的
  內文保留，views 手改過的文字會被蓋掉。
* 要重新轉一份 vendor 文件，刪掉 `modules/vendor/` 裡那個檔再跑，不要用 `--force`。
