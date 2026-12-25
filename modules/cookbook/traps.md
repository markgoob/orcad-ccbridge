---
id: traps
order: 09
kind: cookbook
title: protocol 層：現在真正的行為（含幾條已經修掉的舊坑）
summary: protocol 層：現在真正的行為（含幾條已經修掉的舊坑）
tags: recipe
---

## Verified

wire protocol v2，2026-08-01 以 Cadence tclsh 8.6.0 **離線**重測：mock/protocol_test.tcl 105/105，每個 CRITICAL 都有「同一支探針在修正前 打得穿、修正後打不穿」的對照。**大多數協定行為仍然只有離線證據。**⚠ 舊版這裡寫「沒有一條對真的 Capture 跑過」，那句話已經**不成立**：(1) 24 個 `exit` / laundering payload 在真的 Capture 開著時打過守衛，Capture 活下來（live, 2026-08-01，見坑）；(2) modal dialog 造成的「不回話」與它的外部救援也是 live 實測。另外 non-BMP 與 payload 大小那兩條是 recon 當天在 v1 上的 live 量測

## Signatures

- python capbridge.py --ping              # 有時限；分得出 WEDGED or DIALOG / BUSY / 沒在聽（前者有三種原因，見坑）
- python capbridge.py --port 9926 --ping  # 9925 被別的 Capture 佔住時
- ::ccb::reset                            # 在 Capture Command Window 重開 listener

## Code

````tcl
# ---- wire protocol v2 的 frame 規則（違反四條中任一條 = 直接關連線）----
#   1. element 0 必須**字面上**是 ::ccb::ev。
#      v1 只檢查「這行有兩個元素」，於是任何 2 元素的行都會被當成
#      「命令 + 參數」執行 —— `exit 0` 七個 byte 就能關掉 Capture。
#   2. frame 壞掉就關連線，不是回個錯誤然後繼續讀。
#      v1 會一直讀到某一行剛好 parse 成功為止，所以瀏覽器 POST 的 **body**
#      會被執行（跨站 fetch 就打得到）。
#      ⚠ 「9925 不在瀏覽器的封鎖埠清單上」這句話**沒有人向瀏覽器求證過**，
#      也沒有人真的開瀏覽器打過 —— 協定層的拒絕是實測的，建立在它上面的
#      威脅模型敘述不是。修正本身不依賴這個前提。
#   3. frame 的 newline 後面不准有任何東西。
#   4. 一條 TCP 連線只能送一個 frame。
#
# ---- 這四條是「框架衛生」，不是「授權」----
#   一個帶著 `exit 0` percent-encoding 的 frame 是格式完全正確、完全被授權的
#   request，它會關掉 Capture。9925 **沒有任何認證**，唯一真的限制暴露面的是
#   `-myaddr 127.0.0.1`（網路上打不到，但同一台電腦上每個行程都打得到，不分 Windows 帳號）。
#
# ---- 兩處 read 都有 64 KB 位元組數（2026-08-01）----
#   沒有位元組數時，一個持續寫入而不送換行的 peer 會讓 read 永不返回：
#   事件迴圈整段凍住、4 MB 上限被繞過（它只在 read 返回後才檢查）、
#   到達期限無法觸發、緩衝無界成長。修正前實測 3 秒推進近 200 MB。
#   **而且有兩處，只修一處沒用** —— 第二處用一個完全合法的 frame 就打得到。
#
# ---- client 端的義務 ----
#   送完 request 之後**不要** shutdown(SHUT_WR)。在這一層，半關跟「我放棄了」
#   無法區分，server 會把還沒執行的 request 丟掉。capbridge.py 不會半關。
````

## Gotchas

- ✅ **`return -code error` 在 top level 現在會正確回報成失敗（code 1）。**舊版這裡寫著「會被回報成成功、請避免使用」—— 那是照著一個**同一天就修掉**的 bug 寫的，等於在叫你避開一個好用的寫法。現在 `::ccb::evRun` 會去看 catch 的 options dict，`-code error` 就是 code 1；protocol_test.tcl TEST 5 專門斷言這件事。proc 裡的 `error` 一直都是對的。
- ★★ **timeout ≠ 取消，而且重送可能會把同一筆編輯做兩次。**v2 只能取消「還沒開始跑」的 request：client 掛斷後，server 在 dispatch 前會再讀一次 socket，看到 EOF 就丟棄不執行（這涵蓋最常見的情況 —— Capture 忙、request 還躺在 kernel buffer、client 先 timeout 了）。**已經開始跑的取消不了**，事件迴圈就是被卡住的那個東西。所以 timeout 之後的正確順序是：(1) 用 `capture_dialog` 看有沒有對話框，沒有就等一陣子，再用 `--ping` 或 `capture_status` 看它回話了沒；(2) 用唯讀的方式**把你要改的狀態讀回來**；(3) 只有在確認沒生效、或那個呼叫本來就是唯讀的時候才重送。
- ★ **`capbridge: BUSY` 跟 timeout 相反 —— 它可以安全重送。**BUSY 代表另一個 request 正在執行，這一個**一個字都沒被 evaluate**。client 端會把它丟成 `BridgeError`（不是 `CaptureError`），因為所有由 bridge 自己產生的失敗都以 `capbridge: ` 開頭 —— 「bridge 拒絕你」跟「你的 Tcl 寫錯了」不會再長得一樣。⚠ 但不要一直重送：對話框開著時，跳出它的那個 request 還沒結束，之後每一個都可能拿到 BUSY。BUSY 一直不消失，就用 `capture_dialog` 看有沒有對話框；沒有的話，是前一個 request 還沒跑完，等一陣子再試。
- ★ **送進去的 frame 有 4 MB 上限**（`::ccb::mMaxFrame`），而且 request 要在 15 秒內到齊（`::ccb::mReadMs`），否則連線會被關掉。percent-encoding 會讓非 [A-Za-z0-9] 的 byte 各膨脹成 3 bytes（`%XX`），整份檔案平均起來沒那麼誇張（**2026-08-01 重量**：`capbridge_lib.tcl` 經 `urllib.parse.quote(safe="")` 之後約是磁碟大小的 **1.8 倍**；距 4 MB 上限還有幾十倍餘裕），所以 4 MB 大約等於 2 MB 上下的一般 Tcl 原始碼。⚠ **這份 library 不是每次呼叫都推送。** `capture_inspect` 會先探測 `::ccbx::PUSHED_SIG` 是否等於 library 文字的 sha256，只有探測回 `#NEEDLIB` 時才推 —— 也就是**一個 Capture session 推一次**（2026-08-01 修，理由與量測見 topic `inspect`）。Capture 重開、或 `capbridge_lib.tcl` 被改過（hash 變了），才會再推一次。⚠ 那個檔案一直在長 —— **這是會漂移的數字，要用就自己重量一次。**舊版寫的「script 沒有上限（實測 5 MB）」在 v2 已經不成立。
- ★★★ **「沒回話」有三種原因，從 client 看起來完全一樣**：connect 成功、frame 送得出去、等不到回覆。等不到回覆時，`ping()` 與 `capture_status` 寫 `WEDGED or DIALOG --`，不分是哪一種，不要看到 WEDGED 就推論「砍掉重練」。其中 (B) 也可能讓 `ping()` 拿到 `BUSY`（見上面 BUSY 那條），所以 BUSY 一直不消失時一樣要找對話框。
    - **(A) 送進去的 Tcl 有不會結束的迴圈** —— **真的沒救**，事件迴圈就是被卡住的那個東西，只能結束 process，沒存的修改一起丟掉。
    - **(B) Capture 彈了 modal dialog** —— **幾秒內就能從行程外面救回來。**live, 2026-08-01 發生四次、救回四次：找到屬於 Capture 行程的可見 `#32770`，先讀內容、問過使用者要按哪個鈕，再 `PostMessage BM_CLICK (0x00F5)` 給按鈕 hwnd，或 `PostMessage WM_COMMAND` 帶 `IDOK (1)` / `IDCANCEL (2)` 給 dialog，**bridge 15 ms 內就回話了**，不用重開；按對鈕就不會掉工作。
    - **(C) 腳本還在跑** —— 例如大型走訪。不用救，跑完就會回話。
    
    **怎麼分辨：先找可見、屬於 Capture 行程的 `#32770`（Win32 dialog 的 window class）。**找得到 = (B)。找不到 = (A) 或 (C)，這兩種從外面分不出來，只有時間分得出來：先等，再用 `capture_status` 複查；要不要結束 process 由使用者決定。`capbridge.py` 的逾時訊息也列這三種，並附安全順序：先找 `#32770`，再 `--ping`，還是沒回就等一陣子再問，接著**把你改過的狀態讀回來**，確認沒生效才考慮重送。詳細做法見 topic `gui`；名單與成因見 topic `useraction`。
- ★ **Session Log 每個 request 會多一行雜訊，這是正常的（live, 2026-08-01 量到）。**每筆 request 一行，內容是**整個 percent-encoded frame**，由 Capture 內建的 `::capCommServer::ClientRequestHandler` 寫出，長這樣：`(::capCommServer::ClientRequestHandler) ::ccb::ev if%20%7B%21%5Binfo%20exists...`。它同時證明了一件事：**實際派送走的是內建 handler，不是 `::ccb::handleReq`。**看到滿畫面這種行不代表出錯。
- ★★ **跑測試套件之前，先把 `CAPBRIDGE_PORT` 指到一個沒人在聽的埠。**live, 2026-08-01 踩到：`mock/mcp_test.py` 用預設埠、而真的 Capture 正開著時，它的 allow-case（`info commands *exit*`、`set exitCode 1`、`puts "exit"` …）會被**送進真的 session**，於是 5 個斷言掛掉 —— 那些斷言假設沒有人在聽。`CAPBRIDGE_PORT=19099` 之後是 **182/182**。✅ 意外的收穫值得記一筆：同一次執行把 24 個 fatal / laundering payload（`exit`、`Exit`、`exit 0`、`catch {exit}`、`eval exit`、`uplevel #0 exit`、`namespace eval :: exit` …）在**真的 Capture 開著**的情況下打過守衛，而 Capture.exe 活下來了 —— 這是那道拒絕**第一次**有 live 證據，在此之前只有 stub 證據。
- ★ **`--ping` 說 WEDGED 不一定是 WEDGED。** `capbridge.py` 用同一個 `except socket.timeout` 包住 connect 與 recv，而訊息**斷言**連線已被接受。量測的 Windows 環境上，關閉的 loopback 埠要 **約 2 秒**才回 WSAECONNREFUSED，所以任何小於它的 deadline 都會把「根本沒人在聽」報成「Capture 卡死了」。**這個缺陷還在**（2026-08-01 由驗證者重現：對一個沒人在聽的埠、timeout=1.0，1.01 秒後拋出的訊息仍宣稱「連線已被接受，所以有東西在聽」）。注意這跟「`capbridge.py` 沒被改過」是**兩件事** —— 同一天它被大幅改寫過（timeout 訊息改成列三種成因），只是改的是別的缺陷。「檔案沒被動過」和「缺陷沒被修掉」不要合併成一句話。緩解是 MCP 三個工具的 timeout 下限被拉到 **3.0 秒**，所以走工具到不了那個反轉區間；`--ping` 自己也用 3.0 秒。但 CLI 的其他用法與任何調低下限的人仍然會中，而它最會發作的時機正是 bring-up —— 那時 bridge 本來就還沒載入。看到 WEDGED 時，先確認 Capture 裡真的 source 過 capbridge.tcl。
- ★ non-BMP 字元（emoji、CJK ext-B）雙向都會壞。這是 Capture 自己的 Tcl 8.6 build 的限制，不是編碼層的問題。BMP 繁體中文完全正常（v1 live 實測 + v2 離線重測都過）。
- ⚠ 大 reply 在 v1 的 live session 量過 20 MB / 7.1 s 正常，但 v2 把 socket 改成 **non-blocking**，而「大 reply 在 Capture 裡能不能順利 flush 完」**離線證不出來**：如果主執行緒在回覆還沒送完時就開始跑下一個長 request，剩下的位元組要等它結束才會出去。在真機上跑過大量回傳之前，別把 20 MB 那個數字當成 v2 的保證。
- 空 script 會被 client 端直接擋下並說明原因（以前會 hang 滿整個 timeout，因為 server 會把 socket handle 當成 script 參數吃掉）；top level 的 `break`/`continue`（code 3/4）以前是 `CaptureError("")`，現在會講人話。
- ★ **測試與探測一律綁 loopback。**監聽 `0.0.0.0` 的測試程式會讓 Windows Defender 防火牆跳出「允許存取」，執行檔每換一個位置就再跳一次；改綁 `127.x`／`::1`，wildcard 位址的規則用合成資料測。真的跳出來就按取消，不要按允許。（live, 2026-09-29）
- ★ **從 Windows PowerShell 5.1 把含雙引號的程式碼當命令列參數傳給原生程式（例如 python client），雙引號會被吃掉**，送進 bridge 的 Tcl／SKILL 就壞了。改用檔案傳（client 的 `--file` 一類選項）。（live, 2026-09-19）
