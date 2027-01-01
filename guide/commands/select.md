# 指令參考：選取與尋找

[← 全部類別](README.md)

共 23 個指令。座標單位與使用前提見[共通規則](README.md#共通規則)，「依據」的意思見[依據](README.md#依據)。`[ ]` 裡的參數可以省略。範例只檢查過參數個數與括號，沒有執行過。

## SelectObject

選取頁面上指定座標處的物件。`Move`、`Rotate`、`SetProperty` 這類指令只處理選取的物件，所以通常先用它選好。

`SelectObject X Y 保留原選取`

* `保留原選取` 給 `FALSE` 會先清掉原本的選取，給 `TRUE` 則保留。
* 實測會選到該點上的所有物件。階層連接埠壓在導線上時，對著接點會同時選到導線與階層連接埠；只想選階層連接埠時，改對著它的原點，前提是那裡沒有別的物件。
* 刪除或修改之前，先用 `GetSelectedObjects` 確認選到幾個、是什麼。
* 依據：實測

```tcl
UnSelectAll
SelectObject 3.20 2.40 FALSE
puts [llength [GetSelectedObjects]]
```

## UnSelectObject

從名稱看，取消選取指定座標處的物件，和 `SelectObject` 相對。

`UnSelectObject X Y`

* 其他已選取的物件會不會受影響，沒有說明也沒有實測。
* 依據：名稱推測

```tcl
UnSelectObject 3.20 2.40
```

## UnSelectAll

取消作用中頁面上的所有選取。適合放在一串選取指令的開頭，避免動到先前選取的物件。

`UnSelectAll`

* 實測 `PlaceWire` 畫完的線會留在選取狀態，做別的操作之前先用這個指令取消。
* 依據：官方說明

```tcl
UnSelectAll
puts [llength [GetSelectedObjects]]
```

## SelectBlock

選取矩形範圍內的物件，矩形由兩個對角決定。要一次搬動或複製一整區時用得到。

`SelectBlock 起點X 終點X 起點Y 終點Y 保留原選取`

* 執行檔登記的順序是兩個 X 在前、兩個 Y 在後，17.2 手冊的巨集語法則是 X、Y 成對，沒有實測哪一種才對。範例讓第二、第三個值相同，兩種順序框到的範圍都一樣。
* 碰到框線就算選到，還是要整個在框內才算，由偏好設定的 Select 分頁決定。
* `保留原選取` 給 `FALSE` 會先清掉原本的選取，給 `TRUE` 則保留。
* 依據：官方說明

```tcl
SelectBlock 1.00 4.00 4.00 6.00 FALSE
puts [llength [GetSelectedObjects]]
```

## SelectAll

選取作用中頁面上的所有物件，用在整頁搬動、複製，或先算出頁面上有多少物件。

`SelectAll`

* 不需要參數，送出就會執行。想查參數格式時，不要直接呼叫它來試。
* 全選之後如果送出 `Delete`，整頁的物件都會被刪掉。
* 依據：官方說明

```tcl
SelectAll
puts [llength [GetSelectedObjects]]
UnSelectAll
```

## SelectObjectById

用資料庫物件的編號選取物件，不必知道它在頁面上的座標。手上已經有 `DboWire` 這類物件時，先用 `GetId` 取得編號再傳進來。

`SelectObjectById 物件編號 [連動選取] [探測]`

* 官方範例用迴圈逐一呼叫，把同一條網路的線段全部選起來。
* `連動選取` 給 `TRUE` 或 `FALSE`，用在和其他工具互相對照選取（cross-probing），省略時是 `TRUE`。
* `探測` 的用途沒有說明；隨附腳本都只傳第一個參數。
* 依據：官方說明

```tcl
set obj [lindex [GetSelectedObjects] 0]
set st [DboState]
if {$obj ne {}} { UnSelectAll ; SelectObjectById [$obj GetId $st] }
$st -delete
```

## GetSelectedObjects

取得目前選取的物件，用來確認選到什麼，或把物件交給資料庫層的方法處理。

`GetSelectedObjects`

* 回傳：由物件組成的 Tcl 清單；沒有選取任何物件時是空清單。
* 要對物件呼叫方法時，先用 `lindex` 從清單取出單一物件。
* 處理之前先看清單長度。實測用 `SelectObject` 對著一個點選取，也可能拿到兩個物件。
* 依據：實測

```tcl
set objs [GetSelectedObjects]
puts [llength $objs]
```

## FindParts

尋找屬性值符合指定字串的零件，並把找到的全部選取。接著用 `SetProperty` 就能一次修改同一類零件。

`FindParts 搜尋字串 區分大小寫`

* `區分大小寫` 給 `TRUE` 時，大小寫也要相同才算符合。
* 找不到符合的物件時不會選取任何東西，修改之前先檢查選取數量。
* Edit > Find 的搜尋字串可以用 `*` 與 `?` 當萬用字元，這個指令是否一樣沒有實測。
* 依據：官方說明

```tcl
FindParts {DEMO} FALSE
puts [llength [GetSelectedObjects]]
```

## FindNets

選取屬性值符合指定字串的網路，例如用網路名稱找出它在頁面上的導線。

`FindNets 搜尋字串 區分大小寫`

* `區分大小寫` 給 `TRUE` 時，大小寫也要相同才算符合。
* 找不到符合的物件時不會選取任何東西，修改之前先檢查選取數量。
* 依據：官方說明

```tcl
FindNets {NET_A} FALSE
ZoomSelection
```

## FindOffPageConnectors

選取屬性名稱或屬性值符合指定字串的跨頁連接器（off-page connector），用來追一個訊號從哪裡接到別頁。

`FindOffPageConnectors 搜尋字串 區分大小寫`

* `區分大小寫` 給 `TRUE` 時，大小寫也要相同才算符合。
* 找不到符合的物件時不會選取任何東西，修改之前先檢查選取數量。
* 依據：官方說明

```tcl
FindOffPageConnectors {NET_A} TRUE
puts [llength [GetSelectedObjects]]
```

## FindHierarchicalPorts

選取屬性值符合指定字串的階層連接埠（hierarchical port），例如依名稱找出某個輸入連接埠。

`FindHierarchicalPorts 搜尋字串 區分大小寫`

* `區分大小寫` 給 `TRUE` 時，大小寫也要相同才算符合。
* 找不到符合的物件時不會選取任何東西，修改之前先檢查選取數量。
* 依據：官方說明

```tcl
FindHierarchicalPorts {IN_1} FALSE
puts [llength [GetSelectedObjects]]
```

## FindBookMarks

選取屬性名稱或屬性值符合指定字串的書籤。只想把目前位置移到書籤時，改用 `GoToBookMark`。

`FindBookMarks 搜尋字串 區分大小寫`

* `區分大小寫` 給 `TRUE` 時，大小寫也要相同才算符合。
* 巨集手冊寫成 `FindBookmarks`。Tcl 指令區分大小寫，要照執行檔登記的 `FindBookMarks` 輸入。
* 依據：官方說明

```tcl
FindBookMarks {CHECK_1} FALSE
```

## FindDRCMarks

選取屬性值符合指定字串的 DRC 標記，用來從檢查結果裡挑出和某個名稱有關的項目。

`FindDRCMarks 搜尋字串 區分大小寫`

* `區分大小寫` 給 `TRUE` 時，大小寫也要相同才算符合。
* 找不到符合的物件時不會選取任何東西，修改之前先檢查選取數量。
* 依據：官方說明

```tcl
FindDRCMarks {U1} FALSE
puts [llength [GetSelectedObjects]]
```

## FindText

選取屬性值符合指定字串的文字物件，例如依內容找出頁面上的某段說明文字。

`FindText 搜尋字串 區分大小寫`

* `區分大小寫` 給 `TRUE` 時，大小寫也要相同才算符合。
* 找不到符合的物件時不會選取任何東西，修改之前先檢查選取數量。
* 依據：官方說明

```tcl
FindText {DEMO NOTE} FALSE
ZoomSelection
```

## FindPins

從名稱看，尋找並選取符合指定字串的零件接腳。參數格式和 `FindParts` 相同。

`FindPins 搜尋字串 區分大小寫`

* 17.4 手冊提到，Find 功能可以依接腳名稱或接腳的屬性值尋找，但沒有實測這個指令會比對哪些欄位。
* 依據：名稱推測

```tcl
FindPins {VIN} FALSE
puts [llength [GetSelectedObjects]]
```

## SetNetPropertySearch

從名稱看，設定尋找網路時是否比對屬性。

`SetNetPropertySearch 設定值`

* 參數是整數，每個值代表什麼沒有說明。
* 依據：名稱推測

```tcl
# 1 只是示範，值的意思沒有說明
SetNetPropertySearch 1
```

## capFindActivateWindow

從名稱看，把尋找結果視窗切到指定物件類型的分頁。

`capFindActivateWindow 物件類型`

* 類型常數在執行檔裡的名稱是 `COrFindFilterDlg_PARTS`、`COrFindFilterDlg_NETS`、`COrFindFilterDlg_DRCS` 等，應該可以寫成 `$::COrFindFilterDlg_PARTS`，但沒有實測。
* 依據：名稱推測

```tcl
capFindActivateWindow $::COrFindFilterDlg_PARTS
```

## capFindAddItem

從名稱看，在尋找結果視窗加入一個項目，讓自己寫的腳本也能把找到的物件列在那裡。

`capFindAddItem 物件類型 物件 階層實例`

* 附錄 A 只列前兩個參數，執行檔登記的是三個；第三個的型別是 `DboInstOccurrence`。
* 類型常數的寫法見 `capFindActivateWindow`，同樣沒有實測。
* 依據：名稱推測

```tcl
set obj [lindex [GetSelectedObjects] 0]
set occ [GetInstanceOccurrence]
if {$obj ne {} && $occ ne {NULL}} { capFindAddItem $::COrFindFilterDlg_PARTS $obj $occ }
```

## capFindSetHeader

從名稱看，設定尋找結果視窗的欄位標題，`物件類型` 指定是哪一個分頁。

`capFindSetHeader 物件類型`

* 參數只有物件類型，標題內容不能從這裡指定。
* 類型常數的寫法見 `capFindActivateWindow`，同樣沒有實測。
* 依據：名稱推測

```tcl
capFindSetHeader $::COrFindFilterDlg_PARTS
```

## CapFindObjects

從名稱看，依物件類型與字串尋找物件，並把結果傳回給腳本。

`CapFindObjects 物件類型 搜尋字串`

* 回傳：附錄列的型別是 Tcl 物件，內容格式沒有說明。
* 名稱開頭是大寫的 `Cap`，和其他 `capFind` 指令不同；Tcl 指令區分大小寫。
* 類型常數的寫法見 `capFindActivateWindow`，同樣沒有實測。
* 依據：名稱推測

```tcl
set found [CapFindObjects $::COrFindFilterDlg_NETS {NET_A}]
puts $found
```

## capFindGetFindOption

從名稱看，讀取尋找功能的某個選項，看它目前是開還是關。

`capFindGetFindOption 選項名稱`

* 回傳：附錄列的型別是布林值。
* 可用的選項名稱沒有說明。執行檔裡和尋找設定放在一起的字串有 `MatchCase`、`Highlight`、`RegularExpression`、`PropertySearch`，但沒有確認這些是不是這裡要填的名稱。
* 依據：名稱推測

```tcl
# 選項名稱是推測的
puts [capFindGetFindOption {MatchCase}]
```

## capFindSetFindOption

從名稱看，開啟或關閉尋找功能的某個選項。

`capFindSetFindOption 選項名稱 選項值`

* `選項值` 的型別是布林值。
* 選項名稱沒有說明，線索見 `capFindGetFindOption`。
* 依據：名稱推測

```tcl
# 選項名稱是推測的；先記下原值，方便改回來
set old [capFindGetFindOption {MatchCase}]
capFindSetFindOption {MatchCase} 1
```

## capFindSaveInCSV

從名稱看，把尋找結果存成 CSV 檔，和尋找結果視窗右鍵選單的 Save as CSV 是同類功能。

`capFindSaveInCSV 搜尋字串`

* 附錄 A 的寫法沒有參數，執行檔登記的寫法則要一個字串參數。
* 選單的 Save as CSV 存完會跳出訊息視窗，顯示檔案位置，要按 OK 才會關掉。沒有實測這個指令會不會跳出同樣的視窗。
* 檔案會存到哪裡沒有說明，會不會覆蓋舊檔也沒有實測。
* 依據：名稱推測

```tcl
# 可能會寫出檔案（位置不明），也可能跳出訊息視窗
capFindSaveInCSV {DEMO}
```
