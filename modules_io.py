#!/usr/bin/env python3
"""modules_io.py - the module file format for capbridge, read AND write.

WHY ONE FILE FOR BOTH DIRECTIONS.  These modules are the RUNTIME SOURCE OF
TRUTH: mcp_server.py builds its tool list and its cookbook from them, so a
parser that disagrees with the writer by one character is a server that starts
with the wrong content -- or does not start.  Keeping `parse` and `render` in
the same file, next to each other, is what makes the round-trip test in
mock/modules_test.py meaningful: it renders the legacy Python structures, parses
them back, and asserts EQUALITY.  Split the pair across two files and that test
starts passing for the wrong reason.

THE FORMAT is deliberately boring, because an LLM has to be able to read a
module with `grep` and a human has to be able to edit one without tooling:

    ---
    id: netparts
    kind: cookbook
    title: ...
    summary: one line, this is what lands in catalog.tsv
    tags: a, b, c
    ---

    ## Verified
    free prose

    ## Signatures
    ```text
    one per line
    ```

    ## Code
    ```tcl
    ...
    ```

    ## Gotchas
    - first
    - second, whose continuation lines
      are indented by two spaces

Rules that are load-bearing rather than cosmetic:

* Front matter is a FLAT `key: value` map.  Not YAML -- no nesting, no anchors,
  no multi-line scalars.  A real YAML parser is not a dependency this project
  has, and inventing half of one is how a format starts lying about itself.
* A value that must carry structure (a tool's JSON Schema) goes in a fenced
  ```json block in its own section, where it can be validated as JSON and fail
  loudly, instead of being smuggled into front matter.
* Code fences use FOUR backticks, so a fenced block may itself contain the
  three-backtick sequence.  Checked on write, not hoped for.
* Such a section may hold several fenced blocks with prose between them.  Its
  value then carries the inner fence lines, and `render` writes it back only
  when those lines pair up and the result reads back as the same value.
* Section order is preserved on write but is NOT significant on read.
"""

from __future__ import annotations

import json
import os
import re

FENCE = "````"
FM = "---"

# A section whose body is a single fenced block of this language.  Anything not
# listed here is prose and is kept verbatim.
FENCED = {"signatures": "text", "code": "tcl", "schema": "json"}
# Sections stored as a bullet list.
LISTED = {"gotchas", "signatures"}


class ModuleError(ValueError):
    """A module file that cannot be trusted.  Always names the file."""


# A line that opens a fenced block: the fence and at most a language name.
OPENER = re.compile(re.escape(FENCE) + r"[A-Za-z0-9_+.-]*\s*")


# ---------------------------------------------------------------------------
# write
# ---------------------------------------------------------------------------
def _fences_pair_up(text: str, inside: bool) -> bool:
    """True when every line of text that contains FENCE is an opening or a
    closing fence line, they alternate, and text ends in the state it started
    in.  inside: whether text starts inside an already open block."""
    is_open = inside
    for ln in text.split("\n"):
        if FENCE not in ln:
            continue
        if is_open:
            if ln.rstrip() != FENCE:
                return False
        elif not OPENER.fullmatch(ln):
            return False
        is_open = not is_open
    return is_open == inside


def _fenced_body(name: str, key: str, text: str) -> list:
    """The lines a FENCED section is written as.

    Text without the fence delimiter goes inside one block.  Text that contains
    it comes from a section with several blocks, and `parse` returns those in
    one of two shapes:

    * the section starts and ends with a fence: the outer two fence lines are
      gone and the inner ones are still there, so the text goes back inside one
      block;
    * the section has prose before the first block or after the last one:
      nothing was removed, so the text goes back as it is.

    A shape is used only when its fence lines pair up AND parsing the result
    gives back exactly the same text.  Without language names both can hold:
    text, a block, text reads as well as the inside of one block that is closed
    and opened again, which would turn the prose into code.  Nothing in the
    text says which one was meant, so exactly one shape has to hold; anything
    else is refused.
    """
    wrapped = [FENCE + FENCED[key], text, FENCE]
    if FENCE not in text:
        return wrapped
    fits = []
    for inside, body in ((True, wrapped), (False, [text])):
        if _fences_pair_up(text, inside):
            probe = "\n".join([FM, FM, f"## {name}", "", *body, ""])
            if parse(probe, name)[1] == {key: text}:
                fits.append(body)
    if len(fits) == 1:
        return fits[0]
    why = ("can be read in two ways: the fence lines pair up both as blocks of "
           "their own and as the inside of one block") if fits else \
        "has fence lines that do not form complete pairs"
    raise ModuleError(f"section {name!r} contains the fence delimiter "
                      f"{FENCE!r} and {why}, so it cannot be embedded. Give "
                      f"every inner block a language name, for example "
                      f"{FENCE}text, and close each with a line that is only "
                      f"{FENCE!r}")


def render(meta: dict, sections: list) -> str:
    """meta: flat str->str. sections: [(name, value)] where value is str or list."""
    for k, v in meta.items():
        if not isinstance(v, str):
            raise ModuleError(f"front matter {k!r} must be a string, got {type(v).__name__}")
        if "\n" in v:
            raise ModuleError(f"front matter {k!r} contains a newline; front "
                              f"matter is a flat one-line map by design")
    out = [FM]
    for k, v in meta.items():
        out.append(f"{k}: {v}")
    out.append(FM)
    out.append("")

    for name, val in sections:
        out.append(f"## {name}")
        out.append("")
        key = name.strip().lower()
        if isinstance(val, list):
            for item in val:
                lines = str(item).split("\n")
                out.append(f"- {lines[0]}")
                for ln in lines[1:]:
                    out.append(f"  {ln}")
            out.append("")
            continue
        text = str(val)
        if key in FENCED:
            out.extend(_fenced_body(name, key, text))
        else:
            out.append(text)
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def write(path: str, meta: dict, sections: list) -> None:
    body = render(meta, sections)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(body)


# ---------------------------------------------------------------------------
# read
# ---------------------------------------------------------------------------
def parse(text: str, where: str = "<string>") -> tuple[dict, dict, list]:
    """-> (meta, sections_by_lowername, section_order)."""
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != FM:
        raise ModuleError(f"{where}: must start with a '{FM}' front-matter line")
    meta: dict = {}
    i = 1
    while i < len(lines) and lines[i].strip() != FM:
        ln = lines[i]
        if ln.strip():
            if ":" not in ln:
                raise ModuleError(f"{where}: front-matter line {i+1} has no ':' -> {ln!r}")
            k, v = ln.split(":", 1)
            meta[k.strip()] = v.strip()
        i += 1
    if i >= len(lines):
        raise ModuleError(f"{where}: front matter is never closed with '{FM}'")
    i += 1

    sections: dict = {}
    order: list = []
    cur = None
    buf: list = []

    def flush():
        if cur is None:
            return
        key = cur.strip().lower()
        raw = "\n".join(buf).strip("\n")
        if key in LISTED and raw.lstrip().startswith("- "):
            items, acc = [], None
            for ln in raw.split("\n"):
                if ln.startswith("- "):
                    if acc is not None:
                        items.append("\n".join(acc))
                    acc = [ln[2:]]
                elif acc is not None:
                    acc.append(ln[2:] if ln.startswith("  ") else ln)
            if acc is not None:
                items.append("\n".join(acc))
            sections[key] = [x.strip("\n") for x in items]
        else:
            m = re.match(r"^`{3,}[a-z]*\n(.*)\n`{3,}\s*$", raw, re.S)
            sections[key] = m.group(1) if m else raw
        order.append(cur)

    for ln in lines[i:]:
        if ln.startswith("## "):
            flush()
            cur = ln[3:].strip()
            buf = []
        else:
            buf.append(ln)
    flush()
    return meta, sections, order


def load(path: str) -> tuple[dict, dict, list]:
    with open(path, encoding="utf-8") as fh:
        return parse(fh.read(), os.path.basename(path))


def load_dir(root: str, kind: str | None = None) -> list:
    """Every .md under root (recursively), sorted by id.  index.md is skipped:
    it is GENERATED FROM these files, so treating it as one would make the
    catalog contain itself and drift on every rebuild."""
    out = []
    for dirpath, _dirs, files in os.walk(root):
        for f in sorted(files):
            if not f.endswith(".md") or f == "index.md":
                continue
            p = os.path.join(dirpath, f)
            meta, sections, order = load(p)
            if kind and meta.get("kind") != kind:
                continue
            meta.setdefault("id", os.path.splitext(f)[0])
            out.append({"path": p, "meta": meta, "sections": sections,
                        "order": order})
    # `order:` in front matter wins over alphabetical.  The cookbook's order is
    # pedagogical (session before inspect before the rest) and the tool list's
    # order is what a client shows the model first; sorting those alphabetically
    # would quietly discard an editorial decision.  Modules without `order:`
    # sort after those with one, by id.
    return sorted(out, key=lambda m: (m["meta"].get("kind", ""),
                                      m["meta"].get("order", "zz"),
                                      m["meta"].get("id", "")))


def schema_of(mod: dict) -> dict:
    """The JSON Schema of a tool module, validated as JSON with the file named.

    A tool whose schema will not parse must not be advertised: an inputSchema
    that is silently replaced by {} accepts every argument and rejects nothing,
    which reaches the user as a tool that fails in a new way on every call.
    """
    raw = mod["sections"].get("schema")
    if raw is None:
        raise ModuleError(f"{mod['path']}: tool module has no '## Schema' section")
    try:
        val = json.loads(raw)
    except ValueError as exc:
        raise ModuleError(f"{mod['path']}: '## Schema' is not valid JSON: {exc}") from None
    if not isinstance(val, dict) or val.get("type") != "object":
        raise ModuleError(f"{mod['path']}: '## Schema' must be a JSON object "
                          f"with \"type\": \"object\"")
    return val
