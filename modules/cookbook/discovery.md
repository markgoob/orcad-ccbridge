---
id: discovery
order: 03
kind: cookbook
title: 不靠手冊，直接問這個 build 真正的簽名
summary: 不靠手冊，直接問這個 build 真正的簽名
tags: recipe
---

## Verified

實測通過 (live, 2026-07-31): 這招把 recon 需要的每個簽名都問出來了

## Signatures

- catch {SomeCmd _a1 _a2 ... _a12} m ; return $m
- catch {$obj __nope__} m ; return $m
- info commands *pattern*

## Code

````tcl
# 1) 參數個數 → SWIG 會把參數名印出來
catch {PlaceWire _a1 _a2 _a3 _a4 _a5 _a6} m
return $m
#   -> Wrong # args.:PlaceWire x1 y1 x2 y2  argument 5

# 2) 亂給 method → SWIG 會把該物件的完整 method 清單印出來
catch {$::PG __nope__} m
return $m

# 3) 存在性
return [info commands DboTclHelper_sMake*]
````

## Gotchas

- ★ 這是這條 bridge 上最有用的一招，一次 round trip，而且對**這個 build** 是權威的。
- `info commands <Class>_*` **不會**跟著繼承走。要看 DboSchematic 的全部能力，還要問 DboView、DboLibObject、DboBaseObject（`capture_api` 會自動幫你走繼承鏈）。
- Journaling 只會記錄 user-action 指令，資料庫 API 永遠不會出現在 journal 裡。
- ★ **猜錯方法名時，錯誤訊息會列出該類別的全部方法（上萬字元）**（live, 2026-12-01：`$lib NewOffPageSymbolsIter`）。互動式探測時那份清單正好有用；寫進腳本的 `catch` 則一律 `string range $e 0 200`，不然一個錯字就把回傳灌爆。capsym 沒有 `NewOffPageSymbolsIter` 這種分型別的 iterator；DboLib 有通用的 `NewSymbolsIter` / `NewSymbolNamesIter`（`capture_api` 的 API 索引與 Cadence 的 Capture Tcl 應用說明都有列，Cadence 隨附的 Tcl 範例腳本也有用到，這次沒有 live 跑過）。只要確認某個符號在不在，逐名 `GetOffPageSymbol` / `GetGlobalSymbol` / `GetPortSymbol` / `GetTitleBlockSymbol` 查，回 `NULL` 就是沒有。
