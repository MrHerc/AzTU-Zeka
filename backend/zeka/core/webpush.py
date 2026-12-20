"""Web Push cryptography in pure Python (Task 50, CW-01): no I/O, standard library only.

- P-256 (NIST curve secp256r1): point validation (an uncompressed point on the curve, never the point at infinity or a
  compressed one), key generation from ``secrets``, ECDH, ECDSA with RFC 6979 deterministic nonces.
- HKDF (RFC 5869), AES-128 (FIPS 197), AES-GCM with a 96-bit IV (NIST SP 800-38D).
- RFC 8291 ``aes128gcm`` message encryption for one push subscription, and its decryption (the tests' push service).
- RFC 8292 VAPID: the ``Authorization: vapid t=<JWT>, k=<key>`` header, and its check.

The vectors in tests/vectors/webpush (README: source, licence, SHA-256) pin every part. Big-integer arithmetic is not
constant-time: accepted for a per-message ephemeral key and for the VAPID key, which signs one token per push service
host every few hours (docs/plans/classroom-push-crypto-spike-2026-12-06.md). Errors never carry key or secret bytes.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re
import secrets
import struct

__all__ = ["WebPushError", "b64u", "unb64u", "generate_key", "public_key", "decode_point", "ecdh", "sign", "verify",
           "hkdf", "aes_encrypt_block", "gcm_encrypt", "gcm_decrypt", "encrypt", "decrypt", "vapid_header", "vapid_verify"]


class WebPushError(ValueError):
    """A key, message or token that is refused; the text names the rule, never the data."""


# ---------------------------------------------------------------- base64url (RFC 4648 §5)
_B64U = re.compile(r"[A-Za-z0-9_-]*={0,2}")


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64u(text: str) -> bytes:
    """Strict base64url: its own alphabet only, padding optional."""
    if not isinstance(text, str) or not _B64U.fullmatch(text):
        raise WebPushError("not base64url")
    s = text.rstrip("=")
    if len(s) % 4 == 1:
        raise WebPushError("not base64url")
    try:
        return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    except (binascii.Error, ValueError):
        raise WebPushError("not base64url") from None


# ---------------------------------------------------------------- P-256
P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
G = (0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
     0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5)
_INF = (1, 1, 0)                      # the point at infinity in Jacobian coordinates (Z = 0)


def _on_curve(x: int, y: int) -> bool:
    return 0 <= x < P and 0 <= y < P and (y * y - (x * x * x - 3 * x + B)) % P == 0


def _double(p1):
    x1, y1, z1 = p1
    if not z1 or not y1:
        return _INF
    delta = z1 * z1 % P                                      # dbl-2001-b (a = -3)
    gamma = y1 * y1 % P
    beta = x1 * gamma % P
    alpha = 3 * (x1 - delta) * (x1 + delta) % P
    x3 = (alpha * alpha - 8 * beta) % P
    z3 = ((y1 + z1) ** 2 - gamma - delta) % P
    y3 = (alpha * (4 * beta - x3) - 8 * gamma * gamma) % P
    return x3, y3, z3


def _add(p1, p2):
    """Jacobian + Jacobian (add-2007-bl), every special case handled."""
    x1, y1, z1 = p1
    x2, y2, z2 = p2
    if not z1:
        return p2
    if not z2:
        return p1
    z1z1, z2z2 = z1 * z1 % P, z2 * z2 % P
    u1, u2 = x1 * z2z2 % P, x2 * z1z1 % P
    s1, s2 = y1 * z2 * z2z2 % P, y2 * z1 * z1z1 % P
    h = (u2 - u1) % P
    r = 2 * (s2 - s1) % P
    if not h:
        return _double(p1) if not r else _INF
    i = 4 * h * h % P
    j = h * i % P
    v = u1 * i % P
    x3 = (r * r - j - 2 * v) % P
    y3 = (r * (v - x3) - 2 * s1 * j) % P
    z3 = ((z1 + z2) ** 2 - z1z1 - z2z2) * h % P
    return x3, y3, z3


def _add_affine(p1, x2: int, y2: int):
    """Jacobian + affine (madd-2007-bl)."""
    x1, y1, z1 = p1
    if not z1:
        return x2, y2, 1
    z1z1 = z1 * z1 % P
    u2 = x2 * z1z1 % P
    s2 = y2 * z1 * z1z1 % P
    h = (u2 - x1) % P
    r = 2 * (s2 - y1) % P
    if not h:
        return _double(p1) if not r else _INF
    hh = h * h % P
    i = 4 * hh
    j = h * i % P
    v = x1 * i % P
    x3 = (r * r - j - 2 * v) % P
    y3 = (r * (v - x3) - 2 * y1 * j) % P
    z3 = ((z1 + h) ** 2 - z1z1 - hh) % P
    return x3, y3, z3


def _affine(p1) -> tuple[int, int] | None:
    x, y, z = p1
    if not z:
        return None
    zi = pow(z, -1, P)
    zi2 = zi * zi % P
    return x * zi2 % P, y * zi2 * zi % P


_TABLE: list[list[tuple[int, int]]] = []      # _TABLE[i][j - 1] = j * 16**i * G, affine; built on first use (about 30 ms)


def _table() -> list[list[tuple[int, int]]]:
    if not _TABLE:
        built, base = [], (G[0], G[1], 1)
        for _ in range(64):
            row, acc = [], base
            for _j in range(15):
                pt = _affine(acc)
                assert pt is not None                  # j * 16**i * G with j < 16 is never infinity (G has prime order n)
                row.append(pt)
                acc = _add(acc, base)
            built.append(row)
            base = acc                                 # 16 * base
        _TABLE[:] = built                              # one assignment: two threads building at once leave one table
    return _TABLE


def _mul_g(k: int):
    t = _table()
    acc = _INF
    for i in range(64):
        nib = (k >> (4 * i)) & 15
        if nib:
            x, y = t[i][nib - 1]
            acc = _add_affine(acc, x, y)
    return acc


def _mul(k: int, point: tuple[int, int]):
    """k * point for an arbitrary point: a fixed window of 4 bits."""
    base = (point[0], point[1], 1)
    pre = [_INF, base]
    for _ in range(14):
        pre.append(_add(pre[-1], base))
    acc = _INF
    for i in range(63, -1, -1):
        for _ in range(4):
            acc = _double(acc)
        nib = (k >> (4 * i)) & 15
        if nib:
            acc = _add(acc, pre[nib])
    return acc


def _encode(pt: tuple[int, int]) -> bytes:
    return b"\x04" + pt[0].to_bytes(32, "big") + pt[1].to_bytes(32, "big")


def decode_point(data: bytes) -> tuple[int, int]:
    """An uncompressed P-256 point (65 bytes, 0x04 || X || Y) that lies on the curve; anything else is refused."""
    if not isinstance(data, (bytes, bytearray)) or len(data) != 65 or data[0] != 4:
        raise WebPushError("a P-256 public key is 65 bytes, uncompressed")
    x, y = int.from_bytes(data[1:33], "big"), int.from_bytes(data[33:], "big")
    if not _on_curve(x, y):
        raise WebPushError("the public key is not on the P-256 curve")
    return x, y


def _scalar(d: int) -> int:
    if not isinstance(d, int) or isinstance(d, bool) or not 1 <= d < N:
        raise WebPushError("a private key is an integer in [1, n-1]")
    return d


def generate_key() -> int:
    return secrets.randbelow(N - 1) + 1


def public_key(d: int) -> bytes:
    pt = _affine(_mul_g(_scalar(d)))
    assert pt is not None
    return _encode(pt)


def ecdh(d: int, peer: bytes) -> bytes:
    """The shared secret (X coordinate, 32 bytes) of the private key ``d`` and a peer's public key, validated first."""
    pt = _affine(_mul(_scalar(d), decode_point(peer)))
    if pt is None:
        raise WebPushError("the shared point is the point at infinity")
    return pt[0].to_bytes(32, "big")


def _bits2int(h: bytes) -> int:
    v = int.from_bytes(h, "big")
    return v >> (len(h) * 8 - 256) if len(h) * 8 > 256 else v


def _rfc6979_k(d: int, h: bytes, hash_name: str):
    """RFC 6979 §3.2: the deterministic nonces for ``d`` and the message hash ``h``, in order."""
    x = d.to_bytes(32, "big")
    h1 = (_bits2int(h) % N).to_bytes(32, "big")
    hlen = hashlib.new(hash_name).digest_size
    v, k = b"\x01" * hlen, b"\x00" * hlen
    k = hmac.new(k, v + b"\x00" + x + h1, hash_name).digest()
    v = hmac.new(k, v, hash_name).digest()
    k = hmac.new(k, v + b"\x01" + x + h1, hash_name).digest()
    v = hmac.new(k, v, hash_name).digest()
    while True:
        t = b""
        while len(t) < 32:
            v = hmac.new(k, v, hash_name).digest()
            t += v
        cand = int.from_bytes(t[:32], "big")             # bits2int: the leftmost 256 bits
        if 1 <= cand < N:
            yield cand
        k = hmac.new(k, v + b"\x00", hash_name).digest()
        v = hmac.new(k, v, hash_name).digest()


def sign(d: int, message: bytes, hash_name: str = "sha256") -> tuple[int, int]:
    """ECDSA (r, s) of ``message`` with RFC 6979's nonce: the same key and message always give the same signature."""
    _scalar(d)
    h = hashlib.new(hash_name, message).digest()
    z = _bits2int(h) % N
    for k in _rfc6979_k(d, h, hash_name):
        pt = _affine(_mul_g(k))
        assert pt is not None
        r = pt[0] % N
        if not r:
            continue
        s = pow(k, -1, N) * (z + r * d) % N
        if s:
            return r, s
    raise AssertionError("unreachable")                    # pragma: no cover - the generator never ends


def verify(public: bytes, message: bytes, r: int, s: int, hash_name: str = "sha256") -> bool:
    """ECDSA verification; a malformed key raises, a wrong signature is False."""
    q = decode_point(public)
    if not (1 <= r < N and 1 <= s < N):
        return False
    z = _bits2int(hashlib.new(hash_name, message).digest()) % N
    w = pow(s, -1, N)
    pt = _affine(_add(_mul_g(z * w % N), _mul(r * w % N, q)))
    return pt is not None and pt[0] % N == r


# ---------------------------------------------------------------- HKDF (RFC 5869)
def hkdf_extract(salt: bytes, ikm: bytes, hash_name: str = "sha256") -> bytes:
    return hmac.new(salt or b"\x00" * hashlib.new(hash_name).digest_size, ikm, hash_name).digest()


def hkdf_expand(prk: bytes, info: bytes, length: int, hash_name: str = "sha256") -> bytes:
    hlen = hashlib.new(hash_name).digest_size
    if not 0 <= length <= 255 * hlen:
        raise WebPushError("HKDF output is at most 255 hash lengths")
    out, t, i = b"", b"", 0
    while len(out) < length:
        i += 1
        t = hmac.new(prk, t + info + bytes([i]), hash_name).digest()
        out += t
    return out[:length]


def hkdf(salt: bytes, ikm: bytes, info: bytes, length: int, hash_name: str = "sha256") -> bytes:
    return hkdf_expand(hkdf_extract(salt, ikm, hash_name), info, length, hash_name)


# ---------------------------------------------------------------- AES-128 (FIPS 197), encryption only
def _tables():
    exp, log, x = [0] * 255, [0] * 256, 1
    for i in range(255):
        exp[i], log[x] = x, i
        x ^= ((x << 1) ^ 0x1B) & 0xFF if x & 0x80 else x << 1          # x * 3
    sbox = []
    for a in range(256):
        inv = exp[(255 - log[a]) % 255] if a else 0
        s = inv
        for sh in (1, 2, 3, 4):
            s ^= ((inv << sh) | (inv >> (8 - sh))) & 0xFF
        sbox.append(s ^ 0x63)
    t0 = []
    for s in sbox:
        s2 = ((s << 1) ^ 0x1B) & 0xFF if s & 0x80 else s << 1
        t0.append((s2 << 24) | (s << 16) | (s << 8) | (s2 ^ s))
    rot = [lambda w, n=n: ((w >> (8 * n)) | (w << (32 - 8 * n))) & 0xFFFFFFFF for n in (1, 2, 3)]
    return sbox, t0, [rot[0](w) for w in t0], [rot[1](w) for w in t0], [rot[2](w) for w in t0]


_SBOX, _T0, _T1, _T2, _T3 = _tables()


def _expand_key(key: bytes) -> list[int]:
    if len(key) != 16:
        raise WebPushError("an AES-128 key is 16 bytes")
    w = list(struct.unpack(">4I", key))
    rcon = 1
    for i in range(4, 44):
        t = w[i - 1]
        if i % 4 == 0:
            t = ((t << 8) & 0xFFFFFFFF) | (t >> 24)
            t = (_SBOX[t >> 24] << 24) | (_SBOX[(t >> 16) & 255] << 16) | (_SBOX[(t >> 8) & 255] << 8) | _SBOX[t & 255]
            t ^= rcon << 24
            rcon = ((rcon << 1) ^ 0x1B) & 0xFF if rcon & 0x80 else rcon << 1
        w.append(w[i - 4] ^ t)
    return w


def _encrypt_words(rk: list[int], s0: int, s1: int, s2: int, s3: int) -> tuple[int, int, int, int]:
    T0, T1, T2, T3, S = _T0, _T1, _T2, _T3, _SBOX
    s0 ^= rk[0]
    s1 ^= rk[1]
    s2 ^= rk[2]
    s3 ^= rk[3]
    for r in range(4, 40, 4):
        s0, s1, s2, s3 = (T0[s0 >> 24] ^ T1[(s1 >> 16) & 255] ^ T2[(s2 >> 8) & 255] ^ T3[s3 & 255] ^ rk[r],
                          T0[s1 >> 24] ^ T1[(s2 >> 16) & 255] ^ T2[(s3 >> 8) & 255] ^ T3[s0 & 255] ^ rk[r + 1],
                          T0[s2 >> 24] ^ T1[(s3 >> 16) & 255] ^ T2[(s0 >> 8) & 255] ^ T3[s1 & 255] ^ rk[r + 2],
                          T0[s3 >> 24] ^ T1[(s0 >> 16) & 255] ^ T2[(s1 >> 8) & 255] ^ T3[s2 & 255] ^ rk[r + 3])
    return ((S[s0 >> 24] << 24 | S[(s1 >> 16) & 255] << 16 | S[(s2 >> 8) & 255] << 8 | S[s3 & 255]) ^ rk[40],
            (S[s1 >> 24] << 24 | S[(s2 >> 16) & 255] << 16 | S[(s3 >> 8) & 255] << 8 | S[s0 & 255]) ^ rk[41],
            (S[s2 >> 24] << 24 | S[(s3 >> 16) & 255] << 16 | S[(s0 >> 8) & 255] << 8 | S[s1 & 255]) ^ rk[42],
            (S[s3 >> 24] << 24 | S[(s0 >> 16) & 255] << 16 | S[(s1 >> 8) & 255] << 8 | S[s2 & 255]) ^ rk[43])


def aes_encrypt_block(key: bytes, block: bytes) -> bytes:
    if len(block) != 16:
        raise WebPushError("an AES block is 16 bytes")
    return struct.pack(">4I", *_encrypt_words(_expand_key(key), *struct.unpack(">4I", block)))


# ---------------------------------------------------------------- GCM (NIST SP 800-38D), 96-bit IV
_R = 0xE1 << 120


def _shr1(v: int) -> int:
    return (v >> 1) ^ _R if v & 1 else v >> 1


def _reduce8() -> list[int]:
    out = []
    for r in range(256):
        v = r
        for _ in range(8):
            v = _shr1(v)
        out.append(v)                                   # (r >> 8 is 0): only the reduction terms of an 8-bit shift
    return out


_RED8 = _reduce8()


def _ghash_table(h: int) -> list[int]:
    """m[n] = n * H for a byte n whose bit 0x80 is the lowest power of x (Shoup's 8-bit table)."""
    m = [0] * 256
    v = h
    for bit in (0x80, 0x40, 0x20, 0x10, 0x08, 0x04, 0x02, 0x01):
        m[bit] = v
        v = _shr1(v)
    for n in range(1, 256):
        low = n & -n
        if n != low:
            m[n] = m[n ^ low] ^ m[low]
    return m


def _ghash(m: list[int], aad: bytes, ct: bytes) -> int:
    red = _RED8
    y = 0
    for data in (aad, ct):
        for i in range(0, len(data), 16):
            x = y ^ int.from_bytes(data[i:i + 16].ljust(16, b"\x00"), "big")
            z = 0
            for _ in range(16):
                z = (z >> 8) ^ red[z & 255] ^ m[x & 255]
                x >>= 8
            y = z
    x = y ^ ((len(aad) * 8) << 64 | len(ct) * 8)
    z = 0
    for _ in range(16):
        z = (z >> 8) ^ red[z & 255] ^ m[x & 255]
        x >>= 8
    return z


def _gctr(rk: list[int], iv: bytes, first: int, data: bytes) -> bytes:
    a, b, c = struct.unpack(">3I", iv)
    out = bytearray()
    ctr = first
    for i in range(0, len(data), 16):
        ks = struct.pack(">4I", *_encrypt_words(rk, a, b, c, ctr & 0xFFFFFFFF))
        chunk = data[i:i + 16]
        out += (int.from_bytes(chunk, "big") ^ int.from_bytes(ks[:len(chunk)], "big")).to_bytes(len(chunk), "big")
        ctr += 1
    return bytes(out)


def _gcm_parts(key: bytes, iv: bytes, tag_len: int):
    if len(iv) != 12:
        raise WebPushError("the GCM IV is 12 bytes")
    if not 4 <= tag_len <= 16:
        raise WebPushError("the GCM tag is 4 to 16 bytes")
    rk = _expand_key(key)
    h = int.from_bytes(struct.pack(">4I", *_encrypt_words(rk, 0, 0, 0, 0)), "big")
    a, b, c = struct.unpack(">3I", iv)
    j0 = struct.pack(">4I", *_encrypt_words(rk, a, b, c, 1))
    return rk, _ghash_table(h), j0


def gcm_encrypt(key: bytes, iv: bytes, plaintext: bytes, aad: bytes = b"", tag_len: int = 16) -> bytes:
    """Ciphertext || tag."""
    rk, m, j0 = _gcm_parts(key, iv, tag_len)
    ct = _gctr(rk, iv, 2, plaintext)
    tag = (_ghash(m, aad, ct) ^ int.from_bytes(j0, "big")).to_bytes(16, "big")[:tag_len]
    return ct + tag


def gcm_decrypt(key: bytes, iv: bytes, data: bytes, aad: bytes = b"", tag_len: int = 16) -> bytes:
    """The plaintext of ciphertext || tag; a wrong tag raises before anything is decrypted."""
    rk, m, j0 = _gcm_parts(key, iv, tag_len)
    if len(data) < tag_len:
        raise WebPushError("the message is shorter than its tag")
    ct, tag = data[:-tag_len], data[-tag_len:]
    want = (_ghash(m, aad, ct) ^ int.from_bytes(j0, "big")).to_bytes(16, "big")[:tag_len]
    if not hmac.compare_digest(want, tag):
        raise WebPushError("the authentication tag does not match")
    return _gctr(rk, iv, 2, ct)


# ---------------------------------------------------------------- RFC 8291: message encryption for Web Push
RECORD = 4096                     # one record of at most this size (RFC 8291 §4)
HEADER = 86                       # salt 16 + rs 4 + idlen 1 + the application server's key 65
MAX_PLAINTEXT = RECORD - HEADER - 16 - 1          # 3993: the message must fit one 4096-byte push


def derive(ecdh_secret: bytes, auth_secret: bytes, ua_public: bytes, as_public: bytes, salt: bytes) -> dict:
    """RFC 8291 §3.3–3.4 and RFC 8188 §2.2: every intermediate value (Appendix A names them)."""
    prk_key = hmac.new(auth_secret, ecdh_secret, "sha256").digest()
    key_info = b"WebPush: info\x00" + ua_public + as_public
    ikm = hmac.new(prk_key, key_info + b"\x01", "sha256").digest()
    prk = hmac.new(salt, ikm, "sha256").digest()
    cek_info, nonce_info = b"Content-Encoding: aes128gcm\x00", b"Content-Encoding: nonce\x00"
    return {"prk_key": prk_key, "key_info": key_info, "ikm": ikm, "prk": prk, "cek_info": cek_info, "nonce_info": nonce_info,
            "cek": hmac.new(prk, cek_info + b"\x01", "sha256").digest()[:16],
            "nonce": hmac.new(prk, nonce_info + b"\x01", "sha256").digest()[:12]}


def _auth(auth_secret: bytes) -> bytes:
    if not isinstance(auth_secret, (bytes, bytearray)) or len(auth_secret) != 16:
        raise WebPushError("the authentication secret is 16 bytes")
    return bytes(auth_secret)


def encrypt(plaintext: bytes, ua_public: bytes, auth_secret: bytes, *, as_private: int | None = None, salt: bytes | None = None) -> bytes:
    """The ``aes128gcm`` body of one push message for the subscription (``p256dh``, ``auth``). A fresh ephemeral key
    and salt come from ``secrets`` for every message; the tests may pass Appendix A's."""
    decode_point(ua_public)
    auth = _auth(auth_secret)
    if len(plaintext) > MAX_PLAINTEXT:
        raise WebPushError(f"a push message carries at most {MAX_PLAINTEXT} bytes")
    d = _scalar(as_private) if as_private is not None else generate_key()
    salt = secrets.token_bytes(16) if salt is None else salt
    if len(salt) != 16:
        raise WebPushError("the salt is 16 bytes")
    as_public = public_key(d)
    k = derive(ecdh(d, ua_public), auth, ua_public, as_public, salt)
    header = salt + struct.pack(">IB", RECORD, 65) + as_public
    return header + gcm_encrypt(k["cek"], k["nonce"], plaintext + b"\x02")


def decrypt(body: bytes, ua_private: int, ua_public: bytes, auth_secret: bytes) -> bytes:
    """The plaintext of an ``aes128gcm`` push message (one record), as a browser decrypts it."""
    auth = _auth(auth_secret)
    if len(body) < HEADER + 17:
        raise WebPushError("the message is too short")
    salt = body[:16]
    rs, idlen = struct.unpack(">IB", body[16:21])
    if idlen != 65:
        raise WebPushError("the key id is the sender's 65-byte public key")
    if not 18 <= rs <= RECORD or len(body) - HEADER > rs:
        raise WebPushError(f"one record of at most {RECORD} bytes")
    as_public = body[21:HEADER]
    k = derive(ecdh(ua_private, as_public), auth, ua_public, as_public, salt)
    record = gcm_decrypt(k["cek"], k["nonce"], body[HEADER:]).rstrip(b"\x00")
    if not record.endswith(b"\x02"):
        raise WebPushError("the record does not end with the last-record delimiter")
    return record[:-1]


# ---------------------------------------------------------------- RFC 8292: VAPID
VAPID_MAX_S = 24 * 3600            # a push service refuses a token valid longer than this (RFC 8292 §2)


def origin(url: str) -> str:
    """scheme://host[:port] of a push endpoint: the token's audience."""
    m = re.match(r"(https?)://([^/?#@\s]+)", url or "")
    if not m:
        raise WebPushError("the endpoint is not an absolute http(s) URL")
    return f"{m.group(1)}://{m.group(2).lower()}"


def _jwt_part(obj: dict) -> str:
    return b64u(json.dumps(obj, separators=(",", ":"), ensure_ascii=True).encode("ascii"))


def vapid_token(d: int, aud: str, exp: int, sub: str) -> str:
    signing_input = _jwt_part({"typ": "JWT", "alg": "ES256"}) + "." + _jwt_part({"aud": aud, "exp": int(exp), "sub": sub})
    r, s = sign(d, signing_input.encode("ascii"))
    return signing_input + "." + b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))


def vapid_header(d: int, endpoint: str, sub: str, exp: int) -> str:
    """The ``Authorization`` value for one push service: ``vapid t=<JWT>, k=<public key>``."""
    return f"vapid t={vapid_token(d, origin(endpoint), exp, sub)}, k={b64u(public_key(d))}"


def vapid_verify(value: str, now: int, aud: str | None = None) -> dict:
    """What a push service checks (RFC 8292 §2–3): the scheme, an ES256 signature by ``k``, ``exp`` in the future and no
    more than 24 hours ahead, and the audience. Returns the claims and the key; raises on anything else."""
    m = re.fullmatch(r"vapid\s+t=([A-Za-z0-9_.=-]+)\s*,\s*k=([A-Za-z0-9_=-]+)", (value or "").strip())
    if not m:
        raise WebPushError("not a vapid authorization")
    token, key = m.group(1), unb64u(m.group(2))
    parts = token.split(".")
    if len(parts) != 3:
        raise WebPushError("the token is not a signed JWT")
    try:
        head, claims = json.loads(unb64u(parts[0])), json.loads(unb64u(parts[1]))
    except (ValueError, UnicodeDecodeError):
        raise WebPushError("the token is not a signed JWT") from None
    if not isinstance(head, dict) or head.get("alg") != "ES256" or head.get("typ", "JWT") != "JWT" or not isinstance(claims, dict):
        raise WebPushError("the token is not ES256")
    sig = unb64u(parts[2])
    if len(sig) != 64 or not verify(key, f"{parts[0]}.{parts[1]}".encode("ascii"),
                                     int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")):
        raise WebPushError("the token's signature does not verify")
    exp = claims.get("exp")
    if not isinstance(exp, int) or isinstance(exp, bool) or exp <= now or exp > now + VAPID_MAX_S:
        raise WebPushError("the token's exp is not within 24 hours")
    if aud is not None and claims.get("aud") != aud:
        raise WebPushError("the token is for another push service")
    return {**claims, "k": m.group(2)}
