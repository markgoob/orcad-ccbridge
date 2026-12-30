# 協定與索引

[← 回首頁](../README.md)

日期標記（例如 `live 2026-08-01`）的意思見[驗證狀態](verification.md#證據等級)；app note 指 Cadence 的 Capture Tcl 應用說明。

Capture 內建 Cadence 官方的 Communication Server（Tcl socket 伺服器），Cadence 的 Capture Tcl 應用說明有專章介紹。因為有這個現成的框架，
orcad-ccbridge 走 TCP。同屬 Cadence 的 Allegro 沒有對應的 ipc* SKILL family，那邊只能走命令列加檔案輪詢。

## Wire protocol v2

```
client -> server :  ::ccb::ev <token>\n
server -> client :  <catchCode> <token>\n
```

`<token>` 是 UTF-8 的 percent-encoding，所有非 `[A-Za-z0-9]` 的 byte 都編成 `%XX`，所以換行、
大括號、CJK 都不會破壞 line/list framing。

**四條 frame 規則，違反任一條都關閉連線**：element 0 必須字面上是 `::ccb::ev`；frame 壞掉就
關連線，不是回個錯誤繼續讀下一行；換行後面不准有任何東西；一條連線只能送一個 frame。後三條
合起來，讓網頁不能再驅動這條 bridge。v1 會把一條連線逐行讀到某行剛好 parse 成功
為止，於是 `fetch(url, {mode:'no-cors', method:'POST', body:'...'})` 的 body 會被執行。
（協定層兩種送法都測過，但沒有真的開瀏覽器打過。）

**兩處 `read $pSock` 都帶 65536 的位元組數，不能拿掉。** 沒有位元組數時，非阻塞
channel 上的 `read` 會一直讀到讀不動為止，一個持續寫入而不送換行的 peer 因此讓事件迴圈整段
凍住，4 MB 上限完全繞過。修正前實測 3 秒推進 199.7 MB、探針延遲 3556 ms；只修第一處仍然推進
197.8 MB，因為抽出 frame 之後那次檢查 eof 的 read 有同樣的問題，用一個完全合法的 frame
就會遇到。兩處都改之後是 4.1–7.1 MB 就斷線、26/26 與 27/27 個並行探針全部有回應、最差 25.6 ms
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

## `api_index.json`

在你的電腦上以 `python indexer.py --stats` 產生（見[安裝第 5 步](install.md#5-本機的-cadence-材料)）。裝了不只一套 Cadence 的電腦要多帶一個 `--release`，例如
`python indexer.py --release 17.2 --stats`；不帶就會被擋下來，不會自己挑一個，原因見下面「哪一套 install」。

三個來源：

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

寫死路徑時，路徑不存在也不會報錯：六個模組全都開不起來，`extract_binary` 每個都記 `idents=-1`，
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
* `::ccbp::libDir` 讀不到執行中的版本時會挑最新的，不會拒絕，見[真機驗過的](verification.md#真機驗過的)的 `LIBWHY` 那一段。

第二道拒絕在寫檔之前：挑到目錄不等於讀到東西。`--bin-dir` 指到空目錄、或 install 被拆掉了
模組，都會走到「模組沒有全部讀到」，這時 `binaryVerified` 是 `false`、`provenance` 改成
`appnote-only`、`documentedButAbsent` 是空的（無法回答，不是答零），而 `main()` 直接拒絕寫檔，
免得一次壞的執行蓋掉一份好的索引。真的要一份只有手冊的索引，得自己加 `--allow-no-binary`。

查證順序：`capture_doc`（app note 的函式頁，唯一有參數名與回傳型別）→ `capture_api`（本 build
的索引，存在性以這個為準）→ `capture_cookbook`（非權威，但每條都標了出處等級）。

bridge 活著的時候可以把索引換成執行中 Capture 的命令清單，前提與限制見[安裝第 5 步](install.md#5-本機的-cadence-材料)的 `--live`。這一步
從來沒跑過：

```powershell
<python> <repo>\indexer.py --live --release 17.2 --stats
```
