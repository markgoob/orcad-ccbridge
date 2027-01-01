# 指令參考：屬性與屬性顯示

[← 全部類別](README.md)

共 16 個指令。座標單位與使用前提見[共通規則](README.md#共通規則)，「依據」的意思見[依據](README.md#依據)。`[ ]` 裡的參數可以省略。範例只檢查過參數個數與括號，沒有執行過。

## SetProperty

把目前選取物件的某個屬性改成指定的值，物件上還沒有這個屬性時會新增一個。適合接在 `SelectObject` 或放置指令後面設定屬性。

`SetProperty 屬性名稱 屬性值`

* 同時選了好幾個物件時，每一個都會被改，送出前先確認選取內容。
* 隨附腳本的作法是先用 `SelectObjectById` 選取單一物件，再設定屬性。
* 依據：官方說明

```tcl
SelectObject 3.00 2.00 FALSE
SetProperty {PCB Footprint} {R0402}
SetProperty {DEMO_NOTE} {check}
```

## GetProperty

讀出目前選取物件的某個屬性值。

`GetProperty 屬性名稱`

* 巨集版本有第二個參數，是用來接收屬性值的變數；Tcl 版本只收屬性名稱。
* 附錄沒有列出回傳值，能不能直接拿到屬性值，要先試過再寫進腳本。
* 要可靠地讀出屬性值，可以對物件指標呼叫資料庫層的 `GetEffectivePropStringValue`，實測對零件讀得到值。指標是 `NULL` 時不要呼叫，實測 Capture 會直接當掉，`catch` 也攔不住。
* 依據：官方說明

```tcl
SelectObject 3.00 2.00 FALSE
# 沒有確認過會不會直接回傳屬性值
puts [GetProperty {PCB Footprint}]
```

## RemoveProperty

從目前選取的物件上移除一個屬性。

`RemoveProperty 屬性名稱`

* 同時選了好幾個物件時，每一個物件上的這個屬性都會移除。
* 如果只是不想讓屬性顯示在頁面上，用 `RemoveDisplayProperty`。
* 依據：官方說明

```tcl
# 會真的移除屬性，先確認選到的是要改的物件
SelectObject 3.00 2.00 FALSE
RemoveProperty {DEMO_NOTE}
```

## SetOccProperty

從名稱看，和 `SetProperty` 一樣是設定屬性，但寫在 occurrence 上，不是寫在共用的 instance 上。階層式設計可以重複引用同一張電路圖，每次引用都有自己的 occurrence（階層實例）。

`SetOccProperty 屬性名稱 屬性值`

* 官方沒有說明，隨附腳本也沒用到，寫入後要自己讀回來確認。
* 依據：名稱推測

```tcl
SelectObject 3.00 2.00 FALSE
SetOccProperty {DEMO_NOTE} {check}
```

## GetOccProperty

從名稱看，讀出選取物件在目前這個 occurrence 上的屬性值，和 `SetOccProperty` 成對。

`GetOccProperty 屬性名稱`

* 附錄沒有列出回傳值，能不能直接拿到屬性值沒有確認。
* 依據：名稱推測

```tcl
SelectObject 3.00 2.00 FALSE
puts [GetOccProperty {DEMO_NOTE}]
```

## RemoveOccProperty

從名稱看，移除選取物件在 occurrence 上的屬性。instance 上的同名屬性會不會一起受影響，沒有說明。

`RemoveOccProperty 屬性名稱`

* 依據：名稱推測

```tcl
# 會移除屬性，先確認選到的是要改的物件
SelectObject 3.00 2.00 FALSE
RemoveOccProperty {DEMO_NOTE}
```

## DisplayProperty

把選取物件上還沒顯示的屬性顯示到頁面上，同時指定字型、大小、顏色與方向。

`DisplayProperty 屬性名稱 字型 字高 粗體 斜體 顏色編號 旋轉次數`

* `粗體` 和 `斜體` 給 `TRUE` 或 `FALSE`；`旋轉次數` 每加 1 就多轉 90 度。
* `顏色編號` 1 到 47 是固定的顏色，48 是 Windows 預設色。
* 依據：官方說明

```tcl
SelectObject 3.00 2.00 FALSE
DisplayProperty {Tolerance} {Tahoma} 8 FALSE FALSE 28 0
```

## DisplayPropertyEx

從名稱看，是 `DisplayProperty` 的擴充版，多了字寬、角度、底線、字元集等細部字型設定。

`DisplayPropertyEx 屬性名稱 字型 字高 字寬 行角度 字元角度 粗體 斜體 底線 刪除線 字元集 輸出精度 裁切精度 品質 間距與字族 顏色編號 旋轉次數`

* 附錄裡有四個開關只標了編號；這裡寫的粗體、斜體、底線、刪除線，是照 Windows `LOGFONT` 的欄位順序推測的。
* 用不到細部設定時，用 `DisplayProperty` 就好。
* 依據：名稱推測

```tcl
SelectObject 3.00 2.00 FALSE
DisplayPropertyEx {Tolerance} {Tahoma} 8 0 0 0 FALSE FALSE FALSE FALSE 0 0 0 0 0 48 0
```

## RemoveDisplayProperty

把選取物件上某個已經顯示的屬性從頁面上隱藏起來。

`RemoveDisplayProperty 屬性名稱`

* 要再顯示用 `DisplayProperty`；要把屬性整個拿掉用 `RemoveProperty`。
* 依據：官方說明

```tcl
SelectObject 3.00 2.00 FALSE
RemoveDisplayProperty {Tolerance}
```

## SetDisplayType

從名稱看，改變某個已顯示屬性的呈現方式，例如只顯示值，或名稱和值一起顯示。

`SetDisplayType 屬性名稱 顯示方式`

* `顯示方式` 是整數。資料庫層 `DboDisplayProp` 的同名方法，0 是不顯示、1 是只顯示值、2 是顯示名稱和值、3 是只顯示名稱、4 是有值才顯示名稱和值。這個指令是不是用同一組編號沒有確認。
* 依據：名稱推測

```tcl
SelectObject 3.00 2.00 FALSE
SetDisplayType {Tolerance} 2
```

## AddProperty

從名稱看，替路徑指定的物件新增屬性，不靠目前的選取狀態。

`AddProperty 物件路徑 屬性名稱 屬性值`

* `物件路徑` 的格式沒有說明。要替選取的物件加屬性，用有文件說明的 `SetProperty` 比較確定。
* 依據：名稱推測

```tcl
# 路徑格式沒有說明，這裡只示範參數順序
AddProperty {U1} {DEMO_NOTE} {check}
```

## DeleteProperty

從名稱看，刪除路徑指定的物件上的一個屬性，和 `AddProperty` 成對。

`DeleteProperty 屬性名稱 物件路徑`

* 屬性名稱在前、物件路徑在後，和 `AddProperty` 的順序相反。
* `物件路徑` 的格式沒有說明。要移除選取物件的屬性，用 `RemoveProperty`。
* 依據：名稱推測

```tcl
# 會刪除屬性；路徑格式沒有說明，這裡只示範參數順序
DeleteProperty {DEMO_NOTE} {U1}
```

## ModifyProperty

從名稱看，修改路徑指定的物件上已有的屬性，並用最後一個參數選擇改 instance 還是 occurrence。

`ModifyProperty 物件路徑 屬性名稱 屬性值 層級旗標`

* `層級旗標` 是整數，哪個值代表 occurrence 沒有說明。
* 隨附範例裡有同名的 `::capCommServerMethod::ModifyProperty`，那是範例自己定義的，不是這個指令。
* 依據：名稱推測

```tcl
# 路徑格式與旗標值沒有說明，這裡只示範參數順序
ModifyProperty {U1} {DEMO_NOTE} {done} 0
```

## ShowSpreadsheet

從名稱看，用試算表形式的屬性編輯器（Property Editor）打開選取物件的屬性。

`ShowSpreadsheet`

* 依據：名稱推測

```tcl
SelectObject 3.00 2.00 FALSE
ShowSpreadsheet
```

## SwitchTab

從名稱看，切換屬性編輯器的分頁，例如 Parts、Pins 或 Title Blocks。

`SwitchTab 分頁名稱`

* 可以用的分頁名稱沒有說明，推測和畫面上的分頁文字相同。
* 依據：名稱推測

```tcl
SelectObject 3.00 2.00 FALSE
ShowSpreadsheet
SwitchTab {Pins}
```

## DumpSpreadsheet

從名稱看，把目前的屬性試算表內容寫成檔案。

`DumpSpreadsheet 檔案路徑`

* 輸出格式沒有說明，同名檔案會不會被覆寫也沒有說明，先用新的檔名試。
* 依據：名稱推測

```tcl
ShowSpreadsheet
DumpSpreadsheet {C:/work/out/props_01.txt}
```
