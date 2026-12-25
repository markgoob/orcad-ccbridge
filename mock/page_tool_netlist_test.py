#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline tests for orcad_page_tool.py's `--netlist` / `netlist()` feature.

WHY THIS EXISTS. The netlist feature launches a real external process (pstswp.exe) and has to survive it
crashing, popping a dialog, hanging, or silently doing nothing. None of that
needs a real Capture or a real Cadence install to test: a small Python script
(mock/fake_pstswp.py) stands in for pstswp via the module's private injection
point (`_pstswp_argv0`), and the "when does netlist run" gate is tested by
monkeypatching the two seams orcad_page_tool.py exposes for exactly this
purpose (`_prune_impl`, `_netlist_for_prune`).

Runs entirely offline. Does NOT start Capture.exe or the real pstswp.exe, and
never touches a real .DSN -- everything lives under tempfile.mkdtemp() and is
removed again before this script exits.

It does interrupt the desktop: every test that runs the `popup` scenario shows
a real message box, and the dialog pilot brings it to the front and presses it.
Do not type while this runs; a key press can land in that box.

Style follows mock/caparray_math_test.py: a check() counter, PASS=n FAIL=m at
the end, exit 0 only if FAIL == 0.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE_TOOL_DIR = os.path.join(os.path.dirname(HERE), "standalone", "page-tool")
sys.path.insert(0, PAGE_TOOL_DIR)

import orcad_page_tool as opt  # noqa: E402

# orcad_page_tool.py 的輸出裡有 ⚠ 這種 Big5/cp950 編不進去的符號；某些主控台的預設
# 編碼就是 cp950，直接 print() 會整支測試當掉。這裡改成編不進去就跳過那個字元，
# 不要讓一個顯示用的符號讓測試假性失敗。
try:
    sys.stdout.reconfigure(errors="backslashreplace")
except Exception:
    pass

FAKE_PSTSWP = os.path.join(HERE, "fake_pstswp.py")
KEEP = "^KEEP_"         # 測試用的保留 pattern（pattern 必填，沒有預設值）

_pass = 0
_fail = 0


def check(name: str, want, got) -> None:
    global _pass, _fail
    if want == got:
        _pass += 1
        print(f"  ok   {name}")
    else:
        _fail += 1
        print(f"  FAIL {name}\n       expected: {want!r}\n       actual  : {got!r}")


def check_true(name: str, cond: bool, detail="") -> None:
    global _pass, _fail
    if cond:
        _pass += 1
        print(f"  ok   {name}")
    else:
        _fail += 1
        print(f"  FAIL {name}" + (f"  ({detail})" if detail else ""))


def expect_raises(name: str, exc_type, fn):
    global _pass, _fail
    try:
        fn()
    except exc_type as e:
        _pass += 1
        print(f"  ok   {name}  ({e})")
        return e
    except Exception as e:  # 型別不對也是 FAIL，不能被吃掉
        _fail += 1
        print(f"  FAIL {name}  wrong exception: {type(e).__name__}: {e}")
        return None
    else:
        _fail += 1
        print(f"  FAIL {name}  沒有拋出例外")
        return None


class Patch:
    """暫時替換 obj.name 成 value，離開 with 區塊後還原（obj 原本沒有這個屬性也還原成沒有）。"""
    _MISSING = object()

    def __init__(self, obj, name: str, value):
        self.obj, self.name, self.value = obj, name, value

    def __enter__(self):
        self.old = getattr(self.obj, self.name, self._MISSING)
        setattr(self.obj, self.name, self.value)
        return self

    def __exit__(self, *exc):
        if self.old is self._MISSING:
            delattr(self.obj, self.name)
        else:
            setattr(self.obj, self.name, self.old)
        return False


def base_interpreter() -> str:
    """venv 的 sys.executable 是轉址器，不是 proc.pid 本身；有底層直譯器就改用它。

    pilot 是靠 PID 盯對話框，proc.pid 一定要是真正在跑的那個直譯器。
    """
    cand = os.path.join(sys.base_prefix, "python.exe")
    if os.path.isfile(cand):
        return cand
    return sys.executable


def md5(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def make_dsn(dirpath: str, name: str = "T.DSN", size: int = 4096) -> str:
    os.makedirs(dirpath, exist_ok=True)
    p = os.path.join(dirpath, name)
    with open(p, "wb") as f:
        f.write(os.urandom(size))
    return p


def make_install(root: str, capture=True, pstswp=True, cfg=True, shim=None) -> str:
    bin_dir = os.path.join(root, "tools", "bin")
    cap_dir = os.path.join(root, "tools", "capture")
    os.makedirs(bin_dir, exist_ok=True)
    os.makedirs(cap_dir, exist_ok=True)
    if capture:
        open(os.path.join(bin_dir, "Capture.exe"), "wb").close()
    if pstswp:
        open(os.path.join(bin_dir, "pstswp.exe"), "wb").close()
    if cfg:
        open(os.path.join(cap_dir, "allegro.cfg"), "wb").close()
    if shim:
        shim_dir = os.path.join(cap_dir, "tclscripts", "capAutoLoad")
        os.makedirs(shim_dir, exist_ok=True)
        marker = opt.SHIM_MARKER if shim == "ours" else "third party shim, not ours"
        with open(os.path.join(shim_dir, "capbridgeInit.tcl"), "w", encoding="utf-8") as f:
            f.write(marker)
    return root


def pid_alive(pid: int) -> bool:
    try:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                              capture_output=True, text=True, timeout=20).stdout
    except Exception:
        return False
    return str(pid) in out


@contextlib.contextmanager
def tmp_workdir():
    d = tempfile.mkdtemp(prefix="page_tool_netlist_test_")
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


def run_main(argv):
    """main() 對參數錯誤用 ap.error()，會丟 SystemExit；統一收成 return code。"""
    try:
        return opt.main(argv)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 1


def _raise_popen(*_a, **_k):
    raise AssertionError("subprocess.Popen 不該被呼叫（尚未啟動任何行程就該報錯）")


def run_fake_scenario(scenario: str, tmp_root: str, timeout: float = 30.0,
                       pre_stale: bool = False, pre_log_lines=None):
    """建好 dsn / 假安裝 / 輸出資料夾，用假 pstswp 跑一次 netlist()。

    pre_log_lines 給定時，先在輸出資料夾寫一份「舊的」netlist.log（模擬上一輪留下
    來的檔案），用來驗證這一輪的錯誤判定有沒有誤把舊檔當成這次的結果。
    """
    install_root = make_install(os.path.join(tmp_root, "install"))
    dsn = make_dsn(os.path.join(tmp_root, "dsn_dir"), f"{scenario} design.DSN")
    out_dir = os.path.join(os.path.dirname(dsn), "allegro")
    src_md5 = md5(dsn)
    if pre_stale:
        os.makedirs(out_dir, exist_ok=True)
        for name in ("pstchip.dat", "pstxnet.dat", "pstxprt.dat"):
            with open(os.path.join(out_dir, name), "wb") as f:
                f.write(b"FILE_TYPE stale leftover\r\n")
    if pre_log_lines is not None:
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, "netlist.log"), "w", encoding="utf-8") as f:
            f.write("\n".join(pre_log_lines) + "\n")

    pidfile = os.path.join(tmp_root, "fake.pid")
    argv_dump = os.path.join(tmp_root, "argv_dump.json")
    env_keys = {"FAKE_PSTSWP_SCENARIO": scenario, "FAKE_PSTSWP_PID_FILE": pidfile,
                "FAKE_PSTSWP_ARGV_DUMP": argv_dump}
    saved = {k: os.environ.get(k) for k in env_keys}
    os.environ.update(env_keys)

    tmp_dirs = []
    orig_mkdtemp = tempfile.mkdtemp

    def spy_mkdtemp(*a, **k):
        p = orig_mkdtemp(*a, **k)
        tmp_dirs.append(p)
        return p

    try:
        with Patch(opt.tempfile, "mkdtemp", spy_mkdtemp):
            rep = opt.netlist(dsn, out_dir=out_dir, root=install_root, timeout=timeout,
                               verbose=False,
                               _pstswp_argv0=[base_interpreter(), FAKE_PSTSWP])
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    return dict(rep=rep, dsn=dsn, out_dir=out_dir, src_md5=src_md5,
                install_root=install_root, pidfile=pidfile, argv_dump=argv_dump,
                tmp_dir=tmp_dirs[-1] if tmp_dirs else None)


# ---------------------------------------------------------------------------
# A. argv 與參考指令逐項相同（用 success 情境順便驗）
# ---------------------------------------------------------------------------
def test_argv_and_success():
    print("\nTEST: argv 逐項相同 + 成功情境的所有不變量")
    with tmp_workdir() as d:
        r = run_fake_scenario("success", d)
        rep = r["rep"]

        check_true("success: ok=True", rep.ok, rep.errors)
        check("success: exit_code", 0, rep.exit_code)
        check("success: warnings=160", 160, rep.warnings)
        check_true("success: 沒有被按掉的對話框", not rep.dialogs)
        check_true("success: 沒有逾時", not rep.timed_out)
        check_true("success: 三個 .dat 都在 files 裡",
                    all(n in " ".join(rep.files) for n in
                        ("pstchip.dat", "pstxnet.dat", "pstxprt.dat")))
        check_true("success: 沒有卡住（明顯短於 30 秒 timeout）", rep.seconds < 25, rep.seconds)
        check_true("success: dsn_untouched", rep.dsn_untouched)
        check_true("success: 來源 DSN md5 真的沒變", md5(r["dsn"]) == r["src_md5"])

        with open(r["argv_dump"], "r", encoding="utf-8") as f:
            argv = json.load(f)
        d_val = argv[argv.index("-d") + 1]
        check("success: -d 檔名與來源相同", os.path.basename(r["dsn"]), os.path.basename(d_val))
        check_true("success: -d 複本資料夾與來源不同",
                    os.path.normcase(os.path.dirname(d_val)) !=
                    os.path.normcase(os.path.dirname(r["dsn"])))
        check("success: -s 後面是空字串", "", argv[argv.index("-s") + 1])

        expected = [os.path.abspath(FAKE_PSTSWP), "-pst", "-d", d_val, "-n",
                    os.path.abspath(r["out_dir"]), "-c", rep.cfg, "-v", "3", "-l", "254",
                    "-s", "", "-j", "PCB Footprint", "-hpath", "HPathForCollision"]
        check("success: argv 與參考指令逐項相同", expected, argv)

        check_true("success: 暫存資料夾事後已刪除", not os.path.isdir(r["tmp_dir"]), r["tmp_dir"])
        with open(r["pidfile"], "r", encoding="ascii") as f:
            pid = int(f.read().strip())
        check_true("success: 假程式的 PID 事後已結束", not pid_alive(pid))


# ---------------------------------------------------------------------------
# A2. ERROR 計數、超過 10 行時帶出最後一條（ORCAP-36018），以及
#     _print_netlist_result() 的「結果／ERROR 數字／來源 DSN」三行
# ---------------------------------------------------------------------------
def test_error_reporting_many_errors():
    print("\nTEST: 超過 10 條 ERROR 時，error_count 正確，而且看得到最後一條（Aborting 總結）")
    with tmp_workdir() as d:
        r = run_fake_scenario("abort_many", d)
        rep = r["rep"]

        check_true("abort_many: not ok", not rep.ok)
        check("abort_many: error_count", 15, rep.error_count)
        check_true("abort_many: repr 帶 error count", f"errors={rep.error_count}" in repr(rep), repr(rep))

        lines = rep.errors.splitlines()
        check("abort_many: errors 共 12 行（10 條 + 摘要行 + 最後一條）", 12, len(lines))
        check_true("abort_many: 前 10 行都是 ERROR( 開頭的行",
                    all("ERROR(" in l for l in lines[:10]), lines[:10])
        check_true("abort_many: 第 11 行是「共 N 條」的摘要",
                    f"共 {rep.error_count} 條 ERROR" in lines[10], lines[10])
        check_true("abort_many: 最後一行是 ORCAP-36018 的中止總結",
                    "ORCAP-36018" in lines[11] and "Aborting" in lines[11], lines[11])
        check_true("abort_many: 來源 DSN md5 沒變", md5(r["dsn"]) == r["src_md5"])

        # _print_netlist_result() 是 cmd_prune / cmd_netlist 共用的印出函式，直接驗證
        # 它印出的「結果」「ERROR 數字」「來源 DSN」三行，以及最後一條 ERROR 有沒有露出來。
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            opt._print_netlist_result(rep)
        out = buf.getvalue()
        check_true("_print_netlist_result: 印出「結果 : 失敗」", "結果       : 失敗" in out, out)
        check_true("_print_netlist_result: ERROR 是數字 15，不是「有/無」",
                    "ERROR      : 15" in out, out)
        check_true("_print_netlist_result: 印出來源 DSN 未被改動",
                    "來源 DSN" in out and "未被改動" in out, out)
        check_true("_print_netlist_result: 最後一條 ERROR（36018）有被印出來",
                    "ORCAP-36018" in out, out)


def test_print_netlist_result_dsn_touched_warning():
    print("\nTEST: _print_netlist_result() 對 dsn_untouched=False 印出明顯的警告")
    rep = opt.NetlistReport()
    rep.ok = True
    rep.exit_code = 0
    rep.error_count = 0
    rep.dsn_untouched = False
    rep.pstswp, rep.cfg, rep.out_dir = "x", "y", "z"
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        opt._print_netlist_result(rep)
    out = buf.getvalue()
    check_true("_print_netlist_result: dsn_untouched=False -> 印出警告記號",
                "⚠" in out)
    check_true("_print_netlist_result: dsn_untouched=False -> 印出「來源 DSN」", "來源 DSN" in out)


def test_cli_netlist_error_count():
    print("\nTEST: netlist 子命令的 CLI 輸出含數字 ERROR 計數與「結果」行")
    with tmp_workdir() as d:
        dsn = make_dsn(d, "cli_err.DSN")
        errs = ([f"ERROR(ORCAP-36002): fake part {i}" for i in range(7)] +
                [f"ERROR(ORCAP-36022): fake net {i}" for i in range(7)] +
                ["ERROR(ORCAP-36018): Aborting Netlisting... "
                 "Please correct the above errors and retry."])
        shown = errs[:10] + [f"…（共 {len(errs)} 條 ERROR，最後一條：）", errs[-1]]

        def fake_netlist(dsn_, out_dir=None, cfg=None, root=None, timeout=600.0, verbose=True):
            nr = opt.NetlistReport()
            nr.ok = False
            nr.exit_code = 1
            nr.error_count = len(errs)
            nr.errors = "\n".join(shown)
            nr.pstswp = r"C:\Fake\tools\bin\pstswp.exe"
            nr.cfg = r"C:\Fake\tools\capture\allegro.cfg"
            nr.out_dir = os.path.join(d, "allegro")
            nr.dsn_untouched = True
            nr.seconds = 1.2
            return nr

        buf = io.StringIO()
        with Patch(opt, "netlist", fake_netlist):
            with contextlib.redirect_stdout(buf):
                rc = run_main(["netlist", dsn])
        out = buf.getvalue()
        check("CLI netlist: exit 1（pstswp 有跑但判定失敗）", 1, rc)
        check_true("CLI netlist: 印出數字 ERROR 計數（不是有/無）",
                    f"ERROR      : {len(errs)}" in out, out)
        check_true("CLI netlist: 印出「結果 : 失敗」", "結果       : 失敗" in out, out)
        check_true("CLI netlist: 印出來源 DSN 未被改動", "來源 DSN" in out and "未被改動" in out, out)
        check_true("CLI netlist: 最後一條 ERROR（36018）在輸出裡看得到",
                    "ORCAP-36018" in out, out)


def test_md5_oserror_prelaunch():
    print("\nTEST: 啟動任何行程之前讀來源 DSN 失敗（OSError）-> 包成 BridgeError")
    with tmp_workdir() as d:
        install_root = make_install(os.path.join(d, "install"))
        dsn = make_dsn(os.path.join(d, "dsn_dir"), "md5err.DSN")

        def raise_for_dsn(path):
            if os.path.normcase(os.path.abspath(path)) == os.path.normcase(dsn):
                raise OSError("simulated read failure（測試注入）")
            return md5(path)

        with Patch(opt, "_md5", raise_for_dsn), Patch(opt.subprocess, "Popen", _raise_popen):
            expect_raises("_md5 讀來源 DSN 的 OSError 被包成 BridgeError",
                          opt.BridgeError,
                          lambda: opt.netlist(dsn, root=install_root, verbose=False))


# ---------------------------------------------------------------------------
# B. CLI 參數檢查
# ---------------------------------------------------------------------------
def test_cli_validation():
    print("\nTEST: CLI 參數檢查（exit 2，且不會跑到刪頁本體）")
    with tmp_workdir() as d:
        dsn = make_dsn(d, "cli.DSN")
        calls = []

        def guard_prune_impl(*_a, **_k):
            calls.append(1)
            raise AssertionError("不該被呼叫")

        with Patch(opt, "_prune_impl", guard_prune_impl):
            rc = run_main(["prune", dsn, "--pattern", KEEP, "--commit", "--netlist"])  # 缺 --save
            check("--netlist 缺 --save -> exit 2", 2, rc)
            check("缺 --save 時刪頁本體未被呼叫", 0, len(calls))

            rc = run_main(["prune", dsn, "--pattern", KEEP, "--save", "--netlist"])  # 缺 --commit（--save 也需要 --commit）
            check("--netlist 缺 --commit -> exit 2", 2, rc)

            rc = run_main(["prune", dsn, "--pattern", KEEP, "--commit", "--save", "--netlist-dir", d])  # 缺 --netlist
            check("--netlist-dir 缺 --netlist -> exit 2", 2, rc)

            rc = run_main(["prune", dsn, "--pattern", KEEP, "--commit", "--save",
                            "--netlist-cfg", os.path.join(d, "x.cfg")])  # 缺 --netlist
            check("--netlist-cfg 缺 --netlist -> exit 2", 2, rc)

            missing_cfg = os.path.join(d, "does_not_exist.cfg")
            rc = run_main(["prune", dsn, "--pattern", KEEP, "--commit", "--save", "--netlist",
                            "--netlist-cfg", missing_cfg])
            check("--netlist-cfg 指到不存在的檔案 -> exit 2", 2, rc)
            check("以上全部參數錯誤都沒有呼叫刪頁本體", 0, len(calls))


# ---------------------------------------------------------------------------
# C. 假 pstswp 的各種情境
# ---------------------------------------------------------------------------
def test_abort():
    print("\nTEST: 假 pstswp 中止（log 有 ERROR、exit 1）")
    with tmp_workdir() as d:
        r = run_fake_scenario("abort", d)
        rep = r["rep"]
        check_true("abort: not ok", not rep.ok)
        check("abort: exit_code", 1, rep.exit_code)
        check_true("abort: 錯誤內容帶出 ERROR 行", "ORCAP-36002" in rep.errors, rep.errors)
        check_true("abort: 來源 DSN md5 沒變", md5(r["dsn"]) == r["src_md5"])
        check_true("abort: 暫存資料夾已刪除", not os.path.isdir(r["tmp_dir"]))


def test_popup():
    print("\nTEST: 假 pstswp 跳單鈕通知框（MessageBoxW），15 秒內被按掉")
    with tmp_workdir() as d:
        r = run_fake_scenario("popup", d, timeout=30.0)
        rep = r["rep"]
        check_true("popup: not ok", not rep.ok)
        check_true("popup: 15 秒內處理完（pilot 沒有讓它一直卡著）", rep.seconds < 15, rep.seconds)
        check_true("popup: dialogs 記到框的全文", bool(rep.dialogs), rep.dialogs)
        check_true("popup: errors 帶有框的全文", rep.dialogs and rep.dialogs[0] in rep.errors)
        check_true("popup: 來源 DSN md5 沒變", md5(r["dsn"]) == r["src_md5"])


def test_popup_notice_before_press():
    print("\nTEST: pilot 按下去之後被延遲，dialogs 仍然要記到（先記再按）")
    # 按下去之後行程可能馬上結束，netlist() 在另一個執行緒讀 notices。這裡把 pilot
    # 卡在「剛按完」1.5 秒，比 netlist() 的輪詢間隔長，舊的「先按再記」必定讀到空的。
    orig_press = opt.Dialog.press

    def slow_press(self, cid):
        orig_press(self, cid)
        import time as _t
        _t.sleep(1.5)

    with tmp_workdir() as d, Patch(opt.Dialog, "press", slow_press):
        r = run_fake_scenario("popup", d, timeout=30.0)
        rep = r["rep"]
        check_true("popup(slow press): not ok", not rep.ok)
        check_true("popup(slow press): dialogs 記到框的全文", bool(rep.dialogs), rep.dialogs)
        check_true("popup(slow press): errors 帶有框的全文",
                   bool(rep.dialogs) and rep.dialogs[0] in rep.errors, rep.errors)


def test_stale():
    print("\nTEST: 輸出資料夾已有舊 .dat，假程式 exit 0 但不寫 -> 判定失敗")
    with tmp_workdir() as d:
        r = run_fake_scenario("stale", d, pre_stale=True)
        rep = r["rep"]
        check_true("stale: not ok", not rep.ok)
        check("stale: exit_code 仍是 0", 0, rep.exit_code)
        check_true("stale: 錯誤說明沒有被寫入",
                    any("沒有被寫入" in x for x in [rep.errors]), rep.errors)
        check_true("stale: 來源 DSN md5 沒變", md5(r["dsn"]) == r["src_md5"])


# ---------------------------------------------------------------------------
# 輸出資料夾裡的舊 netlist.log 不該被當成這次執行的診斷
# ---------------------------------------------------------------------------
OLD_LOG_LINES = ["{ Using PSTWRITER at 09:00:00（上一輪留下來的舊檔） }",
                 "WARNING(ORCAP-99999): 這是舊檔的 WARNING，不該被算進這一輪",
                 "ERROR(ORCAP-99999): 這是舊檔的 ERROR，不該被當成這次的診斷"]


def test_stale_log_popup():
    print("\nTEST: 舊 netlist.log 還在 + 這次跳單鈕框 -> 診斷是對話框，不是舊 ERROR")
    with tmp_workdir() as d:
        r = run_fake_scenario("popup", d, timeout=30.0, pre_log_lines=OLD_LOG_LINES)
        rep = r["rep"]
        check_true("stale_log+popup: not ok", not rep.ok)
        check("stale_log+popup: error_count=0（舊 log 被判定過期，不採計）", 0, rep.error_count)
        check("stale_log+popup: warnings=0（同上）", 0, rep.warnings)
        check_true("stale_log+popup: errors 開頭是對話框全文",
                    bool(rep.dialogs) and rep.errors.startswith(rep.dialogs[0]), rep.errors)
        check_true("stale_log+popup: errors 不含舊檔的 ERROR 內容",
                    "ORCAP-99999" not in rep.errors, rep.errors)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            opt._print_netlist_result(rep)
        out = buf.getvalue()
        check_true("stale_log+popup: CLI 輸出含對話框全文", rep.dialogs[0] in out, out)
        check_true("stale_log+popup: CLI 輸出不含舊 ERROR 行", "ORCAP-99999" not in out, out)


def test_stale_log_success():
    print("\nTEST: 舊 netlist.log 還在 + 這次成功寫出新 log -> 用新的，不用舊的")
    with tmp_workdir() as d:
        r = run_fake_scenario("success", d, pre_log_lines=OLD_LOG_LINES)
        rep = r["rep"]
        check_true("stale_log+success: ok", rep.ok)
        check("stale_log+success: error_count=0", 0, rep.error_count)
        check("stale_log+success: warnings=160（這次新寫的 log，不是舊檔的 1 個）",
              160, rep.warnings)


def test_stale_log_abort():
    print("\nTEST: 舊 netlist.log 還在 + 這次中止並寫出新 log -> 新 log 正常解析")
    with tmp_workdir() as d:
        r = run_fake_scenario("abort", d, pre_log_lines=OLD_LOG_LINES)
        rep = r["rep"]
        check_true("stale_log+abort: not ok", not rep.ok)
        check("stale_log+abort: error_count=2（這次 abort 寫的兩行，不是舊檔）",
              2, rep.error_count)
        check_true("stale_log+abort: errors 含這次的 ERROR",
                    "ORCAP-36002" in rep.errors, rep.errors)
        check_true("stale_log+abort: errors 不含舊檔內容",
                    "ORCAP-99999" not in rep.errors, rep.errors)


def test_stale_log_no_write():
    print("\nTEST: 假 pstswp 完全沒寫 log（連舊檔都不碰）-> 判定成舊檔，忽略")
    with tmp_workdir() as d:
        r = run_fake_scenario("no_log", d, pre_log_lines=OLD_LOG_LINES)
        rep = r["rep"]
        check_true("stale_log+no_log: not ok", not rep.ok)
        check("stale_log+no_log: error_count=0", 0, rep.error_count)
        check("stale_log+no_log: warnings=0", 0, rep.warnings)
        check_true("stale_log+no_log: errors 提到沿用舊檔",
                    "沿用舊檔" in rep.errors, rep.errors)
        check_true("stale_log+no_log: errors 不含舊檔的 ERROR 內容",
                    "ORCAP-99999" not in rep.errors, rep.errors)


# ---------------------------------------------------------------------------
# CLI 在 cp950 主控台被重導向時不能整支當掉
# ---------------------------------------------------------------------------
_STDIO_CHILD_TEMPLATE = """
import sys
sys.path.insert(0, {page_tool_dir!r})
import orcad_page_tool as o

scenario = {scenario!r}
stdio_tolerant = {stdio_tolerant!r}

def fake_netlist(dsn, out_dir=None, cfg=None, root=None, timeout=600.0, verbose=True):
    nr = o.NetlistReport()
    nr.pstswp = r"C:\\Fake\\tools\\bin\\pstswp.exe"
    nr.cfg = r"C:\\Fake\\tools\\capture\\allegro.cfg"
    nr.out_dir = {out_dir!r}
    nr.seconds = 1.0
    if scenario == "ok":
        nr.ok = True
        nr.exit_code = 0
        nr.dsn_untouched = True
    else:
        nr.ok = False
        nr.exit_code = 1
        nr.dsn_untouched = False
        nr.errors = "fake failure"
    return nr

o.netlist = fake_netlist
sys.exit(o.main(["netlist", {dsn!r}], _stdio_tolerant=stdio_tolerant))
"""


def _run_stdio_child(tmp_root: str, scenario: str, stdio_tolerant: bool):
    """在子行程裡真的呼叫 main()，env 逼成 strict cp950，模擬「輸出被重導向到
    cp950 主控台」。回傳 (returncode, stdout_bytes, stderr_bytes)。
    """
    dsn = make_dsn(tmp_root, f"stdio_{scenario}.DSN")
    out_dir = os.path.join(tmp_root, "allegro")
    script = _STDIO_CHILD_TEMPLATE.format(
        page_tool_dir=PAGE_TOOL_DIR, scenario=scenario, stdio_tolerant=stdio_tolerant,
        out_dir=out_dir, dsn=dsn)
    script_path = os.path.join(tmp_root, f"child_{scenario}_{stdio_tolerant}.py")
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(script)

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "cp950"
    env.pop("PYTHONUTF8", None)
    env.pop("PYTHONLEGACYWINDOWSSTDIO", None)

    proc = subprocess.run([sys.executable, script_path], capture_output=True, env=env,
                           timeout=30)
    return proc.returncode, proc.stdout, proc.stderr


def test_stdio_tolerant_cli():
    print("\nTEST: main() 在 cp950 主控台被重導向時，✓/⚠ 印不出來但不會當掉")
    with tmp_workdir() as d:
        rc, out_b, err_b = _run_stdio_child(d, "ok", True)
        check("stdio ok: exit code 0", 0, rc)
        check_true("stdio ok: stderr 沒有 Traceback", b"Traceback" not in err_b, err_b)
        out_text = out_b.decode("cp950", errors="strict")
        check_true("stdio ok: 印出結果 : 成功", "結果       : 成功" in out_text, out_text)
        check_true("stdio ok: ✓ 被替換成 ?（沒有整段消失）", "?" in out_text, out_text)

        rc2, out_b2, err_b2 = _run_stdio_child(d, "fail", True)
        check("stdio fail: exit code 1", 1, rc2)
        check_true("stdio fail: stderr 沒有 Traceback", b"Traceback" not in err_b2, err_b2)
        out_text2 = out_b2.decode("cp950", errors="strict")
        check_true("stdio fail: 印出結果 : 失敗", "結果       : 失敗" in out_text2, out_text2)
        check_true("stdio fail: ⚠ 被替換成 ?（沒有整段消失）", "?" in out_text2, out_text2)


def test_stdio_tolerant_disabled_reproduces_crash():
    print("\nTEST: 關掉 _stdio_tolerant 這個測試用開關 -> 重現修好前的當機（證明修好的是這個問題）")
    with tmp_workdir() as d:
        rc, out_b, err_b = _run_stdio_child(d, "ok", False)
        check_true("修好前: exit code 非 0（真的當掉了）", rc != 0, rc)
        check_true("修好前: stderr 有 Traceback", b"Traceback" in err_b, err_b)
        check_true("修好前: stderr 提到 UnicodeEncodeError 或 cp950",
                    b"UnicodeEncodeError" in err_b or b"cp950" in err_b, err_b)


def test_timeout():
    print("\nTEST: 假 pstswp 掛住，逾時只終止那一個 PID")
    with tmp_workdir() as d:
        r = run_fake_scenario("hang", d, timeout=3.0)
        rep = r["rep"]
        check_true("timeout: timed_out=True", rep.timed_out)
        check_true("timeout: not ok", not rep.ok)
        check_true("timeout: 花費時間接近 timeout 預算（沒有卡死）", rep.seconds < 20, rep.seconds)
        with open(r["pidfile"], "r", encoding="ascii") as f:
            pid = int(f.read().strip())
        check_true("timeout: 該 PID 已被終止", not pid_alive(pid))
        check_true("timeout: 來源 DSN md5 沒變", md5(r["dsn"]) == r["src_md5"])
        check_true("timeout: 暫存資料夾已刪除", not os.path.isdir(r["tmp_dir"]))


def test_keyboard_interrupt():
    print("\nTEST: 等待迴圈中注入 KeyboardInterrupt，照樣往外拋且清理乾淨")
    with tmp_workdir() as d:
        install_root = make_install(os.path.join(d, "install"))
        dsn = make_dsn(os.path.join(d, "dsn_dir"), "kbint.DSN")
        out_dir = os.path.join(os.path.dirname(dsn), "allegro")
        pidfile = os.path.join(d, "fake.pid")
        os.environ["FAKE_PSTSWP_SCENARIO"] = "hang"
        os.environ["FAKE_PSTSWP_PID_FILE"] = pidfile

        tmp_dirs = []
        orig_mkdtemp = tempfile.mkdtemp

        def spy_mkdtemp(*a, **k):
            p = orig_mkdtemp(*a, **k)
            tmp_dirs.append(p)
            return p

        real_sleep = opt.time.sleep
        state = {"n": 0}

        def flaky_sleep(secs):
            state["n"] += 1
            if state["n"] == 2:
                raise KeyboardInterrupt()
            return real_sleep(secs)

        raised = False
        try:
            with Patch(opt.tempfile, "mkdtemp", spy_mkdtemp), \
                 Patch(opt.time, "sleep", flaky_sleep):
                opt.netlist(dsn, out_dir=out_dir, root=install_root, timeout=60.0,
                            verbose=False,
                            _pstswp_argv0=[base_interpreter(), FAKE_PSTSWP])
        except KeyboardInterrupt:
            raised = True
        finally:
            os.environ.pop("FAKE_PSTSWP_SCENARIO", None)
            os.environ.pop("FAKE_PSTSWP_PID_FILE", None)

        check_true("KeyboardInterrupt: 往外傳播", raised)
        check_true("KeyboardInterrupt: 暫存資料夾已刪除",
                    tmp_dirs and not os.path.isdir(tmp_dirs[-1]))
        if os.path.isfile(pidfile):
            with open(pidfile, "r", encoding="ascii") as f:
                pid = int(f.read().strip())
            check_true("KeyboardInterrupt: 該 PID 已被終止", not pid_alive(pid))
        else:
            check_true("KeyboardInterrupt: 假程式來得及寫 PID 檔", False,
                        "pidfile 沒出現，代表行程可能根本沒啟動就中斷；跳過 PID 檢查")


# ---------------------------------------------------------------------------
# D. prune() 什麼時候才跑 netlist
# ---------------------------------------------------------------------------
def fake_rep(dropped, verified, capture_exe="", backup="FAKE_backup_20260101_000000.DSN"):
    r = opt.PruneReport()
    r.dropped = dropped
    r.verified = verified
    r.capture_exe = capture_exe
    r.saved = True
    r.backup = backup
    return r


def run_prune_cli(dsn, extra_args, prune_impl_fn, netlist_for_prune_fn=None):
    buf = io.StringIO()
    patches = [Patch(opt, "_prune_impl", prune_impl_fn)]
    if netlist_for_prune_fn is not None:
        patches.append(Patch(opt, "_netlist_for_prune", netlist_for_prune_fn))
    with contextlib.ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        with contextlib.redirect_stdout(buf):
            rc = run_main(["prune", dsn, "--pattern", KEEP, "--commit", "--save", "--netlist"] + extra_args)
    return rc, buf.getvalue()


def test_d8_gate():
    print("\nTEST: netlist 閘門 -- netlist 只在 rep.verified 為真時才啟動")
    with tmp_workdir() as d:
        dsn = make_dsn(d, "d8.DSN")

        # 1) 沒有頁需要刪除：dropped=[]，verified=False -> 從未呼叫，提到 netlist 子命令
        calls = []

        def fi_nothing(*_a, **_k):
            calls.append(1)
            return fake_rep([], False)

        def nl_guard(*_a, **_k):
            raise AssertionError("沒有頁需要刪除時不該跑 netlist")

        rc, out = run_prune_cli(dsn, [], fi_nothing, nl_guard)
        check("netlist 閘門沒有頁需要刪除: exit 1", 1, rc)
        check("netlist 閘門沒有頁需要刪除: 刪頁本體呼叫一次", 1, len(calls))
        check_true("netlist 閘門沒有頁需要刪除: 提到 netlist 子命令", "netlist" in out, out)
        check_true("netlist 閘門沒有頁需要刪除: 印出備份路徑", "備份" in out)

        # 2) 有刪頁但重開驗收失敗：verified=False -> 從未呼叫
        def fi_failed(*_a, **_k):
            return fake_rep(["PAGE1"], False)

        rc, out = run_prune_cli(dsn, [], fi_failed, nl_guard)
        check("netlist 閘門驗收失敗: exit 1", 1, rc)
        check_true("netlist 閘門驗收失敗: 說明沒有通過驗收", "驗收" in out, out)

        # 3) verified=True，netlist 成功 -> 呼叫一次，root 正確，exit 0
        fake_install = os.path.join(d, "install3")
        capture_exe = os.path.join(fake_install, "tools", "bin", "Capture.exe")
        netlist_calls = []

        def fi_ok(*_a, **_k):
            return fake_rep(["PAGE1"], True, capture_exe)

        def nl_ok(dsn_, out_dir, cfg, root, verbose):
            netlist_calls.append((dsn_, out_dir, cfg, root, verbose))
            nr = opt.NetlistReport()
            nr.ok = True
            nr.exit_code = 0
            nr.pstswp = os.path.join(root or "", "tools", "bin", "pstswp.exe")
            nr.cfg = os.path.join(root or "", "tools", "capture", "allegro.cfg")
            nr.out_dir = out_dir or ""
            return nr

        rc, out = run_prune_cli(dsn, [], fi_ok, nl_ok)
        check("netlist 閘門 verified+ok: exit 0", 0, rc)
        check("netlist 閘門 verified+ok: netlist 被呼叫一次", 1, len(netlist_calls))
        check("netlist 閘門 verified+ok: root 正確", opt._root_from_exe(capture_exe), netlist_calls[0][3])

        # 4) verified=True，netlist 失敗 -> exit 1
        def nl_fail(dsn_, out_dir, cfg, root, verbose):
            nr = opt.NetlistReport()
            nr.ok = False
            nr.errors = "假裝失敗"
            nr.pstswp, nr.cfg, nr.out_dir = "x", "y", "z"
            return nr

        rc, out = run_prune_cli(dsn, [], fi_ok, nl_fail)
        check("netlist 閘門 verified+fail: exit 1", 1, rc)
        check_true("netlist 閘門 verified+fail: 印出錯誤內容", "假裝失敗" in out, out)

        # 5) 沒加 --netlist -> 從未呼叫，exit code 與 v1.0.2 公式相同（verified+save=0）
        buf = io.StringIO()
        with Patch(opt, "_prune_impl", fi_ok), Patch(opt, "_netlist_for_prune", nl_guard):
            with contextlib.redirect_stdout(buf):
                rc = run_main(["prune", dsn, "--pattern", KEEP, "--commit", "--save"])
        check("netlist 閘門沒加 --netlist: exit 0（沿用 v1.0.2 公式）", 0, rc)


def test_d8_cannot_start():
    print("\nTEST: netlist 閘門 -- verified=True 但 netlist 沒能啟動（三種情況）")
    with tmp_workdir() as d:
        dsn = make_dsn(d, "cannot_start.DSN")

        # (a) 缺 pstswp.exe：透過 CLI，真正的 netlist() 解析鏈路（不 mock _netlist_for_prune）
        root_a = make_install(os.path.join(d, "install_a"), pstswp=False)
        capture_exe_a = os.path.join(root_a, "tools", "bin", "Capture.exe")

        def fi_a(*_a, **_k):
            return fake_rep(["PAGE1"], True, capture_exe_a)

        buf = io.StringIO()
        with Patch(opt, "_prune_impl", fi_a), Patch(opt.subprocess, "Popen", _raise_popen):
            with contextlib.redirect_stdout(buf):
                rc = run_main(["prune", dsn, "--pattern", KEEP, "--commit", "--save", "--netlist"])
        out = buf.getvalue()
        check("netlist 閘門缺 pstswp.exe: cmd_prune 回 1", 1, rc)
        check_true("netlist 閘門缺 pstswp.exe: 錯誤訊息含 pstswp.exe", "pstswp.exe" in out, out)
        check_true("netlist 閘門缺 pstswp.exe: 印出備份路徑", "備份" in out)
        check_true("netlist 閘門缺 pstswp.exe: 印出重跑指令", "重跑" in out)
        check_true("netlist 閘門缺 pstswp.exe: 印出本次 Capture.exe", "Capture.exe" in out)

        # (b) 缺 cfg：透過模組 prune()
        root_b = make_install(os.path.join(d, "install_b"), cfg=False)
        capture_exe_b = os.path.join(root_b, "tools", "bin", "Capture.exe")

        def fi_b(*_a, **_k):
            return fake_rep(["PAGE1"], True, capture_exe_b)

        with Patch(opt, "_prune_impl", fi_b), Patch(opt.subprocess, "Popen", _raise_popen):
            rep = opt.prune(dsn, KEEP, save=True, netlist=True, verbose=False)
        check_true("netlist 閘門缺 cfg: prune() 沒有拋例外、正常回傳 rep", rep is not None)
        check_true("netlist 閘門缺 cfg: rep.netlist.ok=False", rep.netlist is not None and not rep.netlist.ok)
        check_true("netlist 閘門缺 cfg: 錯誤內容含 cfg 檔", "cfg" in rep.netlist.errors, rep.netlist.errors)
        check_true("netlist 閘門缺 cfg: rep.saved/backup 保留", rep.saved and rep.backup)

        # (c) 建資料夾時 OSError（monkeypatch os.makedirs）
        root_c = make_install(os.path.join(d, "install_c"))
        capture_exe_c = os.path.join(root_c, "tools", "bin", "Capture.exe")

        def fi_c(*_a, **_k):
            return fake_rep(["PAGE1"], True, capture_exe_c)

        def raise_makedirs(*_a, **_k):
            raise OSError("permission denied（測試注入）")

        with Patch(opt, "_prune_impl", fi_c), \
             Patch(opt.subprocess, "Popen", _raise_popen), \
             Patch(opt.os, "makedirs", raise_makedirs):
            rep = opt.prune(dsn, KEEP, save=True, netlist=True, verbose=False)
        check_true("netlist 閘門 makedirs OSError: rep.netlist.ok=False",
                    rep.netlist is not None and not rep.netlist.ok)
        check_true("netlist 閘門 makedirs OSError: 錯誤內容保留原始訊息",
                    "permission denied" in rep.netlist.errors, rep.netlist.errors)


# ---------------------------------------------------------------------------
# E. pstswp 所在安裝的解析順序
# ---------------------------------------------------------------------------
def test_d4_resolution():
    print("\nTEST: 安裝解析 -- pstswp 所在安裝的解析順序")
    with tmp_workdir() as d:
        # --root 優先，連 find_installs 都不該被呼叫
        explicit = os.path.join(d, "explicit_root")
        os.makedirs(explicit)

        def guard_find_installs():
            raise AssertionError("--root 給定時不該呼叫 find_installs")

        with Patch(opt, "find_installs", guard_find_installs):
            got = opt._resolve_netlist_root(explicit)
        check("安裝解析：--root 優先", os.path.abspath(explicit), got)

        i_a = opt.Install(r"C:\FakeA", r"C:\FakeA\tools\bin\Capture.exe", "none", False)
        i_b = opt.Install(r"C:\FakeB", r"C:\FakeB\tools\bin\Capture.exe", "foreign", True)
        with Patch(opt, "find_installs", lambda: [i_a, i_b]):
            got = opt._resolve_netlist_root(None)
        check("安裝解析：執行中的安裝優先", r"C:\FakeB", got)

        i_a = opt.Install(r"C:\FakeA", r"C:\FakeA\tools\bin\Capture.exe", "ours", False)
        i_b = opt.Install(r"C:\FakeB", r"C:\FakeB\tools\bin\Capture.exe", "foreign", False)
        with Patch(opt, "find_installs", lambda: [i_a, i_b]):
            got = opt._resolve_netlist_root(None)
        check("安裝解析：唯一 ours 優先於唯一有 shim", r"C:\FakeA", got)

        i_a = opt.Install(r"C:\FakeA", r"C:\FakeA\tools\bin\Capture.exe", "foreign", False)
        i_b = opt.Install(r"C:\FakeB", r"C:\FakeB\tools\bin\Capture.exe", "none", False)
        with Patch(opt, "find_installs", lambda: [i_a, i_b]):
            got = opt._resolve_netlist_root(None)
        check("安裝解析：唯一有 shim（沒有 ours 時）", r"C:\FakeA", got)

        i_a = opt.Install(r"C:\FakeA", r"C:\FakeA\tools\bin\Capture.exe", "none", False)
        with Patch(opt, "find_installs", lambda: [i_a]):
            got = opt._resolve_netlist_root(None)
        check("安裝解析：唯一的安裝（沒有任何 shim）", r"C:\FakeA", got)

        i_a = opt.Install(r"C:\FakeA", r"C:\FakeA\tools\bin\Capture.exe", "none", False)
        i_b = opt.Install(r"C:\FakeB", r"C:\FakeB\tools\bin\Capture.exe", "none", False)
        with Patch(opt, "find_installs", lambda: [i_a, i_b]):
            e = expect_raises("安裝解析：兩套都沒 shim 且沒在執行 -> BridgeError",
                               opt.BridgeError,
                               lambda: opt._resolve_netlist_root(None))
        if e is not None:
            check_true("安裝解析：錯誤訊息列出兩個 --root 選項",
                        r'--root "C:\FakeA"' in str(e) and r'--root "C:\FakeB"' in str(e),
                        str(e))

        # pstswp.exe / cfg 不存在 -> 在啟動任何行程之前報錯，Popen 從未被呼叫
        root_no_pstswp = make_install(os.path.join(d, "no_pstswp"), pstswp=False)
        dsn = make_dsn(os.path.join(d, "dsn_dir"), "d4.DSN")
        with Patch(opt, "find_installs",
                   lambda: [opt.Install(root_no_pstswp,
                                         os.path.join(root_no_pstswp, "tools", "bin", "Capture.exe"),
                                         "none", False)]), \
             Patch(opt.subprocess, "Popen", _raise_popen):
            expect_raises("安裝解析：缺 pstswp.exe -> BridgeError（行程從未啟動）",
                          opt.BridgeError,
                          lambda: opt.netlist(dsn, root=None, verbose=False))


def main() -> int:
    global _fail
    test_argv_and_success()
    test_error_reporting_many_errors()
    test_print_netlist_result_dsn_touched_warning()
    test_cli_netlist_error_count()
    test_md5_oserror_prelaunch()
    test_cli_validation()
    test_abort()
    test_popup()
    test_popup_notice_before_press()
    test_stale()
    test_stale_log_popup()
    test_stale_log_success()
    test_stale_log_abort()
    test_stale_log_no_write()
    test_stdio_tolerant_cli()
    test_stdio_tolerant_disabled_reproduces_crash()
    test_timeout()
    test_keyboard_interrupt()
    test_d8_gate()
    test_d8_cannot_start()
    test_d4_resolution()

    print(f"\nPASS={_pass} FAIL={_fail}")
    return 0 if _fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
