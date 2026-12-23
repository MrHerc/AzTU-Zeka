"""SQL of the identity module (Task 10). Only this file talks to the database."""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from ...core import clock
from ...legacy.store import iso, now, row, rows
from . import domain


def find_login(c, login: str):
    """The account for a typed login: the user name or the e-mail address (both stored in lower case)."""
    return row(c, "SELECT * FROM users WHERE username=? OR email=?", (login, login))


def user(c, uid: int):
    return row(c, "SELECT * FROM users WHERE id=?", (uid,))


def block_wait(c, account: str, client: str, t: float) -> float:
    r = row(c, "SELECT until FROM login_blocks WHERE account=? AND client=?", (account, client))
    return max(0.0, (r["until"] or 0) - t) if r else 0.0


def lock_wait(u) -> float:
    if not u or not u["locked_until"]:
        return 0.0
    return max(0.0, (datetime.fromisoformat(u["locked_until"]) - now()).total_seconds())


def record_failure(c, account: str, client: str, t: float) -> bool:
    """Count one failure of this client for this account; True when it starts a block."""
    c.execute("DELETE FROM login_blocks WHERE first<? AND (until IS NULL OR until<?)", (t - domain.WINDOW, t))
    r = row(c, "SELECT failures, first FROM login_blocks WHERE account=? AND client=?", (account, client))
    failures, first = (r["failures"] + 1, r["first"]) if r and r["first"] >= t - domain.WINDOW else (1, t)
    blocked = failures >= domain.CLIENT_LIMIT
    if blocked:                                  # the block runs from now; counting starts again after it
        failures, first = 0, t
    c.execute("INSERT INTO login_blocks(account,client,failures,first,until) VALUES(?,?,?,?,?) ON CONFLICT(account,client) "
              "DO UPDATE SET failures=excluded.failures, first=excluded.first, until=excluded.until",
              (account, client, failures, first, t + domain.BLOCK if blocked else None))
    return blocked


def account_failure(c, uid: int) -> bool:
    """Count one consecutive failure of the account; True when it locks the account."""
    c.execute("UPDATE users SET failed_count=failed_count+1 WHERE id=?", (uid,))
    if row(c, "SELECT failed_count FROM users WHERE id=?", (uid,))["failed_count"] < domain.ACCOUNT_LIMIT:
        return False
    c.execute("UPDATE users SET failed_count=0, locked_until=? WHERE id=?",
              (iso(now() + timedelta(seconds=domain.BLOCK)), uid))
    return True


def unknown_failure(c, account: str, t: float):
    """A failure for a name no account has: counted in a row of its own ("*") and locked after as many as a real
    account, so the answer to a locked name is the same whether it exists or not."""
    r = row(c, "SELECT failures FROM login_blocks WHERE account=? AND client='*'", (account,))
    n = (r["failures"] if r else 0) + 1
    locked = n >= domain.ACCOUNT_LIMIT
    c.execute("INSERT INTO login_blocks(account,client,failures,first,until) VALUES(?,'*',?,?,?) ON CONFLICT(account,client) "
              "DO UPDATE SET failures=excluded.failures, first=excluded.first, until=excluded.until",
              (account, 0 if locked else n, t, t + domain.BLOCK if locked else None))


def signed_in(c, account: str, client: str, uid: int, new_hash: str | None, complete: bool = True):
    """The password was right. Failure counts clear only when the sign-in is complete: while a second factor is
    pending they stay, or every correct password would buy five more code guesses (Task 12)."""
    if new_hash:
        c.execute("UPDATE users SET password_hash=? WHERE id=?", (new_hash, uid))
    if complete:
        clear_failures(c, account, client, uid)


def clear_failures(c, account: str, client: str, uid: int):
    c.execute("DELETE FROM login_blocks WHERE account=? AND client=?", (account, client))
    c.execute("UPDATE users SET failed_count=0, locked_until=NULL WHERE id=?", (uid,))


def set_password(c, uid: int, password_hash: str, must_change: bool):
    c.execute("UPDATE users SET password_hash=?, must_change=?, failed_count=0, locked_until=NULL WHERE id=?",
              (password_hash, int(must_change), uid))


def unlock(c, u):
    c.execute("UPDATE users SET failed_count=0, locked_until=NULL WHERE id=?", (u["id"],))
    c.execute("DELETE FROM login_blocks WHERE account IN (?, ?)", (u["username"], u["email"] or u["username"]))


# ---------------------------------------------------------------- sessions (Task 11)
def sessions_of(c, uid: int) -> list:
    return rows(c, "SELECT id, created_at, last_seen, ip, agent, anomaly_at FROM sessions WHERE user_id=? ORDER BY last_seen DESC", (uid,))


def session_moved(c, session_id: int, at: str, ip: str, agent: str):
    """Task 49 (I-21): the session's network or browser changed; it carries on from the new one."""
    c.execute("UPDATE sessions SET anomaly_at=?, ip=?, agent=? WHERE id=?", (at, ip, agent, session_id))


def end_session(c, uid: int, session_id: int) -> bool:
    return c.execute("DELETE FROM sessions WHERE id=? AND user_id=?", (session_id, uid)).rowcount == 1


def end_sessions(c, uid: int, keep: int | None = None) -> int:
    """End every session of the account except ``keep``; returns how many ended."""
    return c.execute("DELETE FROM sessions WHERE user_id=? AND id IS NOT ?", (uid, keep)).rowcount


# ---------------------------------------------------------------- second factor (Task 12)
def set_session_scope(c, session_id: int, scope: str):
    c.execute("UPDATE sessions SET scope=?, mfa_at=?, mfa_failures=0 WHERE id=?",
              (scope, iso(now()) if scope == "full" else None, session_id))


def mfa_failure(c, session_id: int) -> int:
    c.execute("UPDATE sessions SET mfa_failures=mfa_failures+1 WHERE id=?", (session_id,))
    r = row(c, "SELECT mfa_failures FROM sessions WHERE id=?", (session_id,))
    return r["mfa_failures"] if r else 0


def start_totp(c, uid: int, secret: str) -> bool:
    """False when a second factor is active: a new secret never replaces a confirmed one."""
    return c.execute("UPDATE users SET totp_secret=?, totp_last=NULL WHERE id=? AND totp_enabled_at IS NULL", (secret, uid)).rowcount == 1


def clear_totp(c) -> list[dict]:
    return rows(c, "SELECT id, totp_secret FROM users WHERE typeof(totp_secret)='text' AND instr(totp_secret, ':')=0")


def seal_totp(c, uid: int, sealed: str):
    c.execute("PRAGMA secure_delete=ON")               # the clear text must not stay in the page's free space
    c.execute("UPDATE users SET totp_secret=? WHERE id=?", (sealed, uid))


def enable_totp(c, uid: int, secret: str, step: int, code_hashes: list[str]) -> bool:
    """The factor whose code was checked goes on; False when another request confirmed one or replaced the secret first."""
    if not c.execute("UPDATE users SET totp_last=?, totp_enabled_at=? WHERE id=? AND totp_enabled_at IS NULL AND totp_secret=?",
                     (step, iso(now()), uid, secret)).rowcount:
        return False
    c.execute("DELETE FROM recovery_codes WHERE user_id=?", (uid,))
    c.executemany("INSERT INTO recovery_codes(user_id,code_hash) VALUES(?,?)", [(uid, h) for h in code_hashes])
    return True


def accept_step(c, uid: int, step: int) -> bool:
    """Record the accepted 30-second step; False when another request used this or a later step first."""
    return c.execute("UPDATE users SET totp_last=? WHERE id=? AND (totp_last IS NULL OR totp_last<?)",
                     (step, uid, step)).rowcount == 1


def use_recovery_code(c, uid: int, code_hash: str) -> bool:
    return c.execute("UPDATE recovery_codes SET used_at=? WHERE user_id=? AND code_hash=? AND used_at IS NULL",
                     (iso(now()), uid, code_hash)).rowcount == 1


def recovery_left(c, uid: int) -> int:
    return row(c, "SELECT COUNT(*) n FROM recovery_codes WHERE user_id=? AND used_at IS NULL", (uid,))["n"]


def stepped_up(c, session_id: int, uid: int):
    """A confirmed step-up: the session holds it for domain.STEPUP_WINDOW, the account's wrong codes start again."""
    c.execute("UPDATE sessions SET stepup_at=? WHERE id=?", (clock.local().isoformat(timespec="microseconds"), session_id))   # after a change this second
    c.execute("UPDATE users SET stepup_failures=0 WHERE id=?", (uid,))


def stepup_failure(c, uid: int) -> int:
    """One more wrong step-up code of the account (across its sessions); the count in a row."""
    return c.execute("UPDATE users SET stepup_failures=stepup_failures+1 WHERE id=? RETURNING stepup_failures", (uid,)).fetchone()[0]


def clear_stepup_failures(c, uid: int):
    c.execute("UPDATE users SET stepup_failures=0 WHERE id=?", (uid,))


def reset_totp(c, uid: int):
    c.execute("UPDATE users SET totp_secret=NULL, totp_last=NULL, totp_enabled_at=NULL WHERE id=?", (uid,))
    c.execute("DELETE FROM recovery_codes WHERE user_id=?", (uid,))


# ---------------------------------------------------------------- roles (Task 13)
def scope_name(c, scope_type: str | None, scope_id) -> str | None:
    """The faculty, department or course of a grant by its name: an administrator approves what they can read (STAFF-5); a
    course with its code and term, or two terms' offerings read the same (RS-3)."""
    if scope_type == "course":
        co = row(c, "SELECT co.code, t.code term, co.name FROM courses co LEFT JOIN academic_terms t ON t.id=co.term_id WHERE co.id=?", (scope_id,))
        return " · ".join(x for x in co.values() if x) if co else None
    table = {"faculty": "faculties", "department": "departments"}.get(scope_type or "")
    r = row(c, f"SELECT name FROM {table} WHERE id=?", (scope_id,)) if table else None  # nosec B608 - constants
    return r["name"] if r else None


def roles_of(c, u) -> list[dict]:
    """The primary role first, then every granted role with its scope."""
    primary = u.get("primary_role") or u["role"]
    return [{"id": None, "role": primary, "scope_type": None, "scope_id": None, "primary": True}] + [
        {**g, "primary": False, "scope_name": scope_name(c, g["scope_type"], g["scope_id"])} for g in rows(c, "SELECT id, role, scope_type, scope_id FROM role_grants WHERE user_id=? "
                                                 "ORDER BY role, scope_type, scope_id", (u["id"],))]


def set_session_role(c, session_id: int, role: str | None):
    c.execute("UPDATE sessions SET role=? WHERE id=?", (role, session_id))


def grant_role(c, uid: int, role: str, scope_type: str | None, scope_id: int | None, by: int) -> int:
    return c.execute("INSERT INTO role_grants(user_id,role,scope_type,scope_id,granted_by,granted_at) VALUES(?,?,?,?,?,?)",
                     (uid, role, scope_type, scope_id, by, iso(now()))).lastrowid


def grant(c, uid: int, grant_id: int):
    return row(c, "SELECT * FROM role_grants WHERE id=? AND user_id=?", (grant_id, uid))


def drop_grant(c, grant_id: int):
    c.execute("DELETE FROM role_grants WHERE id=?", (grant_id,))


# ---------------------------------------------------------------- two administrators (Task 49, I-17)
def begin(c):
    """The write lock before a request's state is read and changed: of two approvals at once, one reads it decided."""
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")


def active_admins(c) -> list[int]:
    """Active accounts holding the administrator's role, as their primary role or by a grant."""
    return [r["id"] for r in rows(c, "SELECT id FROM users WHERE role='admin' AND status='active' UNION SELECT u.id FROM role_grants g "
                                     "JOIN users u ON u.id=g.user_id WHERE g.role='admin' AND u.status='active' ORDER BY 1")]


def grants_of(c, uid: int) -> list[dict]:
    return rows(c, "SELECT role, scope_type, scope_id FROM role_grants WHERE user_id=? ORDER BY role, scope_type, scope_id", (uid,))


def add_admin_request(c, kind: str, uid: int | None, payload: str, reason: str, by: int, at: str, expires: str) -> int:
    return c.execute("INSERT INTO admin_requests(kind,user_id,payload,reason,status,requested_by,requested_at,expires_at) "
                     "VALUES(?,?,?,?,'pending',?,?,?)", (kind, uid, payload, reason, by, at, expires)).lastrowid


def admin_request(c, rid: int):
    return row(c, "SELECT * FROM admin_requests WHERE id=?", (rid,))


def pending_like(c, kind: str, uid: int | None) -> int | None:
    """The pending request of this kind for this account, if one is open already."""
    r = row(c, "SELECT id FROM admin_requests WHERE status='pending' AND kind=? AND user_id IS ? LIMIT 1", (kind, uid))
    return r["id"] if r else None


ADMIN_REQUEST_LIST = ("SELECT r.*, t.full_name target_name, t.username target_username, t.role target_role, t.email target_email, "
                      "t.email_changed_at, e.full_name email_changed_by_name, q.full_name requested_by_name, d.full_name decided_by_name "
                      "FROM admin_requests r LEFT JOIN users t ON t.id=r.user_id LEFT JOIN users e ON e.id=t.email_changed_by "
                      "LEFT JOIN users q ON q.id=r.requested_by LEFT JOIN users d ON d.id=r.decided_by ")


def admin_requests(c, status: str | None, limit: int, offset: int) -> list[dict]:
    """A page of the requests (of one status, or all), the newest first, with the names of the people involved."""
    where = "WHERE r.status=? " if status else ""
    return rows(c, ADMIN_REQUEST_LIST + where + "ORDER BY r.id DESC LIMIT ? OFFSET ?",  # nosec B608: constant text
                (*((status,) if status else ()), limit, offset))


def admin_request_view(c, rid: int) -> dict:
    return row(c, ADMIN_REQUEST_LIST + "WHERE r.id=?", (rid,))  # nosec B608: constant text


def count_admin_requests(c, status: str | None) -> int:
    if status:
        return row(c, "SELECT COUNT(*) n FROM admin_requests WHERE status=?", (status,))["n"]
    return row(c, "SELECT COUNT(*) n FROM admin_requests")["n"]


def decide_admin_request(c, rid: int, status: str, by: int | None, at: str, note: str | None, result: str | None = None) -> bool:
    """True when this call moved the pending request on (of two decisions at once, only one gets True)."""
    return c.execute("UPDATE admin_requests SET status=?, decided_by=?, decided_at=?, note=?, result=? WHERE id=? AND status='pending'",
                     (status, by, at, note, result, rid)).rowcount == 1


def stale_admin_requests(c, at: str) -> list[dict]:
    return rows(c, "SELECT * FROM admin_requests WHERE status='pending' AND expires_at<? ORDER BY id", (at,))


def clear_password(c, uid: int):
    """No password until the owner sets one through the link the administrators approved (the old one stops working)."""
    c.execute("UPDATE users SET password_hash=NULL, must_change=0, failed_count=0, locked_until=NULL WHERE id=?", (uid,))


# ---------------------------------------------------------------- password links (Task 49, I-18)
def queue_reset(c, uid: int | None, kind: str, request_id: int | None, at: str, expires: str, ip: str | None) -> int:
    return c.execute("INSERT INTO password_resets(user_id,kind,request_id,status,created_at,expires_at,ip) VALUES(?,?,?,'queued',?,?,?)",
                     (uid, kind, request_id, at, expires, ip)).lastrowid


def queued_resets(c, limit: int) -> list[dict]:
    return rows(c, "SELECT * FROM password_resets WHERE status='queued' ORDER BY id LIMIT ?", (limit,))


def set_reset(c, rid: int, status: str, token_hash: str | None = None, sent_at: str | None = None):
    c.execute("UPDATE password_resets SET status=?, token_hash=COALESCE(?, token_hash), sent_at=COALESCE(?, sent_at) WHERE id=?",
              (status, token_hash, sent_at, rid))


def void_resets(c, uid: int, keep: int | None = None, spare_admin: bool = False) -> int:
    """Every other link of the account stops working (a newer one is sent, or the password changed); ``spare_admin``: a
    link two administrators approved stays (a self-service request anyone can make for the account never ends it)."""
    return c.execute("UPDATE password_resets SET status='void' WHERE user_id=? AND status IN ('queued','sending','sent') AND id IS NOT ? "
                     "AND (? = 0 OR kind <> 'admin')", (uid, keep, int(spare_admin))).rowcount


def reset_by_hash(c, token_hash: str):
    return row(c, "SELECT * FROM password_resets WHERE token_hash=?", (token_hash,))


def reset_failure(c, rid: int) -> int:
    return c.execute("UPDATE password_resets SET failures=failures+1 WHERE id=? RETURNING failures", (rid,)).fetchone()[0]


def use_reset(c, rid: int, at: str) -> bool:
    """The link is spent by this call (of two uses at once, only one gets True)."""
    return c.execute("UPDATE password_resets SET status='used', used_at=? WHERE id=? AND status='sent'", (at, rid)).rowcount == 1


# ---------------------------------------------------------------- single sign-on (Task 14)
def add_pending(c, state: str, browser_hash: str, nonce: str, verifier: str, link_user_id: int | None, t: float):
    c.execute("DELETE FROM sso_pending WHERE created_at<?", (t - domain.SSO_PENDING,))
    c.execute("INSERT INTO sso_pending(state,browser_hash,nonce,verifier,link_user_id,created_at) VALUES(?,?,?,?,?,?)",
              (state, browser_hash, nonce, verifier, link_user_id, t))


def take_pending(c, state: str):
    """The started sign-in for ``state``, removed in the same statement: only one callback in any worker gets it."""
    return c.execute("DELETE FROM sso_pending WHERE state=? RETURNING *", (state,)).fetchone()


def sso_user(c, iss: str, sub: str):
    return row(c, "SELECT u.* FROM sso_identities i JOIN users u ON u.id=i.user_id WHERE i.iss=? AND i.sub=?", (iss, sub))


def students_by_number(c, number: str) -> list:
    return rows(c, "SELECT * FROM users WHERE student_no=? AND role='student'", (number,))


def by_email(c, email: str):
    return row(c, "SELECT * FROM users WHERE email=?", (email,))


def granted_roles(c, uid: int) -> set[str]:
    return {r["role"] for r in rows(c, "SELECT DISTINCT role FROM role_grants WHERE user_id=?", (uid,))}


def grant_problems(c) -> dict[str, int]:
    """Grants written before Task 49 that its rules refuse: a department head's or dean's office's without a scope (they
    cover nothing now), and accounts holding the administrator's role with an academic one (they act in neither)."""
    unscoped = row(c, "SELECT COUNT(*) n FROM role_grants WHERE role IN ('dept_head','office') AND (scope_type IS NULL OR scope_id IS NULL)")
    mixed = row(c, "SELECT COUNT(*) n FROM users u WHERE (u.role='admin' OR EXISTS (SELECT 1 FROM role_grants g WHERE g.user_id=u.id "
                   "AND g.role='admin')) AND (u.role IN ('teacher','dept_head','office','academic_office') OR EXISTS (SELECT 1 FROM "
                   "role_grants g WHERE g.user_id=u.id AND g.role IN ('teacher','dept_head','office','academic_office')))")
    return {"unscoped_grants": unscoped["n"], "admin_with_academic_role": mixed["n"]}


def add_identity(c, uid: int, iss: str, sub: str, email: str | None, linked_by: str) -> bool:
    """False when this (iss, sub) is bound already, or the account already has a binding with this issuer."""
    return c.execute("INSERT OR IGNORE INTO sso_identities(user_id,iss,sub,email,linked_by,linked_at) VALUES(?,?,?,?,?,?)",
                     (uid, iss, sub, email, linked_by, iso(now()))).rowcount == 1


def identity_seen(c, iss: str, sub: str, email: str | None):
    c.execute("UPDATE sso_identities SET last_login=?, email=? WHERE iss=? AND sub=?", (iso(now()), email, iss, sub))


def identities_of(c, uid: int) -> list:
    return rows(c, "SELECT id, iss, sub, email, linked_by, linked_at, last_login FROM sso_identities WHERE user_id=? "
                   "ORDER BY id", (uid,))


def remove_identity(c, uid: int, identity_id: int):
    """The removed binding, or None."""
    return c.execute("DELETE FROM sso_identities WHERE id=? AND user_id=? RETURNING iss, sub", (identity_id, uid)).fetchone()


# ---------------------------------------------------------------- privacy (Task 40)
# The data inventory (docs/privacy/data-inventory.md is its readable form): every column that holds a person's id, how
# that person's export reads it and what an approved erasure does with it. The export part is a condition on the table
# with :uid, or None: the column does not put the row in the export (the reason is in the document). The erasure part:
# "delete" the rows, or "keep" them (an academic or legal record, or someone else's record naming the person as its
# actor); the users row itself is anonymised. tests/integration/test_privacy.py reads the schema and fails on a column
# that is missing here.
D, K = "delete", "keep"
RELEASED = "exam_id IN (SELECT id FROM exams WHERE status = 'released')"
# a classwork score's event (MRG-SEC-1) is not: it may hold a score not returned yet (the work's row is exported, SA-06)
LEDGER_OWN = "user_id = :uid AND kind NOT IN ('draft', 'work') AND instr(IFNULL(new, ''), '\"status\":\"draft\"') = 0"
INVENTORY: dict[tuple[str, str], tuple[str | None, str]] = {
    ("users", "id"): ("id = :uid", "anonymise"),
    ("academy_progress", "user_id"): ("user_id = :uid", D),
    ("ai_events", "user_id"): ("user_id = :uid", D),         # Task 51: the person's tutor events (stems, never the text)
    ("ai_usage", "user_id"): ("user_id = :uid", "anonymise"),   # Task 51: the counts stay, summed into person 0 (ERASE_FIRST)
    ("activation_codes", "user_id"): ("user_id = :uid", D),
    ("api_tokens", "created_by"): (None, K),
    ("assignments", "created_by"): (None, K),
    ("attempts", "user_id"): ("user_id = :uid", K),
    ("attendance", "user_id"): ("user_id = :uid", K),
    ("attendance", "marked_by"): (None, K),
    ("attendance_opening", "student_id"): ("student_id = :uid", K),
    ("audit", "user_id"): ("user_id = :uid", K),
    ("audit", "ip"): (None, K),                        # Task 49: the address of the request, kept for the audit period
    ("campus_kb", "updated_by"): (None, K),
    ("campus_kb_versions", "changed_by"): (None, K),
    ("club_members", "user_id"): ("user_id = :uid", D),
    ("club_messages", "author_id"): ("author_id = :uid", D),
    ("club_reports", "reporter_id"): ("reporter_id = :uid", D),
    ("club_reports", "resolved_by"): (None, K),
    ("clubs", "leader_id"): ("leader_id = :uid", K),
    ("clubs", "decided_by"): (None, K),
    ("consents", "user_id"): ("user_id = :uid", K),
    ("course_tools", "added_by"): (None, K),
    ("courses", "teacher_id"): ("teacher_id = :uid", K),
    ("doc_keys", "user_id"): (None, D),
    ("documents", "holder_id"): ("holder_id = :uid AND kind NOT IN ('exam_protocol', 'exam_statement')", K),
    ("documents", "issued_by"): (None, K),
    ("enrollments", "user_id"): ("user_id = :uid", K),
    ("exam_attempts", "student_id"): ("student_id = :uid", K),
    ("exam_events", "actor_id"): (None, K),
    ("exam_events", "student_id"): (f"student_id = :uid AND {RELEASED}", K),
    ("exam_forms", "student_id"): (None, K),
    ("exam_proctors", "user_id"): ("user_id = :uid", K),
    ("exam_proctors", "added_by"): (None, K),
    ("exam_roster", "student_id"): ("student_id = :uid", K),
    ("exam_roster", "added_by"): (None, K),
    ("exam_statements", "closed_by"): (None, K),
    ("events", "user_id"): ("user_id = :uid", D),             # Task 39: activity counts, a year
    ("active_days", "user_id"): ("user_id = :uid", D),        # Task 42: the days of those events, for the active-user tiles
    ("exams", "created_by"): (None, K),
    ("feedback", "user_id"): ("user_id = :uid", D),
    ("files", "owner_id"): ("owner_id = :uid", K),
    ("final_grades", "user_id"): ("user_id = :uid", K),
    ("grade_changes", "user_id"): ("user_id = :uid", K),
    # Task 49: the grade ledger is the academic record's history, never erased; a person's export holds the events of
    # their own published values (no draft, no session or request id: SELECTS)
    ("grade_events", "user_id"): (LEDGER_OWN, K),
    ("grade_events", "actor_id"): (None, K),
    ("integrity_alerts", "actor_id"): (None, K),
    ("integrity_alerts", "ack_by"): (None, K),
    ("integrity_alerts", "subject_id"): (None, K),     # the student of a correction, the account an act was on (MRG-SEC-7)
    ("integrity_mail", "user_id"): (None, D),            # Task 49 (SA-29): how many alert e-mails a person got in an hour
    # Task 49, B3: an administrator's request about the person's account is in their export (the record stays); the
    # password links are security records (their token's hash), never exported, deleted a month after they end
    ("admin_requests", "user_id"): ("user_id = :uid", K),
    ("admin_requests", "requested_by"): (None, K),
    ("admin_requests", "decided_by"): (None, K),
    ("password_resets", "user_id"): (None, D),
    ("password_resets", "ip"): (None, K),             # goes with the link's row (password_resets.user_id)
    ("users", "email_changed_by"): (None, K),         # the administrator who set the address (SA-03)
    # Task 49, B2: the statements, their frozen rows and locks, the corrections, the orders and the grading schemes are the
    # academic record (kept); a student's export holds their own rows, locks and corrections
    ("grade_statements", "created_by"): (None, K),
    ("grade_statements", "submitted_by"): (None, K),
    ("grade_statements", "returned_by"): (None, K),
    ("grade_statements", "closed_by"): (None, K),
    ("grade_statement_students", "user_id"): ("user_id = :uid", K),
    ("grade_statement_rows", "user_id"): ("user_id = :uid", K),
    ("grade_locks", "user_id"): ("user_id = :uid", K),
    ("grade_corrections", "user_id"): ("user_id = :uid", K),
    ("grade_corrections", "requested_by"): (None, K),
    ("grade_corrections", "office_by"): (None, K),
    ("grade_corrections", "applied_by"): (None, K),
    ("grade_corrections", "rejected_by"): (None, K),
    ("academic_orders", "entered_by"): (None, K),
    ("grading_snapshots", "taken_by"): (None, K),
    ("scheme_proposals", "proposed_by"): (None, K),
    ("scheme_proposals", "decided_by"): (None, K),
    ("academic_terms", "closed_by"): (None, K),
    ("grade_changes", "changed_by"): (None, K),
    ("grades", "user_id"): ("user_id = :uid AND status = 'published'", K),
    ("grades", "entered_by"): (None, K),
    ("ical_feeds", "user_id"): ("user_id = :uid", D),
    ("interventions", "student_id"): ("student_id = :uid", D),
    ("interventions", "created_by"): (None, K),
    ("lessons", "teacher_id"): ("teacher_id = :uid", K),
    ("materials", "uploaded_by"): (None, K),
    ("messages", "user_id"): ("user_id = :uid", D),
    ("migration_files", "imported_by"): (None, K),             # Task 38: the staff member who loaded a file
    ("news", "author_id"): (None, K),
    ("news_reads", "user_id"): ("user_id = :uid", D),
    ("news_rsvp", "user_id"): ("user_id = :uid", D),
    ("news_saved", "user_id"): ("user_id = :uid", D),
    ("notifications", "user_id"): ("user_id = :uid", D),
    ("office_bookings", "student_id"): ("student_id = :uid", D),
    ("office_bookings", "teacher_id"): (None, K),
    ("office_bookings", "cancelled_by"): (None, K),
    ("office_closures", "teacher_id"): ("teacher_id = :uid", D),     # Task 52 (OH-03): a closed day and its reason, kept 90 days
    ("office_hours", "teacher_id"): ("teacher_id = :uid", K),
    ("outbox", "user_id"): ("user_id = :uid", D),
    ("outcome_items", "mapped_by"): (None, K),
    ("privacy_requests", "user_id"): ("user_id = :uid", K),
    ("push_outbox", "user_id"): ("user_id = :uid", D),
    ("push_subscriptions", "user_id"): ("user_id = :uid", D),
    ("privacy_requests", "decided_by"): (None, K),
    ("qa_replies", "author_id"): ("author_id = :uid", D),
    ("qa_reports", "reporter_id"): ("reporter_id = :uid", D),
    ("qa_reports", "resolved_by"): (None, K),
    ("questions", "created_by"): (None, K),
    ("recovery_codes", "user_id"): ("user_id = :uid", D),
    ("request_events", "actor_id"): (None, K),
    ("request_messages", "author_id"): ("author_id = :uid", K),
    ("requests", "student_id"): ("student_id = :uid", K),
    ("study_groups", "monitor_user_id"): ("monitor_user_id = :uid", K),     # cleared first (ERASE_FIRST)
    ("role_grants", "user_id"): ("user_id = :uid", D),
    ("role_grants", "granted_by"): (None, K),
    ("sessions", "user_id"): ("user_id = :uid", D),
    ("sessions", "ip"): (None, K),                     # goes with the session's row (sessions.user_id)
    ("sso_identities", "user_id"): ("user_id = :uid", D),
    ("sso_identities", "linked_by"): (None, K),
    ("sso_pending", "link_user_id"): (None, D),
    ("student_status_events", "student_id"): ("student_id = :uid", K),
    ("student_status_events", "entered_by"): (None, K),
    ("submissions", "student_id"): ("student_id = :uid", K),
    ("submissions", "graded_by"): (None, K),
    ("submissions", "returned_by"): (None, K),
    # Task 50 (classwork): the private comment thread of a student's work, extensions and the reminders of their deadlines
    ("work_comments", "student_id"): ("student_id = :uid", K),
    ("work_comments", "author_id"): ("author_id = :uid", K),
    ("assignment_extensions", "student_id"): ("student_id = :uid", D),
    ("assignment_extensions", "granted_by"): (None, K),
    ("classwork_reminders", "student_id"): ("student_id = :uid", D),
    # CW-43: the similarity job's terms of a work, a derived copy: not exported, deleted (its flags first, ERASE_FIRST)
    ("submission_texts", "student_id"): (None, D),
    ("submission_revisions", "graded_by"): (None, K),
    ("submission_revisions", "revised_by"): (None, K),
    ("class_posts", "author_id"): ("author_id = :uid", K),
    ("support_messages", "author_id"): ("author_id = :uid", D),
    ("support_tickets", "user_id"): ("user_id = :uid", D),
    ("support_tickets", "assignee_id"): (None, K),
    ("syllabi", "user_id"): (None, K),
    # the syllabus program (S4, SA-17): a reviewer's note is part of the approval record, like the steps; its author
    # exports it (the text with it), the head teacher who resolved it does not
    ("syllabus_notes", "author_id"): ("author_id = :uid", K),
    ("syllabus_notes", "resolved_by"): (None, K),
    ("syllabus_steps", "user_id"): (None, K),
    ("syllabus_versions", "author_id"): (None, K),
    ("syllabus_versions", "decided_by"): (None, K),
    ("teacher_questions", "student_id"): ("student_id = :uid", D),
    ("teaching_units", "teacher_id"): ("teacher_id = :uid", K),
    # Task 48: the timetable builder; the teacher's own availability is in VIA, the deciders and authors are kept
    ("forma3_imports", "imported_by"): (None, K),
    ("tt_availability", "updated_by"): (None, K),
    ("tt_availability_status", "teacher_id"): ("teacher_id = :uid", K),
    ("tt_availability_status", "confirmed_by"): (None, K),
    ("tt_availability_status", "decided_by"): (None, K),
    ("tt_availability_status", "approved_by"): (None, K),
    ("tt_blocks", "updated_by"): (None, K),
    ("tt_dept_status", "set_by"): (None, K),
    ("tt_group_terms", "updated_by"): (None, K),
    ("tt_notes", "author_id"): ("author_id = :uid", K),
    ("tt_notes", "resolved_by"): (None, K),
    ("tt_placements", "changed_by"): (None, K),
    ("tt_reviews", "decided_by"): (None, K),
    ("tt_runs", "requested_by"): (None, K),
    ("tt_terms", "updated_by"): (None, K),
    ("tt_unit_needs", "updated_by"): (None, K),
    ("tt_versions", "created_by"): (None, K),
    ("tt_versions", "published_by"): (None, K),
    ("webhooks", "created_by"): (None, K),
    # Task 52 (messaging): a direct conversation's pair and opener are its members' rows (exported there); a person's
    # messages and the whole of their direct conversations are exported without a deleted or hidden text or the text before
    # an edit (SELECTS, VIA; a class conversation's: their own only) and kept at an erasure in a direct conversation (the
    # other member's record; the author's name goes with the users row), made «silinib» in a class one (MSA-36, by
    # messaging.erase); read marks, mutes, a channel's silence, restrictions and the digest's mark go. A report is the
    # reporter's (exported without its copy and review, OMIT) and kept (MSA-19: never in its author's export); its author,
    # moderators and a pending class notice name people without making the row theirs.
    ("conversations", "a_user_id"): (None, K),
    ("conversations", "b_user_id"): (None, K),
    ("conversations", "opened_by"): (None, K),
    ("conversation_members", "user_id"): ("user_id = :uid", D),
    ("channel_reads", "user_id"): ("user_id = :uid", D),
    ("channel_reads", "silenced_by"): (None, K),
    ("conversation_messages", "author_id"): ("author_id = :uid", K),
    ("conversation_messages", "hidden_by"): (None, K),
    ("message_reports", "reporter_id"): ("reporter_id = :uid", K),
    ("message_reports", "author_id"): (None, K),
    ("message_reports", "opened_by"): (None, K),
    ("message_reports", "decided_by"): (None, K),
    ("messaging_restrictions", "user_id"): ("user_id = :uid", D),
    ("messaging_restrictions", "set_by"): (None, K),
    ("channel_notices", "author_id"): (None, D),
    ("messaging_digests", "user_id"): ("user_id = :uid", D),
    # Task 53 (SA-C43): a teaching document is the course's record once submitted: its creator and its versions' authors
    # export what they wrote; the steps, decisions, notes' resolvers and links name their actor and are kept (as the
    # syllabus's). A document never submitted goes with its creator (ERASE_FIRST); the title page's authors are ids in
    # content_docs.authors (JSON, documented), its reviewers names a teacher typed (never a user)
    ("content_docs", "created_by"): ("created_by = :uid", K),
    ("content_docs", "work_by"): (None, K),
    ("content_authors", "user_id"): ("user_id = :uid", K),     # 0532: the title page's authors, a copy of content_docs.authors
    ("content_versions", "author_id"): ("author_id = :uid", K),
    ("content_versions", "decided_by"): (None, K),
    ("content_steps", "user_id"): (None, K),
    ("content_notes", "author_id"): ("author_id = :uid", K),
    ("content_notes", "resolved_by"): (None, K),
    ("content_figures", "added_by"): (None, K),
    ("content_figures", "confirmed_by"): (None, K),
    ("content_links", "created_by"): (None, K),
    # Task 54 (STA-41): the student's planner rows are their own; a warning's facts are their own published numbers
    ("planner_blocks", "student_id"): ("student_id = :uid", D),
    ("planner_skips", "student_id"): ("student_id = :uid", D),
    ("planner_warnings", "student_id"): ("student_id = :uid", D),
    ("planner_prefs", "student_id"): ("student_id = :uid", D),
}
# Rows without a person column that belong to the person's own records: a released exam's answers (never the form or
# the questions), the history of their requests, the replies to their support tickets (not the desk's internal notes).
VIA = {
    "exam_answers": "attempt_id IN (SELECT a.id FROM exam_attempts a JOIN exams e ON e.id = a.exam_id "
                    "WHERE a.student_id = :uid AND e.status = 'released')",
    "request_events": "request_id IN (SELECT id FROM requests WHERE student_id = :uid)",
    "request_messages": "request_id IN (SELECT id FROM requests WHERE student_id = :uid)",
    "support_messages": "internal = 0 AND ticket_id IN (SELECT id FROM support_tickets WHERE user_id = :uid)",
    "tt_availability": "subject_type = 'teacher' AND subject_id = :uid",
    "tt_blocks": "subject_type = 'teacher' AND subject_id = :uid",
    # Task 50: the versions of the student's own work and their files (the files' rows are in files.owner_id)
    "submission_versions": "submission_id IN (SELECT id FROM submissions WHERE student_id = :uid)",
    "submission_files": "version_id IN (SELECT v.id FROM submission_versions v JOIN submissions s ON s.id = v.submission_id "
                        "WHERE s.student_id = :uid)",
    "submission_revisions": "submission_id IN (SELECT id FROM submissions WHERE student_id = :uid)",
    # Task 52 (MSA-35): a direct conversation is both members' record: the other's messages of it too (SELECTS)
    "conversation_messages": "conversation_id IN (SELECT conversation_id FROM conversation_members WHERE user_id = :uid)",
    # Task 53 (SA-C43): the documents whose title page names the person (content_authors, 0532) and the review notes on
    # the documents they made (SELECTS)
    "content_docs": "id IN (SELECT doc_id FROM content_authors WHERE user_id = :uid)",
    "content_notes": "doc_id IN (SELECT id FROM content_docs WHERE created_by = :uid)",
}
MSG_COLS = ("id, conversation_id, author_id, CASE WHEN deleted_at IS NULL AND (hidden_at IS NULL OR author_id = :uid) THEN text END "
            "AS text, mentions, created_at, edited_at, deleted_at, hidden_at")
# An attempt's score is in the export only once its exam is released; a ledger event without the session and request id.
SELECTS = {
    "grade_events": f"SELECT seq, at, kind, actor_id, course_id, user_id, component, lesson_id, old, new, reason FROM grade_events "
                    f"WHERE {LEDGER_OWN} ORDER BY seq",
    # Task 50 (SA-06): a score and its feedback are the student's only once the work is returned to them
    "submissions": "SELECT id, assignment_id, student_id, submitted_at, late, version_no, returned_at, revision_at, revision_note, "
                   "revision_due, CASE WHEN returned_at IS NOT NULL THEN score END AS score, CASE WHEN returned_at IS NOT NULL "
                   "THEN feedback END AS feedback, CASE WHEN returned_at IS NOT NULL THEN graded_at END AS graded_at, "
                   "CASE WHEN returned_at IS NOT NULL THEN rubric_marks END AS rubric_marks, "
                   "CASE WHEN returned_at IS NOT NULL THEN score_reason END AS score_reason "
                   "FROM submissions WHERE student_id = :uid ORDER BY id",
    # Task 50: a work sent back for revision keeps its earlier score; the student's only if it had been returned to them
    "submission_revisions": "SELECT id, submission_id, version_no, CASE WHEN returned_at IS NOT NULL THEN score END AS score, "
                            "CASE WHEN returned_at IS NOT NULL THEN feedback END AS feedback, "
                            "CASE WHEN returned_at IS NOT NULL THEN rubric_marks END AS rubric_marks, "
                            "CASE WHEN returned_at IS NOT NULL THEN score_reason END AS score_reason, returned_at, note, due_at, revised_at "
                            "FROM submission_revisions WHERE submission_id IN (SELECT id FROM submissions WHERE student_id = :uid) ORDER BY id",
    # Task 52 (MSA-10, MSA-35): the person's own messages and every message of their direct conversations, never the text
    # before an edit, who hid one or the client key; a deleted one's text is not given back (no route gives it), nor one
    # a teacher hid unless it is the person's own
    "conversation_messages": f"SELECT {MSG_COLS} FROM conversation_messages WHERE author_id = :uid UNION SELECT {MSG_COLS} "
                             "FROM conversation_messages WHERE conversation_id IN (SELECT conversation_id FROM conversation_members "
                             "WHERE user_id = :uid) ORDER BY id",
    "exam_attempts": "SELECT a.id, a.exam_id, a.student_id, a.started_at, a.deadline_at, a.submitted_at, a.auto, a.status, a.paused_at, "
                     "CASE WHEN e.status = 'released' THEN a.score END AS score, CASE WHEN e.status = 'released' THEN a.max_score END "
                     "AS max_score FROM exam_attempts a JOIN exams e ON e.id = a.exam_id WHERE a.student_id = :uid ORDER BY a.id",
    # Task 53 (SA-C43): a colleague's document that only names the person comes without its working copy and reviewers
    "content_docs": "SELECT id, course_id, kind, title, weeks, lab_no, authors, city, year, rev, work_at, llm, assisted, created_at, "
                    "CASE WHEN created_by = :uid THEN created_by END AS created_by, CASE WHEN created_by = :uid THEN reviewers END AS reviewers, "
                    f"CASE WHEN created_by = :uid THEN work END AS work FROM content_docs WHERE created_by = :uid OR {VIA['content_docs']} ORDER BY id",
    # ... and another person's review note names its author's role (only a department head writes one), never the person
    "content_notes": "SELECT id, doc_id, version_id, section, text, created_at, resolved_at, 'dept_head' AS author_role, "
                     "CASE WHEN author_id = :uid THEN author_id END AS author_id FROM content_notes "
                     f"WHERE author_id = :uid OR {VIA['content_notes']} ORDER BY id",
}
# Run before the person's own rows: what hangs off them is deleted (reports of their club messages, the replies and
# reports of their forum topics, the messages of their support tickets), and the free text of the timetable rows that are
# kept is cleared (a teacher's availability notes, a grid waiting for the dean's office and its return note, a leave note;
# Task 48); a group's monitor is no longer the erased person.
ERASE_FIRST = (
    "DELETE FROM club_reports WHERE message_id IN (SELECT id FROM club_messages WHERE author_id = :uid)",
    "DELETE FROM qa_reports WHERE topic_id IN (SELECT id FROM teacher_questions WHERE student_id = :uid) "
    "OR reply_id IN (SELECT id FROM qa_replies WHERE author_id = :uid)",
    "DELETE FROM qa_replies WHERE topic_id IN (SELECT id FROM teacher_questions WHERE student_id = :uid)",
    "DELETE FROM support_messages WHERE ticket_id IN (SELECT id FROM support_tickets WHERE user_id = :uid)",
    "UPDATE tt_availability SET note = NULL WHERE subject_type = 'teacher' AND subject_id = :uid",
    "UPDATE tt_availability_status SET pending = NULL, pending_at = NULL, return_note = NULL WHERE teacher_id = :uid",
    "UPDATE study_groups SET monitor_user_id = NULL WHERE monitor_user_id = :uid",
    "UPDATE tt_blocks SET note = NULL WHERE subject_type = 'teacher' AND subject_id = :uid",
    # Task 50 (CW-43): the similarity hints of the person's works go with their derived terms (submission_texts)
    "DELETE FROM submission_flags WHERE submission_id IN (SELECT id FROM submissions WHERE student_id = :uid)",
    "DELETE FROM submission_flags WHERE other_submission_id IN (SELECT id FROM submissions WHERE student_id = :uid)",
    # Task 51 (F19): the AI helpers' counts lose the person and keep their sums (the budget and the dashboard read them)
    "INSERT INTO ai_usage(day,user_id,course_id,channel,provider,questions,tokens_in,tokens_out,cost_micro) SELECT day,0,course_id,channel,"
    "provider,SUM(questions),SUM(tokens_in),SUM(tokens_out),SUM(cost_micro) FROM ai_usage WHERE user_id = :uid "
    "GROUP BY day,course_id,channel,provider ON CONFLICT(day,user_id,course_id,channel,provider) DO UPDATE SET "
    "questions=questions+excluded.questions, tokens_in=tokens_in+excluded.tokens_in, tokens_out=tokens_out+excluded.tokens_out, "
    "cost_micro=cost_micro+excluded.cost_micro",
    "DELETE FROM ai_usage WHERE user_id = :uid",
    # Task 53 (SA-C43): a teaching document never submitted is its creator's draft: its saved versions, figure links and
    # the document go (a submitted one stays: the department decided on it)
    *(f"DELETE FROM {t} WHERE doc_id IN (SELECT id FROM content_docs d WHERE d.created_by = :uid AND NOT EXISTS (SELECT 1 FROM "
      "content_versions v WHERE v.doc_id = d.id AND v.status <> 'saved'))" for t in ("content_versions", "content_figures", "content_notes", "content_links")),
    "DELETE FROM content_docs WHERE created_by = :uid AND NOT EXISTS (SELECT 1 FROM content_versions v WHERE v.doc_id = content_docs.id "
    "AND v.status <> 'saved')",
)
# The users row stays (the kept records point at it) without what identifies or reaches the person; the student number
# stays as the link to the state register (an owner's decision, docs/privacy/data-inventory.md).
ANONYMISE = ("UPDATE users SET username = 'erased-' || id, full_name = '#' || id, patronymic = NULL, email = NULL, password_hash = NULL, "
             "must_change = 0, totp_secret = NULL, totp_last = NULL, totp_enabled_at = NULL, prefs = '{}', consent_at = NULL, "
             "failed_count = 0, locked_until = NULL, status = 'erased' WHERE id = :uid")


def export_tables(c, uid: int) -> dict[str, list[dict]]:
    """The person's own rows, table by table (every table the inventory exports from, empty ones too)."""
    where: dict[str, list[str]] = {}
    for (t, _), (cond, _) in INVENTORY.items():
        if cond:
            where.setdefault(t, []).append(cond)
    for t, cond in VIA.items():
        where.setdefault(t, []).append(cond)
    # bandit B608: table names and conditions are the constants above
    return {t: rows(c, SELECTS.get(t) or f'SELECT * FROM "{t}" WHERE ' + " OR ".join(f"({x})" for x in conds), {"uid": uid})  # nosec B608
            for t, conds in sorted(where.items())}


def _forget_in_notices(c, uid: int):
    """Other people's notices of the person (SEC-2, SA-F6): one about a forum topic or a support ticket that is deleted goes
    with it (it holds their words); in the rest, and in the e-mail and push copies, the full name becomes «#id». The rows
    are found by the links and recipients a notice of this person has, so a namesake's notices stay and no table is scanned."""
    def ids(sql: str) -> list:
        return [r["x"] for r in rows(c, sql, (uid,))]
    gone = (ids("SELECT '/qa/' || course_id || '/' || id x FROM teacher_questions WHERE student_id=?")
            + ids("SELECT '/staff/support/' || id x FROM support_tickets WHERE user_id=?"))
    links = (ids("SELECT '/messages/' || id x FROM conversations WHERE kind='direct' AND a_user_id=?")
             + ids("SELECT '/messages/' || id x FROM conversations WHERE kind='direct' AND b_user_id=?")
             + ids("SELECT '/office/request/' || id x FROM requests WHERE student_id=?")
             + ids("SELECT '/student/plan/' || id x FROM interventions WHERE created_by=?") + ["/office/timetable"])
    met = [(x, "/office-hours") for x in ids("SELECT DISTINCT teacher_id x FROM office_bookings WHERE student_id=?")
           + ids("SELECT DISTINCT student_id x FROM office_bookings WHERE teacher_id=?")]
    met += [(x, "/teacher") for x in ids("SELECT DISTINCT co.teacher_id x FROM enrollments e JOIN courses co ON co.id=e.course_id WHERE e.user_id=?")]
    name = (row(c, "SELECT full_name FROM users WHERE id=?", (uid,)) or {}).get("full_name")
    for t, link, cols in (("notifications", "link", ("title", "body")), ("outbox", "json_extract(params, '$.link')", ("params",)),
                          ("push_outbox", "status='pending' AND json_extract(payload, '$.l')", ("payload",))):   # a sent push keeps no payload
        # bandit B608: the constants above
        c.executemany(f"DELETE FROM {t} WHERE {link} = ? AND user_id IS NOT ?", [(x, uid) for x in gone])  # nosec B608
        if not name:
            continue
        put = f"UPDATE {t} SET {', '.join(f'{x}=replace(replace({x}, ?, ?), ?, ?)' for x in cols)} WHERE user_id IS NOT ? AND "  # nosec B608
        new = (json.dumps(name, ensure_ascii=False)[1:-1], f"#{uid}", name, f"#{uid}") * len(cols) + (uid,)
        c.executemany(put + f"{link} = ?", [(*new, x) for x in links])
        c.execute(put + f"{link} BETWEEN ? AND ?", (*new, f"/radar/student/{uid}?", f"/radar/student/{uid}?~"))
        c.executemany(put + f"user_id = ? AND {link} = ?", [(*new, *x) for x in met])


def erase(c, uid: int) -> dict[str, int]:
    """Delete the person's rows the inventory deletes and anonymise the users row; the count per table.column."""
    out: dict[str, int] = {}
    _forget_in_notices(c, uid)                  # first: it reads the name, the topics and the tickets deleted below
    for sql in ERASE_FIRST:
        c.execute(sql, {"uid": uid})
    for (t, col), (_, action) in INVENTORY.items():
        if action == D:
            n = c.execute(f'DELETE FROM "{t}" WHERE "{col}" = ?', (uid,)).rowcount  # nosec B608: the inventory's names
            if n:
                out[f"{t}.{col}"] = n
    c.execute(ANONYMISE, {"uid": uid})
    return out


def consent_of(c, uid: int, purpose: str):
    """The person's newest consent row of a purpose: their current choice."""
    return row(c, "SELECT * FROM consents WHERE user_id=? AND purpose=? ORDER BY id DESC LIMIT 1", (uid, purpose))


def consenting(c, purpose: str, version: str) -> set[int]:
    """Everyone whose newest choice of a purpose is a consent to ``version`` (``consent_of`` for all people at once)."""
    return {r["user_id"] for r in rows(c, "SELECT user_id FROM consents k WHERE purpose=? AND granted=1 AND version=? AND id="
                                          "(SELECT MAX(id) FROM consents WHERE user_id=k.user_id AND purpose=?)", (purpose, version, purpose))}


def add_consent(c, uid: int, purpose: str, version: str, granted: bool, method: str, lang: str, at: str, text: str):
    c.execute("INSERT OR IGNORE INTO consent_texts(version,purpose,text,first_at) VALUES(?,?,?,?)", (version, purpose, text, at))
    c.execute("INSERT INTO consents(user_id,purpose,version,granted,method,lang,at) VALUES(?,?,?,?,?,?,?)",
              (uid, purpose, version, int(granted), method, lang, at))


def set_consent_at(c, uid: int, at: str | None):
    c.execute("UPDATE users SET consent_at=? WHERE id=?", (at, uid))


def delete_chats(c, uid: int) -> int:
    """The person's AI tutor and campus assistant chats (``messages`` holds nothing else)."""
    return c.execute("DELETE FROM messages WHERE user_id=?", (uid,)).rowcount


def privacy_request(c, rid: int):
    return row(c, "SELECT * FROM privacy_requests WHERE id=?", (rid,))


def open_privacy_request(c, uid: int):
    return row(c, "SELECT id FROM privacy_requests WHERE user_id=? AND status='pending' LIMIT 1", (uid,))


def add_privacy_request(c, uid: int, reason: str, at: str) -> int:
    return c.execute("INSERT INTO privacy_requests(user_id,kind,reason,status,created_at) VALUES(?,'erase',?,'pending',?)",
                     (uid, reason, at)).lastrowid


def privacy_requests_of(c, uid: int) -> list:
    return rows(c, "SELECT id, kind, reason, status, created_at, decided_at, note FROM privacy_requests WHERE user_id=? "
                   "ORDER BY id DESC", (uid,))


def privacy_request_list(c, status: str | None) -> list:
    """The requests (of one status, or all), pending first and then the newest, with who asked. No limit here: the
    caller filters by the decider's scope first (one row per request, a small table)."""
    return rows(c, "SELECT r.*, u.full_name, u.username, u.role, u.student_no FROM privacy_requests r JOIN users u ON u.id=r.user_id "
                   "WHERE (? IS NULL OR r.status=?) ORDER BY r.status='pending' DESC, r.id DESC", (status, status))


def decide_privacy_request(c, rid: int, status: str, by: int, at: str, note: str) -> bool:
    """True when this call decided the pending request (of two deciders at once, only one gets True)."""
    return c.execute("UPDATE privacy_requests SET status=?, decided_by=?, decided_at=?, note=? WHERE id=? AND status='pending'",
                     (status, by, at, note, rid)).rowcount == 1


def set_privacy_result(c, rid: int, result: str):
    c.execute("UPDATE privacy_requests SET result=? WHERE id=?", (result, rid))
