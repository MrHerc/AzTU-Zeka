"""Shared helpers for all route modules."""
from __future__ import annotations

import json
import os
import secrets
import sqlite3
import sys
import time
from datetime import datetime, timedelta

from . import engine, store
from ..modules.identity import domain as identity
from ..core import clock, config, events, reqctx, security, tenant
from ..core.i18n import E, S, S_
from .store import J, iso, now, row, rows, setting
from ..core.web import HTTPError, Router, json_resp

R = Router()
COOKIE = "zeka_sid"
BASE_URL = {"value": "http://127.0.0.1:5070"}
ROLE_HOME = {"student": "/student", "teacher": "/teacher", "office": "/office", "leader": "/leader", "admin": "/admin",
             # new roles (Task 13) start from the closest existing home until their own pages arrive; a department head's is
             # its request queue, as the teacher's home and Zəka Radar refuse the role (tests/security/test_roles.py)
             "dept_head": "/office", "academic_office": "/admin/directory", "proctor": "/proctor"}
STAFF = ("office", "admin", "leader")

# Tests (ZEKA_TX_GUARD=1): a request may hold SQLite's single write lock for at most 200 ms of its own work (Task 7).
# The work is the handler thread's CPU time: wall time also counts the moments a loaded machine (or the collector) does
# not run the thread, which made the guard fail healthy requests at random (Checkpoint F, TE-F10, TE-F11). Wall time
# still has a ceiling, so a wait under the lock (a network call, a sleep) fails too.
_TX_GUARD = os.environ.get("ZEKA_TX_GUARD") == "1"
TX_GUARD_CPU, TX_GUARD_WALL = 0.2, 1.0
TX_GUARD_EXEMPT = ("/api/admin/reset", "/api/admin/import",     # the import reports its own lock time (Task 16)
                   "/api/timetable/generate",                   # a term's lessons at once, a few times a term
                   "/api/admin/settings/")                      # new grading rules recompute every final grade


def _sid(req):
    """The session id, from the HttpOnly cookie only (Task 11: no header, never in a response body)."""
    return req.cookies.get(COOKIE)


def session_limits(c, role: str) -> tuple[int, int]:
    """(idle, absolute) seconds for a role; the tenant setting ``session_limits`` overrides the defaults."""
    return identity.session_limits(role, setting(c, "session_limits", {}) or {})


def session_cookie(value: str = "", expire: bool = False, max_age: int = 0) -> tuple:
    """Session cookie header; Secure when the portal is published over HTTPS (run.py --public-url https://...)."""
    attrs = "; Max-Age=0" if expire else f"; Max-Age={max_age}" if max_age else ""
    if BASE_URL["value"].startswith("https://"):
        attrs += "; Secure"
    return ("Set-Cookie", f"{COOKIE}={value}; HttpOnly; SameSite=Lax; Path=/{attrs}")


def start_session(req, u, how: str, scope: str = "full") -> tuple[str, list]:
    """A new session for ``u`` (the browser's previous one ends); returns the session id and its cookie header.
    Only the id's SHA-256 is stored."""
    c = req.db
    old = _sid(req)
    if old:                                   # no parallel sessions per browser; a sign-in always gets a fresh id
        prev = row(c, "SELECT id, user_id FROM sessions WHERE id_hash=?", (identity.session_hash(old),))
        if prev and prev["user_id"] != u["id"]:          # Task 50: another person's pushes stop on this browser
            from ..modules.comms import service as comms
            comms.drop_session(c, prev["id"])
        c.execute("DELETE FROM sessions WHERE id_hash=?", (identity.session_hash(old),))
    t = now()
    c.execute("DELETE FROM sessions WHERE last_seen<?", (iso(t - timedelta(seconds=identity.MAX_IDLE)),))
    sid = identity.new_session_id()
    c.execute("INSERT INTO sessions(id_hash,user_id,created_at,last_seen,scope,ip,agent) VALUES(?,?,?,?,?,?,?)",
              (identity.session_hash(sid), u["id"], iso(t), iso(t), scope, req.ip, (req.headers.get("User-Agent") or "")[:200]))
    reqctx.update(actor_id=u["id"], role=u["role"], session=identity.session_hash(sid)[:8])     # the audit row names the role, not «system»
    store.audit(c, u["id"], "login", "session", how)
    events.record(c, u["id"], u["role"], "login", "identity")
    if not scope.startswith("exam:"):                  # Task 27: an ordinary sign-in while an exam session runs is an exam event
        exams = [r["scope"][5:] for r in rows(c, "SELECT DISTINCT scope FROM sessions WHERE user_id=? AND scope LIKE 'exam:%'", (u["id"],))]
        if exams:
            from ..modules.exam import service as exam
            for eid in exams:
                exam.note_session(c, int(eid), u["id"], "login.during_exam", {"ip": req.ip})
    return sid, [session_cookie(sid, max_age=session_limits(c, u["role"])[1])]


PASSWORD_INPUT_MAX = 1024          # longer input is refused before any hashing


def password_field(body, key: str) -> str:
    """A password exactly as typed: no trimming (spaces are allowed characters)."""
    v = body.get(key)
    if not isinstance(v, str) or len(v) > PASSWORD_INPUT_MAX:
        raise HTTPError(400, "Parol düzgün göndərilməyib")
    return v


def blocked_response(req, seconds: int):
    """429 with Retry-After for a throttled sign-in; returned, not raised, so the failure count commits."""
    return json_resp({"error": S("Çox sayda uğursuz cəhd. {n} saniyədən sonra yenidən cəhd edin.", req.lang, n=seconds)},
                     429, headers=[("Retry-After", str(seconds))])


def rotate_session(req) -> list:
    """A new id for the current session after a privilege change (second factor, role, password): the old id stops
    working at once. Returns the cookie header."""
    sid = identity.new_session_id()
    # a privilege change also ends the session's step-up confirmation (Task 49, SA-20)
    req.db.execute("UPDATE sessions SET id_hash=?, stepup_at=NULL WHERE id=?", (identity.session_hash(sid), req.user["session_id"]))
    return [session_cookie(sid, max_age=session_limits(req.db, req.user["role"])[1])]


def _own_commit(req):
    """Commit a bookkeeping write at once (session use, a spent key): the request itself may stay a reader."""
    req.db.commit()
    if _TX_GUARD:
        req.first_write, req.held = None, (0.0, 0.0)
    if req.changes_from is not None:            # Task 39: bookkeeping is not an event
        req.changes_from = req.db.total_changes


def _session_user(req, sid: str):
    u = row(req.db, "SELECT u.*, s.id AS session_id, s.created_at AS session_created, s.last_seen AS session_seen, "
                    "s.scope AS session_scope, s.mfa_at AS session_mfa, s.role AS session_role, s.ip AS session_ip, s.seb_ok AS session_seb_ok, "
                    "s.seb_nonce AS session_seb_nonce, s.stepup_at AS session_stepup, s.anomaly_at AS session_anomaly, s.agent AS session_agent, "
                    "EXISTS (SELECT 1 FROM role_grants g WHERE g.user_id=u.id AND g.role='admin') "
                    "AS admin_grant FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.id_hash=?", (identity.session_hash(sid),))
    if not u:
        return None
    u["primary_role"] = u["role"]
    if u["session_role"] and u["session_role"] != u["role"] and \
            row(req.db, "SELECT 1 FROM role_grants WHERE user_id=? AND role=? LIMIT 1", (u["id"], u["session_role"])):
        u["role"] = u["session_role"]            # the role this session acts in (Task 13); a revoked grant falls back
    # Task 49 (SA-02): an account holding the administrator's role with an academic one (from before migration 0496) does
    # not act in the academic role until one of them is taken away
    u["role_conflict"] = u["role"] in identity.ACADEMIC_ROLES and (u["primary_role"] == "admin" or bool(u["admin_grant"]))
    t, seen = now(), datetime.fromisoformat(u["session_seen"])
    idle, absolute = session_limits(req.db, u["role"])
    if (t - seen).total_seconds() > idle or (t - datetime.fromisoformat(u["session_created"])).total_seconds() > absolute:
        req.db.execute("DELETE FROM sessions WHERE id=?", (u["session_id"],))
        _own_commit(req)
        return None
    if (t - seen).total_seconds() > identity.SEEN_EVERY:
        req.db.execute("UPDATE sessions SET last_seen=? WHERE id=?", (iso(t), u["session_id"]))
        if seen.date() != t.date():              # Task 39: a session's first request of a day counts its user as active
            events.record(req.db, u["id"], u["role"], "visit", "identity")
        _own_commit(req)
    return u


# A session of an account that must change its (temporary) password reaches only these paths.
MUST_CHANGE_OPEN = ("/api/auth/", "/api/bootstrap")


def _note_write(req, sql: str):
    """The lock is held from the first write, or from the statement after a BEGIN IMMEDIATE (the wait for the lock is not a
    hold), to the commit."""
    word = sql.lstrip()[:7].upper()
    if word in ("COMMIT", "ROLLBAC"):
        req.held, req.first_write = _held(req), None
    elif req.first_write is None and (req.begun or word.startswith(("INSERT", "UPDATE", "DELETE", "REPLACE"))):
        req.first_write, req.first_cpu = time.monotonic(), time.thread_time()
    req.begun = word == "BEGIN I"


def _held(req) -> tuple[float, float]:
    """The request's longest hold of the write lock so far: (wall, the thread's own CPU), each its largest."""
    if req.first_write is None:
        return req.held
    return max(req.held[0], time.monotonic() - req.first_write), max(req.held[1], time.thread_time() - req.first_cpu)


def before(req, roles, auth):
    req.db = store.take()
    # Task 39: rows changed past this count make an event (signed-in routes); a kept connection counts from earlier requests
    req.changes_from = req.db.total_changes if auth else None
    if _TX_GUARD:
        req.first_write, req.begun, req.held = None, False, (0.0, 0.0)
        req.db.set_trace_callback(lambda sql: _note_write(req, sql))
    store.sync_indexes(req.db)
    if (req.route_scope or "").startswith("token:"):           # an API key route (Task 37): the key alone, never a cookie
        from ..modules.integration import tokens
        req.user = tokens.authenticate(req.db, req.headers.get("Authorization"), req.route_scope[6:], req.path)
        _own_commit(req)
        return
    sid = _sid(req)
    if sid:
        req.user = _session_user(req, sid)
    if req.user and req.user["status"] != "active":             # a disabled account's sessions end at once
        req.user = None
    if not req.user and req.path.startswith(("/doc/", "/api/files/", "/syllabus/")) and req.query.get("k"):
        req.user = _key_user(req)
    scope = req.user.get("session_scope") if req.user else None
    _exam_scope(req, scope)
    pending = scope in identity.SCOPE_OPEN and not req.path.startswith(identity.SCOPE_OPEN[scope])
    must_change = bool(req.user and req.user["must_change"] and not req.path.startswith(MUST_CHANGE_OPEN))
    if (pending or must_change) and not auth:
        req.user = None                         # a public page or sign-in: the half-finished session simply does not count
    elif pending:
        raise HTTPError(403, "Əvvəlcə ikinci addımı tamamlayın")
    elif must_change:
        raise HTTPError(403, "Əvvəlcə müvəqqəti parolu dəyişin")
    if req.user and req.user.get("session_id"):          # Task 49: who acts, in which session and role (audit, grade ledger)
        reqctx.update(actor_id=req.user["id"], role=req.user["role"], session=identity.session_hash(sid)[:8] if sid else None)
        _watch_session(req)
    if auth and not req.user:
        raise HTTPError(401, "Daxil olmamısınız")
    if req.user and req.user.get("role_conflict") and not req.path.startswith((*MUST_CHANGE_OPEN, "/api/me/role")):
        raise HTTPError(403, "Hesabınızda administrator rolu akademik rolla birlikdədir: administrator rolunda işləyin və ya rollardan biri götürülsün")
    if roles and req.user["role"] not in roles:
        raise _wrong_role(req, roles)
    if req.route_stepup and config.prod():
        _step_up(req)


ROLE_NAMES = {"student": S_("Tələbə"), "teacher": S_("Müəllim"), "dept_head": S_("Kafedra müdiri"), "office": S_("Dekanlıq"),
              "academic_office": S_("Tədris hissəsi"), "proctor": S_("İmtahan nəzarətçisi"), "leader": S_("Rəhbərlik"), "admin": S_("Administrator")}


def _wrong_role(req, roles) -> HTTPError:
    """The refusal of a route of other roles. A notice goes to a person and a session acts in one role, so a person who
    holds a role the route is for is told which one: the page offers to act in it (STAFF-7)."""
    u = req.user
    held = [u["primary_role"]] + [r["role"] for r in rows(req.db, "SELECT DISTINCT role FROM role_grants WHERE user_id=? ORDER BY role", (u["id"],))]
    other = next((r for r in held if r in roles), None)
    if other and (u.get("session_scope") or "full") == "full":
        return HTTPError(403, E("Bu bölmə «{role}» rolunuza aiddir", role=ROLE_NAMES[other]), code="other_role", data={"role": other})
    return HTTPError(403, "Bu bölməyə giriş icazəniz yoxdur")


def _watch_session(req):
    """Task 49 (I-21): a staff session that moves to another network (/24, IPv6 /48) or browser family is audited, its
    owner told, and its next sensitive act asks the second factor again; a student's session is not watched."""
    u = req.user
    if u["role"] not in identity.MFA_ROLES or (u.get("session_scope") or "full") != "full":
        return
    agent = (req.headers.get("User-Agent") or "")[:200]
    if not identity.anomaly(u.get("session_ip"), req.ip, u.get("session_agent"), agent):
        return
    from ..modules.identity import service as identity_service      # here: identity imports this module's layer
    u["session_anomaly"] = identity_service.session_moved(req.db, u, req.ip, agent)
    u["session_ip"], u["session_agent"] = req.ip, agent
    _own_commit(req)


def _stepup_check(c, u, what: str, commit) -> None:
    """Raise unless the session confirmed the second factor within STEPUP_WINDOW and after its last network change. A
    refusal is audited (``commit`` keeps it); an act within an hour of a network or browser change is an alert (I-21)."""
    seen = [datetime.fromisoformat(x) if x else None for x in (u.get("session_stepup"), u.get("session_anomaly"))]
    state = identity.stepup_state(bool(u.get("totp_enabled_at")), seen[0], seen[1], now())
    if state == "enroll":
        raise HTTPError(403, "Bu əməliyyatı təsdiqləmək üçün əvvəlcə ikinci addımı qoşun", code="step_up_enroll")
    if state == "required":
        store.audit(c, u["id"], "step_up_asked", "session", what)
        commit()
        raise HTTPError(403, "Bu əməliyyat ikinci addımın kodu ilə təsdiqlənir", code="step_up_required")
    _anomaly_act(c, u, what)


def _anomaly_act(c, u, what: str):
    if u.get("session_anomaly") and (now() - datetime.fromisoformat(u["session_anomaly"])).total_seconds() < identity.ANOMALY_HOLD:
        from ..modules.integrity import service as integrity
        integrity.alert(c, "session_anomaly_action", "high", actor_id=u["id"], detail=what[:200])


def _step_up(req):
    """Task 49 (I-09): in prod a route marked ``stepup=True`` runs only within STEPUP_WINDOW of a second-factor
    confirmation of this session (``POST /api/auth/step-up``); never switched off by a setting (SA-34). The refusal names
    a code the page acts on: ``step_up_required`` (it asks for the code and sends the request again) or ``step_up_enroll``
    (no local second factor to confirm with). It comes before any lookup, so it is the same for every id (SA-18). A code
    in the request's own body (``code``: the four acts of SA-24 send one) is checked here instead and confirms it."""
    if req.json().text("code", 40):
        _body_code(req)
        _anomaly_act(req.db, req.user, req.path)
    else:
        _stepup_check(req.db, req.user, req.path, lambda: _own_commit(req))
    if req.db.in_transaction:               # the alert of the act is kept, whatever the handler answers
        _own_commit(req)


def require_stepup(c, user, what: str) -> None:
    """SA-23: an act that asks the second factor only in some cases (a published score changed, attendance corrected
    after the teacher's window) asks it where the service knows the case, before any write and any rate-limit count.
    Prod sessions only (a command or a job has none); a request that confirmed it with its own code passes."""
    if not config.prod() or not user or not user.get("session_id") or user.get("code_confirmed"):
        return
    clean = not c.in_transaction            # with another module's write pending it rolls back: the request layer writes it again
    try:
        _stepup_check(c, user, what, c.commit if clean else (lambda: None))
    except HTTPError as ex:
        if not clean and ex.code == "step_up_required":
            ex.kept = lambda c2: store.audit(c2, user["id"], "step_up_asked", "session", what)
        raise
    # an alert of the act after a network change is kept, whatever comes next: now, or once the caller's write rolled back
    if not clean:
        reqctx.update(kept=lambda c2: _anomaly_act(c2, user, what))
    elif c.in_transaction:
        c.commit()


def second_admin_response(req, requests: list[dict]):
    """Task 49 (I-17, SA-01): 409 ``second_admin_required`` with the request(s) the page opens for a second administrator
    to approve (nothing was written). The attempt is audited like a refused write (I-28)."""
    store.audit(req.db, req.user["id"], "refused", req.path.split("/")[2], f"{req.method} {req.path} → 409 second_admin_required")
    return json_resp({"error": S("Bu əməliyyatı ikinci administrator təsdiqləyir: sorğu açın", req.lang), "code": "second_admin_required",
                      "requests": requests}, 409)


def _body_code(req) -> None:
    """The second factor's code in the request's body (SA-22, SA-24): returns when it is right; otherwise raises, the
    count of wrong codes committed first. A code is accepted once; a recovery code counts and is spent."""
    from ..core.security import LIMITS
    from ..modules.identity import service as identity_service      # here: identity imports this module's layer
    u = req.user
    if not LIMITS["step_up"].hit(u["id"]):
        window = int(LIMITS["step_up"].window)
        raise HTTPError(429, E("Çox sayda uğursuz cəhd. {n} saniyədən sonra yenidən cəhd edin.", n=window),
                        headers=[("Retry-After", str(window))])
    status, _ = identity_service.step_up(req.db, u, u["session_id"], req.json().text("code", 40))
    _own_commit(req)                        # the wrong count, or the confirmation, holds whatever the handler does next
    if status == "ok":
        req.code_confirmed = u["code_confirmed"] = True
        u["session_stepup"] = clock.local().isoformat(timespec="microseconds")       # the act still alerts after a change (I-21)
        return
    if status == "enroll":
        raise HTTPError(403, "Bu əməliyyatı təsdiqləmək üçün əvvəlcə ikinci addımı qoşun", code="step_up_enroll")
    if status == "locked":
        raise HTTPError(401, "Çox sayda yanlış kod: giriş ləğv olundu. Parolu yenidən daxil edin.", code="session_ended",
                        headers=[session_cookie(expire=True)])
    raise HTTPError(403, "Bu əməliyyat ikinci addımın kodu ilə təsdiqlənir: tətbiqdəki ən son kodu yazın", code="code_required")


def confirm_code(req):
    """Task 49 (SA-24): an act that cannot be undone (a correction applied, a scheme approved, a term closed, an
    administrator's request approved) takes the second factor's code in its own body in prod, whatever the session's
    step-up window says. Returns None when it may go on, else the refusal to send; a wrong code is counted and raised. A
    route marked ``stepup=True`` checked the body's code already."""
    if not config.prod() or getattr(req, "code_confirmed", False):
        return None
    if not req.json().text("code", 40):
        return json_resp({"error": S("Bu əməliyyat ikinci addımın kodu ilə təsdiqlənir: tətbiqdəki ən son kodu yazın", req.lang),
                          "code": "code_required"}, 403)
    _body_code(req)
    return None


def _exam_scope(req, scope: str | None):
    """Task 27: a session scoped to an exam reaches that exam's routes and nothing else; an exam's routes answer only a
    session scoped to that exam (an ordinary session, or another exam's, gets 403)."""
    in_exam = bool(scope and scope.startswith("exam:"))
    if req.route_scope == "exam":
        if not req.user:
            return                                          # 401 below
        if not in_exam or scope != f"exam:{req.params.get('id')}":
            raise HTTPError(403, "Bu imtahana imtahan səhifəsindən daxil olun")
        # Task 29: the exam's network list on every request; the refusal or the change of address is logged at once
        from ..modules.exam import service as exam
        problem = exam.check_request(req.db, int(req.params["id"]), req.user, req.ip, req.user.get("session_ip"), req.user["session_id"],
                                     req.path, bool(req.user.get("session_seb_ok")))
        _own_commit(req)
        if problem:
            raise HTTPError(403, problem)
    elif in_exam:
        raise HTTPError(403, "İmtahan üçün açılmış sessiya ilə yalnız imtahan səhifəsinə daxil olmaq mümkündür")


def after(req, ok):
    if req.db is not None:
        if _TX_GUARD and ok and not req.path.startswith(TX_GUARD_EXEMPT):
            wall, cpu = _held(req)
            if cpu > TX_GUARD_CPU or wall > TX_GUARD_WALL:
                raise AssertionError(f"{req.path} held the write lock for {wall * 1000:.0f} ms, {cpu * 1000:.0f} ms of them working "
                                     f"(limits {TX_GUARD_CPU * 1000:.0f} and {TX_GUARD_WALL * 1000:.0f})")
        if ok and req.user and req.changes_from is not None and req.db.total_changes > req.changes_from:
            # Task 39: the request changed something; written last, so the write lock is held a moment longer at most
            try:
                events.record(req.db, req.user["id"], req.user["role"], req.endpoint.__name__, events.module_of(req.endpoint.__module__))
            except sqlite3.OperationalError as ex:
                # Checkpoint F (SF-F3): bookkeeping never fails the request it describes. Only a handler that committed its
                # own work (the screen import) needs a new write transaction here, and another writer may hold the lock
                print(f"event not recorded: {req.path}: {ex}", file=sys.stderr, flush=True)
        if ok and req.audit_kind and req.read_owner and req.user and req.read_owner != req.user["id"]:
            # Task 13: someone else's document, file, request or risk profile was read; written last, so briefly locked
            store.audit(req.db, req.user["id"], f"read_{req.audit_kind}", req.audit_kind,
                        f"#{req.read_object} · sahibi #{req.read_owner}")
        if ok:
            req.db.commit()
            roots = reqctx.get().get("roots")
            if roots:                               # Task 49: a committed act's root goes outside now, never before its commit
                from ..modules.integrity import service as integrity
                try:
                    integrity.sink_roots(req.db, roots)
                except (sqlite3.Error, OSError) as ex:      # the act is saved: audit.export writes the line within 30 s
                    req.db.rollback()
                    print(f"root not written outside yet: {req.path}: {ex}", file=sys.stderr, flush=True)
        else:
            req.db.rollback()
            _trace_refusal(req)
            _keep_refusal(req)
        store.give(req.db)
        req.db = None


# Task 49 (I-28): a refused write to the academic record, the syllabus, the integrity screens or the administration leaves
# an audit row though its transaction rolled back: who tried, in which role and session, the request's id and the answer.
# Not the second factor's question (audited as step_up_asked), a limit (its own alert) or an exam page (the exam's log).
TRACED_WRITES = ("/api/journal/", "/api/exams/", "/api/academic/", "/api/integrity/", "/api/admin/", "/api/directory/", "/api/syllabi/",
                 "/api/syllabus/", "/api/lessons/", "/api/submissions/", "/api/assignments/", "/api/courses/", "/api/integration/",
                 "/api/messaging/", "/api/planner/", "/api/teaching-docs/")
UNTRACED_CODES = frozenset({"step_up_required"})
# Task 52 (MSA-07): of a refused message write only a reach for what is not the caller's (404) or a role's refusal (a 403
# without a reason) is traced; an everyday refusal with its reason (not taught, wait for a reply) or a bad body is not:
# its path names a conversation, and the audit is read by the administrator and the leadership
TRACED_ONLY = {"/api/messaging/": lambda ex: ex.status == 404 or (ex.status == 403 and not ex.code),
               # Task 53 (SA-C42): of a teaching document only a reach for what is not the caller's or a role's refusal; a
               # stale revision (autosave every 3 s), a gate's 409 or a refusal with its reason would eat refusal_trace
               "/api/teaching-docs/": lambda ex: ex.status == 404 or (ex.status == 403 and not ex.code),
               # Task 54 (STA-05): the same for the student's planner: a block placed in the past or over a class is
               # everyday, not an attempt, and the audit would hold the student's day
               "/api/planner/": lambda ex: ex.status == 404 or (ex.status == 403 and not ex.code)}
# the audit is append-only: one person's refusals are traced up to LIMITS["refusal_trace"] a minute across the workers (a
# loop of 403s does not grow it without end); the first ones name the attempt, the rest add nothing an auditor needs


def _trace_refusal(req) -> None:
    ex = sys.exc_info()[1]
    if not (isinstance(ex, HTTPError) and 400 <= ex.status < 500 and ex.status not in (401, 429) and ex.code not in UNTRACED_CODES
            and req.user and req.method in ("POST", "PUT", "DELETE") and req.path.startswith(TRACED_WRITES)
            and getattr(req, "route_scope", None) != "exam" and all(ok(ex) for p, ok in TRACED_ONLY.items() if req.path.startswith(p))) \
            or not security.LIMITS["refusal_trace"].hit(req.user["id"]):
        return
    try:
        store.audit(req.db, req.user["id"], "refused", req.path.split("/")[2],
                    f"{req.method} {req.path} → {ex.status}" + (f" {ex.code}" if ex.code else ""))
        req.db.commit()
    except sqlite3.OperationalError as e:            # the trace never turns the refusal into a server error
        req.db.rollback()
        print(f"refusal not audited: {req.path}: {e}", file=sys.stderr, flush=True)


def _keep_refusal(req) -> None:
    """MRG-SEC-4: what a refusal raised inside another module's open write records (``HTTPError.kept``: a limit's alert, the
    step-up question's audit row; the request's own ``kept``: the alert of an act after a network change), written in a
    transaction of its own once that write rolled back."""
    keep = [k for k in (reqctx.get().get("kept"), getattr(sys.exc_info()[1], "kept", None)) if k]
    if not keep:
        return
    try:
        for k in keep:
            k(req.db)
        req.db.commit()
    except sqlite3.OperationalError as e:            # the record never turns the refusal into a server error
        req.db.rollback()
        print(f"refusal not recorded: {req.path}: {e}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------- dean's office scope (Task 13, slice 2)
OFFICE_SCOPE = ("{col} IN (SELECT s.id FROM users s JOIN study_groups sg ON sg.id=s.group_id WHERE sg.faculty_id IN "
                "(SELECT scope_id FROM role_grants WHERE user_id=? AND role=? AND scope_type='faculty'))")


def scope_sql(u, col: str) -> tuple[str, tuple]:
    """A WHERE condition limiting ``col`` (a student id) to the students ``u`` serves, applied before any LIMIT."""
    if u["role"] != "office":
        return "1=1", ()
    return OFFICE_SCOPE.format(col=col), (u["id"], "office")


def serves(c, u, student_id) -> bool:
    """Whether a staff user may see this student's requests, documents and files (one indexed lookup)."""
    if u["role"] != "office":
        return True
    return row(c, "SELECT 1 FROM users s JOIN study_groups sg ON sg.id=s.group_id JOIN role_grants g ON g.scope_id=sg.faculty_id "
                  "WHERE s.id=? AND g.user_id=? AND g.role='office' AND g.scope_type='faculty' LIMIT 1", (student_id, u["id"])) is not None


def office_for(c, student_id) -> list[int]:
    """The office users whose faculty scope covers the student (who is told about a new request)."""
    return [r["user_id"] for r in rows(c, "SELECT DISTINCT g.user_id FROM role_grants g JOIN users u ON u.id=g.user_id "
                                          "JOIN study_groups sg ON sg.faculty_id=g.scope_id JOIN users s ON s.group_id=sg.id "
                                          "WHERE g.role='office' AND g.scope_type='faculty' AND s.id=? AND u.status='active'",
                                       (student_id,))]


# ---------------------------------------------------------------- e-service step actors (Task 46)
ACTORS = ("office", "academic_office", "dept_head")      # the roles a request type's step is assigned to; admin never is


def covers(c, u, role: str, student_id: int, data: dict) -> bool:
    """Whether ``u`` acting in ``role`` may act on this student's request: a dean's office on its faculty's students (Task
    13); a department head on the course the request names (its grants, as in the journal); an academic office on the
    whole university (its primary role or a grant without a scope) or on the faculties it was granted."""
    if role == "office":
        return serves(c, {**u, "role": "office"}, student_id)
    if role == "dept_head":
        course = data.get("course")
        co = row(c, "SELECT id, department_id FROM courses WHERE id=?", (course,)) if isinstance(course, int) else None
        from ..modules.journal import service as journal      # here: the journal's modules import this one
        return co is not None and journal.head_covers(c, u["id"], co["id"], co["department_id"])
    grants = rows(c, "SELECT scope_type, scope_id FROM role_grants WHERE user_id=? AND role=?", (u["id"], role))
    if u.get("primary_role", u["role"]) == role or any(g["scope_type"] is None for g in grants):
        return True
    fac = row(c, "SELECT sg.faculty_id FROM users s JOIN study_groups sg ON sg.id=s.group_id WHERE s.id=?", (student_id,))
    return bool(fac) and any(g["scope_type"] == "faculty" and g["scope_id"] == fac["faculty_id"] for g in grants)


def waiting(c, u) -> int:
    """How many open requests wait for this session's role, in its scope, at the step they are on (the menu's badge)."""
    role = u["role"]
    where, args = scope_sql(u, "r.student_id")
    if role == "academic_office" and u.get("primary_role", role) != role and not row(
            c, "SELECT 1 FROM role_grants WHERE user_id=? AND role=? AND scope_type IS NULL", (u["id"], role)):
        where, args = OFFICE_SCOPE.format(col="r.student_id"), (u["id"], role)          # its granted faculties, as ``covers``
    sql = ("FROM requests r JOIN request_types t ON t.code=r.type_code WHERE r.status IN ('submitted','in_progress') AND "  # nosec B608
           "COALESCE(json_extract(t.step_roles, '$[' || MIN(r.step, json_array_length(t.step_roles)-1) || ']'), 'office')=? AND " + where)
    if role in ("office", "academic_office"):
        return row(c, "SELECT COUNT(*) n " + sql, (role, *args))["n"]
    seen: dict = {}                              # a department head's scope is the course's: one check each, not one a student
    n = 0
    for r in rows(c, "SELECT r.student_id, r.data " + sql, (role, *args)):
        data = J(r["data"], {}) or {}
        course = data.get("course")
        if course not in seen:
            seen[course] = covers(c, u, role, r["student_id"], data)
        n += seen[course]
    return n


def step_actors(c, role: str, student_id: int, data: dict) -> list[int]:
    """The active accounts holding ``role`` (as their primary role or a grant) whose scope covers this request: who is told
    that a step is theirs."""
    if role == "office":
        return office_for(c, student_id)
    held = rows(c, "SELECT id, role FROM users WHERE role=? AND status='active' UNION SELECT u.id, u.role FROM role_grants g "
                   "JOIN users u ON u.id=g.user_id WHERE g.role=? AND u.status='active'", (role, role))
    return [x["id"] for x in held if covers(c, {"id": x["id"], "role": role, "primary_role": x["role"]}, role, student_id, data)]


def may_read_request(c, u, r) -> bool:
    """A request is read by its student, the registry offices (a dean's office for its faculty, Task 13) and the roles its
    type's steps are assigned to, within their scope (Task 46)."""
    if u["role"] == "student":
        return r["student_id"] == u["id"]
    if u["role"] in STAFF:
        return serves(c, u, r["student_id"])
    t = row(c, "SELECT step_roles FROM request_types WHERE code=?", (r["type_code"],))
    return u["role"] in ACTORS and bool(t) and u["role"] in (J(t["step_roles"], []) or []) and \
        covers(c, u, u["role"], r["student_id"], J(r["data"], {}) or {})


def make_key(c, kind: str, obj_id: int, user_id: int) -> str:
    """One-time, 5-minute link key, stored in the database so that any worker process can accept it (once)."""
    key = secrets.token_urlsafe(18)
    c.execute("DELETE FROM doc_keys WHERE expires_at<?", (iso(now()),))
    c.execute("INSERT INTO doc_keys(key,kind,obj_id,user_id,expires_at) VALUES(?,?,?,?,?)",
              (key, kind, obj_id, user_id, iso(now() + timedelta(minutes=5))))
    return key


def _key_user(req):
    kind = "doc" if req.path.startswith("/doc/") else "syl" if req.path.startswith("/syllabus/") else "file"
    # DELETE ... RETURNING: of two processes holding the same key, only one gets the row back
    entry = req.db.execute("DELETE FROM doc_keys WHERE key=? RETURNING kind, obj_id, user_id, expires_at", (req.query.get("k"),)).fetchone()
    _own_commit(req)                                # the key is spent even if this request fails later
    if not entry or entry["expires_at"] < iso(now()) or entry["kind"] != kind or str(entry["obj_id"]) != req.path.rstrip("/").rsplit("/", 1)[-1]:
        return None
    return row(req.db, "SELECT * FROM users WHERE id=? AND status='active'", (entry["user_id"],))


def ctx(c):
    uni = setting(c, "university")
    return {"university": uni, "faculty": setting(c, "faculty"), "specialty": setting(c, "specialty"),
            "semester": uni["semester"], "base_url": BASE_URL["value"], "grading": tenant.load(c)["grading"]}


def pub_user(u):
    if not u:
        return None
    out = {k: u[k] for k in ("id", "username", "full_name", "role", "title", "color", "consent_at")}
    out["must_change"] = bool(u.get("must_change"))
    out["scope"] = u.get("session_scope") or "full"            # mfa / mfa_enroll: the second factor comes first (Task 12)
    out["mfa_enabled"] = bool(u.get("totp_enabled_at"))
    out["prefs"] = J(u.get("prefs"), {}) or {}
    return out


def course_access(req, cid, head: bool = False):
    """The course, when the user may work in it: its students, the head teacher and the teachers of its active teaching
    units (Task 13), staff. ``head``: the course's own settings (tutor, tools), its head teacher only (Checkpoint C, S1)."""
    c, u = req.db, req.user
    course = row(c, "SELECT * FROM courses WHERE id=?", (cid,))
    if not course:
        raise HTTPError(404, "Fənn tapılmadı")
    if u["role"] == "student" and not row(c, "SELECT 1 FROM enrollments WHERE user_id=? AND course_id=?", (u["id"], cid)):
        raise HTTPError(403, "Bu fənnə qeydiyyatınız yoxdur")
    if u["role"] == "teacher" and course["teacher_id"] != u["id"] and (head or not row(
            c, "SELECT 1 FROM teaching_units WHERE course_id=? AND teacher_id=? AND active=1", (cid, u["id"]))):
        raise HTTPError(403, "Bu fənn sizə aid deyil")
    return course


def week_index(ts: str) -> int:
    return (now() - datetime.fromisoformat(ts)).days // 7


def save_msg(c, uid, course_id, channel, role, content, cites=None, meta=None):
    return c.execute("INSERT INTO messages(user_id,course_id,channel,role,content,cites,meta,created_at) VALUES(?,?,?,?,?,?,?,?)",
                     (uid, course_id, channel, role, content, json.dumps(cites or []),
                      json.dumps(meta or {}, ensure_ascii=False), iso(now()))).lastrowid


def history(c, uid, course_id, channel, limit=12):
    hs = rows(c, "SELECT * FROM messages WHERE user_id=? AND channel=? AND COALESCE(course_id,0)=? ORDER BY id DESC LIMIT ?",
              (uid, channel, course_id or 0, limit))
    for m in hs:
        m["meta"] = J(m["meta"], {}) or {}
        m["cites"] = J(m["cites"], []) or []
    return list(reversed(hs))


def cite_list(ids):
    """The citations of an answer, each with its place in the material (``loc``: material id, page, section, anchor) so a
    click opens the exact section (Task 51, T-10). ``ids``: chunk ids, or the stored ``{id, material, heading}`` of
    ``cite_store``: a section its material's newer version replaced stays in the history as ``gone`` with its old title."""
    out = []
    for i, ref in enumerate(ids or []):
        cid = ref.get("id") if isinstance(ref, dict) else ref
        d = engine.INDEX["chunks"].docs.get(cid)
        if d:
            m = d[2]
            out.append({"n": i + 1, "id": cid, "kind": "chunk", "material": m["material"], "heading": m["heading"],
                        "snippet": engine.plain(m["text"])[:160],
                        "loc": {"material_id": m["material_id"], "page": m.get("page"), "section": m.get("section"),
                                "anchor": m.get("anchor")}})
        elif isinstance(ref, dict) and isinstance(ref.get("material"), str):
            out.append({"n": i + 1, "id": cid, "kind": "chunk", "material": ref["material"][:200],
                        "heading": str(ref.get("heading") or "")[:200], "snippet": "", "gone": True})
    return out


def cite_store(ids):
    """What a tutor message keeps of its citations: the chunk id with its material's and section's title (T-10)."""
    out = []
    for cid in ids or []:
        d = engine.INDEX["chunks"].docs.get(cid)
        out.append({"id": cid, "material": d[2]["material"], "heading": d[2]["heading"]} if d else cid)
    return out


def kb_cite_list(ids):
    out = []
    for i, kid in enumerate(ids or []):
        d = engine.INDEX["campus"].docs.get(kid)
        if d:
            m = d[2]
            out.append({"n": i + 1, "id": kid, "kind": "kb", "material": m["material"], "heading": m["heading"], "snippet": m["text"][:160]})
    return out


_INNER = ("tokens", "cost")


def _public_meta(meta) -> dict:
    """What a message's meta shows its reader (SA-T25): no key the server keeps for itself (``_*``, a check question's
    answer among them), no token count or cost."""
    if not isinstance(meta, dict):
        return {}
    return {k: _public_meta(v) if isinstance(v, dict) else v for k, v in meta.items() if not k.startswith("_") and k not in _INNER}


def msg_out(m, kb=False):
    cites = m["cites"] if isinstance(m["cites"], list) else J(m["cites"], [])
    meta = _public_meta(m["meta"] if isinstance(m["meta"], dict) else J(m["meta"], {}))
    return {"id": m["id"], "role": m["role"], "content": m["content"], "meta": meta, "rating": m.get("rating"),
            "created_at": m["created_at"], "cites": kb_cite_list(cites) if kb else cite_list(cites)}


def search_chunks(course_id, q, k=4):
    """The course's sections that answer ``q`` (Task 51, T-11: hybrid retrieval with the course head's own term lines);
    [] is the honest "no source". The course filter is inside the search: no stage sees another course's section. The
    uploaded materials first; only when they answer nothing, the course's published teaching documents (Task 53, F7: a
    document quotes its lecture, so the lecture keeps the citation; a topic only a document's author wrote comes from it)."""
    extra = engine.INDEX["tutor_terms"].docs.get(course_id)
    return (engine.retrieve(engine.INDEX["chunks"], q, k, where=lambda m: m["course_id"] == course_id and not m.get("doc"), extra=extra)
            or engine.retrieve(engine.INDEX["chunks"], q, k, where=lambda m: m["course_id"] == course_id and m.get("doc"), extra=extra))


def q_load(c, qid):
    q = row(c, "SELECT * FROM questions WHERE id=?", (qid,))
    if not q:
        raise HTTPError(404, "Sual tapılmadı")
    q["options"] = J(q["options"], [])
    q["answer"] = J(q["answer"])
    q["flags"] = J(q["flags"], [])
    return q
