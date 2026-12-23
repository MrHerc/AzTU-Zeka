"""SQL of the journal (tasks/todo.md, Task 20)."""
from __future__ import annotations

import json

from ...legacy.store import amend_document, row, rows


def lesson(c, lid: int):
    return row(c, "SELECT l.*, co.name course, co.code course_code, co.teacher_id course_teacher, co.department_id, co.term_id, "
                  "co.attendance_limit, tu.full_name teacher FROM lessons l JOIN courses co ON co.id=l.course_id "
                  "LEFT JOIN users tu ON tu.id=l.teacher_id WHERE l.id=?", (lid,))


def course(c, cid: int):
    return row(c, "SELECT * FROM courses WHERE id=?", (cid,))


def enrolments(c, course_id: int, uid: int | None = None) -> list[dict]:
    """Every enrolment of the course's active students (ended ones too: their lessons before the end still count)."""
    extra, args = ("AND e.user_id=?", (course_id, uid)) if uid else ("", (course_id,))
    return rows(c, "SELECT u.id, u.full_name, u.student_no, COALESCE(e.group_id, u.group_id) group_id, g.name grp, e.subgroup, "
                   "e.begin_date, e.end_date FROM enrollments e JOIN users u ON u.id=e.user_id "
                   "LEFT JOIN study_groups g ON g.id=COALESCE(e.group_id, u.group_id) "
                   f"WHERE e.course_id=? AND u.status='active' AND u.role='student' {extra} ORDER BY u.full_name, u.id", args)  # nosec B608


def course_lessons(c, course_id: int, first: str, last: str) -> list[dict]:
    return rows(c, "SELECT id, day, start, end, unit_id, academic_hours, status FROM lessons WHERE course_id=? AND day BETWEEN ? AND ? "
                   "ORDER BY day, start", (course_id, first, last))


def records(c, course_id: int, uid: int | None = None) -> dict[tuple[int, int], dict]:
    extra, args = ("AND a.user_id=?", (course_id, uid)) if uid else ("", (course_id,))
    out = rows(c, "SELECT a.user_id, a.lesson_id, a.status, a.source FROM attendance a JOIN lessons l ON l.id=a.lesson_id "
                  f"WHERE l.course_id=? {extra}", args)  # nosec B608 (constant SQL)
    return {(r["user_id"], r["lesson_id"]): r for r in out}


def openings(c, course_id: int, term_id: int | None, uid: int | None = None) -> dict[int, dict]:
    extra, args = ("AND student_id=?", (course_id, term_id, uid)) if uid else ("", (course_id, term_id))
    return {r["student_id"]: r for r in rows(c, f"SELECT * FROM attendance_opening WHERE course_id=? AND term_id=? {extra}", args)}  # nosec B608


def opening(c, oid: int):
    return row(c, "SELECT o.*, co.department_id FROM attendance_opening o JOIN courses co ON co.id=o.course_id WHERE o.id=?", (oid,))


def update_opening(c, oid: int, values: dict, at: str):
    c.execute("UPDATE attendance_opening SET held_hours=?, unexcused_hours=?, excused_hours=?, updated_at=? WHERE id=?",
              (values["held_hours"], values["unexcused_hours"], values["excused_hours"], at, oid))


def marks(c, lid: int) -> dict[int, dict]:
    return {r["user_id"]: r for r in rows(c, "SELECT * FROM attendance WHERE lesson_id=?", (lid,))}


def write_marks(c, lid: int, values: list[tuple[int, str]], by: int, at: str):
    """Insert or change the marks; a corrected imported row keeps its source."""
    c.executemany("INSERT INTO attendance(lesson_id,user_id,status,source,marked_by,marked_at) VALUES(?,?,?,'zeka',?,?) "
                  "ON CONFLICT(lesson_id,user_id) DO UPDATE SET status=excluded.status, marked_by=excluded.marked_by, "
                  "marked_at=excluded.marked_at", [(lid, uid, st, by, at) for uid, st in values])


def put_legacy_mark(c, lid: int, uid: int, status: str, as_of: str, by: int | None, at: str) -> int:
    """A lesson record of the old system: it replaces a mark written in Zəka for that lesson and student."""
    return c.execute("INSERT INTO attendance(lesson_id,user_id,status,source,as_of,marked_by,marked_at) VALUES(?,?,?,'legacy',?,?,?) "
                     "ON CONFLICT(lesson_id,user_id) DO UPDATE SET status=excluded.status, source='legacy', as_of=excluded.as_of, "
                     "marked_by=excluded.marked_by, marked_at=excluded.marked_at RETURNING rowid", (lid, uid, status, as_of, by, at)).fetchone()[0]


def legacy_pairs(c) -> dict[tuple[int, int], str]:
    """(student, course) -> the day of their first lesson record of the old system."""
    return {(r["user_id"], r["course_id"]): r["first"] for r in rows(c, "SELECT a.user_id, l.course_id, MIN(l.day) first FROM attendance a "
                                                                      "JOIN lessons l ON l.id=a.lesson_id WHERE a.source='legacy' "
                                                                      "GROUP BY a.user_id, l.course_id")}


def hours_of(c, marks: list[int], openings: list[int]) -> dict[str, list[int]]:
    """{"<student>|<course>": [unexcused, excused]} hours Zəka holds in these records (attendance rowids, opening ids),
    as the reconciliation compares them with the file's rows (Checkpoint F, CR-F2)."""
    out: dict[str, list[int]] = {}
    for i in range(0, len(marks), 500):
        part = marks[i:i + 500]
        for r in rows(c, "SELECT a.user_id, l.course_id, SUM(CASE WHEN a.status='absent' THEN COALESCE(l.academic_hours, 2) ELSE 0 END) u, "  # nosec B608
                         "SUM(CASE WHEN a.status='excused' THEN COALESCE(l.academic_hours, 2) ELSE 0 END) e FROM attendance a "
                         f"JOIN lessons l ON l.id=a.lesson_id WHERE a.rowid IN ({','.join('?' * len(part))}) AND l.status<>'cancelled' "
                         "GROUP BY a.user_id, l.course_id", tuple(part)):
            acc = out.setdefault(f"{r['user_id']}|{r['course_id']}", [0, 0])
            acc[0] += r["u"]
            acc[1] += r["e"]
    for i in range(0, len(openings), 500):
        part = openings[i:i + 500]
        for r in rows(c, "SELECT student_id, course_id, unexcused_hours u, excused_hours e FROM attendance_opening "  # nosec B608
                         f"WHERE id IN ({','.join('?' * len(part))})", tuple(part)):
            acc = out.setdefault(f"{r['student_id']}|{r['course_id']}", [0, 0])
            acc[0] += r["u"]
            acc[1] += r["e"]
    return out


def imported_hours(c, course_id: int) -> dict[int, tuple[int, int]]:
    """{student: (unexcused, excused)} hours the course's imported records hold, as the journal counts them: an opening
    balance plus the legacy lesson records after its date (Checkpoint F, AR-F8), of lessons not cancelled."""
    out = {r["student_id"]: (r["unexcused_hours"], r["excused_hours"])
           for r in rows(c, "SELECT student_id, unexcused_hours, excused_hours FROM attendance_opening WHERE course_id=?", (course_id,))}
    for r in rows(c, "SELECT a.user_id, SUM(CASE WHEN a.status='absent' THEN COALESCE(l.academic_hours, 2) ELSE 0 END) u, "
                     "SUM(CASE WHEN a.status='excused' THEN COALESCE(l.academic_hours, 2) ELSE 0 END) e FROM attendance a "
                     "JOIN lessons l ON l.id=a.lesson_id LEFT JOIN attendance_opening o ON o.student_id=a.user_id AND o.course_id=l.course_id "
                     "WHERE l.course_id=? AND a.source='legacy' AND l.status<>'cancelled' AND (o.as_of IS NULL OR l.day>o.as_of) "
                     "GROUP BY a.user_id", (course_id,)):
        u, e = out.get(r["user_id"], (0, 0))
        out[r["user_id"]] = (u + r["u"], e + r["e"])
    return out


def put_history(c, rid: int | None, v: dict, at: str) -> int:
    """A final grade of a term before Zəka (no course row): inserted, or its imported row changed."""
    cols = ("user_id", "term_name", "term_name_en", "term_start", "course_code", "course_name", "course_name_en", "credits", "score",
            "letter", "passed")
    if rid is None:
        return c.execute(f"INSERT INTO final_grades({', '.join(cols)}, source, published_at) "  # nosec B608 - constants
                         f"VALUES({', '.join('?' * len(cols))}, 'legacy', ?)", (*(v[k] for k in cols), at)).lastrowid
    c.execute(f"UPDATE final_grades SET {', '.join(f'{k}=?' for k in cols)}, published_at=? WHERE id=? AND source='legacy'",  # nosec B608
              (*(v[k] for k in cols), at, rid))
    return rid


def excuse(c, request_id: int, student_id: int, lesson_ids: list[int], by: int, at: str) -> dict[int, int]:
    """The student's absences on these lessons become excused by the request: {lesson changed: its course}. A mark
    corrected to present or late meanwhile stays as it is."""
    marks = ",".join("?" * len(lesson_ids))
    # an absence a closed statement locks stays as it is (Task 49: the request's effect skips it)
    changed = [x[0] for x in c.execute("UPDATE attendance SET status='excused', request_id=?, marked_by=?, marked_at=? WHERE user_id=? "
                                       f"AND status='absent' AND lesson_id IN ({marks}) AND NOT EXISTS (SELECT 1 FROM lessons l "  # nosec B608
                                       "JOIN grade_locks k ON k.course_id=l.course_id AND k.user_id=attendance.user_id AND k.component='attendance' "
                                       "WHERE l.id=attendance.lesson_id) RETURNING lesson_id",  # nosec B608 - placeholders only
                                       (request_id, by, at, student_id, *lesson_ids)).fetchall()]
    if not changed:
        return {}
    marks = ",".join("?" * len(changed))
    return {x["id"]: x["course_id"] for x in rows(c, f"SELECT id, course_id FROM lessons WHERE id IN ({marks})", tuple(changed))}  # nosec B608


def dept_head_covers(c, uid: int, course_id: int, department_id: int | None) -> bool:
    grants = rows(c, "SELECT scope_type, scope_id FROM role_grants WHERE user_id=? AND role='dept_head'", (uid,))
    if not grants:
        own = row(c, "SELECT department_id FROM users WHERE id=?", (uid,))
        return bool(own and department_id and own["department_id"] == department_id)
    dep = row(c, "SELECT faculty_id FROM departments WHERE id=?", (department_id,)) if department_id else None
    # an unscoped grant covers nothing (Task 49, V9: it covered the whole university; migration 0496 refuses new ones)
    return any((g["scope_type"], g["scope_id"]) in {("department", department_id), ("faculty", dep and dep["faculty_id"]), ("course", course_id)}
               for g in grants)


def teaches(c, uid: int, course_id: int) -> bool:
    """The course's head or the teacher of one of its teaching units (Task 13); a substitute reads only the lesson."""
    return row(c, "SELECT 1 FROM courses WHERE id=? AND teacher_id=? UNION ALL SELECT 1 FROM teaching_units WHERE course_id=? "
                  "AND teacher_id=? AND active=1 LIMIT 1", (course_id, uid, course_id, uid)) is not None


def teacher(c, uid: int):
    return row(c, "SELECT id, full_name, role FROM users WHERE id=? AND status='active' AND role IN ('teacher','dept_head')", (uid,))


def set_teacher(c, lid: int, tid: int, at: str):
    c.execute("UPDATE lessons SET teacher_id=?, updated_at=? WHERE id=?", (tid, at, lid))


def lessons_of_teacher(c, uid: int, first: str, last: str) -> list[dict]:
    return rows(c, "SELECT l.id, l.course_id, l.day, l.start, l.end, l.kind, l.room, l.status, co.name course, "
                   "(SELECT COUNT(*) FROM attendance a WHERE a.lesson_id=l.id) marked FROM lessons l JOIN courses co ON co.id=l.course_id "
                   "WHERE l.teacher_id=? AND l.day BETWEEN ? AND ? ORDER BY l.day DESC, l.start DESC", (uid, first, last))


def lessons_of_course(c, course_id: int, until: str) -> list[dict]:
    return rows(c, "SELECT l.id, l.course_id, l.day, l.start, l.end, l.kind, l.room, l.status, l.teacher_id, tu.full_name teacher, "
                   "(SELECT COUNT(*) FROM attendance a WHERE a.lesson_id=l.id) marked FROM lessons l LEFT JOIN users tu ON tu.id=l.teacher_id "
                   "WHERE l.course_id=? AND l.day<=? ORDER BY l.day DESC, l.start DESC", (course_id, until))


# ---------------------------------------------------------------- grades (Task 21)
def grade_rows(c, course_id: int, uid: int | None = None) -> dict[tuple[int, str], dict]:
    extra, args = ("AND user_id=?", (course_id, uid)) if uid else ("", (course_id,))
    return {(r["user_id"], r["component"]): r for r in rows(c, f"SELECT * FROM grades WHERE course_id=? {extra}", args)}  # nosec B608


def put_grade(c, uid: int, course_id: int, component: str, score: float | None, maximum: float, status: str, by: int, at: str,
              attempt_no: int | None = None):
    """A typed score; with ``attempt_no`` (a retake sheet's exam cell, Task 49) the cell becomes that attempt's, by hand."""
    if attempt_no is not None:
        c.execute("INSERT INTO grades(user_id,course_id,component,score,max,updated_at,status,source,entered_by,attempt_no) "
                  "VALUES(?,?,?,?,?,?,?,'zeka',?,?) ON CONFLICT(user_id,course_id,component) DO UPDATE SET score=excluded.score, "
                  "max=excluded.max, updated_at=excluded.updated_at, status=excluded.status, entered_by=excluded.entered_by, exam_id=NULL, "
                  "attempt_no=excluded.attempt_no", (uid, course_id, component, score, maximum, at, status, by, attempt_no))
        return
    c.execute("INSERT INTO grades(user_id,course_id,component,score,max,updated_at,status,source,entered_by) VALUES(?,?,?,?,?,?,?,'zeka',?) "
              "ON CONFLICT(user_id,course_id,component) DO UPDATE SET score=excluded.score, max=excluded.max, updated_at=excluded.updated_at, "
              "status=excluded.status, entered_by=excluded.entered_by", (uid, course_id, component, score, maximum, at, status, by))


def publish(c, course_id: int, user_ids: list[int], at: str, waiting: list[tuple[int, str]] | None = None) -> list[dict]:
    """Publish the drafts of these students but the cells ``waiting``; the cells published (user_id, component, score,
    exam_id, attempt_no)."""
    skip = json.dumps([f"{u} {k}" for u, k in waiting or []], ensure_ascii=False)
    out: list[dict] = []
    for i in range(0, len(user_ids), 500):
        part = user_ids[i:i + 500]
        marks = ",".join("?" * len(part))
        out += [dict(r) for r in c.execute(f"UPDATE grades SET status='published', updated_at=? WHERE course_id=? AND status='draft' "  # nosec B608
                                           f"AND user_id IN ({marks}) AND user_id || ' ' || component NOT IN (SELECT value FROM json_each(?)) "
                                           "RETURNING user_id, component, score, exam_id, attempt_no", (at, course_id, *part, skip)).fetchall()]
    return out


def add_change(c, uid: int, course_id: int, component: str, old, new, by: int | None, reason: str, at: str):
    c.execute("INSERT INTO grade_changes(user_id,course_id,component,old_score,new_score,changed_by,reason,changed_at) VALUES(?,?,?,?,?,?,?,?)",
              (uid, course_id, component, old, new, by, reason, at))


def put_corrected(c, uid: int, course_id: int, component: str, score: float, maximum: float, by: int, at: str):
    """A score as a correction of a closed statement applied it (Task 49, I-14): published, its exam reference kept."""
    c.execute("INSERT INTO grades(user_id,course_id,component,score,max,updated_at,status,source,entered_by) "
              "VALUES(?,?,?,?,?,?,'published','correction',?) ON CONFLICT(user_id,course_id,component) DO UPDATE SET score=excluded.score, "
              "updated_at=excluded.updated_at, status='published', source='correction', entered_by=excluded.entered_by",
              (uid, course_id, component, score, maximum, at, by))


def changes(c, course_id: int) -> list[dict]:
    return rows(c, "SELECT g.*, s.full_name student, b.full_name changed_by_name FROM grade_changes g JOIN users s ON s.id=g.user_id "
                   "LEFT JOIN users b ON b.id=g.changed_by WHERE g.course_id=? ORDER BY g.changed_at DESC, g.id DESC LIMIT 500", (course_id,))


def units_of(c, course_id: int, teacher_id: int | None = None) -> list[dict]:
    extra, args = ("AND COALESCE(u.teacher_id, co.teacher_id)=?", (course_id, teacher_id)) if teacher_id else ("", (course_id,))
    return rows(c, "SELECT u.id, u.subgroup, u.kind FROM teaching_units u JOIN courses co ON co.id=u.course_id "
                   f"WHERE u.course_id=? AND u.active=1 {extra}", args)  # nosec B608 (constant SQL)


def term(c, term_id: int | None):
    return row(c, "SELECT * FROM academic_terms WHERE id=?", (term_id,)) if term_id else None


def upsert_final(c, v: dict):
    c.execute("INSERT INTO final_grades(user_id,course_id,term_id,term_name,term_name_en,term_start,course_code,course_name,course_name_en,"
              "credits,score,letter,passed,source,published_at) VALUES(:user_id,:course_id,:term_id,:term_name,:term_name_en,:term_start,"
              ":course_code,:course_name,:course_name_en,:credits,:score,:letter,:passed,'zeka',:published_at) "
              "ON CONFLICT(user_id, course_id) WHERE course_id IS NOT NULL DO UPDATE SET score=excluded.score, letter=excluded.letter, "
              "passed=excluded.passed, credits=excluded.credits, published_at=excluded.published_at", v)


def graded(c, cids: list[int]) -> set[int]:
    """Of these courses, those with a score entered (a draft one too)."""
    out: set[int] = set()
    for k in range(0, len(cids), 500):
        part = cids[k:k + 500]
        out |= {r["course_id"] for r in rows(c, f"SELECT DISTINCT course_id FROM grades WHERE course_id IN ({','.join('?' * len(part))}) "  # nosec B608
                                                f"AND score IS NOT NULL", tuple(part))}
    return out


def courses_with_published(c) -> list[int]:
    return [r["course_id"] for r in rows(c, "SELECT DISTINCT course_id FROM grades WHERE status='published' AND course_id IS NOT NULL")]


def drop_final(c, uid: int, course_id: int):
    c.execute("DELETE FROM final_grades WHERE user_id=? AND course_id=? AND source='zeka'", (uid, course_id))


def finals_of(c, uid: int) -> list[dict]:
    return rows(c, "SELECT * FROM final_grades WHERE user_id=? ORDER BY COALESCE(term_start, ''), id", (uid,))


FAILED = "FROM final_grades f JOIN users u ON u.id=f.user_id LEFT JOIN study_groups g ON g.id=u.group_id WHERE f.passed=0 AND u.status='active'"


def failed_finals(c, scope: str = "1=1", args: tuple = (), limit: int = -1, offset: int = 0) -> list[dict]:
    """``scope``: a condition on ``f.user_id`` (a dean's office's faculties, ``common.scope_sql``), applied before the limit."""
    return rows(c, f"SELECT f.*, u.full_name, u.student_no, g.name grp {FAILED} AND {scope} ORDER BY u.full_name, f.term_start, f.id "  # nosec B608
                   "LIMIT ? OFFSET ?", (*args, limit, offset))


def count_failed(c, scope: str = "1=1", args: tuple = ()) -> int:
    return row(c, f"SELECT COUNT(*) n {FAILED} AND {scope}", args)["n"]  # nosec B608


def first_term_start(c) -> str | None:
    r = row(c, "SELECT MIN(teaching_start) d FROM academic_terms")
    return r["d"] if r else None


def student(c, uid: int):
    return row(c, "SELECT id, role, status, admission_year, history_reconciled_at, full_name FROM users WHERE id=?", (uid,))


def set_reconciled(c, uid: int, at: str):
    c.execute("UPDATE users SET history_reconciled_at=? WHERE id=?", (at, uid))


# ---------------------------------------------------------------- exam scores (Task 30)
def put_exam_grade(c, uid: int, course_id: int, component: str, score: float, maximum: float, by: int, at: str, exam_id: int, attempt_no: int,
                   source: str = "exam"):
    """The exam component's score as released (published at once), naming the exam and its attempt number."""
    c.execute("INSERT INTO grades(user_id,course_id,component,score,max,updated_at,status,source,entered_by,exam_id,attempt_no) "
              "VALUES(?,?,?,?,?,?,'published',?,?,?,?) ON CONFLICT(user_id,course_id,component) DO UPDATE SET score=excluded.score, "
              "max=excluded.max, updated_at=excluded.updated_at, status='published', source=excluded.source, entered_by=excluded.entered_by, "
              "exam_id=excluded.exam_id, attempt_no=excluded.attempt_no", (uid, course_id, component, score, maximum, at, source, by, exam_id, attempt_no))


def begin(c):
    """Take the write lock before a statement's or a correction's state is read and changed (as exam/repo.lock): the read
    and the write of a transition see the same state in every worker."""
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")


def changes_since(c, uid: int, course_id: int, since: str) -> int:
    return row(c, "SELECT COUNT(*) n FROM grade_changes WHERE user_id=? AND course_id=? AND changed_at>=?", (uid, course_id, since))["n"]


def bump_notice(c, uid: int, kind: str, link: str, since: str, body) -> bool:
    """Rewrite the body of the student's notice of this kind and link from the last hour (its count); False when none."""
    return c.execute("UPDATE notifications SET body=? WHERE id=(SELECT id FROM notifications WHERE user_id=? AND kind=? AND link=? "
                     "AND created_at>=? ORDER BY id DESC LIMIT 1)",
                     (json.dumps(body, ensure_ascii=False), uid, kind, link, since)).rowcount == 1


def finals_for(c, course_id: int, uids) -> dict[int, dict]:
    """The course's final grades of these students, before a refresh compares them."""
    uids = list(uids)
    out: dict[int, dict] = {}
    for i in range(0, len(uids), 500):
        part = uids[i:i + 500]
        out |= {r["user_id"]: r for r in rows(c, f"SELECT user_id, score, letter, passed FROM final_grades WHERE course_id=? "  # nosec B608
                                                 f"AND user_id IN ({','.join('?' * len(part))})", (course_id, *part))}
    return out


def final_row(c, rid: int):
    return row(c, "SELECT * FROM final_grades WHERE id=?", (rid,))


def mark_of(c, lesson_id: int, uid: int):
    return row(c, "SELECT status, source FROM attendance WHERE lesson_id=? AND user_id=?", (lesson_id, uid))


# ---------------------------------------------------------------- records of the old system, written here only (Task 49)
def import_grade(c, v: dict, status: str, by: int | None, reason: str, as_of: str | None, at: str) -> int:
    """An imported score (Task 21): inserted, or the cell changed in place (a teacher's draft keeps its status)."""
    return c.execute("INSERT INTO grades(user_id,course_id,component,score,max,updated_at,status,source,entered_by,reason,as_of) "
                     "VALUES(?,?,?,?,?,?,?,'legacy',?,?,?) ON CONFLICT(user_id,course_id,component) DO UPDATE SET score=excluded.score, "
                     "max=excluded.max, updated_at=excluded.updated_at, status=excluded.status, source='legacy', "
                     "entered_by=excluded.entered_by, reason=excluded.reason, as_of=excluded.as_of RETURNING rowid",
                     (v["user_id"], v["course_id"], v["component"], v["score"], v["max"], at, status, by, reason, as_of)).fetchone()[0]


def put_opening(c, rid: int | None, v: dict, at: str) -> int:
    """An imported opening balance: inserted, or its row changed."""
    cols = ("student_id", "course_id", "term_id", "held_hours", "unexcused_hours", "excused_hours", "as_of")
    if rid is None:
        return c.execute(f"INSERT INTO attendance_opening({', '.join(cols)}, created_at, updated_at) "  # nosec B608 - constants
                         f"VALUES({', '.join('?' * len(cols))}, ?, ?)", (*(v[k] for k in cols), at, at)).lastrowid
    c.execute(f"UPDATE attendance_opening SET {', '.join(f'{k}=?' for k in cols)}, updated_at=? WHERE id=?",  # nosec B608 - constants
              (*(v[k] for k in cols), at, rid))
    return rid


def opening_row(c, rid: int):
    return row(c, "SELECT * FROM attendance_opening WHERE id=?", (rid,))


# ---------------------------------------------------------------- the grade ledger (Task 49, I-02)
EVENT_COLS = ("seq", "at", "kind", "actor_id", "actor_role", "session", "request_id", "course_id", "user_id", "component", "lesson_id",
              "old", "new", "reason", "ref", "kid", "prev")


def events_after(c, after: int, limit: int) -> list[dict]:
    """The ledger's events after a seq, in order: their seq and course only (Task 54: the planner's changed courses)."""
    return rows(c, "SELECT seq, course_id FROM grade_events WHERE seq > ? ORDER BY seq LIMIT ?", (after, limit))


def courses_with_events_after(c, seq: int, cids: list[int]) -> set[int]:
    """Which of these courses have a ledger event after a seq: one step of ``idx_grade_events_course`` a course."""
    return {r["cid"] for r in rows(c, "SELECT j.value AS cid FROM json_each(?) j WHERE EXISTS "
                                      "(SELECT 1 FROM grade_events g WHERE g.course_id = j.value AND g.seq > ?)", (json.dumps(cids), seq))}


def event_head(c):
    return row(c, "SELECT seq, mac FROM grade_events ORDER BY seq DESC LIMIT 1")


def add_events(c, items: list[dict]):
    c.executemany(f"INSERT INTO grade_events({', '.join(EVENT_COLS)}, mac) VALUES({', '.join('?' * len(EVENT_COLS))}, ?)",  # nosec B608
                  [(*(x[k] for k in EVENT_COLS), x["mac"]) for x in items])


def roots_count(c) -> int:
    return row(c, "SELECT COUNT(*) n FROM integrity_roots")["n"]


# what the genesis counts and hashes, and each table's order: the state the ledger starts from (SA-06)
STATE = {"grades": ("user_id, course_id, component, score, max, status, source, exam_id, attempt_no", "user_id, course_id, component"),
         "final_grades": ("id, user_id, course_id, course_code, term_name, score, letter, passed, source", "id"),
         "attendance": ("lesson_id, user_id, status, source, request_id", "lesson_id, user_id"),
         "attendance_opening": ("id, student_id, course_id, term_id, held_hours, unexcused_hours, excused_hours, as_of", "id"),
         "grade_changes": ("id, user_id, course_id, component, old_score, new_score, changed_by, reason, changed_at", "id")}


def state_rows(c, table: str):
    """Every row of one ledger table, in its key's order, streamed (the university's attendance is millions of rows)."""
    cols, order = STATE[table]
    return c.execute(f"SELECT {cols} FROM {table} ORDER BY {order}")  # nosec B608 - constants


def state_text(c, table: str):
    """Every row of one ledger table as one text (SQLite's own ``quote()`` of each column, joined by "|"), in its key's
    order: the genesis hashes them without a Python round trip per value."""
    cols, order = STATE[table]
    text = "||'|'||".join(f"quote({x.strip()})" for x in cols.split(","))
    return c.execute(f"SELECT {text} FROM {table} ORDER BY {order}")  # nosec B608 - constants


def works(c):
    """MRG-SEC-1: every classwork score and return there is before the ledger starts (a database upgraded from before
    either program), with its course and component: the baseline's one ``work`` event per work."""
    return c.execute("SELECT s.id, s.student_id, a.course_id, a.component, s.score, s.returned_at FROM submissions s "
                     "JOIN assignments a ON a.id = s.assignment_id WHERE s.score IS NOT NULL OR s.returned_at IS NOT NULL ORDER BY s.id")


def lesson_marks(c):
    """(lesson_id, course_id, user_id, status) of every mark, by lesson: the baseline's one event per lesson."""
    return c.execute("SELECT a.lesson_id, l.course_id, a.user_id, a.status FROM attendance a LEFT JOIN lessons l ON l.id=a.lesson_id "
                     "ORDER BY a.lesson_id, a.user_id")


# ---------------------------------------------------------------- grade statements and their locks (Task 49, I-11, I-12)
STATEMENT = ("SELECT s.*, co.code course_code, co.name course_name, co.teacher_id course_teacher, co.department_id, "
             "g.name group_name, COALESCE(g.faculty_id, d.faculty_id) faculty_id, t.exam_end, t.closed_at term_closed_at "
             "FROM grade_statements s JOIN courses co ON co.id=s.course_id LEFT JOIN study_groups g ON g.id=s.group_id "
             "LEFT JOIN departments d ON d.id=co.department_id LEFT JOIN academic_terms t ON t.id=s.term_id")


def statements_of(c, course_id: int) -> list[dict]:
    return rows(c, "SELECT * FROM grade_statements WHERE course_id=? ORDER BY group_id, attempt_no", (course_id,))


def statement(c, sid: int):
    return row(c, f"{STATEMENT} WHERE s.id=?", (sid,))  # nosec B608 - constant


def statement_at(c, course_id: int, group_id: int, attempt_no: int):
    return row(c, "SELECT * FROM grade_statements WHERE course_id=? AND group_id=? AND attempt_no=?", (course_id, group_id, attempt_no))


def add_statement(c, v: dict) -> int:
    return c.execute("INSERT INTO grade_statements(course_id, group_id, attempt_no, term_id, status, exam_component, created_by, created_at) "
                     "VALUES(:course_id, :group_id, :attempt_no, :term_id, :status, :exam_component, :created_by, :created_at)", v).lastrowid


STATEMENT_COLS = ("status", "absent", "submitted_by", "submitted_at", "returned_by", "returned_at", "returned_note", "closed_by", "closed_at",
                  "document_id")


def set_statement(c, sid: int, expect: str | None = None, **values) -> bool:
    """Change a statement's state; with ``expect``, only while its status is that one (False when it no longer is)."""
    if not values or set(values) - set(STATEMENT_COLS):
        raise ValueError("unknown statement column")
    sets = ", ".join(f"{k}=?" for k in values)
    cond, args = (" AND status=?", (expect,)) if expect else ("", ())
    return c.execute(f"UPDATE grade_statements SET {sets} WHERE id=?{cond}", (*values.values(), sid, *args)).rowcount == 1  # nosec B608


def later_members(c, course_id: int) -> list[dict]:
    """(user_id, statement_id, status, attempt_no, exam_component) of every student named on a later sheet of the course."""
    return rows(c, "SELECT m.user_id, s.id statement_id, s.status, s.attempt_no, s.exam_component FROM grade_statement_students m "
                   "JOIN grade_statements s ON s.id=m.statement_id WHERE s.course_id=? ORDER BY s.attempt_no", (course_id,))


def statement_students(c, sid: int) -> list[int]:
    return [r["user_id"] for r in rows(c, "SELECT user_id FROM grade_statement_students WHERE statement_id=? ORDER BY user_id", (sid,))]


def add_members(c, sid: int, uids: list[int]):
    c.executemany("INSERT INTO grade_statement_students(statement_id, user_id) VALUES(?,?)", [(sid, u) for u in uids])


def locks_of(c, course_id: int) -> dict[tuple[int, str], int]:
    """{(student, component): the statement that locked it} of the course."""
    return {(r["user_id"], r["component"]): r["statement_id"]
            for r in rows(c, "SELECT user_id, component, statement_id FROM grade_locks WHERE course_id=?", (course_id,))}


def locked(c, user_id: int, course_id: int, component: str) -> int | None:
    r = row(c, "SELECT statement_id FROM grade_locks WHERE user_id=? AND course_id=? AND component=?", (user_id, course_id, component))
    return r["statement_id"] if r else None


def lock(c, items: list[tuple[int, int, str, int]], at: str):
    """Lock (student, course, component) for a statement; one already locked keeps the statement that locked it."""
    c.executemany("INSERT INTO grade_locks(user_id, course_id, component, statement_id, locked_at) VALUES(?,?,?,?,?) "
                  "ON CONFLICT(user_id, course_id, component) DO NOTHING", [(*x, at) for x in items])


def unlock(c, user_id: int, course_id: int, components: list[str]) -> int:
    marks = ",".join("?" * len(components))
    return c.execute(f"DELETE FROM grade_locks WHERE user_id=? AND course_id=? AND component IN ({marks})",  # nosec B608 - placeholders
                     (user_id, course_id, *components)).rowcount


def locked_attendance_courses(c, user_id: int) -> set[int]:
    return {r["course_id"] for r in rows(c, "SELECT course_id FROM grade_locks WHERE user_id=? AND component='attendance'", (user_id,))}


def add_rows(c, items: list[dict]):
    c.executemany("INSERT INTO grade_statement_rows(statement_id, user_id, rev, group_id, cells, attendance, semester, exam, total, letter, passed, "
                  "result, ref, at) VALUES(:statement_id, :user_id, :rev, :group_id, :cells, :attendance, :semester, :exam, :total, :letter, "
                  ":passed, :result, :ref, :at)", items)


def statement_rows(c, sid: int) -> list[dict]:
    """The statement's rows, each student's latest revision, with the student's name and number."""
    return rows(c, "SELECT r.*, u.full_name, u.student_no FROM grade_statement_rows r JOIN users u ON u.id=r.user_id "
                   "WHERE r.statement_id=? AND r.rev=(SELECT MAX(x.rev) FROM grade_statement_rows x WHERE x.statement_id=r.statement_id "
                   "AND x.user_id=r.user_id) ORDER BY u.full_name, u.id", (sid,))


LATEST_ROW = "r.rev=(SELECT MAX(x.rev) FROM grade_statement_rows x WHERE x.statement_id=r.statement_id AND x.user_id=r.user_id)"


def frozen_attendance(c, course_id: int, uid: int | None = None) -> dict[int, float | None]:
    """{student: the attendance points frozen on the closed statement that locks their attendance} (Task 49 review, INT-R4)."""
    extra, args = ("AND l.user_id=?", (course_id, uid)) if uid else ("", (course_id,))
    return {r["user_id"]: r["attendance"] for r in rows(
        c, "SELECT l.user_id, r.attendance FROM grade_locks l JOIN grade_statement_rows r ON r.statement_id=l.statement_id AND r.user_id=l.user_id "
           f"WHERE l.course_id=? AND l.component='attendance' {extra} AND {LATEST_ROW}", args)}  # nosec B608 - constants


def frozen_exams(c, course_id: int, uid: int | None = None) -> dict[int, float]:
    """{student: the exam points of their latest closed statement row that has one} (by attempt): the result in force while a
    retake gives none (Task 49 review, INT-R1)."""
    extra, args = ("AND r.user_id=?", (course_id, uid)) if uid else ("", (course_id,))
    out: dict[int, float] = {}
    for r in rows(c, "SELECT r.user_id, r.exam FROM grade_statements s JOIN grade_statement_rows r ON r.statement_id=s.id "
                     f"WHERE s.course_id=? AND s.status='closed' AND r.exam IS NOT NULL {extra} AND {LATEST_ROW} "  # nosec B608 - constants
                     "ORDER BY s.attempt_no, s.id", args):
        out[r["user_id"]] = r["exam"]
    return out


def statements_with_row(c, course_id: int, uid: int) -> list[dict]:
    """The closed statements of the course that hold a row of the student, by attempt."""
    return rows(c, f"{STATEMENT} WHERE s.course_id=? AND s.status='closed' AND EXISTS (SELECT 1 FROM grade_statement_rows r "  # nosec B608
                   "WHERE r.statement_id=s.id AND r.user_id=?) ORDER BY s.attempt_no, s.id", (course_id, uid))


def latest_row(c, sid: int, uid: int):
    return row(c, f"SELECT r.* FROM grade_statement_rows r WHERE r.statement_id=? AND r.user_id=? AND {LATEST_ROW}", (sid, uid))  # nosec B608


def transcripts_in_force(c, uid: int) -> list[dict]:
    """The student's transcripts that are valid and not replaced (kind ``request`` of the transcript type, Task 45)."""
    return rows(c, "SELECT * FROM documents WHERE holder_id=? AND kind='request' AND status='valid' AND superseded_doc IS NULL "
                   "AND json_extract(data, '$.type')='transcript' ORDER BY id", (uid,))


def request_prefix(c, code: str) -> str | None:
    r = row(c, "SELECT prefix FROM request_types WHERE code=?", (code,))
    return r["prefix"] if r else None


def office_students(c, uid: int, course_id: int) -> set[int]:
    """The course's students a dean's office serves: its faculties' groups (the enrolment's group, else the account's); a
    student with no group by the course's department's faculty, as the statements (SA-14)."""
    return {r["user_id"] for r in rows(
        c, "SELECT e.user_id FROM enrollments e JOIN users u ON u.id=e.user_id JOIN courses co ON co.id=e.course_id "
           "LEFT JOIN study_groups g ON g.id=COALESCE(e.group_id, u.group_id) LEFT JOIN departments d ON d.id=co.department_id "
           f"WHERE e.course_id=? AND {OFFICE}", (course_id, uid))}  # nosec B608 - constant


def has_closed_statement(c, course_id: int) -> bool:
    return row(c, "SELECT 1 FROM grade_statements WHERE course_id=? AND status='closed' LIMIT 1", (course_id,)) is not None


def course_faculty(c, course_id: int) -> int | None:
    r = row(c, "SELECT d.faculty_id FROM courses co JOIN departments d ON d.id=co.department_id WHERE co.id=?", (course_id,))
    return r["faculty_id"] if r else None


def office_covers_faculty(c, uid: int, faculty_id: int | None) -> bool:
    return faculty_id is not None and row(c, "SELECT 1 FROM role_grants WHERE user_id=? AND role='office' AND scope_type='faculty' "
                                             "AND scope_id=? LIMIT 1", (uid, faculty_id)) is not None


def office_faculties(c, uid: int) -> list[int]:
    return [r["scope_id"] for r in rows(c, "SELECT scope_id FROM role_grants WHERE user_id=? AND role='office' AND scope_type='faculty'", (uid,))]


def office_users(c, faculty_id: int | None) -> list[int]:
    return [r["id"] for r in rows(c, "SELECT DISTINCT u.id FROM role_grants g JOIN users u ON u.id=g.user_id WHERE g.role='office' "
                                     "AND g.scope_type='faculty' AND g.scope_id=? AND u.status='active'", (faculty_id,))] if faculty_id else []


def university_office(c, uid: int) -> bool:
    """The academic office of the whole university: its primary role, or a grant without a scope."""
    return row(c, "SELECT 1 FROM users WHERE id=? AND role='academic_office' AND status='active' UNION ALL SELECT 1 FROM role_grants "
                  "WHERE user_id=? AND role='academic_office' AND scope_type IS NULL LIMIT 1", (uid, uid)) is not None


def university_offices(c) -> list[int]:
    return [r["id"] for r in rows(c, "SELECT id FROM users WHERE role='academic_office' AND status='active' UNION SELECT u.id FROM role_grants g "
                                     "JOIN users u ON u.id=g.user_id WHERE g.role='academic_office' AND g.scope_type IS NULL "
                                     "AND u.status='active' ORDER BY 1")]


# the course x group pairs of a term (the active students' enrolments, a group 0 for those with none, SA-14), each with its
# first-attempt statement, and the later sheets: the statements page (E3), filtered by who reads it, a page at a time
PAIRS = ("WITH p AS (SELECT e.course_id, COALESCE(e.group_id, u.group_id, 0) gid, COUNT(*) students FROM courses co "
         "JOIN enrollments e ON e.course_id=co.id JOIN users u ON u.id=e.user_id AND u.role='student' AND u.status='active' "
         "WHERE co.term_id=? GROUP BY e.course_id, gid), "
         "x AS (SELECT p.course_id, p.gid group_id, 1 attempt_no, p.students, s.id, s.status FROM p LEFT JOIN grade_statements s "
         "ON s.course_id=p.course_id AND s.group_id=p.gid AND s.attempt_no=1 UNION ALL "
         "SELECT s.course_id, s.group_id, s.attempt_no, (SELECT COUNT(*) FROM grade_statement_students m WHERE m.statement_id=s.id), s.id, s.status "
         "FROM grade_statements s WHERE s.term_id=? AND s.attempt_no>1) "
         "SELECT x.course_id, x.group_id, x.attempt_no, x.students, x.id, COALESCE(x.status, 'open') status, co.code course_code, "
         "co.name course_name, g.name group_name, COALESCE(g.faculty_id, d.faculty_id) faculty_id, s.submitted_at, s.closed_at, "
         "s.returned_note, s.document_id, doc.reg_no FROM x JOIN courses co ON co.id=x.course_id LEFT JOIN study_groups g ON g.id=x.group_id "
         "LEFT JOIN departments d ON d.id=co.department_id LEFT JOIN grade_statements s ON s.id=x.id LEFT JOIN documents doc ON doc.id=s.document_id")
TEACHES = "x.course_id IN (SELECT id FROM courses WHERE teacher_id=? UNION SELECT course_id FROM teaching_units WHERE teacher_id=? AND active=1)"
# a department head's courses, each grant by its own index (SA-32): a grant of the department, of the faculty or of the
# course; with no grant at all, the person's own department (as ``dept_head_covers``). Five times the user's id.
HEADS = ("x.course_id IN (SELECT co2.id FROM role_grants g2 JOIN courses co2 ON co2.department_id=g2.scope_id WHERE g2.user_id=? "
         "AND g2.role='dept_head' AND g2.scope_type='department' UNION SELECT co2.id FROM role_grants g2 JOIN departments d2 "
         "ON d2.faculty_id=g2.scope_id JOIN courses co2 ON co2.department_id=d2.id WHERE g2.user_id=? AND g2.role='dept_head' "
         "AND g2.scope_type='faculty' UNION SELECT g2.scope_id FROM role_grants g2 WHERE g2.user_id=? AND g2.role='dept_head' "
         "AND g2.scope_type='course' UNION SELECT co2.id FROM users u2 JOIN courses co2 ON co2.department_id=u2.department_id "
         "WHERE u2.id=? AND NOT EXISTS (SELECT 1 FROM role_grants g3 WHERE g3.user_id=? AND g3.role='dept_head'))")
OFFICE = "COALESCE(g.faculty_id, d.faculty_id) IN (SELECT scope_id FROM role_grants WHERE user_id=? AND role='office' AND scope_type='faculty')"


def pairs(c, term_id: int, scope: str, scope_args: tuple, status: str | None, limit: int, offset: int) -> tuple[list[dict], int]:
    where, args = [scope], [*scope_args]
    if status:
        where.append("COALESCE(x.status, 'open')=?")
        args.append(status)
    cond = " AND ".join(where)
    items = rows(c, f"{PAIRS} WHERE {cond} ORDER BY co.code, g.name, x.group_id, x.attempt_no LIMIT ? OFFSET ?",  # nosec B608 - constants
                 (term_id, term_id, *args, limit, offset))
    total = row(c, f"SELECT COUNT(*) n FROM ({PAIRS} WHERE {cond})", (term_id, term_id, *args))["n"]  # nosec B608 - constants
    return items, total


def term_pairs_open(c, term_id: int) -> list[dict]:
    """The course x group pairs and later sheets of a term that are not closed (closing the term waits for them)."""
    return rows(c, f"{PAIRS} WHERE COALESCE(x.status, 'open')<>'closed' ORDER BY co.code, g.name, x.attempt_no LIMIT 200",  # nosec B608
                (term_id, term_id))


def unlocked_finals(c, term_id: int) -> int:
    """The active enrolments of the term's courses whose final grade no closed statement locks."""
    return row(c, "SELECT COUNT(*) n FROM courses co JOIN enrollments e ON e.course_id=co.id JOIN users u ON u.id=e.user_id "
                  "AND u.role='student' AND u.status='active' WHERE co.term_id=? AND NOT EXISTS (SELECT 1 FROM grade_locks k "
                  "WHERE k.user_id=e.user_id AND k.course_id=co.id AND k.component='final')", (term_id,))["n"]


def overdue_by_faculty(c, term_id: int) -> dict[int, int]:
    """{faculty: course x group pairs not closed} of a term, for the reminders (dean's offices, then the academic office)."""
    out: dict[int, int] = {}
    for r in rows(c, f"{PAIRS} WHERE COALESCE(x.status, 'open')<>'closed'", (term_id, term_id)):  # nosec B608 - constant
        out[r["faculty_id"] or 0] = out.get(r["faculty_id"] or 0, 0) + 1
    return out


def terms_ended(c, before: str) -> list[dict]:
    return rows(c, "SELECT * FROM academic_terms WHERE exam_end<? AND closed_at IS NULL ORDER BY exam_end", (before,))


def close_term(c, term_id: int, by: int, at: str) -> bool:
    return c.execute("UPDATE academic_terms SET closed_at=?, closed_by=? WHERE id=? AND closed_at IS NULL", (at, by, term_id)).rowcount == 1


def lesson_term_closed(c, lesson_id: int) -> bool:
    return row(c, "SELECT 1 FROM lessons l JOIN courses co ON co.id=l.course_id JOIN academic_terms t ON t.id=co.term_id "
                  "WHERE l.id=? AND t.closed_at IS NOT NULL", (lesson_id,)) is not None


# ---------------------------------------------------------------- the academic office's orders (Task 49, I-14)
def add_order(c, v: dict) -> int:
    return c.execute("INSERT INTO academic_orders(order_no, order_date, kind, subject, file_id, file_sha256, entered_by, entered_at) "
                     "VALUES(:order_no, :order_date, :kind, :subject, :file_id, :file_sha256, :entered_by, :entered_at)", v).lastrowid


def order(c, oid: int):
    return row(c, "SELECT o.*, u.full_name entered_by_name FROM academic_orders o LEFT JOIN users u ON u.id=o.entered_by WHERE o.id=?", (oid,))


def order_by_number(c, order_no: str, order_date: str):
    return row(c, "SELECT * FROM academic_orders WHERE order_no=? AND order_date=?", (order_no, order_date))


def orders(c, limit: int, offset: int) -> tuple[list[dict], int]:
    items = rows(c, "SELECT o.*, u.full_name entered_by_name, (SELECT COUNT(*) FROM grade_corrections k WHERE k.order_id=o.id) used "
                    "FROM academic_orders o LEFT JOIN users u ON u.id=o.entered_by ORDER BY o.order_date DESC, o.id DESC LIMIT ? OFFSET ?",
                 (limit, offset))
    return items, row(c, "SELECT COUNT(*) n FROM academic_orders")["n"]


def order_uses(c, oid: int) -> int:
    return row(c, "SELECT COUNT(*) n FROM grade_corrections WHERE order_id=?", (oid,))["n"]


def file_row(c, fid: int):
    return row(c, "SELECT * FROM files WHERE id=?", (fid,))


# ---------------------------------------------------------------- corrections of a closed statement (Task 49, I-14)
CORRECTION = ("SELECT k.*, s.course_id, s.group_id, s.attempt_no, co.code course_code, co.name course_name, co.teacher_id course_teacher, "
              "co.department_id, COALESCE(g.faculty_id, d.faculty_id) faculty_id, u.full_name student, u.student_no, "
              "o.order_no, o.order_date, o.entered_by order_entered_by, rb.full_name requested_by_name, ob.full_name office_by_name, "
              "ab.full_name applied_by_name FROM grade_corrections k JOIN grade_statements s ON s.id=k.statement_id "
              "JOIN courses co ON co.id=s.course_id LEFT JOIN study_groups g ON g.id=s.group_id LEFT JOIN departments d ON d.id=co.department_id "
              "JOIN users u ON u.id=k.user_id JOIN academic_orders o ON o.id=k.order_id LEFT JOIN users rb ON rb.id=k.requested_by "
              "LEFT JOIN users ob ON ob.id=k.office_by LEFT JOIN users ab ON ab.id=k.applied_by")


def add_correction(c, v: dict) -> int:
    return c.execute("INSERT INTO grade_corrections(statement_id, user_id, component, old, new, reason, order_id, appeal_id, status, "
                     "requested_by, requested_at, expires_at) VALUES(:statement_id, :user_id, :component, :old, :new, :reason, :order_id, "
                     ":appeal_id, 'requested', :requested_by, :requested_at, :expires_at)", v).lastrowid


def correction(c, kid: int):
    return row(c, f"{CORRECTION} WHERE k.id=?", (kid,))  # nosec B608 - constant


CORRECTION_COLS = ("status", "office_by", "office_at", "applied_by", "applied_at", "rejected_by", "rejected_at", "note", "document_id")


def move_correction(c, kid: int, expect: tuple[str, ...], **values) -> bool:
    """A correction's next state, only from one of the ``expect`` states (SA-16: one of two parallel approvals wins)."""
    if set(values) - set(CORRECTION_COLS):
        raise ValueError("unknown correction column")
    sets = ", ".join(f"{k}=?" for k in values)
    marks = ",".join("?" * len(expect))
    return c.execute(f"UPDATE grade_corrections SET {sets} WHERE id=? AND status IN ({marks})",  # nosec B608 - constants
                     (*values.values(), kid, *expect)).rowcount == 1


def open_correction(c, statement_id: int, user_id: int, component: str) -> bool:
    return row(c, "SELECT 1 FROM grade_corrections WHERE statement_id=? AND user_id=? AND component=? AND status IN ('requested','office_ok') "
                  "LIMIT 1", (statement_id, user_id, component)) is not None


def corrections(c, scope: str, scope_args: tuple, status: str | None, limit: int, offset: int) -> tuple[list[dict], int]:
    where, args = [scope], [*scope_args]
    if status:
        where.append("k.status=?")
        args.append(status)
    cond = " AND ".join(where)
    items = rows(c, f"{CORRECTION} WHERE {cond} ORDER BY k.id DESC LIMIT ? OFFSET ?", (*args, limit, offset))  # nosec B608
    n = row(c, "SELECT COUNT(*) n FROM grade_corrections k JOIN grade_statements s ON s.id=k.statement_id JOIN courses co ON co.id=s.course_id "  # nosec B608
               f"LEFT JOIN study_groups g ON g.id=s.group_id LEFT JOIN departments d ON d.id=co.department_id WHERE {cond}", tuple(args))["n"]
    return items, n


# who lists which corrections (SA-18: filtered in SQL before the page): the dean's office its faculties', the teachers
# their requests and their courses', the academic office, leadership and the administrator every one
CORRECTION_SCOPES = {
    "all": "1=1", "none": "0=1",
    "office": "COALESCE(g.faculty_id, d.faculty_id) IN (SELECT scope_id FROM role_grants WHERE user_id=? AND role='office' AND scope_type='faculty')",
    # a teacher: its own requests and the corrections of the courses it heads (a seminar teacher never sees another
    # group's student: Task 49, S1)
    "teacher": "(k.requested_by=? OR co.teacher_id=?)",
}


def order_party(c, oid: int, uid: int) -> bool:
    """Whether the person requested, approved or applied a correction made on this order (SA-17)."""
    return row(c, "SELECT 1 FROM grade_corrections WHERE order_id=? AND ? IN (requested_by, office_by, applied_by) LIMIT 1",
               (oid, uid)) is not None


def expired_corrections(c, at: str) -> list[dict]:
    return rows(c, "SELECT id, requested_by, user_id FROM grade_corrections WHERE status IN ('requested','office_ok') AND expires_at<?", (at,))


def appeal_used(c, appeal_id: int) -> bool:
    return row(c, "SELECT 1 FROM grade_corrections WHERE appeal_id=? AND status NOT IN ('rejected','cancelled','expired','stale') LIMIT 1",
               (appeal_id,)) is not None


def appeal(c, rid: int, sid: int):
    return row(c, "SELECT id, status FROM requests WHERE id=? AND student_id=? AND type_code='grade_appeal'", (rid, sid))


def supersede(c, old_id: int, new_id: int, at: str):
    if row(c, "SELECT 1 FROM documents WHERE id=? AND superseded_doc IS NULL", (old_id,)):
        amend_document(c, old_id, superseded_doc=new_id, superseded_at=at)


# ---------------------------------------------------------------- grading snapshots and proposals (Task 49, I-15)
def snapshot(c, term_id: int, course_id: int):
    return row(c, "SELECT * FROM grading_snapshots WHERE term_id=? AND course_id=?", (term_id, course_id))


def add_snapshot(c, term_id: int, course_id: int, scheme: str, sha: str, at: str, by: int | None) -> bool:
    return c.execute("INSERT INTO grading_snapshots(term_id, course_id, scheme, sha256, taken_at, taken_by) VALUES(?,?,?,?,?,?) "
                     "ON CONFLICT(term_id, course_id) DO NOTHING", (term_id, course_id, scheme, sha, at, by)).rowcount == 1


def replace_snapshot(c, term_id: int, course_id: int, scheme: str, sha: str, at: str, by: int | None):
    c.execute("UPDATE grading_snapshots SET scheme=?, sha256=?, taken_at=?, taken_by=? WHERE term_id=? AND course_id=? AND course_id<>0",
              (scheme, sha, at, by, term_id, course_id))


def terms(c) -> list[dict]:
    return rows(c, "SELECT t.*, EXISTS (SELECT 1 FROM grading_snapshots s WHERE s.term_id=t.id AND s.course_id=0) snapped, "
                   "EXISTS (SELECT 1 FROM courses co JOIN grades gr ON gr.course_id=co.id WHERE co.term_id=t.id AND gr.status='published') "
                   "published FROM academic_terms t ORDER BY t.teaching_start, t.id")


def term_published(c, term_id: int) -> bool:
    return row(c, "SELECT 1 FROM courses co JOIN grades g ON g.course_id=co.id WHERE co.term_id=? AND g.status='published' LIMIT 1",
               (term_id,)) is not None


def add_proposal(c, v: dict) -> int:
    return c.execute("INSERT INTO scheme_proposals(section, value, effective_term_id, status, proposed_by, proposed_at) "
                     "VALUES(:section, :value, :effective_term_id, 'pending', :proposed_by, :proposed_at)", v).lastrowid


def proposal(c, pid: int):
    return row(c, "SELECT p.*, u.full_name proposed_by_name, t.name term_name FROM scheme_proposals p LEFT JOIN users u ON u.id=p.proposed_by "
                  "LEFT JOIN academic_terms t ON t.id=p.effective_term_id WHERE p.id=?", (pid,))


def proposals(c, limit: int, offset: int) -> tuple[list[dict], int]:
    items = rows(c, "SELECT p.*, u.full_name proposed_by_name, d.full_name decided_by_name, t.name term_name FROM scheme_proposals p "
                    "LEFT JOIN users u ON u.id=p.proposed_by LEFT JOIN users d ON d.id=p.decided_by LEFT JOIN academic_terms t "
                    "ON t.id=p.effective_term_id ORDER BY p.status<>'pending', p.id DESC LIMIT ? OFFSET ?", (limit, offset))
    return items, row(c, "SELECT COUNT(*) n FROM scheme_proposals")["n"]


def decide_proposal(c, pid: int, status: str, by: int, at: str, note: str | None) -> bool:
    return c.execute("UPDATE scheme_proposals SET status=?, decided_by=?, decided_at=?, note=? WHERE id=? AND status='pending'",
                     (status, by, at, note, pid)).rowcount == 1
