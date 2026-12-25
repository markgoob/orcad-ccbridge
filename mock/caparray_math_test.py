#!/usr/bin/env python3
"""Offline test for the SUMMARY capacitance maths in capbridge_caparray.tcl.

WHY THIS EXISTS. ::ccbp::_parseFarads / _fmtFarads decide the "total = 259u"
figure on the summary page. Getting them wrong produces a number that looks
authoritative and is silently wrong, which is the worst failure mode this
project has. They are also PURE Tcl -- no Dbo* calls -- so they can be tested
without Capture running, which means they get tested every time instead of only
when someone happens to have a live session.

The interpreter comes from tkinter, which embeds Tcl; no tclsh install needed.
"""
from __future__ import annotations

import os
import sys
import tkinter

# Resolved from this file's location so the suite runs from any clone. Tcl's
# `source` wants forward slashes even on Windows.
TCL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "capbridge_caparray.tcl").replace("\\", "/")

_pass = 0
_fail = 0


def check(name: str, want, got) -> None:
    global _pass, _fail
    if str(want) == str(got):
        _pass += 1
        print(f"  ok   {name}")
    else:
        _fail += 1
        print(f"  FAIL {name}\n       expected: {want}\n       actual  : {got}")


def check_close(name: str, want: float, got: float, rel: float = 1e-12) -> None:
    """Compare farads with a relative tolerance.

    Exact comparison is the WRONG assertion for these: 0.22*1e-6 is
    2.1999999999999998e-07 in binary floating point, which is the correct value
    and not equal to the literal 2.2e-07. Only the formatted output needs to be
    exact, and that is asserted separately.
    """
    global _pass, _fail
    if want == got or abs(want - got) <= rel * max(abs(want), abs(got)):
        _pass += 1
        print(f"  ok   {name}")
    else:
        _fail += 1
        print(f"  FAIL {name}\n       expected: {want}\n       actual  : {got}")


def check_ascii_runtime_strings() -> None:
    """Fail if any NON-COMMENT line carries a non-ASCII character.

    `source` decodes this file with the SYSTEM codepage (Big5 on a Traditional
    Chinese Windows), not UTF-8, so a non-ASCII literal that is RETURNED arrives
    mangled over the bridge -- measured 2026-08-05, a Chinese report line came
    back as mojibake.
    Worse, the caller pattern-matches on a marker: when that marker was "!!" in
    a non-ASCII form, a mangled decode would have made the match silently never
    fire and the failure would have been swallowed.

    Comments are exempt: they are never emitted, and the file's explanatory
    prose is deliberately in Chinese.

    ★ This is a STATIC check on purpose. The Tcl tests below load the file with
    `-encoding utf-8`, which decodes CORRECTLY and therefore CANNOT catch this
    class of bug -- the test environment is kinder than a real Capture. This scan is
    what covers the gap.
    """
    global _pass, _fail
    bad = []
    # Read BYTES, not text: the question is literally "are there bytes above
    # 127", and decoding first would make this fail with a UnicodeDecodeError on
    # exactly the malformed file it is supposed to report on.
    with open(TCL, "rb") as fh:
        for lineno, raw in enumerate(fh.read().split(b"\n"), 1):
            line = raw.rstrip(b"\r")
            if line.lstrip().startswith(b"#"):
                continue
            if any(b > 127 for b in line):
                bad.append((lineno, line.strip()[:90].decode("utf-8", "replace")))
    if not bad:
        _pass += 1
        print("  ok   runtime strings are ASCII-only (codepage-safe)")
    else:
        _fail += 1
        print(f"  FAIL {len(bad)} non-comment line(s) carry non-ASCII "
              f"-- these will be MANGLED when Capture sources the file:")
        for lineno, text in bad[:10]:
            print(f"       line {lineno}: {text}")


def main() -> int:
    global _fail
    print("TEST: no non-ASCII outside comments")
    check_ascii_runtime_strings()
    print()

    tcl = tkinter.Tcl()
    # -encoding utf-8: the file carries Traditional Chinese comments, and a
    # system-codepage decode could mangle bytes into stray braces.
    tcl.eval(f'source -encoding utf-8 {{{TCL}}}')

    def farads(v: str) -> str:
        return tcl.eval(f'::ccbp::_parseFarads {{{v}}}')

    def fmt(f: str) -> str:
        return tcl.eval(f'::ccbp::_fmtFarads {f}')

    print("TEST: the file loads and declares a version")
    ver = tcl.eval('::ccbp::version')
    check("version is a positive integer", True, ver.isdigit() and int(ver) > 0)

    print("\nTEST: parsing values engineers actually type")
    check_close("0.01u", 1e-08, float(farads("0.01u")))
    check_close("0.22u", 2.2e-07, float(farads("0.22u")))
    check_close("4.7u", 4.7e-06, float(farads("4.7u")))
    check_close("100n", 1e-07, float(farads("100n")))
    check_close("10p", 1e-11, float(farads("10p")))
    check_close("1m", 0.001, float(farads("1m")))
    check("uppercase U == lowercase u", farads("0.22U"), farads("0.22u"))
    check("trailing spec text ignored",
          farads("0.22u"), farads("0.22U-10V"))
    check("4u7 == 4.7u", farads("4.7u"), farads("4u7"))
    check_close("10pF: F is the unit, p is the scale", 1e-11, float(farads("10pF")))
    check_close("bare number == farads", 5.0, float(farads("5")))

    print("\nTEST: unreadable values are REJECTED, never silently 0")
    check("empty", "", farads(""))
    check("letters only", "", farads("ABC"))
    check("unknown scale 10x", "", farads("10x"))

    print("\nTEST: unit scaling picks the largest prefix keeping value >= 1")
    check("1e-12 -> 1p", "1p", fmt("1e-12"))
    check("2.5e-11 -> 25p", "25p", fmt("2.5e-11"))
    check("1e-9 -> 1n", "1n", fmt("1e-9"))
    check("1.5e-9 -> 1.5n", "1.5n", fmt("1.5e-9"))
    check("1e-6 -> 1u", "1u", fmt("1e-6"))
    check("2.59e-4 -> 259u", "259u", fmt("2.59e-4"))
    check("1e-3 -> 1m", "1m", fmt("1e-3"))
    check("2.2e-3 -> 2.2m", "2.2m", fmt("2.2e-3"))
    check("1.0 -> 1F", "1F", fmt("1.0"))
    check("0 -> 0", "0", fmt("0"))

    print("\nTEST: p -> n -> u -> m carry, hand-checkable")
    # 1000 x 1n = 1u : carries a whole prefix step
    check("1000 x 1n = 1u", "1u", fmt("[expr {1000*1e-9}]"))
    # 1000 x 1u = 1m : carries again
    check("1000 x 1u = 1m", "1m", fmt("[expr {1000*1e-6}]"))
    # 2000 x 10n = 20u
    check("2000 x 10n = 20u", "20u", fmt("[expr {2000*1e-8}]"))
    # 500 x 2p = 1n
    check("500 x 2p = 1n", "1n", fmt("[expr {500*2e-12}]"))

    print("\nTEST: the worked example from the summary page")
    # 200 x 0.01u = 2u ; 100 x 0.22u = 22u ; 50 x 4.7u = 235u ; total 259u
    check("200 x 0.01u = 2u", "2u", fmt("[expr {200*1e-8}]"))
    check("100 x 0.22u = 22u", "22u", fmt("[expr {100*2.2e-7}]"))
    check("50 x 4.7u = 235u", "235u", fmt("[expr {50*4.7e-6}]"))
    check("net total = 259u", "259u", fmt("[expr {200*1e-8 + 100*2.2e-7 + 50*4.7e-6}]"))
    # second net from the same example: 120 x 0.1u + 30 x 10u = 12u + 300u
    check("second net total = 312u", "312u", fmt("[expr {120*1e-7 + 30*1e-5}]"))

    print(f"\nPASS={_pass} FAIL={_fail}")
    return 0 if _fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
