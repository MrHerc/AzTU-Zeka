"""Task 53 (C-06, F11, SA-C17, SA-C18): a figure's metadata is cut by a whitelist before it is kept: a phone picture's
GPS, XMP and IPTC, a PNG's text chunks and whatever follows the image's end go; an animated, oversized or broken image
is refused."""
import struct
import zlib
from pathlib import Path

import pytest

from zeka.modules.content import images

ROOT = Path(__file__).resolve().parents[2]


def chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)


def png(w=2, h=2, extra=b"", before_idat=b"") -> bytes:
    """A 2×2 picture whose header names ``w``×``h`` (a huge header needs no huge body to be refused)."""
    raw = b"".join(b"\x00" + b"\x00\x80\xff" * 2 for _ in range(2))
    return (images.PNG_SIG + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + before_idat
            + chunk(b"IDAT", zlib.compress(raw)) + extra + chunk(b"IEND", b""))


def segment(marker: int, body: bytes) -> bytes:
    return bytes((0xFF, marker)) + struct.pack(">H", len(body) + 2) + body


def jpeg(w=16, h=8, app=b"", tail=b"") -> bytes:
    sof = segment(0xC0, b"\x08" + struct.pack(">HH", h, w) + b"\x01\x01\x11\x00")
    scan = b"\x12\x34\xff\x00\x56\xff\xd0\x78\x9a"           # a stuffed FF00 and a restart marker inside the entropy data
    return (b"\xff\xd8" + segment(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00") + app
            + segment(0xDB, b"\x00" + bytes(64)) + sof + segment(0xC4, b"\x00" + bytes(16) + b"\x01")
            + segment(0xDA, b"\x01\x01\x00\x00\x3f\x00") + scan + b"\xff\xd9" + tail)


def png_chunks(data: bytes) -> list[bytes]:
    out, pos = [], 8
    while pos < len(data):
        n = struct.unpack(">I", data[pos:pos + 4])[0]
        out.append(data[pos + 4:pos + 8])
        pos += 12 + n
    return out


def test_png_text_exif_and_a_trailing_page_are_cut_and_the_image_stays():
    gps = b"GPSLatitude 40.4093 N"
    dirty = png(before_idat=chunk(b"tEXt", b"Comment\x00<script>alert(1)</script>") + chunk(b"eXIf", b"MM\x00*" + gps)
                + chunk(b"iTXt", b"XML:com.adobe.xmp\x00\x00\x00\x00\x00<x:xmpmeta/>") + chunk(b"zTXt", b"Raw\x00\x00" + zlib.compress(b"exif"))
                + chunk(b"tIME", bytes(7)) + chunk(b"pHYs", bytes(9)))
    dirty += b"<html><script>alert(1)</script></html>"
    out = images.clean("png", dirty)
    assert png_chunks(out) == [b"IHDR", b"pHYs", b"IDAT", b"IEND"]
    for leak in (gps, b"script", b"xmpmeta", b"html"):
        assert leak not in out
    assert out.endswith(chunk(b"IEND", b""))
    assert images.clean("png", out) == out                              # cleaning twice changes nothing


def test_a_real_png_keeps_its_pixels():
    for f in (ROOT / "frontend" / "img" / "brand").glob("*.png"):
        data = f.read_bytes()
        out = images.clean("png", data)
        idat = lambda d: b"".join(d[p + 8:p + 8 + struct.unpack(">I", d[p:p + 4])[0]] for p in _offsets(d) if d[p + 4:p + 8] == b"IDAT")  # noqa: E731
        assert zlib.decompress(idat(out)) == zlib.decompress(idat(data)), f.name
        assert images.mime(out) == "image/png"


def _offsets(d: bytes):
    pos = 8
    while pos < len(d):
        yield pos
        pos += 12 + struct.unpack(">I", d[pos:pos + 4])[0]


@pytest.mark.parametrize("data, code", [
    (png(extra=chunk(b"acTL", bytes(8))), "animated"),
    (png(w=60000, h=60000), "too_large"),
    (png(w=6000, h=4001), "too_large"),
    (png()[:-6], "broken"),
    (png().replace(b"IDAT", b"IDAU", 1), "broken"),                     # its checksum no longer matches
    (images.PNG_SIG + chunk(b"IEND", b""), "broken"),
    (b"<html>not a png</html>", "broken"),
])
def test_a_png_that_is_not_kept(data, code):
    with pytest.raises(images.Bad) as ex:
        images.clean("png", data)
    assert ex.value.code == code


def test_jpeg_exif_gps_xmp_iptc_and_comments_are_cut_and_a_zip_tail_goes():
    app = (segment(0xE1, b"Exif\x00\x00MM\x00*GPSLatitude 40.4093") + segment(0xE1, b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta/>")
           + segment(0xED, b"Photoshop 3.0\x008BIM caption") + segment(0xFE, b"secret comment") + segment(0xE2, b"ICC_PROFILE\x00\x01\x01")
           + segment(0xEE, b"Adobe\x00\x64\x00\x00\x00\x00\x01") + segment(0xE5, b"vendor"))
    dirty = jpeg(app=app, tail=b"PK\x03\x04zip payload")
    out = images.clean("jpg", dirty)
    for leak in (b"Exif", b"GPS", b"xmpmeta", b"Photoshop", b"secret comment", b"vendor", b"PK\x03\x04"):
        assert leak not in out, leak
    assert b"JFIF" in out and b"ICC_PROFILE" in out and b"Adobe" in out
    assert out.endswith(b"\x12\x34\xff\x00\x56\xff\xd0\x78\x9a\xff\xd9")     # the scan's data whole, then EOI
    assert out == images.clean("jpg", jpeg(app=segment(0xE2, b"ICC_PROFILE\x00\x01\x01") + segment(0xEE, b"Adobe\x00\x64\x00\x00\x00\x00\x01")))
    assert images.mime(out) == "image/jpeg"


@pytest.mark.parametrize("data, code", [
    (jpeg(w=60000, h=60000), "too_large"),
    (jpeg(w=5000, h=5000), "too_large"),
    (jpeg()[:-30], "broken"),
    (b"\xff\xd8" + segment(0xE0, b"JFIF\x00") + b"\xff\xd9", "broken"),             # no frame: no size
    (b"\xff\xd8\xff\xe0\x00", "broken"),
    (b"GIF89a", "broken"),
])
def test_a_jpeg_that_is_not_kept(data, code):
    with pytest.raises(images.Bad) as ex:
        images.clean("jpg", data)
    assert ex.value.code == code


def test_another_kind_is_refused_and_the_type_comes_from_the_bytes():
    with pytest.raises(images.Bad):
        images.clean("pdf", b"%PDF-1.4")
    assert images.mime(b"<svg/>") is None and images.mime(png()) == "image/png"
