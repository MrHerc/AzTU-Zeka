"""Sign-in, password change and the administrator's password actions (tasks/todo.md, Task 10).

Every sign-in attempt that is not blocked costs exactly one scrypt, also for an unknown account or an account without
a password, so the answer and its timing do not reveal whether an account exists. scrypt always runs before the first
write of the request: no write transaction is open while it computes.
"""
from __future__ import annotations

import math
import time
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from ...core import clock, config, ledger
from ...core.i18n import S_, T3
from ...core.security import LIMITS
from ...legacy.store import ROOT, audit, notify, now
from ..integrity import service as integrity
from . import domain, repo

BLOCKLIST = ROOT / "content" / "password-blocklist.txt"
CONTEXT = ("aztu", "zəka", "zeka", "texniki", "universitet", "azerbaijan", "azərbaycan")


@lru_cache(maxsize=1)
def blocklist(path: Path = BLOCKLIST) -> frozenset[str]:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return frozenset(domain.normalize(x).strip().lower() for x in lines if x.strip() and not x.startswith("#"))


@lru_cache(maxsize=1)
def _dummy() -> str:
    """Hash checked for unknown accounts: same cost, never matches (its password is thrown away)."""
    return domain.hash_password(domain.temporary_password() + domain.temporary_password())


def sign_in(c, login: str, password: str, ip: str, t: float | None = None):
    """('ok', user) | ('blocked', seconds to wait) | ('wrong', None)."""
    t = time.time() if t is None else t
    typed, client = login.strip().lower()[:254], domain.client_key(ip)
    u = repo.find_login(c, typed) if typed else None
    account = u["username"] if u else typed     # one counter per account, whether it was typed as name or e-mail
    wait = max(repo.block_wait(c, account, client, t), repo.lock_wait(u) if u else repo.block_wait(c, account, "*", t))
    if wait:                                   # checked before scrypt; a refused attempt is not counted
        return "blocked", math.ceil(wait)
    ok = domain.verify(password, (u["password_hash"] if u else None) or _dummy())
    if not (ok and u and u["password_hash"] and u["status"] == "active"):
        if repo.record_failure(c, account, client, t):
            audit(c, u["id"] if u else None, "login_blocked", "user", f"{account} · {client}")
        if u and repo.account_failure(c, u["id"]):
            audit(c, u["id"], "account_locked", "user", account)
        elif not u:
            repo.unknown_failure(c, account, t)
        return "wrong", None
    new_hash = domain.hash_password(password) if domain.needs_rehash(u["password_hash"]) else None   # before the writes
    repo.signed_in(c, account, client, u["id"], new_hash, complete=scope_after_password(u) != "mfa")
    return "ok", repo.user(c, u["id"])


def context_words(u) -> list[str]:
    return [u["username"], (u["email"] or "").split("@")[0], *(u["full_name"] or "").split(), *CONTEXT]


def change_password(c, u, current: str, new: str, ip: str, t: float | None = None):
    """('ok', None) | ('blocked', seconds) | ('wrong', None) | ('weak', reason) | ('no_password', None): in prod an account
    with no password (one that signs in through the provider) gets its first one only from the e-mailed link or a
    temporary password, never from a session that proves nothing more (Task 49 review, SEC-INT-2: SA-21)."""
    t = time.time() if t is None else t
    if not u["password_hash"] and config.prod():
        return "no_password", None
    account, client = u["username"], domain.client_key(ip)
    wait = repo.block_wait(c, account, client, t)
    if wait:
        return "blocked", math.ceil(wait)
    problem = domain.policy_problem(new, mfa=bool(u["totp_enabled_at"]), context=context_words(u), blocklist=blocklist())
    if u["password_hash"] and not domain.verify(current, u["password_hash"]):
        if repo.record_failure(c, account, client, t):
            audit(c, u["id"], "login_blocked", "user", f"{account} · {client}")
        return "wrong", None
    if problem:
        return "weak", problem
    repo.set_password(c, u["id"], domain.hash_password(new), must_change=False)
    audit(c, u["id"], "password_changed", "user", u["username"])
    return "ok", None


def new_temporary() -> tuple[str, str]:
    """(a one-time password, its hash). The hash takes 0.1 s of scrypt: call it before the write lock."""
    password = domain.temporary_password()
    return password, domain.hash_password(password)


def issue_temporary(c, admin, target, made: tuple[str, str] | None = None) -> str:
    """A one-time password the administrator hands over; the account must change it at its next sign-in. Its owner is
    told (Task 49, I-17). ``made``: a ``new_temporary()`` of a caller that already holds the write lock."""
    password, hashed = made or new_temporary()
    repo.set_password(c, target["id"], hashed, must_change=True)
    repo.unlock(c, target)
    end_sessions(c, target["id"], "temp_password")      # whoever was signed in with the old password is out
    audit(c, admin["id"], "temp_password", "user", target["username"])
    tell_owner(c, target["id"], "temp_password")
    return password


# ---------------------------------------------------------------- two administrators (Task 49, I-17; SA-01, SA-02, N7)
def needs_second_admin(c, u, new_role: str | None = None) -> bool:
    """In prod an act on a staff account, or one that makes an account staff, is a request a second administrator
    approves (the demo keeps one administrator, as it asks no second factor)."""
    return config.prod() and (has_staff_role(c, u) or (new_role is not None and new_role in domain.MFA_ROLES))


LAST_ADMIN = S_("Son aktiv administratorun hesabı deaktiv edilmir və administrator rolu ondan alınmır: əvvəlcə başqa administrator təyin edin")


def last_admin(c, uid: int) -> bool:
    """The account is the only active administrator (by its primary role or a grant): nobody could undo its loss. Read under
    the write lock (``begin``): of two administrators removing each other at once, the second finds itself the last."""
    return repo.active_admins(c) == [uid]


def tell_owner(c, uid: int, kind: str, done: bool = True):
    """The account's owner always hears of an administrator's act on it (in the portal and by e-mail; the kind only)."""
    what = T3(domain.REQUEST_KINDS[kind])
    notify(c, uid, "security", T3("Hesabınız üçün icra edildi: {what}", what=what) if done else
           T3("Hesabınız üçün administrator sorğusu açıldı: {what}", what=what),
           T3("Bunu siz istəməmisinizsə, dərhal universitetin İT xidmətinə xəbər verin."), "/profile")


def student_guard(c, admin, target) -> str | None:
    """N7, SA-01: a way into a student's account (a temporary password, an address, a provider identity) is one
    administrator's act, but never while the student sits an exam (the administrator would sit it in the student's
    name): 'exam'. More than ``STUDENT_ACTS`` an hour by one administrator is an alert."""
    from ..exam import service as exam                       # here: the exam module reads accounts through this one
    if exam.on_open_roster(c, target["id"]):
        return "exam"
    # the directory's update calls it under the write lock: the limiter then counts in that transaction (it would wait for it)
    if not LIMITS["student_access"].hit(admin["id"], conn=c if c.in_transaction else None):
        integrity.alert(c, "student_accounts", "high", actor_id=admin["id"], subject_id=target["id"])
    return None


def _totp_step(u, code: str, t: float) -> int | None:
    """The step the code belongs to. A secret that does not open with the integrity key accepts no code (R1)."""
    secret = ledger.unseal(u["totp_secret"], f"totp:{u['id']}")
    return domain.totp_match(secret, code, t, u["totp_last"]) if secret else None


def seal_secrets(c) -> int:
    """store.seal_registry(), once: the secrets written in clear before 0550 are encrypted; a sealed one holds a ``:``, base32 never."""
    clear = repo.clear_totp(c)
    for u in clear:
        repo.seal_totp(c, u["id"], ledger.seal(u["totp_secret"], f"totp:{u['id']}"))
    if clear:
        audit(c, None, "totp_sealed", "user", str(len(clear)))
    return len(clear)


def second_factor_ok(c, u, code: str, t: float | None = None) -> tuple[bool, str]:
    """The account's TOTP code (a step newer than the last accepted) or one of its recovery codes (spent): (ok, how)."""
    t = time.time() if t is None else t
    if domain.is_recovery_code(code):
        return repo.use_recovery_code(c, u["id"], domain.recovery_hash(code)), "recovery"
    step = _totp_step(u, code, t)
    return step is not None and repo.accept_step(c, u["id"], step), "totp"


def session_moved(c, u, ip: str, agent: str):
    """Task 49 (I-21): a staff session moved to another network or browser family: audited, its owner is told, and its
    next sensitive act asks the second factor again (``sessions.anomaly_at``)."""
    at = clock.local().isoformat(timespec="microseconds")          # a step-up in the same second after it still counts
    repo.session_moved(c, u["session_id"], at, ip, agent)
    audit(c, u["id"], "session_anomaly", "session", f"{domain.network(u.get('session_ip'))} → {domain.network(ip)} · "
          f"{domain.browser_family(u.get('session_agent'))} → {domain.browser_family(agent)}")
    notify(c, u["id"], "security", T3("Sessiyanızın şəbəkəsi və ya brauzeri dəyişdi"),
           T3("Həssas əməliyyatlarda kod yenidən soruşulacaq. Bunu siz etməmisinizsə, sessiyanı sonlandırın və parolunuzu dəyişin."),
           "/profile")
    return at


def role_mix(c, uid: int, primary: str | None = None, grant: str | None = None) -> bool:
    """Whether the account would hold the administrator's role with an academic one (SA-02) after taking ``primary`` as
    its primary role or the grant ``grant``."""
    u = repo.user(c, uid)
    held = repo.granted_roles(c, uid) | {primary or (u["role"] if u else "")} | ({grant} if grant else set())
    return domain.mixes_admin(held)


def held_roles(c, u) -> set[str]:
    """The account's primary role and every role granted to it."""
    return {u.get("primary_role") or u["role"]} | repo.granted_roles(c, u["id"])


def grant_problems(c) -> dict[str, int]:
    return repo.grant_problems(c)
def end_sessions(c, uid: int, why: str, keep: int | None = None) -> int:
    """Every session of the account but ``keep`` ends, and every push subscription with them (Task 50, SA-30): a browser
    someone subscribed with a stolen session gets nothing more. One that still has the permission subscribes again."""
    from ..comms import service as comms               # here: comms reaches the legacy layer, which imports this module
    comms.drop_subscriptions(c, uid, why)
    return repo.end_sessions(c, uid, keep)


def end_session(c, uid: int, session_id: int) -> bool:
    """One of the account's own sessions ends (the profile's list), with the push subscriptions it made (SA-30)."""
    from ..comms import service as comms
    if not repo.end_session(c, uid, session_id):
        return False
    comms.drop_session(c, session_id)
    return True


def end_all_sessions(c, uid: int) -> int:
    """For other modules: the account signs in again (a changed role, a deactivated account)."""
    return end_sessions(c, uid, "sessions_ended")


# For other modules (activation codes, Task 16): the same throttling, policy and password store as a sign-in.
def throttle_wait(c, account: str, ip: str, t: float) -> float:
    return repo.block_wait(c, account, domain.client_key(ip), t)


def throttle_failure(c, account: str, ip: str, t: float) -> bool:
    blocked = repo.record_failure(c, account, domain.client_key(ip), t)
    if blocked:
        audit(c, None, "login_blocked", "user", f"{account} · {domain.client_key(ip)}")
    return blocked


def account(c, uid: int):
    return repo.user(c, uid)


def password_problem(u, password: str) -> dict | None:
    return domain.policy_problem(password, mfa=bool(u["totp_enabled_at"]), context=context_words(u), blocklist=blocklist())


def set_password(c, uid: int, password_hash: str):
    repo.set_password(c, uid, password_hash, must_change=False)


def unlock(c, admin, target, reason: str):
    repo.unlock(c, target)
    audit(c, admin["id"], "account_unlocked", "user", f"{target['username']} · {reason}")


# ---------------------------------------------------------------- second factor (Task 12)
def scope_after_password(u) -> str:
    """What a session reaches right after the right password: the second-factor step, its enrolment, or everything."""
    if u["totp_enabled_at"]:
        return "mfa"
    return "mfa_enroll" if u["role"] in domain.MFA_ROLES else "full"


def _count_failure(c, u, ip: str, t: float):
    account, client = u["username"], domain.client_key(ip)
    if repo.record_failure(c, account, client, t):            # the same counters as wrong passwords (Task 10)
        audit(c, u["id"], "login_blocked", "user", f"{account} · {client}")
    if repo.account_failure(c, u["id"]):
        audit(c, u["id"], "account_locked", "user", account)


def verify_second_factor(c, u, session_id: int, code: str, ip: str, t: float | None = None):
    """('ok', how) | ('blocked', seconds) | ('wrong', attempts left) | ('cancelled', None)."""
    t = time.time() if t is None else t
    wait = repo.block_wait(c, u["username"], domain.client_key(ip), t)
    if wait:
        return "blocked", math.ceil(wait)
    if domain.is_recovery_code(code):
        ok, how = repo.use_recovery_code(c, u["id"], domain.recovery_hash(code)), "recovery"
    else:
        step = _totp_step(u, code, t)
        ok, how = step is not None and repo.accept_step(c, u["id"], step), "totp"
    if ok:
        repo.set_session_scope(c, session_id, "full")
        repo.clear_failures(c, u["username"], domain.client_key(ip), u["id"])     # the sign-in is complete only now
        audit(c, u["id"], "mfa_passed", "session", how)
        return "ok", how
    _count_failure(c, u, ip, t)
    failures = repo.mfa_failure(c, session_id)
    if failures >= domain.MFA_ATTEMPTS:                       # the pending sign-in ends: the password step starts again
        repo.end_session(c, u["id"], session_id)
        audit(c, u["id"], "mfa_cancelled", "session", str(failures))
        return "cancelled", None
    return "wrong", domain.MFA_ATTEMPTS - failures


def reauthenticate(c, u, password: str, ip: str, t: float | None = None):
    """A signed-in person proves who they are again before adding a second factor (SA-21: a stolen session must not add
    its own). ('ok', None) | ('blocked', seconds) | ('wrong', None) | ('no_password', None): an account that signs in
    through the provider only has no password to give."""
    t = time.time() if t is None else t
    if not u["password_hash"]:
        return "no_password", None
    account, client = u["username"], domain.client_key(ip)
    wait = repo.block_wait(c, account, client, t)
    if wait:
        return "blocked", math.ceil(wait)
    if not domain.verify(password, u["password_hash"]):
        if repo.record_failure(c, account, client, t):
            audit(c, u["id"], "login_blocked", "user", f"{account} · {client}")
        return "wrong", None
    return "ok", None


def step_up(c, u, session_id: int, code: str, t: float | None = None):
    """The second factor again, to confirm an act (Task 49, I-09): ('ok', how) | ('enroll', None) | ('wrong', None) |
    ('locked', None). A code is accepted once (a TOTP step newer than the last; a recovery code is spent). The tenth wrong
    code in a row of the account ends this session, tells its owner and the academic office (SA-22)."""
    t = time.time() if t is None else t
    if not u["totp_enabled_at"]:
        return "enroll", None
    if domain.is_recovery_code(code):
        ok, how = repo.use_recovery_code(c, u["id"], domain.recovery_hash(code)), "recovery"
    else:
        step = _totp_step(u, code, t)
        ok, how = step is not None and repo.accept_step(c, u["id"], step), "totp"
    if ok:
        repo.stepped_up(c, session_id, u["id"])
        audit(c, u["id"], "step_up", "session", how)
        enabled = datetime.fromisoformat(u["totp_enabled_at"])
        if (now() - enabled).total_seconds() < 86400:            # SA-21: a factor added in the last day confirms an act
            integrity.alert(c, "new_factor_action", "high", actor_id=u["id"])
        return "ok", how
    if repo.stepup_failure(c, u["id"]) < domain.STEPUP_FAILS:
        return "wrong", None
    repo.clear_stepup_failures(c, u["id"])
    end_session(c, u["id"], session_id)                       # with its push subscriptions (SA-30)
    audit(c, u["id"], "step_up_locked", "session", str(domain.STEPUP_FAILS))
    notify(c, u["id"], "security", T3("Təsdiq kodu dəfələrlə yanlış yazıldı: sessiya bitirildi"),
           T3("Bunu siz etməmisinizsə, parolunuzu dəyişin və administratora xəbər verin."), "/profile")
    integrity.alert(c, "step_up_locked", "high", actor_id=u["id"])
    return "locked", None


def start_enrollment(c, u) -> dict | None:
    """A new secret, kept until it is confirmed with a code; None when a second factor is already active."""
    if u["totp_enabled_at"]:
        return None
    secret = domain.new_totp_secret()
    if not repo.start_totp(c, u["id"], ledger.seal(secret, f"totp:{u['id']}")):          # another session of the account confirmed one meanwhile
        return None
    return {"secret": secret, "uri": domain.otpauth_uri(secret, u["username"])}


def confirm_enrollment(c, u, session_id: int | None, code: str, ip: str, t: float | None = None):
    """('ok', recovery codes) | ('none', None) | ('blocked', seconds) | ('wrong', None)."""
    t = time.time() if t is None else t
    if not u["totp_secret"] or u["totp_enabled_at"]:
        return "none", None
    wait = repo.block_wait(c, u["username"], domain.client_key(ip), t)
    if wait:
        return "blocked", math.ceil(wait)
    step = _totp_step(u, code, t)
    if step is None:
        _count_failure(c, u, ip, t)
        return "wrong", None
    codes = domain.recovery_codes()
    if not repo.enable_totp(c, u["id"], u["totp_secret"], step, [domain.recovery_hash(x) for x in codes]):
        return "none", None
    if session_id:
        repo.set_session_scope(c, session_id, "full")
    audit(c, u["id"], "mfa_enabled", "user", u["username"])
    notify(c, u["id"], "security", T3("Hesabınıza ikinci addım qoşuldu"),          # SA-21: the owner hears of every new factor
           T3("Bunu siz etməmisinizsə, dərhal administratora xəbər verin."), "/profile")
    return "ok", codes


def disable_second_factor(c, u, code: str, ip: str, t: float | None = None) -> str:
    """Students only (staff must keep one): 'ok' | 'forbidden' | 'wrong' | 'none'."""
    t = time.time() if t is None else t
    if u["role"] in domain.MFA_ROLES:
        return "forbidden"
    if not u["totp_enabled_at"]:
        return "none"
    step = _totp_step(u, code, t)
    if step is None or not repo.accept_step(c, u["id"], step):
        _count_failure(c, u, ip, t)
        return "wrong"
    repo.reset_totp(c, u["id"])
    audit(c, u["id"], "mfa_disabled", "user", u["username"])
    return "ok"


def reset_second_factor(c, admin, target, reason: str):
    """A lost device: the account enrols again at its next sign-in; every session it has ends."""
    repo.reset_totp(c, target["id"])
    end_sessions(c, target["id"], "mfa_reset")
    audit(c, admin["id"], "mfa_reset", "user", f"{target['username']} · {reason}")
    tell_owner(c, target["id"], "mfa_reset")


# ---------------------------------------------------------------- single sign-on (Task 14)
def has_staff_role(c, u) -> bool:
    """A staff role as the primary role or in any grant: such an account is never linked automatically."""
    primary = u.get("primary_role") or u["role"]
    return primary in domain.MFA_ROLES or bool(repo.granted_roles(c, u["id"]) & set(domain.MFA_ROLES))


def _first_link(c, cfg: dict, claims: dict):
    """(account, how) for a provider identity seen for the first time, or (None, None). Only a student account is
    linked automatically: by the configured student-number claim, or by an e-mail the provider has verified."""
    number = domain.student_number(claims, cfg.get("student_claim"))
    found = repo.students_by_number(c, number) if number else []
    candidates = [(found[0], "student_no")] if len(found) == 1 else []      # two accounts with one number: none
    email = domain.verified_email(claims)
    u = repo.by_email(c, email) if email else None
    if u:
        candidates.append((u, "email"))
    for u, how in candidates:
        if u["status"] == "active" and not has_staff_role(c, u):
            return u, how
    return None, None


def sso_account(c, cfg: dict, claims: dict):
    """('ok', account) | ('not_found', None). A known (iss, sub) is the only way to an account after its first link,
    so a changed e-mail at the provider never moves a sign-in. No account is ever created here."""
    iss, sub = cfg["issuer"], claims["sub"]
    u = repo.sso_user(c, iss, sub)
    if u:
        return ("ok", u) if u["status"] == "active" else ("not_found", None)
    u, how = _first_link(c, cfg, claims)
    if not u or not repo.add_identity(c, u["id"], iss, sub, domain.verified_email(claims), how):
        audit(c, None, "sso_not_found", "user", f"{iss} · {sub[:64]}")
        return "not_found", None
    audit(c, u["id"], "sso_linked", "user", f"{how} · {iss}")
    return "ok", u


def scope_after_sso(cfg: dict, u, claims: dict) -> str:
    """The provider's second factor counts only when the tenant names the amr/acr values it trusts; otherwise the
    local TOTP step stays, exactly as after a password."""
    if domain.idp_mfa(claims, cfg.get("mfa_amr") or [], cfg.get("mfa_acr") or []):
        return "full"
    return scope_after_password(u)


def link_identity(c, by, target, iss: str, sub: str, email: str | None, how: str) -> bool:
    """The account owner (from a local session) or an administrator binds a provider identity; False when taken."""
    if not repo.add_identity(c, target["id"], iss, sub, email, how):
        return False
    audit(c, by["id"], "sso_linked", "user", f"{how} · {target['username']} · {iss}")
    if how == "admin":                     # Task 49 (N2): the owner hears of a provider identity an administrator bound
        tell_owner(c, target["id"], "sso_link")
    return True
