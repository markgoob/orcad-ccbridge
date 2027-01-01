# 安全與資料

[← 回首頁](../README.md)

![哪些程式連得到 port 9925](images/trust.svg)

## 信任邊界：port 9925 沒有任何認證

這是已知並且刻意接受的風險。用之前請先看完這一節。

* 任何能連上 `127.0.0.1:<port>` 的東西，都能在 Capture 裡執行任意 Tcl，而且是在使用者的設計
  開著的狀態下。
* [wire protocol 的四條 frame 規則](internals.md#wire-protocol-v2)不是授權機制。它們擋掉的是本來就不該是 request 的位元組流
  （瀏覽器 POST、port scanner、pipeline 進來的第二個命令），擋不掉任何刻意做成 request 形狀的
  東西。一個帶著 `exit 0` percent-encoding 的 frame 格式完全正確、完全被授權，它會關掉
  `Capture.exe`，連同裡面沒存檔的東西。
* 真正限制暴露面的只有 `::ccb::start` 裡的 `-myaddr 127.0.0.1`。這個埠從網路上打不到，但同一台
  電腦上的每一個行程都打得到，不分 Windows 帳號：其他登入的使用者、以服務身分跑的程式都算，送進來的
  Tcl 一律用開 Capture 的那個人的身分執行。
* `mcp_server.py` 的那些拒絕只約束那一個 client 決定送什麼，對直接跟 socket 講話的東西完全無關。

沒有 shared secret 是刻意的：以你的身分執行的行程，讀得到存放 secret 的任何檔案，secret 擋不住它，
導入時卻會弄壞所有現有的 client。代價是同一台電腦上的其他帳號也沒有東西擋著。

實際該做的：多人共用的電腦上不要開 bridge，也不要裝 autoload；bridge 在聽的時候不要跑你不願意用
自己身分跑的程式；用完 `::ccb::stop`；手動 `source` 而不裝 autoload，就是把暴露的時間縮到你真的在用
的那個 session。這些都要靠你自己做，程式不會替你擋。

---

## Cadence 內容與設計資料

### 本機產生的檔案

[安裝第 5 步](install.md#5-本機的-cadence-材料)產生或放置的檔案含有 Cadence 的內容，不在本專案的 Apache-2.0 授權範圍內，不要提交，也
不要散布：

* `docs/`：Cadence 的應用說明。
* `modules/vendor/`：Cadence 安裝裡的 HTML 文件轉成的 Markdown，內容是 Cadence 的原文。
* `api_index.json`，以及用 `--out` 寫到別的檔名的索引：從 Cadence 執行檔與應用說明取出的名稱和簽名，
  另外還有安裝目錄與 app note 在你電腦上的完整路徑。

`.gitignore` 已經排除上面這些。索引換檔名時，要以 `_index.json` 結尾，或是放在 repo 根目錄、檔名裡有
`index` 而且副檔名是 `.json`，才會被排除。

`guide/commands/` 的[指令參考](commands/README.md)不在上面那份清單裡。指令名稱屬於 Cadence 的介面，說明與範例是本專案自己寫的，沒有
收錄 Cadence 的原文。

有 `modules/vendor/` 的時候不要重建目錄再提交：`modules_build.py` 不管帶不帶 `--index`，都會把 vendor
模組寫進有版本控制的 `modules/catalog.tsv` 與 `modules/index.md`，別人的 clone 裡就會多出打不開的連結。

`indexer.py` 會讀 Cadence 的執行檔，`appnote_convert.py` 與 `modules_build.py` 會讀 Cadence 的文件，只對你自己合法取得的安裝
執行。授權條款允不允許這樣使用，請自行確認。

另外，`skills/orcad-schematic-gen/` 範例裡四個 footprint 的尺寸取自零件廠商的 datasheet，出處寫在範例的
`footprints.py`；datasheet 本身沒有附在 repo 裡。

### 會送進模型的內容

工具的回覆會進到你使用的模型。設計或手冊有保密要求時，先確認可以這樣用：

* `capture_doc`、`capture_guide`：手冊的原文段落。
* `capture_inspect`、`capture_netparts`、`capture_eval`：設計的路徑、頁名、零件、net 與屬性。
* `capture_status`、`capture_dialog`：對話框的標題或內文，可能含設計名稱與路徑。`capture_dialog` 在
  Capture 沒有對話框時，會改列桌面上其他程式的對話框。
