# 指令參考

[← 回首頁](../../README.md)

這份參考收錄 OrCAD Capture 的 220 個 user action 指令，也就是對應到畫面操作的 Tcl 指令，例如 `PlaceWire`。每個指令都列出呼叫形式、用途與範例。

內容由本專案自己整理撰寫，不是 Cadence 的文件，也沒有收錄 Cadence 的原文。要看 Cadence 自己的說明，先做[安裝第 5 步](../install.md#5-本機的-cadence-材料)，再用 `capture_doc` 與 `capture_guide` 查你電腦上的手冊。讀寫設計內容的資料庫方法（`Dbo*`）有八千多個，這裡沒有列，做完第 5 步之後用 `capture_api` 查。

## 依據

每個指令都標明用途說明的依據，分成四種：

| 依據 | 數量 | 意思 |
|---|---|---|
| 實測 | 19 | 本專案在 Capture 17.2 執行過這個指令。紀錄多半在 [`modules/cookbook/`](../../modules/index.md) 的筆記，少數在程式的註解裡 |
| 官方說明 | 89 | Cadence 的使用手冊、應用說明或更新紀錄有文字說明，本專案沒有執行過 |
| 隨附腳本 | 41 | 上面那些文件都沒有說明，用途是從 Capture 隨附的 Tcl 腳本看出來的 |
| 名稱推測 | 71 | 用途主要依名稱與參數推測，使用前先在測試設計上確認 |

參數個數與順序取自 17.2、17.4、25.1 三版程式檔裡登記的格式，和 Cadence 手冊不同的地方會在條目裡註明。`SetFPViewerOption` 只有手冊列出，三版的程式檔都沒有登記；其餘 219 個三版都有。除了標「實測」的指令，其他的都沒有在執行中的 Capture 確認過。

## 共通規則

* **頁面要在最前面。** 在頁面上操作的指令，執行時作用中的視窗必須是電路圖頁面，也就是 `IsSchematicViewActive` 回傳 1。最前面的是 Start Page 時會失敗，即使頁面已經打開也一樣。可以先用 `OPage` 開頁，再核對開到的是哪一份設計。
* **放置指令的座標單位是英吋。** 資料庫用的是百分之一英吋。實測把零件放在 X 8.00、Y 1.00，從資料庫讀回來是 800 與 100。直接拿資料庫的數字當座標會差 100 倍。`CapPdfAddMarkStart` 是例外，隨附腳本直接傳資料庫座標給它。
* **放置位置從頁面原點算起。** 這是 `PlaceWire`、`PlacePart` 與 `PlacePort` 的實測結果。`Move`、`Paste` 這類指令給的是位移，條目裡會寫明。Cadence 的巨集說明寫的是相對於「目前位置」，和實測不同。其他畫圖指令沒有逐一測過，第一次用的時候先畫一個，再讀回座標確認。
* **參數用空白分隔。** Cadence 的巨集範例用逗號，那是另一種語言的寫法。有空白或反斜線的字串用大括號包起來，路徑用斜線。
* **先確認選取了什麼。** `Delete`、`Move`、`SetProperty` 這類指令，都會作用在當時選取的物件上。執行前先用 `GetSelectedObjects` 或 `capture_inspect(what="selection")` 看一次。
* **會跳視窗的指令不要從 bridge 送。** 視窗開著時 Capture 在等人操作，bridge 收不到回覆。名稱結尾是 `WithDialog` 的指令都屬於這一類。

`capture_command` 會拒絕所有 `WithDialog` 指令，以及 `ShowDialog`、`AskUserInput`、`capDisplayMessageBox`、`TclSendKeys`、`capMoveMouseAndClick`、`Exit`。其他指令會照樣送出，不代表安全，例如 `Shell`、`TclScript` 與 `OpenURL` 都不會被擋。

不確定某個操作對應哪個指令時，可以在 Capture 的 Command Window 執行下面兩行，再用滑鼠操作一次，Command Window 就會列出對應的指令。這兩個選項預設都關閉，用完把 `TRUE` 改成 `FALSE` 再執行一次。

```tcl
SetOptionBool Journaling TRUE
SetOptionBool DisplayCommands TRUE
```

## 全部指令

### [選取與尋找](select.md)（23 個）

[`SelectObject`](select.md#selectobject)、[`UnSelectObject`](select.md#unselectobject)、[`UnSelectAll`](select.md#unselectall)、[`SelectBlock`](select.md#selectblock)、[`SelectAll`](select.md#selectall)、[`SelectObjectById`](select.md#selectobjectbyid)、[`GetSelectedObjects`](select.md#getselectedobjects)、[`FindParts`](select.md#findparts)、[`FindNets`](select.md#findnets)、[`FindOffPageConnectors`](select.md#findoffpageconnectors)、[`FindHierarchicalPorts`](select.md#findhierarchicalports)、[`FindBookMarks`](select.md#findbookmarks)、[`FindDRCMarks`](select.md#finddrcmarks)、[`FindText`](select.md#findtext)、[`FindPins`](select.md#findpins)、[`SetNetPropertySearch`](select.md#setnetpropertysearch)、[`capFindActivateWindow`](select.md#capfindactivatewindow)、[`capFindAddItem`](select.md#capfindadditem)、[`capFindSetHeader`](select.md#capfindsetheader)、[`CapFindObjects`](select.md#capfindobjects)、[`capFindGetFindOption`](select.md#capfindgetfindoption)、[`capFindSetFindOption`](select.md#capfindsetfindoption)、[`capFindSaveInCSV`](select.md#capfindsaveincsv)

### [編輯、外觀與前後順序](edit.md)（24 個）

[`Cut`](edit.md#cut)、[`Copy`](edit.md#copy)、[`Paste`](edit.md#paste)、[`Delete`](edit.md#delete)、[`Move`](edit.md#move)、[`Duplicate`](edit.md#duplicate)、[`Drag`](edit.md#drag)、[`Rotate`](edit.md#rotate)、[`MirrorVertical`](edit.md#mirrorvertical)、[`MirrorHorizontal`](edit.md#mirrorhorizontal)、[`Group`](edit.md#group)、[`Ungroup`](edit.md#ungroup)、[`BringToFront`](edit.md#bringtofront)、[`BringForward`](edit.md#bringforward)、[`SendToBack`](edit.md#sendtoback)、[`SendBackward`](edit.md#sendbackward)、[`SetColor`](edit.md#setcolor)、[`SetLineStyle`](edit.md#setlinestyle)、[`SetLineWidth`](edit.md#setlinewidth)、[`SetFillStyle`](edit.md#setfillstyle)、[`SetHatchStyle`](edit.md#sethatchstyle)、[`SetFont`](edit.md#setfont)、[`SetFontEx`](edit.md#setfontex)、[`ReplacePart`](edit.md#replacepart)

### [零件、連線與電氣符號](place.md)（26 個）

[`PlacePart`](place.md#placepart)、[`PlacePartEx`](place.md#placepartex)、[`PlaceNew`](place.md#placenew)、[`PlacePartWithDialog`](place.md#placepartwithdialog)、[`PlacePartToolTip`](place.md#placeparttooltip)、[`ClearTempPackage`](place.md#cleartemppackage)、[`PlaceWire`](place.md#placewire)、[`PlaceBus`](place.md#placebus)、[`PlaceBusEntry`](place.md#placebusentry)、[`PlaceJunction`](place.md#placejunction)、[`PlaceNetAlias`](place.md#placenetalias)、[`PlaceNetAliasWithDialog`](place.md#placenetaliaswithdialog)、[`PlacePower`](place.md#placepower)、[`PlacePowerWithDialog`](place.md#placepowerwithdialog)、[`PlaceGround`](place.md#placeground)、[`PlaceGroundWithDialog`](place.md#placegroundwithdialog)、[`PlacePort`](place.md#placeport)、[`PlacePortWithDialog`](place.md#placeportwithdialog)、[`PlaceOffPage`](place.md#placeoffpage)、[`PlaceOffPageWithDialog`](place.md#placeoffpagewithdialog)、[`PlaceBlock`](place.md#placeblock)、[`PlaceBlockWithDialog`](place.md#placeblockwithdialog)、[`PlacePin`](place.md#placepin)、[`PlacePinWithDialog`](place.md#placepinwithdialog)、[`PlaceNoConnect`](place.md#placenoconnect)、[`EndPlace`](place.md#endplace)

### [圖形、文字與標題欄](draw.md)（17 個）

[`PlaceTitleBlock`](draw.md#placetitleblock)、[`PlaceTitleBlockWithDialog`](draw.md#placetitleblockwithdialog)、[`PlaceBookMark`](draw.md#placebookmark)、[`PlaceBookMarkWithDialog`](draw.md#placebookmarkwithdialog)、[`PlaceText`](draw.md#placetext)、[`PlaceTextWithDialog`](draw.md#placetextwithdialog)、[`PlaceLine`](draw.md#placeline)、[`PlaceRectangle`](draw.md#placerectangle)、[`PlaceEllipse`](draw.md#placeellipse)、[`PlaceArc`](draw.md#placearc)、[`PlacePolyline`](draw.md#placepolyline)、[`PlaceNextPolylinePoint`](draw.md#placenextpolylinepoint)、[`PlaceBezier`](draw.md#placebezier)、[`PlaceNextBezierPoint`](draw.md#placenextbezierpoint)、[`PlacePolygon`](draw.md#placepolygon)、[`PlaceNextPolygonPoint`](draw.md#placenextpolygonpoint)、[`PlacePicture`](draw.md#placepicture)

### [NetGroup](netgroup.md)（15 個）

[`PlaceNetgroup`](netgroup.md#placenetgroup)、[`PlaceNetgroupPower`](netgroup.md#placenetgrouppower)、[`PlaceNetgroupGround`](netgroup.md#placenetgroupground)、[`PlaceNetgroupPort`](netgroup.md#placenetgroupport)、[`PlaceNetgroupOffPage`](netgroup.md#placenetgroupoffpage)、[`PlaceNetgroupBlock`](netgroup.md#placenetgroupblock)、[`ViewNetgroup`](netgroup.md#viewnetgroup)、[`ShowAllNetgroups`](netgroup.md#showallnetgroups)、[`AddMemberToNetgroup`](netgroup.md#addmembertonetgroup)、[`DeleteNetgroup`](netgroup.md#deletenetgroup)、[`DeleteNetgroupMember`](netgroup.md#deletenetgroupmember)、[`RenameNetgroupMember`](netgroup.md#renamenetgroupmember)、[`SyncNetgroupData`](netgroup.md#syncnetgroupdata)、[`LoadNetgroupUserData`](netgroup.md#loadnetgroupuserdata)、[`SetUniqeNetgroupNaming`](netgroup.md#setuniqenetgroupnaming)

### [屬性與屬性顯示](property.md)（16 個）

[`SetProperty`](property.md#setproperty)、[`GetProperty`](property.md#getproperty)、[`RemoveProperty`](property.md#removeproperty)、[`SetOccProperty`](property.md#setoccproperty)、[`GetOccProperty`](property.md#getoccproperty)、[`RemoveOccProperty`](property.md#removeoccproperty)、[`DisplayProperty`](property.md#displayproperty)、[`DisplayPropertyEx`](property.md#displaypropertyex)、[`RemoveDisplayProperty`](property.md#removedisplayproperty)、[`SetDisplayType`](property.md#setdisplaytype)、[`AddProperty`](property.md#addproperty)、[`DeleteProperty`](property.md#deleteproperty)、[`ModifyProperty`](property.md#modifyproperty)、[`ShowSpreadsheet`](property.md#showspreadsheet)、[`SwitchTab`](property.md#switchtab)、[`DumpSpreadsheet`](property.md#dumpspreadsheet)

### [畫面與目前位置](view.md)（17 個）

[`ViewPalette`](view.md#viewpalette)、[`ViewToolbar`](view.md#viewtoolbar)、[`ViewStatusBar`](view.md#viewstatusbar)、[`ViewGrid`](view.md#viewgrid)、[`ViewGridReference`](view.md#viewgridreference)、[`GoToRelative`](view.md#gotorelative)、[`GoToAbsolute`](view.md#gotoabsolute)、[`GoToGridReference`](view.md#gotogridreference)、[`GoToBookMark`](view.md#gotobookmark)、[`ZoomIn`](view.md#zoomin)、[`ZoomOut`](view.md#zoomout)、[`ZoomArea`](view.md#zoomarea)、[`ZoomAll`](view.md#zoomall)、[`ZoomSelection`](view.md#zoomselection)、[`ZoomScale`](view.md#zoomscale)、[`PrintGrid`](view.md#printgrid)、[`DumpStatusBar`](view.md#dumpstatusbar)

### [專案、設計與頁面](project.md)（38 個）

[`Open`](project.md#open)、[`OPage`](project.md#opage)、[`NDesign`](project.md#ndesign)、[`NSchematic`](project.md#nschematic)、[`NPage`](project.md#npage)、[`CloseProject`](project.md#closeproject)、[`SelectPMItem`](project.md#selectpmitem)、[`GetSelectedPMItems`](project.md#getselectedpmitems)、[`GetPMItemName`](project.md#getpmitemname)、[`GetPMItemType`](project.md#getpmitemtype)、[`GetActivePM`](project.md#getactivepm)、[`GetActiveOpjName`](project.md#getactiveopjname)、[`GetActivePMDesign`](project.md#getactivepmdesign)、[`GetActivePage`](project.md#getactivepage)、[`GetPageNumber`](project.md#getpagenumber)、[`GetInstanceOccurrence`](project.md#getinstanceoccurrence)、[`GetActiveView`](project.md#getactiveview)、[`capGetActiveDocument`](project.md#capgetactivedocument)、[`IsDocModified`](project.md#isdocmodified)、[`IsSchematicViewActive`](project.md#isschematicviewactive)、[`GetLastMouseClickPointOnPage`](project.md#getlastmouseclickpointonpage)、[`capCloseChildViews`](project.md#capclosechildviews)、[`capCloseChildViewsExceptCurrent`](project.md#capclosechildviewsexceptcurrent)、[`EnableAllButCurrentWindowCloseMenu`](project.md#enableallbutcurrentwindowclosemenu)、[`EnableAllWindowCloseMenu`](project.md#enableallwindowclosemenu)、[`capSaveCompleteProject`](project.md#capsavecompleteproject)、[`AddFileToOutputFolder`](project.md#addfiletooutputfolder)、[`CreateTestBench`](project.md#createtestbench)、[`DumpPage`](project.md#dumppage)、[`SetDesignDumpFile`](project.md#setdesigndumpfile)、[`GetDesignDumpFile`](project.md#getdesigndumpfile)、[`svsDiffDesigns`](project.md#svsdiffdesigns)、[`capBatchAnnotate`](project.md#capbatchannotate)、[`COrPMPageIter_sNewPMPageIter`](project.md#corpmpageiter_snewpmpageiter)、[`COrPMInstanceIter_sNewPMInstanceIter`](project.md#corpminstanceiter_snewpminstanceiter)、[`COrPMOccurrenceIter_sNewPMOccurenceIter`](project.md#corpmoccurrenceiter_snewpmoccurenceiter)、[`COrPMLibPackageIter_sNewPMLibPackageIter`](project.md#corpmlibpackageiter_snewpmlibpackageiter)、[`COrPMLibSymbolIter_sNewPMLibSymbolIter`](project.md#corpmlibsymboliter_snewpmlibsymboliter)

### [PDF 匯出與自訂 DRC](output.md)（11 個）

[`CapPdfAddMarkStart`](output.md#cappdfaddmarkstart)、[`CapPdfAddMarkData`](output.md#cappdfaddmarkdata)、[`CapPdfAddMarkEnd`](output.md#cappdfaddmarkend)、[`CapPdfPrint`](output.md#cappdfprint)、[`CapPdfSetOption`](output.md#cappdfsetoption)、[`CapPdfGetOption`](output.md#cappdfgetoption)、[`capOnCustomDRCElectrical`](output.md#caponcustomdrcelectrical)、[`capOnCustomDRCPhysical`](output.md#caponcustomdrcphysical)、[`capGetDRCList`](output.md#capgetdrclist)、[`capGetDRCErrorSymbol`](output.md#capgetdrcerrorsymbol)、[`GetDRCErrorMessage`](output.md#getdrcerrormessage)

### [選項、環境與介面](system.md)（33 個）

[`GetOptionBool`](system.md#getoptionbool)、[`SetOptionBool`](system.md#setoptionbool)、[`GetOptionUInt`](system.md#getoptionuint)、[`SetOptionUInt`](system.md#setoptionuint)、[`GetOptionString`](system.md#getoptionstring)、[`SetOptionString`](system.md#setoptionstring)、[`SetFPViewerOption`](system.md#setfpvieweroption)、[`GetEnv`](system.md#getenv)、[`SetEnv`](system.md#setenv)、[`GetIniPath`](system.md#getinipath)、[`GetMACAddresses`](system.md#getmacaddresses)、[`GetProductVersion`](system.md#getproductversion)、[`GetToolName`](system.md#gettoolname)、[`GetLicenseString`](system.md#getlicensestring)、[`ClearSessionLog`](system.md#clearsessionlog)、[`DumpSessionLog`](system.md#dumpsessionlog)、[`ShowDialog`](system.md#showdialog)、[`AskUserInput`](system.md#askuserinput)、[`capDisplayMessageBox`](system.md#capdisplaymessagebox)、[`AddMenu`](system.md#addmenu)、[`AddAccessoryMenu`](system.md#addaccessorymenu)、[`TclSendKeys`](system.md#tclsendkeys)、[`capMoveMouseAndClick`](system.md#capmovemouseandclick)、[`SetAppWindowAsParent`](system.md#setappwindowasparent)、[`GetParent`](system.md#getparent)、[`OpenURL`](system.md#openurl)、[`OpenStartPage`](system.md#openstartpage)、[`RefreshStartPage`](system.md#refreshstartpage)、[`CapCommHandleRemoteRequest`](system.md#capcommhandleremoterequest)、[`TclScript`](system.md#tclscript)、[`Shell`](system.md#shell)、[`help`](system.md#help)、[`Exit`](system.md#exit)
