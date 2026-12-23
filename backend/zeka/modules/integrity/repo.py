"""SQL of the integrity alerts, the ledger's roots, the nightly check and its reads (Task 49).

The check reads the journal's tables here on its own, never through the code it checks: what it compares against
the ledger is the database as it is."""
from __future__ import annotations

import json

from ...legacy.store import row, rows


def bump(c, rule: str, actor_id: int | None, course_id: int | None, hour: str, at: str) -> bool:
    """One more of an open alert already raised this hour for the same rule, actor and course; False when there is none
    (an acknowledged one is not counted on: the act again is a new alert, SA-27)."""
    return c.execute("UPDATE integrity_alerts SET count=count+1, last_at=? WHERE rule=? AND IFNULL(actor_id, 0)=? AND IFNULL(course_id, 0)=? "
                     "AND hour=? AND ack_at IS NULL", (at, rule, actor_id or 0, course_id or 0, hour)).rowcount == 1


def add(c, v: dict) -> int:
    return c.execute("INSERT INTO integrity_alerts(rule, severity, actor_id, course_id, subject_id, detail, hour, count, first_at, last_at, "
                     "request_id) VALUES(:rule, :severity, :actor_id, :course_id, :subject_id, :detail, :hour, 1, :at, :at, :request_id)",
                     v).lastrowid


def alert(c, aid: int):
    return row(c, "SELECT * FROM integrity_alerts WHERE id=?", (aid,))


NOT_ADMIN = "id NOT IN (SELECT id FROM users WHERE role='admin' UNION SELECT user_id FROM role_grants WHERE role='admin')"


def holders(c, role: str, unscoped: bool = True) -> list[int]:
    """Active accounts holding ``role`` as their primary role or by a grant (``unscoped``: a grant without a scope only,
    which for the academic office means the whole university), never one that also holds the administrator's role: the
    one an alert may be about is not the one told of it."""
    scope = "AND g.scope_type IS NULL " if unscoped else ""
    return [r["id"] for r in rows(c, f"SELECT id FROM (SELECT id FROM users WHERE role=? AND status='active' UNION SELECT u.id FROM "  # nosec B608
                                     f"role_grants g JOIN users u ON u.id=g.user_id WHERE g.role=? {scope}AND u.status='active') "
                                     f"WHERE {NOT_ADMIN} ORDER BY 1", (role, role))]


def admins_among(c, ids) -> set[int]:
    """Those of ``ids`` holding the administrator's role, as their primary role or by any grant."""
    ids = sorted(i for i in ids if i is not None)
    if not ids:
        return set()
    marks = ",".join("?" * len(ids))
    return {r["id"] for r in rows(c, f"SELECT id FROM users WHERE role='admin' AND id IN ({marks}) UNION "  # nosec B608 - placeholders
                                     f"SELECT user_id FROM role_grants WHERE role='admin' AND user_id IN ({marks})", (*ids, *ids))}


def changes_since(c, actor_id: int, since: str, before_seq: int, kinds) -> int:
    """The actor's ledger events of ``kinds`` from ``since`` up to (not including) ``before_seq``: by the time index to
    the first sequence number, then the actor's own index."""
    first = row(c, "SELECT MIN(seq) s FROM grade_events WHERE at>=?", (since,))["s"]
    if first is None or first >= before_seq:
        return 0
    marks = ",".join("?" * len(kinds))
    return row(c, f"SELECT COUNT(*) n FROM grade_events WHERE actor_id=? AND seq>=? AND seq<? AND kind IN ({marks})",  # nosec B608
               (actor_id, first, before_seq, *sorted(kinds)))["n"]


def course_code(c, course_id: int) -> str | None:
    r = row(c, "SELECT code FROM courses WHERE id=?", (course_id,))
    return r["code"] if r else None


def emails(c, ids: list[int]) -> list[dict]:
    if not ids:
        return []
    return rows(c, f"SELECT id, email FROM users WHERE id IN ({','.join('?' * len(ids))}) AND status='active' "  # nosec B608
                   "AND IFNULL(email, '')<>'' ORDER BY id", tuple(ids))


# ---------------------------------------------------------------- the e-mail cap (SA-29)
def mail_slot(c, uid: int, hour: str, critical: bool, cap: int) -> bool:
    """Whether this alert goes to the person by e-mail now: a critical one always, else the first ``cap`` of the hour; the
    rest are counted for the summary."""
    c.execute("INSERT OR IGNORE INTO integrity_mail(user_id, hour) VALUES(?, ?)", (uid, hour))
    if critical or c.execute("UPDATE integrity_mail SET sent=sent+1 WHERE user_id=? AND hour=? AND sent<?", (uid, hour, cap)).rowcount:
        return True
    c.execute("UPDATE integrity_mail SET held=held+1 WHERE user_id=? AND hour=?", (uid, hour))
    return False


def held_mail(c, before_hour: str) -> list[dict]:
    return rows(c, "SELECT user_id, hour, held FROM integrity_mail WHERE summary_at IS NULL AND hour<? AND held>0 ORDER BY hour, user_id",
                (before_hour,))


def summary_sent(c, uid: int, hour: str, at: str):
    c.execute("UPDATE integrity_mail SET summary_at=? WHERE user_id=? AND hour=?", (at, uid, hour))


# ---------------------------------------------------------------- the screen
STATES = {"open": "a.ack_at IS NULL", "done": "a.ack_at IS NOT NULL"}


def _alert_where(state: str, severity: str | None, rule: str | None) -> tuple[str, list]:
    where, args = [STATES[state]], []
    if severity:
        where.append("a.severity=?")
        args.append(severity)
    if rule:
        where.append("a.rule=?")
        args.append(rule)
    return " AND ".join(where), args


def count_alerts(c, state: str, severity: str | None, rule: str | None) -> int:
    where, args = _alert_where(state, severity, rule)
    return row(c, f"SELECT COUNT(*) n FROM integrity_alerts a WHERE {where}", tuple(args))["n"]  # nosec B608 - fixed clauses


def alerts(c, state: str, severity: str | None, rule: str | None, limit: int, offset: int) -> list[dict]:
    """Open alerts by severity (critical, high, info sort that way as text), then newest; acknowledged ones newest first."""
    where, args = _alert_where(state, severity, rule)
    order = "a.severity, a.id DESC" if state == "open" else "a.ack_at DESC, a.id DESC"
    return rows(c, f"SELECT a.id, a.rule, a.severity, a.actor_id, a.course_id, a.subject_id, a.detail, a.count, a.first_at, a.last_at, "  # nosec B608
                   f"a.ack_by, a.ack_at, a.ack_note, a.escalated_at, u.full_name actor, co.code course_code, k.full_name ack_name "
                   f"FROM integrity_alerts a LEFT JOIN users u ON u.id=a.actor_id LEFT JOIN courses co ON co.id=a.course_id "
                   f"LEFT JOIN users k ON k.id=a.ack_by WHERE {where} "
                   f"ORDER BY {order} LIMIT ? OFFSET ?", (*args, limit, offset))


def ack(c, aid: int, uid: int, note: str, at: str) -> bool:
    return c.execute("UPDATE integrity_alerts SET ack_by=?, ack_at=?, ack_note=? WHERE id=? AND ack_at IS NULL", (uid, at, note, aid)).rowcount == 1


def open_alert(c, rule: str) -> bool:
    return bool(row(c, "SELECT 1 FROM integrity_alerts WHERE rule=? AND ack_at IS NULL LIMIT 1", (rule,)))


def due_escalations(c, before: str) -> list[dict]:
    return rows(c, "SELECT id, rule, actor_id, course_id FROM integrity_alerts WHERE severity='high' AND ack_at IS NULL "
                   "AND escalated_at IS NULL AND first_at<=? ORDER BY id LIMIT 500", (before,))


def set_escalated(c, aid: int, at: str):
    c.execute("UPDATE integrity_alerts SET escalated_at=? WHERE id=? AND escalated_at IS NULL", (at, aid))


LEDGER_COLS = "e.seq, e.at, e.kind, e.actor_id, e.course_id, e.user_id, e.component, e.lesson_id, e.old, e.new, e.reason"
CONTEXT_COLS = (", e.actor_role, e.session, e.request_id, (SELECT a.ip FROM audit a WHERE a.request_id=e.request_id "
                "AND e.request_id IS NOT NULL ORDER BY a.id LIMIT 1) ip")
FILTERS = {"user_id": "e.user_id=?", "actor_id": "e.actor_id=?", "kind": "e.kind=?",
           "since": "e.at>=?", "until": "e.at<?"}


def ledger(c, where: dict, limit: int, offset: int, context: bool) -> tuple[int, list[dict]]:
    """(total, a page) of the grade ledger, newest first. ``where``: FILTERS' values, ``reach`` ({course: the
    caller's students of it, None for all}, S1), ``courses``, ``kinds_not`` and ``own`` (a student's published values only, SA-18). Without a filter the page is a
    range of sequence numbers (the chain has no gap: the check proves it), so no request reads the whole ledger."""
    clauses, args = [], []
    for k, sql in FILTERS.items():
        if where.get(k) is not None:
            clauses.append(sql)
            args.append(where[k])
    if where.get("courses") is not None:                 # a course code's offerings
        clauses.append("e.course_id IN (SELECT value FROM json_each(?))")
        args.append(json.dumps(where["courses"]))
    if where.get("reach") is not None:
        sql, more = _within(where["reach"])
        clauses.append(sql)
        args += more
    if where.get("own"):
        # a classwork score's event (MRG-SEC-1) holds a score not returned yet: the student reads it on the work (SA-06)
        clauses.append("e.kind NOT IN ('draft', 'genesis', 'work') AND instr(IFNULL(e.new, ''), '\"status\":\"draft\"')=0")
    cols = LEDGER_COLS + (CONTEXT_COLS if context else "")
    # a final of a term before Zəka has no course row: its ref names the transcript row that does (DAY-11)
    names = (", u.full_name student, a.full_name actor, co.code course_code, COALESCE(co.name, (SELECT f.course_name FROM final_grades f "
             "WHERE e.ref LIKE 'final_grades#%' AND f.id=CAST(substr(e.ref, 14) AS INTEGER))) course_name FROM grade_events e LEFT JOIN users u ON u.id=e.user_id "
             "LEFT JOIN users a ON a.id=e.actor_id LEFT JOIN courses co ON co.id=e.course_id")
    if not clauses:
        head = row(c, "SELECT MAX(seq) s FROM grade_events")["s"] or 0
        hi = head - offset
        return head, rows(c, f"SELECT {cols}{names} WHERE e.seq<=? AND e.seq>? ORDER BY e.seq DESC", (hi, hi - limit))  # nosec B608
    sql = " AND ".join(clauses)
    total = row(c, f"SELECT COUNT(*) n FROM grade_events e WHERE {sql}", tuple(args))["n"]  # nosec B608 - fixed clauses
    return total, rows(c, f"SELECT {cols}{names} WHERE {sql} ORDER BY e.seq DESC LIMIT ? OFFSET ?", (*args, limit, offset))  # nosec B608


def _within(reach: dict) -> tuple[str, list]:
    """The events of each course of ``reach``, of its own students only: a seminar's group differs from term to term."""
    parts, args = [], []
    for cid, users in reach.items():
        parts.append("(e.course_id=?" + ("" if users is None else " AND e.user_id IN (SELECT value FROM json_each(?))") + ")")
        args += [cid] if users is None else [cid, json.dumps(sorted(users))]
    return f"({' OR '.join(parts)})", args


def ledger_people(c, reach: dict, col: str) -> set[int]:
    """Whose events (``user_id``), or by whom (``actor_id``), a caller reads: those may be named in the filter."""
    sql, args = _within(reach)
    return {r["id"] for r in rows(c, f"SELECT DISTINCT e.{col} id FROM grade_events e WHERE {sql} AND e.{col} IS NOT NULL", args)}  # nosec B608 - fixed text


def academic_faculties(c, uid: int) -> set[int] | None:
    """The faculties a faculty-scoped academic office covers; None when it covers the whole university."""
    if row(c, "SELECT 1 FROM users WHERE id=? AND role='academic_office' UNION ALL SELECT 1 FROM role_grants WHERE user_id=? "
              "AND role='academic_office' AND scope_type IS NULL LIMIT 1", (uid, uid)):
        return None
    return {r["scope_id"] for r in rows(c, "SELECT scope_id FROM role_grants WHERE user_id=? AND role='academic_office' "
                                           "AND scope_type='faculty'", (uid,))}


def course_faculty(c, course_id: int) -> int | None:
    r = row(c, "SELECT d.faculty_id FROM courses co JOIN departments d ON d.id=co.department_id WHERE co.id=?", (course_id,))
    return r["faculty_id"] if r else None


# ---------------------------------------------------------------- the roots
def add_root(c, day: str, kind: str, seq: int, mac: str, at: str) -> int:
    return c.execute("INSERT INTO integrity_roots(day, kind, seq, mac, at) VALUES(?,?,?,?,?)", (day, kind, seq, mac, at)).lastrowid


def root(c, rid: int):
    return row(c, "SELECT * FROM integrity_roots WHERE id=?", (rid,))


def daily_root(c, day: str):
    return row(c, "SELECT * FROM integrity_roots WHERE day=? AND kind='daily'", (day,))


def root_sunk(c, rid: int, at: str):
    c.execute("UPDATE integrity_roots SET sink_at=? WHERE id=? AND sink_at IS NULL", (at, rid))


def claim_sink(c, rid: int, at: str) -> bool:
    return c.execute("UPDATE integrity_roots SET sink_at=? WHERE id=? AND sink_at IS NULL", (at, rid)).rowcount == 1


def root_sent(c, rid: int, at: str):
    c.execute("UPDATE integrity_roots SET sent_at=? WHERE id=? AND sent_at IS NULL", (at, rid))


def unsunk(c, ids: list[int] | None = None, limit: int = 200) -> list[dict]:
    if ids is not None:
        return [r for r in (root(c, i) for i in ids) if r and not r["sink_at"]]
    return rows(c, "SELECT * FROM integrity_roots WHERE sink_at IS NULL ORDER BY id LIMIT ?", (limit,))


def undelivered(c, limit: int = 200) -> list[dict]:
    return rows(c, "SELECT * FROM integrity_roots WHERE sent_at IS NULL OR sink_at IS NULL ORDER BY id LIMIT ?", (limit,))


def undelivered_since(c, before: str) -> int:
    """Roots older than ``before`` not yet e-mailed or written outside (the ops check, SA-13)."""
    return row(c, "SELECT COUNT(*) n FROM integrity_roots WHERE (sent_at IS NULL OR sink_at IS NULL) AND at<?", (before,))["n"]


def roots(c, limit: int) -> list[dict]:
    return rows(c, "SELECT id, day, kind, seq, mac, at, sent_at, sink_at FROM integrity_roots ORDER BY id DESC LIMIT ?", (limit,))


def all_roots(c) -> list[dict]:
    return rows(c, "SELECT id, day, kind, seq, mac, at FROM integrity_roots ORDER BY id")


# ---------------------------------------------------------------- the nightly check's results
def add_check(c, r: dict) -> int:
    findings = {k: v["findings"][:200] for k, v in r["checks"].items() if v["findings"]}
    summary = {k: {"status": v["status"], "findings": len(v["findings"]), **({"note": v["note"]} if v.get("note") else {})}
               for k, v in r["checks"].items()}
    return c.execute("INSERT INTO integrity_checks(started_at, finished_at, status, head_seq, summary, findings) VALUES(?,?,?,?,?,?)",
                     (r["started_at"], r["finished_at"], r["status"], r["head_seq"], json.dumps(summary, ensure_ascii=False),
                      json.dumps({"checks": findings, "restore": r.get("restore") or []}, ensure_ascii=False))).lastrowid


def checks(c, limit: int) -> list[dict]:
    return rows(c, "SELECT id, started_at, finished_at, status, head_seq, summary FROM integrity_checks ORDER BY id DESC LIMIT ?", (limit,))


def check(c, rid: int):
    return row(c, "SELECT * FROM integrity_checks WHERE id=?", (rid,))


def last_check(c):
    return row(c, "SELECT started_at, status FROM integrity_checks ORDER BY id DESC LIMIT 1")


# ---------------------------------------------------------------- what the check reads
def events(c):
    """Every ledger event in order, streamed."""
    return c.execute("SELECT * FROM grade_events ORDER BY seq")


def event_at(c, seq: int):
    return row(c, "SELECT seq, mac, at, kind FROM grade_events WHERE seq=?", (seq,))


def head(c):
    return row(c, "SELECT seq, mac FROM grade_events ORDER BY seq DESC LIMIT 1")


def schema(c) -> list[dict]:
    return rows(c, "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE type IN ('table', 'trigger') ORDER BY type, name")


def grades(c):
    return c.execute("SELECT user_id, course_id, component, score, status, exam_id, attempt_no, updated_at, entered_by FROM grades")


def finals(c):
    return c.execute("SELECT id, user_id, course_id, score, letter, passed FROM final_grades")


def works(c):
    """MRG-SEC-1: every classwork score and return, the source a component's cell is computed from, with the student, the
    course and the component it counts for (SEC-MRG-D: a work moved to another student or component is a finding)."""
    return c.execute("SELECT s.id, s.student_id, a.course_id, a.component, s.score, s.returned_at, s.graded_by, s.graded_at "
                     "FROM submissions s LEFT JOIN assignments a ON a.id = s.assignment_id "
                     "WHERE s.score IS NOT NULL OR s.returned_at IS NOT NULL")


def marks(c):
    """Every attendance mark by lesson (its primary key order): merged lesson by lesson with the ledger's."""
    return c.execute("SELECT lesson_id, user_id, status FROM attendance ORDER BY lesson_id, user_id")


def mark_events(c):
    return c.execute("SELECT seq, at, kind, actor_id, lesson_id, new FROM grade_events WHERE component='attendance' AND lesson_id IS NOT NULL "
                     "AND kind IN ('baseline', 'attendance', 'excuse', 'import') ORDER BY lesson_id, seq")


def openings(c):
    return c.execute("SELECT id, student_id, course_id, held_hours, unexcused_hours, excused_hours, as_of FROM attendance_opening")


def closed_rows(c) -> list[dict]:
    """The latest revision of every student's row of a closed statement, with the statement's course and exam component."""
    return rows(c, "SELECT r.*, s.course_id, s.attempt_no, s.exam_component, s.document_id FROM grade_statement_rows r "
                   "JOIN grade_statements s ON s.id=r.statement_id AND s.status='closed' "
                   "WHERE r.rev=(SELECT MAX(rev) FROM grade_statement_rows x WHERE x.statement_id=r.statement_id AND x.user_id=r.user_id)")


def locks(c) -> set[tuple[int, int, str]]:
    return {(r[0], r[1], r[2]) for r in c.execute("SELECT user_id, course_id, component FROM grade_locks")}


def lock_rows(c) -> dict[tuple[int, int, str], int]:
    """{(student, course, component): the statement that locked it} of every lock."""
    return {(r[0], r[1], r[2]): r[3] for r in c.execute("SELECT user_id, course_id, component, statement_id FROM grade_locks")}


def statement_states(c) -> list[dict]:
    return rows(c, "SELECT id, status FROM grade_statements ORDER BY id")


def statement_row(c, sid: int):
    return row(c, "SELECT * FROM grade_statements WHERE id=?", (sid,))


def later_sheet_students(c) -> dict[int, list[int]]:
    """{later sheet: its students, sorted} (a first sheet names none)."""
    out: dict[int, list[int]] = {}
    for r in c.execute("SELECT statement_id, user_id FROM grade_statement_students ORDER BY statement_id, user_id"):
        out.setdefault(r[0], []).append(r[1])
    return out


def closed_terms(c) -> set[int]:
    return {r[0] for r in c.execute("SELECT id FROM academic_terms WHERE closed_at IS NOT NULL")}


def course(c, cid: int):
    return row(c, "SELECT * FROM courses WHERE id=?", (cid,))


def courses_with_finals_or_scores(c) -> list[int]:
    return [r[0] for r in c.execute("SELECT DISTINCT course_id FROM grades UNION SELECT DISTINCT course_id FROM final_grades "
                                    "WHERE course_id IS NOT NULL ORDER BY 1")]


def documents(c):
    """Every issued document, whole (its seal is over the row), one at a time: a university has too many to hold at once."""
    return map(dict, c.execute("SELECT * FROM documents ORDER BY id"))


def document_exists(c, did: int) -> bool:
    return row(c, "SELECT 1 FROM documents WHERE id=?", (did,)) is not None


def statement_rows_of(c, statement_id: int) -> list[dict]:
    return rows(c, "SELECT r.*, u.full_name, u.student_no FROM grade_statement_rows r JOIN users u ON u.id=r.user_id WHERE r.statement_id=? "
                   "AND r.rev=(SELECT MAX(rev) FROM grade_statement_rows x WHERE x.statement_id=r.statement_id AND x.user_id=r.user_id)",
                   (statement_id,))


def finals_by_name(c, uid: int) -> dict[tuple[str, str], dict]:
    return {(r["term_name"], r["course_name"]): r for r in rows(c, "SELECT term_name, course_name, score, letter, passed, course_id FROM "
                                                                   "final_grades WHERE user_id=?", (uid,))}


def corrected_after(c, uid: int, at: str) -> set[int]:
    """The courses of the student a correction changed after ``at`` (a transcript issued before it is outdated, not forged)."""
    return {r["course_id"] for r in rows(c, "SELECT DISTINCT course_id FROM grade_events WHERE user_id=? AND kind='correct' AND at>?",
                                         (uid, at))}


def statements_closed(c) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    for r in rows(c, "SELECT statement_id, user_id, rev, cells, total, letter, passed, result FROM grade_statement_rows r WHERE EXISTS "
                     "(SELECT 1 FROM grade_statements s WHERE s.id=r.statement_id AND s.status='closed') ORDER BY statement_id, user_id, rev"):
        out.setdefault(r["statement_id"], []).append(r)
    return out


def restores(c) -> list[dict]:
    return rows(c, "SELECT seq, at, actor_id, reason, new FROM grade_events WHERE kind='restore' ORDER BY seq")


def event_by_mac(c, mac: str):
    return row(c, "SELECT seq FROM grade_events WHERE mac=?", (mac,))


def any_sunk(c) -> bool:
    return row(c, "SELECT 1 FROM integrity_roots WHERE sink_at IS NOT NULL LIMIT 1") is not None


def scored_students(c, course_id: int) -> set[int]:
    return {r[0] for r in c.execute("SELECT DISTINCT user_id FROM grades WHERE course_id=?", (course_id,))}


def exams_in_journal(c) -> list[int]:
    """The exams a journal cell names, and every released exam (a released score with no cell is a finding too)."""
    return [r[0] for r in c.execute("SELECT exam_id FROM grades WHERE exam_id IS NOT NULL UNION SELECT id FROM exams "
                                    "WHERE status='released' ORDER BY 1")]


# ---------------------------------------------------------------- the audit log (export.py, r_admin.py)
AUDIT_COLS = ("id", "ts", "user_id", "action", "entity", "detail", "ip", "session", "role", "request_id")


def audit_after(c, cursor: int, limit: int) -> list[dict]:
    return rows(c, f"SELECT {', '.join(AUDIT_COLS)} FROM audit WHERE id>? ORDER BY id LIMIT ?", (cursor, limit))  # nosec B608 - constants


def audited(c, action: str, since: str) -> bool:
    return row(c, "SELECT 1 FROM audit WHERE action=? AND ts>=? LIMIT 1", (action, since)) is not None


AUDIT_FILTERS = {"user_id": "a.user_id=?", "action": "a.action=?", "entity": "a.entity=?", "ip": "a.ip=?", "request_id": "a.request_id=?",
                 "since": "a.ts>=?", "until": "a.ts<?"}


def audit_page(c, where: dict, limit: int, offset: int) -> tuple[int, list[dict]]:
    """(total, a page) of the audit log, newest first, each filter a bound parameter on its own index. Without a filter
    the page is a range of ids (the log loses only its oldest rows, by the retention job) and the total the range's
    width: no request reads the whole log."""
    clauses = [AUDIT_FILTERS[k] for k in AUDIT_FILTERS if where.get(k) is not None]
    args = [where[k] for k in AUDIT_FILTERS if where.get(k) is not None]
    cols = "SELECT a.id, a.ts, a.user_id, u.full_name, a.role, a.action, a.entity, a.detail, a.ip, a.session, a.request_id FROM audit a " \
           "LEFT JOIN users u ON u.id=a.user_id"
    if not clauses:
        lo, hi = row(c, "SELECT (SELECT MIN(id) FROM audit) lo, (SELECT MAX(id) FROM audit) hi").values()   # each one index step
        if hi is None:
            return 0, []
        top = hi - offset
        return hi - lo + 1, rows(c, f"{cols} WHERE a.id<=? AND a.id>? ORDER BY a.id DESC", (top, top - limit))
    sql = " AND ".join(clauses)
    total = row(c, f"SELECT COUNT(*) n FROM audit a WHERE {sql}", tuple(args))["n"]  # nosec B608 - fixed clauses
    return total, rows(c, f"{cols} WHERE {sql} ORDER BY a.id DESC LIMIT ? OFFSET ?", (*args, limit, offset))  # nosec B608
