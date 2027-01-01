#!/usr/bin/env python3
"""appnote_convert_test.py - offline checks for appnote_convert.py.

The app note belongs to Cadence and is not in this repo, so everything here
runs on a small made-up document with the same shape: a table of contents with
dots, a page line on every page, titles broken over several lines, and titles
whose number runs into the first word.  No PDF is read and no program is
started.

WHAT THIS CANNOT PROVE: that `pdftotext` turns the real PDF into that shape.
appnote_convert.py checks its own result first and writes nothing if a check
fails.

    python mock/appnote_convert_test.py
"""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import appnote_convert as C  # noqa: E402
import indexer  # noqa: E402

fails: list[str] = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}"
          + (f"   {detail}" if detail and not cond else ""))
    if not cond:
        fails.append(name)


def refused(fn, *args, **kw):
    """The ConvertError text, or "" when nothing was refused."""
    try:
        fn(*args, **kw)
    except C.ConvertError as exc:
        return str(exc)
    return ""


DOC = """Demo Extensions - Application Notes Page 1
Contents
1 First Steps........................2
1.1 Reading the Demo Title.........2
2 A Title That Is Long Enough to Be
Broken Somewhere in the Middle........3
2.1 Short Part..........3
18 Appendix A: Demo Commands List ....4
19 Appendix B: Demo Classes List.....5
20 Appendix C: Demo Extras List .....6
\fDemo Extensions - Application Notes Page 2
1 First Steps
See 2.1 Short Part for the rest, or the section
2.1 Short Part
1.1Reading the Demo Title
# a Tcl comment, not a heading
\fDemo Extensions - Application Notes Page 3
2 A Title That Is
Long Enough to Be Broken
Somewhere in the Middle
2.1 Short Part
text
\fDemo Extensions - Application Notes Page 4
18 Appendix A: Demo Commands List
DemoPlace(x, y)
Parameters:
x: double
y: double
DemoAll()
\fDemo Extensions - Application Notes Page 5
19 Appendix B: Demo Classes List
START class DemoPage(DemoBase):
GetName(name)
Parameters:
name: CString &
END class DemoPage
\fDemo Extensions - Application Notes Page 6
20 Appendix C: Demo Extras List
START class DemoBom(CObject):
Count()
END class DemoBom
"""

print("\nTEST 1: headings, page lines and comments")
md, missing = C.to_markdown(DOC)
L = md.splitlines()
heads = [ln for ln in L if ln.startswith("#")]
check("every entry of the table of contents becomes one heading", heads == [
    "## 1 First Steps",
    "### 1.1 Reading the Demo Title",
    "## 2 A Title That Is Long Enough to Be Broken Somewhere in the Middle",
    "### 2.1 Short Part",
    "## 18 Appendix A: Demo Commands List",
    "## 19 Appendix B: Demo Classes List",
    "## 20 Appendix C: Demo Extras List"], repr(heads))
check("no heading is reported missing", missing == [], repr(missing))
check("the line that opens every page is gone",
      "Application Notes" not in md)
check("a title inside running text stays text",
      "See 2.1 Short Part for the rest, or the section" in L
      and L.count("2.1 Short Part") == 1)
check("a Tcl comment cannot be read as a heading",
      " # a Tcl comment, not a heading" in L)
check("the broken title leaves no second half behind",
      "Somewhere in the Middle" not in L)
check("the text between the headings is kept", "text" in L)
late = C.to_markdown(DOC.replace("\ntext\n", "\n3 Example......9\ntext\n"))
check("a line with dots in the running text is not an entry of the table",
      late[1] == [] and [ln for ln in late[0].splitlines()
                         if ln.startswith("#")] == heads, repr(late[1]))

print("\nTEST 2: the result is what indexer.py reads")
check("check() counts the user actions of Appendix A", C.check(md) == 2)
a0 = indexer.find_line(L, "## 18 Appendix A", -1)
b0 = indexer.find_line(L, "## 19 Appendix B", -1)
acts = indexer.parse_appendix_a(L, a0, b0)
check("the indexer finds both commands with their arguments",
      {k: v["overloads"][0]["args"] for k, v in acts.items()}
      == {"DemoPlace": ["x", "y"], "DemoAll": []}, repr(acts))

print("\nTEST 3: a bad conversion is refused")
PAGE3 = DOC[DOC.index("\f", DOC.index("Page 2")):DOC.index("\f", DOC.index("Page 3"))]
START_B, START_C = DOC.index("START class DemoPage"), DOC.index("START class DemoBom")
for what, why, text in (
        ("an appendix heading that is missing", "occurs 0 times",
         DOC.replace("\n19 Appendix B: Demo Classes List\n", "\n")),
        ("an appendix heading that occurs twice", "occurs 2 times",
         md + "## 19 Appendix B: again\n"),
        ("appendices out of order", "out of order",
         "## 19 Appendix B\n## 18 Appendix A\nDemoAll()\n## 20 Appendix C\n"),
        ("an Appendix B without classes", "no class was found in Appendix B",
         DOC[:START_B] + DOC[DOC.index("\f", START_B):]),
        ("an Appendix C without classes", "no class was found in Appendix C",
         DOC[:START_C]),
        ("an Appendix A without commands", "no user action",
         "## 18 Appendix A\n## 19 Appendix B\n## 20 Appendix C\n"),
        ("an empty document", "occurs 0 times", "")):
    got = refused(C.check, text if text.startswith("##") or "\n## " in text
                  else C.to_markdown(text)[0])
    check(f"refused, with the reason: {what}", why in got, repr(got))
for what, why, text in (
        ("a page that is missing", "page 3 is missing", DOC.replace(PAGE3, "")),
        ("pages in the wrong order", "page 2 is missing or out of place",
         DOC.replace("Notes Page 2", "Notes Page 9")),
        ("a text that ends before the last page of the table",
         "ends at page 4", DOC[:DOC.index("\f", DOC.index("Page 4"))])):
    got = refused(C.to_markdown, text)
    check(f"refused, with the reason: {what}", why in got, repr(got))
# The same fault in the PDF text.  The Markdown shows only the heading that was
# picked, so check() alone would count one and accept a shortened Appendix A.
for title in ("18 Appendix A: Demo Commands List",
              "19 Appendix B: Demo Classes List",
              "20 Appendix C: Demo Extras List"):
    for where, at in (("before", "DemoAll()\n"), ("after", "")):
        text = (DOC.replace(at, f"{title}\n{at}") if at
                else DOC + title + "\n")
        got = refused(C.to_markdown, text)
        check(f"refused: a second {title[:13]!r} line {where} the real end",
              "occurs 2 times" in got, repr(got))
check("a chapter that is not found is reported, not dropped in silence",
      C.to_markdown(DOC.replace("\n2.1 Short Part\n", "\n"))[1]
      == ["2.1 Short Part"])

print("\nTEST 4: which PDF")
tmp = tempfile.mkdtemp(prefix="appnote_convert_test_")
try:
    def put(name, data):
        path = os.path.join(tmp, name)
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    a, b, c = put("a.pdf", b"one"), put("b.pdf", b"one"), put("c.pdf", b"two")
    check("same file in two installs: the first one is used",
          C.pick_pdf([("25.1", a), ("17.2", b)])[0] == a)
    got = refused(C.pick_pdf, [("25.1", a), ("17.2", c)])
    check("different files: refused until one is named, with their paths",
          "--release" in got and a in got and c in got, repr(got))
    got = refused(C.pick_pdf, [("17.2", a), ("17.2", c)], "17.2")
    check("two installs of one release: --pdf is the way out, not --release",
          "--pdf" in got and "--release" not in got, repr(got))
    check("the other releases are not claimed to carry the same file",
          "25.1" not in C.pick_pdf([("25.1", c), ("17.2", a), ("17.2", b)],
                                   "17.2")[1])
    check("--release picks that install",
          C.pick_pdf([("25.1", a), ("17.2", c)], "17.2")[0] == c)
    check("a release that is not installed is refused",
          "17.4" in refused(C.pick_pdf, [("25.1", a)], "17.4"))
    check("no install at all is refused", refused(C.pick_pdf, []) != "")

    def fake_install(name, data=b"one", release="17.2"):
        root = os.path.join(tmp, name)
        path = os.path.join(root, "tools", C.PDF_REL)
        os.makedirs(os.path.dirname(path))
        with open(path, "wb") as fh:
            fh.write(data)
        return {"root": root, "release": release}

    host = indexer.capture_host
    real_installs = host.find_installs
    fakes = [fake_install("SPB_25.1", release="25.1"),
             fake_install("SPB_17.2"), fake_install("SPB_17.2_old")]
    try:
        host.find_installs = lambda: fakes
        check("the PDF of every install is found without the indexer's "
              "modules, and an _old copy is skipped",
              C.installed_pdfs() == [
                  (i["release"], os.path.join(i["root"], "tools", C.PDF_REL))
                  for i in fakes[:2]], repr(C.installed_pdfs()))
        check("no install is a place to write to",
              all(C.is_inside(g, os.path.join(i["root"], "doc", "n.md"))
                  for i in fakes for g in [i["root"]]
                  if g in C.guarded_dirs(a))
              and {i["root"] for i in fakes} <= set(C.guarded_dirs(a)))
        check("several installs: the next command asks for the release",
              "--release <one of 25.1, 17.2>"
              in C.next_step(indexer.APPNOTE, ""))
        check("...and uses the one that was named",
              "--stats --release 17.2," in C.next_step(indexer.APPNOTE, "17.2"))
        host.find_installs = lambda: fakes[:1]
        check("one install: no release is asked for",
              "python indexer.py --stats," in C.next_step(indexer.APPNOTE, ""))
        check("a file elsewhere: the tools do not read it",
              "do not read this file" in C.next_step(a, ""))
    finally:
        host.find_installs = real_installs

    print("\nTEST 5: what is written, and when nothing is")
    real_extract, real_find = C.extract, C.find_pdftotext
    C.find_pdftotext = lambda explicit="": "pdftotext"
    state = {"text": DOC}
    C.extract = lambda tool, pdf: state["text"]

    def run(*argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = C.main(list(argv))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue() + err.getvalue()

    try:
        dst = os.path.join(tmp, "new", "note.md")
        rc, text = run("--pdf", a, "--out", dst)
        check("a good conversion is written", rc == 0 and os.path.isfile(dst),
              text)
        check("the summary says that the file must stay on this machine",
              "Keep it on this machine" in text)
        with open(dst, "w", encoding="utf-8") as fh:
            fh.write("mine")
        rc, text = run("--pdf", a, "--out", dst)
        with open(dst, encoding="utf-8") as fh:
            kept = fh.read()
        check("an existing file is not replaced without --force",
              rc == 2 and kept == "mine" and "--force" in text, text)
        state["text"] = "no table of contents"
        rc, text = run("--pdf", a, "--out", dst, "--force")
        with open(dst, encoding="utf-8") as fh:
            kept = fh.read()
        check("a failed conversion leaves the existing file alone",
              rc == 1 and kept == "mine" and "nothing was written" in text,
              text)
        state["text"] = DOC
        rc, text = run("--pdf", a, "--out", dst, "--force")
        with open(dst, encoding="utf-8") as fh:
            kept = fh.read()
        check("--force replaces it", rc == 0 and kept == md, text)
        # write() is replaced so that a broken guard cannot create a file there.
        calls, real_write = [], C.write
        C.write = lambda path, *rest: calls.append(path)
        inst = os.path.join(tmp, "inst")
        pdf = os.path.join(inst, "tools", C.PDF_REL)
        os.makedirs(os.path.dirname(pdf))
        shutil.copy(a, pdf)
        real_pdfs, C.installed_pdfs = C.installed_pdfs, lambda: [("17.2", pdf)]
        try:
            dest = os.path.join("doc", "note.md")
            link = os.path.join(tmp, "link")
            pdfs = os.path.join(tmp, "pdfs")
            cases = [
                ("C:\\Cadence", ["--pdf", a, "--out",
                                 r"C:\Cadence\demo\note.md"]),
                ("the install the PDF came from",
                 ["--out", os.path.join(inst, dest)]),
                ("the install of a PDF named with --pdf",
                 ["--pdf", pdf, "--out", os.path.join(inst, dest)])]
            if sys.platform == "win32":
                import _winapi
                _winapi.CreateJunction(inst, link)
                _winapi.CreateJunction(os.path.dirname(pdf), pdfs)
                cases += [
                    ("the install, spelled \\\\?\\",
                     ["--out", "\\\\?\\" + os.path.join(inst, dest)]),
                    ("the install, through a junction",
                     ["--out", os.path.join(link, dest)]),
                    ("the install, with the PDF named through a junction",
                     ["--pdf", os.path.join(pdfs, os.path.basename(pdf)),
                      "--out", os.path.join(inst, dest)])]
            for what, argv in cases:
                rc, text = run(*argv)
                check(f"nothing is written inside {what}",
                      rc == 1 and not calls
                      and "refusing to write inside" in text, text)
            rc, text = run("--out", os.path.join(tmp, "ok.md"))
            check("an install found by the probe is converted",
                  rc == 0 and len(calls) == 1 and "release 17.2" in text, text)
        finally:
            C.write, C.installed_pdfs = real_write, real_pdfs
            for junction in (link, pdfs):
                if os.path.isdir(junction):
                    os.rmdir(junction)    # the junction only, not its target
        check("the folder behind the junctions is untouched",
              os.path.isfile(pdf))
        late = put("late.md", b"mine")
        try:
            C.write(late, md, False)
            stopped = False
        except FileExistsError:
            stopped = True
        with open(late, encoding="utf-8") as fh:
            check("a file that appears after the check is not replaced either",
                  stopped and fh.read() == "mine")
        check("no temporary file is left",
              not [f for _, _, fs in os.walk(tmp) for f in fs
                   if f.endswith(".tmp")])
        same = put("same.pdf", b"the PDF")
        rc, text = run("--pdf", same, "--out", same, "--force")
        with open(same, "rb") as fh:
            kept = fh.read()
        check("the PDF itself is never replaced, not even with --force",
              rc == 1 and kept == b"the PDF", text)
        rc, text = run("--pdf", a, "--release", "17.2", "--out",
                       os.path.join(tmp, "both.md"))
        check("--pdf and --release together are refused", rc == 2, text)
        host.find_installs = lambda: []
        try:
            rc, text = run("--out", os.path.join(tmp, "no.md"))
        finally:
            host.find_installs = real_installs
        check("no install at all: nothing is written and --pdf is named",
              rc == 1 and "nothing was written" in text and "--pdf" in text,
              text)
        rc, text = run("--pdf", os.path.join(tmp, "none.pdf"),
                       "--out", os.path.join(tmp, "none.md"))
        check("a PDF that does not exist is refused", rc == 1, text)
    finally:
        C.extract, C.find_pdftotext = real_extract, real_find

    def boom(*args):
        raise OSError("disk full")

    folder = os.path.join(tmp, "w")
    os.mkdir(folder)
    bystander = os.path.join(folder, f"n.md.{os.getpid()}.tmp")
    with open(bystander, "w", encoding="utf-8") as fh:
        fh.write("mine")
    step = "rename" if os.name == "nt" else "link"
    real_step, real_remove = getattr(os, step), os.remove
    try:
        setattr(os, step, boom)
        try:
            C.write(os.path.join(folder, "n.md"), md, False)
            failed = False
        except OSError:
            failed = True
    finally:
        setattr(os, step, real_step)
    check("a write that fails leaves nothing behind and touches no other file",
          failed and os.listdir(folder) == [os.path.basename(bystander)],
          repr(os.listdir(folder)))
    try:
        os.remove = boom
        C.write(os.path.join(folder, "n.md"), md, False)
        done = os.path.isfile(os.path.join(folder, "n.md"))
    except OSError:
        done = False
    finally:
        os.remove = real_remove
    check("a temporary file that cannot be removed does not turn a finished "
          "write into a failure", done)

    print("\nTEST 6: pdftotext")
    check("a wrong --pdftotext is refused",
          refused(C.find_pdftotext, os.path.join(tmp, "nope.exe")) != "")
    check("a --pdftotext that exists is used as given",
          C.find_pdftotext(a) == a)
    check("a program that cannot be started is reported",
          refused(C.extract, a, b) != "")

    class Ran:
        def __init__(self, code=0, out=b"", err=b""):
            self.returncode, self.stdout, self.stderr = code, out, err

    def with_run(result):
        real = C.subprocess.run

        def fake(*args, **kw):
            if isinstance(result, BaseException):
                raise result
            return result
        C.subprocess.run = fake
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                return C.extract("x", "y"), err.getvalue()
        except C.ConvertError as exc:
            return None, str(exc)
        finally:
            C.subprocess.run = real

    check("a program that ends with an error code is refused, with its text",
          with_run(Ran(3, b"half", b"damaged")) ==
          (None, "pdftotext exited with code 3: damaged"))
    check("a program that does not finish is refused",
          "did not finish" in with_run(
              C.subprocess.TimeoutExpired("pdftotext", 1))[1])
    check("text that is not UTF-8 is refused",
          "did not return UTF-8" in with_run(Ran(0, b"ok \xff"))[1])
    check("a warning of a run that succeeds is shown",
          with_run(Ran(0, b"ok", b"odd font"))
          == ("ok", "pdftotext reported: odd font\n"))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
if fails:
    print(f"{len(fails)} FAILED: {fails}")
    sys.exit(1)
print("all offline checks passed")
