"""The grade ledger's key and its MAC (Task 49, I-01; security amendments SA-08, SA-34).

Every write of a score, a final grade, an attendance mark or an opening balance is a ``grade_events`` row whose MAC is an
HMAC-SHA256 over all of its columns, the previous row's MAC included: a changed, removed or inserted row breaks the
chain, and nobody who holds only the database can write a valid one. The key therefore never lives in the database,
the data directory or a backup.

The key file (``ZEKA_INTEGRITY_KEY_FILE``) holds lines ``kid:hex`` (comments start with ``#``); the last line signs,
the earlier ones still verify, so the key can be changed without rewriting the chain. Each key is at least 32 random
bytes. In prod the file must exist outside ``ZEKA_DATA`` with mode 0400 or 0600, and a demo key is refused; the server
does not start otherwise. A demo database gets its own key, made once inside its data directory and marked as a demo
key on its first line.

The same key also signs the issued QR documents and the published syllabuses (``sign``/``signed``) and encrypts the
second-factor secrets (``seal``/``unseal``: AES-128-GCM under a key derived for it), so the database alone neither shows a
code nor holds a document someone else wrote (threat model R1, R2). A lost key loses these too.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
from pathlib import Path

from . import webpush

ENV = "ZEKA_INTEGRITY_KEY_FILE"
DEMO_MARK = "# zeka demo integrity key: never valid in prod"
DEMO_NAME = "integrity.key"
KEY_MIN = 32
KID = re.compile(r"^[A-Za-z0-9_-]{1,16}$")


class KeyProblem(RuntimeError):
    """The integrity key cannot be used; the message says why and never contains the key."""


_KEYS: dict[str, bytes] = {}
_CURRENT: list[str] = []


def parse(text: str) -> tuple[dict[str, bytes], bool]:
    """({kid: key} in file order, whether the file is a demo key). Raises KeyProblem for a malformed line."""
    keys: dict[str, bytes] = {}
    demo = False
    for n, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if line == DEMO_MARK:
            demo = True
        if not line or line.startswith("#"):
            continue
        kid, _, value = line.partition(":")
        if not KID.match(kid) or not value:
            raise KeyProblem(f"line {n}: expected kid:hex")
        if kid in keys:
            raise KeyProblem(f"line {n}: the key id {kid} is repeated")
        try:
            key = bytes.fromhex(value)
        except ValueError:
            raise KeyProblem(f"line {n}: the key is not hexadecimal") from None
        if len(key) < KEY_MIN:
            raise KeyProblem(f"line {n}: a key must be at least {KEY_MIN} random bytes")
        if len(set(key)) < 8:                       # "aaaa…", "0101…": not random
            raise KeyProblem(f"line {n}: the key is not random")
        keys[kid] = key
    if not keys:
        raise KeyProblem("the file holds no key")
    return keys, demo


def problems(path: Path, data_dir: Path) -> list[str]:
    """Why a prod server may not use this key file (empty when it may)."""
    out = []
    try:
        st = path.stat()
    except OSError:
        return [f"{ENV}: {path} cannot be read"]
    if os.name == "posix" and st.st_mode & 0o177:
        out.append(f"{ENV}: {path} must be readable by its owner only (chmod 400 or 600)")
    real, data = path.resolve(), data_dir.resolve()
    if real == data or data in real.parents:
        out.append(f"{ENV}: the key must live outside the data directory {data_dir} (it would enter its backups)")
    return out


def _demo_file(data_dir: Path) -> Path:
    """The demo database's own key, made once with a fresh random key."""
    path = data_dir / DEMO_NAME
    if not path.exists():
        data_dir.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(f"{DEMO_MARK}\nd1:{secrets.token_hex(32)}\n")
    return path


def load(data_dir: Path, prod: bool, make: bool = True) -> None:
    """Read the key (before any worker is forked). Raises KeyProblem when it cannot be used. ``make=False`` (a command
    that only checks): a demo database without its key file is a problem, never a new key."""
    name = os.environ.get(ENV, "").strip()
    if not name and prod:
        raise KeyProblem(f"{ENV} is not set: prod mode needs the grade ledger's key outside the database (docs/runbooks/integrity.md)")
    if not name and not make and not (data_dir / DEMO_NAME).exists():
        raise KeyProblem(f"{ENV} is not set and the data directory holds no demo key: nothing to verify the ledger with")
    path = Path(name) if name else _demo_file(data_dir)
    if prod:
        found = problems(path, data_dir)
        if found:
            raise KeyProblem("; ".join(found))
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise KeyProblem(f"{ENV}: {path} cannot be read") from None
    keys, demo = parse(text)
    if demo and prod:
        raise KeyProblem(f"{ENV}: {path} is a demo key; prod needs its own (openssl rand -hex 32)")
    _KEYS.clear()
    _KEYS.update(keys)
    _CURRENT[:] = [list(keys)[-1]]


def loaded() -> bool:
    return bool(_CURRENT)


def current() -> str:
    """The id of the signing key."""
    if not _CURRENT:
        raise KeyProblem("the integrity key is not loaded")
    return _CURRENT[0]


def known(kid: str) -> bool:
    return kid in _KEYS


def canonical(fields: dict) -> str:
    """One text for the same fields on every Python: sorted keys, no spaces, no floats (scores are text, see ``num``)."""
    for v in fields.values():
        if isinstance(v, float):
            raise TypeError("a ledger field is never a float: use ledger.num()")
    return json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def num(v) -> str | None:
    """A score as canonical text with two decimals ("16.70"): the same bytes on every platform."""
    return None if v is None else f"{float(v):.2f}"


def mac(kid: str, fields: dict) -> str:
    return hmac.new(_KEYS[kid], canonical(fields).encode("utf-8"), hashlib.sha256).hexdigest()


def verify(kid: str, fields: dict, value: str) -> bool:
    """Whether ``value`` is the MAC of ``fields`` under the key ``kid``; an unknown key id is never valid."""
    return kid in _KEYS and hmac.compare_digest(mac(kid, fields).encode(), str(value or "").encode())


def sign(fields: dict) -> str:
    """``kid:mac`` of a row's fields: what the database keeps next to a record it must not be able to forge."""
    return f"{current()}:{mac(current(), fields)}"


def signed(fields: dict, value) -> bool:
    kid, _, m = str(value or "").partition(":")
    try:
        return verify(kid, fields, m)
    except TypeError:                               # a value of a type the application never writes (a float, a blob)
        return False


def _seal_key(kid: str) -> bytes:
    return webpush.hkdf(b"", _KEYS[kid], b"zeka seal v1", 16)


def seal(text: str, context: str) -> str:
    """``kid:hex`` of the encrypted text; ``context`` names its place (a row's id), so it opens nowhere else."""
    iv = secrets.token_bytes(12)
    return f"{current()}:{(iv + webpush.gcm_encrypt(_seal_key(current()), iv, text.encode(), context.encode())).hex()}"


def unseal(value, context: str) -> str | None:
    """The text, or None: not sealed, changed, moved from another place or sealed with a key the file no longer holds."""
    if not isinstance(value, str):
        return None
    kid, _, data = value.partition(":")
    try:
        raw = bytes.fromhex(data)
        return webpush.gcm_decrypt(_seal_key(kid), raw[:12], raw[12:], context.encode()).decode()
    except (KeyError, ValueError, webpush.WebPushError):
        return None
