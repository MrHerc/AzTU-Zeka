# Web Push test vectors (Task 50, CW-01)

The published test vectors that `tests/unit/test_webpush.py` runs against `backend/zeka/core/webpush.py`. Every file is
kept byte for byte (`.gitattributes`: `-text`); `SHA256SUMS` lists each file's SHA-256 and the test checks them first.

## Wycheproof (`wycheproof/`)

Project Wycheproof, <https://github.com/C2SP/wycheproof>, commit `cb2308fa39a7451e03405ef4796d62dc9924d82d`, directory
`testvectors_v1/`, files copied unchanged. Licence: Apache License 2.0 (`wycheproof/LICENSE`, from the same commit).

| File | What the test takes from it |
|---|---|
| `ecdsa_secp256r1_sha256_p1363_test.json` | every case: P-256, SHA-256, IEEE P1363 signatures (`r ‖ s`) |
| `ecdh_secp256r1_ecpoint_test.json` | every case; `acceptable` ones (a compressed point) must be refused, as this module accepts only uncompressed points |
| `hkdf_sha256_test.json` | every case |
| `aes_gcm_test.json` | the groups with a 128-bit key, a 96-bit IV and a 128-bit tag (the only ones Web Push uses); the others are counted as skipped |

## NIST CAVP (`cavp/`)

Cryptographic Algorithm Validation Program, <https://csrc.nist.gov/projects/cryptographic-algorithm-validation-program>.
Works of the US government: not subject to copyright in the United States. The archives are larger than this module
needs, so `extract_cavp.py` keeps the sections it uses, line for line (only the line endings become LF), and writes one
comment line saying what it kept. Run it on the two archives to rebuild `cavp/` exactly.

| Archive (download URL) | SHA-256 of the archive | Member | SHA-256 of the member | Kept |
|---|---|---|---|---|
| `https://csrc.nist.gov/CSRC/media/Projects/Cryptographic-Algorithm-Validation-Program/documents/dss/186-3ecdsatestvectors.zip` | `e0d9bee3f760ca3fabb82bd43dd04c13ee64ca9e0b719c6ea64fd52c9f0dd929` | `SigVer.rsp` | `e9841c3d12e323042751460d0b8ef4bc59c2640105ec7da4852775f80ab10191` | `[P-256,SHA-*]`: 75 signatures → `SigVer_P-256.rsp` |
| same | same | `PKV.rsp` | `1d33551c1a199b1fc2b0e4075cdfd52d4830503ef37e6b16f04ce617d524f3f1` | `[P-256]`: 12 public keys → `PKV_P-256.rsp` |
| `https://csrc.nist.gov/CSRC/media/Projects/Cryptographic-Algorithm-Validation-Program/documents/mac/gcmtestvectors.zip` | `f9fc479e134cde2980b3bb7cddbcb567b2cd96fd753835243ed067699f26a023` | `gcmEncryptExtIV128.rsp` | `30156236f768b0d81e58a3e5bd3bd79ce294cf9ef0ba0a84cf7b869c89ebd9fd` | `[IVlen = 96]`: 2 625 cases, every tag length → `gcmEncryptExtIV128_IV96.rsp` |
| same | same | `gcmDecrypt128.rsp` | `0d1f98d0c9e176ede1f3e85484dd13de92c3436ca97df378ec3481e04c19a732` | `[IVlen = 96]`: 2 625 cases, 1 363 of them forged (`FAIL`) → `gcmDecrypt128_IV96.rsp` |

## Specifications (`rfc.json`)

Values printed in the specifications, written out as JSON (hex, or base64url where the specification uses it):

- RFC 6979 Appendix A.2.5: the P-256 key and the ten deterministic signatures of "sample" and "test" with SHA-1,
  SHA-224, SHA-256, SHA-384 and SHA-512, with each nonce `k`.
- RFC 5869 Appendix A.1–A.3 (HKDF-SHA-256).
- FIPS 197 Appendix B and Appendix C.1 (AES-128).
- McGrew and Viega, *The Galois/Counter Mode of Operation (GCM)*, test cases 1–4 (AES-128).
- RFC 8291 §5 and Appendix A: the inputs, every intermediate value and the message.
- RFC 8292 §2.4: the example `Authorization` header and its decoded values.

The rfc-editor.org copies were not reachable from the build machine (its network allows a fixed list of hosts). The
RFC 8291 and RFC 8292 values come from the Web Push working group's document sources on GitHub
(`webpush-wg/webpush-encryption`, `webpush-wg/webpush-vapid`), which the RFCs were published from. The RFC 6979, RFC 5869,
FIPS 197 and GCM values were written out and then checked when this file was made against a second, independent
implementation (the `cryptography` package: its RFC 6979 signer, HKDF and AES-GCM) as well as this module; both agreed
with every value. `test_webpush.py` repeats that check whenever `cryptography` is installed (it is a test-time tool, never
a dependency of the application).

Licence: the IETF Trust's Legal Provisions let code components and test values of an RFC be reused with attribution;
FIPS 197 is a work of the US government; the GCM test cases are published by their authors for implementers.

## What is not here

Compressed points, other curves, AES-192/256 and GCM IVs other than 96 bits: Web Push uses none of them, and the module
refuses them.
