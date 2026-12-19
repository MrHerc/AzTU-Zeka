"""SQL of classwork (Task 22; Task 50, classroom)."""
from __future__ import annotations

from ...legacy.store import row, rows


def lock(c):
    """Take the write lock before the state a write depends on is read (as the exam's repo.lock): two submissions of one
    student, or a submission and a grade, then see the same row in every worker."""
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")


# ---------------------------------------------------------------- who an assignment is for (final-plan §1.4)
def _audience(aid: str) -> str:
    """The one condition of an assignment's students on ``:day`` (enrollments e, users u): an active student account, an
    enrolment in force that day (begin_date <= day < end_date), the effective group (the enrolment's, else the student's
    own) and subgroup, and the assignment's targets (none: the whole course). ``aid`` is the SQL of the assignment's id;
    NULL gives the whole course. Lists, submissions, "My work", counts and reminders all read through it."""
    return ("u.status = 'active' AND u.role = 'student' AND (e.begin_date IS NULL OR e.begin_date <= :day) "
            "AND (e.end_date IS NULL OR e.end_date > :day) AND (NOT EXISTS (SELECT 1 FROM assignment_targets t "
            f"WHERE t.assignment_id = {aid}) OR EXISTS (SELECT 1 FROM assignment_targets t WHERE t.assignment_id = {aid} "
            "AND t.group_id = COALESCE(e.group_id, u.group_id) AND (t.subgroup IS NULL OR t.subgroup = e.subgroup)))")


STUDENT = ("u.id, u.full_name, u.student_no, COALESCE(e.group_id, u.group_id) AS group_id, e.subgroup, "
           "(SELECT name FROM study_groups WHERE id = COALESCE(e.group_id, u.group_id)) AS grp")


def audience(c, course_id: int, day: str, aid: int | None = None, student_id: int | None = None) -> list[dict]:
    """The students of the course (of the assignment ``aid``) on ``day``; one of them with ``student_id``."""
    extra = " AND u.id = :sid" if student_id else ""
    return rows(c, f"SELECT {STUDENT} FROM enrollments e JOIN users u ON u.id = e.user_id "  # nosec B608 (constant SQL)
                   f"WHERE e.course_id = :course AND {_audience(':aid')}{extra} ORDER BY u.full_name, u.id",
                {"course": course_id, "day": day, "aid": aid, "sid": student_id})


def enrolment(c, course_id: int, student_id: int):
    """The student's enrolment in the course whatever its dates (a teacher reads a submission of a student who left)."""
    return row(c, f"SELECT {STUDENT} FROM enrollments e JOIN users u ON u.id = e.user_id "  # nosec B608 (constant SQL)
                  "WHERE e.course_id = ? AND e.user_id = ? AND u.role = 'student'", (course_id, student_id))


def units_of(c, course_id: int, teacher_id: int) -> list[dict]:
    """The teacher's active units of the course; a unit without a teacher is the course teacher's (as the journal reads)."""
    return rows(c, "SELECT u.id, u.subgroup FROM teaching_units u JOIN courses co ON co.id = u.course_id "
                   "WHERE u.course_id = ? AND u.active = 1 AND COALESCE(u.teacher_id, co.teacher_id) = ?", (course_id, teacher_id))


def has_units(c, course_id: int) -> bool:
    return row(c, "SELECT 1 FROM teaching_units WHERE course_id = ? AND active = 1 LIMIT 1", (course_id,)) is not None


def course_groups(c, course_id: int) -> list[int]:
    return [r["g"] for r in rows(c, "SELECT DISTINCT COALESCE(e.group_id, u.group_id) AS g FROM enrollments e JOIN users u "
                                    "ON u.id = e.user_id WHERE e.course_id = ? AND COALESCE(e.group_id, u.group_id) IS NOT NULL "
                                    "ORDER BY g", (course_id,))]


def course(c, course_id: int):
    return row(c, "SELECT * FROM courses WHERE id = ?", (course_id,))


# ---------------------------------------------------------------- assignments
def insert(c, course_id: int, v: dict, by: int, at: str) -> int:
    return c.execute("INSERT INTO assignments(course_id,title,body,due_at,max_score,component,late_rule,created_by,created_at,updated_at,"
                     "published_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                     (course_id, v["title"], v["body"], v["due_at"], v["max_score"], v["component"], v["late_rule"], by, at, at, at)).lastrowid


def set_targets(c, aid: int, targets: list[tuple[int, int | None]]):
    c.executemany("INSERT OR IGNORE INTO assignment_targets(assignment_id, group_id, subgroup) VALUES(?,?,?)",
                  [(aid, g, s) for g, s in targets])


def targets(c, aid: int) -> list[dict]:
    return rows(c, "SELECT group_id, subgroup FROM assignment_targets WHERE assignment_id = ? ORDER BY group_id, subgroup", (aid,))


def assignment(c, aid: int):
    return row(c, "SELECT a.*, co.name AS course, co.code AS course_code FROM assignments a JOIN courses co ON co.id = a.course_id "
                  "WHERE a.id = ? AND a.active = 1", (aid,))


def of_course(c, course_id: int) -> list[dict]:
    return rows(c, "SELECT * FROM assignments WHERE course_id = ? AND active = 1 ORDER BY due_at, id", (course_id,))


def files_of_assignment(c, aid: int) -> list[dict]:
    return rows(c, "SELECT f.id, f.filename, f.size, f.scan FROM assignment_files x JOIN files f ON f.id = x.file_id "
                   "WHERE x.assignment_id = ? ORDER BY x.position", (aid,))


def extensions(c, aid: int, student_id: int | None = None) -> list[dict]:
    extra, args = (" AND (student_id = ? OR student_id IS NULL)", (aid, student_id)) if student_id else ("", (aid,))
    return rows(c, f"SELECT student_id, group_id, due_at FROM assignment_extensions WHERE assignment_id = ?{extra}", args)  # nosec B608


# ---------------------------------------------------------------- submissions and versions
SUBMISSION = ("SELECT s.*, a.course_id, a.title, a.max_score, a.component, a.due_at, a.late_rule, u.full_name AS student, "
              "u.student_no FROM submissions s JOIN assignments a ON a.id = s.assignment_id JOIN users u ON u.id = s.student_id ")


def submission(c, sid: int):
    return row(c, SUBMISSION + "WHERE s.id = ? AND a.active = 1", (sid,))


def submission_of(c, aid: int, uid: int):
    return row(c, SUBMISSION + "WHERE s.assignment_id = ? AND s.student_id = ?", (aid, uid))


def submissions_of(c, aid: int) -> list[dict]:
    return rows(c, SUBMISSION + "WHERE s.assignment_id = ? ORDER BY u.full_name, u.id", (aid,))


def course_submissions(c, course_id: int) -> list[dict]:
    return rows(c, "SELECT s.assignment_id, s.student_id, s.submitted_at, s.score FROM submissions s JOIN assignments a "
                   "ON a.id = s.assignment_id WHERE a.course_id = ? AND a.active = 1", (course_id,))


def save_submission(c, aid: int, uid: int, at: str, late: bool) -> tuple[int, int] | None:
    """The submission row of a new version: (id, version number); None when it is graded meanwhile and not sent back for
    revision (a graded work is never replaced)."""
    r = c.execute("INSERT INTO submissions(assignment_id,student_id,submitted_at,late,version_no) VALUES(?,?,?,?,1) "
                  "ON CONFLICT(assignment_id,student_id) DO UPDATE SET submitted_at=excluded.submitted_at, late=excluded.late, "
                  "version_no=submissions.version_no+1, revision_at=NULL "
                  "WHERE submissions.score IS NULL OR submissions.revision_at IS NOT NULL "
                  "RETURNING id, version_no", (aid, uid, at, int(late))).fetchone()
    return (r[0], r[1]) if r else None


def add_version(c, sid: int, no: int, text: str | None, at: str, late: bool, receipt: str) -> int:
    return c.execute("INSERT INTO submission_versions(submission_id,version_no,text,submitted_at,late,receipt) VALUES(?,?,?,?,?,?)",
                     (sid, no, text, at, int(late), receipt)).lastrowid


def add_version_files(c, vid: int, file_ids: list[int]):
    c.executemany("INSERT INTO submission_files(version_id,file_id,position) VALUES(?,?,?)", [(vid, f, i) for i, f in enumerate(file_ids)])


def versions(c, sid: int) -> list[dict]:
    return rows(c, "SELECT id, version_no, text, submitted_at, late, receipt FROM submission_versions WHERE submission_id = ? "
                   "ORDER BY version_no DESC", (sid,))


def version_files(c, version_ids: list[int]) -> list[dict]:
    if not version_ids:
        return []
    marks = ",".join("?" * len(version_ids))
    return rows(c, "SELECT x.version_id, f.id, f.filename, f.size, f.sha256, f.scan FROM submission_files x JOIN files f ON f.id = x.file_id "  # nosec B608
                   f"WHERE x.version_id IN ({marks}) ORDER BY x.version_id, x.position", tuple(version_ids))


def usable_files(c, uid: int, ids: list[int], sid: int | None) -> list[dict]:
    """The student's own submission files among ``ids`` that no other submission holds (a file is handed in again in a
    later version of the same work, never in another work)."""
    marks = ",".join("?" * len(ids))
    return rows(c, f"SELECT f.id, f.size, f.sha256 FROM files f WHERE f.id IN ({marks}) AND f.owner_id = ? AND f.purpose = 'submission' "  # nosec B608
                   "AND NOT EXISTS (SELECT 1 FROM submission_files x JOIN submission_versions v ON v.id = x.version_id "
                   "WHERE x.file_id = f.id AND v.submission_id <> ?)", (*ids, uid, sid or 0))


def grade(c, sid: int, score: float, feedback: str | None, by: int, at: str):
    c.execute("UPDATE submissions SET score=?, feedback=?, graded_by=?, graded_at=? WHERE id=?", (score, feedback, by, at, sid))


def graded_scores(c, course_id: int, uid: int, component: str) -> list[float]:
    return [r["score"] for r in rows(c, "SELECT s.score FROM submissions s JOIN assignments a ON a.id=s.assignment_id WHERE a.course_id=? "
                                        "AND a.component=? AND a.active=1 AND s.student_id=? AND s.score IS NOT NULL", (course_id, component, uid))]


# ---------------------------------------------------------------- "My work" (CW-13)
def work_of(c, uid: int, day: str, course_id: int | None = None) -> list[dict]:
    """Every published assignment the student is in the audience of on ``day``, with their work and extensions: one query."""
    extra = " AND e.course_id = :course" if course_id else ""
    return rows(c, "SELECT a.id, a.course_id, a.title, a.due_at, a.max_score, a.late_rule, a.week, a.topic, co.name AS course, "  # nosec B608
                   "co.code AS course_code, s.id AS sub_id, s.assignment_id, s.submitted_at, s.late, s.version_no, s.score, s.feedback, "
                   "s.graded_at, s.graded_by, s.returned_at, s.revision_at, s.revision_note, s.revision_due, "
                   "(SELECT x.due_at FROM assignment_extensions x WHERE x.assignment_id = a.id AND x.student_id = u.id) AS student_due, "
                   "(SELECT x.due_at FROM assignment_extensions x WHERE x.assignment_id = a.id "
                   "AND x.group_id = COALESCE(e.group_id, u.group_id)) AS group_due "
                   "FROM enrollments e JOIN users u ON u.id = e.user_id JOIN courses co ON co.id = e.course_id "
                   "JOIN assignments a ON a.course_id = e.course_id AND a.active = 1 AND a.published_at IS NOT NULL "
                   "LEFT JOIN submissions s ON s.assignment_id = a.id AND s.student_id = u.id "
                   f"WHERE e.user_id = :uid AND {_audience('a.id')}{extra} ORDER BY a.due_at, a.id",
                {"uid": uid, "day": day, "course": course_id})


def enrolled_courses(c, uid: int, day: str) -> list[dict]:
    """The courses the student is in the audience of on ``day`` (no assignment: the whole course)."""
    return rows(c, "SELECT co.id, co.name, co.code FROM enrollments e JOIN users u ON u.id = e.user_id JOIN courses co ON co.id = e.course_id "  # nosec B608
                f"WHERE e.user_id = :uid AND {_audience('NULL')} ORDER BY co.name, co.id", {"uid": uid, "day": day})


def graded_quizzes(c, uid: int, course_ids: list[int]) -> list[dict]:
    """The published graded tests of these courses with the student's finished attempts (shown, never taken here)."""
    if not course_ids:
        return []
    marks = ",".join("?" * len(course_ids))
    return rows(c, "SELECT q.id, q.course_id, q.title, co.name AS course, (SELECT COUNT(*) FROM attempts t WHERE t.quiz_id = q.id "  # nosec B608
                   "AND t.user_id = ? AND t.finished_at IS NOT NULL) AS done FROM quizzes q JOIN courses co ON co.id = q.course_id "
                   f"WHERE q.course_id IN ({marks}) AND q.kind = 'graded' AND q.published = 1 ORDER BY q.id", (uid, *course_ids))


# ---------------------------------------------------------------- private comments (CW-12)
def comments(c, aid: int, sid: int) -> list[dict]:
    return rows(c, "SELECT w.id, w.author_id, u.full_name AS author, u.role AS author_role, w.body, w.created_at FROM work_comments w "
                   "JOIN users u ON u.id = w.author_id WHERE w.assignment_id = ? AND w.student_id = ? ORDER BY w.id", (aid, sid))


def add_comment(c, aid: int, sid: int, author: int, body: str, at: str) -> int:
    return c.execute("INSERT INTO work_comments(assignment_id,student_id,author_id,body,created_at) VALUES(?,?,?,?,?)",
                     (aid, sid, author, body, at)).lastrowid


def comment(c, cid: int):
    return row(c, "SELECT w.id, w.author_id, u.full_name AS author, u.role AS author_role, w.body, w.created_at FROM work_comments w "
                  "JOIN users u ON u.id = w.author_id WHERE w.id = ?", (cid,))


def course_teachers(c, course_id: int) -> list[dict]:
    """The course's teacher and the teachers of its active units, as accounts (who a student's comment may reach)."""
    return rows(c, "SELECT u.id, u.role FROM users u WHERE u.status = 'active' AND u.id IN (SELECT teacher_id FROM courses WHERE id = ? "
                   "UNION SELECT teacher_id FROM teaching_units WHERE course_id = ? AND active = 1)", (course_id, course_id))


# ---------------------------------------------------------------- files (CW-10)
def file(c, fid: int):
    return row(c, "SELECT * FROM files WHERE id = ? AND purpose IS NOT NULL", (fid,))


def add_file(c, owner: int, name: str, mime: str, size: int, sha: str, path: str, purpose: str, scan: str, at: str) -> int:
    return c.execute("INSERT INTO files(owner_id,request_id,filename,mime,size,sha256,path,created_at,purpose,scan) VALUES(?,?,?,?,?,?,?,?,?,?)",
                     (owner, None, name, mime, size, sha, path, at, purpose, scan)).lastrowid


def file_submissions(c, fid: int) -> list[dict]:
    """The submissions whose versions hold the file: its assignment, course and student."""
    return rows(c, "SELECT DISTINCT s.id, s.assignment_id, s.student_id, a.course_id FROM submission_files x "
                   "JOIN submission_versions v ON v.id = x.version_id JOIN submissions s ON s.id = v.submission_id "
                   "JOIN assignments a ON a.id = s.assignment_id WHERE x.file_id = ? AND a.active = 1", (fid,))


def orphan_files(c, purpose: str, before: str, limit: int) -> list[dict]:
    """Classwork files older than ``before`` that no version and no assignment holds (an upload never handed in)."""
    return rows(c, "SELECT id, path FROM files f WHERE purpose = ? AND created_at < ? AND NOT EXISTS (SELECT 1 FROM submission_files x "
                   "WHERE x.file_id = f.id) AND NOT EXISTS (SELECT 1 FROM assignment_files x WHERE x.file_id = f.id) LIMIT ?",
                (purpose, before, limit))


def drop_file(c, fid: int):
    c.execute("DELETE FROM files WHERE id = ?", (fid,))


def path_used(c, path: str) -> bool:
    return row(c, "SELECT 1 FROM files WHERE path = ? LIMIT 1", (path,)) is not None
