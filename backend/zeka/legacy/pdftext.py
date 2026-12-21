"""Minimal, dependency-free PDF text extraction for in-app previews.

Supports: FlateDecode streams, object streams (PDF 1.5+), ToUnicode CMaps (bfchar / bfrange),
simple and Type0 (2-byte) fonts, Tj / TJ / ' / " operators and basic line/page breaks.
It is intentionally small: when a PDF cannot be decoded the caller falls back to "download the original".

Uploaded PDFs are untrusted input. ``extract_pages_isolated`` runs the parser in a child process with a wall-clock
timeout and (on POSIX) CPU and memory limits, so a hostile file cannot pin a server thread or exhaust memory;
decompression is capped per stream and per file (decompression bombs). Pages are read in the order of the page tree
(each node once: a cyclic /Kids ends; /Count is never trusted), else in object order; the cross-reference table is not
read at all (a looping /Prev cannot loop). ``material_pages`` (Task 51, T-13; SA-T12) is the strict reading of a
course material: an encrypted file, one over its page limit or one with no text is refused with a reason.
"""
from __future__ import annotations

import bisect
import json
import re
import subprocess
import sys
import threading
import zlib

_OBJ_HEAD = re.compile(rb"(\d{1,10})\s{1,8}\d{1,5}\s{1,8}obj\b")
_ENDOBJ = re.compile(rb"\bendobj")
_REF = re.compile(rb"(\d{1,10})\s+0\s+R")
_STREAM = re.compile(rb"stream\r?\n(.*)\r?\n?endstream", re.S)
MAX_STREAM = 8 * 1024 * 1024        # decoded bytes kept per stream
MAX_TOTAL = 64 * 1024 * 1024        # decoded bytes of one file in all
MAX_MATERIAL_PAGES = 600            # pages of a course material
MAX_NODES = 20_000                  # page tree nodes visited
MAX_TEXT = 2_000_000                # characters kept of one file
_BUDGET = [MAX_TOTAL]
CHILD_TIMEOUT = 15                  # seconds for one isolated extraction
CHILD_MEMORY = 384 * 1024 * 1024    # address-space limit of the child process (POSIX)
_SLOTS = threading.BoundedSemaphore(2)


class Refused(Exception):
    """A material PDF this reader will not take: ``encrypted``, ``pages`` (over the limit) or ``budget`` (a bomb)."""


def _inflate(data: bytes) -> bytes:
    if _BUDGET[0] <= 0:
        raise Refused("budget")
    for trim in (data, data.rstrip(b"\r\n")):
        try:
            out = zlib.decompressobj().decompress(trim, min(MAX_STREAM, _BUDGET[0]))
        except zlib.error:
            continue
        _BUDGET[0] -= len(out)
        return out
    return b""


def _split(body: bytes):
    """Return (dictionary bytes, decoded stream or None)."""
    m = _STREAM.search(body)
    if not m:
        return body, None
    head, data = body[:m.start()], m.group(1)
    if b"/FlateDecode" in head:
        data = _inflate(data)
    elif b"/Filter" in head:
        data = b""
    return head, data


class _Doc:
    def __init__(self, raw: bytes):
        self.objs: dict[int, bytes] = {}
        # Linear scan: each object header is paired with the next "endobj" (a lazy regex over the whole file is quadratic
        # on hostile input with many headers and no terminators).
        ends = [m.start() for m in _ENDOBJ.finditer(raw)]
        last = 0
        for m in _OBJ_HEAD.finditer(raw):
            if m.start() < last:
                continue
            i = bisect.bisect_left(ends, m.end())
            if i == len(ends):
                break
            self.objs[int(m.group(1))] = raw[m.end():ends[i]]
            last = ends[i] + 6
        for body in list(self.objs.values()):
            if b"/ObjStm" in body[:400]:
                head, data = _split(body)
                if not data:
                    continue
                mn, mf = re.search(rb"/N\s+(\d+)", head), re.search(rb"/First\s+(\d+)", head)
                n, first = (int(mn.group(1)) if mn else 0), (int(mf.group(1)) if mf else 0)
                nums = data[:first].split()
                for i in range(n):
                    try:
                        onum, off = int(nums[2 * i]), int(nums[2 * i + 1])
                        end = int(nums[2 * i + 3]) if 2 * i + 3 < len(nums) else len(data) - first
                    except (IndexError, ValueError):
                        break
                    self.objs.setdefault(onum, data[first + off:first + end])

    def get(self, ref) -> bytes:
        return self.objs.get(int(ref), b"")

    def deref(self, value: bytes) -> bytes:
        m = _REF.fullmatch(value.strip())
        return self.get(m.group(1)) if m else value


def _cmap(data: bytes) -> tuple[dict[int, str], int]:
    out: dict[int, str] = {}
    width = 1

    def hexval(h):
        return int(h, 16) if h else 0

    def uni(h):
        try:
            return bytes.fromhex(h.decode()).decode("utf-16-be", "ignore")
        except ValueError:
            return ""

    for block in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
        for src, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>", block):
            width = max(width, len(src) // 2)
            out[hexval(src)] = uni(dst)
    for block in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
        for a, b, rest in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(\[[^\]]*\]|<[0-9A-Fa-f]*>)", block):
            width = max(width, len(a) // 2)
            lo, hi = hexval(a), hexval(b)
            if rest.startswith(b"["):
                for i, d in enumerate(re.findall(rb"<([0-9A-Fa-f]*)>", rest)):
                    out[lo + i] = uni(d)
            else:
                base = rest.strip(b"<>")
                start = hexval(base)
                n = max(1, len(base) // 2)
                for i, code in enumerate(range(lo, min(hi, lo + 4096) + 1)):
                    out[code] = uni(f"{start + i:0{n * 2}x}".encode())
    return out, width


def _unescape(s: bytes) -> bytes:
    out, i = bytearray(), 0
    while i < len(s):
        ch = s[i]
        if ch == 0x5C and i + 1 < len(s):
            n = s[i + 1]
            i += 2
            if n in b"nrtbf":
                out += {ord("n"): b"\n", ord("r"): b"\r", ord("t"): b"\t", ord("b"): b"\b", ord("f"): b"\f"}[n]
            elif 0x30 <= n <= 0x37:
                j, v = 0, n - 0x30
                while j < 2 and i < len(s) and 0x30 <= s[i] <= 0x37:
                    v, i, j = v * 8 + s[i] - 0x30, i + 1, j + 1
                out.append(v & 0xFF)
            elif n in (0x0A, 0x0D):
                pass
            else:
                out.append(n)
            continue
        out.append(ch)
        i += 1
    return bytes(out)


_TOK = re.compile(rb"\((?:\\.|[^\\()]|\((?:\\.|[^\\()])*\))*\)|<[0-9A-Fa-f\s]*>|\[|\]|/[^\s/\[\]()<>]+|[-+]?\d*\.?\d+|[A-Za-z'\"*]+", re.S)


def _fonts(doc: _Doc, page: bytes) -> dict[bytes, tuple[dict, int]]:
    res = doc.deref((re.search(rb"/Resources\s*(\d+\s+0\s+R|<<.*>>)", page, re.S) or [b"", b""])[1]) if b"/Resources" in page else b""
    fm = re.search(rb"/Font\s*(\d+\s+0\s+R|<<(.*?)>>)", res, re.S)
    fonts: dict[bytes, tuple[dict[int, str], int]] = {}
    if not fm:
        return fonts
    fdict = doc.deref(fm.group(1)) if fm.group(1).strip().endswith(b"R") and not fm.group(1).startswith(b"<<") else fm.group(1)
    for name, ref in re.findall(rb"/([^\s/<>\[\]]+)\s+(\d+)\s+0\s+R", fdict):
        fobj = doc.get(ref)
        tu = re.search(rb"/ToUnicode\s+(\d+)\s+0\s+R", fobj)
        cmap: dict[int, str] = {}
        width = 2 if b"/Type0" in fobj else 1
        if tu:
            _, data = _split(doc.get(tu.group(1)))
            if data:
                cmap, w = _cmap(data)
                width = max(width if b"/Type0" in fobj else 1, w)
        fonts[name] = (cmap, width)
    return fonts


def _decode(raw: bytes, font: tuple[dict[int, str], int] | None) -> str:
    empty: dict[int, str] = {}
    cmap, width = font or (empty, 1)
    if not cmap:
        if width == 2:
            return raw.decode("utf-16-be", "ignore")
        return raw.decode("latin-1")
    out = []
    for i in range(0, len(raw) - width + 1, width):
        code = int.from_bytes(raw[i:i + width], "big")
        out.append(cmap.get(code, ""))
    return "".join(out)


def _content_text(data: bytes, fonts) -> str:
    lines: list[str] = []
    cur: list[str] = []
    font, last_y = None, None
    stack: list[bytes] = []

    def flush():
        if cur:
            lines.append("".join(cur).rstrip())
            cur.clear()

    for m in _TOK.finditer(data):
        tok = m.group(0)
        if tok.startswith(b"(") or tok.startswith(b"<") or tok in (b"[", b"]") or tok.startswith(b"/") or re.match(rb"[-+]?\d*\.?\d+$", tok):
            stack.append(tok)
            continue
        op = tok
        if op == b"Tf" and len(stack) >= 2:
            font = fonts.get(stack[-2][1:])
        elif op in (b"Tj", b"'", b'"', b"TJ"):
            if op in (b"'", b'"'):
                flush()
            parts = []
            for s in stack:
                if s.startswith(b"("):
                    parts.append(_decode(_unescape(s[1:-1]), font))
                elif s.startswith(b"<"):
                    parts.append(_decode(bytes.fromhex(re.sub(rb"\s", b"", s[1:-1]).decode() + ("0" if len(re.sub(rb"\s", b"", s[1:-1])) % 2 else "")), font))
                elif op == b"TJ" and re.match(rb"[-+]?\d*\.?\d+$", s) and float(s) < -180:
                    parts.append(" ")
            cur.append("".join(parts))
        elif op in (b"Td", b"TD", b"Tm") and len(stack) >= 2:
            try:
                y = float(stack[-1])
            except ValueError:
                y = None
            if op == b"Tm":
                if last_y is not None and y is not None and abs(y - last_y) > 2:
                    flush()
                last_y = y
            elif y is not None and abs(y) > 0.5:
                flush()
            elif cur and not cur[-1].endswith(" "):
                cur.append(" ")
        elif op == b"T*":
            flush()
        elif op == b"ET":
            pass
        stack.clear()
    flush()
    dedup: list[str] = []
    for line in lines:
        if not dedup or line != dedup[-1] or not line:
            dedup.append(line)
    return "\n".join(dedup)


_ROOT = re.compile(rb"/Root\s+(\d{1,10})\s+\d{1,5}\s+R")
_KIDS = re.compile(rb"/Kids\s*\[([^\]]*)\]")
_PAGES = re.compile(rb"/Pages\s+(\d{1,10})\s+\d{1,5}\s+R")


def _tree(doc: _Doc, raw: bytes, max_pages: int, strict: bool) -> list[tuple[bytes, bytes]]:
    """(page, the nearest node holding /Resources) in the page tree's order; [] when the file has no readable tree."""
    roots = _ROOT.findall(raw)
    cat = doc.get(roots[-1]) if roots else b""
    top = _PAGES.search(cat)
    if not top:
        return []
    out: list[tuple[bytes, bytes]] = []
    seen: set[int] = set()
    stack = [(int(top.group(1)), b"")]
    while stack:
        num, res = stack.pop()
        if num in seen or len(seen) >= MAX_NODES:
            continue
        seen.add(num)
        body = doc.get(num)
        res = body if b"/Resources" in body else res
        if re.search(rb"/Type\s*/Pages", body):
            kids = _KIDS.search(body)
            stack.extend((int(r), res) for r in reversed(_REF.findall(kids.group(1)) if kids else []))
        elif re.search(rb"/Type\s*/Page(?!s)", body):
            out.append((body, res))
            if len(out) > max_pages:
                if strict:
                    raise Refused("pages")
                return out[:max_pages]
    return out


def extract_pages(raw: bytes, max_pages: int = 30, strict: bool = False) -> list[str]:
    """The text of each page. ``strict`` (a material): raises Refused for an encrypted file, more than ``max_pages`` pages
    or a file that unpacks to more than MAX_TOTAL; otherwise such a file gives what could be read."""
    if not raw.startswith(b"%PDF"):
        return []
    _BUDGET[0] = MAX_TOTAL
    try:
        return _extract(raw, max_pages, strict)
    except Refused:
        if strict:
            raise
        return []


def _extract(raw: bytes, max_pages: int, strict: bool) -> list[str]:
    if strict and re.search(rb"/Encrypt\s*(?:\d|<<)", raw):
        raise Refused("encrypted")
    doc = _Doc(raw)
    pages = _tree(doc, raw, max_pages, strict)
    if not pages:
        found = [b for _, b in sorted(doc.objs.items()) if re.search(rb"/Type\s*/Page(?!s)", b)]
        if strict and len(found) > max_pages:
            raise Refused("pages")
        pages = [(b, b) for b in found]
    out: list[str] = []
    size = 0
    for page, res in pages[:max_pages]:
        fonts = _fonts(doc, page if b"/Resources" in page else res)
        cm = re.search(rb"/Contents\s*(\[[^\]]*\]|\d+\s+0\s+R)", page)
        refs = _REF.findall(cm.group(1)) if cm else []
        text = []
        for r in refs:
            _, data = _split(doc.get(r))
            if data and b"BT" in data:                     # text is shown only between BT and ET
                text.append(_content_text(data, fonts))
        page_text = re.sub(r"[ \t]+\n", "\n", "\n".join(text)).strip()
        out.append(re.sub(r"\n{3,}", "\n\n", page_text)[:max(0, MAX_TEXT - size)])
        size += len(out[-1])
    return out


def _run(raw: bytes, max_pages: int, timeout: float, strict: bool):
    """The child's JSON answer, or None when it failed, overran or the server is busy."""
    if not _SLOTS.acquire(timeout=5):
        return None
    try:
        # bandit B603: fixed argv, no shell
        p = subprocess.run([sys.executable, "-I", __file__, str(int(max_pages)), *(["strict"] if strict else [])],  # nosec B603
                           input=raw, capture_output=True, timeout=timeout, check=False)
        return json.loads(p.stdout.decode("utf-8")) if p.returncode == 0 else None
    except (subprocess.SubprocessError, OSError, ValueError):
        return None
    finally:
        _SLOTS.release()


def extract_pages_isolated(raw: bytes, max_pages: int = 30, timeout: float = CHILD_TIMEOUT) -> list[str]:
    """extract_pages() in a separate interpreter; [] when the file cannot be parsed in time or the server is busy."""
    if not raw.startswith(b"%PDF"):
        return []
    out = _run(raw, max_pages, timeout, False)
    return [str(x) for x in out][:max_pages] if isinstance(out, list) else []


def material_pages(raw: bytes, timeout: float = CHILD_TIMEOUT) -> tuple[list[str] | None, str]:
    """A course material's pages, read in the limited child (T-13, SA-T12): (pages, "") or (None, why): ``encrypted``,
    ``pages`` (more than MAX_MATERIAL_PAGES), ``unreadable`` (not a PDF, a bomb, overran, crashed or no text at all)."""
    if not raw[:1024].lstrip().startswith(b"%PDF-"):
        return None, "unreadable"
    out = _run(raw, MAX_MATERIAL_PAGES, timeout, True)
    if isinstance(out, dict) and out.get("error") in ("encrypted", "pages"):
        return None, out["error"]
    pages = [str(x) for x in out.get("pages", [])] if isinstance(out, dict) and isinstance(out.get("pages"), list) else []
    return (pages, "") if any(p.strip() for p in pages) else (None, "unreadable")


def _child_main():
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (CHILD_MEMORY, CHILD_MEMORY))
        resource.setrlimit(resource.RLIMIT_CPU, (CHILD_TIMEOUT, CHILD_TIMEOUT + 1))
    except (ImportError, ValueError, OSError):      # Windows has no resource module; the parent's timeout still applies
        pass
    max_pages, strict = int(sys.argv[1]) if len(sys.argv) > 1 else 30, sys.argv[2:3] == ["strict"]
    raw = sys.stdin.buffer.read()
    if not strict:
        sys.stdout.write(json.dumps(extract_pages(raw, max_pages)))       # ASCII-only: safe on any console code page
        return
    try:
        sys.stdout.write(json.dumps({"pages": extract_pages(raw, max_pages, strict=True)}))
    except Refused as ex:
        sys.stdout.write(json.dumps({"error": "unreadable" if str(ex) == "budget" else str(ex)}))


if __name__ == "__main__":
    _child_main()
