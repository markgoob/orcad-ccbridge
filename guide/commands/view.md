# 指令參考：畫面與目前位置

[← 全部類別](README.md)

共 17 個指令。座標單位與使用前提見[共通規則](README.md#共通規則)，「依據」的意思見[依據](README.md#依據)。`[ ]` 裡的參數可以省略。範例只檢查過參數個數與括號，沒有執行過。

## ViewPalette

從名稱看，顯示或隱藏工具面板，對應 View > Tool Palette。

`ViewPalette 顯示`

* `顯示` 應該是給 `TRUE` 或 `FALSE`。
* 選單上的同名設定會記在 `CAPTURE.INI`，下次開啟 Capture 仍然有效；沒有實測這個指令會不會也把設定存下來。
* 依據：名稱推測

```tcl
ViewPalette TRUE
```

## ViewToolbar

從名稱看，顯示或隱藏工具列，對應 View > Toolbar。

`ViewToolbar 顯示`

* `顯示` 應該是給 `TRUE` 或 `FALSE`。
* 選單上的同名設定會記在 `CAPTURE.INI`，下次開啟 Capture 仍然有效；沒有實測這個指令會不會也把設定存下來。
* 依據：名稱推測

```tcl
ViewToolbar TRUE
```

## ViewStatusBar

從名稱看，顯示或隱藏視窗下方的狀態列，對應 View > Status Bar。

`ViewStatusBar 顯示`

* `顯示` 應該是給 `TRUE` 或 `FALSE`。
* 選單上的同名設定會記在 `CAPTURE.INI`，下次開啟 Capture 仍然有效；沒有實測這個指令會不會也把設定存下來。
* 依據：名稱推測

```tcl
ViewStatusBar TRUE
```

## ViewGrid

顯示或隱藏頁面上的格點。`TRUE` 是顯示，`FALSE` 是隱藏。

`ViewGrid 顯示`

* 選單上的同名設定在每個頁面各自獨立。
* 依據：官方說明

```tcl
ViewGrid FALSE
```

## ViewGridReference

顯示或隱藏頁面邊緣的參考格標示（grid reference），也就是圖框上的分區編號。`TRUE` 是顯示，`FALSE` 是隱藏。

`ViewGridReference 顯示`

* 依據：官方說明

```tcl
ViewGridReference TRUE
```

## GoToRelative

依位移量移動目前位置，後面以目前位置為準的指令會從新位置起算。

`GoToRelative 位移X 位移Y`

* 不會影響目前的選取。
* 依據：官方說明

```tcl
GoToAbsolute 2.00 1.50
GoToRelative 0.50 0.30
```

## GoToAbsolute

把目前位置設到頁面上的指定座標。要從固定的起點開始一連串相對操作時，先用它定位。

`GoToAbsolute X Y`

* 不會影響目前的選取。
* 依據：官方說明

```tcl
GoToAbsolute 2.00 1.50
```

## GoToGridReference

把目前位置設到指定的參考格，適合依圖框上的分區編號找位置。

`GoToGridReference 水平參考格 垂直參考格`

* 兩個參數都是字串。標示用數字還是字母，由頁面的 Grid Reference 設定決定。
* 依據：官方說明

```tcl
GoToGridReference {3} {C}
```

## GoToBookMark

把目前位置設到指定書籤的左上角。

`GoToBookMark 書籤名稱`

* 手冊的 Go To 對話框說明提到，只能跳到作用中頁面上的書籤。
* 巨集手冊寫成 `GoToBookmark`。Tcl 指令區分大小寫，要照執行檔登記的 `GoToBookMark` 輸入。
* 依據：官方說明

```tcl
GoToBookMark {CHECK_1}
```

## ZoomIn

以目前位置為準放大畫面一級。

`ZoomIn`

* 每次的倍率是偏好設定 Pan and Zoom 分頁裡的縮放係數。
* 依據：官方說明

```tcl
GoToAbsolute 2.00 1.50
ZoomIn
```

## ZoomOut

以目前位置為準縮小畫面一級，看到更大的範圍。

`ZoomOut`

* 每次的倍率是偏好設定 Pan and Zoom 分頁裡的縮放係數。
* 依據：官方說明

```tcl
ZoomOut
```

## ZoomArea

把指定的矩形範圍放大到填滿視窗，兩組座標是矩形的對角。檢查局部接線之前，先用它對準畫面。

`ZoomArea 起點X 起點Y 終點X 終點Y`

* 座標是 X、Y 成對，和 `SelectBlock` 登記的順序不同。
* 依據：官方說明

```tcl
ZoomArea 1.20 0.80 4.60 3.40
```

## ZoomAll

把畫面縮放到看得見整張頁面。開啟頁面或擺放大量物件之後，用它檢查整體版面。

`ZoomAll`

* 範圍依頁面尺寸決定，不看物件放在哪裡。實測內容落在頁面範圍外時，看起來像是沒有反應，把頁面尺寸設對就正常。
* 依據：實測

```tcl
ZoomAll
```

## ZoomSelection

把畫面帶到選取物件所在的範圍，適合在 `FindParts` 這類尋找指令之後使用。沒有選取任何物件時不會有動作。

`ZoomSelection`

* 手冊兩處說法不同，巨集章節說會放大到選取範圍，使用手冊的縮放章節說只移動畫面、不改縮放倍率。
* 依據：官方說明

```tcl
FindParts {U1} TRUE
ZoomSelection
```

## ZoomScale

從名稱看，把畫面設成指定的縮放比例，對應 View > Zoom > Scale。

`ZoomScale 縮放比例`

* 參數是整數。選單的對話框用百分比表示，預設選項從 25% 到 400%；這裡應該也是百分比，沒有實測。
* 依據：名稱推測

```tcl
ZoomScale 150
```

## PrintGrid

從名稱看，和格點的列印或輸出有關。沒有找到說明，實際行為不明。

`PrintGrid`

* 依據：名稱推測

```tcl
PrintGrid
```

## DumpStatusBar

從名稱看，輸出狀態列目前的內容。輸出到哪裡沒有說明。

`DumpStatusBar`

* 依據：名稱推測

```tcl
DumpStatusBar
```
