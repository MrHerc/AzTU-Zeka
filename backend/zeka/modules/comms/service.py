"""Notification channels beside the portal: the e-mail outbox (Task 36, slice 2) and Web Push (Task 50, CW-02 to CW-05).

``store.notify`` queues an e-mail next to each in-app notification for a recipient with an address who has not turned
that kind off; nothing is queued while no relay is set (the demo). The periodic job ``outbox.send`` renders each due
message in the recipient's language and sends it over one SMTP connection. A failure keeps the message and tries it
again later (``domain.backoff``); a relay that is down or silent stops the batch after one attempt, so a run never
holds the job runner longer than one timeout. No write transaction is open while the relay is talked to.

Push: ``store.notify`` also queues one ``push_outbox`` row per subscription of each recipient who has not turned the kind
off, in the same transaction. The job ``push.send`` (every 30 s) encrypts each due row for its subscription (RFC 8291,
``core/webpush.py``), signs a VAPID token per push service (RFC 8292, kept 12 hours) and posts it from 8 threads within
20 seconds, outside any write transaction, never following a redirect. The VAPID key is ``data/vapid.json`` (0600),
made at the first start before the workers fork, or ``ZEKA_VAPID_PRIVATE``; it never enters the database. When the key
changes, every subscription is removed (browsers subscribe again with the new key). docs/runbooks/push.md.
"""
from __future__ import annotations

import hashlib
import http.client
import ipaddress
import json
import os
import smtplib
import socket
import ssl
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ...core import clock, config, jobs, mail, webpush
from ...core.i18n import LANGS, T3, Lit, S, S_, lit3, localize
from ...core.security import LIMITS
from ...legacy import store
from ...legacy.store import J, begin
from . import domain, repo

BATCH = 100


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def _lang(prefs: dict) -> str:
    lang = prefs.get("lang")
    return lang if isinstance(lang, str) and lang in LANGS else "az"


def _relay() -> dict | None:
    try:
        return mail.settings()
    except mail.MailConfigError:
        return None                       # the job reports the setting; a notification must not fail because of it


def notify_email(c, uids: list[int], kind: str, title, body, link: str):
    """Queue the e-mail copies of one notification (called by ``store.notify`` in the same transaction)."""
    if not _relay():
        return
    at = _iso(clock.now())
    for u in repo.recipients(c, uids):
        prefs = J(u["prefs"], {}) or {}
        if u["email"] and u["status"] == "active" and domain.wants_email(prefs, kind):
            repo.enqueue(c, u["id"], u["email"], kind, "notification", {"title": title, "body": body, "link": link}, _lang(prefs), at)


def queue_to(c, address: str, kind: str, template: str, params: dict, lang: str = "az", user_id: int | None = None) -> bool:
    """Queue one message to an address (Task 30: the exam's root to its teacher and the dean's office)."""
    if not _relay() or not address:
        return False
    repo.enqueue(c, user_id, address, kind, template, params, lang if lang in LANGS else "az", _iso(clock.now()))
    return True


def render(template: str, params: dict, lang: str, base: str) -> tuple[str, str]:
    """(subject, plain text) in ``lang``."""
    if template == "notification":
        title = str(localize(params.get("title") or "", lang))
        body = str(localize(params.get("body") or "", lang))
        lines = [title] + (["", body] if body else [])
        if params.get("link"):
            lines += ["", S("Portalda açın: {url}", lang, url=f"{base}/#{params['link']}")]
        lines += ["", "—", S("Bu məktubu Zəka platformasındakı bildiriş ayarlarınıza görə alırsınız. Ayarları dəyişmək üçün: {url}", lang, url=f"{base}/#/profile/notifications")]
        return title, "\n".join(lines)
    if template == "exam.root":
        subject = S("İmtahan protokolu: {title}", lang, title=params["title"])
        stage = {"close": S_("imtahan bağlandı"), "release": S_("nəticə açıqlandı"), "statement": S_("qrupun imtahan-qiymət cədvəli bağlandı"),
                 "score": S_("dekanlıq balı dəyişdi")}.get(params.get("what", "close"), S_("imtahan bağlandı"))
        lines = [subject, S("Mərhələ: {stage} (hadisə № {seq})", lang, stage=S(stage, lang), seq=params.get("seq", "")), "",
                 S("Zəncirin kökü (64 simvol):", lang), params["root"], "",
                 S("Bu məktubu saxlayın: imtahan jurnalını yoxlamaq üçün kök verilənlər bazasından kənarda qalmalıdır.", lang),
                 S("Yoxlama: python backend/manage.py exam-verify {id} --root {root}", lang, id=params["exam_id"], root=params["root"])]
        if params.get("verify_url"):
            lines += ["", S("Protokol: {url}", lang, url=params["verify_url"])]
        return subject, "\n".join(lines)
    if template == "integrity.root":                # Task 49 (I-25): the grade ledger's root, kept outside the database
        subject = S("Qiymət dəftərinin kökü: {day}", lang, day=params["day"])
        kind = {"daily": S_("gündəlik kök"), "genesis": S_("dəftərin başlanğıcı"), "close": S_("cədvəl bağlandı"),
                "correct": S_("düzəliş tətbiq olundu"), "term_close": S_("semestr bağlandı"),
                "restore": S_("baza ehtiyat nüsxədən bərpa olundu")}.get(params.get("kind", "daily"), S_("gündəlik kök"))
        lines = [subject, S("Mərhələ: {stage} (hadisə № {seq})", lang, stage=S(kind, lang), seq=params.get("seq", "")), "",
                 S("Zəncirin kökü (64 simvol):", lang), params["root"], "",
                 S("Bu məktubu saxlayın: qiymət dəftərini yoxlamaq üçün kök verilənlər bazasından kənarda qalmalıdır. Kök məktubu hər gün "
                   "gəlir; gəlməyən gün sistem işçisinə xəbər verin.", lang),
                 S("Yoxlama: python backend/manage.py integrity-check --root {root}", lang, root=params["root"])]
        if params.get("guards"):                     # SA-34: the outside folders not set or not fit
            lines += ["", S("Diqqət: dəftərin kənar nüsxəsi tam saxlanmır ({problems}). Sistem işçisi docs/runbooks/integrity.md-ə "
                            "görə düzəltməlidir.", lang, problems=", ".join(params["guards"]))]
        return subject, "\n".join(lines)
    raise ValueError(f"unknown template {template!r}")


BUDGET_S = 20                                   # a run stops sending after this long (Checkpoint D, AR-6): other jobs wait no longer


def send_due(c, now: datetime | None = None) -> str:
    """The job ``outbox.send``: the due messages, oldest first, at most ``BATCH`` and ``BUDGET_S`` seconds per run.
    A message that cannot be built or that its recipient refuses for good fails alone; a relay that is down, silent or
    misconfigured leaves every message waiting for the next run, after one attempt."""
    cfg = mail.settings()                 # a wrong setting fails the run with its reason (manage.py jobs status)
    if not cfg:
        return "e-mail is off (ZEKA_SMTP_HOST is not set)"
    t = now or clock.now()
    batch = repo.due(c, _iso(t), BATCH)
    c.commit()
    if not batch:
        return "nothing due"
    from ...legacy.common import BASE_URL
    sent = failed = waiting = skipped = 0
    conn = None
    started = time.monotonic()

    def fail(m, n, why):
        nonlocal failed
        repo.mark_final(c, m["id"], "failed", n, why)
        c.commit()
        failed += 1
    try:
        for i, m in enumerate(batch):
            if time.monotonic() - started > BUDGET_S:
                waiting += len(batch) - i
                break
            u = repo.user(c, m["user_id"]) if m["user_id"] else None
            if u is not None and (u["status"] != "active" or not u["email"] or not domain.wants_email(J(u["prefs"], {}) or {}, m["kind"])):
                repo.mark_final(c, m["id"], "skipped", m["attempts"], "turned off, or the account has no address")
                c.commit()
                skipped += 1
                continue
            try:
                subject, text = render(m["template"], J(m["params"], {}) or {}, m["lang"], BASE_URL["value"])
            except (KeyError, ValueError) as ex:
                fail(m, m["attempts"], f"template: {ex}")
                continue
            n = m["attempts"] + 1
            try:
                if conn is None:
                    try:
                        conn = mail.connect(cfg)
                    except ValueError as ex:             # a setting the relay cannot take (a non-ASCII password): all wait (PY-3)
                        raise smtplib.SMTPException(f"{type(ex).__name__}: {ex}") from ex
                mail.send(conn, cfg, u["email"] if u else m["address"], subject, text, m["lang"])
            except ValueError as ex:                    # this message cannot be written (a header, an address): it alone fails
                fail(m, n, f"{type(ex).__name__}: {ex}")
                continue
            except (OSError, smtplib.SMTPException) as ex:
                if mail.permanent(ex) or n >= domain.MAX_ATTEMPTS:
                    fail(m, n, f"{type(ex).__name__}: {ex}")
                    if mail.permanent(ex):
                        continue
                else:
                    repo.mark_retry(c, m["id"], n, _iso(t + domain.backoff(n)), f"{type(ex).__name__}: {ex}")
                    c.commit()
                    waiting += 1
                waiting += len(batch) - i - 1              # the relay is down, silent or refuses us: the rest wait
                if conn is not None:
                    conn.close()
                    conn = None
                break
            repo.mark_sent(c, m["id"], _iso(clock.now()))
            c.commit()
            sent += 1
    finally:
        if conn is not None:
            try:
                conn.quit()
            except (OSError, smtplib.SMTPException):
                conn.close()
    return f"sent {sent}, waiting {waiting}, failed {failed}, skipped {skipped}"


def prefs(c, user) -> dict:
    """What the notification settings show: each kind with its label and whether it goes by e-mail and by push, and the
    quiet hours (null when turned off)."""
    p = J(user.get("prefs"), {}) or {}
    q = domain.quiet_of(p)
    return {"address": user.get("email"), "relay": bool(_relay()),
            "quiet": {"from": q[0].strftime("%H:%M"), "to": q[1].strftime("%H:%M")} if q else None,
            "kinds": [{"kind": k, "label": label, "email": domain.wants_email(p, k), "push": domain.wants_push(p, k)}
                      for k, label in domain.KINDS.items()
                      if k not in (domain.STAFF_KINDS if user.get("role") == "student" else domain.STUDENT_KINDS)]}


def quiet_hours(c, uids: list[int]) -> dict[int, tuple | None]:
    """Each person's quiet hours, (start, end) of the day or None (the reminders move a tier out of them, CW-30)."""
    out: dict[int, tuple | None] = {}
    for i in range(0, len(uids), 500):
        for r in repo.recipients(c, uids[i:i + 500]):
            out[r["id"]] = domain.quiet_of(J(r["prefs"], {}) or {})
    return out


def set_prefs(c, user, body) -> tuple[str, object]:
    changes, problem = domain.settings_input(body)
    if problem:
        return "invalid", problem
    begin(c)
    p = J(repo.user(c, user["id"])["prefs"], {}) or {}
    for channel in ("email", "push"):
        if channel in changes:
            before = p.get(channel)
            p[channel] = {**(before if isinstance(before, dict) else {}), **changes[channel]}
    if "quiet" in changes:
        p["quiet"] = changes["quiet"]
    repo.set_prefs(c, user["id"], p)
    return "ok", prefs(c, {**user, "prefs": json.dumps(p)})


jobs.periodic("outbox.send", timedelta(minutes=1), send_due)


# ---------------------------------------------------------------- Web Push: the VAPID key (Task 50, CW-05)
KEY_FILE = "vapid.json"
_KEY: dict = {}                       # the process's copy: {"stamp", "key": {"d", "public", "fp", "source"} | None, "error"}
_KEY_LOCK = threading.Lock()


def key_file() -> Path:
    return store.DATA / KEY_FILE


def _private(text) -> int:
    raw = webpush.unb64u(text)
    if len(raw) != 32:
        raise webpush.WebPushError("a VAPID private key is 32 bytes")
    d = int.from_bytes(raw, "big")
    webpush.public_key(d)                              # in [1, n-1]
    return d


def _stamp() -> tuple:
    env = os.environ.get("ZEKA_VAPID_PRIVATE", "").strip()
    if env:
        return ("env", hashlib.sha256(env.encode()).hexdigest())
    try:
        st = key_file().stat()
    except OSError:
        return ("none",)
    return ("file", st.st_mtime_ns, st.st_size)


def _read_key(stamp: tuple) -> dict | None:
    """The key the stamp names; None when there is none; raises (without key bytes in the message) when it is broken."""
    if stamp[0] == "none":
        return None
    if stamp[0] == "env":
        d = _private(os.environ.get("ZEKA_VAPID_PRIVATE", "").strip())
    else:
        doc = json.loads(key_file().read_text(encoding="utf-8"))
        d = _private(doc.get("private") if isinstance(doc, dict) else None)
    pub = webpush.public_key(d)
    return {"d": d, "public": pub, "fp": hashlib.sha256(pub).hexdigest(), "source": stamp[0]}


def push_key() -> dict | None:
    """The VAPID key this process signs with, read again only when its file or ZEKA_VAPID_PRIVATE changed; None when there
    is none or it cannot be read (push is then off; ``ensure_key`` records why for ops.check)."""
    stamp = _stamp()
    with _KEY_LOCK:
        if _KEY.get("stamp") != stamp:
            key, error = None, None
            try:
                key = _read_key(stamp)
            except (OSError, ValueError, KeyError, TypeError) as ex:     # the type only: a message could quote the key
                error = type(ex).__name__
            _KEY.clear()
            _KEY.update(stamp=stamp, key=key, error=error if key or stamp[0] != "none" else "missing")
        return _KEY["key"]


def _write_key(d: int, replace: bool):
    """data/vapid.json, readable by this account only (0600); a new key goes in by an atomic rename."""
    text = json.dumps({"private": webpush.b64u(d.to_bytes(32, "big")), "public": webpush.b64u(webpush.public_key(d)),
                       "created_at": store.iso(store.now())}, indent=1) + "\n"
    path = key_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        try:
            os.chmod(path.parent, 0o700)               # the data directory: this account only (SA-35), like a restore makes it
        except OSError:
            pass                                       # a directory this account does not own: the file's own 0600 still holds
    target = path.with_name(path.name + ".tmp") if replace else path
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if replace else os.O_EXCL), 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(target, 0o600)
    if replace:
        os.replace(target, path)


def ensure_key(c) -> str:
    """At start, before the workers fork (store.init): make the key if there is none, and remove every subscription when
    its fingerprint is not the one recorded (the browsers subscribed with the old key; they subscribe again). A key that
    cannot be read turns push off and is recorded for ops.check; the app starts all the same."""
    prev = store.setting(c, "push_key") or {}
    try:
        if _stamp()[0] == "none":
            try:
                _write_key(webpush.generate_key(), replace=False)
            except FileExistsError:
                pass                                   # another process made it a moment ago: use that one
        key, error = push_key(), _KEY.get("error")
    except OSError as ex:                              # the data directory cannot be written
        key, error = None, type(ex).__name__
    if key is None:
        store.set_setting(c, "push_key", {**prev, "ok": False, "error": error or "missing", "at": store.iso(store.now())})
        c.commit()
        return "unreadable"
    said = "ok"
    if prev.get("fp") and prev["fp"] != key["fp"]:
        n = repo.delete_all_subscriptions(c)
        store.audit(c, None, "push_key_changed", "push", f"{prev['fp'][:16]} → {key['fp'][:16]} · {n}")
        said = f"changed: {n} subscription(s) removed"
    store.set_setting(c, "push_key", {"ok": True, "fp": key["fp"], "source": key["source"], "at": store.iso(store.now())})
    c.commit()
    return said


def rotate_key(c) -> str | None:
    """manage.py push-key --rotate: a new key in data/vapid.json; every subscription is removed and the change audited.
    The running server reads the new file at its next push (push_key watches the file). None while ZEKA_VAPID_PRIVATE is
    set: that value is the key, and the operator changes it there."""
    if os.environ.get("ZEKA_VAPID_PRIVATE", "").strip():
        return None
    _write_key(webpush.generate_key(), replace=True)
    return ensure_key(c)


# ---------------------------------------------------------------- Web Push: subscriptions (CW-02)
def open_demo() -> bool:
    """A demo reachable by anyone: everyone is the same demo account, so a stranger's browser would get its pushes (SA-39)."""
    return not config.prod() and os.environ.get("ZEKA_ALLOW_OPEN_DEMO") == "1"


def enabled(c) -> bool:
    return (store.setting(c, "push") or {}).get("enabled", True) is not False


def available(c) -> bool:
    return not open_demo() and enabled(c) and push_key() is not None


def _device(s: dict, session_id: int | None) -> dict:
    return {"id": s["id"], "device": domain.device_label(s["agent"]), "service": domain.service_name(s["host"]),
            "created_at": s["created_at"], "last_ok_at": s["last_ok_at"], "current": session_id is not None and s["session_id"] == session_id}


def status(c, user) -> dict:
    """GET /api/me/push: whether this account can use push here, and its devices (never an endpoint or a key)."""
    key = push_key()
    return {"available": available(c), "enabled": enabled(c), "open_demo": open_demo(), "demo": not config.prod(),
            "key": webpush.b64u(key["public"]) if key and available(c) else None,
            "devices": [_device(s, user.get("session_id")) for s in repo.subscriptions_of(c, user["id"])]}


def public_key(c) -> str | None:
    key = push_key()
    return webpush.b64u(key["public"]) if key and available(c) else None


def subscribe(c, user, body, agent: str) -> tuple[str, object]:
    """POST /api/push/subscribe with a browser's PushSubscription ({endpoint, keys: {p256dh, auth}}). The same browser of the
    same person is refreshed silently (its session becomes the current one); a new one is told to its owner, audited and
    counted against LIMITS['push_sub']; an endpoint that belonged to someone else moves; past five, the oldest goes."""
    if open_demo():
        return "forbidden", S_("Açıq demoda push bildirişləri bağlıdır: demo hesabı hamı üçün ortaqdır")
    if not available(c):
        return "off", S_("Push bildirişləri hazırda işləmir")
    endpoint = body.get("endpoint")
    host = domain.endpoint_host(endpoint)
    if not host:
        return "invalid", S_("Bu bildiriş ünvanı qəbul edilmir")
    keys = body.get("keys")
    pair = domain.keys_input(keys.get("p256dh"), keys.get("auth")) if isinstance(keys, dict) else None
    if not pair:
        return "invalid", S_("Bildiriş açarları düzgün deyil")
    p256dh, auth = webpush.b64u(pair[0]), webpush.b64u(pair[1])
    uid, session_id, agent = user["id"], user.get("session_id"), (agent or "")[:200]
    begin(c)
    old = repo.subscription_by_endpoint(c, endpoint)
    if old and old["user_id"] == uid:
        repo.refresh_subscription(c, old["id"], session_id, p256dh, auth, agent)
        return "ok", {"id": old["id"], "new": False}
    if not LIMITS["push_sub"].hit(uid, conn=c):
        return "limited", S_("Bir saatda çox sayda yeni cihaz qoşulub. Bir az sonra yenidən cəhd edin.")
    label = domain.device_label(agent)
    # before the new row exists: the owner's other devices are told, never the new one itself
    store.notify(c, uid, "security", T3("Yeni cihaz bildirişlərə qoşuldu"),
                 T3("{device} · {service}", device=label if label == domain.UNKNOWN_DEVICE else Lit(label), service=Lit(domain.service_name(host))),
                 "/profile/notifications")
    at = store.iso(store.now())
    if old:
        repo.move_subscription(c, old["id"], uid, session_id, p256dh, auth, agent, at)
        sid = old["id"]
    else:
        sid = repo.add_subscription(c, uid, session_id, endpoint, host, p256dh, auth, agent, at)
    repo.delete_subscriptions(c, [s["id"] for s in repo.subscriptions_of(c, uid)[domain.MAX_DEVICES:]])
    store.audit(c, uid, "push_subscribe", "push_subscription", f"#{sid} · {host}" + (" · moved" if old else ""))
    return "ok", {"id": sid, "new": True}


def unsubscribe(c, user, sid: int) -> bool:
    if not any(s["id"] == sid for s in repo.subscriptions_of(c, user["id"])):
        return False
    repo.delete_subscriptions(c, [sid])
    store.audit(c, user["id"], "push_unsubscribe", "push_subscription", f"#{sid}")
    return True


def drop_subscriptions(c, uid: int, why: str) -> int:
    """Every push subscription of the account ends (SA-30): a changed or reset password, signing out everywhere, a
    deactivated account. A browser that still has the permission subscribes again at its next sign-in."""
    n = repo.delete_subscriptions(c, repo.subscription_ids(c, user_id=uid))
    if n:
        store.audit(c, uid, "push_dropped", "push_subscription", f"{n} · {why}")
    return n


def drop_session(c, session_id: int | None) -> int:
    """Signing out of a session removes the subscriptions that session made, whatever the browser still does (SA-30)."""
    return repo.delete_subscriptions(c, repo.subscription_ids(c, session_id=session_id)) if session_id else 0


def admin_status(c) -> dict:
    key = push_key()
    state = store.setting(c, "push_key") or {}
    return {"enabled": enabled(c), "open_demo": open_demo(), "key_ok": key is not None, "source": key["source"] if key else None,
            "fingerprint": key["fp"][:16] if key else None, "key_error": None if key else _KEY.get("error") or state.get("error") or "missing",
            "subscriptions": repo.count_subscriptions(c), "last_day": repo.push_counts(c, _iso(clock.now() - timedelta(days=1)))}


def set_enabled(c, user, on: bool) -> dict:
    store.set_setting(c, "push", {"enabled": bool(on)})
    store.audit(c, user["id"], "push_enabled" if on else "push_disabled", "settings", "")
    return admin_status(c)


# ---------------------------------------------------------------- Web Push: the outbox (CW-03)
def notify_push(c, uids: list[int], kind: str, title, body, link: str, until: datetime | None = None):
    """One push row per subscription of each recipient who wants this kind (called by store.notify, same transaction).
    ``until`` (aware): the push is worth nothing after it, e.g. a deadline; never more than a day."""
    if not uids or not available(c):
        return
    t = clock.now()
    expires = min(t + timedelta(seconds=domain.TTL_S), until or t + timedelta(seconds=domain.TTL_S))
    if expires <= t:
        return
    if kind in domain.PUSH_NEUTRAL:                 # Task 54 (STA-23): not even the kind's name
        title = T3(domain.PUSH_NEUTRAL[kind])
    elif kind not in domain.PUSH_TITLE:             # MRG-SEC-6: a legacy title may name a student; the lock screen gets the kind
        title = T3(domain.KINDS[kind]) if kind in domain.KINDS else "Zəka"
    payload = json.dumps({"t": title, "b": body if kind in domain.PUSH_BODY else "", "l": link or "/"}, ensure_ascii=False)
    items = []
    for i in range(0, len(uids), 500):
        for s in repo.push_targets(c, uids[i:i + 500]):
            if s["status"] == "active" and domain.wants_push(J(s["prefs"], {}) or {}, kind):
                items.append((s["id"], s["user_id"], kind, payload, domain.urgency(kind), domain.topic(kind, link), _iso(t), _iso(expires), _iso(t)))
    repo.enqueue_push(c, items)


# ---------------------------------------------------------------- Web Push: the job push.send (CW-04)
PUSH_BATCH = 200
THREADS = 8
PUSH_BUDGET_S = 20
CHUNK = 25                           # rows one thread sends over one connection
CLAIM = timedelta(minutes=2)         # a row being sent is not due again before this (a lost thread's rows come back)
TIMEOUT_S = 10                       # a socket operation
MAX_REPLY = 4096                     # at most this much of a push service's answer is read
PUSH_MAX_ATTEMPTS = 12
EXAM_WAIT = timedelta(minutes=5)
TOKEN_S = 12 * 3600                  # a VAPID token's lifetime; one is signed per push service and reused (SA-36)
_TLS = ssl.create_default_context()  # CERT_REQUIRED and check_hostname (SA-32)
_POOL: list[ThreadPoolExecutor] = []
_TOKENS: dict[tuple[str, str], tuple[str, float]] = {}


def _pool() -> ThreadPoolExecutor:
    if not _POOL:
        _POOL.append(ThreadPoolExecutor(max_workers=THREADS, thread_name_prefix="push"))
    return _POOL[0]


def _subject() -> str:
    """RFC 8292 ``sub``: the operator's security contact (never a person's address), else the portal's https address."""
    contact = os.environ.get("ZEKA_SECURITY_CONTACT", "").strip()
    if contact.startswith(("mailto:", "https://")) and not any(ch.isspace() for ch in contact):
        return contact
    from ...legacy.common import BASE_URL                  # here: common imports the modules' routes
    base = BASE_URL["value"]
    return base if base.startswith("https://") else "mailto:push@zeka.invalid"


def _vapid(key: dict, endpoint: str, now: float) -> str:
    aud = webpush.origin(endpoint)
    got = _TOKENS.get((aud, key["fp"]))
    if got and got[1] - now > 3600:
        return got[0]
    exp = int(now) + TOKEN_S
    header = webpush.vapid_header(key["d"], endpoint, _subject(), exp)
    _TOKENS[(aud, key["fp"])] = (header, exp)
    return header


def _message(r: dict, lang: str) -> bytes:
    """What the service worker shows: a title, a short public text for some kinds, the page to open. Never a score."""
    p = J(r["payload"], {}) or {}
    title = domain.clip(str(localize(p.get("t") or "", lang)), 120) or "Zəka"
    body = domain.clip(str(localize(p.get("b") or "", lang)), 300) if r["kind"] in domain.PUSH_BODY else ""
    link = p["l"] if store.internal_link(p.get("l")) else "/"
    msg = {"title": title, "body": body, "link": link, "tag": r["topic"] or r["kind"], "kind": r["kind"]}
    data = json.dumps(msg, ensure_ascii=False).encode()
    while len(data) > domain.MAX_PAYLOAD:
        msg["body"] = domain.clip(msg["body"], max(1, len(msg["body"]) // 2)) if msg["body"] else ""
        msg["title"] = domain.clip(msg["title"], 60) if not msg["body"] else msg["title"]
        data = json.dumps(msg, ensure_ascii=False).encode()
    return data


def _connect(host: str) -> http.client.HTTPConnection:
    return http.client.HTTPSConnection(host, 443, timeout=TIMEOUT_S, context=_TLS)


def _post(host: str, path: str, headers: dict, body: bytes, conns: dict) -> tuple[int, str | None]:
    """One POST over the thread's connection to the host: (status, Retry-After). http.client follows no redirect, and at
    most MAX_REPLY bytes of the answer are read; a connection with an unread rest is closed, never reused."""
    conn = conns.get(host)
    if conn is None:
        conn = conns[host] = _connect(host)
    try:
        conn.request("POST", path, body=body, headers=headers)
        resp = conn.getresponse()
        resp.read(MAX_REPLY)
        code, after = resp.status, resp.getheader("Retry-After")
    except BaseException:
        conns.pop(host, None)
        conn.close()
        raise
    if not resp.isclosed():
        conns.pop(host, None)
        conn.close()
    return code, after


def _path(endpoint: str) -> str:
    rest = endpoint[len("https://"):]
    return "/" + rest.split("/", 1)[1] if "/" in rest else "/"


def _address_ok(host: str) -> bool:
    """In prod every address the push service's name resolves to is public (integration/webhooks.py, SEC-E6)."""
    if not config.prod():
        return True
    try:
        infos = socket.getaddrinfo(host, 443)
    except OSError:
        return True                                         # the post itself fails and is tried again
    return all(ipaddress.ip_address(i[4][0]).is_global for i in infos)


def _deliver(items: list[dict], deadline: float) -> list[tuple]:
    """Send one chunk (one host) in a worker thread: (row id, outcome, HTTP status, Retry-After or error) each. No database."""
    out: list[tuple] = []
    conns: dict = {}
    if items and not _address_ok(items[0]["host"]):          # one host per chunk: resolved once, before its connection
        return [(it["id"], "retry", None, "PermissionError") for it in items]
    try:
        for i, it in enumerate(items):
            if time.monotonic() > deadline:
                out += [(x["id"], "wait", None, None) for x in items[i:]]
                break
            try:
                body = webpush.encrypt(it["message"], webpush.unb64u(it["p256dh"]), webpush.unb64u(it["auth"]))
            except (webpush.WebPushError, ValueError, TypeError) as ex:       # one bad row fails alone (SA-32)
                out.append((it["id"], "failed", None, f"encryption: {type(ex).__name__}"))
                continue
            headers = {"TTL": str(it["ttl"]), "Urgency": it["urgency"], "Content-Encoding": "aes128gcm",
                       "Content-Type": "application/octet-stream", "Authorization": it["vapid"]}
            if it["topic"]:
                headers["Topic"] = it["topic"]
            try:
                code, after = _post(it["host"], it["path"], headers, body, conns)
                out.append((it["id"], domain.outcome(code), code, after))
            except Exception as ex:                    # noqa: BLE001  the network's failure is this host's, for this run
                out.append((it["id"], "retry", None, f"{type(ex).__name__}"))
                out += [(x["id"], "wait", None, None) for x in items[i + 1:]]
                break
    finally:
        for conn in conns.values():
            conn.close()
    return out


def send_push(c, now: datetime | None = None) -> str:
    """The job ``push.send``: due rows, oldest first, at most PUSH_BATCH and PUSH_BUDGET_S seconds per run. Each row is
    checked again first: the account still active, the kind still wanted, no exam in progress (it waits, SA-37), outside
    the person's quiet hours (it waits until they end), not expired. No write transaction is open while posting."""
    key = push_key()
    if key is None:
        return "push is off: no VAPID key (docs/runbooks/push.md)"
    if open_demo() or not enabled(c):
        return "push is off"
    t = now or clock.now()
    at = _iso(t)
    due = repo.push_due(c, at, PUSH_BATCH)
    c.commit()
    if not due:
        return "nothing due"
    taking = _exam_takers(c, [r["user_id"] for r in due])
    c.commit()
    counts = dict.fromkeys(("sent", "waiting", "held", "gone", "failed", "expired", "dropped"), 0)
    send = []
    for r in due:
        prefs = J(r["prefs"], {}) or {}
        expires = datetime.fromisoformat(r["expires_at"])
        if expires <= t:
            repo.push_end(c, r["id"], "expired", r["attempts"], None, "expired")
            counts["expired"] += 1
        elif r["user_status"] != "active" or not domain.wants_push(prefs, r["kind"]):
            repo.push_end(c, r["id"], "dropped", r["attempts"], None, "the account or the kind is turned off")
            counts["dropped"] += 1
        elif r["user_id"] in taking:
            repo.push_wait(c, r["id"], _iso(t + EXAM_WAIT))
            counts["held"] += 1
        elif (end := domain.quiet_end(prefs, t.astimezone(clock.zone()).replace(tzinfo=None))) is not None:
            until = end.replace(tzinfo=clock.zone()).astimezone(timezone.utc)
            if until >= expires:
                repo.push_end(c, r["id"], "expired", r["attempts"], None, "the quiet hours outlast it")
                counts["expired"] += 1
            else:
                repo.push_wait(c, r["id"], _iso(until))
                counts["held"] += 1
        else:
            repo.push_wait(c, r["id"], _iso(t + CLAIM))                    # claimed: no other run sends it meanwhile
            send.append(r)
    c.commit()
    started = time.monotonic()
    deadline = started + PUSH_BUDGET_S
    by_host: dict[str, list[dict]] = {}
    for r in send:
        endpoint = r["endpoint"]
        by_host.setdefault(r["host"], []).append({
            "id": r["id"], "host": r["host"], "path": _path(endpoint),
            "p256dh": r["p256dh"], "auth": r["auth"], "urgency": r["urgency"], "topic": r["topic"],
            "ttl": max(0, int((datetime.fromisoformat(r["expires_at"]) - t).total_seconds())),
            "message": _message(r, _lang(J(r["prefs"], {}) or {})), "vapid": _vapid(key, endpoint, t.timestamp())})
    futures = [_pool().submit(_deliver, items[i:i + CHUNK], deadline) for items in by_host.values() for i in range(0, len(items), CHUNK)]
    results: list[tuple] = []
    for f in futures:
        try:
            results += f.result(timeout=max(0.1, deadline + TIMEOUT_S + 5 - time.monotonic()))
        except FutureTimeout:
            pass                                       # its rows stay claimed and come back after CLAIM
    rows_by_id = {r["id"]: r for r in send}
    done = clock.now()
    for n, (oid, what, code, extra) in enumerate(results):
        r = rows_by_id[oid]
        tries = r["attempts"] + 1
        if what == "sent":
            repo.push_end(c, oid, "sent", tries, code, None, _iso(done))
            repo.subscription_ok(c, r["subscription_id"], store.iso(store.now()))
        elif what == "gone":
            repo.delete_subscriptions(c, [r["subscription_id"]])           # 404/410: the browser dropped it (RFC 8030 §7.3)
        elif what == "wait":
            repo.push_wait(c, oid, at)
            counts["waiting"] += 1
            continue
        elif what == "retry":
            nxt = done + domain.retry_after(extra if code else None, tries)
            if tries >= PUSH_MAX_ATTEMPTS or nxt >= datetime.fromisoformat(r["expires_at"]):
                repo.push_end(c, oid, "expired", tries, code, f"HTTP {code}" if code else extra)
                what = "expired"
            else:
                repo.push_retry(c, oid, tries, _iso(nxt), code, f"HTTP {code}" if code else extra or "")
                what = "waiting"
        else:
            repo.push_end(c, oid, "failed", tries, code, f"HTTP {code}" if code else extra)
        counts[what] += 1
        if n % 50 == 49:
            c.commit()
    c.commit()
    return " · ".join(f"{k} {v}" for k, v in counts.items())


def _exam_takers(c, uids: list[int]) -> set[int]:
    from ..exam import service as exam                     # here: the exam module imports the legacy layer
    return exam.taking(c, uids)


def send_test(c, uid: int, by: str) -> int:
    """manage.py push-test --user U: a fixed text to each of the account's subscriptions, audited; the job sends it."""
    n = len(repo.subscriptions_of(c, uid))
    store.notify(c, uid, "security", T3("Zəka: sınaq bildirişi"), T3("Bu bildirişi görürsünüzsə, push kanalı işləyir."), "/notifications")
    store.audit(c, None, "push_test", "push", f"#{uid} · {n} · {by}")
    return n


# ---------------------------------------------------------------- the fan-out of a large notification (Task 50, SA-40)
FANOUT_NOW = 100                     # at most this many recipients are written inside the request that notifies them
FANOUT_PART = 200                    # one transaction of the job
FANOUT_PARTS = 5                     # per run


def notify_many(c, uids, kind: str, title, body, link: str, email: bool = True, push: bool = True) -> int:
    """``store.notify`` for a crowd: up to FANOUT_NOW recipients at once, more by the job ``notify.fanout`` (the request
    only writes its intent, so a post to a lecture stream of 300 never holds the write lock for all of them). Returns
    how many are told."""
    ids = list(dict.fromkeys(uids))
    title, body = (lit3(v) if isinstance(v, Lit) else v for v in (title, body))    # kept as written through the job (CR-ACC-1)
    if len(ids) <= FANOUT_NOW:
        if ids:
            store.notify(c, ids, kind, title, body, link, email=email, push=push)
        return len(ids)
    repo.fanout_add(c, kind, json.dumps(title, ensure_ascii=False), json.dumps(body, ensure_ascii=False), link, ids, email, push,
                    store.iso(store.now()))
    return len(ids)


def withdraw(c, link: str, uids: list[int], kinds: tuple[str, ...]) -> int:
    """What was said about a page that no longer exists (a deleted assignment, whose id a new one may take): the
    recipients' notifications linked to it, their pushes of ``kinds`` not sent yet and a fan-out still under way."""
    return repo.withdraw(c, link, list(dict.fromkeys(uids)), [t for k in kinds if (t := domain.topic(k, link))])


def withdraw_own(c, link: str, uid: int, kinds: tuple[str, ...]) -> int:
    """Task 52 (MSA-21): what one person was told about a page they have now read (a conversation): their notifications
    linked to it, their pushes of ``kinds`` and e-mail copies not sent yet. Never anyone else's, never a fan-out under way
    (``withdraw`` would end the fan-out of a class's other members)."""
    return repo.withdraw_own(c, link, uid, [t for k in kinds if (t := domain.topic(k, link))])


def email_wanted(c, uids: list[int], kind: str) -> list[dict]:
    """Task 52 (MSG-11): of these people, those with an address and an active account who chose e-mail for ``kind``, each
    with their address and language (the messaging digest goes to them only); none while no relay is set."""
    if not _relay():
        return []
    out = []
    for i in range(0, len(uids), 500):
        for u in repo.recipients(c, uids[i:i + 500]):
            prefs = J(u["prefs"], {}) or {}
            if u["email"] and u["status"] == "active" and domain.wants_email(prefs, kind):
                out.append({"id": u["id"], "email": u["email"], "lang": _lang(prefs)})
    return out


def fanout(c) -> str:
    """Every 30 s: the oldest intents, FANOUT_PART recipients per transaction, each recipient once (the count sent is
    committed with their rows)."""
    told = 0
    for _ in range(FANOUT_PARTS):
        f = repo.fanout_next(c)
        if not f:
            break
        ids = json.loads(f["recipients"])
        part = ids[f["sent"]:f["sent"] + FANOUT_PART]
        if part:
            store.notify(c, part, f["kind"], json.loads(f["title"]), json.loads(f["body"]), f["link"], email=bool(f["email"]),
                         push=bool(f["push"]))
            told += len(part)
        if f["sent"] + len(part) >= len(ids):
            repo.fanout_done(c, f["id"])
        else:
            repo.fanout_sent(c, f["id"], f["sent"] + len(part))
        c.commit()
    return f"told {told}"


jobs.periodic("push.send", timedelta(seconds=30), send_push)
jobs.periodic("notify.fanout", timedelta(seconds=30), fanout)
