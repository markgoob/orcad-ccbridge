# capbridge modules

Machine-readable catalog: [`catalog.tsv`](catalog.tsv) - one row per module, tab separated, columns `id / kind / path / title / summary / tags / sections / bytes`.

These files are the RUNTIME SOURCE OF TRUTH, not documentation about it: `mcp_server.py` builds its tool list from `tools/*.md` and `capture_cookbook` serves `cookbook/*.md`. Editing a module changes the server's behaviour on next start.

Regenerate the catalog after adding or editing a module:

```bash
python modules_build.py --index
```

## Authority order

When two modules disagree, prefer in this order:

1. a `cookbook` entry whose `## Verified` says **live** with a date
2. `capture_api`'s live probe against the running Capture
3. a `view` module's field list (kept honest by a drift test)
4. `vendor` modules - Cadence's text, never run here

## tool (11)

One per MCP tool. The `## Schema` block IS the tool's inputSchema at runtime.

| id | summary |
|---|---|
| [`capture_eval`](tools/capture_eval.md) | Evaluate arbitrary Tcl inside the running OrCAD Capture CIS session and return its value |
| [`capture_command`](tools/capture_command.md) | Run a single user-action (GUI-layer) command such as 'PlaceWire 4.0 1.0 6.0 1.0' or 'ZoomAll' |
| [`capture_status`](tools/capture_status.md) | Triage: is Capture running, is its main thread responding, is the bridge answering, IS A MODAL DIALOG UP, is a schematic view active, are the local in |
| [`capture_api`](tools/capture_api.md) | Look up a Capture Tcl command: does it exist in THIS build, what are its arguments, and (for a class name) its inheritance chain |
| [`capture_doc`](tools/capture_doc.md) | Show the Cadence app note's own reference entry for one command: every overload, parameter types, return type, plus the surrounding manual text |
| [`capture_guide`](tools/capture_guide.md) | Retrieve a prose section of the Cadence 'OrCAD Capture TCL/Tk Extensions' app note by heading (the scripting model, the database API tutorial, the wor |
| [`capture_cookbook`](tools/capture_cookbook.md) | Curated, provenance-tagged recipes and the traps behind them |
| [`capture_inspect`](tools/capture_inspect.md) | Read the open design without hand-writing marshalling |
| [`capture_netparts`](tools/capture_netparts.md) | ANSWER 'how many <footprint> parts sit on net <name>' -- and any other filtered net-to-part question -- against the open design |
| [`capture_launch`](tools/capture_launch.md) | Start OrCAD Capture when nothing is running, choosing the install that actually carries the bridge autoload shim |
| [`capture_dialog`](tools/capture_dialog.md) | Read what a modal dialog blocking the bridge actually SAYS, and dismiss it only by naming its button |

## cookbook (24)

One per `capture_cookbook` topic: signatures, runnable Tcl, and the traps behind them.

| id | summary |
|---|---|
| [`session`](cookbook/session.md) | 接上 session、拿到「現在這個」design（★ GetActiveDesign 不可信） |
| [`inspect`](cookbook/inspect.md) | 用 captureinspect 取代手寫 marshalling（建議首選） |
| [`netparts`](cookbook/netparts.md) | 數「某條 net 上有幾顆某 footprint 的零件」（capturenetparts） |
| [`discovery`](cookbook/discovery.md) | 不靠手冊，直接問這個 build 真正的簽名 |
| [`useraction`](cookbook/useraction.md) | user-action 指令（PlaceWire / PlacePart / SelectObject）與它們的前提 |
| [`gui`](cookbook/gui.md) | ★ 從行程外面驅動 Capture 視窗（弄出 schematic view、把 modal dialog 按掉） |
| [`create`](cookbook/create.md) | 純資料庫路徑建 design（不碰 GUI、不彈 dialog） |
| [`props`](cookbook/props.md) | 讀寫 property（user / display / effective） |
| [`lib`](cookbook/lib.md) | 唯讀列舉 .olb / .dsn（用私有 session，不動 GUI） |
| [`traps`](cookbook/traps.md) | protocol 層：現在真正的行為（含幾條已經修掉的舊坑） |
| [`transactions`](cookbook/transactions.md) | 寫入路徑：transaction / undo（設計建議，transaction 與 undo marker 還沒有在真機跑過） |
| [`caparray`](cookbook/caparray.md) | 建一頁整排水平去耦電容（範例為 5 欄 × 30 列）：DB 路徑放件、user-action 路徑接線，兩層各做各的；spec 第 6 欄型別 CAP／TRI／RES（對地電阻） |
| [`libpart`](cookbook/libpart.md) | 建 library part 的完整路徑，以及三個會「資料對、畫面錯」的靜默雷區 |
| [`deploy`](cookbook/deploy.md) | 把 bridge 裝進一台新機器（autoload 位置、shim、不要蓋掉別人的安裝） |
| [`winread`](cookbook/winread.md) | gui 那條是按下去，這條是先看清楚再按 — 三支現成 PowerShell 工具 |
| [`tricap`](cookbook/tricap.md) | 一欄式擺放、匯流排直接穿過 hotSpot、以 net 物件比對驗證連通性 |
| [`mixnet`](cookbook/mixnet.md) | 不同腳距的零件靠「每欄自己的軌距」共存，再用一條頂端幹線併成同一條 net |
| [`pagedelete`](cookbook/pagedelete.md) | ★★★ 批次刪 schematic page（可用，但兩個坑會殺掉整個 session） |
| [`newdesign`](cookbook/newdesign.md) | capNewProject／capOpenProject 會跳 modal dialog；capNewDesign（無參數）不跳框，直接在 cwd 建檔並開啟；含安全模式對話框與按鈕比對規則 |
| [`multisection`](cookbook/multisection.md) | 一顆連接器拆成數段、腳在右側、訊號腳短線接 OFFPAGELEFT-L、GND 腳接分段匯流線；從零建庫、拉線到存檔，netlist 仍是一個元件 |
| [`multipage`](cookbook/multipage.md) | 私有 session 的 DB wire 在多頁設計會讓 pstswp 整頁掉件；DB 放零件/off-page/global/文字/框/title block/NC，線用 PlaceWire、別名用 PlaceNetAlias，每頁 OPage 後各自 File::Save。左側 off-page 用 OFFPAGELEFT-L 鏡像，電源標籤放橫槓旁，別名從外端寫 |
| [`headless`](cookbook/headless.md) | -nograph 要帶產品參數（-product PCB_librarian_expert，或舊式的 -designer）；HOME 指到私有 home 才不會載入使用者的 allegro.ilinit 與其中的外掛；SKILL 產生 .dra/.psm/.pad 的五個雷；dump footprint 對 symbol 的 pin 號與極性；netrev 把 log 寫在 cwd；PCB 天線用自訂形狀焊墊＋原理圖帶 NET_SHORT，並在只放這顆零件的板子複本上驗 DRC 與鋪銅（只驗 footprint，不代表整塊板） |
| [`pdfexport`](cookbook/pdfexport.md) | 17.2 的 CapPdfPrint 實測產出 0 byte 的 CapOutput.ps；複製 .DSN/.OLB 給 25.1，用 XMATIC_DSN2PDF 出 A0 向量 PDF。Capture.exe 帶腳本會被 DDE 送進已在跑的 Capture；25.1 的命令列腳本會在啟動對話框之後遺失，要從 Command Window source；對話框與主視窗可能不在前景：對話框用 PID 的 AppActivate 拉，主視窗再加 Alt、ShowWindow、SetForegroundWindow |
| [`bomprops`](cookbook/bomprops.md) | szlcsc 搜尋頁用瀏覽器擷取（查詢會送到外部網站，未公開的設計先問使用者）；選料對原廠表、footprint、庫存；LCSC/MPN/Manufacturer/DNP 用 SetEffectivePropStringValue 寫在 placed instance，存檔重開讀得回、之後 GUI 拉線存檔也還在；BOM 從 DSN 讀（平坦設計），多段式零件先合併，再依料號＋footprint＋DNP 分組，另出嘉立創格式 |

## view (13)

One per `::ccbx::` view. Source of truth for the FIELD LIST; the Tcl lives in `capbridge_lib.tcl`.

| id | summary |
|---|---|
| [`designs`](views/designs.md) | ::ccbx::designs |
| [`hier`](views/hier.md) | ::ccbx::hier |
| [`libs`](views/libs.md) | ::ccbx::libs |
| [`netparts`](views/netparts.md) | ::ccbx::netparts |
| [`nets`](views/nets.md) | ::ccbx::nets |
| [`pages`](views/pages.md) | ::ccbx::pages |
| [`parts`](views/parts.md) | ::ccbx::parts |
| [`pins`](views/pins.md) | ::ccbx::pins |
| [`props`](views/props.md) | ::ccbx::props |
| [`schematics`](views/schematics.md) | ::ccbx::schematics |
| [`selection`](views/selection.md) | ::ccbx::selection |
| [`summary`](views/summary.md) | ::ccbx::summary |
| [`wires`](views/wires.md) | ::ccbx::wires |
