#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OrCAD Capture 批次刪頁工具（含 capbridge 自動部署）。

只保留頁名符合 regex 的 schematic page，其餘刪除。只用標準函式庫，Windows only。
用法、安裝細節、安全設計與已知的坑見 README.md。

當模組用：

    import orcad_page_tool as opt

    pages = opt.scan("D:/x/a.DSN", r"^KEEP_")    # pattern 必填，沒有預設值
    rep = opt.prune("D:/x/a.DSN", r"^KEEP_", save=True)

scan() 與 prune() 會自己接上或啟動 Capture。bridge 沒有回應、機器上也沒有任何 shim 時
會自動安裝 autoload，寫入之前印出說明，但不會詢問；之後每次啟動 Capture 都會在
127.0.0.1:9925 開一個沒有身分驗證、只綁 loopback 的 port。

這台機器上一次只能跑一個工作：scan()、prune()、ensure_bridge() 不可以平行呼叫。
"""

from __future__ import annotations

import argparse
import copy
import ctypes
import ctypes.wintypes as wt
import glob
import hashlib
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

__all__ = ["ensure_bridge", "scan", "prune", "netlist", "Page", "PruneReport",
           "NetlistReport", "install", "uninstall", "check", "BridgeError",
           "CaptureError"]

BRIDGE_HOST = "127.0.0.1"
BRIDGE_PORT = 9925
US = "\x1f"

HERE = os.path.dirname(os.path.abspath(__file__))


def _find_payload() -> str:
    """回傳 capbridge.tcl 的路徑。出貨資料夾裡它在腳本旁邊，原始碼樹裡在 repo 根目錄。"""
    for c in (os.path.join(HERE, "capbridge.tcl"),
              os.path.join(HERE, "..", "..", "capbridge.tcl")):
        c = os.path.abspath(c)
        if os.path.isfile(c):
            return c
    return os.path.join(HERE, "capbridge.tcl")      # 報錯時指向最直覺的位置


PAYLOAD_TCL = _find_payload()
INSTALL_DIR = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "OrcadPageTool")
INSTALLED_TCL = os.path.join(INSTALL_DIR, "capbridge.tcl")

SHIM_REL = os.path.join("tools", "capture", "tclscripts", "capAutoLoad",
                        "capbridgeInit.tcl")
AUTOLOAD_REL = os.path.join("tools", "capture", "tclscripts", "capAutoLoad")
# 寫進 shim 的識別標記，用來分辨 capbridgeInit.tcl 是不是本工具寫的；別人的不覆蓋。
SHIM_MARKER = "ORCAD_PAGE_TOOL_SHIM_V1"


# ---- Win32 ----
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
WM_COMMAND, WM_CLOSE = 0x0111, 0x0010
DLG_CLASS = "#32770"

_ENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.EnumWindows.argtypes = [_ENUMPROC, wt.LPARAM]
user32.EnumChildWindows.argtypes = [wt.HWND, _ENUMPROC, wt.LPARAM]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]


def _text(h):
    b = ctypes.create_unicode_buffer(4096)
    user32.GetWindowTextW(h, b, 4096)
    return b.value


def _cls(h):
    b = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(h, b, 256)
    return b.value


def _pid_of(h):
    p = wt.DWORD()
    user32.GetWindowThreadProcessId(h, ctypes.byref(p))
    return p.value


def _tops(pid, strict=False):
    """那個行程的最上層視窗。EnumWindows 失敗時清單不完整：strict 為真就拋 OSError，否則照舊回已經列到的。"""
    out = []

    def cb(h, _):
        if _pid_of(h) == pid:
            out.append(h)
        return True

    if not user32.EnumWindows(_ENUMPROC(cb), 0) and strict:
        raise OSError("EnumWindows 失敗，視窗清單不完整")
    return out


def _kids(h):
    out = []

    def cb(k, _):
        out.append(k)
        return True

    user32.EnumChildWindows(h, _ENUMPROC(cb), 0)
    return out


def process_exe(pid: int) -> str:
    """行程執行檔的完整路徑。多版本 Cadence 並存時，這是判斷「執行中的是哪一套」
    唯一可靠的依據。"""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        size = wt.DWORD(32768)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(h)


class Dialog:
    __slots__ = ("hwnd", "title", "text", "buttons")

    def __init__(self, hwnd):
        self.hwnd = hwnd
        self.title = _text(hwnd)
        st, bt = [], []
        for k in _kids(hwnd):
            c, t = _cls(k), _text(k)
            if not t.strip():
                continue
            if c == "Static":
                st.append(" ".join(t.split()))
            elif c == "Button":
                bt.append((user32.GetDlgCtrlID(k), t.replace("&", "").strip()))
        self.text = " / ".join(st)
        self.buttons = bt

    @property
    def hay(self):
        return f"{self.title} / {self.text}"

    def bid(self, label):
        for cid, lab in self.buttons:
            if lab.lower() == label.lower():
                return cid
        return None

    def press(self, cid):
        # WM_COMMAND 比 BM_CLICK 可靠，BM_CLICK 對崩潰對話框沒有作用。
        user32.SetForegroundWindow(self.hwnd)
        user32.PostMessageW(self.hwnd, WM_COMMAND, cid, 0)

    def __str__(self):
        b = ", ".join(f"{c}:{l}" for c, l in self.buttons)
        return f"[{self.title}] {self.text}  buttons={{{b}}}"


def dialogs(pid, strict=True):
    """那個行程目前可見的 #32770 對話框。列舉失敗時拋 OSError；strict=False 照舊回已經列到的（自動駕駛用）。"""
    return [Dialog(h) for h in _tops(pid, strict)
            if _cls(h) == DLG_CLASS and user32.IsWindowVisible(h)]


BLOCK_PATTERNS = ("do you want to save", "save changes", "orcap-2151")
RECOVERY_PROMPT = "orcap-1680"
IDNO = 7        # 中文版 Capture：是=6 否=7 取消=2 確定=1


class DialogPilot(threading.Thread):
    """背景執行緒，在等 bridge 回應的同時依固定的規則按掉一部分對話框。

    modal dialog 會擋住 bridge，而 bridge 就跑在被擋住的那個執行緒上，只能從行程外面清。
    """

    def __init__(self, pid, project_type="schematic", interval=1.0):
        super().__init__(daemon=True)
        self.pid, self.project_type, self.interval = pid, project_type, interval
        self._stop = threading.Event()
        self.log, self.blocked = [], []
        self.crashed = False
        # 單鈕通知框與崩潰框的全文，每按一次記一筆；netlist() 拿它判斷失敗原因。
        self.notices: list = []

    def stop(self, drain_s: float = 6.0):
        """停止前先多守 drain_s 秒。

        Capture 常在 bridge 呼叫已經返回之後才把對話框跳出來（例如整個流程跑完，
        Select Project Type 才出現）。馬上停掉的話那個框會留在畫面上，擋住下一次操作。
        """
        if drain_s > 0 and self.is_alive():
            deadline = time.time() + drain_s
            # 被擋下的框（例如「要不要存檔」）故意不按、會一直在，所以要有硬上限
            hard_stop = time.time() + max(drain_s * 4, 30.0)
            while time.time() < deadline and time.time() < hard_stop:
                try:
                    if dialogs(self.pid, strict=False):
                        deadline = time.time() + drain_s   # 有動靜就重新計時
                except Exception:
                    pass
                time.sleep(0.5)
        self._stop.set()

    def _note(self, m):
        self.log.append(f"{time.strftime('%H:%M:%S')}  {m}")

    def run(self):
        seen = set()
        pressed = {}          # hwnd -> 上次按下的時間

        def once(d, cid, note, cooldown=8.0, notice=False):
            """同一個 hwnd 在 cooldown 內只按一次。

            PostMessage 是非同步的，按下去之後對話框還會停留一兩輪；沒有去彈跳會
            連按多次，Select Project Type 就會開出多個設計，之後存檔存到錯的那一份。

            notice=True 時先把框的全文記進 notices 再按。順序不能反：按下去之後
            行程可能馬上結束，netlist() 在另一個執行緒讀 notices，晚一步記就會讀到空的。
            """
            now = time.time()
            if now - pressed.get(d.hwnd, 0.0) < cooldown:
                return False
            pressed[d.hwnd] = now
            if notice:
                self.notices.append(str(d))
            d.press(cid)
            self._note(note)
            return True

        while not self._stop.is_set():
            try:
                ds = dialogs(self.pid, strict=False)
            except Exception:
                ds = []
            for d in ds:
                low = d.hay.lower()

                # 崩潰後的下一次啟動會問要不要跳過自訂 TCL。選 Yes 會安靜地停用
                # autoload，症狀只是 bridge 沒在聽。一定要選 No。
                if "custom launch" in low or "skip custom tcl" in low:
                    once(d, d.bid("No") or 2,
                         "Capture Custom Launch 安全模式 -> No（保留 autoload）")
                    continue

                if RECOVERY_PROMPT in low:
                    once(d, d.bid("否(N)") or d.bid("No") or IDNO,
                         "ORCAP-1680 復原提示 -> 否（不寫回磁碟；「是」永遠不按）")
                    continue

                if any(p in low for p in BLOCK_PATTERNS):
                    if d.hwnd not in seen:
                        seen.add(d.hwnd)
                        self.blocked.append(str(d))
                        self._note(f"BLOCKED（會寫檔，留給人決定）: {d}")
                    continue

                if "quit unexpectedly" in low:
                    self.crashed = True
                    cid = d.bid("Close")
                    if cid is not None:
                        once(d, cid, "Capture 崩潰，按 Close（不按 Archive Project）",
                             notice=True)
                    continue

                if "select project type" in low or "associated project" in low:
                    # 每個 hwnd 只處理一次，多按一次 OK 就多開一個設計
                    if time.time() - pressed.get(d.hwnd, 0.0) < 8.0:
                        continue
                    if self.project_type == "cancel":
                        cid = d.bid("Cancel")
                        if cid is not None:
                            once(d, cid, "Select Project Type -> Cancel（不建立 .opj）")
                    else:
                        rid = d.bid("Schematic")
                        if rid is not None:
                            d.press(rid)            # 選單選鈕，不會關閉對話框
                            time.sleep(0.3)
                        cid = d.bid("OK")
                        if cid is not None:
                            once(d, cid,
                                 "Select Project Type -> Schematic + OK（會建立 .opj）")
                    continue

                if "about orcad capture" in low:
                    once(d, d.bid("OK") or 1, "關掉 About 視窗")
                    continue

                if "not properly closed" in low and "re-loaded" in low:
                    once(d, 1, "未正常關閉通知 -> 確定（重新載入）")
                    continue

                # 其餘的單鈕框一律按掉，留著會把 bridge 擋死。只看有文字的按鈕數量，沒有另外
                # 判斷按下去是否安全，也不檢查按鈕看不看得見、能不能按。不比對字串，是因為
                # 介面語言與 control id 都靠不住（ORCAP-1240 的「確定」id 是 2）。
                # 認得出來的存檔問句在上面已經被攔下。
                if len(d.buttons) == 1:
                    once(d, d.buttons[0][0],
                         f"單鈕通知 -> {d.buttons[0][1]}：{d.text[:90]}", notice=True)
                    continue

                if d.hwnd not in seen:
                    seen.add(d.hwnd)
                    self._note(f"UNKNOWN（多個選項，不敢替你選，留著）: {d}")
            self._stop.wait(self.interval)


def _page_windows(pid) -> list:
    """那個行程目前開著的頁面視窗 [(hwnd, 標題)]。列不出視窗時拋 BridgeError，不當成沒有視窗。"""
    try:
        tops = _tops(pid, strict=True)
    except OSError:
        raise BridgeError("列不出 Capture 的視窗（EnumWindows 失敗），無法確認頁面視窗都關了 —— 中止。\n"
                          "還沒有刪頁，設計沒有被動到；頁面視窗可能已經關掉一部分。") from None
    found = []
    for top in tops:
        for k in _kids(top):
            if _cls(k) != "MDIClient":
                continue
            for m in _kids(k):
                if user32.GetParent(m) != k:
                    continue
                t = _text(m)
                if "(" in t and ":" in t and ")" in t:
                    found.append((m, t))
    return found


def close_page_windows(pid, timeout=30.0):
    """關掉頁面 MDI 子視窗，輪詢到真的關完；關完之後重新列一次，確認沒有頁面視窗才算數。

    只碰標題形如 "/ - (SCHEMATIC1 : PAGE_NAME)" 的視窗。Start Page 與專案管理員
    不是這個形狀，不會被碰；關掉專案管理員會把設計一起帶走。
    標題裡沒有設計名稱，分不出是哪一份設計的頁面，所以同一個 Capture 裡其他設計的頁面
    視窗也會被關掉。列不出視窗時拋 BridgeError。
    """
    targets = _page_windows(pid)
    for h, _ in targets:
        user32.PostMessageW(h, WM_CLOSE, 0, 0)
    deadline = time.time() + timeout
    while True:
        left = [(h, t) for h, t in targets if user32.IsWindow(h)] or _page_windows(pid)
        if not left or time.time() >= deadline:
            return len(targets), left
        time.sleep(0.25)


# ---- Bridge client ----
_TOKEN_RE = re.compile(r"\A(?:[A-Za-z0-9._~-]|%[0-9A-Fa-f]{2})*\Z")


class BridgeError(RuntimeError):
    pass


class _NotSentError(BridgeError):
    """指令確定沒有送到 Capture：送出前的對端檢查沒過，或連線被拒。"""


class CaptureError(RuntimeError):
    pass


def tcl(script: str, timeout: float = 120.0) -> str:
    # prune --root（1.2.0）：綁定過對端之後，每一次送出之前都再確認持有者沒換人。
    # 不給 --root 時不會有綁定，直接照 1.1.0 送出。
    if _bound_peer_pid:
        try:
            _check_bound_peer()
        except BridgeError as e:
            raise _NotSentError(str(e)) from None
    return _tcl_send(script, timeout)


def _tcl_send(script: str, timeout: float = 120.0) -> str:
    """tcl() 的連線本體（1.1.0 的 tcl() 原封不動搬過來）。"""
    if not script.strip():
        raise BridgeError("refusing to send an empty script")
    payload = "::ccb::ev " + urllib.parse.quote(script, safe="") + "\n"
    try:
        with socket.create_connection((BRIDGE_HOST, BRIDGE_PORT), timeout) as s:
            s.settimeout(timeout)
            s.sendall(payload.encode("ascii"))
            buf = bytearray()
            while b"\n" not in buf:
                chunk = s.recv(65536)
                if not chunk:
                    break
                buf += chunk
    except socket.timeout:
        raise BridgeError(
            f"Capture {timeout:.0f} 秒沒有回應。可能是 modal dialog 擋住、"
            "腳本還在跑，或主執行緒卡死。") from None
    except ConnectionRefusedError as e:
        raise _NotSentError(f"連不上 bridge（{BRIDGE_HOST}:{BRIDGE_PORT}）：{e}") from None
    except (ConnectionResetError, OSError) as e:
        raise BridgeError(f"連不上 bridge（{BRIDGE_HOST}:{BRIDGE_PORT}）：{e}") from None

    raw = bytes(buf)
    nl = raw.find(b"\n")
    if nl < 0:
        raise BridgeError("Capture 回了不完整的封包（連線在回覆前就斷了，通常代表崩潰）")
    code, _, token = raw[:nl].decode("ascii", "replace").partition(" ")
    if not _TOKEN_RE.match(token):
        raise BridgeError("回覆的 token 格式不合法")
    result = urllib.parse.unquote(token, encoding="utf-8", errors="replace")
    if code != "0":
        raise CaptureError(result)
    return result


def bridge_alive(timeout=4.0) -> bool:
    try:
        tcl("expr {1+1}", timeout=timeout)
        return True
    except Exception:
        return False


# ---- Cadence 安裝偵測 / 部署 ----
def _sys32(name: str) -> str:
    """Windows 內建工具（tasklist／netstat／taskkill）的完整路徑。

    用裸名啟動時，Windows 會先找本程式所在的資料夾與目前資料夾，放一支同名的
    tasklist.exe 在那裡就會被執行。一律指到 %SystemRoot%\\System32。
    """
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32",
                        name + ".exe")


def capture_pids() -> list:
    try:
        out = subprocess.run(
            [_sys32("tasklist"), "/FI", "IMAGENAME eq Capture.exe", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, errors="replace", timeout=20).stdout
    except Exception:
        return []
    pids = []
    for line in out.splitlines():
        parts = [p.strip('" ') for p in line.split('","')]
        if len(parts) >= 2 and parts[0].lower() == "capture.exe":
            try:
                pids.append(int(parts[1]))
            except ValueError:
                pass
    return pids


def port_owner_pid(port: int = BRIDGE_PORT) -> int:
    """在聽 127.0.0.1:<port> 的 PID，找不到回 0。

    bridge_alive() 只證明有某個行程持有這個 port，不代表就是 tasklist 列出的第一個
    Capture。同時開兩個 Capture 時挑錯 PID，對話框自動駕駛與 close_page_windows()
    會對錯的行程動作，目標行程的頁面視窗沒被關掉，那正是會讓 Capture 當掉的條件。
    """
    try:
        out = subprocess.run([_sys32("netstat"), "-ano", "-p", "TCP"],
                             capture_output=True, text=True, errors="replace", timeout=20).stdout
    except Exception:
        return 0
    for line in out.splitlines():
        f = line.split()
        if len(f) >= 5 and f[0].upper() == "TCP" and f[3].upper() == "LISTENING":
            if f[1].endswith(":%d" % port):
                try:
                    return int(f[4])
                except ValueError:
                    pass
    return 0


def bridge_pid() -> int:
    """持有 bridge port 而且真的是 Capture 的那個 PID，判斷不出來回 0。"""
    owner = port_owner_pid()
    return owner if owner and owner in capture_pids() else 0


def _root_from_exe(exe: str) -> str:
    # <root>\tools\bin\Capture.exe  ->  <root>
    return os.path.dirname(os.path.dirname(os.path.dirname(exe)))


class Install:
    __slots__ = ("root", "exe", "shim_state", "running")

    def __init__(self, root, exe, shim_state, running):
        self.root, self.exe = root, exe
        self.shim_state = shim_state        # "ours" / "foreign" / "none"
        self.running = running              # 目前正在執行的就是這一套嗎

    def __iter__(self):                     # 舊的 (root, exe, state) 解包仍可用
        return iter((self.root, self.exe, self.shim_state))

    def __repr__(self):
        return f"Install({self.root!r}, {self.shim_state}, running={self.running})"


def find_installs() -> list:
    """回傳 [Install, ...]。

    從執行中的 Capture 反推出來的安裝根目錄會標記 running。多版本並存時那是唯一能
    確定「使用者實際啟動的是哪一套」的依據；猜錯的症狀是 Capture 看起來完全正常、
    bridge 卻永遠不回應。
    """
    running = set()
    roots = {}
    for pid in capture_pids():
        exe = process_exe(pid)
        if exe.lower().endswith("capture.exe"):
            key = os.path.normcase(_root_from_exe(exe))
            roots[key] = exe
            running.add(key)
    patterns = [r"C:\Cadence\Cadence_SPB_*", r"C:\Cadence\SPB_*",
                r"C:\Cadence\*", r"D:\Cadence\Cadence_SPB_*"]
    for pat in patterns:
        for root in glob.glob(pat):
            exe = os.path.join(root, "tools", "bin", "Capture.exe")
            if os.path.isfile(exe):
                roots.setdefault(os.path.normcase(root), exe)

    out = []
    for key, exe in sorted(roots.items()):
        root = _root_from_exe(exe)
        shim = os.path.join(root, SHIM_REL)
        out.append(Install(root, exe, _read_shim_state(shim), key in running))
    return out


def _read_shim_state(shim: str) -> str:
    """1.1.0 的 shim 判定（含標記就算 ours），find_installs() 與 uninstall 用。"""
    state = "none"
    if os.path.isfile(shim):
        try:
            body = open(shim, "r", encoding="utf-8", errors="replace").read()
            state = "ours" if SHIM_MARKER in body else "foreign"
        except OSError:
            state = "foreign"
    return state


def pick_install(installs: list) -> "Install":
    """挑一個安裝來裝 shim。挑不出來就拋錯要求 --root，不用猜的。"""
    for i in installs:
        if i.running:
            return i
    ours = [i for i in installs if i.shim_state == "ours"]
    if len(ours) == 1:
        return ours[0]
    if len(installs) == 1:
        return installs[0]
    lines = "\n".join(f"    --root \"{i.root}\"   (shim: {i.shim_state})" for i in installs)
    raise BridgeError(
        "這台機器有多個 Cadence 安裝，而且 Capture 沒有在執行，所以無法判斷\n"
        "你實際用的是哪一套。裝錯版本的症狀是 Capture 開得起來、看起來完全\n"
        "正常、bridge 卻永遠不回應 —— 所以這裡不猜。\n"
        "請先開啟你平常用的 Capture 再執行一次，或用 --root 明確指定：\n" + lines)


def _resolve_netlist_root(root: str | None = None) -> str:
    """單獨呼叫 netlist() 時（沒有現成的 rep.capture_exe 可用）決定 pstswp 在哪個安裝。

    順序：--root 給定就直接用 -> 執行中的 Capture -> 唯一裝了本工具 shim 的安裝 -> 唯一裝了任何 shim
    的安裝 -> 唯一的安裝；都不成立就報錯列出 --root 選項，不猜（理由同 pick_install，
    但 pick_install 的規則沒有涵蓋「唯一有 shim」這一階，這裡是專門給 netlist 用的
    獨立實作）。
    """
    if root is not None:
        root = os.path.abspath(root)
        if not os.path.isdir(root):
            raise BridgeError(f"--root 指定的路徑不存在：{root}")
        return root
    installs = find_installs()
    if not installs:
        raise BridgeError(
            "找不到任何 Cadence Capture 安裝，無法判斷 pstswp 在哪裡。"
            "用 --root 指定安裝根目錄"
            r"（就是含有 tools\bin\Capture.exe 的那一層）。")
    for i in installs:
        if i.running:
            return i.root
    ours = [i for i in installs if i.shim_state == "ours"]
    if len(ours) == 1:
        return ours[0].root
    withshim = [i for i in installs if i.shim_state != "none"]
    if len(withshim) == 1:
        return withshim[0].root
    if len(installs) == 1:
        return installs[0].root
    lines = "\n".join(f'    --root "{i.root}"   (shim: {i.shim_state})' for i in installs)
    raise BridgeError(
        "這台機器有多個 Cadence 安裝，無法判斷要用哪一套 pstswp，不猜。\n"
        "請用 --root 明確指定：\n" + lines)


def _shim_body() -> str:
    src = INSTALLED_TCL.replace("\\", "/")
    return (
        "# %s\n"
        "# OrCAD Capture autoload shim installed by orcad_page_tool.py.\n"
        "# Delete this file to uninstall; nothing else under the Cadence tree was touched.\n"
        "catch { source {%s} }\n" % (SHIM_MARKER, src))


def install(root: str | None = None, force: bool = False, quiet: bool = False) -> str:
    """安裝 autoload shim，回傳安裝到的 root。"""
    if not os.path.isfile(PAYLOAD_TCL):
        raise BridgeError(f"找不到 capbridge.tcl（應該與本程式同目錄）：{PAYLOAD_TCL}")

    # root 明講時直接用，不要求先探索成功；裝在掃描範圍外正是 --root 的用途
    installs = find_installs() if root is None else []
    if root is None and not installs:
        raise BridgeError(
            "找不到任何 Cadence Capture 安裝。掃描過："
            r"C:\Cadence\Cadence_SPB_*、C:\Cadence\SPB_*、D:\Cadence\...。"
            "如果裝在別的地方，用 --root 指定安裝根目錄"
            r"（就是含有 tools\bin\Capture.exe 的那一層）。")

    if root is None:
        chosen = pick_install(installs)
        root = chosen.root
        if not quiet:
            why = ("這是目前正在執行的 Capture" if chosen.running
                   else "這是唯一的候選安裝")
            print(f"  目標安裝：{root}\n      （{why}）")
    root = os.path.abspath(root)
    exe = os.path.join(root, "tools", "bin", "Capture.exe")
    if not os.path.isfile(exe):
        raise BridgeError(rf"{root} 底下沒有 tools\bin\Capture.exe，不是有效的安裝根目錄")

    # 先檢查完所有會擋下安裝的理由，再動任何檔案
    autoload = os.path.join(root, AUTOLOAD_REL)
    if not os.path.isdir(autoload):
        raise BridgeError(f"autoload 目錄不存在：{autoload}")
    shim = os.path.join(root, SHIM_REL)
    existing_foreign = False
    if os.path.isfile(shim):
        body = open(shim, "r", encoding="utf-8", errors="replace").read()
        if SHIM_MARKER not in body:
            if not force:
                raise BridgeError(
                    f"{shim}\n已經有一個**不是本工具寫的** capbridgeInit.tcl。"
                    "很可能是別的工具或開發環境在用，覆蓋掉會把它弄壞。\n"
                    "確定要取代就加 --force（會先改名備份，不會刪除）。")
            existing_foreign = True

    # payload 放在 Cadence 樹外面，升級 Cadence 不會弄丟
    os.makedirs(INSTALL_DIR, exist_ok=True)
    shutil.copyfile(PAYLOAD_TCL, INSTALLED_TCL)
    if _md5(PAYLOAD_TCL) != _md5(INSTALLED_TCL):
        raise BridgeError("capbridge.tcl 複製後 md5 不符，中止")

    # 取代別人的 shim 時改名備份，不刪除
    if existing_foreign:
        bak = shim + time.strftime(".bak_%Y%m%d_%H%M%S")
        os.rename(shim, bak)
        if not quiet:
            print(f"  既有的 shim 已改名備份 -> {bak}")

    with open(shim, "w", encoding="utf-8", newline="\n") as f:
        f.write(_shim_body())
    # 讀回來驗證，不相信「寫入沒丟例外」就算成功
    back = open(shim, "r", encoding="utf-8").read()
    if SHIM_MARKER not in back or INSTALLED_TCL.replace("\\", "/") not in back:
        raise BridgeError(f"shim 寫入後讀回來不對：{shim}")
    return root


def _print_auto_install_notice(root_given: bool = False) -> None:
    """自動安裝（不會問使用者）之前印出來：會裝什麼、有什麼影響、不想裝怎麼辦。印完就寫入，不等人確認。"""
    print("  還沒有常駐 shim，接著會自動安裝：")
    print(rf"    會寫入 Cadence 安裝目錄的 {SHIM_REL}，以及 {INSTALLED_TCL}。")
    print(f"    之後每次啟動這套 Capture，都會在 {BRIDGE_HOST}:{BRIDGE_PORT} 開一個沒有身分驗證的 port，"
          "連得到它的帳號都能以你的身分執行任意 Tcl。")
    other = "--ephemeral" if root_given else "install --once，或是 --root 加上 --ephemeral"
    print(f"    不會停下來等你確認。不想裝的話，改用 {other}；裝好之後可以用 uninstall 移除。", flush=True)


def _print_auto_installed(root: str) -> None:
    """自動安裝之後印出來：裝到哪裡、怎麼移除。影響在安裝之前就說過（_print_auto_install_notice）。"""
    print(f"  已自動安裝常駐 shim：{os.path.join(root, SHIM_REL)}")
    print(f'    要移除它，請執行 python orcad_page_tool.py uninstall --root "{root}"')


def _uninstall_root(root: str) -> str:
    """uninstall --root 的絕對路徑。空白，或不能當成路徑的字串，都在刪任何東西之前拋 BridgeError。

    規則與 VB 版相同：< > " | ? * 與控制字元，以及磁碟機代號（一個英文字母加冒號）以外的冒號，都不能出現在
    路徑裡。開頭是 \\\\?\\ 時，先去掉這一段再檢查。"""
    root = os.fspath(root)
    if not root.strip():
        raise BridgeError("uninstall --root 是空白的，不知道要移除哪一套，沒有移除任何東西。\n"
                          "請先用 check 確認路徑；要移除偵測到的每一套，就不要加 --root。")
    rest = root[4:] if root.startswith("\\\\?\\") else root
    drive = rest[1:2] == ":" and rest[0].isascii() and rest[0].isalpha()      # 只認一個英文字母加冒號
    full = None
    if not any(c in '<>"|?*' or c < " " for c in rest) and ":" not in (rest[2:] if drive else rest):
        try:
            full = os.path.abspath(root)
        except (ValueError, OSError):
            full = None
    if full is None:
        raise BridgeError(f"uninstall --root 不是有效的路徑，沒有移除任何東西：{root}")
    return full


_HAD_LOCALAPPDATA = "LOCALAPPDATA" in os.environ      # 與 INSTALL_DIR 同一個時間點


def _payload_dir_uncertain() -> bool:
    """LOCALAPPDATA 沒有設定、空白或不是絕對路徑時為真：INSTALL_DIR 這時落在腳本旁邊或目前資料夾底下，
    那裡的 OrcadPageTool 可能是使用者自己的資料夾。"""
    if not _HAD_LOCALAPPDATA and INSTALL_DIR == os.path.join(HERE, "OrcadPageTool"):
        return True
    return not (os.path.splitdrive(INSTALL_DIR)[0] and os.path.isabs(INSTALL_DIR))


def uninstall(root: str | None = None) -> list:
    """移除本工具安裝的 shim（別人的不動）；沒有任何本工具的 shim 還指著共用的 payload 時才刪 payload 資料夾。
    LOCALAPPDATA 沒有設定、空白或不是絕對路徑時，確認不了 payload 資料夾在哪裡，不刪它。
    回傳真的移除了的路徑。root 是空白或無法解析時拋 BridgeError，什麼都不刪；None＝偵測到的每一套。"""
    removed = []
    want = None if root is None else _uninstall_root(root)
    installs = find_installs()
    if want is not None:
        # 1.2.0：--root 那一套的路徑上不能有 reparse point（不論有沒有被自動探索找到）
        _check_no_reparse(want)
        # 不在自動探索的清單裡（例如 prune --root 裝在掃描範圍外）：只刪位元組完全相同的 shim，不動 payload
        if not any(os.path.normcase(i.root) == os.path.normcase(want) for i in installs):
            return _uninstall_undiscovered(want)
    for r, _exe, state in installs:
        if want is not None and os.path.normcase(r) != os.path.normcase(want):
            continue
        if state != "ours":
            continue
        shim = os.path.join(r, SHIM_REL)
        try:
            os.remove(shim)
            removed.append(shim)
        except OSError as e:
            print(f"  移除失敗 {shim}: {e}")
    # 共用的 payload 只在沒有任何本工具的 shim 指著它時才刪。uninstall --root 之後
    # 若別的 root 還裝著，刪掉 payload 會讓那個 shim 下次啟動時安靜地什麼都不做。
    still = [i for i in find_installs() if i.shim_state == "ours"]
    if still:
        print("  保留共用的 payload，因為還有其他安裝在用它：")
        for i in still:
            print("    " + i.root)
    elif _payload_dir_uncertain():
        print("  環境變數 LOCALAPPDATA 沒有設定、空白，或不是絕對路徑，無法確認 payload 資料夾在哪裡，所以保留它，沒有刪除。")
    elif os.path.isdir(INSTALL_DIR):
        shutil.rmtree(INSTALL_DIR, ignore_errors=True)
        # 刪除的錯誤被忽略了，所以看資料夾還在不在，不當成一定刪掉了
        if os.path.isdir(INSTALL_DIR):
            print(f"  ⚠ payload 資料夾沒有刪掉，或沒有刪乾淨：{INSTALL_DIR}")
        else:
            removed.append(INSTALL_DIR)
    return removed


def ensure_capture(project_type="schematic", wait_s=180.0, root=None, exe=None):
    """接上執行中的 Capture，沒有就啟動一個。回 (pid, pilot)。

    exe 給定時直接用它。呼叫端在殺掉 Capture 前記下自己剛剛用的那一支，重開時就
    該用同一支，比事後重新推論可靠，也不會因為 shim 是別人裝的而拒絕啟動。
    """
    _clear_bound_peer()          # 1.2.0 起維持 1.1.0 的行為：不沿用 --root 的對端綁定
    _forget_launched()
    pids = capture_pids()
    if pids:
        pid = bridge_pid()
        if not pid:
            if len(pids) == 1:
                pid = pids[0]
            else:
                # 多個 Capture 在跑而 bridge 還沒回應，分不出哪一個是目標。猜錯會
                # 讓自動駕駛與關視窗動到別的行程，頁面視窗沒關掉就會讓 Capture 當掉。
                raise BridgeError(
                    "有 %d 個 Capture 同時在執行（PID %s），而且 bridge 還沒回應，"
                    "無法判斷該對哪一個動作。請只留下你要處理的那一個再執行一次。"
                    % (len(pids), pids))
        pilot = DialogPilot(pid, project_type)
        pilot.start()
        deadline = time.time() + 60
        while time.time() < deadline:
            if bridge_alive():
                real = bridge_pid()
                if real and real != pid:
                    # bridge 活過來之後才問得到真正的持有者，不同就換過去
                    pilot.stop(drain_s=0)
                    pid = real
                    pilot = DialogPilot(pid, project_type)
                    pilot.start()
                return pid, pilot
            time.sleep(2)
        pilot.stop(drain_s=0)          # 錯誤路徑，不要再多等
        raise BridgeError(
            "Capture 在跑，但 bridge 沒有回應。最常見的原因是**上次崩潰之後**\n"
            "啟動時的「Capture Custom Launch」安全模式對話框被選了 YES\n"
            "（Skip Custom TCL scripts），那會安靜地停用 autoload。\n"
            "請關掉 Capture 再讓本程式重開，或確認 install 有做過。")

    if exe is None:
        if root is not None:
            exe = os.path.join(root, "tools", "bin", "Capture.exe")
        else:
            installs = find_installs()
            ours = [i for i in installs if i.shim_state == "ours"]
            if ours:
                exe = ours[-1].exe
            else:
                # shim 不是我們裝的，但只要有 shim 就可能供得起 bridge；有唯一候選才用
                withshim = [i for i in installs if i.shim_state != "none"]
                if len(withshim) == 1:
                    exe = withshim[0].exe
                    print(f"  用既有的（非本工具安裝的）shim：{withshim[0].root}")
                else:
                    raise BridgeError(
                        "還沒安裝 bridge。先執行：python orcad_page_tool.py install")
    print(f"啟動 Capture：{exe}")
    _note_launched(subprocess.Popen([exe], close_fds=True))

    pid = pilot = None
    deadline = time.time() + wait_s
    while time.time() < deadline:
        if pid is None:
            found = capture_pids()
            if found:
                pid = found[0]
                pilot = DialogPilot(pid, project_type)
                pilot.start()
        elif bridge_alive():
            real = bridge_pid()
            if real and real != pid:
                pilot.stop(drain_s=0)
                pid = real
                pilot = DialogPilot(pid, project_type)
                pilot.start()
            return pid, pilot
        time.sleep(2)
    if pilot:
        pilot.stop(drain_s=0)          # 錯誤路徑，不要再多等
    raise BridgeError(f"Capture 啟動了，但 bridge 在 {wait_s:.0f} 秒內沒有回應")


# ---- 這次操作自己啟動的 Capture ----
# 啟動時留下的 Popen 物件；None＝這次沒有啟動，或接上的是原本就在跑的 Capture。
# 物件還在就握著行程的 handle，PID 不會被別的行程重用，所以比 PID 就等於比行程身分。
# 每一次接上或啟動（ensure_*）都先清掉：上一次操作啟動的、使用者可能已經拿去用了，不算自己的。
_launched = None


def _forget_launched() -> None:
    global _launched
    _launched = None


def _note_launched(proc) -> None:
    global _launched
    _launched = proc


def _is_launched(pid) -> bool:
    """pid 是不是這次操作自己啟動的那一個。中途換成別的 PID 就不是，當成使用者的。"""
    return bool(pid) and _launched is not None and _launched.pid == pid


# ---- 關閉 ----
def _taskkill(pid: int, *flags) -> None:
    """對一個 PID 送 taskkill。送不出去不拋例外：行程有沒有結束只看握住的 handle。"""
    try:
        subprocess.run([_sys32("taskkill"), "/PID", str(pid), *flags],
                       capture_output=True, text=True, errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError):
        pass


def _held_is_capture(h, pid: int) -> bool:
    """握住的行程是不是 Capture：tasklist 列得出這個 PID，執行檔路徑也以 \\tools\\bin\\Capture.exe 結尾。
    tasklist 失敗、讀不到路徑都算不是。"""
    return pid in capture_pids() and _held_image(h).lower().endswith("\\tools\\bin\\capture.exe")


def _save_prompt_up(pid: int) -> bool:
    """那個行程有沒有開著「要不要存檔」的問句。視窗列舉失敗時拋例外，由呼叫端決定。"""
    return any(b in d.hay.lower() for d in dialogs(pid) for b in BLOCK_PATTERNS)


def _shut_capture(pid: int, timeout: float, force: bool) -> bool:
    """kill_capture 與 close_capture 共用的本體。回 True＝握住的 handle 證實行程真的結束了。

    先握住 handle 再驗明正身，一直握到最後，PID 不會被重用。認不出是 Capture 就什麼都不送。
    溫和關閉（WM_CLOSE）只送一次。force 為假時沒有 /F 也沒有 /T；為真時逾時才 /F，但只要跳出
    存檔問句、讀不到有沒有問句，或查不出行程是不是還在執行，就不送 /F。
    """
    h, err = _open_process_hold(pid)
    if not h:
        # 開不了：PID 已經不存在才算結束；拒絕存取等其他原因一律算沒有證實
        return err == _ERROR_INVALID_PARAMETER
    try:
        if _held_exited(h):
            return True
        if not _held_is_capture(h, pid):
            return _held_exited(h)
        _taskkill(pid, *(["/T"] if force else []))
        deadline = time.time() + timeout
        while time.time() < deadline:
            if _held_exited(h):
                return True
            try:
                if _save_prompt_up(pid):
                    return _held_exited(h)          # 有東西還沒存檔，交給人
            except Exception:
                pass
            time.sleep(0.5)
        if _held_exited(h):
            return True
        if not force:
            return False
        try:
            if _save_prompt_up(pid):
                return _held_exited(h)
        except Exception:
            return _held_exited(h)
        if not _held_running(h):
            return _held_exited(h)                  # 剛好結束，或查不出狀態：不強制
        _taskkill(pid, "/T", "/F")
        deadline = time.time() + 10
        while time.time() < deadline:
            if _held_exited(h):
                return True
            time.sleep(0.5)
        return _held_exited(h)
    finally:
        _close_hold(h)


def kill_capture(pid: int, timeout: float = 20.0) -> bool:
    """關掉這次操作自己啟動的那一個 Capture，先送 WM_CLOSE，逾時才 /F。

    強制（與帶子行程的 /T）只用在 _is_launched(pid) 成立的時候。使用者原本開著的 Capture 可能還有
    別的設計沒存檔，強制結束會一起丟掉；給了那種 PID 就跟 close_capture 一樣只溫和關閉。
    不用 taskkill /IM Capture.exe /F，那會連使用者另外開著、有未存檔內容的 Capture
    一起殺掉。沒有證實行程結束就回 False（規則見 _shut_capture）。
    """
    if not pid:
        return False
    return _shut_capture(pid, timeout, force=_is_launched(pid))


def close_capture(pid: int, pilot=None, timeout: float = 30.0) -> bool:
    """溫和關閉：只送一次 WM_CLOSE，**永遠不強制**，也不帶 /T（不動 Capture 的子行程）。

    收尾、以及關閉使用者原本開著的 Capture 都用這個。
    如果那個行程裡還有別的設計沒存檔，Capture 會跳存檔問句 —— 那種框本工具
    一律不自動回答，所以這裡也就放棄關閉、把 Capture 留著讓人處理，而不是
    等逾時後 /F 把別人的東西一起丟掉。沒有證實行程結束就回 False。
    """
    if not pid:
        return True
    return _shut_capture(pid, timeout, force=False)


def _lock_files(dsn) -> list:
    return [os.path.splitext(dsn)[0] + ".DSNlck", dsn + "lck"]


def _clear_locks(paths) -> None:
    """刪掉 paths 裡的鎖檔。呼叫端只給「開啟設計之前不存在、這次才出現」的那些。

    paths 是路徑的清單。單一個字串會被逐字元當成檔名，所以拒絕。"""
    if isinstance(paths, (str, bytes)):
        raise TypeError("paths 要給路徑的清單，不是一個字串")
    for p in paths:
        if os.path.isfile(p):
            try:
                os.remove(p)
            except OSError:
                pass


def ensure_bridge(project_type="schematic", root=None):
    """模組 API。需要時自動安裝並啟動 Capture，回 (pid, pilot)。

    只有在完全沒有任何 shim 時才安裝。已經有 shim（就算不是本工具裝的）就直接用，
    覆蓋別人的安裝是這支程式從頭到尾都拒絕做的事。

    root 給定時（1.2.0）改走 _ensure_bridge_root：只用那一套，不看其他安裝。
    """
    if root is not None:
        return _ensure_bridge_root(project_type, root)
    _clear_bound_peer()          # 1.2.0：不給 root 的流程不沿用 --root 的對端綁定
    if bridge_alive():
        return ensure_capture(project_type)
    installs = find_installs()
    if not any(i.shim_state != "none" for i in installs):
        if installs:                    # 一套都沒有時不印說明，install() 會說掃描過哪些地方
            pick_install(installs)      # 挑不出要裝哪一套就在這裡拋錯，不先說會安裝
            _print_auto_install_notice()
        _print_auto_installed(install())
    return ensure_capture(project_type)


# ==== prune --root（1.2.0）====
# 只在給了 root 時使用；不給 root 時走上面的流程。
# 訊息文字與 VB 版（PageTool.Root.vb）逐字相同。

_FILE_ATTRIBUTE_REPARSE_POINT = 0x400

# ---- 綁定過的對端 ----
# _bind_peer 成功之後的 Capture PID；0＝沒有綁定（不給 --root 時永遠是 0）。
_bound_peer_pid = 0


def _clear_bound_peer() -> None:
    global _bound_peer_pid
    _bound_peer_pid = 0


def _check_bound_peer() -> None:
    """tcl() 送出之前呼叫：綁定過的對端必須仍然持有 bridge，不然一個指令都不送。"""
    want = _bound_peer_pid
    if not want:
        return
    owner = _root_bridge_pid()
    if owner != want:
        raise BridgeError(
            f"bridge（127.0.0.1:{BRIDGE_PORT}）的持有者已經不是剛才確認過的 Capture，不送出指令：\n"
            f"  確認過的 Capture：PID {want}\n"
            "  目前的持有者   ：" + (f"PID {owner}" if owner else "查不到"))


# ---- 行程清單 ----
def _list_fail_message() -> str:
    return ("無法列出執行中的 Capture（或讀不到它們的工作階段），無法確認有沒有別套的 Capture 在跑。\n"
            "--root 模式不猜，中止。")


def _own_session_id() -> int:
    """本行程所在的 Windows 工作階段（ProcessIdToSessionId）。讀不到拋 BridgeError。"""
    sid = wt.DWORD()
    if not kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(sid)):
        raise BridgeError(_list_fail_message())
    return sid.value


def _session_capture_candidates() -> list:
    """[(pid, session, image_path), ...]：tasklist 列出的每一個 Capture.exe。
    tasklist 失敗、輸出無法解析時拋 BridgeError（--root 模式不猜）。"""
    try:
        r = subprocess.run(
            [_sys32("tasklist"), "/FI", "IMAGENAME eq Capture.exe", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, errors="replace", timeout=20)
    except Exception:
        raise BridgeError(_list_fail_message()) from None
    if r.returncode != 0:
        raise BridgeError(_list_fail_message())
    out = []
    for line in (r.stdout or "").splitlines():
        line = line.strip()
        if not line.startswith('"'):
            continue                    # 「沒有符合的工作」之類的說明行
        parts = [p.strip('" ') for p in line.split('","')]
        if len(parts) < 4 or parts[0].lower() != "capture.exe":
            continue
        try:
            pid, session = int(parts[1]), int(parts[3])
        except ValueError:
            raise BridgeError(_list_fail_message()) from None
        out.append((pid, session, process_exe(pid)))
    return out


def _root_capture_pids() -> list:
    """--root 模式的 capture_pids：本工作階段、映像路徑以 \\tools\\bin\\Capture.exe 結尾的
    行程。列不出行程、讀不到工作階段，或本工作階段有讀不到路徑的 Capture.exe，一律拋
    BridgeError（fail closed）。"""
    try:
        cands = _session_capture_candidates()
    except BridgeError:
        raise
    except Exception:
        raise BridgeError(_list_fail_message()) from None
    if cands is None:
        raise BridgeError(_list_fail_message())
    own = _own_session_id()
    out = []
    for pid, session, image in cands:
        if session is None or session < 0:
            raise BridgeError(_list_fail_message())
        if session != own:
            continue
        if not image:
            raise BridgeError(
                f"這個工作階段有一個 Capture.exe（PID {pid}）讀不到執行檔路徑，無法確認它屬於哪一套。\n"
                "--root 模式不猜，中止。請先關掉它再執行一次。")
        if not image.lower().endswith("\\tools\\bin\\capture.exe"):
            continue
        out.append(pid)
    return out


def _root_bridge_pid() -> int:
    """--root 模式的 bridge_pid：持有 bridge port、而且在 _root_capture_pids() 裡的 PID；判斷不出來回 0。"""
    owner = port_owner_pid()
    return owner if owner and owner in _root_capture_pids() else 0


# ---- ROOT 的檢查 ----
def _root_chain(root: str) -> list:
    """--root 模式要確認不是 reparse point 的各層，加上 Capture.exe 與 pstswp.exe 兩個檔。"""
    return [root,
            os.path.join(root, "tools"),
            os.path.join(root, "tools", "bin"),
            os.path.join(root, "tools", "bin", "Capture.exe"),
            os.path.join(root, "tools", "bin", "pstswp.exe"),
            os.path.join(root, "tools", "capture"),
            os.path.join(root, "tools", "capture", "tclscripts"),
            os.path.join(root, "tools", "capture", "tclscripts", "capAutoLoad"),
            os.path.join(root, SHIM_REL)]


def _reparse_state(p: str) -> int:
    """0＝不存在、1＝一般檔案或資料夾、2＝reparse point、3＝讀不到屬性。不跟隨連結。"""
    try:
        st = os.lstat(p)
    except (FileNotFoundError, NotADirectoryError):
        return 0
    except OSError as e:
        # 路徑本身不合法（例如含 |）：跟 VB 一樣當作不存在
        if getattr(e, "winerror", None) == 123:
            return 0
        return 3
    attrs = getattr(st, "st_file_attributes", 0)
    return 2 if attrs & _FILE_ATTRIBUTE_REPARSE_POINT else 1


def _check_no_reparse(root: str) -> None:
    """_root_chain 的每一項都不得是 reparse point；讀不到屬性也拒絕。不存在的項目不算問題。"""
    for p in _root_chain(root):
        state = _reparse_state(p)
        if state == 2:
            raise BridgeError(
                "--root 的路徑上有 junction 或符號連結（reparse point），為了避免寫到別的地方，拒絕使用：\n"
                f"  {p}\n（--root：{root}）")
        if state == 3:
            raise BridgeError(
                "讀不到 --root 路徑上這一層的屬性，無法確認它不是 junction 或符號連結，拒絕使用：\n"
                f"  {p}\n（--root：{root}）")


def _validate_root(root) -> str:
    """正規化成絕對路徑，底下要有 tools\\bin\\Capture.exe，路徑上不能有 reparse
    point。回傳正規化後的 root；不通過拋 BridgeError（結束碼 2），不寫任何檔案、不啟動任何行程。"""
    full = os.path.abspath(root) if root else None
    if full is None or not os.path.isdir(full):
        raise BridgeError(f"--root 指定的路徑不存在：{full if full is not None else (root or '')}")
    _check_no_reparse(full)
    if not os.path.isfile(os.path.join(full, "tools", "bin", "Capture.exe")):
        raise BridgeError(rf"{full} 底下沒有 tools\bin\Capture.exe，不是有效的安裝根目錄")
    return full


def _is_root_exe(exe, root: str) -> bool:
    """exe 正規化之後（不分大小寫）必須正好是 root\\tools\\bin\\Capture.exe。"""
    if not exe:
        return False
    return os.path.normcase(os.path.abspath(exe)) == \
        os.path.normcase(os.path.join(root, "tools", "bin", "Capture.exe"))


# ---- shim ----
def _strict_shim_state(root: str) -> str:
    """嚴格的 shim 判定：檔案位元組等於 _shim_body() 的 UTF-8（無 BOM）才是
    "ours"；不存在是 "none"；其餘（資料夾、連結、含標記但載入別的 payload、讀不到）一律 "foreign"。"""
    shim = os.path.join(root, SHIM_REL)
    state = _reparse_state(shim)
    if state == 0:
        return "none"
    if state != 1 or os.path.isdir(shim):
        return "foreign"
    try:
        with open(shim, "rb") as f:
            return "ours" if f.read() == _shim_body().encode("utf-8") else "foreign"
    except OSError:
        return "foreign"


def _shim_exists_message(shim: str) -> str:
    return f"--root 模式只用新建檔案的方式寫入 shim，但這個檔案已經存在，不覆蓋：\n  {shim}"


def _foreign_shim_message(root: str) -> str:
    return ("--root 指定的安裝已經有 capbridgeInit.tcl，但內容跟本工具這一版會寫的不一樣，不使用也不覆蓋：\n"
            f"  {os.path.join(root, SHIM_REL)}\n"
            "它可能是別的工具、別的帳號，或本工具舊版寫的。確定是本工具留下的，先執行\n"
            f'uninstall --root "{root}" 再試；不是的話請保留它，改用別的安裝。')


def _no_shim_message(root: str) -> str:
    return ("--root 指定的安裝沒有本工具的 shim，無法確認 bridge 是誰載入的，不接上也不啟動 Capture：\n"
            f"  {os.path.join(root, SHIM_REL)}\n"
            "沒有 Capture 在跑時本工具會自動安裝；已經有 Capture 在跑的話，請先關掉它再執行一次；"
            "不想留常駐 shim 就加 --ephemeral。")


def _require_own_shim(root: str) -> None:
    """接上或啟動之前：root 的 shim 一定要是本工具的（嚴格判定），不然結束碼 2。"""
    state = _strict_shim_state(root)
    if state == "none":
        raise BridgeError(_no_shim_message(root))
    if state != "ours":
        raise BridgeError(_foreign_shim_message(root))


def _port_taken_message() -> str:
    return (f"127.0.0.1:{BRIDGE_PORT} 已經有程式在回應，但這個工作階段沒有執行中的 Capture，無法確認對方是誰。\n"
            "不安裝、不啟動 Capture，也不送出任何指令。請先找出佔用這個 port 的程式並關掉它。")


def _check_running_in_root(root: str, pids) -> None:
    """執行中的每一個 Capture 都要正好是 root\\tools\\bin\\Capture.exe。取不到路徑也拒絕。"""
    for p in pids:
        exe = process_exe(p)
        if not exe:
            raise BridgeError(
                f"取不到執行中 Capture（PID {p}）的執行檔路徑，無法確認它屬於 --root 指定的安裝：\n"
                f"  {root}\n不改用自動選版。請先關掉這個 Capture 再執行一次。")
        if not _is_root_exe(exe, root):
            raise BridgeError(
                "有 Capture 正在執行，但它不屬於 --root 指定的安裝，不接上它：\n"
                f"  --root 指定的安裝：{root}\n"
                f"  執行中的 Capture ：{exe}（PID {p}）\n"
                "請先關掉這個 Capture，或改用它所在的安裝當 --root。")


def _precheck_root(root) -> str:
    """prune --root 的入口檢查，在 scan／_prune_impl 碰到備份、shim 或
    Capture 之前執行。回傳正規化後的 root。不通過拋 BridgeError（結束碼 2）。"""
    _clear_bound_peer()
    full = _validate_root(root)
    pids = _root_capture_pids()
    if pids:
        _check_running_in_root(full, pids)
        _require_own_shim(full)
        return full
    if bridge_alive():
        raise BridgeError(_port_taken_message())
    state = _strict_shim_state(full)
    if state == "foreign":
        raise BridgeError(_foreign_shim_message(full))
    if state == "none":
        autoload = os.path.join(full, AUTOLOAD_REL)
        if not os.path.isdir(autoload):
            raise BridgeError(f"autoload 目錄不存在：{autoload}")
        if "{" in INSTALLED_TCL.replace("\\", "/") or "}" in INSTALLED_TCL:
            raise BridgeError(f"payload 路徑含有大括號，無法安全地寫進 shim 的 Tcl：{INSTALLED_TCL}")
    return full


# ---- 對端綁定 ----
def _bind_peer(pid: int, root: str, pilot) -> None:
    """送出 probe 以外的 Tcl 之前：bridge 的持有者必須就是本次接上或啟動的那個 Capture，而且
    它正好是 root\\tools\\bin\\Capture.exe。通過就記下綁定（之後每次 tcl() 都會再確認）；
    不通過就停掉自動駕駛並拋 BridgeError。"""
    global _bound_peer_pid
    _clear_bound_peer()
    why = None
    owner = _root_bridge_pid()
    if not owner or owner != pid:
        why = (f"bridge（127.0.0.1:{BRIDGE_PORT}）的持有者不是本次接上或啟動的 Capture，不送出任何指令：\n"
               f"  本次的 Capture：PID {pid}\n"
               "  bridge 的持有者：" + (f"PID {owner}" if owner else "查不到"))
    else:
        exe = process_exe(pid)
        if not exe:
            why = (f"取不到 Capture（PID {pid}）的執行檔路徑，無法確認它屬於 --root 指定的安裝：\n"
                   f"  {root}\n不改用自動選版，不送出任何指令。")
        elif not _is_root_exe(exe, root):
            why = ("接上的 Capture 不屬於 --root 指定的安裝，不送出任何指令：\n"
                   f"  --root 指定的安裝：{root}\n"
                   f"  接上的 Capture   ：{exe}（PID {pid}）")
    if why is not None:
        if pilot:
            pilot.stop(drain_s=0)
        raise BridgeError(why)
    _bound_peer_pid = pid


# ---- 安裝 ----
def _install_io_message(installed: str, shim: str) -> str:
    return ("在 --root 指定的安裝寫入 bridge 時發生檔案錯誤，已中止：\n"
            f"  payload：{installed}\n"
            f"  shim   ：{shim}")


def _install_new(root: str, quiet: bool = True) -> str:
    """prune --root 的安裝：只裝到 root，shim 用新建檔案的方式寫入（O_CREAT|O_EXCL），已經
    存在就失敗，不覆蓋、不改名備份。payload 的寫法與 install() 相同。檔案錯誤一律變成
    BridgeError（結束碼 2）。"""
    if not os.path.isfile(PAYLOAD_TCL):
        raise BridgeError(f"找不到 capbridge.tcl（應該與本程式同目錄）：{PAYLOAD_TCL}")
    full = _validate_root(root)
    autoload = os.path.join(full, AUTOLOAD_REL)
    if not os.path.isdir(autoload):
        raise BridgeError(f"autoload 目錄不存在：{autoload}")
    shim = os.path.join(full, SHIM_REL)
    if _reparse_state(shim) != 0:
        raise BridgeError(_shim_exists_message(shim))
    # 與 VB 版相同：payload 路徑含大括號就拒絕，而且不寫任何檔案
    installed = INSTALLED_TCL
    if "{" in installed or "}" in installed:
        raise BridgeError(f"payload 路徑含有大括號，無法安全地寫進 shim 的 Tcl：{installed}")
    want = _shim_body().encode("utf-8")
    try:
        os.makedirs(INSTALL_DIR, exist_ok=True)
        shutil.copyfile(PAYLOAD_TCL, installed)
        if _md5(PAYLOAD_TCL) != _md5(installed):
            raise BridgeError("capbridge.tcl 複製後 md5 不符，中止")
        try:
            fd = os.open(shim, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0))
        except FileExistsError:
            # 檢查之後、寫入之前有人先放了東西：不覆蓋
            raise BridgeError(_shim_exists_message(shim)) from None
        with os.fdopen(fd, "wb") as f:
            f.write(want)
        with open(shim, "rb") as f:
            if f.read() != want:
                raise BridgeError(f"shim 寫入後讀回來不對：{shim}")
    except OSError:
        raise BridgeError(_install_io_message(installed, shim)) from None
    return full


def _uninstall_undiscovered(root: str) -> list:
    """uninstall --root 的 root 不在自動探索的清單裡：只刪位元組完全等於
    _shim_body() 的 shim；其他的留著並說明。共用的 payload 在這條路徑一律保留。"""
    removed = []
    shim = os.path.join(root, SHIM_REL)
    if _reparse_state(shim) != 0:
        if _strict_shim_state(root) == "ours":
            try:
                os.remove(shim)
                removed.append(shim)
            except OSError as e:
                print(f"  移除失敗 {shim}: {e}")
        else:
            print(f"  不是本工具這一版寫的 shim，保留不動：{shim}")
    if os.path.isdir(INSTALL_DIR):
        print(f"  --root 不在自動探索的範圍內，無法確認其他安裝有沒有在用共用的 payload，所以保留它：{INSTALL_DIR}")
    return removed


# ---- 接上與啟動 ----
def _ensure_bridge_root(project_type, root):
    """ensure_bridge 的 --root 版本：入口檢查再做一次（模組直接呼叫也一樣安全），沒有
    Capture 在跑而且 root 沒有 shim 時只對 root 安裝，接著接上或啟動 root 的 Capture 並綁定
    對端。不看其他安裝。"""
    full = _precheck_root(root)
    if not _root_capture_pids() and _strict_shim_state(full) == "none":
        _print_auto_install_notice(root_given=True)
        _print_auto_installed(_install_new(full, quiet=True))
    return _ensure_capture_root(project_type, 180.0, full, None)


def _launch_fail_message(exe: str) -> str:
    return f"無法啟動 --root 指定的 Capture：\n  {exe}"


def _ensure_capture_root(project_type, wait_s, root, exe):
    """ensure_capture 的 --root 版本（內部用；公開的 ensure_capture 維持 1.1.0）。已有 Capture
    在跑：全部屬於 root 才接上（選 PID 的規則照 1.1.0）。沒有：啟動 root\\tools\\bin\\Capture.exe。
    兩種情況都要求 root 的 shim 是本工具的，並在回傳之前綁定對端，不會換到別的 PID。"""
    _clear_bound_peer()
    _forget_launched()
    want = _validate_root(root)
    want_exe = os.path.join(want, "tools", "bin", "Capture.exe")
    if exe is not None and not _is_root_exe(exe, want):
        raise BridgeError("指定的 Capture.exe 不屬於 --root 指定的安裝：\n"
                          f"  --root 指定的安裝：{want}\n  Capture.exe      ：{exe}")
    pilot = None
    pids = _root_capture_pids()
    if pids:
        _check_running_in_root(want, pids)
        _require_own_shim(want)
        pid = _root_bridge_pid()
        if not pid:
            if len(pids) == 1:
                pid = pids[0]
            else:
                raise BridgeError(
                    "有 %d 個 Capture 同時在執行（PID %s），而且 bridge 還沒回應，"
                    "無法判斷該對哪一個動作。請只留下你要處理的那一個再執行一次。"
                    % (len(pids), pids))
        pilot = DialogPilot(pid, project_type)
        pilot.start()
        deadline = time.time() + 60
        try:
            while time.time() < deadline:
                if bridge_alive():
                    _bind_peer(pid, want, pilot)
                    return pid, pilot
                time.sleep(2)
        except (KeyboardInterrupt, BridgeError):
            pilot.stop(drain_s=0)
            raise
        pilot.stop(drain_s=0)
        raise BridgeError(
            "Capture 在跑，但 bridge 沒有回應。最常見的原因是**上次崩潰之後**\n"
            "啟動時的「Capture Custom Launch」安全模式對話框被選了 YES\n"
            "（Skip Custom TCL scripts），那會安靜地停用 autoload。\n"
            "請關掉 Capture 再讓本程式重開，或確認 install 有做過。")

    if bridge_alive():
        raise BridgeError(_port_taken_message())
    _require_own_shim(want)
    print(f"啟動 Capture：{want_exe}")
    try:
        proc = subprocess.Popen([want_exe], close_fds=True)
    except OSError:
        raise BridgeError(_launch_fail_message(want_exe)) from None
    _note_launched(proc)
    launched = proc.pid
    deadline = time.time() + wait_s
    try:
        while time.time() < deadline:
            if pilot is None and launched in _root_capture_pids():
                pilot = DialogPilot(launched, project_type)
                pilot.start()
            if pilot is not None and bridge_alive():
                _bind_peer(launched, want, pilot)
                return launched, pilot
            time.sleep(2)
    except (KeyboardInterrupt, BridgeError):
        if pilot:
            pilot.stop(drain_s=0)
        raise
    if pilot:
        pilot.stop(drain_s=0)
    raise BridgeError(f"Capture 啟動了，但 bridge 在 {wait_s:.0f} 秒內沒有回應")


# ==== prune --ephemeral（1.3.0，用完即棄）====
# 只在給了 --ephemeral（一定搭配 --root）時使用；不給時走上面的流程。
# 不放常駐 shim：每次啟動 Capture 之前在 capAutoLoad 寫一個只用一次的檔，bridge 回應後立刻刪掉。
# 訊息文字、分類表與一次性檔的位元組都與 VB 版（PageTool.Ephemeral.vb）相同。

ONCE_MARKER = "ORCAD_PAGE_TOOL_ONCE_V1"
ONCE_LIFETIME_S = 600
ONCE_PREFIX = "orcad_page_tool_once_"
_ONCE_NAME_RE = re.compile(r"\Aorcad_page_tool_once_[0-9a-f]{16}\.tcl\Z")

_SID_ADMINISTRATORS = "S-1-5-32-544"
_SID_SYSTEM = "S-1-5-18"
_SID_TRUSTED_INSTALLER = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"
# 可寫 capAutoLoad 就要警告的一般使用者群組（SID, 名稱），依這個順序列出
_LOOSE_GROUPS = (("S-1-5-32-545", "Users"), ("S-1-5-11", "Authenticated Users"), ("S-1-1-0", "Everyone"))
# 算「可以寫入」的權限位元：WriteData/AddFile、AppendData/AddSubdirectory、WRITE_DAC、WRITE_OWNER、GENERIC_WRITE、GENERIC_ALL
_LOOSE_WRITE_MASK = 0x2 | 0x4 | 0x40000 | 0x80000 | 0x40000000 | 0x10000000

# ---- 環境值 ----
def _local_appdata():
    """%LOCALAPPDATA%（Capture 會繼承同一個值）；沒有設時回 None。"""
    return os.environ.get("LOCALAPPDATA") or None


def _current_user_name():
    """USERDOMAIN\\USERNAME；任一個沒有設時回 None。"""
    d, u = os.environ.get("USERDOMAIN"), os.environ.get("USERNAME")
    if not d or not u:
        return None
    return d + "\\" + u


def _now_unix() -> int:
    return int(time.time())


def _new_nonce() -> str:
    """16 位小寫十六進位的 nonce，取自 CSPRNG。"""
    return secrets.token_hex(8)


# ---- 擁有者與 ACL（ctypes，標準函式庫）----
_advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)      # 自己的一份，argtypes 不影響上面的 kernel32
_SE_FILE_OBJECT = 1
_OWNER_SECURITY_INFORMATION = 0x1
_DACL_SECURITY_INFORMATION = 0x4
_ACCESS_ALLOWED_ACE_TYPE = 0
_INHERIT_ONLY_ACE = 0x08
_TOKEN_QUERY = 0x0008
_TOKEN_USER = 1
_PVOID = ctypes.c_void_p

_advapi32.GetNamedSecurityInfoW.argtypes = [wt.LPCWSTR, ctypes.c_int, wt.DWORD, ctypes.POINTER(_PVOID),
                                            ctypes.POINTER(_PVOID), ctypes.POINTER(_PVOID),
                                            ctypes.POINTER(_PVOID), ctypes.POINTER(_PVOID)]
_advapi32.GetNamedSecurityInfoW.restype = wt.DWORD
_advapi32.ConvertSidToStringSidW.argtypes = [_PVOID, ctypes.POINTER(wt.LPWSTR)]
_advapi32.ConvertSidToStringSidW.restype = wt.BOOL
_advapi32.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)]
_advapi32.OpenProcessToken.restype = wt.BOOL
_advapi32.GetTokenInformation.argtypes = [wt.HANDLE, ctypes.c_int, _PVOID, wt.DWORD, ctypes.POINTER(wt.DWORD)]
_advapi32.GetTokenInformation.restype = wt.BOOL
_advapi32.GetAclInformation.argtypes = [_PVOID, _PVOID, wt.DWORD, ctypes.c_int]
_advapi32.GetAclInformation.restype = wt.BOOL
_advapi32.GetAce.argtypes = [_PVOID, wt.DWORD, ctypes.POINTER(_PVOID)]
_advapi32.GetAce.restype = wt.BOOL
_k32.LocalFree.argtypes = [_PVOID]
_k32.LocalFree.restype = _PVOID
_k32.GetCurrentProcess.argtypes = []
_k32.GetCurrentProcess.restype = wt.HANDLE
_k32.CloseHandle.argtypes = [wt.HANDLE]
_k32.CloseHandle.restype = wt.BOOL
_k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, _PVOID, wt.DWORD, wt.DWORD, wt.HANDLE]
_k32.CreateFileW.restype = wt.HANDLE
_k32.GetFinalPathNameByHandleW.argtypes = [wt.HANDLE, wt.LPWSTR, wt.DWORD, wt.DWORD]
_k32.GetFinalPathNameByHandleW.restype = wt.DWORD


class _ACL_SIZE_INFORMATION(ctypes.Structure):
    _fields_ = [("AceCount", wt.DWORD), ("AclBytesInUse", wt.DWORD), ("AclBytesFree", wt.DWORD)]


def _sid_to_str(psid):
    s = wt.LPWSTR()
    if not _advapi32.ConvertSidToStringSidW(psid, ctypes.byref(s)):
        return None
    try:
        return s.value
    finally:
        _k32.LocalFree(ctypes.cast(s, _PVOID))


def _current_user_sid():
    tok = wt.HANDLE()
    if not _advapi32.OpenProcessToken(_k32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(tok)):
        return None
    try:
        need = wt.DWORD()
        _advapi32.GetTokenInformation(tok, _TOKEN_USER, None, 0, ctypes.byref(need))
        if not need.value:
            return None
        buf = ctypes.create_string_buffer(need.value)
        if not _advapi32.GetTokenInformation(tok, _TOKEN_USER, buf, need, ctypes.byref(need)):
            return None
        psid = ctypes.cast(buf, ctypes.POINTER(_PVOID))[0]      # TOKEN_USER.User.Sid
        return _sid_to_str(psid)
    finally:
        _k32.CloseHandle(tok)


def _file_owner_sid(p):
    """擁有者 SID 字串；讀不到回 None。呼叫前要先確認它不是 reparse point。"""
    owner, sd = _PVOID(), _PVOID()
    rc = _advapi32.GetNamedSecurityInfoW(p, _SE_FILE_OBJECT, _OWNER_SECURITY_INFORMATION,
                                         ctypes.byref(owner), None, None, None, ctypes.byref(sd))
    if rc != 0:
        return None
    try:
        return _sid_to_str(owner) if owner.value else None
    finally:
        _k32.LocalFree(sd)


def _loose_writers(d):
    """資料夾的 DACL 裡，允許 Users、Authenticated Users 或 Everyone 寫入（建立檔案、附加、改權限、改擁有者）的
    群組名稱，依固定順序。只看適用於資料夾本身的 ACE（略過 INHERIT_ONLY），拒絕的 ACE 不扣除（寧可多警告）。
    沒有 DACL（null DACL）等於 Everyone 可寫。讀不到 ACL 回 None。"""
    dacl, sd = _PVOID(), _PVOID()
    rc = _advapi32.GetNamedSecurityInfoW(d, _SE_FILE_OBJECT, _DACL_SECURITY_INFORMATION,
                                         None, None, ctypes.byref(dacl), None, ctypes.byref(sd))
    if rc != 0:
        return None
    hit = set()
    try:
        if not dacl.value:
            hit.add("S-1-1-0")
        else:
            info = _ACL_SIZE_INFORMATION()
            if not _advapi32.GetAclInformation(dacl, ctypes.byref(info), ctypes.sizeof(info), 2):
                return None
            for i in range(info.AceCount):
                ace = _PVOID()
                if not _advapi32.GetAce(dacl, i, ctypes.byref(ace)):
                    return None
                raw = ctypes.cast(ace, ctypes.POINTER(ctypes.c_ubyte))
                ace_type, ace_flags = raw[0], raw[1]
                if ace_type != _ACCESS_ALLOWED_ACE_TYPE or ace_flags & _INHERIT_ONLY_ACE:
                    continue
                mask = ctypes.cast(ace.value + 4, ctypes.POINTER(wt.DWORD))[0]
                if not mask & _LOOSE_WRITE_MASK:
                    continue
                sid = _sid_to_str(_PVOID(ace.value + 8))
                if sid:
                    hit.add(sid)
    finally:
        _k32.LocalFree(sd)
    return [name for sid, name in _LOOSE_GROUPS if sid in hit]


def _trusted_owner(sid, me) -> bool:
    return bool(sid) and sid in (me, _SID_ADMINISTRATORS, _SID_SYSTEM, _SID_TRUSTED_INSTALLER)


def _is_tcl_name(name: str) -> bool:
    """Capture 會 source 的 *.tcl：副檔名不分大小寫以 .tcl 開頭（含 Windows 萬用字元會比到的 .tclx 之類，寧可多查）。"""
    dot = name.rfind(".")
    return dot >= 0 and name[dot:].lower().startswith(".tcl")


# ---- 訊息（與 VB 版逐字相同）----
def _ephemeral_needs_root_message() -> str:
    return "--ephemeral 需要搭配 --root（只對指定的那一套 Cadence 寫一次性檔）"


def _ephemeral_running_message(pids) -> str:
    return ("--ephemeral 只用自己啟動的 Capture，請先關掉 Capture。\n"
            f"這個工作階段有 Capture 在跑（PID {list(pids)}），不接上它、不寫任何檔案。")


def _not_compatible_shim_message(shim: str) -> str:
    return ("--root 指定的安裝已經有 capbridgeInit.tcl，但它不在相容清單上，不使用也不覆蓋：\n"
            f"  {shim}\n"
            "--ephemeral 只接受內容與你這個帳號的 shim 逐位元組相同的檔案。請保留它，改用別的安裝，或請它的主人移除。")


def _ours_other_target_message(shim: str) -> str:
    return ("--root 指定的安裝的 capbridgeInit.tcl 帶有本工具的標記，但內容與你這個帳號會寫的不同\n"
            "（可能載入別的帳號或別的位置的 payload，或被改過），不使用也不覆蓋：\n"
            f"  {shim}\n"
            "確定是本工具留下的，請由安裝它的帳號執行 uninstall --root 移除。")


def _unreadable_shim_message(shim: str) -> str:
    return ("--root 指定的安裝的 capbridgeInit.tcl 讀不到、是資料夾，或是 junction／符號連結（reparse point），\n"
            f"無法判斷它是誰的，拒絕使用：\n  {shim}")


def _autoload_entry_message(p: str, why: str) -> str:
    return f"capAutoLoad 裡的這個 .tcl {why}，Capture 啟動時會執行它，拒絕使用這一套安裝：\n  {p}"


def _once_value_message(what: str, v: str) -> str:
    return (f"一次性檔要寫入的{what}含有無法安全寫進 Tcl 的字元"
            f"（只接受 ASCII，不能有大括號、| 或結尾的反斜線），拒絕執行：{v}")


# ---- shim 的分類（取代 --ephemeral 時的 _require_own_shim）----
def _classify_shim_bytes(b: bytes) -> str:
    """capbridgeInit.tcl 的內容分類：ours（逐位元組等於本帳號的 shim）、ours_other（帶本工具標記但不是本帳號的
    shim）、foreign（其他，包含別的工具寫的 shim，一律拒絕）。"""
    if b == _shim_body().encode("utf-8"):
        return "ours"
    if SHIM_MARKER in b.decode("utf-8", errors="replace"):
        return "ours_other"
    return "foreign"


def _ephemeral_shim_state(root: str) -> str:
    """--ephemeral 的 shim 判定：none、ours、ours_other、foreign、
    unreadable（讀不到、資料夾、reparse point）。不跟隨連結。"""
    shim = os.path.join(root, SHIM_REL)
    state = _reparse_state(shim)
    if state == 0:
        return "none"
    if state != 1 or os.path.isdir(shim):
        return "unreadable"
    try:
        with open(shim, "rb") as f:
            b = f.read()
    except OSError:
        return "unreadable"
    return _classify_shim_bytes(b)


def _check_autoload_tcl_owners(autoload: str) -> None:
    """capAutoLoad 裡每一個 *.tcl 都要是一般檔，擁有者是目前使用者、Administrators、SYSTEM 或 TrustedInstaller。"""
    try:
        names = os.listdir(autoload)
    except OSError:
        raise BridgeError(f"無法列出 capAutoLoad 的內容，拒絕執行：\n  {autoload}") from None
    me = _current_user_sid()
    for e in sorted(os.path.join(autoload, n) for n in names):
        if not _is_tcl_name(os.path.basename(e)):
            continue
        if _reparse_state(e) != 1 or os.path.isdir(e):
            raise BridgeError(_autoload_entry_message(e, "不是一般檔案（資料夾、junction 或符號連結）"))
        owner = _file_owner_sid(e)
        if not owner:
            raise BridgeError(_autoload_entry_message(e, "讀不到擁有者"))
        if not _trusted_owner(owner, me):
            raise BridgeError(_autoload_entry_message(
                e, f"的擁有者（{owner}）不是你、Administrators、SYSTEM 或 TrustedInstaller"))


def _once_value_problem(v):
    """一次性檔要寫入的值：ASCII 可列印字元，不能有大括號與 |，不能以反斜線結尾。合法回 None。"""
    if not v:
        return "空的"
    for c in v:
        if ord(c) < 0x20 or ord(c) > 0x7E:
            return "非 ASCII"
        if c in "{}|":
            return "特殊字元"
    if v.endswith("\\"):
        return "結尾的反斜線"
    return None


def _lad_for_tcl():
    lad = _local_appdata()
    return lad.replace("\\", "/") if lad else None


def _check_ephemeral_values() -> None:
    """payload 與一次性檔要寫入的值都能安全使用；不行就拋 BridgeError。"""
    installed = INSTALLED_TCL
    if "{" in installed or "}" in installed:
        raise BridgeError(f"payload 路徑含有大括號，無法安全地寫進 shim 的 Tcl：{installed}")
    if any(ord(c) > 0x7E or ord(c) < 0x20 for c in installed):
        raise BridgeError(f"payload 路徑含有非 ASCII 字元，Capture 用系統字碼頁讀檔時會讀錯，拒絕執行：{installed}")
    lad = _local_appdata()
    if not lad:
        raise BridgeError("讀不到 LOCALAPPDATA，無法寫一次性檔，拒絕執行。")
    if os.path.normcase(os.path.abspath(installed)) != \
            os.path.normcase(os.path.abspath(os.path.join(lad, "OrcadPageTool", "capbridge.tcl"))):
        raise BridgeError(f"payload 的位置不在 %LOCALAPPDATA%\\OrcadPageTool，一次性檔找不到它，拒絕執行：{installed}")
    user = _current_user_name()
    if not user:
        raise BridgeError("讀不到 USERDOMAIN 或 USERNAME，無法寫一次性檔，拒絕執行。")
    if _once_value_problem(user) is not None:
        raise BridgeError(_once_value_message("使用者名稱", user))
    # 結尾的 \ 或 / 要看轉換成正斜線之前的原始值
    if lad.endswith("\\") or lad.endswith("/"):
        raise BridgeError(_once_value_message(" LOCALAPPDATA ", lad))
    lad_fwd = _lad_for_tcl()
    if _once_value_problem(lad_fwd) is not None or "\\" in lad_fwd:
        raise BridgeError(_once_value_message(" LOCALAPPDATA ", lad_fwd))


def _precheck_ephemeral(root, warn: bool) -> str:
    """prune --ephemeral 的入口檢查（在備份、payload、一次性檔與 Capture 之前）。只讀不寫；回傳正規化後的 root。
    warn=True 時才印 capAutoLoad 權限的警告（同一次啟動只印一次）。不通過拋 BridgeError（結束碼 2）。"""
    _clear_bound_peer()
    full = _validate_root(root)
    pids = _root_capture_pids()
    if pids:
        raise BridgeError(_ephemeral_running_message(pids))
    if bridge_alive():
        raise BridgeError(_port_taken_message())
    autoload = os.path.join(full, AUTOLOAD_REL)
    if not os.path.isdir(autoload):
        raise BridgeError(f"autoload 目錄不存在：{autoload}")
    _check_ephemeral_values()
    shim = os.path.join(full, SHIM_REL)
    state = _ephemeral_shim_state(full)
    if state in ("none", "ours"):
        pass
    elif state == "ours_other":
        raise BridgeError(_ours_other_target_message(shim))
    elif state == "foreign":
        raise BridgeError(_not_compatible_shim_message(shim))
    else:
        raise BridgeError(_unreadable_shim_message(shim))
    _check_autoload_tcl_owners(autoload)
    if warn:
        loose = _loose_writers(autoload)
        if loose is None:
            print(f"  ⚠ 讀不到 capAutoLoad 的權限設定，沒有檢查一般使用者能不能寫入：{autoload}")
        elif loose:
            print(f"  ⚠ 警告：capAutoLoad 一般使用者也能寫入（{'、'.join(loose)}）：{autoload}")
            print("    同一台電腦的其他帳號可以在這裡放 Tcl，任何人下次啟動這套 Capture 都會執行它。"
                  "本工具照常執行；建議請 IT 收回一般使用者的寫入權。")
    return full


# ---- 殘留清理與舊的常駐 shim ----
_ONCE_HEADER_RE = re.compile(r"\A# expires=([0-9]{1,18})\|name=([^|]*)\|user=([^|]*)\|lad=([^|]*)\Z")


def _read_once_header(p):
    """一次性檔的前兩行 (expires, name, user, lad)；格式不對、不是 ASCII 或讀不到回 None。只讀前 4096 位元組。"""
    try:
        with open(p, "rb") as f:
            b = f.read(4096)
        if any(x > 0x7E for x in b):
            return None
        text = b.decode("ascii")
    except OSError:
        return None
    lines = text.split("\r\n")
    if len(lines) < 3 or lines[0] != "# " + ONCE_MARKER:
        return None
    m = _ONCE_HEADER_RE.match(lines[1])
    if not m:
        return None
    return int(m.group(1)), m.group(2), m.group(3), m.group(4)


def _clean_stale_once(autoload: str) -> list:
    """開始前清掉同一個 capAutoLoad 裡過期、屬於自己的一次性檔。全部條件都要符合才刪：檔名完全符合、一般檔、
    擁有者是目前使用者、第二行的使用者是目前使用者、第二行的檔名就是它自己、已過期。其他的不動。回傳刪掉的路徑。"""
    removed = []
    try:
        names = os.listdir(autoload)
    except OSError:
        return removed
    me = _current_user_sid()
    user = _current_user_name()
    now = _now_unix()
    for e in sorted(os.path.join(autoload, n) for n in names):
        name = os.path.basename(e)
        if not _ONCE_NAME_RE.match(name):
            continue
        if _reparse_state(e) != 1 or os.path.isdir(e):
            continue
        owner = _file_owner_sid(e)
        if not owner or owner != me:
            continue
        h = _read_once_header(e)
        if h is None or h[1] != name:
            continue
        if not user or h[2].lower() != user.lower():
            continue
        if now <= h[0]:
            continue
        try:
            os.remove(e)
            removed.append(e)
            print(f"  清掉過期的一次性檔：{e}")
        except OSError:
            print(f"  ⚠ 過期的一次性檔刪不掉（它已經失效，不會再做任何事）：{e}")
    return removed


def _remove_old_own_shim(root: str) -> bool:
    """只移除與本帳號 shim 逐位元組相同、不是 reparse point 的 capbridgeInit.tcl（不論哪一版裝的）；payload 資料夾保留。"""
    shim = os.path.join(root, SHIM_REL)
    if _ephemeral_shim_state(root) != "ours":
        return False
    try:
        os.remove(shim)
    except OSError:
        print(f"  ⚠ 這個帳號用本工具裝的常駐 shim 刪不掉，它會留在原處：{shim}")
        print(f"    之後每次啟動這套 Capture，仍會開 127.0.0.1:{BRIDGE_PORT}。要移除它，請執行"
              f' python orcad_page_tool.py uninstall --root "{root}"，或請系統管理員刪除這個檔案。')
        return False
    print(f"  已移除這個帳號用本工具裝的常駐 shim（payload 資料夾保留）：{shim}")
    return True


def _install_payload_only() -> None:
    """照舊把 payload 安裝並核對到 %LOCALAPPDATA%\\OrcadPageTool（不寫 shim，也不呼叫 _install_new）。"""
    if not os.path.isfile(PAYLOAD_TCL):
        raise BridgeError(f"找不到 capbridge.tcl（應該與本程式同目錄）：{PAYLOAD_TCL}")
    installed = INSTALLED_TCL
    try:
        os.makedirs(INSTALL_DIR, exist_ok=True)
        shutil.copyfile(PAYLOAD_TCL, installed)
        if _md5(PAYLOAD_TCL) != _md5(installed):
            raise BridgeError("capbridge.tcl 複製後 md5 不符，中止")
    except OSError:
        raise BridgeError(f"寫入 payload 時發生檔案錯誤，已中止：\n  {installed}") from None


# ---- 一次性檔 ----
def _once_body(name: str, user: str, lad: str, expires: int) -> str:
    """一次性檔的內容（ASCII、CRLF）。與 VB 版 OnceBody() 位元組相同。
    載入時依序：比對身分與期限（不符就什麼都不做，也不刪）→ 只有檔名與資料夾都符合才自刪 →
    ::ccb 還沒在聽才 source 本工具的 payload → 記下 ::orcad_page_tool_once(nonce|selfdelete|foreign_first|sourced|fp_at_load)。
    全部包在 catch 裡，不會擋住 Capture 啟動。"""
    e = str(int(expires))
    nonce = name
    if nonce.startswith(ONCE_PREFIX):
        nonce = nonce[len(ONCE_PREFIX):]
    if nonce.endswith(".tcl"):
        nonce = nonce[:-4]
    lines = [
        "# " + ONCE_MARKER,
        "# expires=" + e + "|name=" + name + "|user=" + user + "|lad=" + lad,
        "# One-shot autoload file written by orcad_page_tool (prune --ephemeral) for a",
        "# single Capture start. It acts only for the account above, only until the",
        "# expiry time (Unix seconds), and only when sourced from capAutoLoad under its",
        "# own name; when it acts it deletes itself first. Safe to delete at any time.",
        "catch {apply {{} {",
        "    set name {" + name + "}",
        "    set user {" + user + "}",
        "    set lad {" + lad + "}",
        "    set expires " + e,
        "    set nonce {" + nonce + "}",
        r'    if {![string equal -nocase $user "$::env(USERDOMAIN)\\$::env(USERNAME)"]} { return }',
        r"    if {![string equal -nocase $lad [string map {\\ /} $::env(LOCALAPPDATA)]]} { return }",
        "    if {[clock seconds] > $expires} { return }",
        "    set selfdelete skip",
        "    set me [info script]",
        "    if {[string equal $name [file tail $me]] && [string equal -nocase capAutoLoad [file tail [file dirname $me]]]} {",
        "        set selfdelete [catch {file delete -- $me}]",
        "    }",
        "    set listening 0",
        "    catch {",
        '        if {[info exists ::ccb::mListener] && $::ccb::mListener ne "0" && $::ccb::mListener ne ""} {',
        "            fconfigure $::ccb::mListener -sockname",
        "            set listening 1",
        "        }",
        "    }",
        "    set sourced 0",
        "    if {!$listening} {",
        "        set sourced [expr {![catch {uplevel #0 [list source [file join $lad OrcadPageTool capbridge.tcl]]}]}]",
        "    }",
        "    set n 0",
        "    set len 0",
        "    catch {",
        "        foreach p [info procs ::ccb::*] {",
        "            incr n",
        "            incr len [string length [info body $p]]",
        "        }",
        "    }",
        "    array unset ::orcad_page_tool_once",
        '    array set ::orcad_page_tool_once [list nonce $nonce selfdelete $selfdelete foreign_first $listening sourced $sourced fp_at_load "$n/$len"]',
        "}}}"]
    return "\r\n".join(lines) + "\r\n"


_FILE_READ_ATTRIBUTES = 0x80
_FILE_SHARE_ALL = 0x1 | 0x2 | 0x4
_OPEN_EXISTING = 3
_FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
_INVALID_HANDLE = wt.HANDLE(-1).value


def _final_path_of_handle(h):
    """GetFinalPathNameByHandle 的結果去掉 \\\\?\\ 前綴；失敗回 None。"""
    buf = ctypes.create_unicode_buffer(1024)
    n = _k32.GetFinalPathNameByHandleW(h, buf, len(buf), 0)
    if n == 0:
        return None
    if n >= len(buf):
        buf = ctypes.create_unicode_buffer(n + 1)
        n = _k32.GetFinalPathNameByHandleW(h, buf, len(buf), 0)
        if n == 0 or n >= len(buf):
            return None
    s = buf.value
    if s.startswith("\\\\?\\UNC\\"):
        return "\\\\" + s[8:]
    if s.startswith("\\\\?\\"):
        return s[4:]
    return s


def _final_path_of_dir(d):
    """資料夾經由 handle 的最終路徑；失敗回 None。"""
    h = _k32.CreateFileW(d, _FILE_READ_ATTRIBUTES, _FILE_SHARE_ALL, None, _OPEN_EXISTING,
                         _FILE_FLAG_BACKUP_SEMANTICS, None)
    if not h or h == _INVALID_HANDLE:
        return None
    try:
        return _final_path_of_handle(h)
    finally:
        _k32.CloseHandle(h)


def _once_final_path_hook(p):
    """一次性檔經由 handle 讀到的最終路徑（測試用的替換點，模擬資料夾被調包）。"""
    return p


def _once_io_message(p: str) -> str:
    return f"在 capAutoLoad 寫入一次性檔時發生檔案錯誤（capAutoLoad 要可寫），已中止：\n  {p}"


def _once_fault_hook(stage: str, data: bytes) -> bytes:
    """一次性檔寫入的故障注入（測試用的替換點）：("write", 要寫的位元組) 與 ("readback", 讀回的位元組)，
    回傳實際使用的位元組；拋 OSError 就模擬寫入或讀回失敗。"""
    return data


def _delete_created_once(p: str) -> None:
    """刪掉這次呼叫剛建立的一次性檔（盡力而為；刪不掉不拋例外，讓原本的錯誤照常往外拋）。"""
    try:
        if _reparse_state(p) != 0:
            os.remove(p)
    except OSError:
        pass


def _write_once_file(autoload: str, name: str, body: bytes) -> str:
    """以新建檔案（os.open 的 O_CREAT|O_EXCL）寫入一次性檔。寫入內容之前，經由 handle 確認它不是 reparse point，
    而且最終路徑正好是 capAutoLoad（同樣經由 handle 取得的最終路徑）底下的這個檔名。
    不符就不寫內容、刪掉剛建的空檔並拋例外。寫入內容失敗、讀回失敗或讀回不符時，也刪掉這次呼叫剛建立的檔
    （盡力而為，不蓋掉原本的錯誤）再拋例外。檔案本來就存在（O_EXCL 失敗）時不是這次建立的，不刪。"""
    import msvcrt
    p = os.path.join(autoload, name)
    dir_final = _final_path_of_dir(autoload)
    if not dir_final:
        raise BridgeError(_once_io_message(p))
    why = None
    try:
        # O_RDWR：經由 handle 讀屬性需要讀取權限
        fd = os.open(p, os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0))
    except OSError:
        raise BridgeError(_once_io_message(p)) from None
    io_failed = False
    try:
        try:
            attrs = getattr(os.fstat(fd), "st_file_attributes", None)
            fin = _once_final_path_hook(_final_path_of_handle(msvcrt.get_osfhandle(fd)))
        except OSError:
            attrs, fin = None, None
        if attrs is None:
            why = "讀不到剛建立的一次性檔的屬性"
        elif attrs & _FILE_ATTRIBUTE_REPARSE_POINT:
            why = "剛建立的一次性檔是 reparse point"
        elif not fin or os.path.normcase(fin) != os.path.normcase(os.path.join(dir_final, name)):
            why = f"剛建立的一次性檔實際落在 capAutoLoad 以外的地方（{fin or '查不到'}）"
        else:
            data = memoryview(_once_fault_hook("write", body))
            while len(data):
                data = data[os.write(fd, data):]
    except OSError:
        io_failed = True
    finally:
        os.close(fd)
    if io_failed:
        _delete_created_once(p)
        raise BridgeError(_once_io_message(p))
    if why is not None:
        _delete_created_once(p)
        raise BridgeError(f"{why}，不寫入內容、不啟動 Capture：\n  {p}")
    try:
        with open(p, "rb") as f:
            back = _once_fault_hook("readback", f.read())
    except OSError:
        _delete_created_once(p)
        raise BridgeError(_once_io_message(p)) from None
    if back != body:
        _delete_created_once(p)
        raise BridgeError(f"一次性檔寫入後讀回來不對：{p}")
    return p


def _delete_once_quiet(p: str, warned: list) -> bool:
    """刪除一次性檔（連結只刪連結本身）。回傳刪之前它還在不在。刪不掉時印出路徑與警告（同一個檔只印一次），
    不拋例外、不改結束碼：它到期後也會失效，下次執行時會被清掉。"""
    if _reparse_state(p) == 0:
        return False
    try:
        os.remove(p)
    except OSError:
        if not warned:
            print(f"  ⚠ 一次性檔刪不掉（{ONCE_LIFETIME_S / 60:.0f} 分鐘後自動失效，下次執行時會清掉）：{p}")
            warned.append(True)
    return True


# ---- 接上之後 ----
def _parse_listener_addrs(netstat_out: str, pid: int, port: int) -> list:
    suffix = ":%d" % port
    found = set()
    for line in (netstat_out or "").splitlines():
        f = line.split()
        if len(f) >= 5 and f[0].upper() == "TCP" and f[3].upper() == "LISTENING" \
                and f[1].endswith(suffix) and f[4] == str(pid):
            found.add(f[1])
    return sorted(found)


def _listener_addrs(pid: int) -> list:
    """netstat -ano（System32）裡這個 PID 在聽 bridge port 的本機位址，去掉重複、排序。"""
    try:
        out = subprocess.run([_sys32("netstat"), "-ano"],
                             capture_output=True, text=True, errors="replace", timeout=20).stdout
    except Exception:
        out = ""
    return _parse_listener_addrs(out, pid, BRIDGE_PORT)


def _check_listener(pid: int) -> None:
    """bridge 的 listener 必須正好是 127.0.0.1:9925，這個 PID 沒有在別的位址聽同一個 port。"""
    addrs = _listener_addrs(pid)
    want = f"{BRIDGE_HOST}:{BRIDGE_PORT}"
    if addrs == [want]:
        return
    raise BridgeError(f"bridge 的 listener 不是只有 {want}，不送出任何指令：\n"
                      f"  Capture：PID {pid}\n"
                      "  在聽的位址：" + (", ".join(addrs) if addrs else "查不到"))


# 經 bridge 讀回一次性檔記下的值與現在的 ::ccb 指紋（空白分隔的 key=value）
ONCE_PROBE_SCRIPT = (
    "set r {}; "
    "if {[array exists ::orcad_page_tool_once]} {lappend r once.loaded=1; "
    "foreach k {nonce selfdelete foreign_first sourced fp_at_load} {"
    "if {[info exists ::orcad_page_tool_once($k)]} {lappend r once.$k=$::orcad_page_tool_once($k)} else {lappend r once.$k=-}}"
    "} else {lappend r once.loaded=0}; "
    "set n 0; set len 0; "
    "catch {foreach p [info procs ::ccb::*] {incr n; incr len [string length [info body $p]]}}; "
    "lappend r fp_now=$n/$len; join $r { }")


def _resource_own_payload() -> str:
    """經 bridge 重新 source 本工具的 payload（花括號檢查沿用 _fwd），再確認 ::ccb::version 是 wire protocol v2。回傳 version。"""
    try:
        same = os.path.isfile(PAYLOAD_TCL) and _md5(PAYLOAD_TCL) == _md5(INSTALLED_TCL)
    except OSError:
        same = False
    if not same:
        raise BridgeError(f"payload 跟這一版內嵌的 capbridge.tcl 不符（md5），不重新載入：{INSTALLED_TCL}")
    tcl("source {%s}" % _fwd(INSTALLED_TCL), timeout=60)
    ver = tcl("::ccb::version", timeout=30)
    if "wire protocol v2" not in ver:
        raise BridgeError(f"重新載入本工具的 payload 之後，::ccb::version 不是 wire protocol v2，中止：{ver}")
    return ver


# ---- 啟動 ----
_SYNCHRONIZE = 0x00100000
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_WAIT_OBJECT_0 = 0
_WAIT_TIMEOUT = 0x102
_ERROR_INVALID_PARAMETER = 87
_k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_k32.OpenProcess.restype = wt.HANDLE
_k32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
_k32.WaitForSingleObject.restype = wt.DWORD
_k32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
_k32.QueryFullProcessImageNameW.restype = wt.BOOL


def _open_process_hold(pid):
    """握住行程的 handle（SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION），握住期間 PID 不會被重用。
    回 (handle, 0)；開不了時回 (None, GetLastError())。"""
    h = _k32.OpenProcess(_SYNCHRONIZE | _PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not h:
        return None, ctypes.get_last_error()
    return h, 0


def _close_hold(h) -> None:
    _k32.CloseHandle(h)


def _held_exited(h) -> bool:
    """握住的行程已經結束了嗎（WaitForSingleObject 逾時 0 回 WAIT_OBJECT_0）。"""
    return _k32.WaitForSingleObject(h, 0) == _WAIT_OBJECT_0


def _held_running(h) -> bool:
    """握住的行程確定還在執行（WaitForSingleObject 逾時 0 回 WAIT_TIMEOUT）。查詢失敗不算，
    所以它不是 _held_exited 的相反：兩個都是 False 就是查不出狀態。"""
    return _k32.WaitForSingleObject(h, 0) == _WAIT_TIMEOUT


def _held_image(h) -> str:
    """握住的行程的執行檔完整路徑；讀不到回空字串。"""
    size = wt.DWORD(32768)
    buf = ctypes.create_unicode_buffer(size.value)
    if _k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
        return buf.value
    return ""


def _close_launched(pid, pilot, root) -> bool:
    """bridge 回應之後的檢查失敗時：溫和關閉這次啟動的那一個 PID。其他 PID 一律不碰。回 True＝行程真的結束了。

    先握住那個行程的 handle，一直握到最後，PID 不會被重用。已經結束就算關掉了。執行檔不是正好
    <root>\\tools\\bin\\Capture.exe（與 _is_root_exe 同一個標準）就不送任何關閉、算沒關掉。符合才照舊呼叫
    close_capture（只送 WM_CLOSE、有時間上限）。結束與否只看這裡握住的 handle。"""
    h, err = _open_process_hold(pid)
    if not h:
        # 開不了：PID 已經不存在（行程結束、handle 也都關了）才算關掉；拒絕存取等其他原因一律算沒關掉
        return err == _ERROR_INVALID_PARAMETER
    try:
        if _held_exited(h):
            return True
        image = _held_image(h)
        if not image:
            # 讀不到執行檔路徑：可能剛好在這之間結束了，再看一次 handle；還在跑就不送關閉、算沒關掉
            return _held_exited(h)
        if not _is_root_exe(image, root):
            return False
        try:
            close_capture(pid, pilot)
        except (BridgeError, OSError):
            pass
        return _held_exited(h)
    finally:
        _k32.CloseHandle(h)


def _close_launched_note(pid, pilot, root) -> str:
    """關閉這次啟動的 Capture，回傳附在錯誤訊息後面的一行說明。Ctrl+C 照樣往外拋。"""
    if _close_launched(pid, pilot, root):
        return f"已關閉本次啟動的 Capture（PID {pid}）。"
    return (f"⚠ 本次啟動的 Capture（PID {pid}）沒有關掉，127.0.0.1:{BRIDGE_PORT} 可能還開著。"
            "下次執行之前，請先關掉這個 Capture。")


def _ensure_capture_ephemeral(project_type, wait_s, root):
    """prune --ephemeral 的啟動（第一次與 --save 重開都走這裡）：完整的入口檢查（含 PortTaken）→ 殘留清理 → 移除舊的常駐 shim →
    安裝並核對 payload → 新建一次性檔 → 啟動 root\\tools\\bin\\Capture.exe → bridge 回應後立刻刪一次性檔 →
    _bind_peer → listener 必須正好是 127.0.0.1:9925 → 讀回 once 的值 → 重新 source 本工具的 payload → version 是 v2。
    不接上已經在跑的 Capture，不呼叫 _install_new。一次性檔在 finally 一律再刪一次。
    bridge 回應之後的檢查失敗時，清理之後溫和關閉這次啟動的那個 PID，結果附在原本的錯誤訊息後面。
    bridge 一直沒回應（例如授權對話框）與中斷（Ctrl+C）不關，照舊。"""
    _forget_launched()
    full = _precheck_ephemeral(root, True)
    autoload = os.path.join(full, AUTOLOAD_REL)
    want_exe = os.path.join(full, "tools", "bin", "Capture.exe")
    _clean_stale_once(autoload)
    _remove_old_own_shim(full)
    _install_payload_only()
    nonce = _new_nonce()
    name = ONCE_PREFIX + nonce + ".tcl"
    if not _ONCE_NAME_RE.match(name):
        raise BridgeError(f"nonce 的格式不對：{nonce}")
    body = _once_body(name, _current_user_name(), _lad_for_tcl(), _now_unix() + ONCE_LIFETIME_S).encode("ascii")
    once = None
    warned = []
    pilot = None
    launched = 0
    answered = False
    try:
        once = _write_once_file(autoload, name, body)
        print(f"一次性 autoload 檔：{once}")
        print(f"啟動 Capture：{want_exe}")
        try:
            proc = subprocess.Popen([want_exe], close_fds=True)
        except OSError:
            raise BridgeError(_launch_fail_message(want_exe)) from None
        _note_launched(proc)
        launched = proc.pid
        deadline = time.time() + wait_s
        while time.time() < deadline:
            if pilot is None and launched in _root_capture_pids():
                pilot = DialogPilot(launched, project_type)
                pilot.start()
            if pilot is not None and bridge_alive():
                answered = True
                # bridge 回應之後立刻刪掉一次性檔，記下 page-tool 去刪時它還在不在
                present = _delete_once_quiet(once, warned)
                _bind_peer(launched, full, pilot)
                _check_listener(launched)
                state = tcl(ONCE_PROBE_SCRIPT, timeout=30)
                ver = _resource_own_payload()
                print(f"  once: present_at_delete={1 if present else 0} {state}"
                      f" listener={BRIDGE_HOST}:{BRIDGE_PORT} version={ver}")
                if f"once.nonce={nonce}" not in state:
                    print("  ⚠ 讀不到這次一次性檔的 nonce：它可能沒有被 Capture 載入（bridge 由別的 shim 載入）。")
                return launched, pilot
            time.sleep(2)
        raise BridgeError(f"Capture 啟動了，但 bridge 在 {wait_s:.0f} 秒內沒有回應")
    except KeyboardInterrupt:
        _clear_bound_peer()
        if pilot:
            pilot.stop(drain_s=0)
        raise
    except (BridgeError, CaptureError) as e:
        _clear_bound_peer()
        if pilot:
            pilot.stop(drain_s=0)
        if not answered or not launched:
            raise
        if once is not None:
            _delete_once_quiet(once, warned)
        note = _close_launched_note(launched, pilot, full)
        raise type(e)(f"{e}\n{note}") from e
    finally:
        if once is not None:
            _delete_once_quiet(once, warned)


def _ensure_bridge_ephemeral(project_type, root):
    """ensure_bridge 的 --ephemeral 版本。"""
    return _ensure_capture_ephemeral(project_type, 180.0, root)


# ---- Capture 端 Tcl ----
TCL_LIB = r"""
namespace eval ::pp {}

proc ::pp::session {} {
    if {![info exists ::DboSession_s_pDboSession]} { error "no Capture session global" }
    set lS $::DboSession_s_pDboSession
    catch {DboSession -this $lS}
    return $lS
}

# 指名取設計，不依賴 active design。頁面是 active MDI child 時 GetActiveDesign
# 回 NULL；崩潰後重開會非同步載回先前開過的設計，active 可能在開完目標檔之後
# 才飄到別份去，而 SaveDesign 照樣回 OK=1。pWant 給定時只照名字找，找不到就報錯。
proc ::pp::design {pSt {pWant ""}} {
    set lS [::pp::session]

    if {$pWant ne ""} {
        set lWant [string tolower [string map {\\ /} $pWant]]
        set lSeen {}
        if {![catch {set lIt [$lS NewDesignsIter $pSt]}]} {
            set lN 0
            while {[incr lN] <= 500} {
                set lD [$lIt NextDesign $pSt]
                if {$lD eq "NULL" || $lD eq ""} { break }
                set lNm [::pp::str $lD GetName]
                lappend lSeen $lNm
                if {[string tolower [string map {\\ /} $lNm]] eq $lWant} {
                    catch {delete_DboSessionDesignsIter $lIt}
                    return $lD
                }
            }
            catch {delete_DboSessionDesignsIter $lIt}
        }
        error "target design not open: $pWant (open designs: [join $lSeen {, }])"
    }

    if {![catch {set lD [$lS GetActiveDesign]}] && $lD ne "NULL" && $lD ne ""} { return $lD }
    if {![catch {set lD [GetActivePMDesign]}] && $lD ne "NULL" && $lD ne ""} { return $lD }
    set lFirst ""
    if {![catch {set lIt [$lS NewDesignsIter $pSt]}]} {
        set lN 0
        while {[incr lN] <= 200} {
            set lD [$lIt NextDesign $pSt]
            if {$lD eq "NULL" || $lD eq ""} { break }
            if {$lFirst eq ""} { set lFirst $lD }
        }
        catch {delete_DboSessionDesignsIter $lIt}
    }
    if {$lFirst ne ""} { return $lFirst }
    error "no design open"
}

# 字串 getter 寫進 buffer 再取出。不個別釋放，sDeleteCString 會讓之後的
# sReleaseAllCreatedPtrs double free；統一交給 ::pp::release。
proc ::pp::str {pObj pMethod} {
    set lB [DboTclHelper_sMakeCString]
    set lV ""
    catch { $pObj $pMethod $lB ; set lV [DboTclHelper_sGetConstCharPtr $lB] }
    return $lV
}
proc ::pp::release {} { catch {DboTclHelper_sReleaseAllCreatedPtrs} }

proc ::pp::isObj {pObj} { return [expr {$pObj ne "NULL" && $pObj ne ""}] }

# 取目標設計，DboState 用完就刪。
proc ::pp::target {pWant} {
    set lSt [DboState]
    set lCode [catch {::pp::design $lSt $pWant} lD]
    catch {$lSt -delete}
    if {$lCode} { return -code error $lD }
    return $lD
}

# schematic 與頁的名稱。讀不到或是空的就報錯，不回空字串：空字串比不中 pattern，
# 該保留的頁就會被列進刪除清單。
proc ::pp::name {pObj pWhat} {
    set lV ""
    if {[catch {
        set lB [DboTclHelper_sMakeCString]
        $pObj GetName $lB
        set lV [DboTclHelper_sGetConstCharPtr $lB]
    } lErr]} {
        error "讀不到${pWhat}的名稱（GetName: ${lErr}）-- 中止"
    }
    if {[string trim $lV] eq ""} {
        error "${pWhat}的名稱是空的（GetName 沒有寫入名稱）-- 中止"
    }
    return $lV
}

# iterator 往前一步。回傳物件；正常走完回空字串；其他情況報錯。
# 回 NULL 有兩種意思：走完了，或這一步失敗了。Capture 17.2 連正常走完都會寫 OK=0、
# Code=1022（訊息是 At normal end of iteration），所以要看代碼：
#   * OK=1，或 Code 是 1022  -> 正常走完
#   * 讀不到 Code            -> 改比對訊息裡的 ORDBDLL-1022 或 At normal end of iteration
#   * 其他代碼、OK 讀不到    -> 報錯
# 1022 只在 17.2 量過；別的版本若用別的代碼會在這裡報錯，不會拿半份清單去刪。
# 每個 iterator 都要用自己的 DboState，不然裡層留下的 1022 會蓋掉外層真正的失敗。
proc ::pp::advance {pIt pMethod pSt} {
    set lObj [$pIt $pMethod $pSt]
    if {[::pp::isObj $lObj]} { return $lObj }
    if {[catch {set lOk [$pSt OK]} lErr]} {
        error "$pMethod 回 NULL，但它的 DboState 讀不到 OK（${lErr}），無法確認是不是走完了 -- 中止"
    }
    if {$lOk == 1} { return "" }
    set lCode ""
    catch {set lCode [$pSt Code]}
    set lIsInt [string is integer -strict $lCode]
    if {$lIsInt && $lCode == 1022} { return "" }
    set lMsg ""
    catch {
        set lB [DboTclHelper_sMakeCString]
        $pSt Message $lB
        set lMsg [DboTclHelper_sGetConstCharPtr $lB]
    }
    if {!$lIsInt && ([string match "*ORDBDLL-1022*" $lMsg]
                     || [string match "*At normal end of iteration*" $lMsg])} {
        return ""
    }
    error "$pMethod 回 NULL，而它的 DboState 說這一步失敗（OK=$lOk Code=$lCode Message: ${lMsg}）-- 走訪不完整，中止"
}

proc ::pp::needIter {pIt pMethod} {
    if {![::pp::isObj $pIt]} { error "$pMethod 沒有回傳 iterator -- 中止" }
}

# 走訪每個 schematic 與每一頁，回傳 {schematic物件 頁物件 schematic名稱 頁名} 的清單。
# 走訪失敗、名稱讀不到、撞到次數上限都報錯。iterator 與 DboState 都剛好刪一次。
proc ::pp::pages {pDesign pGuard pCountVar} {
    upvar 1 $pCountVar lN
    set lOut {}
    set lVst [DboState]
    set lVit ""
    set lCode [catch {
        # 帶了 IterDefs_SCHEMATICS，清單裡就只該有 schematic，轉不出來是讀取失敗；
        # 沒帶時才會混進其他種類的 view，那些照樣略過。
        set lFiltered [info exists ::IterDefs_SCHEMATICS]
        if {$lFiltered} {
            set lVit [$pDesign NewViewsIter $lVst $::IterDefs_SCHEMATICS]
        } else {
            set lVit [$pDesign NewViewsIter $lVst]
        }
        ::pp::needIter $lVit NewViewsIter
        while {1} {
            if {[incr lN] > $pGuard} { error "guard limit hit -- scan incomplete" }
            set lV [::pp::advance $lVit NextView $lVst]
            if {$lV eq ""} { break }
            set lSch [DboViewToDboSchematic $lV]
            if {![::pp::isObj $lSch]} {
                if {!$lFiltered} { continue }
                error "DboViewToDboSchematic 沒有回傳 schematic，但這份清單只該有 schematic view -- 走訪不完整，中止"
            }
            set lSchName [::pp::name $lSch " schematic "]
            set lPst [DboState]
            set lPit ""
            set lInner [catch {
                set lPit [$lSch NewPagesIter $lPst]
                ::pp::needIter $lPit NewPagesIter
                while {1} {
                    if {[incr lN] > $pGuard} { error "guard limit hit -- scan incomplete" }
                    set lPg [::pp::advance $lPit NextPage $lPst]
                    if {$lPg eq ""} { break }
                    lappend lOut [list $lSch $lPg $lSchName [::pp::name $lPg " schematic ${lSchName} 其中一頁"]]
                }
            } lErr]
            if {[::pp::isObj $lPit]} { catch {delete_DboSchematicPagesIter $lPit} }
            catch {$lPst -delete}
            if {$lInner} { error $lErr }
        }
    } lErr]
    if {[::pp::isObj $lVit]} { catch {delete_DboLibViewsIter $lVit} }
    catch {$lVst -delete}
    if {$lCode} { return -code error $lErr }
    return $lOut
}

# 數一頁裡的零件或 wire。數不完就報錯，不回少算的數字。
proc ::pp::count {pPage pNew pNext pDelete pGuard pCountVar} {
    upvar 1 $pCountVar lN
    set lSt [DboState]
    set lIt ""
    set lHave 0
    set lCode [catch {
        set lIt [$pPage $pNew $lSt]
        ::pp::needIter $lIt $pNew
        while {1} {
            if {[incr lN] > $pGuard} { error "guard limit hit -- count incomplete" }
            if {[::pp::advance $lIt $pNext $lSt] eq ""} { break }
            incr lHave
        }
    } lErr]
    if {[::pp::isObj $lIt]} { catch {$pDelete $lIt} }
    catch {$lSt -delete}
    if {$lCode} { return -code error $lErr }
    return $lHave
}

# 每頁一行：schematic、頁名、零件數、wire 數、符不符合 pattern。只有完整的結果才回傳。
proc ::pp::scan {pPat pWithStats {pWant ""} {pGuard 2000000}} {
    set lSep "\x1f"
    set lOut {}
    set lCode [catch {
        set lN 0
        foreach lP [::pp::pages [::pp::target $pWant] $pGuard lN] {
            lassign $lP lSchH lPgH lSchN lPgN
            set lParts -1
            set lWires -1
            if {$pWithStats} {
                if {[catch {
                    set lParts [::pp::count $lPgH NewPartInstsIter NextPartInst delete_DboPagePartInstsIter $pGuard lN]
                    set lWires [::pp::count $lPgH NewWiresIter NextWire delete_DboPageWiresIter $pGuard lN]
                } lWhy]} {
                    error "頁 ${lPgN}（schematic ${lSchN}）：${lWhy}"
                }
            }
            lappend lOut "$lSchN$lSep$lPgN$lSep$lParts$lSep$lWires$lSep[regexp -- $pPat $lPgN]"
        }
    } lErr]
    ::pp::release
    if {$lCode} { return -code error $lErr }
    return [join $lOut "\n"]
}

proc ::pp::prune {pPat {pWant ""}} {
    set lSep "\x1f"
    if {[catch {set lVA [IsSchematicViewActive]} lErr]} {
        error "IsSchematicViewActive 查詢失敗（${lErr}），無法確認頁面視窗是否已關閉 -- 拒絕刪除"
    }
    if {$lVA ne "0"} {
        error "IsSchematicViewActive 回 '$lVA'，不是 0：有 schematic view 是作用中的，或無法確認 -- 拒絕刪除（對 view 開著的頁做 DeletePage 會讓 Capture 當掉）"
    }
    set lHits {}
    set lKeep 0
    set lCode [catch {
        set lN 0
        foreach lP [::pp::pages [::pp::target $pWant] 200000 lN] {
            if {[regexp -- $pPat [lindex $lP 3]]} { incr lKeep } else { lappend lHits $lP }
        }
    } lErr]
    if {$lCode} { ::pp::release ; return -code error $lErr }
    if {$lKeep == 0} {
        ::pp::release
        error "pattern '$pPat' 一頁都沒比中 -- 拒絕刪除（否則整份設計會被清空）"
    }
    # 分兩趟，iterator 關掉之後才動手刪，不邊走邊刪。
    # DeletePage 的結果讀不到不算成功：不知道刪了沒有。
    set lOk 0
    set lFail 0
    set lMsg {}
    set lMarkOn {}
    foreach lT $lHits {
        lassign $lT lSchH lPgH lSchN lPgN
        set lWhy ""
        if {[catch {set lR [$lSchH DeletePage $lPgH]} lE]} {
            set lWhy "DeletePage: $lE"
        } elseif {[catch {set lS [$lR OK]} lE]} {
            set lWhy "DeletePage 的 DboState 讀不到（${lE}）"
        } elseif {$lS ne "1"} {
            set lWhy "DboState OK=$lS"
        }
        if {$lWhy ne ""} {
            incr lFail
            lappend lMsg "FAILED ${lPgN}: $lWhy"
            continue
        }
        incr lOk
        if {[lsearch -exact $lMarkOn $lSchH] < 0} { lappend lMarkOn $lSchH }
    }
    # 只標記真的刪過頁的 schematic
    foreach lS $lMarkOn { catch {$lS MarkModified} }
    ::pp::release
    return "$lOk$lSep$lFail$lSep[join $lMsg { | }]"
}

proc ::pp::save {{pWant ""}} {
    set lS  [::pp::session]
    set lSt [DboState]
    set lD  [::pp::design $lSt $pWant]
    set lK1 "?" ; set lK2 "?"
    if {[catch {set lR1 [$lS MarkAllLibForSave $lD]} e1]} { set lK1 "ERR:$e1" } else { catch {set lK1 [$lR1 OK]} }
    if {[catch {set lR2 [$lS SaveDesign $lD]} e2]}         { set lK2 "ERR:$e2" } else { catch {set lK2 [$lR2 OK]} }
    catch {$lSt -delete}
    ::pp::release
    return "$lK1\x1f$lK2"
}

proc ::pp::whichdesign {} {
    set lSt [DboState]
    set lN ""
    catch { set lN [::pp::str [::pp::design $lSt] GetName] }
    catch {$lSt -delete}
    ::pp::release
    return $lN
}
"""


# ---- 高階 API ----
class Page:
    __slots__ = ("schematic", "name", "parts", "wires", "keep")

    def __init__(self, line):
        f = line.split(US)
        self.schematic, self.name = f[0], f[1]
        self.parts, self.wires = int(f[2]), int(f[3])
        self.keep = f[4] == "1"

    def __repr__(self):
        return (f"Page({self.name!r}, parts={self.parts}, wires={self.wires}, "
                f"keep={self.keep})")


class PruneReport:
    def __init__(self):
        self.deleted = 0
        self.failed = 0
        self.messages = ""
        self.kept: list = []
        self.dropped: list = []
        self.saved = False
        self.verified = False
        # True＝已存檔，但 Capture 沒關掉（或無法確認它結束了、無法確認 bridge 屬於它），所以沒有從磁碟驗收
        self.verify_skipped = False
        self.backup = ""
        self.closed = False
        self.capture_exe = ""
        self.netlist = None       # None＝沒要求；否則是 NetlistReport

    def __repr__(self):
        nl = "None" if self.netlist is None else f"ok={self.netlist.ok}"
        return (f"PruneReport(deleted={self.deleted}, failed={self.failed}, "
                f"saved={self.saved}, verified={self.verified}, "
                f"closed={self.closed}, netlist={nl})")


class NetlistReport:
    """netlist() 的結果。pstswp 一旦啟動就一定回這個，成敗看 ok。"""

    def __init__(self):
        self.ok = False
        self.out_dir = ""
        self.files: list = []
        self.log = ""
        self.exit_code = None
        self.errors = ""
        self.error_count = 0
        self.warnings = 0
        self.dialogs: list = []
        self.timed_out = False
        self.pstswp = ""
        self.cfg = ""
        self.seconds = 0.0
        self.dsn_untouched = True

    def __repr__(self):
        return (f"NetlistReport(ok={self.ok}, exit_code={self.exit_code}, "
                f"errors={self.error_count}, warnings={self.warnings}, "
                f"timed_out={self.timed_out})")


def _signed32(v):
    """Windows 的行程結束碼是 unsigned DWORD；把 0xFFFFFFFF 這種值折回熟悉的 -1。"""
    if v is None:
        return None
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


_NETLIST_DAT_NAMES = ("pstchip.dat", "pstxnet.dat", "pstxprt.dat")


def _file_snapshot(path):
    """單一檔案的 (mtime_ns, size)，檔案還不存在（或讀不到）就回 None。

    .dat 跟 netlist.log 的「這是不是這次執行寫的」判斷都靠這個：跟本機時鐘無關，
    只比執行前後有沒有變，網路磁碟的時鐘偏差不會誤判。
    """
    try:
        st = os.stat(path)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _dat_snapshot(out_dir):
    """啟動 pstswp 前，記下三個 .dat 現有的快照。"""
    return {name: _file_snapshot(os.path.join(out_dir, name)) for name in _NETLIST_DAT_NAMES}


def _decode_log(b: bytes) -> str:
    """netlist.log 是 pstswp 自己寫的，UTF-8 解不動就退回 Windows 系統內碼。"""
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("mbcs", errors="replace")


def _format_err_lines(err_lines: list) -> str:
    """把 ERROR( 行組成給人看的錯誤內容：10 行以內整段附上，超過就留前 10 行加一行
    「共 N 條」的摘要，再把最後一條原樣帶出來——pstswp 的中止總結
    （ORCAP-36018: Aborting Netlisting...）就在最後一行，不帶出來的話，只看得到
    一堆重複的個別錯誤，看不到「已經放棄」。
    """
    shown = err_lines[:10]
    if len(err_lines) > 10:
        shown = shown + [f"…（共 {len(err_lines)} 條 ERROR，最後一條：）", err_lines[-1]]
    return "\n".join(shown)


def _dat_check(out_dir, snap):
    """三個 .dat 的判定：存在、非空、FILE_TYPE 開頭，而且相對快照是新寫的。

    回傳 (ok, files, problems)；files 一律是三個路徑（不管存不存在），problems 是
    每個沒過的原因，供失敗時回報用。
    """
    files, problems = [], []
    for name in _NETLIST_DAT_NAMES:
        p = os.path.join(out_dir, name)
        files.append(p)
        try:
            st = os.stat(p)
        except OSError:
            problems.append(f"{name}: 不存在")
            continue
        if st.st_size == 0:
            problems.append(f"{name}: 是空檔")
            continue
        try:
            with open(p, "rb") as f:
                first = f.readline()
        except OSError as e:
            problems.append(f"{name}: 讀取失敗 {e}")
            continue
        if not first.startswith(b"FILE_TYPE"):
            problems.append(f"{name}: 第一行不是 FILE_TYPE")
            continue
        if snap.get(name) == (st.st_mtime_ns, st.st_size):
            problems.append(f"{name}: 沒有被寫入（跟執行前一模一樣）")
    return (not problems), files, problems


def netlist(dsn: str, out_dir: str | None = None, cfg: str | None = None,
            root: str | None = None, timeout: float = 600.0, verbose: bool = True,
            _pstswp_argv0: list | None = None) -> NetlistReport:
    """在暫存複本上跑 pstswp，產生 Allegro netlist；不碰 Capture、不碰使用者的 DSN。

    無法啟動（root 解析不到、pstswp.exe 或 cfg 檔不存在、建資料夾／複製暫存檔時的
    OSError）一律拋 BridgeError，而且發生在啟動任何行程之前。pstswp 一旦啟動，一律
    回 NetlistReport，成敗看 .ok；除了 KeyboardInterrupt，其他例外（含 pstswp 本身
    的失敗、逾時）都收進報表，不往外拋。

    _pstswp_argv0 是測試用的私有注入點：給一個 argv 前綴（例如
    [sys.executable, "fake_pstswp.py"]）取代真正的 pstswp.exe 路徑，其餘參數不變。
    """
    def out(m=""):
        if verbose:
            print(m, flush=True)

    dsn = os.path.abspath(dsn)
    root = _resolve_netlist_root(root)
    pstswp = os.path.join(root, "tools", "bin", "pstswp.exe")
    if not os.path.isfile(pstswp):
        raise BridgeError(f"找不到 pstswp.exe：{pstswp}")
    if cfg is None:
        cfg = os.path.join(root, "tools", "capture", "allegro.cfg")
    cfg = os.path.abspath(cfg)
    if not os.path.isfile(cfg):
        raise BridgeError(f"找不到 cfg 檔：{cfg}")

    out_dir = os.path.abspath(out_dir) if out_dir else os.path.join(os.path.dirname(dsn), "allegro")
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError as e:
        raise BridgeError(f"無法建立輸出資料夾 {out_dir}：{e}") from e

    try:
        src_md5 = _md5(dsn)
    except OSError as e:
        raise BridgeError(f"讀取來源 DSN 失敗：{e}") from e
    try:
        tmp = tempfile.mkdtemp(prefix="orcad_page_tool_netlist_")
    except OSError as e:
        raise BridgeError(f"無法建立暫存資料夾：{e}") from e

    try:
        copy = os.path.join(tmp, os.path.basename(dsn))
        try:
            shutil.copy2(dsn, copy)
        except OSError as e:
            raise BridgeError(f"複製 DSN 到暫存資料夾失敗：{e}") from e
        if _md5(copy) != src_md5:
            raise BridgeError("複製後 md5 不符，中止")

        # ---- 這一行之後 pstswp 隨時可能已經啟動：任何失敗都收進 NetlistReport，
        # ---- 不再往外拋（KeyboardInterrupt 除外，清理完照樣往外傳）。
        rep = NetlistReport()
        rep.pstswp, rep.cfg, rep.out_dir = pstswp, cfg, out_dir
        proc = None
        pilot = None
        try:
            snap = _dat_snapshot(out_dir)
            log_path = os.path.join(out_dir, "netlist.log")
            log_snap = _file_snapshot(log_path)
            argv0 = _pstswp_argv0 if _pstswp_argv0 is not None else [pstswp]
            argv = argv0 + ["-pst", "-d", copy, "-n", out_dir, "-c", cfg,
                            "-v", "3", "-l", "254", "-s", "", "-j", "PCB Footprint",
                            "-hpath", "HPathForCollision"]
            stdout_path = os.path.join(tmp, "pstswp_stdout.log")
            stderr_path = os.path.join(tmp, "pstswp_stderr.log")
            t0 = time.time()
            out(f"執行 pstswp -> {out_dir}")
            with open(stdout_path, "wb") as fo, open(stderr_path, "wb") as fe:
                proc = subprocess.Popen(argv, cwd=tmp, stdin=subprocess.DEVNULL,
                                         stdout=fo, stderr=fe, close_fds=True)
                pilot = DialogPilot(proc.pid, "cancel")
                pilot.start()
                deadline = t0 + timeout
                rc = None
                while True:
                    rc = proc.poll()
                    if rc is not None:
                        break
                    if time.time() >= deadline:
                        rep.timed_out = True
                        break
                    time.sleep(0.5)
            rep.seconds = time.time() - t0

            if rep.timed_out:
                rep.errors = f"逾時（{timeout:.0f} 秒），已終止該行程。"
            else:
                rep.exit_code = _signed32(rc)
                try:
                    with open(stderr_path, "rb") as f:
                        stderr_bytes = f.read()
                except OSError:
                    stderr_bytes = b""
                try:
                    with open(stdout_path, "rb") as f:
                        stdout_bytes = f.read()
                except OSError:
                    stdout_bytes = b""

                rep.log = log_path
                # 這次執行前後 netlist.log 的快照沒變，代表它是上一輪留下來的舊檔
                # （ORCAP-36019：log 檔打不開，pstswp 完全沒寫新的）。拿舊檔的
                # ERROR/WARNING 當成這次的診斷會誤導人，一律當作沒有 log 可用。
                cur_log_snap = _file_snapshot(log_path)
                log_fresh = cur_log_snap is not None and cur_log_snap != log_snap
                stale_note = None
                log_text = ""
                if log_fresh:
                    try:
                        with open(log_path, "rb") as f:
                            log_text = _decode_log(f.read())
                    except OSError:
                        log_fresh = False
                if not log_fresh and cur_log_snap is not None:
                    stale_note = "netlist.log 不是這次執行寫的（沿用舊檔），已忽略"

                err_lines = [l for l in log_text.splitlines() if "ERROR(" in l] if log_fresh else []
                rep.error_count = len(err_lines)
                rep.warnings = (sum(1 for l in log_text.splitlines() if "WARNING(" in l)
                                if log_fresh else 0)
                dat_ok, rep.files, dat_problems = _dat_check(out_dir, snap)
                notices = list(pilot.notices)
                rep.dialogs = notices

                rep.ok = (rep.exit_code == 0 and dat_ok and not err_lines and not notices)
                if not rep.ok:
                    # notices（被按掉的對話框）優先：那才是真正的失敗原因，log 裡的
                    # ERROR（如果是這次寫的）接在後面補充，不是反過來。
                    if notices:
                        parts = list(notices)
                        if err_lines:
                            parts.append(_format_err_lines(err_lines))
                        rep.errors = "\n".join(parts)
                    elif err_lines:
                        rep.errors = _format_err_lines(err_lines)
                    elif dat_problems:
                        rep.errors = "; ".join(dat_problems)
                    else:
                        text = (_decode_log(stderr_bytes).strip() or
                                _decode_log(stdout_bytes).strip())
                        rep.errors = text or f"exit code {rep.exit_code}"
                    if stale_note:
                        rep.errors = f"{rep.errors}\n{stale_note}" if rep.errors else stale_note
        except KeyboardInterrupt:
            raise
        except Exception as e:
            rep.ok = False
            rep.errors = str(e)
        finally:
            if proc is not None and proc.poll() is None:
                try:
                    proc.kill()
                    proc.wait(timeout=10)
                except Exception:
                    pass
            if pilot is not None:
                pilot.stop(drain_s=0)   # 這裡是測試／逾時的清理路徑，不多等
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    rep.dsn_untouched = os.path.isfile(dsn) and _md5(dsn) == src_md5
    out(f"pstswp 結束：exit={rep.exit_code}  timeout={rep.timed_out}  "
        f"ok={rep.ok}  耗時 {rep.seconds:.1f}s")
    return rep


def _md5(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def _push_lib():
    tcl(TCL_LIB, timeout=60)


def _fwd(p):
    """路徑轉正斜線。Tcl 的 {} 裡反斜線是字面值，但大括號會壞掉，含大括號的路徑直接拒絕。"""
    q = os.path.abspath(p).replace("\\", "/")
    if "{" in q or "}" in q:
        raise BridgeError(f"路徑含有大括號，無法安全地傳進 Tcl：{p}")
    return q


def _open(dsn, timeout=300.0):
    # 跟其他送進 Tcl 的路徑一樣過 _fwd 的大括號檢查。呼叫端（scan／_prune_impl）
    # 在碰 bridge 之前就已經檢查過，這裡是第二道，不靠呼叫端記得做。
    tcl("Open {%s}" % _fwd(dsn), timeout=timeout)


def _scan(pattern, with_stats, want="", timeout=900.0):
    _check_pattern(pattern)              # 第二道，不靠呼叫端記得做
    raw = tcl("::pp::scan {%s} %d {%s}" % (pattern, 1 if with_stats else 0, want.replace("\\", "/")),
              timeout=timeout)
    try:
        pages = [Page(l) for l in raw.split("\n") if l.strip()]
    except (IndexError, ValueError):
        raise BridgeError("掃描的結果讀不懂，中止。") from None
    for p in pages:
        if not p.schematic.strip() or not p.name.strip():
            raise BridgeError("掃描的結果裡有 schematic 或頁的名稱是空的，中止。")
        if with_stats and (p.parts < 0 or p.wires < 0):
            raise BridgeError(f"讀不到頁 {p.name} 的零件數或 wire 數，中止。")
    return pages


def _delete_pages(pattern, want, timeout=1800.0) -> str:
    """送出刪頁，回傳 ::pp::prune 的原始回應。"""
    _check_pattern(pattern)              # 第二道，不靠呼叫端記得做
    return tcl("::pp::prune {%s} {%s}" % (pattern, want), timeout=timeout)


def _pattern_required_message() -> str:
    return ("必須指定要保留哪些頁的 pattern（Tcl regexp，CLI 用 --pattern），沒有預設值，也不接受空字串；"
            "例如 ^KEEP_ 只保留頁名以 KEEP_ 開頭的頁。")


def _require_pattern(pattern) -> None:
    """pattern 必填：沒有預設值，None 或空字串在任何備份與 bridge 呼叫之前拋 BridgeError（結束碼 2）。"""
    if not pattern:
        raise BridgeError(_pattern_required_message())


def _pattern_problem(pattern):
    """pattern 會被包進 Tcl 的 {…} 送出。依 Tcl 自己的規則檢查：反斜線跳脫下一個字元、
    其餘的大括號必須成對、最後不能留下一個跳脫到結尾大括號的反斜線。控制字元與落單的 surrogate
    也拒絕。{2} 這類量詞照常可用。回傳錯誤原因，合法時回 None。與 VB 版 PatternProblem 相同。"""
    if pattern is None:
        return "pattern 是空的"
    for c in pattern:
        o = ord(c)
        if o < 0x20 or 0x7F <= o <= 0x9F:
            return "pattern 含有控制字元"
        if 0xD800 <= o <= 0xDFFF:
            return "pattern 含有落單的 surrogate"
    depth = i = 0
    while i < len(pattern):
        c = pattern[i]
        if c == "\\":
            if i + 1 >= len(pattern):
                return "pattern 結尾有奇數個反斜線"
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth < 0:
                return "pattern 的大括號不成對（多了 }）"
        i += 1
    if depth:
        return "pattern 的大括號不成對（少了 }）"
    return None


def _check_pattern(pattern) -> None:
    why = _pattern_problem(pattern)
    if why is not None:
        raise BridgeError(f"{why}，無法安全地傳進 Tcl：{pattern}")


def scan(dsn: str, pattern: str, with_stats: bool = True,
         project_type: str = "cancel", keep_open: bool = True, root: str | None = None,
         ephemeral: bool = False) -> list:
    """開啟設計並回傳每頁的 Page，唯讀。

    pattern 必填（保留哪些頁的 Tcl regexp），沒有預設值；None 或空字串拋 BridgeError。

    project_type 預設 "cancel"。對沒有 .opj 的設計按 Schematic + OK 會在使用者的
    資料夾建立一個 .opj，違背唯讀與 dry run 的承諾；要建專案請明確傳 "schematic"。

    root（1.2.0）給定時只用那一套 Cadence 的 Capture；root 不合格時在任何 bridge
    呼叫之前拋 BridgeError。

    ephemeral（1.3.0）為真時一定要給 root：不放常駐 shim，只為這次啟動的 Capture 寫一次性
    autoload 檔，用完即刪；已經有 Capture 在跑就拋 BridgeError，不接上。
    """
    _require_pattern(pattern)
    dsn = os.path.abspath(dsn)
    # 路徑含 { 或 } 會在 `Open {…}` 裡變成 Tcl 注入，一定要在任何 bridge 呼叫
    # （連 ensure_bridge 的自動安裝與啟動 Capture 都算）之前擋下。
    want = _fwd(dsn)
    _check_pattern(pattern)              # 一樣會被包進 Tcl 的 {…}，也在碰任何東西之前擋下
    if ephemeral and root is None:
        raise BridgeError(_ephemeral_needs_root_message())
    if root is None:
        _clear_bound_peer()
        pid, pilot = ensure_bridge(project_type)
    elif ephemeral:
        # --ephemeral：它自己的入口檢查（只讀不寫）在任何寫入、啟動之前做完
        root = _precheck_ephemeral(root, False)
        pid, pilot = _ensure_bridge_ephemeral(project_type, root)
    else:
        # --root：ROOT、執行中的 Capture 與 shim 的檢查在任何安裝、啟動之前做完
        root = _precheck_root(root)
        pid, pilot = ensure_bridge(project_type, root=root)
    try:
        _push_lib()
        _open(dsn)
        return _scan(pattern, with_stats, want=want)
    finally:
        if root is not None:
            _clear_bound_peer()
        if pilot:
            pilot.stop()
        if not keep_open:
            close_capture(pid, pilot)


def _bridge_owner() -> int:
    """現在持有 bridge 的 Capture 的 PID，查不出來回 0。--root 與 --ephemeral 已經綁定對端（每一次送出指令
    之前都確認過），直接用綁定的結果，不另外再查一次。"""
    return _bound_peer_pid or bridge_pid()


def _verify_unowned_message(pid, owner) -> str:
    return (f"⚠ 已存檔，尚未從磁碟驗收：無法確認 bridge（127.0.0.1:{BRIDGE_PORT}）屬於這次的 Capture，所以不關閉任何 Capture。\n"
            f"  這次的 Capture ：PID {pid}\n"
            "  bridge 的持有者：" + (f"PID {owner}" if owner else "查不到") + "\n"
            "  也沒有清鎖檔、沒有重開驗收。請先處理 Capture 裡還沒存檔的設計、自己關掉它，\n"
            "  再用同一個 pattern 跑一次 dry run，確認磁碟上的頁是對的。")


def _verify_skipped_message(pid) -> str:
    return (f"⚠ 已存檔，尚未從磁碟驗收：Capture（PID {pid}）沒有關掉，或無法確認它已經結束。\n"
            "  所以沒有清鎖檔，也沒有重開驗收；本工具不會再對它送關閉。\n"
            "  它可能還有其他設計沒存檔：請先處理那些設計、自己關掉 Capture，\n"
            "  再用同一個 pattern 跑一次 dry run，確認磁碟上的頁是對的。")


def _duplicate_kept_pages(kept) -> list:
    """要保留的頁裡，在同一個 schematic 頁名重複的那些：["SCH1 / PAGE1（重複 2 次）", ...]。"""
    n = {}
    for p in kept:
        k = (p.schematic, p.name)
        n[k] = n.get(k, 0) + 1
    return [f"{k[0]} / {k[1]}（重複 {n[k]} 次）" for k in sorted(n) if n[k] > 1]


def _duplicate_pages_message(dup) -> str:
    return ("要保留的頁在同一個 schematic 裡頁名重複，刪除之後無法逐頁核對 —— 中止，沒有刪除任何頁：\n  "
            + "\n  ".join(dup))


def _memory_changed(dsn) -> str:
    """刪頁指令送出之後、存檔指令送出之前才失敗時，每一種訊息都要帶的提醒。沒有 --keep-open 時，這段文字印出來
    之前本工具已經要求關閉過一次 Capture，所以「已經要求關閉」與「還開著」兩種情況都要說得通。"""
    return ("這一份設計在 Capture 的記憶體裡可能已經少了一些頁，不要存檔。這個檔案在磁碟上沒有受影響：\n"
            f"  {dsn}\n"
            "Capture 還開著的話，不論現在或之後關閉，問到要不要儲存這一份就選否；這一份在執行之前還沒存檔的修改也會一起放棄。\n"
            "同一個 Capture 裡的其他設計照你自己的需要存檔，不要跟著選否；分不出問的是哪一份就先按取消，把其他設計存好再關。\n"
            "再執行一次之前，要先關掉這個 Capture（這一份不存檔）；不然下一次會把已經少了頁的內容當成原本的設計，驗收照樣會通過。")


def _disk_note(backup) -> str:
    """存檔指令送出之後才失敗時，每一種訊息都要帶的提醒：磁碟可能已經改寫，備份在哪裡。"""
    return ("磁碟上的檔案可能已經被改寫，"
            + (f"請先跟備份比對：{backup}" if backup else
               "但這次沒有做備份（--no-backup），沒有檔案可以比對。"))


class _PruneInterrupted(KeyboardInterrupt):
    """刪頁或存檔指令可能已經送出之後才按的 Ctrl+C，訊息說明設計現在的狀態。照樣是 KeyboardInterrupt。"""


class _PruneProgress:
    """刪頁流程走到哪裡，給中斷時的說明用。at：None＝沒有要提醒的，"delete"＝刪頁指令可能已經送出、還沒有存檔，
    "save"＝存檔指令可能已經送出、還沒確認存好。error 是已經組好的錯誤訊息，收尾時被中斷才不會不見。"""

    def __init__(self):
        self.at = self.error = self.dsn = self.backup = None

    def note(self):
        if self.at is None:
            return None
        if self.error is not None:
            return f"中斷之前已經發生錯誤：{self.error}"
        if self.at == "save":
            return f"存檔指令可能已經送出。{_disk_note(self.backup)}"
        return f"還沒有送出存檔指令。\n{_memory_changed(self.dsn)}"


def _prune_impl(dsn: str, pattern: str, save: bool = False,
                 backup: bool = True, project_type: str = "schematic",
                 verbose: bool = True, keep_open: bool = False,
                 root: str | None = None, ephemeral: bool = False) -> PruneReport:
    """刪除頁名「不」符合 pattern 的頁。save=False 時只改記憶體，不寫回磁碟。

    這是 prune() 的本體；公開的 prune() 只是在這個函式跑完之後，依存檔與重開驗收的結果決定要不要接著跑
    netlist。流程在 _prune_flow，這裡只處理 Ctrl+C：收尾做完（或收尾時又被中斷）之後，把設計現在的狀態放進
    例外的訊息。"""
    progress = _PruneProgress()
    try:
        return _prune_flow(progress, dsn, pattern, save, backup, project_type, verbose, keep_open, root, ephemeral)
    except KeyboardInterrupt as e:
        note = progress.note()
        if note is None:
            raise
        raise _PruneInterrupted(note) from e


def _prune_flow(progress: _PruneProgress, dsn: str, pattern: str, save: bool, backup: bool, project_type: str,
                verbose: bool, keep_open: bool, root: str | None, ephemeral: bool) -> PruneReport:
    # pattern 必填：沒給或空字串不留備份檔、不裝 shim、不啟動 Capture。
    _require_pattern(pattern)
    dsn = progress.dsn = os.path.abspath(dsn)
    # 大括號檢查放在最前面：被拒絕的路徑不留備份檔、不裝 shim、不啟動 Capture。
    want = _fwd(dsn)
    _check_pattern(pattern)              # 一樣會被包進 Tcl 的 {…}，也在碰任何東西之前擋下
    # --root：ROOT 的檢查也放在備份之前，無效的 ROOT 不留備份、不裝 shim、不啟動 Capture
    # --ephemeral（1.3.0）：一樣在備份之前做完它自己的入口檢查（只讀不寫）
    if ephemeral and root is None:
        raise BridgeError(_ephemeral_needs_root_message())
    if root is not None:
        root = _precheck_ephemeral(root, False) if ephemeral else _precheck_root(root)
    else:
        _clear_bound_peer()
    rep = PruneReport()

    def out(m=""):
        if verbose:
            print(m, flush=True)

    if backup:
        stamp = time.strftime("%Y%m%d_%H%M%S")
        rep.backup = f"{os.path.splitext(dsn)[0]}_backup_{stamp}.DSN"
        shutil.copy2(dsn, rep.backup)
        if _md5(dsn) != _md5(rep.backup):
            raise BridgeError("備份 md5 不符，中止")
        progress.backup = rep.backup
        out(f"備份 -> {rep.backup}  md5 {_md5(dsn)} ✓")

    _forget_launched()
    if root is None:
        pid, pilot = ensure_bridge(project_type)
    elif ephemeral:
        pid, pilot = _ensure_bridge_ephemeral(project_type, root)
    else:
        pid, pilot = ensure_bridge(project_type, root=root)
    rep.capture_exe = process_exe(pid)
    pilots = []
    new_locks = []                           # 開啟設計之前不存在的鎖檔，之後才准清
    close_sent = False
    try:
        _push_lib()
        new_locks = [p for p in _lock_files(dsn) if _reparse_state(p) == 0]
        _open(dsn)
        opened = tcl("::pp::whichdesign", timeout=60)
        if os.path.normcase(os.path.abspath(opened)) != os.path.normcase(dsn):
            raise BridgeError(f"開起來的設計不是目標檔：{opened}")

        closed, left = close_page_windows(pid)
        if left:
            raise BridgeError(f"有 {len(left)} 個頁面視窗關不掉 —— 中止"
                              "（刪除 view 還開著的頁會讓 Capture 當掉）")
        out(f"頁面視窗：關閉 {closed} 個，確認全部關完 ✓")

        before =_scan(pattern, with_stats=True, want=want)
        rep.kept = [p for p in before if p.keep]
        rep.dropped = [p for p in before if not p.keep]
        out(f"共 {len(before)} 頁：保留 {len(rep.kept)}、刪除 {len(rep.dropped)}")
        if not rep.kept:
            raise BridgeError(f"pattern {pattern!r} 一頁都沒比中 —— 中止")
        if not rep.dropped:
            out("沒有需要刪除的頁。")
            return rep
        dup = _duplicate_kept_pages(rep.kept)
        if dup:
            raise BridgeError(_duplicate_pages_message(dup))

        _check_pattern(pattern)              # 不合格就在這裡中止，這時還沒有送出刪頁
        # 從這裡到存檔之前，任何失敗都代表記憶體裡可能已經少了頁，訊息都要帶同一段提醒
        progress.at = "delete"
        answered = crashed = False
        try:
            res = _delete_pages(pattern, want).split(US)
            answered = True
            try:
                rep.deleted, rep.failed = int(res[0]), int(res[1])
            except (IndexError, ValueError):
                raise BridgeError("刪頁的結果讀不懂，未存檔。") from None
            rep.messages = res[2] if len(res) > 2 else ""
            out(f"刪除 {rep.deleted} 頁，失敗 {rep.failed}")
            if rep.failed:
                raise BridgeError(f"有頁面刪除失敗，未存檔：{rep.messages}")
            if pid not in capture_pids():
                crashed = True
                raise BridgeError("Capture 在刪除後崩潰。因為沒有存檔，磁碟上的設計沒有受影響。")

            after = _scan(pattern, with_stats=True, want=want)
            if not _same(rep.kept, after, out):
                raise BridgeError("驗收失敗 —— 未存檔。")
            out("記憶體中驗收 PASS")

            if not save:
                progress.at = None               # 驗收過了，要不要存檔由使用者決定，中斷時不必叫他不要存
                out("未存檔。滿意就在 Capture 按 File > Save；不滿意關掉不存即可。\n"
                    "沒有加 --keep-open 時，接著會要求關閉 Capture；跳出要不要存檔的問句時，由你決定。")
                return rep

            # 存檔前再確認 active design 還是目標檔。Capture 可以同時開好幾份設計，
            # 對話框被重複按過之後 active 就飄走了，SaveDesign 照樣回 OK=1。
            now_open = tcl("::pp::whichdesign", timeout=60)
            if os.path.normcase(os.path.abspath(now_open)) != os.path.normcase(dsn):
                raise BridgeError(
                    f"存檔前檢查失敗：目前的 active design 是\n  {now_open}\n"
                    f"不是要處理的\n  {dsn}\n"
                    "拒絕存檔（會存到錯的設計上）。")

            try:
                before_md5 = _md5(dsn)
            except OSError as e:
                raise BridgeError(f"存檔之前讀不到磁碟上的檔案，未存檔：{e}") from e
        except (BridgeError, CaptureError) as e:
            if isinstance(e, _NotSentError) and not answered:
                progress.at = None           # 刪頁指令確定沒有送出，設計沒有被動到
                raise
            if crashed:                      # 行程已經不在，沒有東西要關
                raise
            raise type(e)(f"{e}\n{_memory_changed(dsn)}") from e

        # 從送出這一個指令開始，失敗都不代表沒有存檔：Capture 可能已經寫了，只是沒有回覆
        progress.at = "save"
        try:
            kk = tcl("::pp::save {%s}" % want, timeout=1800).split(US)
        except _NotSentError as e:
            raise BridgeError(f"存檔指令沒有送出：{e}\n{_memory_changed(dsn)}") from e
        except (BridgeError, CaptureError) as e:
            raise type(e)(f"存檔指令送出後失敗：{e}\n{_disk_note(rep.backup)}") from None
        if len(kk) != 2:
            raise BridgeError(f"存檔的結果讀不懂（預期 2 個欄位，實際 {len(kk)} 個）。\n{_disk_note(rep.backup)}")
        k1, k2 = kk
        if k1 != "1" or k2 != "1":
            raise BridgeError(f"存檔沒有回報成功：MarkAllLibForSave={k1} SaveDesign={k2}\n{_disk_note(rep.backup)}")

        # 回報 OK 不是證據，磁碟檔真的變了才是
        try:
            after_md5 = _md5(dsn)
            size = os.path.getsize(dsn)
        except OSError as e:
            raise BridgeError(f"存檔之後讀不到磁碟上的檔案：{e}\n{_disk_note(rep.backup)}") from None
        if after_md5 == before_md5:
            raise BridgeError(
                "SaveDesign 回報成功，但磁碟上的檔案完全沒變（md5 相同）。\n"
                "能確定的只有這個檔案沒有變；可能存到別的地方或別的設計去了。\n" + _memory_changed(dsn))
        rep.saved = True
        progress.at = None
        out(f"已存檔：{size:,} bytes  md5 {after_md5}")

        # 存檔回報 OK 不算驗收，重開 Capture 從磁碟重讀再比一次
        out("重開 Capture，從磁碟重新讀入驗收…")
        same_exe = process_exe(pid)          # 重開時要用同一支 Capture.exe
        old_pilot, pilot = pilot, None
        old_pilot.stop(drain_s=0)
        pilots.append(old_pilot)
        close_sent = True                    # 關閉最多只送下面這一次，收尾不再送
        # 指令是送給 bridge 的持有者，關閉是送給 pid：兩者不是同一個，或查不出來，就不能關它，
        # 也不能清鎖檔、重開（剛存檔的可能是別的 Capture，它還開著這份設計）
        owner = _bridge_owner()
        if owner != pid:
            rep.verify_skipped = True
            out(_verify_unowned_message(pid, owner))
            return rep
        # 這次自己啟動的才可以在逾時後強制結束；接上的、分不出是誰開的只溫和關閉
        gone = kill_capture(pid) if _is_launched(pid) else close_capture(pid)
        if not gone:
            # 沒有證實它結束：不清鎖檔、不重開（會接回同一個行程，讀到的是記憶體而不是磁碟）
            rep.verify_skipped = True
            out(_verify_skipped_message(pid))
            return rep
        pid = 0                              # 已經結束，之後不再對這個 PID 做任何事
        _clear_locks(new_locks)
        if root is None:
            pid, pilot = ensure_capture(project_type, exe=same_exe or None)
        elif ephemeral:
            # --ephemeral：重開重新走一次啟動路徑（完整的入口檢查、PortTaken、新的一次性檔）
            _clear_bound_peer()
            pid, pilot = _ensure_capture_ephemeral(project_type, 180.0, root)
        else:
            # --root：重開一樣只用 ROOT 的 Capture.exe，並重新做對端綁定
            _clear_bound_peer()
            pid, pilot = _ensure_capture_root(project_type, 180.0, root, None)
        close_sent = False                   # 重開的這一個還沒關過
        rep.capture_exe = process_exe(pid)
        _push_lib()
        _open(dsn)
        rep.verified = _same(rep.kept, _scan(pattern, with_stats=True, want=want), out)
        out("最終驗收 " + ("PASS ✓" if rep.verified else "FAIL ✗"))
        return rep
    except (BridgeError, CaptureError) as e:
        progress.error = str(e)              # 收尾時按 Ctrl+C 會蓋掉這個例外，先記下來
        raise
    finally:
        if root is not None:
            _clear_bound_peer()
        if pilot:
            pilot.stop()
            pilots.append(pilot)
        if not keep_open and pid and not close_sent:
            # 收尾：刪除 -> 存檔 -> 重開驗證 -> 關閉。
            # 只關本工具正在用的那一個 PID，而且只溫和關。
            if close_capture(pid, pilot):
                rep.closed = True
                out("")
                out("Capture 已關閉。")
            else:
                out("")
                out("⚠ Capture 沒有關掉，或無法確認它已經結束。最常見的原因是它跳出了「要不要存檔」的"
                    "問句，代表那個行程裡還有東西沒存。留給你處理，本工具不會強制關閉。")
        if verbose:
            entries = [l for p in pilots for l in p.log]
            blocked = [b for p in pilots for b in p.blocked]
            if entries:
                out("\n--- 對話框自動駕駛 ---")
                for l in entries:
                    out("  " + l)
            if blocked:
                out("\n⚠ 下列對話框被擋下沒有自動回答（會寫使用者檔案），請自己處理：")
                for b in blocked:
                    out("  " + b)
        _forget_launched()


def _netlist_for_prune(dsn, out_dir, cfg, root, verbose):
    """prune() 呼叫 netlist() 的間接層。

    存在的唯一理由是給測試一個私有的替換點：netlist 分支的測試不需要真的 pstswp 或
    Cadence 安裝，monkeypatch 這個函式就能單獨驗證 prune() 的判斷邏輯（該不該跑、
    跑了要怎麼收失敗），跟 netlist() 本身的實作分開測。
    """
    return netlist(dsn, out_dir=out_dir, cfg=cfg, root=root, verbose=verbose)


def prune(dsn: str, pattern: str, save: bool = False,
          backup: bool = True, project_type: str = "schematic",
          verbose: bool = True, keep_open: bool = False,
          netlist: bool = False, netlist_dir: str | None = None,
          netlist_cfg: str | None = None, root: str | None = None,
          ephemeral: bool = False) -> PruneReport:
    """刪除頁名「不」符合 pattern 的頁；save=False 時只改記憶體，不寫回磁碟。

    pattern 必填（保留哪些頁的 Tcl regexp），沒有預設值；None 或空字串在備份之前拋 BridgeError。
    一頁都沒比中時照舊中止，不刪任何頁。

    root（1.2.0）給定時，dry run 以外的整個流程（含 --save 的重開驗收與 netlist 的
    pstswp）只用那一套 Cadence；檢查不通過拋 BridgeError，不留備份。

    ephemeral（1.3.0）為真時一定要給 root：不放常駐 shim，每次啟動 Capture（含 --save 的
    重開）之前寫一個一次性 autoload 檔，用完即刪；已經有 Capture 在跑就拋 BridgeError，不接上。

    netlist=True 時，在存檔並且重開驗收 PASS（rep.verified）之後另外呼叫 pstswp
    產生 Allegro netlist。這是唯一能證明磁碟檔已經是目標狀態的條件：
    「沒有頁需要刪除」的提早返回、或重開驗收沒過，都不會產生 netlist。

    一旦 rep.verified 為真，netlist 的任何失敗（解析不到安裝根目錄、pstswp.exe
    或 cfg 不存在、複製暫存檔的 OSError、pstswp 本身失敗或逾時）都收進
    rep.netlist（ok=False，errors 放錯誤全文），這個函式照樣回傳 rep，不拋例外
    ——已經做完的存檔不該因為 netlist 失敗而變得像沒發生過。KeyboardInterrupt
    是唯一例外，清理完照樣往外拋。
    """
    _require_pattern(pattern)
    if ephemeral and root is None:
        raise BridgeError(_ephemeral_needs_root_message())
    if root is None:
        rep = _prune_impl(dsn, pattern, save, backup, project_type, verbose, keep_open)
    elif ephemeral:
        rep = _prune_impl(dsn, pattern, save, backup, project_type, verbose, keep_open, root=root,
                          ephemeral=True)
    else:
        rep = _prune_impl(dsn, pattern, save, backup, project_type, verbose, keep_open, root=root)

    def out(m=""):
        if verbose:
            print(m, flush=True)

    if not netlist:
        return rep
    if not rep.verified:
        out("")
        if not rep.dropped:
            out("沒有頁需要刪除，不產生 netlist：這時候的判斷依據是 Capture 記憶體裡"
                "的設計，不是磁碟檔，磁碟上未必是目標狀態。確定磁碟檔已經是要的內容，"
                "改用 netlist 子命令直接產生。")
        elif rep.verify_skipped:
            out("存檔之後還沒有從磁碟驗收，不產生 netlist。")
        else:
            out("最終驗收沒有通過，不產生 netlist。")
        return rep

    nl_root = _root_from_exe(rep.capture_exe) if rep.capture_exe else None
    # --root：pstswp 一定取自選中的 ROOT（對端綁定已經確認本次的 Capture 就在 ROOT）
    if root is not None:
        nl_root = os.path.abspath(root)
    try:
        # --root：pstswp.exe 與路徑上各層在執行前再確認一次不是 reparse point（失敗收進 rep.netlist）
        if root is not None:
            _check_no_reparse(nl_root)
        rep.netlist = _netlist_for_prune(os.path.abspath(dsn), netlist_dir,
                                          netlist_cfg, nl_root, verbose)
    except KeyboardInterrupt:
        raise
    except (BridgeError, CaptureError, OSError) as e:
        nr = NetlistReport()
        nr.ok = False
        nr.errors = str(e)
        rep.netlist = nr
    return rep


def _same(before_kept, after, out) -> bool:
    """逐頁比對零件數與 wire 數。以（schematic, 頁名）認頁：不同 schematic 可以有同名的頁。"""
    base = {(p.schematic, p.name): (p.parts, p.wires) for p in before_kept}
    now = {(p.schematic, p.name): (p.parts, p.wires) for p in after}
    many = len({k[0] for k in base} | {k[0] for k in now}) > 1

    def label(k):
        return f"{k[0]} / {k[1]}" if many else k[1]
    ok = True
    out("\n逐頁驗收（刪除前 vs 現在）：")
    if len(base) != len(before_kept) or len(now) != len(after):
        out("  同一個 schematic 裡有頁名重複，無法逐頁核對。")
        ok = False
    for k in sorted(base):
        a, b = base[k], now.get(k)
        same = a == b
        ok = ok and same
        out(f"  {'OK  ' if same else 'DIFF'} {label(k):<28} 前={a}  後={b}")
    extra = [label(k) for k in sorted(set(now) - set(base))]
    missing = [label(k) for k in sorted(set(base) - set(now))]
    if extra:
        out(f"  多出來的頁：{extra}")
        ok = False
    if missing:
        out(f"  缺少的頁：{missing}")
        ok = False
    return ok


# ---- CLI ----
def _default_netlist_out(dsn: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(dsn)), "allegro")


def _default_netlist_cfg(root: str | None) -> str | None:
    return os.path.join(root, "tools", "capture", "allegro.cfg") if root else None


def _netlist_rerun_cmd(dsn: str, root: str | None, out_dir: str | None = None,
                        cfg: str | None = None) -> str:
    """失敗時印出來、可以直接貼上重跑的指令。只在非預設值時才帶 --out/--cfg。"""
    parts = [f'python orcad_page_tool.py netlist "{dsn}"']
    if root:
        parts.append(f'--root "{root}"')
    if out_dir and os.path.normcase(os.path.abspath(out_dir)) != \
            os.path.normcase(_default_netlist_out(dsn)):
        parts.append(f'--out "{out_dir}"')
    default_cfg = _default_netlist_cfg(root)
    if cfg and (not default_cfg or
                os.path.normcase(os.path.abspath(cfg)) != os.path.normcase(default_cfg)):
        parts.append(f'--cfg "{cfg}"')
    return " ".join(parts)


def _print_netlist_result(rep: NetlistReport, rerun_cmd: str | None = None) -> None:
    print()
    print("--- netlist ---")
    print(f"  結果       : {'成功' if rep.ok else '失敗'}")
    print(f"  pstswp     : {rep.pstswp}")
    print(f"  cfg        : {rep.cfg}")
    print(f"  輸出資料夾  : {rep.out_dir}")
    print(f"  exit code  : {rep.exit_code}" + ("（逾時）" if rep.timed_out else ""))
    print(f"  ERROR      : {rep.error_count}")
    print(f"  WARNING    : {rep.warnings}")
    print(f"  耗時       : {rep.seconds:.1f} 秒")
    if rep.dsn_untouched:
        print("  來源 DSN   : 未被改動 ✓")
    else:
        print("  來源 DSN   : ⚠ md5 跟執行前不一樣，請立刻檢查來源檔案！")
    if not rep.ok:
        if rep.dialogs:
            print("  對話框     : 過程中有對話框被自動駕駛按掉，這通常才是真正的失敗原因")
            for d in rep.dialogs:
                print(f"    {d}")
        if rep.log:
            print(f"  log        : {rep.log}")
        if rep.errors:
            print("  錯誤內容（最多顯示 12 行）：")
            for line in rep.errors.splitlines()[:12]:
                print(f"    {line}")
        if rerun_cmd:
            print(f"  重跑：{rerun_cmd}")


def cmd_check(args) -> int:
    print("=" * 68)
    print("Cadence Capture 安裝")
    print("=" * 68)
    installs = find_installs()
    if not installs:
        print("  找不到任何安裝。")
    for i in installs:
        tag = {"ours": "已安裝本工具的 bridge",
               "foreign": "有別人的 capbridgeInit.tcl（不會被覆蓋）",
               "none": "未安裝"}[i.shim_state]
        mark = "  ← 目前執行中的就是這一套" if i.running else ""
        print(f"  {i.root}{mark}\n      Capture.exe : {i.exe}\n      shim        : {tag}")
    print()
    print(f"payload   : {INSTALLED_TCL} " +
          ("（存在）" if os.path.isfile(INSTALLED_TCL) else "（不存在）"))
    pids = capture_pids()
    print(f"Capture   : " + (f"執行中 PID {pids}" if pids else "沒有在跑"))
    print(f"bridge    : " + ("有回應 ✓" if bridge_alive() else "沒有回應"))
    return 0


def _install_unverified(why: str) -> int:
    """安裝已經完成，只是沒有驗證：說明原因，請使用者自行重開。"""
    print("  " + why)
    print("  已安裝，請自行重開 Capture，再用 check 驗證。")
    return 0


def _still_only_capture_of_root(h, pid: int, root: str) -> bool:
    """握住的行程還活著、執行檔仍是 root 的 Capture.exe，而且它是唯一在跑的 Capture（不分工作階段與路徑）。"""
    if _held_exited(h) or not _is_root_exe(_held_image(h), root):
        return False
    try:
        return [c[0] for c in _session_capture_candidates()] == [pid]
    except BridgeError:
        return False


def _verify_install(args, root: str) -> int:
    """安裝之後的驗證。執行中的 Capture 只有在「正好一個、在這個工作階段、確定是 root 這一套」時才關，而且只溫和
    關閉；其他情況一律不動它，請使用者自行重開。每一個 Capture.exe 都算，不分工作階段與路徑。
    重開時只啟動 root 的 Capture.exe。"""
    print("\n驗證中（要看 port 有沒有在聽，不是看檔案存不存在）…")
    try:
        cands = _session_capture_candidates()
        own = _own_session_id()
    except BridgeError:
        return _install_unverified("無法列出執行中的 Capture，或讀不到它的執行檔路徑，所以不做驗證，也不關閉任何 Capture。")
    if cands:
        print("  Capture 正在執行 —— shim 要下次啟動才生效。")
        if any(not c[2] for c in cands):
            return _install_unverified("無法列出執行中的 Capture，或讀不到它的執行檔路徑，所以不做驗證，也不關閉任何 Capture。")
        pids = [c[0] for c in cands]
        if len(pids) > 1:
            return _install_unverified(f"有 {len(pids)} 個 Capture 在執行（PID {pids}），不做驗證，也不關閉任何一個。")
        pid = pids[0]
        if cands[0][1] != own:
            return _install_unverified(f"執行中的 Capture（PID {pid}）在別的 Windows 工作階段，不關閉它。")
        # 問使用者之前就握住這個行程：提示停多久，PID 都不會被別的程式重用
        h, _err = _open_process_hold(pid)
        if not h:
            return _install_unverified(f"無法確認執行中的 Capture（PID {pid}）屬於哪一套，不關閉它。")
        try:
            image = _held_image(h)
            if not _is_root_exe(image, root):
                return _install_unverified(f"執行中的 Capture（PID {pid}）不是這次安裝的這一套，不關閉它：\n"
                                           f"      {image or '（讀不到執行檔路徑）'}")
            if not args.yes and input(f"  現在關閉並重開 Capture（PID {pid}，{image}）驗證？輸入 yes：").strip().lower() != "yes":
                print("  跳過驗證。之後重開 Capture 再跑 check 即可。")
                return 0
            # 提示期間什麼都可能變：同一個行程、同一套、沒有別的 Capture 才動手
            if not _still_only_capture_of_root(h, pid, root):
                return _install_unverified("剛才那個 Capture 已經結束、換了一套，或又開了別的 Capture，不關閉任何 Capture。")
            if not close_capture(pid):
                return _install_unverified(f"Capture（PID {pid}）沒有關掉，或無法確認它已經結束。本工具不會強制關閉它，"
                                           "請先處理裡面沒存檔的設計。")
        finally:
            _close_hold(h)
    pid, pilot = ensure_capture(args.project_type, root=root)
    pilot.stop()
    if not _is_root_exe(process_exe(pid), root):
        return _install_unverified(f"接上的 Capture（PID {pid}）不是這次安裝的這一套，驗證不算數。")
    if bridge_pid() != pid:                  # 有回應的可能是別的程式，查不到持有者也不算
        return _install_unverified(f"無法確認 bridge（{BRIDGE_HOST}:{BRIDGE_PORT}）屬於這次的 Capture（PID {pid}），驗證不算數。")
    print(f"  bridge 有回應，Capture PID {pid} ✓  安裝完成。")
    return 0


def cmd_install(args) -> int:
    if args.once:
        if not os.path.isfile(PAYLOAD_TCL):
            print(f"找不到 {PAYLOAD_TCL}")
            return 2
        print("不安裝常駐。需要用的時候，把下面這一行貼進 Capture 的")
        print("Command Window（View > Toolbar > Command Window）：\n")
        print("    source {%s}\n" % PAYLOAD_TCL.replace("\\", "/"))
        print("關掉 Capture 就沒了，下次要用再貼一次。")
        print("貼上之後到關掉這個 Capture 為止，127.0.0.1:9925 會開著，沒有身分驗證，這台機器上的任何帳號都連得到，"
              "能以你的身分執行任意 Tcl。")
        return 0

    print("安裝會讓「每次啟動 Capture」都在 127.0.0.1:9925 開一個沒有身分驗證的 port。")
    print("它只綁 loopback（別台機器連不到），但這台機器上的任何帳號、任何程式都連得到，")
    print("不只是你自己的程式：同一台電腦上其他登入的使用者、服務底下跑的程式也一樣。")
    print("連上的程式可以在 Capture 裡以你的身分執行任意 Tcl —— 包含讀寫你的檔案、")
    print("關掉有未存檔內容的 Capture。")
    print("共用電腦或多人登入的機器（例如遠端桌面主機）請不要裝常駐：多人登入的主機用 prune --root <那一套> --ephemeral，只有你在用時才改用 install --once。")
    if not args.yes:
        if input("\n了解並繼續安裝？輸入 yes：").strip().lower() != "yes":
            print("取消。")
            return 1
    root = install(args.root, force=args.force)
    print(f"\n已安裝到：{root}")
    print(f"  payload : {INSTALLED_TCL}")
    print(f"  shim    : {os.path.join(root, SHIM_REL)}")
    return _verify_install(args, root)


def cmd_uninstall(args) -> int:
    removed = uninstall(args.root)
    if removed:
        print("已移除：")
        for r in removed:
            print("  " + r)
    elif os.path.isdir(INSTALL_DIR):
        print("沒有完整移除任何項目，原因見上面的訊息。")
    else:
        print("沒有找到本工具安裝的東西（別人的 capbridgeInit.tcl 不會被動）。")
    return 0


def cmd_prune(args) -> int:
    dsn = os.path.abspath(args.dsn)
    if not os.path.isfile(dsn):
        print(f"找不到檔案：{dsn}")
        return 2
    if not dsn.lower().endswith(".dsn"):
        print("路徑必須是 .DSN 檔")
        return 2
    # dry run 與 --commit 都一樣：碰 bridge 之前先擋。路徑會被包進 Tcl 的 {…}，
    # 含大括號就能跳出去執行任意 Tcl。
    try:
        _fwd(dsn)
    except BridgeError:
        print(f"路徑含有大括號 {{ 或 }}，無法安全地傳進 Capture 的 Tcl，拒絕處理：{dsn}")
        print("請把檔名或資料夾名稱裡的大括號拿掉再執行。")
        return 2
    # pattern 一樣會被包進 {…}
    why = _pattern_problem(args.pattern)
    if why is not None:
        print(f"{why}，無法安全地傳進 Capture 的 Tcl，拒絕處理：{args.pattern}")
        print("Tcl regexp 裡的大括號要成對（例如 {2}）；要比對大括號本身請寫成 \\{ 或 \\}。")
        return 2

    print("=" * 68)
    print(f"設計    : {dsn}")
    print(f"pattern : {args.pattern}")
    print("模式    : " + ("刪除 + 存檔" if args.save else
                          "刪除（不存檔）" if args.commit else "DRY RUN（設計不會被改）"))
    print("=" * 68)

    if not args.commit:
        # dry run 承諾設計沒被動到，所以一律 cancel；Schematic + OK 會生出 .opj
        if args.root is None:
            pages = scan(dsn, args.pattern, with_stats=False, project_type="cancel",
                         keep_open=args.keep_open)
        elif getattr(args, "ephemeral", False):
            pages = scan(dsn, args.pattern, with_stats=False, project_type="cancel",
                         keep_open=args.keep_open, root=args.root, ephemeral=True)
        else:
            pages = scan(dsn, args.pattern, with_stats=False, project_type="cancel",
                         keep_open=args.keep_open, root=args.root)
        keep = [p for p in pages if p.keep]
        drop = [p for p in pages if not p.keep]
        print(f"\n共 {len(pages)} 頁：保留 {len(keep)}、刪除 {len(drop)}\n")
        print("保留：")
        for p in keep:
            print(f"  + {p.name}")
        print("\n刪除：")
        for p in drop:
            print(f"  - {p.name}")
        print("\nDRY RUN 結束，設計沒有被動到。要真的刪加 --commit。")
        return 0

    kw = {} if args.root is None else {"root": args.root}
    if getattr(args, "ephemeral", False):
        kw["ephemeral"] = True
    rep = prune(dsn, args.pattern, save=args.save,
                backup=not args.no_backup, project_type=args.project_type,
                keep_open=args.keep_open, netlist=args.netlist,
                netlist_dir=args.netlist_dir, netlist_cfg=args.netlist_cfg, **kw)
    if rep.backup:
        print(f"\n要退回原狀就用備份：{rep.backup}")
    dbk = os.path.splitext(dsn)[0] + "_0.DBK"
    if rep.saved and os.path.isfile(dbk):          # 沒存檔時，那裡就算有也是以前留下的
        print(f"旁邊有 Capture 存檔時留下的備份檔：{dbk}（要用之前先看修改時間，確認是這次產生的）")
    if rep.capture_exe:
        print(f"本次使用的 Capture.exe：{rep.capture_exe}")

    if rep.netlist is not None:
        root = _root_from_exe(rep.capture_exe) if rep.capture_exe else None
        # --root：重跑指令帶選中的 ROOT
        if args.root is not None:
            root = os.path.abspath(args.root)
        rerun = None
        if not rep.netlist.ok:
            rerun = _netlist_rerun_cmd(dsn, root, args.netlist_dir, args.netlist_cfg)
        _print_netlist_result(rep.netlist, rerun)

    if not args.save:
        return 0
    return 0 if (rep.verified and (rep.netlist is None or rep.netlist.ok)) else 1


def cmd_netlist(args) -> int:
    dsn = os.path.abspath(args.dsn)
    if not os.path.isfile(dsn):
        print(f"找不到檔案：{dsn}")
        return 2
    if not dsn.lower().endswith(".dsn"):
        print("路徑必須是 .DSN 檔")
        return 2

    print("=" * 68)
    print(f"設計    : {dsn}")
    print("模式    : netlist（不開 Capture，直接對這份已存檔的 DSN 跑 pstswp）")
    print("=" * 68)

    rep = netlist(dsn, out_dir=args.out, cfg=args.cfg, root=args.root)
    rerun = None
    if not rep.ok:
        rerun = _netlist_rerun_cmd(dsn, args.root, args.out, args.cfg)
    _print_netlist_result(rep, rerun)
    return 0 if rep.ok else 1


def _make_stdio_tolerant() -> None:
    """CLI 入口專用：讓 stdout/stderr 遇到編不進當前主控台編碼的字元時印成 '?'，
    不要整支程式當掉。

    只改錯誤處理方式（errors="replace"），不動編碼本身，也不刪字元——訊息裡的
    ✓／⚠ 照樣送出去，只是主控台編碼碰到它們時退而求其次。只在 main() 裡呼叫，
    不放在 import 時執行：當模組用的人（import orcad_page_tool as opt）自己管
    自己的 stdout，不該被這支工具動手腳。TextIOWrapper.reconfigure() 從
    Python 3.7 就有，3.8 沒問題；reconfigure 失敗（例如串流已經被別的東西接管、
    不是 TextIOWrapper）就放著不管，不影響其餘流程。
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(errors="replace")
        except Exception:
            pass


class _PruneHelpFormatter(argparse.HelpFormatter):
    """--pattern 是必填，但由 main() 自己檢查（訊息比 argparse 的清楚），所以 argparse 會把它當選填、
    在 usage 裡加上中括號。這裡只改 usage 的顯示，不改解析。"""

    def add_usage(self, usage, actions, groups, prefix=None):
        shown = []
        for a in actions:
            if "--pattern" in a.option_strings:
                a = copy.copy(a)
                a.required = True
            shown.append(a)
        super().add_usage(usage, shown, groups, prefix)


def main(argv=None, _stdio_tolerant: bool = True) -> int:
    # _stdio_tolerant 是測試用的私有開關：拿掉它就能重現修好前「重導向到 cp950
    # 主控台會整支當掉」的樣子，公開介面永遠是 True，不受影響。
    if _stdio_tolerant:
        _make_stdio_tolerant()
    ap = argparse.ArgumentParser(
        prog="orcad_page_tool.py",
        description="OrCAD Capture 批次刪頁工具（含 capbridge 自動部署）。"
                    "install，以及 bridge 沒有回應、也沒有 shim 時的 prune（含 dry run，不含 --ephemeral），"
                    "會寫入 Cadence 安裝目錄與 %LOCALAPPDATA%，留下常駐 shim，"
                    "之後每次啟動 Capture 都會在 127.0.0.1:9925 開一個沒有身分驗證的 port。"
                    "prune 會開啟、關閉 Capture，存檔後的重開驗收還可能強制結束它自己啟動的 Capture（連同它的子行程）；"
                    "install 也可能為了驗證而重開 Capture。"
                    "執行期間會自動回答部分 Capture 對話框，並可能搶走前景視窗。")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("check", help="看環境：Cadence 安裝、shim、Capture、bridge")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("install", help="安裝 capbridge autoload")
    p.add_argument("--root", help=r"Cadence 安裝根目錄（含 tools\bin\Capture.exe 的那一層）")
    p.add_argument("--force", action="store_true",
                   help="取代別人的 capbridgeInit.tcl（會先改名備份）。帶本工具標記的 shim 不加 --force 也會直接覆寫，不留備份")
    p.add_argument("--once", action="store_true", help="不安裝常駐，只印出手動 source 的指令")
    p.add_argument("--yes", action="store_true",
                   help="不互動詢問（自動化用）。執行中的 Capture 就是這一套時，會直接關閉它來驗證")
    p.add_argument("--project-type", choices=["schematic", "cancel"], default="schematic")
    p.set_defaults(func=cmd_install)

    p = sub.add_parser("uninstall", help="移除本工具安裝的 shim 與 payload")
    p.add_argument("--root",
                   help="只移除這一套的 shim，先用 check 確認路徑。空白或無效的路徑會被拒絕，什麼都不移除。"
                        "偵測得到的安裝只看檔案裡的本工具標記，別的帳號裝的 shim 也會刪除。"
                        "沒有偵測到別的 shim 在用時，payload 資料夾會連同裡面的其他檔案整個刪除")
    p.set_defaults(func=cmd_uninstall)

    p = sub.add_parser("prune", help="只保留頁名符合 regex 的頁，其餘刪除", formatter_class=_PruneHelpFormatter)
    p.add_argument("dsn", help="要處理的 .DSN 路徑")
    p.add_argument("--pattern",
                   help="保留哪些頁的 Tcl regexp（必填，沒有預設值；例如 ^KEEP_）")
    p.add_argument("--commit", action="store_true",
                   help="真的刪除（預設只做 dry run）。bridge 沒有回應、也沒有 shim 時，"
                        "dry run 也會先安裝常駐 shim（--ephemeral 除外）")
    p.add_argument("--save", action="store_true",
                   help="刪除後存檔並重開驗收（需要 --commit）。Capture 沒關掉、或無法確認 bridge 屬於它時，"
                        "只存檔不驗收，結束碼 1")
    p.add_argument("--no-backup", action="store_true", help="跳過備份（不建議）")
    p.add_argument("--keep-open", action="store_true",
                   help="跑完不要關掉 Capture（預設會關；只關本工具用的那一個）。"
                        "--save 的重開驗收仍然會先關閉一次")
    p.add_argument("--project-type", choices=["schematic", "cancel"], default="schematic",
                   help="Select Project Type 對話框怎麼回答（預設 schematic，會建 .opj）。"
                        "dry run 一律用 cancel，不會在設計資料夾建立 .opj")
    p.add_argument("--netlist", action="store_true",
                   help="存檔並重開驗收 PASS 後，另外用 pstswp 產生 Allegro netlist"
                        "（需要同時搭配 --commit --save）")
    p.add_argument("--netlist-dir", help=r"netlist 輸出資料夾（預設 <DSN 資料夾>\allegro）")
    p.add_argument("--netlist-cfg", help="pstswp 用的 cfg 檔（預設 Cadence 安裝內建的 allegro.cfg）")
    p.add_argument("--root",
                   help=r"只用這一套 Cadence 的 Capture 與 pstswp（含 tools\bin\Capture.exe 的那一層）。"
                        "不給就照舊自動判斷")
    p.add_argument("--ephemeral", action="store_true",
                   help="用完即棄：不放常駐 shim，只為這次啟動的 Capture 寫一次性 autoload 檔，用完即刪"
                        "（需要 --root；已有 Capture 在跑就拒絕）。"
                        "執行期間 9925 一樣開著；加了 --keep-open，或 Capture 沒有關掉時，會開到你關掉 Capture 為止。"
                        "dry run 也會把 payload 寫進 %%LOCALAPPDATA%%，並移除 --root 那一套裡這個帳號的常駐 shim")
    p.set_defaults(func=cmd_prune)

    p = sub.add_parser("netlist", help="不開 Capture，直接對已存檔的 DSN 跑 pstswp 產生 netlist")
    p.add_argument("dsn", help="要處理的 .DSN 路徑")
    p.add_argument("--out", help=r"輸出資料夾（預設 <DSN 資料夾>\allegro）")
    p.add_argument("--cfg", help="pstswp 用的 cfg 檔（預設 Cadence 安裝內建的 allegro.cfg）")
    p.add_argument("--root", help=r"Cadence 安裝根目錄（含 tools\bin\pstswp.exe 的那一層）")
    p.set_defaults(func=cmd_netlist)

    args = ap.parse_args(argv)
    if os.name != "nt":
        ap.error("這支程式只能在 Windows 上跑（需要 Win32 視窗訊息）")
    # pattern 必填：沒有預設值，沒給或空字串都在碰任何檔案與 Capture 之前結束（結束碼 2）
    if args.cmd == "prune" and not args.pattern:
        ap.error(_pattern_required_message())
    if getattr(args, "save", False) and not getattr(args, "commit", False):
        ap.error("--save 需要搭配 --commit")
    if getattr(args, "netlist", False) and not (getattr(args, "commit", False)
                                                 and getattr(args, "save", False)):
        ap.error("--netlist 需要同時搭配 --commit 與 --save"
                  "（pstswp 讀的是磁碟檔，沒存檔就等於對刪頁前的設計產生 netlist）")
    if (getattr(args, "netlist_dir", None) or getattr(args, "netlist_cfg", None)) \
            and not getattr(args, "netlist", False):
        ap.error("--netlist-dir / --netlist-cfg 需要搭配 --netlist")
    if getattr(args, "netlist_cfg", None) and not os.path.isfile(args.netlist_cfg):
        ap.error(f"--netlist-cfg 指定的檔案不存在：{args.netlist_cfg}")
    # 1.3.0：--ephemeral 只對 --root 指定的那一套寫一次性檔
    if getattr(args, "ephemeral", False) and not getattr(args, "root", None):
        ap.error(_ephemeral_needs_root_message())

    try:
        return args.func(args)
    except (BridgeError, CaptureError) as e:
        print(f"\n錯誤：{e}")
        return 2
    except _PruneInterrupted as e:
        print(f"\n中斷。{e}")
        return 130
    except KeyboardInterrupt:
        print("\n中斷。若尚未存檔，磁碟上的設計沒有受影響。")
        return 130


if __name__ == "__main__":
    sys.exit(main())
