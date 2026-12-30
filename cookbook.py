#!/usr/bin/env python3
"""cookbook.py - curated, provenance-tagged recipes for OrCAD Capture Tcl.

This is the lowest rung of the authority ladder and it says so.  Its value is
not that it is exhaustive but that every entry carries an honest `verified`
string saying HOW it is known.  Keep "verified" honest -- it is the whole point
of the file.  Three provenance levels are used:

    實測通過 (live)   ran against the real Capture session and returned this
    stub 測試通過     ran under Cadence tclsh 8.6 with the Dbo* API stubbed:
                      syntax, control flow and framing are proven, SEMANTICS
                      are not
    app note only     read out of the Cadence app note, never executed here

Anything marked "app note only" may be wrong for this build -- the index still
lists 147 documented commands that are absent from the 17.2 binaries.  (It was
170 until the list was depolluted: 24 of them were bare method names whose
class-qualified form IS in the binaries, sMakeCPoint and sGetConstCharPtr among
them, i.e. calls this very file uses.)  That 147 was re-read out of
api_index.json, not copied from a report -- but the index can be
rebuilt, so re-read it rather than quoting this line.

READ WHICH WIRE PROTOCOL A "live" TAG RESTS ON.  Live runs over the old
protocol and over the current one are not worth the same.  These are the marks;
what each one covers is what the topic's own text says was run:

    live（舊版通道 v1）  live over the old wire protocol v1, in a Capture
                       session that no longer exists.  What those runs
                       established about the Dbo* API still stands (the API did
                       not change); what they established about the BRIDGE does
                       not, because the protocol was then rewritten to v2
                       (verb-checked frames, non-blocking reads, one request
                       per connection, a reentrancy refusal).
    live               measured in the real program.  Where the bridge was used, it
                       spoke wire protocol v2; topics about other programs say
                       what they ran in.  The first of these sessions
                       was Capture 17.2 with a test project open, through the
                       capture_* tools themselves.
                       THAT WAS THE FIRST TIME the tools completed round trips
                       to a real Capture.  An earlier version of this docstring
                       said "no capture_* tool has ever completed a round trip
                       to a live Capture" -- that sentence was true when it was
                       written and is now FALSE; it is corrected here rather
                       than deleted so the change of state is visible.
    offline            ran in Cadence tclsh 8.6 or a stock CPython, not in
                       Capture; "stub 測試通過" above says what that proves
    手冊 (manual)       read out of the app note or api_index.json, never
                       executed; the same level as "app note only" above

What the first v2 session actually covered, and nothing more: capture_inspect
what = summary, designs, libs, schematics, pages, wires, parts, pins all ran
live and read back correctly, and PlaceWire / PlacePort / PlacePart all took
effect and were read back through capture_inspect.  STILL NOT EXERCISED LIVE,
as of the end of that session: what = nets, hier, selection, props, and every
write path in the `props` and `transactions` recipes.  Do not let one live tag
two lines away lend credibility to an untested neighbour.

AN OFFLINE PASS IS NOT A CLAIM ABOUT CAPTURE, and nothing in this file should
be read as one.  The stubs were written from the app note, so a wrong shared
belief about a Dbo* call passes offline exactly as cleanly as a right one.
Most of the v2 protocol round (record escaping, the capture_command
allow-list, the degraded status, the bounded socket reads) was still measured
offline, in Cadence tclsh 8.6.0 and a stock CPython.  What remains unproven is
listed in guide/verification.md〈沒有真機驗過的〉.

The sharpest lesson of that v2 session is in `session`: capbridge shipped for a
day answering `#status ok` with ZERO ROWS for every design-reading view, while
three wires sat visibly on screen, because GetActiveDesign returns NULL in the
normal working state.  A wrong answer stamped success.  That is the failure
mode this file's `verified` strings exist to make less likely -- keep them
honest even when honest is embarrassing.
"""

from __future__ import annotations

import os

RELEASE = "SPB_17.2"

BASICS = """\
# 先讀這個 — 不讀會踩到會毀掉 session 的坑

## ★★ 1. 沒有 watchdog，寫錯迴圈會永久卡死 Capture

每個 request 都在 Capture 的**單一主執行緒**上跑。**已經開始跑**的 request
沒有 execution timeout、沒有 cancel channel、沒有 watchdog。一個不會結束的
迴圈 = Capture 永久卡死，而且**沒有任何辦法透過 bridge 救回來** ——
事件迴圈本身就是被卡住的那個東西，所以 `after` 排的 watchdog 永遠不會觸發。

有一次 recon 就是這樣把 session 弄死的：private bytes 一路漲到超過整台機器的
實體記憶體，port 9925 還是能 connect（15 ms）但永遠不回應，最後只能把整個
process 砍掉。

v2 能擋的只有「還沒開始跑」的部分：request frame 沒在 15 秒內到齊會被關掉，
caller 已經掛斷的 request 會被丟棄不執行。**進到 `uplevel #0` 之後就沒救了。**

推論：`connect()` 成功**不代表** bridge 活著。健康檢查一定要是有時限的
round trip（`capture_status` 就是這樣做的）。

## ★★ 1b. 「bridge 不回話」有三種原因，從 client 端**長得一模一樣**

不要看到沒回話就當成「卡住、沒救了」：三種裡只有一種真的沒救。急著結束行程，
會白白丟掉一個還救得回來的 Capture，連同使用者沒存檔的東西。

三種都是：`connect()` 成功、frame 送得出去、**逾時之前等不到回覆**。

| 症狀相同，原因不同 | 能不能救 | 怎麼做 |
|---|---|---|
| **A. 送進去的 Tcl 有不會結束的迴圈** | **不能**，理由見上面第 1 點 | 只能結束行程，由使用者決定 |
| **B. Capture 彈了 modal dialog** | **能，而且很快** | 從外面把對話框按掉 |
| **C. 腳本還在跑**（例如大型走訪） | 不用救，跑完就會恢復 | 等，再用 `capture_status` 複查 |

B 為什麼會這樣：modal dialog 不是 deadlock，它在主執行緒上**繼續轉 message
loop**，只是你的 request 停在那一行等對話框關掉。所以 bridge 那邊看起來是
「第一個 request 永遠不回來，之後的可能拿到 `capbridge: BUSY`，也可能等不到回覆」。

**怎麼分辨：**去找一個屬於 Capture 行程、可見的 **`#32770`** 視窗
（`#32770` 是 Win32 dialog 的 window class）。找得到 = B。找不到 = A 或 C，
這兩種只有時間分得出來：先等一段時間，再用 `capture_status` 複查。
要不要結束行程由使用者決定，結束就會丟掉還沒存檔的修改。

**B 的解法（live 實測，發生過四次，四次都成功）：**

```
找到那個可見的 #32770（owner = Capture 的 PID）
  -> 先讀它的內容，問過使用者要按哪個鈕（按錯可能丟掉還沒存的修改）
  -> PostMessage 給它的按鈕 hwnd：BM_CLICK (0x00F5)
  -> 或 PostMessage 給 dialog 本身：WM_COMMAND，wParam = IDOK (1) 或 IDCANCEL (2)
```

按掉之後 bridge **立刻**恢復（實測 15 ms 就回話了），不用重開；按對鈕就不會掉工作。

那四次是怎麼來的（都值得記住，因為它們是最容易誤觸的呼叫）：
`capOpenProject` 不給參數一次、`Open` 給了物件路徑一次（**每次失敗呼叫彈一個**
對話框）、`PlacePart` 給了猜的 device 名兩次。細節見 `useraction` 與 `gui`。

⚠ 不要因為 B 有解就放鬆對 A 的警戒：**A 真的沒救**，而且 A 才是會把整台機器的
記憶體吃光的那個。寫迴圈之前先讀第 2 點。

## ★★ 1c. 「開了專案」不等於「可以下 PlaceWire」—— 這是最容易白白浪費第一小時的一件事

所有 user-action 指令（`PlaceWire` / `PlacePart` / `PlacePort` / `Select*` …）
的前提是 **`IsSchematicViewActive` 回 1**。

**把專案打開並不會給你這個。** 頁面確實會以 MDI child 的形式開出來，但
**Start Page 還是 active 的那個 child**，於是 `IsSchematicViewActive` 一直是 0，
每個 Place* 都丟 `RuntimeError Command Requires SchematicView`，
而且看畫面**完全看不出哪裡不對** —— 圖就在那裡。

要讓它變成 1，必須把 schematic 的 MDI child **變成 active**：
`SendMessage WM_MDIACTIVATE (0x0222)` 給 MDIClient，wParam = schematic child hwnd。
完整順序（含用選單開專案）見 `capture_cookbook topic='gui'`。

第一件事永遠是問狀態，不要用猜的：

```
capture_inspect what=summary   ->  schematic_view_active 那一列
```

（live 實測：TEST.opj 開著、頁面在前景時，這一列是 1。）

## ★★★ 1d. 零列**不是**「這個設計沒有東西」的證明 —— `GetActiveDesign` 會在正常狀態下回 NULL

上面三點是「bridge 看起來壞了」。這一點相反：**bridge 看起來好好的，答案卻是錯的。**
這是本專案至今最糟的一次輸出，也是最值得記住的一個形狀。

`$session GetActiveDesign` 追的是 **project-manager 視窗**，不是「哪個 design 載入了」：

| 現在 active 的是 | `GetActiveDesign` | `GetActivePMDesign` |
|---|---|---|
| schematic page（**＝一般在畫圖的狀態**） | **NULL** | 有效 |
| project manager / Start Page | 有效 | 有效 |

舊版的 `::ccbx::activeDesign` 在 NULL 時回空字串，而每個呼叫端都把空字串
當成「就 return 吧」，於是 **schematics / pages / parts / pins / wires / nets /
hier / props 全部回 `#status ok` 加零列** —— 而畫面上明明有三條 wire，
直接對 `GetActivePage` 下 `NewWiresIter` 也找得到。**錯的答案被蓋上成功的章。**

已用 fallback chain 修掉（`GetActiveDesign` → `GetActivePMDesign` → session 第一個
design + `degrade` note）。但**這個形狀要自己記住**：

* 手寫 Tcl 時**不要單押 `GetActiveDesign`**，用 `session` recipe 的 fallback chain。
* 拿到零列時，先看 `what=summary` 的 `open_design` 與 `schematic_view_active`，
  再決定要不要相信那個零。
* 「沒有 design 開著」跟「我找不到 design」是兩件事，回報時要分開。

## ★★ 2. 兩種 iterator，終止條件不一樣，用錯是災難級

```tcl
# 物件型 iterator → 回 NULL 才停
for {set w [$it NextWire $st]} {$w != "NULL"} {set w [$it NextWire $st]} { ... }

# 名稱型 iterator → 回 DboState，要測 [$st Failed]
set s [DboTclHelper_sMakeCString]        ;# 無參數 = 空 buffer，NextName 寫進去
set st2 [$it NextName $s]
while {[$st2 Failed] != 1} { ... ; set st2 [$it NextName $s] }
```

用 `== 0` 測名稱型 iterator **永遠不會成立** —— SWIG handle 是
`_<addr>_p_DboState` 這種字串。這就是弄死 session 的那一行。

⚠ 上面刻意寫成 `DboTclHelper_sMakeCString` 而不是 `::ccbx::buf`。
`::ccbx::*` 這組 helper 是 **capture_inspect** 與 **capture_netparts** 載入
`capbridge_lib.tcl` 才有的；`capture_eval` 是**逐字**送出你的 script（所以錯誤行號
才會準），沒有任何 preamble，不會替你載入。同一個 Capture session 先跑過那兩個工具
之一，capture_eval 才看得到，否則是 `invalid command name`。不要依賴它。

## ★★ 3. 字串 getter 不回傳字串

```tcl
# 錯 — 拿到的是 DboState，不是文字
set v [$inst GetPartValue]

# 對 — 先配 buffer，getter 寫進去，再取出來
set b [DboTclHelper_sMakeCString]     ;# 無參數 = OUT buffer
$inst GetPartValue $b
set v [DboTclHelper_sGetConstCharPtr $b]
```

`DboTclHelper_sMakeCString` 有參數 = 轉入（INPUT），無參數 = 配空 buffer（OUTPUT）。
這是最常見的錯法。

## ★★★ 4. sMake* 是裸 C++ 配置，沒有 GC —— 而且只有一種釋放方式能用

每個 `sMakeCString` / `sMakeCPoint` 都是裸配置，放在迴圈裡忘記 = 洩漏。
recon 那次記憶體失控就是這樣來的。

☠ **但不要呼叫 `DboTclHelper_sDeleteCString`。一次都不要。**
這一段改寫過。舊版寫的是「配對 `sDelete*`，**或**最後呼叫
`sReleaseAllCreatedPtrs`」—— 那個「或」讀起來像兩個可互換的選項，
**實際上兩個一起用是致命的，而且你避不開第二個**。

live 逐步探測（每一步寫檔標記，全程沒有任何設計操作）：

    A1 make -> A2 got _<addr>_p_CString -> A3 deleted individually -> [行程死亡]

A4 從來沒被寫出來，也就是 Capture 死在 `sReleaseAllCreatedPtrs` 裡面。
`sDeleteCString` 釋放了 CString，但**沒有把它從行程層級的「已建立指標」清單
移除** —— 之後任何 `sReleaseAllCreatedPtrs` 都會 double free。

為什麼避不開：`capture_inspect` 每次收尾都呼叫 `sReleaseAllCreatedPtrs`。
所以「手寫腳本跑過一次 `sDeleteCString`」＝「下一個 `capture_inspect` 必死」，
**中間隔了幾個 request 都一樣**。這個形狀非常難診斷：崩潰發生在一個看起來
完全無辜的唯讀呼叫上，而真正下毒的那一行早就跑完了。本專案就因此把三次
崩潰誤歸給 `DboSchematic::DeletePage`，寫進 cookbook 兩次都是錯的，直到做了一次
「完全不碰資料庫」的對照實驗才找到真兇。

出貨的 `capbridge_*.tcl` 全部是乾淨的（`sDeleteCString` 出現 0 次）。
手寫腳本要跟進：**全部交給 `sReleaseAllCreatedPtrs`**。

**順序很重要**：`sReleaseAllCreatedPtrs` 會一次作廢所有配置，
所以一定要先把 CString 解成純 Tcl 字串，再 release。

## ★ 5. 每個 New*Iter 要配對「iterator 自己的」typed destructor

destructor 名字是 **iterator 的類別**，不是擁有者的類別：

| 呼叫 | destructor |
|---|---|
| `$design NewViewsIter` | `delete_DboLibViewsIter`（繼承自 DboLib！） |
| `$sch NewPagesIter` | `delete_DboSchematicPagesIter` |
| `$page NewPartInstsIter` | `delete_DboPagePartInstsIter` |
| `$page NewWiresIter` | `delete_DboPageWiresIter` |

✅ **更新（live）：那次預檢涵蓋的 13 個 typed destructor 全部存在於
這個 build。** 舊版這裡寫著「一個都沒有對真實 build 執行過」，那句話已經**不成立**：
`capture_inspect what=summary` 對當時的 15 個 cleanup 指令做 `info commands` 預檢，
在當時那個 Capture session 上回 `cleanup_commands_missing = none`。名字是從 SWIG 的 C++ class
命名規則推出來的，但推對了。

⚠ **但那個 live 數字現在已經不是全部。** what=ports 之後又加了三個 destructor：
`delete_DboPagePortsIter`、`delete_DboPageGlobalsIter`、
`delete_DboPageOffPageConnectorsIter`。它們是在上面那次 live 預檢**之後**才進來的，
所以**沒有被那次檢查涵蓋**，目前只是照同一套 SWIG 命名規則推出來的名字。
現在 `::ccbx::DTORS` 一共 **18** 個（16 個 typed iterator destructor +
`delete_DboSession` + `DboTclHelper_sReleaseAllCreatedPtrs`）。
下次開真機時，`what=summary` 的 `cleanup_commands_missing` 就是最便宜的確認方式 ——
如果那三個名字推錯了，它會直接把名字列出來。

**而且它們一度是頭號嫌犯，現在已經洗清。** 追一個記憶體洩漏時
先懷疑是 destructor 名字錯導致每次呼叫安靜洩漏，量下去才發現不是 —— 真兇是
mcp_server 每次 `capture_inspect` 都把整個 helper library 重新推一遍
（見 `inspect` 的坑）。**先量再修**，這一輪的教訓就是這個。

⚠ 仍然成立的部分：`cleanup_commands_missing` 只抓得到「名字不存在」，
抓不到「名字存在但釋放錯東西」—— 後者要量記憶體，做法見
`guide/verification.md`〈還沒關掉的關卡〉第 2 條。
離線測試也仍然**結構上**抓不到名字寫錯（stub 自己定義了它要呼叫的
名字），所以這個 live 預檢是唯一便宜的把關。

## ★ 6. handle 跨 request 會失效

每次 bridge 呼叫是獨立的 evaluation。`::ccb::ev` 用 `uplevel #0`，
變數會留著，但 Dbo* handle 指到的東西可能已經不同。
要跨呼叫定位物件，用**穩定的 key**（名稱／座標／property）重新查，不要存 handle。

## ★ 7. 沒有 namespace 隔離；並行 request 是**被拒絕**，不是排隊

`uplevel #0` 表示每個 script 跟 Capture 自己的 Tcl 共用同一個 global namespace。
變數會互相覆蓋，這點沒變 —— 用穩定的前綴，別用 `$i`、`$tmp`。

v2 加了 reentrancy guard：**已經有 request 在執行時，第二個被處理到就會被拒絕**，
回 `capbridge: BUSY`（catch code 1），不排隊也不巢狀執行；也可能一直等不到回覆，
那就照 timeout 處理。
收到 `BUSY` 的那個**一個字都沒有被 evaluate**，所以**重送是安全的** ——
這跟 timeout 完全不同（timeout 的那個可能已經跑到一半，見 `traps`）。

為什麼會有巢狀可言？只要你的 script 讓 message loop 轉一圈（`update`、`vwait`、
`after`+`vwait`、Tk 的 `tkwait`/`grab`，在 Windows 上還包括**每一個 modal
dialog**），第二個 request 就能在第一個還在 stack 上時開始跑 ——
v1 實測順序是 `OUTER_BEGIN → INNER → OUTER_END`。代價不是答案錯而已：
`::ccbx::finish` 會呼叫 `DboTclHelper_sReleaseAllCreatedPtrs`，那是 **process 級**
的釋放，內層跑完就把外層還在用的 CString 與 iterator 一次作廢 ——
use-after-free，是 crash 等級。

## 8. 寫入要 MarkModified，否則不會存

`SetEffectivePropStringValue` / `SetPCBFootprint` 只改記憶體。
要落地：`$obj MarkModified`，存檔前 `$session MarkAllLibForSave $design`
再 `SaveDesign`。

## 9. 查證順序（authority ladder）

1. `capture_doc` — Cadence app note 的該函式頁（有參數名與回傳型別）
2. `capture_api` — 本 build 的索引 + live 探測（存在性以這個為準）
3. `capture_cookbook` — 這裡（非權威，但有實測標記）

live 探測 > 手冊：索引目前列出 **147 個手冊有、17.2 binary 沒有**的命令
（其中 140 個是 `TBase*Iter` 這種 SWIG template base）。

但這條 ladder 現在**全部都還沒有 live 那一層**：`--live` 從來沒跑成功過，
`api_index.json` 的 `liveVerified` 是 `false`（直接讀檔確認，仍是
`false`）。存在性目前來自 binary 裡的字串字面值 + 手冊交叉比對，不是
`info commands`。

⚠ 但別把這句讀成「什麼都沒 live 驗過」。**個別**呼叫已經有 live 證據了 ——
`capture_inspect` 的 8 個 what、`PlaceWire`/`PlacePart`/`PlacePort`、
當時 15 個 cleanup 指令的 `info commands` 預檢，都對真機 Capture 跑過
（清單後來增為 18 個，新增的三個 net-symbol destructor 不在那次涵蓋範圍內）。
沒有 live 那一層的是**索引整體**，不是每一條 recipe。要問某個名字在不在，
最快的仍然是 `discovery` 那招，一次 round trip 就有這個 build 的權威答案。
"""


# ---------------------------------------------------------------------------
# The recipes are LOADED FROM modules/cookbook/*.md, which are the runtime
# source of truth.  One file per topic: `## Verified`, `## Signatures`,
# `## Code`, `## Gotchas`.  Editing a module changes what capture_cookbook
# serves on next start; no Python edit is involved.
#
# The shape below is the one the recipes had when they were still an in-file
# literal, so callers see the same structure.  Signatures and Gotchas are
# lists, except a section written as prose instead of "- " bullets, which
# stays ONE str (see _listed).
#
# A load failure RAISES.  Serving an empty cookbook would answer "there is no
# recipe for that" when the truth is "I could not read the recipes" -- the same
# two-things-confused-as-one this project keeps having to separate.
def _load_recipes() -> "dict[str, dict]":
    import modules_io
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.join(here, "modules", "cookbook")
    if not os.path.isdir(root):
        raise RuntimeError(
            f"capbridge cookbook: modules/cookbook is missing at {root}. "
            f"Recipes are served from those .md files. Restore the modules/ "
            f"directory from version control (git); modules_build.py cannot "
            f"recreate it, because it reads the recipes from the same files.")
    out = {}
    for mod in modules_io.load_dir(root, kind="cookbook"):
        sec = mod["sections"]
        out[mod["meta"]["id"]] = {
            "title": mod["meta"].get("title", mod["meta"]["id"]),
            "verified": sec.get("verified", ""),
            "signatures": _listed(sec.get("signatures", [])),
            "code": sec.get("code", ""),
            "gotchas": _listed(sec.get("gotchas", [])),
        }
    if not out:
        raise RuntimeError("capbridge cookbook: modules/cookbook has no "
                           "readable topic modules")
    return out


def _listed(val):
    """A Signatures or Gotchas section as loaded: a list when the module wrote
    "- " bullets, otherwise the section's text as ONE str.

    modules_io.parse returns a list only for a bullet body.  deploy's
    Signatures is indented code with a line of prose between two blocks, so it
    comes back as a str, and list() on a str splits it into characters: that is
    how capture_cookbook once served the section one character per line.
    render() prints a str as written.
    """
    return val if isinstance(val, str) else list(val)


RECIPES: dict[str, dict] = _load_recipes()


def topics() -> str:
    """List every topic slug, then restate the authority ladder.

    The count in the header is COMPUTED.  It was previously advertised as "9
    provenance-tagged topics" while RECIPES held 8, which is exactly the kind of
    claim that goes stale the moment someone adds or removes an entry.
    """
    width = max(len(k) for k in RECIPES) + 2
    lines = [f"capbridge cookbook ({RELEASE}) — basics + "
             f"{len(RECIPES)} 個 provenance 標記主題:", ""]
    lines.append(f"  {'basics'.ljust(width)}★★ 先讀這個（marshalling / iterator / 沒有 watchdog）")
    for slug, r in RECIPES.items():
        lines.append(f"  {slug.ljust(width)}{r['title']}")
    lines += [
        "",
        "查證順序（authority ladder）:",
        "  1. capture_doc      Cadence app note 的該函式頁（參數名 + 回傳型別）",
        "  2. capture_api      本 build 的索引 + live 探測（存在性以此為準）",
        "  3. capture_cookbook 這裡 — 非權威，但每條都有 verified 標記",
        "",
        "每條 recipe 的 verified 欄位會標明它是 live 實測、stub 測試、還是只有手冊。",
        "⚠ 看 live 標記有沒有註明舊版通道，兩種真機紀錄價值不一樣"
        "（涵蓋範圍以各 topic 寫的為準）：",
        "  live（舊版通道 v1）  在**已經不存在**的 session、wire protocol v1 上量的。"
        "Dbo* 的部分仍然成立，protocol 的部分不成立（之後改寫成 v2）。",
        "  live  在真的程式裡量的；有用到 bridge 的，走的是 wire protocol v2。第一次是 Capture 17.2 加一個測試專案，"
        "而且是**透過 capture_* 工具本身**跑的。",
        "  offline  在 Cadence tclsh 或 Python 上跑過，沒有進 Capture。"
        "語法、控制流程與 framing 成立，Dbo* 的語意沒有證明。",
        "  手冊（manual）  只從 app note 或 api_index.json 推得，沒有執行過。",
        "第一次 v2 真機 session 實際覆蓋到的：capture_inspect 的 summary / designs / libs / "
        "schematics / pages / wires / parts / pins，以及 PlaceWire / PlacePort / PlacePart。",
        "**仍然沒有 live 證據的**：capture_inspect 的 nets / hier / selection / props，"
        "`transactions` recipe 的整個寫入路徑，以及 `props` recipe 裡改使用者既有物件、"
        "GUI session 寫入、undo。",
        "另外實測過的：**ports** 只在 topic multisection 的實測裡用過；私有 session "
        "寫 title block、placed instance 與它的 pin 的 property 實測過（見 topic props）。",
        "★ 這一輪最貴的教訓：`GetActiveDesign` 在正常工作狀態下回 NULL，"
        "害每個讀設計的 view 回「#status ok + 零列」—— 錯的答案蓋了成功的章。見 topic session。",
    ]
    return "\n".join(lines)


def render(topic: str) -> str:
    topic = (topic or "").strip().lower()
    if topic in ("basics", "basic", "start"):
        return BASICS
    r = RECIPES.get(topic)
    if not r:
        return f"unknown topic: {topic}\n\n{topics()}"

    out = [f"# {r['title']}", "", f"_{RELEASE} — {r['verified']}_", ""]
    # A str section is already laid out by its module (see _listed); it goes
    # out as written instead of being indented or bulleted item by item.
    sig = r.get("signatures")
    if sig:
        out.append("## 簽名")
        out += [sig] if isinstance(sig, str) else [f"    {s}" for s in sig]
        out.append("")
    if r.get("code"):
        out += ["## 範例", "```tcl", r["code"], "```", ""]
    got = r.get("gotchas")
    if got:
        out.append("## 坑")
        out += [got] if isinstance(got, str) else [f"- {g}" for g in got]
    return "\n".join(out)


if __name__ == "__main__":
    import sys
    print(render(sys.argv[1]) if len(sys.argv) > 1 else topics())
