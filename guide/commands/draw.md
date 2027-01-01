# 指令參考：圖形、文字與標題欄

[← 全部類別](README.md)

共 17 個指令。座標單位與使用前提見[共通規則](README.md#共通規則)，「依據」的意思見[依據](README.md#依據)。`[ ]` 裡的參數可以省略。範例只檢查過參數個數與括號，沒有執行過。

## PlaceTitleBlock

把零件庫裡的標題欄符號放到頁面上。頁面本來就有預設的標題欄，這個指令用來再放一個自訂的。

`PlaceTitleBlock X Y 零件庫路徑 符號名稱 標題欄名稱`

* 零件庫裡沒有這個標題欄時會失敗。
* 產生報表與網表時，Capture 只讀預設標題欄的資料，不讀另外放的標題欄。
* 依據：官方說明

```tcl
PlaceTitleBlock 9.00 7.20 {C:/work/lib/DEMO.OLB} {DEMO_TITLE} {DEMO_TITLE}
```

## PlaceTitleBlockWithDialog

在指定位置放標題欄，零件庫、符號與名稱由使用者在對話框裡指定。

`PlaceTitleBlockWithDialog X Y`

* 會跳出對話框，使用者回應之前指令不會結束。
* 不需要人操作的腳本請用 `PlaceTitleBlock`。
* `capture_command` 會拒絕這個指令。
* 依據：官方說明

```tcl
# 會跳出對話框，要有人在電腦前回應
PlaceTitleBlockWithDialog 9.00 7.20
```

## PlaceBookMark

在頁面上放一個有名稱的書籤，之後可以用 `GoToBookMark` 回到這個位置。適合標記要反覆查看或請別人檢查的地方。

`PlaceBookMark X Y 書籤名稱`

* 手冊巨集章節的範例在名稱前面多寫了一個設計檔路徑，但這個指令實際登記的只有三個參數，不要加上路徑。
* 依據：官方說明

```tcl
PlaceBookMark 4.00 3.00 {CHECK_A}
GoToBookMark {CHECK_A}
```

## PlaceBookMarkWithDialog

在指定位置放書籤，名稱由使用者在對話框裡輸入。

`PlaceBookMarkWithDialog X Y`

* 會跳出對話框，使用者回應之前指令不會結束。
* 名稱已經知道時請用 `PlaceBookMark`。
* `capture_command` 會拒絕這個指令。
* 依據：官方說明

```tcl
# 會跳出對話框，要有人在電腦前回應
PlaceBookMarkWithDialog 4.00 3.00
```

## PlaceText

在兩個對角圍出的範圍裡放註解文字，可以用來標頁面標題、電源名稱或零件統計。放好後只有這段文字處於選取狀態。

`PlaceText 第一角X 第一角Y 對角X 對角Y 文字內容`

* 最上層電路圖裡的文字如果以 `@PSpice:` 開頭，產生 PSpice 網表時會把前綴後面的內容寫進去。其他電路圖裡的文字沒有這個效果。
* 實測找不到用資料庫指令讀回文字內容的方法，要驗證就看畫面或輸出的 PDF。
* 依據：實測

```tcl
PlaceText 1.00 0.40 3.50 0.60 {DEMO POWER}
PlaceText 1.00 0.70 3.50 0.90 {VDD_A 3.3V}
```

## PlaceTextWithDialog

在兩個對角圍出的範圍裡放註解文字，內容由使用者在對話框裡輸入。

`PlaceTextWithDialog 第一角X 第一角Y 對角X 對角Y`

* 會跳出對話框，使用者回應之前指令不會結束。
* 內容已經知道時請用 `PlaceText`。
* `capture_command` 會拒絕這個指令。
* 依據：官方說明

```tcl
# 會跳出對話框，要有人在電腦前回應
PlaceTextWithDialog 1.00 0.40 3.50 0.60
```

## PlaceLine

在兩點之間畫一條圖形線，用來分隔區塊或畫示意圖。放好後只有這條線處於選取狀態，可以接著用 `SetLineWidth` 或 `SetLineStyle` 改外觀。

`PlaceLine 起點X 起點Y 終點X 終點Y`

* 這是純圖形，不是導線。要接電路請用 `PlaceWire`。
* 依據：官方說明

```tcl
PlaceLine 1.00 4.50 6.00 4.50
UnSelectAll
```

## PlaceRectangle

用兩個對角畫一個矩形，適合把同一個功能的電路框起來。放好後只有這個矩形處於選取狀態。

`PlaceRectangle 第一角X 第一角Y 對角X 對角Y`

* 依據：官方說明

```tcl
PlaceRectangle 1.00 1.00 4.00 2.60
```

## PlaceEllipse

畫一個橢圓，大小由兩個對角圍出的矩形決定。放好後只有這個橢圓處於選取狀態。

`PlaceEllipse 第一角X 第一角Y 對角X 對角Y`

* 要畫完整的圓就用這個指令，外框給正方形；`PlaceArc` 是畫一段弧。
* 依據：官方說明

```tcl
# 外框是正方形，畫出來就是圓
PlaceEllipse 2.00 2.00 3.00 3.00
```

## PlaceArc

畫一段弧線。前四個數字圍出完整橢圓的外框，後四個數字指定弧線從哪裡開始、到哪裡結束。

`PlaceArc 第一角X 第一角Y 對角X 對角Y 起點X 起點Y 終點X 終點Y`

* 使用手冊說，用滑鼠畫弧線時是從起點開始逆時針畫。這個指令是不是也這樣沒有確認，畫完請看一下結果。
* 依據：官方說明

```tcl
# 外框是邊長 2.00 的正方形，起點在右側中點，終點在上方中點
PlaceArc 2.00 2.00 4.00 4.00 4.00 3.00 3.00 2.00
```

## PlacePolyline

開始畫一條折線，這個指令只畫第一段。後面的轉折點用 `PlaceNextPolylinePoint` 一個一個加上去。

`PlacePolyline 起點X 起點Y 終點X 終點Y`

* 畫完第一段後折線會保持選取，加完所有點之前不要取消選取。
* 這是純圖形，不是導線。
* 依據：官方說明

```tcl
PlacePolyline 1.00 1.00 2.50 1.00
PlaceNextPolylinePoint 2.50 2.00
PlaceNextPolylinePoint 4.00 2.00
UnSelectAll
```

## PlaceNextPolylinePoint

替目前選取的折線再加一個點，也就是多畫一段。接在 `PlacePolyline` 後面使用，可以連續呼叫。

`PlaceNextPolylinePoint X Y`

* 沒有選取折線時會失敗。
* 依據：官方說明

```tcl
PlacePolyline 1.00 3.00 2.00 3.00
PlaceNextPolylinePoint 2.00 3.80
UnSelectAll
```

## PlaceBezier

從名稱看，是開始畫一條貝茲曲線，給的是前兩個點。使用手冊說一條貝茲曲線由起點、兩個控制點和終點組成，所以推測還要再呼叫兩次 `PlaceNextBezierPoint`。

`PlaceBezier 起點X 起點Y 第二點X 第二點Y`

* 官方只說明了滑鼠的畫法，沒有說明這個指令的參數。
* 依據：名稱推測

```tcl
# 推測的順序：起點、控制點一、控制點二、終點
PlaceBezier 1.00 3.00 1.50 2.00
PlaceNextBezierPoint 2.50 4.00
PlaceNextBezierPoint 3.00 3.00
```

## PlaceNextBezierPoint

從名稱看，是替正在畫的貝茲曲線加下一個點，接在 `PlaceBezier` 後面使用。

`PlaceNextBezierPoint X Y`

* 推測和 `PlaceNextPolylinePoint` 一樣，要先選取曲線；沒有確認過。
* 依據：名稱推測

```tcl
PlaceBezier 1.00 5.00 1.60 4.20
PlaceNextBezierPoint 2.40 5.80
PlaceNextBezierPoint 3.20 5.00
```

## PlacePolygon

開始畫一個多邊形，這個指令只畫第一條邊。其餘的頂點用 `PlaceNextPolygonPoint` 依序加上去。

`PlacePolygon 起點X 起點Y 終點X 終點Y`

* 畫完第一條邊後多邊形會保持選取，加完所有頂點之前不要取消選取。
* 依據：官方說明

```tcl
# 三角形，最後一點回到起點
PlacePolygon 1.00 1.00 3.00 1.00
PlaceNextPolygonPoint 3.00 2.50
PlaceNextPolygonPoint 1.00 1.00
```

## PlaceNextPolygonPoint

替目前選取的多邊形再加一個頂點。接在 `PlacePolygon` 後面使用，可以連續呼叫。

`PlaceNextPolygonPoint X Y`

* 沒有選取多邊形時會失敗。
* 依據：官方說明

```tcl
PlacePolygon 4.00 1.00 6.00 1.00
PlaceNextPolygonPoint 5.00 2.50
PlaceNextPolygonPoint 4.00 1.00
```

## PlacePicture

把一張圖片放到頁面的指定位置，例如標誌或示意圖。放好後只有這張圖片處於選取狀態。

`PlacePicture X Y 圖檔路徑`

* 支援 BMP、JPEG、GIF、PNG 等格式；圖檔打不開時會失敗。
* 依據：官方說明

```tcl
PlacePicture 7.50 6.80 {C:/work/img/demo_logo.png}
```
