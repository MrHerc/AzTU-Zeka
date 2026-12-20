"""Task 50 (CW-09; decision 12, SA-14, SA-16): what a classwork file may be. Each rule has a file it accepts and one it
refuses. Archives are read by hand from their end record before anything is unpacked: the 22 MB ZIP of 500 000 empty
entries that kept zipfile busy for 15 s (P-4) is refused in milliseconds, and a member that unpacks past its declared
size is refused within the 20 MB budget. The files are built here, never stored in the repository."""
import io
import struct
import time
import tracemalloc
import zipfile
import zlib

import pytest

from zeka.legacy.store import clean_name, demo_pdf
from zeka.modules.classwork import filecheck

CT = ('<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
      '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
MAIN = {"docx": "word/document.xml", "pptx": "ppt/presentation.xml", "xlsx": "xl/workbook.xml"}
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


def zipped(members: dict, method=zipfile.ZIP_DEFLATED) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", method) as z:
        for name, data in members.items():
            z.writestr(name, data)
    return b.getvalue()


def ooxml(kind="docx", types=CT, **extra) -> bytes:
    return zipped({"[Content_Types].xml": types, MAIN[kind]: "<x/>", **{k.replace("__", "/"): v for k, v in extra.items()}})


def check(name: str, data: bytes):
    return filecheck.check(io.BytesIO(data), name, len(data))


def refused(name: str, data: bytes, words: str) -> bool:
    kind, reason = check(name, data)
    return kind == "" and reason is not None and words in reason["az"]


def directory(data: bytes) -> list[int]:
    """The offsets of the central directory's entries."""
    end = data.rfind(b"PK\x05\x06")
    count, _, start = struct.unpack_from("<H2L", data, end + 10)
    out, pos = [], start
    for _ in range(count):
        out.append(pos)
        nlen, xlen, clen = struct.unpack_from("<3H", data, pos + 28)
        pos += 46 + nlen + xlen + clen
    return out


def patch(data: bytes, fmt: str, offset: int, *values) -> bytes:
    b = bytearray(data)
    struct.pack_into(fmt, b, offset, *values)
    return bytes(b)


@pytest.mark.parametrize("name,data", [
    ("hesabat.pdf", demo_pdf(["Hesabat"])), ("sxem.png", PNG), ("foto.jpg", JPG), ("foto.jpeg", JPG),
    ("hesabat.docx", ooxml("docx")), ("slayd.pptx", ooxml("pptx")), ("cədvəl.xlsx", ooxml("xlsx")),
    ("layihə.zip", zipped({"src/main.py": "print(1)\n", "docs/hesabat.docx": ooxml(), "README.md": "# Layihə\n", "lib/": ""})),
    ("qeyd.txt", b"Ohm qanunu: R = U / I\n"), ("README.md", "\ufeff# BOM ilə\n".encode()), ("data.csv", b"a,b\n1,2\n"),
    ("main.py", b"#!/usr/bin/env python3\nprint('salam')\n"), ("a.c", b"int main(){}\n"), ("a.cpp", b"int main(){}\n"),
    ("a.h", b"#pragma once\n"), ("Main.java", b"class Main {}\n"), ("f.m", b"x = 1;\n"),
    ("dəftər.ipynb", b'{"cells": [], "nbformat": 4}'), ("boş.zip", zipped({}))])
def test_a_file_whose_content_is_what_its_name_says_is_accepted(name, data):
    assert check(name, data) == (filecheck.KINDS[filecheck.extension(name)], None)


@pytest.mark.parametrize("name", ["virus.exe", "skript.ps1", "a.bat", "a.vbs", "a.js", "a.jar", "a.msi", "a.sh", "a.dll"])
def test_a_program_s_name_is_refused_before_a_byte_is_read(name):
    assert filecheck.name_problem(name)[1]["az"] == "Proqram və skript faylları qəbul olunmur"


@pytest.mark.parametrize("name", ["hesabat.docm", "cədvəl.xlsm", "slayd.pptm"])
def test_a_macro_enabled_name_is_refused(name):
    assert "Makroslu" in filecheck.name_problem(name)[1]["az"]


@pytest.mark.parametrize("name", ["şəkil.svg", "səhifə.html", "a", "arxiv.rar", "a.7z", ".pdf"])
def test_a_type_off_the_list_is_refused(name):
    assert filecheck.name_problem(name)[1] is not None


def test_a_program_named_as_a_document_is_refused():
    pe = b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 100
    assert refused("hesabat.pdf", pe, "Proqram") and refused("a.exe.pdf", pe, "Proqram")
    assert refused("foto.png", b"\x7fELF\x02\x01\x01" + b"\x00" * 50, "Proqram")


def test_a_content_that_is_not_its_type_is_refused():
    assert refused("hesabat.docx", demo_pdf(["x"]), "uyğun deyil"), "a PDF named .docx"
    assert refused("hesabat.pdf", ooxml(), "uyğun deyil")
    assert refused("foto.png", JPG, "uyğun deyil")
    assert refused("hesabat.docx", zipped({"[Content_Types].xml": CT}), "uyğun deyil"), "no main part"
    assert refused("slayd.pptx", ooxml("docx"), "uyğun deyil"), "a Word document named .pptx"
    assert refused("dəftər.ipynb", b"print(1)", "uyğun deyil")


def test_text_must_be_utf8_without_nul_bytes():
    assert refused("main.py", b"print(1)\x00\x00", "ikili məzmun"), "NUL bytes in a .py"
    assert refused("qeyd.txt", "Əlaqə".encode("cp1254", "replace") + b"\xe7\xfe", "UTF-8")
    big = ("ə" * 400_000).encode() + b"\n"            # a multi-byte character across the 1 MB read boundary
    assert check("böyük.txt", big) == ("text", None)


def test_a_document_with_macros_is_refused():
    assert refused("hesabat.docx", ooxml(**{"word__vbaProject.bin": b"\xd0\xcf\x11\xe0"}), "Makroslu")
    macro_types = CT.replace("document.main+xml", "document.macroEnabled.main+xml")
    assert refused("hesabat.docx", ooxml(types=macro_types), "Makroslu")
    assert refused("layihə.zip", zipped({"hesabat.docm": b"x"}), "Makroslu"), "a macro document inside an archive"
    assert refused("layihə.zip", zipped({"a/hesabat.docx": ooxml(**{"word__vbaProject.bin": b"x"})}), "Makroslu"), "and one level deeper"


def test_an_archive_holding_a_program_is_refused():
    assert refused("layihə.zip", zipped({"setup.exe": b"MZ"}), "proqram")
    assert check("layihə.zip", zipped({"web/app.js": b"1;", "build.sh": b"make\n", "lib/gradle-wrapper.jar": b"PK"}))[1] is None, \
        "source code a project needs is not a Windows program"


def test_the_member_count_and_the_unpacked_size_have_limits():
    assert refused("çox.zip", zipped({f"f{i}.txt": b"" for i in range(1001)}, zipfile.ZIP_STORED), "1000 fayl")
    assert check("az.zip", zipped({f"f{i}.txt": b"" for i in range(1000)}, zipfile.ZIP_STORED))[1] is None
    data = zipped({"a.bin": b"x" * 1000, "b.bin": b"y" * 1000}, zipfile.ZIP_STORED)
    a, b = directory(data)
    big = patch(patch(data, "<L", a + 24, 100 * 2 ** 20), "<L", b + 24, 100 * 2 ** 20 + 1)     # 201 MB declared
    assert refused("böyük.zip", big, "200 MB")


def test_the_compression_ratio_has_a_limit():
    data = zipped({"a.bin": bytes(range(256)) * 6144}, zipfile.ZIP_STORED)        # 1.5 MB stored
    (a,) = directory(data)
    csize = struct.unpack_from("<L", data, a + 20)[0]
    assert refused("sıx.zip", patch(data, "<L", a + 24, csize * 101), "sıxılıb"), "ratio 101"
    assert check("sıx.zip", patch(data, "<L", a + 24, csize * 99))[1] is None, "ratio 99"
    bomb = zipped({"z.bin": b"\x00" * (30 * 2 ** 20)})                              # a real one: about 1000 to 1
    assert refused("bomba.zip", bomb, "sıxılıb")


def test_archives_nest_two_levels_at_most():
    inner = zipped({"c.txt": b"c"})
    assert check("iki.zip", zipped({"b.zip": inner}))[1] is None
    assert refused("üç.zip", zipped({"b.zip": zipped({"c.zip": inner})}), "2 səviyyə")


@pytest.mark.parametrize("name", ["../../etc/passwd", "/etc/passwd", "C:\\Windows\\a.txt", "a/../../b.txt", "..\\b.txt"])
def test_a_path_that_climbs_out_is_refused(name):
    assert refused("yol.zip", zipped({name: b"x"}), "təhlükəli")


def test_an_encrypted_member_a_link_zip64_and_more_disks_are_refused():
    data = zipped({"a.txt": b"x"})
    (a,) = directory(data)
    flags = struct.unpack_from("<H", data, a + 8)[0]
    assert refused("şifrə.zip", patch(data, "<H", a + 8, flags | 1), "Şifrəli")
    assert refused("link.zip", patch(data, "<L", a + 38, 0o120777 << 16), "təhlükəli")
    end = data.rfind(b"PK\x05\x06")
    zip64 = data[:end] + b"PK\x06\x07" + b"\x00" * 16 + data[end:]
    assert refused("z64.zip", zip64, "ZIP64")
    assert refused("disk.zip", patch(data, "<H", end + 4, 1), "Çox hissəli")
    assert refused("kəsik.zip", data[:-30], "pozulub")


def test_a_member_that_unpacks_past_its_declared_size_is_refused_within_the_budget():
    """A docx whose content types say 1 KB and unpack to 300 MB: refused after reading 1 KB of them."""
    z = zlib.compressobj(9, zlib.DEFLATED, -15)
    body = b"".join(z.compress(b" " * 2 ** 20) for _ in range(300)) + z.flush()
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_STORED) as f:
        f.writestr(MAIN["docx"], "<x/>")
        f.writestr("[Content_Types].xml", b"0" * len(body))       # the room for the deflated 300 MB
    data = bytearray(b.getvalue())
    local = data.find(b"PK\x03\x04", data.find(b"PK\x03\x04") + 4)
    start = local + 30 + len(b"[Content_Types].xml")
    data[start:start + len(body)] = body
    struct.pack_into("<H", data, local + 8, 8)                    # deflated
    _, entry = directory(bytes(data))
    struct.pack_into("<H", data, entry + 10, 8)
    struct.pack_into("<L", data, entry + 24, 1024)                # 1 KB declared
    t = time.perf_counter()
    assert refused("bomba.docx", bytes(data), "göstərildiyindən böyük")
    assert time.perf_counter() - t < 1
    struct.pack_into("<L", data, entry + 24, 21 * 2 ** 20)        # declared past the 20 MB budget
    assert refused("bomba.docx", bytes(data), "çox böyükdür")


def test_a_local_header_naming_another_file_is_refused():
    data = zipped({"[Content_Types].xml": CT, MAIN["docx"]: "<x/>"})
    first = data.find(b"PK\x03\x04")
    data = data[:first + 30] + b"[Content_Types].xmL" + data[first + 30 + 19:]
    assert refused("gizli.docx", data, "pozulub")


def p4(n: int = 500_000, zip64: bool = True) -> bytes:
    """P-4 of the security amendments: 500 000 empty entries of one local header, a ZIP64 archive of about 22 MB."""
    body = struct.pack("<4s5H3L2H", b"PK\x03\x04", 20, 0, 0, 0, 0, 0, 0, 0, 0, 0)
    cd = struct.pack("<4s6H3L5H2L", b"PK\x01\x02", 20, 20, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0) * n
    if not zip64:
        return body + cd + struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, n, n, len(cd), len(body), 0)
    eocd64 = struct.pack("<4sQ2H2L4Q", b"PK\x06\x06", 44, 45, 45, 0, 0, n, n, len(cd), len(body))
    locator = struct.pack("<4sLQL", b"PK\x06\x07", 0, len(body) + len(cd), 1)
    eocd = struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, 0xFFFF, 0xFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0)
    return body + cd + eocd64 + locator + eocd


def test_the_p4_archive_is_refused_in_milliseconds_and_little_memory():
    data = p4()
    assert len(data) > 20 * 2 ** 20
    fp = io.BytesIO(data)
    tracemalloc.start()
    t = time.perf_counter()
    kind, reason = filecheck.check(fp, "p4.zip", len(data))
    elapsed = time.perf_counter() - t
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert kind == "" and "ZIP64" in reason["az"]
    assert elapsed < 0.2 and peak < 20 * 2 ** 20, (elapsed, peak)
    t = time.perf_counter()
    assert refused("çox.zip", p4(65535, zip64=False), "1000 fayl") and time.perf_counter() - t < 0.2, "the count before the directory"


def test_the_size_limits_of_a_file():
    assert refused("boş.pdf", b"", "boşdur")
    big = io.BytesIO(b"%PDF-1.4\n")
    assert "25 MB" in filecheck.check(big, "a.pdf", filecheck.MAX_FILE + 1)[1]["az"]


@pytest.mark.parametrize("raw,clean", [
    ("a.pdf\r\nX: y", "a.pdf__X_ y"), ("evil\u202efdp.exe", "evil_fdp.exe"), ("a.pdf.exe", "a.pdf.exe"), ("a.pdf.", "a.pdf"),
    ("../../a.pdf", "a.pdf"), ("C:\\Users\\a.pdf", "a.pdf"), ("hesabat (son).docx", "hesabat (son).docx"), ("  .pdf", ".pdf"),
    ("Əliyev_Ə.docx", "Əliyev_Ə.docx")])
def test_a_name_is_cleaned_by_the_one_cleaner(raw, clean):
    """SA-16: controls, direction marks and line breaks become "_", only the last part of a path stays, no dot at the end."""
    assert clean_name(raw) == clean


def test_a_long_name_keeps_its_extension_and_a_tricky_one_is_refused_by_its_last():
    name = clean_name("a" * 300 + ".pdf")
    assert len(name) <= 120 and name.endswith(".pdf")
    for tricky in ("a.pdf\r\nX: y", "evil\u202efdp.exe", "a.pdf.exe", ".pdf"):
        assert filecheck.name_problem(clean_name(tricky))[1] is not None, tricky
