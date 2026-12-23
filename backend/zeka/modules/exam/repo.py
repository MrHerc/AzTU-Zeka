"""SQL of the exam module (tasks/todo.md, Task 26)."""
from __future__ import annotations

import json

from ...legacy.store import row, rows
from . import domain

EXAM_PUBLIC = "id, course_id, kind, title, opens_at, closes_at, duration_min, protection, status, attempt_no"


def course(c, cid: int):
    return row(c, "SELECT * FROM courses WHERE id=?", (cid,))


def pool(c, cid: int) -> list[dict]:
    """The course's approved exam questions (Task 26: purpose='exam')."""
    return rows(c, "SELECT id, qtype, text, options, answer, unit, difficulty, topic FROM questions WHERE course_id=? "
                   "AND status='approved' AND purpose='exam' ORDER BY id", (cid,))


def questions(c, ids: list[int]) -> dict[int, dict]:
    if not ids:
        return {}
    return {q["id"]: q for q in rows(c, f"SELECT id, qtype, text, options, answer, unit FROM questions WHERE id IN ({','.join('?' * len(ids))})",  # nosec B608
                                     tuple(ids))}


def add_exam(c, cid: int, v: dict, secret: str, by: int, at: str) -> int:
    return c.execute("INSERT INTO exams(course_id,kind,title,opens_at,closes_at,duration_min,plan,protection,allowed_cidrs,attempt_no,secret,"
                     "created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (cid, v["kind"], v["title"], v["opens_at"], v["closes_at"], v["duration_min"], json.dumps(v["plan"], ensure_ascii=False),
                      v["protection"], json.dumps(v["allowed_cidrs"]), 2 if v["kind"] == "retake" else 1, secret, by, at)).lastrowid


def exam(c, eid: int):
    return row(c, "SELECT * FROM exams WHERE id=?", (eid,))


def exams_of(c, cid: int, statuses: tuple[str, ...] | None = None) -> list[dict]:
    extra = f" AND status IN ({','.join('?' * len(statuses))})" if statuses else ""
    return rows(c, f"SELECT {EXAM_PUBLIC} FROM exams WHERE course_id=?{extra} ORDER BY opens_at DESC", (cid, *(statuses or ())))  # nosec B608


def dates_of_student(c, uid: int, course_ids: list[int], statuses: tuple[str, ...]) -> list[dict]:
    """The exams of these courses in these states that this student is on the roster of (any status), or whose roster
    has nobody yet, with the student's roster status (Task 54, STA-06): the course index and the roster's key."""
    if not course_ids:
        return []
    marks, smarks = ",".join("?" * len(course_ids)), ",".join("?" * len(statuses))
    return rows(c, "SELECT e.id, e.course_id, e.kind, e.title, e.opens_at, e.closes_at, e.status, co.name AS course, r.status AS roster "  # nosec B608
                   "FROM exams e JOIN courses co ON co.id = e.course_id LEFT JOIN exam_roster r ON r.exam_id = e.id AND r.student_id = ? "
                   f"WHERE e.course_id IN ({marks}) AND e.status IN ({smarks}) AND (r.student_id IS NOT NULL "
                   "OR NOT EXISTS (SELECT 1 FROM exam_roster x WHERE x.exam_id = e.id)) ORDER BY e.opens_at, e.id",
                (uid, *course_ids, *statuses))


def dates_of(c, course_ids: list[int], statuses: tuple[str, ...], frm: str | None, to: str | None) -> list[dict]:
    """The exams of these courses in these states, opening within [frm, to] (days, both optional), as dates."""
    if not course_ids:
        return []
    where = [f"e.course_id IN ({','.join('?' * len(course_ids))})", f"e.status IN ({','.join('?' * len(statuses))})"]
    args: list = [*course_ids, *statuses]
    if frm:
        where.append("e.opens_at >= ?")
        args.append(frm)
    if to:
        where.append("e.opens_at < ?")
        args.append(to + "T99")                        # the whole last day
    return rows(c, "SELECT e.id, e.course_id, e.kind, e.title, e.opens_at, e.closes_at, e.status, co.name AS course FROM exams e "  # nosec B608
                   f"JOIN courses co ON co.id = e.course_id WHERE {' AND '.join(where)} ORDER BY e.opens_at", tuple(args))


def set_exam(c, eid: int, **values):
    c.execute(f"UPDATE exams SET {', '.join(k + '=?' for k in values)} WHERE id=?", (*values.values(), eid))  # nosec B608 (keyword names)


def enrolled(c, cid: int) -> list[int]:
    return [r["user_id"] for r in rows(c, "SELECT user_id FROM enrollments WHERE course_id=?", (cid,))]


def roster(c, eid: int) -> list[dict]:
    return rows(c, "SELECT r.*, u.full_name, u.student_no FROM exam_roster r JOIN users u ON u.id=r.student_id WHERE r.exam_id=? "
                   "ORDER BY u.full_name", (eid,))


def roster_of(c, eid: int, sid: int):
    return row(c, "SELECT * FROM exam_roster WHERE exam_id=? AND student_id=?", (eid, sid))


def excluded_now(c, at: str) -> list[dict]:
    return rows(c, "SELECT r.exam_id, e.title, e.opens_at, e.closes_at, co.code AS course_code, co.name AS course_name, r.student_id, "
                   "u.full_name, u.student_no, sg.name AS group_name FROM exams e JOIN courses co ON co.id=e.course_id "
                   "JOIN exam_roster r ON r.exam_id=e.id AND r.status='excluded' JOIN users u ON u.id=r.student_id "
                   "LEFT JOIN study_groups sg ON sg.id=COALESCE(r.group_id, u.group_id) WHERE e.status='open' AND e.closes_at>? "
                   "ORDER BY e.closes_at, e.id, u.full_name", (at,))


def put_roster(c, eid: int, sid: int, status: str, reason: str | None, by: int | None, at: str):
    """The student's place on the roster, with the group the student is in now when the row is first drawn
    (Checkpoint D, TM-19: a later move to another group keeps the statement's group)."""
    c.execute("INSERT INTO exam_roster(exam_id,student_id,status,reason,added_by,added_at,group_id) "
              "VALUES(?,?,?,?,?,?,(SELECT group_id FROM users WHERE id=?)) "
              "ON CONFLICT(exam_id,student_id) DO UPDATE SET status=excluded.status, reason=excluded.reason, added_by=excluded.added_by, "
              "added_at=excluded.added_at", (eid, sid, status, reason, by, at, sid))


def form(c, eid: int, sid: int):
    return row(c, "SELECT * FROM exam_forms WHERE exam_id=? AND student_id=?", (eid, sid))


def add_form(c, eid: int, sid: int, seed: str, items: list[dict], at: str):
    c.execute("INSERT OR IGNORE INTO exam_forms(exam_id,student_id,seed,items,created_at) VALUES(?,?,?,?,?)",
              (eid, sid, seed, json.dumps(items), at))


def attempt(c, eid: int, sid: int):
    return row(c, "SELECT * FROM exam_attempts WHERE exam_id=? AND student_id=?", (eid, sid))


def add_attempt(c, eid: int, sid: int, started: str, deadline: str) -> bool:
    """False when the student already has an attempt: two starts at once give one attempt."""
    return c.execute("INSERT OR IGNORE INTO exam_attempts(exam_id,student_id,started_at,deadline_at) VALUES(?,?,?,?)",
                     (eid, sid, started, deadline)).rowcount == 1


def attempts(c, eid: int) -> list[dict]:
    return rows(c, "SELECT a.*, u.full_name FROM exam_attempts a JOIN users u ON u.id=a.student_id WHERE a.exam_id=? ORDER BY u.full_name", (eid,))


def overdue(c, now: str) -> list[dict]:
    return rows(c, "SELECT * FROM exam_attempts WHERE status='in_progress' AND deadline_at<=?", (now,))


def set_attempt(c, aid: int, **values):
    c.execute(f"UPDATE exam_attempts SET {', '.join(k + '=?' for k in values)} WHERE id=?", (*values.values(), aid))  # nosec B608 (keyword names)


def answers(c, aid: int) -> dict[int, str]:
    return {r["qid"]: r["value"] for r in rows(c, "SELECT qid, value FROM exam_answers WHERE attempt_id=?", (aid,))}


def put_answer(c, aid: int, qid: int, value: str, at: str):
    c.execute("INSERT INTO exam_answers(attempt_id,qid,value,saved_at) VALUES(?,?,?,?) ON CONFLICT(attempt_id,qid) DO UPDATE SET "
              "value=excluded.value, saved_at=excluded.saved_at", (aid, qid, value, at))


def add_event(c, eid: int, kind: str, actor: int | None, student: int | None, data: dict, at: str) -> str:
    """Append to the exam's chain (Task 30): read the head, compute the link, write it, all under the write lock. A
    connection already in a write transaction holds the lock (sqlite3 opens one only at the first write); otherwise
    BEGIN IMMEDIATE takes it before the head is read, so two processes never compute from the same head. Returns the
    new head."""
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")
    head = row(c, "SELECT seq, hash FROM exam_events WHERE exam_id=? ORDER BY seq DESC LIMIT 1", (eid,))
    seq, prev = (head["seq"] + 1, head["hash"] or domain.GENESIS) if head else (1, domain.GENESIS)
    text = json.dumps(data, ensure_ascii=False, sort_keys=True)
    digest = domain.link(prev, domain.canonical_event(eid, seq, kind, actor, student, json.loads(text), at))
    c.execute("INSERT INTO exam_events(exam_id,seq,kind,actor_id,student_id,data,at,prev_hash,hash) VALUES(?,?,?,?,?,?,?,?,?)",
              (eid, seq, kind, actor, student, text, at, prev, digest))
    return digest


def events(c, eid: int) -> list[dict]:
    return rows(c, "SELECT * FROM exam_events WHERE exam_id=? ORDER BY seq", (eid,))


def has_session(c, uid: int, scope: str) -> bool:
    return row(c, "SELECT 1 FROM sessions WHERE user_id=? AND scope=? LIMIT 1", (uid, scope)) is not None


def end_sessions(c, uid: int, scope: str | None = None):
    """Every session of the user (entering an exam, Task 27), or only those with ``scope``."""
    if scope is None:
        c.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    else:
        c.execute("DELETE FROM sessions WHERE user_id=? AND scope=?", (uid, scope))


# ---------------------------------------------------------------- the proctor panel (Task 29)
def is_proctor(c, eid: int, uid: int) -> bool:
    return row(c, "SELECT 1 FROM exam_proctors WHERE exam_id=? AND user_id=?", (eid, uid)) is not None


def proctors(c, eid: int) -> list[dict]:
    return rows(c, "SELECT u.id, u.username, u.full_name FROM exam_proctors p JOIN users u ON u.id=p.user_id WHERE p.exam_id=? "
                   "ORDER BY u.full_name", (eid,))


def staff_by_username(c, names: list[str]) -> list[dict]:
    if not names:
        return []
    return rows(c, f"SELECT id, username, full_name, role, status FROM users WHERE username IN ({','.join('?' * len(names))})",  # nosec B608
                tuple(names))


def set_proctors(c, eid: int, uids: list[int], by: int, at: str):
    c.execute("DELETE FROM exam_proctors WHERE exam_id=?", (eid,))
    c.executemany("INSERT INTO exam_proctors(exam_id,user_id,added_by,added_at) VALUES(?,?,?,?)", [(eid, u, by, at) for u in uids])


def proctor_exams(c, uid: int) -> list[dict]:
    """Exams the user is assigned to watch, not yet closed."""
    return rows(c, f"SELECT {', '.join('e.' + k.strip() for k in EXAM_PUBLIC.split(','))}, co.code AS course_code, co.name AS course_name "  # nosec B608
                   "FROM exam_proctors p JOIN exams e ON e.id=p.exam_id JOIN courses co ON co.id=e.course_id "
                   "WHERE p.user_id=? AND e.status IN ('draft','open') ORDER BY e.opens_at", (uid,))


def open_exams(c, teacher_id: int | None = None) -> list[dict]:
    """Open exams: all of them, or those of the courses a teacher heads."""
    extra = " AND co.teacher_id=?" if teacher_id is not None else ""
    return rows(c, f"SELECT {', '.join('e.' + k.strip() for k in EXAM_PUBLIC.split(','))}, co.code AS course_code, co.name AS course_name "  # nosec B608
                   f"FROM exams e JOIN courses co ON co.id=e.course_id WHERE e.status='open'{extra} ORDER BY e.opens_at",
                (teacher_id,) if teacher_id is not None else ())


def answer_counts(c, eid: int) -> dict[int, int]:
    return {r["attempt_id"]: r["n"] for r in rows(c, "SELECT x.attempt_id, COUNT(*) AS n FROM exam_answers x JOIN exam_attempts a "
                                                     "ON a.id=x.attempt_id WHERE a.exam_id=? GROUP BY x.attempt_id", (eid,))}


def last_answers(c, eid: int) -> dict[int, str]:
    return {r["attempt_id"]: r["at"] for r in rows(c, "SELECT x.attempt_id, MAX(x.saved_at) AS at FROM exam_answers x JOIN exam_attempts a "
                                                      "ON a.id=x.attempt_id WHERE a.exam_id=? GROUP BY x.attempt_id", (eid,))}


def exam_sessions(c, scope: str) -> dict[int, dict]:
    return {r["user_id"]: r for r in rows(c, "SELECT user_id, last_seen, ip FROM sessions WHERE scope=?", (scope,))}


def event_counts(c, eid: int) -> dict[int, dict[str, int]]:
    """Per student: how many of each event kind (the board's flags)."""
    out: dict[int, dict[str, int]] = {}
    for r in rows(c, "SELECT student_id, kind, COUNT(*) AS n FROM exam_events WHERE exam_id=? AND student_id IS NOT NULL "
                     "GROUP BY student_id, kind", (eid,)):
        out.setdefault(r["student_id"], {})[r["kind"]] = r["n"]
    return out


def count_events(c, eid: int, sid: int, prefix: str) -> int:
    return row(c, "SELECT COUNT(*) AS n FROM exam_events WHERE exam_id=? AND student_id=? AND kind LIKE ?", (eid, sid, prefix + "%"))["n"]


def events_after(c, eid: int, seq: int, limit: int = 100) -> list[dict]:
    """The newest events after ``seq`` (oldest first), with the names of the student and the actor."""
    return rows(c, "SELECT * FROM (SELECT e.seq, e.kind, e.at, e.data, e.student_id, e.actor_id, s.full_name AS student_name, "
                   "a.full_name AS actor_name FROM exam_events e LEFT JOIN users s ON s.id=e.student_id LEFT JOIN users a ON a.id=e.actor_id "
                   "WHERE e.exam_id=? AND e.seq>? ORDER BY e.seq DESC LIMIT ?) ORDER BY seq", (eid, seq, limit))


def set_session_ip(c, session_id: int, ip: str):
    c.execute("UPDATE sessions SET ip=? WHERE id=?", (ip, session_id))


# ---------------------------------------------------------------- protocol, release, statements (Task 30)
def event_at(c, eid: int, seq: int):
    return row(c, "SELECT seq, hash FROM exam_events WHERE exam_id=? AND seq=?", (eid, seq))


def head(c, eid: int):
    return row(c, "SELECT seq, hash FROM exam_events WHERE exam_id=? ORDER BY seq DESC LIMIT 1", (eid,))


def document(c, did: int):
    return row(c, "SELECT * FROM documents WHERE id=?", (did,))


def roster_groups(c, eid: int) -> list[dict]:
    """Each student of the roster with their group and faculty."""
    return rows(c, "SELECT r.student_id, r.status, u.full_name, u.student_no, COALESCE(r.group_id, u.group_id) AS group_id, "
                   "sg.name AS group_name, sg.faculty_id FROM exam_roster r JOIN users u ON u.id=r.student_id "
                   "LEFT JOIN study_groups sg ON sg.id=COALESCE(r.group_id, u.group_id) WHERE r.exam_id=? ORDER BY sg.name, u.full_name", (eid,))


def office_serves_group(c, uid: int, gid: int) -> bool:
    return row(c, "SELECT 1 FROM study_groups sg JOIN role_grants g ON g.scope_id=sg.faculty_id WHERE sg.id=? AND g.user_id=? "
                  "AND g.role='office' AND g.scope_type='faculty' LIMIT 1", (gid, uid)) is not None


def offices_of_groups(c, gids: list[int]) -> list[dict]:
    """The active dean's office users whose faculty covers any of these groups, with their addresses and settings."""
    if not gids:
        return []
    return rows(c, "SELECT DISTINCT u.id, u.email, u.prefs FROM role_grants g JOIN users u ON u.id=g.user_id JOIN study_groups sg "
                   f"ON sg.faculty_id=g.scope_id WHERE g.role='office' AND g.scope_type='faculty' AND u.status='active' AND sg.id IN ({','.join('?' * len(gids))})",  # nosec B608
                tuple(gids))


def person(c, uid: int):
    return row(c, "SELECT id, full_name, email, prefs FROM users WHERE id=?", (uid,))


def statements(c, eid: int) -> dict[int, dict]:
    return {r["group_id"]: r for r in rows(c, "SELECT s.*, d.reg_no, d.verify_code FROM exam_statements s JOIN documents d ON d.id=s.document_id "
                                              "WHERE s.exam_id=?", (eid,))}


def add_statement(c, eid: int, gid: int, did: int, by: int, at: str):
    c.execute("INSERT INTO exam_statements(exam_id,group_id,document_id,closed_by,closed_at) VALUES(?,?,?,?,?)", (eid, gid, did, by, at))


def released_exams(c) -> list[dict]:
    return rows(c, f"SELECT {', '.join('e.' + k.strip() for k in EXAM_PUBLIC.split(','))}, co.code AS course_code, co.name AS course_name "  # nosec B608
                   "FROM exams e JOIN courses co ON co.id=e.course_id WHERE e.status='released' ORDER BY e.closes_at DESC LIMIT 200")


def released_for_group(c, course_id: int, gid: int, attempt_no: int) -> list[dict]:
    """The course's released exams of this attempt with a student of the group on the roster (the group the roster drew,
    Checkpoint D TM-19) and no closed statement of the group yet: the exams a journal statement's closing records."""
    return rows(c, "SELECT DISTINCT e.id FROM exams e JOIN exam_roster r ON r.exam_id=e.id JOIN users u ON u.id=r.student_id "
                   "WHERE e.course_id=? AND e.attempt_no=? AND e.status='released' AND COALESCE(r.group_id, u.group_id, 0)=? "
                   "AND NOT EXISTS (SELECT 1 FROM exam_statements s WHERE s.exam_id=e.id AND s.group_id=?) ORDER BY e.id",
                (course_id, attempt_no, gid, gid))


def statement_exams(c, course_id: int, gid: int, attempt_no: int) -> list[int]:
    """The course's exams of this attempt that recorded the group's closed statement."""
    return [r["exam_id"] for r in rows(c, "SELECT s.exam_id FROM exam_statements s JOIN exams e ON e.id=s.exam_id WHERE e.course_id=? "
                                          "AND e.attempt_no=? AND s.group_id=? ORDER BY s.exam_id", (course_id, attempt_no, gid))]


def all_answers(c, eid: int) -> list[dict]:
    return rows(c, "SELECT a.student_id, a.id AS attempt_id, x.qid, x.value FROM exam_attempts a JOIN exam_answers x ON x.attempt_id=a.id "
                   "WHERE a.exam_id=?", (eid,))


def forms(c, eid: int) -> dict[int, list[dict]]:
    return {r["student_id"]: json.loads(r["items"]) for r in rows(c, "SELECT student_id, items FROM exam_forms WHERE exam_id=?", (eid,))}


# ---------------------------------------------------------------- Safe Exam Browser (Task 28)
def set_seb_nonce(c, id_hash: str, nonce: str):
    c.execute("UPDATE sessions SET seb_nonce=?, seb_ok=0 WHERE id_hash=?", (nonce, id_hash))


def set_seb_ok(c, session_id: int):
    c.execute("UPDATE sessions SET seb_ok=1 WHERE id=?", (session_id,))


def open_count(c) -> int:
    return row(c, "SELECT COUNT(*) n FROM exams WHERE status='open'")["n"]


def on_open_roster(c, sid: int) -> bool:
    return row(c, "SELECT 1 FROM exam_roster r JOIN exams e ON e.id=r.exam_id WHERE r.student_id=? AND e.status='open' LIMIT 1",
               (sid,)) is not None


def ended_since(c, sid: int, since: str) -> bool:
    return row(c, "SELECT 1 FROM exam_attempts WHERE student_id=? AND submitted_at>=? UNION ALL SELECT 1 FROM exam_roster r "
                  "JOIN exams e ON e.id=r.exam_id WHERE r.student_id=? AND e.closed_at>=? LIMIT 1", (sid, since, sid, since)) is not None


def open_exam_of(c, cid: int) -> bool:
    return row(c, "SELECT 1 FROM exams WHERE course_id=? AND status='open' LIMIT 1", (cid,)) is not None


def end_sessions_except(c, uid: int, scope: str, keep_id: int | None = None):
    """Every session of the user but those with ``scope`` (or, with ``keep_id``, every ``scope`` session but that one)."""
    if keep_id is None:
        c.execute("DELETE FROM sessions WHERE user_id=? AND (scope IS NULL OR scope<>?)", (uid, scope))
    else:
        c.execute("DELETE FROM sessions WHERE user_id=? AND scope=? AND id<>?", (uid, scope, keep_id))


def has_other_session(c, uid: int, scope: str, session_id: int) -> bool:
    return row(c, "SELECT 1 FROM sessions WHERE user_id=? AND scope=? AND id<>? LIMIT 1", (uid, scope, session_id)) is not None


# ---------------------------------------------------------------- Checkpoint D
def lock(c):
    """Take the write lock before an attempt's state is read and changed (Checkpoint D, CR-1/AR-1): the read and the
    write of a transition then see the same state in every worker. sqlite3 opens a transaction only at the first write,
    so a connection already in one holds the lock."""
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")


def forms_full(c, eid: int) -> dict[int, dict]:
    return {r["student_id"]: r for r in rows(c, "SELECT student_id, seed, items FROM exam_forms WHERE exam_id=?", (eid,))}


def answers_of_exam(c, eid: int) -> dict[int, dict[int, str]]:
    out: dict[int, dict[int, str]] = {}
    for r in rows(c, "SELECT x.attempt_id, x.qid, x.value FROM exam_answers x JOIN exam_attempts a ON a.id=x.attempt_id WHERE a.exam_id=?", (eid,)):
        out.setdefault(r["attempt_id"], {})[r["qid"]] = r["value"]
    return out


def released_exams_for_office(c, uid: int) -> list[dict]:
    """The released exams with a student of the office's faculties, newest first (the faculty filter before the limit)."""
    return rows(c, f"SELECT DISTINCT {', '.join('e.' + k.strip() for k in EXAM_PUBLIC.split(','))}, co.code AS course_code, "  # nosec B608
                   "co.name AS course_name FROM exams e JOIN courses co ON co.id=e.course_id JOIN exam_roster r ON r.exam_id=e.id "
                   "JOIN users u ON u.id=r.student_id JOIN study_groups sg ON sg.id=u.group_id JOIN role_grants g ON g.scope_id=sg.faculty_id "
                   "AND g.user_id=? AND g.role='office' AND g.scope_type='faculty' WHERE e.status='released' ORDER BY e.closes_at DESC LIMIT 200",
                (uid,))


def is_enrolled(c, cid: int, uid: int) -> bool:
    return row(c, "SELECT 1 FROM enrollments WHERE course_id=? AND user_id=? LIMIT 1", (cid, uid)) is not None


def taking(c, uids: list[int]) -> set[int]:
    """Who of these students has an exam attempt in progress (Task 50: their push notifications wait, SA-37)."""
    if not uids:
        return set()
    return {r["student_id"] for r in rows(c, "SELECT DISTINCT student_id FROM exam_attempts WHERE status='in_progress' AND student_id IN "
                                             f"({','.join('?' * len(uids))})", tuple(uids))}  # nosec B608 (placeholders only)
