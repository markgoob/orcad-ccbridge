# 指令參考：專案、設計與頁面

[← 全部類別](README.md)

共 38 個指令。座標單位與使用前提見[共通規則](README.md#共通規則)，「依據」的意思見[依據](README.md#依據)。`[ ]` 裡的參數可以省略。範例只檢查過參數個數與括號，沒有執行過。

## Open

在 Capture 裡開啟磁碟上的檔案，最常用來開 `.opj` 專案。它只收檔案路徑，要開電路圖頁面請用 `OPage`。

`Open 檔案路徑`

* 找不到檔案時會跳出對話框，要有人手動關掉，而且每呼叫一次就跳一個。先用 `file isfile` 檢查，不要放進重試迴圈。路徑請寫完整，因為相對路徑是從 Capture 當下的工作目錄算起，而開檔失敗過一次後，這個目錄就可能換掉。
* 直接開 `.dsn`，而旁邊沒有 `.opj` 時，會跳出選擇專案類型的對話框。實測按取消後設計仍會載入，但 `OPage` 會失敗。
* 開啟後，前景不一定是電路圖頁面，作用中的設計也可能換成剛開的這一份。接著用 `OPage` 開頁，再用 `GetActivePMDesign` 取得設計，核對完整路徑。
* 依據：實測

```tcl
set opj {C:/work/DEMO.opj}
if {![file isfile $opj]} { error "找不到 $opj" }
Open $opj
OPage {SCHEMATIC1} {POWER}
```

## OPage

開啟指定電路圖資料夾裡的一頁，並讓它成為作用中視窗。腳本要畫線或放置零件之前，通常先用它開頁。

`OPage 電路圖資料夾 頁面名稱 [階層實例名稱]`

* 它只在專案管理員作用中的設計裡找頁面。如果作用中的是另一份設計，裡面又有同名頁面，就會開到那一份，而且不會報錯。開頁後用 `GetActivePMDesign` 取得設計，再用 `GetName` 核對完整路徑，寫法見該條目的範例。
* 設計沒有 `.opj`，或作用中的設計裡沒有這一頁時會報錯。就算另一份開著的設計有這一頁，結果也一樣。
* 參數順序是資料夾在前、頁面在後，17.2 使用手冊有個例子寫反了。25.1 另外登記了一種呼叫形式，第三個參數可以給 occurrence 編號。選填參數的效果沒有實測。
* 依據：實測

```tcl
OPage {SCHEMATIC1} {POWER}
puts [IsSchematicViewActive]   ;# 1 只表示作用中視窗是電路圖頁面，不代表開對了設計
```

## NDesign

從名稱看，是新增一份設計，和 `NSchematic`（新增電路圖資料夾）、`NPage`（新增頁面）屬於同一組指令。

`NDesign`

* 沒有參數可以指定檔名或資料夾。新檔放在哪裡、會不會跳對話框都沒有查到，先在測試環境試。
* 實測過功能相近的選單 File > New > Design，它會立刻寫出 `.dsn` 與 `.opj`，新設計也會變成作用中的設計。`Capture.ini` 沒有設定專案資料夾時，還會先跳出選資料夾的視窗。這個指令的行為是否相同，沒有確認。
* 依據：名稱推測

```tcl
# 可能會在磁碟上建立新檔，先在測試環境試
NDesign
```

## NSchematic

在專案管理員選取的設計裡新增一個電路圖資料夾（schematic folder），參數是新資料夾的名稱。

`NSchematic 電路圖資料夾`

* 呼叫前先用 `SelectPMItem` 選取設計檔。
* 依據：官方說明

```tcl
SelectPMItem {./demo.dsn}
NSchematic {ANALOG}
```

## NPage

在指定的電路圖資料夾裡新增一頁。

`NPage 電路圖資料夾 頁面名稱`

* 官方的作法是先用 `SelectPMItem` 選取同一個資料夾，再呼叫它。
* 依據：官方說明

```tcl
SelectPMItem {ANALOG}
NPage {ANALOG} {POWER}
OPage {ANALOG} {POWER}
```

## CloseProject

名稱的意思是關閉專案，但實測關掉的是作用中的頁面，設計仍然開著。要關閉設計，請手動按選單 File > Close Project，再確認設計真的已經關閉。

`CloseProject`

* 頁面有未存檔的修改時會跳出存檔詢問，要有人回答才會繼續。答「否」會丟掉沒存的修改。
* 實測再呼叫一次也沒有報錯，但設計還是開著，所以不能把沒有報錯當成已經關閉。
* 另一次實測在跳出詢問時選擇不存檔，重新開啟專案後，讀回的是磁碟上的版本。那一次沒有確認設計是不是真的關了，所以關閉後要自己確認。
* 依據：實測

```tcl
# 有未存檔的修改會跳出詢問框，先存檔
CloseProject
puts [GetActivePMDesign]   ;# 不是 NULL 就表示還有設計開著
```

## SelectPMItem

在專案管理員裡選取一個項目，例如設計檔、電路圖資料夾或頁面。用 `Menu` 執行專案管理員的選單功能，或呼叫 `NSchematic` 這類指令之前，先用它選好對象。

`SelectPMItem 項目名稱`

* 設計檔寫成 `./檔名.dsn`，資料夾直接寫名稱，頁面可以寫成 `資料夾/頁面`。`Design Resources`、`Design Cache` 這些節點也能選。
* 找不到項目時會怎樣，沒有查到。隨附腳本有幾處用 `catch` 包住它。
* 依據：官方說明

```tcl
SelectPMItem {./demo.dsn}
SelectPMItem {SCHEMATIC1/POWER}
```

## GetSelectedPMItems

讀出專案管理員目前選取的項目，可以用來判斷使用者選取的是設計、電路圖資料夾、頁面還是零件庫。

`GetSelectedPMItems`

* 回傳：Tcl 清單。電路圖資料夾、頁面、零件庫裡的 package 是資料庫物件，設計檔與 `.olb` 是路徑字串。
* 要分辨這兩種元素，就用 `catch` 呼叫 `GetObjectType`。成功的是物件，失敗的當成檔案路徑處理。
* 依據：官方說明

```tcl
foreach item [GetSelectedPMItems] {
    if {[catch {$item GetObjectType} type]} { puts "檔案 $item" } else { puts "物件類型 $type" }
}
```

## GetPMItemName

從名稱看，讀取專案管理員項目的名稱，應該是指目前選取的項目。

`GetPMItemName`

* 附錄沒有標示回傳型別。要讀選取的項目，可以改用有官方範例的 `GetSelectedPMItems`。
* 依據：名稱推測

```tcl
SelectPMItem {./demo.dsn}
puts [GetPMItemName]
```

## GetPMItemType

從名稱看，讀取專案管理員項目的類型，應該是指目前選取的項目。

`GetPMItemType`

* 附錄沒有標示回傳型別，也沒有列出有哪些類型。可以改用 `GetSelectedPMItems` 取得項目，再對物件呼叫 `GetObjectType`。
* 依據：名稱推測

```tcl
SelectPMItem {SCHEMATIC1}
puts [GetPMItemType]
```

## GetActivePM

取得作用中的專案管理員文件物件。`COrPMPageIter_sNewPMPageIter` 這類走訪指令的第一個參數就是它。

`GetActivePM`

* 回傳：`COrCapturePMDoc` 物件。
* 這不是設計本身，要讀設計內容請用 `GetActivePMDesign`。
* 依據：隨附腳本

```tcl
set pm [GetActivePM]
set it [COrPMPageIter_sNewPMPageIter $pm $::COrCapPMIter_ALL 0]
set page [$it NextPage]
delete_COrPMPageIter $it
```

## GetActiveOpjName

取得作用中專案的 `.opj` 完整路徑。腳本要把輸出檔放在專案旁邊時，可以用它算出資料夾。

`GetActiveOpjName`

* 回傳：路徑字串。
* 官方範例用 `catch` 包住這個呼叫，隨附腳本也會先檢查是不是空字串。
* 依據：官方說明

```tcl
if {![catch {GetActiveOpjName} opj] && $opj ne ""} {
    puts [file dirname $opj]
}
```

## GetActivePMDesign

取得專案管理員作用中的設計。讀寫設計資料庫的腳本通常從這裡開始。

`GetActivePMDesign`

* 回傳：`DboDesign` 物件。專案管理員沒有作用中的設計時回傳 `NULL`。
* 先確認不是 `NULL` 再呼叫方法。對 `NULL` 呼叫方法會讓 Capture 當掉，`catch` 攔不住。
* 同時開著多份設計時，只回傳作用中的那一份，使用者點別的視窗就可能換成另一份。改內容之前，先用 `GetName` 比對完整路徑。
* 頁面在前景時，`DboSession` 的 `GetActiveDesign` 會回傳 `NULL`，但這個指令仍然拿得到設計。
* 依據：實測

```tcl
set design [GetActivePMDesign]
if {$design eq "NULL"} { error {沒有作用中的設計} }
set name [DboTclHelper_sMakeCString] ; $design GetName $name
puts [DboTclHelper_sGetConstCharPtr $name]
```

## GetActivePage

取得作用中視窗顯示的電路圖頁面，接著就能走訪頁面上的零件、導線等資料庫物件。

`GetActivePage`

* 回傳：`DboPage` 物件。
* 沒有作用中的電路圖頁面時（例如只開著起始頁 Start Page），會丟出 Tcl 錯誤，可以用 `catch` 攔住。
* 呼叫方法之前先確認不是 `NULL`。對 `NULL` 呼叫方法會讓 Capture 當掉，`catch` 攔不住。
* 依據：實測

```tcl
set page [GetActivePage]
if {$page eq "NULL"} { error {沒有作用中的頁面} }
set name [DboTclHelper_sMakeCString] ; $page GetName $name
puts [DboTclHelper_sGetConstCharPtr $name]
```

## GetPageNumber

從名稱看，取得頁碼，應該是指作用中的頁面。

`GetPageNumber [輸入字串]`

* 選填參數是字串，用途沒有查到。附錄也沒有標示回傳型別。
* 隨附腳本 `capAnnotateHBlockPageNumber.tcl` 裡有同名的 `proc`，收兩個參數，讀的是標題欄（title block）的頁碼屬性，和這個指令不同。17.2 的 `capDB` 資料夾裡另有一份，把同名的 `proc` 定義在全域命名空間，用 `source` 載入後會蓋掉這個指令。
* 依據：名稱推測

```tcl
puts [GetPageNumber]
```

## GetInstanceOccurrence

取得作用中頁面所在的階層實例（occurrence）。在階層式設計裡，同一張電路圖可以引用多次。要讀寫零件在某一次引用裡的屬性，就先用它取得上層的階層實例。

`GetInstanceOccurrence`

* 回傳：`DboInstOccurrence` 物件，隨附腳本會先檢查是不是 `NULL`。
* 把取得的物件交給零件的 `GetObjectOccurrence`，就能得到該零件在這一層的 occurrence。
* 依據：官方說明

```tcl
# 先在頁面上選一個零件
set parent [GetInstanceOccurrence]
set part [lindex [GetSelectedObjects] 0]
if {$parent ne "NULL" && $part ne "" && $part ne "NULL"} { puts [$part GetObjectOccurrence $parent] }
```

## GetActiveView

從名稱看，取得作用中視窗的檢視物件。

`GetActiveView`

* 回傳：附錄列的型別是 `CView` 物件。
* 拿到這個物件後能做什麼，官方文件與隨附腳本都沒有示範。如果只是要知道前景是不是電路圖頁面，用 `IsSchematicViewActive`。
* 依據：名稱推測

```tcl
set view [GetActiveView]
```

## capGetActiveDocument

取得作用中視窗背後的文件物件。隨附的符號編輯器腳本用它找出使用者正在編輯哪一個分頁。

`capGetActiveDocument`

* 回傳：`CDocument` 物件，隨附腳本會先檢查是不是 `NULL`。
* 這是視窗層的物件，不是 `DboDesign` 或 `DboPage`。要讀設計內容請用 `GetActivePMDesign` 或 `GetActivePage`。
* 依據：隨附腳本

```tcl
set doc [capGetActiveDocument]
if {$doc ne "NULL"} { puts [orPrm::GetWidgetId $doc] }
```

## IsDocModified

從名稱看，查詢作用中的文件有沒有未存檔的修改。

`IsDocModified`

* 回傳：附錄列的型別是整數。
* 沒有實測過，不要只憑它決定是否放棄未存檔的修改。
* 依據：名稱推測

```tcl
puts [IsDocModified]
```

## IsSchematicViewActive

查詢作用中視窗是不是電路圖頁面。呼叫放置、選取這類指令之前先查一次，可以先排除最常見的失敗原因。

`IsSchematicViewActive`

* 回傳：是電路圖頁面時回傳 `1`，否則回傳 `0`。
* 專案開著，不代表會回傳 `1`。就算頁面已經打開，只要前景是起始頁（Start Page），仍然會回傳 `0`。這時可以用 `OPage` 開頁，再核對開到的是哪一份設計。
* 它只看作用中的視窗，回傳 `0` 不代表沒有其他頁面開著。刪除還開著的頁面會讓 Capture 當掉，所以刪頁之前不能只靠它判斷。
* 依據：實測

```tcl
if {[IsSchematicViewActive] != 1} { OPage {SCHEMATIC1} {POWER} }
```

## GetLastMouseClickPointOnPage

取得使用者最後一次在頁面上按下滑鼠的位置。腳本可以讓使用者先點一下，再用它讀出位置，把物件或文字放到那裡。

`GetLastMouseClickPointOnPage`

* 回傳：兩個數字的 Tcl 清單，依序是 X、Y。
* 官方範例與隨附腳本都用 `catch` 包住它，並處理讀不到位置的情況。
* 應用說明把值乘上頁面的 `GetPhysicalGranularity`、加 0.5 後取整數，才拿來設定顯示屬性的位置。這個換算沒有實測。
* 依據：官方說明

```tcl
if {[catch {GetLastMouseClickPointOnPage} point]} { error {讀不到點擊位置} }
puts "X=[lindex $point 0] Y=[lindex $point 1]"
```

## capCloseChildViews

關閉開著的子視窗。隨附腳本把它登記成「關閉全部子視窗」這個選單動作。

`capCloseChildViews [保留的文件]`

* 選填參數是 `CDocument` 物件。從登記的參數名稱看，是用來指定不要關的那一份。
* 沒有查到它遇到未存檔的修改時會怎麼處理，呼叫前先存檔。
* 依據：隨附腳本

```tcl
# 會關掉開著的頁面，先存檔
capCloseChildViews
```

## capCloseChildViewsExceptCurrent

關閉目前這個視窗以外的子視窗。隨附腳本把它登記成「關閉其他子視窗」這個選單動作。

`capCloseChildViewsExceptCurrent`

* 沒有查到它遇到未存檔的修改時會怎麼處理，呼叫前先存檔。
* 依據：隨附腳本

```tcl
# 會關掉其他開著的頁面，先存檔
capCloseChildViewsExceptCurrent
```

## EnableAllButCurrentWindowCloseMenu

查詢「關閉其他子視窗」這個選單項目現在能不能用。名稱雖然有 Enable，隨附腳本只讀它的回傳值，用來決定選單項目能不能按。

`EnableAllButCurrentWindowCloseMenu`

* 回傳：可以使用時回傳 `1`。
* 實際關閉視窗的是 `capCloseChildViewsExceptCurrent`。
* 依據：隨附腳本

```tcl
if {[EnableAllButCurrentWindowCloseMenu] == 1} {
    # 會關掉其他開著的頁面，先存檔
    capCloseChildViewsExceptCurrent
}
```

## EnableAllWindowCloseMenu

查詢「關閉全部子視窗」這個選單項目現在能不能用，和 `EnableAllButCurrentWindowCloseMenu` 一樣只是讀取狀態。

`EnableAllWindowCloseMenu`

* 回傳：可以使用時回傳 `1`。
* 實際關閉視窗的是 `capCloseChildViews`。
* 依據：隨附腳本

```tcl
if {[EnableAllWindowCloseMenu] == 1} {
    # 會關掉開著的頁面，先存檔
    capCloseChildViews
}
```

## capSaveCompleteProject

把目前的專案另存到別的資料夾，隨附的另存專案視窗與封存專案視窗都呼叫它。專案參照的其他檔案要不要一起複製，不由參數決定，隨附腳本是先用選項 `FMM_COPY_MODE` 設定。

`capSaveCompleteProject 目的資料夾 [專案名稱] [複製設計檔] [設計檔改用專案名稱]`

* 隨附的視窗規定專案名稱要帶 `.opj`，封存時則傳空字串。
* 後兩個開關給 `1` 或 `0`，分別決定要不要把 `.dsn` 複製到專案資料夾，以及 `.dsn` 要不要改成和專案同名。附錄列的是另一組參數（最多六個），這裡以執行檔登記的四個為準。
* 會寫入磁碟。目的資料夾有同名檔案時會怎麼處理，沒有查到。先指定空資料夾。
* 依據：隨附腳本

```tcl
# 會在目的資料夾寫入檔案，先確認是空資料夾
capSaveCompleteProject {C:/work/DEMO_copy} {DEMO_copy.opj} 1 1
```

## AddFileToOutputFolder

把一個檔案加到專案管理員的 Outputs 資料夾，讓使用者在專案裡看得到。

`AddFileToOutputFolder 檔案路徑 [檔案類型]`

* 隨附的 BOM 腳本先把報表寫好，才呼叫它，並用 `catch` 包住。
* 檔案類型是整數，附錄列的預設值是 `-1`，其他值的意思沒有查到。
* 依據：隨附腳本

```tcl
set bom {C:/work/DEMO_bom.csv}
if {[file isfile $bom]} { AddFileToOutputFolder $bom }
```

## CreateTestBench

從名稱看，替目前的設計建立測試平台（test bench），對應選單 Tools > Test Bench > Create Test Bench。測試平台是從主設計分出來的專案，用來單獨模擬其中一部分電路。

`CreateTestBench [測試平台名稱]`

* 使用手冊說這項功能需要 Capture CIS 授權，從選單建立時要先在專案管理員選取設計檔。
* 省略名稱時會不會跳出輸入框，沒有查到。
* 依據：名稱推測

```tcl
SelectPMItem {./demo.dsn}
CreateTestBench {TB_POWER}
```

## DumpPage

從名稱看，把目前頁面的內容輸出到指定位置。

`DumpPage 輸出位置`

* 輸出格式，以及參數要給檔案還是資料夾，都沒有查到。
* 依據：名稱推測

```tcl
# 用還不存在的檔名，避免蓋掉既有檔案
DumpPage {C:/work/page_dump.txt}
```

## SetDesignDumpFile

從名稱看，設定設計傾印檔的名稱，和 `GetDesignDumpFile` 成對。

`SetDesignDumpFile 設計傾印檔`

* 執行檔登記的參數名稱是設計名稱，所以要給的也可能是設計，而不是輸出檔。沒有實測。
* 依據：名稱推測

```tcl
SetDesignDumpFile {C:/work/design_dump.txt}
puts [GetDesignDumpFile]
```

## GetDesignDumpFile

從名稱看，讀回 `SetDesignDumpFile` 設定的設計傾印檔名稱。

`GetDesignDumpFile`

* 回傳：附錄列的型別是字串。
* 依據：名稱推測

```tcl
puts [GetDesignDumpFile]
```

## svsDiffDesigns

比對兩份 `.dsn` 設計的差異，也可以只比對其中一個電路圖資料夾或一頁。隨附的設計比對視窗（Difference Viewer）就是呼叫它。

`svsDiffDesigns 來源設計路徑 目標設計路徑 [比對模式] [比對範圍] [來源範圍名稱] [目標範圍名稱] [ECO模式]`

* 比對模式給 `0` 時比對 instance，給 `1` 時比對 occurrence。
* 比對範圍給 `SCHEMATIC_VIEW` 時，後面兩個名稱是電路圖資料夾。給 `SCHEMATIC_PAGE` 時，名稱寫成 `資料夾!頁面`。
* 附錄只列到四個參數，第四個是 ECO 模式。執行檔登記了七個，ECO 模式排在最後，用途沒有查到。
* 依據：隨附腳本

```tcl
svsDiffDesigns {C:/work/DEMO_A.dsn} {C:/work/DEMO_B.dsn} 0
svsDiffDesigns {C:/work/DEMO_A.dsn} {C:/work/DEMO_B.dsn} 0 SCHEMATIC_PAGE {SCHEMATIC1!POWER} {SCHEMATIC1!POWER}
```

## capBatchAnnotate

從名稱與參數看，用途是不開對話框就重新編排設計裡的零件編號（annotate）。多數參數和 Annotate 對話框的選項對得上。

`capBatchAnnotate [範圍 更新方式 合併屬性字串 附加合併屬性字串 從頭編號 保留頁碼 更新零件實例 含非基本零件 保留單元代號 保留使用者修改 編排外部設計實例]`

* 只有兩種呼叫形式，不帶參數或 11 個全給。第三、四個是字串，其餘是整數，各個數值的意思沒有查到。
* 可能改掉整份設計的零件編號，先用複本試。
* 依據：名稱推測

```tcl
# 可能改掉整份設計的零件編號，先用複本試
capBatchAnnotate
```

## COrPMPageIter_sNewPMPageIter

建立走訪物件，用來逐一取得專案管理員裡的頁面。可以取全部頁面，也可以只取使用者選取的頁面。隨附的 DRC 腳本用它決定要檢查哪些頁。

`COrPMPageIter_sNewPMPageIter 專案管理員文件 選取範圍 依實體處理`

* 回傳：`COrPMPageIter` 物件。用 `NextPage` 依序取得 `DboPage`，取完時回傳 `NULL`。
* 選取範圍給 `$::COrCapPMIter_ALL` 或 `$::COrCapPMIter_SELECTED`。
* 第三個參數在隨附腳本裡都是 `0`，給 `1` 的效果沒有查到。
* 用完以 `delete_COrPMPageIter` 釋放。
* 依據：隨附腳本

```tcl
set it [COrPMPageIter_sNewPMPageIter [GetActivePM] $::COrCapPMIter_SELECTED 0]
for {set page [$it NextPage]} {$page ne "NULL"} {set page [$it NextPage]} { puts $page }
delete_COrPMPageIter $it
```

## COrPMInstanceIter_sNewPMInstanceIter

從名稱看，建立走訪物件，用來逐一取得零件實例。用法應該和 `COrPMPageIter_sNewPMPageIter` 相同，那個指令有腳本範例。

`COrPMInstanceIter_sNewPMInstanceIter 專案管理員文件 選取範圍 依實體處理`

* 回傳：附錄列的型別是 `COrPMInstanceIter` 物件，用它的 `NextInstance` 取得 `DboPartInst`。
* 取完時的回傳值沒有實測，寫迴圈時要加次數上限。
* 用完以 `delete_COrPMInstanceIter` 釋放。
* 依據：名稱推測

```tcl
set it [COrPMInstanceIter_sNewPMInstanceIter [GetActivePM] $::COrCapPMIter_SELECTED 0]
set inst [$it NextInstance]
delete_COrPMInstanceIter $it
```

## COrPMOccurrenceIter_sNewPMOccurenceIter

從名稱看，建立走訪物件，用來逐一取得階層實例（occurrence）。和取頁面、零件實例的指令相比，少了最後一個參數。

`COrPMOccurrenceIter_sNewPMOccurenceIter 專案管理員文件 選取範圍`

* 回傳：附錄列的型別是 `COrPMOccurrenceIter` 物件，用它的 `NextOccurrence` 取得 `DboInstOccurrence`。
* 指令名稱後半段的 `Occurence` 是官方少拼了一個 r，要照原樣輸入。
* 取完時的回傳值沒有實測，寫迴圈時要加次數上限。
* 用完以 `delete_COrPMOccurrenceIter` 釋放。
* 依據：名稱推測

```tcl
set it [COrPMOccurrenceIter_sNewPMOccurenceIter [GetActivePM] $::COrCapPMIter_ALL]
set occ [$it NextOccurrence]
delete_COrPMOccurrenceIter $it
```

## COrPMLibPackageIter_sNewPMLibPackageIter

從名稱看，建立走訪物件，用來逐一取得零件庫裡的 package，對象應該是專案管理員裡的零件庫。

`COrPMLibPackageIter_sNewPMLibPackageIter 專案管理員文件 選取範圍`

* 回傳：附錄列的型別是 `COrPMLibPackageIter` 物件，用它的 `NextPackage` 取得 `DboPackage`，用 `GetCount` 取得數量。
* 取完時的回傳值沒有實測，寫迴圈時要加次數上限。
* 用完以 `delete_COrPMLibPackageIter` 釋放。
* 依據：名稱推測

```tcl
set it [COrPMLibPackageIter_sNewPMLibPackageIter [GetActivePM] $::COrCapPMIter_SELECTED]
puts [$it GetCount]
delete_COrPMLibPackageIter $it
```

## COrPMLibSymbolIter_sNewPMLibSymbolIter

從名稱看，建立走訪物件，用來逐一取得零件庫裡的符號，對象應該是專案管理員裡的零件庫。

`COrPMLibSymbolIter_sNewPMLibSymbolIter 專案管理員文件 選取範圍`

* 回傳：附錄列的型別是 `COrPMLibSymbolIter` 物件，用它的 `NextSymbol` 取得 `DboSymbol`，用 `GetCount` 取得數量。
* 取完時的回傳值沒有實測，寫迴圈時要加次數上限。
* 用完以 `delete_COrPMLibSymbolIter` 釋放。
* 依據：名稱推測

```tcl
set it [COrPMLibSymbolIter_sNewPMLibSymbolIter [GetActivePM] $::COrCapPMIter_SELECTED]
set symbol [$it NextSymbol]
delete_COrPMLibSymbolIter $it
```
