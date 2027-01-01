# 指令參考：零件、連線與電氣符號

[← 全部類別](README.md)

共 26 個指令。座標單位與使用前提見[共通規則](README.md#共通規則)，「依據」的意思見[依據](README.md#依據)。`[ ]` 裡的參數可以省略。範例只檢查過參數個數與括號，沒有執行過。

## PlacePart

把零件庫裡的一個零件放到指定座標，不需要滑鼠操作，適合用腳本大量放置零件。放好後只有這個零件處於選取狀態，可以接著用 `SetProperty` 設定屬性。

`PlacePart X Y 零件庫路徑 零件名稱 單元代號 使用替代外觀`

* `單元代號` 是零件庫裡 device 的名稱，多單元零件是 `A`、`B` 這類代號，只有一個單元的零件是空字串 `{}`。不要用猜的，先從零件庫讀出來；給錯會跳出對話框，要有人按掉。
* `使用替代外觀` 給 `TRUE` 時放的是零件的 Convert 圖形，零件沒有這種圖形就會失敗；一般給 `FALSE`。
* 放好的零件還沒有編號，會是 `C?` 這種形式，編號要另外指定。
* 依據：實測

```tcl
PlacePart 3.00 2.00 {C:/work/lib/DEMO.OLB} {DEMO_R} {} FALSE
# 一個包裝有多個單元時，要指定放哪一個
PlacePart 5.00 2.00 {C:/work/lib/DEMO.OLB} {DEMO_DUAL} {A} FALSE
```

## PlacePartEx

指定零件後，由使用者用滑鼠決定放在哪裡，所以沒有座標參數。要由腳本指定座標時改用 `PlacePart`。

`PlacePartEx 零件庫路徑 零件名稱 單元代號 使用替代外觀 [屬性名稱清單] [屬性值清單] [顯示錯誤視窗]`

* `使用替代外觀` 在這裡是整數，官方範例與隨附腳本都給 `0`。
* 隨附腳本用 `屬性名稱清單` 和 `屬性值清單` 在放下的零件上寫入屬性，名稱和值一一對應；不需要時可以省略，或都給空字串。
* `顯示錯誤視窗` 從 17.4 起才有，隨附腳本給 `1`；17.2 最多六個參數，官方附錄也只列到六個。
* 依據：官方說明

```tcl
PlacePartEx {C:/work/lib/DEMO.OLB} {DEMO_R} {} 0
# 也可以在放下時一起寫入兩個屬性
PlacePartEx {C:/work/lib/DEMO.OLB} {DEMO_R} {} 0 {Value Tolerance} {10k 1%}
```

## PlaceNew

從隨附腳本看，這個指令會開始放置零件庫裡的一個零件，位置由使用者用滑鼠點選。PSpice 腳本用它來放模型與訊號源符號。

`PlaceNew 零件庫路徑 零件名稱 [單元索引]`

* 回傳：整數，官方沒有說明代表什麼。
* 隨附腳本的 `單元索引` 都給 `0`。
* 放訊號源的腳本會等使用者放開滑鼠左鍵，才呼叫 `EndPlace` 並設定屬性。
* 依據：隨附腳本

```tcl
UnSelectAll
PlaceNew {C:/work/lib/DEMO.OLB} {DEMO_SRC} 0
```

## PlacePartWithDialog

在指定位置放零件，零件庫、零件名稱等資料由使用者在對話框裡指定。

`PlacePartWithDialog X Y`

* 會跳出對話框，使用者回應之前指令不會結束。
* 不需要人操作的腳本請用 `PlacePart`。
* `capture_command` 會拒絕這個指令。
* 依據：官方說明

```tcl
# 會跳出對話框，要有人在電腦前回應
PlacePartWithDialog 3.00 2.00
```

## PlacePartToolTip

控制 Place Part 視窗裡的工具提示要不要出現。

`PlacePartToolTip 顯示提示`

* 給 `0` 會關閉提示，其他值官方沒有說明。
* 偏好設定的畫面沒有對應的選項，只能用 Tcl 設定。
* 依據：官方說明

```tcl
PlacePartToolTip 0
```

## ClearTempPackage

從名稱看，是清掉 Capture 放置零件時暫存的零件資料。

`ClearTempPackage`

* 沒有找到官方說明或使用範例，清掉的範圍沒有確認。
* 依據：名稱推測

```tcl
ClearTempPackage
```

## PlaceWire

在兩點之間畫一段導線。要畫有轉折的線就分段呼叫，下一段從上一段的終點開始。畫完後這段線會處於選取狀態。

`PlaceWire 起點X 起點Y 終點X 終點Y`

* 線經過零件接腳時，會在接腳處自動分段並接上，所以一條長線可以一次接到整排接腳，頁面上的線數也會比呼叫次數多。
* 起點和終點不要相同。實測時腳本裡有一條這樣的線，Capture 當掉兩次，拿掉後同樣的步驟就正常。沒有另外測過單獨畫一條的情況。
* 用 `SaveDesign` 存檔前要先呼叫 `MarkAllLibForSave`，不然新畫的線不會寫進檔案，回傳狀態卻仍是成功。
* 依據：實測

```tcl
PlaceWire 2.00 1.50 3.20 1.50
PlaceWire 3.20 1.50 3.20 2.40
UnSelectAll
```

## PlaceBus

在兩點之間畫一段匯流排，用來把一組編號連續的訊號畫成一條粗線。畫完後只有這段匯流排處於選取狀態。

`PlaceBus 起點X 起點Y 終點X 終點Y`

* 匯流排要有 `DATA[0..7]` 這種帶範圍的名稱，才能確定裡面有哪些訊號。名稱可以用 `PlaceNetAlias` 加上去。
* 匯流排和導線碰在一起不算相連，兩者只靠名稱對應，例如 `DATA0` 到 `DATA7`。
* 依據：官方說明

```tcl
PlaceBus 2.00 3.00 5.00 3.00
PlaceNetAlias 3.00 3.00 {DATA[0..7]}
```

## PlaceBusEntry

放一個匯流排入口（bus entry），也就是導線接進匯流排時用的那一小段斜線。

`PlaceBusEntry X Y 反斜線方向`

* `反斜線方向` 給 `FALSE` 時畫成 `/`，給 `TRUE` 時畫成 `\`。
* 兩條導線要接到匯流排的同一點時，用匯流排入口就不會把訊號接在一起；直接拉到同一點則會相連。
* 依據：官方說明

```tcl
PlaceBusEntry 3.00 2.90 FALSE
```

## PlaceJunction

在兩條交叉的導線上放接點（junction），讓它們相連。兩條匯流排交叉時也適用。

`PlaceJunction X Y`

* 同一個位置已經有接點時，這個指令會把它移除，所以腳本重跑一次可能拆掉原本的連接。
* 導線和匯流排之間不能用接點相連。
* 依據：官方說明

```tcl
PlaceJunction 3.20 2.00
```

## PlaceNetAlias

在導線或匯流排上加網路別名，也就是替這條網路取名。同一頁上沒有用線連起來的兩段導線，也能靠相同的別名接在一起；要跨頁相連，就用 `PlaceOffPage` 放跨頁連接器。

`PlaceNetAlias X Y 網路別名`

* 座標要落在導線或匯流排上，不然會失敗。
* 文字從指定的座標往右寫。零件左側接腳的短線不要把別名放在中間，文字會壓到接腳編號。實測的作法是放在外端往右 0.04 的位置，短線至少要比文字寬 0.08。
* 放在匯流排上時，別名要是 `DATA[0..7]` 這種匯流排名稱。
* 依據：實測

```tcl
PlaceWire 2.00 1.50 3.20 1.50
PlaceNetAlias 2.30 1.50 {NET_A}
```

## PlaceNetAliasWithDialog

在指定位置加網路別名，名稱由使用者在對話框裡輸入。

`PlaceNetAliasWithDialog X Y`

* 會跳出對話框，使用者回應之前指令不會結束。
* 名稱已經知道時請用 `PlaceNetAlias`。
* `capture_command` 會拒絕這個指令。
* 依據：官方說明

```tcl
# 會跳出對話框，要有人在電腦前回應
PlaceNetAliasWithDialog 2.30 1.50
```

## PlacePower

放一個電源符號，並指定它的電源名稱。同名的電源符號與電源接腳會接在同一條全域網路上。

`PlacePower X Y 零件庫路徑 符號名稱 電源名稱`

* 座標是符號的原點（origin），不是接點（hotspot）。直接拿導線端點的座標來放，可能看起來貼著線卻沒有接上，所以放好後要讀回接點位置確認。
* 內建的電源符號在 Capture 零件庫資料夾的 `capsym.olb`。指定的零件庫裡沒有這個符號時會失敗。
* 依據：官方說明

```tcl
# 要讓 17.2 的 VCC_BAR 接點落在 (3.00, 1.00)，原點放在 (2.90, 0.90)
PlacePower 2.90 0.90 {C:/work/lib/capsym.olb} {VCC_BAR} {VDD_A}
```

## PlacePowerWithDialog

在指定位置放電源符號，零件庫、符號與電源名稱由使用者在對話框裡指定。

`PlacePowerWithDialog X Y`

* 會跳出對話框，使用者回應之前指令不會結束。
* 不需要人操作的腳本請用 `PlacePower`。
* `capture_command` 會拒絕這個指令。
* 依據：官方說明

```tcl
# 會跳出對話框，要有人在電腦前回應
PlacePowerWithDialog 3.00 1.00
```

## PlaceGround

放一個接地符號，並指定它的接地名稱。同名的接地符號與接地接腳會接在同一條全域網路上，不限同一頁。實測頁面上已經有同名的接地符號時，新放的符號會併入同一條網路。

`PlaceGround X Y 零件庫路徑 符號名稱 接地名稱`

* 座標是符號的原點，不是接點。實測 `GND_EARTH` 的接點在原點右方 0.20，照導線座標直接放，看起來貼著線卻沒有接上。
* 每種符號的偏移不同，例如 `GND` 是往右 0.10，換符號要重新量。
* 內建的接地符號在 Capture 零件庫資料夾的 `capsym.olb`。
* 依據：實測

```tcl
# 要讓 GND_EARTH 的接點落在 (3.00, 4.00)，原點放在 (2.80, 4.00)
PlaceGround 2.80 4.00 {C:/work/lib/capsym.olb} {GND_EARTH} {VSS}
```

## PlaceGroundWithDialog

在指定位置放接地符號，零件庫、符號與接地名稱由使用者在對話框裡指定。

`PlaceGroundWithDialog X Y`

* 會跳出對話框，使用者回應之前指令不會結束。
* 不需要人操作的腳本請用 `PlaceGround`。
* `capture_command` 會拒絕這個指令。
* 依據：官方說明

```tcl
# 會跳出對話框，要有人在電腦前回應
PlaceGroundWithDialog 3.00 4.00
```

## PlacePort

放一個階層連接埠（hierarchical port），把這一頁的網路接到上一層同名的階層接腳。同一個電路圖資料夾裡，同名的連接埠也會互相接通。

`PlacePort X Y 零件庫路徑 符號名稱 連接埠名稱`

* 座標是符號的原點（origin），不是接點（hotspot）。實測 `PORTRIGHT-R` 的接點在原點右方 0.30、下方 0.10，直接把原點放在導線端點，接點會跟著偏開，看起來貼著線卻可能沒有接上。
* 偏移依符號而定。放好後讀回接點位置，再用 `GetWire` 確認真的接上導線，呼叫時要傳入狀態參數。沒接上的連接埠也有網路名稱，所以不能只看名稱。
* 內建的連接埠符號在 Capture 零件庫資料夾的 `capsym.olb`。
* 依據：實測

```tcl
# 要讓 PORTRIGHT-R 的接點落在 (4.00, 2.00)，原點放在 (3.70, 1.90)
PlacePort 3.70 1.90 {C:/work/lib/capsym.olb} {PORTRIGHT-R} {NET_A}
```

## PlacePortWithDialog

在指定位置放階層連接埠，零件庫、符號與連接埠名稱由使用者在對話框裡指定。

`PlacePortWithDialog X Y`

* 會跳出對話框，使用者回應之前指令不會結束。
* 不需要人操作的腳本請用 `PlacePort`。
* `capture_command` 會拒絕這個指令。
* 依據：官方說明

```tcl
# 會跳出對話框，要有人在電腦前回應
PlacePortWithDialog 3.70 1.90
```

## PlaceOffPage

放一個跨頁連接器（off-page connector）。同一個電路圖資料夾裡，不同頁面上同名的跨頁連接器會接成同一條網路。

`PlaceOffPage X Y 零件庫路徑 符號名稱 跨頁連接器名稱`

* 座標是符號的原點，不是接點。放好後讀回接點位置，確認有沒有碰到導線。
* 在 17.2 量過這兩個符號：`OFFPAGELEFT-L` 的接點在箭頭尖端，`OFFPAGELEFT-R` 的接點在箭頭尾端，兩個都畫成 `<<`。零件左側的接腳接 `OFFPAGELEFT-R` 時，電氣上相通，看起來卻像接反，網表檢查也不會報錯。
* 不同電路圖資料夾裡的同名跨頁連接器不會相連，跨資料夾要用階層連接埠。接匯流排時，名稱與範圍要和匯流排相同，例如 `DATA[0..7]`。
* 依據：官方說明

```tcl
# 要讓 17.2 的 OFFPAGELEFT-L 接點落在 (6.00, 2.00)，原點放在 (6.00, 1.90)
PlaceOffPage 6.00 1.90 {C:/work/lib/capsym.olb} {OFFPAGELEFT-L} {NET_A}
```

## PlaceOffPageWithDialog

在指定位置放跨頁連接器，零件庫、符號與名稱由使用者在對話框裡指定。

`PlaceOffPageWithDialog X Y`

* 會跳出對話框，使用者回應之前指令不會結束。
* 不需要人操作的腳本請用 `PlaceOffPage`。
* `capture_command` 會拒絕這個指令。
* 依據：官方說明

```tcl
# 會跳出對話框，要有人在電腦前回應
PlaceOffPageWithDialog 5.90 1.90
```

## PlaceBlock

用兩個對角畫出一個階層方塊（hierarchical block），可以同時掛上它代表的電路圖資料夾。放好後只有這個方塊處於選取狀態，可以接著用 `PlacePin` 加接腳。

`PlaceBlock 第一角X 第一角Y 對角X 對角Y 零件庫路徑 電路圖資料夾名稱 方塊名稱 基元設定`

* `方塊名稱` 和既有的方塊重複時會失敗。
* `基元設定` 填 `YES`、`NO` 或 `DEFAULT`，決定這個方塊算不算 primitive；`DEFAULT` 照設計範本的設定。
* `零件庫路徑` 是電路圖資料夾所在的檔案。先不掛電路圖時，它和 `電路圖資料夾名稱` 都給空字串。掛上既有的資料夾時，Capture 會依裡面的階層連接埠自動加上接腳。
* 依據：官方說明

```tcl
PlaceBlock 2.00 2.00 4.00 3.50 {} {} {BLK_A} {DEFAULT}
PlacePin 4.00 2.50 {NET_A} {Output} FALSE
```

## PlaceBlockWithDialog

用兩個對角畫出階層方塊，方塊名稱、電路圖資料夾等資料由使用者在對話框裡指定。

`PlaceBlockWithDialog 第一角X 第一角Y 對角X 對角Y`

* 會跳出對話框，使用者回應之前指令不會結束。
* 不需要人操作的腳本請用 `PlaceBlock`。
* `capture_command` 會拒絕這個指令。
* 依據：官方說明

```tcl
# 會跳出對話框，要有人在電腦前回應
PlaceBlockWithDialog 2.00 2.00 4.00 3.50
```

## PlacePin

在目前選取的階層方塊邊上加一支階層接腳（hierarchical pin），和方塊裡同名的階層連接埠接通。`接腳類型` 填 `Output`、`Passive` 這類電氣類型的名稱。

`PlacePin X Y 接腳名稱 接腳類型 匯流排接腳`

* 座標要落在方塊的邊框上，不然會失敗。
* 放好後選取的物件會變成這支接腳，要再加下一支時先重新選取方塊。
* `匯流排接腳` 給 `TRUE` 時，名稱要是 `DATA[0..7]` 這種匯流排名稱；給 `FALSE` 時不能用這種名稱。
* 依據：官方說明

```tcl
# 剛放好的方塊還在選取狀態，直接加接腳
PlaceBlock 5.00 2.00 7.00 3.50 {} {} {BLK_B} {DEFAULT}
PlacePin 7.00 3.00 {DATA[0..7]} {Output} TRUE
```

## PlacePinWithDialog

在選取的階層方塊邊上加階層接腳，名稱、類型與是否為匯流排由使用者在對話框裡指定。

`PlacePinWithDialog X Y`

* 會跳出對話框，使用者回應之前指令不會結束。
* 不需要人操作的腳本請用 `PlacePin`。
* `capture_command` 會拒絕這個指令。
* 依據：官方說明

```tcl
# 會跳出對話框，要有人在電腦前回應
PlacePinWithDialog 5.00 2.50
```

## PlaceNoConnect

在接腳末端放空接（no connect）標記，表示這支接腳是刻意不接，設計規則檢查就不會把它列為漏接。執行後沒有任何物件處於選取狀態。

`PlaceNoConnect X Y`

* 座標要正好在接腳末端，不然會失敗。
* 這個標記不能用 `Delete` 刪掉，要把接腳的 `Is No Connect` 屬性設成 `FALSE`。接上導線只會讓標記隱藏，導線拆掉後它又會出現。
* 使用手冊說，用滑鼠在已有標記的接腳上再放一次會取消標記。這個指令是不是也這樣沒有確認，腳本重跑前先看一下接腳。
* 依據：官方說明

```tcl
PlaceNoConnect 5.40 2.10
```

## EndPlace

結束目前的放置動作，離開放置狀態。從隨附腳本看，互動放置（例如 `PlaceNew`）完成後會呼叫它，再處理剛放好的零件。

`EndPlace`

* 官方的範例程式也在 `PlacePin`、`PlaceWire` 之後呼叫它，接著用 `UnSelectAll` 取消選取。
* 依據：隨附腳本

```tcl
PlaceWire 2.00 1.50 3.20 1.50
EndPlace
UnSelectAll
```
