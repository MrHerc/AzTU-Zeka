"""Password self-service by an e-mail link (Task 49, I-18; security amendment SA-25).

``forgot`` answers the same for every login, known or not, and does the same work for both: one lookup, the rate limits
(5 an hour per client, 3 an hour per account, silently), one queued row (without a user for an unknown login, a disabled
account or one without an address). The job ``password.links`` (every 30 seconds) makes each link's 256-bit token,
keeps its SHA-256 only and e-mails it; no write transaction is open while the relay is talked to. A link is built from
the public address (``--public-url``), never from a request's Host header, and carries the token in the URL fragment
(``/#/reset/<token>``): it reaches the server only in the body of ``POST /api/auth/reset``, never a log or a Referer.

A link works once, for 30 minutes (one two administrators approved: 24 hours); a newer one voids the older ones. A staff
member confirms the new password with the second factor's code or a recovery code: a wrong code does not spend the
link, the fifth does. A staff account without a second factor gets a letter saying that its password is reset by the
administrators. No link goes to an address set in the last day (SA-01). Success ends every session of the account and
tells its owner; nobody is signed in by it.
"""
from __future__ import annotations

import smtplib
from datetime import datetime, timedelta

from ...core import jobs, mail
from ...core.i18n import LANGS, S, T3
from ...core.security import LIMITS
from ...legacy.store import J, audit, iso, notify, now
from ..integrity import service as integrity
from . import domain, repo, service

BATCH = 50


def forgot(c, login: str, ip: str) -> None:
    """Queue a link for the account (if any) the login names; the caller answers the same whatever happens here."""
    typed = (login or "").strip().lower()[:254]
    if not typed:
        return
    u = repo.find_login(c, typed)
    account, client = (u["username"] if u else typed), domain.client_key(ip)
    flood = not LIMITS["forgot_all"].hit("*")                 # the limiters first: each takes the lock in its own transaction
    allowed = LIMITS["forgot_ip"].hit(client) and LIMITS["forgot_account"].hit(account)
    if flood:                                                 # many accounts at once: someone sprays, alert (once an hour)
        integrity.alert(c, "reset_flood", "high", detail=client)
    if not allowed:
        return
    known = u if u and u["status"] == "active" and u["email"] else None
    t = now()
    repo.queue_reset(c, known["id"] if known else None, "self", None, iso(t), iso(t + timedelta(seconds=domain.RESET_TTL["self"])), ip[:64])


def _mail():
    try:
        return mail.settings()
    except mail.MailConfigError:
        return None


def _lang(u) -> str:
    lang = (J(u["prefs"], {}) or {}).get("lang")
    return lang if lang in LANGS else "az"


def letter(kind: str, token: str | None, lang: str, base: str) -> tuple[str, str]:
    """(subject, text) of a link (``token``), or of the notice that a staff account's password is reset by the
    administrators (no token)."""
    subject = S("Zəka: parolun bərpası", lang)
    if token is None:
        return subject, S("Parolunuzun bərpası istənildi. İşçi hesabının parolu ikinci addım olmadan özünüz tərəfindən bərpa edilmir: "
                          "universitetin İT xidmətinə müraciət edin, parolu iki administrator bərpa edir. Bunu siz istəməmisinizsə, "
                          "bu məktubu nəzərə almayın.", lang)
    link = f"{base}/#/reset/{token}"
    if kind == "admin":
        lines = [S("Administratorlar hesabınızın parolunun bərpasını təsdiqləyib. Yeni parol seçmək üçün bu linki açın "
                   "(24 saat etibarlıdır, bir dəfə işləyir):", lang), link, "",
                 S("Bunu siz istəməmisinizsə, dərhal universitetin İT xidmətinə xəbər verin.", lang)]
    else:
        lines = [S("Parolunuzu bərpa etmək üçün bu linki açın (30 dəqiqə etibarlıdır, bir dəfə işləyir):", lang), link, "",
                 S("Bunu siz istəməmisinizsə, bu məktubu nəzərə almayın: parolunuz dəyişməyib.", lang)]
    return subject, "\n".join(lines)


def send_links(c, t: datetime | None = None) -> str:
    """The job ``password.links``: each queued link of an active account with a settled address is made and e-mailed."""
    from ...legacy.common import BASE_URL                     # the public address (--public-url), never a request's Host
    t = t or now()
    batch = repo.queued_resets(c, BATCH)
    if not batch:
        return "nothing queued"
    cfg = _mail()
    sent = dropped = failed = 0
    conn = None
    try:
        for r in batch:
            u = repo.user(c, r["user_id"]) if r["user_id"] else None
            changed = datetime.fromisoformat(u["email_changed_at"]) if u and u["email_changed_at"] else None
            if not cfg or not u or u["status"] != "active" or not u["email"] or r["expires_at"] < iso(t) or \
                    (r["kind"] == "self" and not domain.settled(changed, t, domain.FORGOT_SETTLE)):
                repo.set_reset(c, r["id"], "void")
                if r["kind"] == "admin":                      # approved by two administrators and never sent: say so
                    audit(c, None, "password_link_failed", "user", f"#{r['user_id']} · {'e-mail is off' if not cfg else 'undeliverable'}")
                c.commit()
                dropped += 1
                continue
            no_factor = r["kind"] == "self" and service.has_staff_role(c, u) and not u["totp_enabled_at"]
            token = None if no_factor else domain.reset_token()
            if token:                                         # a link that sends nothing ends none; a self link never ends
                repo.void_resets(c, u["id"], keep=r["id"], spare_admin=r["kind"] == "self")     # the two administrators' one
            repo.set_reset(c, r["id"], "void" if no_factor else "sending", domain.token_hash(token) if token else None)
            c.commit()                                        # no write transaction while the relay is talked to
            subject, text = letter(r["kind"], token, _lang(u), BASE_URL["value"])
            try:
                if conn is None:
                    conn = mail.connect(cfg)
                mail.send(conn, cfg, u["email"], subject, text, _lang(u))
            except (OSError, ValueError, smtplib.SMTPException) as ex:
                repo.set_reset(c, r["id"], "failed")          # its token never left: it opens nothing
                c.commit()
                audit(c, None, "password_link_failed", "user", f"#{u['id']} · {type(ex).__name__}")
                c.commit()
                failed += 1
                if conn is not None:
                    conn.close()
                    conn = None
                continue
            if token:
                repo.set_reset(c, r["id"], "sent", sent_at=iso(now()))
                c.commit()
            sent += 1
    finally:
        if conn is not None:
            try:
                conn.quit()
            except (OSError, smtplib.SMTPException):
                conn.close()
    return f"sent {sent}, dropped {dropped}, failed {failed}" + ("" if cfg else " (e-mail is off: ZEKA_SMTP_HOST is not set)")


def reset(c, token: str, password: str, code: str) -> tuple[str, object]:
    """('ok', None) | ('invalid', None) | ('weak', reason) | ('no_factor', None) | ('wrong', tries left) | ('spent', None).
    The new password's hash is computed before the first write (scrypt holds no lock)."""
    r = repo.reset_by_hash(c, domain.token_hash(token)) if token else None
    if not r or r["status"] != "sent" or r["expires_at"] < iso(now()):
        return "invalid", None
    u = repo.user(c, r["user_id"])
    if not u or u["status"] != "active":
        return "invalid", None
    problem = service.password_problem(u, password)
    if problem:
        return "weak", problem
    new_hash = domain.hash_password(password)
    if r["kind"] == "self" and service.has_staff_role(c, u):
        if not u["totp_enabled_at"]:
            return "no_factor", None
        ok, _ = service.second_factor_ok(c, u, code)
        if not ok:
            n = repo.reset_failure(c, r["id"])
            if n < domain.RESET_TRIES:
                return "wrong", domain.RESET_TRIES - n
            repo.set_reset(c, r["id"], "spent")
            audit(c, u["id"], "password_link_spent", "user", str(n))
            integrity.alert(c, "reset_burned", "high", subject_id=u["id"])
            return "spent", None
    if not repo.use_reset(c, r["id"], iso(now())):
        return "invalid", None
    repo.set_password(c, u["id"], new_hash, must_change=False)
    repo.unlock(c, u)
    repo.void_resets(c, u["id"])
    service.end_sessions(c, u["id"], "password_reset")     # with the push subscriptions (Task 50, SA-30)
    audit(c, u["id"], "password_reset", "user", r["kind"])
    notify(c, u["id"], "security", T3("Parolunuz dəyişdi"), T3("Bunu siz etməmisinizsə, dərhal universitetin İT xidmətinə xəbər verin."),
           "/profile")
    return "ok", None


jobs.periodic("password.links", timedelta(seconds=30), send_links)
