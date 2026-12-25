#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""產生 VB 測試用的對照資料（預期值一律由 Python 標準函式庫算出）。

  quote_vectors.tsv      urllib.parse.quote(s, safe="")
  unquote_vectors.tsv    urllib.parse.unquote(token, encoding="utf-8", errors="replace")
  cmdline_vectors.tsv    subprocess.list2cmdline(args)

每一行的欄位以 TAB 分隔、內容一律 base64(UTF-8)，行尾 CRLF。
在這個資料夾執行：python make_vectors.py
"""
import base64
import os
import subprocess
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "page-tool"))
sys.dont_write_bytecode = True
import orcad_page_tool as opt  # noqa: E402


def b64(s: str) -> str:
    return base64.b64encode(s.encode("utf-8")).decode("ascii")


def write(name, rows):
    with open(os.path.join(HERE, name), "wb") as f:
        for r in rows:
            f.write(("\t".join(r) + "\r\n").encode("ascii"))


QUOTE_INPUTS = [
    "", "a", "a b/ü~", "".join(chr(c) for c in range(32, 127)),
    "中文 頁名", "{}", "%", "\n", "\r\n\t", "\x00\x1f\x7f",
    "x" * 9000 + "中", "::pp::scan {^KEEP_[0-9]+.*} 1 {D:/x/a.DSN}",
    "Open {D:/設計 資料夾/測試 頁 T01.DSN}", "\U0001F600", "A-Z_a.z~0-9",
    opt.TCL_LIB,
]

UNQUOTE_INPUTS = [
    "", "abc", "a%20b", "%E4%B8%AD%E6%96%87", "%e4%b8%ad", "%C3", "%C3a",
    "%FF%FE", "%ED%A0%80", "%F0%9F%98", "%E4%B8x", "%C0%AF", "%F4%90%80%80",
    "%F0%9F%98%80", "x%0Ay", "%25", "A-Z_a.z~0-9",
]

CMDLINE_INPUTS = [
    [r"C:\x\pstswp.exe", "-pst", "-d", r"C:\tmp\a b\x.DSN", "-n", r"C:\out",
     "-c", r"C:\c.cfg", "-v", "3", "-l", "254", "-s", "", "-j", "PCB Footprint",
     "-hpath", "HPathForCollision"],
    ["C:\\dir with space\\"], ["C:\\"], ["D:\\"], ['a"b'], ['a\\"b'], ['a\\\\"b'],
    ["ab\\\\"], ["tab\there"], ["中文 路徑\\設計.DSN"], [""], ["", ""],
    ["a\\\\\\b"], ['"'], ["\\"], ["x y\\\\"], ["new\nline"], ["q \"x\" \\"],
    [r"C:\Program Files\Python\python.exe", r"D:\a b\fake_pstswp.py"],
]


def main():
    write("quote_vectors.tsv",
          [[b64(s), b64(urllib.parse.quote(s, safe=""))] for s in QUOTE_INPUTS])
    write("unquote_vectors.tsv",
          [[b64(t), b64(urllib.parse.unquote(t, encoding="utf-8", errors="replace"))]
           for t in UNQUOTE_INPUTS])
    write("cmdline_vectors.tsv",
          [[str(len(a)), b64(subprocess.list2cmdline(a))] + [b64(x) for x in a]
           for a in CMDLINE_INPUTS])
    print("ok")


if __name__ == "__main__":
    main()
