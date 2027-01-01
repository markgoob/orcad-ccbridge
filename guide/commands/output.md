# 指令參考：PDF 匯出與自訂 DRC

[← 全部類別](README.md)

共 11 個指令。座標單位與使用前提見[共通規則](README.md#共通規則)，「依據」的意思見[依據](README.md#依據)。`[ ]` 裡的參數可以省略。範例只檢查過參數個數與括號，沒有執行過。

## CapPdfAddMarkStart

匯出 PDF 時，開始替頁面上的一塊範圍加註記。接著用 `CapPdfAddMarkData` 寫入屬性，最後用 `CapPdfAddMarkEnd` 結束。隨附的 PDF 匯出腳本會對每個零件、導線和文字這樣做。

`CapPdfAddMarkStart 起點X 起點Y 終點X 終點Y 標記名稱 標記類型`

* 座標是整數。隨附腳本直接傳資料庫物件的座標（外框或導線端點），沒有換算成放置指令用的頁面單位。
* 隨附腳本替零件、導線、文字和矩形加註記時，`標記類型` 給 `0`，線段、橢圓、弧、折線、多邊形和點陣圖給 `1`。兩者的差別沒有說明。
* 隨附腳本在匯出 PDF、處理每一頁時呼叫它，平常不需要單獨使用。
* 依據：隨附腳本

```tcl
CapPdfAddMarkStart 400 100 600 200 {DEMO} 0
CapPdfAddMarkData {Value} {10k}
CapPdfAddMarkEnd
```

## CapPdfAddMarkData

在 `CapPdfAddMarkStart` 開始的 PDF 註記裡加一筆屬性。要加多筆就連續呼叫。

`CapPdfAddMarkData 屬性名稱 屬性值`

* 隨附腳本會先去掉名稱和值裡的雙引號再傳入。
* 依據：隨附腳本

```tcl
CapPdfAddMarkStart 400 100 600 200 {U1} 0
CapPdfAddMarkData {Part Reference} {U1}
CapPdfAddMarkData {Value} {DEMO}
CapPdfAddMarkEnd
```

## CapPdfAddMarkEnd

結束目前的 PDF 註記，和 `CapPdfAddMarkStart` 成對使用。

`CapPdfAddMarkEnd`

* 沒有屬性要寫時，開始之後可以直接結束，隨附腳本就是這樣處理網路別名。
* 依據：隨附腳本

```tcl
CapPdfAddMarkStart 400 100 600 200 {NET_A} 0
CapPdfAddMarkEnd
```

## CapPdfPrint

把目前的設計匯出成 PDF。它先用 PostScript 印表機印成檔案，再交給轉檔程式轉成 PDF。

`CapPdfPrint 輸出資料夾 輸出檔名`

* 在 17.2 實測沒有得到 PDF。中間檔 `CapOutput.ps` 是 0 位元組，而且一直被 Capture 鎖住，直到 Capture 結束。改用匯出對話框，結果一樣。
* 替代作法是複製設計檔，改在 25.1 用 `XMATIC_DSN2PDF` 匯出，實測成功。
* 照隨附腳本的寫法，轉檔程式要先由 `::capPdfUtil::printPdf` 設定好。沒有設定就直接呼叫這個指令，轉成 PDF 的那一步會失敗。隨附腳本都經由 `::capPdfUtil::printPdf` 呼叫它，兩者的參數相同。第一條的實測走的也是這條路徑。
* 依據：實測

```tcl
# 這裡只示範參數。隨附腳本是經由 ::capPdfUtil::printPdf 呼叫它
# 同名檔案可能被覆寫，先換一個新的檔名
CapPdfPrint {C:/work/out} {demo_01.pdf}
```

## CapPdfSetOption

設定 PDF 匯出的選項，例如紙張大小、方向、要不要建立書籤。在 `CapPdfPrint` 之前呼叫。

`CapPdfSetOption 選項名稱 選項值`

* 隨附腳本用到的選項有 `PostscriptDriver`、`InstMode`、`CreateNetBookMarks`、`CreateRefdesBookMarks`、`LandscapeOrientation`、`CreatePropertiesPdfFile` 和 `PaperSize`。
* 開關類選項的值是 `True` 或 `False`。`PaperSize` 的值是紙張編號，例如 `0` 是預設、`8` 是 A3、`9` 是 A4。
* 用隨附的 `::capPdfUtil::printPdf` 匯出時，它會照 Capture 儲存的選項把這些值重設一次，事先自己設定的值會被蓋掉。
* 依據：隨附腳本

```tcl
CapPdfSetOption PaperSize 8
CapPdfSetOption LandscapeOrientation True
```

## CapPdfGetOption

讀出 PDF 匯出選項目前的值，選項名稱和 `CapPdfSetOption` 相同。

`CapPdfGetOption 選項名稱`

* 回傳：選項值的字串。開關類選項是 `True` 或 `False`。
* 依據：隨附腳本

```tcl
if {[CapPdfGetOption InstMode] eq "True"} {
    puts {properties come from instances}
}
```

## capOnCustomDRCElectrical

取得目前登記的自訂電氣 DRC 規則。隨附的自訂 DRC 視窗用它列出可以勾選的規則。

`capOnCustomDRCElectrical`

* 回傳：清單，每個元素是一條規則，內容是成對的名稱和值。
* 規則由各腳本用 `RegisterAction` 掛在 `_cdnCapCustomDRCElectricalAddItem` 上，沒有登記的不會出現。
* 隨附腳本只用它列出規則，執行檢查要用別的指令。
* 依據：隨附腳本

```tcl
foreach rule [capOnCustomDRCElectrical] {
    puts $rule
}
```

## capOnCustomDRCPhysical

取得目前登記的自訂實體 DRC 規則，用法和 `capOnCustomDRCElectrical` 相同。

`capOnCustomDRCPhysical`

* 回傳：清單，每個元素是一條規則，內容是成對的名稱和值。
* 規則要掛在 `_cdnCapCustomDRCPhysicalAddItem` 上才會出現。
* 依據：隨附腳本

```tcl
puts "physical rules: [llength [capOnCustomDRCPhysical]]"
```

## capGetDRCList

從名稱看，依檢查類型取回 DRC 清單。

`capGetDRCList 檢查類型`

* 參數是 `OrTclAdvancedDrc::Type` 型別。可以給哪些值沒有說明，隨附腳本也沒有用到這個指令。
* 要列出自訂規則，用 `capOnCustomDRCElectrical` 或 `capOnCustomDRCPhysical`。
* 依據：名稱推測

```tcl
# drcType 必須是 OrTclAdvancedDrc::Type 型別，取得方式沒有說明
puts [capGetDRCList $drcType]
```

## capGetDRCErrorSymbol

取得 DRC 標記用的圖形符號。自己寫 DRC 腳本時，把它傳給 `DboPage` 的 `NewERC`，就能在頁面上放標記。

`capGetDRCErrorSymbol`

* 回傳：`DboERCSymbol` 物件。
* 依據：隨附腳本

```tcl
set sym [capGetDRCErrorSymbol]
if {$sym eq "NULL"} { puts {no DRC symbol} }
```

## GetDRCErrorMessage

取得 DRC 標記的標題文字。隨附腳本把它當成標記名稱傳給 `NewERC`，也寫進 Session Log。

`GetDRCErrorMessage 錯誤類型`

* 回傳：`CString` 物件，要用 `DboTclHelper_sGetConstCharPtr` 轉成一般字串。
* 參數是布林值。隨附腳本檢查懸空線與重疊線時給 `0`，檢查接腳編號無效與離散零件短路時給 `1`。推測兩個值是警告與錯誤的差別。
* 依據：隨附腳本

```tcl
set title [GetDRCErrorMessage 0]
puts [DboTclHelper_sGetConstCharPtr $title]
```
