#!/usr/bin/env python3
"""modules_build.py - generate modules/ from the CURRENT code, then index it.

This is a MIGRATOR plus an INDEXER, and the two jobs are here together on
purpose.

The migration direction matters.  Hand-writing 45 modules from a large body
of existing Python would lose content silently -- a dropped gotcha looks exactly
like a gotcha that was never written, and this project's whole history is
wrong answers wearing a success stamp.  So the modules are GENERATED from the
structures that are shipping today, and mock/modules_test.py then parses them
back and asserts EQUALITY with those same structures.  "Nothing was lost" is a
test result here, not a claim.

    python modules_build.py            # rebuild modules/ + catalog.tsv + index.md
    python modules_build.py --index    # only rebuild catalog.tsv + index.md

--index is the normal case once the migration has happened: by then the .md
files are the source of truth and regenerating them from Python would throw
away every hand edit.  The full rebuild skips a module whose content has
diverged and goes on with the next one, unless --force is given.

The full rebuild cannot recreate a missing modules/tools or modules/cookbook:
it takes both from mcp_server.py and cookbook.py, which read them from those
same folders.  Restore a lost modules/ from version control.
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MODULES = os.path.join(HERE, "modules")

sys.path.insert(0, HERE)
import modules_io as mio  # noqa: E402


def _load(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def first_sentence(text: str, cap: int = 150) -> str:
    """A one-line summary for catalog.tsv.  Tabs and newlines are stripped
    because the catalog is a TSV -- a stray tab there silently shifts every
    later column, which is the same class of defect as an unescaped field in
    the record protocol."""
    t = re.sub(r"\s+", " ", re.sub(r"[*`_#]", "", str(text))).strip()
    for stop in ("。", ". ", "; ", " -- "):
        if stop in t[:cap]:
            t = t[: t.index(stop) + (1 if stop == "。" else 0)]
            break
    t = t[:cap].strip()
    return t.replace("\t", " ").replace("\n", " ")


# ---------------------------------------------------------------------------
# generators
# ---------------------------------------------------------------------------
def gen_cookbook(force: bool) -> list:
    cb = _load("cb", os.path.join(HERE, "cookbook.py"))
    made = []
    for slug, rec in cb.RECIPES.items():
        # Signatures and Gotchas go through as loaded: a list for a bulleted
        # section, one str for a section written as prose (cookbook._listed).
        # list() on that str would split it into characters.
        meta = {
            "id": slug,
            "kind": "cookbook",
            "title": rec["title"],
            "summary": first_sentence(rec["title"]),
            "tags": "recipe",
        }
        sections = [("Verified", rec.get("verified", "")),
                    ("Signatures", rec.get("signatures", [])),
                    ("Code", rec.get("code", "")),
                    ("Gotchas", rec.get("gotchas", []))]
        p = os.path.join(MODULES, "cookbook", f"{slug}.md")
        made.append(_emit(p, meta, sections, force))
    return made


def gen_tools(force: bool) -> list:
    srv = _load("srv", os.path.join(HERE, "mcp_server.py"))
    made = []
    for tool in srv.TOOLS:
        name = tool["name"]
        meta = {
            "id": name,
            "kind": "tool",
            "title": name,
            "summary": first_sentence(tool["description"]),
            "tags": "mcp-tool",
        }
        schema = io.StringIO()
        import json
        json.dump(tool["inputSchema"], schema, indent=2, ensure_ascii=False,
                  sort_keys=False)
        sections = [("Description", tool["description"]),
                    ("Schema", schema.getvalue())]
        p = os.path.join(MODULES, "tools", f"{name}.md")
        made.append(_emit(p, meta, sections, force))
    return made


VIEW_DOC = {
    "summary": "session + design state; the safe first call",
    "designs": "open designs",
    "libs": "open libraries",
    "schematics": "schematic views of the active design",
    "pages": "pages per schematic",
    "parts": "placed instances: refdes/value/footprint/xy + occurrence count",
    "pins": "one row per pin, with the resolved net name",
    "wires": "wire endpoints, scalar/bus, attached aliases",
    "ports": "hierarchical ports, power/ground globals, off-page connectors",
    "nets": "flat nets",
    "hier": "occurrence tree with the occurrence-level designator",
    "selection": "the current GUI selection",
    "props": "effective properties of the selected object",
    "netparts": "filtered net<->part connectivity and the count",
}


def gen_views(force: bool) -> list:
    """Field lists are READ OUT OF capbridge_lib.tcl, never retyped.

    A view's columns are part of the wire contract with mcp_server.py.  A
    module that listed them from memory would drift the moment a view gained a
    column, and drift in a document that calls itself the source of truth is
    worse than no document -- so mock/modules_test.py re-extracts them and
    fails if the two disagree.
    """
    lib = open(os.path.join(HERE, "capbridge_lib.tcl"), encoding="utf-8").read()
    fields = dict(re.findall(r"proc ::ccbx::(\w+) \{\} \{\s*\n\s*::ccbx::run "
                             r"\{([^}]*)\}", lib))
    # netparts picks its fields at runtime (the header differs per mode), so it
    # cannot be scraped from a literal and is stated explicitly instead.
    fields.setdefault("netparts",
                      "tally: net footprint value parts pins pages | "
                      "parts: net schematic page refdes value footprint pins_on_net")
    made = []
    for view, cols in sorted(fields.items()):
        meta = {
            "id": view,
            "kind": "view",
            "title": f"::ccbx::{view}",
            "summary": VIEW_DOC.get(view, f"the {view} view"),
            "tags": "view, ccbx",
        }
        sections = [
            ("Fields", " ".join(cols.split())),
            ("Notes", "Executable source: `capbridge_lib.tcl`, `proc ::ccbx::"
                      f"{view}`. This module is the source of truth for the "
                      "FIELD LIST and the prose; the Tcl itself stays in the "
                      "library because it is shared machinery, and "
                      "mock/modules_test.py fails if the two disagree."),
        ]
        p = os.path.join(MODULES, "views", f"{view}.md")
        made.append(_emit(p, meta, sections, force))
    return made


VENDOR = {
    "orctclcap": ("OrCAD Capture TCL - task recipes",
                  "C:/Cadence/SPB_17.2/doc/orctclcap"),
    "orctclsample": ("OrCAD Capture TCL - sample snippets and GUI programming",
                     "C:/Cadence/SPB_17.2/doc/orctclsample"),
    "orcadtclgsg": ("OrCAD TCL environment - getting started",
                    "C:/Cadence/SPB_17.2/doc/orcadtclgsg"),
}


def html_text(path: str) -> str:
    s = open(path, encoding="utf-8", errors="replace").read()
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)
    s = re.sub(r"(?is)<br\s*/?>", "\n", s)
    s = re.sub(r"(?is)</(p|div|tr|h\d|li)>", "\n", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    for a, b in [("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"),
                 ("&quot;", '"'), ("&#39;", "'"), ("&rsquo;", "'")]:
        s = s.replace(a, b)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n\s*\n\s*\n+", "\n\n", s)
    return s.strip()


def gen_vendor(force: bool) -> list:
    """Cadence's own OrCAD Capture Tcl documentation, converted to modules.

    PROVENANCE IS THE POINT of these, so every module names its source file and
    says plainly that it is vendor text this project has NOT verified against a
    live session.  A snippet from a 2019 manual sitting in the same directory
    as measured recipes, with nothing to tell them apart, is exactly how an
    unverified claim gets quoted as if it were measured.

    NOT INCLUDED, deliberately: doc/scap_tcl_commands.  It is the ALLEGRO
    SYSTEM CAPTURE command reference -- a different product.  Probed live on
    2026-08-03: of its 328 command names, `info commands` in this OrCAD Capture
    found exactly ONE, `grid`, and that is Tk's geometry manager, not the
    documented command.  Controls in the same probe (PlaceWire, DboState,
    GetActivePMDesign, ...) all existed, so the probe worked.  Importing it
    would have added hundreds of pages of plausible, wrong API.
    """
    made = []
    for slug, (title, src) in VENDOR.items():
        if not os.path.isdir(src):
            print(f"  vendor: SKIP {slug} (not installed at {src}; optional "
                  f"local material, see README install step 5)")
            continue
        parts = []
        for f in sorted(os.listdir(src)):
            if not f.endswith(".html") or f.startswith("TOC"):
                continue
            t = html_text(os.path.join(src, f))
            if len(t) < 200:
                continue
            parts.append(f"### {os.path.splitext(f)[0].replace('_', ' ')}\n"
                         f"_source: {src}/{f}_\n\n{t}")
        if not parts:
            continue
        meta = {
            "id": slug,
            "kind": "vendor",
            "title": title,
            "summary": f"Cadence OrCAD doc set {slug}, converted locally "
                       f"from the install; unverified, never run live here",
            "tags": "vendor, cadence, unverified",
        }
        sections = [
            ("Provenance",
             f"Generated by modules_build.py from the HTML pages of the local "
             f"Cadence install at `{src}` (SPB_17.2 doc set, 2019). The "
             f"content is Cadence's own wording, kept locally for "
             f"lookup. This project has exercised none of it on a running "
             f"Capture, so it ranks under capture_api's live probe and under "
             f"every cookbook entry tagged `live`. Use a signature found here "
             f"as something to check, never as a settled answer."),
            ("Content", "\n\n".join(parts)),
        ]
        p = os.path.join(MODULES, "vendor", f"{slug}.md")
        made.append(_emit(p, meta, sections, force))
    return made


def _emit(path: str, meta: dict, sections: list, force: bool) -> str:
    body = mio.render(meta, sections)
    if os.path.exists(path) and not force:
        cur = open(path, encoding="utf-8").read()
        if cur != body:
            print(f"  SKIP (diverged, use --force to overwrite): "
                  f"{os.path.relpath(path, HERE)}")
            return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(body)
    return path


# ---------------------------------------------------------------------------
# catalog
# ---------------------------------------------------------------------------
COLUMNS = ["id", "kind", "path", "title", "summary", "tags", "sections", "bytes"]


def lf_size(path: str) -> int:
    """Size with LF line endings, NOT os.path.getsize.

    .gitattributes only pins *.tcl, so a clone on Windows checks the modules
    out with CRLF and getsize returns one extra byte per line. Running
    `--index` there rewrote all 37 rows and the numbers flipped back on the
    next machine -- a diff that says every module changed when none did is the
    kind of noise that hides the one row that really moved.
    """
    return len(open(path, "rb").read().replace(b"\r\n", b"\n"))


def build_index() -> tuple[int, str, str]:
    mods = mio.load_dir(MODULES)
    tsv_path = os.path.join(MODULES, "catalog.tsv")
    with open(tsv_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n",
                       quoting=csv.QUOTE_NONE, escapechar=None)
        w.writerow(COLUMNS)
        for m in mods:
            meta, sec = m["meta"], m["sections"]
            rel = os.path.relpath(m["path"], MODULES).replace("\\", "/")
            row = [meta.get("id", ""), meta.get("kind", ""), rel,
                   meta.get("title", ""), meta.get("summary", ""),
                   meta.get("tags", ""), "|".join(m["order"]),
                   str(lf_size(m["path"]))]
            # A TSV cell may not contain a tab or a newline.  Enforced, not
            # assumed -- csv with QUOTE_NONE would otherwise emit a broken row.
            w.writerow([re.sub(r"[\t\r\n]+", " ", c) for c in row])

    by_kind: dict = {}
    for m in mods:
        by_kind.setdefault(m["meta"].get("kind", "other"), []).append(m)

    KIND_BLURB = {
        "tool": "One per MCP tool. The `## Schema` block IS the tool's "
                "inputSchema at runtime.",
        "cookbook": "One per `capture_cookbook` topic: signatures, runnable "
                    "Tcl, and the traps behind them.",
        "view": "One per `::ccbx::` view. Source of truth for the FIELD LIST; "
                "the Tcl lives in `capbridge_lib.tcl`.",
        "vendor": "Cadence's own OrCAD docs, converted verbatim. UNVERIFIED "
                  "by this project - a lead, not an answer.",
    }
    out = [
        "# capbridge modules",
        "",
        "Machine-readable catalog: [`catalog.tsv`](catalog.tsv) - one row per "
        "module, tab separated, columns `" + " / ".join(COLUMNS) + "`.",
        "",
        "These files are the RUNTIME SOURCE OF TRUTH, not documentation about "
        "it: `mcp_server.py` builds its tool list from `tools/*.md` and "
        "`capture_cookbook` serves `cookbook/*.md`. Editing a module changes "
        "the server's behaviour on next start.",
        "",
        "Regenerate the catalog after adding or editing a module:",
        "",
        "```bash",
        "python modules_build.py --index",
        "```",
        "",
        "## Authority order",
        "",
        "When two modules disagree, prefer in this order:",
        "",
        "1. a `cookbook` entry whose `## Verified` says **live** with a date",
        "2. `capture_api`'s live probe against the running Capture",
        "3. a `view` module's field list (kept honest by a drift test)",
        "4. `vendor` modules - Cadence's text, never run here",
        "",
    ]
    for kind in ["tool", "cookbook", "view", "vendor"]:
        rows = by_kind.get(kind, [])
        if not rows:
            continue
        out.append(f"## {kind} ({len(rows)})")
        out.append("")
        if kind in KIND_BLURB:
            out.append(KIND_BLURB[kind])
            out.append("")
        out.append("| id | summary |")
        out.append("|---|---|")
        for m in rows:
            rel = os.path.relpath(m["path"], MODULES).replace("\\", "/")
            s = m["meta"].get("summary", "").replace("|", "\\|")
            out.append(f"| [`{m['meta'].get('id','')}`]({rel}) | {s} |")
        out.append("")
    idx_path = os.path.join(MODULES, "index.md")
    with open(idx_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(out).rstrip("\n") + "\n")
    return len(mods), tsv_path, idx_path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", action="store_true",
                    help="only rebuild catalog.tsv and index.md")
    ap.add_argument("--force", action="store_true",
                    help="overwrite modules whose content has diverged")
    args = ap.parse_args()

    if not args.index:
        print("generating modules from the current Python...")
        for fn in (gen_tools, gen_cookbook, gen_views, gen_vendor):
            made = fn(args.force)
            print(f"  {fn.__name__:14s} {len(made)} module(s)")

    n, tsv, idx = build_index()
    print(f"catalog: {n} modules -> {os.path.relpath(tsv, HERE)}, "
          f"{os.path.relpath(idx, HERE)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
