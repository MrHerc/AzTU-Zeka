"""Passwords and sign-in throttling (tasks/todo.md, Task 10). Rules only: no database, no files, no clock.

Hash: scrypt with fixed parameters stored in the hash string ``scrypt$n$r$p$salt$hash`` (base64), so a parameter change
is applied to each account at its next successful sign-in. Policy: NIST SP 800-63B-4 — at least 15 characters for a
password used alone, 8 with a second factor, at least 64 allowed, no composition rules and no periodic change, a
blocklist of common and context-specific values. The password is NFKC-normalised before hashing.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import math
import secrets
import unicodedata

from ...core.i18n import E, S_
from ...core.perms import STAFF_ROLES

N, R, P = 2 ** 15, 8, 1        # 32 MiB and about 110 ms per hash on the reference machine
DKLEN = 32
MIN_ALONE, MIN_MFA, MAX_LEN = 15, 8, 128
WINDOW = 15 * 60               # failures are counted per (account, client) in this window ...
CLIENT_LIMIT = 10              # ... and block that client for that account after this many
ACCOUNT_LIMIT = 100            # consecutive failures from anywhere lock the account
BLOCK = 15 * 60                # seconds a block or a lock lasts
SEQUENCES = ("abcdefghijklmnopqrstuvwxyz", "0123456789", "qwertyuiopasdfghjklzxcvbnm", "qazwsxedcrfvtgbyhnujmikolp")


def normalize(password: str) -> str:
    return unicodedata.normalize("NFKC", password)


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    # maxmem must be given: the stdlib default (32 MiB) refuses n=2^15, r=8, which needs 128 * r * n bytes
    return hashlib.scrypt(normalize(password).encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=DKLEN,
                          maxmem=129 * r * n + (1 << 20))


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, N, R, P)
    return f"scrypt${N}${R}${P}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def _parse(stored: str):
    try:
        kind, n, r, p, salt, digest = stored.split("$")
        if kind != "scrypt" or not (1 < int(n) <= 2 ** 20 and 0 < int(r) <= 32 and 0 < int(p) <= 16):
            return None
        return int(n), int(r), int(p), base64.b64decode(salt, validate=True), base64.b64decode(digest, validate=True)
    except (ValueError, AttributeError):
        return None


def verify(password: str, stored: str | None) -> bool:
    """Constant-time comparison; a missing or broken hash never matches."""
    parsed = _parse(stored or "")
    if not parsed:
        return False
    n, r, p, salt, digest = parsed
    return hmac.compare_digest(_scrypt(password, salt, n, r, p), digest)


def needs_rehash(stored: str) -> bool:
    parsed = _parse(stored)
    return not parsed or parsed[:3] != (N, R, P)


def policy_problem(password: str, *, mfa: bool, context: list[str], blocklist: frozenset[str]) -> dict | None:
    """None when the password may be used, else the reason in every language (an HTTPError message)."""
    pw = normalize(password)
    least = MIN_MFA if mfa else MIN_ALONE
    if len(pw) < least:
        return E("Parol ən azı {n} simvol olmalıdır", n=least)
    if len(pw) > MAX_LEN:
        return E("Parol {n} simvoldan uzun ola bilməz", n=MAX_LEN)
    squeezed = "".join(pw.lower().split())
    if pw.lower() in blocklist or squeezed in blocklist:
        return E("Bu parol çox geniş yayılıb; başqasını seçin")
    if len(set(squeezed)) <= 2:
        return E("Parol eyni simvolların təkrarından ibarətdir")
    for seq in SEQUENCES:
        if any(squeezed in s * 3 for s in (seq, seq[::-1])):
            return E("Parol klaviatura və ya əlifba ardıcıllığıdır")
    for word in context:
        w = "".join((word or "").lower().split())
        if len(w) >= 4 and w in squeezed and len(squeezed) - len(w) < 8:
            return E("Parol əsasən adınızı, istifadəçi adınızı və ya universitetin adını təkrarlayır")
    return None


def client_key(ip: str) -> str:
    """The client a failure is counted against: the address, or its /64 network for IPv6."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip[:64]
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped:
            return str(addr.ipv4_mapped)
        return str(ipaddress.ip_network(f"{addr}/64", strict=False))
    return str(addr)


def temporary_password() -> str:
    """One-time password an administrator hands over: 4 groups of 5 letters and digits (no 0/o/1/l), 23 characters."""
    alphabet = "abcdefghijkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(5)) for _ in range(4))


# ---------------------------------------------------------------- sessions (Task 11)
STUDENT_ROLES = ("student",)
SESSION_LIMITS = {                       # (idle, absolute) in seconds; a tenant setting overrides them (Task 17)
    "staff": (60 * 60, 24 * 60 * 60),
    "student": (8 * 60 * 60, 30 * 24 * 60 * 60),
}
SEEN_EVERY = 60                          # last_seen is written at most this often per session
MAX_IDLE = 24 * 60 * 60                  # the longest idle time any setting allows: older sessions are deleted


def session_hash(sid: str) -> str:
    """What the database keeps instead of the session id."""
    return hashlib.sha256(sid.encode("utf-8")).hexdigest()


def new_session_id() -> str:
    return secrets.token_urlsafe(32)


def session_limits(role: str, overrides: dict | None = None) -> tuple[int, int]:
    kind = "student" if role in STUDENT_ROLES else "staff"
    idle, absolute = SESSION_LIMITS[kind]
    o = (overrides or {}).get(kind) or {}
    if isinstance(o.get("idle_minutes"), int) and 5 <= o["idle_minutes"] <= 24 * 60:
        idle = o["idle_minutes"] * 60
    if isinstance(o.get("absolute_hours"), int) and 1 <= o["absolute_hours"] <= 90 * 24:
        absolute = o["absolute_hours"] * 3600
    return idle, absolute


def session_expired(role: str, created_at, last_seen, now, overrides: dict | None = None) -> bool:
    idle, absolute = session_limits(role, overrides)
    return (now - last_seen).total_seconds() > idle or (now - created_at).total_seconds() > absolute


# ---------------------------------------------------------------- separation of duties (Task 49)
ACADEMIC_ROLES = ("teacher", "dept_head", "office", "academic_office")      # who writes or approves the academic record
SCOPED_ROLES = ("dept_head", "office")                                       # a grant of these always names its scope (V9)


def mixes_admin(roles) -> bool:
    """Whether these roles of one account put the administrator's with an academic one (SA-02: never)."""
    roles = set(roles)
    return "admin" in roles and bool(roles & set(ACADEMIC_ROLES))


# ---------------------------------------------------------------- step-up (Task 49, I-09)
STEPUP_WINDOW = 300                 # seconds a confirmation holds (SA-24: four acts that cannot be undone take the code itself)
STEPUP_FAILS = 10                   # wrong codes in a row, across sessions, that end the session (SA-22)


def stepup_state(totp_enabled: bool, stepup_at, anomaly_at, now) -> str:
    """'ok' | 'required' | 'enroll' for a full session in prod. ``stepup_at``, ``anomaly_at``, ``now``: datetimes or None.
    Without a local second factor there is nothing to confirm with: enrol first (an SSO account too, SA-21). A newer
    network or browser change than the last confirmation asks for a new one (I-21)."""
    if not totp_enabled:
        return "enroll"
    if stepup_at is None or (now - stepup_at).total_seconds() > STEPUP_WINDOW or (anomaly_at is not None and anomaly_at >= stepup_at):
        return "required"
    return "ok"


# ---------------------------------------------------------------- second factor (Task 12)
MFA_ROLES = STAFF_ROLES                                  # every role that writes grades or manages: a second factor is required
STEP, DIGITS, DRIFT = 30, 6, 1                           # RFC 6238: 30-second steps, 6 digits, one step either side
MFA_ATTEMPTS = 5                                         # wrong codes in one pending sign-in before it is cancelled
RECOVERY_CODES = 10
# What a session may reach while it waits for its second factor, or while its account must first enrol one.
# A new sign-in through the provider (Task 14) is always open: it replaces the pending session.
SSO_SIGN_IN = ("/api/auth/sso/start", "/api/auth/sso/callback")
SCOPE_OPEN = {
    "mfa": ("/api/auth/mfa/verify", "/api/auth/logout", "/api/bootstrap", *SSO_SIGN_IN),
    "mfa_enroll": ("/api/auth/mfa/", "/api/auth/password", "/api/auth/logout", "/api/bootstrap", *SSO_SIGN_IN),
}


def hotp(key: bytes, counter: int, digits: int = DIGITS) -> str:
    """RFC 4226: HMAC-SHA1 of the 8-byte counter, dynamic truncation, the last ``digits`` decimal digits."""
    mac = hmac.new(key, counter.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    value = int.from_bytes(mac[offset:offset + 4], "big") & 0x7FFFFFFF
    return str(value % 10 ** digits).zfill(digits)


def totp_key(secret_b32: str) -> bytes:
    padded = secret_b32.strip().replace(" ", "").upper()
    return base64.b32decode(padded + "=" * (-len(padded) % 8))


def totp_match(secret_b32: str, code: str, now: float, last_step: int | None) -> int | None:
    """The 30-second step the code belongs to (now ±1 step), only if it is newer than the last accepted step."""
    code = "".join(code.split())
    if not (code.isdigit() and len(code) == DIGITS):
        return None
    key, current = totp_key(secret_b32), int(now) // STEP
    for step in range(current - DRIFT, current + DRIFT + 1):
        if (last_step is None or step > last_step) and hmac.compare_digest(hotp(key, step), code):
            return step
    return None


def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _pct(text: str) -> str:
    """Percent-encoding of an URI component (RFC 3986 unreserved characters stay as they are)."""
    return "".join(chr(b) if chr(b).isalnum() and b < 128 or chr(b) in "-._~" else f"%{b:02X}" for b in text.encode("utf-8"))


def otpauth_uri(secret_b32: str, account: str, issuer: str = "AzTU Zəka") -> str:
    label = _pct(issuer) + ":" + _pct(account)
    return f"otpauth://totp/{label}?secret={secret_b32}&issuer={_pct(issuer)}&algorithm=SHA1&digits={DIGITS}&period={STEP}"


def recovery_codes() -> list[str]:
    alphabet = "abcdefghijkmnpqrstuvwxyz23456789"
    return ["-".join("".join(secrets.choice(alphabet) for _ in range(5)) for _ in range(2)) for _ in range(RECOVERY_CODES)]


def recovery_hash(code: str) -> str:
    return hashlib.sha256("".join(code.lower().replace("-", "").split()).encode()).hexdigest()


def is_recovery_code(code: str) -> bool:
    return len("".join(code.replace("-", "").split())) == 10


# ---------------------------------------------------------------- single sign-on (Task 14)
SSO_LEEWAY = 60                   # seconds of clock difference allowed with the provider
SSO_PENDING = 10 * 60             # a started sign-in must come back from the provider within this time


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def pkce_pair() -> tuple[str, str]:
    """RFC 7636: a 43-character verifier and its S256 challenge."""
    verifier = secrets.token_urlsafe(32)
    return verifier, _b64url(hashlib.sha256(verifier.encode("ascii")).digest())


def jwt_claims(token) -> dict | None:
    """The claims of a compact signed JWT, or None when it is not one. The signature is not checked: the ID token comes
    straight from the token endpoint over a verified TLS connection (OIDC Core 3.1.3.7, step 6). ``none`` is refused
    (OIDC Core 2: only a client registered for it may get an unsigned ID token)."""
    if not isinstance(token, str) or len(token) > 64 * 1024 or token.count(".") != 2:
        return None
    try:
        header, payload = (json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4))) for p in token.split(".")[:2])
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    if not isinstance(header, dict) or not isinstance(payload, dict) or str(header.get("alg", "none")).lower() == "none":
        return None
    return payload


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _same(a, b: str) -> bool:
    return isinstance(a, str) and hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def claims_problem(claims: dict, *, issuer: str, client_id: str, nonce: str, now: float) -> str | None:
    """Why an ID token is refused (OIDC Core 3.1.3.7), or None. The reason goes to the audit log, never to the user.
    The only trusted audience is this client: a token that names any other audience is refused too."""
    aud = claims.get("aud")
    if claims.get("iss") != issuer:
        return "iss"
    if (aud if isinstance(aud, list) else [aud]) != [client_id] or claims.get("azp", client_id) != client_id:
        return "aud"
    if not _number(claims.get("exp")) or claims["exp"] <= now - SSO_LEEWAY:
        return "exp"
    if not _number(claims.get("iat")) or claims["iat"] > now + SSO_LEEWAY:
        return "iat"
    if not _same(claims.get("nonce"), nonce):
        return "nonce"
    if not isinstance(claims.get("sub"), str) or not 0 < len(claims["sub"]) <= 255:
        return "sub"
    return None


def idp_mfa(claims: dict, amr_trusted, acr_trusted) -> bool:
    """The provider says a second factor was used (RFC 8176 ``amr`` or an ``acr`` value) and the university trusts it."""
    amr, acr = claims.get("amr"), claims.get("acr")
    said = strings(amr)
    return bool(said & strings(amr_trusted)) or isinstance(acr, str) and acr in strings(acr_trusted)


def strings(v) -> set[str]:
    """The strings of a JSON list; anything else is empty (a misconfigured "mfa" string must not trust "m", "f", "a")."""
    return {x for x in v if isinstance(x, str) and x} if isinstance(v, (list, tuple)) else set()


def verified_email(claims: dict) -> str | None:
    """The e-mail address only when the provider says it is verified (JSON true, not a string)."""
    email = claims.get("email")
    if claims.get("email_verified") is True and isinstance(email, str) and "@" in email:
        return email.strip().lower()[:254]
    return None


def student_number(claims: dict, claim: str | None) -> str | None:
    v = claims.get(claim) if isinstance(claim, str) and claim else None
    v = str(v).strip() if isinstance(v, (str, int)) and not isinstance(v, bool) else ""
    return v[:64] or None


# ---------------------------------------------------------------- two administrators (Task 49, I-17; SA-01, SA-02, SA-03)
# What one administrator asks and another approves for a staff account (in prod): its label for the request list and the
# owner's notice.
REQUEST_KINDS = {
    "temp_password": S_("Parolun bərpası"),
    "mfa_reset": S_("İkinci addımın sıfırlanması"),
    "sso_link": S_("Universitet hesabının (SSO) bağlanması"),
    "sso_settings": S_("Vahid giriş (SSO) ayarlarının dəyişməsi"),
    "role_change": S_("Əsas rolun dəyişməsi"),
    "email_change": S_("E-poçt ünvanının dəyişməsi"),
    "dept_change": S_("Kafedranın dəyişməsi"),
    "reactivate": S_("Hesabın yenidən aktivləşdirilməsi"),
    "role_grant": S_("Rolun verilməsi"),
}
REQUEST_TTL = 24 * 60 * 60              # an unapproved request expires after a day
TWO_ADMIN_FIELDS = ("role", "email", "department_id")        # a staff account's fields one administrator does not change (SA-01)
FIELD_KIND = {"role": "role_change", "email": "email_change", "department_id": "dept_change"}
OVERSIGHT_ROLES = ("academic_office", "leader", "admin")     # who is told of alerts: a change of these accounts is critical (SA-27)
EMAIL_SETTLE = 7 * 24 * 60 * 60          # SA-03: an administrators' link never goes to an address set in the last week
FORGOT_SETTLE = 24 * 60 * 60             # SA-01: nor a self-service link to an address set in the last day
STUDENT_ACTS = 10                        # temporary passwords, address changes and links of students an hour that alert (N7)
REASON_MIN = 10


def request_reason_problem(reason: str) -> dict | None:
    """A request says why in ten characters at least, more than one repeated character."""
    squeezed = "".join(reason.split())
    if len(squeezed) < REASON_MIN or len(set(squeezed.lower())) < 3:
        return E("Sorğunun səbəbini ən azı {n} simvolla yazın", n=REASON_MIN)
    return None


def frozen(u: dict, grants: list[dict]) -> dict:
    """The account's state a request is asked against: an approval after any change of it is refused (SA-03)."""
    return {"role": u["role"], "email": u["email"], "status": u["status"], "department_id": u["department_id"],
            "grants": sorted(f"{g['role']}:{g['scope_type'] or '-'}:{g['scope_id'] or '-'}" for g in grants)}


def settled(changed_at, now, seconds: int) -> bool:
    """Whether an address set at ``changed_at`` (a datetime or None: never changed since the account was made) is old
    enough to receive a link."""
    return changed_at is None or (now - changed_at).total_seconds() >= seconds


# ---------------------------------------------------------------- password self-service (Task 49, I-18; SA-25)
RESET_TTL = {"self": 30 * 60, "admin": 24 * 60 * 60}      # a link the person asked for; one two administrators approved
RESET_TRIES = 5                                           # wrong second-factor codes that spend a staff member's link


def reset_token() -> str:
    """256 random bits for the link; only its SHA-256 is kept (``token_hash``)."""
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- session anomaly (Task 49, I-21)
ANOMALY_HOLD = 60 * 60          # an act within an hour of a network or browser change is an alert


def network(ip: str | None) -> str:
    """The network a staff session is expected to stay in: an IPv4 /24, an IPv6 /48 (a mapped IPv4 as IPv4)."""
    try:
        addr = ipaddress.ip_address(ip or "")
    except ValueError:
        return (ip or "")[:64]
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return str(ipaddress.ip_network(f"{addr}/{24 if addr.version == 4 else 48}", strict=False))


def browser_family(agent: str | None) -> str:
    """The browser family of a User-Agent (the profile page's names): a new version of the same browser is no change."""
    ua = agent or ""
    for token, name in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari")):
        if token in ua:
            return name
    return "other"


def anomaly(old_ip: str | None, new_ip: str | None, old_agent: str | None, new_agent: str | None) -> bool:
    """Whether a staff session moved to another network or browser family (a change inside one /24 is none)."""
    return network(old_ip) != network(new_ip) or browser_family(old_agent) != browser_family(new_agent)
