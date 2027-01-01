# 工具

[← 回首頁](../README.md)

證據標記（例如 `live`）的意思見[驗證狀態](verification.md#證據等級)；app note 指 Cadence 的 Capture Tcl 應用說明。

server name 是 `capture`，所以工具叫 `mcp__capture__capture_*`。十一個工具的完整說明在
`modules/tools/*.md`，那些檔案就是執行期真正送給模型的描述與 schema。

| Tool | 用途 |
|---|---|
| `capture_status` | Capture 在不在、主執行緒回不回應、bridge 通不通、有沒有 modal dialog、schematic view 是不是 active。出問題先叫這個 |
| `capture_launch` | ⚠ 會在你的電腦上啟動真的 Capture。沒有 Capture 行程時把它起起來，等到 bridge 真的會回話為止。只挑裝了 shim 的 install，符合的不只一個就拒絕並列出來，不猜。偵測到已經有 Capture 在跑就只報 PID 與 bridge 狀態，不再啟動；兩個 MCP server 幾乎同時呼叫時無法保證，可能各起一個 |
| `capture_dialog` | ⚠ 會按下真實 Capture 對話框上的按鈕。讀擋住 bridge 的 modal dialog，**含內文**，並且只用指名按鈕的方式關掉一個。`capture_status` 只知道有對話框，不知道它說什麼。Capture 沒有對話框時，讀到的會是桌面上其他程式的對話框 |
| `capture_inspect` | 唯讀讀取設計，包掉所有 marshalling。13 個 view。收尾時會釋放整個 interpreter 的 DboTclHelper 配置，見[已知限制](gotchas.md#已知限制) |
| `capture_netparts` | 回答「某條 net 上有幾顆某 footprint 的零件」這一類過濾式問題 |
| `capture_eval` | 送任意 Tcl。錯誤行號準確，沒有 wrapper offset |
| `capture_command` | 送單一 user-action 指令，先擋 `IsSchematicViewActive`，指令字必須在索引的 Appendix A 名單內。需要安裝第 5 步的 `api_index.json`，而且建索引時要有 app note |
| `capture_api` | 這個 build 有沒有這個命令、參數是什麼、class 的繼承鏈。需要安裝第 5 步的 `api_index.json` |
| `capture_doc` | app note 的該命令參考條目，所有 overload 加型別。需要安裝第 5 步的 app note 與 `api_index.json` |
| `capture_guide` | app note 的長篇章節。需要安裝第 5 步的 app note |
| `capture_cookbook` | 有出處標記的 recipe 與坑 |

Appendix A 的 220 個 user action 指令各自做什麼、參數怎麼給，見[指令參考](commands/README.md)，不必先做安裝第 5 步。

沒有呼叫 `capture_launch`，Capture 也可能被**自動啟動**：任何需要 bridge 的工具，發現一個 Capture 行程都沒有時
就會啟動一個。只有裝了 shim 的安裝會被啟動；只用手動載入的話，要自己先開 Capture。這個自動啟動只在預設埠成立（所以離線 suite 永遠起不了真的 Capture），
`CAPBRIDGE_NO_LAUNCH=1` 可以整個關掉。`capture_status` 不會觸發它，只回報狀態。

一輪典型的用法：

```
capture_status                                    # 先看狀態
capture_cookbook(topic="basics")                  # 寫任何迴圈之前先讀
capture_inspect(what="summary")                   # 有沒有設計開著、lib_version 對不對
capture_inspect(what="parts", max_rows=50)        # refdes / value / footprint / 座標
capture_netparts(net="VDD_CORE", footprint="C0402")
capture_api(pattern="DboSession_CreateDesign")    # 三組 overload 都列出來
capture_doc(name="PlaceWire")
capture_eval(code="return [info commands DboTclHelper_sMake*]")
```

## `capture_inspect`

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

## `capture_netparts`

`what=pins` 每個 part 的每個 pin 都吐一列。live 在一份約百頁、數千個 part instance
的真實設計上量過：那個問題會有約二十萬列，答案出現之前就超過 row cap 與 iteration budget，
而回來的東西看起來仍像個答案。

`capture_netparts` 在走訪途中就過濾，順序是 page，然後 refdes / value / footprint，
最後才是 net（唯一需要開 pin iterator 的條件）。給任何一個 part 層的條件，走訪就永遠不會對一顆
幾百 pin 的連接器開 pin iterator。計數規則是一顆零件在同一條 net 上只算一次，pin 數另外報。

## `capture_command` 擋掉什麼

它是防呆，不是安全邊界。`capture_eval` 依設計就是不過濾的原始管道，而 9925 是個普通的 TCP
listener，任何本機行程都能繞過整個 MCP 層。這一層能擋的，是模型不小心打出來的呼叫。

保證只有一句：**送出去的指令字必定是 `api_index.json` 列為 Appendix A user action 的名字。**
它成立的理由是 `eval`、`catch`、`if`、`while`、`uplevel`、`after`、`namespace`、`source`、`exec`
這些會把參數當 script 跑的 Tcl builtin 根本不在允許名單裡，所以不可能當指令字，也就沒有東西可以
夾帶被拒絕的 verb。舊版寫的理由是「分隔字元被禁」，那個理由不成立，`eval exit` 曾經真的終止過
一個 Capture 行程。

執行順序：只送一個命令（`;`、換行、`\r`、`[`、`]` 一律拒絕）→ 指令字必須是裸識別字 →
`Exit` 大小寫不分全擋 → `*WithDialog` 用 pattern 擋 → 34 個 script-evaluating builtin 精確
大小寫拒絕 → allow-list。索引讀不到就 fail closed，不會安靜退化成 deny-list。

以出貨的 `refuse_command()` 對索引裡 220 個 user action 全掃：**203 個會送出、
17 個被拒絕、0 個誤拒**。被拒的 17 個是 11 個 `*WithDialog`、`Exit`、`ShowDialog`、
`AskUserInput`、`capDisplayMessageBox`、`TclSendKeys`、`capMoveMouseAndClick`。

邊界要一起讀：

1. 它只管 Tcl 的指令字派送，不是「被允許的 user action 就安全」。`Shell(strAppName, strArgument)`
   啟動任意 OS 行程、`TclScript(fileName)` source 任意檔案、`OpenURL` 開任意 URL，三個都是
   Appendix A 的 user action，都不會被拒絕。`capSaveCompleteProject` 也在送得出去的那
   203 個裡面，那是索引裡唯一一個會寫進磁碟的 save 動作。
2. 它只約束這一個 client，對任何直接跟 socket 講話的東西完全無關。
3. `capture_eval` 的 `exit` 掃描是對任意 Tcl 做文字掃描，間接呼叫一次就繞過去了（`set c exit; $c`）。
   這沒有辦法補：要判斷一段 script 會執行什麼，就得先執行它。
4. allow-list 的品質等於索引的品質，而索引的 `liveVerified` 是 `false`。漏挖的 user action 會被
   拒絕而不是安靜送出，方向是安全的。

## `modules/` 是執行期的真實來源

工具描述、schema 與 cookbook 內容都從 `modules/` 底下的 Markdown 讀取，
不再寫死在 Python 裡。改一個 module 就是改 server 下次啟動的行為。

| 目錄 | 誰在用 | 內容 |
|---|---|---|
| `modules/tools/*.md` | `mcp_server.load_tools()` | 11 個工具。`## Description` 是工具描述，`## Schema` 那塊 JSON 就是執行期的 inputSchema |
| `modules/cookbook/*.md` | `capture_cookbook` | 每個 topic 一個檔，清單見 `modules/index.md`。各有 `## Verified`（出處）、`## Signatures`、`## Code`、`## Gotchas` |
| `modules/views/*.md` | 欄位清單的真實來源 | 13 個 `::ccbx::` view，Tcl 本體在 `capbridge_lib.tcl`，drift test 顧著兩邊一致。含 `netparts`，但 `ports` 還沒有對應的 module |
| `modules/vendor/*.md` | `capture_guide` 之外的參考 | 不隨 repo 提供。由 `modules_build.py` 從你本機的 Cadence 文件轉出（見[安裝第 5 步](install.md#5-本機的-cadence-材料)），本專案未驗證 |

`modules/catalog.tsv` 是機器可讀的目錄，`modules/index.md` 是人看的索引。加或改 module 之後要
重建：

```bash
python modules_build.py --index
```

`capture_cookbook` 的 `basics` topic 仍然寫在 `cookbook.py` 裡，其餘 recipe 從 modules 載入；
載入失敗會 raise，因為「沒有這條 recipe」跟「我讀不到 recipe」是兩個不同的答案。

兩個模組彼此矛盾時的採信順序：`## Verified` 寫 live 的 cookbook 條目 → `capture_api` 對
執行中的 Capture 的探測 → view module 的欄位清單 → vendor 模組。
