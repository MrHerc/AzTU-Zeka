"""A teaching document's figure, cleaned before it is kept (Task 53, F11, SA-C17, SA-C18). Pure: bytes in, bytes out.

A whitelist, not a blacklist. PNG keeps IHDR, PLTE, tRNS, gAMA, cHRM, sRGB, iCCP, pHYs, IDAT and IEND; every other
chunk (tEXt, iTXt, zTXt, eXIf, tIME, …) and every byte after IEND goes; an animated PNG (acTL) is refused. JPEG keeps
APP0 (JFIF), APP2 (the ICC profile), APP14 (Adobe) and the image's own segments; APP1 (EXIF with the phone's GPS, XMP),
APP13 (IPTC), comments and every other APPn go, and every byte after EOI. A side over MAX_SIDE pixels, an area over
MAX_AREA, a broken checksum or a structure the reader does not follow is refused: the file is not kept. Known limit
(R6): EXIF's orientation goes too, so a phone picture may show turned; the editor shows the preview.
"""
from __future__ import annotations

import struct
import zlib

MAX_SIDE, MAX_AREA = 6000, 24_000_000
PNG_SIG = b"\x89PNG\r\n\x1a\n"
PNG_KEEP = frozenset((b"IHDR", b"PLTE", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"pHYs", b"IDAT", b"IEND"))
JPEG_KEEP_APP = frozenset((0xE0, 0xE2, 0xEE))
# start-of-frame markers that carry the image's size (C4 is DHT, C8 reserved, CC is DAC)
SOF = frozenset((0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF))


class Bad(Exception):
    """Why the file is refused: ``code`` is broken, animated or too_large."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _size_ok(w: int, h: int):
    if not (1 <= w <= MAX_SIDE and 1 <= h <= MAX_SIDE) or w * h > MAX_AREA:
        raise Bad("too_large")


def png(data: bytes) -> bytes:
    if not data.startswith(PNG_SIG):
        raise Bad("broken")
    out, pos, first, idat = [PNG_SIG], len(PNG_SIG), True, False
    while True:
        if pos + 12 > len(data):
            raise Bad("broken")
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        end = pos + 12 + n
        if n > 2 ** 31 - 1 or end > len(data):
            raise Bad("broken")
        body = data[pos + 8:pos + 8 + n]
        if struct.unpack(">I", data[pos + 8 + n:end])[0] != zlib.crc32(kind + body) & 0xFFFFFFFF:
            raise Bad("broken")
        if first:
            if kind != b"IHDR" or n != 13:
                raise Bad("broken")
            _size_ok(*struct.unpack(">II", body[:8]))
            first = False
        if kind in (b"acTL", b"fcTL", b"fdAT"):
            raise Bad("animated")
        idat = idat or kind == b"IDAT"
        if kind in PNG_KEEP:
            out.append(data[pos:end])
        pos = end
        if kind == b"IEND":
            break
    if not idat:
        raise Bad("broken")
    return b"".join(out)                     # whatever follows IEND (a ZIP, an HTML page) is not kept


def jpeg(data: bytes) -> bytes:
    if not data.startswith(b"\xff\xd8"):
        raise Bad("broken")
    out, pos, sized = [b"\xff\xd8"], 2, False
    while True:
        while pos < len(data) and data[pos] == 0xFF and pos + 1 < len(data) and data[pos + 1] == 0xFF:
            pos += 1                         # fill bytes before a marker
        if pos + 2 > len(data) or data[pos] != 0xFF:
            raise Bad("broken")
        m = data[pos + 1]
        if m == 0xD9:                        # EOI: whatever follows is not kept
            out.append(b"\xff\xd9")
            break
        if 0xD0 <= m <= 0xD7 or m in (0x01, 0xD8):
            raise Bad("broken")              # a restart or start marker outside a scan
        if pos + 4 > len(data):
            raise Bad("broken")
        n = struct.unpack(">H", data[pos + 2:pos + 4])[0]
        end = pos + 2 + n
        if n < 2 or end > len(data):
            raise Bad("broken")
        if m in SOF:
            if n < 8:
                raise Bad("broken")
            h, w = struct.unpack(">HH", data[pos + 5:pos + 9])
            _size_ok(w, h)
            sized = True
        keep = not (0xE0 <= m <= 0xEF or m == 0xFE) or m in JPEG_KEEP_APP
        if keep:
            out.append(data[pos:end])
        pos = end
        if m == 0xDA:                        # a scan: its entropy-coded data runs to the next marker that is not a
            start = pos                      # stuffed zero or a restart
            while True:
                i = data.find(b"\xff", pos)
                if i < 0 or i + 1 >= len(data):
                    raise Bad("broken")
                nxt = data[i + 1]
                if nxt == 0x00 or 0xD0 <= nxt <= 0xD7 or nxt == 0xFF:
                    pos = i + (1 if nxt == 0xFF else 2)
                    continue
                out.append(data[start:i])
                pos = i
                break
    if not sized:
        raise Bad("broken")
    return b"".join(out)


def clean(kind: str, data: bytes) -> bytes:
    """The figure's bytes without what the whitelist does not keep: ``kind`` is png or jpg (the name and magic checks
    of classwork chose it). Raises Bad."""
    if kind == "png":
        return png(data)
    if kind == "jpg":
        return jpeg(data)
    raise Bad("broken")


def mime(data: bytes) -> str | None:
    """The served type, from the bytes themselves (SA-C16), never from the name."""
    if data.startswith(PNG_SIG):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None
