"""The text of a work file for the similarity hint (Task 50, CW-43; SA-18), run as its own process by
``service.file_text``: ``python -I textx.py KIND`` with the file's bytes on stdin, the text as JSON on stdout.

A student's file is untrusted: the child has a CPU and an address-space limit (POSIX), the parent a wall-clock timeout,
so a hostile file costs at most this process. An office file is a ZIP read member by member within a 20 MB budget (a
member that unpacks to more stops the read), its XML refused with a DTD; a notebook is refused over 5 MB or 64 levels of
nesting before it is parsed. Any failure is no text. Standard library only, no import of the package: it runs alone.
"""
from __future__ import annotations

import io
import json
import re
import sys
import xml.etree.ElementTree as ET  # nosec B405: a DTD is refused before any parse; ElementTree fetches nothing
import zipfile

TEXT_CAP = 200_000                 # characters kept of one file
BUDGET = 20 * 1024 * 1024          # bytes unpacked from one office file in all
NOTEBOOK = 5 * 1024 * 1024
DEPTH = 64
CPU_S, MEMORY = 15, 384 * 1024 * 1024
SLIDE = re.compile(r"ppt/slides/slide(\d+)\.xml$")


class Refused(Exception):
    """A file this reader will not open (its reason is for a debugger: the caller only sees no text)."""


def _member(z: zipfile.ZipFile, name: str, budget: list[int]) -> bytes:
    info = z.getinfo(name)
    if info.flag_bits & 0x1:
        raise Refused("encrypted")
    with z.open(info) as f:
        data = f.read(budget[0] + 1)
    budget[0] -= len(data)
    if budget[0] < 0:
        raise Refused("over the budget")
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise Refused("a DTD")
    return data


def _paragraphs(data: bytes, para: str, text: str) -> list[str]:
    root = ET.fromstring(data)  # nosec B314: no DTD (checked in _member)
    out = []
    for p in root.iter():
        if p.tag.endswith("}" + para):
            s = "".join(t.text or "" for t in p.iter() if t.tag.endswith("}" + text)).strip()
            if s:
                out.append(s)
    return out


def office(kind: str, raw: bytes) -> str:
    budget = [BUDGET]
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = set(z.namelist())
        if kind == "docx":
            return "\n".join(_paragraphs(_member(z, "word/document.xml", budget), "p", "t"))
        if kind == "pptx":
            slides = sorted((n for n in names if SLIDE.match(n)), key=lambda n: int(SLIDE.match(n).group(1)))  # type: ignore[union-attr]
            return "\n".join(p for n in slides for p in _paragraphs(_member(z, n, budget), "p", "t"))
        if kind == "xlsx" and "xl/sharedStrings.xml" in names:
            return "\n".join(_paragraphs(_member(z, "xl/sharedStrings.xml", budget), "si", "t"))
    return ""


def _depth(raw: str) -> int:
    """The deepest nesting of arrays and objects outside strings (json.loads recurses on it)."""
    depth = top = 0
    quoted = escaped = False
    for ch in raw:
        if quoted:
            escaped, quoted = (False, True) if escaped else (ch == "\\", ch != '"')
        elif ch == '"':
            quoted = True
        elif ch in "[{":
            depth += 1
            top = max(top, depth)
            if top > DEPTH:
                break
        elif ch in "]}":
            depth -= 1
    return top


def notebook(raw: bytes) -> str:
    if len(raw) > NOTEBOOK:
        raise Refused("too large")
    s = raw.decode("utf-8")
    if _depth(s) > DEPTH:
        raise Refused("too deep")
    cells = json.loads(s).get("cells") or []
    out = []
    for cell in cells if isinstance(cells, list) else []:
        src = cell.get("source") if isinstance(cell, dict) else None
        out.append("".join(x for x in src if isinstance(x, str)) if isinstance(src, list) else src if isinstance(src, str) else "")
    return "\n".join(x for x in out if x)


def extract(kind: str, raw: bytes) -> str:
    text = notebook(raw) if kind == "ipynb" else office(kind, raw)
    return text[:TEXT_CAP]


def _main():
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
        resource.setrlimit(resource.RLIMIT_CPU, (CPU_S, CPU_S + 1))
    except (ImportError, ValueError, OSError):           # Windows: the parent's timeout still applies
        pass
    kind = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        text = extract(kind, sys.stdin.buffer.read(26 * 1024 * 1024))
    except Exception:                                    # noqa: BLE001  any failure of an untrusted file is no text
        sys.exit(1)
    sys.stdout.write(json.dumps({"text": text}))         # ASCII only: safe on any console code page


if __name__ == "__main__":
    _main()
