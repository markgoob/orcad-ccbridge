#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""測試用的假 pstswp，給 mock/page_tool_netlist_test.py 的私有注入點
（orcad_page_tool.netlist() 的 _pstswp_argv0）啟動。

真正的 pstswp 不吃 FAKE_PSTSWP_SCENARIO 這個環境變數；這支腳本只在測試裡，
用 [sys.executable, 這支腳本的路徑] 取代真正的 pstswp.exe 路徑時才會被執行到，
工具本身正常執行時從不會叫到它。

argv 由 orcad_page_tool.netlist() 依規格組出，這支腳本只讀它需要的
-d（來源 DSN 複本）與 -n（輸出資料夾），不解析其餘參數。

popup 情境會在桌面跳出真的 MessageBox 並取得焦點，由測試裡的對話框自動駕駛按掉。
"""
from __future__ import annotations

import ctypes
import json
import os
import sys
import time


def _arg(flag: str) -> str:
    a = sys.argv
    return a[a.index(flag) + 1]


def _write_dat(out_dir: str, name: str) -> None:
    with open(os.path.join(out_dir, name), "wb") as f:
        f.write(b"FILE_TYPE fake pstswp output\r\n")


def _write_log(out_dir: str, lines) -> None:
    with open(os.path.join(out_dir, "netlist.log"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main() -> int:
    scenario = os.environ.get("FAKE_PSTSWP_SCENARIO", "success")
    out_dir = _arg("-n")

    # 測試檢查點：把收到的 argv 原樣記下來，跟規格逐項比對用。
    dump = os.environ.get("FAKE_PSTSWP_ARGV_DUMP")
    if dump:
        with open(dump, "w", encoding="utf-8") as f:
            json.dump(sys.argv, f)

    # 測試檢查點：把自己的 PID 記下來，跑完之後測試才能確認這個 PID 真的被收掉了。
    pidfile = os.environ.get("FAKE_PSTSWP_PID_FILE")
    if pidfile:
        with open(pidfile, "w", encoding="ascii") as f:
            f.write(str(os.getpid()))

    # 測試檢查點：pstswp 不會自己建 -n 資料夾，本工具必須在啟動前建好。
    if not os.path.isdir(out_dir):
        sys.stderr.write(f"FAKE_PSTSWP: -n directory does not exist yet: {out_dir}\n")
        return 3

    if scenario == "success":
        for name in ("pstchip.dat", "pstxnet.dat", "pstxprt.dat"):
            _write_dat(out_dir, name)
        _write_log(out_dir,
                    ["{ Using PSTWRITER at 00:00:00 }"] +
                    [f"WARNING(ORCAP-36042): fake warning {i}" for i in range(160)])
        # 確認我們用檔案而不是 pipe 接 stdout：這裡量夠大（~1 MB），沒被讀走就會卡死。
        sys.stdout.write("x" * (1024 * 1024))
        sys.stdout.flush()
        return 0

    if scenario == "abort":
        _write_log(out_dir,
                    ["ERROR(ORCAP-36002): part FAKE_PART_A 缺 PCB Footprint",
                     "ERROR(ORCAP-36018): Aborting Netlisting..."])
        return 1

    if scenario == "abort_many":
        # 對應缺 Footprint 的設計：netlist.log 是好幾百行
        # ERROR(ORCAP-36002)/(ORCAP-36022)，最後收在 ORCAP-36018 的中止總結。這裡
        # 用 15 行模擬「超過 10 行」的情況，驗證截斷＋帶出最後一行的邏輯。
        lines = [f"ERROR(ORCAP-36002): part FAKE_PART_{i} 缺 PCB Footprint"
                 for i in range(7)]
        lines += [f"ERROR(ORCAP-36022): net FAKE_NET_{i} 找不到對應接腳"
                  for i in range(7)]
        lines.append("ERROR(ORCAP-36018): Aborting Netlisting... "
                      "Please correct the above errors and retry.")
        _write_log(out_dir, lines)
        return 1

    if scenario == "popup":
        # #32770 是 pstswp 真正跳窗也會用的 dialog class，DialogPilot 認得出來。
        ctypes.windll.user32.MessageBoxW(0, "fake pstswp popup", "pstswp", 0)
        return -1

    if scenario == "stale":
        # 舊檔已經由測試預先放好；假裝成功但完全不碰三個 .dat。
        _write_log(out_dir, ["{ nothing written }"])
        return 0

    if scenario == "no_log":
        # 對應 ORCAP-36019（netlist.log 打不開，pstswp 完全沒寫新的）：不碰
        # netlist.log，也不碰任何 .dat，只是安靜地結束。輸出資料夾裡如果已經有
        # 舊的 netlist.log，本工具不該把它當成這次的診斷。
        return 0

    if scenario == "hang":
        time.sleep(60)
        return 0

    sys.stderr.write(f"fake_pstswp: unknown scenario {scenario!r}\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())
