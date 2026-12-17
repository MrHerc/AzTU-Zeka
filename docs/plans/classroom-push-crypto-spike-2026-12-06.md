# Web Push in pure Python: measured spike (2026-12-06)

Scratch spike outside the repository (its code was lost with the container; this file keeps the result).
Goal: full Web Push with encrypted payloads under the zero-runtime-dependency rule.

## Vectors (all 16 groups pass: 6316 passed, 0 failed, 250 skipped)

| Group | Result |
|---|---|
| P-256 arithmetic: fixed vs variable base, 72 scalars incl. edges, (N−1)G = −G, kG+G = (k+1)G | PASS 76/76 |
| RFC 6979 A.2.5 P-256: 10 signatures byte-exact, 20 verifications incl. negatives, SHA-256 nonces | PASS 33/33 |
| NIST CAVP SigVer [P-256, SHA-256] | PASS 15/15 |
| NIST CAVP PKV [P-256] | PASS 12/12 |
| Wycheproof ecdsa_secp256r1_sha256_p1363 | PASS 262/262 |
| Wycheproof ecdh_secp256r1_ecpoint (invalid and twist points refused; compressed points unsupported) | PASS 354/354 |
| RFC 5869 A.1–A.3 HKDF-SHA-256 | PASS 3/3 |
| Wycheproof hkdf_sha256 | PASS 86/86 |
| FIPS 197 AES-128 | PASS 2/2 |
| McGrew–Viega GCM TC 1–4 (encrypt, decrypt, flipped tag refused) | PASS 12/12 |
| NIST CAVP gcmEncryptExtIV128, 96-bit IV | PASS 2625/2625 |
| NIST CAVP gcmDecrypt128 incl. 1363 forged-tag cases | PASS 2625/2625 |
| Wycheproof aes_gcm AES-128, 96-bit IV, 128-bit tag | PASS 67/67 |
| RFC 8291 §5 and App. A: every intermediate value and the message byte for byte; tampering, off-curve p256dh, oversize refused; round trips 0–3993 B | PASS 25/25 |
| RFC 8292 §2.4 VAPID: published token verifies; changed signature/claims/aud and exp > 24 h refused | PASS 9/9 |
| Cross-check against the `cryptography` package (test time only): keys, ECDH, ECDSA both ways, RFC 8291 decrypt, VAPID verify, GCM | PASS 110/110 |

## Timings (this machine, pure Python)

| Operation | Time |
|---|---|
| import p256 (fixed-base table, once per process) | 29.8 ms |
| keygen | 0.61 ms |
| ECDSA sign (ES256, RFC 6979) | 0.58 ms |
| ECDSA verify | 1.90 ms |
| ECDH with p256dh validation | 1.74 ms |
| AES-128-GCM, 1 KB | 2.07 ms |
| RFC 8291 encrypt 1 KB (keygen + ECDH + HKDF + GCM) | 3.85 ms |
| RFC 8291 encrypt 3993 B (maximum) | 9.49 ms |
| VAPID header (one ES256 signature) | 0.51 ms |

## Decision

Full payload-encrypted Web Push in pure Python (stdlib only), rebuilt in the repository with the same vector tests
(RFC 6979, RFC 5869, FIPS 197, GCM test cases, RFC 8291 §5, RFC 8292 §2.4, Wycheproof where licensed for vendoring),
plus in-app and e-mail channels. Notes: RFC 6979 deterministic nonces (no RNG risk); pure-Python big-int arithmetic
is not constant-time — acceptable for per-message ephemeral ECDH and the VAPID key, which an attacker cannot make the
server sign on demand at a measurable rate; subscriptions are restricted to known push-service hosts.
