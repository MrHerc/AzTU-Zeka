"""Web Push cryptography against published vectors (Task 50, CW-01; tests/vectors/webpush/README.md).

P-256 (point validation, ECDH, ECDSA with RFC 6979), HKDF, AES-128, AES-GCM, RFC 8291 ``aes128gcm`` and RFC 8292 VAPID.
Each vector file is checked against SHA256SUMS first; every group asserts how many cases it ran, so a parser that
silently skips cases fails. Where the ``cryptography`` package is installed (a test-time tool only) the module is also
checked against it in both directions.
"""
import ast
import hashlib
import json
import re
import statistics
import time
from pathlib import Path

import pytest

from zeka.core import webpush as w
from zeka.core.webpush import WebPushError

HERE = Path(__file__).resolve().parents[1] / "vectors" / "webpush"
RFC = json.loads((HERE / "rfc.json").read_text(encoding="utf-8"))
HASHES = {"SHA-1": "sha1", "SHA-224": "sha224", "SHA-256": "sha256", "SHA-384": "sha384", "SHA-512": "sha512"}


def _wyche(name: str) -> list[tuple[dict, dict]]:
    data = json.loads((HERE / "wycheproof" / name).read_text(encoding="utf-8"))
    return [(g, t) for g in data["testGroups"] for t in g["tests"]]


def _rsp(name: str) -> list[dict]:
    """The records of a CAVP response file, each with the section headers in force ('[P-256,SHA-256]', 'Taglen' ...)."""
    out, sect, rec = [], {}, {}
    for line in (HERE / "cavp" / name).read_text(encoding="ascii").splitlines() + [""]:
        line = line.strip()
        if line.startswith("["):
            m = re.fullmatch(r"\[(\w+) = (\d+)\]", line)
            sect = {**sect, m.group(1): int(m.group(2))} if m else {**sect, "section": line[1:-1]}
        elif "=" in line and not line.startswith("#"):
            k, v = (x.strip() for x in line.split("=", 1))
            rec[k] = v
        elif line == "FAIL":
            rec["FAIL"] = True
        elif not line and rec:
            out.append({**sect, **rec})
            rec = {}
    return out


def test_the_vector_files_are_the_published_bytes():
    sums = [line.split() for line in (HERE / "SHA256SUMS").read_text(encoding="ascii").splitlines() if line.strip()]
    assert len(sums) == 10
    for digest, name in sums:
        assert hashlib.sha256((HERE / name).read_bytes()).hexdigest() == digest, name


# ---------------------------------------------------------------- P-256
def test_point_arithmetic_agrees_between_the_fixed_and_the_variable_base():
    g = w._encode(w.G)
    scalars = [1, 2, 3, 15, 16, 17, 255, 256, 2 ** 128, 2 ** 255, w.N - 2, w.N - 1, (w.N - 1) // 2, (w.N + 1) // 2]
    scalars += [int.from_bytes(hashlib.sha256(bytes([i])).digest(), "big") % (w.N - 1) + 1 for i in range(58)]
    for k in scalars:
        assert w._affine(w._mul_g(k)) == w._affine(w._mul(k, w.G)), k
        assert w.public_key(k) == w._encode(w._affine(w._mul(k, w.G)))
    assert len(scalars) == 72
    minus_g = w._affine(w._mul_g(w.N - 1))
    assert minus_g == (w.G[0], (-w.G[1]) % w.P)                                   # (n-1)G = -G
    assert w._affine(w._add(w._mul_g(w.N - 1), (w.G[0], w.G[1], 1))) is None     # (n-1)G + G = infinity
    for k in scalars[:20]:
        assert w._affine(w._add_affine(w._mul_g(k), *w.G)) == w._affine(w._mul_g(k + 1)) or k + 1 == w.N
    assert w.decode_point(g) == w.G


def test_rfc_6979_a_2_5_signatures_are_byte_exact():
    v = RFC["rfc6979_a25"]
    d = int(v["x"], 16)
    pub = w.public_key(d)
    assert pub == bytes.fromhex("04" + v["Ux"] + v["Uy"])
    for msg, h, k, r, s in v["signatures"]:
        m = msg.encode()
        assert next(w._rfc6979_k(d, hashlib.new(h, m).digest(), h)) == int(k, 16), (msg, h)
        assert w.sign(d, m, h) == (int(r, 16), int(s, 16)), (msg, h)
        assert w.verify(pub, m, int(r, 16), int(s, 16), h)
        assert not w.verify(pub, m + b".", int(r, 16), int(s, 16), h)
        assert not w.verify(pub, m, int(r, 16) ^ 1, int(s, 16), h)
        assert not w.verify(pub, m, int(r, 16), w.N - int(s, 16) + 1, h)
    assert len(v["signatures"]) == 10


def test_nist_cavp_sigver_p256():
    cases = _rsp("SigVer_P-256.rsp")
    for c in cases:
        q = bytes.fromhex("04" + c["Qx"].rjust(64, "0") + c["Qy"].rjust(64, "0"))
        try:
            ok = w.verify(q, bytes.fromhex(c["Msg"]), int(c["R"], 16), int(c["S"], 16), HASHES[c["section"].split(",")[1]])
        except WebPushError:
            ok = False
        assert ok == c["Result"].startswith("P"), c
    assert len(cases) == 75


def test_nist_cavp_pkv_p256():
    cases = _rsp("PKV_P-256.rsp")
    for c in cases:
        qx, qy = int(c["Qx"], 16), int(c["Qy"], 16)
        good = qx < 2 ** 256 and qy < 2 ** 256
        if good:
            try:
                w.decode_point(b"\x04" + qx.to_bytes(32, "big") + qy.to_bytes(32, "big"))
            except WebPushError:
                good = False
        assert good == c["Result"].startswith("P"), c
    assert len(cases) == 12


def test_wycheproof_ecdsa_p256_sha256_p1363():
    cases = _wyche("ecdsa_secp256r1_sha256_p1363_test.json")
    for g, t in cases:
        sig = bytes.fromhex(t["sig"])
        ok = len(sig) == 64 and w.verify(bytes.fromhex(g["publicKey"]["uncompressed"]), bytes.fromhex(t["msg"]),
                                         int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big"))
        assert ok == (t["result"] == "valid"), t["tcId"]
    assert len(cases) == 262


def test_wycheproof_ecdh_p256_refuses_invalid_and_compressed_points():
    cases = _wyche("ecdh_secp256r1_ecpoint_test.json")
    for _, t in cases:
        d = int(t["private"], 16)
        if t["result"] == "valid":
            assert w.ecdh(d, bytes.fromhex(t["public"])) == bytes.fromhex(t["shared"]), t["tcId"]
        else:                                      # invalid, or acceptable: a compressed point, which Web Push never sends
            with pytest.raises(WebPushError):
                w.ecdh(d, bytes.fromhex(t["public"]))
    assert len(cases) == 355


@pytest.mark.parametrize("bad", [b"", b"\x04" + bytes(64), b"\x00", b"\x02" + bytes(32), b"\x04" + bytes(63),
                                 b"\x04" + (w.P).to_bytes(32, "big") + bytes(32), w.public_key(7)[:64] + b"\x00"])
def test_a_key_that_is_not_an_uncompressed_point_on_the_curve_is_refused(bad):
    with pytest.raises(WebPushError):
        w.decode_point(bad)
    with pytest.raises(WebPushError):
        w.encrypt(b"x", bad, bytes(16))


@pytest.mark.parametrize("d", [0, -1, w.N, w.N + 1, True, 2 ** 256])
def test_a_private_key_outside_1_to_n_is_refused(d):
    with pytest.raises(WebPushError):
        w.public_key(d)


# ---------------------------------------------------------------- HKDF
def test_rfc_5869_hkdf_sha256():
    for c in RFC["rfc5869"]["cases"]:
        salt, ikm, info = (bytes.fromhex(c[k]) for k in ("salt", "ikm", "info"))
        assert w.hkdf_extract(salt, ikm).hex() == c["prk"], c["case"]
        assert w.hkdf(salt, ikm, info, c["length"]).hex() == c["okm"], c["case"]


def test_wycheproof_hkdf_sha256():
    cases = _wyche("hkdf_sha256_test.json")
    for _, t in cases:
        args = (bytes.fromhex(t["salt"]), bytes.fromhex(t["ikm"]), bytes.fromhex(t["info"]), t["size"])
        if t["result"] == "valid":
            assert w.hkdf(*args).hex() == t["okm"], t["tcId"]
        else:
            with pytest.raises(WebPushError):
                w.hkdf(*args)
    assert len(cases) == 86


# ---------------------------------------------------------------- AES and GCM
def test_fips_197_aes_128():
    for c in RFC["fips197"]["cases"]:
        assert w.aes_encrypt_block(bytes.fromhex(c["key"]), bytes.fromhex(c["plaintext"])).hex() == c["ciphertext"], c["case"]


def test_gcm_test_cases_1_to_4_both_ways_and_a_flipped_tag_is_refused():
    for c in RFC["gcm"]["cases"]:
        key, iv, pt, aad = (bytes.fromhex(c[k]) for k in ("key", "iv", "plaintext", "aad"))
        out = w.gcm_encrypt(key, iv, pt, aad)
        assert out.hex() == c["ciphertext"] + c["tag"], c["case"]
        assert w.gcm_decrypt(key, iv, out, aad) == pt
        with pytest.raises(WebPushError):
            w.gcm_decrypt(key, iv, out[:-1] + bytes([out[-1] ^ 1]), aad)
        if pt:
            with pytest.raises(WebPushError):
                w.gcm_decrypt(key, iv, bytes([out[0] ^ 0x80]) + out[1:], aad)


def test_nist_cavp_gcm_encrypt_128_iv96():
    cases = _rsp("gcmEncryptExtIV128_IV96.rsp")
    for c in cases:
        out = w.gcm_encrypt(bytes.fromhex(c["Key"]), bytes.fromhex(c["IV"]), bytes.fromhex(c["PT"]), bytes.fromhex(c["AAD"]), c["Taglen"] // 8)
        assert out.hex() == c["CT"] + c["Tag"], c
    assert len(cases) == 2625


def test_nist_cavp_gcm_decrypt_128_iv96_refuses_every_forged_tag():
    cases = _rsp("gcmDecrypt128_IV96.rsp")
    for c in cases:
        args = (bytes.fromhex(c["Key"]), bytes.fromhex(c["IV"]), bytes.fromhex(c["CT"] + c["Tag"]), bytes.fromhex(c["AAD"]), c["Taglen"] // 8)
        if c.get("FAIL"):
            with pytest.raises(WebPushError):
                w.gcm_decrypt(*args)
        else:
            assert w.gcm_decrypt(*args).hex() == c["PT"], c
    assert len(cases) == 2625 and sum(1 for c in cases if c.get("FAIL")) == 1363


def test_wycheproof_aes_gcm_128():
    run = 0
    for g, t in _wyche("aes_gcm_test.json"):
        if (g["keySize"], g["ivSize"], g["tagSize"]) != (128, 96, 128):
            continue
        run += 1
        key, iv, aad, msg = (bytes.fromhex(t[k]) for k in ("key", "iv", "aad", "msg"))
        data = bytes.fromhex(t["ct"] + t["tag"])
        if t["result"] == "valid":
            assert w.gcm_encrypt(key, iv, msg, aad) == data, t["tcId"]
            assert w.gcm_decrypt(key, iv, data, aad) == msg
        else:
            with pytest.raises(WebPushError):
                w.gcm_decrypt(key, iv, data, aad)
    assert run == 67


# ---------------------------------------------------------------- RFC 8291
def _ua():
    v = RFC["rfc8291"]
    return v, w.unb64u(v["ua_public"]), int.from_bytes(w.unb64u(v["ua_private"]), "big"), w.unb64u(v["auth_secret"])


def test_rfc_8291_every_intermediate_value_and_the_message_byte_for_byte():
    v, ua_pub, ua_priv, auth = _ua()
    as_priv = int.from_bytes(w.unb64u(v["as_private"]), "big")
    as_pub, salt = w.unb64u(v["as_public"]), w.unb64u(v["salt"])
    assert w.public_key(as_priv) == as_pub and w.public_key(ua_priv) == ua_pub
    secret = w.ecdh(as_priv, ua_pub)
    assert secret == w.ecdh(ua_priv, as_pub) == w.unb64u(v["ecdh_secret"])
    k = w.derive(secret, auth, ua_pub, as_pub, salt)
    for name in ("prk_key", "key_info", "ikm", "prk", "cek_info", "cek", "nonce_info", "nonce"):
        assert w.b64u(k[name]) == v[name], name
    plaintext = w.unb64u(v["plaintext"])
    assert plaintext == b"When I grow up, I want to be a watermelon"
    assert w.b64u(w.gcm_encrypt(k["cek"], k["nonce"], w.unb64u(v["padded_plaintext"]))) == v["ciphertext"]
    body = w.encrypt(plaintext, ua_pub, auth, as_private=as_priv, salt=salt)
    assert w.b64u(body[:w.HEADER]) == v["header"]
    assert w.b64u(body) == v["message"]
    assert w.decrypt(w.unb64u(v["message"]), ua_priv, ua_pub, auth) == plaintext


def test_rfc_8291_round_trips_and_refusals():
    v, ua_pub, ua_priv, auth = _ua()
    for n in (0, 1, 15, 16, 17, 1000, w.MAX_PLAINTEXT):
        msg = bytes(range(256)) * (n // 256) + bytes(range(n % 256))
        body = w.encrypt(msg, ua_pub, auth)
        assert len(body) == w.HEADER + n + 17 and len(body) <= 4096
        assert w.decrypt(body, ua_priv, ua_pub, auth) == msg
    assert w.MAX_PLAINTEXT == 3993
    with pytest.raises(WebPushError):
        w.encrypt(bytes(3994), ua_pub, auth)                                # more than one 4096-byte record
    body = w.unb64u(v["message"])
    for i in (0, 20, 30, w.HEADER, len(body) - 1):                          # salt, rs, key, ciphertext, tag
        with pytest.raises(WebPushError):
            w.decrypt(body[:i] + bytes([body[i] ^ 1]) + body[i + 1:], ua_priv, ua_pub, auth)
    with pytest.raises(WebPushError):
        w.decrypt(body, ua_priv, ua_pub, bytes(16))                         # another subscription's secret
    with pytest.raises(WebPushError):                                       # a record size over 4096
        w.decrypt(body[:16] + (4097).to_bytes(4, "big") + body[20:], ua_priv, ua_pub, auth)
    with pytest.raises(WebPushError):
        w.encrypt(b"x", ua_pub, auth[:15])


def test_each_message_has_its_own_salt_and_ephemeral_key():
    _, ua_pub, _, auth = _ua()
    a, b = w.encrypt(b"same text", ua_pub, auth), w.encrypt(b"same text", ua_pub, auth)
    assert a[:16] != b[:16] and a[21:86] != b[21:86] and a[86:] != b[86:]


def test_the_module_uses_no_predictable_randomness_and_no_io():
    names = {n.name for node in ast.walk(ast.parse(Path(w.__file__).read_text(encoding="utf-8")))
             if isinstance(node, (ast.Import, ast.ImportFrom)) for n in node.names} | \
            {node.module for node in ast.walk(ast.parse(Path(w.__file__).read_text(encoding="utf-8"))) if isinstance(node, ast.ImportFrom)}
    assert names <= {"__future__", "annotations", "base64", "binascii", "hashlib", "hmac", "json", "re", "secrets", "struct"}, names


def test_an_error_never_carries_key_or_secret_bytes():
    v, ua_pub, ua_priv, auth = _ua()
    body = bytearray(w.unb64u(v["message"]))
    body[-1] ^= 1
    secrets_shown = [v["auth_secret"], auth.hex(), v["ua_private"], format(ua_priv, "x"), str(ua_priv), w.unb64u(v["ua_private"]).hex()]
    for call in (lambda: w.decrypt(bytes(body), ua_priv, ua_pub, auth), lambda: w.encrypt(bytes(5000), ua_pub, auth),
                 lambda: w.ecdh(ua_priv, ua_pub[:-1] + b"\x00"), lambda: w.vapid_verify("vapid t=a.b.c, k=" + v["auth_secret"], 0)):
        with pytest.raises(WebPushError) as e:
            call()
        assert not any(s.lower() in str(e.value).lower() for s in secrets_shown), str(e.value)


def test_encrypting_one_kilobyte_takes_well_under_25_ms():
    _, ua_pub, _, auth = _ua()
    w._table()
    times = []
    for _ in range(15):
        t = time.perf_counter()
        w.encrypt(bytes(1024), ua_pub, auth)
        times.append(time.perf_counter() - t)
    assert statistics.median(times) < 0.025, times


# ---------------------------------------------------------------- RFC 8292
def test_rfc_8292_example_token_verifies_and_every_change_is_refused():
    v = RFC["rfc8292"]
    now = v["exp"] - 3600
    claims = w.vapid_verify(v["authorization"], now, v["aud"])
    assert (claims["aud"], claims["exp"], claims["sub"]) == (v["aud"], v["exp"], v["sub"])
    key = w.unb64u(claims["k"])
    assert key == b"\x04" + w.unb64u(v["jwk_x"]) + w.unb64u(v["jwk_y"])
    head, rest = v["authorization"].split("t=", 1)
    token, k = rest.split(", k=")
    h, c, s = token.split(".")
    other = w.b64u(json.dumps({"aud": v["aud"], "exp": v["exp"] + 1, "sub": v["sub"]}, separators=(",", ":")).encode())
    sig = w.unb64u(s)
    for bad, when, aud in [
        (f"{head}t={h}.{c}.{w.b64u(sig[:-1] + bytes([sig[-1] ^ 1]))}, k={k}", now, v["aud"]),     # signature changed
        (f"{head}t={h}.{other}.{s}, k={k}", now, v["aud"]),                                       # claims changed
        (v["authorization"], now, "https://other.example.net"),                                   # another push service
        (v["authorization"], v["exp"], v["aud"]),                                                 # expired
        (v["authorization"], v["exp"] - 24 * 3600 - 1, v["aud"]),                                 # more than 24 hours ahead
        (f"{head}t={h}.{c}.{s}, k={w.b64u(w.public_key(5))}", now, v["aud"]),                     # signed by another key
        ("Bearer " + token, now, v["aud"]),
    ]:
        with pytest.raises(WebPushError):
            w.vapid_verify(bad, when, aud)


def test_our_vapid_header_verifies_with_the_endpoint_origin_as_audience():
    d = w.generate_key()
    header = w.vapid_header(d, "https://FCM.googleapis.com/fcm/send/abc?x=1", "mailto:it@example.edu", 2_000_000_000)
    claims = w.vapid_verify(header, 2_000_000_000 - 12 * 3600, "https://fcm.googleapis.com")
    assert claims["sub"] == "mailto:it@example.edu" and w.unb64u(claims["k"]) == w.public_key(d)


# ---------------------------------------------------------------- cross-check (test time only)
def test_agrees_with_the_cryptography_package_both_ways():
    pytest.importorskip("cryptography")
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature, encode_dss_signature
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    point = serialization.PublicFormat.UncompressedPoint
    for i in range(10):
        seed = hashlib.sha256(b"cross-check %d" % i).digest()
        d = int.from_bytes(seed, "big") % (w.N - 1) + 1
        theirs = ec.derive_private_key(d, ec.SECP256R1())
        pub = theirs.public_key().public_bytes(serialization.Encoding.X962, point)
        assert w.public_key(d) == pub
        peer = ec.derive_private_key(d // 3 + 1, ec.SECP256R1())
        peer_pub = peer.public_key().public_bytes(serialization.Encoding.X962, point)
        assert w.ecdh(d, peer_pub) == theirs.exchange(ec.ECDH(), peer.public_key())
        msg = seed * (i + 1)
        r, s = w.sign(d, msg)
        theirs.public_key().verify(encode_dss_signature(r, s), msg, ec.ECDSA(hashes.SHA256()))
        assert w.verify(pub, msg, *decode_dss_signature(theirs.sign(msg, ec.ECDSA(hashes.SHA256()))))
        assert (r, s) == decode_dss_signature(theirs.sign(msg, ec.ECDSA(hashes.SHA256(), deterministic_signing=True)))
        key, iv = seed[:16], seed[16:28]
        assert w.gcm_encrypt(key, iv, msg, seed) == AESGCM(key).encrypt(iv, msg, seed)
        assert w.hkdf(seed[:8], msg, seed[8:16], 42) == HKDF(hashes.SHA256(), 42, seed[:8], seed[8:16]).derive(msg)
        # a push message we encrypt, opened with the other library's ECDH, HKDF and AES-GCM (as a browser would)
        ua = ec.derive_private_key(d // 5 + 2, ec.SECP256R1())
        ua_pub = ua.public_key().public_bytes(serialization.Encoding.X962, point)
        body = w.encrypt(msg[:3000], ua_pub, seed[:16])
        as_pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), body[21:86])
        secret = ua.exchange(ec.ECDH(), as_pub)
        prk_key = HKDF(hashes.SHA256(), 32, seed[:16], b"WebPush: info\x00" + ua_pub + body[21:86]).derive(secret)
        cek = HKDF(hashes.SHA256(), 16, body[:16], b"Content-Encoding: aes128gcm\x00").derive(prk_key)
        nonce = HKDF(hashes.SHA256(), 12, body[:16], b"Content-Encoding: nonce\x00").derive(prk_key)
        assert AESGCM(cek).decrypt(nonce, body[86:], None) == msg[:3000] + b"\x02"
