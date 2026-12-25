#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Python <-> VB.NET parity checks for the OrCAD page tool.

The VB.NET port (standalone/page-tool-vbnet/) must stay interchangeable with
orcad_page_tool.py on everything the two versions share on disk or on the
command line. This test builds nothing; it runs the Release build that
`dotnet build -c Release` left in bin/, and compares:

  1. shim body: `OrcadPageTool.Tests.exe --print-shim-body <payload>` is
     byte-equal to Python's _shim_body() for the same payload path, and both
     count as "ours" under Python's own marker rule (SHIM_MARKER in body).
  2. TCL_LIB: the embedded resource page_tool_lib.tcl, dumped raw from the
     built DLL, and the source file it is built from, both equal
     TCL_LIB.encode("utf-8") byte for byte (no newline normalisation).
  3. payload: the bytes a real (isolated) VB install writes, and the embedded
     capbridge.tcl resource, both equal the repo-root capbridge.tcl.
  4. CLI surface: the subcommand set and, per subcommand, the option and
     positional sets of `--help` are equal; a few argument errors exit 2 in
     both.
  5. `install --once`: with both tools and one capbridge.tcl copied into the
     same temp folder, the printed `source {...}` line (and the whole output)
     is the same.
  6. `prune --root` (1.2.0): an invalid ROOT (missing, or without
     tools\\bin\\Capture.exe) exits 2 in both, dry run and --commit alike,
     with the same error line and no backup file; it is rejected before any
     bridge call, so nothing is installed or started.
  7. one-shot file of `prune --ephemeral` (1.3.0):
     `OrcadPageTool.Tests.exe --print-once-body <name> <user> <lad> <expires>`
     is byte-equal to Python's _once_body() for the same fixed inputs.
  8. capbridgeInit.tcl classification of `--ephemeral` (ours, ours_other,
     foreign; a shim written by another tool is foreign): `--classify-shim`
     gives the same answer as Python's _classify_shim_bytes() for the same
     bytes. `prune --ephemeral` without --root exits 2 in both (part of 4).
 10. `prune` without `--pattern`, or with an empty one: both exit 2 with the
     same error line on stderr, before anything is read or written.
  9. `prune --ephemeral` with LOCALAPPDATA ending in a backslash or a slash:
     both exit 2 with the same error line, before anything is written.

The CLI checks run the SHIPPED exe (orcad_page_tool/bin/Release/net48). The
test-project folder holds its own copies of OrcadPageTool.dll and
orcad_page_tool.exe; step 0 fails unless those copies are byte-identical to the
shipped Release outputs, so the tests cannot silently exercise stale binaries.

Runs offline. The isolated install uses a fake Cadence tree and a fake
INSTALL_DIR under tempfile.mkdtemp(). The CLI checks run both real command
lines, and parts 4 and 5 do so in the real environment. Part 10 replaces only
LOCALAPPDATA and still sees the real C:\\Cadence. While argument checking
works, those calls stop before anything is installed or started, so nothing
touches C:\\Cadence or the real %LOCALAPPDATA%\\OrcadPageTool and no Capture or
pstswp runs. If a change breaks argument checking, parts 4, 5 and 10 can write
the shim into a Cadence install under C:\\Cadence and start Capture.

Part 9 also connects to 127.0.0.1:9925, so run this with no Capture open. The
output contains local paths and the account name; mask them before posting it.

PAGE_TOOL_VBNET_TESTS_BIN / PAGE_TOOL_VBNET_SHIP_BIN (optional) override the
folders of OrcadPageTool.Tests.exe and of the shipped orcad_page_tool.exe.

Prints PASS=n FAIL=m; exit 0 only if FAIL == 0.
"""
from __future__ import annotations

import hashlib
import locale
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
PAGE_TOOL_DIR = os.path.join(REPO, "standalone", "page-tool")
VBNET_DIR = os.path.join(REPO, "standalone", "page-tool-vbnet")
sys.path.insert(0, PAGE_TOOL_DIR)

import orcad_page_tool as opt  # noqa: E402

try:
    sys.stdout.reconfigure(errors="backslashreplace")
except Exception:
    pass

TESTS_BIN = os.environ.get("PAGE_TOOL_VBNET_TESTS_BIN") or os.path.join(
    VBNET_DIR, "OrcadPageTool.Tests", "bin", "Release", "net48")
SHIP_BIN = os.environ.get("PAGE_TOOL_VBNET_SHIP_BIN") or os.path.join(
    VBNET_DIR, "orcad_page_tool", "bin", "Release", "net48")
TESTS_EXE = os.path.join(TESTS_BIN, "OrcadPageTool.Tests.exe")
CLI_EXE = os.path.join(SHIP_BIN, "orcad_page_tool.exe")
BUILD_HINT = ("在 standalone/page-tool-vbnet 依序執行 "
              "dotnet build OrcadPageTool.sln -c Release 與 "
              "dotnet build OrcadPageTool.Tests/OrcadPageTool.Tests.vbproj -c Release")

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
        w, g = repr(want), repr(got)
        print(f"  FAIL {name}\n       expected: {w[:400]}\n       actual  : {g[:400]}")


def check_true(name, cond, detail=""):
    global _pass, _fail
    if cond:
        _pass += 1
        print(f"  ok   {name}")
    else:
        _fail += 1
        print(f"  FAIL {name}" + (f"  ({detail})" if detail else ""))


def run(argv, **kw):
    return subprocess.run(argv, capture_output=True, timeout=120, **kw)


def python_shim_body(payload: str) -> bytes:
    old = opt.INSTALLED_TCL
    opt.INSTALLED_TCL = payload
    try:
        return opt._shim_body().encode("utf-8")
    finally:
        opt.INSTALLED_TCL = old


def is_ours(body: bytes) -> bool:
    # 與 orcad_page_tool.find_installs() 的判定相同
    return opt.SHIM_MARKER in body.decode("utf-8", errors="replace")


def test_shim_body():
    print("\n[1] shim 內容：VB 與 Python 位元組相同，兩邊都判為 ours")
    paths = [
        os.path.join(os.environ.get("LOCALAPPDATA", r"C:\Users\x\AppData\Local"),
                     "OrcadPageTool", "capbridge.tcl"),
        r"X:\含 空白\與中文\capbridge.tcl",
        r"D:\a b\c.d\capbridge.tcl",
        "C:/already/forward/capbridge.tcl",
        r"\\server\share\OrcadPageTool\capbridge.tcl",
    ]
    for p in paths:
        r = run([TESTS_EXE, "--print-shim-body", p])
        vb = r.stdout
        py = python_shim_body(p)
        check(f"shim({p}) 位元組相同", py, vb)
        check_true(f"shim({p}) Python 規則判 VB 版為 ours", is_ours(vb))
        check_true(f"shim({p}) Python 規則判 Python 版為 ours", is_ours(py))
        check_true(f"shim({p}) 只有 LF、沒有 BOM",
                   b"\r" not in vb and not vb.startswith(b"\xef\xbb\xbf"))


def test_tcl_lib():
    print("\n[2] TCL_LIB：DLL 內嵌資源與原始檔的原始位元組都等於 TCL_LIB.encode('utf-8')")
    want = opt.TCL_LIB.encode("utf-8")
    src = os.path.join(VBNET_DIR, "OrcadPageTool", "page_tool_lib.tcl")
    with open(src, "rb") as f:
        check("原始檔 page_tool_lib.tcl 位元組相同", want, f.read())
    tmp = tempfile.mkdtemp(prefix="page_tool_parity_")
    try:
        out = os.path.join(tmp, "page_tool_lib.tcl")
        r = run([TESTS_EXE, "--dump-resource", "page_tool_lib.tcl", out])
        check("dump-resource page_tool_lib.tcl exit 0", 0, r.returncode)
        got = open(out, "rb").read() if os.path.isfile(out) else b""
        check("DLL 內嵌資源 page_tool_lib.tcl 位元組相同", want, got)
        check_true("資源只有 LF", b"\r" not in got)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_payload():
    print("\n[3] payload：VB install 實際寫出的位元組與內嵌資源都等於 repo 根目錄的 capbridge.tcl")
    with open(os.path.join(REPO, "capbridge.tcl"), "rb") as f:
        want = f.read()
    tmp = tempfile.mkdtemp(prefix="page_tool_parity_")
    try:
        out = os.path.join(tmp, "capbridge_resource.tcl")
        r = run([TESTS_EXE, "--dump-resource", "capbridge.tcl", out])
        check("dump-resource capbridge.tcl exit 0", 0, r.returncode)
        check("DLL 內嵌的 capbridge.tcl 位元組相同",
              want, open(out, "rb").read() if os.path.isfile(out) else b"")

        sandbox = os.path.join(tmp, "sandbox")
        os.makedirs(sandbox)
        r = run([TESTS_EXE, "--install-isolated", sandbox])
        check("install-isolated exit 0", 0, r.returncode)
        lines = r.stdout.decode("utf-8").splitlines()
        check_true("install-isolated 回報兩個路徑", len(lines) == 2, lines)
        if len(lines) == 2:
            payload, shim = lines
            check_true("payload 在隔離的資料夾裡", os.path.normcase(payload).startswith(os.path.normcase(sandbox)), payload)
            check_true("shim 在隔離的資料夾裡", os.path.normcase(shim).startswith(os.path.normcase(sandbox)), shim)
            check("install 寫出的 payload 位元組相同", want, open(payload, "rb").read())
            body = open(shim, "rb").read()
            check("install 寫出的 shim = Python _shim_body()（同一個 payload 路徑）",
                  python_shim_body(payload), body)
            check_true("install 寫出的 shim 依 Python 規則是 ours", is_ours(body))
        real = os.path.join(os.environ.get("LOCALAPPDATA", ""), "OrcadPageTool")
        check_true("真實的 %LOCALAPPDATA%\\OrcadPageTool 沒有被建立", not os.path.exists(real))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _help_text(argv):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    r = run(argv, env=env)
    # 只解析 ASCII 欄位；latin-1 不會解碼失敗，也不會把位元組合併
    return r.returncode, r.stdout.decode("latin-1")


_OPT_RE = re.compile(r"(?<![\w-])(--?[A-Za-z][\w-]*)")


def parse_help(text):
    subs, options, positionals = None, set(), set()
    section = None
    for line in text.splitlines():
        m = re.search(r"\{([a-z,]+)\}", line)
        if subs is None and line.startswith("usage:") and m and "," in m.group(1) and "schematic" not in m.group(1):
            subs = set(m.group(1).split(","))
        if line.startswith("positional arguments"):
            section = "pos"
            continue
        if line.startswith("options") or line.startswith("optional arguments"):
            section = "opt"
            continue
        if not line.startswith("  ") or line.startswith("   "):
            continue
        first = re.split(r"\s{2,}", line.strip())[0]
        if section == "opt" and first.startswith("-"):
            options.update(_OPT_RE.findall(first.split(" {")[0]))
        elif section == "pos" and re.fullmatch(r"[a-z_]+", first):
            positionals.add(first)
    return subs, options, positionals


def _sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def test_binaries_match_shipped():
    print("\n[0] 測試用的 DLL／exe 複本與出貨的 Release 產出位元組相同")
    for name in ("OrcadPageTool.dll", "orcad_page_tool.exe"):
        shipped = os.path.join(SHIP_BIN, name)
        copy = os.path.join(TESTS_BIN, name)
        ok = os.path.isfile(shipped) and os.path.isfile(copy)
        check_true(f"{name} 兩份都存在", ok, f"{shipped} / {copy}")
        if ok:
            check(f"{name} sha256 相同（否則先重建測試專案：{BUILD_HINT}）",
                  _sha256(shipped), _sha256(copy))


def _console_encoding():
    try:
        import ctypes
        cp = ctypes.windll.kernel32.GetConsoleOutputCP()
    except Exception:
        cp = 0
    return f"cp{cp}" if cp else locale.getpreferredencoding(False)


def test_install_once():
    print("\n[5] install --once：同一個資料夾裡的兩版印出相同的 source 指令")
    tmp = tempfile.mkdtemp(prefix="page_tool_parity_once_")
    try:
        shutil.copy2(os.path.join(PAGE_TOOL_DIR, "orcad_page_tool.py"), tmp)
        shutil.copy2(os.path.join(REPO, "capbridge.tcl"), tmp)
        for name in ("orcad_page_tool.exe", "orcad_page_tool.exe.config", "OrcadPageTool.dll"):
            shutil.copy2(os.path.join(SHIP_BIN, name), tmp)
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
        rp = run([sys.executable, "-B", os.path.join(tmp, "orcad_page_tool.py"), "install", "--once"], env=env)
        rv = run([os.path.join(tmp, "orcad_page_tool.exe"), "install", "--once"])
        check("install --once exit code", rp.returncode, rv.returncode)
        tp = rp.stdout.decode("utf-8").replace("\r\n", "\n")
        tv = rv.stdout.decode(_console_encoding(), errors="replace").replace("\r\n", "\n")
        lp = [l for l in tp.splitlines() if "source {" in l]
        lv = [l for l in tv.splitlines() if "source {" in l]
        want = "    source {%s}" % os.path.join(tmp, "capbridge.tcl").replace("\\", "/")
        check("Python 的 source 指令指向同一個資料夾的 capbridge.tcl", [want], lp)
        check("VB 的 source 指令與 Python 相同", lp, lv)
        check("install --once 的整段輸出相同", tp, tv)
        check_true("沒有寫出任何檔案", sorted(os.listdir(tmp)) == sorted(
            ["orcad_page_tool.py", "capbridge.tcl", "orcad_page_tool.exe",
             "orcad_page_tool.exe.config", "OrcadPageTool.dll"]), os.listdir(tmp))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_cli_surface():
    print("\n[4] CLI：子命令、選項、位置參數的集合相同；參數錯誤都回 2")
    py = [sys.executable, os.path.join(PAGE_TOOL_DIR, "orcad_page_tool.py")]
    vb = [CLI_EXE]
    rc_p, t_p = _help_text(py + ["--help"])
    rc_v, t_v = _help_text(vb + ["--help"])
    check("--help exit code", rc_p, rc_v)
    subs_p = parse_help(t_p)[0]
    subs_v = parse_help(t_v)[0]
    check_true("Python 子命令集合解析得到", bool(subs_p), t_p[:200])
    check("子命令集合", subs_p, subs_v)
    for sub in sorted(subs_p or []):
        rc_p, t_p = _help_text(py + [sub, "--help"])
        rc_v, t_v = _help_text(vb + [sub, "--help"])
        _, o_p, pos_p = parse_help(t_p)
        _, o_v, pos_v = parse_help(t_v)
        check(f"{sub} --help exit code", rc_p, rc_v)
        check_true(f"{sub} 選項集合解析得到", bool(o_p), t_p[:200])
        check(f"{sub} 選項集合", sorted(o_p), sorted(o_v))
        check(f"{sub} 位置參數集合", sorted(pos_p), sorted(pos_v))
    tmp = tempfile.mkdtemp(prefix="page_tool_parity_")
    try:
        dsn = os.path.join(tmp, "x.DSN")
        with open(dsn, "wb") as f:
            f.write(b"not a real design")
        k = ["--pattern", KEEP]
        for args in (["bogus"], [], ["prune", dsn, *k, "--save"], ["prune", dsn, *k, "--commit", "--netlist"],
                     ["prune", dsn, *k, "--netlist-dir", tmp], ["prune", dsn, *k, "--project-type", "maybe"],
                     ["netlist"], ["prune", dsn, *k, "--no-such-option"], ["prune", dsn, *k, "--ephemeral"],
                     ["prune", dsn, *k, "--commit", "--save", "--ephemeral"]):
            rp = run(py + args, env=dict(os.environ, PYTHONIOENCODING="utf-8")).returncode
            rv = run(vb + args).returncode
            check(f"參數錯誤 {args} 的 exit code（Python={rp}）", rp, rv)
            check(f"參數錯誤 {args} 回 2", 2, rv)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _error_lines(text):
    return [l for l in text.replace("\r\n", "\n").splitlines() if l.startswith("錯誤：")]


def _arg_error_messages(text):
    """argparse 式的錯誤行（「<prog>: error: <訊息>」）只取訊息部分；兩版的 prog 名稱不同。"""
    return [l.split(": error: ", 1)[1] for l in text.replace("\r\n", "\n").splitlines() if ": error: " in l]


def test_pattern_required():
    print("\n[10] prune 沒給 --pattern 或空字串：兩版都在碰任何東西之前結束碼 2，stderr 的錯誤訊息相同")
    tmp = tempfile.mkdtemp(prefix="page_tool_parity_pattern_")
    try:
        dsn = os.path.join(tmp, "x.DSN")
        with open(dsn, "wb") as f:
            f.write(b"not a real design")
        fake_lad = os.path.join(tmp, "LocalAppData")
        os.makedirs(fake_lad)
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1", LOCALAPPDATA=fake_lad)
        py = [sys.executable, os.path.join(PAGE_TOOL_DIR, "orcad_page_tool.py")]
        want = opt._pattern_required_message()
        before = sorted(os.listdir(tmp))
        for extra in ([], ["--pattern", ""], ["--commit", "--save"], ["--commit", "--save", "--pattern", ""]):
            args = ["prune", dsn] + extra
            rp = run(py + args, env=env)
            rv = run([CLI_EXE] + args, env=env)
            tag = " ".join(extra) or "(沒有其他參數)"
            check(f"{tag}：exit code 相同（Python={rp.returncode}）", rp.returncode, rv.returncode)
            check(f"{tag}：回 2", 2, rv.returncode)
            ep = _arg_error_messages(rp.stderr.decode("utf-8"))
            ev = _arg_error_messages(rv.stderr.decode(_console_encoding(), errors="replace"))
            check(f"{tag}：Python 的錯誤訊息是 pattern 必填", [want], ep)
            check(f"{tag}：錯誤訊息相同", ep, ev)
        check("沒有寫出任何檔案", before, sorted(os.listdir(tmp)))
        check("暫存的 LOCALAPPDATA 是空的", [], os.listdir(fake_lad))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_prune_root():
    print("\n[6] prune --root：無效的 ROOT 兩版都在碰任何東西之前結束碼 2，錯誤訊息相同、不留備份")
    real = os.path.join(os.environ.get("LOCALAPPDATA", ""), "OrcadPageTool")
    real_before = _tree_snapshot(real)
    tmp = tempfile.mkdtemp(prefix="page_tool_parity_root_")
    via_junction = os.path.join(tmp, "junc_root")
    try:
        _prune_root_cases(tmp, via_junction)
    except Exception as e:      # 環境問題（例如建不了 junction）算 FAIL，不讓整個測試當掉
        check_true(f"[6] 測試環境沒有問題（{type(e).__name__}: {e}）", False)
    finally:
        try:
            if os.path.lexists(via_junction):
                os.rmdir(via_junction)     # 只拆連結本身
        except OSError:
            pass
        shutil.rmtree(tmp, ignore_errors=True)
    check("真實的 %LOCALAPPDATA%\\OrcadPageTool 跟測試前一樣", real_before, _tree_snapshot(real))


def _tree_snapshot(d):
    """資料夾是否存在與其中每個檔案的 (相對路徑, 大小, 修改時間)；不存在回 None。"""
    if not os.path.lexists(d):
        return None
    out = []
    for dp, dns, fns in os.walk(d):
        for n in fns:
            p = os.path.join(dp, n)
            st = os.stat(p)
            out.append((os.path.relpath(p, d), st.st_size, st.st_mtime_ns))
    return sorted(out)


def _prune_root_cases(tmp, via_junction):
    dsn = os.path.join(tmp, "x.DSN")
    with open(dsn, "wb") as f:
        f.write(b"not a real design")
    no_exe = os.path.join(tmp, "Cadence", "SPB_NOEXE")
    os.makedirs(os.path.join(no_exe, "tools", "bin"))
    # 兩版的 LOCALAPPDATA／USERPROFILE 都指到暫存資料夾：就算哪裡出錯也寫不到真正的位置
    fake_lad = os.path.join(tmp, "LocalAppData")
    fake_home = os.path.join(tmp, "UserProfile")
    os.makedirs(fake_lad)
    os.makedirs(fake_home)
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1",
               LOCALAPPDATA=fake_lad, USERPROFILE=fake_home)
    py = [sys.executable, os.path.join(PAGE_TOOL_DIR, "orcad_page_tool.py")]
    real_root = os.path.join(tmp, "Cadence", "SPB_REAL")
    os.makedirs(os.path.join(real_root, "tools", "bin"))
    open(os.path.join(real_root, "tools", "bin", "Capture.exe"), "wb").close()
    import _winapi
    _winapi.CreateJunction(real_root, via_junction)
    cases = [("不存在的 --root", os.path.join(tmp, "nope", "SPB_Z")),
             ("沒有 Capture.exe 的 --root", no_exe),
             ("本身是 junction 的 --root", via_junction)]
    for label, root in cases:
        for extra in ([], ["--commit"], ["--commit", "--save"]):
            args = ["prune", dsn, "--pattern", KEEP, "--root", root] + extra
            rp = run(py + args, env=env)
            rv = run([CLI_EXE] + args, env=env)
            tag = f"{label} {' '.join(extra) or 'dry run'}"
            check(f"{tag}：exit code 相同（Python={rp.returncode}）", rp.returncode, rv.returncode)
            check(f"{tag}：回 2", 2, rv.returncode)
            ep = _error_lines(rp.stdout.decode("utf-8"))
            ev = _error_lines(rv.stdout.decode(_console_encoding(), errors="replace"))
            check_true(f"{tag}：Python 印出錯誤訊息", len(ep) == 1, ep)
            check(f"{tag}：錯誤訊息相同", ep, ev)
            check(f"{tag}：沒有留下備份", [], [n for n in os.listdir(tmp) if "_backup_" in n])
    check("暫存的 LOCALAPPDATA 沒有被寫入", [], os.listdir(fake_lad))
    check("junction 指向的安裝沒有被動到",
          sorted(["tools", os.path.join("tools", "bin"), os.path.join("tools", "bin", "Capture.exe")]),
          sorted(os.path.relpath(os.path.join(dp, n), real_root)
                 for dp, dns, fns in os.walk(real_root) for n in dns + fns))



def test_once_body():
    print("\n[7] 一次性檔（prune --ephemeral，1.3.0）：固定輸入下 VB 與 Python 的位元組相同")
    cases = [
        ("orcad_page_tool_once_0123456789abcdef.tcl", "TESTDOM\\tester", "C:/Users/tester/AppData/Local", 1800000600),
        ("orcad_page_tool_once_ffffffffffffffff.tcl", "PC-01\\Test User", "D:/Profiles/Test User/AppData/Local", 1),
        ("orcad_page_tool_once_00000000000000a0.tcl", "AD\\x.y-z_1", "C:/Users/x.y-z_1/AppData/Local", 9999999999),
    ]
    for name, user, lad, expires in cases:
        r = run([TESTS_EXE, "--print-once-body", name, user, lad, str(expires)])
        py = opt._once_body(name, user, lad, expires).encode("ascii")
        check(f"once({name}, {user}) exit 0", 0, r.returncode)
        check(f"once({name}, {user}) 位元組相同", py, r.stdout)
        check_true(f"once({name}) 以標記開頭、只有 CRLF、全是 ASCII",
                   r.stdout.startswith(b"# ORCAD_PAGE_TOOL_ONCE_V1\r\n") and
                   b"\n" not in r.stdout.replace(b"\r\n", b"") and all(b < 128 for b in r.stdout))


def test_classify_shim():
    print("\n[8] capbridgeInit.tcl 的分類表（--ephemeral）：VB 與 Python 對同一份位元組的判定相同")
    tmp = tempfile.mkdtemp(prefix="page_tool_parity_shim_")
    try:
        lad = os.path.join(tmp, "LocalAppData")
        installed = os.path.join(lad, "OrcadPageTool", "capbridge.tcl")
        other = os.path.join(lad, "OtherTool", "capbridge.tcl")
        old = opt.INSTALLED_TCL
        opt.INSTALLED_TCL = installed
        try:
            other_v2 = (b"# capbridgeInit.tcl - autoload shim written by another tool. shim-version: 2\r\n#\r\n"
                        b"catch { source [file join $env(LOCALAPPDATA) OtherTool capbridge.tcl] }\r\n")

            def other_v1(path):
                return ("# capbridgeInit.tcl - autoload shim written by another tool.\r\n#      " + path +
                        "\r\n\r\ncatch { source {" + path.replace("\\", "/") + "} }\r\n").encode("utf-8")
            samples = {
                "ours": opt._shim_body().encode("utf-8"),
                "別的工具 v2 形式": other_v2,
                "別的工具 v1 形式、本帳號": other_v1(other),
                "別的工具 v1 形式、大寫正斜線": other_v1(other.upper().replace("\\", "/")),
                "別的工具 v1 形式、別的帳號": other_v1("C:\\Users\\someone\\AppData\\Local\\OtherTool\\capbridge.tcl"),
                "別的工具 v2 形式換成 LF": other_v2.replace(b"\r\n", b"\n"),
                "本工具標記、別的 payload": python_shim_body("C:\\other\\capbridge.tcl"),
                "Capture MCP 之類": b"catch { source {D:/tools/other-bridge/capbridgeInit.tcl} }\n",
                "空檔": b"",
                "非 UTF-8": b"\xff\xfe# ORCAD\x00",
            }
            want = {"ours": "ours", "別的工具 v2 形式": "foreign", "別的工具 v1 形式、本帳號": "foreign",
                    "別的工具 v1 形式、大寫正斜線": "foreign", "別的工具 v1 形式、別的帳號": "foreign",
                    "別的工具 v2 形式換成 LF": "foreign", "本工具標記、別的 payload": "ours_other",
                    "Capture MCP 之類": "foreign", "空檔": "foreign", "非 UTF-8": "foreign"}
            for label, data in samples.items():
                p = os.path.join(tmp, "shim.bin")
                with open(p, "wb") as f:
                    f.write(data)
                py = opt._classify_shim_bytes(data)
                r = run([TESTS_EXE, "--classify-shim", p, installed])
                check(f"{label}：Python 的判定", want[label], py)
                check(f"{label}：VB 與 Python 相同", py, r.stdout.decode("ascii", "replace"))
        finally:
            opt.INSTALLED_TCL = old
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_lad_trailing_separator():
    print("\n[9] prune --ephemeral：LOCALAPPDATA 以 \\ 或 / 結尾，兩版都在寫任何檔之前結束碼 2，錯誤訊息相同")
    tmp = tempfile.mkdtemp(prefix="page_tool_parity_lad_")
    try:
        dsn = os.path.join(tmp, "x.DSN")
        with open(dsn, "wb") as f:
            f.write(b"not a real design")
        root = os.path.join(tmp, "Cadence", "SPB_EPH")
        os.makedirs(os.path.join(root, "tools", "bin"))
        os.makedirs(os.path.join(root, "tools", "capture", "tclscripts", "capAutoLoad"))
        open(os.path.join(root, "tools", "bin", "Capture.exe"), "wb").close()
        lad = os.path.join(tmp, "LocalAppData")
        home = os.path.join(tmp, "UserProfile")
        os.makedirs(lad)
        os.makedirs(home)
        py = [sys.executable, os.path.join(PAGE_TOOL_DIR, "orcad_page_tool.py")]
        def tree():
            # USERPROFILE 改到暫存資料夾時，執行環境自己會在底下建 AppData\Roaming，那不是本工具寫的，不比
            return sorted(r for r in (os.path.relpath(os.path.join(dp, n), tmp)
                                      for dp, dns, fns in os.walk(tmp) for n in dns + fns)
                          if not r.startswith("UserProfile" + os.sep))
        before = tree()
        for sep in ("\\", "/"):
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1",
                       LOCALAPPDATA=lad + sep, USERPROFILE=home)
            for extra in ([], ["--commit", "--save"]):
                args = ["prune", dsn, "--pattern", KEEP, "--root", root, "--ephemeral"] + extra
                rp = run(py + args, env=env)
                rv = run([CLI_EXE] + args, env=env)
                tag = f"結尾 {sep} {' '.join(extra) or 'dry run'}"
                check(f"{tag}：exit code 相同（Python={rp.returncode}）", rp.returncode, rv.returncode)
                check(f"{tag}：回 2", 2, rv.returncode)
                ep = _error_lines(rp.stdout.decode("utf-8"))
                ev = _error_lines(rv.stdout.decode(_console_encoding(), errors="replace"))
                check_true(f"{tag}：Python 印出 LOCALAPPDATA 的錯誤",
                           len(ep) == 1 and "LOCALAPPDATA" in ep[0] and (lad + sep) in ep[0], ep)
                check(f"{tag}：錯誤訊息相同", ep, ev)
        check("沒有寫任何檔（暫存的 LOCALAPPDATA、安裝樹與設計資料夾）", before, tree())
        check("暫存的 LOCALAPPDATA 是空的", [], os.listdir(lad))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    print(f"VB tests bin: {TESTS_BIN}")
    print(f"VB shipped bin: {SHIP_BIN}")
    for exe in (TESTS_EXE, CLI_EXE):
        if not os.path.isfile(exe):
            print(f"  FAIL 找不到 {exe}（{BUILD_HINT}）")
            print("\nPASS=0 FAIL=1")
            return 1
    test_binaries_match_shipped()
    test_shim_body()
    test_tcl_lib()
    test_payload()
    test_cli_surface()
    test_install_once()
    test_prune_root()
    test_once_body()
    test_classify_shim()
    test_lad_trailing_separator()
    test_pattern_required()
    print(f"\nPASS={_pass} FAIL={_fail}")
    return 0 if _fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
