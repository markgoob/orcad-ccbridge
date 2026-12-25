---
id: props
order: 07
kind: cookbook
title: 讀寫 property（user / display / effective）
summary: 讀寫 property（user / display / effective）
tags: recipe
---

## Verified

**讀取：實測通過 (live, 2026-12-23，17.2，測試設計)**：下面這段範例列出一顆零件的全部 effective property；`maxCount` 剛好等於筆數時照常回傳，少一筆就報錯；傳 `NULL` 或空字串會被拒絕；再連續呼叫 20 次，bridge 照常回應，設計沒有變。這段範例沒有離線測試。⚠ **`capture_inspect what=props` 仍然沒跑過**：2026-08-01 那次 live 覆蓋的是 summary/designs/libs/schematics/pages/wires/parts/pins 八個 what，它不在裡面。**寫入**：私有 session 裡寫 title block、placed instance 與它的 pin 實測過（見 Gotchas）；改使用者既有物件、GUI session 裡寫入、undo 沒有驗過

## Signatures

- $obj SetEffectivePropStringValue nameCStr valueCStr
- $obj GetEffectivePropStringValue nameCStr valueCStr
- $obj NewEffectivePropsIter status   # -> delete_DboEffectivePropsIter
- $obj MarkModified

## Code

````tcl
# 讀出一個物件的全部 effective property，回傳 {名稱 值} 的清單。只讀，不改設計。
# 注意：結束時會釋放直譯器裡所有 DboTclHelper_sMake* 緩衝區，呼叫者先前配置的也會失效。
namespace eval ::propdump {
    proc collect {target {maxCount 1000}} {
        # Cadence 的呼叫沒有東西可給時回 NULL。NULL 在 Capture 裡是真的指令，對它呼叫
        # 方法會讓 Capture 當掉，下面的 catch 攔不住，所以先擋下。
        if {$target eq "" || $target eq "NULL"} { error "no object to read: '$target'" }
        set status ""
        set walker ""
        set pairs {}

        # 主要工作全放在 catch 裡，出錯時才能先清理再往外丟。
        set failed [catch {
            set status [DboState]
            set nameBuf  [DboTclHelper_sMakeCString]
            set valueBuf [DboTclHelper_sMakeCString]
            set typeBuf  [DboTclHelper_sMakeDboValueType]
            set editBuf  [DboTclHelper_sMakeInt]

            set created [$target NewEffectivePropsIter $status]
            if {[$status OK] != 1} {
                error "NewEffectivePropsIter failed: status is not OK"
            }
            # 確定建立成功才記到 walker，下面的清理靠它判斷要不要釋放。
            set walker $created

            while {[[$walker NextEffectiveProp $nameBuf $valueBuf $typeBuf $editBuf] OK] == 1} {
                # 已收滿卻又讀到一筆，才算超過上限；剛好走完不會進到這裡。
                if {[llength $pairs] >= $maxCount} {
                    error "more than $maxCount effective properties; raise maxCount and retry"
                }
                # 緩衝區下一筆就會被覆寫，所以現在就解碼成 Tcl 字串。
                lappend pairs [list \
                    [DboTclHelper_sGetConstCharPtr $nameBuf] \
                    [DboTclHelper_sGetConstCharPtr $valueBuf]]
            }
        } message]

        # 清理用的 catch 可能改掉 errorInfo，先存起來。
        if {$failed} {
            set savedInfo $::errorInfo
            set savedCode $::errorCode
        }

        # 順序固定：走訪器、狀態物件、全部緩衝區。釋放失敗就略過，繼續下一項。
        if {$walker ne ""} { catch {delete_DboEffectivePropsIter $walker} }
        if {$status ne ""} { catch {$status -delete} }
        catch {DboTclHelper_sReleaseAllCreatedPtrs}

        if {$failed} {
            error $message $savedInfo $savedCode
        }
        return $pairs
    }
}

# $lObject 是呼叫者自己取得的物件（例如某個零件），這段程式不會幫你取得。
::propdump::collect $lObject
````

## Gotchas

- ★★★ **不要對 `NULL` 呼叫方法，Capture 會直接當掉，`catch` 攔不住（live, 2026-12-23，17.2）。**`NextPartInst`、`GetActiveDesign` 這類呼叫沒有東西時回的 `NULL`，在 Capture 裡是一個真的指令，不是找不到的名稱，所以 `[NULL NewEffectivePropsIter $st]` 不會得到 Tcl 錯誤，而是存取違規。拿到物件後先比對 `eq "NULL"` 再用。
- ★ 四個 buffer 每圈都會被重複使用，所以要**在迴圈內**就解碼出來。
- ★ **範例包在 proc 裡，而且一開始就清空結果。**bridge 在全域層執行腳本，直接在外面 `lappend` 會把上一個 request 留下的清單接著往上疊。超過 `maxCount` 筆會報錯，不回傳部分結果；中途出錯也會先收掉 iterator 與 DboState 再把錯誤丟出來。
- ★ **結尾的 `sReleaseAllCreatedPtrs` 會讓直譯器裡所有 `sMake*` 配置失效**，包括呼叫者先前配置的：要用的字串先解成 Tcl 值再呼叫 `::propdump::collect`。
- ★ 寫入後沒有 `MarkModified` 就不會存。存檔前還要 `$session MarkAllLibForSave $design` 再 `SaveDesign`。
- 「effective」= 同一個 property 在多處都有設定時解析出來的贏家（例如 wire 上的 vs 它的 net 上的），本來就已經含 user 與 display property。
- ⚠ 改使用者既有物件、GUI session 裡寫入、undo 這幾種寫入本專案沒對真機跑過。改動使用者的設計前務必先備份。
- ★ **寫入路徑有一部分 live 過（2026-12-01，17.2，私有 session、新建的 title block）**：`$tb SetEffectivePropStringValue` 寫 `Title` / `Doc` / `RevCode`，接著 `$page MarkModified` + `$session MarkAllLibForSave $design` + `SaveDesign`，存出的檔用 25.1 匯出 PDF，三個值都印得出來（topic `multipage`、`pdfexport`）。改使用者既有物件、GUI session 裡寫入、undo 都還沒驗。
- ★★ **對 placed instance 的寫入路徑已 live 驗證（2026-12-01，Capture 17.2）**：私有 session 裡 `$inst SetEffectivePropStringValue [cs LCSC] [cs C25804]` 回 `OK=1`，`SaveDesign` 後用新的 session `GetDesignAndSchematics` 開，`GetEffectivePropStringValue` 讀得回來，經過 GUI `PlaceWire` 與逐頁 `File::Save` 也還在。但 `pstswp` 不帶這些自訂屬性，BOM 要從 DSN 讀。完整作法見 topic `bomprops`。改使用者既有物件、GUI session 裡寫入、undo 仍然沒驗。
- ★★ **placed instance 的 pin 也能寫 property，而且會一路帶到 Allegro 板上的 pin（live, 2026-12-02，Capture 17.2）**（這是另一份測試設計，不在公開範例內）：私有 session 裡用 `$inst NewPinsIter $st` 逐支取 pin，`$pin GetPinName $cs` 比對名字，找到後 `$pin SetEffectivePropStringValue [cs NET_SHORT] [cs RF_ANT]` 回 `OK=1`（要斷言剛好命中一支）。經過 GUI `PlaceWire` 與逐頁 `File::Save` 之後，pstswp 寫進 `pstxnet.dat` 那個 node 的是 `'GND':NET_SHORT='RF_ANT';`，netrev 的 `eco.txt` 有 `ANT1.2  NET_SHORT  RF_ANT`，板上 `axlDBGetProperties(pin)` 讀得到 `((NET_SHORT "RF_ANT"))`。這跟 17.2 預設 `tools/capture/allegro.cfg` 的 `[pinprops]` 有列 `NET_SHORT=YES` 對得上（這次 pstswp 用 `-c` 指定的就是這份預設檔），但沒有做拿掉那一行的對照，因果沒有驗證；沒列在那裡的 pin 屬性有沒有帶，也沒有測。Allegro 的 symbol editor 加不上這個屬性（topic `headless`），所以要從 Capture 端帶過去。
