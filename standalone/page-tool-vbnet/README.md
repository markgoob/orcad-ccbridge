# OrCAD Capture 批次刪頁工具（VB.NET 版）

> **注意，這支工具會動到真實的環境。**
>
> - `install` 會寫入 Cadence 安裝目錄（`<安裝根目錄>\tools\capture\tclscripts\capAutoLoad\`）與 `%LOCALAPPDATA%\OrcadPageTool\`。bridge 沒有回應、機器上也沒有 shim 時，`prune`（含 dry run）與 DLL 的 `PageTool.Scan`、`PageTool.Prune` 會自動做同一件事。
> - `prune`（含 dry run）會開啟 Capture，跑完會把它關掉，包括你原本就開著、被它接上的那一個。`install` 也可能為了驗證而重開 Capture。見「關閉 Capture 的規則」。
> - 執行期間會自動回答一部分 Capture 對話框，按之前會把對話框拉到前景，可能搶走你正在用的視窗。見「對話框自動駕駛怎麼決定要不要按」。
> - 請在沒有未存檔工作的 Capture、而且確定可以這樣做的機器上使用。

只保留頁名符合 regex 的 schematic page，其餘刪除；存檔驗收通過後可以順便用 Cadence 的 pstswp 產生 Allegro netlist。附帶 capbridge 的偵測與自動部署，目標機器不需要事先裝過任何東西。

這是 `standalone/page-tool/orcad_page_tool.py` 的 VB.NET 移植，子命令、選項、預設值、exit code 與中文訊息都跟 Python 版相同。兩版可以混用，誰裝的 shim，另一版都認得是本工具的。不同之處集中列在最後一節「與 Python 版的差異」。

這個工具與 Cadence Design Systems, Inc. 無關，沒有得到它的贊助或背書。Cadence、OrCAD、Allegro 是 Cadence 的商標或註冊商標，完整聲明見 orcad-ccbridge 根目錄的 `NOTICE`。

建置後有兩種形式，功能完全一樣：

- `OrcadPageTool.dll`：給 VB／.NET 程式直接參考，全部功能都在這裡。
- `orcad_page_tool.exe`：同樣的指令，給命令列與批次檔用。

這個 repo 不提供預先建好的執行檔，請依「從原始碼建置」自己建置。建置後的輸出資料夾裡有：

```
OrcadPageTool.dll            全部功能：偵測、安裝、刪頁、驗收、netlist
orcad_page_tool.exe          命令列（只做參數解析與輸出）
orcad_page_tool.exe.config   .NET Framework 4.8 的執行設定
capbridge.tcl                bridge 本體（Capture 裡的 socket 伺服器），不要改
```

`capbridge.tcl` 在建置時就嵌進 DLL 了，`install` 寫出去的是 DLL 裡那一份。旁邊這個檔只給 `install --once` 用，見下文。

要把建置產物交給別人時，把 orcad-ccbridge 根目錄的 `LICENSE` 與 `NOTICE` 一起放進去：Apache-2.0 要求附上授權條款，並保留 NOTICE 裡的聲明，兩個檔都附最省事。建置不會自動複製這兩個檔。

## 需要什麼

- Windows
- .NET Framework 4.8（Windows 10 1903 以後內建）
- OrCAD Capture 17.x（實測 17.2-2016）

執行時不需要 Python，也不需要安裝任何 NuGet 套件。

## 三分鐘上手

```bat
:: 1. 先看環境（唯讀，不改任何東西）
orcad_page_tool.exe check

:: 2. 安裝 bridge（會問你一次，要打 yes）
orcad_page_tool.exe install

:: 3. 試跑：只列出會刪哪些頁，設計完全不動（這裡保留頁名以 KEEP_ 開頭的頁）
orcad_page_tool.exe prune "D:\work\design.DSN" --pattern "^KEEP_"

:: 4. 真的刪，但不存檔。--keep-open 讓 Capture 留著：滿意就自己按 File > Save，不滿意就關掉不存。
::    設計資料夾裡會多一份備份檔，也可能多一個 .opj
orcad_page_tool.exe prune "D:\work\design.DSN" --pattern "^KEEP_" --commit --keep-open

:: 5. 刪掉並存檔（會自動備份、重開 Capture 重讀驗收）
orcad_page_tool.exe prune "D:\work\design.DSN" --pattern "^KEEP_" --commit --save

:: 6. 刪掉、存檔、驗收通過後順便產生 Allegro netlist
orcad_page_tool.exe prune "D:\work\design.DSN" --pattern "^KEEP_" --commit --save --netlist

:: 7. 裝了好幾套 Cadence：指定只用其中一套的 Capture 與 pstswp
orcad_page_tool.exe prune "D:\work\design.DSN" --pattern "^KEEP_" --commit --save --netlist --root "C:\Cadence\SPB_17.2"

:: 8. 同上，但不在 Cadence 留常駐 shim（用完即棄，見下方「用完即棄」）
orcad_page_tool.exe prune "D:\work\design.DSN" --pattern "^KEEP_" --commit --save --netlist --root "C:\Cadence\SPB_17.2" --ephemeral
```

`D:\work\design.DSN` 換成你自己的設計。`--pattern` 是必填的，沒有預設值：要保留哪些頁一定要自己講清楚，語法是 Tcl 的 regexp。沒給或給空字串都會在碰任何檔案與 Capture 之前結束（exit 2），訊息與 Python 版相同。符合的頁保留，其餘刪除；一頁都沒比中時拒絕刪除。例如只保留頁名以 `KEEP_` 或 `MAIN` 開頭的頁：

```bat
orcad_page_tool.exe prune "D:\work\design.DSN" --pattern "^(KEEP_|MAIN)"
```

錨點是 `^`（行首）不是 `$`。`$` 在 Tcl 是行尾，寫在開頭永遠比不到東西。

pattern 會被包進 Tcl 的 `{…}` 送給 Capture，dry run 也一樣。所以大括號必須成對（`{2}` 這類量詞照常可用），結尾不能有落單的反斜線，也不能含控制字元或不完整的 Unicode 字元（落單的 surrogate）。要比對大括號本身，寫成 `\{` 或 `\}`。不符合的 pattern 在備份與連上 Capture 之前就會被拒絕（exit 2），兩版的規則相同。

exit code 跟 Python 版相同：成功 0；驗收沒過、已存檔但沒有重開驗收、或 netlist 失敗 1；參數錯誤、`BridgeException`、`CaptureException` 2（存檔後重開 Capture 失敗也是 2，這時磁碟上的檔案已經寫入）；Ctrl+C 中斷 130。

## `install` 到底做了什麼

1. 把 DLL 裡內嵌的 `capbridge.tcl` 寫到 `%LOCALAPPDATA%\OrcadPageTool\`（放在 Cadence 安裝樹外面，升級 Cadence 不會弄丟），寫完比對 md5。
2. 在 `<Cadence安裝>\tools\capture\tclscripts\capAutoLoad\` 寫一個 `capbridgeInit.tcl`，內容只有一行 `catch { source {...capbridge.tcl} }`，寫完讀回來驗證。
3. 之後每次啟動 Capture 都會自動載入 bridge。

移除就是 `orcad_page_tool.exe uninstall`，兩個東西都會清掉。先看過這幾點：

- 裝了不只一個 Cadence 版本時，`uninstall --root <其中一個>` 只移除那一套的 shim。偵測得到別的 shim 還在用共用的 payload 時會保留它，不然另一個版本的 shim 下次啟動就會安靜地什麼都不做。
- `--root` 是空白（例如批次檔的變數沒有設值），或不是有效的路徑（含有 `<`、`>`、`"`、`|`、`?`、`*`、控制字元，或磁碟機代號以外的冒號；磁碟機代號只認一個英文字母加冒號，開頭的 `\\?\` 不算在內）時直接拒絕（exit 2），什麼都不移除。要移除偵測到的每一套，就不要加 `--root`。
- 只看得到自動探索範圍內的安裝，以及正在執行的 Capture。裝在別的磁碟、又沒在執行的那一套偵測不到：其他的 shim 都移除之後，它還在用的 payload 會一併刪除，之後它的 bridge 不會起來，也沒有錯誤訊息。遇到時對那一套重跑 `install --root <那一套>`。
- payload 資料夾是整個刪除，連同裡面的其他檔案與唯讀檔，不要把自己的東西放在那裡。確定資料夾不在了才會列為已移除；沒有刪掉，或沒有刪乾淨時會印警告，結束碼仍是 0。刪的時候不會穿過 junction 或 symbolic link，只刪連結本身，連結指到的地方一個檔案都不動。
- 環境變數 `LOCALAPPDATA` 沒有設定、空白，或不是絕對路徑時，確認不了 payload 資料夾在哪裡，所以不刪它，只印出原因。自動探索得到的 shim 照舊移除；`--root` 指到探索範圍外的那一套時，認不出 shim 是自己的，會保留，先把 `LOCALAPPDATA` 設回來再執行。
- `--root` 指的安裝不在自動探索的範圍裡（例如 `prune --root` 裝在別的磁碟）也會直接處理：只刪位元組跟本工具這一版會寫的完全相同的 shim，其他的留著並說明；共用的 payload 在這種情況一律保留（無法確認別處還有沒有 shim 在用它）。
- 給了 `--root` 時，它本身或底下的各層（含 shim 本身）是 junction 或符號連結就拒絕（exit 2），不刪任何東西。`--root` 的上層資料夾不檢查。

shim 寫在共用的 Cadence 安裝目錄，內容卻指向安裝者自己的 `%LOCALAPPDATA%`。別的帳號（包括系統管理員）啟動這套 Capture 時也會去載入那個檔：讀不到，bridge 就不會起來；讀得到，就等於用他自己的權限執行安裝者隨時能改的 Tcl。所以**請用實際執行 Capture 的那個帳號安裝**，共用電腦不要裝常駐。

payload 路徑含有 `{` 或 `}` 時會壞掉 shim 的 Tcl，這種情況 install 直接拒絕，而且不寫任何檔案。

### 裝完之後的驗證

裝好之後，`install` 會確認 bridge 真的有回應。沒有 Capture 在跑時，它會啟動剛裝好的那一套，等 bridge 回應，然後讓 Capture 留著。

已經有 Capture 在跑時，shim 要下次啟動才生效，所以得先關掉它再重開。只有整台機器正好只有一個 `Capture.exe` 在跑、它在你這個登入工作階段、執行檔又確定是這次安裝的這一套，才會問你要不要現在關（`--yes` 不問，直接關）。只送一次溫和關閉，不會強制。

下面這些情況一律不關任何 Capture，只印出原因，請你自行重開 Capture 再用 `check` 驗證。這時 shim 已經裝好，結束碼是 0：

- 有兩個以上的 `Capture.exe` 在跑。別的登入工作階段的、路徑不同的同名程式都算。
- 列不出行程、讀不到那個 Capture 的執行檔路徑，或它在別的登入工作階段。
- 它不是這次安裝的這一套。
- 你回答 yes 之後，它已經結束，或又多開了別的 Capture。

送出關閉之後它沒有關掉（例如跳出存檔問句）也一樣，留給你處理。

重開之後還要確認持有 9925 的就是這次的 Capture，才會說安裝完成。查不到持有者，或持有者是別的行程時，一樣請你用 `check` 驗證，結束碼 0。`check` 只看 9925 有沒有回應，不分辨是誰回應的，所以先關掉其他 Capture，也確認沒有別的程式占用 9925。`netstat` 的狀態欄被 Windows 翻譯成別的語言（不是 `LISTENING`）時一律查不到。

### port 對這台機器上的所有帳號開放

bridge 會讓 Capture 在 `127.0.0.1:9925` 開一個沒有身分驗證的 port，安裝前要先知道這一點。它只綁 loopback，別台機器連不到；但這台機器上的任何帳號、任何程式都連得到，不只是你自己的程式，同一台電腦上其他登入的使用者、服務底下跑的程式也一樣。連上的程式可以在 Capture 裡以你的身分執行任意 Tcl，包含讀寫你的檔案、關掉有未存檔內容的 Capture。

所以共用電腦或多人登入的機器（例如遠端桌面主機、實驗室的共用工作站）不要裝常駐。多人登入的主機用 `prune --root <那一套> --ephemeral`（見這一節的最後）；只有你在用的時候可以改用：

```bat
orcad_page_tool.exe install --once
```

那只會印出一行指令，你在需要時貼進 Capture 的 Command Window（`View > Toolbar > Command Window`），關掉 Capture 就沒了，port 只在這段期間開著。貼好之後再跑 `prune`，本程式看到 bridge 已經有回應，就不會自己去安裝。

`--once` 印的是 **exe／DLL 同一個資料夾裡**的 `capbridge.tcl`，不會往上層資料夾或目前資料夾去找。那個檔不在就報錯（exit 2），不會退而求其次拿別處的檔案。

要注意 `--commit --save` 最後的重開驗收會關掉 Capture 再重開一個，機器上沒有 shim 時新開的那個就沒有 bridge，等 180 秒後會報錯。這時存檔已經完成，備份也照樣在，自己開設計確認刪頁結果即可。

不給 `--root` 時，指令會送給當時持有 9925 的那個程式，不會先確認它是不是你這個登入工作階段的 Capture。9925 由別人的 Capture 持有時，刪頁指令就會送到那一個。多人登入的主機請先存好並關掉自己的 Capture，直接用 `prune --root <那一套> --ephemeral`。`install --once` 貼進去的 bridge 不能搭配 `--root`：那一套沒有常駐 shim，會被拒絕。

### 不是只有 `install` 會安裝

bridge 沒有回應，而且整台機器上**完全沒有任何 shim** 時（`check` 的每一套都顯示「未安裝」），`prune` 的 dry run、`prune --commit`，以及 DLL 的 `PageTool.Scan`／`PageTool.Prune`／`PageTool.EnsureBridge` 都會先自動做一次 `install`，而且不會問你 yes。多套安裝而挑不出是哪一套，或一套都找不到時會拒絕，不安裝。寫入之前會先印出說明：會裝什麼、之後每次啟動 Capture 都會開沒有身分驗證的 9925 port、不想裝時改用哪些做法。印完就直接寫入，不會停下來等你；裝好之後再印出 shim 的路徑與移除用的指令。之後就跟手動 `install` 一樣，每次啟動 Capture 都會開 9925 port。dry run 不會改你的設計，但這一步會在 Cadence 安裝樹寫進 shim、在 `%LOCALAPPDATA%\OrcadPageTool\` 放一份 payload。

不想被自動裝，就先用 `install --once` 把 bridge 開起來再跑。機器上已經有 shim（不管是不是本工具裝的）時不會再裝。

`prune --root` 的規則不一樣：只看 `--root` 那一套，其他安裝有沒有 shim 都不管。那一套沒有 shim、也沒有 Capture 在跑時，就只對它自動安裝（同樣不會問 yes，寫入之前先印說明），shim 用「新建檔案」的方式寫入，檔案已經存在就失敗，不覆蓋也不改名備份。詳見下方「多個 Cadence 版本」。

### 它怎麼分辨 shim 是不是自己的

`capbridgeInit.tcl` 這個檔名很可能已經被別的工具佔用。安裝器會先讀檔判斷是不是自己寫的，不是自己的就拒絕，並告訴你路徑。真的要取代要加 `--force`，而且是改名備份，不刪除。

判斷依據是檔案裡有沒有 `ORCAD_PAGE_TOOL_SHIM_V1` 這個標記，Python 版與 VB 版寫出的 shim 位元組相同，所以任一版裝的，另一版都當成自己的。這個判斷只看標記，不看是誰裝的：帶有標記的 shim，包括別的帳號裝的、你手動改過的，`install` 會直接覆寫、`uninstall` 會直接刪除，都不留備份。

`prune --root` 用更嚴格的判斷：shim 的位元組必須跟本工具這一版、這個帳號會寫出的內容完全相同（指向自己的 `%LOCALAPPDATA%\OrcadPageTool\capbridge.tcl`）才算自己的。含有標記但載入別的 payload、或多了任何一行，都當成別人的，直接拒絕（exit 2），不啟動 Capture，也不覆蓋它。

`prune --root --ephemeral` 完全不寫 `capbridgeInit.tcl`，只依「用完即棄」那一節的分類表決定能不能用：別的工具寫的 shim 一律拒絕（exit 2），不使用也不覆蓋；它唯一會刪的，是與你這個帳號的 shim 逐位元組相同的那一個（你這個帳號用本工具裝的常駐 shim，不論哪一版裝的，內容相同就算）。移除後要再用常駐的方式，就重跑一次 `install`。

### 多個 Cadence 版本

裝錯版本的症狀很難認，Capture 開得起來、看起來完全正常，bridge 卻永遠不回應。所以不給 `--root` 時，先看有沒有 Capture 在執行：有的話就用它那一套，這是唯一可靠的判斷依據。

沒有 Capture 在執行、bridge 也沒有回應、機器上又有多套安裝時，看下表：

| 這些安裝裡的 shim | `install` | `netlist` | `prune`、`PageTool.Scan` |
|---|---|---|---|
| 只有一套有本工具的 shim | 用那一套 | 用那一套 | 用那一套 |
| 多套有本工具的 shim | 拒絕，列出 `--root` 選項 | 拒絕，列出 `--root` 選項 | **不拒絕**，啟動路徑排序最後的那一套 |
| 沒有本工具的 shim，只有一套有別人的 | 拒絕，列出 `--root` 選項 | 用那一套 | 用那一套 |
| 沒有本工具的 shim，多套有別人的 | 拒絕，列出 `--root` 選項 | 拒絕，列出 `--root` 選項 | 報錯，說還沒安裝 bridge |
| 都沒有 shim | 拒絕，列出 `--root` 選項 | 拒絕，列出 `--root` 選項 | 拒絕（會先嘗試安裝，停在 `install` 的拒絕） |

要確定用哪一套，請一律加 `--root`。

裝在掃描範圍外（不在 `C:\Cadence\*` 或 `D:\Cadence\Cadence_SPB_*`）也沒關係，`--root` 直接指定就會用你給的路徑，不需要先被自動探索找到。

「正在執行的 Capture」只算同一個 Windows 工作階段（你自己這次登入）裡、執行檔路徑以 `\tools\bin\Capture.exe` 結尾的行程。別的使用者開的 Capture、或名字剛好叫 Capture.exe 的其他程式，都不會被接上或關閉；指令送到哪裡是另一回事，見「port 對這台機器上的所有帳號開放」。`install` 的驗證另外算，見「裝完之後的驗證」。

#### `prune --root`：指定只用其中一套

`prune` 加上 `--root <安裝根目錄>`（含 `tools\bin\Capture.exe` 的那一層）之後，dry run 與 `--commit` 都只用那一套的 Capture，`--netlist` 的 pstswp 也取自那一套，`--save` 的重開驗收一樣只重開那一套的 `Capture.exe`。

在備份、安裝 shim、啟動 Capture 之前會先檢查下面這些，有一條不符就結束碼 2，什麼都不寫、什麼都不啟動，`--commit` 也不會留下 `_backup_*.DSN`：

- `--root` 存在，而且底下有 `tools\bin\Capture.exe`。
- `--root` 本身、`tools`、`tools\bin`、`tools\bin\Capture.exe`、`tools\bin\pstswp.exe`、`tools\capture`、`tclscripts`、`capAutoLoad`，以及已經存在的 `capbridgeInit.tcl`，都不是 junction 或符號連結（reparse point）。讀不到屬性也算不符。這是為了避免 shim 經由連結寫到別的地方、或執行到連結指向的程式。`--netlist` 執行 pstswp 之前會再檢查一次。
- 只算這個 Windows 工作階段裡、執行檔路徑以 `\tools\bin\Capture.exe` 結尾的 Capture。列不出行程、讀不到某個 Capture 的工作階段，或這個工作階段裡有讀不到執行檔路徑的 Capture.exe，都直接拒絕，不猜。
- 已經有 Capture 在跑時，每一個的執行檔都必須正好是 `<--root>\tools\bin\Capture.exe`（正規化之後比對，不分大小寫）。有任何一個不是、或取不到它的執行檔路徑，就拒絕，訊息會列出兩邊的路徑。全都屬於 `--root` 時，`--root` 的 shim 還必須是本工具的（嚴格判斷），才照原本的方式接上；沒有 shim 或是別人的都拒絕，因為認不出那個 Capture 的 bridge 是誰載入的。
- 沒有 Capture 在跑時：9925 已經有東西在回應就拒絕，因為認不出對方是誰。接著看 `--root` 的 shim：沒有就只對它安裝；是本工具的（嚴格判斷）就直接用；別人的就拒絕。每一次啟動 Capture 之前（含 `--save` 的重開）都會再確認一次 shim 是本工具的。
- 需要安裝 shim 時，`--root` 底下要有 `capAutoLoad` 資料夾，payload 的路徑也不能有大括號。

通過上面的檢查之後才備份、安裝、啟動。安裝時的檔案錯誤（權限不足、位置被資料夾佔住等）與啟動 Capture 失敗也是結束碼 2，但這時備份已經建立（`--commit` 而且沒有加 `--no-backup` 時），shim 也可能已經裝好，不需要就用 `uninstall --root <那一套>` 移除。

接上或啟動 Capture 之後、送出任何指令（探測 bridge 用的 `expr {1+1}` 除外）之前，還要確認 bridge 的對端：持有 9925 的行程必須就是這次接上或啟動的那個 Capture，而且它的執行檔正好是 `<--root>\tools\bin\Capture.exe`。不符合就結束碼 2，不送出刪頁、存檔或任何其他指令；取不到執行檔路徑也一樣拒絕，不會退回自動選版。確認過之後，**每一次**送出指令之前都會再查一次持有者還是同一個 PID，換人就停（結束碼 2）。`--save` 的重開驗收也會重新做一次這整套確認。

`--root` 的拒絕訊息不印 netlist 的重跑指令。netlist 失敗時印的重跑指令則一定帶這次選中的 `--root`。

每一套用 `prune --root` 跑過之後都會留下自己的 shim，不會自動清掉；不需要了就用 `uninstall --root <那一套>` 移除。不想留，改用下一節的 `--ephemeral`。

### 用完即棄（`--ephemeral`）

`prune --root <安裝根目錄> --ephemeral`（1.3.0）不在 Cadence 放常駐 shim。每次啟動 Capture 之前（含 `--save` 的重開），只在那一套的 `capAutoLoad` 寫一個只用一次的檔 `orcad_page_tool_once_<16 位十六進位>.tcl`，bridge 一回應就刪掉。

它還是會動到下面這些東西，dry run 也一樣，之後的步驟失敗也不會還原：

- 把 payload 寫進 `%LOCALAPPDATA%\OrcadPageTool\`，跑完不刪。
- 移除你這個帳號先前在那一套留下的常駐 shim，以及自己留下、已經過期的一次性檔。
- 要移除的檔刪不掉時（例如 shim 是唯讀檔）只印警告，照常往下跑。常駐 shim 還在的話，之後每次啟動 Capture 仍會開 9925。
- `capAutoLoad` 裡別的工具放的 `.tcl` 只檢查擁有者與檔案類型，不看內容。它自己會開 bridge 的話，之後啟動 Capture 照樣會開 9925。
- 執行期間 9925 一樣開著，同樣沒有身分驗證。加了 `--keep-open`，或 Capture 沒有關掉時，會開到你關掉 Capture 為止。

```bat
orcad_page_tool.exe prune "D:\work\design.DSN" --pattern "^KEEP_" --commit --save --netlist --root "C:\Cadence\SPB_17.2" --ephemeral
```

- 一定要搭配 `--root`，沒有就結束碼 2。
- 只用自己啟動的 Capture。這個工作階段已經有 Capture 在跑就拒絕（結束碼 2），不接上它、不寫任何檔案。先把 Capture 關掉再跑。
- 不執行 install，不寫 `capbridgeInit.tcl`。payload 照舊安裝並核對 md5 到 `%LOCALAPPDATA%\OrcadPageTool\capbridge.tcl`，這個路徑必須是 ASCII。
- 上一節 `--root` 的入口檢查（路徑、reparse point、行程清單、9925 已有回應）全部照做，`--save` 的重開也重新做一遍，並寫一個新的一次性檔。

**一次性檔做什麼**

檔名的 16 位十六進位數字取自密碼學等級的亂數。內容是 ASCII、CRLF，第一行是標記 `# ORCAD_PAGE_TOOL_ONCE_V1`，第二行寫入這次的值：到期時間（Unix 秒，寫檔時間加 600 秒）、檔名、`USERDOMAIN\USERNAME`、`LOCALAPPDATA`。全部包在 `catch` 裡，出錯也不會擋住 Capture 啟動。Capture 載入它時依序：

1. 比對使用者、`LOCALAPPDATA` 與到期時間。有一項不符或已經過期，就什麼都不做，也不刪除。別的帳號啟動同一套 Capture 時，就算載入它也不會發生任何事。
2. 刪除自己：只有 `[info script]` 的檔名正好是寫在裡面的那一個、所在資料夾叫 `capAutoLoad` 時才刪。被別的腳本用 `eval` 或 `uplevel` 包起來執行時，不刪任何檔。
3. `::ccb` 的 bridge 還沒在聽，才載入本工具的 payload。同一套裡別的 autoload 檔已經先把 bridge 開起來，就不再載入。
4. 把結果記在 `::orcad_page_tool_once`：nonce、自刪結果、bridge 是不是別人先開的、有沒有載入 payload、當時 `::ccb` 程式的指紋。本工具接上之後經由 bridge 讀回來印出。

**本工具這一側做的事**

- 用「新建檔案」的方式寫一次性檔，已經存在就失敗。建好之後經由檔案 handle 確認它不是 junction 或符號連結，而且實際位置就在 `capAutoLoad` 裡；不是的話不寫內容、不啟動 Capture。
- bridge 回應之後立刻刪掉一次性檔，所有結束的路徑上都會再刪一次。刪不掉時印出路徑與警告，結束碼不變；那個檔到期後也會失效。
- 確認持有 9925 的是這次啟動的 Capture（同 `--root` 的對端綁定），而且它只在 `127.0.0.1:9925` 聽，沒有別的位址。不符就結束碼 2，不送出任何指令。
- 經由 bridge 重新載入本工具自己的 payload（先比對 md5），讓接下來執行的一定是本工具的伺服器程式，再確認 `::ccb::version` 是 `wire protocol v2`，不是就結束碼 2。這只是相容性檢查，不是身分證明；身分靠的是上一條的行程綁定。
- 輸出多一行 `once: present_at_delete=… once.loaded=… once.nonce=… once.selfdelete=… once.foreign_first=… once.sourced=… once.fp_at_load=… fp_now=… listener=… version=…`，記錄這次的情形。讀不到這次的 nonce 時另外印一行警告。
- `fp_at_load`、`fp_now` 只供診斷。Capture 17.x 裡 `info body` 對 `::ccb` 的程序一律回傳空字串（17.2、Tcl 8.6.0 實測），而別處來的同名 payload 程序名稱與參數又可能完全相同，所以這兩個值只反映程序個數（例如 `17/0`），分不出是哪一方的程式。載入順序看 `foreign_first` 與 `sourced`；「之後跑的是本工具的伺服器程式」靠的是重新載入加上 version 檢查，不靠指紋。
- bridge 回應之後的檢查（對端綁定、listener、讀回 once、重新載入、version）失敗時，結束碼照樣是 2，原本的錯誤先印，接著溫和關閉這次啟動的那一個 Capture（只送關閉、有時間上限、等行程真的結束，其他 Capture 一律不碰）。關不掉就印出它的 PID，說明 127.0.0.1:9925 可能還開著，下次執行前要先關掉它。bridge 一直沒回應（例如跳出授權對話框）或按了 Ctrl+C 時不關，照舊留給你處理。
- 開始前清掉同一個 `capAutoLoad` 裡自己留下、已經過期的一次性檔（例如上次執行中途被終止）。全部條件都符合才刪：檔名完全符合、一般檔、擁有者是你、第二行的使用者是你、已經過期。其他的一律不動。

**`capbridgeInit.tcl` 已經存在時**

| 那個檔是 | `--ephemeral` 怎麼處理 |
|---|---|
| 沒有 | 繼續 |
| 本工具寫的，位元組跟你這個帳號會寫的完全相同 | 繼續，並把它移除，輸出寫一行。這是你這個帳號用本工具裝的常駐 shim（不論哪一版裝的，內容相同就算），移除後 Capture 不再常駐開 9925，要再用常駐的方式就重跑一次 `install`。payload 資料夾保留 |
| 帶本工具的標記，但內容跟你這個帳號會寫的不同（例如載入別的帳號或別的位置的 payload，或被改過） | 拒絕（結束碼 2） |
| 其他（別的工具寫的 shim，例如本專案 MCP server 用的 `capbridgeInit.tcl`，不論它載入什麼） | 拒絕（結束碼 2），訊息寫出檔名與「不在相容清單上」 |
| 讀不到、是資料夾、junction 或符號連結 | 拒絕（結束碼 2） |

**`capAutoLoad` 的其他檢查**

- 裡面每一個 `*.tcl` 都必須是一般檔，擁有者是你、Administrators、SYSTEM 或 TrustedInstaller，不然拒絕。Capture 啟動時會執行這裡所有的 `.tcl`，別的帳號放的檔不該跟著本工具啟動的 Capture 一起跑。
- `capAutoLoad` 要可寫，寫不進一次性檔就結束碼 2。Users、Authenticated Users 或 Everyone 也能寫入時，輸出會印一行醒目的警告，但照常執行：同一台電腦的其他帳號能在這裡放 Tcl，任何人下次啟動這套 Capture 都會執行它，建議請 IT 收回一般使用者的寫入權。

**已知事項**

- 會輪詢 9925 的其他程式開著時，可能連上本工具啟動的 Capture。跑 `--ephemeral` 之前請先關掉它們。
- 一般使用者可寫 `capAutoLoad` 時會出現上面的警告，這是多人共用的電腦上常見的設定。
- 被強制終止時一次性檔可能留下來。它 10 分鐘後自動失效，下次執行時會清掉；在那之前你自己啟動這套 Capture，它會照常載入 bridge（只對你這個帳號），然後刪掉自己。

### 已知限制：自動探索相信 Cadence 資料夾

自動探索會掃 `C:\Cadence\*` 與 `D:\Cadence\Cadence_SPB_*`，只要底下有 `tools\bin\Capture.exe` 就當成一套安裝，不檢查是誰放的。如果這些資料夾其他帳號也能寫入，別人就能放一套假的安裝進去，在 Capture 沒有執行時被挑中：`install` 會把 shim 寫到那裡，`prune` 會啟動那裡的 `Capture.exe`，`netlist` 會執行那裡的 `pstswp.exe`。

直接建在磁碟根目錄底下的資料夾，Windows 常給 `NT AUTHORITY\Authenticated Users` 修改權限，也就是任何登入的帳號都能改。可以用 `icacls C:\Cadence` 查自己的機器，輸出裡有 `Authenticated Users:(M)` 就是這種情況。

共用的機器上：

- 先開啟你平常用的 Capture 再跑本工具。正在執行的 Capture 一定優先，不會去挑資料夾裡的其他安裝。跑完會把它關掉，要留著就加 `--keep-open`。
- `install`、`netlist`、`prune` 都用 `--root` 明確指定安裝根目錄。`--root` 只決定用哪一套，不檢查那一套是誰放的；要確認那個資料夾只有管理員能寫入。

## 安全設計

| 保護 | 說明 |
|---|---|
| 預設 dry run | 不加 `--commit` 不會刪頁也不會存檔，設計不會被改。例外是機器上完全沒有 shim 時，dry run 也會先自動安裝 bridge（見上方「不是只有 `install` 會安裝」） |
| 自動備份 | `--commit` 前複製一份並比對 md5，不符就中止（`--no-backup` 可跳過，不建議） |
| 收尾關閉 Capture | 完整流程是 刪除 → 存檔 → 重開驗證 → 關閉 Capture。收尾只關本工具用的那一個，而且只溫和關（送 WM_CLOSE，不強制）。要留著用 `--keep-open` |
| 不自動存檔 | 沒有 `--save` 就只改記憶體。崩潰等於自動 rollback，磁碟檔完全不受影響 |
| pattern 必填 | `--pattern` 沒有預設值，沒給或給空字串都在備份、安裝與啟動 Capture 之前拒絕（exit 2），不會拿一個你沒指定的規則去刪頁 |
| pattern 空集合保護 | pattern 一頁都沒比中就拒絕執行，避免整份設計被清空 |
| 路徑與 pattern 先檢查 | DSN 路徑含 `{` 或 `}`、pattern 不合格（見「三分鐘上手」），都在連上 bridge 之前拒絕：不留備份、不裝 shim、不啟動 Capture |
| 讀不到就中止 | 頁名、零件數、wire 數或頁面視窗的狀態，只要有一項讀不到就中止，一頁都不刪；刪頁的結果讀不到時算失敗，不存檔（見下方「讀不到資料就中止」） |
| view 檢查 | 先關掉頁面視窗，有一個關不掉就拒絕刪除。同一個 Capture 裡其他設計的頁面視窗也會被關（見下方坑二） |
| 指名綁定設計 | 所有操作都用路徑指名去 session 裡找那份設計，不用「現在剛好 active 的那個」 |
| 存檔前再確認 | 存檔前重新確認目標設計還在，不在就拒絕存 |
| 存檔後確認檔案真的變了 | `SaveDesign` 回 OK 但磁碟 md5 沒變就直接報錯。能確定的只有這個檔案沒有變；可能存到別的地方或別的設計去了 |
| 逐頁驗收 | 比對刪除前後保留下來的每一頁：頁名、零件數與 wire 數都要相同，不是只數頁數。不同 schematic 的同名頁分開核對；要保留的頁在同一個 schematic 裡頁名重複時無法逐頁核對，會在刪頁之前中止，並列出是哪幾頁 |
| 存檔後重讀驗收 | 存完自動重開 Capture 從磁碟重讀再比一次。「存檔回報 OK」不算驗收。Capture 沒關掉、或無法確認 bridge 屬於它時不重開，結束碼 1（見下方「已存檔，但沒有從磁碟驗收」） |
| 存檔問句不自動回答 | 靠幾個已知的英文字串辨識，認出來就不按。其他單鈕框一律按掉，Select Project Type 找不到 Schematic 選項時仍會按 OK（見下方「對話框自動駕駛怎麼決定要不要按」） |
| 只關本工具用的那一個 Capture | 關閉時指名一個 PID，不用 `taskkill /IM`，你另外開著的 Capture 不會被一起關掉。你原本就開著、被本工具接上的那一個只會溫和關閉，不會強制結束（見下方「關閉 Capture 的規則」） |
| 多個 Capture 就拒絕 | 同時有多個 Capture 在跑，又查不出 9925 的持有者時直接拒絕，不亂挑。查不到持有者而只有一個 Capture 時會直接用它，存檔後要關它之前會再查一次，還是查不到就不關。要嚴格核對請用 `--root` |
| 綁定行程不綁 PID | 對話框自動駕駛、關閉與強制關閉之前，先握住目標行程的 handle，再確認它還是本工作階段的 Capture，確認過才動手；握住之後 PID 不會被別的行程重用。目標一結束，自動駕駛就停手，不會按到別的程式的框 |
| 系統工具用完整路徑 | `netstat`、`taskkill` 一律從 Windows 系統資料夾（`GetSystemDirectory`）以完整路徑啟動，放在目前資料夾的同名程式不會被執行 |
| bridge 回應有上限 | 整個往返有一個總期限，回應超過 64 MB 就中止，格式不對就報錯，不會卡住也不會吃光記憶體 |
| dry run 不建立 `.opj` | 不加 `--commit` 時 `Select Project Type` 一律按 Cancel，不會在你的資料夾生出 `.opj`。Capture 開啟設計時自己會建 `.DSNlck`，當掉時可能留下 |
| netlist 在暫存複本上跑 | pstswp 每次執行都會回寫 DSN、覆寫 `_0.DBK`；`--netlist` 一律先複製一份同檔名的暫存複本再跑，跑完驗證來源 DSN 的 md5 沒變 |
| netlist 只在驗收 PASS 後才跑 | `--netlist` 只在「存檔並重開 Capture 從磁碟重讀驗收 PASS」之後才啟動；沒刪頁、或驗收沒過，都不會產生 netlist |
| `prune --root` 只用選中的一套 | dry run、`--commit`、`--save` 的重開與 `--netlist` 的 pstswp 都只用 `--root` 那一套；有 Capture 屬於別套在跑就拒絕，不會改用它 |
| `--root` 先檢查再動手 | `--root` 不存在、沒有 `tools\bin\Capture.exe`、它本身或底下的各層有 junction 或符號連結、或已有別人的 shim，都在備份、安裝、啟動之前拒絕（exit 2）。連結的檢查只用在 `prune --root` 與 `uninstall --root`，而且不看 `--root` 的上層資料夾；`install` 完全不檢查，路徑經過連結時 shim 會寫到連結指向的地方 |
| `--root` 的 shim 嚴格判定 | 位元組要跟本工具這一版會寫的完全相同才算自己的；含標記但載入別的 payload 也算別人的。新裝的 shim 用新建檔案的方式寫入，已存在就失敗，不覆蓋 |
| `--root` 的對端綁定 | 送出任何指令之前，確認持有 9925 的就是這次接上或啟動的 Capture，而且它的執行檔正好是 `<--root>\tools\bin\Capture.exe`；之後每一次送出前都再確認持有者沒換人，`--save` 重開後重新綁定。不符就拒絕，取不到執行檔路徑、列不出行程也拒絕 |
| `--ephemeral` 不留常駐檔 | 不寫 `capbridgeInit.tcl`；每次啟動前寫一個一次性檔，bridge 回應後立刻刪除，所有結束路徑再刪一次。一次性檔只對你這個帳號、10 分鐘內有效；檔名與所在的資料夾都相符時才會自刪，不相符（例如被複製或改名）仍會載入 payload、開出 port |
| `--ephemeral` 只用自己啟動的 Capture | 有 Capture 在跑就拒絕，不接上；`--save` 重開也重新走完整的檢查並寫新的一次性檔 |
| `--ephemeral` 的相容清單 | 外來的 `capbridgeInit.tcl` 一律拒絕，只接受內容與你這個帳號的 shim 逐位元組相同的；`capAutoLoad` 裡每個 `.tcl` 的擁有者要是你或系統帳號；一般使用者可寫時警告 |
| `--ephemeral` 接上之後 | listener 必須正好是 `127.0.0.1:9925`；重新載入本工具的 payload，再確認 version 是 v2 |
| `--ephemeral` 的殘留清理 | 只刪檔名、一般檔、擁有者、內容裡的使用者、期限全部符合的一次性檔 |

表裡「指名綁定設計」那三條來自一次實際踩到的狀況。Capture 崩潰後重開會非同步地把先前開過的設計一起載回來，那些設計可能在你開完目標檔之後才變成 active。踩到的時候，刪除做在正確的設計上、記憶體驗收也過了，然後 `SaveDesign` 回 `OK=1`，而目標檔一個位元組都沒被寫到。

要退回原狀，用程式做的 `*_backup_日期時間.DSN`。Capture 自己在存檔時也會產生 `*_0.DBK`；本工具不檢查它是不是這次產生的，要用之前先看修改時間。

### 讀不到資料就中止

刪頁前要先走過每一個 schematic、每一頁、每一個零件與 wire。頁名或 schematic 名稱讀不到或是空的、走訪中途失敗、零件數或 wire 數讀不到、查不出有沒有頁面視窗開著，都會中止，一頁都不刪。

刪頁指令送出之後、存檔指令送出之前也一樣，下面任何一種失敗都會中止，不存檔：刪頁沒有回應、出錯或結果讀不到（讀不到算刪除失敗，後面的頁照樣會刪完）、刪完重新掃描時讀不到、逐頁驗收不過、存檔前確認 active design 不過，或存檔前讀不到磁碟上的檔案。這時磁碟上的設計沒有變，但 Capture 記憶體裡的可能已經少了一些頁。錯誤訊息會寫出是哪一份設計，並提醒：

- 這一份不要存檔。Capture 關閉時問到它就選否；它在執行之前還沒存檔的修改也會一起放棄。
- 同一個 Capture 裡的其他設計照你自己的需要存檔，不要跟著選否。分不出問的是哪一份就先按取消，把其他設計存好再關。
- 再執行一次之前，要先關掉這個 Capture（這一份不存檔）。不關就重跑，本工具會接上同一個 Capture，把已經少了頁的內容當成原本的設計，驗收照樣會通過。

沒有加 `--keep-open` 時，本工具失敗後照樣會要求關閉一次 Capture，存檔問句可能比這段訊息先出現。

「走完了」和「中途失敗」要靠代碼分辨：Capture 17.2 正常走完一份清單時，狀態也會回報失敗，代碼是 1022。本工具只把狀態正常或代碼 1022 當成走完，讀不到代碼時改看訊息文字。1022 只在 17.2 量過；別的版本若用別的代碼，會在這裡中止，不會誤刪。

### 關閉 Capture 的規則

完整流程是：

```
刪除 → 存檔 → 重開 Capture 從磁碟重讀驗證 → 關閉 Capture
```

中間最多關兩次 Capture：重開驗收之前一次，全部做完的收尾一次。兩次都只關**本工具正在用的那一個**，不會去動你另外開著的 Capture。但它接上的如果就是你原本開著的那一個，那一個也會被關，命令列的 dry run 跑完也一樣。加 `--keep-open` 就不做收尾；重開驗收那一次還是要關。

| 關的是哪一個 | 重開驗收之前 | 收尾 |
|---|---|---|
| 本工具這次自己啟動的 | 先溫和關閉，連同它的子行程（`taskkill /T`）。20 秒後還沒結束才強制（`taskkill /T /F`） | 只溫和關閉一次，不強制，不動子行程 |
| 你原本就開著的，或分不出是誰開的 | 只溫和關閉一次，不強制，不動子行程 | 同左 |

溫和關閉（送 WM_CLOSE）最多等 30 秒。跳出認得出來的存檔問句、查不出有沒有存檔問句，或查不出行程是不是還在執行時，一律不強制。認得出來的存檔問句本工具不自動回答，所以這時它會放棄關閉，把 Capture 留給你處理並在輸出裡說明。接上既有的 Capture 而另有設計沒存檔的情況，2026-12-23、12-24 在 17.2 用測試設計驗過，這一版和 Python 版行為相同。

只有確定那個行程真的結束，才算關掉。重開之前也只刪這次才出現的 `.DSNlck`，開始前就在的鎖檔不動。

### 強制關閉的風險

強制結束只會用在本工具自己啟動的那一個 Capture，正常情況下裡面只有它剛存好的設計，不會丟東西。但是從那個 Capture 開出來的子程式會一起被結束，認不出來的存檔問句也擋不住它。所以執行期間不要在它開的 Capture 裡做別的事，也不要從那裡開別的程式。

### 已存檔，但沒有從磁碟驗收

`--commit --save` 存檔之後，下面兩種情況不會重開驗收，也不拋例外。輸出會寫「已存檔，尚未從磁碟驗收」，結束碼 1，`rep.Saved` 與 `rep.VerifySkipped` 都是 `True`，也不會產生 netlist：

- Capture 沒有關掉，或無法確認它已經結束。最常見的是你原本就開著的 Capture 裡還有別的設計沒存檔，跳出了存檔問句。
- 無法確認 9925 屬於這次的 Capture：查不到持有者，或持有者是別的行程。不給 `--root` 時，`netstat` 或行程清單失敗、逾時，或 `netstat` 的狀態欄被 Windows 翻譯成別的語言（不是 `LISTENING`），都會變成這樣。這時不關閉任何 Capture。

這時設計已經寫進磁碟，只是還沒有從磁碟重讀確認。先處理 Capture 裡其他沒存檔的設計，自己關掉它，再用同一個 pattern 跑一次 dry run，確認磁碟上的頁是對的。最省事的做法是跑 `--commit --save` 之前先關掉所有 Capture，讓本工具自己開一個。

Capture 已經關掉、但重開失敗時不一樣：bridge 沒有回應、重開時的檢查不過，或重讀失敗，都會拋 `BridgeException`（Capture 端的 Tcl 出錯時是 `CaptureException`），命令列結束碼 2，也不會產生 netlist。這時磁碟上的檔案一樣已經寫入，只是沒有驗收；確認的方法同上。

### 存檔指令送出之後才失敗

存檔指令送出之後逾時、連線中斷、回應讀不懂，或存檔後讀不到磁碟上的檔案，都拋 `BridgeException`（Capture 端的 Tcl 出錯時是 `CaptureException`），命令列結束碼 2。這時不知道 Capture 有沒有寫完，磁碟上的檔案可能已經改寫，訊息會附上備份的位置（用了 `--no-backup` 就說明沒有備份）。先跟備份比對，再決定怎麼處理。

存檔指令送出之後、確認存好之前按 Ctrl+C 也一樣：結束碼是 130，最後會印出「存檔指令可能已經送出」與備份的位置。刪頁送出之後、存檔送出之前按 Ctrl+C，印的是「讀不到資料就中止」那一節的提醒；沒有加 `--save`、記憶體驗收已經通過之後才按的，只印一般的中斷說明。

刪頁送出之後、確認存好之前已經失敗，收尾時才按 Ctrl+C，原本的錯誤與提醒照樣會印出來。其他時候的失敗（刪頁送出之前，或已經存好、正在重開驗收）在收尾時按 Ctrl+C，只印一般的中斷說明，不會印出原本的錯誤。有沒有存好，看前面的輸出有沒有「已存檔」那一行。

### 剛關掉 Capture 就用 `--root` 跑

Capture 在結束途中會先讀不到執行檔路徑，設計越大，結束得越久。這時馬上用 `--root` 跑，會以下面的訊息中止（結束碼 2）：

```
這個工作階段有一個 Capture.exe（PID …）讀不到執行檔路徑，無法確認它屬於哪一套。
```

等工作管理員裡看不到 `Capture.exe` 再跑一次即可。本工具自己關閉 Capture 時會等行程真的結束才往下走。

### Capture 17.4 的已知事項

- `--save` 重開時，Capture 有時不會準時結束。本工具自己啟動的那一個 20 秒後會被強制關掉，重開後會跳「未正常關閉」與 ORCAP-1680 復原提示，本工具一律回答「否」，不寫回磁碟，驗收照常進行。你原本就開著的那一個不會被強制，結果是「已存檔，但沒有從磁碟驗收」。
- 收尾時 Capture 有時不在 30 秒內關閉，或關閉時在 Cadence 的 `orPrmWebCompIE64.dll`（Start Page）當掉。這時輸出會說 Capture 沒有關掉；驗收結果與 netlist 不受影響，剩下的 Capture 視窗請自己關。
- 17.2 沒有這些情形。同一份頁數很多的設計，17.2 刪頁加驗收只要幾秒，17.4 要好幾分鐘。

## 產生 Allegro netlist（`--netlist`）

刪頁、存檔、驗收之後，常常緊接著就要重新產生一次 netlist 給 PCB 那邊用。`--netlist` 把這一步接進同一個流程，內部呼叫的是 Cadence 自己的 `pstswp.exe`（跟 Capture 選單裡 `Tools > Create Netlist` 是同一支程式），不是另外重新實作一套。

```bat
orcad_page_tool.exe prune "D:\work\design.DSN" --pattern "^KEEP_" --commit --save --netlist
```

### 什麼時候才會真的執行

`--netlist` 必須同時搭配 `--commit --save`，而且流程順序固定是**刪除 → 存檔 → 重開 Capture 從磁碟重讀驗收 → 關閉 Capture → 產生 netlist**。

netlist 只在「重開後從磁碟讀到的內容逐頁驗收 PASS」時才會啟動。這是唯一能證明磁碟上的檔案已經是目標狀態的依據，所以下面兩種情況即使加了 `--netlist` 也不會產生：

- **沒有頁需要刪除**：這時候的判斷依據是 Capture 記憶體裡的設計，不是磁碟檔（例如上一次 `--commit --keep-open` 留下了還沒存檔的刪除，記憶體裡沒東西可刪，磁碟上卻還是整份設計）。確定磁碟檔已經是要的內容，改用下面的 `netlist` 子命令直接產生。
- **驗收沒有通過，或沒有做**：本來就會報錯或回報 `Verified=False`，不會再多產生一份看起來正常、其實對不上磁碟內容的 netlist。

一旦驗收通過，netlist 之後的任何失敗（找不到 pstswp.exe、找不到 cfg 檔、建輸出資料夾失敗、pstswp 本身失敗或逾時）都不會讓已經完成的刪除和存檔跟著白費。`PageTool.Prune` 照樣把報表回傳給你，只是 `rep.Netlist.Ok` 是 `False`；命令列則印出錯誤、回傳 1，備份路徑跟 `_0.DBK` 那兩行照樣印。

### 為什麼在暫存複本上跑，不是你的 DSN

`pstswp` 每次成功執行都會**把 `-d` 指定的那份 DSN 整份重寫**，直接指到你的原檔會有三個副作用：

1. 驗收通過之後又把 DSN 改寫一次，磁碟上的內容就不再是驗收過的那份。
2. Capture 存檔時留下的 `_0.DBK`（通常是存檔前的版本；本工具不檢查它是不是這次產生的）會被 pstswp 的下一次存檔覆寫成刪頁後的版本，`--no-backup` 時就可能沒有任何舊版本可用。
3. 在你的設計資料夾裡多留下 `devices.dml` 與 `signoise.run\`。

所以 `--netlist` 一律先把 DSN 複製一份到暫存資料夾（檔名跟原檔完全相同，因為 netlist 內嵌的設計名稱是從檔名來的），對這份複本跑 pstswp，跑完連同暫存資料夾一起刪除，並且重新驗證一次來源 DSN 的 md5 沒有變。

暫存資料夾的名字是隨機的，而且一定是這次新建的，同名資料夾已經存在就直接報錯，不會沿用別人先建好的資料夾。pstswp 的工作目錄就是這個暫存資料夾。

### 輸出位置與 pstswp 自己的備份

預設輸出到 `<DSN 所在資料夾>\allegro`，跟 Capture 選單第一次用 Create Netlist 時的預設位置一樣；要換位置用 `--netlist-dir`。這個資料夾不存在時本工具會先建好，因為 pstswp 自己不會建，資料夾不存在時它會跳一個沒人在等的 modal 框，永遠卡住。

資料夾裡已經有上一次的 netlist 時，`pstchip.dat`／`pstxnet.dat`／`pstxprt.dat` 三個檔案會被 pstswp 原地覆寫，上一代自動改名成 `<檔名>.dat,1`（只留一代，這是 pstswp 自己的行為）；`netlist.log` 直接覆寫。本工具不會刪除輸出資料夾裡任何檔案。

cfg 檔預設用 Cadence 安裝內建的 `<安裝根目錄>\tools\capture\allegro.cfg`；要換用 `--netlist-cfg`（給的路徑必須存在，不存在會在任何東西被啟動之前就報錯）。

pstswp 用的是**本次刪頁流程實際用來存檔的那一套 Capture** 所在的安裝（記在 `rep.CaptureExe`），確保 netlist 跟存檔用的是同一版本。給了 `prune --root` 時就是 `--root` 那一套（對端綁定已經確認存檔的 Capture 就在那裡）。單獨用 `netlist` 子命令、或呼叫 `PageTool.Netlist` 沒給 `root` 時，順序是 `--root` 指定 → 執行中的 Capture → 唯一裝了本工具 shim 的安裝 → 唯一裝了任何 shim 的安裝 → 唯一的安裝；都不成立就報錯並列出可用的 `--root` 選項，不猜。

### 對話框處理與失敗判定

pstswp 執行期間一樣由本工具的對話框自動駕駛盯著：崩潰框按 Close，單鈕通知框按掉並把全文記下來當成失敗原因。跳出其他多選項的框（正常不會有）不會被自動按掉。

判定成功要同時滿足以下條件：

- exit code 是 0；
- 三個 `.dat` 都存在、非空、內容確實是這次寫的（不是資料夾裡原本就有的舊檔）；
- 這次寫出的 `netlist.log` 裡沒有含 `ERROR(` 的行（實際的行長得像 `#12 ERROR(ORCAP-36002): ...`，是「含有」不是「開頭是」）；
- 過程中沒有被按掉的對話框；
- 沒有逾時（預設 600 秒，只終止這一個 pstswp 行程，不影響任何其他東西）。

含 `WARNING(` 的行只計數回報，不算失敗。

**netlist.log 也要先確認是不是這次寫的。** 啟動 pstswp 前會先記下 `netlist.log` 的快照（不存在，或修改時間與大小），跑完只在快照有變時才去解析 ERROR／WARNING。ORCAP-36019（`netlist.log` 打不開，例如被鎖住）會讓 pstswp 完全沒寫新的 log，這時候如果照樣去讀資料夾裡原本就有的舊 `netlist.log`，會把上一輪的錯誤誤判成這一輪的診斷。log 是舊檔時，`ErrorCount` 跟 `Warnings` 都是 0，`Errors` 裡會多一行「netlist.log 不是這次執行寫的（沿用舊檔），已忽略」。

**失敗原因有固定的優先順序。** 自動駕駛有按掉對話框時，`Errors` 一定從對話框的全文開始，後面才接這次真正寫出來的 log 裡的 ERROR；沒有對話框時依序是 log 的 ERROR、`.dat` 的問題、pstswp 原始的 stdout／stderr。

命令列輸出固定包含：成功／失敗、用的 pstswp 完整路徑、cfg 路徑、輸出資料夾、exit code、ERROR／WARNING 筆數（都是數字）、耗時、來源 DSN 有沒有被動到。失敗時還有被按掉的對話框全文（有的話，每個一行）、log 檔路徑，以及最多 12 行的錯誤內容。ERROR 行在 10 行以內就整段照印；超過 10 行時只印前 10 行加一行「共 N 條 ERROR，最後一條：」，然後把最後一條原樣印出來。缺 Footprint 的設計，netlist.log 常常是幾百行 `ERROR(ORCAP-36002)`，收尾那行 `ERROR(ORCAP-36018): Aborting Netlisting...` 就靠這個規則一定看得到。最後印一行可以直接貼上重跑的指令。

主控台字碼頁編不出 `✓`／`⚠`／`✗` 這類符號時（例如繁體中文 Windows 預設的 cp950），這些符號會印成 `?`，程式不會當掉。不管是直接在主控台視窗裡看，還是輸出被重導向（接管道給另一支程式、寫進檔案）都一樣。這是 .NET 本來的行為，本工具不會去改 `Console.OutputEncoding`，也就不會動到你的主控台設定。

### 失敗後怎麼重跑：`netlist` 子命令

netlist 失敗、在 Capture 裡把問題修好並存檔之後，不需要再刪一次頁，直接對存好的 DSN 重跑 pstswp 即可：

```bat
orcad_page_tool.exe netlist "D:\work\design.DSN" --root "C:\Cadence\Cadence_SPB_17.2-2016"
```

這個子命令完全不開 Capture，`--out`／`--cfg`／`--root` 分別對應 `--netlist-dir`／`--netlist-cfg`／pstswp 所在的安裝根目錄。exit code 是成功 0；pstswp 有跑但判定失敗或逾時 1；還沒啟動任何行程就失敗（例如找不到安裝、找不到 pstswp.exe 或 cfg、參數錯誤）2。

## 兩個坑

這兩個坑都是實際踩到的，過程中 Capture 崩潰了好幾次。

### 坑一：手寫 Tcl 不可以呼叫 `DboTclHelper_sDeleteCString`

它會釋放 CString，卻不把指標從行程層級的「已建立指標」清單移除，之後任何 `sReleaseAllCreatedPtrs` 都會 double free。最難認的地方是崩潰發生在後面某個看起來完全無辜的唯讀呼叫上，真正下毒的那一行早就跑完了。本程式一次都沒有呼叫它。

### 坑二：刪掉「view 還開著」的那一頁會讓 Capture 當掉

`DeletePage` 會回 `OK=1`、request 也正常返回，然後行程才死。所以刪除前一定要把頁面視窗關乾淨，本程式會自動關，並且輪詢到真的關完。`WM_CLOSE` 是非同步的，固定 sleep 是 race。

本程式靠視窗標題認頁面（標題裡有 `(`、`:`、`)`），標題裡沒有設計名稱，分不出是哪一份設計，所以**同一個 Capture 裡其他設計的頁面視窗也會被關掉**。

## 出問題時

**「連不上 bridge」，或 Capture 開著卻沒回應**
最常見的原因是上一次崩潰之後，啟動時跳出「Capture Custom Launch」安全模式對話框，裡面的 `Skip Custom TCL scripts` 被選了 YES。那會安靜地停用 autoload，沒有任何錯誤訊息指向原因。要選 NO。本程式的對話框自動駕駛會幫你選 NO，但如果你手動開 Capture 就要自己注意。

**`.DSNlck` 卡住開不了檔**
崩潰後 lock 檔會留著。確認 Capture 真的不在執行（工作管理員看不到 `Capture.exe`）之後刪掉同名的 `.DSNlck` 即可。

**跳出「要不要存檔」的框，程式停住不動**
這是刻意的。認得出來的存檔問句本程式不自動回答（認不出來的情況見下表後面的說明），會把它列在最後的「⚠ 下列對話框被擋下」清單裡。自己判斷後手動按。

唯一的例外是 `QUESTION(ORCAP-1680)`（崩潰後問「要不要把復原的專案存回」），程式會自動按否。「否」不寫任何東西，而不按它會永遠卡住 bridge。「是」永遠不會被按，因為那等於把崩潰當下的壞狀態寫回你的設計。

### 對話框自動駕駛怎麼決定要不要按

| 類型 | 動作 |
|---|---|
| 認得出來的存檔問句（標題或內文有 `do you want to save`、`save changes` 或 `ORCAP-2151`） | 不按，列在最後給你處理 |
| `ORCAP-1680`「要不要存回復原的專案」 | 自動按否（不寫任何東西） |
| Capture Custom Launch 安全模式 | 自動按 No（選 Yes 會安靜停用 autoload） |
| 崩潰通知 | 按 `Close`（不按 Archive Project） |
| About、「未正常關閉將自動重載」 | 按確定 |
| Select Project Type | dry run 按 Cancel。`--commit` 預設選 Schematic 再按 OK；找不到 Schematic 選項時仍會按 OK，可能在設計資料夾建出別種類型的 `.opj`。不要建就加 `--project-type cancel` |
| 其他只有一個按鈕的框（例如 `ERROR(ORCAP-1240): Unable to open file`） | 一律按掉，不然會把 bridge 擋死。只看按鈕數量，沒有另外判斷按下去是否安全，也不檢查按鈕看不看得見、能不能按 |
| 其他有多個選項的框 | 不按，留給你決定 |

每次按之前都會先把那個框拉到前景。這些規則比對的多半是英文字串，存檔問句換成別的語言時可能認不出來；只要它有兩個以上的按鈕，還是會落在「其他有多個選項的框」，不會被按。

同一個框在 8 秒內只會被按一次。這不是效能考量，是正確性問題。`PostMessage` 是非同步的，按下去之後框還會停留一兩輪，沒有去彈跳的話會被連按七八次。實測 `Select Project Type` 被按了八次 OK，結果多開出好幾個設計，後面就存到錯的那一份去了。

## 給 VB／.NET 程式整合用

**同一台機器一次只能跑一個工作。** 9925 只有一個，本工具記下的 bridge 持有者也是整個行程共用的，所以 `Scan`、`Prune`、`EnsureBridge` 不可以平行呼叫，多個執行緒、多個行程都不行。同時跑會清掉彼此的持有者檢查，指令可能送錯對象，也可能關掉對方正在用的 Capture。請排隊執行。

在專案裡加入 `OrcadPageTool.dll` 的參考，命名空間是 `OrcadPageTool`。`capbridge.tcl` 已經嵌在 DLL 裡，不需要另外複製。

```vb
Imports OrcadPageTool

' 唯讀掃描（第二個參數 pattern 必填，沒有預設值）
Dim pages = PageTool.Scan("D:\work\design.DSN", "^KEEP_")
For Each p In pages
    Console.WriteLine($"{p.Name} {p.Parts} {p.Wires} {p.Keep}")
Next

' 刪除（save:=False 只改記憶體，不寫回磁碟）
Dim rep = PageTool.Prune("D:\work\design.DSN", "^KEEP_", save:=True)
Console.WriteLine($"{rep.Deleted} {rep.Failed} {rep.Saved} {rep.Verified} {rep.Backup}")

' 存檔驗收通過後順便產生 netlist
rep = PageTool.Prune("D:\work\design.DSN", "^KEEP_", save:=True, netlist:=True)
If rep.Netlist IsNot Nothing Then
    Console.WriteLine($"{rep.Netlist.Ok} {rep.Netlist.OutDir} {rep.Netlist.Errors}")
End If

' 不刪頁，單獨對已存檔的 DSN 產生 netlist（不開 Capture）
Dim nr = PageTool.Netlist("D:\work\design.DSN", outDir:="D:\work\allegro")
Console.WriteLine($"{nr.Ok} {nr.ExitCode} {nr.Warnings} {String.Join(", ", nr.Files)}")
```

API 對照 Python 版：

| Python | VB.NET |
|---|---|
| `ensure_bridge()` → `(pid, pilot)` | `PageTool.EnsureBridge()` → `CaptureSession`（`Pid`、`Pilot`） |
| `scan()` → `list[Page]` | `PageTool.Scan()` → `List(Of Page)`（`Schematic`、`Name`、`Parts`、`Wires`、`Keep`） |
| `prune()` → `PruneReport` | `PageTool.Prune()` → `PruneReport` |
| `netlist()` → `NetlistReport` | `PageTool.Netlist()` → `NetlistReport` |
| `install()`／`uninstall()` | `PageTool.Install()`／`PageTool.Uninstall()` |
| `find_installs()` → `list[Install]` | `PageTool.FindInstalls()` → `List(Of CaptureInstall)`（`Root`、`Exe`、`ShimState`、`Running`） |
| `BridgeError`／`CaptureError` | `BridgeException`／`CaptureException` |
| `KeyboardInterrupt` | `OperationCanceledException`（只有 exe 的 Ctrl+C 會觸發） |

`Scan` 與 `Prune` 會自己接上或啟動 Capture，不需要先呼叫 `EnsureBridge`。單獨呼叫它時，用完要呼叫回傳值的 `Pilot.Stop()`，不然背景執行緒會一直自動按對話框。

`PruneReport` 有 `Deleted`、`Failed`、`Messages`、`Kept`、`Dropped`、`Saved`、`Verified`、`VerifySkipped`、`Backup`、`Closed`、`CaptureExe`、`Netlist`。失敗會拋 `BridgeException` 或 `CaptureException`。「已存檔，但沒有從磁碟驗收」那一節的兩種情況不拋例外，要自己看 `Verified` 與 `VerifySkipped`。存檔後重開 Capture 失敗（bridge 沒有回應、重開時的檢查不過、重讀失敗）會拋例外，命令列結束碼 2，這時磁碟上的檔案已經寫入。`Scan` 與 `Prune` 的第二個參數 `pattern` 是必填的，沒有預設值；給 `Nothing`、空字串或不合格的 pattern（見「三分鐘上手」）時，在備份、安裝與啟動 Capture 之前就拋 `BridgeException`，訊息與 Python 版相同。

`Prune` 的 `netlist:=True` 會在存檔並重開驗收 PASS 之後另外呼叫 `Netlist`；`netlistDir`／`netlistCfg` 對應命令列的 `--netlist-dir`／`--netlist-cfg`。**`rep.Netlist` 不是「沒要求就 Nothing，要求了就一定有值」**：沒加 `netlist:=True` 固然是 `Nothing`；就算加了，只要沒有真的跑到 netlist 那一步（沒有頁需要刪除、或重開驗收沒有通過），`rep.Netlist` 一樣是 `Nothing`，這時候該看的是 `rep.Verified` 跟 `rep.Dropped`。只有驗收 PASS 之後才保證 `rep.Netlist` 是一個 `NetlistReport`，不論那次 netlist 本身成不成功。

`PageTool.Netlist(dsn, outDir, cfg, root, timeout:=600.0, verbose:=True)` 回 `NetlistReport`，有 `Ok`、`OutDir`、`Files`、`Log`、`ExitCode`、`Errors`、`ErrorCount`、`Warnings`、`Dialogs`、`TimedOut`、`Pstswp`、`Cfg`、`Seconds`、`DsnUntouched`。找不到安裝根目錄、pstswp.exe、cfg 檔，讀不到來源 DSN，或是建輸出資料夾、暫存資料夾、複製暫存檔失敗，都在啟動 pstswp 之前發生，一律拋 `BridgeException`；pstswp 一旦啟動，一律回 `NetlistReport`，用 `Ok` 判斷成敗，不會拋例外。

`EnsureBridge`、`Scan`、`Prune` 在 bridge 沒有回應、機器上又完全沒有 shim 時會自動安裝，只在寫入之前印出說明，不會詢問（見「不是只有 `install` 會安裝」）。在服務或排程工作裡呼叫之前要先想清楚這件事。

`prune --root` 對應另外加的多載，`root` 是最後一個參數，所有參數都要給：

```vb
Dim pages = PageTool.Scan("D:\work\design.DSN", "^KEEP_", True, "cancel", True, "C:\Cadence\SPB_17.2")
Dim rep = PageTool.Prune("D:\work\design.DSN", "^KEEP_", True, True, "schematic", True, False,
                         True, Nothing, Nothing, "C:\Cadence\SPB_17.2")
Dim sess = PageTool.EnsureBridge("schematic", "C:\Cadence\SPB_17.2")
sess.Pilot.Stop()          ' 用完一定要停，不然會一直自動按對話框
```

`prune --root --ephemeral`（1.3.0）對應再加一個 `ephemeral` 參數的多載，`ephemeral:=True` 時 `root` 不能是 `Nothing`。ephemeral 不接上既有的 Capture，所以後面還要再呼叫 `Prune` 時，`Scan` 的 `keepOpen`（第五個參數）要給 `False`，不要把 Capture 留著：

```vb
Dim pages = PageTool.Scan("D:\work\design.DSN", "^KEEP_", True, "cancel", False, "C:\Cadence\SPB_17.2", True)
Dim rep = PageTool.Prune("D:\work\design.DSN", "^KEEP_", True, True, "schematic", True, False,
                         True, Nothing, Nothing, "C:\Cadence\SPB_17.2", True)
```

給了 `root` 就走「`prune --root`：指定只用其中一套」那一節的規則，不合格時拋 `BridgeException`；`root` 傳 `Nothing` 等於呼叫原本的版本。1.1 版的 `Scan`、`Prune`、`EnsureBridge`、`EnsureCapture` 的參數型別與順序都原封保留；只有 `Scan`、`Prune` 的 `pattern` 不再有預設值，原始碼裡沒給 pattern 的呼叫要補上；公開的 `EnsureCapture` 的 `root` 參數照 1.1 版只決定要啟動哪一支 `Capture.exe`，不做 `--root` 的檢查與綁定。

長時間操作用 `verbose:=False` 可以關掉進度輸出。進度輸出寫到 `Console.Out`。

## 從原始碼建置

需要 .NET SDK（本文撰寫時以 .NET SDK 10.0 建置）與 .NET Framework 4.8 的 targeting pack（Visual Studio 的 .NET Framework 4.8 開發工具，或單獨安裝的 .NET Framework 4.8 Developer Pack）。不下載任何 NuGet 套件。

```bat
cd standalone\page-tool-vbnet
dotnet build OrcadPageTool.sln -c Release
```

產出在 `orcad_page_tool\bin\Release\net48\`。`capbridge.tcl` 不放在這個資料夾的原始碼裡，建置時依序找兩個位置：先找專案資料夾往上兩層（把原始碼資料夾與 `capbridge.tcl` 放在同一層的打包方式），再找 repo 根目錄（專案資料夾往上三層）。在這個 repo 裡用的是 repo 根目錄那一份。先看前者，是為了在打包出來的資料夾上層剛好也有一份不相干的 `capbridge.tcl` 時，不會把那一份嵌進 DLL。兩個都找不到就建置失敗並說明原因。

建置是決定性的，用同一版 .NET SDK 建置同一份原始碼、同一份 `capbridge.tcl`，不管放在哪個資料夾，DLL 與 exe 的位元組都完全相同，二進位檔裡也不含建置機器的路徑。用別版 SDK 建出來的程式功能相同，但位元組不保證相同。

`OrcadPageTool.sln` 只含兩個產品專案。原始碼樹裡另有離線測試專案 `OrcadPageTool.Tests`（不在 .sln 裡），在 repo 裡這樣跑：

```bat
dotnet build OrcadPageTool.Tests\OrcadPageTool.Tests.vbproj -c Release
OrcadPageTool.Tests\bin\Release\net48\OrcadPageTool.Tests.exe
python ..\..\mock\page_tool_parity_test.py
python ..\..\mock\page_tool_once_tcl_test.py
```

跑之前先注意：

- `OrcadPageTool.Tests.exe` 會在桌面跳出真的對話框、搶走焦點再自動按掉，你正在打的 Enter 或空白鍵可能被它接走。這支執行檔沒有用法說明，任何不認得的參數（含 `--help`）都會直接跑完整測試。
- `page_tool_parity_test.py` 會執行兩版真正的命令列程式，也會連 `127.0.0.1:9925`，請在沒有開著 Capture 的時候跑。參數檢查如果被改壞，它可能對 `C:\Cadence` 的安裝寫入 shim 並啟動 Capture。
- 測試輸出含有本機路徑與帳號名稱，貼到公開的地方之前先遮掉。

測試不啟動 Capture 也不執行真正的 pstswp，install／uninstall 全部在暫存資料夾裡的假安裝上跑。`page_tool_once_tcl_test.py` 用 Capture 17.2 自帶的 `tclsh.exe`（`C:\Cadence\Cadence_SPB_17.2-2016\tools\bin\tclsh.exe`，可用環境變數 `PAGE_TOOL_TCLSH` 改）跑一次性檔本身的邏輯，對象是假的 `::ccb` server，不聽 9925；找不到 tclsh.exe 時每一項都報 SKIP、結束碼 3，不會當成通過。假 pstswp 沿用 `mock\fake_pstswp.py`，所以跑測試需要 Python（建置出來的 DLL 與 exe 執行時不需要）。

## 與 Python 版的差異

正常輸入下兩版的結果相同。下面這些差異都是刻意的，多半是安全修正，只在異常輸入或異常環境下看得出來。

**指出程式的字串**

- 重跑指令、「還沒安裝 bridge。先執行：…」這類提示寫的是 `orcad_page_tool.exe`，不是 `python orcad_page_tool.py`。shim 的內容與 `install --once` 印出的 `source {…}` 一行格式不變，shim 裡那行 `installed by orcad_page_tool.py` 也照舊，兩版才能互認。
- 參數錯誤時印出用法與原因、回 2，但版面跟 Python 的 argparse 不完全一樣；`--help` 的子命令、選項與說明文字相同。
- 以 `-` 開頭、中間又有空白的參數值（例如 `--pattern "-a b"`，或檔名叫 `-old copy.DSN` 的位置參數），argparse 會當成值收下，VB 版一律當成選項，回報「expected one argument」或「unrecognized arguments」並回 2。要傳這種值請寫成 `--pattern="-a b"`，位置參數則放在 `--` 之後。

**payload 的來源**

- `capbridge.tcl` 在建置時嵌進 DLL，`install` 寫出的是 DLL 裡那一份，執行期不在任何資料夾裡搜尋。Python 版會先找腳本旁邊，再往上找 repo 根目錄。
- `install --once` 只看 DLL 同資料夾的 `capbridge.tcl`，找不到就報錯。那個路徑含有 `{` 或 `}` 時也拒絕（exit 2），不印出貼進 Capture 會壞掉的 `source {…}`。Python 版照樣印。

**路徑的檢查與 payload 的刪除**

- payload 路徑含 `{` 或 `}` 時 `install` 拒絕，而且不寫任何檔案。Python 版的 `install` 不檢查，大括號不成對時會寫出一個壞掉的 shim。
- uninstall 刪 payload 資料夾時不穿過 junction／symbolic link，唯讀檔也會刪。Python 版刪不掉唯讀檔，會印警告並留著資料夾。

**行程的辨識與關閉**

- 找 Capture 行程改用行程清單，而且只認同一個工作階段、執行檔路徑以 `\tools\bin\Capture.exe` 結尾的行程。Python 版用 `tasklist`，只比對名稱，不分工作階段。有兩個例外，兩版相同：`prune --root` 只算本工作階段的 Capture，列不出來就拒絕；`install` 的驗證把每一個 `Capture.exe` 都算進去。
- 對話框自動駕駛一直握著目標行程的 handle，目標結束就停手，PID 被別的程式重用也不會按到它的框。Python 版的自動駕駛只記 PID。關閉 Capture 與 `install` 的驗證，兩版都先握住 handle、確認身分才動手。
- 對話框規則裡「找不到按鈕就用預設 id」這一類，control id 為 0 時跟 Python 的 `or` 一樣改用預設值；崩潰框的 Close 則跟 Python 的 `is not None` 一樣，id 為 0 也照按。
- `netstat`、`taskkill` 的完整路徑取自 `GetSystemDirectory`，Python 版取自 `SystemRoot` 環境變數。
- 啟動 Capture 時不讓它繼承本程式的任何 handle，工作目錄設成 `<安裝根目錄>\tools\bin`。Python 版同樣不繼承 handle，但工作目錄沿用呼叫端的。

**bridge client**

- 連線、送出、讀回應合計一個總期限，時間到就報「Capture N 秒沒有回應」。Python 版是每一次 socket 操作各自計時，對方一點一點慢慢送就永遠不會逾時。
- 回應超過 64 MB 還沒結束就中止並報錯，Python 版沒有上限。
- 回應裡不合法的 UTF-8 一樣換成 U+FFFD，但少數情況下換出來的個數跟 Python 不同。編碼成 UTF-8 的 surrogate（例如 `%ED%A0%80`）與超過 U+10FFFF 的序列（例如 `%F4%90%80%80`），.NET 分別換成 2 個與 3 個 U+FFFD，Python 是 3 個與 4 個。正常的 bridge 不會送出這種位元組。

**pstswp 的啟動**

- 以 `CreateProcess` 啟動，只讓 pstswp 繼承 stdin（NUL）、stdout、stderr 三個 handle，stdout／stderr 直接寫進暫存資料夾裡的檔案。命令列引號規則與 Python 的 `subprocess.list2cmdline` 逐字相同，效果等同 Python 版。
- 所有等待都有上限；pstswp 自己再開的子行程握著 stdout 也不會讓本工具卡住。
- 暫存資料夾名稱是 `orcad_page_tool_netlist_` 加隨機字串，同名已存在就報錯。

**Ctrl+C**

- 第一次 Ctrl+C 會通知正在跑的流程中斷，清理（終止 pstswp、刪暫存資料夾、停掉自動駕駛）做完才回 130；第二次 Ctrl+C 直接結束程式。
- 中斷後的收尾仍會對 Capture 送一次溫和的關閉，但不再等它關完，也不印「Capture 沒有關掉」的提醒，然後以 130 結束。Python 版要是在主流程裡被中斷，收尾時會照常等 Capture 關完。
- 在收尾期間（自動駕駛多守的幾秒、溫和關閉的等待）按 Ctrl+C，兩版都回 130，而且不會再接著產生 netlist。

**其他**

- `✓`／`⚠`／`✗` 在主控台字碼頁編不出來時一律印成 `?`，直接在主控台視窗裡看也一樣。Python 版只在輸出被重導向時才會這樣，直接在主控台視窗裡看得到原本的符號。
- DLL 的回傳型別用 .NET 的寫法，`EnsureBridge`／`EnsureCapture` 回 `CaptureSession`，不是 tuple；安裝資訊的類別叫 `CaptureInstall`。
- 未預期的例外印成「未預期的錯誤：」加上堆疊，回 1；Python 版印 traceback，也是回 1。`install` 的 yes 提示遇到輸入結束（EOF）同樣回 1；在提示時按 Ctrl+C 則跟 Python 一樣回 130。
- 沒有 `LOCALAPPDATA` 環境變數時，payload 位置改用 DLL 所在資料夾底下的 `OrcadPageTool`；Python 版用腳本所在資料夾。`--ephemeral` 在這種情況兩版都拒絕，`uninstall` 兩版都不刪 payload 資料夾。
- `--ephemeral` 兩版相同：選項、`capbridgeInit.tcl` 的分類表、一次性檔的位元組與所有防護。parity 測試逐位元組比對一次性檔與分類結果。
- 建置是決定性的，二進位檔不含建置機器的路徑。

## 實測結果

以下是 Python 版的實機結果（一份幾十頁的設計，`--commit --save` 全流程）。VB 版與它共用同一套判定規則：

- 備份 md5 相同
- 對話框全部自動處理（About、未正常關閉、Select Project Type、ORCAP-1680）
- 刪掉大部分的頁，失敗 0
- 記憶體驗收 PASS，存檔後檔案大小約減半
- 重開 Capture 從磁碟重讀，最終驗收 PASS。保留的頁逐頁零件數與 wire 數都和原始設計相同，沒有多餘頁，也沒有遺漏頁
