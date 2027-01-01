#!/usr/bin/env python3
"""appnote_convert.py - turn the app note PDF of your own Capture install into
the Markdown file that indexer.py, capture_doc and capture_guide read.

    python appnote_convert.py                  find the PDF, write docs/...md
    python appnote_convert.py --release 17.2   name the install
    python appnote_convert.py --pdf FILE       use this PDF

WHAT IT READS.  Every Capture install carries the app note at
tools\\capture\\tclscripts\\OrCAD_Capture_TclTk_Extensions.pdf.  The text is
extracted with `pdftotext`, which ships with Git for Windows; nothing else is
needed.

WHAT IT WRITES.  docs/OrCAD_Capture_TclTk_Script.md, which .gitignore keeps
out of version control.  The file holds Cadence's text: it is for use on this
machine and must not be committed or passed on.

WHY THE HEADINGS ARE CHECKED.  indexer.py finds the three appendices by their
heading lines and falls back to hard-coded line numbers, without a warning,
when a heading is missing.  A conversion that loses one would give a wrong
index that looks right.  So this tool takes the headings from the PDF's own
table of contents and requires each appendix heading exactly once and in order.
It also requires every page, by the page numbers printed in the PDF, and runs
the indexer's own parsers over the three appendices.  If any of these checks
fails, it writes nothing.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import indexer  # noqa: E402

PDF_REL = os.path.join("capture", "tclscripts",
                       "OrCAD_Capture_TclTk_Extensions.pdf")
# The same prefixes indexer.build() looks for, in document order.
APPENDICES = ("## 18 Appendix A", "## 19 Appendix B", "## 20 Appendix C")
PDFTOTEXT_TIMEOUT = 120
MAX_SPAN = 3
# Lines without an entry that end the table of contents.  Inside it there are
# at most two: a blank one, or the first half of a broken entry.
TOC_GAP = 4

PAGE_LINE = re.compile(r"Application Notes\s+Page (\d+)$")
# "3.2.1 Getting Started......25".  Some entries have no space after the number.
TOC_LINE = re.compile(r"^(\d{1,2}(?:\.\d+)*)\s*(\D.*?)\s*\.{3,}\s*(\d+)$")
# The first half of an entry that is broken over two lines: no dots yet.
TOC_START = re.compile(r"^\d{1,2}(?:\.\d+)*\s+[A-Z](?!.*\.{3,})")


class ConvertError(Exception):
    """A conversion that must not be written."""


def squeeze(text: str) -> str:
    """Compare headings without their spaces: the PDF drops some of them."""
    return re.sub(r"\s+", "", text)


def page_lines(text: str) -> tuple:
    """(the PDF's lines without the one that opens every page, page numbers)."""
    lines, pages = [], []
    for ln in text.replace("\f", "\n").splitlines():
        m = PAGE_LINE.search(ln.strip())
        if m:
            pages.append(int(m[1]))
        else:
            lines.append(ln.strip())
    return lines, pages


def read_toc(lines: list) -> tuple:
    """([(number, title, page)], index of the line after the last entry).

    A long entry is broken over two lines and only the second has the dots.
    The search stops at the end of the table, because a line with dots and a
    number in the running text is not an entry.
    """
    toc, end = [], 0
    for i, ln in enumerate(lines):
        if toc and i - end >= TOC_GAP:
            break
        m = TOC_LINE.match(ln)
        if not m and i and TOC_START.match(lines[i - 1]):
            m = TOC_LINE.match(f"{lines[i - 1]} {ln}")
        if m:
            toc.append((m[1], m[2], int(m[3])))
            end = i + 1
    return toc, end


def check_pages(pages: list, toc: list) -> None:
    """Refuse a text that lacks pages: the headings alone would not show it."""
    want = list(range(1, len(pages) + 1))
    if pages != want:
        at = next(n for n, (a, b) in enumerate(zip(pages, want), 1) if a != b)
        raise ConvertError(f"the page numbers are not continuous: page {at} "
                           f"is missing or out of place")
    last = max((page for _, _, page in toc), default=0)
    if len(pages) < last:
        raise ConvertError(f"the text ends at page {len(pages)}, but the "
                           f"table of contents goes up to page {last}")


def title_span(squeezed: list, i: int, number: str, want: str) -> int:
    """How many lines the heading `want` covers from line i on; 0 if none.

    A long title is broken over up to MAX_SPAN lines in the body.
    """
    span, got = 1, squeezed[i]
    # startswith(number): a continuation line alone never matches.
    if not got.startswith(number):
        return 0
    while (got != want and want.startswith(got) and span < MAX_SPAN
           and i + span < len(squeezed)):
        got += squeezed[i + span]
        span += 1
    return span if got == want else 0


def find_headings(lines: list, toc: list, start: int) -> tuple:
    """({line: (lines it covers, heading)}, [titles not found]).

    Entries are searched in order and each search starts after the last hit,
    so a title that also occurs in running text cannot pull a later heading
    forward.  For an appendix that is not enough: a second line that reads
    like its heading leaves no way to tell which one is real, and the wrong
    choice cuts Appendix A short.  That is refused here, because the Markdown
    would show only the one that was picked.
    """
    squeezed = [squeeze(ln) for ln in lines]
    found, missing, pos = {}, [], start
    for number, title, _ in toc:
        want = squeeze(number + title)
        if f"## {number} {title}".startswith(APPENDICES):
            hits = [i for i in range(start, len(lines))
                    if title_span(squeezed, i, number, want)]
            if len(hits) > 1:
                raise ConvertError(f"the heading {number + ' ' + title!r} "
                                   f"occurs {len(hits)} times in the PDF")
        for i in range(pos, len(lines)):
            span = title_span(squeezed, i, number, want)
            if span:
                level = "###" if "." in number else "##"
                found[i] = (span, f"{level} {number} {title}")
                pos = i + span
                break
        else:
            missing.append(f"{number} {title}")
    return found, missing


def to_markdown(text: str) -> tuple:
    """(markdown, [headings not found]) for the text of the whole PDF."""
    lines, pages = page_lines(text)
    toc, start = read_toc(lines)
    check_pages(pages, toc)
    found, missing = find_headings(lines, toc, start)
    out, i = [], 0
    while i < len(lines):
        if i in found:
            span, heading = found[i]
            out += ["", heading, ""]
            i += span
        else:
            # A body line that starts with '#' (a Tcl comment) must not be
            # read as a heading.
            out.append(" " + lines[i] if lines[i].startswith("#") else lines[i])
            i += 1
    return "\n".join(out) + "\n", missing


def check(markdown: str) -> int:
    """Number of user actions in Appendix A, or ConvertError."""
    lines = markdown.splitlines()
    at = []
    for head in APPENDICES:
        hits = [n for n, ln in enumerate(lines) if ln.startswith(head)]
        if len(hits) != 1:
            raise ConvertError(f"heading {head!r} occurs {len(hits)} times, "
                               "expected once")
        at += hits
    if at != sorted(at):
        raise ConvertError("the appendix headings are out of order")
    count = len(indexer.parse_appendix_a(lines, at[0], at[1]))
    if not count:
        raise ConvertError("no user action was found in Appendix A")
    for name, start, end in (("B", at[1], at[2]), ("C", at[2], len(lines))):
        classes: dict = {}
        indexer.parse_class_blocks(lines, start, end, name, classes, {})
        if not classes:
            raise ConvertError(f"no class was found in Appendix {name}")
    return count


def find_pdftotext(explicit: str = "") -> str:
    """Path of pdftotext: as given, on PATH, or inside Git for Windows."""
    if explicit:
        if os.path.isfile(explicit):
            return explicit
        raise ConvertError(f"no such file: {explicit}")
    hit = shutil.which("pdftotext")
    if hit:
        return hit
    roots = []
    git = shutil.which("git")
    if git:                                   # <Git>\cmd\git.exe
        roots.append(os.path.dirname(os.path.dirname(git)))
    for var in ("ProgramW6432", "ProgramFiles"):
        if os.environ.get(var):
            roots.append(os.path.join(os.environ[var], "Git"))
    for root in roots:
        path = os.path.join(root, "mingw64", "bin", "pdftotext.exe")
        if os.path.isfile(path):
            return path
    raise ConvertError("pdftotext was not found. It ships with Git for Windows "
                       "(mingw64\\bin\\pdftotext.exe); otherwise install it "
                       "and give its path with --pdftotext")


def digest(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def pick_pdf(candidates: list, want_release: str = "") -> tuple:
    """(path, why) from [(release, path)].

    Several installs normally carry the same file, and then it does not matter
    which one is read.  Only different files need a choice, and that choice is
    the user's.
    """
    found = candidates
    if want_release:
        candidates = [c for c in candidates if c[0] == want_release]
    if not candidates:
        what = f" for release {want_release}" if want_release else ""
        have = ", ".join(rel or "?" for rel, _ in found) or "none"
        raise ConvertError(f"no app note PDF was found{what} (installs with "
                           f"one: {have}). Name the file with --pdf")
    if len({digest(path) for _, path in candidates}) > 1:
        where = "".join(f"\n  {rel or '?':>6}  {path}"
                        for rel, path in candidates)
        how = "--pdf" if want_release else "--release or --pdf"
        raise ConvertError(f"the installs carry different app notes:{where}\n"
                           f"Choose one with {how}")
    rel, path = candidates[0]
    have = ", ".join(rel or "?" for rel, _ in candidates)
    same = f", same file in {have}" if len(candidates) > 1 else ""
    return path, f"release {rel or 'unknown'}{same}"


def installs() -> list:
    """[(release, root)] of every Capture install, newest first.

    Not indexer.find_bin_dirs(): that one also wants the modules an index is
    built from, and the PDF can be read without them.
    """
    return [(inst["release"], inst["root"])
            for inst in indexer.capture_host.find_installs()
            if not indexer._is_old_tree(inst["root"])]


def installed_pdfs() -> list:
    found = [(rel, os.path.join(root, "tools", PDF_REL))
             for rel, root in installs()]
    return [(rel, path) for rel, path in found if os.path.isfile(path)]


def guarded_dirs(pdf: str) -> list:
    """Where nothing may be written: every install, and the PDF's own."""
    guards = [r"C:\Cadence"]
    guards += [inst["root"] for inst in indexer.capture_host.find_installs()]
    tail = os.path.normcase(os.path.join(os.sep + "tools", PDF_REL))
    for path in (pdf, os.path.realpath(pdf)):
        if os.path.normcase(path).endswith(tail):
            guards.append(path[:-len(tail)])
    return guards


def is_inside(guard: str, target: str) -> bool:
    """Is `target` in `guard`, also through a junction or another spelling?

    The comparison of the names alone misses \\\\?\\C:\\..., a share of the same
    disk, and a junction.  So every existing folder above the target is also
    compared with the guard as a folder on disk.
    """
    real = os.path.realpath(target)
    if (indexer._guard_contains(guard, target)
            or indexer._guard_contains(guard, real)):
        return True
    for path in (target, real):
        while True:
            parent = os.path.dirname(path)
            if parent == path:
                break
            path = parent
            try:
                if os.path.samefile(path, guard):
                    return True
            except OSError:          # one of the two does not exist
                continue
    return False


def extract(pdftotext: str, pdf: str) -> str:
    """The PDF's text.  -raw keeps each signature in reading order."""
    try:
        run = subprocess.run([pdftotext, "-raw", "-enc", "UTF-8", pdf, "-"],
                             stdin=subprocess.DEVNULL, capture_output=True,
                             timeout=PDFTOTEXT_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ConvertError(f"pdftotext did not finish: {exc}") from exc
    if run.returncode:
        detail = run.stderr.decode("utf-8", "replace").strip()
        raise ConvertError(f"pdftotext exited with code {run.returncode}: "
                           f"{detail}")
    if run.stderr.strip():
        print("pdftotext reported: "
              + run.stderr.decode("utf-8", "replace").strip(), file=sys.stderr)
    try:
        return run.stdout.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ConvertError(f"pdftotext did not return UTF-8: {exc}") from exc


def write(path: str, markdown: str, replace: bool) -> None:
    """Write through a temporary file, so a failure leaves no half a file."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    handle, tmp = tempfile.mkstemp(prefix="appnote_", suffix=".tmp", dir=folder)
    try:
        with open(handle, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(markdown)
        if replace:
            os.replace(tmp, path)
        elif os.name == "nt":
            os.rename(tmp, path)              # fails when `path` exists
        else:
            os.link(tmp, path)                # fails when `path` exists
    finally:
        # Gone already after a rename.  A file that cannot be removed is no
        # reason to report the finished one as not written.
        with contextlib.suppress(OSError):
            os.remove(tmp)


def next_step(out: str, release: str) -> str:
    """What to run now.  indexer.py wants a release when it finds several."""
    if os.path.normcase(out) != os.path.normcase(os.path.abspath(
            indexer.APPNOTE)):
        return f"the lookup tools do not read this file, only {indexer.APPNOTE}"
    have = [rel for rel, _ in installs() if rel]
    command = "python indexer.py --stats"
    if release:
        command += f" --release {release}"
    elif len(have) > 1:
        command += f" --release <one of {', '.join(have)}>"
    return f"{command}, then restart the MCP server"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Convert the app note PDF of your Capture install into the "
                    "Markdown file that the lookup tools read.")
    source = ap.add_mutually_exclusive_group()
    source.add_argument("--release", default="",
                        help='name the install by release ("17.2")')
    source.add_argument("--pdf", default="", help="read this PDF")
    ap.add_argument("--pdftotext", default="", help="use this pdftotext")
    ap.add_argument("--out", default=indexer.APPNOTE,
                    help="write here instead (the tools only read the default)")
    ap.add_argument("--force", action="store_true",
                    help="replace an existing file")
    args = ap.parse_args(argv)

    out = os.path.abspath(args.out)
    if os.path.exists(out) and not args.force:
        ap.error(f"{out} exists; use --force to replace it")
    try:
        if args.pdf:
            pdf, why = os.path.abspath(args.pdf), "--pdf, as given"
            if not os.path.isfile(pdf):
                raise ConvertError(f"no such file: {pdf}")
        else:
            pdf, why = pick_pdf(installed_pdfs(), args.release.strip())
        if os.path.exists(out) and os.path.samefile(out, pdf):
            raise ConvertError("--out names the PDF itself")
        for guard in guarded_dirs(pdf):
            # args.out as given, too: on a POSIX host abspath() turns a
            # drive-lettered path into a file name in the current folder.
            if is_inside(guard, out) or is_inside(guard, args.out):
                raise ConvertError(f"refusing to write inside {guard}")
        markdown, missing = to_markdown(
            extract(find_pdftotext(args.pdftotext), pdf))
        count = check(markdown)
        write(out, markdown, args.force)
    except (ConvertError, OSError) as exc:
        print(f"nothing was written: {exc}", file=sys.stderr)
        return 1

    print(f"read    {pdf}  ({why})")
    print(f"wrote   {out}  ({count} user actions in Appendix A)")
    if missing:
        print(f"note    {len(missing)} chapter headings were not found; "
              "capture_guide shows their text under the preceding heading:")
        for title in missing:
            print(f"        {title}")
    print(f"next    {next_step(out, args.release.strip())}")
    print("This file holds Cadence's text. Keep it on this machine.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
