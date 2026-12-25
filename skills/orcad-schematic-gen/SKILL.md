---
name: orcad-schematic-gen
description: 從一份 Python spec 產生多頁 OrCAD Capture 17.2 電路圖（.OLB + .DSN）的完整流程：自建符號庫、放零件、off-page connector、電源與 GND 符號、net alias、NC 旗標、框線與 title block，經 capbridge 在 Capture 17.2 內建圖，再用 pstswp 與 Allegro netrev 驗收 netlist，用 Capture 25.1 匯出 A0 向量 PDF，並從 DSN 匯出帶 LCSC 料號的 BOM（含嘉立創上傳格式）；選用 Allegro 17.2 headless 產生並回讀 footprint（.dra/.psm/.pad）。當使用者要「用程式或 spec 產生 OrCAD schematic / .dsn」、「多頁圖、off-page 連接」、「pstswp / netrev 驗收」、「Capture 匯出 PDF」、「從 DSN 出 BOM、寫 LCSC / MPN 屬性」，或要重建 ESP32-PICO-D4 + TPS61201 範例時使用。Generate multi-page OrCAD Capture 17.2 schematics from a Python spec through the capbridge bridge, with pstswp/netrev acceptance, PDF export via Capture 25.1, LCSC BOM export and optional headless Allegro 17.2 footprint building.
---

# orcad-schematic-gen：從 spec 產生多頁 OrCAD 電路圖

這個 skill 把一條已經在 Capture 17.2 實測過的管線打包起來：一份 Python spec 進去，三頁 A0 的 `.DSN`、pstswp／netrev 驗收報告、PDF 和 BOM 出來。範例 ESP32-PICO-D4 + TPS61201 設計（3 頁、78 顆零件、58 條 net）整份放在 `examples/esp32_pico_dcdc/`，最近一次完整重建的結果是 pstswp 58/58 nets、78/78 parts，netrev 0/0/0，BOM 0 mismatch。

以下 `$SKILL` 指本 skill 的資料夾（`skills/orcad-schematic-gen`）。所有指令的路徑都來自設定檔、環境變數或命令列，沒有寫死的機器路徑。

這個資料夾裡沒有授權檔。單獨複製、打包或轉交給別人時，要附上 orcad-ccbridge repo 根目錄的 `LICENSE` 與 `NOTICE`。

## 1. 什麼時候用，什麼時候不要用

用：要從資料（零件表、pin 對應、連線）程式化產生乾淨的多頁 Capture 設計，並且要驗收 netlist、出 PDF 與 BOM。

不要用：

- 只想在已開啟的設計裡改幾個零件或拉幾條線：直接用 capbridge 的 MCP 工具（`capture_*`）。
- 需要階層式（hierarchical block）設計：這條管線只做平面多頁。
- 沒有 Capture 17.2：整條流程綁在 17.2 的 Dbo／GUI Tcl 上。

## 2. 前置需求

必要：

- OrCAD Capture 17.2（預設路徑 `C:\Cadence\Cadence_SPB_17.2-2016`），並且已安裝本 repo 的 capbridge，Capture 啟動後 bridge 在 port 9925 回應（`python capbridge.py --ping` 回 0）。安裝方式見 repo 根目錄的 README 與 cookbook 主題 `deploy`。
- 17.2 的 `pstswp.exe`、`netrev.exe`（跟著 SPB 17.2 安裝）。
- Python 3.11 以上（`tomllib`）。腳本只用標準函式庫；測試用 `unittest`，有 pytest 也能跑。
- Windows PowerShell 5.1（`run_*.ps1`）。

選用：

- Allegro 17.2 與 `PCB_librarian_expert` 授權：產生與回讀 footprint。`netrev.exe` 在同一個 17.2 安裝的 `tools\bin` 裡，第 6 步用它。
- Capture 25.1（預設 `C:\Cadence\SPB_25.1`）：匯出 PDF。17.2 自己的 PDF 匯出在實測時產出 0 byte，見第 7 節。

## 3. 設定

複製 `scripts/config.example.toml` 成 `scripts/config.toml`（已被 `.gitignore` 排除）。每個鍵的優先順序：命令列 > 環境變數 `OSG_<KEY>` > `config.toml` > 預設值。預設值就是標準 Cadence 安裝，用標準安裝的話不需要設定檔。

| 鍵 | 預設 | 環境變數 |
|---|---|---|
| `cadence_172_root` | `C:/Cadence/Cadence_SPB_17.2-2016` | `OSG_CADENCE_172_ROOT` |
| `cadence_251_root` | `C:/Cadence/SPB_25.1` | `OSG_CADENCE_251_ROOT` |
| `capture_172_exe` / `capture_251_exe` | `<root>/tools/bin/Capture.exe` | `OSG_CAPTURE_172_EXE` / `OSG_CAPTURE_251_EXE` |
| `capture_library` | `<17.2 root>/tools/capture/library` | `OSG_CAPTURE_LIBRARY` |
| `capbridge_dir` | 自動偵測：本 skill 往上兩層（repo 根目錄） | `OSG_CAPBRIDGE_DIR` |
| `capbridge_port` | `9925` | `OSG_CAPBRIDGE_PORT` |
| `out_root` | `out`（相對於目前目錄） | `OSG_OUT_ROOT` |
| `allegro_product` | `PCB_librarian_expert` | `OSG_ALLEGRO_PRODUCT` |
| `allegro_home` | `<out_root>/allegro_home`（自動建立；不要指到平常用的 Allegro HOME，見下方） | `OSG_ALLEGRO_HOME` |
| `footprint_dir` | `<out_root>/footprints` | `OSG_FOOTPRINT_DIR` |
| `psm_path` / `pad_path` / `dev_path` | 空（用 `;` 分隔多個資料夾） | `OSG_PSM_PATH` / `OSG_PAD_PATH` / `OSG_DEV_PATH` |

另外：`OSG_CONFIG`（設定檔路徑，等同 `--config`）、`OSG_SPEC`、`OSG_RUN`。

`psm_path`／`pad_path` 要指到你自己的 footprint 資料夾：netrev 靠它找 spec 裡寫的 footprint 名稱。

`allegro_home` 是只給這些腳本用的資料夾。`netrev.py`、`build_fp.py`、`check_fp.py` 每次執行都會覆寫裡面的 `pcbenv/env` 與 `pcbenv/allegro.ilinit`，這兩個檔的第一行有標記，不要手動改。其中任何一個檔已經存在卻沒有標記，或是連結時，腳本會中止，兩個檔都不動。唯一的例外是 `allegro.ilinit` 的內容和腳本自己產生的完全相同、只少了標記行，而且旁邊沒有 `env`、`env` 有標記，或 `env` 只有腳本會寫的那四行（`source $TELENV` 與 `psmpath`、`padpath`、`devpath` 三個設定；路徑值不檢查，會換成設定檔的值）：這時才會當成腳本自己的檔案覆寫。

產生與驗收的腳本（`gen_dsn.py`、`check_nl.py`、`netrev.py`、`bom.py`、`restart_capture.py`、`prepare_pdf.py`）共用這幾個命令列選項：`--spec <spec.py>`、`--run <名稱>`、`--out <輸出根目錄>`、`--config <config.toml>`；footprint 的 `build_fp.py`、`check_fp.py` 只吃 `--builders`、`--out`、`--config`。給了 `--config`（或 `OSG_CONFIG`）但檔案不存在會直接報錯，不會退回預設值。一次執行（run）的所有產物都在 `<out>/<run>/` 底下：

```
<out>/<run>/design/        .DSN .OLB .opj
<out>/<run>/tcl/           各階段送進 Capture 的 Tcl（A_lib / B_place / C_draw / D_gui .tcl）
<out>/<run>/pins.txt       階段 B 讀回的 pin hot spot
<out>/<run>/wires.json     階段 C 算出的線與別名
<out>/<run>/expected_nets.json
<out>/<run>/nl_<tag>/      pstswp 驗收用的複本與 allegro/pst*.dat
<out>/<run>/netrev/        netrev.lst、eco.txt
<out>/<run>/bom/           bom_<run>.csv、bom_<run>_jlc.csv、props.tsv
<out>/<run>/pdf/           給 25.1 的 DSN/OLB 複本、export.tcl、PDF
```

## 4. 管線總覽

| 階段 | 做什麼 | 指令 |
|---|---|---|
| 0 | 離線測試（不需要 Capture） | `tests/run_offline.py` |
| 1 | （選用）Allegro 17.2 headless 產生並回讀 footprint | `build_fp.py`、`check_fp.py` |
| 2 | 重啟 Capture 17.2（沒有任何專案、bridge 起來）；會強制結束 17.2 的 Capture，沒存的工作會消失，見步驟 2 | `restart_capture.py` |
| 3 | A 自建 .OLB → B 建設計並放零件、寫 BOM 屬性、讀回 pin → C 電源／off-page／別名／NC／框／備註／title block、存檔 | `gen_dsn.py A`、`B`、`C` |
| 4 | 再重啟 Capture，D 開專案、逐頁 `OPage` → `PlaceWire` → `PlaceNetAlias` → `File::Save` | `restart_capture.py`、`gen_dsn.py D` |
| 5 | pstswp 驗收 netlist | `check_nl.py` |
| 6 | netrev 驗收匯入 Allegro | `netrev.py` |
| 7 | 從 DSN 匯出 BOM | `bom.py` |
| 8 | Capture 25.1 匯出 PDF（手動或 computer-use 操作） | `prepare_pdf.py` + 第 7 節 |

為什麼 DB 建物件、GUI 拉線：用 `NewWireScalar` 在私有 session 建的線，GUI 開頁時每條都噴 `Wire read failure`，存檔後 pstswp 還會讓整頁零件從 netlist 消失。零件、off-page、global、文字、框、title block、NC 旗標用 DB 建；線一律在 GUI 用 `PlaceWire`，別名用 `PlaceNetAlias`（cookbook 主題 `multipage`）。

## 5. 逐步指令

PowerShell 範例（Git Bash 把路徑換成正斜線即可）。每一條指令都以 exit code 表示成敗；不要用管線接 `tail` 之類的東西，會把失敗吃掉（bash 要 `set -o pipefail`，PowerShell 每條後面檢查 `$LASTEXITCODE`）。

```powershell
$SKILL = "<repo>\skills\orcad-schematic-gen"
$SPEC  = "$SKILL\examples\esp32_pico_dcdc\spec.py"     # 換成你自己的 spec
$OUT   = "C:\work\osg_out"                              # 輸出根目錄
$RUN   = "r1"                                           # 每次重建換一個新名字
$C     = @("--spec", $SPEC, "--run", $RUN, "--out", $OUT)
```

### 步驟 0：離線測試

```powershell
python "$SKILL\tests\run_offline.py"
```

不需要 Capture。檢查產生器對範例 spec 的輸出和上次驗證過的 Tcl 逐字相同、BOM 寫檔格式沒變，以及各驗收腳本遇到失敗時確實回報失敗。改動 `gen_dsn.py` 之後一定要重跑。`ScrubTest` 是選用的檢查：把 `OSG_SCRUB_PATTERNS` 指到一份你不想出現在套件裡的字串清單（例如你自己的路徑或帳號名稱，一行一個），它會確認套件裡沒有任何檔案含有這些字串；沒設就 skip。它只比對得到 ASCII 字串，清單裡的中文不會命中，測試照樣通過；清單路徑打錯時也只會 skip，不會報錯，所以要看輸出確認這項真的有執行；清單少於 5 條會直接失敗。skill 不在 orcad-ccbridge repo 裡時（例如解壓到 `~/.claude/skills/`），`test_capbridge_autodetect_inside_the_repo` 也會 skip：自動偵測只在 repo 裡有效，裝在外面要在設定裡指定 `capbridge_dir`（第 3 節）。

### 步驟 0b：不接 Capture 先看產生的 Tcl（dry run）

```powershell
python "$SKILL\scripts\gen_dsn.py" all --dry --spec $SPEC --run dry1 --out $OUT --pins "$SKILL\tests\fixtures\pins.txt"
```

`--dry` 不連 Capture，只把 Tcl 寫到 `<out>/<run>/tcl/`。它同時會寫 `expected_nets.json`，階段 C 寫 `wires.json`，階段 D 寫 `.opj`，同一個 run 裡原有的會被覆寫，所以 dry run 要用自己的 `--run` 名稱。run 的 `design/` 裡已經有 `.DSN` 時，任何 `--dry` 都會在寫檔之前中止。階段 C 需要階段 B 的 pin 讀回檔；dry 時用 `--pins` 指定一份現成的（上面這份是範例 spec 的記錄）。自己的 spec 在第一次 live 跑完階段 B 之前沒有這份檔，所以 dry 只能用來檢查 A、B 階段。

### 步驟 1（選用）：footprint

```powershell
python "$SKILL\scripts\build_fp.py" --builders "$SKILL\examples\esp32_pico_dcdc\footprints.py" --out $OUT
python "$SKILL\scripts\check_fp.py" --builders "$SKILL\examples\esp32_pico_dcdc\footprints.py" --out $OUT
```

`build_fp.py` 會先刪掉 `footprint_dir` 裡同名的 `.dra`／`.psm` 再重建，builder 定義的每個 `.pad` 也會覆寫，所以 `footprint_dir` 要用專用資料夾，不要指到你的 footprint 庫。builder 模組是會被執行的 Python，只用信任的檔案。

用 Allegro 17.2 `-nograph -symbol package -product PCB_librarian_expert` 從 builder 模組產生 `.dra/.psm/.pad`，再 dump 回來逐 pin 比對座標、銅箔、solder mask（長寬各自比）與 paste 尺寸，並確認沒有 DRC 物件（`ALL OK` 才算過）。不比的：pad 的旋轉方向（轉 90 度後尺寸相符也算過）、silkscreen／assembly／外框圖形。`build_fp.py` 在 Allegro 回傳非 0、build log 有 `FAIL`／`-> nil`、沒有成功的 `finish` 行或缺 `.dra`／`.psm` 時以非 0 結束；指定了 builder 模組裡沒有的名字也會報錯。builder 的寫法見 `examples/esp32_pico_dcdc/footprints.py`；SKILL 輔助函式在 `scripts/fpgen.il`。產出在 `footprint_dir`，要讓 netrev 找得到，把這個資料夾（連同你自己的庫）列進 `psm_path`／`pad_path`。

### 步驟 2：重啟 Capture

```powershell
python "$SKILL\scripts\restart_capture.py" --run $RUN --out $OUT
```

> **注意，`restart_capture.py` 會強制結束（`Stop-Process -Force`）目前帳號看得到、執行檔在 17.2 安裝目錄底下而且檔名以 `Capture.exe` 結尾的每一個行程，不會先存檔，沒存的工作會直接消失。**
> 只在 17.2 的 Capture 專給產生器用、沒有人開著還沒存的設計時執行；有疑慮就先用 `capture_inspect` 看開著什麼，並先問使用者。

腳本不會先詢問，一執行就動手，所以要先由人確認沒有未存檔的設計再執行。它依序結束 17.2 的 Capture、刪掉該 run 的 `design/`（或命令列指定的資料夾）裡所有 `*lck`、重新啟動。`*lck` 是否還在使用、舊的 Capture 是否真的結束，它都不檢查：沒結束成功時，鎖檔照樣會刪，也照樣會再開一個 Capture，執行後要自己確認舊行程已經不在。`cadence_172_root` 含有 `[`、`]`、`*`、`?`、單引號（含彎引號）或反引號時，腳本會直接停下，不結束行程、不刪鎖檔，也不開 Capture。

啟動時它會自動回答兩個對話框：`Capture Custom Launch` 按 No（按 Yes 會跳過自訂 Tcl，bridge 就不會載入）；`projects were not properly closed` 按 Cancel（不重新載入舊專案）。只回答執行檔在 17.2 安裝目錄底下、檔名以 `Capture.exe` 結尾的行程跳出的對話框，25.1 或其他程式跳出同名的對話框不會去按。bridge 通了才結束。

`bridge up` 只代表 `capbridge_port` 上有 Capture 回應，不代表就是剛啟動的這一個。`gen_dsn.py` 與 `bom.py` 的 Tcl 會送給正在監聽這個 port 的 Capture，所以執行前先關掉其他 Capture（包括 25.1）。階段 D 會核對 active design，階段 A、B、C 不會。

### 步驟 3：階段 A、B、C（同一個 Capture session，中間不要重啟）

```powershell
python "$SKILL\scripts\gen_dsn.py" A @C
python "$SKILL\scripts\gen_dsn.py" B @C
python "$SKILL\scripts\gen_dsn.py" C @C
```

- A：在 `<run>/design/` 建自訂 `.OLB`。回傳 `saveLib` 不是 1 或 `badPinNumbers` 不是 0 就以非 0 結束。`design/` 裡已有 `.OLB` 而沒有 `.DSN` 時，A 會先刪掉那個 `.OLB` 再重建。
- B：建 `.DSN` 與各頁、放零件、寫 BOM 屬性（`LCSC`／`MPN`／`Manufacturer`／`DNP`），把每個 pin 的 hot spot 寫到 `<run>/pins.txt`。run 名稱要全新。
- C：讀 `pins.txt` 算出所有線與別名（寫 `wires.json`），用 DB 放電源／off-page／文字／框／title block／NC，存檔並關閉 session。有 NC 旗標設不上（`ncbad` 非空）或 `save` 不是 1 就以非 0 結束。

run 的 `design/` 裡已經有 `.DSN`（不論檔名）時，`A`、`B`、`all` 都會中止（`design exists`），`.OLB`、`expected_nets.json` 和其他檔案都不會動；要重建就換一個新的 `--run`。

session 物件放在 Tcl 全域 `::esp(...)`，所以 A、B、C 之間 Capture 不能重啟。

### 步驟 4：階段 D（GUI 拉線）

```powershell
python "$SKILL\scripts\restart_capture.py" --run $RUN --out $OUT
python "$SKILL\scripts\gen_dsn.py" D @C
```

> **注意，這裡的 `restart_capture.py` 同樣會強制結束 17.2 的 Capture、不會先存檔，執行前先照步驟 2 的警告確認。**

重啟是為了讓 GUI 裡只有這一個專案：`OPage` 作用在「目前 active 的 PM design」，同時開著頁名相同的舊專案，`PlaceWire` 會畫到別的設計而且不報錯。D 會寫 `.opj`、開專案，每一頁：`OPage` → 檢查 active design 的路徑就是這個 run 的 `.DSN` → `PlaceWire` 全部的線 → `PlaceNetAlias` → `Menu "File::Save"`（`File::Save` 只存 active 那一頁，所以每頁都要存）。輸出每頁一行 `placed=… aliases=… bad=0 onpage=N/N`；`bad` 不是 0 或 `onpage` 少於預期線數就是失敗（`PlaceWire` 遇到中途的 pin 會把線切段，所以可能比預期多：範例的去耦電容 rail 穿過好幾個 pin，實測 POWER 78/56、MCU 166/154，沒有 rail 的 IO 46/46）。`--pages "MCU IO"` 只畫指定的頁；頁名要和 spec 完全一致（大小寫也算）、每頁只能列一次，不然直接報錯、什麼都不畫。同一個 run 裡畫過的頁不能再畫，否則每條線都會多一份；D 一開始就把要畫的頁記在 `<run>/D_pages_started.txt`，再對同一頁跑 D 會直接中止。D 中途失敗就換一個新的 `--run` 從 A 重建。

### 步驟 5：pstswp 驗收

```powershell
python "$SKILL\scripts\check_nl.py" a @C
```

`a` 是這次驗收的標籤（工作資料夾 `<run>/nl_a`，不可已存在）。流程：複製 `.DSN`、跑 `run_pstswp.ps1`、解析 `pstxnet.dat` 與 `pstxprt.dat`，與 `expected_nets.json`（由 spec 算出）逐 net 比對，並檢查每顆零件的 footprint 名稱出現在 netlist 裡、netlist 沒有 spec 以外的零件。pstswp 本身回非 0，或 `netlist.log` 有 `ERROR(`，也算失敗。exit 0 才算過。pstswp 把「沒接的 pin」和「設了 NC 的 pin」都放進名叫 `NC` 的 net，所以 spec 的 NC 腳也算在 `NC` 的期望值裡。

### 步驟 6：netrev 驗收

```powershell
python "$SKILL\scripts\netrev.py" a --run $RUN --out $OUT
```

把 `nl_a/allegro` 匯入 `<run>/netrev/t.brd`：`netrev.exe -$ -e -n -i <pstswp allegro 資料夾> <t.brd>`，子行程環境 `HOME=<私有 Allegro home>`（`pcbenv\env` 設好 psmpath／padpath）、`CDSROOT=<17.2 根目錄>`。netrev 把 `netrev.lst` 與 `eco.txt` 寫在工作目錄，腳本事後搬進 `<run>/netrev/`。輸出 `NETREV 0/0/0` 且 exit 0 才算過（0 error、0 oversight、0 warning，代表所有 footprint 都找得到、net 都匯得進去）。

不管標籤是什麼，每次都寫同一個 `<run>/netrev/t.brd`，腳本不檢查它是否已經存在，重跑可能沿用或覆寫舊板。不要直接拿 `t.brd` 繼續布局，要用就先複製一份；要全新的板請用新的 run。

### 步驟 7：BOM

```powershell
python "$SKILL\scripts\bom.py" @C
```

pstswp 不會把自訂屬性帶進 Allegro netlist，所以 BOM 直接從存好的 `.DSN` 讀：複製一份 DSN、在私有 Dbo session 讀每顆零件的 `Part Reference`／`Value`／`PCB Footprint`／`LCSC`／`MPN`／`Manufacturer`／`DNP`，對照 spec 檢查（零件齊全、屬性逐項相同、沒有多餘零件），輸出：

- `<run>/bom/bom_<run>.csv`：依「LCSC 料號＋footprint＋DNP」分組，每顆零件都列（DNP 標出）；沒有料號的依值分組。
- `<run>/bom/bom_<run>_jlc.csv`：嘉立創／JLCPCB 上傳格式（`Comment, Designator, Footprint, LCSC Part #`），只含要貼裝且有料號的零件。

兩個 CSV 都是 UTF-8 with BOM。有任何 mismatch 就 exit 1。

### 步驟 8：PDF（Capture 25.1）

見第 7 節。

## 6. 怎麼寫 spec

spec 是一個普通的 Python 檔，用 `--spec` 指給腳本。腳本載入 spec 時會執行整個檔案，`--dry` 也一樣；設了 `OSG_SPEC` 時，連不需要 spec 的 `restart_capture.py` 與 `netrev.py` 也會載入它。spec 與 builder 都只用信任的檔案。最小可執行的範本：`examples/minimal/spec.py`（一頁、4 顆零件，離線測試會用它跑 dry run）；完整範例：`examples/esp32_pico_dcdc/spec.py`。

必要的模組屬性：

| 名稱 | 內容 |
|---|---|
| `PAGE_W_MIL`, `PAGE_H_MIL` | 頁面大小，單位 mil（A0 橫式 46811 x 33110） |
| `PAGE_W`, `PAGE_H` | 同一個頁面，單位 1/100 吋（= mil // 10） |
| `DESIGN`, `TITLE`, `DOC`, `REV` | 設計名稱（也是 `.DSN` 檔名）與 title block 欄位 |
| `OLB` | 自訂符號庫檔名，通常 `DESIGN + ".OLB"` |
| `PAGES` | 頁名清單 |
| `LIBPARTS` | 自建符號：名稱 → `dict(ref, fp, left, right, width, pitch, desc)`；`left`／`right` 是由上而下的 `(pin 名, pin 號, 類型)`，`None` 代表空一格；類型 IN=0 IO=1 OUT=2 PAS=4 POWER=7 |
| `BUILTIN` | 用到的 17.2 內建符號：package → `(olb, {pin 名: (pin 號, stub 方向)})`，方向 `up/down/left/right` 是 pin 往外伸的方向 |
| `PARTS` | 零件清單，每項 `dict(ref, part, page, x, y, value, fp, conn, mpn, rot)` |
| `FRAMES` | 每頁的框：`(x1, y1, x2, y2, 標題)` |
| `NOTES` | 每頁備註：`(x, y, [文字行])` |
| `bom_props(part)` | 回傳要寫在該零件上的屬性 dict（`LCSC`、`MPN`、`Manufacturer`、`DNP`），沒有就回 `{}` |

`conn` 是 `{pin 名: 連接方式}`，連接方式：

| 寫法 | 畫出來的東西 |
|---|---|
| `("pwr", NET)` | stub + `VCC_BAR` 電源符號，名稱 NET |
| `("gnd",)` | stub + `GND` 符號 |
| `("off", NET, 文字)` | stub + off-page connector（net 名 NET），旁邊印功能文字 |
| `("alias", NET)` | stub 上放 net alias NET |
| `("rail", NET)` | 同一零件同一側的多支 pin 併成一條 rail，頂端一個電源符號 |
| `("bank", NET, 群組)` | 去耦電容群：旋轉 90 度、等距堆疊，所有 pin 1 在一條 NET rail、所有 pin 2 在一條 GND rail，只放一個符號（x 必須對齊） |
| `("nc", 文字)` | no-connect 旗標，文字顯示在旁邊（可為空字串） |

寫 spec 的注意事項：

- 座標單位是 1/100 吋，Y 向下。零件位置是符號原點；旋轉後的 pin 位置不要自己算，階段 B 會把每個 pin 的 hot spot 讀回來，階段 C 用讀回的座標接線。
- 內建符號的 pin 編號與方向要先量過，並確認跟你的 footprint 的 pad 編號與極性一致（見第 9 節）。
- 送進 Tcl 的字串一律只能是 ASCII，而且不能含大括號（`{` `}`）。腳本會用斷言擋下來。
- footprint 欄位只是字串。範例裡的 `r0603`、`header_2x10_p2p54_dip_180m` 等是製作這個範例時用的名稱，本 skill 沒有附這些 footprint；請對照成你自己庫裡的名稱。
- BOM：範例用 `BOM_TABLE`（一列一條料：`refs, LCSC 編號, MPN, 廠牌`）加 `DNP_REFS`／`NO_PART_REFS`，並在檔尾用斷言保證每顆零件都有料號、或明列為裸焊盤／未定值。這個做法建議照抄：沒有料號又沒登記例外的零件，spec 一載入就會報錯。範例裡的料號與庫存是 2026-12-01 查的，會過期，下單前請重查。
- 資料夾 `examples/esp32_pico_dcdc/` 的 README 與 `EXPECTED.md` 說明範例的預期結果。

排版規則已經寫進產生器（不用 spec 操心），改產生器時不可退化：

- 左側 pin 的 off-page 用 `OFFPAGELEFT-L` 加 `SetMirror 1`（線接在箭頭尖端，`>>` 朝 pin），再把 `Name` 顯示屬性搬到左邊。
- 水平 pin 上的電源符號，標籤放在橫槓旁邊，不放橫槓上方（上方會落在上一列）。
- 左側 pin 的 alias 放在 stub 的外端，stub 長度至少名字寬度加 8，名字才不會壓到 pin 號。
- 垂直 pin 接 off-page：先往右拐 30，再放接頭，功能文字對齊接頭高度。
- GND 符號下垂約 17，所以 GND 後面緊接的水平電源 stub 拉長到 80。
- 每頁各自 `OPage`、確認 active design、`File::Save`。

## 7. Capture 25.1 匯出 PDF（手動或 computer-use）

17.2 的 PDF 匯出（`CapPdfPrint`，走 PostScript 印表機加 Ghostscript）在實測時產出 0 byte 的 `CapOutput.ps`，所以用 25.1 的 `XMATIC_DSN2PDF`。它會讀 17.2 設計的複本，原檔不動，輸出 A0 向量 PDF（範例是 3 頁，MediaBox 3370 x 2384 pt，約 1.7 MB）。25.1 的啟動對話框要有人（或 computer-use）依序操作，這一步沒辦法全自動。

先準備：

```powershell
python "$SKILL\scripts\prepare_pdf.py" @C
```

它把 `.DSN` 與 `.OLB` 複製到 `<run>/pdf/`，用 `export_pdf_25.tcl` 範本產生 `<run>/pdf/export.tcl`，並印出下面要用的指令。

操作步驟：

1. 先確定沒有任何 Capture 行程（17.2 也要關）；還開著的由使用者自己存檔並正常關閉，不要強制結束。已經有 Capture 在跑時，再啟動別個版本的 `Capture.exe <腳本>`，腳本會被送進「已經在跑的那一個」，腳本最後的 `Menu "File::Exit"` 會把 17.2 的工作視窗關掉。
2. 不帶任何參數啟動 25.1 的 `Capture.exe`（路徑見 `prepare_pdf.py` 的輸出）。命令列帶的腳本會在啟動對話框之後遺失，所以腳本改從 Command Window 執行。
3. 依序回答對話框：
   1. `Capture Custom Launch`（上次沒正常結束才會有）：按 **No**。
   2. `Product Choices`（標題帶版本，例如 `25.1 Capture CIS Product Choices`）：選 **OrCAD X Capture**，按 OK。**不要勾 `Use as default`**，那是使用者的持久設定，要勾必須先問使用者。
   3. 其他啟動時出現的視窗（例如帳號相關的視窗）依你自己的環境處理。Command Window 出現乾淨的 `Capture>` 提示才算好了。
   4. `projects were not properly closed`（有時在主視窗出現後才跳）：按 **Cancel**。它會擋住 tab 切換；點了沒反應就先截圖找它。
4. 在 Command Window（來源是 Command Window，不是 Session Log 或檔案選單）輸入 `prepare_pdf.py` 印出的那一行：

   ```
   source {<out>/<run>/pdf/export.tcl}
   ```

   輸入列可能殘留前一行文字，要在新的 `Capture>` 提示後輸入。腳本最後會 `Menu "File::Exit"` 把 25.1 收掉。
5. 驗收：

   ```powershell
   python "$SKILL\scripts\prepare_pdf.py" @C --check
   ```

   `PDF OK` 代表檔案是這次新產生的（`prepare_pdf.py` 準備時會刪掉這個 run 先前的 PDF 與 `export_log.txt`）、`XMATIC_DSN2PDF` 回 0、非空、檔頭是 `%PDF-`、最後 1024 位元組裡有 `%%EOF`（截斷的檔案沒有）。安裝了 PyMuPDF 的話另外印頁數與頁面大小，而且 PyMuPDF 打不開、要修補才打得開、或頁數不等於 spec 的頁數，都算失敗。最後仍要用眼睛看 PDF：逐區放大，確認 off-page 方向、標籤互壓。

啟動 25.1 時的其他狀況：

- 剛殺掉 17.2 就啟動 25.1，常常第一次直接結束，或跳 `This application has quit unexpectedly`（取消勾 `Include Design Data` 再 Close）。再啟動一次就好。
- 已經有一支 25.1 時，用桌面操作工具的「開啟應用程式」動作會再開一支新的，不要拿它切前景；用 PowerShell 對該行程的 `MainWindowHandle` 呼叫 `SetForegroundWindow`。
- 啟動過程中 PSpice 的背景元件可能短暫搶走前景，點擊被擋就再把 25.1 視窗帶到前景一次。

細節與證據見 cookbook 主題 `pdfexport`。

## 8. 驗收標準

整條管線通過的條件（範例的實際數字在 `examples/esp32_pico_dcdc/EXPECTED.md`）：

- 離線測試全過。
- `gen_dsn.py` 每個階段 exit 0（A、C 的回傳值不對也會以非 0 結束）。
- 階段 D 每頁 `bad=0`、`onpage` 不少於該頁預期線數（範例的 POWER、MCU 兩頁會比預期多）、最後 `saved`。
- `check_nl.py` exit 0：pstswp 本身 exit 0、`nets expected=N got=N mismatches=0`、spec 的零件都在 netlist 裡且 netlist 沒有 spec 以外的零件、`netlist.log` 沒有 `ERROR(`。`WARNING(` 不影響 exit code，看輸出的 `log_err_warn` 自己判斷。
- `netrev.py` 輸出 `NETREV 0/0/0`。
- `bom.py` exit 0：`mismatches=0`，零件數等於 spec。
- PDF：`prepare_pdf.py --check` 回 `PDF OK`，加上人工看圖。
- netlist 與 BOM 都抓不到的問題只能靠看圖與 dump：左右側 off-page 方向一致、標籤不互壓、有極性的零件（二極體、LED、MOSFET）的符號 pin 號對得上 footprint 的 pad／silk（見第 9 節）。

## 9. 重要的坑

細節與證據在 repo 的 cookbook，讀法是 `capture_cookbook` 的主題名稱：`multipage`、`headless`、`pdfexport`、`bomprops`。

1. 多頁設計不要用 DB wire，用 GUI `PlaceWire` + `PlaceNetAlias`；`OPage` 只作用在 active 的 PM design，所以 GUI 只開這一個專案；`File::Save` 只存 active 那一頁，每頁都存（`multipage`）。
2. 座標單位混用：頁面大小用 mil，物件座標用 1/100 吋。title block 放錯單位會跑到頁外幾十吋（`multipage`）。
3. 內建符號與你的 footprint 的 pin 編號或極性可能不一致，而 netlist 驗收只比 pin 號、抓不到。`LED`、`DIODE SCHOTTKY`、`MOSFET` 這類有極性的件，要 dump footprint 的 silk 極性標記對符號 pin 號（`headless`）。
4. pstswp 不帶自訂屬性，BOM 從 DSN 讀；寫入用 `SetEffectivePropStringValue`，存檔重開讀得回來（`bomprops`、`props`）。
5. Allegro 17.2 headless：`-nograph` 一定要 `-product PCB_librarian_expert`；用私有 `HOME` 隔離原本的 `allegro.ilinit`；子行程要有 `CDSROOT`；`netrev.lst` 與 `eco.txt` 寫在工作目錄（`headless`）。
6. footprint 產生：新圖沒有 `PACKAGE GEOMETRY/DIMENSION` 子類別，要先建；長寬相等的 pad 要用 `SQUARE`；`axlCompileSymbol` 的 DRC 錯誤會留成物件在 `.dra` 裡，每次都要 dump 確認為 0（`headless`）。
7. 不存在的 Dbo 方法名稱會讓錯誤訊息列出整個類別的所有方法（上萬字元）：`catch` 之後一律 `string range $e 0 200`。很多 getter 必須帶 `$st`，漏了只會得到 `Wrong number of arguments`。
8. 管線把失敗吃掉：不要 `cmd | tail` 之後再接 `&&`；每一步檢查 exit code。bash 迴圈裡的 Windows 路徑用正斜線。
9. 17.2 的 PDF 匯出壞掉、`Capture.exe <腳本>` 會進已在跑的實例、25.1 命令列腳本在啟動對話框後遺失：全部見第 7 節（`pdfexport`）。
10. 選料：footprint 上標的料號不一定存在，同料號不同包裝字尾的庫存可能差很多。要對原廠料表與庫存，不能只對 footprint 文字（`bomprops`）。

## 10. 檔案一覽

```
SKILL.md
scripts/
  config.example.toml     設定範本
  skillcfg.py             設定、run 資料夾、spec 載入
  bridge.py               唯一一個和 capbridge 說話的函式（send_tcl）
  gen_dsn.py              階段 A/B/C/D；--dry 不連 Capture，只寫檔（寫哪些檔見步驟 0b）
  check_nl.py             pstswp 驗收
  netrev.py               netrev 驗收（呼叫 run_netrev.ps1）
  bom.py                  BOM 與嘉立創 CSV
  restart_capture.py      重啟 Capture 17.2、回答啟動對話框（會強制結束 17.2 的 Capture，見步驟 2）
  prepare_pdf.py          準備與驗收 25.1 PDF 匯出（export_pdf_25.tcl 範本）
  build_fp.py, check_fp.py, fpgen.il, fpdump2.il   Allegro 17.2 headless footprint
  run_pstswp.ps1, run_netrev.ps1, run_allegro172.ps1, cap_sessionlog.ps1
examples/
  minimal/spec.py                  最小 spec
  esp32_pico_dcdc/                 完整範例：spec.py、footprints.py、README.md、EXPECTED.md
tests/                             離線測試與 golden fixtures
```

`cap_sessionlog.ps1 -Tail 60` 印出 Capture Session Log 的最後幾行，階段 D 出問題時用來看 Capture 自己報了什麼。它不會辨認哪一個是 Session Log：該 Capture 行程內超過 200 字元的文字框，每一個都會印出最後幾行。由 agent 執行時，這些內容會進到使用者的模型。
