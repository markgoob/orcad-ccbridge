# 測試

[← 回首頁](../README.md)

證據標記（例如 `live`）的意思見[驗證狀態](verification.md#證據等級)；app note 指 Cadence 的 Capture Tcl 應用說明。

## 先把 `CAPBRIDGE_PORT` 指到一個死埠

live 發生過：Capture 在跑的時候用預設埠跑 `mock/mcp_test.py`，它把自己的
allow-case（`info commands *exit*`、`set exitCode 1`、`puts "exit"`）真的派送進活的 session，
而且有 5 條斷言失敗，因為它們假設沒人在聽。`mcp_test.py` 現在會替它起的每個 server 另外指定埠，先設好
這個變數是多一層保險：

```powershell
$env:CAPBRIDGE_PORT='19099'
```

同一次執行也把 24 個 fatal / laundering payload 對著活的 Capture 送過 guard，`Capture.exe` 沒有被關掉，
這是「拒絕真的成立」的第一份真機證據。

## 核心 suite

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
<python> <repo>\mock\appnote_convert_test.py # appnote_convert.py：章節標題、附錄檢查、挑 PDF、不蓋掉既有的檔
<python> <repo>\mock\caparray_refdes_test.py # refdes 文法：帶底線前綴的 refdes（例如 A_C56）怎麼拆
```

預期結果：每一支都是 FAIL=0、exit 0。有幾支印 `PASS=n FAIL=m` 總計行，有幾支印的是
`all offline checks passed`。需要本機 Cadence 材料（[安裝第 5 步](install.md#5-本機的-cadence-材料)的 app note，或 Cadence 安裝裡的
tclsh、`capCommServer` 套件）的檢查，材料不在時會印出原因並略過，略過不算通過。

⚠ `protocol_test.tcl` 執行期間會在 `127.0.0.1:19925` 開真的 bridge，沒有認證，這台電腦上任何帳號的行程
都能在那個 tclsh 裡執行 Tcl。它也會起背景 tclsh、在 `%TEMP%` 寫檔，並灌幾秒大量的 loopback 流量。它不
檢查自己有沒有監聽成功，19925 已經被別的程式佔用時（例如某個 Capture 的 bridge 用了這個埠），測試請求會
送給那個程式執行。跑之前先用 `netstat -ano | findstr :19925` 確認沒有人佔用。

`lib_test.tcl`、`caparray_full_test.tcl` 與 `page_filter_test.tcl` 一個 socket 都不開。

`indexer_test.py` 是唯一碰 `indexer.py` 的 suite，而整個 `capture_api` / `capture_doc` /
`capture_command` 的答案都是從那份索引撈出來的。

寫測試結果時，自己跑過才寫結果，並說明是自己跑的；沒跑過就寫「未經查證」。

## 刪頁工具的 suite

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

## 拿舊檔當「修正前」基準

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

`protocol_test.tcl` 用 `CAPBRIDGE_BRIDGE` 指向舊版 `capbridge.tcl`。對修正前的 bridge，最該看的
失敗是 TEST 28 的「...it was NOT evaluated」：舊 bridge 真的把超出 `mMaxFrame` 的 frame 執行掉了，
只要那個 frame 的換行跟本體落在同一個 64 KB chunk 裡。TEST 29 在缺 `mConnCount` 的舊版走
`ccbvar` 回報 `<absent>` 而不是中止，所以總計行仍然產得出來。

`caparray_refdes_test.py` 的範圍：它從已載入的 proc body 用 `info body` 取出
**真正在跑的** pattern 來驅動，不是把 pattern 抄一份進測試；但 `::ccbp::caparray` 是先
`_checkDesign` 再查 design 才輪到解析 spec，所以那條路沒有替身時到不了，這支不驅動 `caparray` 本身。

用完記得把環境變數清掉。

⚠ 離線 suite 全綠不是可以載入的證據。曾經有一次離線 suite 全部通過，bridge 裡卻有兩個 load-blocking
缺陷；`GetActiveDesign` 那個缺陷讓每一個 view 都回「成功、零列」，而當時全綠的 lib suite 不只
沒抓到，它的 TEST 14 還把錯的合約寫成了斷言，等於在保護那個 bug。
