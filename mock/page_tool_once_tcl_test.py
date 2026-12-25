#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tcl behaviour of the one-shot autoload file of `prune --ephemeral` (page-tool 1.3.0).

The file body comes from orcad_page_tool._once_body(); page_tool_parity_test.py
proves the VB build writes the same bytes. Each case below runs the real file in
Capture 17.2's own tclsh (C:\\Cadence\\Cadence_SPB_17.2-2016\\tools\\bin\\tclsh.exe,
Tcl 8.6) against FAKE ::ccb servers. This tests the file's own logic, not
Capture's loading behaviour.

  (i)   a fake ::ccb server is sourced first, then the one-shot file:
        foreign_first=1, sourced=0, the file deleted itself (selfdelete=0)
  (ii)  the one-shot file first (it sources the fake page-tool payload), then
        another fake server: the listener is not reopened and the ::ccb
        fingerprint changes (fp_at_load != fp now)
  (iii) the file run through `eval [read ...]`, `uplevel #0 [read ...]` or under
        another name: [info script] is not the file itself, so NOTHING is
        deleted (selfdelete=skip, the wrapper capinit.tcl and the file stay)
  (iv)  wrong USERNAME, wrong LOCALAPPDATA or expired: the file does nothing
        (no ::orcad_page_tool_once, no ::ccb, nothing sourced, nothing deleted)
  (lib) TCL_LIB and the VB.NET copy page_tool_lib.tcl against stubbed Dbo*
        objects (case_tcl_lib, case_tcl_lib_vb): a walk ends normally on NULL
        with OK=1, with OK=0 and Code=1022 (what Capture 17.2 does), or, when
        Code cannot be read, with a message naming ORDBDLL-1022 or containing
        "At normal end of iteration". Any other failure to read before the
        delete stops it before the first DeletePage. A DeletePage result that
        cannot be read counts as a failure, and the pages after it are still
        deleted

The fake servers listen on 127.0.0.1 port 0 (an ephemeral port chosen by the
OS), never on 9925; the test asserts that. Everything lives under
tempfile.mkdtemp(). Nothing under C:\\Cadence is written; tclsh.exe is only run.

Run:   python mock\\page_tool_once_tcl_test.py
       (PAGE_TOOL_TCLSH overrides the tclsh.exe path.)

Prints PASS=n FAIL=m. Exit 0 only if every case ran and FAIL == 0. If tclsh.exe
is missing every case is reported as SKIP and the exit code is 3, so a missing
interpreter never looks like a pass.
"""
from __future__ import annotations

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

TCLSH = os.environ.get("PAGE_TOOL_TCLSH") or r"C:\Cadence\Cadence_SPB_17.2-2016\tools\bin\tclsh.exe"
USER = "TESTDOM\\tester"
NONCE = "0123456789abcdef"
NAME = f"orcad_page_tool_once_{NONCE}.tcl"

_pass = 0
_fail = 0
_skip = 0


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
        print(f"  FAIL {name}" + (f"  ({detail!r})" if detail != "" else ""))


# 假的 ::ccb server。跟 capbridge.tcl 一樣：狀態用 info exists 守住，第二次 source 只換掉 proc、不重開 listener。
# 聽 127.0.0.1 的 port 0（作業系統挑的臨時 port），絕不聽 9925。
FAKE_SERVER = r"""
namespace eval ::ccb {
    variable mListener
    if {![info exists mListener]} { set mListener 0 }
}
proc ::ccb::accept {s a p} { catch {close $s} }
proc ::ccb::start {} {
    variable mListener
    if {$mListener != 0} { return "already listening" }
    set mListener [socket -server ::ccb::accept -myaddr 127.0.0.1 0]
    incr ::fake_starts
    return "listening"
}
proc ::ccb::ident {} { return "%IDENT%" }
%EXTRA%
catch {::ccb::start}
"""


def fake_server(ident, extra=""):
    return FAKE_SERVER.replace("%IDENT%", ident).replace("%EXTRA%", extra)


DRIVER_HEAD = r"""
set ::fake_starts 0
set ::env(USERDOMAIN) {%DOMAIN%}
set ::env(USERNAME) {%USERNAME%}
set ::env(LOCALAPPDATA) {%LAD%}
proc fp {} {
    set n 0; set len 0
    foreach p [info procs ::ccb::*] { incr n; incr len [string length [info body $p]] }
    return "$n/$len"
}
proc report {} {
    foreach k {nonce selfdelete foreign_first sourced fp_at_load} {
        if {[info exists ::orcad_page_tool_once($k)]} { puts "once.$k=$::orcad_page_tool_once($k)" } else { puts "once.$k=<none>" }
    }
    puts "array=[array exists ::orcad_page_tool_once]"
    puts "ccb=[namespace exists ::ccb]"
    puts "fp=[fp]"
    puts "starts=$::fake_starts"
    if {[info exists ::ccb::mListener] && $::ccb::mListener ne "0"} {
        puts "listener=$::ccb::mListener"
        puts "port=[lindex [fconfigure $::ccb::mListener -sockname] 2]"
    } else {
        puts "listener=0"
    }
    if {[namespace exists ::ccb] && [llength [info procs ::ccb::ident]]} { puts "ident=[::ccb::ident]" } else { puts "ident=<none>" }
}
"""


class Case:
    def __init__(self, label):
        self.label = label
        self.tmp = tempfile.mkdtemp(prefix="page_tool_once_tcl_")
        self.lad = os.path.join(self.tmp, "LocalAppData")
        self.autoload = os.path.join(self.tmp, "tclscripts", "capAutoLoad")
        os.makedirs(os.path.join(self.lad, "OrcadPageTool"))
        os.makedirs(self.autoload)
        self.lad_fwd = self.lad.replace("\\", "/")
        with open(os.path.join(self.lad, "OrcadPageTool", "capbridge.tcl"), "w", newline="\n") as f:
            f.write(fake_server("page-tool"))
        self.other = os.path.join(self.tmp, "other_tool_capbridge.tcl")
        with open(self.other, "w", newline="\n") as f:
            f.write(fake_server("other-tool", "proc ::ccb::extra {} { return {a different body} }"))
        self.once = os.path.join(self.autoload, NAME)

    def write_once(self, expires_delta=600, path=None):
        import time
        body = opt._once_body(NAME, USER, self.lad_fwd, int(time.time()) + expires_delta).encode("ascii")
        with open(path or self.once, "wb") as f:
            f.write(body)
        return body

    def run(self, steps, domain="TESTDOM", username="tester", lad=None, driver_name="driver.tcl",
            driver_dir=None):
        head = (DRIVER_HEAD.replace("%DOMAIN%", domain).replace("%USERNAME%", username)
                .replace("%LAD%", lad if lad is not None else self.lad))
        d = driver_dir or self.tmp
        driver = os.path.join(d, driver_name)
        with open(driver, "w", newline="\n") as f:
            f.write(head + "\n" + steps + "\nreport\n")
        r = subprocess.run([TCLSH, driver], capture_output=True, timeout=60, cwd=self.tmp)
        out = r.stdout.decode("latin-1").replace("\r\n", "\n")
        kv = {}
        for line in out.splitlines():
            if "=" in line:
                k, _, v = line.partition("=")
                kv[k] = v
        self.rc, self.out, self.err = r.returncode, out, r.stderr.decode("latin-1")
        return kv

    def tcl(self, p):
        return p.replace("\\", "/")

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def check_port(tag, kv):
    port = kv.get("port")
    check_true(f"{tag}: 假 server 有在聽", port is not None and port.isdigit(), kv)
    check_true(f"{tag}: 不是 9925", port != "9925", port)


def case_i():
    print("\n[i] 先 source 假的 ::ccb server，再 source 一次性檔：foreign_first=1、sourced=0、自刪")
    c = Case("i")
    try:
        c.write_once()
        kv = c.run(f"source {{{c.tcl(c.other)}}}\nsource {{{c.tcl(c.once)}}}")
        check("(i) tclsh exit 0", 0, c.rc)
        check("(i) once.nonce", NONCE, kv.get("once.nonce"))
        check("(i) once.foreign_first=1", "1", kv.get("once.foreign_first"))
        check("(i) once.sourced=0", "0", kv.get("once.sourced"))
        check("(i) once.selfdelete=0（刪成功）", "0", kv.get("once.selfdelete"))
        check_true("(i) 一次性檔已經不在", not os.path.exists(c.once))
        check("(i) listener 只開了一次", "1", kv.get("starts"))
        check("(i) 執行中的是先載入的那一個（沒有 source 本工具的 payload）", "other-tool", kv.get("ident"))
        check("(i) fp_at_load = 現在的 fp", kv.get("fp"), kv.get("once.fp_at_load"))
        check_port("(i)", kv)
    finally:
        c.close()


def case_ii():
    print("\n[ii] 先 source 一次性檔，再 source 另一個假 server：listener 不重開、fp 改變")
    c = Case("ii")
    try:
        c.write_once()
        kv = c.run(f"source {{{c.tcl(c.once)}}}\nset ::l1 $::ccb::mListener\n"
                   f"source {{{c.tcl(c.other)}}}\nputs same_listener=[string equal $::l1 $::ccb::mListener]")
        check("(ii) tclsh exit 0", 0, c.rc)
        check("(ii) once.foreign_first=0", "0", kv.get("once.foreign_first"))
        check("(ii) once.sourced=1", "1", kv.get("once.sourced"))
        check("(ii) once.selfdelete=0", "0", kv.get("once.selfdelete"))
        check_true("(ii) 一次性檔已經不在", not os.path.exists(c.once))
        check("(ii) listener 只開了一次（第二個 server 沒有重開）", "1", kv.get("starts"))
        check("(ii) 還是同一個 listener", "1", kv.get("same_listener"))
        check_true("(ii) fp 改變（後載入的程式取代了 proc）",
                   kv.get("once.fp_at_load") not in (None, "<none>") and kv.get("fp") != kv.get("once.fp_at_load"),
                   (kv.get("once.fp_at_load"), kv.get("fp")))
        check("(ii) 現在執行的是後載入的那一個", "other-tool", kv.get("ident"))
        check_port("(ii)", kv)
    finally:
        c.close()


def case_iii():
    print("\n[iii] 經 eval [read]、uplevel 或改名執行：[info script] 不是它自己，不刪任何檔")
    wrappers = [
        ("eval [read]", "set f [open {%ONCE%}]; set s [read $f]; close $f; eval $s"),
        ("uplevel #0 [read]", "set f [open {%ONCE%}]; set s [read $f]; close $f; uplevel #0 $s"),
    ]
    for label, steps in wrappers:
        c = Case("iii")
        try:
            c.write_once()
            # 包裝的腳本叫 capinit.tcl，而且就放在一個叫 capAutoLoad 的資料夾裡：資料夾條件成立、檔名不成立
            kv = c.run(steps.replace("%ONCE%", c.tcl(c.once)), driver_name="capinit.tcl", driver_dir=c.autoload)
            wrapper = os.path.join(c.autoload, "capinit.tcl")
            check(f"(iii {label}) tclsh exit 0", 0, c.rc)
            check(f"(iii {label}) once.selfdelete=skip", "skip", kv.get("once.selfdelete"))
            check_true(f"(iii {label}) 一次性檔還在", os.path.exists(c.once))
            check_true(f"(iii {label}) 包裝的 capinit.tcl 還在", os.path.exists(wrapper))
            check(f"(iii {label}) 其餘照常（nonce 有記下）", NONCE, kv.get("once.nonce"))
            check(f"(iii {label}) capAutoLoad 的內容沒少", sorted(["capinit.tcl", NAME]), sorted(os.listdir(c.autoload)))
        finally:
            c.close()
    c = Case("iii")
    try:
        # 同樣的內容換一個檔名放在 capAutoLoad：檔名不是寫在裡面的那一個，不刪
        renamed = os.path.join(c.autoload, "zzz_copy.tcl")
        c.write_once(path=renamed)
        kv = c.run(f"source {{{c.tcl(renamed)}}}")
        check("(iii 改名) once.selfdelete=skip", "skip", kv.get("once.selfdelete"))
        check_true("(iii 改名) 檔案還在", os.path.exists(renamed))
        # 檔名對、但不在 capAutoLoad 裡：不刪
        elsewhere = os.path.join(c.tmp, NAME)
        c.write_once(path=elsewhere)
        kv = c.run(f"source {{{c.tcl(elsewhere)}}}")
        check("(iii 不在 capAutoLoad) once.selfdelete=skip", "skip", kv.get("once.selfdelete"))
        check_true("(iii 不在 capAutoLoad) 檔案還在", os.path.exists(elsewhere))
    finally:
        c.close()


def case_iv():
    print("\n[iv] 身分或期限不符：什麼都不做（不記錄、不 source、不刪）")
    variants = [
        ("別的 USERNAME", dict(username="someone"), 600),
        ("別的 USERDOMAIN", dict(domain="OTHERDOM"), 600),
        ("別的 LOCALAPPDATA", dict(lad=r"C:\Users\someone\AppData\Local"), 600),
        ("已過期", {}, -5),
    ]
    for label, kw, delta in variants:
        c = Case("iv")
        try:
            body = c.write_once(expires_delta=delta)
            kv = c.run(f"source {{{c.tcl(c.once)}}}", **kw)
            check(f"(iv {label}) tclsh exit 0", 0, c.rc)
            check(f"(iv {label}) 沒有 ::orcad_page_tool_once", "0", kv.get("array"))
            check(f"(iv {label}) 沒有 source 任何 server", "0", kv.get("ccb"))
            check(f"(iv {label}) 沒有開 listener", "0", kv.get("starts"))
            check_true(f"(iv {label}) 檔案還在、位元組沒變",
                       os.path.exists(c.once) and open(c.once, "rb").read() == body)
        finally:
            c.close()
    c = Case("iv")
    try:
        # 對照組：大小寫不同的同一個帳號照常執行（Windows 帳號不分大小寫）
        c.write_once()
        kv = c.run(f"source {{{c.tcl(c.once)}}}", username="TESTER")
        check("(iv 對照：大小寫不同) once.nonce", NONCE, kv.get("once.nonce"))
        check("(iv 對照：大小寫不同) once.sourced=1", "1", kv.get("once.sourced"))
        check_port("(iv 對照)", kv)
    finally:
        c.close()


def case_catch():
    print("\n[catch] 內容出錯也不會擋住後面的腳本")
    c = Case("catch")
    try:
        c.write_once()
        # 讓 env(USERDOMAIN) 不存在：比對時出錯，被 catch 吃掉，source 本身成功、後面的指令照跑
        kv = c.run(f"unset ::env(USERDOMAIN)\nputs src=[catch {{source {{{c.tcl(c.once)}}}}}]\nputs after=1")
        check("(catch) source 沒有失敗", "0", kv.get("src"))
        check("(catch) 後面的指令照跑", "1", kv.get("after"))
        check("(catch) 什麼都沒做", "0", kv.get("array"))
    finally:
        c.close()


# ===========================================================================
# TCL_LIB：刪頁與掃描的 Tcl（::pp::scan、::pp::prune），在同一支 tclsh 裡對假的 Dbo* 物件跑
# ===========================================================================
# 假物件照 Capture 17.2 的行為：iterator 正常走完時回 NULL，DboState 是 OK=0、Code=1022。
# 這裡測的是函式庫自己的判斷，不是 Dbo* 的行為。
LIB_TEST = r"""
fconfigure stdout -encoding utf-8
set ::last ""
proc ok {pWhat pCond} {
    if {[catch {uplevel 1 [list expr $pCond]} lRes]} { set lRes 0 }
    if {$lRes} { puts "PASS|$pWhat" } else { puts "FAIL|$pWhat|[string map [list \n { / } \x1f { ^ }] $::last]" }
}

# ---- 假物件：每個物件是一個轉給 call 的命令 ----
set ::seq 0
proc mk {pKind {pProps {}}} {
    set lName "::sobj[incr ::seq]"
    set ::K($lName) $pKind
    set ::P($lName) $pProps
    interp alias {} $lName {} call $lName
    return $lName
}
proc prop {pSelf pKey} { return [dict get $::P($pSelf) $pKey] }
proc setprop {pSelf pKey pVal} { dict set ::P($pSelf) $pKey $pVal }
proc call {pSelf pMethod args} { return ["::m.$::K($pSelf).$pMethod" $pSelf {*}$args] }
proc inj {pKey {pDefault ""}} {
    if {[info exists ::I($pKey)]} { return $::I($pKey) }
    return $pDefault
}

# ---- DboState ----
proc mkstate {args} { return [mk state [dict merge {ok 1 code 0 okraise 0 coderaise 0 msg "" dead 0} $args]] }
proc DboState {} { set lS [mkstate] ; lappend ::states $lS ; return $lS }
proc ::m.state.OK {s} { if {[prop $s okraise]} { error "stub: OK raised" } ; return [prop $s ok] }
proc ::m.state.Code {s} { if {[prop $s coderaise]} { error "stub: no Code" } ; return [prop $s code] }
proc ::m.state.Message {s pBuf} { set ::CS($pBuf) [prop $s msg] ; return "" }
proc ::m.state.-delete {s} { if {[prop $s dead]} { incr ::twice } ; setprop $s dead 1 ; return "" }
proc stopWith {st pHow} {
    switch -- $pHow {
        end        { set lNew {ok 0 code 1022 msg "ERROR(ORDBDLL-1022): At normal end of iteration"} }
        okend      { set lNew {ok 1 code 0} }
        nocode     { set lNew {ok 0 coderaise 1 msg "ERROR(ORDBDLL-1022): At normal end of iteration"} }
        nocodetext { set lNew {ok 0 coderaise 1 msg "At normal end of iteration"} }
        fail       { set lNew {ok 0 code 1043 msg "ERROR(ORDBDLL-1043): stub failure"} }
        nocodefail { set lNew {ok 0 coderaise 1 msg "ERROR(ORDBDLL-1043): stub failure"} }
        okraise    { set lNew {ok 0 code 1022 okraise 1} }
    }
    foreach {k v} $lNew { setprop $st $k $v }
    return NULL
}

# ---- CString 與 session ----
proc DboTclHelper_sMakeCString {{pStr ""}} { set c [mk cstr] ; set ::CS($c) $pStr ; return $c }
proc DboTclHelper_sGetConstCharPtr {c} { return $::CS($c) }
proc DboTclHelper_sReleaseAllCreatedPtrs {} { array unset ::CS ; return "" }
proc DboSession {args} { return "" }

# ---- iterator。I(noiter,<層>:<名>)=raise|null；I(stop,<層>:<名>)={第幾步 怎麼停} ----
proc mkiter {pOwner pItems} {
    switch -- [inj noiter,$pOwner] {
        raise { error "stub: iterator for $pOwner raised" }
        null  { return NULL }
    }
    set lIt [mk iter [dict create owner $pOwner items $pItems idx 0]]
    lappend ::iters $lIt
    return $lIt
}
proc iterNext {it st} {
    set lOwner [prop $it owner]
    set lI [prop $it idx]
    lappend ::used([lindex [split $lOwner :] 0]) $st
    lassign [inj stop,$lOwner {-1 end}] lAt lHow
    if {$lI == $lAt} { return [stopWith $st $lHow] }
    if {$lI >= [llength [prop $it items]]} { return [stopWith $st end] }
    setprop $it idx [expr {$lI + 1}]
    setprop $st ok 1 ; setprop $st code 0
    return [lindex [prop $it items] $lI]
}
foreach m {NextView NextPage NextPartInst NextWire NextDesign} { proc ::m.iter.$m {it st} { return [iterNext $it $st] } }
foreach d {delete_DboLibViewsIter delete_DboSchematicPagesIter delete_DboPagePartInstsIter delete_DboPageWiresIter
           delete_DboSessionDesignsIter} { proc $d {it} { dict incr ::del $it ; return "" } }
proc clean {} {
    foreach i $::iters { if {![dict exists $::del $i] || [dict get $::del $i] != 1} { return 0 } }
    foreach s $::states { if {![prop $s dead]} { return 0 } }
    return [expr {$::twice == 0}]
}
proc ownStates {} {
    foreach lLevel [array names ::used] {
        foreach s [lsort -unique $::used($lLevel)] {
            if {[info exists lSeen($s)]} { return 0 }
            set lSeen($s) 1
        }
    }
    return 1
}

# ---- 設計、schematic、頁。I(name,<種類>:<名>)=raise|empty|nowrite ----
proc stubName {s b} {
    switch -- [inj name,$::K($s):[prop $s name]] {
        raise   { error "stub: GetName raised" }
        nowrite { return [mkstate ok 0 code 9999] }
        empty   { set ::CS($b) "" ; return [mkstate] }
    }
    set ::CS($b) [prop $s name]
    return [mkstate]
}
foreach k {design sch page} { proc ::m.$k.GetName {s b} { return [stubName $s $b] } }
proc ::m.session.NewDesignsIter {s st} { return [mkiter designs:all [list $::B $::A]] }
proc ::m.design.NewViewsIter {d st args} {
    set l {}
    if {![llength $args]} { lappend l [mk view [dict create sch NULL]] }
    foreach s [prop $d schs] { lappend l [mk view [dict create sch [inj noconv,[prop $s name] $s]]] }
    return [mkiter views:[file tail [string map {\\ /} [prop $d name]]] $l]
}
proc DboViewToDboSchematic {v} { return [prop $v sch] }
proc ::m.sch.NewPagesIter {s st} { return [mkiter pages:[prop $s name] [prop $s pages]] }
proc ::m.page.NewPartInstsIter {p st} { return [mkiter parts:[prop $p name] [lrepeat [prop $p parts] part]] }
proc ::m.page.NewWiresIter {p st} { return [mkiter wires:[prop $p name] [lrepeat [prop $p wires] wire]] }
proc ::m.sch.MarkModified {s} { lappend ::marked [prop $s name] ; return [mkstate] }
proc ::m.sch.DeletePage {s p} {
    lappend ::deleted "[prop $s name]/[prop $p name]"
    switch -- [inj delete,[prop $p name]] {
        raise  { error "stub: DeletePage raised" }
        raise0 { error "" }
        bad    { return [mkstate ok 0 code 9999] }
        unread { return [mkstate okraise 1] }
        null   { return NULL }
    }
    return [mkstate]
}
proc IsSchematicViewActive {} {
    set v [inj view 0]
    if {$v eq "raise"} { error "stub: IsSchematicViewActive raised" }
    return $v
}
proc mkdesign {pName pSchs} {
    set l {}
    foreach s $pSchs {
        lassign $s sn ps
        set lp {}
        foreach p $ps { lassign $p pn np nw ; lappend lp [mk page [dict create name $pn parts $np wires $nw]] }
        lappend l [mk sch [dict create name $sn pages $lp]]
    }
    return [mk design [dict create name $pName schs $l]]
}
set WANT {<x>/Alpha.DSN}
proc fresh {} {
    array unset ::I ; array unset ::CS ; array unset ::used
    set ::states {} ; set ::iters {} ; set ::del {} ; set ::twice 0 ; set ::deleted {} ; set ::marked {}
    set ::IterDefs_SCHEMATICS schematics-only
    set ::A [mkdesign {<x>\Alpha.DSN} {
        {SCH1 {{KEEP_A 3 5} {DROP_A 1 2} {KEEP_B 0 4}}}
        {SCH2 {{DROP_B 2 2} {KEEP_C 7 1}}}
        {SCH3 {{KEEP_D 1 1}}}}]
    set ::B [mkdesign {<x>\Other.DSN} {{SCHB {{KEEP_X 1 1} {DROP_X 1 1}}}}]
    set ::DboSession_s_pDboSession [mk session]
}
proc run {args} { return [catch {uplevel #0 $args} ::last] }
proc scan1 {{pStats 1}} { return [run ::pp::scan {^KEEP_} $pStats $::WANT] }
proc prune1 {} { return [run ::pp::prune {^KEEP_} $::WANT] }
proc said {p} { return [string match $p $::last] }
proc untouched {c} { return [expr {$c == 1 && ![llength $::deleted] && ![llength $::marked]}] }
proc rows {} { return [string map [list \x1f ,] [split $::last \n]] }

source -encoding utf-8 {%LIB%}

set ALL {SCH1,KEEP_A,3,5,1 SCH1,DROP_A,1,2,0 SCH1,KEEP_B,0,4,1 SCH2,DROP_B,2,2,0 SCH2,KEEP_C,7,1,1 SCH3,KEEP_D,1,1,1}
set DEL {SCH1/DROP_A SCH2/DROP_B}

# (a) 每一層都以 OK=0、Code=1022 結束：完整、照常刪頁
fresh
ok "(a) scan：每一層以 1022 結束，六頁與零件、wire 數都完整" {[scan1] == 0 && [rows] eq $ALL}
ok "(a) scan：每一層 iterator 有自己的 DboState" {[ownStates]}
ok "(a) scan：iterator 與 DboState 都剛好刪一次" {[clean]}
fresh
ok "(a) scan 不取統計：零件與 wire 是 -1" {[scan1 0] == 0 && [lindex [rows] 0] eq {SCH1,KEEP_A,-1,-1,1}}
fresh
ok "(a) prune：刪掉兩頁，回報 2 與 0" {[prune1] == 0 && [lrange [split $last \x1f] 0 1] eq {2 0} && $deleted eq $DEL}
ok "(a) prune：每一層 iterator 有自己的 DboState" {[ownStates]}
ok "(a) prune：iterator 與 DboState 都剛好刪一次" {[clean]}
ok "(a) prune：只對刪過頁的 schematic 呼叫 MarkModified" {$marked eq {SCH1 SCH2}}
foreach how {okend nocode nocodetext} {
    fresh
    set I(stop,views:Alpha.DSN) [list 3 $how] ; set I(stop,pages:SCH1) [list 3 $how]
    ok "(a) prune：以 $how 結束也是正常走完" {[prune1] == 0 && $deleted eq $DEL}
}

# (b) 中途回 NULL 而代碼不是 1022；(c) OK 讀不到
foreach {owner at method} {views:Alpha.DSN 1 NextView  views:Alpha.DSN 0 NextView  pages:SCH1 2 NextPage  pages:SCH2 0 NextPage} {
    foreach how {fail nocodefail okraise} {
        set tag [expr {$how eq "okraise" ? "(c)" : "(b)"}]
        fresh
        set I(stop,$owner) [list $at $how]
        ok "$tag prune：$owner 第 $at 步 $how，中止，DeletePage 一次都沒呼叫" {[untouched [prune1]] && [said *$method*]}
        ok "$tag prune：$owner 第 $at 步 $how，iterator 與 DboState 都剛好刪一次" {[clean]}
        fresh
        set I(stop,$owner) [list $at $how]
        ok "$tag scan：$owner 第 $at 步 $how，中止，不回部分結果" {[scan1] == 1 && [said *$method*]}
    }
}
foreach {owner at method} {views:Alpha.DSN 3 NextView  pages:SCH1 3 NextPage} {
    fresh
    set I(stop,$owner) [list $at okraise]
    ok "(c) prune：$owner 走到底但 OK 讀不到，中止，DeletePage 一次都沒呼叫" {[untouched [prune1]] && [said *$method*]}
}

# 零件數與 wire 數
foreach {level method} {parts NextPartInst wires NextWire} {
    foreach how {raise null} {
        fresh
        set I(noiter,$level:KEEP_C) $how
        ok "scan：$level 的 iterator 建不起來（$how），報錯，不記成 0" {[scan1] == 1 && [said *KEEP_C*]}
        ok "scan：$level 的 iterator 建不起來（$how），其餘都剛好刪一次" {[clean]}
    }
    foreach how {fail nocodefail okraise} {
        fresh
        set I(stop,$level:KEEP_A) [list 2 $how]
        ok "scan：$level 走到一半 $how，報錯，不回少算的數字" {[scan1] == 1 && [said *KEEP_A*$method*]}
    }
}
foreach owner {views:Alpha.DSN pages:SCH2} {
    foreach how {raise null} {
        fresh
        set I(noiter,$owner) $how
        ok "prune：$owner 的 iterator 建不起來（$how），中止" {[untouched [prune1]] && [clean]}
    }
}

# 名稱讀不到或是空的
foreach how {raise empty nowrite} {
    foreach {what key} {要保留的頁 page:KEEP_B 要刪的頁 page:DROP_B schematic sch:SCH2} {
        fresh
        set I(name,$key) $how
        ok "prune：${what}的名稱讀不到（$how），中止，DeletePage 一次都沒呼叫" {[untouched [prune1]]}
        fresh
        set I(name,$key) $how
        ok "scan：${what}的名稱讀不到（$how），報錯" {[scan1 0] == 1}
    }
}

# 視窗狀態
foreach {what v} {查詢拋錯 raise 回1 1 回空字串 {} 回別的字 maybe} {
    fresh
    set I(view) $v
    ok "prune：IsSchematicViewActive ${what}，拒絕刪除" {[untouched [prune1]] && [said *IsSchematicViewActive*]}
}

# DeletePage 的結果
foreach how {raise raise0 bad unread null} {
    fresh
    set I(delete,DROP_B) $how
    ok "prune：DeletePage 的結果是 $how，算失敗" {[prune1] == 0 && [lrange [split $last \x1f] 0 1] eq {1 1} && [said *FAILED*DROP_B*]}
    ok "prune：DeletePage 的結果是 $how，那個 schematic 不標記" {$marked eq {SCH1}}
    fresh
    set I(delete,DROP_A) $how
    ok "prune：第一頁的 DeletePage 結果是 $how，算失敗，後面的頁照樣刪" {[prune1] == 0 && [lrange [split $last \x1f] 0 1] eq {1 1} && [said *FAILED*DROP_A*] && $deleted eq $DEL}
    ok "prune：第一頁的 DeletePage 結果是 $how，只標記真的刪掉頁的 schematic" {$marked eq {SCH2}}
}

# DboViewToDboSchematic 回的不是物件
foreach {what v} {NULL NULL 空字串 {}} {
    fresh
    set I(noconv,SCH2) $v
    ok "prune：用了 IterDefs_SCHEMATICS，轉換回 ${what}，中止" {[untouched [prune1]] && [said *DboViewToDboSchematic*]}
    ok "prune：用了 IterDefs_SCHEMATICS，轉換回 ${what}，都剛好刪一次" {[clean]}
    fresh
    set I(noconv,SCH2) $v
    ok "scan：用了 IterDefs_SCHEMATICS，轉換回 ${what}，報錯" {[scan1] == 1 && [said *DboViewToDboSchematic*]}
}
fresh
unset IterDefs_SCHEMATICS
ok "prune：沒帶篩選時，不是 schematic 的 view 照舊略過" {[prune1] == 0 && $deleted eq $DEL}
fresh
unset IterDefs_SCHEMATICS
ok "scan：沒帶篩選時照舊略過，六頁都在" {[scan1] == 0 && [rows] eq $ALL}

# 原有的拒絕
fresh
ok "prune：一頁都沒比中，拒絕" {[untouched [run ::pp::prune {^NOPE_} $WANT]]}
fresh
ok "prune：目標設計沒有開著，拒絕" {[untouched [run ::pp::prune {^KEEP_} {<x>/Missing.DSN}]]}
fresh
ok "scan：撞到次數上限，報錯" {[run ::pp::scan {^KEEP_} 1 $WANT 9] == 1 && [said *guard*]}
puts "DONE"
"""


def _run_lib_test(tag, lib_bytes):
    d = tempfile.mkdtemp(prefix="page_tool_tcl_lib_")
    try:
        lib = os.path.join(d, "lib.tcl")
        with open(lib, "wb") as f:
            f.write(lib_bytes)
        driver = os.path.join(d, "driver.tcl")
        with open(driver, "w", encoding="utf-8", newline="\n") as f:
            f.write(LIB_TEST.replace("%LIB%", lib.replace("\\", "/")))
        r = subprocess.run([TCLSH, "-encoding", "utf-8", driver], capture_output=True, timeout=120, cwd=d)
        done = False
        for line in r.stdout.decode("utf-8", errors="replace").splitlines():
            kind, _, rest = line.partition("|")
            if kind == "PASS":
                check_true(f"[{tag}] {rest}", True)
            elif kind == "FAIL":
                name, _, detail = rest.partition("|")
                check_true(f"[{tag}] {name}", False, detail[:300])
            elif kind == "DONE":
                done = True
        check_true(f"[{tag}] 測試跑到最後", done and r.returncode == 0, r.stderr.decode("utf-8", errors="replace")[-600:])
    finally:
        shutil.rmtree(d, ignore_errors=True)


def case_tcl_lib():
    print("\n[TCL_LIB] ::pp::scan 與 ::pp::prune：讀不到就中止，走訪結束看 1022（Python 內嵌的那一份）")
    _run_lib_test("Python", opt.TCL_LIB.encode("utf-8"))


def case_tcl_lib_vb():
    print("\n[TCL_LIB] 同一組測試，VB.NET 版的 page_tool_lib.tcl")
    p = os.path.join(PAGE_TOOL_DIR, "..", "page-tool-vbnet", "OrcadPageTool", "page_tool_lib.tcl")
    check_true("找得到 page_tool_lib.tcl", os.path.isfile(p), p)
    if os.path.isfile(p):
        with open(p, "rb") as f:
            _run_lib_test("VB.NET", f.read())


def main() -> int:
    global _skip, _fail
    cases = (case_i, case_ii, case_iii, case_iv, case_catch, case_tcl_lib, case_tcl_lib_vb)
    print(f"tclsh: {TCLSH}")
    if not os.path.isfile(TCLSH):
        _skip = len(cases)
        for c in cases:
            print(f"  SKIP {c.__name__}：找不到 tclsh.exe（設 PAGE_TOOL_TCLSH 指到 Tcl 8.6 的 tclsh.exe）")
        print(f"\nPASS={_pass} FAIL={_fail} SKIP={_skip}")
        return 3
    r = subprocess.run([TCLSH], input=b"puts [info patchlevel]\n", capture_output=True, timeout=30)
    print(f"Tcl {r.stdout.decode('latin-1').strip()}")
    for c in cases:
        try:
            c()
        except Exception as e:  # 測試本身壞掉也算 FAIL
            _fail += 1
            print(f"  FAIL {c.__name__} 拋出未預期的例外：{e!r}")
    print(f"\nPASS={_pass} FAIL={_fail} SKIP={_skip}")
    return 0 if _fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
