"""SQL of the journal (tasks/todo.md, Task 20)."""
from __future__ import annotations

from ...legacy.store import row, rows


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
    changed = [x[0] for x in c.execute("UPDATE attendance SET status='excused', request_id=?, marked_by=?, marked_at=? WHERE user_id=? "
                                       f"AND status='absent' AND lesson_id IN ({marks}) RETURNING lesson_id",  # nosec B608 - placeholders only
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


def put_grade(c, uid: int, course_id: int, component: str, score: float | None, maximum: float, status: str, by: int, at: str):
    c.execute("INSERT INTO grades(user_id,course_id,component,score,max,updated_at,status,source,entered_by) VALUES(?,?,?,?,?,?,?,'zeka',?) "
              "ON CONFLICT(user_id,course_id,component) DO UPDATE SET score=excluded.score, max=excluded.max, updated_at=excluded.updated_at, "
              "status=excluded.status, entered_by=excluded.entered_by", (uid, course_id, component, score, maximum, at, status, by))


def publish(c, course_id: int, user_ids: list[int], at: str) -> list[dict]:
    """Publish the drafts of these students; the cells published (user_id, component, score, exam_id, attempt_no)."""
    out: list[dict] = []
    for i in range(0, len(user_ids), 500):
        part = user_ids[i:i + 500]
        marks = ",".join("?" * len(part))
        out += [dict(r) for r in c.execute(f"UPDATE grades SET status='published', updated_at=? WHERE course_id=? AND status='draft' "  # nosec B608
                                           f"AND user_id IN ({marks}) RETURNING user_id, component, score, exam_id, attempt_no",
                                           (at, course_id, *part)).fetchall()]
    return out


def add_change(c, uid: int, course_id: int, component: str, old, new, by: int | None, reason: str, at: str):
    c.execute("INSERT INTO grade_changes(user_id,course_id,component,old_score,new_score,changed_by,reason,changed_at) VALUES(?,?,?,?,?,?,?,?)",
              (uid, course_id, component, old, new, by, reason, at))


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


def exam_locked(c, course_id: int, uid: int) -> bool:
    """Whether the student's exam score sits on a statement the dean's office has closed."""
    return row(c, "SELECT 1 FROM grades g JOIN users u ON u.id=g.user_id JOIN exam_roster r ON r.exam_id=g.exam_id AND r.student_id=g.user_id "
                  "JOIN exam_statements s ON s.exam_id=g.exam_id AND s.group_id=COALESCE(r.group_id, u.group_id) "
                  "WHERE g.user_id=? AND g.course_id=? AND g.exam_id IS NOT NULL LIMIT 1", (uid, course_id)) is not None


def locked_students(c, course_id: int) -> set[int]:
    """The students of the course whose exam score sits on a statement the dean's office has closed (Task 30)."""
    return {r["user_id"] for r in rows(c, "SELECT g.user_id FROM grades g JOIN users u ON u.id=g.user_id JOIN exam_roster r ON r.exam_id=g.exam_id "
                                          "AND r.student_id=g.user_id JOIN exam_statements s ON s.exam_id=g.exam_id "
                                          "AND s.group_id=COALESCE(r.group_id, u.group_id) WHERE g.course_id=? AND g.exam_id IS NOT NULL",
                                       (course_id,))}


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


def lesson_marks(c):
    """(lesson_id, course_id, user_id, status) of every mark, by lesson: the baseline's one event per lesson."""
    return c.execute("SELECT a.lesson_id, l.course_id, a.user_id, a.status FROM attendance a LEFT JOIN lessons l ON l.id=a.lesson_id "
                     "ORDER BY a.lesson_id, a.user_id")
