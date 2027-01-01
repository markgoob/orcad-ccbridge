# 指令參考：選項、環境與介面

[← 全部類別](README.md)

共 33 個指令。座標單位與使用前提見[共通規則](README.md#共通規則)，「依據」的意思見[依據](README.md#依據)。`[ ]` 裡的參數可以省略。範例只檢查過參數個數與括號，沒有執行過。

## GetOptionBool

讀出 Capture 開關類選項目前的狀態，例如有沒有開啟指令記錄。

`GetOptionBool 選項名稱`

* 回傳：`1` 是開啟，`0` 是關閉。
* 選項名稱和 `SetOptionBool` 相同，例如 `Journaling`、`RotateInstPropInContext`、`DrawPinArrows`。
* 依據：隨附腳本

```tcl
if {[GetOptionBool Journaling] == 1} {
    puts {journaling is on}
}
```

## SetOptionBool

開啟或關閉 Capture 的某個選項，不必打開偏好設定對話框。最常用的是 `Journaling`，開啟後手動操作會記錄成對應的 Tcl 指令。

`SetOptionBool [選項名稱] [開關值]`

* `DisplayCommands` 選項會在 Command Window 顯示執行的指令。使用手冊說這是 `Journaling` 開著時才有的功能，所以兩個一起開。`RotateInstPropInContext` 選項讓屬性文字在零件旋轉時跟著轉。
* `開關值` 給 `TRUE` 或 `FALSE`。官方文件裡也有 `ON`、`OFF` 和 `1`、`0` 的寫法。
* 執行檔也登記了省略參數的形式，作用沒有說明，一般兩個參數都要給。
* 依據：官方說明

```tcl
SetOptionBool Journaling TRUE
SetOptionBool DisplayCommands TRUE
# 先停在這裡，用滑鼠操作一次，看 Command Window 列出的指令，再執行下面兩行
SetOptionBool DisplayCommands FALSE
SetOptionBool Journaling FALSE
```

## GetOptionUInt

讀出 Capture 的整數選項，例如尋找檔案的逾時秒數。

`GetOptionUInt 選項名稱`

* 回傳：無號整數。
* 隨附腳本用它讀 `PathLookupTimeout`（秒）和 `NetNameMode`（1 到 4），說明見 `SetOptionUInt`。
* 依據：隨附腳本

```tcl
puts "timeout: [GetOptionUInt PathLookupTimeout] s"
```

## SetOptionUInt

設定 Capture 的整數選項。`PathLookupTimeout` 是尋找設計與零件庫檔案的逾時秒數，`NetNameMode` 決定階層設計展平後的網路怎麼命名。

`SetOptionUInt 選項名稱 選項值`

* `NetNameMode` 給 1 時一律加階層路徑，給 2 時有衝突才加階層路徑，給 3 時一律加編號，給 4 時有衝突才加編號。改完要重開 Capture 才會生效。
* 改 `NetNameMode` 會影響之後產生的網路名稱，先用 `GetOptionUInt` 記下原值。
* 依據：官方說明

```tcl
set old [GetOptionUInt PathLookupTimeout]
SetOptionUInt PathLookupTimeout 15
puts "was $old"
```

## GetOptionString

讀出 Capture 以文字儲存的選項，例如 PDF 匯出設定或接點模式。

`GetOptionString 選項名稱`

* 回傳：選項的字串值。沒有設定過時是空字串。
* 值的大小寫不一定一致，隨附腳本會先轉成大寫再比較 `TRUE`。
* 依據：隨附腳本

```tcl
set size [GetOptionString capPDFPaperSize]
if {$size eq ""} { set size 0 }
puts $size
```

## SetOptionString

設定 Capture 以文字儲存的選項，例如往下進入子電路圖時要開哪一頁。

`SetOptionString 選項名稱 選項值`

* 每個選項有自己的寫法，例如 `DescendSchPage` 收 `DEFAULT`、`FIRST_PAGE` 或 `ASK`。
* 有些開關也用這個指令設定，例如 `AllegroCharLimitInINI` 和 `QueryAllTables`，值給 `TRUE` 或 `FALSE`。
* 部分設定會存進 `Capture.ini`，下次啟動仍然有效。改之前先用 `GetOptionString` 記下原值。
* 依據：官方說明

```tcl
set old [GetOptionString DescendSchPage]
SetOptionString DescendSchPage ASK
puts "was $old"
```

## SetFPViewerOption

設定零件封裝檢視器的外觀，例如背景色與標示顏色。用途是從隨附腳本裡註解掉的程式碼看出來的。

`SetFPViewerOption 選項名稱 選項值`

* 只有官方附錄列出這個指令，17.2、17.4 和 25.1 的執行檔都沒有登記，這些版本應該無法使用。
* 註解掉的程式碼用到的選項是 `TransparencyOnHilite`、`BackgroundColor` 和 `HighlightColor`。
* 依據：隨附腳本

```tcl
if {[llength [info commands SetFPViewerOption]] > 0} {
    SetFPViewerOption TransparencyOnHilite 1
}
```

## GetEnv

讀出環境變數的值。隨附腳本用它判斷某項功能要不要啟用。

`GetEnv 環境變數名稱`

* 回傳：字串，內容是環境變數的值。
* 變數不存在時會回傳什麼，沒有說明。
* 依據：隨附腳本

```tcl
if {[GetEnv {DEMO_FLAG}] eq "TRUE"} {
    puts {demo mode}
}
```

## SetEnv

從名稱看，設定環境變數，和 `GetEnv` 成對。

`SetEnv 環境變數名稱 環境變數值`

* 只影響目前的 Capture，還是也會影響之後啟動的外部程式，沒有說明。
* 依據：名稱推測

```tcl
SetEnv {DEMO_FLAG} {TRUE}
puts [GetEnv {DEMO_FLAG}]
```

## GetIniPath

取得 Capture 目前使用的設定檔 `Capture.ini` 的位置。要讀設定檔內容，或找同一個資料夾裡的其他檔案時用得到。

`GetIniPath`

* 回傳：`Capture.ini` 的完整路徑，包含檔名。
* Capture 正常結束時會改寫這個檔案。要手動修改，先關掉 Capture。
* 依據：官方說明

```tcl
set ini [GetIniPath]
puts [file dirname $ini]
```

## GetMACAddresses

取得這台電腦網路卡的 MAC 位址。

`GetMACAddresses`

* 附錄列的回傳型別是字串，格式沒有說明。
* 16.6 的更新說明提到修過這個指令無法使用的問題。
* 依據：官方說明

```tcl
puts [GetMACAddresses]
```

## GetProductVersion

取得目前 Capture 的版本，腳本可以依版本決定要用哪一種作法。

`GetProductVersion`

* 回傳：版本字串。第一段裡 `-` 之前的部分是主版號，例如 `17.2`。
* 依據：官方說明

```tcl
set ver [lindex [split [lindex [GetProductVersion] 0] -] 0]
if {$ver >= 17.4} { puts {17.4 or later} }
```

## GetToolName

從名稱看，取得目前執行的工具名稱。

`GetToolName`

* 附錄列的回傳型別是字串，內容沒有說明。
* 依據：名稱推測

```tcl
puts [GetToolName]
```

## GetLicenseString

取得目前使用的授權。隨附腳本用它決定要不要加上需要授權的選單。

`GetLicenseString`

* 回傳：授權字串。隨附腳本把空字串當成 Lite 或示範模式。
* 依據：隨附腳本

```tcl
if {[GetLicenseString] eq ""} {
    puts {no license: lite or demo mode}
}
```

## ClearSessionLog

從名稱看，清空 Session Log，效果應該和 Edit 選單的 Clear Session Log 相同。

`ClearSessionLog`

* 需要保留內容時，先用 `DumpSessionLog` 存檔。
* 依據：名稱推測

```tcl
# 清空之前先存一份
DumpSessionLog {C:/work/out/session_01.log}
ClearSessionLog
```

## DumpSessionLog

把 Session Log 的內容寫到指定的檔案，適合在批次執行後留下紀錄。

`DumpSessionLog 檔案路徑`

* 建議給完整路徑。Capture 的工作目錄可能被開檔對話框改掉，用相對路徑不容易掌握檔案寫在哪裡。
* 沒有說明會不會覆寫同名檔案，先用新的檔名。
* 依據：隨附腳本

```tcl
# 檔名帶時間戳記，避免蓋到舊檔
DumpSessionLog "C:/work/out/session_[clock seconds].log"
```

## ShowDialog

切換要不要顯示對話框。隨附腳本處理起始頁的連結時，先給 `1`，再執行開啟專案這類會跳出對話框的動作，最後給 `0`。

`ShowDialog 是否顯示`

* 官方沒有說明，開關的意思是從隨附腳本的呼叫順序看出來的。
* 用完要改回 `0`，和隨附腳本一致。
* `capture_command` 會拒絕這個指令。
* 依據：隨附腳本

```tcl
# 中間那行會跳出對話框，要有人在電腦前回應
ShowDialog 1
catch {Menu {Tools::Annotate}}
ShowDialog 0
```

## AskUserInput

從名稱看，跳出輸入框請使用者輸入一段文字，輸入框裡會先填好預設值。

`AskUserInput 標題 預設值`

* 應該會等使用者回應才結束，不適合用在執行時沒有人在電腦前的腳本。
* 附錄列的回傳型別是字串，推測是使用者輸入的內容。
* `capture_command` 會拒絕這個指令。
* 依據：名稱推測

```tcl
# 會跳出對話框，要有人在電腦前回應
set name [AskUserInput {New net name} {NET_A}]
puts $name
```

## capDisplayMessageBox

跳出訊息框，顯示一段文字。適合提醒使用者，或在動手之前請使用者確認。

`capDisplayMessageBox 訊息 標題 [樣式]`

* 回傳：使用者按下的按鈕代號。隨附腳本用 `2` 判斷使用者按了取消。
* `樣式` 是 Windows 訊息框的樣式代碼，例如 `16` 是錯誤圖示，`17` 再加上取消按鈕。省略時會用什麼樣式，沒有說明。
* 使用者按下按鈕之前，指令不會結束。執行時沒有人在電腦前的腳本，如果只是要留下訊息，改用 `puts` 或寫到 Session Log。
* `capture_command` 會拒絕這個指令。
* 依據：隨附腳本

```tcl
# 會跳出對話框，要有人在電腦前回應
set ans [capDisplayMessageBox {Rename the nets now?} {DEMO} 17]
if {$ans == 2} { puts {cancelled} }
```

## AddMenu

從名稱看，在 Capture 加上一個選單。

`AddMenu 選單字串`

* `選單字串` 的格式沒有說明，隨附腳本也沒有用到。要加自訂選單，用有文件的 `AddAccessoryMenu`。
* 依據：名稱推測

```tcl
# 字串格式沒有說明，這裡只示範呼叫形式
AddMenu {DEMO}
```

## AddAccessoryMenu

在 Accessories 選單底下加一個子選單和項目，點選時執行指定的 Tcl 指令。

`AddAccessoryMenu 選單名稱 項目名稱 回呼指令 [快速鍵]`

* 要寫在用 `RegisterAction` 登記的 `proc` 裡。頁面層級的選單掛在 `_cdnCapTclAddPageCustomMenu`，設計層級的選單掛在 `_cdnCapTclAddDesignCustomMenu`。
* 使用者點選項目時，頁面層級的回呼程序會收到頁面和 occurrence 兩個參數，設計層級的會收到一個。
* 第四個參數沒有說明，官方範例和隨附腳本都只給三個。這裡稱為快速鍵，是從參數名稱推測的。
* 依據：官方說明

```tcl
proc demo_click {args} { puts {DEMO clicked} }
proc demo_menu {} { AddAccessoryMenu {DEMO Tools} {Say hello} demo_click }
proc demo_true {} { return 1 }
RegisterAction _cdnCapTclAddPageCustomMenu demo_true {} demo_menu {}
```

## TclSendKeys

從名稱看，模擬鍵盤輸入，把按鍵送給目前在前景的視窗。

`TclSendKeys 第一字串 第二字串`

* 兩個參數都是字串，各自的用途沒有說明。
* 按鍵可能送到預期之外的視窗，包括要求確認的對話框。能用指令或 `Menu` 完成的事，就不要用它。
* `capture_command` 會拒絕這個指令。
* 依據：名稱推測

```tcl
# 按鍵會送到前景視窗，執行前先確認是哪一個視窗
TclSendKeys {DEMO} {}
```

## capMoveMouseAndClick

把滑鼠移到指定位置並按一下。隨附的物件對齊腳本在搬動物件之前，會先用它點一下物件外框的左上角。

`capMoveMouseAndClick X Y`

* 座標是頁面座標，不是螢幕像素。隨附腳本會先把資料庫座標換算成頁面單位，再傳入。
* 點到的位置剛好有物件時可能會選到它，所以隨附腳本接著呼叫 `UnSelectAll`。
* `capture_command` 會拒絕這個指令。
* 依據：隨附腳本

```tcl
# 會真的移動滑鼠並按一下，執行時不要操作電腦
capMoveMouseAndClick 3.00 2.00
UnSelectAll
```

## SetAppWindowAsParent

讓指定的視窗附屬於 Capture 主視窗。隨附腳本把它用在自己做的 Tk 表單上。

`SetAppWindowAsParent 視窗代碼`

* Tk 的 `winfo id` 給的是內層視窗，所以隨附腳本先用 `GetParent` 取得外層視窗，再傳進來。
* 範例需要 Tk。隨附的選單腳本載入不了 Tk 時，會提示要另外安裝 Tcl/Tk，所以不是每台電腦都能直接執行。
* 依據：隨附腳本

```tcl
package require Tk
toplevel .demo
update
SetAppWindowAsParent [GetParent [winfo id .demo]]
```

## GetParent

取得某個視窗的上層視窗，通常和 `SetAppWindowAsParent` 一起用在 Tk 表單上。

`GetParent 視窗代碼`

* 回傳：上層視窗的代碼。
* 附錄沒有列出回傳值，但隨附腳本直接把結果傳給 `SetAppWindowAsParent`。
* 資料庫類別 `DboOccurrence` 也有同名的方法，用來取得上層的資料庫物件，和這個指令無關。
* 範例需要 Tk，不是每台電腦都載入得了，說明見 `SetAppWindowAsParent`。
* 依據：隨附腳本

```tcl
package require Tk
toplevel .demo
update
puts [GetParent [winfo id .demo]]
```

## OpenURL

開啟一個網址，並替頁面指定標題。隨附腳本用它打開線上商店的頁面。

`OpenURL 網址 標題`

* 會連到外部網站。頁面是開在 Capture 裡還是外部瀏覽器，官方沒有說明。
* `Shell` 也能開網址，隨附腳本兩種寫法都有。
* 依據：隨附腳本

```tcl
OpenURL {https://example.com/} {DEMO}
```

## OpenStartPage

開啟 Capture 的起始頁（Start Page）。隨附腳本把它掛在 Accessories 選單的 Start Page 項目上。

`OpenStartPage`

* 起始頁在前景時，`IsSchematicViewActive` 會回傳 `0`，要先切回電路圖頁面，才能繼續放置或選取物件。
* 依據：隨附腳本

```tcl
OpenStartPage
puts [IsSchematicViewActive]
```

## RefreshStartPage

重新整理起始頁的內容。隨附腳本在使用者點了起始頁上的重新整理連結時呼叫它。

`RefreshStartPage`

* 依據：隨附腳本

```tcl
OpenStartPage
RefreshStartPage
```

## CapCommHandleRemoteRequest

把 socket 收到的請求交給 Capture 在主執行緒執行，外部程式可以透過它呼叫 Capture 的 Tcl 指令。隨附的通訊伺服器和本專案的 bridge 都用它。

`CapCommHandleRemoteRequest 請求清單`

* `請求清單` 有三個元素：要呼叫的指令名稱、傳給它的一個參數、socket。實際執行請求的是隨附套件 `capCommServer` 登記的處理常式，要先載入這個套件。處理常式會把結果寫回 socket，指令失敗時只寫回一句固定的失敗文字，不含原因。
* 每個請求都會在 Session Log 留下一行完整內容。
* 請求指定哪個指令，它就執行哪個，沒有身分驗證。自己寫接收端時，只監聽 `127.0.0.1`，並先檢查指令名稱再轉交。socket 要設成非阻塞模式，否則對方沒送完一行時，整個 Capture 會停住。
* 依據：實測

```tcl
package require capCommServer
proc ::demo_echo {text} { return "got: $text" }
# ::sock 是已連線的 socket，::line 是從它讀到的一行
CapCommHandleRemoteRequest [list ::demo_echo $::line $::sock]
```

## TclScript

在目前的腳本裡執行另一個 Tcl 腳本檔。

`TclScript 腳本路徑`

* 路徑用 `/` 分隔。要用 `\` 時，把整個路徑放在大括號裡。
* 檔案裡的指令會直接執行，包括會修改設計的指令，執行前先確認內容。
* 依據：官方說明

```tcl
TclScript {C:/work/scripts/demo_place.tcl}
```

## Shell

在 Capture 外面開啟檔案、網址或程式。隨附腳本用它打開剛匯出的 PDF、記錄檔和說明文件。

`Shell 程式或檔案 [引數]`

* 隨附腳本幾乎都只給一個參數，也就是檔案路徑或網址。只有一處給兩個參數，寫法是 `Shell {open}` 後面接檔案路徑。
* 會啟動電腦上的外部程式，傳入的路徑要先確認。
* 會不會等外部程式結束才返回，沒有說明。
* 依據：隨附腳本

```tcl
set pdf {C:/work/out/demo.pdf}
if {[file exists $pdf]} { Shell $pdf }
```

## help

從名稱看，顯示 Capture Tcl 指令的說明。可以不帶參數，也可以帶一個字串。

`help [查詢內容]`

* 附錄列的回傳型別是整數。說明文字會顯示在哪裡，沒有確認。
* 名稱要全部小寫，因為 Tcl 指令會區分大小寫。
* 依據：名稱推測

```tcl
help
help {PlaceWire}
```

## Exit

直接關閉 Capture。

`Exit`

* 還沒存檔的修改會一起消失，執行前先存檔。
* Tcl 自己的 `exit` 也會結束整個 Capture，不是只結束腳本。
* `capture_command` 會拒絕這個指令。
* 依據：實測

```tcl
# 會關掉整個 Capture，先確認全部都存檔了
Exit
```
