---
id: deploy
order: 13
kind: cookbook
title: 把 bridge 裝進一台新機器（autoload 位置、shim、不要蓋掉別人的安裝）
summary: 把 bridge 裝進一台新機器（autoload 位置、shim、不要蓋掉別人的安裝）
tags: recipe
---

## Verified

實測通過 (live, 2026-08-01 安裝 / 2026-08-05 由另一個安裝程式重做一次)：`capAutoLoad` 是**唯一**有效的位置，另外十個候選位置全部實驗否證；shim 兩行式安裝在真機上重啟後 `autoload.log` 有新的 loaded-from 紀錄。

## Signatures

    <install>\tools\capture\tclscripts\capAutoLoad\        # 唯一有效的 autoload 目錄
    catch { source {<repo>/capbridgeInit.tcl} }            # shim 唯一的執行語句；shim 自己也叫 capbridgeInit.tcl
    <repo>\autoload.log                                    # shim 有沒有跑到的外部證據，由 <repo> 裡的 capbridgeInit.tcl 寫入
    ::ccb::start / ::ccb::stop                             # 手動開關 bridge（不裝 autoload 時）

從**執行中的 Capture** 反推安裝根目錄最可靠（多版本並存時，登錄檔或路徑猜測會挑錯）：

    Capture.exe 路徑 = <root>\tools\bin\Capture.exe
    autoload 目錄    = <root>\tools\capture\tclscripts\capAutoLoad

## Code

````tcl
# 這一段不是 Tcl —— 是安裝步驟。

# 0) 先問過使用者：這一步寫進 Cadence 安裝樹，之後用這套安裝的每個帳號，
#    每次啟動 Capture 都會開一個沒有驗證的 port（見坑）。

# 1) clone 下來的 <repo> 放在 Cadence 樹「外面」的固定位置，而且只有你自己能寫入。
#    不要放使用者可能移動的地方（例如某支 exe 旁邊）：shim 是 catch 包起來的，
#    來源檔不見時 autoload 會「安靜地」什麼都不做，沒有任何錯誤訊息。
#    capbridgeInit.tcl 與 capbridge.tcl 要留在同一個資料夾：前者照自己的位置去找後者。

# 2) 先確認 capAutoLoad 裡沒有別人的 capbridgeInit.tcl（見坑），再放一個同名的 shim，
#    可執行的只有這一行：
#      catch { source {<repo>/capbridgeInit.tcl} }
#    不要直接 source capbridge.tcl：那樣 port 會開，但不會寫 autoload.log，
#    載入失敗也被 catch 吞掉，查不出原因。
#    Tcl 用正斜線；Windows 路徑放在 {} 內是安全的（大括號內反斜線字面保留），
#    只有「結尾的反斜線」與「未成對的大括號」會出事。

# 3) 寫完要「讀回來驗證」，不要相信寫入沒丟例外就算成功。

# 4) 重啟 Capture，然後確認 port 真的在聽（不是確認檔案存在）。
````

## Gotchas

- ★★★ **只有安裝樹底下的 `capAutoLoad` 有效。**已用實驗否證的十個位置，記在這裡就不必再試一次：`HOME` 與 `USERPROFILE` 底下的六種佈局，以及 `CDS_SITE` 的四種佈局。判準都一樣：`autoload.log` 有沒有出現新的 loaded-from 行。全部沒有。（`capinit.tcl` 裡的 `cdnTclScriptSearchPrecedence` 是被註解掉的，所以走的是預設搜尋順序。）
- ★★★ **安裝 autoload 等於承諾「每次啟動 Capture 都開一個沒有驗證的 port」。**這個 port 綁 loopback（別台電腦連不到），但 loopback 不分帳號：**同一台電腦上任何 Windows 帳號的任何程式**都能透過它在 Capture 裡、以開 Capture 的那個人的身分跑任意 Tcl，包括送一個 `exit 0` 把有未存檔內容的 Capture 關掉。多人共用的電腦上不要裝。這是使用者要**明確同意**的事，不該由工具安靜完成；不想常駐就別裝 autoload，要用的時候在 Command Window `source` 一次即可。
- ★★★ **clone 資料夾的寫入權限就是信任邊界。**每次啟動 Capture 都執行 clone 裡當下的內容，不管是哪個帳號啟動的：別人改得了那裡的檔，就能讓每個用這套安裝的人執行他寫的 Tcl。安裝前先看一次那個資料夾的權限（`icacls <repo>`，只讀），只有你自己能寫入才裝。
- ★★ **不要覆蓋別人的 `capbridgeInit.tcl`。**同一個檔名很可能已經被開發環境的安裝佔用。安裝器要先讀檔判斷是不是自己寫的（放一個識別字串），不是自己的就**拒絕並說明**，而不是蓋掉；真的要取代時也是**改名備份，不要刪除**。
- ★★ **當掉之後的下一次啟動會把 autoload 關掉。**Capture 會跳「Capture Custom Launch」安全模式對話框，其中的 `Skip Custom TCL scripts` 選 YES 會**安靜地**停用 autoload —— 症狀就只是「bridge 沒在聽」，沒有任何錯誤訊息指向原因。要選 **NO（button id 2）**。這是「裝好了卻連不上」最常見的真正原因。
- ★ **驗證要看 port，不要看檔案。**檔案存在不代表有載入（可能被安全模式跳過、可能來源檔路徑失效而被 catch 吞掉）。唯一可信的驗證是**重啟後有東西在 127.0.0.1:9925 上聽**，而且是剛開的那個 Capture（還有別的 Capture 開著時，聽的可能是它）。`autoload.log` 出現新的 `loaded from:` 只代表 shim 跑到了；後面接著 `ERROR sourcing capbridge.tcl:` 就是載入失敗。
- ★ 安裝根目錄要從**執行中的 Capture** 反推（`MainModule.FileName` 往上兩層）。多版本並存時這是唯一能確定「使用者實際啟動的是哪一套」的方法；沒在執行時才退回掃 `C:\Cadence\SPB_*`。
- ⚠ 幾個 .tcl 不要搞混：`capbridgeInit.tcl` 是 autoload 的入口（寫 `autoload.log`，再載入同資料夾的 `capbridge.tcl`），`capbridge.tcl` 是**socket 伺服器**（沒有它就沒有 port，什麼都連不上），`capbridge_caparray.tcl` 是**產生器**（透過 socket 每次 source 進去）。產生器能自動部署的前提是 socket 伺服器已經裝好。
- ★★ **shim 只裝在 17.2 的話，25.1 就沒有 bridge**：`capture_*` 工具碰不到 25.1，`capture_launch` 也不會選它。真的要在 25.1 做事（例如 17.2 匯不出 PDF，見 `pdfexport`），不是經使用者同意把 shim 裝進 25.1 的 `capAutoLoad`，就是用 Command Window `source` 腳本。注意 `Capture.exe <script.tcl>` 會被 DDE 送進已經在跑的那個 Capture（見 `gui`）。
- ★ **User Guide 寫 schema 在 `tclscripts\capdb\dsn.xsd`，實際資料夾是 `capDB`**（live, 2026-12-01，25.1）。Windows 檔案系統不分大小寫，平常沒影響；用字串直接比對路徑、或把路徑交給大小寫敏感的工具時才會踩到。
- ★ **cookbook 改了之後，已經在跑的 capture MCP 服務還是給舊的主題清單**（離線新起的服務讀得到新主題）。改完 cookbook 要重啟 MCP 服務才會生效。（live, 2026-11-17）
- ★★★ **從 Claude 桌面 app（MSIX 封裝）裡啟動的程式，寫到 `%LOCALAPPDATA%`／`%APPDATA%` 的新檔會被悄悄轉到 `%LOCALAPPDATA%/Packages/Claude_*/LocalCache/...`。**app 裡的 shell、子代理、從 app 啟動的 Capture／Allegro 看得到這些檔，使用者自己開的 Capture 看不到（實例：pip --user 裝的套件在使用者開的 Allegro 裡 import 失敗）。如果 clone（`capbridgeInit.tcl` 與 `capbridge.tcl`）放在 AppData 底下，而且是從 Claude app 裡寫的，使用者開的 Capture 會 source 不到，而 shim 被 catch 包著，什麼錯都不報。Cadence 工具要讀的檔放在 AppData 以外，或從 app 外面安裝。（live, 2026-09-18、2026-09-26、2026-10-12）
- ★★ **退回掃 `C:/Cadence/SPB_*` 會挑錯安裝。**`SPB_17.2` 這類資料夾可能存在卻沒有可用的執行檔，真正的安裝在另一個名稱的資料夾。找安裝時逐一驗證候選目錄裡真的有 exe 與 `tools/capture`，優先用執行中行程的模組路徑；.NET `GetFullPath` 會把 8.3 短檔名展開。（live, 2026-11-18）
- ★★ **Cadence 安裝樹不一定是信任邊界。**安裝資料夾（連同底下的 `capAutoLoad`）可能從上層繼承寬鬆的寫入權限（例如 `Authenticated Users:(M)`），是不是安裝程式的預設沒有查，自己的機器先用 icacls 唯讀看一次。這樣任何本機帳號都能在 `capAutoLoad` 放 shim 或換掉執行檔，等於以你的身分在 Capture 裡跑程式。要收緊時先問使用者再改 ACL。（live, 2026-09-18，icacls 唯讀檢查）
- ★ **`capAutoLoad` 裡已經有別人的 `capbridgeInit.tcl` 時，page-tool 的 `prune --root`（不帶 `--ephemeral`）會拒絕執行（exit 2）**：它照上面「不要覆蓋別人的 `capbridgeInit.tcl`」那條，不覆蓋別人的 shim。`prune --root <安裝根目錄> --ephemeral` 不寫常駐 shim：每次啟動寫一個一次性的 autoload 檔，bridge 回應後刪掉；遇到既有的 `capbridgeInit.tcl` 怎麼處理，見 `standalone/page-tool/README.md` 的分類表。（live, 2026-11-24）
- ★ **Capture 17.x 內嵌的 Tcl 8.6.0 對 bridge 的 `::ccb` proc 回空的 `info body`**，沒辦法從 Capture 裡面判斷載入的是哪一版 bridge；改成對磁碟上的 `capAutoLoad` shim 與被 source 的腳本算 hash。（live, 2026-11-24）
