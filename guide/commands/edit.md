# 指令參考：編輯、外觀與前後順序

[← 全部類別](README.md)

共 24 個指令。座標單位與使用前提見[共通規則](README.md#共通規則)，「依據」的意思見[依據](README.md#依據)。`[ ]` 裡的參數可以省略。範例只檢查過參數個數與括號，沒有執行過。

## Cut

把選取的物件從頁面移除並放進剪貼簿，之後可以用 `Paste` 貼到別的位置或別的頁面。

`Cut`

* 用剪下再貼上的方式搬動物件時，instance（零件實例）的屬性會保留，occurrence（階層實例）的屬性會清掉。
* 執行之後沒有任何物件處於選取狀態。
* 依據：官方說明

```tcl
# 會把選取的物件從頁面移除，先確認選取內容
SelectObject 3.20 2.40 FALSE
Cut
Paste 1.50 0.50
```

## Copy

把選取的物件複製到剪貼簿，頁面內容不變。接著用 `Paste` 貼出副本。

`Copy`

* 用的是 Windows 剪貼簿，可以跨頁面貼上。
* 依據：官方說明

```tcl
SelectObject 3.20 2.40 FALSE
Copy
Paste 1.50 0.50
```

## Paste

把剪貼簿裡的物件貼到目前位置加上位移的地方。貼上的物件會保持選取，方便接著搬動或設定屬性。

`Paste 位移X 位移Y`

* 目前位置也會移到貼上的地方，連續呼叫時下一次從新位置起算。
* 貼上的零件會不會沿用原本的零件編號，由偏好設定 Miscellaneous 分頁的 Auto Reference 選項決定。
* 依據：官方說明

```tcl
SelectObject 3.20 2.40 FALSE
Copy
Paste 1.50 0.50
```

## Delete

刪除選取的物件。和 `Cut` 不同，刪掉的內容不會留在剪貼簿。

`Delete`

* 刪的是全部選取的物件。實測想刪壓在導線上的階層連接埠，結果導線也被刪掉；動手前先確認選到幾個、各是什麼，可以用 `capture_inspect(what="selection")` 看類型與名稱。
* 不需要參數，送出就會執行。剛用 `PlaceWire` 畫好的線還在選取狀態，這時送出會把它刪掉。
* 誤刪時可以試 Edit > Undo，實測救回過誤刪的導線。但另一次用它復原一批擺放零件與畫線的動作時沒有效果，所以復原之後要讀回來確認。
* 依據：實測

```tcl
# 會刪掉選取的物件。這裡只檢查數量，實際使用時還要核對選到的是什麼
SelectObject 3.20 2.40 FALSE
if {[llength [GetSelectedObjects]] == 1} { Delete }
```

## Move

依指定的位移搬動選取的物件，例如把整組零件往右移半吋。

`Move 位移X 位移Y 保持正交`

* `保持正交` 給 `TRUE` 時，連著的線會跟著拉伸並維持水平或垂直；給 `FALSE` 也會拉伸，但線可能變斜。
* 手冊對 `Move` 與 `Drag` 的說明相同，兩者差在哪裡沒有實測。
* 依據：官方說明

```tcl
SelectObject 3.20 2.40 FALSE
Move 0.50 0.00 TRUE
```

## Duplicate

在目前位置加上位移的地方建立選取物件的副本，省去先 `Copy` 再 `Paste`。

`Duplicate 位移X 位移Y`

* 執行之後選取的是新的副本，目前位置也移到那裡。
* 依據：官方說明

```tcl
SelectObject 3.20 2.40 FALSE
Duplicate 1.50 0.00
```

## Drag

依指定的位移拖曳選取的物件，連著的線會跟著拉伸以維持連線。

`Drag 位移X 位移Y 保持正交`

* `保持正交` 給 `TRUE` 時，連著的線會跟著拉伸並維持水平或垂直；給 `FALSE` 也會拉伸，但線可能變斜。
* 隨附的物件對齊腳本在第三個參數傳 `-1`，不是 `TRUE` 或 `FALSE`，意思沒有說明。
* 手冊對 `Drag` 與 `Move` 的說明相同，兩者差在哪裡沒有實測。
* 依據：官方說明

```tcl
SelectObject 3.20 2.40 FALSE
Drag 0.00 0.50 TRUE
```

## Rotate

把選取的物件逆時針旋轉 90 度。選取多個時整組一起轉，不是各自原地轉。

`Rotate`

* 標題欄（title block）與圖片不能旋轉。
* 隨附的 Context-Aware Rotate 腳本會先把選項 `RotateInstPropInContext` 設成 `ON` 再呼叫這個指令，轉完改回原值。
* 依據：官方說明

```tcl
SelectObject 3.20 2.40 FALSE
Rotate
```

## MirrorVertical

把選取的物件上下翻轉。

`MirrorVertical`

* 選取多個時整組一起翻轉，不是各自翻轉。
* 標題欄、文字與圖片不能鏡射。
* 依據：官方說明

```tcl
SelectObject 3.20 2.40 FALSE
MirrorVertical
```

## MirrorHorizontal

把選取的物件左右翻轉，例如讓接腳朝向另一側。

`MirrorHorizontal`

* 選取多個時整組一起翻轉，不是各自翻轉。
* 標題欄、文字與圖片不能鏡射。
* 依據：官方說明

```tcl
SelectObject 3.20 2.40 FALSE
MirrorHorizontal
```

## Group

從名稱看，把選取的物件組成一個群組。

`Group`

* 要拆開時用 `Ungroup`。
* 依據：名稱推測

```tcl
SelectBlock 1.00 4.00 4.00 6.00 FALSE
Group
```

## Ungroup

從名稱看，把選取的群組拆回個別物件。

`Ungroup`

* 17.4 使用手冊的快速鍵表有 Ctrl+U 解除群組，應該是同一個功能。
* 依據：名稱推測

```tcl
SelectObject 3.20 2.40 FALSE
Ungroup
```

## BringToFront

把選取的圖形移到最上層，圖形被別的圖形蓋住時會用到。

`BringToFront`

* 隨附腳本只在選取的全是圖形、說明文字或圖片時才啟用這個功能，零件與導線不在內。
* 依據：隨附腳本

```tcl
SelectObject 3.20 2.40 FALSE
BringToFront
```

## BringForward

把選取的圖形往上移一層。要直接移到最上層時用 `BringToFront`。

`BringForward`

* 隨附腳本只在選取的全是圖形、說明文字或圖片時才啟用這個功能，零件與導線不在內。
* 依據：隨附腳本

```tcl
SelectObject 3.20 2.40 FALSE
BringForward
```

## SendToBack

把選取的圖形移到最下層，例如讓底色方框退到說明文字後面。

`SendToBack`

* 隨附腳本只在選取的全是圖形、說明文字或圖片時才啟用這個功能，零件與導線不在內。
* 依據：隨附腳本

```tcl
SelectObject 3.20 2.40 FALSE
SendToBack
```

## SendBackward

把選取的圖形往下移一層。要直接移到最下層時用 `SendToBack`。

`SendBackward`

* 隨附腳本只在選取的全是圖形、說明文字或圖片時才啟用這個功能，零件與導線不在內。
* 依據：隨附腳本

```tcl
SelectObject 3.20 2.40 FALSE
SendBackward
```

## SetColor

替選取的物件換顏色，顏色用編號指定。一起選到的物件如果不能設定顏色，會維持原樣。

`SetColor 顏色編號`

* 編號 1 到 47 各是一個固定顏色，例如 8 是紅色、28 是藍色、40 是黑色；48 是 Windows 預設顏色。
* 依據：官方說明

```tcl
SelectObject 3.20 2.40 FALSE
SetColor 28
```

## SetLineStyle

替選取的物件換線型，例如把方框改成虛線。一起選到的物件如果沒有線型可以設定，會維持原樣。

`SetLineStyle 線型編號`

* 手冊沒有列出編號。資料庫層的線型常數有 `$::DboValue_SOLID_LINE`、`$::DboValue_DASH_LINE`、`$::DboValue_DOT_LINE`，這裡應該可以沿用，但沒有實測。
* 依據：官方說明

```tcl
SelectObject 3.20 2.40 FALSE
SetLineStyle $::DboValue_DASH_LINE
```

## SetLineWidth

調整選取物件的線條粗細，例如把某個方框加粗。不能設定線寬的物件會維持原樣。

`SetLineWidth 線寬編號`

* 手冊沒有列出編號。資料庫層的線寬常數有 `$::DboValue_THIN_WIDTH`、`$::DboValue_MEDIUM_WIDTH`、`$::DboValue_WIDE_WIDTH`，這裡應該可以沿用，但沒有實測。
* 依據：官方說明

```tcl
SelectObject 3.20 2.40 FALSE
SetLineWidth $::DboValue_MEDIUM_WIDTH
```

## SetFillStyle

設定選取圖形的填滿方式，可以是實心、空心或花紋，適用於矩形、橢圓與多邊形。其他一起選到的物件會維持原樣。

`SetFillStyle 填滿樣式編號`

* 手冊沒有列出編號。資料庫層的填滿樣式常數有 `$::DboValue_SOLID_FILL`、`$::DboValue_HOLLOW_FILL`、`$::DboValue_HATCHED_FILL`，這裡應該可以沿用，但沒有實測。
* 依據：官方說明

```tcl
SelectObject 3.20 2.40 FALSE
SetFillStyle $::DboValue_HOLLOW_FILL
```

## SetHatchStyle

設定選取圖形填滿時用的花紋，例如斜線或交叉線。應該要先用 `SetFillStyle` 改成花紋填滿才看得到，這一點是推測。不能填滿的物件會維持原樣。

`SetHatchStyle 花紋編號`

* 手冊沒有列出編號。資料庫層的花紋常數有 `$::DboValue_HORIZONTAL_HATCH`、`$::DboValue_VERTICAL_HATCH`、`$::DboValue_TWOWAY_HATCH`，這裡應該可以沿用，但沒有實測。
* 依據：官方說明

```tcl
SelectObject 3.20 2.40 FALSE
SetFillStyle $::DboValue_HATCHED_FILL
SetHatchStyle $::DboValue_TWOWAY_HATCH
```

## SetFont

改變選取物件的字型、字高，以及是否使用粗體與斜體。

`SetFont 字型 字高 粗體 斜體`

* 17.2 手冊把第二個參數說成顏色編號，執行檔與附錄 A 登記的都是字高。
* 四個參數都要給，手冊的範例少了最後一個。
* `粗體` 與 `斜體` 給 `TRUE` 或 `FALSE`；字高的單位沒有說明。
* 依據：官方說明

```tcl
SelectObject 3.20 2.40 FALSE
SetFont {Courier New} 10 TRUE FALSE
```

## SetFontEx

從名稱看，和 `SetFont` 一樣設定選取物件的字型，另外可以指定字寬、角度、字元集等細項。

`SetFontEx 字型 字高 字寬 行角度 字元角度 粗體 斜體 底線 刪除線 字元集 輸出精度 裁切精度 品質 間距與字族`

* 參數的排列和 Windows 的 `LOGFONT` 結構相近。執行檔沒有寫明四個開關的意思，這裡寫成粗體、斜體、底線、刪除線，是依這個結構的順序推測的。
* 只需要字型、字高、粗體與斜體時，用 `SetFont` 就夠。
* 依據：名稱推測

```tcl
SelectObject 3.20 2.40 FALSE
SetFontEx {Courier New} 10 0 0 0 FALSE FALSE FALSE FALSE 0 0 0 0 0
```

## ReplacePart

把選取的零件換成零件庫裡的另一個零件或另一個視圖，例如在 Normal 與 Convert 視圖之間切換，或改用別的零件庫。

`ReplacePart 零件庫路徑 零件名稱 視圖名稱 單元代號`

* 換成不同零件之前，先確認接腳的排列和原本的零件相同。
* `視圖名稱` 是零件名稱加上視圖，例如 `DEMO.Normal`、`DEMO.Convert`。
* `單元代號` 指定多單元零件裡的其中一個單元，例如 `A`。用 `PlacePart` 實測時，只有一個單元的零件要給空字串 `{}`，給錯會跳出錯誤對話框。`ReplacePart` 的這個參數則沒有實測。
* 依據：官方說明

```tcl
# 會換掉選取的零件，先確認選取內容
SelectObject 3.20 2.40 FALSE
ReplacePart {C:/work/DEMO.OLB} {DEMO} {DEMO.Convert} {A}
```
