#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline regression tests for security fixes in orcad_page_tool.py.

Braces  A .DSN path containing `{` or `}` used to reach `Open {<path>}` on the
    bridge before the brace check in _fwd() ran, so a crafted file or folder
    name could break out of the Tcl braces and run arbitrary Tcl inside Capture.
    Worse, _prune_impl() made its backup copy and ensure_bridge() could
    auto-install the shim and start Capture before anything looked at the path.
    Now scan(), _prune_impl() (and so prune()), _open() and `prune` on the CLI
    reject such a path first. These tests put tripwires on
    socket.create_connection, ensure_bridge, ensure_capture, install,
    find_installs, shutil.copy2 and subprocess.run/Popen, and assert that
    none of them is reached and that no backup file appears.

System32  tasklist / netstat / taskkill used to be launched by bare name. Windows
    looks in the program's own folder and the current folder before System32,
    so a planted tasklist.exe would run instead. Every call site must now pass
    an absolute path under %SystemRoot%\\System32 as argv[0].

Close  kill_capture() and close_capture() hold a process handle, send nothing to
    a process they cannot identify (tasklist failed, unreadable or foreign image
    path), and return True only when the handle says the process has ended. When
    the window list cannot be read, no /F is sent.

Pattern  --pattern goes into `::pp::scan {...}` and `::pp::prune {...}`. Unbalanced
    braces, a lone trailing backslash, control characters and lone surrogates
    must be refused before the backup, before Capture is started or attached,
    and again right before the scan and right before the delete are sent.

Also checks that TCL_LIB and _shim_body() are byte-identical to a baseline
copy of orcad_page_tool.py when PAGE_TOOL_BASELINE points at one (for example
a snapshot taken before a change; without it the check is reported as
skipped, not passed).

Runs entirely offline: never starts Capture.exe or pstswp.exe, never opens a
socket, never touches C:\\Cadence or %LOCALAPPDATA%\\OrcadPageTool. Everything
it creates lives under tempfile.mkdtemp() and is removed before exit.

PAGE_TOOL_UNDER_TEST (optional) points at a different directory holding
orcad_page_tool.py, so the same tests can be run against an older copy to show
that they fail there. Set PYTHONDONTWRITEBYTECODE=1 when doing that so no
__pycache__ is written next to the other copy.

Style follows mock/page_tool_netlist_test.py: check() counters, PASS=n FAIL=m
at the end, exit 0 only if FAIL == 0.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE_TOOL_DIR = os.environ.get("PAGE_TOOL_UNDER_TEST") or \
    os.path.join(os.path.dirname(HERE), "standalone", "page-tool")
sys.path.insert(0, PAGE_TOOL_DIR)

import orcad_page_tool as opt  # noqa: E402

try:
    sys.stdout.reconfigure(errors="backslashreplace")
except Exception:
    pass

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


class Patch:
    """暫時替換 obj.name，離開 with 區塊後還原。"""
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


class Tripwires:
    """把「被拒絕的路徑絕對不該碰到」的東西全部換成會記錄並拋 AssertionError 的函式。

    記錄是必要的：拋出的 AssertionError 有可能被程式裡某個 except 吃掉，光看例外
    型別不夠，要同時看 calls 是不是空的。
    """

    NAMES = [
        (opt.socket, "create_connection"),
        (opt, "ensure_bridge"),
        (opt, "ensure_capture"),
        (opt, "install"),
        (opt, "find_installs"),
        (opt.shutil, "copy2"),
        (opt.subprocess, "run"),
        (opt.subprocess, "Popen"),
    ]

    def __init__(self, allow=()):
        self.calls = []
        self._stack = contextlib.ExitStack()
        self.allow = set(allow)

    def _wire(self, label):
        def f(*a, **k):
            self.calls.append(label)
            raise AssertionError(f"tripwire: {label} 不該被呼叫")
        return f

    def __enter__(self):
        for obj, name in self.NAMES:
            if name in self.allow:
                continue
            label = f"{getattr(obj, '__name__', obj)}.{name}"
            self._stack.enter_context(Patch(obj, name, self._wire(label)))
        return self

    def __exit__(self, *exc):
        self._stack.close()
        return False


class Reached(Exception):
    """正常路徑通過大括號檢查、走到 ensure_bridge 的證據。"""


def _reached(*_a, **_k):
    raise Reached()


@contextlib.contextmanager
def tmp_workdir():
    d = tempfile.mkdtemp(prefix="page_tool_security_test_")
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


def make_file(path: str, size: int = 2048) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(os.urandom(size))
    return path


def listing(root: str) -> list:
    out = []
    for dp, dns, fns in os.walk(root):
        for n in dns + fns:
            out.append(os.path.relpath(os.path.join(dp, n), root))
    return sorted(out)


def run_main(argv):
    """回 (exit code, stdout 內容)。AssertionError（tripwire）不吃掉，往外拋。"""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            rc = opt.main(argv)
        except SystemExit as e:
            rc = e.code if isinstance(e.code, int) else 1
    return rc, buf.getvalue()


def bad_paths(tmp: str) -> list:
    """實際存在的、路徑含大括號的 .DSN（檔名與資料夾名各種位置）。"""
    return [
        make_file(os.path.join(tmp, "bad", "close}brace.DSN")),
        make_file(os.path.join(tmp, "bad", "open{brace.DSN")),
        make_file(os.path.join(tmp, "dir} [exec calc] {x", "a.DSN")),
    ]


# ---------------------------------------------------------------- 大括號
KEEP = "^KEEP_"         # 測試用的保留 pattern（pattern 必填，沒有預設值）


def test_f1_scan_rejects_braces():
    print("\n[大括號] scan() 在任何 bridge 呼叫之前拒絕含大括號的路徑")
    with tmp_workdir() as tmp:
        for p in bad_paths(tmp):
            name = os.path.relpath(p, tmp)
            before = listing(tmp)
            with Tripwires() as tw:
                err = None
                try:
                    opt.scan(p, KEEP, project_type="cancel")
                except Exception as e:
                    err = e
            check(f"scan({name}) 拋 BridgeError", "BridgeError", type(err).__name__)
            check(f"scan({name}) 沒有碰到任何 tripwire", [], tw.calls)
            check(f"scan({name}) 沒有新增任何檔案", before, listing(tmp))


def test_f1_prune_rejects_braces():
    print("\n[大括號] prune()／_prune_impl() 在備份與 ensure_bridge 之前拒絕含大括號的路徑")
    with tmp_workdir() as tmp:
        for p in bad_paths(tmp):
            name = os.path.relpath(p, tmp)
            for fn_name, fn in (("prune", opt.prune), ("_prune_impl", opt._prune_impl)):
                for save in (False, True):
                    before = listing(tmp)
                    with Tripwires() as tw:
                        err = None
                        try:
                            fn(p, KEEP, save=save, backup=True, verbose=False)
                        except Exception as e:
                            err = e
                    tag = f"{fn_name}({name}, save={save})"
                    check(f"{tag} 拋 BridgeError", "BridgeError", type(err).__name__)
                    check(f"{tag} 沒有碰到任何 tripwire", [], tw.calls)
                    check(f"{tag} 沒有產生備份或任何檔案", before, listing(tmp))


def test_f1_open_rejects_braces():
    print("\n[大括號] _open() 本身也擋（第二道）")
    sent = []
    with Patch(opt, "tcl", lambda s, timeout=0: sent.append(s) or ""):
        for p in (r"D:\x\a}b.DSN", r"D:\x{y\a.DSN"):
            err = None
            try:
                opt._open(os.path.abspath(p))
            except Exception as e:
                err = e
            check(f"_open({p}) 拋 BridgeError", "BridgeError", type(err).__name__)
        check("_open 被拒絕時一個 Tcl 都沒送", [], sent)


def test_f1_cli_rejects_braces():
    print("\n[大括號] CLI prune（dry run／--commit／--commit --save）回 2，清楚的中文訊息")
    with tmp_workdir() as tmp:
        for p in bad_paths(tmp):
            name = os.path.relpath(p, tmp)
            for extra in ([], ["--commit"], ["--commit", "--save"]):
                before = listing(tmp)
                with Tripwires() as tw, Patch(opt, "scan", _reached), \
                        Patch(opt, "prune", _reached):
                    try:
                        rc, out = run_main(["prune", p, "--pattern", KEEP] + extra)
                    except (AssertionError, Reached) as e:
                        rc, out = f"raised {type(e).__name__}", ""
                tag = f"prune {name} {' '.join(extra) or '(dry run)'}"
                check(f"{tag} -> exit 2", 2, rc)
                check_true(f"{tag} 訊息說明大括號",
                           "大括號" in out and "拒絕處理" in out, out.strip()[:200])
                check(f"{tag} 沒有碰到任何 tripwire", [], tw.calls)
                check(f"{tag} 沒有產生備份或任何檔案", before, listing(tmp))


def test_f1_normal_paths_still_pass():
    print("\n[大括號] 正常路徑（含空白與中文）照舊通過")
    with tmp_workdir() as tmp:
        dsn = make_file(os.path.join(tmp, "設計 資料夾", "測試 頁 T01.DSN"))
        fwd = opt._fwd(dsn)
        check("_fwd 正常路徑轉正斜線", os.path.abspath(dsn).replace("\\", "/"), fwd)

        sent = []
        with Patch(opt, "tcl", lambda s, timeout=0: sent.append(s) or ""):
            opt._open(dsn)
        check("_open 送出的 Tcl 跟修改前的格式相同",
              ["Open {%s}" % os.path.abspath(dsn).replace("\\", "/")], sent)

        # scan：過了檢查才會走到 ensure_bridge
        with Tripwires(allow={"ensure_bridge"}) as tw, Patch(opt, "ensure_bridge", _reached):
            err = None
            try:
                opt.scan(dsn, KEEP)
            except Exception as e:
                err = e
        check("scan(正常路徑) 通過檢查、走到 ensure_bridge", "Reached", type(err).__name__)
        check("scan(正常路徑) 沒有碰到其他 tripwire", [], tw.calls)

        # _prune_impl：備份照舊產生、md5 相同，然後走到 ensure_bridge
        before = set(os.listdir(os.path.dirname(dsn)))
        with Tripwires(allow={"ensure_bridge", "copy2"}) as tw, \
                Patch(opt, "ensure_bridge", _reached):
            err = None
            try:
                opt._prune_impl(dsn, KEEP, backup=True, verbose=False)
            except Exception as e:
                err = e
        check("_prune_impl(正常路徑) 通過檢查、走到 ensure_bridge", "Reached", type(err).__name__)
        check("_prune_impl(正常路徑) 沒有碰到其他 tripwire", [], tw.calls)
        new = sorted(set(os.listdir(os.path.dirname(dsn))) - before)
        check_true("_prune_impl(正常路徑) 照舊產生一份備份",
                   len(new) == 1 and new[0].startswith("測試 頁 T01_backup_"), new)
        if len(new) == 1:
            check("備份內容與原檔相同", opt._md5(dsn),
                  opt._md5(os.path.join(os.path.dirname(dsn), new[0])))

        # CLI dry run：正常路徑照舊交給 scan
        with Tripwires() as tw, Patch(opt, "scan", lambda *a, **k: []):
            rc, out = run_main(["prune", dsn, "--pattern", KEEP])
        check("CLI dry run(正常路徑) -> exit 0", 0, rc)
        check_true("CLI dry run(正常路徑) 沒有大括號訊息", "大括號" not in out)
        check("CLI dry run(正常路徑) 沒有碰到任何 tripwire", [], tw.calls)


# ---------------------------------------------------------------- System32
def expected_sys32(name: str) -> str:
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", name + ".exe")


class FakeRun:
    """假的 subprocess.run：記下 argv，依 argv[0] 的檔名回假輸出。"""

    def __init__(self, pid=1234):
        self.pid = pid
        self.alive = True
        self.argvs = []

    def __call__(self, argv, *a, **k):
        self.argvs.append(list(argv))
        base = os.path.basename(argv[0]).lower()
        out = ""
        if base.startswith("tasklist"):
            if self.alive:
                out = f'"Capture.exe","{self.pid}","Console","1","100,000 K"\n'
        elif base.startswith("netstat"):
            out = ("\nActive Connections\n\n  Proto  Local Address  Foreign Address  State  PID\n"
                   f"  TCP    127.0.0.1:{opt.BRIDGE_PORT}  0.0.0.0:0  LISTENING  {self.pid}\n")
        elif base.startswith("taskkill"):
            if "/F" in argv or not self.kill_needs_force:
                self.alive = False
        return type("R", (), {"stdout": out, "returncode": 0})()

    kill_needs_force = False

    def taskkills(self):
        return [a[1:] for a in self.argvs if os.path.basename(a[0]).lower() == "taskkill.exe"]

    @contextlib.contextmanager
    def as_process(self, image=r"C:\X\tools\bin\Capture.exe", prompt=False, open_error=0, launched=True):
        """讓 pid 看起來是一個活著的 Capture：handle、執行檔路徑、對話框與時鐘都是假的。

        open_error 非 0：handle 開不起來，GetLastError 是這個值。launched：是不是這次操作自己啟動的。"""
        clock = [1000000.0]
        dialog = type("D", (), {"hay": "OrCAD Capture / Do you want to save changes?"})()

        def sleep(s):
            clock[0] += s
        with contextlib.ExitStack() as st:
            for obj, name, value in (
                    (opt, "_launched", type("P", (), {"pid": self.pid})() if launched else None),
                    (opt.subprocess, "run", self),
                    (opt, "_open_process_hold", lambda pid: (None, open_error) if open_error else (pid, 0)),
                    (opt, "_held_exited", lambda h: not self.alive),
                    (opt, "_held_image", lambda h: image),
                    (opt, "_close_hold", lambda h: None),
                    (opt, "dialogs", lambda pid: [dialog] if prompt else []),
                    (opt.time, "time", lambda: clock[0]),
                    (opt.time, "sleep", sleep)):
                st.enter_context(Patch(obj, name, value))
            st.enter_context(Patch(opt, "_held_running", lambda h: self.alive))
            yield self


def _check_argv0(tag, fake, names):
    got = [(os.path.basename(a[0]).lower(), a[0]) for a in fake.argvs]
    check_true(f"{tag}: 至少呼叫了一次", len(got) > 0)
    for base, argv0 in got:
        name = base[:-4] if base.endswith(".exe") else base
        check_true(f"{tag}: {name} 在允許清單內", name in names, argv0)
        check(f"{tag}: {name} 用 System32 完整路徑", expected_sys32(name), argv0)
        check_true(f"{tag}: {name} 是絕對路徑", os.path.isabs(argv0), argv0)


def test_f4_helpers_use_system32():
    print("\n[System32] tasklist／netstat／taskkill 一律以 System32 完整路徑啟動")

    fake = FakeRun()
    with Tripwires(allow={"run"}) as tw, Patch(opt.subprocess, "run", fake):
        pids = opt.capture_pids()
    check("capture_pids 回傳值不變", [1234], pids)
    _check_argv0("capture_pids", fake, {"tasklist"})
    check("capture_pids 沒碰其他 tripwire", [], tw.calls)

    fake = FakeRun()
    with Tripwires(allow={"run"}) as tw, Patch(opt.subprocess, "run", fake):
        owner = opt.port_owner_pid()
    check("port_owner_pid 回傳值不變", 1234, owner)
    _check_argv0("port_owner_pid", fake, {"netstat"})
    check("port_owner_pid 沒碰其他 tripwire", [], tw.calls)

    fake = FakeRun()
    with Tripwires(allow={"run"}) as tw, Patch(opt.subprocess, "run", fake):
        bp = opt.bridge_pid()
    check("bridge_pid 回傳值不變", 1234, bp)
    _check_argv0("bridge_pid", fake, {"tasklist", "netstat"})

    # kill_capture（只給這次自己啟動的）：timeout=0 讓它跳過溫和關，直接走到 /F 那一次，兩個 taskkill 都要驗
    fake = FakeRun()
    fake.kill_needs_force = True
    with Tripwires(allow={"run"}) as tw, fake.as_process():
        ok = opt.kill_capture(1234, timeout=0.0)
    check("kill_capture 回 True", True, ok)
    kills = [a for a in fake.argvs if os.path.basename(a[0]).lower() == "taskkill.exe"]
    check("kill_capture 兩次 taskkill 的參數不變",
          [["/PID", "1234", "/T"], ["/PID", "1234", "/T", "/F"]], [a[1:] for a in kills])
    _check_argv0("kill_capture", fake, {"tasklist", "taskkill"})
    check("kill_capture 沒碰其他 tripwire", [], tw.calls)

    fake = FakeRun()
    with Tripwires(allow={"run"}) as tw, fake.as_process():
        ok = opt.close_capture(1234)
    check("close_capture 回 True", True, ok)
    kills = [a for a in fake.argvs if os.path.basename(a[0]).lower() == "taskkill.exe"]
    check("close_capture 的 taskkill 參數（不含 /F，也不含 /T）", [["/PID", "1234"]],
          [a[1:] for a in kills])
    _check_argv0("close_capture", fake, {"tasklist", "taskkill"})
    check("close_capture 沒碰其他 tripwire", [], tw.calls)


def test_f4_systemroot_env():
    print("\n[System32] 路徑取自 SystemRoot，沒設就退回 C:\\Windows")
    if not hasattr(opt, "_sys32"):
        check_true("orcad_page_tool 有 _sys32()", False)
        return
    old = os.environ.get("SystemRoot")
    try:
        os.environ["SystemRoot"] = r"X:\FakeRoot"
        check("SystemRoot 有設", r"X:\FakeRoot\System32\tasklist.exe", opt._sys32("tasklist"))
        del os.environ["SystemRoot"]
        check("SystemRoot 沒設", r"C:\Windows\System32\taskkill.exe", opt._sys32("taskkill"))
    finally:
        if old is None:
            os.environ.pop("SystemRoot", None)
        else:
            os.environ["SystemRoot"] = old


def test_f4_no_bare_names_in_source():
    print("\n[System32] 原始碼裡沒有以裸名啟動的 tasklist／netstat／taskkill")
    src = open(opt.__file__, encoding="utf-8").read()
    hits = re.findall(r"""\[\s*["'](?:tasklist|netstat|taskkill)(?:\.exe)?["']""", src, re.I)
    check("裸名 argv[0] 的數量", [], hits)


# ---------------------------------------------------------------- 關閉函式只在證實結束時回成功
_REAL_DIALOGS = opt.dialogs


def test_close_needs_proof():
    print("\n[關閉] kill_capture／close_capture：沒有證實行程結束就回失敗；不該送的 taskkill 一次都不送")
    both = (("kill_capture", opt.kill_capture), ("close_capture", opt.close_capture))

    for name, fn in both:
        fake = FakeRun()

        def broken(argv, *a, fake=fake, **k):
            if os.path.basename(argv[0]).lower() == "tasklist.exe":
                raise OSError("tasklist missing")
            return fake(argv, *a, **k)
        with fake.as_process(), Patch(opt.subprocess, "run", broken):
            check(f"{name}：tasklist 失敗 -> 失敗", False, fn(1234))
        check(f"{name}：tasklist 失敗，沒有送 taskkill", [], fake.taskkills())

        for label, image in (("別的程式", r"C:\Games\Capture.exe"), ("讀不到路徑", "")):
            fake = FakeRun()
            with fake.as_process(image=image):
                check(f"{name}：認不出行程（{label}）-> 失敗", False, fn(1234))
            check(f"{name}：認不出行程（{label}），沒有送 taskkill", [], fake.taskkills())

        fake = FakeRun()
        with fake.as_process(open_error=5):
            check(f"{name}：handle 開不起來（拒絕存取）-> 失敗", False, fn(1234))
        check(f"{name}：handle 開不起來，沒有送 taskkill", [], fake.taskkills())
        fake = FakeRun()
        fake.alive = False
        with fake.as_process(open_error=87):
            check(f"{name}：PID 已經不存在 -> 成功", True, fn(1234))
        fake = FakeRun()
        fake.alive = False
        with fake.as_process():
            check(f"{name}：握住的 handle 已經結束 -> 成功", True, fn(1234))
        check(f"{name}：已經結束就不送 taskkill", [], fake.taskkills())

        # tasklist 看不到它了，但 handle 說還沒結束：不能當成關掉了
        fake = FakeRun()
        seen = []

        def vanishing(argv, *a, fake=fake, seen=seen, **k):
            base = os.path.basename(argv[0]).lower()
            if base == "tasklist.exe" and seen:
                return type("R", (), {"stdout": "", "returncode": 0})()
            if base == "taskkill.exe":
                seen.append(1)
                fake.argvs.append(list(argv))
                return type("R", (), {"stdout": "", "returncode": 0})()
            return fake(argv, *a, **k)
        with fake.as_process(), Patch(opt.subprocess, "run", vanishing):
            check(f"{name}：從清單消失但 handle 還沒結束 -> 失敗", False, fn(1234, timeout=2.0))

    fake = FakeRun()
    fake.kill_needs_force = True
    with fake.as_process(prompt=True):
        check("kill_capture：跳出存檔問句 -> 失敗", False, opt.kill_capture(1234))
    check("kill_capture：跳出存檔問句，不送 /F", [["/PID", "1234", "/T"]], fake.taskkills())
    fake = FakeRun()
    fake.kill_needs_force = True
    with fake.as_process(prompt=True):
        check("close_capture：跳出存檔問句 -> 失敗", False, opt.close_capture(1234))
    check("close_capture：跳出存檔問句，只送過一次溫和關閉", [["/PID", "1234"]], fake.taskkills())
    fake = FakeRun()
    fake.kill_needs_force = True

    def unreadable(pid):
        raise OSError("EnumWindows failed")
    with fake.as_process(), Patch(opt, "dialogs", unreadable):
        check("kill_capture：讀不到對話框 -> 失敗", False, opt.kill_capture(1234))
    check("kill_capture：讀不到對話框，不送 /F", [["/PID", "1234", "/T"]], fake.taskkills())

    # 在 EnumWindows 這一層失敗：清單不完整，不能當成「沒有存檔問句」
    for label, result, want in (("EnumWindows 失敗", 0, False), ("EnumWindows 成功、沒有問句", 1, True)):
        fake = FakeRun()
        fake.kill_needs_force = True
        with fake.as_process(), Patch(opt, "dialogs", _REAL_DIALOGS), \
                Patch(opt.user32, "EnumWindows", lambda cb, lp, result=result: result):
            check(f"kill_capture：{label} -> {'成功' if want else '失敗'}", want, opt.kill_capture(1234))
        check(f"kill_capture：{label}，{'逾時才送 /F' if want else '不送 /F'}",
              [["/PID", "1234", "/T"]] + ([["/PID", "1234", "/T", "/F"]] if want else []), fake.taskkills())


_REAL_HELD = {n: getattr(opt, n, None) for n in ("_held_exited", "_held_running")}


def test_force_only_when_sure():
    print("\n[關閉] 強制結束只用在這次自己啟動的、而且確定還在執行的 Capture")
    fake = FakeRun()
    fake.kill_needs_force = True
    with fake.as_process(launched=False):
        check("kill_capture：不是這次啟動的，關不掉 -> 失敗", False, opt.kill_capture(1234))
    check("kill_capture：不是這次啟動的，只送一次溫和關閉，沒有 /T 與 /F", [["/PID", "1234"]], fake.taskkills())
    fake = FakeRun()
    with fake.as_process(launched=False):
        check("kill_capture：不是這次啟動的，溫和關閉就結束 -> 成功", True, opt.kill_capture(1234))
    check("kill_capture：不是這次啟動的，結束了也沒有 /T", [["/PID", "1234"]], fake.taskkills())

    # WaitForSingleObject 在送出溫和關閉之後開始回 WAIT_FAILED：查不出狀態，不送 /F
    fake = FakeRun()
    fake.kill_needs_force = True
    asked = []

    def wait(h, ms):
        asked.append(h)
        return 0xFFFFFFFF if fake.taskkills() else 0x102
    with fake.as_process(), Patch(opt._k32, "WaitForSingleObject", wait), contextlib.ExitStack() as st:
        for n, real in _REAL_HELD.items():
            st.enter_context(Patch(opt, n, real))
        check("kill_capture：查不出行程狀態 -> 失敗", False, opt.kill_capture(1234))
    check_true("kill_capture：查不出行程狀態，前提是真的問過 handle", len(asked) > 2, asked)
    check("kill_capture：查不出行程狀態，不送 /F", [["/PID", "1234", "/T"]], fake.taskkills())


def test_pilot_enum_failure():
    print("\n[自動駕駛] EnumWindows 失敗時照舊處理已經列到的對話框")
    pressed = []
    rounds = []

    class AboutBox:
        title, text, hay = "About OrCAD Capture", "", "About OrCAD Capture / "
        buttons = [(1, "OK")]

        def __init__(self, hwnd):
            self.hwnd = hwnd

        def bid(self, label):
            return 1

        def press(self, cid):
            pressed.append((self.hwnd, cid))
    pilot = opt.DialogPilot(77, interval=0.0)

    def partial(cb, lp):
        rounds.append(1)
        if len(rounds) >= 3:
            pilot._stop.set()
        cb(4242, 0)
        return 0
    with Patch(opt, "_pid_of", lambda h: 77), Patch(opt, "_cls", lambda h: opt.DLG_CLASS), \
            Patch(opt, "Dialog", AboutBox), Patch(opt.user32, "IsWindowVisible", lambda h: 1), \
            Patch(opt.user32, "EnumWindows", partial):
        pilot.run()                       # 直接在這個執行緒跑，第三輪停
    check("已經列到的框照樣按一次", [(4242, 1)], pressed)


# ---------------------------------------------------------------- pattern
BAD_PATTERNS = ["}", "{", "\\", "\\\\}", "a} ; exit ; {", "a\\\\\\", "}{", "a\nb", "a\tb", "\x00", "a\x7f", "\x85",
                "\ud800", "a\udc00b"]
GOOD_PATTERNS = ["x{2}", "\\{", "\\}", "^KEEP_", "a{1,3}b", "\\\\", "(a|b){2}c", "^電源_", "\U0001f600"]


def test_pattern_problem():
    print("\n[pattern] 大括號不成對、結尾單獨的反斜線、控制字元與落單的 surrogate：送出之前就拒絕")
    problem = getattr(opt, "_pattern_problem", None)
    check_true("orcad_page_tool 有 _pattern_problem()", problem is not None)
    if problem is not None:
        for p in GOOD_PATTERNS:
            check(f"放行 {p!a}", None, problem(p))
        for p in BAD_PATTERNS:
            check_true(f"拒絕 {p!a}", bool(problem(p)))
    with tmp_workdir() as tmp:
        dsn = make_file(os.path.join(tmp, "pat.DSN"))
        for p in BAD_PATTERNS:
            calls = (("scan", lambda: opt.scan(dsn, p)),
                     ("prune", lambda: opt.prune(dsn, p, save=True, verbose=False)),
                     ("_prune_impl", lambda: opt._prune_impl(dsn, p, save=True, verbose=False)))
            for name, call in calls:
                before = listing(tmp)
                err = None
                with Tripwires() as tw:
                    try:
                        call()
                    except Exception as e:
                        err = e
                tag = f"{name}(pattern={p!a})"
                check(f"{tag} 拋 BridgeError", "BridgeError", type(err).__name__)
                check(f"{tag} 沒有啟動或接上 Capture，也沒有連線", [], tw.calls)
                check(f"{tag} 沒有建立備份", before, listing(tmp))
            for extra in ([], ["--commit", "--save"]):
                before = listing(tmp)
                with Tripwires() as tw, Patch(opt, "scan", _reached), Patch(opt, "prune", _reached):
                    try:
                        rc, out = run_main(["prune", dsn, "--pattern=" + p] + extra)
                    except (AssertionError, Reached) as e:
                        rc, out = f"raised {type(e).__name__}", ""
                tag = f"CLI --pattern={p!a} {' '.join(extra) or '(dry run)'}"
                check(f"{tag} -> 結束碼 2", 2, rc)
                check_true(f"{tag} 訊息說明拒絕處理", "拒絕處理" in out, out[:200])
                check(f"{tag} 沒有碰到任何 tripwire", [], tw.calls)
                check(f"{tag} 沒有建立備份", before, listing(tmp))
        for p in GOOD_PATTERNS:
            with Tripwires(allow={"ensure_bridge"}), Patch(opt, "ensure_bridge", _reached):
                err = None
                try:
                    opt.scan(dsn, p)
                except Exception as e:
                    err = e
            check(f"scan(pattern={p!a}) 通過檢查、走到 ensure_bridge", "Reached", type(err).__name__)

    print("\n[pattern] 送出掃描與刪頁之前再擋一次")
    sent = []
    with Patch(opt, "tcl", lambda s, timeout=0: sent.append(s) or ""):
        for p in ("}", "a} ; exit ; {", "\\"):
            err = None
            try:
                opt._scan(p, False)
            except Exception as e:
                err = e
            check(f"_scan({p!a}) 拋 BridgeError", "BridgeError", type(err).__name__)
        check("_scan 被拒絕時一個 Tcl 都沒送", [], sent)
        for p in ("}", "a} ; exit ; {", "\\"):
            err = None
            try:
                opt._delete_pages(p, "C:/x.DSN")
            except Exception as e:
                err = e
            check(f"_delete_pages({p!a}) 拋 BridgeError", "BridgeError", type(err).__name__)
        check("_delete_pages 被拒絕時一個 Tcl 都沒送", [], sent)
        try:
            opt._delete_pages("x{2}", "C:/x.DSN")
        except Exception as e:
            sent.append(repr(e))
        check("_delete_pages 合法的 pattern 照原樣送出", ["::pp::prune {x{2}} {C:/x.DSN}"], sent)


# ---------------------------------------------------------------- CLI 的說明與提示
def test_help_and_dbk():
    print("\n[CLI] prune --help 的 usage 把 --pattern 標成必填")
    rc, out = run_main(["prune", "--help"])
    usage = " ".join(out.split("positional arguments")[0].split())
    check("prune --help 結束碼 0", 0, rc)
    check_true("usage 有 --pattern PATTERN", "--pattern PATTERN" in usage, usage)
    check_true("usage 沒有把 --pattern 放在中括號裡", "[--pattern" not in usage, usage)
    check_true("其他選項仍在中括號裡", "[--commit]" in usage and "[--root ROOT]" in usage, usage)

    print("\n[CLI] 這次真的存檔才提到 _0.DBK")
    with tmp_workdir() as tmp:
        dsn = make_file(os.path.join(tmp, "d.DSN"))
        make_file(os.path.join(tmp, "d_0.DBK"))
        # 第三組：加了 --save 但沒有要刪的頁，這次沒有存檔，旁邊的 _0.DBK 是以前留下的
        for save, saved in ((False, False), (True, True), (True, False)):
            tag = f"{'有' if save else '沒有'} --save、saved={saved}"
            rep = opt.PruneReport()
            rep.saved = rep.verified = saved
            with Patch(opt, "_prune_impl", lambda *a, rep=rep, **k: rep):
                rc, out = run_main(["prune", dsn, "--pattern", KEEP, "--commit"] + (["--save"] if save else []))
            check(f"{tag}：結束碼", 1 if save and not saved else 0, rc)
            check(f"{tag}：有沒有提到 _0.DBK", saved, "_0.DBK" in out)
            check(f"{tag}：提到時請使用者先看修改時間，不說它就是原檔", (saved, False),
                  ("要用之前先看修改時間" in out, "一份原檔" in out))

    print("\n[CLI] --help 的說明和行為相符")
    text = {c: "".join(run_main([c, "--help"] if c else ["--help"])[1].split()) for c in ("", "uninstall", "prune")}
    check_true("主說明：強制結束會連同子行程", "強制結束它自己啟動的Capture（連同它的子行程）" in text[""], text[""])
    check_true("uninstall：空白或無效的 --root 會被拒絕，別的帳號裝的也會刪除",
               "空白或無效的路徑會被拒絕" in text["uninstall"] and "別的帳號裝的shim也會刪除" in text["uninstall"] and
               "等於沒給" not in text["uninstall"] and "刪除失敗也會顯示已移除" not in text["uninstall"], text["uninstall"])
    check_true("prune：dry run 用 cancel 的理由只說不建 .opj",
               "不會在設計資料夾建立.opj" in text["prune"] and "留下任何東西" not in text["prune"], text["prune"])
    check_true("prune：--ephemeral 執行期間 9925 一樣開著", "執行期間9925一樣開著；加了--keep-open，" in text["prune"], text["prune"])
    with Patch(opt, "PAYLOAD_TCL", os.path.abspath(__file__)):
        rc, out = run_main(["install", "--once"])
    check_true("install --once：印出 port 開多久、誰連得到、能做什麼",
               rc == 0 and "貼上之後到關掉這個 Capture 為止，127.0.0.1:9925 會開著，沒有身分驗證" in out and
               "以你的身分執行任意 Tcl" in out, out)


# ---------------------------------------------------------------- 位元組對等
def test_tcl_and_shim_unchanged():
    print("\n[不變量] TCL_LIB 與 _shim_body() 跟基準版本位元組相同")
    base_path = os.environ.get("PAGE_TOOL_BASELINE")
    if not base_path:
        print("  skip PAGE_TOOL_BASELINE 沒有設定，這一項沒有檢查（不算 PASS）")
        return
    spec = importlib.util.spec_from_file_location("_opt_baseline", base_path)
    base = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(base)
    check_true("基準檔不是被測的同一個檔",
               os.path.normcase(os.path.abspath(base.__file__)) !=
               os.path.normcase(os.path.abspath(opt.__file__)))
    check("TCL_LIB 位元組相同", base.TCL_LIB.encode("utf-8"), opt.TCL_LIB.encode("utf-8"))
    check("_shim_body() 位元組相同（本機的 INSTALLED_TCL）",
          base._shim_body().encode("utf-8"), opt._shim_body().encode("utf-8"))
    probe = r"X:\含 空白\與中文\capbridge.tcl"
    with Patch(base, "INSTALLED_TCL", probe), Patch(opt, "INSTALLED_TCL", probe):
        check("_shim_body() 位元組相同（固定的測試路徑）",
              base._shim_body().encode("utf-8"), opt._shim_body().encode("utf-8"))


# ---------------------------------------------------------------- 1.3.0 --ephemeral
def test_ephemeral_helpers():
    print("\n[1.3.0] --ephemeral 的輔助函式：netstat 走 System32、nonce 取自 secrets、一次性檔用 O_EXCL")
    fake = FakeRun()
    with Tripwires(allow={"run"}) as tw, Patch(opt.subprocess, "run", fake):
        addrs = opt._listener_addrs(1234)
    check("_listener_addrs 解析 netstat", [f"127.0.0.1:{opt.BRIDGE_PORT}"], addrs)
    _check_argv0("_listener_addrs", fake, {"netstat"})
    check("_listener_addrs 的參數（含 IPv6，不限 -p TCP）", [["-ano"]], [a[1:] for a in fake.argvs])
    check("_listener_addrs 沒碰其他 tripwire", [], tw.calls)

    def boom(*a, **k):
        raise OSError("netstat missing")
    with Patch(opt.subprocess, "run", boom):
        check("netstat 失敗：查不到任何位址（fail closed）", [], opt._listener_addrs(1234))

    seen = []
    real = opt.secrets.token_hex
    with Patch(opt.secrets, "token_hex", lambda n: seen.append(n) or real(n)):
        n = opt._new_nonce()
    check("nonce 取自 secrets.token_hex(8)", [8], seen)
    check_true("nonce 是 16 位小寫十六進位", re.fullmatch(r"[0-9a-f]{16}", n) is not None, n)

    with tmp_workdir() as d:
        name = "orcad_page_tool_once_00000000000000aa.tcl"
        p = opt._write_once_file(d, name, b"x\r\n")
        check("一次性檔寫在指定的資料夾", os.path.join(d, name), p)
        try:
            opt._write_once_file(d, name, b"y\r\n")
            check_true("已存在就失敗（O_EXCL），不覆蓋", False)
        except opt.BridgeError:
            check("已存在就失敗（O_EXCL），不覆蓋", b"x\r\n", open(p, "rb").read())
    src = open(opt.__file__, encoding="utf-8").read()
    check_true("原始碼：一次性檔用 O_CREAT | O_EXCL", "os.O_RDWR | os.O_CREAT | os.O_EXCL" in src)
    check_true("原始碼：殘留清理用 lstat（_reparse_state）判斷一般檔",
               "if _reparse_state(e) != 1 or os.path.isdir(e):" in src)


def test_undecodable_system_output():
    """tasklist 與 netstat 的說明文字用主控台字碼頁（例如 cp950）。Python 在 UTF-8 模式下解不開那些字，
    這時只能略過那些字，不能中斷，也不能把「有 Capture 在跑」讀成沒有。"""
    print("\nTEST: 系統指令的輸出含有解不開的字")
    note = "資訊: 沒有執行中的工作符合指定的準則。\r\n".encode("cp950")
    row = b'"Capture.exe","4321","Console","2","300,000 K"\r\n'
    net = "使用中連線\r\n".encode("cp950") + b"  TCP    127.0.0.1:9925    0.0.0.0:0    LISTENING    4321\r\n"

    def utf8_mode(raw):
        def run(cmd, **kw):
            # subprocess.run 在 UTF-8 模式下的行為：解碼失敗時讀取執行緒中斷，stdout 是 None
            try:
                text = raw.decode("utf-8", kw.get("errors") or "strict")
            except UnicodeDecodeError:
                text = None
            return opt.subprocess.CompletedProcess(cmd, 0, text, "")
        return run

    def value(fn, *a):
        try:
            return fn(*a)
        except Exception as e:
            return type(e).__name__

    with Patch(opt.subprocess, "run", utf8_mode(note)):
        check("沒有 Capture：capture_pids 回空清單", [], value(opt.capture_pids))
        check("沒有 Capture：_session_capture_candidates 回空清單", [], value(opt._session_capture_candidates))
    with Patch(opt.subprocess, "run", utf8_mode(note + row)), Patch(opt, "process_exe", lambda pid: "X"):
        check("有 Capture：capture_pids 讀得到", [4321], value(opt.capture_pids))
        check("有 Capture：_session_capture_candidates 讀得到", [(4321, 2, "X")], value(opt._session_capture_candidates))
    with Patch(opt.subprocess, "run", utf8_mode(net)):
        check("port_owner_pid 讀得到持有者", 4321, value(opt.port_owner_pid))
        check("_listener_addrs 讀得到位址", ["127.0.0.1:9925"], value(opt._listener_addrs, 4321))


def main() -> int:
    payload_dir = os.path.join(os.environ.get("LOCALAPPDATA", ""), "OrcadPageTool")
    existed = os.path.exists(payload_dir)
    print(f"module under test: {opt.__file__}")

    test_f1_scan_rejects_braces()
    test_f1_prune_rejects_braces()
    test_f1_open_rejects_braces()
    test_f1_cli_rejects_braces()
    test_f1_normal_paths_still_pass()
    test_f4_helpers_use_system32()
    test_f4_systemroot_env()
    test_f4_no_bare_names_in_source()
    test_close_needs_proof()
    test_force_only_when_sure()
    test_pilot_enum_failure()
    test_pattern_problem()
    test_help_and_dbk()
    test_tcl_and_shim_unchanged()
    test_ephemeral_helpers()
    test_undecodable_system_output()

    if not existed:
        check("%LOCALAPPDATA%\\OrcadPageTool 仍然不存在", False, os.path.exists(payload_dir))

    print(f"\nPASS={_pass} FAIL={_fail}")
    return 0 if _fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
