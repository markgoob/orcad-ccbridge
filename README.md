# orcad-ccbridge

繁體中文 · [English](README.en.md)

讓 Claude Code 讀取和操作你電腦上正在執行的 OrCAD Capture。你可以問它某條電源網上有幾顆電容、請它建一整頁去耦電容，或把不要的頁從設計裡刪掉。

適合用 OrCAD Capture 畫電路圖、也在用 Claude Code 的工程師。需要 Windows、OrCAD Capture 和 Python；實測環境是 Capture 17.2 與 Python 3.13。

![Claude Code 經由 mcp_server.py 把 Tcl 送進執行中的 OrCAD Capture](guide/images/overview.svg)

Capture 內建 Cadence 官方的 Tcl socket 伺服器，`capbridge.tcl`（以下稱 bridge）用它接收指令。`mcp_server.py` 是 MCP server，也就是 Claude Code 呼叫外部工具的介面。

## 可以做什麼

| 你想做的事 | 用什麼 |
|---|---|
| 查某條 net 上有幾顆某封裝的零件 | `capture_netparts` |
| 讀零件、腳位、接線、頁面 | `capture_inspect` |
| 建整頁去耦電容，自動編號並接好電源與地 | [`::ccbp::caparray`](guide/caparray.md) |
| 依頁名批次刪頁，存檔後從磁碟重讀驗收 | [`standalone/page-tool/`](standalone/page-tool/README.md)（Python），另有 [VB.NET 版](standalone/page-tool-vbnet/README.md) |
| 查 Capture 的 Tcl 指令與參數 | [220 個指令的參考](guide/commands/README.md)；資料庫方法用 `capture_api`、`capture_doc`（要先做安裝第 5 步） |
| 從 Python 規格產生整份設計與 BOM（Capture 17.2），並匯出 PDF（另需 25.1） | [`skills/orcad-schematic-gen/`](skills/orcad-schematic-gen/SKILL.md)。⚠ 流程會強制結束 17.2 的每一個 Capture，不詢問也不存檔 |

共有 11 個工具，用一句話請 Claude 做事就好，不必背名稱。完整清單見[工具](guide/tools.md)。

### 建一整頁去耦電容

![給一份規格，產生 SUMMARY 頁與每條電源網的電容頁](guide/images/caparray.svg)

圖裡的位置、編號與文字取自產生器在離線替身上的實際輸出，零件符號是示意。規格寫法與限制見[電容頁產生器](guide/caparray.md)。

### 批次刪頁

![刪頁工具的七個步驟：存檔之前任何一步失敗，工具都不會改寫磁碟上的原檔](guide/images/page-tool.svg)

⚠ 這支工具會改真實的設計。電腦上還沒有自動載入檔時，連試跑（dry run）都會先寫進 Cadence 安裝目錄，不會問你；沒加 `--keep-open` 時，跑完也會關掉它接上的 Capture，包括你原本開著的。用之前先看[它的說明](standalone/page-tool/README.md)。

## 使用前要知道的四件事

1. **9925 埠沒有任何認證。** bridge 開著的時候，同一台電腦上的任何程式都能用你的身分在 Capture 裡執行 Tcl，不分 Windows 帳號。多人共用的電腦上不要開；用完在 Capture 的 Command Window 執行 `::ccb::stop`。見[信任邊界](guide/security.md#信任邊界port-9925-沒有任何認證)。
2. **用 MCP 工具改設計，沒有任何保護。** 沒有 dry-run、rollback 或確認步驟，能不能用 Capture 的 Undo 退回也還沒量過。動手之前先存檔並備份 `.DSN`。
3. **設計內容會送進模型。** 工具的回覆包含設計路徑、頁名、零件、net 與對話框內容；Capture 沒有對話框時，`capture_dialog` 會讀到桌面上其他程式的對話框。查手冊的工具還會送出 Cadence 手冊的原文。有保密要求時，先看[會送進模型的內容](guide/security.md#會送進模型的內容)。
4. **自動載入會寫進 Cadence 的安裝目錄**，對這台電腦上每一個使用者啟動的 Capture 都生效。只想試用的話，照下面的手動載入就好。

## 安裝

這裡是最短的路徑。換埠、自動載入與常見的卡關原因，見[完整的安裝說明](guide/install.md)。

### 1. 取得 repo

```bash
git clone https://github.com/markgoob/orcad-ccbridge.git
```

以下的 `<repo>` 換成你的 clone 位置，路徑一律用斜線，例如 `<你的使用者資料夾>/mcp/orcad-ccbridge`。請 clone 到你自己的使用者資料夾底下：別的帳號改得了裡面的檔，就能用你的身分執行程式碼；磁碟根目錄底下新建的資料夾，預設同一台電腦的其他帳號也能修改。程式只用 Python 標準函式庫，不必裝套件。

### 2. 註冊 MCP server

在你啟動 Claude Code 的那個資料夾建 `.mcp.json`，然後重開 Claude Code。`<python>` 填直譯器的完整路徑，例如 `C:/Python313/python.exe`：

```json
{
  "mcpServers": {
    "capture": {
      "command": "<python>",
      "args": ["<repo>/mcp_server.py"]
    }
  }
}
```

### 3. 在 Capture 載入 bridge

在 Capture 的 Command Window（`View > Toolbar > Command Window`）貼這一行。每次重開 Capture 都要再貼一次：

```tcl
source {<repo>/capbridge.tcl}
```

### 4. 確認接上了

對 Claude 說：「用 capture_status 看連線，再用 capture_inspect 讀 summary。」

`lib_version` 要是 `capbridge_lib/4`，`cleanup_commands_missing` 要是 `none`，不是的話先不要往下做。連不上或等不到回覆，見 [bridge 不回話的三種原因](guide/gotchas.md#動手之前要知道的六件事)。

### 5. 本機的 Cadence 材料（選用）

這個 repo 不含 Cadence 的文件。要用 `capture_api`、`capture_doc`、`capture_guide` 與 `capture_command` 的完整功能，先在 repo 根目錄依序執行：

```bash
python appnote_convert.py
python indexer.py --stats
```

第一行把 Capture 隨附的 Tcl 應用說明 PDF 轉成 Markdown，第二行建索引。電腦上裝了不只一版 Capture 時，第二行要加上版號，例如 `--release 17.2`。跑完後重開 Claude Code。

你產生的檔案含有 Cadence 的內容，不能提交或散布。做法見[安裝第 5 步](guide/install.md#5-本機的-cadence-材料)。

## 驗證到哪裡

在 Capture 17.2 上跑過，並把結果讀回來對過：

- 讀取：`capture_netparts`（一份約百頁的真實設計），以及 `capture_inspect` 的 8 種 view。這 8 種是目視比對的，之後程式改過兩次，還沒重跑。
- 寫入：畫線、放零件、放 port、建頁、存檔。電容頁產生器也驗過，但驗的是較早的排版。
- 刪頁：兩版刪頁工具，存檔後從磁碟重讀驗收。

### 還沒驗過的

- `capture_inspect` 的 `nets`、`hier`、`selection`、`props` 四種 view；`ports` 只在驗證多段式連接器時用過。
- 有重複階層 block 的設計，輸出可能有錯而不會提示。
- 在 Claude Code 裡實際載入這個 MCP server，目前只用測試程式模擬過。
- 獨立的安全稽核。

環境、做法與完整清單，見[驗證狀態](guide/verification.md)。

## 文件

| 頁面 | 內容 |
|---|---|
| [安裝](guide/install.md) | 完整步驟、換埠、自動載入、建索引的選項 |
| [工具](guide/tools.md) | 11 個工具、回傳格式、`modules/` 的用途 |
| [指令參考](guide/commands/README.md) | 220 個 user action 指令的呼叫形式、用途與範例 |
| [電容頁產生器](guide/caparray.md) | `::ccbp::caparray` 的規格與規則 |
| [常見的坑與已知限制](guide/gotchas.md) | 動手前要知道的六件事、bridge 不回話怎麼辦 |
| [安全與資料](guide/security.md) | 9925 埠的風險、哪些檔案不能散布、哪些內容會送進模型 |
| [驗證狀態](guide/verification.md) | 驗過什麼、怎麼驗的、還缺什麼 |
| [協定與索引](guide/internals.md) | wire protocol v2、`api_index.json` 的來源 |
| [測試](guide/testing.md) | 離線測試怎麼跑，跑之前要注意什麼 |
| [檔案](guide/files.md) | 每個檔案與資料夾的用途，以及會動到什麼 |

## 授權

以 Apache License 2.0 釋出，見 [LICENSE](LICENSE) 與 [NOTICE](NOTICE)。你在本機產生的 Cadence 衍生檔案不在授權範圍內，見 [Cadence 內容與設計資料](guide/security.md#cadence-內容與設計資料)。

本專案與 Cadence Design Systems, Inc. 沒有任何關係，也沒有經過它的贊助或背書。
