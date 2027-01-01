# 指令參考：NetGroup

[← 全部類別](README.md)

共 15 個指令。座標單位與使用前提見[共通規則](README.md#共通規則)，「依據」的意思見[依據](README.md#依據)。`[ ]` 裡的參數可以省略。範例只檢查過參數個數與括號，沒有執行過。

## PlaceNetgroup

從名稱看，是開始放置 NetGroup，對應 Place 選單裡的 NetGroup 功能。NetGroup 是一組網路，成員可以是單線、匯流排或其他 NetGroup。

`PlaceNetgroup`

* 選單裡的同名功能會開啟對話框。這個指令沒有參數，推測也可能開啟對話框，但沒有確認。
* 依據：名稱推測

```tcl
# 可能會開啟對話框，先在有人操作時試一次
PlaceNetgroup
```

## PlaceNetgroupPower

從名稱看，是放一個代表整組 NetGroup 的電源符號，最後一個參數指定是哪一個 NetGroup。

`PlaceNetgroupPower X Y 零件庫路徑 符號名稱 電源名稱 NetGroup名稱`

* 前五個參數的意思是比照 `PlacePower` 推測的，沒有官方說明。
* 依據：名稱推測

```tcl
PlaceNetgroupPower 2.00 1.00 {C:/work/lib/capsym.olb} {VCC_BAR} {NG_PWR} {NG_DEMO}
```

## PlaceNetgroupGround

從名稱看，是放一個代表整組 NetGroup 的接地符號，最後一個參數指定是哪一個 NetGroup。

`PlaceNetgroupGround X Y 零件庫路徑 符號名稱 接地名稱 NetGroup名稱`

* 前五個參數的意思是比照 `PlaceGround` 推測的，沒有官方說明。
* 依據：名稱推測

```tcl
PlaceNetgroupGround 2.00 4.00 {C:/work/lib/capsym.olb} {GND_EARTH} {NG_GND} {NG_DEMO}
```

## PlaceNetgroupPort

從名稱看，是放一個代表整組 NetGroup 的階層連接埠，最後一個參數指定是哪一個 NetGroup。

`PlaceNetgroupPort X Y 零件庫路徑 符號名稱 連接埠名稱 NetGroup名稱`

* 前五個參數的意思是比照 `PlacePort` 推測的，沒有官方說明。
* 依據：名稱推測

```tcl
PlaceNetgroupPort 3.00 2.00 {C:/work/lib/capsym.olb} {PORTRIGHT-R} {NG_A} {NG_DEMO}
```

## PlaceNetgroupOffPage

從名稱看，是放一個代表整組 NetGroup 的跨頁連接器，最後一個參數指定是哪一個 NetGroup。

`PlaceNetgroupOffPage X Y 零件庫路徑 符號名稱 跨頁連接器名稱 NetGroup名稱`

* 前五個參數的意思是比照 `PlaceOffPage` 推測的，沒有官方說明。
* 依據：名稱推測

```tcl
PlaceNetgroupOffPage 6.00 1.90 {C:/work/lib/capsym.olb} {OFFPAGELEFT-L} {NG_A} {NG_DEMO}
```

## PlaceNetgroupBlock

從名稱看，是用兩個對角畫出 NetGroup 方塊，方塊上的接腳就是 NetGroup 的成員。`實例名稱` 是這個方塊自己的名稱。

`PlaceNetgroupBlock 第一角X 第一角Y 對角X 對角Y 實例名稱 NetGroup名稱`

* 手冊只說明怎麼用對話框放 NetGroup 方塊，這個指令的參數是推測的。
* 依據：名稱推測

```tcl
PlaceNetgroupBlock 2.00 2.00 3.50 4.00 {NG_A} {NG_DEMO}
```

## ViewNetgroup

從名稱看，是檢視指定 NetGroup 的定義，也就是它有哪些成員。

`ViewNetgroup NetGroup名稱`

* 沒有找到官方說明或使用範例，實際行為沒有確認。
* 依據：名稱推測

```tcl
ViewNetgroup {NG_DEMO}
```

## ShowAllNetgroups

從名稱看，是列出目前設計裡所有的 NetGroup。

`ShowAllNetgroups`

* 沒有找到官方說明或使用範例，實際行為沒有確認。
* 依據：名稱推測

```tcl
ShowAllNetgroups
```

## AddMemberToNetgroup

從名稱看，是在 NetGroup 的定義裡加一個成員。手冊說成員可以是單線、匯流排或另一個 NetGroup。匯流排與 NetGroup 要指定位元範圍，最低位元在前、最高位元在後，兩個選填參數推測就是這兩個位元。

`AddMemberToNetgroup NetGroup名稱 成員名稱 成員類型 [最低位元] [最高位元]`

* 附錄 A 只列前三個參數，執行檔另外登記了四個與五個參數的形式。
* 想知道 `成員類型` 實際怎麼寫，可以照總說明〈共通規則〉最後的方法手動加一次成員，看 Command Window 列出的指令。
* 依據：名稱推測

```tcl
# 成員類型的寫法沒有官方說明，{Scalar} 與 {Bus} 是推測值，先在測試設計上確認
AddMemberToNetgroup {NG_DEMO} {CLK_A} {Scalar}
AddMemberToNetgroup {NG_DEMO} {DATA} {Bus} 0 7
```

## DeleteNetgroup

從名稱看，是刪除一個 NetGroup 的定義。

`DeleteNetgroup NetGroup名稱`

* 手冊說，在對話框裡不能刪除設計正在使用的 NetGroup，也不能刪除包在其他 NetGroup 裡的 NetGroup。沒有確認這個指令是否有同樣的限制。
* 依據：名稱推測

```tcl
# 會改到設計，先備份
DeleteNetgroup {NG_DEMO}
```

## DeleteNetgroupMember

從名稱看，是把一個成員從 NetGroup 的定義裡移除。

`DeleteNetgroupMember NetGroup名稱 成員名稱`

* 沒有找到官方說明或使用範例，實際行為沒有確認。
* 依據：名稱推測

```tcl
# 會改到設計，先備份
DeleteNetgroupMember {NG_DEMO} {CLK_A}
```

## RenameNetgroupMember

從名稱看，是替 NetGroup 裡的一個成員改名。

`RenameNetgroupMember NetGroup名稱 成員名稱 新成員名稱`

* 手冊說在對話框裡改名時，匯流排成員只能改名稱，不能順便改寬度。沒有確認這個指令是否有同樣的限制。
* 依據：名稱推測

```tcl
RenameNetgroupMember {NG_DEMO} {CLK_A} {CLK_B}
```

## SyncNetgroupData

從名稱看，對應 Tools 選單的 Sync NetGroup。NetGroup 的成員數改過之後，用那個選單功能更新相連階層接腳的訊號數。

`SyncNetgroupData`

* 和選單功能是否完全相同沒有確認。
* 依據：名稱推測

```tcl
SyncNetgroupData
```

## LoadNetgroupUserData

從名稱看，是從檔案載入 NetGroup 的使用者資料。

`LoadNetgroupUserData 檔案路徑`

* 不確定這個指令和匯入 NetGroup 定義 XML 的功能是不是同一回事。
* 依據：名稱推測

```tcl
# 檔案格式沒有官方說明，檔名只是示意
LoadNetgroupUserData {C:/work/netgroup_user_data.txt}
```

## SetUniqeNetgroupNaming

從名稱看，是設定 NetGroup 命名時要不要強制使用不重複的名稱。

`SetUniqeNetgroupNaming [使用唯一名稱]`

* 指令名稱本來就拼成 `Uniqe`，要照這個拼法輸入。
* 參數是整數，推測 `1` 是開、`0` 是關；省略參數時的效果沒有說明。
* 依據：名稱推測

```tcl
SetUniqeNetgroupNaming 1
```
