#!/usr/bin/env python3
"""modules_test.py - the modules/ tree is the runtime source of truth, so this
suite has to hold two things at once.

1. THE FORMAT CANNOT LIE.  A module that will not parse, or a tool whose
   `## Schema` is not valid JSON, must FAIL LOUDLY.  A server that quietly
   swaps a broken schema for {} advertises a tool that accepts anything and
   rejects nothing -- the same defect class as a truncated table stamped `ok`.

2. NO DRIFT.  A `view` module claims to be the source of truth for that view's
   field list.  If capbridge_lib.tcl gains a column and the module does not,
   the module is now lying with authority.  That is worse than having no
   module, so it is a test failure.

    python mock/modules_test.py
"""

from __future__ import annotations

import contextlib
import csv
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
# CAPBRIDGE_MODULES points the suite at a COPY, mirroring CAPBRIDGE_LIB and
# CAPBRIDGE_MCP_SERVER elsewhere here and for the same reason: a
# test that has never been shown to FAIL against a damaged tree has not been
# shown to test anything. Mutate a copy, point this at it, watch it go red.
MODULES = os.environ.get("CAPBRIDGE_MODULES") or os.path.join(ROOT, "modules")
sys.path.insert(0, ROOT)

import modules_io as mio  # noqa: E402

PASS = FAIL = 0


def check(what: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {what}")
    else:
        FAIL += 1
        print(f"  [FAIL] {what}" + (f"\n         {detail}" if detail else ""))


def load_py(name: str, path: str):
    """Import a .py file BY PATH, under a module name of the caller's choosing."""
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    return m


print("TEST 1: every module parses, and the tree is well formed")
mods = mio.load_dir(MODULES)
check(f"modules found ({len(mods)})", len(mods) >= 30, str(len(mods)))
check("every module has an id", all(m["meta"].get("id") for m in mods))
check("every module has a kind", all(m["meta"].get("kind") for m in mods))
check("every module has a one-line summary",
      all(m["meta"].get("summary") for m in mods),
      str([m["meta"].get("id") for m in mods if not m["meta"].get("summary")]))
ids = [(m["meta"]["kind"], m["meta"]["id"]) for m in mods]
check("kind+id is unique", len(ids) == len(set(ids)),
      str([i for i in ids if ids.count(i) > 1]))
check("no summary contains a tab or newline",
      all("\t" not in m["meta"]["summary"] and "\n" not in m["meta"]["summary"]
          for m in mods))

print("\nTEST 2: a broken module FAILS LOUDLY, it is never quietly replaced")
for label, text in [
    ("no front matter", "## Description\nhi\n"),
    ("front matter never closed", "---\nid: x\n\n## Description\nhi\n"),
    ("front-matter line with no colon", "---\nid: x\nbroken line\n---\n"),
]:
    try:
        mio.parse(text, label)
        check(f"rejects: {label}", False, "parsed without error")
    except mio.ModuleError:
        check(f"rejects: {label}", True)
for label, sch in [("not JSON", "{nope"), ("not an object", '"a string"'),
                   ("wrong type", '{"type": "array"}')]:
    fake = {"path": f"<{label}>", "sections": {"schema": sch}}
    try:
        mio.schema_of(fake)
        check(f"rejects schema: {label}", False, "accepted")
    except mio.ModuleError:
        check(f"rejects schema: {label}", True)
try:
    mio.schema_of({"path": "<none>", "sections": {}})
    check("rejects a tool module with no Schema section", False)
except mio.ModuleError:
    check("rejects a tool module with no Schema section", True)
try:
    mio.render({"id": "x", "title": "two\nlines"}, [])
    check("rejects a newline in front matter", False)
except mio.ModuleError:
    check("rejects a newline in front matter", True)

print("\nTEST 3: NO DRIFT - view modules match capbridge_lib.tcl")
lib = open(os.path.join(ROOT, "capbridge_lib.tcl"), encoding="utf-8").read()
real = {k: " ".join(v.split()) for k, v in
        re.findall(r"proc ::ccbx::(\w+) \{\} \{\s*\n\s*::ccbx::run \{([^}]*)\}", lib)}
view_mods = {m["meta"]["id"]: m for m in mods if m["meta"]["kind"] == "view"}
check("a module exists for every ::ccbx::run view",
      set(real) <= set(view_mods),
      f"missing modules for: {sorted(set(real) - set(view_mods))}")
drift = [v for v, cols in real.items()
         if view_mods.get(v) and view_mods[v]["sections"].get("fields") != cols]
check("no view module's field list has drifted", not drift,
      str([(v, real[v], view_mods[v]['sections'].get('fields')) for v in drift[:3]]))

print("\nTEST 4: the catalog is a real TSV and agrees with the tree")
tsv = os.path.join(MODULES, "catalog.tsv")
check("catalog.tsv exists", os.path.exists(tsv))
with open(tsv, encoding="utf-8", newline="") as fh:
    rows = list(csv.reader(fh, delimiter="\t"))
check("header is the documented column set", rows[0] == mio.__dict__ and False
      or rows[0] == ["id", "kind", "path", "title", "summary", "tags",
                     "sections", "bytes"], str(rows[0]))
check("one row per module (plus header)", len(rows) - 1 == len(mods),
      f"{len(rows)-1} rows vs {len(mods)} modules")
check("every row has exactly 8 cells",
      all(len(r) == 8 for r in rows[1:]),
      str([r for r in rows[1:] if len(r) != 8][:2]))
missing = [r[2] for r in rows[1:] if not os.path.exists(os.path.join(MODULES, r[2]))]
check("every catalog path resolves to a file", not missing, str(missing[:5]))
check("catalog does not index itself",
      not any(r[2].endswith("index.md") for r in rows[1:]))
idx = os.path.join(MODULES, "index.md")
check("index.md exists", os.path.exists(idx))
itext = open(idx, encoding="utf-8").read()
check("index links every module",
      all(os.path.relpath(m["path"], MODULES).replace("\\", "/") in itext
          for m in mods),
      str([os.path.relpath(m["path"], MODULES).replace("\\", "/") for m in mods
           if os.path.relpath(m["path"], MODULES).replace("\\", "/") not in itext][:4]))

print("\nTEST 5: vendor modules are marked unverified, and the wrong doc set is absent")
# modules/vendor/ is local material: modules_build.py converts it from the
# user's own Cadence install, and it does not ship (see README, install step 5).
# Without it there is nothing to check, so the vendor checks are SKIPPED with
# the reason printed rather than failed. The scap_tcl check below needs no
# vendor tree and always runs.
vend = [m for m in mods if m["meta"]["kind"] == "vendor"]
if os.path.isdir(os.path.join(MODULES, "vendor")):
    check(f"vendor modules present ({len(vend)})", len(vend) >= 1)
    check("every vendor module carries a Provenance section",
          all("provenance" in m["sections"] for m in vend))
    check("every vendor module says it is unverified",
          all("unverified" in m["meta"].get("tags", "").lower() for m in vend))
    blob = "\n".join(str(m["sections"]) for m in vend)
    for name in ["DboTclHelper_sMakeCString", "DboSession"]:
        check(f"vendor content really carries OrCAD API text ({name})", name in blob)
else:
    print(f"  [SKIP] vendor checks: {os.path.join(MODULES, 'vendor')} is absent "
          f"(local Cadence material, not shipped; see README, install step 5)")
# scap_tcl_commands is Allegro System Capture, a DIFFERENT product: probed live
# 2026-08-03, only one of its several hundred command names existed in a 17.2
# install, and
# that one was Tk's `grid`.  Importing it would add hundreds of pages of
# plausible, wrong API.
check("the Allegro System Capture doc set was NOT imported",
      not any("scap_tcl" in m["meta"]["id"] for m in mods))

print("\nTEST 6: the editorial ORDER is explicit")
# Both lists are hand-ordered: the cookbook teaches session -> inspect -> the
# rest, and the tool list leads with the two the model reaches for first.
# Sorting the directory alphabetically would silently throw that away, so the
# order lives in each module's `order:` front matter and is asserted here.
live_cb = load_py("cb_live", os.path.join(ROOT, "cookbook.py"))
live_srv = load_py("srv_live", os.path.join(ROOT, "mcp_server.py"))
check("every ordered module carries an explicit order:",
      all("order" in m["meta"] for m in mods
          if m["meta"]["kind"] in ("cookbook", "tool")),
      str([m["meta"]["id"] for m in mods
           if m["meta"]["kind"] in ("cookbook", "tool") and "order" not in m["meta"]]))
# And the live server must still agree with its handlers after all of this.
check("live TOOLS still matches HANDLERS",
      {t["name"] for t in live_srv.TOOLS} == set(live_srv.HANDLERS))

print("\nTEST 7: the version string in shipping text matches the shipping library")
# This defect has shipped TWICE: capbridge_lib.tcl returned /3 while
# every user-facing file still said /2, then /4 while they still said /3.  The
# second time that string was the abort criterion of the first health check on
# a live session, so a reader following the documentation would have stopped a
# healthy bring-up.  Prose cannot be relied on to be re-read; an assertion can.
#
# Scope is the text a human or a model FOLLOWS: the README, the pages under
# guide/, the cookbook entry point and the runtime modules.  vendor/ is excluded deliberately: it is
# Cadence's own text, which this project does not get to edit.  Only the fully
# qualified `capbridge_lib/N` is scanned, because that is the form a reader
# compares against the lib_version row; a bare `/3` in a sentence about history
# is not a claim about what is running.
lib_src = open(os.path.join(ROOT, "capbridge_lib.tcl"),
               encoding="utf-8", errors="replace").read()
vm = re.search(r'proc\s+::ccbx::version\s*\{\s*\}\s*\{\s*return\s+"([^"]+)"',
               lib_src)
check("::ccbx::version is readable out of capbridge_lib.tcl", bool(vm),
      "the proc did not match -- fix this regex before trusting the check below")
shipping = vm.group(1) if vm else ""
targets = [os.path.join(ROOT, "README.md"), os.path.join(ROOT, "cookbook.py")]
targets += [os.path.join(ROOT, "guide", f)
            for f in sorted(os.listdir(os.path.join(ROOT, "guide")))
            if f.endswith(".md")]
for sub in ("tools", "cookbook", "views"):
    d = os.path.join(MODULES, sub)
    if os.path.isdir(d):
        targets += [os.path.join(d, f) for f in sorted(os.listdir(d))
                    if f.endswith(".md")]
wrong = []
for p in targets:
    if not os.path.exists(p):
        continue
    text = open(p, encoding="utf-8", errors="replace").read()
    for ver in sorted(set(re.findall(r"capbridge_lib/\d+", text))):
        if ver != shipping:
            wrong.append(f"{os.path.relpath(p, ROOT)}: {ver}")
check(f"every capbridge_lib/N in shipping text reads {shipping!r}", not wrong,
      str(wrong))

print("\nTEST 8: a Signatures / Gotchas body that is not '- ' bullets is served as written")
# modules_io.parse returns a LIST for these two sections only when the body
# starts with "- ".  Any other body comes back as ONE str: deploy's Signatures
# is indented code with a line of prose between two blocks.  cookbook.py used
# to pass that str through list(), which splits it into characters, so
# capture_cookbook served deploy's Signatures one character per line from
# 2026-08-05 until 2026-12-11.  No test failed, because none of the tests above
# loads a topic through cookbook.py and renders it.
#
# Part 1 runs the real loader and the real render on a synthetic module, so the
# str path stays tested even if deploy.md is later rewritten as bullets.
PROSE_SIG = ("    first_call <a> <b>        # one per line\n"
             "    second_call <c>\n"
             "\n"
             "A sentence of prose between two indented blocks:\n"
             "\n"
             "    third_call <d>")
PROSE_GOT = ("A gotcha written as a paragraph,\n"
             "not as \"- \" bullets.")
probe_text = ("---\nid: prose_probe\nkind: cookbook\ntitle: prose probe\n---\n\n"
              "## Verified\n\nsynthetic\n\n"
              f"## Signatures\n\n{PROSE_SIG}\n\n"
              "## Code\n\n````tcl\nreturn 1\n````\n\n"
              f"## Gotchas\n\n{PROSE_GOT}\n")
pmeta, psec, porder = mio.parse(probe_text, "<prose probe>")
check("the parser returns both prose bodies as one str (this test's premise)",
      psec.get("signatures") == PROSE_SIG and psec.get("gotchas") == PROSE_GOT,
      repr((psec.get("signatures"), psec.get("gotchas")))[:200])
real_load_dir, real_recipes = mio.load_dir, live_cb.RECIPES
mio.load_dir = lambda root, kind=None: [{"path": "<prose probe>", "meta": pmeta,
                                         "sections": psec, "order": porder}]
try:
    probe = live_cb._load_recipes()["prose_probe"]
    live_cb.RECIPES = {"prose_probe": probe}
    page = live_cb.render("prose_probe")
finally:
    mio.load_dir, live_cb.RECIPES = real_load_dir, real_recipes
check("the loader keeps a prose Signatures body as the str it was",
      probe["signatures"] == PROSE_SIG, repr(probe["signatures"])[:120])
check("the loader keeps a prose Gotchas body as the str it was",
      probe["gotchas"] == PROSE_GOT, repr(probe["gotchas"])[:120])
check("render prints both prose bodies verbatim",
      PROSE_SIG in page and PROSE_GOT in page, page[:300])

# Part 2: every real topic, through the tree cookbook.py itself loads (ROOT's
# modules/, which CAPBRIDGE_MODULES does not redirect).  Each section must load
# as the module file holds it, and reach the page in full.
tree = {m["meta"]["id"]: m["sections"] for m in
        mio.load_dir(os.path.join(ROOT, "modules", "cookbook"), kind="cookbook")}
bad = []
for slug, rec in live_cb.RECIPES.items():
    page = live_cb.render(slug)
    for sec, fmt in (("signatures", "    {}"), ("gotchas", "- {}")):
        val = tree.get(slug, {}).get(sec)
        if val is None:
            continue
        if rec.get(sec) != (val if isinstance(val, str) else list(val)):
            bad.append(f"{slug}.{sec}: loaded {type(rec.get(sec)).__name__} "
                       f"of {len(rec.get(sec) or '')}, file has "
                       f"{type(val).__name__} of {len(val)}")
        want = [val] if isinstance(val, str) else [fmt.format(x) for x in val]
        bad += [f"{slug}.{sec} missing from the page: {w[:50]!r}"
                for w in want if w not in page]
check(f"every topic loads and prints its Signatures / Gotchas as the module "
      f"wrote them ({len(live_cb.RECIPES)} topics)", not bad, str(bad[:4]))

print("\nTEST 9: regenerating a cookbook module does not take its prose apart")
# modules_build.py --force writes every topic back to modules/cookbook/.  Its
# gen_cookbook must write a prose section (see TEST 8) back as prose: through
# list(), deploy's Signatures would become one bullet per character.
# Nothing is written here: _emit is replaced by a
# recorder, and what it would have written is parsed again and compared.
live_mb = load_py("mb_live", os.path.join(ROOT, "modules_build.py"))


class _Recipes:
    RECIPES = {"prose_probe": probe,
               "bullet_probe": {"title": "bullets", "verified": "synthetic",
                                "signatures": ["first <a>", "second <b>"],
                                "code": "return 1", "gotchas": ["one", "two"]}}


written: dict = {}
live_mb._load = lambda name, path: _Recipes
live_mb._emit = lambda path, meta, sections, force: written.setdefault(
    meta["id"], mio.parse(mio.render(meta, sections), path)[1])
live_mb.gen_cookbook(True)
again = written.get("prose_probe", {})
check("a prose Signatures body is written back as it was",
      again.get("signatures") == PROSE_SIG, repr(again.get("signatures"))[:120])
check("a prose Gotchas body is written back as it was",
      again.get("gotchas") == PROSE_GOT, repr(again.get("gotchas"))[:120])
again = written.get("bullet_probe", {})
check("bullet sections are still written as bullets",
      again.get("signatures") == ["first <a>", "second <b>"]
      and again.get("gotchas") == ["one", "two"], repr(again)[:200])

print("\nTEST 10: a section that holds several fenced blocks is written back as it was read")
# newdesign's Code is two blocks with a sentence between them, pdfexport's is a
# tcl block followed by a powershell block.  parse() keeps the inner fence lines
# in the value, and render() has to accept them, or the full rebuild stops at
# the first such topic and never reaches the vendor step.


def again_sections(names, sections):
    """render, then parse; the error text when either refuses."""
    try:
        return mio.parse(mio.render({"id": "x"}, [(n, sections[n.strip().lower()])
                                                  for n in names]), "<again>")[1]
    except mio.ModuleError as exc:
        return f"ModuleError: {exc}"


multi = {m["meta"]["id"]: m for m in mods if m["meta"]["kind"] != "vendor"
         and any(mio.FENCE in str(m["sections"].get(k, "")) for k in mio.FENCED)}
check("newdesign and pdfexport hold several blocks (this test's premise)",
      {"newdesign", "pdfexport"} <= set(multi), str(sorted(multi)))
for slug, m in sorted(multi.items()):
    got = again_sections(m["order"], m["sections"])
    check(f"read, render, read again gives the same sections: {slug}",
          got == m["sections"], str(got)[:200])

for label, value in [
    ("two blocks, outer fences removed by parse",
     "a\n````\n\nprose\n\n````powershell\nb"),
    ("three blocks", "a\n````\n\n````tcl\nb\n````\n\n````json\nc"),
    ("prose before the first block", "prose\n\n````tcl\na\n````"),
    ("prose after the last block", "````tcl\na\n````\n\nprose"),
    ("prose around two blocks",
     "one\n````tcl\na\n````\ntwo\n````powershell\nb\n````\nthree"),
]:
    got = again_sections(["Code"], {"code": value})
    check(f"written back unchanged: {label}", got == {"code": value}, repr(got)[:200])

for label, value in [
    ("a single closing fence", "a\n````\nb"),
    ("a single opening fence", "a\n````tcl\nb"),
    ("three fence lines", "a\n````tcl\nb\n````\nc\n````"),
    ("two opening fences", "````tcl\na\n````powershell\nb"),
    ("a fence in the middle of a line", "a ```` b"),
    ("an indented pair", "a\n  ````tcl\nb\n  ````\nc"),
    ("a pair of five-backtick lines", "a\n`````tcl\nb\n`````\nc"),
]:
    try:
        mio.render({"id": "x"}, [("Code", value)])
        check(f"still rejects: {label}", False, "rendered without error")
    except mio.ModuleError:
        check(f"still rejects: {label}", True)

# Without a language name on the block, the fence lines pair up both ways, and
# wrapping would turn the prose into code while still reading back the same.
for label, value in [
    ("prose, a block without a language name, prose",
     "prose\n\n````\ncode\n````\n\nmore prose"),
    ("two blocks without language names between prose",
     "one\n````\na\n````\ntwo\n````\nb\n````\nthree"),
]:
    try:
        got = mio.render({"id": "x"}, [("Code", value)])
        check(f"refuses what can be read in two ways: {label}", False, got[:200])
    except mio.ModuleError as exc:
        check(f"refuses what can be read in two ways: {label}, and says to name "
              "the language of the inner blocks", "language name" in str(exc),
              str(exc))
got = again_sections(["Code"], {"code": "prose\n\n````text\ncode\n````\n\nmore prose"})
check("...and the same text with a language name is written back unchanged",
      got == {"code": "prose\n\n````text\ncode\n````\n\nmore prose"}, repr(got)[:200])

print("\nTEST 11: the full rebuild runs to the end, on a copy of the tree")
# Everything below runs in a temporary copy.  gen_vendor is replaced by a
# recorder, so no Cadence folder is read.


def tree_bytes(root: str) -> dict:
    """relative path -> bytes, without the two files every rebuild rewrites.
    CRLF is read as LF: a Windows checkout may have CRLF, the rebuild writes LF."""
    found = {}
    for cur, _dirs, files in os.walk(root):
        for f in files:
            p = os.path.join(cur, f)
            with open(p, "rb") as fh:
                found[os.path.relpath(p, root).replace("\\", "/")] = fh.read().replace(b"\r\n", b"\n")
    return {k: v for k, v in found.items() if k not in ("catalog.tsv", "index.md")}


# Three blank lines at the end of one cookbook file in the copy.  They are not
# part of any section, and whatever writes the file ends it with one newline: they
# are gone exactly when the file was rewritten.  Comparing with the original
# bytes instead would depend on who wrote modules/ last.
MARKED = "cookbook/pdfexport.md"
EXTRA_LINES = b"\n\n\n\n"


def full_rebuild(*flags: str) -> dict:
    tmp = tempfile.mkdtemp(prefix="modules_test_")
    old_argv, old_path = sys.argv, list(sys.path)
    vendor_calls: list = []

    def gen_vendor(force):
        vendor_calls.append(force)
        return []

    try:
        for f in os.listdir(ROOT):
            if f.endswith((".py", ".tcl")):
                shutil.copy2(os.path.join(ROOT, f), tmp)
        copy = os.path.join(tmp, "modules")
        shutil.copytree(MODULES, copy, ignore=shutil.ignore_patterns("vendor"))
        with open(os.path.join(copy, *MARKED.split("/")), "ab") as fh:
            fh.write(EXTRA_LINES)
        before, before_mods = tree_bytes(copy), mio.load_dir(copy)
        mb = load_py("mb_copy", os.path.join(tmp, "modules_build.py"))
        if os.path.normcase(os.path.abspath(mb.MODULES)) != os.path.normcase(os.path.abspath(copy)):
            raise RuntimeError(f"modules_build would write to {mb.MODULES}, not to the copy")
        mb.gen_vendor = gen_vendor
        sys.argv = ["modules_build.py", *flags]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                rc = mb.main()
        except Exception as exc:
            rc = f"{type(exc).__name__}: {exc}"
        return {"rc": rc, "vendor": vendor_calls, "before": before,
                "after": tree_bytes(copy), "before_mods": before_mods,
                "after_mods": mio.load_dir(copy)}
    finally:
        sys.argv, sys.path[:] = old_argv, old_path
        shutil.rmtree(tmp, ignore_errors=True)


def content_of(tree: list) -> dict:
    """What the server serves: cookbook sections, tool descriptions and schemas."""
    return {(m["meta"]["kind"], m["meta"]["id"]):
            (m["sections"].get("description"), mio.schema_of(m))
            if m["meta"]["kind"] == "tool" else m["sections"]
            for m in tree if m["meta"]["kind"] in ("tool", "cookbook")}


real_before = tree_bytes(MODULES)
run = full_rebuild()
check("rebuild without --index returns 0", run["rc"] == 0, str(run["rc"]))
check("rebuild without --index reaches gen_vendor", run["vendor"] == [False],
      str(run["vendor"]))
check("without --force no file under modules/ changes except catalog.tsv and index.md",
      run["after"] == run["before"],
      str(sorted(k for k in set(run["before"]) | set(run["after"])
                 if run["before"].get(k) != run["after"].get(k))[:5]))
check("...and the marked cookbook file still ends in the marker",
      run["after"].get(MARKED, b"").endswith(EXTRA_LINES))
run = full_rebuild("--force")
check("rebuild with --force returns 0", run["rc"] == 0, str(run["rc"]))
check("rebuild with --force reaches gen_vendor", run["vendor"] == [True],
      str(run["vendor"]))
check("--force rewrote the cookbook files (this check's premise)",
      run["before"].get(MARKED, b"").endswith(EXTRA_LINES)
      and MARKED in run["after"]
      and not run["after"][MARKED].endswith(EXTRA_LINES))
was, now = content_of(run["before_mods"]), content_of(run["after_mods"])
check("--force keeps every cookbook section, tool description and schema",
      was == now, str(sorted(k for k in set(was) | set(now) if was.get(k) != now.get(k))[:5]))
check("the real modules/ tree was not touched", tree_bytes(MODULES) == real_before)

print()
print(f"PASS={PASS} FAIL={FAIL}")
raise SystemExit(1 if FAIL else 0)
