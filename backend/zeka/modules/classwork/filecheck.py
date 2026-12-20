"""What a classwork file may be (Task 50, CW-09: decision 12, SA-14, SA-16). Pure: it reads only the open file it is given;
no database, no network, no clock.

A file is taken by its last extension, which must be on the list below, and its content must be what the extension says:
the magic bytes of a PDF, a PNG or a JPEG; a ZIP package with the main part of a Word, PowerPoint or Excel document; UTF-8
text without NUL bytes. A program (a PE, ELF or Mach-O file) is refused whatever its name, and so is an Office document
with macros (``vbaProject.bin``, a macro-enabled content type or a .docm, .xlsm or .pptm part).

An archive is never unpacked on the server. Its end record and central directory are read by hand before anything else
(SA-14): at most ``ZIP_MEMBERS`` entries and a directory of at most ``ZIP_DIRECTORY`` bytes, one disk, no ZIP64. Its
entries may not be encrypted, symbolic links, absolute or climb out with ``..``; their declared sizes may add up to
``ZIP_UNPACKED`` at most, at a compression ratio of ``ZIP_RATIO`` at most. Only what must be looked into is decompressed,
and only within ``READ_BUDGET`` bytes in all: an Office document's content types and an archive held inside the archive
(down to ``ZIP_DEPTH`` levels). A member that decompresses to more than its entry says is refused: the directory's sizes
are the uploader's claim. The checks find no virus: a file that passes is "not scanned", never "clean".
"""
from __future__ import annotations

import codecs
import io
import struct
import zlib
from typing import BinaryIO

from ...core.i18n import E

MAX_FILE = 25 * 1024 * 1024
# extension -> what the content must be
KINDS = {"pdf": "pdf", "png": "png", "jpg": "jpg", "jpeg": "jpg", "docx": "docx", "pptx": "pptx", "xlsx": "xlsx", "zip": "zip",
         "txt": "text", "md": "text", "csv": "text", "py": "text", "c": "text", "cpp": "text", "h": "text", "java": "text", "m": "text",
         "ipynb": "ipynb"}
MIME = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "zip": "application/zip", "text": "text/plain",
        "ipynb": "application/x-ipynb+json"}
SHOWN = "PDF, DOCX, PPTX, XLSX, TXT, MD, CSV, ZIP, PY, C, CPP, H, JAVA, M, IPYNB, PNG, JPG"
MACRO = frozenset({"docm", "dotm", "xlsm", "xltm", "xlam", "pptm", "potm", "ppsm", "ppam", "sldm"})
# a program or a script Windows runs on a double click: refused by name inside an archive too
RUNS = frozenset({"exe", "dll", "bat", "cmd", "com", "scr", "msi", "ps1", "vbs", "vbe", "wsf", "wsh", "hta", "lnk", "pif", "cpl", "jse"})
EXECUTABLE = RUNS | {"js", "jar", "sh", "apk", "app", "elf", "bin", "run"}
PROGRAM = (b"MZ", b"\x7fELF", b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")
OOXML_MAIN = {"docx": "word/document.xml", "pptx": "ppt/presentation.xml", "xlsx": "xl/workbook.xml"}
NESTED = frozenset({"zip", "docx", "pptx", "xlsx"})
ZIP_MEMBERS = 1000
ZIP_DIRECTORY = 1024 * 1024
ZIP_UNPACKED = 200 * 1024 * 1024
ZIP_RATIO = 100
ZIP_DEPTH = 2
READ_BUDGET = 20 * 1024 * 1024
CHUNK = 1024 * 1024


class Refused(Exception):
    """The file is refused; ``reason`` is the translated message (an i18n dict)."""

    def __init__(self, reason: dict):
        super().__init__(reason)
        self.reason = reason


def extension(name: str) -> str:
    """The last extension of a cleaned file name, lower case ('' without one)."""
    stem, dot, ext = name.rpartition(".")
    return ext.lower() if dot and stem else ""


def name_problem(name: str) -> tuple[str, dict | None]:
    """(the kind the name asks for, None) or ('', the reason it is refused): before a byte of the file is read."""
    ext = extension(name)
    if not name:
        return "", E("Faylın adı düzgün deyil")
    if ext in MACRO:
        return "", E("Makroslu sənədlər qəbul olunmur: faylı makrossuz formatda (DOCX, PPTX, XLSX) saxlayın")
    if ext in EXECUTABLE:
        return "", E("Proqram və skript faylları qəbul olunmur")
    if ext not in KINDS:
        return "", E("Bu fayl növü qəbul olunmur. Qəbul olunanlar: {list}", list=SHOWN)
    return KINDS[ext], None


def check(fp: BinaryIO, name: str, size: int) -> tuple[str, dict | None]:
    """(kind, None) when the file at ``fp`` (``size`` bytes) may be kept as ``name``; else ('', the reason)."""
    kind, problem = name_problem(name)
    if problem:
        return "", problem
    try:
        if size <= 0:
            raise Refused(E("Fayl boşdur"))
        if size > MAX_FILE:
            raise Refused(E("Fayl çox böyükdür (maks. {n} MB)", n=MAX_FILE // (1024 * 1024)))
        fp.seek(0)
        head = fp.read(8)
        if kind not in ("text", "ipynb") and head.startswith(PROGRAM):     # a text file is refused by its NUL bytes
            raise Refused(E("Proqram və skript faylları qəbul olunmur"))
        if kind == "pdf" and not head.startswith(b"%PDF-"):
            raise Refused(_mismatch(name))
        if kind == "png" and head != b"\x89PNG\r\n\x1a\n":
            raise Refused(_mismatch(name))
        if kind == "jpg" and not head.startswith(b"\xff\xd8\xff"):
            raise Refused(_mismatch(name))
        if kind in ("text", "ipynb"):
            _text(fp, kind == "ipynb", name)
        if kind in ("zip", "docx", "pptx", "xlsx"):
            if not head.startswith((b"PK\x03\x04", b"PK\x05\x06")):
                raise Refused(_mismatch(name))
            _zip(fp, size, kind, 1, [READ_BUDGET])
    except Refused as ex:
        return "", ex.reason
    return kind, None


def _mismatch(name: str) -> dict:
    return E("Faylın məzmunu onun növünə ({ext}) uyğun deyil", ext=extension(name).upper())


def _text(fp: BinaryIO, notebook: bool, name: str):
    """UTF-8 (with or without its BOM), no NUL byte; a notebook is a JSON object."""
    fp.seek(0)
    dec = codecs.getincrementaldecoder("utf-8")()
    first = True
    while True:
        chunk = fp.read(CHUNK)
        if b"\x00" in chunk:
            raise Refused(E("Mətn faylında ikili məzmun var: faylın növünü yoxlayın"))
        try:
            text = dec.decode(chunk, final=not chunk)
        except UnicodeDecodeError:
            raise Refused(E("Mətn faylı UTF-8 kodlaşmasında olmalıdır")) from None
        if first and text:
            first = False
            if notebook and not text.lstrip("\ufeff \t\r\n").startswith("{"):
                raise Refused(_mismatch(name))
        if not chunk:
            return


# ---------------------------------------------------------------- archives
def _broken() -> Refused:
    return Refused(E("Arxiv pozulub və ya oxunmur"))


def _zip(fp: BinaryIO, size: int, kind: str, depth: int, budget: list[int]):
    entries = _directory(fp, size)
    names = {e["name"].lower(): e for e in entries}
    total_u = sum(e["usize"] for e in entries)
    total_c = sum(e["csize"] for e in entries)
    if total_u > ZIP_UNPACKED:
        raise Refused(E("Arxivin açılmış ölçüsü {n} MB-dan çox ola bilməz", n=ZIP_UNPACKED // (1024 * 1024)))
    if (total_u > CHUNK and total_u > ZIP_RATIO * max(total_c, 1)) or \
            any(e["usize"] > CHUNK and e["usize"] > ZIP_RATIO * max(e["csize"], 1) for e in entries):
        raise Refused(E("Arxiv həddən artıq sıxılıb: belə fayl qəbul olunmur"))
    for e in entries:
        base = e["name"].rstrip("/").rsplit("/", 1)[-1].lower()
        ext = extension(base)
        if base == "vbaproject.bin" or ext in MACRO:
            raise Refused(E("Makroslu sənədlər qəbul olunmur: faylı makrossuz formatda (DOCX, PPTX, XLSX) saxlayın"))
        if ext in RUNS:
            raise Refused(E("Arxivdə proqram və ya skript faylı var: {name}", name=e["name"][-80:]))
    if kind in OOXML_MAIN:
        types = names.get("[content_types].xml")
        if not types or OOXML_MAIN[kind] not in names:
            raise Refused(E("Faylın məzmunu onun növünə ({ext}) uyğun deyil", ext=kind.upper()))
        if b"macroenabled" in _member(fp, size, types, budget).lower():
            raise Refused(E("Makroslu sənədlər qəbul olunmur: faylı makrossuz formatda (DOCX, PPTX, XLSX) saxlayın"))
    for e in entries:
        ext = extension(e["name"].rstrip("/").rsplit("/", 1)[-1])
        if ext not in NESTED or e["name"].endswith("/"):
            continue
        if depth >= ZIP_DEPTH:
            raise Refused(E("Arxivin içində ən çox {n} səviyyə arxiv ola bilər", n=ZIP_DEPTH))
        data = _member(fp, size, e, budget)
        if not data.startswith((b"PK\x03\x04", b"PK\x05\x06")):
            if ext == "zip":
                raise _broken()
            continue                                      # a broken document inside an archive is its author's problem
        _zip(io.BytesIO(data), len(data), ext, depth + 1, budget)


def _directory(fp: BinaryIO, size: int) -> list[dict]:
    """The central directory's entries, read and bounded by hand before any library touches the file (SA-14)."""
    if size < 22:
        raise _broken()
    tail_len = min(size, 22 + 65535)
    fp.seek(size - tail_len)
    tail = fp.read(tail_len)
    i = tail.rfind(b"PK\x05\x06")
    while i >= 0 and not (i + 22 <= len(tail) and i + 22 + struct.unpack_from("<H", tail, i + 20)[0] == len(tail)):
        i = tail.rfind(b"PK\x05\x06", 0, i)
    if i < 0:
        raise _broken()
    disk, cd_disk, n_disk, n_total, cd_size, cd_off = struct.unpack_from("<4H2L", tail, i + 4)
    end = size - tail_len + i
    if end >= 20:
        fp.seek(end - 20)
        if fp.read(4) == b"PK\x06\x07":
            raise Refused(E("Bu arxiv formatı (ZIP64) qəbul olunmur"))
    if disk != 0 or cd_disk != 0 or n_disk != n_total:
        raise Refused(E("Çox hissəli arxiv qəbul olunmur"))
    if n_total > ZIP_MEMBERS:
        raise Refused(E("Arxivdə ən çox {n} fayl ola bilər", n=ZIP_MEMBERS))
    if cd_size > ZIP_DIRECTORY or cd_off + cd_size > end:
        raise _broken()
    fp.seek(cd_off)
    cd = fp.read(cd_size)
    out, pos = [], 0
    for _ in range(n_total):
        if cd[pos:pos + 4] != b"PK\x01\x02" or pos + 46 > len(cd):
            raise _broken()
        flags, method, crc, csize, usize, nlen, xlen, clen = struct.unpack_from("<2H4x3L3H", cd, pos + 8)
        eattr, loff = struct.unpack_from("<2L", cd, pos + 38)
        raw = cd[pos + 46:pos + 46 + nlen]
        pos += 46 + nlen + xlen + clen
        if pos > len(cd) or len(raw) != nlen:
            raise _broken()
        if 0xFFFFFFFF in (csize, usize, loff):
            raise Refused(E("Bu arxiv formatı (ZIP64) qəbul olunmur"))
        if flags & 0x1:
            raise Refused(E("Şifrəli arxiv qəbul olunmur"))
        if (eattr >> 16) & 0o170000 == 0o120000:
            raise Refused(E("Arxivdə təhlükəli fayl yolu var"))
        name = raw.decode("utf-8" if flags & 0x800 else "cp437", "replace")
        path = name.replace("\\", "/")
        if "\x00" in path or path.startswith("/") or (len(path) > 1 and path[1] == ":") or ".." in path.split("/"):
            raise Refused(E("Arxivdə təhlükəli fayl yolu var"))
        if loff >= cd_off:
            raise _broken()
        out.append({"name": path, "raw": raw, "method": method, "crc": crc, "csize": csize, "usize": usize, "offset": loff})
    if pos != len(cd):
        raise _broken()
    return out


def _member(fp: BinaryIO, size: int, e: dict, budget: list[int]) -> bytes:
    """One entry's bytes, decompressed within what is left of ``budget`` and never past the size its entry declares."""
    if e["usize"] > budget[0]:
        raise Refused(E("Arxivin içindəki sənədlər yoxlamaq üçün çox böyükdür: onları ayrıca fayl kimi yükləyin"))
    fp.seek(e["offset"])
    head = fp.read(30)
    if len(head) < 30 or head[:4] != b"PK\x03\x04":
        raise _broken()
    nlen, xlen = struct.unpack_from("<2H", head, 26)
    if fp.read(nlen) != e["raw"]:                     # the local header names another file than the directory: a hidden one
        raise _broken()
    start = e["offset"] + 30 + nlen + xlen
    if start + e["csize"] > size:
        raise _broken()
    fp.seek(start)
    cap = e["usize"]
    if e["method"] == 0:
        data = fp.read(e["csize"])
        if len(data) != cap:
            raise _broken()
    elif e["method"] == 8:
        d = zlib.decompressobj(-15)
        buf, left = bytearray(), e["csize"]
        pending = b""
        try:
            while not d.eof:
                if not pending:
                    if not left:
                        break
                    pending = fp.read(min(65536, left))
                    left -= len(pending)
                    if not pending:
                        break
                buf += d.decompress(pending, cap + 1 - len(buf))
                pending = d.unconsumed_tail
                if len(buf) > cap:
                    raise Refused(E("Arxivdəki fayl göstərildiyindən böyük açılır: belə fayl qəbul olunmur"))
        except zlib.error:
            raise _broken() from None
        data = bytes(buf)
        if len(data) != cap:
            raise _broken()
    else:
        raise Refused(E("Arxivin sıxma üsulu tanınmır: faylı adi ZIP kimi saxlayın"))
    if zlib.crc32(data) != e["crc"]:
        raise _broken()
    budget[0] -= len(data)
    return data
