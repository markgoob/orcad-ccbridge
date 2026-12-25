#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline tests for `prune --root ROOT` (page-tool 1.2.0) and `prune --root ROOT
--ephemeral` (1.3.0, test_eph_*) in orcad_page_tool.py.

Covers the acceptance cases (a)-(j) of `prune --root` on both the dry-run
path (scan) and the commit path (_prune_impl / prune), plus the actual CLI
output of the fixed messages with --root:

  (a)  several installs, another one has our shim, ROOT has none
       -> install only into ROOT, launch ROOT\\tools\\bin\\Capture.exe
  (b)  a running Capture belongs to another install -> exit 2, no install, no launch
  (c)  the running Capture is ROOT's -> attach to it
  (d)  ROOT missing / no Capture.exe / junction on the path -> exit 2, nothing
       touched, no _backup_*.DSN even with --commit
  (e)  ROOT has someone else's shim -> exit 2
  (e2) shim has our marker but loads another payload -> exit 2
  (f)  without --root the calls keep the 1.1.0 shape (the other test files
       still pass unchanged)
  (g)  9925 answers but the owner is not the Capture we launched or attached
       -> exit 2, no page-delete Tcl sent
  (h)  the Capture attached on the --save reopen belongs to another install -> exit 2
  (i)  uninstall --root removes a shim outside the scanned folders
  (j)  nothing running, ROOT already has our shim (strict), another install too
       -> no install, launch ROOT

Everything is faked by monkeypatching module functions: capture_pids,
process_exe, bridge_pid, bridge_alive, subprocess.Popen (returns a fake PID,
starts nothing), kill_capture, close_capture, close_page_windows, tcl,
DialogPilot. The test_reopen_* and test_install_verify cases use the real close
functions with fake taskkill, process handles, dialogs and clock (CloseEnv), and
test_page_window_list uses the real close_page_windows with fake windows. Two exceptions to
"starts nothing": test_eph_close_launched_real_handle briefly starts real
System32\\PING.EXE processes as stand-ins for a Capture and ends them.
test_uninstall_without_localappdata runs uninstall in child Python processes that
only see a fake Cadence tree and a copy of the tool under tempfile.mkdtemp(). The fake
Cadence trees and the fake INSTALL_DIR live under tempfile.mkdtemp(). Never
starts Capture.exe or pstswp.exe, never opens a socket, never touches
C:\\Cadence, D:\\Cadence or the real %LOCALAPPDATA%\\OrcadPageTool.

Prints PASS=n FAIL=m; exit 0 only if FAIL == 0.
"""
from __future__ import annotations

import _winapi
import contextlib
import io
import itertools
import os
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE_TOOL_DIR = os.environ.get("PAGE_TOOL_UNDER_TEST") or \
    os.path.join(os.path.dirname(HERE), "standalone", "page-tool")
sys.path.insert(0, PAGE_TOOL_DIR)

import orcad_page_tool as opt  # noqa: E402

try:
    sys.stdout.reconfigure(errors="backslashreplace")
except Exception:
    pass

US = "\x1f"
OWN_SESSION = 7
_REAL_RUN = subprocess.run
KEEP = "^KEEP_"         # 測試用的保留 pattern（pattern 必填，沒有預設值）
_pass = 0
_fail = 0


def check(name, want, got):
    global _pass, _fail
    if want == got:
        _pass += 1
        print(f"  ok   {name}")
    else:
        _fail += 1
        print(f"  FAIL {name}\n       expected: {want!r}\n       actual  : {got!r}")


def check_true(name, cond, detail=""):
    global _pass, _fail
    if cond:
        _pass += 1
        print(f"  ok   {name}")
    else:
        _fail += 1
        d = repr(detail)
        print(f"  FAIL {name}" + (f"  ({d[:1500]})" if detail != "" else ""))


class Patch:
    _MISSING = object()

    def __init__(self, obj, name, value):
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


class Tripped(AssertionError):
    pass


def make_dsn(d, name="root.DSN", size=4096):
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, name)
    with open(p, "wb") as f:
        f.write(os.urandom(size))
    return p


def make_install(root, capture=True, autoload=True, shim=None):
    os.makedirs(os.path.join(root, "tools", "bin"), exist_ok=True)
    os.makedirs(os.path.join(root, "tools", "capture"), exist_ok=True)
    if capture:
        open(os.path.join(root, "tools", "bin", "Capture.exe"), "wb").close()
    open(os.path.join(root, "tools", "bin", "pstswp.exe"), "wb").close()
    if autoload or shim is not None:
        os.makedirs(os.path.join(root, opt.AUTOLOAD_REL), exist_ok=True)
        if shim == "foreign":
            with open(os.path.join(root, opt.SHIM_REL), "wb") as f:
                f.write(b"third party shim, not ours")
    return root


def capture_exe_of(root):
    return os.path.join(root, "tools", "bin", "Capture.exe")


def shim_of(root):
    return os.path.join(root, opt.SHIM_REL)


def strict_shim_bytes():
    return opt._shim_body().encode("utf-8")


def backups(dsn):
    d = os.path.dirname(dsn)
    return [n for n in os.listdir(d) if "_backup_" in n and n.upper().endswith(".DSN")]


def listing(root):
    out = []
    if not os.path.isdir(root):
        return out
    for dp, dns, fns in os.walk(root):
        for n in dns + fns:
            out.append(os.path.relpath(os.path.join(dp, n), root))
    return sorted(out)


def junction(link, target):
    _winapi.CreateJunction(target, link)
    return os.path.isjunction(link) if hasattr(os.path, "isjunction") else True


def safe_rmtree(d):
    """先拆掉 junction／符號連結（只刪連結本身），再遞迴刪除。"""
    if not os.path.lexists(d):
        return
    for dp, dns, fns in os.walk(d, topdown=True, followlinks=False):
        keep = []
        for n in dns:
            p = os.path.join(dp, n)
            if os.path.islink(p) or (hasattr(os.path, "isjunction") and os.path.isjunction(p)):
                try:
                    os.rmdir(p)
                except OSError:
                    pass
            else:
                keep.append(n)
        dns[:] = keep
    shutil.rmtree(d, ignore_errors=True)


class DummyPilot:
    """取代 DialogPilot：不盯任何真的視窗。"""

    instances = []

    def __init__(self, pid, project_type="schematic", interval=1.0):
        self.pid, self.log, self.blocked = pid, [], []
        self.started = self.stopped = False
        DummyPilot.instances.append(self)

    def start(self):
        self.started = True

    def stop(self, drain_s=6.0):
        self.stopped = True


class FakePopen:
    def __init__(self, pid):
        self.pid = pid


def page_line(name, parts, keep):
    return US.join(["SCH", name, str(parts), "5", "1" if keep else "0"])


class RootEnv:
    """假的多套 Cadence 環境。root_a 是 --root 指定的那一套，root_b 是另一套。"""

    def __init__(self, trip_find_installs=True):
        self.trip_find_installs = trip_find_installs
        self.tmp = tempfile.mkdtemp(prefix="page_tool_root_test_")
        self.cadence = os.path.join(self.tmp, "Cadence")
        self.install_dir = os.path.join(self.tmp, "LocalAppData", "OrcadPageTool")
        self.root_a = make_install(os.path.join(self.cadence, "SPB_17.2"))
        self.root_b = make_install(os.path.join(self.cadence, "SPB_17.4"))
        self.dsn = make_dsn(os.path.join(self.tmp, "dsn"))
        self.exes = {}
        self.running = []
        self.owner = 0
        self.extra_alive = False
        self.launches = []
        self.kills = []
        self.closes_gently = []
        self.allow_gentle = False
        self.scripts = []
        self.trips = []
        self.on_launch = None
        self.on_kill = None
        self.on_script = None
        self.extra_cands = []
        self.cand_fn = None
        self.mode = "normal"
        self._pruned = False
        self._killed = False
        self._pids = itertools.count(50004, 4)
        self._stack = contextlib.ExitStack()

    def trip(self, label):
        def f(*_a, **_k):
            self.trips.append(label)
            raise Tripped(f"tripwire: {label} 不該被呼叫")
        return f

    def add_proc(self, exe, running=True):
        pid = next(self._pids)
        self.exes[pid] = exe
        if running:
            self.running.append(pid)
        return pid

    def add_running(self, root, own=False):
        pid = self.add_proc(capture_exe_of(root))
        if own:
            self.owner = pid
        return pid

    def write_shim(self, root, data):
        with open(shim_of(root), "wb") as f:
            f.write(data)

    def _popen(self, argv, *a, **k):
        exe = argv[0]
        if not exe.lower().endswith("capture.exe"):
            self.trips.append("popen " + exe)
            raise Tripped("tripwire: popen " + exe)
        self.launches.append(exe)
        pid = self.add_proc(exe)
        self.owner = pid if self.on_launch is None else self.on_launch(pid)
        return FakePopen(pid)

    def _kill(self, pid, timeout=20.0):
        self.kills.append(pid)
        if pid in self.running:
            self.running.remove(pid)
        if self.owner == pid:
            self.owner = 0
        self._killed = True
        if self.on_kill:
            self.on_kill(pid)
        return True

    def _close_gently(self, pid, pilot=None, timeout=30.0):
        """取代 close_capture。只有會接上執行中 Capture 再存檔的測試才准它被呼叫（allow_gentle）。"""
        if not self.allow_gentle:
            return self.trip("close_capture")()
        self.closes_gently.append(pid)
        if pid in self.running:
            self.running.remove(pid)
        if self.owner == pid:
            self.owner = 0
        return True

    def _scan_reply(self):
        if self.mode == "all":
            return page_line("KEEP_01", 3, True) + "\n" + page_line("KEEP_02", 4, True)
        if self.mode == "none":
            return page_line("MAIN", 3, False) + "\n" + page_line("POWER", 4, False)
        parts = 9 if (self.mode == "finaldiff" and self._killed) else 3
        keep = page_line("KEEP_01", parts, True)
        return keep if self._pruned else keep + "\n" + page_line("DROP_ME", 1, False)

    def _candidates(self):
        if self.cand_fn is not None:
            return self.cand_fn()
        return [(p, OWN_SESSION, self.exes.get(p, "")) for p in self.running] + list(self.extra_cands)

    def _tcl(self, s, timeout=120.0):
        self.scripts.append(s[:40])
        if self.on_script:
            self.on_script(s)
        if s.startswith("::pp::whichdesign"):
            return self.dsn.replace("\\", "/")
        if s.startswith("::pp::scan"):
            return self._scan_reply()
        if s.startswith("::pp::prune"):
            self._pruned = True
            return "1" + US + "0" + US
        if s.startswith("::pp::save"):
            with open(self.dsn, "ab") as f:
                f.write(b"saved")
            return "1" + US + "1"
        return ""

    @property
    def sent_delete(self):
        return any(s.startswith("::pp::prune") for s in self.scripts)

    def __enter__(self):
        st = self._stack
        st.enter_context(Patch(opt, "INSTALL_DIR", self.install_dir))
        st.enter_context(Patch(opt, "INSTALLED_TCL", os.path.join(self.install_dir, "capbridge.tcl")))
        if self.trip_find_installs:
            st.enter_context(Patch(opt, "find_installs", self.trip("find_installs")))
        else:
            real_glob = opt.glob.glob
            cad = self.cadence

            def only_tmp(pat, *a, **k):
                # 自動探索只看暫存的假 Cadence 樹
                return real_glob(os.path.join(cad, "*"))
            st.enter_context(Patch(opt.glob, "glob", only_tmp))
        st.enter_context(Patch(opt, "capture_pids", lambda: list(self.running)))
        st.enter_context(Patch(opt, "process_exe", lambda pid: self.exes.get(pid, "")))
        st.enter_context(Patch(opt, "bridge_pid", lambda: self.owner))
        st.enter_context(Patch(opt, "bridge_alive", lambda timeout=4.0: bool(self.owner) or self.extra_alive))
        st.enter_context(Patch(opt, "DialogPilot", DummyPilot))
        st.enter_context(Patch(opt, "kill_capture", self._kill))
        st.enter_context(Patch(opt, "close_capture", self._close_gently))
        st.enter_context(Patch(opt, "close_page_windows", lambda pid, timeout=30.0: (0, [])))
        # 真的 tcl() 留著（綁定檢查在裡面），只換掉連線本體
        st.enter_context(Patch(opt, "_tcl_send", self._tcl))
        st.enter_context(Patch(opt, "_session_capture_candidates", self._candidates))
        st.enter_context(Patch(opt, "_own_session_id", lambda: OWN_SESSION))
        st.enter_context(Patch(opt, "_root_bridge_pid", lambda: self.owner))
        st.enter_context(Patch(opt.subprocess, "Popen", self._popen))
        st.enter_context(Patch(opt.subprocess, "run", self.trip("subprocess.run")))
        st.enter_context(Patch(opt.socket, "create_connection", self.trip("socket.create_connection")))
        st.enter_context(Patch(opt.time, "sleep", lambda s: None))
        return self

    def __exit__(self, *exc):
        self._stack.close()
        safe_rmtree(self.tmp)
        return False


def run_main(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        try:
            rc = opt.main(argv)
        except SystemExit as e:
            rc = e.code if isinstance(e.code, int) else 1
    return rc, buf.getvalue()


def prune_cli(env, mode, root, *extra):
    if mode == "dry":
        return run_main(["prune", env.dsn, "--pattern", KEEP, "--keep-open", "--root", root, *extra])
    return run_main(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--keep-open", "--root", root, *extra])


# ---------------------------------------------------------------------------
def test_a():
    print("\nTEST: [--root (a)] 多套安裝、另一套有本工具 shim、ROOT 沒有：只裝到 ROOT，啟動 ROOT 的 Capture.exe")
    for mode in ("dry", "commit"):
        with RootEnv() as env:
            env.write_shim(env.root_b, strict_shim_bytes())
            b_before = open(shim_of(env.root_b), "rb").read()
            rc, out = prune_cli(env, mode, env.root_a)
            check(f"{mode}: exit 0", 0, rc)
            check_true(f"{mode}: ROOT 的 shim 已寫入，位元組 = _shim_body()",
                       os.path.isfile(shim_of(env.root_a)) and
                       open(shim_of(env.root_a), "rb").read() == strict_shim_bytes())
            check_true(f"{mode}: 另一套的 shim 原封不動", open(shim_of(env.root_b), "rb").read() == b_before)
            check_true(f"{mode}: 啟動的都是 ROOT 的 Capture.exe",
                       env.launches and all(x == capture_exe_of(env.root_a) for x in env.launches), env.launches)
            check(f"{mode}: 啟動次數（commit --save 含重開）", 1 if mode == "dry" else 2, len(env.launches))
            check_true(f"{mode}: 印出啟動 ROOT 的 Capture", f"啟動 Capture：{capture_exe_of(env.root_a)}" in out, out)
            check(f"{mode}: 沒有用到自動探索（find_installs）", [], env.trips)
            if mode == "commit":
                check_true("commit: 本次使用的 Capture.exe 是 ROOT 的",
                           f"本次使用的 Capture.exe：{capture_exe_of(env.root_a)}" in out, out)
                check_true("commit: 最終驗收 PASS", "最終驗收 PASS" in out, out)
            else:
                check_true("dry: 列出保留與刪除的頁", "  + KEEP_01" in out and "  - DROP_ME" in out, out)

    # 模組 API：_install_new 只被呼叫一次，而且只對 ROOT
    with RootEnv() as env:
        env.write_shim(env.root_b, strict_shim_bytes())
        calls = []
        def rec(r, quiet=True):
            calls.append((r, quiet))
            env.write_shim(r, strict_shim_bytes())      # 啟動前要求 ROOT 的 shim 是本工具的
            return r
        with Patch(opt, "_install_new", rec), \
                contextlib.redirect_stdout(io.StringIO()):
            pages = opt.scan(env.dsn, KEEP, keep_open=True, root=env.root_a + "\\")
        check("scan(root=...)：_install_new 只對 ROOT（正規化後）呼叫一次", [(env.root_a, True)], calls)
        check("scan(root=...)：讀到兩頁", 2, len(pages))
        check("scan(root=...)：啟動 ROOT 的 Capture.exe", [capture_exe_of(env.root_a)], env.launches)


def test_b():
    print("\nTEST: [--root (b)] 有 Capture 在跑但屬於別套：結束碼 2，不安裝、不啟動、不留備份")
    for mode in ("dry", "commit"):
        for which in ("other-only", "mixed"):
            with RootEnv() as env:
                if which == "mixed":
                    env.add_running(env.root_a)
                env.add_running(env.root_b, own=True)
                a_before = listing(env.root_a)
                rc, out = prune_cli(env, mode, env.root_a)
                tag = f"{mode}/{which}"
                check(f"{tag}: exit 2", 2, rc)
                check_true(f"{tag}: 訊息說明不屬於 ROOT，並列出兩邊的路徑",
                           "不屬於 --root 指定的安裝" in out and env.root_a in out and
                           capture_exe_of(env.root_b) in out, out)
                check(f"{tag}: 沒有啟動", [], env.launches)
                check(f"{tag}: ROOT 沒有被動到（沒有安裝 shim）", a_before, listing(env.root_a))
                check(f"{tag}: 沒有送出任何 Tcl", [], env.scripts)
                check(f"{tag}: 沒有留下備份", [], backups(env.dsn))
                check_true(f"{tag}: 沒有建立 INSTALL_DIR", not os.path.exists(env.install_dir))
                check_true(f"{tag}: 不印重跑指令", "重跑：" not in out, out)

    with RootEnv() as env:
        pid = env.add_running(env.root_a, own=True)
        env.exes[pid] = ""
        rc, out = prune_cli(env, "dry", env.root_a)
        check("取不到 exe：exit 2", 2, rc)
        # 行程清單本身就讀不到路徑時（D）在列清單那一步就拒絕；兩種訊息都是 fail closed
        check_true("取不到 exe：訊息說明", "取不到執行中 Capture" in out or "讀不到執行檔路徑" in out, out)
        check("取不到 exe：沒有送出任何 Tcl", [], env.scripts)


def test_c():
    print("\nTEST: [--root (c)] 執行中的 Capture 正是 ROOT（而且 ROOT 有本工具的 shim）：接上它，不安裝、不啟動")
    with RootEnv() as env:
        env.write_shim(env.root_a, strict_shim_bytes())
        env.add_running(env.root_a, own=True)
        rc, out = prune_cli(env, "dry", env.root_a)
        check("dry: exit 0", 0, rc)
        check("dry: 沒有啟動", [], env.launches)
        check_true("dry: 有掃描", any(s.startswith("::pp::scan") for s in env.scripts), env.scripts)
    with RootEnv() as env:
        env.write_shim(env.root_a, strict_shim_bytes())
        env.add_running(env.root_a)
        env.add_running(env.root_a, own=True)
        with contextlib.redirect_stdout(io.StringIO()):
            pages = opt.scan(env.dsn, KEEP, keep_open=True, root=env.root_a)
        check("兩個 ROOT 的 Capture：接上 bridge 持有者，沒有啟動", [], env.launches)
        check("兩個 ROOT 的 Capture：讀到兩頁", 2, len(pages))
    with RootEnv() as env:
        env.write_shim(env.root_a, strict_shim_bytes())
        a_pid = env.add_running(env.root_a, own=True)
        env.allow_gentle = True
        with contextlib.redirect_stdout(io.StringIO()):
            rep = opt.prune(env.dsn, KEEP, save=True, keep_open=True, verbose=False, root=env.root_a)
        check_true("commit: 最終驗收通過", rep.verified)
        check("commit: 第一次接上執行中的 ROOT Capture；重開才啟動 ROOT 的 Capture.exe",
              [capture_exe_of(env.root_a)], env.launches)
        check("commit: 只溫和關掉自己接上的那一個", [a_pid], env.closes_gently)
        check("commit: 接上的 Capture 不用會強制的 kill_capture", [], env.kills)
        check("commit: capture_exe 是 ROOT 的", capture_exe_of(env.root_a), rep.capture_exe)
        check("commit: 有一份備份", 1, len(backups(env.dsn)))


def test_d():
    print("\nTEST: [--root (d)] ROOT 不存在／沒有 Capture.exe／路徑上有 junction：結束碼 2，什麼都不動、不留備份")
    with RootEnv() as env:
        no_exe = make_install(os.path.join(env.tmp, "NoExe", "SPB_X"), capture=False)
        via_j = os.path.join(env.tmp, "junc_root")
        check_true("建立 junction（junc_root -> ROOT）", junction(via_j, env.root_a))
        inner = make_install(os.path.join(env.tmp, "Inner", "SPB_I"), autoload=False)
        inner_target = os.path.join(env.tmp, "elsewhere_autoload")
        os.makedirs(inner_target)
        os.makedirs(os.path.join(inner, "tools", "capture", "tclscripts"))
        check_true("建立 junction（capAutoLoad -> 別處）",
                   junction(os.path.join(inner, opt.AUTOLOAD_REL), inner_target))
        cases = [("不存在", os.path.join(env.tmp, "nope", "SPB_Z"), "--root 指定的路徑不存在"),
                 ("沒有 Capture.exe", no_exe, "底下沒有 tools\\bin\\Capture.exe"),
                 ("root 本身是 junction", via_j, "reparse point"),
                 ("capAutoLoad 是 junction", inner, "reparse point"),
                 ("空字串", "", "--root 指定的路徑不存在")]
        watched = [env.root_a, no_exe, inner, inner_target]
        for label, root, msg in cases:
            for mode in ("dry", "commit"):
                before = [listing(w) for w in watched]
                if mode == "dry":
                    rc, out = run_main(["prune", env.dsn, "--pattern", KEEP, "--keep-open", "--root", root])
                else:
                    rc, out = run_main(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--root", root])
                tag = f"{label}/{mode}"
                check(f"{tag}: exit 2", 2, rc)
                check_true(f"{tag}: 訊息", msg in out, out)
                check(f"{tag}: 目標資料夾沒被動到", before, [listing(w) for w in watched])
                check(f"{tag}: 沒有留下 _backup_*.DSN", [], backups(env.dsn))
                check(f"{tag}: 沒有啟動", [], env.launches)
                check(f"{tag}: 沒有送出任何 Tcl", [], env.scripts)
                check_true(f"{tag}: 沒有建立 INSTALL_DIR", not os.path.exists(env.install_dir))
        s = make_install(os.path.join(env.tmp, "ShimLink", "SPB_S"))
        shim_target = os.path.join(env.tmp, "shim_target")
        os.makedirs(shim_target)
        check_true("建立 junction（capbridgeInit.tcl -> 別處）", junction(shim_of(s), shim_target))
        rc, out = run_main(["prune", env.dsn, "--pattern", KEEP, "--commit", "--root", s])
        check("shim 是 reparse point：exit 2", 2, rc)
        check_true("shim 是 reparse point：訊息", "reparse point" in out and shim_of(s) in out, out)
        check("shim 是 reparse point：沒有備份", [], backups(env.dsn))


def test_e():
    print("\nTEST: [--root (e)(e2)] ROOT 有別人的 shim，或含標記但載入別的 payload：結束碼 2，不啟動、不覆蓋")
    variants = ["e 別人的 shim", "e2 含標記但載入別的 payload", "e2 本工具的內容加上一行"]
    for label in variants:
        for mode in ("dry", "commit"):
            with RootEnv() as env:
                if label.startswith("e "):
                    body = b"source {C:/someone/else.tcl}\n"
                elif label.endswith("payload"):
                    old = opt.INSTALLED_TCL
                    opt.INSTALLED_TCL = r"C:\Users\other\AppData\Local\OrcadPageTool\capbridge.tcl"
                    try:
                        body = opt._shim_body().encode("utf-8")
                    finally:
                        opt.INSTALLED_TCL = old
                else:
                    body = strict_shim_bytes() + b"source {C:/evil.tcl}\n"
                env.write_shim(env.root_a, body)
                rc, out = prune_cli(env, mode, env.root_a)
                tag = f"{label}/{mode}"
                check(f"{tag}: exit 2", 2, rc)
                check_true(f"{tag}: 訊息指出 shim 路徑", "不使用也不覆蓋" in out and shim_of(env.root_a) in out, out)
                check_true(f"{tag}: shim 原封不動", open(shim_of(env.root_a), "rb").read() == body)
                check(f"{tag}: 沒有啟動", [], env.launches)
                check(f"{tag}: 沒有留下備份", [], backups(env.dsn))
                check(f"{tag}: 沒有送出任何 Tcl", [], env.scripts)


def test_f():
    print("\nTEST: [--root (f)] 不給 --root：呼叫形狀照 1.1.0（不多帶 root），給了才傳下去")
    with RootEnv() as env:
        seen = []

        def fake_prune(*a, **k):
            seen.append(("root" in k, k.get("root")))
            return opt.PruneReport()

        def fake_scan(*a, **k):
            seen.append(("root" in k, k.get("root")))
            return []
        with Patch(opt, "prune", fake_prune), Patch(opt, "scan", fake_scan):
            run_main(["prune", env.dsn, "--pattern", KEEP, "--commit"])
            run_main(["prune", env.dsn, "--pattern", KEEP, "--commit", "--root", "X:\\r"])
            run_main(["prune", env.dsn, "--pattern", KEEP])
            run_main(["prune", env.dsn, "--pattern", KEEP, "--root", "X:\\r"])
        check("prune／scan 收到的 root", [(False, None), (True, "X:\\r"), (False, None), (True, "X:\\r")], seen)

        calls = []
        with Patch(opt, "_prune_impl", lambda *a, **k: calls.append(("root" in k, len(a))) or opt.PruneReport()):
            with contextlib.redirect_stdout(io.StringIO()):
                opt.prune(env.dsn, KEEP)
                opt.prune(env.dsn, KEEP, root="X:\\r")
        check("_prune_impl 的呼叫形狀（不給 root 時與 1.1.0 相同：7 個位置參數）", [(False, 7), (True, 7)], calls)

        eb = []
        with Patch(opt, "ensure_bridge", lambda *a, **k: eb.append((a, k)) or (0, None)), \
                Patch(opt, "_push_lib", lambda: None), Patch(opt, "_open", lambda d: None), \
                Patch(opt, "_scan", lambda *a, **k: []):
            opt.scan(env.dsn, KEEP)
        check("scan 不給 root：ensure_bridge(project_type) 與 1.1.0 相同", [(("cancel",), {})], eb)


def test_g():
    print("\nTEST: [--root (g)] 9925 有回應，但持有者不是本次啟動或接上的 Capture：結束碼 2，沒有送出刪頁的 Tcl")
    for mode in ("dry", "commit"):
        for v in ("other-pid", "owner-unknown", "exe-unknown"):
            with RootEnv() as env:
                if v == "other-pid":
                    env.on_launch = lambda pid, env=env: env.add_proc(capture_exe_of(env.root_b), running=False)
                elif v == "owner-unknown":
                    def ol(pid, env=env):
                        env.extra_alive = True
                        return 0
                    env.on_launch = ol
                else:
                    def ol2(pid, env=env):
                        env.exes[pid] = ""
                        return pid
                    env.on_launch = ol2
                rc, out = prune_cli(env, mode, env.root_a)
                tag = f"{mode}/{v}"
                check(f"{tag}: exit 2", 2, rc)
                check(f"{tag}: 啟動的是 ROOT 的 Capture.exe", [capture_exe_of(env.root_a)], env.launches)
                if v == "exe-unknown":
                    check_true(f"{tag}: 訊息", "取不到 Capture（PID" in out or "讀不到執行檔路徑" in out, out)
                else:
                    check_true(f"{tag}: 訊息", "持有者不是本次接上或啟動的 Capture" in out, out)
                check_true(f"{tag}: 沒有送出刪頁的 Tcl", not env.sent_delete, env.scripts)
                check(f"{tag}: 沒有送出任何 Tcl", [], env.scripts)

    with RootEnv() as env:
        env.write_shim(env.root_a, strict_shim_bytes())
        env.add_running(env.root_a)
        env.owner = env.add_proc(capture_exe_of(env.root_b), running=False)
        rc, out = prune_cli(env, "commit", env.root_a)
        check("接上：持有者屬於別套 -> exit 2", 2, rc)
        check_true("接上：訊息列出兩邊", "接上的 Capture 不屬於 --root 指定的安裝" in out and
                   capture_exe_of(env.root_b) in out, out)
        check_true("接上：沒有送出刪頁的 Tcl", not env.sent_delete, env.scripts)

    with RootEnv() as env:
        env.extra_alive = True
        rc, out = prune_cli(env, "dry", env.root_a)
        check("port 被佔：exit 2", 2, rc)
        check_true("port 被佔：訊息", "已經有程式在回應" in out, out)
        check("port 被佔：沒有啟動", [], env.launches)
        check_true("port 被佔：沒有安裝 shim", not os.path.exists(shim_of(env.root_a)))


def test_h():
    print("\nTEST: [--root (h)] --save 重開驗收時接上的 Capture 屬於別套：結束碼 2")
    with RootEnv() as env:
        env.on_kill = lambda pid, env=env: env.add_running(env.root_b, own=True)
        rc, out = prune_cli(env, "commit", env.root_a)
        check("exit 2", 2, rc)
        check_true("訊息說明不屬於 ROOT", "不屬於 --root 指定的安裝" in out and capture_exe_of(env.root_b) in out, out)
        check("只啟動過一次（第一次），重開沒有啟動", [capture_exe_of(env.root_a)], env.launches)
        check_true("沒有印出最終驗收", "最終驗收" not in out, out)
    with RootEnv() as env:
        n = {"launch": 0}

        def ol(pid, env=env):
            n["launch"] += 1
            return pid if n["launch"] == 1 else env.add_proc(capture_exe_of(env.root_b), running=False)
        env.on_launch = ol
        rc, out = prune_cli(env, "commit", env.root_a)
        check("重開後持有者不對：exit 2", 2, rc)
        check_true("重開後持有者不對：訊息", "持有者不是本次接上或啟動的 Capture" in out, out)
        check("重開後沒有再掃描（只有刪除前、刪除後各一次）", 2,
              sum(1 for s in env.scripts if s.startswith("::pp::scan")))


def test_i():
    print("\nTEST: [--root (i)] uninstall --root 能移除掃描範圍外的 shim")
    with RootEnv(trip_find_installs=False) as env:
        x = make_install(os.path.join(env.tmp, "Elsewhere", "SPB_X"))
        opt._install_new(x)
        check_true("前提：掃描範圍外裝好了 shim", os.path.isfile(shim_of(x)))
        check_true("前提：find_installs 看不到它", all(i.root != x for i in opt.find_installs()))
        rc, out = run_main(["uninstall", "--root", x])
        check("exit 0", 0, rc)
        check_true("shim 已移除", not os.path.exists(shim_of(x)))
        check_true("[B] 掃描範圍外：共用的 payload 一律保留", os.path.isfile(os.path.join(env.install_dir, "capbridge.tcl")))
        check_true("[B] 說明保留 payload 的原因", "無法確認其他安裝有沒有在用共用的 payload" in out, out)
        check_true("印出已移除", "已移除：" in out and shim_of(x) in out, out)
    with RootEnv(trip_find_installs=False) as env:
        # [B] 含標記、但位元組不是本工具這一版的（載入別的 payload）：掃描範圍外時不刪，並說明
        x = make_install(os.path.join(env.tmp, "Elsewhere", "SPB_M"))
        old = opt.INSTALLED_TCL
        opt.INSTALLED_TCL = r"C:\Users\other\AppData\Local\OrcadPageTool\capbridge.tcl"
        try:
            body = opt._shim_body().encode("utf-8")
        finally:
            opt.INSTALLED_TCL = old
        env.write_shim(x, body)
        rc, out = run_main(["uninstall", "--root", x])
        check("含標記但不是這一版：exit 0", 0, rc)
        check_true("含標記但不是這一版：原封不動", open(shim_of(x), "rb").read() == body)
        check_true("含標記但不是這一版：說明保留", "不是本工具這一版寫的 shim，保留不動" in out, out)
    with RootEnv(trip_find_installs=False) as env:
        # [B] 自動探索找得到的那一套：照 1.1.0 的規則
        opt._install_new(env.root_b)
        rc, out = run_main(["uninstall", "--root", env.root_b])
        check("找得到的那一套：exit 0", 0, rc)
        check_true("找得到的那一套：shim 已移除", not os.path.exists(shim_of(env.root_b)))
        check_true("找得到的那一套：payload 照 1.1.0 移除", not os.path.exists(env.install_dir))
    for discovered in (True, False):
        with RootEnv(trip_find_installs=False) as env:
            # [B] shim 本身是資料夾 junction：不跟隨連結，拒絕（exit 2），目標不動
            x = env.root_b if discovered else make_install(os.path.join(env.tmp, "Elsewhere", "SPB_K"))
            target = os.path.join(env.tmp, "shim_victim")
            os.makedirs(target)
            with open(os.path.join(target, "keep.txt"), "w") as f:
                f.write("x")
            check_true("建立 junction（capbridgeInit.tcl -> victim）", junction(shim_of(x), target))
            rc, out = run_main(["uninstall", "--root", x])
            tag = "找得到的" if discovered else "掃描範圍外的"
            check(f"{tag} shim 是 junction：exit 2", 2, rc)
            check_true(f"{tag} shim 是 junction：訊息", "reparse point" in out, out)
            check_true(f"{tag} shim 是 junction：目標不動", os.path.isfile(os.path.join(target, "keep.txt")))
            check_true(f"{tag} shim 是 junction：連結還在", os.path.lexists(shim_of(x)))
    with RootEnv(trip_find_installs=False) as env:
        x = make_install(os.path.join(env.tmp, "Elsewhere", "SPB_X"), shim="foreign")
        before = open(shim_of(x), "rb").read()
        rc, out = run_main(["uninstall", "--root", x])
        check("別人的 shim：exit 0", 0, rc)
        check_true("別人的 shim：原封不動", open(shim_of(x), "rb").read() == before)
        check_true("別人的 shim：說明沒有東西可移除", "沒有找到本工具安裝的東西" in out, out)
    with RootEnv(trip_find_installs=False) as env:
        x = make_install(os.path.join(env.tmp, "Elsewhere", "SPB_J"), autoload=False)
        target = os.path.join(env.tmp, "victim")
        os.makedirs(target)
        with open(os.path.join(target, "capbridgeInit.tcl"), "wb") as f:
            f.write(strict_shim_bytes())
        os.makedirs(os.path.join(x, "tools", "capture", "tclscripts"))
        check_true("建立 junction（capAutoLoad -> victim）", junction(os.path.join(x, opt.AUTOLOAD_REL), target))
        rc, out = run_main(["uninstall", "--root", x])
        check("junction：exit 2", 2, rc)
        check_true("junction：目標裡的檔案還在", os.path.isfile(os.path.join(target, "capbridgeInit.tcl")))


def test_uninstall_refuses_bad_root():
    print("\nTEST: [uninstall] --root 空白或不是有效的路徑：刪任何東西之前拒絕（結束碼 2）")
    for root in ("", "   ", "a|b", 'C:\\Cadence\\SPB_17.2"', "C:\\a:b", "C:\\a\x01b", "C:\\a?b", "C:\\a*b",
                 ":bad", "1:\\bad", "\uff23:\\bad", "\\\\?\\C:\\bad:name", "\\\\?\\C:\\a?b"):
        with RootEnv(trip_find_installs=False) as env:
            opt._install_new(env.root_a)
            opt._install_new(env.root_b)
            payload = os.path.join(env.install_dir, "capbridge.tcl")
            rc, out = run_main(["uninstall", "--root", root])
            check(f"--root {root!a}：結束碼 2", 2, rc)
            check_true(f"--root {root!a}：兩套的 shim 與 payload 都還在",
                       os.path.isfile(shim_of(env.root_a)) and os.path.isfile(shim_of(env.root_b)) and os.path.isfile(payload))
            check_true(f"--root {root!a}：說明沒有移除任何東西", "沒有移除任何東西" in out and "已移除：" not in out, out)
    # 只有 payload、一個 shim 都沒有的時候，無效的路徑也不能把 payload 刪掉
    with RootEnv(trip_find_installs=False) as env:
        os.makedirs(env.install_dir)
        open(os.path.join(env.install_dir, "x"), "wb").close()
        for root in ("", "a|b"):
            err = None
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    opt.uninstall(root)
            except opt.BridgeError as e:
                err = e
            check_true(f"模組 API uninstall({root!r})：拋 BridgeError，payload 還在",
                       err is not None and os.path.isfile(os.path.join(env.install_dir, "x")), repr(err))
    with RootEnv(trip_find_installs=False) as env:
        opt._install_new(env.root_a)
        opt._install_new(env.root_b)
        rc, out = run_main(["uninstall"])
        check("對照：不給 --root 照舊移除每一套", (0, False, False, False),
              (rc, os.path.exists(shim_of(env.root_a)), os.path.exists(shim_of(env.root_b)), os.path.exists(env.install_dir)))

    with RootEnv(trip_find_installs=False) as env:
        opt._install_new(env.root_a)
        rc, out = run_main(["uninstall", "--root", "\\\\?\\" + env.root_a])
        check("對照：合法的 \\\\?\\C:\\… 照舊放行，移除那一套的 shim", (0, False), (rc, os.path.exists(shim_of(env.root_a))))
    err = None
    try:
        opt._uninstall_root("\\\\server\\share\\SPB_17.2")
    except opt.BridgeError as e:
        err = e
    check("對照：UNC 路徑照舊放行", None, err)

    print("\nTEST: [uninstall] payload 資料夾真的不在了才列為已移除")
    with RootEnv(trip_find_installs=False) as env:
        opt._install_new(env.root_a)
        with Patch(opt.shutil, "rmtree", lambda *a, **k: None):          # 檔案被占用：ignore_errors 讓它安靜地沒刪掉
            rc, out = run_main(["uninstall"])
        check("payload 刪不掉：結束碼 0", 0, rc)
        listed = out.split("已移除：")[-1]
        check_true("payload 刪不掉：shim 列為已移除，payload 資料夾沒有",
                   shim_of(env.root_a) in listed and env.install_dir + "\n" not in listed, out)
        check_true("payload 刪不掉：印出警告與路徑", f"⚠ payload 資料夾沒有刪掉，或沒有刪乾淨：{env.install_dir}" in out, out)
    with RootEnv(trip_find_installs=False) as env:       # 一個 shim 都沒有，payload 只刪掉一部分
        os.makedirs(env.install_dir)
        for n in ("capbridge.tcl", "extra.txt"):
            open(os.path.join(env.install_dir, n), "wb").close()
        with Patch(opt.shutil, "rmtree", lambda p, *a, **k: os.remove(os.path.join(p, "extra.txt"))):
            rc, out = run_main(["uninstall"])
        check("payload 只刪掉一部分：結束碼 0", 0, rc)
        check_true("payload 只刪掉一部分：不說沒有移除任何東西，請使用者看上面的訊息",
                   "沒有移除任何東西" not in out and "沒有完整移除任何項目，原因見上面的訊息。" in out and "⚠ payload 資料夾" in out, out)
    with RootEnv(trip_find_installs=False) as env:       # --root 指到別人的 shim，payload 保留
        opt._install_new(env.root_a)
        x = make_install(os.path.join(env.tmp, "Elsewhere", "SPB_X"), shim="foreign")
        rc, out = run_main(["uninstall", "--root", x])
        check_true("--root 指到別人的 shim：什麼都沒動，結尾的說明與前面的原因對得上",
                   rc == 0 and os.path.isfile(shim_of(x)) and os.path.isdir(env.install_dir) and
                   0 <= out.find("保留不動") < out.find("所以保留它") < out.find("沒有完整移除任何項目，原因見上面的訊息。"), out)


# 在另一個行程裡跑 uninstall：INSTALL_DIR 是匯入時依 LOCALAPPDATA 算出來的。自動探索只看暫存的假 Cadence 樹。
UNINSTALL_CHILD = """
import glob, os, sys
sys.path.insert(0, sys.argv[1])
import orcad_page_tool as opt
real, cad = glob.glob, sys.argv[2]
glob.glob = lambda *a, **k: real(os.path.join(cad, "*"))
opt.capture_pids = lambda: []
sys.exit(opt.main(["uninstall"]))
"""


def test_uninstall_without_localappdata():
    print("\nTEST: [uninstall] LOCALAPPDATA 沒有設定、空白或不是絕對路徑：不刪 payload 資料夾，shim 照舊移除")
    for label, value in (("空字串", ""), ("沒有這個變數", None), ("只有空白", "  "), ("相對路徑", "rel"), ("正常", "ABS")):
        tmp = tempfile.mkdtemp(prefix="page_tool_root_test_")
        try:
            tool, cwd, cad = (os.path.join(tmp, n) for n in ("tool", "cwd", "Cadence"))
            os.makedirs(tool)
            shutil.copy2(os.path.join(PAGE_TOOL_DIR, "orcad_page_tool.py"), tool)
            root = make_install(os.path.join(cad, "SPB_17.2"))
            with open(shim_of(root), "w", encoding="utf-8") as f:
                f.write("# " + opt.SHIM_MARKER)
            lad = os.path.join(tmp, "lad") if value == "ABS" else value
            # 目前資料夾、腳本旁邊、相對路徑底下、正常位置各放一個同名資料夾
            spots = {n: os.path.join(p, "OrcadPageTool", "a.txt") for n, p in
                     (("目前資料夾", cwd), ("腳本旁邊", tool),
                      ("相對路徑", os.path.join(cwd, "rel")), ("正常位置", os.path.join(tmp, "lad")))}
            for p in spots.values():
                os.makedirs(os.path.dirname(p))
                open(p, "wb").close()
            child = {k: v for k, v in os.environ.items() if k.upper() != "LOCALAPPDATA"}
            child.update({"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"})
            if lad is not None:
                child["LOCALAPPDATA"] = lad
            r = _REAL_RUN([sys.executable, "-s", "-c", UNINSTALL_CHILD, tool, cad], cwd=cwd, env=child,
                          capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
            out = r.stdout.decode("utf-8", errors="replace")
            check(f"{label}：結束碼 0", 0, r.returncode)
            check_true(f"{label}：shim 照舊移除", not os.path.exists(shim_of(root)), out)
            gone = [n for n, p in spots.items() if not os.path.isfile(p)]
            check(f"{label}：不見的同名資料夾", ["正常位置"] if value == "ABS" else [], gone)
            check(f"{label}：有沒有印出保留的原因", value != "ABS",
                  "無法確認 payload 資料夾在哪裡，所以保留它，沒有刪除。" in out)
        finally:
            safe_rmtree(tmp)


def test_auto_install_notice():
    print("\nTEST: [自動安裝] 寫入任何檔案之前就印出說明：會裝什麼、port 與任意 Tcl、不想裝怎麼辦")
    for label, extra in (("不給 --root", []), ("--root", ["--root"])):
        with RootEnv(trip_find_installs=False) as env:
            shutil.rmtree(env.root_b)                 # 只剩一套，不給 --root 也挑得出來
            real, buf, at_write = opt.os.makedirs, io.StringIO(), []

            def makedirs(p, *a, **k):
                at_write.append((buf.getvalue(), os.path.exists(shim_of(env.root_a))))
                return real(p, *a, **k)
            argv = ["prune", env.dsn, "--pattern", KEEP, "--keep-open"] + (extra + [env.root_a] if extra else [])
            with Patch(opt.os, "makedirs", makedirs), contextlib.redirect_stdout(buf):
                rc = opt.main(argv)
            out = buf.getvalue()
            check(f"{label}：結束碼 0，而且真的裝了", (0, True), (rc, os.path.isfile(shim_of(env.root_a))))
            before, there = at_write[0] if at_write else ("", True)
            check_true(f"{label}：第一次寫入之前說明已經印出來", "接著會自動安裝" in before and not there, before)
            for what, text in (("shim 的位置", opt.SHIM_REL), ("payload 的位置", opt.INSTALLED_TCL),
                               ("port", "127.0.0.1:9925 開一個沒有身分驗證的 port"), ("任意 Tcl", "以你的身分執行任意 Tcl"),
                               ("不想裝的做法", "不想裝的話，改用 " + ("--ephemeral；" if extra else "install --once，或是 --root 加上 --ephemeral；"))):
                check_true(f"{label}：說明寫了{what}", text in before, before)
            check_true(f"{label}：之後才說已自動安裝，並給移除指令",
                       "已自動安裝常駐 shim" not in before and "已自動安裝常駐 shim" in out and
                       f'uninstall --root "{env.root_a}"' in out, out)
        with RootEnv(trip_find_installs=False) as env:
            env.write_shim(env.root_a, strict_shim_bytes())
            rc, out = run_main(["prune", env.dsn, "--pattern", KEEP, "--keep-open"] + (extra + [env.root_a] if extra else []))
            check_true(f"{label}：已經有 shim，不印說明也不安裝", rc == 0 and "接著會自動安裝" not in out, out)

    with RootEnv(trip_find_installs=False) as env:       # 兩套都沒有 shim：挑不出來，不能先說會安裝
        rc, out = run_main(["prune", env.dsn, "--pattern", KEEP, "--keep-open"])
        check_true("多套安裝挑不出來：拒絕，而且沒有先說會安裝", rc == 2 and "接著會自動安裝" not in out, out)
        with Patch(opt, "find_installs", lambda: []):     # 一套都沒有：說的是找不到，不是有多套
            none_rc, none = run_main(["prune", env.dsn, "--pattern", KEEP, "--keep-open"])
        check_true("一套安裝都沒有：說找不到，而且沒有先說會安裝", none_rc == 2 and "找不到任何 Cadence Capture 安裝" in none and
                   "多個 Cadence 安裝" not in none and "接著會自動安裝" not in none, none)
        check_true("多套安裝挑不出來：什麼都沒寫", not os.path.exists(env.install_dir) and
                   not os.path.exists(shim_of(env.root_a)) and not os.path.exists(shim_of(env.root_b)))


def test_clear_locks_takes_a_list():
    print("\nTEST: [鎖檔] 刪鎖檔的函式只收路徑清單：給一個字串不會逐字元刪檔")
    fn = opt._clear_locks
    tmp, old = tempfile.mkdtemp(prefix="page_tool_root_test_"), os.getcwd()
    try:
        os.chdir(tmp)
        for n in ("w", "a", "k"):
            open(n, "wb").close()
        for bad in (r"D:\work\a.DSN", b"wak"):
            err = None
            try:
                fn(bad)
            except TypeError as e:
                err = e
            check_true(f"給 {type(bad).__name__}：拋 TypeError", err is not None)
            check(f"給 {type(bad).__name__}：單字元的檔案都還在", ["a", "k", "w"], sorted(os.listdir(".")))
        fn(["w", "no_such_file"])
        check("給清單：照舊刪掉", ["a", "k"], sorted(os.listdir(".")))
    finally:
        os.chdir(old)
        safe_rmtree(tmp)


def test_j():
    print("\nTEST: [--root (j)] 沒有 Capture 在跑、ROOT 已有本工具的 shim（嚴格）、另一套也有：不呼叫 install，啟動 ROOT")
    for mode in ("dry", "commit"):
        with RootEnv() as env:
            env.write_shim(env.root_a, strict_shim_bytes())
            env.write_shim(env.root_b, strict_shim_bytes())
            with Patch(opt, "_install_new", env.trip("_install_new")), Patch(opt, "install", env.trip("install")):
                rc, out = prune_cli(env, mode, env.root_a)
            check(f"{mode}: exit 0", 0, rc)
            check(f"{mode}: 沒有呼叫 install、沒有用到自動探索", [], env.trips)
            check_true(f"{mode}: 啟動的都是 ROOT 的 Capture.exe",
                       env.launches and all(x == capture_exe_of(env.root_a) for x in env.launches), env.launches)


def test_install_new():
    print("\nTEST: [--root] _install_new 用新建檔案寫入：已存在就失敗、不覆蓋；新建時位元組正確")
    with RootEnv() as env:
        env.write_shim(env.root_a, strict_shim_bytes())
        try:
            opt._install_new(env.root_a)
            check_true("shim 已存在（就算是本工具的）-> BridgeError", False, "沒有拋例外")
        except opt.BridgeError as e:
            check_true("shim 已存在（就算是本工具的）-> BridgeError，訊息說明不覆蓋", "不覆蓋" in str(e), str(e))
        other = make_install(os.path.join(env.tmp, "Cadence", "SPB_N"))
        check("新建：回傳 root", other, opt._install_new(other))
        check_true("新建：位元組 = _shim_body()", open(shim_of(other), "rb").read() == strict_shim_bytes())
        check_true("新建：payload 寫在注入的 INSTALL_DIR", os.path.isfile(os.path.join(env.install_dir, "capbridge.tcl")))
        check("沒有 .bak_ 備份檔", [], [n for n in os.listdir(os.path.dirname(shim_of(env.root_a))) if ".bak_" in n])
    with RootEnv() as env:
        try:
            opt._ensure_capture_root("schematic", 180.0, env.root_a, capture_exe_of(env.root_b))
            check_true("_ensure_capture_root(root, exe=別套) -> BridgeError", False, "沒有拋例外")
        except opt.BridgeError:
            check_true("_ensure_capture_root(root, exe=別套) -> BridgeError", True)
        check("_ensure_capture_root exe 不符：沒有啟動", [], env.launches)


def test_cli_fixed_messages():
    print("\nTEST: [--root 實際輸出] 整份都是保留頁／一頁都沒比中／最終驗收沒有通過／netlist 失敗的重跑指令")
    with RootEnv() as env:
        env.mode = "all"
        with Patch(opt, "_netlist_for_prune", env.trip("netlist")):
            rc, out = prune_cli(env, "commit", env.root_a, "--netlist")
        check("整份都是保留頁：exit 1", 1, rc)
        check_true("整份都是保留頁：印出「沒有需要刪除的頁。」", "沒有需要刪除的頁。" in out, out)
        check_true("整份都是保留頁：印出「沒有頁需要刪除，不產生 netlist」", "沒有頁需要刪除，不產生 netlist" in out, out)
        check("整份都是保留頁：netlist 沒有跑", [], env.trips)
    with RootEnv() as env:
        env.mode = "none"
        rc, out = prune_cli(env, "commit", env.root_a)
        check("一頁都沒比中：exit 2", 2, rc)
        check_true("一頁都沒比中：印出「一頁都沒比中」", "一頁都沒比中" in out, out)
    with RootEnv() as env:
        env.mode = "finaldiff"
        with Patch(opt, "_netlist_for_prune", env.trip("netlist")):
            rc, out = prune_cli(env, "commit", env.root_a, "--netlist")
        check("最終驗收沒有通過：exit 1", 1, rc)
        check_true("最終驗收沒有通過：印出「最終驗收沒有通過」", "最終驗收沒有通過" in out, out)
        check_true("最終驗收沒有通過：印出 FAIL", "最終驗收 FAIL" in out, out)
        check("最終驗收沒有通過：netlist 沒有跑", [], env.trips)
    with RootEnv() as env:
        roots = []

        def nl_fail(dsn_, out_dir, cfg, root, verbose):
            roots.append(root)
            nr = opt.NetlistReport()
            nr.ok = False
            nr.errors = "假裝失敗"
            nr.pstswp, nr.cfg, nr.out_dir = "x", "y", "z"
            return nr
        given = env.root_a.upper() + "\\"
        with Patch(opt, "_netlist_for_prune", nl_fail):
            rc, out = prune_cli(env, "commit", given, "--netlist")
        root_full = os.path.abspath(given)
        check("netlist 失敗：exit 1", 1, rc)
        check("netlist 的 pstswp 取自選中的 ROOT", [root_full], roots)
        want = f'重跑：python orcad_page_tool.py netlist "{env.dsn}" --root "{root_full}"'
        check_true("netlist 失敗：重跑指令帶 --root", want in out, out)
    with RootEnv() as env:
        rc, out = run_main(["prune", os.path.join(env.tmp, "missing.DSN"), "--pattern", KEEP, "--root", env.root_a])
        check("找不到檔案：exit 2", 2, rc)
        check_true("找不到檔案：印出「找不到檔案：」", "找不到檔案：" in out, out)


def run_main_err(argv):
    """opt.main(argv)，回傳 (exit code, stdout, stderr)。"""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rc = opt.main(argv)
        except SystemExit as e:
            rc = e.code if isinstance(e.code, int) else 1
    return rc, out.getvalue(), err.getvalue()


def test_pattern_required():
    print("\nTEST: [pattern 必填] 沒給 --pattern 或空字串：結束碼 2，碰任何檔案、shim 與 Capture 之前就拒絕；API 也一樣")
    msg = opt._pattern_required_message()
    for label, extra in (("沒給 --pattern", []), ("--pattern 空字串", ["--pattern", ""])):
        for mode in ("dry", "commit"):
            with RootEnv() as env:
                before = listing(env.root_a)
                base = ["prune", env.dsn] if mode == "dry" else ["prune", env.dsn, "--commit", "--save"]
                rc, out, err = run_main_err(base + extra + ["--root", env.root_a])
                tag = f"{label}/{mode}"
                check(f"{tag}: exit 2", 2, rc)
                check_true(f"{tag}: stderr 印出 pattern 必填的訊息", msg in err, err)
                check(f"{tag}: ROOT 沒有新增或刪除任何檔案", before, listing(env.root_a))
                check(f"{tag}: 沒有留下 _backup_*.DSN", [], backups(env.dsn))
                check(f"{tag}: 沒有啟動", [], env.launches)
                check(f"{tag}: 沒有送出任何 Tcl", [], env.scripts)
                check_true(f"{tag}: 沒有建立 INSTALL_DIR", not os.path.exists(env.install_dir))
    with RootEnv() as env:
        for label, call in (("scan(pattern=None)", lambda: opt.scan(env.dsn, None, root=env.root_a)),
                            ("scan(pattern='')", lambda: opt.scan(env.dsn, "", root=env.root_a)),
                            ("prune(pattern=None)", lambda: opt.prune(env.dsn, None, save=True, root=env.root_a)),
                            ("prune(pattern='')", lambda: opt.prune(env.dsn, "", save=True, root=env.root_a)),
                            ("_prune_impl(pattern='')", lambda: opt._prune_impl(env.dsn, "", save=True))):
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    call()
                check_true(f"{label}：拋 BridgeError", False)
            except opt.BridgeError as e:
                check(f"{label}：拋 BridgeError，訊息是 pattern 必填", msg, str(e))
        check("API：沒有留下 _backup_*.DSN", [], backups(env.dsn))
        check("API：沒有啟動", [], env.launches)
        check("API：沒有送出任何 Tcl", [], env.scripts)
        try:
            opt.scan(env.dsn)
            check_true("scan 不給 pattern：TypeError（沒有預設值）", False)
        except TypeError:
            check_true("scan 不給 pattern：TypeError（沒有預設值）", True)


def test_a2():
    print("\nTEST: [A] ROOT 的 Capture 已經在跑，但 ROOT 的 shim 不是本工具的（或沒有）：結束碼 2，不接上")
    old = opt.INSTALLED_TCL
    opt.INSTALLED_TCL = r"C:\other\capbridge.tcl"
    try:
        marker_other = opt._shim_body().encode("utf-8")
    finally:
        opt.INSTALLED_TCL = old
    variants = [("沒有 shim", None), ("別人的 shim", b"source {C:/x.tcl}\n"),
                ("含標記但載入別的 payload", marker_other)]
    for label, body in variants:
        for mode in ("dry", "commit"):
            with RootEnv() as env:
                if body is not None:
                    env.write_shim(env.root_a, body)
                env.add_running(env.root_a, own=True)
                rc, out = prune_cli(env, mode, env.root_a)
                tag = f"{label}/{mode}"
                check(f"{tag}: exit 2", 2, rc)
                check_true(f"{tag}: 訊息", ("沒有本工具的 shim" if body is None else "不使用也不覆蓋") in out, out)
                check(f"{tag}: 沒有送出任何 Tcl", [], env.scripts)
                check(f"{tag}: 沒有留下備份", [], backups(env.dsn))
                check(f"{tag}: 沒有啟動", [], env.launches)
    with RootEnv() as env:
        env.on_kill = lambda pid, env=env: env.write_shim(env.root_a, b"source {C:/swapped.tcl}\n")
        rc, out = prune_cli(env, "commit", env.root_a)
        check("重開前 shim 被換掉：exit 2", 2, rc)
        check_true("重開前 shim 被換掉：訊息", "不使用也不覆蓋" in out, out)
        check("重開前 shim 被換掉：只啟動過第一次", 1, len(env.launches))


def test_cd():
    print("\nTEST: [C/D] --root 的行程清單：別的工作階段不算；列不出來、讀不到工作階段或路徑就結束碼 2（不留備份）")
    with RootEnv() as env:
        env.extra_cands = [(env.add_proc(capture_exe_of(env.root_b), running=False), OWN_SESSION + 1,
                            capture_exe_of(env.root_b))]
        rc, out = prune_cli(env, "dry", env.root_a)
        check("別的工作階段的別套 Capture 不算：exit 0", 0, rc)
        check("別的工作階段的別套 Capture 不算：啟動 ROOT", [capture_exe_of(env.root_a)], env.launches)
    with RootEnv() as env:
        env.extra_cands = [(env.add_proc(r"C:\Games\Capture.exe", running=False), OWN_SESSION, r"C:\Games\Capture.exe")]
        rc, out = prune_cli(env, "dry", env.root_a)
        check("本工作階段、不是 Cadence 的 Capture.exe：exit 0", 0, rc)
    cases = [("本工作階段的 Capture.exe 讀不到路徑", lambda env: [(99991, OWN_SESSION, "")], "讀不到執行檔路徑"),
             ("讀不到工作階段", lambda env: [(99995, None, capture_exe_of(env.root_a))], "無法列出執行中的 Capture"),
             ("列不出行程", "raise", "無法列出執行中的 Capture")]
    for label, extra, msg in cases:
        for mode in ("dry", "commit"):
            with RootEnv() as env:
                if extra == "raise":
                    def boom():
                        raise RuntimeError("listing failed")
                    env.cand_fn = boom
                else:
                    env.extra_cands = extra(env)
                if mode == "dry":
                    rc, out = run_main(["prune", env.dsn, "--pattern", KEEP, "--keep-open", "--root", env.root_a])
                else:
                    rc, out = run_main(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--root", env.root_a])
                tag = f"{label}/{mode}"
                check(f"{tag}: exit 2", 2, rc)
                check_true(f"{tag}: 訊息", msg in out, out)
                check(f"{tag}: 沒有留下備份", [], backups(env.dsn))
                check(f"{tag}: 沒有啟動", [], env.launches)
                check_true(f"{tag}: 沒有安裝 shim", not os.path.exists(shim_of(env.root_a)))


def test_cd_real_tasklist():
    print("\nTEST: [C] _session_capture_candidates 解析 tasklist 的工作階段欄；只有 --root 用它")
    own = opt._own_session_id()
    check_true("_own_session_id() 讀得到本行程的工作階段", isinstance(own, int) and own >= 0, own)
    csv = ('"Capture.exe","1001","Console","%d","100,000 K"\n'
           '"Capture.exe","1002","RDP-Tcp#3","%d","90,000 K"\n'
           '"Capture.exe","1003","Console","%d","10 K"\n' % (own, own + 1, own))
    exes = {1001: r"C:\Cadence\SPB_17.2\tools\bin\Capture.exe",
            1002: r"C:\Cadence\SPB_17.4\tools\bin\Capture.exe",
            1003: r"C:\Games\Capture.exe"}

    class R:
        def __init__(self, rc, out):
            self.returncode, self.stdout = rc, out
    with Patch(opt.subprocess, "run", lambda *a, **k: R(0, csv)), \
            Patch(opt, "process_exe", lambda pid: exes.get(pid, "")):
        cands = opt._session_capture_candidates()
        check("解析出三筆（PID、工作階段、路徑）",
              [(1001, own, exes[1001]), (1002, own + 1, exes[1002]), (1003, own, exes[1003])], cands)
        check("_root_capture_pids：只算本工作階段的 Cadence Capture", [1001], opt._root_capture_pids())
        check("1.1.0 的 capture_pids 不變（不分工作階段）", [1001, 1002, 1003], opt.capture_pids())
        with Patch(opt, "port_owner_pid", lambda port=9925: 1002):
            check("_root_bridge_pid：持有者在別的工作階段 -> 0", 0, opt._root_bridge_pid())
        with Patch(opt, "port_owner_pid", lambda port=9925: 1001):
            check("_root_bridge_pid：持有者在本工作階段 -> 它", 1001, opt._root_bridge_pid())
    with Patch(opt.subprocess, "run", lambda *a, **k: R(0, csv)), \
            Patch(opt, "process_exe", lambda pid: "" if pid == 1003 else exes.get(pid, "")):
        try:
            opt._root_capture_pids()
            check_true("本工作階段有讀不到路徑的 Capture.exe -> BridgeError", False)
        except opt.BridgeError as e:
            check_true("本工作階段有讀不到路徑的 Capture.exe -> BridgeError", "讀不到執行檔路徑" in str(e), str(e))
    for label, fake in (("tasklist 回非 0", lambda *a, **k: R(1, "")),
                        ("tasklist 啟動失敗", lambda *a, **k: (_ for _ in ()).throw(OSError("no tasklist")))):
        with Patch(opt.subprocess, "run", fake):
            try:
                opt._root_capture_pids()
                check_true(f"{label} -> BridgeError", False)
            except opt.BridgeError as e:
                check_true(f"{label} -> BridgeError", "無法列出執行中的 Capture" in str(e), str(e))


def test_e2():
    print("\nTEST: [E] 執行檔在 ROOT 底下、但不是 ROOT\\tools\\bin\\Capture.exe：不算屬於 ROOT")
    def odd(root):
        return os.path.join(root, "x", "y", "Capture.exe")
    root = r"C:\Cadence\SPB_17.2"
    check_true("舊的三層規則會把 ROOT\\x\\y\\Capture.exe 當成 ROOT 的", os.path.normcase(opt._root_from_exe(odd(root))) == os.path.normcase(root))
    check_true("_is_root_exe 不認它", not opt._is_root_exe(odd(root), root))
    check_true("_is_root_exe 不認 ROOT\\tools\\bin 底下別的 exe", not opt._is_root_exe(os.path.join(root, "tools", "bin", "evil.exe"), root))
    check_true("_is_root_exe 認 ROOT\\tools\\bin\\Capture.exe（不分大小寫）", opt._is_root_exe(root.upper() + r"\TOOLS\BIN\capture.exe", root))
    # 下面三個情境繞過行程清單的路徑篩選（真的清單會直接略過不是 \tools\bin\Capture.exe 的行程），
    # 直接驗證「屬於 ROOT」的比對本身。
    with RootEnv() as env:
        env.write_shim(env.root_a, strict_shim_bytes())
        env.add_proc(odd(env.root_a))
        with Patch(opt, "_root_capture_pids", lambda env=env: list(env.running)):
            rc, out = prune_cli(env, "dry", env.root_a)
        check("執行中的：exit 2", 2, rc)
        check_true("執行中的：訊息", "不屬於 --root 指定的安裝" in out and odd(env.root_a) in out, out)
    with RootEnv() as env:
        env.write_shim(env.root_a, strict_shim_bytes())
        env.add_running(env.root_a)
        env.owner = env.add_proc(odd(env.root_a), running=False)
        with Patch(opt, "_root_capture_pids", lambda env=env: list(env.running)):
            rc, out = prune_cli(env, "dry", env.root_a)
        check("bridge 對端：exit 2", 2, rc)
        check_true("bridge 對端：訊息", "接上的 Capture 不屬於 --root 指定的安裝" in out, out)
        check("bridge 對端：沒有送出任何 Tcl", [], env.scripts)
    with RootEnv() as env:
        def ol(pid, env=env):
            env.exes[pid] = odd(env.root_a)
            return pid
        env.on_launch = ol
        with Patch(opt, "_root_capture_pids", lambda env=env: list(env.running)):
            rc, out = prune_cli(env, "dry", env.root_a)
        check("啟動的那一個：exit 2", 2, rc)
        check_true("啟動的那一個：訊息", "接上的 Capture 不屬於 --root 指定的安裝" in out, out)
        check("啟動的那一個：沒有送出任何 Tcl", [], env.scripts)


def test_f2():
    print("\nTEST: [F] ROOT\\tools\\bin\\Capture.exe 或 pstswp.exe 是 reparse point：結束碼 2；netlist 之前再檢查一次")
    for name in ("Capture.exe", "pstswp.exe"):
        with RootEnv() as env:
            r = os.path.join(env.tmp, "Cadence", "SPB_L")
            os.makedirs(os.path.join(r, "tools", "bin"))
            os.makedirs(os.path.join(r, opt.AUTOLOAD_REL))
            if name != "Capture.exe":
                open(os.path.join(r, "tools", "bin", "Capture.exe"), "wb").close()
            target = os.path.join(env.tmp, "exe_target")
            os.makedirs(target)
            check_true(f"建立 junction（{name} -> 別處）", junction(os.path.join(r, "tools", "bin", name), target))
            rc, out = run_main(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--root", r])
            check(f"{name}: exit 2", 2, rc)
            check_true(f"{name}: 訊息", "reparse point" in out and name in out, out)
            check(f"{name}: 沒有留下備份", [], backups(env.dsn))
    with RootEnv() as env:
        target = os.path.join(env.tmp, "exe_target")
        os.makedirs(target)

        def fake_impl(*a, **k):
            p = os.path.join(env.root_a, "tools", "bin", "pstswp.exe")
            os.remove(p)
            junction(p, target)
            r = opt.PruneReport()
            r.verified, r.saved, r.dropped = True, True, ["DROP_ME"]
            r.capture_exe = capture_exe_of(env.root_a)
            return r
        with Patch(opt, "_prune_impl", fake_impl), Patch(opt, "_netlist_for_prune", env.trip("netlist")):
            rc, out = run_main(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--netlist", "--root", env.root_a])
        check("netlist 前 pstswp.exe 變成連結：exit 1", 1, rc)
        check_true("netlist 前 pstswp.exe 變成連結：訊息", "reparse point" in out and "pstswp.exe" in out, out)
        check("netlist 前 pstswp.exe 變成連結：pstswp 沒有跑", [], env.trips)


def test_g2():
    print("\nTEST: [G] --root 下啟動失敗、安裝 payload／shim 的檔案錯誤：BridgeError，結束碼 2")
    with RootEnv() as env:
        def boom(*a, **k):
            raise OSError(5, "Access is denied")
        with Patch(opt.subprocess, "Popen", boom):
            rc, out = prune_cli(env, "dry", env.root_a)
        check("啟動失敗：exit 2", 2, rc)
        check_true("啟動失敗：訊息", "無法啟動 --root 指定的 Capture" in out and capture_exe_of(env.root_a) in out, out)
    with RootEnv() as env:
        os.makedirs(os.path.dirname(env.install_dir), exist_ok=True)
        with open(env.install_dir, "w") as f:
            f.write("not a folder")
        rc, out = prune_cli(env, "dry", env.root_a)
        check("payload 寫入失敗：exit 2", 2, rc)
        check_true("payload 寫入失敗：訊息", "寫入 bridge 時發生檔案錯誤" in out, out)
        check_true("payload 寫入失敗：沒有 shim", not os.path.exists(shim_of(env.root_a)))
        check("payload 寫入失敗：沒有啟動", [], env.launches)
    with RootEnv() as env:
        with Patch(opt.subprocess, "Popen", boom):
            rc, out = prune_cli(env, "commit", env.root_a)
        check("--commit 時啟動失敗：exit 2，備份與常駐 shim 都已經在", (2, 1, True),
              (rc, len(backups(env.dsn)), os.path.isfile(shim_of(env.root_a))))
    with RootEnv() as env:
        os.makedirs(shim_of(env.root_a))
        try:
            opt._install_new(env.root_a)
            check_true("shim 位置是資料夾 -> BridgeError", False)
        except opt.BridgeError:
            check_true("shim 位置是資料夾 -> BridgeError", True)
        check_true("shim 位置是資料夾：資料夾還在", os.path.isdir(shim_of(env.root_a)))


def test_h2():
    print("\nTEST: [H] 沒有 Capture 在跑、9925 卻有回應：入口就拒絕，--commit 也不留備份")
    with RootEnv() as env:
        env.extra_alive = True
        rc, out = run_main(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--root", env.root_a])
        check("exit 2", 2, rc)
        check_true("訊息", "已經有程式在回應" in out, out)
        check("沒有留下備份", [], backups(env.dsn))
        check("沒有啟動", [], env.launches)
        check_true("沒有安裝 shim", not os.path.exists(shim_of(env.root_a)))


def test_k():
    print("\nTEST: [K] 接上執行中的 ROOT Capture 的等待期間按 Ctrl+C：停掉自動駕駛，回 130")
    with RootEnv() as env:
        env.write_shim(env.root_a, strict_shim_bytes())
        env.add_running(env.root_a)          # bridge 還沒回應（持有者 0）
        DummyPilot.instances.clear()

        def alive(timeout=4.0):
            raise KeyboardInterrupt
        with Patch(opt, "bridge_alive", alive):
            rc, out = prune_cli(env, "dry", env.root_a)
        check("exit 130", 130, rc)
        check_true("自動駕駛有啟動也有停掉", DummyPilot.instances and
                   all(p.started and p.stopped for p in DummyPilot.instances),
                   [(p.started, p.stopped) for p in DummyPilot.instances])
        check("沒有送出任何 Tcl", [], env.scripts)


def test_k2():
    print("\nTEST: [K] 接上執行中的 ROOT Capture，綁定時查不出 bridge 的持有者（拋 BridgeError）：自動駕駛也要停掉")
    with RootEnv() as env:
        env.write_shim(env.root_a, strict_shim_bytes())
        pid = env.add_running(env.root_a, own=True)
        DummyPilot.instances.clear()
        asked = []

        def owner():
            asked.append(1)
            if len(asked) > 1:
                raise opt.BridgeError("列不出行程（測試注入）")
            return pid
        err = None
        with Patch(opt, "_root_bridge_pid", owner):
            try:
                opt._ensure_capture_root("cancel", 180.0, env.root_a, None)
            except opt.BridgeError as e:
                err = e
        check_true("原本的錯誤照樣往外拋", err is not None and "列不出行程（測試注入）" in str(err), err)
        check("自動駕駛有啟動也有停掉", [(True, True)], [(p.started, p.stopped) for p in DummyPilot.instances])


def test_m():
    print("\nTEST: [M] --root 安裝時 payload 路徑含大括號：拒絕，而且不寫任何檔案")
    with RootEnv() as env:
        braced = os.path.join(env.tmp, "we{ird}", "OrcadPageTool")
        with Patch(opt, "INSTALL_DIR", braced), Patch(opt, "INSTALLED_TCL", os.path.join(braced, "capbridge.tcl")):
            before = listing(env.tmp)
            rc, out = prune_cli(env, "commit", env.root_a)
            check("CLI：exit 2", 2, rc)
            check_true("CLI：訊息說明大括號", "大括號" in out, out)
            check("CLI：沒有留下備份", [], backups(env.dsn))
            try:
                opt._install_new(env.root_a)
                check_true("_install_new -> BridgeError", False)
            except opt.BridgeError as e:
                check_true("_install_new -> BridgeError（大括號）", "大括號" in str(e), str(e))
            check("整個暫存樹沒有任何新增", before, listing(env.tmp))


def test_n():
    print("\nTEST: [N] 綁定之後 bridge 持有者換人：下一次 Tcl 之前就拒絕，結束碼 2，不送出")
    for mode in ("dry", "commit"):
        with RootEnv() as env:
            def on_script(s, env=env):
                if len(env.scripts) == 1:      # 第一個指令（推函式庫）送出之後換人
                    env.owner = env.add_proc(capture_exe_of(env.root_a), running=False)
            env.on_script = on_script
            rc, out = prune_cli(env, mode, env.root_a)
            check(f"{mode}: exit 2", 2, rc)
            check_true(f"{mode}: 訊息", "已經不是剛才確認過的 Capture" in out, out)
            check(f"{mode}: 換人之後一個指令都沒送", 1, len(env.scripts))
            check(f"{mode}: 綁定在結束時清掉", 0, opt._bound_peer_pid)
    with RootEnv() as env:
        state = {"killed": False}
        env.on_kill = lambda pid: state.__setitem__("killed", True)

        def on_script(s, env=env):
            if state["killed"] and len(env.launches) == 2 and not s.startswith("::pp::scan"):
                env.owner = env.add_proc(capture_exe_of(env.root_a), running=False)
        env.on_script = on_script
        rc, out = prune_cli(env, "commit", env.root_a)
        check("重開後換人：exit 2", 2, rc)
        check_true("重開後換人：訊息", "已經不是剛才確認過的 Capture" in out, out)
        check_true("重開後換人：沒有最終驗收", "最終驗收" not in out, out)
    with RootEnv() as env:
        with Patch(opt, "_root_bridge_pid", env.trip("_root_bridge_pid")), \
                Patch(opt, "ensure_bridge", lambda *a, **k: (0, None)):
            rc, out = run_main(["prune", env.dsn, "--pattern", KEEP, "--keep-open"])
        check("不給 --root：exit 0", 0, rc)
        check("不給 --root：沒有查 bridge 持有者", [], env.trips)


def test_old_ensure_capture():
    print("\nTEST: [I] 公開的 ensure_capture(root=...) 維持 1.1.0：只決定啟動哪一支，不做 --root 的檢查與綁定")
    with RootEnv() as env:
        with contextlib.redirect_stdout(io.StringIO()):
            pid, pilot = opt.ensure_capture(root=env.root_a)
        check("啟動 ROOT 的 Capture.exe（沒有 shim 也照 1.1.0 啟動）", [capture_exe_of(env.root_a)], env.launches)
        check("沒有對端綁定", 0, opt._bound_peer_pid)



# ===========================================================================
# prune --ephemeral（1.3.0，用完即棄）。與 VB 版 EphemeralTests.vb 對應。
# ===========================================================================
EPH_USER = "TESTDOM\\tester"
EPH_NOW = 1800000000
ME_SID = "S-1-5-21-1000000000-2000000000-3000000000-1001"
OTHER_SID = "S-1-5-21-1111111111-2222222222-3333333333-1002"
ADMINS_SID = "S-1-5-32-544"


class EphEnv(RootEnv):
    """RootEnv 加上 --ephemeral 需要的替換點：假的 %LOCALAPPDATA%、使用者、擁有者、listener、時間與 nonce。"""

    def __init__(self):
        super().__init__()
        self.lad = os.path.join(self.tmp, "LocalAppData")
        os.makedirs(self.lad, exist_ok=True)
        self.autoload = os.path.join(self.root_a, opt.AUTOLOAD_REL)
        self.shim = shim_of(self.root_a)
        self.nonces = []
        self.once_at_launch = []
        self.version = "capbridge wire protocol v2, port 9925"
        self.listener = ["127.0.0.1:9925"]
        self.owners = {}
        self.loose = []
        self.on_script_reply = None
        self.full_scripts = []
        self.launched_pids = []
        self.closes = []
        self.close_roots = []
        self.close_ok = True

    def _close(self, pid, pilot, root=None):
        """取代 _close_launched：記下要關的 PID（與傳進來的 root）；close_ok=False 模擬關不掉。"""
        self.closes.append(pid)
        self.close_roots.append(root)
        if self.close_ok:
            if pid in self.running:
                self.running.remove(pid)
            if self.owner == pid:
                self.owner = 0
        return self.close_ok

    def _nonce(self):
        n = "00000000000000%02x" % (0xA0 + len(self.nonces))
        self.nonces.append(n)
        return n

    def _owner(self, p):
        return self.owners.get(os.path.normcase(os.path.abspath(p)), ME_SID)

    def _popen(self, argv, *a, **k):
        if argv[0].lower().endswith("capture.exe"):
            for n in sorted(os.listdir(self.autoload)):
                if n.startswith("orcad_page_tool_once_"):
                    with open(os.path.join(self.autoload, n), "rb") as f:
                        self.once_at_launch.append((n, f.read()))
        r = super()._popen(argv, *a, **k)
        self.launched_pids.append(r.pid)
        return r

    def _tcl(self, s, timeout=120.0):
        self.full_scripts.append(s)
        if self.on_script_reply:
            r = self.on_script_reply(s)
            if r is not None:
                self.scripts.append(s[:40])
                return r
        if s == opt.ONCE_PROBE_SCRIPT:
            self.scripts.append(s[:40])
            return ("once.loaded=1 once.nonce=" + (self.nonces[-1] if self.nonces else "-") +
                    " once.selfdelete=0 once.foreign_first=0 once.sourced=1 once.fp_at_load=20/900 fp_now=20/900")
        if s == "::ccb::version":
            self.scripts.append(s[:40])
            return self.version
        return super()._tcl(s, timeout)

    def __enter__(self):
        super().__enter__()
        st = self._stack
        st.enter_context(Patch(opt, "_local_appdata", lambda: self.lad))
        st.enter_context(Patch(opt, "_current_user_name", lambda: EPH_USER))
        st.enter_context(Patch(opt, "_current_user_sid", lambda: ME_SID))
        st.enter_context(Patch(opt, "_file_owner_sid", self._owner))
        st.enter_context(Patch(opt, "_loose_writers", lambda d: list(self.loose)))
        st.enter_context(Patch(opt, "_listener_addrs", lambda pid: list(self.listener)))
        st.enter_context(Patch(opt, "_now_unix", lambda: EPH_NOW))
        st.enter_context(Patch(opt, "_new_nonce", self._nonce))
        st.enter_context(Patch(opt, "_install_new", self.trip("_install_new")))
        st.enter_context(Patch(opt, "install", self.trip("install")))
        st.enter_context(Patch(opt, "_close_launched", self._close))
        return self

    @property
    def once_left(self):
        return [n for n in os.listdir(self.autoload) if n.startswith("orcad_page_tool_once_")]

    @property
    def sent_resource(self):
        want = "source {%s}" % os.path.join(self.install_dir, "capbridge.tcl").replace("\\", "/")
        return want in self.full_scripts

    @property
    def sent_pp(self):
        return any(s.startswith("::pp::") for s in self.full_scripts)

    def run(self, mode, *extra):
        argv = ["prune", self.dsn, "--pattern", KEEP]
        if mode == "commit":
            argv += ["--commit", "--save"]
        argv += ["--keep-open", "--root", self.root_a, "--ephemeral", *extra]
        return run_main(argv)


def our_shim_bytes(env):
    return opt._shim_body().encode("utf-8")


def test_eph_once_body():
    print("\nTEST: [ephemeral] 一次性檔的位元組：ASCII、CRLF、標記、第二行的值、身分與期限、自刪條件")
    name = "orcad_page_tool_once_0123456789abcdef.tcl"
    text = opt._once_body(name, EPH_USER, "C:/Users/tester/AppData/Local", 1800000600)
    lines = text.split("\r\n")
    check_true("全部是 ASCII", all(ord(c) < 128 for c in text))
    check_true("只有 CRLF", "\n" not in text.replace("\r\n", "") and "\r" not in text.replace("\r\n", ""))
    check("第一行是標記", "# ORCAD_PAGE_TOOL_ONCE_V1", lines[0])
    check("第二行是這次的值",
          f"# expires=1800000600|name={name}|user={EPH_USER}|lad=C:/Users/tester/AppData/Local", lines[1])
    check_true("身分比對", r'if {![string equal -nocase $user "$::env(USERDOMAIN)\\$::env(USERNAME)"]} { return }' in text)
    check_true("期限比對", "if {[clock seconds] > $expires} { return }" in text)
    check_true("自刪條件", "if {[string equal $name [file tail $me]] && [string equal -nocase capAutoLoad "
                         "[file tail [file dirname $me]]]} {" in text)
    check_true("順序：身分 → 自刪 → source → 記錄",
               text.index("$::env(USERDOMAIN)") < text.index("file delete") < text.index("uplevel #0 [list source")
               < text.index("array set ::orcad_page_tool_once"))


def test_eph_lifecycle():
    print("\nTEST: [ephemeral] 寫入 → 啟動 → bridge 回應後刪除；dry run 與 --commit --save（重開寫新的一次性檔）")
    for mode in ("dry", "commit"):
        with EphEnv() as env:
            before = listing(env.root_a)
            rc, out = env.run(mode)
            check(f"{mode}: exit 0", 0, rc)
            check(f"{mode}: 啟動次數", 1 if mode == "dry" else 2, len(env.launches))
            check(f"{mode}: 每次啟動時都有一個一次性檔", len(env.launches), len(env.once_at_launch))
            for i, (n, b) in enumerate(env.once_at_launch):
                check(f"{mode}: 第 {i + 1} 次的檔名", f"orcad_page_tool_once_{env.nonces[i]}.tcl", n)
                check_true(f"{mode}: 第 {i + 1} 次的內容 = _once_body(...)",
                           b == opt._once_body(n, EPH_USER, env.lad.replace("\\", "/"), EPH_NOW + 600).encode("ascii"))
            check(f"{mode}: 跑完沒有留下一次性檔", [], env.once_left)
            check(f"{mode}: capAutoLoad 跟執行前相同", before, listing(env.root_a))
            check_true(f"{mode}: payload 照舊安裝", os.path.isfile(os.path.join(env.install_dir, "capbridge.tcl")))
            check_true(f"{mode}: 印出 once 的值",
                       f"  once: present_at_delete=1 once.loaded=1 once.nonce={env.nonces[0]}" in out and
                       " listener=127.0.0.1:9925 version=capbridge wire protocol v2" in out, out)
            check_true(f"{mode}: 重新 source 了本工具的 payload", env.sent_resource, env.full_scripts)
            check(f"{mode}: 沒有呼叫 install／_install_new／find_installs", [], env.trips)
    # 錯誤路徑：一次性檔一律刪掉
    def owner_other(env):
        env.on_launch = lambda pid: env.add_proc(capture_exe_of(env.root_a), running=False)

    def probe_fails(env):
        def r(s):
            if s == opt.ONCE_PROBE_SCRIPT:
                raise opt.CaptureError("boom")
            return None
        env.on_script_reply = r

    def source_fails(env):
        def r(s):
            if s.startswith("source {"):
                raise opt.CaptureError("source failed")
            return None
        env.on_script_reply = r

    for label, setup, msg in (("bridge 持有者不是啟動的那一個", owner_other, "持有者不是本次接上或啟動的 Capture"),
                              ("讀回 once 時 Capture 端錯誤", probe_fails, "boom"),
                              ("重新 source 失敗", source_fails, "source failed")):
        for mode in ("dry", "commit"):
            with EphEnv() as env:
                setup(env)
                rc, out = env.run(mode)
                tag = f"{label}/{mode}"
                check(f"{tag}: exit 2", 2, rc)
                check_true(f"{tag}: 訊息", msg in out, out)
                check(f"{tag}: 沒有留下一次性檔", [], env.once_left)
                check_true(f"{tag}: 沒有送出刪頁或掃描", not env.sent_pp, env.full_scripts)
                check(f"{tag}: 綁定已清掉", 0, opt._bound_peer_pid)
                # bridge 回應之後的失敗，只關這次啟動的那一個 PID，原本的錯誤先印
                check(f"{tag}: 關閉了這次啟動的那一個 PID", env.launched_pids[:1], env.closes)
                closed = f"已關閉本次啟動的 Capture（PID {env.launched_pids[0]}）"
                check_true(f"{tag}: 原本的錯誤先印，再印已關閉",
                           msg in out and closed in out and out.index(msg) < out.index(closed), out)
    with EphEnv() as env:
        def boom(argv, *a, **k):
            raise OSError("access denied")
        with Patch(opt.subprocess, "Popen", boom):
            rc, out = env.run("dry")
        check("啟動失敗：exit 2", 2, rc)
        check_true("啟動失敗：訊息", "無法啟動 --root 指定的 Capture" in out, out)
        check("啟動失敗：沒有留下一次性檔", [], env.once_left)
        check("啟動失敗：不關任何 Capture", [], env.closes)
    with EphEnv() as env:
        env.on_launch = lambda pid: 0
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                opt._ensure_capture_ephemeral("schematic", 0.2, env.root_a)
            check_true("bridge 沒回應 -> BridgeError", False)
        except opt.BridgeError as e:
            check_true("bridge 沒回應：訊息", "秒內沒有回應" in str(e), str(e))
        check("bridge 沒回應：沒有留下一次性檔", [], env.once_left)
        check("bridge 沒回應：照舊不關 Capture", [], env.closes)
    # Capture 載入時已經自刪
    with EphEnv() as env:
        def selfdel(pid):
            for n in env.once_left:
                os.remove(os.path.join(env.autoload, n))
            return pid
        env.on_launch = selfdel
        rc, out = env.run("dry")
        check("已自刪：exit 0", 0, rc)
        check_true("已自刪：present_at_delete=0", "once: present_at_delete=0" in out, out)
    # 刪不掉：印出警告，不改結束碼
    with EphEnv() as env:
        real_remove = os.remove

        def no_remove(p, *a, **k):
            if os.path.basename(p).startswith("orcad_page_tool_once_"):
                raise PermissionError("locked")
            return real_remove(p, *a, **k)
        with Patch(opt.os, "remove", no_remove):
            rc, out = env.run("dry")
        check("刪不掉：exit 0", 0, rc)
        check("刪不掉：警告只印一次", 1, out.count("一次性檔刪不掉"))
        for n in env.once_left:
            real_remove(os.path.join(env.autoload, n))


def test_eph_f8():
    print("\nTEST: [ephemeral] 最終路徑不在 capAutoLoad：不寫內容、不啟動、不留檔；O_EXCL 已存在就失敗")
    with EphEnv() as env:
        with Patch(opt, "_once_final_path_hook", lambda p: "C:\\elsewhere\\" + os.path.basename(p or "x")):
            rc, out = env.run("dry")
        check("exit 2", 2, rc)
        check_true("訊息", "實際落在 capAutoLoad 以外的地方" in out, out)
        check("沒有啟動", [], env.launches)
        check("沒有留下一次性檔", [], env.once_left)
    with EphEnv() as env:
        body = b"x\r\n"
        p = opt._write_once_file(env.autoload, "orcad_page_tool_once_00000000000000ff.tcl", body)
        check_true("_write_once_file：位元組正確", open(p, "rb").read() == body)
        try:
            opt._write_once_file(env.autoload, "orcad_page_tool_once_00000000000000ff.tcl", body)
            check_true("_write_once_file：已存在就失敗", False)
        except opt.BridgeError:
            check_true("_write_once_file：已存在就失敗", True)


def test_eph_attach_refused():
    print("\nTEST: [ephemeral] 這個工作階段已有 Capture 在跑：exit 2，不接上、不寫任何檔")
    for mode in ("dry", "commit"):
        with EphEnv() as env:
            env.add_running(env.root_a, own=True)
            before = listing(env.tmp)
            rc, out = env.run(mode)
            check(f"{mode}: exit 2", 2, rc)
            check_true(f"{mode}: 訊息", "--ephemeral 只用自己啟動的 Capture，請先關掉 Capture" in out, out)
            check(f"{mode}: 沒有寫任何檔", before, listing(env.tmp))
            check(f"{mode}: 沒有啟動", [], env.launches)
            check(f"{mode}: 沒有送出任何 Tcl", [], env.full_scripts)
    with EphEnv() as env:
        env.on_kill = lambda pid: env.add_proc(capture_exe_of(env.root_a))
        rc, out = env.run("commit")
        check("重開前有 Capture：exit 2", 2, rc)
        check("重開前有 Capture：只啟動過第一次", 1, len(env.launches))
        check("重開前有 Capture：沒有留下一次性檔", [], env.once_left)


def other_tool_shim_v2() -> bytes:
    """別的工具寫的 shim：從啟動 Capture 的帳號的 LOCALAPPDATA 載入它自己的 server，檔案裡沒有路徑。"""
    return ("# capbridgeInit.tcl - autoload shim written by another tool. shim-version: 2\r\n"
            "#\r\n"
            "catch { source [file join $env(LOCALAPPDATA) OtherTool capbridge.tcl] }\r\n").encode("ascii")


def other_tool_shim_v1(tcl_path: str) -> bytes:
    """別的工具寫的 shim：把 server 的路徑直接寫進檔案。"""
    return ("# capbridgeInit.tcl - autoload shim written by another tool.\r\n"
            "#      " + tcl_path + "\r\n"
            "\r\n"
            "catch { source {" + tcl_path.replace("\\", "/") + "} }\r\n").encode("utf-8")


def test_eph_shim_table():
    print("\nTEST: [ephemeral] capbridgeInit.tcl 的分類表：每一列（別的工具寫的 shim 一律當外來的拒絕）")

    def other_payload(env):
        return os.path.join(env.lad, "OtherTool", "capbridge.tcl")
    rows = [
        ("沒有", None, 0, None),
        ("本工具的（本帳號）", our_shim_bytes, 0, "已移除這個帳號用本工具裝的常駐 shim"),
        ("本工具標記、別的帳號",
         lambda e: ("# %s\ncatch { source {C:/Users/someone/AppData/Local/OrcadPageTool/capbridge.tcl} }\n"
                    % opt.SHIM_MARKER).encode("utf-8"), 2, "帶有本工具的標記"),
        ("本工具的（本帳號），換行被改過", lambda e: our_shim_bytes(e).replace(b"\n", b"\r\n"), 2,
         "內容與你這個帳號會寫的不同\n（可能載入別的帳號或別的位置的 payload，或被改過）"),
        ("別的工具（載入本帳號 LOCALAPPDATA 底下它自己的 server）", lambda e: other_tool_shim_v2(), 2, "不在相容清單上"),
        ("別的工具（路徑指向本帳號）", lambda e: other_tool_shim_v1(other_payload(e)), 2, "不在相容清單上"),
        ("別的工具（路徑指向別的帳號）",
         lambda e: other_tool_shim_v1(r"C:\Users\someone\AppData\Local\OtherTool\capbridge.tcl"),
         2, "不在相容清單上"),
        ("其他外來", lambda e: b"catch { source {D:/tools/other-bridge/capbridgeInit.tcl} }\n", 2, "不在相容清單上"),
        ("其他外來，說明接受的條件", lambda e: b"puts hi\n", 2, "只接受內容與你這個帳號的 shim 逐位元組相同的檔案"),
    ]
    for label, make, want_rc, msg in rows:
        with EphEnv() as env:
            if make:
                env.write_shim(env.root_a, make(env))
            before = open(env.shim, "rb").read() if os.path.isfile(env.shim) else None
            rc, out = env.run("dry")
            check(f"{label}: exit {want_rc}", want_rc, rc)
            if msg:
                check_true(f"{label}: 訊息", msg in out, out)
            if want_rc == 2:
                check_true(f"{label}: 訊息寫出檔名", env.shim in out, out)
                check(f"{label}: 沒有啟動", [], env.launches)
                check_true(f"{label}: shim 原封不動", open(env.shim, "rb").read() == before)
    with EphEnv() as env:
        os.makedirs(env.shim)
        rc, out = env.run("dry")
        check("資料夾: exit 2", 2, rc)
    with EphEnv() as env:
        target = os.path.join(env.tmp, "junction_target")
        os.makedirs(target)
        junction(env.shim, target)
        rc, out = env.run("dry")
        check("reparse: exit 2", 2, rc)
        check_true("reparse: 訊息", "reparse point" in out, out)
    with EphEnv() as env:
        env.write_shim(env.root_a, other_tool_shim_v2())
        real_open = open

        def deny(p, *a, **k):
            if os.path.normcase(str(p)) == os.path.normcase(env.shim):
                raise PermissionError("denied")
            return real_open(p, *a, **k)
        with Patch(opt, "open", deny):
            rc, out = env.run("dry")
        check("讀不到: exit 2", 2, rc)
        check_true("讀不到: 訊息", "讀不到、是資料夾" in out, out)
    with EphEnv() as env:
        # 別的工具的 shim，它要載入的 payload 也存在而且屬於本人：照樣當外來的拒絕，不看 payload
        env.write_shim(env.root_a, other_tool_shim_v2())
        p = other_payload(env)
        os.makedirs(os.path.dirname(p))
        with open(p, "w") as f:
            f.write("# fake")
        before = open(env.shim, "rb").read()
        rc, out = env.run("dry")
        check("別的工具的 shim、payload 屬於本人：exit 2", 2, rc)
        check_true("別的工具的 shim、payload 屬於本人：訊息", "不在相容清單上" in out and env.shim in out, out)
        check("別的工具的 shim、payload 屬於本人：沒有啟動", [], env.launches)
        check_true("別的工具的 shim、payload 屬於本人：shim 原封不動", open(env.shim, "rb").read() == before)
    # 分類函式本身：別的工具的 shim 不會被判成 none 或 ours
    with EphEnv() as env:
        for label, b in (("v2 形式", other_tool_shim_v2()),
                         ("v1 形式、本帳號", other_tool_shim_v1(other_payload(env))),
                         ("v2 形式換成 LF", other_tool_shim_v2().replace(b"\r\n", b"\n"))):
            check(f"_classify_shim_bytes：別的工具的 shim（{label}）是 foreign", "foreign", opt._classify_shim_bytes(b))


def test_eph_autoload_owners():
    print("\nTEST: [ephemeral] capAutoLoad 裡其他 *.tcl 的擁有者不符就拒絕；一般使用者可寫只警告")
    for sid, want in ((OTHER_SID, 2), (ADMINS_SID, 0), ("S-1-5-18", 0), (ME_SID, 0)):
        for nm in ("other.tcl", "UPPER.TCL", "x.tclx"):
            with EphEnv() as env:
                p = os.path.join(env.autoload, nm)
                with open(p, "w") as f:
                    f.write("puts hi")
                env.owners[os.path.normcase(os.path.abspath(p))] = sid
                rc, out = env.run("dry")
                check(f"{nm} 擁有者 {sid}: exit {want}", want, rc)
                if want == 2:
                    check_true(f"{nm}: 訊息寫出檔名與擁有者", p in out and OTHER_SID in out, out)
                    check(f"{nm}: 沒有啟動", [], env.launches)
    with EphEnv() as env:
        env.loose = ["Users", "Authenticated Users"]
        rc, out = env.run("dry")
        check("一般使用者可寫：exit 0", 0, rc)
        check_true("一般使用者可寫：警告", "⚠ 警告：capAutoLoad 一般使用者也能寫入（Users、Authenticated Users）" in out, out)
        check("一般使用者可寫：警告只印一次", 1, out.count("一般使用者也能寫入"))
    d = tempfile.mkdtemp(prefix="page_tool_root_test_acl_")
    try:
        f = os.path.join(d, "a.tcl")
        open(f, "w").close()
        check("_file_owner_sid（真的）= _current_user_sid（真的）", opt._current_user_sid(), opt._file_owner_sid(f))
        check_true("_loose_writers（真的）讀得到 ACL", opt._loose_writers(d) is not None)
        check("_loose_writers（真的）不存在回 None", None, opt._loose_writers(os.path.join(d, "nope")))
        check("_file_owner_sid（真的）不存在回 None", None, opt._file_owner_sid(os.path.join(d, "nope.tcl")))
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_eph_listener_version():
    print("\nTEST: [ephemeral] listener 必須正好是 127.0.0.1:9925；重新 source 之後 version 不是 v2 就中止")
    for label, addrs in (("0.0.0.0", ["0.0.0.0:9925"]), ("127.0.0.1 加 [::]", ["127.0.0.1:9925", "[::]:9925"]),
                         ("查不到", [])):
        with EphEnv() as env:
            env.listener = addrs
            rc, out = env.run("commit")
            check(f"{label}: exit 2", 2, rc)
            check_true(f"{label}: 訊息", "bridge 的 listener 不是只有 127.0.0.1:9925" in out, out)
            check(f"{label}: 沒有送出任何 Tcl", [], env.full_scripts)
            check(f"{label}: 沒有留下一次性檔", [], env.once_left)
            check(f"{label}: 關閉了這次啟動的那一個 PID", env.launched_pids[:1], env.closes)
            check_true(f"{label}: 原本的錯誤先印，再印已關閉",
                       out.index("bridge 的 listener 不是只有") < out.index("已關閉本次啟動的 Capture"), out)
    with EphEnv() as env:
        env.listener = ["0.0.0.0:9925"]
        env.close_ok = False
        other = env.add_proc(capture_exe_of(env.root_a), running=False)
        rc, out = env.run("dry")
        pid = env.launched_pids[0]
        check("關不掉：exit 2", 2, rc)
        check("關不掉：只試著關這次啟動的那一個", [pid], env.closes)
        check_true("關不掉：沒有碰其他 PID", other not in env.closes and not env.kills)
        check_true("關不掉：訊息寫出 PID、9925 可能還開著、下次執行前要先關掉",
                   f"本次啟動的 Capture（PID {pid}）沒有關掉，127.0.0.1:9925 可能還開著。"
                   "下次執行之前，請先關掉這個 Capture。" in out, out)
        check_true("關不掉：原本的錯誤先印", out.index("bridge 的 listener 不是只有") < out.index("沒有關掉"), out)
    sample = ("  TCP    127.0.0.1:9925   0.0.0.0:0   LISTENING   4242\n"
              "  TCP    0.0.0.0:19925    0.0.0.0:0   LISTENING   4242\n"
              "  TCP    [::]:9925        [::]:0      LISTENING   4242\n"
              "  TCP    127.0.0.1:9925   0.0.0.0:0   LISTENING   77\n")
    check("_parse_listener_addrs", ["127.0.0.1:9925", "[::]:9925"], opt._parse_listener_addrs(sample, 4242, 9925))
    for mode in ("dry", "commit"):
        with EphEnv() as env:
            env.version = "capbridge wire protocol v1, port 9925"
            rc, out = env.run(mode)
            check(f"version v1/{mode}: exit 2", 2, rc)
            check_true(f"version v1/{mode}: 訊息", "不是 wire protocol v2" in out, out)
            check_true(f"version v1/{mode}: 先重新 source", env.sent_resource, env.full_scripts)
            check_true(f"version v1/{mode}: 沒有送出刪頁或掃描", not env.sent_pp, env.full_scripts)
            check(f"version v1/{mode}: 關閉了這次啟動的那一個 PID", env.launched_pids[:1], env.closes)
    with EphEnv() as env:
        # --save 重開（同一個函式）時 version 不是 v2：只關重開的那一個
        def on_kill(pid):
            env.version = "capbridge wire protocol v1, port 9925"
        env.on_kill = on_kill
        rc, out = env.run("commit")
        check("重開時 version 不對：exit 2", 2, rc)
        check("重開時 version 不對：啟動兩次", 2, len(env.launched_pids))
        check("重開時 version 不對：只關重開的那一個", env.launched_pids[1:2], env.closes)
        check("重開時 version 不對：沒有留下一次性檔", [], env.once_left)
    with EphEnv() as env:
        # Ctrl+C（KeyboardInterrupt）：照舊不關
        def intr(s):
            if s == opt.ONCE_PROBE_SCRIPT:
                raise KeyboardInterrupt
            return None
        env.on_script_reply = intr
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                opt._ensure_capture_ephemeral("schematic", 5.0, env.root_a)
            check_true("中斷 -> KeyboardInterrupt", False)
        except KeyboardInterrupt:
            check_true("中斷 -> KeyboardInterrupt", True)
        check("中斷：不關 Capture", [], env.closes)
        check("中斷：沒有留下一次性檔", [], env.once_left)
    with EphEnv() as env:
        def tamper(pid):
            with open(os.path.join(env.install_dir, "capbridge.tcl"), "a") as f:
                f.write("# tampered")
            return pid
        env.on_launch = tamper
        rc, out = env.run("dry")
        check("payload 被換掉：exit 2", 2, rc)
        check_true("payload 被換掉：沒有 source", not env.sent_resource, env.full_scripts)
        check("payload 被換掉：關閉了這次啟動的那一個 PID", env.launched_pids[:1], env.closes)
        check("payload 被換掉：_close_launched 收到選中的 ROOT", [env.root_a], env.close_roots)


def _long_lived():
    """活著的無害行程（ping 約 10 分鐘），當成「本次啟動的 Capture」，用真的 handle 判斷結束與否。"""
    return subprocess.Popen([os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "PING.EXE"),
                             "-n", "600", "127.0.0.1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def test_eph_close_launched_real_handle():
    print("\nTEST: [ephemeral] _close_launched 握住 handle：只看 handle 判斷結束，執行檔不符不送關閉")
    root = r"C:\FakeCadence\SPB_X"
    root_exe = os.path.join(root, "tools", "bin", "Capture.exe")
    # 1. tasklist 失敗（capture_pids 回空清單）：close_capture 認不出行程，什麼都不送 -> 沒關掉
    proc = _long_lived()
    try:
        calls = []

        def no_run(argv, *a, **k):
            calls.append(list(argv))
            raise AssertionError("不該送出 taskkill")
        with Patch(opt, "_held_image", lambda h: root_exe), Patch(opt, "capture_pids", lambda: []), \
                Patch(opt.subprocess, "run", no_run):
            note = opt._close_launched_note(proc.pid, None, root)
        check_true("tasklist 失敗：印「沒有關掉」", f"PID {proc.pid}）沒有關掉，127.0.0.1:9925 可能還開著" in note, note)
        check_true("tasklist 失敗：行程確實還活著", proc.poll() is None)
        check("tasklist 失敗：沒有送 taskkill（close_capture 的既有行為）", [], calls)
    finally:
        proc.kill()
        proc.wait(10)
    # 2. 執行檔不是 <root>\tools\bin\Capture.exe：不送任何關閉 -> 沒關掉
    proc = _long_lived()
    try:
        sent = []
        with Patch(opt, "close_capture", lambda pid, pilot=None, timeout=30.0: sent.append(pid) or True):
            note = opt._close_launched_note(proc.pid, None, root)
        check("執行檔不符：沒有呼叫 close_capture", [], sent)
        check_true("執行檔不符：印「沒有關掉」", "沒有關掉" in note, note)
        check_true("執行檔不符：行程沒被動到", proc.poll() is None)
    finally:
        proc.kill()
        proc.wait(10)
    # 3. 正常情況：執行檔相符、close_capture 真的讓行程結束 -> 已關閉
    proc = _long_lived()
    try:
        sent = []

        def really_close(pid, pilot=None, timeout=30.0):
            sent.append(pid)
            proc.kill()
            proc.wait(10)
            return True
        with Patch(opt, "_held_image", lambda h: root_exe.upper()), Patch(opt, "close_capture", really_close):
            note = opt._close_launched_note(proc.pid, None, root + "\\")
        check("正常：只關這一個 PID", [proc.pid], sent)
        check("正常：印「已關閉」", f"已關閉本次啟動的 Capture（PID {proc.pid}）。", note)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(10)
    # 4. close_capture 回 True 但 handle 說還活著 -> 沒關掉
    proc = _long_lived()
    try:
        with Patch(opt, "_held_image", lambda h: root_exe), \
                Patch(opt, "close_capture", lambda pid, pilot=None, timeout=30.0: True):
            ok = opt._close_launched(proc.pid, None, root)
        check("close_capture 回 True 但行程還活著：算沒關掉", False, ok)
    finally:
        proc.kill()
        proc.wait(10)
    # 5. 已經結束的行程：算關掉，不呼叫 close_capture
    proc = _long_lived()
    pid = proc.pid
    proc.kill()
    proc.wait(10)
    sent = []
    with Patch(opt, "close_capture", lambda pid, pilot=None, timeout=30.0: sent.append(pid) or True):
        ok = opt._close_launched(pid, None, root)
    check("已經結束：算關掉", True, ok)
    check("已經結束：沒有呼叫 close_capture", [], sent)
    # 6. 讀不到執行檔路徑、行程還在跑 -> 沒關掉、不送關閉
    proc = _long_lived()
    try:
        sent = []
        with Patch(opt, "_held_image", lambda h: ""), \
                Patch(opt, "close_capture", lambda pid, pilot=None, timeout=30.0: sent.append(pid) or True):
            ok = opt._close_launched(proc.pid, None, root)
        check("讀不到執行檔、還在跑：算沒關掉", False, ok)
        check("讀不到執行檔、還在跑：沒有呼叫 close_capture", [], sent)
        check_true("讀不到執行檔、還在跑：行程沒被動到", proc.poll() is None)
    finally:
        proc.kill()
        proc.wait(10)
    # 7. 讀執行檔路徑的那一刻剛好結束（讀不到）-> 再看一次 handle，算關掉
    proc = _long_lived()
    try:
        sent = []

        def gone(h):
            proc.kill()
            proc.wait(10)
            return ""
        with Patch(opt, "_held_image", gone), \
                Patch(opt, "close_capture", lambda pid, pilot=None, timeout=30.0: sent.append(pid) or True):
            ok = opt._close_launched(proc.pid, None, root)
        check("讀不到執行檔、已經結束：算關掉", True, ok)
        check("讀不到執行檔、已經結束：沒有呼叫 close_capture", [], sent)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(10)


def test_eph_lad_trailing_separator():
    print("\nTEST: [ephemeral] LOCALAPPDATA 以 \\ 或 / 結尾：exit 2，不寫任何檔")
    for sep in ("\\", "/"):
        with EphEnv() as env:
            with Patch(opt, "_local_appdata", lambda sep=sep: env.lad + sep):
                before = listing(env.tmp)
                rc, out = env.run("dry")
            check(f"結尾 {sep}：exit 2", 2, rc)
            check_true(f"結尾 {sep}：訊息（原始值）",
                       "一次性檔要寫入的 LOCALAPPDATA 含有無法安全寫進 Tcl 的字元" in out and
                       f"拒絕執行：{env.lad}{sep}" in out, out)
            check(f"結尾 {sep}：沒有寫任何檔", before, listing(env.tmp))
            check(f"結尾 {sep}：沒有啟動", [], env.launches)


def test_eph_write_failures():
    print("\nTEST: [ephemeral] 寫入內容失敗、讀回失敗、讀回不符：拋 BridgeError，剛建立的一次性檔已刪掉")

    def fail_write(stage, data):
        if stage == "write":
            raise OSError("disk full")
        return data

    def fail_read(stage, data):
        if stage == "readback":
            raise OSError("read error")
        return data

    def mismatch(stage, data):
        return data + b"A" if stage == "readback" else data
    for label, hook, msg in (("寫入失敗", fail_write, "寫入一次性檔時發生檔案錯誤"),
                             ("讀回失敗", fail_read, "寫入一次性檔時發生檔案錯誤"),
                             ("讀回不符", mismatch, "讀回來不對")):
        with EphEnv() as env, Patch(opt, "_once_fault_hook", hook):
            name = "orcad_page_tool_once_00000000000000e1.tcl"
            try:
                opt._write_once_file(env.autoload, name, b"x\r\n")
                check_true(f"{label} -> BridgeError", False)
            except opt.BridgeError as e:
                check_true(f"{label}：原本的錯誤訊息", msg in str(e), str(e))
            check_true(f"{label}：剛建立的一次性檔已刪掉", not os.path.exists(os.path.join(env.autoload, name)))
            rc, out = env.run("dry")
            check(f"{label}（CLI）：exit 2", 2, rc)
            check(f"{label}（CLI）：沒有啟動", [], env.launches)
            check(f"{label}（CLI）：沒有留下一次性檔", [], env.once_left)
    with EphEnv() as env:
        name = "orcad_page_tool_once_00000000000000e2.tcl"
        p = opt._write_once_file(env.autoload, name, b"x\r\n")
        try:
            opt._write_once_file(env.autoload, name, b"y")
            check_true("已存在 -> BridgeError", False)
        except opt.BridgeError:
            check_true("已存在的檔不是這次建立的，不刪、不改", open(p, "rb").read() == b"x\r\n")


def test_eph_d2_cannot_remove():
    print("\nTEST: [ephemeral] 舊的常駐 shim 刪不掉：照常執行，警告寫明後果與移除方法")
    with EphEnv() as env:
        env.write_shim(env.root_a, our_shim_bytes(env))
        with open(env.shim, "rb"):
            rc, out = env.run("dry")
        check("刪不掉：exit 0（行為不變）", 0, rc)
        check_true("刪不掉：shim 還在", os.path.isfile(env.shim))
        check_true("刪不掉：說明 shim 會留著", f"這個帳號用本工具裝的常駐 shim 刪不掉，它會留在原處：{env.shim}" in out, out)
        check_true("刪不掉：說明之後每次啟動仍會開 9925", "之後每次啟動這套 Capture，仍會開 127.0.0.1:9925" in out, out)
        check_true("刪不掉：說明移除方法",
                   f'python orcad_page_tool.py uninstall --root "{env.root_a}"' in out and "請系統管理員刪除這個檔案" in out, out)


def test_eph_stale_cleanup():
    print("\nTEST: [ephemeral] 殘留清理只刪全部條件都符合的檔")
    with EphEnv() as env:
        lad = env.lad.replace("\\", "/")

        def mk(nonce, user, expires, name=None, inner=None):
            n = name or f"orcad_page_tool_once_{nonce}.tcl"
            p = os.path.join(env.autoload, n)
            with open(p, "wb") as f:
                f.write(opt._once_body(inner or n, user, lad, expires).encode("ascii"))
            return p
        gone = mk("00000000000000c1", EPH_USER, EPH_NOW - 1)
        gone_case = mk("00000000000000c2", EPH_USER.upper(), EPH_NOW - 100)
        kept = [mk("00000000000000c3", EPH_USER, EPH_NOW),
                mk("00000000000000c4", "TESTDOM\\someone", EPH_NOW - 1),
                mk("00000000000000c5", EPH_USER, EPH_NOW - 1),
                mk(None, EPH_USER, EPH_NOW - 1, name="orcad_page_tool_once_00000000000000C6.tcl"),
                mk("00000000000000c7", EPH_USER, EPH_NOW - 1, inner="orcad_page_tool_once_00000000000000c8.tcl")]
        env.owners[os.path.normcase(os.path.abspath(kept[2]))] = ADMINS_SID
        lf = os.path.join(env.autoload, "orcad_page_tool_once_00000000000000ca.tcl")
        with open(lf, "wb") as f:
            f.write(opt._once_body(os.path.basename(lf), EPH_USER, lad, EPH_NOW - 1).replace("\r\n", "\n").encode("ascii"))
        kept.append(lf)
        d = os.path.join(env.autoload, "orcad_page_tool_once_00000000000000cb.tcl")
        os.makedirs(d)
        with contextlib.redirect_stdout(io.StringIO()):
            removed = opt._clean_stale_once(env.autoload)
        check("只刪了兩個", [gone, gone_case], removed)
        for k in kept:
            check_true("留著：" + os.path.basename(k), os.path.isfile(k))
        check_true("留著：同名的資料夾", os.path.isdir(d))


def test_eph_d2():
    print("\nTEST: [ephemeral] 只移除與本帳號 shim 逐位元組相同的舊常駐 shim；payload 資料夾保留")
    with EphEnv() as env:
        env.write_shim(env.root_a, our_shim_bytes(env))
        os.makedirs(env.install_dir, exist_ok=True)
        with open(os.path.join(env.install_dir, "keep.txt"), "w") as f:
            f.write("x")
        rc, out = env.run("dry")
        check("逐位元組相同：exit 0", 0, rc)
        check_true("逐位元組相同：已移除", not os.path.exists(env.shim))
        check_true("逐位元組相同：印出一行",
                   f"已移除這個帳號用本工具裝的常駐 shim（payload 資料夾保留）：{env.shim}" in out, out)
        check_true("payload 資料夾保留", os.path.isfile(os.path.join(env.install_dir, "keep.txt")))
    with EphEnv() as env:
        b = our_shim_bytes(env) + b"\n"
        env.write_shim(env.root_a, b)
        rc, out = env.run("dry")
        check("多一個換行：exit 2", 2, rc)
        check_true("多一個換行：沒有刪", open(env.shim, "rb").read() == b)


def test_eph_needs_root():
    print("\nTEST: [ephemeral] 沒有 --root：exit 2；模組 API 也拒絕")
    with EphEnv() as env:
        before = listing(env.tmp)
        for extra in ([], ["--commit", "--save"]):
            rc, out = run_main(["prune", env.dsn, "--pattern", KEEP, "--ephemeral", *extra])
            check(f"{extra or 'dry'}: exit 2", 2, rc)
        check("--root 是空字串：exit 2", 2, run_main(["prune", env.dsn, "--pattern", KEEP, "--ephemeral", "--root", ""])[0])
        for label, call in (("prune(root=None, ephemeral=True)", lambda: opt.prune(env.dsn, KEEP, ephemeral=True)),
                            ("scan(root=None, ephemeral=True)", lambda: opt.scan(env.dsn, KEEP, ephemeral=True))):
            try:
                call()
                check_true(label + " 拋 BridgeError", False)
            except opt.BridgeError as e:
                check_true(label + " 拋 BridgeError", "--ephemeral 需要搭配 --root" in str(e), str(e))
        check("沒有寫任何檔", before, listing(env.tmp))
        check("沒有啟動", [], env.launches)


def test_eph_values():
    print("\nTEST: [ephemeral] 一次性檔要寫入的值不安全：exit 2，不寫任何檔")
    for u in ("DOM\\a{b", "DOM\\使用者", "DOM\\a|b"):
        with EphEnv() as env:
            with Patch(opt, "_current_user_name", lambda u=u: u):
                before = listing(env.tmp)
                rc, out = env.run("dry")
            check(f"{u}: exit 2", 2, rc)
            check_true(f"{u}: 訊息", "無法安全寫進 Tcl" in out, out)
            check(f"{u}: 沒有寫任何檔", before, listing(env.tmp))
    check("_once_value_problem：結尾反斜線", "結尾的反斜線", opt._once_value_problem("DOM\\"))


# ===========================================================================
# 關閉 Capture：誰開的、送什麼、怎麼算結束。與 VB 版 FollowUpTests.vb 對應。
# ===========================================================================
_REAL_KILL, _REAL_CLOSE = opt.kill_capture, opt.close_capture
_REAL_CLOSE_PAGES = opt.close_page_windows
UNVERIFIED = "已存檔，尚未從磁碟驗收"
CHECK_LATER = "請自行重開 Capture，再用 check 驗證"
ODD_EXE = r"C:\Games\Capture.exe"


class FakeResult:
    returncode = 0
    stdout = ""


class SaveDialog:
    """「要不要存檔」的問句（自動駕駛從來不回答它）。"""
    hay = "OrCAD Capture / Do you want to save changes to the design?"


class CloseEnv(RootEnv):
    """RootEnv，但 kill_capture 與 close_capture 是真的；taskkill、行程 handle、對話框與時鐘是假的。

    stubborn：收到溫和關閉不會結束，只有 /F 有效。prompt：收到溫和關閉之後跳出存檔問句。
    開啟設計時會留下鎖檔；每次啟動 Capture 的那一刻記下鎖檔還在不在。"""

    def __init__(self, stubborn=False, prompt=False):
        super().__init__(trip_find_installs=False)
        self.stubborn, self.prompt = stubborn or prompt, prompt
        self.list_ok = True
        self.gone = set()
        self.taskkills = []
        self.launched_pids = []
        self.locks_at_launch = []
        self.lock = os.path.splitext(self.dsn)[0] + ".DSNlck"
        self.on_save = None
        self.now = 1000000.0
        self.on_script = self._script

    def _script(self, s):
        if s.startswith("Open {") and not os.path.exists(self.lock):
            open(self.lock, "wb").close()
        if s.startswith("::pp::save") and self.on_save:
            self.on_save()

    def end(self, pid):
        self.gone.add(pid)
        if pid in self.running:
            self.running.remove(pid)
        if self.owner == pid:
            self.owner = 0

    def _run(self, argv, *a, **k):
        if os.path.basename(argv[0]).lower() != "taskkill.exe":
            return self.trip("subprocess.run " + argv[0])()
        self.taskkills.append(list(argv[1:]))
        if "/F" in argv or not self.stubborn:
            self.end(int(argv[2]))
        return FakeResult()

    def _popen(self, argv, *a, **k):
        self.locks_at_launch.append(os.path.exists(self.lock))
        r = super()._popen(argv, *a, **k)
        self.launched_pids.append(r.pid)
        return r

    def _hold(self, pid):
        return (pid, 0) if pid in self.exes and pid not in self.gone else (None, 87)

    def _sleep(self, s):
        self.now += s

    def __enter__(self):
        super().__enter__()
        st = self._stack
        st.enter_context(Patch(opt, "kill_capture", _REAL_KILL))
        st.enter_context(Patch(opt, "close_capture", _REAL_CLOSE))
        st.enter_context(Patch(opt, "capture_pids", lambda: list(self.running) if self.list_ok else []))
        st.enter_context(Patch(opt.subprocess, "run", self._run))
        st.enter_context(Patch(opt, "_open_process_hold", self._hold))
        st.enter_context(Patch(opt, "_held_exited", lambda h: h in self.gone))
        st.enter_context(Patch(opt, "_held_running", lambda h: h not in self.gone))
        st.enter_context(Patch(opt, "_held_image", lambda h: self.exes.get(h, "")))
        st.enter_context(Patch(opt, "_close_hold", lambda h: None))
        st.enter_context(Patch(opt, "dialogs", lambda pid: [SaveDialog()] if self.prompt and self.taskkills else []))
        st.enter_context(Patch(opt.time, "time", lambda: self.now))
        st.enter_context(Patch(opt.time, "sleep", self._sleep))
        return self

    def commit(self, *extra):
        return run_main(["prune", self.dsn, "--pattern", KEEP, "--commit", "--save", *extra])


def check_unverified(tag, env, rc, out, launches):
    """已存檔、沒有驗收：結束碼 1、有說明、鎖檔還在、沒有再啟動，也沒有驗收結果。"""
    check(f"{tag}：結束碼 1", 1, rc)
    check_true(f"{tag}：訊息說明已存檔但尚未從磁碟驗收", UNVERIFIED in out, out)
    check_true(f"{tag}：沒有印出最終驗收", "最終驗收" not in out, out)
    check(f"{tag}：沒有重開 Capture", launches, len(env.launches))
    check_true(f"{tag}：鎖檔沒有清", os.path.exists(env.lock))


def test_reopen_attached():
    print("\nTEST: [重開驗收] 接上原本就開著的 Capture：只送一次溫和關閉，沒有 /F 也沒有 /T")
    for label, with_root in (("不給 --root", False), ("--root", True)):
        for how in ("normal", "stubborn", "prompt"):
            with CloseEnv(stubborn=how == "stubborn", prompt=how == "prompt") as env:
                env.write_shim(env.root_a, strict_shim_bytes())
                pid = env.add_running(env.root_a, own=True)
                extra = ["--root", env.root_a] if with_root else []
                if how == "normal":
                    extra.append("--keep-open")        # 收尾不關，只看重開驗收那一次
                rc, out = env.commit(*extra)
                tag = f"{label}/{how}"
                check(f"{tag}：只送一次溫和關閉，不含 /F 與 /T", [["/PID", str(pid)]], env.taskkills)
                if how == "normal":
                    check(f"{tag}：結束碼 0", 0, rc)
                    check(f"{tag}：重開的是同一支 Capture.exe", [capture_exe_of(env.root_a)], env.launches)
                    check_true(f"{tag}：最終驗收 PASS", "最終驗收 PASS" in out, out)
                else:
                    check_unverified(tag, env, rc, out, 0)
                    check_true(f"{tag}：那個 Capture 還在", pid not in env.gone)
    with CloseEnv(stubborn=True) as env:
        env.write_shim(env.root_a, strict_shim_bytes())
        env.add_running(env.root_a, own=True)
        with Patch(opt, "_netlist_for_prune", env.trip("netlist")):
            rc, out = env.commit("--netlist")
        check("加 --netlist：結束碼 1", 1, rc)
        check("加 --netlist：沒有驗收就不產生 netlist", [], env.trips)
        check_true("加 --netlist：說明原因", "還沒有從磁碟驗收，不產生 netlist" in out, out)
    with CloseEnv(stubborn=True) as env:
        env.write_shim(env.root_a, strict_shim_bytes())
        env.add_running(env.root_a, own=True)
        with contextlib.redirect_stdout(io.StringIO()):
            rep = opt.prune(env.dsn, KEEP, save=True, verbose=False)
        check("模組 API：saved、verified、verify_skipped", (True, False, True),
              (rep.saved, rep.verified, getattr(rep, "verify_skipped", None)))


def test_reopen_launched():
    print("\nTEST: [重開驗收] 這次自己啟動的 Capture：照舊先溫和、逾時才 /F；跳出存檔問句就不送 /F")
    for label, with_root in (("不給 --root", False), ("--root", True)):
        for how in ("normal", "stubborn", "prompt"):
            with CloseEnv(stubborn=how == "stubborn", prompt=how == "prompt") as env:
                env.write_shim(env.root_a, strict_shim_bytes())
                rc, out = env.commit("--keep-open", *(["--root", env.root_a] if with_root else []))
                pid = str(env.launched_pids[0]) if env.launched_pids else "?"
                tag = f"{label}/{how}"
                want = [["/PID", pid, "/T"]]
                if how == "stubborn":
                    want.append(["/PID", pid, "/T", "/F"])
                check(f"{tag}：taskkill 的參數", want, env.taskkills)
                if how == "prompt":
                    check_unverified(tag, env, rc, out, 1)
                else:
                    check(f"{tag}：結束碼 0", 0, rc)
                    check(f"{tag}：啟動兩次（含重開）", 2, len(env.launches))
                    check_true(f"{tag}：最終驗收 PASS", "最終驗收 PASS" in out, out)


def test_reopen_identity():
    print("\nTEST: [重開驗收] 分不出是誰開的就當成使用者的：中途換成別的 PID、上一次操作啟動的")
    with CloseEnv(stubborn=True) as env:
        env.write_shim(env.root_a, strict_shim_bytes())
        other = []

        def ol(pid, env=env):
            other.append(env.add_running(env.root_a))
            return other[0]
        env.on_launch = ol
        rc, out = env.commit()
        check("中途換成別的 PID：只對那一個送一次溫和關閉", [["/PID", str(other[0]) if other else "?"]], env.taskkills)
        check_unverified("中途換成別的 PID", env, rc, out, 1)
    with CloseEnv(stubborn=True) as env:
        env.write_shim(env.root_a, strict_shim_bytes())
        with contextlib.redirect_stdout(io.StringIO()):
            pid, _pilot = opt.ensure_bridge()
        rc, out = env.commit()
        check("上一次操作啟動的：只送一次溫和關閉", [["/PID", str(pid)]], env.taskkills)
        check_unverified("上一次操作啟動的", env, rc, out, 1)
    with CloseEnv() as env:
        env.write_shim(env.root_a, strict_shim_bytes())
        with contextlib.redirect_stdout(io.StringIO()):
            got = opt.ensure_capture()
        check("公開的 ensure_capture 仍然回 (pid, pilot)", (tuple, 2, env.launched_pids[0]), (type(got), len(got), got[0]))


def test_reopen_unconfirmed():
    print("\nTEST: [重開驗收] tasklist 失敗、認不出行程：不送 taskkill、算沒關掉，不清鎖檔也不重開")
    for who in ("接上的", "自己啟動的"):
        for how in ("tasklist 失敗", "執行檔不是 Capture", "讀不到執行檔"):
            with CloseEnv() as env:
                env.write_shim(env.root_a, strict_shim_bytes())
                if who == "接上的":
                    env.add_running(env.root_a, own=True)
                n = 0 if who == "接上的" else 1

                def on_save(env=env, how=how):
                    if how == "tasklist 失敗":
                        env.list_ok = False
                    else:
                        env.exes[env.running[0]] = "" if how == "讀不到執行檔" else r"C:\Games\Capture.exe"
                env.on_save = on_save
                rc, out = env.commit()
                tag = f"{who}/{how}"
                check(f"{tag}：沒有送 taskkill", [], env.taskkills)
                check_unverified(tag, env, rc, out, n)


def test_reopen_bridge_owner():
    print("\nTEST: [重開驗收] 存檔後查不出 bridge 的持有者，或持有者是別的 PID：不送關閉、不清鎖檔、不重開")
    for who in ("自己啟動的", "接上的"):
        for how in ("查不出持有者", "持有者是別的 PID"):
            with CloseEnv() as env:
                env.write_shim(env.root_a, strict_shim_bytes())
                env.extra_alive = True               # 不管持有者是誰，bridge 都有回應
                known = how == "持有者是別的 PID"     # 這一種一開始是對的，存檔那一刻才換人
                if who == "接上的":
                    pid = env.add_running(env.root_a, own=known)
                elif not known:
                    env.on_launch = lambda pid: 0
                other = []

                def on_save(env=env, known=known, other=other):
                    if known:
                        other.append(env.add_running(env.root_b, own=True))
                env.on_save = on_save
                rc, out = env.commit()
                if who == "自己啟動的":
                    pid = env.launched_pids[0]
                tag = f"{who}/{how}"
                check(f"{tag}：沒有送 taskkill（收尾也沒有）", [], env.taskkills)
                check_unverified(tag, env, rc, out, 0 if who == "接上的" else 1)
                check_true(f"{tag}：訊息說明無法確認 bridge 屬於這次的 Capture", "無法確認 bridge" in out, out)
                check_true(f"{tag}：訊息列出這次的 Capture 與持有者",
                           f"PID {pid}" in out and (f"PID {other[0]}" if other else "查不到") in out, out)
                check_true(f"{tag}：訊息沒有說「沒有關掉」", "沒有關掉" not in out, out)

    print("\nTEST: [重開驗收] --root 與 --ephemeral 沿用已經綁定的對端，不另外再查一次持有者")
    with CloseEnv() as env:
        env.write_shim(env.root_a, strict_shim_bytes())
        with Patch(opt, "bridge_pid", env.trip("bridge_pid")):
            rc, out = env.commit("--keep-open", "--root", env.root_a)
        check("--root：結束碼 0", 0, rc)
        check("--root：沒有呼叫 bridge_pid", [], env.trips)
        check_true("--root：最終驗收 PASS", "最終驗收 PASS" in out, out)
    with EphEnv() as env:
        with Patch(opt, "bridge_pid", env.trip("bridge_pid")):
            rc, out = env.run("commit")
        check("--ephemeral：結束碼 0", 0, rc)
        check("--ephemeral：沒有呼叫 bridge_pid", [], env.trips)
        check_true("--ephemeral：最終驗收 PASS", "最終驗收 PASS" in out, out)


def test_reopen_locks():
    print("\nTEST: [重開驗收] 只清這次才出現的鎖檔；開啟前就在的不動")
    for before in (False, True):
        with CloseEnv() as env:
            env.write_shim(env.root_a, strict_shim_bytes())
            if before:
                with open(env.lock, "wb") as f:
                    f.write(b"someone else")
            rc, out = env.commit("--keep-open")
            tag = "開啟前就有鎖檔" if before else "開啟前沒有鎖檔"
            check(f"{tag}：結束碼 0", 0, rc)
            check(f"{tag}：兩次啟動時鎖檔在不在", [before, before], env.locks_at_launch)
            if before:
                check(f"{tag}：內容沒變", b"someone else", open(env.lock, "rb").read())


def test_install_verify():
    print("\nTEST: [install 驗證] 只溫和關閉這次安裝的那一套；其他情況都不關，請使用者自行重開")
    def install(env, *extra):
        return run_main(["install", "--root", env.root_a, *extra])

    def check_left_alone(tag, env, rc, out):
        check(f"{tag}：結束碼 0（已安裝）", 0, rc)
        check_true(f"{tag}：shim 已寫入", os.path.isfile(shim_of(env.root_a)))
        check(f"{tag}：沒有關閉任何 Capture", [], env.taskkills)
        check(f"{tag}：沒有啟動 Capture", [], env.launches)
        check_true(f"{tag}：請使用者自行重開後驗證", CHECK_LATER in out, out)
        check_true(f"{tag}：沒有說安裝完成", "安裝完成" not in out, out)

    with CloseEnv() as env:
        env.add_running(env.root_b, own=True)
        rc, out = install(env, "--yes")
        check_left_alone("執行中的是別套", env, rc, out)
        check_true("執行中的是別套：印出它的完整路徑", capture_exe_of(env.root_b) in out, out)
    with CloseEnv() as env:
        pid = env.add_running(env.root_a, own=True)
        env.exes[pid] = ""
        rc, out = install(env, "--yes")
        check_left_alone("讀不到路徑", env, rc, out)
    with CloseEnv() as env:
        env.add_running(env.root_a, own=True)
        env.add_running(env.root_b)
        rc, out = install(env, "--yes")
        check_left_alone("同時有多個 Capture", env, rc, out)
    with CloseEnv() as env:
        env.list_ok = False

        def boom():
            raise opt.BridgeError("tasklist failed")
        env.cand_fn = boom
        rc, out = install(env, "--yes")
        check_left_alone("列不出執行中的 Capture", env, rc, out)
    # 每一個 Capture.exe 都算：別的工作階段的、路徑不是 \tools\bin\Capture.exe 結尾的
    with CloseEnv() as env:
        pid = env.add_running(env.root_a, own=True)
        env.cand_fn = lambda: [(pid, OWN_SESSION + 1, capture_exe_of(env.root_a))]
        rc, out = install(env, "--yes")
        check_left_alone("別的工作階段有一個 Capture", env, rc, out)
        check_true("別的工作階段有一個 Capture：說明原因", f"（PID {pid}）在別的 Windows 工作階段" in out, out)
    with CloseEnv() as env:
        env.add_proc(ODD_EXE)
        rc, out = install(env, "--yes")
        check_left_alone("有一個路徑不同的同名程式", env, rc, out)
        check_true("有一個路徑不同的同名程式：印出它的完整路徑", ODD_EXE in out, out)
    with CloseEnv() as env:
        env.add_running(env.root_a, own=True)
        env.extra_cands.append((env.add_proc(capture_exe_of(env.root_b), running=False), OWN_SESSION + 1,
                                capture_exe_of(env.root_b)))
        rc, out = install(env, "--yes")
        check_left_alone("這一套在跑、別的工作階段也有一個 Capture", env, rc, out)
    with CloseEnv() as env:
        env.add_running(env.root_a, own=True)
        env.add_proc(ODD_EXE)
        rc, out = install(env, "--yes")
        check_left_alone("這一套在跑、另有路徑不同的同名程式", env, rc, out)
    changes = {"換成別套": lambda env, pid: env.exes.__setitem__(pid, capture_exe_of(env.root_b)),
               "已經結束": lambda env, pid: env.end(pid),
               "多開了一個": lambda env, pid: env.add_running(env.root_b),
               "別的工作階段多開了一個": lambda env, pid: env.extra_cands.append(
                   (env.add_proc(capture_exe_of(env.root_b), running=False), OWN_SESSION + 1, capture_exe_of(env.root_b))),
               "多了路徑不同的同名程式": lambda env, pid: env.add_proc(ODD_EXE)}
    for label, change in changes.items():
        with CloseEnv() as env:
            pid = env.add_running(env.root_a, own=True)
            asked = []

            def answer(prompt="", env=env, pid=pid, change=change, asked=asked):
                asked.append(prompt)
                if len(asked) == 2:
                    change(env, pid)
                return "yes"
            with Patch(opt, "input", answer):
                rc, out = install(env)
            check(f"回答 yes 之後{label}：問了兩次", 2, len(asked))
            check_left_alone(f"回答 yes 之後{label}", env, rc, out)
    with CloseEnv() as env:
        pid = env.add_running(env.root_a, own=True)
        asked = []
        with Patch(opt, "input", lambda prompt="": asked.append(prompt) or "yes"):
            rc, out = install(env)
        check("同一套：結束碼 0", 0, rc)
        check("同一套：只送一次溫和關閉", [["/PID", str(pid)]], env.taskkills)
        check("同一套：重開的是這次安裝的 root", [capture_exe_of(env.root_a)], env.launches)
        check_true("同一套：詢問時印出完整路徑", len(asked) == 2 and capture_exe_of(env.root_a) in asked[1], asked)
        check_true("同一套：印出安裝完成", "安裝完成" in out, out)
    with CloseEnv(stubborn=True) as env:
        pid = env.add_running(env.root_a, own=True)
        rc, out = install(env, "--yes")
        check("同一套但關不掉：結束碼 0（已安裝）", 0, rc)
        check("同一套但關不掉：只送一次溫和關閉，沒有 /F 與 /T", [["/PID", str(pid)]], env.taskkills)
        check("同一套但關不掉：沒有啟動", [], env.launches)
        check_true("同一套但關不掉：請使用者自行重開", CHECK_LATER in out, out)
    with CloseEnv() as env:
        env.write_shim(env.root_b, strict_shim_bytes())
        rc, out = install(env, "--yes")
        check("沒有 Capture 在跑、另一套也有 shim：結束碼 0", 0, rc)
        check("沒有 Capture 在跑、另一套也有 shim：啟動的是這次安裝的 root", [capture_exe_of(env.root_a)], env.launches)
        check_true("沒有 Capture 在跑、另一套也有 shim：印出安裝完成", "安裝完成" in out, out)
    # 9925 有回應，但持有者不是這次的 Capture，或查不到：那個回應不能當成安裝成功
    for label, later in (("查不到 bridge 的持有者", 0), ("bridge 的持有者是別的 PID", 99999)):
        with CloseEnv() as env:
            env.extra_alive = True
            asked = []

            def owner(env=env, later=later, asked=asked):
                asked.append(1)
                return env.launched_pids[0] if later and len(asked) == 1 else later
            with Patch(opt, "bridge_pid", owner):
                rc, out = install(env, "--yes")
            check(f"{label}：結束碼 0（已安裝）", 0, rc)
            check_true(f"{label}：沒有說安裝完成", "安裝完成" not in out, out)
            check_true(f"{label}：說明原因，請使用者用 check 驗證",
                       f"無法確認 bridge（127.0.0.1:9925）屬於這次的 Capture（PID {env.launched_pids[0]}）" in out and CHECK_LATER in out, out)


def with_reply(env, prefix, change):
    """把某一類 Tcl 指令的假回應換成 change(原本的回應)。"""
    real = env._tcl

    def f(s, timeout=120.0):
        r = real(s, timeout)
        return change(r) if s.startswith(prefix) else r
    return Patch(opt, "_tcl_send", f)


def rc_of(argv):
    """run_main，但未預期的例外回傳它的型別名稱，不讓整組測試中斷。"""
    try:
        return run_main(argv)
    except Exception as e:
        return type(e).__name__, ""


def test_delete_guard():
    print("\nTEST: [pattern] 送出 ::pp::prune 之前再檢查一次：掃描之後才不合格，也不會刪頁")
    with RootEnv() as env:
        real = opt._check_pattern

        def late(pattern, env=env, real=real):
            if any(s.startswith("::pp::scan") for s in env.scripts):
                raise opt.BridgeError("pattern 在掃描之後才不合格（測試注入）")
            real(pattern)
        with Patch(opt, "_check_pattern", late):
            rc, out = prune_cli(env, "commit", env.root_a)
        check("結束碼 2", 2, rc)
        check_true("掃描有送出", any(s.startswith("::pp::scan") for s in env.scripts), env.scripts)
        check_true("沒有送出 ::pp::prune", not env.sent_delete, env.scripts)
        check_true("設計沒有被動到，不附「不要存檔」的提醒", MEMORY_CHANGED not in out, out)


MEMORY_CHANGED = "這一份設計在 Capture 的記憶體裡可能已經少了一些頁，不要存檔"
OTHER_DESIGNS = "同一個 Capture 裡的其他設計照你自己的需要存檔，不要跟著選否"
DISK_CHANGED = "磁碟上的檔案可能已經被改寫"


def memory_note(dsn):
    """The whole reminder: every sentence tells the user which button to press, so it is compared word for word."""
    return ("這一份設計在 Capture 的記憶體裡可能已經少了一些頁，不要存檔。這個檔案在磁碟上沒有受影響：\n"
            f"  {dsn}\n"
            "Capture 還開著的話，不論現在或之後關閉，問到要不要儲存這一份就選否；這一份在執行之前還沒存檔的修改也會一起放棄。\n"
            "同一個 Capture 裡的其他設計照你自己的需要存檔，不要跟著選否；分不出問的是哪一份就先按取消，把其他設計存好再關。\n"
            "再執行一次之前，要先關掉這個 Capture（這一份不存檔）；不然下一次會把已經少了頁的內容當成原本的設計，驗收照樣會通過。")


def test_save_failures():
    print("\nTEST: [存檔] 存檔指令送出之後的任何失敗，訊息都帶「磁碟可能已改寫」與備份位置，例外類別不變")
    def raising(exc):
        def f(_r):
            raise exc
        return f
    slow = opt.BridgeError("Capture 1800 秒沒有回應。")
    cases = (("逾時", raising(slow), opt.BridgeError, "Capture 1800 秒沒有回應"),
             ("Tcl 出錯", raising(opt.CaptureError("invalid command name")), opt.CaptureError, "invalid command name"),
             ("只有一個欄位", lambda r: "1", opt.BridgeError, "實際 1 個"),
             ("三個欄位", lambda r: US.join("111"), opt.BridgeError, "實際 3 個"),
             ("回報失敗", lambda r: US.join("10"), opt.BridgeError, "SaveDesign=0"))
    for label, change, cls, text in cases:
        for no_backup in (False, True):
            tag = label + ("、沒有備份" if no_backup else "")
            with RootEnv() as env:
                with with_reply(env, "::pp::save", change):
                    rc, out = rc_of(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--keep-open",
                                     "--root", env.root_a] + (["--no-backup"] if no_backup else []))
                check(f"{tag}：結束碼 2", 2, rc)
                check_true(f"{tag}：保留原本的原因", text in out, out)
                err = out.split("錯誤：")[-1]
                check_true(f"{tag}：說明磁碟可能已經改寫", "磁碟上的檔案可能已經被改寫" in err, out)
                where = "沒有做備份（--no-backup）" if no_backup else (backups(env.dsn) or ["?"])[0]
                check_true(f"{tag}：說明備份在哪裡", where in err, out)
        with RootEnv() as env:
            err = None
            with with_reply(env, "::pp::save", change), contextlib.redirect_stdout(io.StringIO()):
                try:
                    opt.prune(env.dsn, KEEP, save=True, keep_open=True, root=env.root_a)
                except Exception as e:
                    err = e
            check(f"{label}：模組 API 拋的例外類別", cls, type(err))
    with RootEnv() as env:
        real = opt._md5

        def md5(p, env=env, real=real):
            if p == env.dsn and any(s.startswith("::pp::save") for s in env.scripts):
                raise PermissionError(13, "in use")
            return real(p)
        with Patch(opt, "_md5", md5):
            rc, out = rc_of(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--keep-open", "--root", env.root_a])
        check("存檔後讀不到檔案：結束碼 2", 2, rc)
        real_size = os.path.getsize

        def getsize(p):
            if p == env2.dsn and any(s.startswith("::pp::save") for s in env2.scripts):
                raise PermissionError(13, "in use")
            return real_size(p)
        with RootEnv() as env2, Patch(opt.os.path, "getsize", getsize):
            rc2, out2 = rc_of(["prune", env2.dsn, "--pattern", KEEP, "--commit", "--save", "--keep-open", "--root", env2.root_a])
            check("存檔後讀不到檔案大小：結束碼 2", 2, rc2)
            check_true("存檔後讀不到檔案大小：說明磁碟可能已經改寫與備份位置",
                       DISK_CHANGED in out2 and (backups(env2.dsn) or ["?"])[0] in out2.split("錯誤：")[-1], out2)
        check_true("存檔後讀不到檔案：說明磁碟可能已經改寫與備份位置",
                   "磁碟上的檔案可能已經被改寫" in out and (backups(env.dsn) or ["?"])[0] in out.split("錯誤：")[-1], out)

    with RootEnv() as env:                               # 送出之前持有者就換人：存檔指令沒有送出
        real_md5, real_owner, lost, before = opt._md5, opt._root_bridge_pid, [], open(env.dsn, "rb").read()

        def md5_then_lose(p, env=env):
            if p == env.dsn and env.sent_delete:
                lost.append(1)
            return real_md5(p)
        with Patch(opt, "_md5", md5_then_lose), Patch(opt, "_root_bridge_pid", lambda: 0 if lost else real_owner()):
            rc, out = rc_of(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--keep-open", "--root", env.root_a])
        check("存檔前持有者換人：結束碼 2", 2, rc)
        check_true("存檔前持有者換人：存檔指令沒有送出，磁碟檔不變",
                   not any(s.startswith("::pp::save") for s in env.scripts) and open(env.dsn, "rb").read() == before, env.scripts)
        check_true("存檔前持有者換人：訊息說沒有送出，不說磁碟可能已經改寫",
                   "存檔指令沒有送出" in out and "可能已經被改寫" not in out, out)
        check_true("存檔前持有者換人：提醒寫出是哪一份設計", MEMORY_CHANGED in out and "  " + env.dsn + "\n" in out, out)


def after_delete(env, script_prefix, act):
    """刪頁送出之後，遇到這一類指令就呼叫 act(原本的回應)。"""
    return with_reply(env, script_prefix, lambda r: act(r) if env.sent_delete else r)


def raiser(make):
    def f(*_a, **_k):
        raise make()
    return f


def test_memory_reminder():
    print("\nTEST: [記憶體提醒] 刪頁送出之後、存檔之前的每一種失敗，都說明是哪一份設計、不要存檔、其他設計照自己的需要")
    slow = lambda: opt.BridgeError("Capture 120 秒沒有回應。")
    tclerr = lambda: opt.CaptureError("invalid command name")

    def md5_fails(env):
        real = opt._md5

        def md5(p):
            if p == env.dsn and env.sent_delete:
                raise PermissionError(13, "in use")
            return real(p)
        return Patch(opt, "_md5", md5)

    def owner_lost(env):
        return Patch(opt, "_root_bridge_pid", lambda: 0 if env.sent_delete else env.owner)
    cases = (
        ("刪頁逾時", lambda e: after_delete(e, "::pp::prune", raiser(slow)), opt.BridgeError, "沒有回應"),
        ("刪頁時 Tcl 出錯", lambda e: after_delete(e, "::pp::prune", raiser(tclerr)), opt.CaptureError, "invalid command name"),
        ("刪頁的結果讀不懂", lambda e: after_delete(e, "::pp::prune", lambda r: "?"), opt.BridgeError, "讀不懂"),
        ("有頁面刪除失敗", lambda e: after_delete(e, "::pp::prune", lambda r: US.join(["1", "1", "FAILED DROP_ME"])),
         opt.BridgeError, "FAILED DROP_ME"),
        ("重掃逾時", lambda e: after_delete(e, "::pp::scan", raiser(slow)), opt.BridgeError, "沒有回應"),
        ("重掃時 bridge 換人", owner_lost, opt._NotSentError, "不送出指令"),
        ("驗收不過", lambda e: after_delete(e, "::pp::scan", lambda r: r.replace("KEEP_01", "KEEP_09")), opt.BridgeError, "驗收失敗"),
        ("存檔前查不到 active design", lambda e: after_delete(e, "::pp::whichdesign", raiser(tclerr)), opt.CaptureError, "invalid command name"),
        ("存檔前 active design 換了", lambda e: after_delete(e, "::pp::whichdesign", lambda r: "C:/other/x.DSN"), opt.BridgeError, "拒絕存檔"),
        ("存檔前 active design 的名稱含 ?", lambda e: after_delete(e, "::pp::whichdesign", lambda r: "D:/??/B.DSN"), opt.BridgeError, "拒絕存檔"),
        ("存檔前 active design 的名稱多一個冒號", lambda e: after_delete(e, "::pp::whichdesign", lambda r: "D:/x:y/B.DSN"), opt.BridgeError, "拒絕存檔"),
        ("存檔前 active design 的路徑太長", lambda e: after_delete(e, "::pp::whichdesign", lambda r: "D:/" + "a" * 300 + "/B.DSN"), opt.BridgeError, "拒絕存檔"),
        ("存檔前讀不到檔案", md5_fails, opt.BridgeError, "in use"))
    for label, inject, cls, text in cases:
        with RootEnv() as env:
            before, err = open(env.dsn, "rb").read(), None
            with inject(env), contextlib.redirect_stdout(io.StringIO()):
                try:
                    opt.prune(env.dsn, KEEP, save=True, keep_open=True, root=env.root_a)
                except Exception as e:
                    err = e
            msg = str(err)
            check(f"{label}：例外類別", cls, type(err))
            check_true(f"{label}：保留原本的原因與例外的鏈", text in msg and getattr(err, "__cause__", None) is not None, msg)
            check_true(f"{label}：提醒只附一次，寫出設計的完整路徑",
                       msg.count(MEMORY_CHANGED) == 1 and "  " + env.dsn + "\n" in msg, msg)
            check_true(f"{label}：提醒的全文逐字相同，放在最後", msg.endswith("\n" + memory_note(env.dsn)), msg)
            check_true(f"{label}：沒有送出存檔，磁碟檔不變", env.sent_delete and
                       not any(s.startswith("::pp::save") for s in env.scripts) and open(env.dsn, "rb").read() == before, env.scripts)
        with RootEnv() as env:
            with inject(env):
                rc, out = rc_of(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--keep-open", "--root", env.root_a])
            check(f"{label}：命令列結束碼 2，印出提醒", (2, True), (rc, MEMORY_CHANGED in out))

    with RootEnv() as env:                               # 存檔回報成功但檔案沒變
        same = open(env.dsn, "rb").read()

        def undo(r):
            with open(env.dsn, "wb") as f:
                f.write(same)
            return r
        with with_reply(env, "::pp::save", undo):
            rc, out = rc_of(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--keep-open", "--root", env.root_a])
        check("存檔後檔案沒變：結束碼 2", 2, rc)
        check_true("存檔後檔案沒變：只說能確定的事，並附上提醒",
                   "能確定的只有這個檔案沒有變" in out and "這代表存到" not in out and MEMORY_CHANGED in out and OTHER_DESIGNS in out, out)

    # 刪頁指令確定沒有送出：設計沒有被動到，原樣往外拋
    for label in ("送出刪頁之前 bridge 換人", "送出刪頁時連線被拒"):
        with RootEnv() as env:
            scanned = lambda env=env: any(s.startswith("::pp::scan") for s in env.scripts)
            real = env._tcl

            def refuse(s, timeout=120.0, real=real):
                if s.startswith("::pp::prune"):
                    raise opt._NotSentError("連不上 bridge（測試注入）")
                return real(s, timeout)
            inject = Patch(opt, "_root_bridge_pid", lambda env=env, scanned=scanned: 0 if scanned() else env.owner) \
                if "換人" in label else Patch(opt, "_tcl_send", refuse)
            err = None
            with inject, contextlib.redirect_stdout(io.StringIO()):
                try:
                    opt.prune(env.dsn, KEEP, save=True, keep_open=True, root=env.root_a)
                except Exception as e:
                    err = e
            check(f"{label}：例外類別", opt._NotSentError, type(err))
            check_true(f"{label}：沒有送出刪頁，不附提醒", not env.sent_delete and "不要存檔" not in str(err), str(err))
    with RootEnv() as env:                               # Capture 已經不在
        with after_delete(env, "::pp::prune", lambda r: env.running.clear() or r):
            rc, out = rc_of(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--keep-open", "--root", env.root_a])
        check("Capture 在刪除後當掉：結束碼 2", 2, rc)
        check_true("Capture 在刪除後當掉：不叫使用者關掉它", "在刪除後崩潰" in out and "不要存檔" not in out, out)


def test_interrupted():
    print("\nTEST: [中斷] 刪頁或存檔送出之後按 Ctrl+C：說明設計現在的狀態，結束碼 130")
    plain = "中斷。若尚未存檔，磁碟上的設計沒有受影響。"
    ctrl_c = raiser(KeyboardInterrupt)

    def run(env, *extra):
        return rc_of(["prune", env.dsn, "--pattern", KEEP, "--commit", "--keep-open", "--root", env.root_a, *extra])

    def stop_interrupted(env):
        """收尾停自動駕駛的時候又按了 Ctrl+C。"""
        def stop(self, drain_s=6.0):
            self.stopped = True
            if env.sent_delete:
                raise KeyboardInterrupt
        return Patch(DummyPilot, "stop", stop)

    def where(env, no_backup):
        return "沒有做備份（--no-backup）" if no_backup else (backups(env.dsn) or ["?"])[0]
    for no_backup in (False, True):
        extra = ["--save"] + (["--no-backup"] if no_backup else [])
        tag = "、沒有備份" if no_backup else ""
        with RootEnv() as env:
            with with_reply(env, "::pp::save", ctrl_c):              # 已經寫進磁碟，還沒收到回覆
                rc, out = run(env, *extra)
            check(f"存檔時中斷{tag}：結束碼 130", 130, rc)
            last = out[out.rfind("中斷。"):]
            check_true(f"存檔時中斷{tag}：說可能已經送出、磁碟可能已經改寫、備份在哪裡",
                       "存檔指令可能已經送出" in last and DISK_CHANGED in last and where(env, no_backup) in last, out)
            check_true(f"存檔時中斷{tag}：不再說磁碟沒有受影響", "沒有受影響" not in last, out)
        with RootEnv() as env:
            with with_reply(env, "::pp::save", raiser(lambda: opt.BridgeError("Capture 1800 秒沒有回應。"))), stop_interrupted(env):
                rc, out = run(env, *extra)
            check(f"存檔失敗後在收尾時中斷{tag}：結束碼 130", 130, rc)
            check_true(f"存檔失敗後在收尾時中斷{tag}：原因與磁碟提醒都還在",
                       "Capture 1800 秒沒有回應" in out and DISK_CHANGED in out and where(env, no_backup) in out[out.rfind("中斷。"):], out)
    for label, prefix in (("刪頁時", "::pp::prune"), ("重掃時", "::pp::scan")):
        with RootEnv() as env:
            with after_delete(env, prefix, ctrl_c):
                rc, out = run(env, "--save")
            check(f"{label}中斷：結束碼 130", 130, rc)
            check_true(f"{label}中斷：還沒有存檔，提醒寫出是哪一份設計",
                       "還沒有送出存檔指令" in out and MEMORY_CHANGED in out and "  " + env.dsn + "\n" in out and
                       OTHER_DESIGNS in out and DISK_CHANGED not in out and plain not in out, out)
            check_true(f"{label}中斷：沒有送出存檔", not any(s.startswith("::pp::save") for s in env.scripts), env.scripts)
    with RootEnv() as env:
        with after_delete(env, "::pp::scan", lambda r: r.replace("KEEP_01", "KEEP_09")), stop_interrupted(env):
            rc, out = run(env, "--save")
        check_true("驗收不過、收尾時中斷：原因與提醒都還在", rc == 130 and "驗收失敗" in out and MEMORY_CHANGED in out, out)
    with RootEnv() as env:
        with with_reply(env, "::pp::scan", ctrl_c):
            rc, out = run(env, "--save")
        check_true("刪頁之前中斷：照舊的說明", rc == 130 and plain in out and "不要存檔" not in out, out)
    with RootEnv() as env:
        with stop_interrupted(env):
            rc, out = run(env)
        check_true("沒有 --save、驗收通過後在收尾時中斷：照舊的說明，不叫使用者不要存檔",
                   rc == 130 and "記憶體中驗收 PASS" in out and plain in out and MEMORY_CHANGED not in out, out)

    # README 寫明的範圍：刪頁送出之前、或已經存好之後的失敗，收尾時中斷只印一般的中斷說明
    def stop_interrupted_if(cond):
        def stop(self, drain_s=6.0):
            self.stopped = True
            if cond():
                raise KeyboardInterrupt
        return Patch(DummyPilot, "stop", stop)
    with RootEnv() as env:
        env.mode = "none"
        with stop_interrupted_if(lambda: True):
            rc, out = run(env, "--save")
        check_true("刪頁送出之前就失敗、收尾時中斷：只印一般的中斷說明",
                   rc == 130 and not env.sent_delete and "共 2 頁：保留 0" in out and plain in out and
                   "一頁都沒比中" not in out and "已存檔" not in out, out)
    with RootEnv() as env:
        rescan = lambda r: raiser(lambda: opt.BridgeError("重掃失敗（測試注入）"))() if env._killed else r
        with with_reply(env, "::pp::scan", rescan), stop_interrupted_if(lambda: len(env.launches) > 1):
            rc, out = run(env, "--save")
        check_true("存好之後重開驗收失敗、收尾時中斷：一般的中斷說明，前面有「已存檔」那一行",
                   rc == 130 and "\n已存檔：" in out and "最終驗收" not in out and out.rfind(plain) > out.find("已存檔：") and
                   "重掃失敗" not in out and DISK_CHANGED not in out and MEMORY_CHANGED not in out, out)
    with RootEnv() as env:
        err = None
        with with_reply(env, "::pp::save", ctrl_c), contextlib.redirect_stdout(io.StringIO()):
            try:
                opt.prune(env.dsn, KEEP, save=True, keep_open=True, root=env.root_a)
            except KeyboardInterrupt as e:
                err = e
        check_true("模組 API：照樣拋 KeyboardInterrupt，訊息帶磁碟提醒", err is not None and DISK_CHANGED in str(err), repr(err))


def test_unreadable_replies():
    print("\nTEST: [讀不到就中止] 掃描與刪頁的回應不完整：不刪頁、不存檔")
    drop = "\n" + page_line("DROP_ME", 1, False)
    bad = {"頁名是空的": page_line("", 3, False) + "\n" + page_line("KEEP_01", 3, True),
           "schematic 名稱是空的": US.join(["", "KEEP_01", "3", "5", "1"]) + drop,
           "零件數讀不到": page_line("KEEP_01", -1, True) + drop,
           "wire 數讀不到": US.join(["SCH", "KEEP_01", "3", "-1", "1"]) + drop,
           "零件數不是數字": page_line("KEEP_01", "?", True) + drop,
           "欄位不夠": "KEEP_01" + drop}
    for label, reply in bad.items():
        with RootEnv() as env:
            with with_reply(env, "::pp::scan", lambda r, reply=reply: reply):
                rc, _out = rc_of(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--keep-open",
                                  "--root", env.root_a])
            check(f"{label}：結束碼 2", 2, rc)
            check_true(f"{label}：沒有送出刪頁", not env.sent_delete, env.scripts)
    for label, reply in (("刪除數讀不到", "?" + US + "0" + US), ("回應是空的", "")):
        with RootEnv() as env:
            with with_reply(env, "::pp::prune", lambda r, reply=reply: reply):
                rc, out = rc_of(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--keep-open",
                                 "--root", env.root_a])
            check(f"刪頁結果的{label}：結束碼 2", 2, rc)
            check_true(f"刪頁結果的{label}：說明未存檔", "未存檔" in out, out)
            check_true(f"刪頁結果的{label}：沒有存檔", not any(s.startswith("::pp::save") for s in env.scripts), env.scripts)
            check_true(f"刪頁結果的{label}：提醒記憶體已經改了，不要存檔", MEMORY_CHANGED in out, out)
    with RootEnv() as env:
        with with_reply(env, "::pp::prune", lambda r: US.join(["1", "1", "FAILED DROP_ME"])):
            rc, out = rc_of(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--keep-open",
                             "--root", env.root_a])
        check("有頁面刪除失敗：結束碼 2", 2, rc)
        check_true("有頁面刪除失敗：列出原因，並提醒記憶體已經改了，不要存檔",
                   "FAILED DROP_ME" in out and MEMORY_CHANGED in out, out)
        check_true("有頁面刪除失敗：沒有存檔", not any(s.startswith("::pp::save") for s in env.scripts), env.scripts)

    print("\nTEST: [重掃] 核對保留頁的頁名")
    with RootEnv() as env:
        with with_reply(env, "::pp::scan", lambda r, env=env: r.replace("KEEP_01", "KEEP_09") if env.sent_delete else r):
            rc, out = rc_of(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--keep-open",
                             "--root", env.root_a])
        check("保留的頁換了名稱：結束碼 2", 2, rc)
        check_true("保留的頁換了名稱：列出少掉與多出來的頁", "缺少的頁：['KEEP_01']" in out and "多出來的頁：['KEEP_09']" in out, out)
        check_true("保留的頁換了名稱：沒有存檔", not any(s.startswith("::pp::save") for s in env.scripts), env.scripts)

    with RootEnv() as env:
        with with_reply(env, "::pp::scan", lambda r: r + "\n" + page_line("KEEP_01", 3, True)):
            rc, out = rc_of(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--keep-open",
                             "--root", env.root_a])
        check("保留的頁在同一個 schematic 裡頁名重複：結束碼 2", 2, rc)
        check_true("保留的頁在同一個 schematic 裡頁名重複：說明無法逐頁核對", "無法逐頁核對" in out, out)
        check_true("保留的頁在同一個 schematic 裡頁名重複：沒有存檔",
                   not any(s.startswith("::pp::save") for s in env.scripts), env.scripts)
        check_true("保留的頁在同一個 schematic 裡頁名重複：在送出刪頁之前就中止", not env.sent_delete, env.scripts)
        check_true("保留的頁在同一個 schematic 裡頁名重複：列出是哪一頁",
                   "沒有刪除任何頁：\n  SCH / KEEP_01（重複 2 次）" in out, out)
    with RootEnv() as env:
        # 不同 schematic 的同名頁、待刪頁裡的同名頁都不算
        more = "\n" + US.join(["SCH2", "KEEP_01", "3", "5", "1"]) + "\n" + page_line("DROP_ME", 1, False)
        def replies(s, timeout=120.0, env=env, more=more):
            r = env._tcl(s, timeout)
            if s.startswith("::pp::prune"):
                return US.join(["2", "0", ""])           # 要刪的是兩頁，回報的數目要對得上
            if s.startswith("::pp::scan"):
                return r + (more if not env.sent_delete else more.split("\n" + "SCH" + US)[0])
            return r
        with Patch(opt, "_tcl_send", replies):
            rc, out = rc_of(["prune", env.dsn, "--pattern", KEEP, "--commit", "--save", "--keep-open", "--root", env.root_a])
        check("不同 schematic 同名、待刪頁同名：照常刪頁並通過驗收", (0, True), (rc, env.sent_delete))
        check_true("不同 schematic 同名、待刪頁同名：應刪與實際刪除都是兩頁", "刪除 2\n" in out and "刪除 2 頁，失敗 0" in out, out)
    with RootEnv() as env:
        with with_reply(env, "::pp::scan", lambda r: r + "\n" + page_line("KEEP_01", 3, True)):
            rc, out = prune_cli(env, "dry", env.root_a)
        check("dry run 不受影響：頁名重複照樣列出來", 0, rc)

    def page(sch, name, parts=3):
        return opt.Page(US.join([sch, name, str(parts), "5", "1"]))
    lines = []
    check("不同 schematic 的同名頁少了一頁：不通過", False,
          opt._same([page("S1", "PAGE1"), page("S2", "PAGE1")], [page("S2", "PAGE1")], lines.append))
    check_true("不同 schematic 的同名頁少了一頁：說明是哪一頁", any("缺少的頁" in l and "S1 / PAGE1" in l for l in lines), lines)
    check("不同 schematic 的同名頁都在：通過", True,
          opt._same([page("S1", "PAGE1"), page("S2", "PAGE1", 4)], [page("S2", "PAGE1", 4), page("S1", "PAGE1")], lines.append))
    check("同一個 schematic 裡頁名重複：不通過", False,
          opt._same([page("S1", "P"), page("S1", "P")], [page("S1", "P"), page("S1", "P")], lines.append))
    check("同一個 schematic 裡頁名重複、少了其中一頁：不通過", False,
          opt._same([page("S1", "P"), page("S1", "P")], [page("S1", "P")], lines.append))


WINDOW_LIST_FAILED = ("列不出 Capture 的視窗（EnumWindows 失敗），無法確認頁面視窗都關了 —— 中止。\n"
                      "還沒有刪頁，設計沒有被動到；頁面視窗可能已經關掉一部分。")


def test_page_window_list():
    print("\nTEST: [讀不到就中止] 刪頁前關閉頁面視窗：EnumWindows 失敗就中止，不刪頁、不印「確認全部關完」")
    for label, fail_at in (("第一次列舉就失敗", 1), ("關完複查時失敗", 2), ("列舉成功", None)):
        with RootEnv() as env:
            calls = []

            def enum(cb, lp, calls=calls, fail_at=fail_at):
                calls.append(1)
                return 0 if fail_at and len(calls) >= fail_at else 1
            extra = ["--save"] if fail_at else []
            with Patch(opt, "close_page_windows", _REAL_CLOSE_PAGES), Patch(opt.user32, "EnumWindows", enum):
                rc, out = rc_of(["prune", env.dsn, "--pattern", KEEP, "--commit", "--keep-open",
                                 "--root", env.root_a] + extra)
            if fail_at:
                check(f"{label}：結束碼 2", 2, rc)
                check_true(f"{label}：沒有送出 ::pp::prune", not env.sent_delete, env.scripts)
                check_true(f"{label}：說明列不出視窗、設計沒有被動到", WINDOW_LIST_FAILED in out, out)
                check_true(f"{label}：沒有印出「確認全部關完」", "確認全部關完" not in out, out)
            else:
                check(f"{label}：結束碼 0", 0, rc)
                check_true(f"{label}：有送出 ::pp::prune", env.sent_delete, env.scripts)
                check_true(f"{label}：印出「確認全部關完」", "確認全部關完" in out, out)

    print("\nTEST: [讀不到就中止] 關完之後重新列一次頁面視窗")
    top, mdi, first, second = 1, 2, 11, 12
    title = "/ - (SCHEMATIC1 : PAGE%d)"
    for label, reopens in (("全部關掉", False), ("關的時候又出現一個", True)):
        pages = {first: title % 1}

        def enum(cb, lp):
            cb(top, 0)
            return 1

        def post(h, msg, wp, lp, pages=pages, reopens=reopens):
            pages.pop(h, None)
            if reopens and h == first:
                pages[second] = title % 2
            return 1
        with Patch(opt.user32, "EnumWindows", enum), Patch(opt.user32, "PostMessageW", post), \
                Patch(opt.user32, "GetParent", lambda h: mdi), \
                Patch(opt.user32, "IsWindow", lambda h, pages=pages: int(h in pages)), \
                Patch(opt, "_pid_of", lambda h: 77), \
                Patch(opt, "_cls", lambda h: "MDIClient" if h == mdi else "Afx"), \
                Patch(opt, "_text", lambda h, pages=pages: pages.get(h, "")), \
                Patch(opt, "_kids", lambda h, pages=pages: [mdi] if h == top else list(pages)):
            got = _REAL_CLOSE_PAGES(77, timeout=0)
        check(f"{label}：回傳（關閉數量, 還開著的視窗）", (1, [(second, title % 2)] if reopens else []), got)


def main() -> int:
    real = os.path.join(os.environ.get("LOCALAPPDATA", ""), "OrcadPageTool")
    existed = os.path.exists(real)
    for t in (test_a, test_a2, test_b, test_c, test_cd, test_cd_real_tasklist, test_d, test_e, test_e2,
              test_f, test_f2, test_g, test_g2, test_h, test_h2, test_i, test_j, test_k, test_m, test_n,
              test_old_ensure_capture, test_install_new, test_cli_fixed_messages, test_pattern_required,
              test_eph_once_body, test_eph_lifecycle, test_eph_f8, test_eph_attach_refused, test_eph_shim_table,
              test_eph_autoload_owners, test_eph_listener_version, test_eph_stale_cleanup, test_eph_d2,
              test_eph_needs_root, test_eph_values, test_eph_write_failures, test_eph_d2_cannot_remove,
              test_eph_close_launched_real_handle, test_eph_lad_trailing_separator,
              test_reopen_attached, test_reopen_launched, test_reopen_identity, test_reopen_unconfirmed,
              test_reopen_bridge_owner, test_reopen_locks, test_install_verify, test_delete_guard,
              test_unreadable_replies, test_page_window_list, test_uninstall_refuses_bad_root,
              test_auto_install_notice, test_clear_locks_takes_a_list, test_save_failures,
              test_k2, test_uninstall_without_localappdata, test_memory_reminder, test_interrupted):
        try:
            t()
        except Exception as e:  # 測試本身壞掉也要算成 FAIL，繼續跑下一組
            global _fail
            _fail += 1
            import traceback
            print(f"  FAIL 測試本身拋出未預期的例外：{e!r}")
            traceback.print_exc(file=sys.stdout)
    if not existed:
        check_true("真實的 %LOCALAPPDATA%\\OrcadPageTool 仍然不存在", not os.path.exists(real))
    print(f"\nPASS={_pass} FAIL={_fail}")
    return 0 if _fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
