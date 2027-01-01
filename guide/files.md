# 檔案

[← 回首頁](../README.md)

| 檔案 | 說明 |
|---|---|
| `LICENSE` | Apache License 2.0 全文 |
| `NOTICE` | 著作權聲明、與 Cadence 無關的聲明、授權不涵蓋的本機檔案、商標 |
| `mcp_server.py` | MCP server，stdio JSON-RPC，只用標準函式庫。工具清單從 `modules/tools/*.md` 建 |
| `capbridge.py` | client 與 transport，也是獨立 CLI（`--ping`、`--port`） |
| `capture_host.py` | bridge 的 Windows 主機側，回答同一個根問題的三件事：有哪些 install、哪一個起得動 bridge、它不回話時對話框到底寫了什麼。`capture_launch` 與 `capture_dialog` 的實作在這裡（⚠ 這兩個會啟動真的 Capture、按真的對話框） |
| `capbridge.tcl` | Capture 端，在 Capture 裡 source |
| `capbridge_lib.tcl` | 唯讀查詢 helper，49 個 `::ccbx::` proc，`::ccbx::version` 回 `capbridge_lib/4`。每個 session 推一次 |
| `capbridge_caparray.tcl` | `::ccbp::caparray`，電容陣列產生器。不經 MCP 註冊，用 `capture_eval` 手動 source |
| `capbridge_tricap.tcl` | `::ccbt::mixarray`，把 2 pin 電容與 4 pad 饋通電容排在同一條電源網上。兩者的 rail 間距不同（30 對 100），不能共用欄位幾何，所以每筆 spec 各佔自己的欄。要先 source `capbridge_caparray.tcl`，不然一律 `ABORT`；零件庫、package 或符號缺任何一項，也會在建立頁面之前 `ABORT`。饋通電容的符號庫 `TRI_CAP.OLB` 不隨 repo 提供，要用 `TRI` 型別得自己建一個放在這個檔旁邊，建法見 `capture_cookbook(topic="libpart")` |
| `capbridgeInit.tcl` | autoload 掛勾。安裝樹裡放的是指向它的 shim |
| `appnote_convert.py` | 在本機把 Capture 安裝裡的 Tcl 應用說明 PDF 轉成 `docs/` 底下的 Markdown（見[安裝第 5 步](install.md#5-本機的-cadence-材料)） |
| `indexer.py` | 在本機產生 `api_index.json`（見[安裝第 5 步](install.md#5-本機的-cadence-材料)） |
| `cookbook.py` | `capture_cookbook` 的進入點：`basics` topic 寫在裡面，其餘 recipe 從 `modules/cookbook/` 載入 |
| `modules_io.py` | module 檔案格式的讀與寫，兩個方向放在同一個檔，讓來回轉換測試有意義 |
| `modules_build.py` | 重建 `catalog.tsv` 與 `index.md`，並在本機轉出 `modules/vendor/`。也能重寫 `modules/` 現有的模組，但遺失的 tools 與 cookbook 建不回來（見[安裝第 5 步](install.md#5-本機的-cadence-材料)） |
| `guide/commands/` | [220 個 user action 指令的參考](commands/README.md)，說明與範例是本專案自己寫的 |
| `modules/` | 執行期真實來源，見[工具](tools.md#modules-是執行期的真實來源) |
| `mock/` | 離線 suite，見[測試](testing.md) |
| `tools/*.ps1` | 幾類，不要混著讀。⚠ 對象都是執行中的 Capture 視窗，每一支會動到什麼、有哪些限制，寫在各自的檔頭，用之前先讀。`capdlg.ps1` / `capmdi.ps1` / `capmenu.ps1` / `captree.ps1` 是能用的行程外 Win32 工具，分別讀寫對話框、MDI 子視窗、選單 id 與 Project Manager 樹；`capclosepages.ps1` 關掉開著的頁面視窗並等它們真的關掉，同時開著兩個以上的 Capture 時會說明原因並以 exit 3 結束，不動任何視窗；`capwatch.ps1` 輪詢 Capture 的 modal dialog，預設只記錄，加 `-Mode auto` 才會把對話框拉到前景、替你按下允許清單上的按鈕，存檔問句與當機復原（`ORCAP-1680`）一律留給你回答；`cap_cmdwin.ps1` / `cap_type.ps1` 是驅動 Command Window 的失敗紀錄，保留當反面教材，但執行起來一樣會搶前景、清掉輸入列原有的內容、送按鍵並執行 Tcl，中途切換視窗的話按鍵與 Enter 會落到別的程式 |
| `tools/page_filter.tcl` | 依 regex 篩選 schematic page 名稱。掃描與報表不改設計，`::pgf::csv` 會直接覆寫指定的檔。⚠ `::pgf::prune -commit 1` 會刪掉不符合 pattern 的頁（不存檔），必須帶 `-design <設計的完整路徑>`，和作用中的設計不同就拒絕。參數不成對、`-commit`／`-mark` 不是 0 或 1、`-limit`／`-guard` 不是正整數，都會在讀設計之前報錯；不給 `-limit` 就沒有上限，所以先不帶 `-commit` 看過清單再刪。刪頁結果不明時會停止刪後面的頁、列出該頁已消失或仍在，並以錯誤結束 |
| `standalone/page-tool/` | 批次刪頁工具（Python 版）。⚠ `install` 會把 shim 寫進 Cadence 安裝樹，`prune` 會刪真實設計裡的頁，機器上沒有 shim 時連 dry run 都會先自動安裝。刪頁前有資料讀不到就中止，一頁都不刪。接上你原本開著的 Capture 時，只會溫和關閉它；沒關掉就不重開驗收，回報「已存檔，尚未從磁碟驗收」。`install` 的驗證不會關掉別套 Capture。完整規則見該資料夾的 README |
| `standalone/page-tool-vbnet/` | 同一個刪頁工具的 VB.NET 版，行為與 Python 版一致。⚠ 同上 |
| `skills/orcad-schematic-gen/` | Claude Code skill，用途見[下面](#附帶的-claude-code-skill)。⚠ `scripts/restart_capture.py` 會強制結束 17.2 安裝目錄底下的每一個 Capture，不詢問也不存檔；它不確認舊行程是否真的結束，就刪掉指定資料夾裡所有的 `*lck`，再啟動新的 Capture |

## 附帶的 Claude Code skill

[`skills/orcad-schematic-gen/`](../skills/orcad-schematic-gen/SKILL.md) 架在這條 bridge 上，把「從 Python spec 產生多頁 Capture 17.2 設計（.OLB + .DSN）、pstswp／netrev 驗收、Capture 25.1 匯出 PDF、帶 LCSC 料號的 BOM、選用的 Allegro 17.2 headless footprint」整條流程包成腳本與離線測試，附 ESP32-PICO-D4 範例。

放在 repo 裡可以直接用；複製到 `~/.claude/skills/` 的話要在 `scripts/config.toml` 設 `capbridge_dir`。

## 把部分資料夾交給別人

單獨把 `standalone/` 或 `skills/` 裡的資料夾交給別人時，請一併附上 [`LICENSE`](../LICENSE) 與 [`NOTICE`](../NOTICE)，這是符合授權條款最簡單的做法。
