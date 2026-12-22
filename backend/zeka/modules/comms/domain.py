"""Rules of the notification channels (Task 36, slice 2: e-mail; Task 50, CW-02 to CW-04: Web Push). No I/O.

Each in-app notification kind may also go by e-mail and by push. A person turns each channel off or on per kind; the
kinds that would flood an inbox (news, events, practice tests, the academy, Radar digests) start off on both, and a new
assignment, a class announcement and a private comment start off by e-mail only (they come by push and in the portal).
A failed attempt is tried again after 1, 2, 4, ... minutes (at most six hours) and given up after ``MAX_ATTEMPTS``.

Push: a subscription's endpoint must be an https address of a known push service (Google, Mozilla, Apple, Microsoft);
its keys an uncompressed P-256 point and a 16-byte secret. A push carries a title and a link, and a short text only for
the kinds whose text is public (a deadline, a new assignment, an announcement, news): never a score, a comment or a name.
The title is the notice's own only for the kinds written for a lock screen (``PUSH_TITLE``); any other's is its kind's name.
Quiet hours (default 22:00–08:00, Baku time) hold a push until they end.
"""
from __future__ import annotations

import base64
import hashlib
import re
from datetime import datetime, time, timedelta

from ...core import webpush
from ...core.i18n import E, S_

# kind -> label (store.notify's second argument)
KINDS = {"request": S_("Müraciətlər"), "message": S_("Dekanlıqdan mesajlar"), "support": S_("Dəstək sorğuları"),
         "exam": S_("İmtahanlar"), "assignment": S_("Tapşırıqlar"), "deadline": S_("Son tarixlər"), "grade": S_("Qiymətlər və rəylər"),
         "announcement": S_("Sinif elanları"), "comment": S_("Tapşırıq şərhləri"),
         "dm": S_("Şəxsi mesajlar"), "channel": S_("Sinif söhbətləri"), "moderation": S_("Mesaj şikayətləri"), "attendance": S_("Davamiyyət"),
         "schedule": S_("Dərs cədvəli"), "syllabus": S_("Sillabus"), "content": S_("Tədris materialları"), "news": S_("Xəbərlər"), "event": S_("Tədbirlər"), "quiz": S_("Testlər"),
         "academy": S_("AI Akademiya"), "radar": S_("Zəka Radar"), "question": S_("Tələbə sualları"),
         "answer": S_("Suallarıma cavablar"), "plan": S_("Dəstək planı"), "security": S_("Hesabın təhlükəsizliyi"),
         "risk": S_("Erkən xəbərdarlıqlar"), "digest": S_("Səhər xülasəsi")}
# Task 54 (final plan §1.6): the student planner's kinds, shown in a student's settings only
STUDENT_KINDS = frozenset({"risk", "digest"})
STAFF_KINDS = frozenset({"question", "radar", "academy", "attendance"})     # never sent to a student (DAY-17; an absence is a «risk»)
OFF_BY_DEFAULT = frozenset({"news", "event", "quiz", "academy", "radar", "plan"})   # plan: a Radar support plan, like radar (CR-9)
EMAIL_OFF = OFF_BY_DEFAULT | {"assignment", "announcement", "comment"}             # Task 50 (§1.18): in the portal and by push
# Task 52 (MSA-20): a message is never e-mailed (its notices go with email=False); turning "dm" on by e-mail asks for the
# daily digest of the unread counts (messaging.digest), which starts off
EMAIL_OFF |= {"dm", "channel"}
EMAIL_OFF |= STUDENT_KINDS                        # Task 54 (D14, STA-24): a warning and the digest by e-mail only when asked
PUSH_OFF = OFF_BY_DEFAULT
PUSH_BODY = frozenset({"deadline", "assignment", "announcement", "news", "event"})  # a lock screen shows only these texts
# MRG-SEC-6 (SA-28, SA-33): the kinds whose titles were written for a lock screen (a course, an assignment, a public news
# item: never a score or another person's name); any other kind's push says only what it is (its label), its text in the portal
PUSH_TITLE = PUSH_BODY | {"grade", "comment", "grade_change"}
# Task 54 (STA-23): even the kind's name says too much on a lock screen («Erkən xəbərdarlıqlar»); these kinds' pushes
# carry a neutral title and no text
PUSH_NEUTRAL = {"risk": S_("Mənim həftəm"), "digest": S_("Mənim həftəm")}
MAX_ATTEMPTS = 20                                 # about three days of waits (Checkpoint D, T-7): an outage does not lose mail
DEFAULT_QUIET = ("22:00", "08:00")


def _chosen(prefs: dict, channel: str, kind: str):
    by = prefs.get(channel)
    return by.get(kind) if isinstance(by, dict) else None


def wants_email(prefs: dict, kind: str) -> bool:
    chosen = _chosen(prefs, "email", kind)
    return (kind not in EMAIL_OFF) if chosen is None else bool(chosen)


def wants_push(prefs: dict, kind: str) -> bool:
    chosen = _chosen(prefs, "push", kind)
    return (kind not in PUSH_OFF) if chosen is None else bool(chosen)


def backoff(attempts: int) -> timedelta:
    """The wait after the ``attempts``-th failed attempt: 1, 2, 4, ... minutes, at most six hours."""
    return timedelta(minutes=min(2 ** max(0, attempts - 1), 360))


def prefs_input(body) -> tuple[dict, dict | None]:
    """{kind: bool} for known kinds only (the ``email`` part of the settings)."""
    email = body.get("email")
    if not isinstance(email, dict) or not all(k in KINDS and isinstance(v, bool) for k, v in email.items()):
        return {}, E("Bildiriş ayarları düzgün deyil")
    return email, None


_HHMM = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


def settings_input(body) -> tuple[dict, dict | None]:
    """What PUT /api/me/notifications may change: ``email`` and ``push`` ({kind: bool} of known kinds) and ``quiet``
    (``{"from": "HH:MM", "to": "HH:MM"}``, or null for none). Anything else is refused whole."""
    bad = E("Bildiriş ayarları düzgün deyil")
    if not isinstance(body, dict) or not body or set(body) - {"email", "push", "quiet"}:
        return {}, bad
    out: dict = {}
    for channel in ("email", "push"):
        if channel in body:
            v = body[channel]
            if not isinstance(v, dict) or not all(k in KINDS and isinstance(x, bool) for k, x in v.items()):
                return {}, bad
            out[channel] = v
    if "quiet" in body:
        q = body["quiet"]
        if q is None:
            out["quiet"] = "off"
        elif isinstance(q, dict) and set(q) == {"from", "to"} and all(isinstance(q[k], str) and _HHMM.fullmatch(q[k]) for k in q):
            if q["from"] == q["to"]:
                return {}, E("Sakit saatların başlanğıcı və sonu fərqli olmalıdır")
            out["quiet"] = {"from": q["from"], "to": q["to"]}
        else:
            return {}, E("Sakit saatları SS:DD şəklində yazın")
    return out, None


def quiet_of(prefs: dict) -> tuple[time, time] | None:
    """The person's quiet hours (local time), the default when they never chose, None when they turned them off."""
    q = prefs.get("quiet")
    if q == "off":
        return None
    pair = (q["from"], q["to"]) if isinstance(q, dict) and isinstance(q.get("from"), str) and isinstance(q.get("to"), str) \
        and _HHMM.fullmatch(q["from"]) and _HHMM.fullmatch(q["to"]) and q["from"] != q["to"] else DEFAULT_QUIET
    return time.fromisoformat(pair[0]), time.fromisoformat(pair[1])


def quiet_end(prefs: dict, local: datetime) -> datetime | None:
    """When the quiet hours that hold ``local`` (a naive local time) end, or None when it is not within them."""
    q = quiet_of(prefs)
    if q is None:
        return None
    start, end = q
    t = local.time()
    day = local.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
    if start < end:                                   # within one day, e.g. 13:00-15:00
        return day if start <= t < end else None
    if t >= start:                                    # across midnight, e.g. 22:00-08:00: the evening part
        return day + timedelta(days=1)
    return day if t < end else None


# ---------------------------------------------------------------- subscriptions
PUSH_HOSTS = ("fcm.googleapis.com",)                 # exact
PUSH_SUFFIXES = (".push.services.mozilla.com", ".push.apple.com", ".notify.windows.com")
SERVICE = {"fcm.googleapis.com": "Google", ".push.services.mozilla.com": "Mozilla", ".push.apple.com": "Apple",
           ".notify.windows.com": "Microsoft"}
MAX_ENDPOINT = 2048
MAX_DEVICES = 5
_HOST = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+")
_URL_CHARS = re.compile(r"[A-Za-z0-9\-._~:/?\[\]@!$&'()*+,;=%]+")       # RFC 3986's characters: no space, control or backslash
_ENDPOINT = re.compile(r"https://([^/?#]+)(/[^#]*)?")


def endpoint_host(url) -> str | None:
    """The push service's host when ``url`` is an endpoint Zəka may send to (SA-31), else None: https, no credentials, no
    port but 443, no space or control character, at most 2048 characters, a lower-case host that is exactly a known push
    service or ends with one of their domains; never an IP address, an IDN or a host ending with a dot."""
    if not isinstance(url, str) or not 0 < len(url) <= MAX_ENDPOINT or not _URL_CHARS.fullmatch(url):
        return None
    m = _ENDPOINT.fullmatch(url)
    if not m or "@" in m.group(1):
        return None
    host, _, port = m.group(1).partition(":")
    if port not in ("", "443") or not _HOST.fullmatch(host) or any(label.startswith("xn--") for label in host.split(".")):
        return None
    if host in PUSH_HOSTS or host.endswith(PUSH_SUFFIXES):
        return host
    return None


def service_name(host: str) -> str:
    return next((name for k, name in SERVICE.items() if host == k or (k.startswith(".") and host.endswith(k))), host)


UNKNOWN_DEVICE = S_("Brauzer")


def device_label(agent: str) -> str:
    """«Chrome · Android» from a User-Agent, as the sessions list shows it (main.js agentLabel); an unknown one is
    ``UNKNOWN_DEVICE``, which the response translates."""
    ua = agent or ""
    browser = next((name for mark, name in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"),
                                            ("Safari/", "Safari")) if mark in ua), UNKNOWN_DEVICE)
    system = next((name for marks, name in ((("Windows",), "Windows"), (("Android",), "Android"), (("iPhone", "iPad"), "iOS"),
                                            (("Mac OS X",), "macOS"), (("Linux",), "Linux")) if any(m in ua for m in marks)), "")
    return f"{browser} · {system}" if system else browser


def keys_input(p256dh, auth) -> tuple[bytes, bytes] | None:
    """The subscription's public key (65 bytes, on the curve) and secret (exactly 16 bytes), or None."""
    try:
        key, secret = webpush.unb64u(p256dh), webpush.unb64u(auth)
        webpush.decode_point(key)
    except (webpush.WebPushError, TypeError):
        return None
    return (key, secret) if len(secret) == 16 else None


# ---------------------------------------------------------------- the message
TTL_S = 24 * 3600                                    # a push older than a day is dropped, by the job and by the push service
MAX_PAYLOAD = 3072
URGENCY = {"deadline": "high", "security": "high", "news": "low", "event": "low", "quiz": "low", "academy": "low"}


def urgency(kind: str) -> str:
    return URGENCY.get(kind, "normal")


def topic(kind: str, link: str) -> str | None:
    """RFC 8030 §5.4: a later push of the same kind about the same page replaces an undelivered earlier one."""
    if not link:
        return None
    return base64.urlsafe_b64encode(hashlib.sha256(f"{kind}|{link}".encode()).digest()).decode()[:32]


def clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def outcome(status: int) -> str:
    """What a push service's answer means for the row (RFC 8030 §5–8): sent, gone (the subscription ended), retry, failed."""
    if 200 <= status < 300:
        return "sent"
    if status in (404, 410):
        return "gone"
    if status == 429 or status >= 500 or 300 <= status < 400:      # a redirect is not followed: the row waits (SA-32)
        return "retry"
    return "failed"                                                   # 400, 401, 403, 413: our request is wrong


def retry_after(value, attempts: int) -> timedelta:
    """The push service's Retry-After (seconds, at most an hour), else ``backoff``."""
    v = (value or "").strip()
    if v.isascii() and v.isdigit() and len(v) <= 6:
        return timedelta(seconds=min(max(int(v), 1), 3600))
    return backoff(attempts)
