"""SQL of classwork (Task 22; Task 50, classroom)."""
from __future__ import annotations

from ...legacy.store import purge, row, rows


def lock(c):
    """Take the write lock before the state a write depends on is read (as the exam's repo.lock): two submissions of one
    student, or a submission and a grade, then see the same row in every worker."""
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")


# ---------------------------------------------------------------- who an assignment is for (final-plan §1.4)
def _audience(aid: str, targets: str = "assignment_targets", key: str = "assignment_id") -> str:
    """The one condition of an assignment's students on ``:day`` (enrollments e, users u): an active student account, an
    enrolment in force that day (begin_date <= day < end_date), the effective group (the enrolment's, else the student's
    own) and subgroup, and the assignment's targets (none: the whole course). ``aid`` is the SQL of the assignment's id;
    NULL gives the whole course. Lists, submissions, "My work", counts and reminders all read through it; a class post's
    readers too (``targets``/``key``: its own target table). ``domain.in_targets`` is the same rule in Python. The role is
    ``+u.role``: SQLite would otherwise walk every student by the role index before the course's enrolments (CW-51)."""
    return ("u.status = 'active' AND +u.role = 'student' AND (e.begin_date IS NULL OR e.begin_date <= :day) "
            f"AND (e.end_date IS NULL OR e.end_date > :day) AND (NOT EXISTS (SELECT 1 FROM {targets} t "
            f"WHERE t.{key} = {aid}) OR EXISTS (SELECT 1 FROM {targets} t WHERE t.{key} = {aid} "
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


def enrolled_ever(c, course_id: int) -> list[int]:
    """Everyone ever enrolled in the course, whatever the dates and the account's state."""
    return [r["user_id"] for r in rows(c, "SELECT DISTINCT user_id FROM enrollments WHERE course_id = ?", (course_id,))]


def students_ever(c, course_id: int, uids: list[int]) -> list[dict]:
    """``enrolment`` of many students at once."""
    out: list[dict] = []
    for i in range(0, len(uids), 500):
        part = uids[i:i + 500]
        out += rows(c, f"SELECT {STUDENT} FROM enrollments e JOIN users u ON u.id = e.user_id WHERE e.course_id = ? "  # nosec B608
                       f"AND u.role = 'student' AND e.user_id IN ({','.join('?' * len(part))})", (course_id, *part))
    return out


def course_groups(c, course_id: int) -> list[int]:
    return [r["g"] for r in rows(c, "SELECT DISTINCT COALESCE(e.group_id, u.group_id) AS g FROM enrollments e JOIN users u "
                                    "ON u.id = e.user_id WHERE e.course_id = ? AND COALESCE(e.group_id, u.group_id) IS NOT NULL "
                                    "ORDER BY g", (course_id,))]


def group_names(c, ids: list[int]) -> dict[int, str]:
    if not ids:
        return {}
    return {r["id"]: r["name"] for r in rows(c, f"SELECT id, name FROM study_groups WHERE id IN ({','.join('?' * len(ids))})",  # nosec B608
                                             tuple(ids))}


def course(c, course_id: int):
    return row(c, "SELECT * FROM courses WHERE id = ?", (course_id,))


# ---------------------------------------------------------------- assignments
def insert(c, course_id: int, v: dict, by: int, at: str, published: bool, publish_at: str | None = None,
           copied_from: int | None = None) -> int:
    """A new assignment: published at ``at``, or a draft (scheduled for ``publish_at`` when given)."""
    return c.execute("INSERT INTO assignments(course_id,title,body,due_at,max_score,component,late_rule,created_by,created_at,updated_at,"
                     "published_at,publish_at,rubric,week,topic,copied_from) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (course_id, v["title"], v["body"], v["due_at"], v["max_score"], v["component"], v["late_rule"], by, at, at,
                      at if published else None, publish_at, v.get("rubric"), v.get("week"), v.get("topic"), copied_from)).lastrowid


def set_targets(c, aid: int, targets: list[tuple[int, int | None]], table: str = "assignment_targets", key: str = "assignment_id"):
    c.execute(f"DELETE FROM {table} WHERE {key} = ?", (aid,))  # nosec B608 (constant names)
    c.executemany(f"INSERT OR IGNORE INTO {table}({key}, group_id, subgroup) VALUES(?,?,?)",  # nosec B608
                  [(aid, g, s) for g, s in targets])


def update(c, aid: int, v: dict, at: str):
    """The assignment's fields; ``due_set_at`` moves only with its due time (the reminders count from it, CW-30)."""
    c.execute("UPDATE assignments SET title=?, body=?, due_set_at = CASE WHEN due_at = ? THEN due_set_at ELSE ? END, due_at=?, "
              "max_score=?, component=?, late_rule=?, rubric=?, week=?, topic=?, updated_at=?, edited_at=? WHERE id=?",
              (v["title"], v["body"], v["due_at"], at, v["due_at"], v["max_score"], v["component"], v["late_rule"], v.get("rubric"),
               v.get("week"), v.get("topic"), at, at, aid))


def set_publish_at(c, aid: int, publish_at: str | None):
    """A draft's schedule (None: a draft until published by hand); a published assignment keeps its publication."""
    c.execute("UPDATE assignments SET publish_at = ? WHERE id = ? AND published_at IS NULL", (publish_at, aid))


def publish(c, aid: int, at: str) -> bool:
    """Publish a draft or a scheduled assignment; False when it is published already (the job and a teacher at once)."""
    return c.execute("UPDATE assignments SET published_at = ?, publish_at = NULL, updated_at = ? WHERE id = ? AND published_at IS NULL "
                     "AND active = 1", (at, at, aid)).rowcount > 0


def due_publications(c, until: str, limit: int) -> list[int]:
    """The scheduled assignments whose time has come (the partial index holds only scheduled drafts)."""
    return [r["id"] for r in rows(c, "SELECT id FROM assignments INDEXED BY idx_assignments_publish_at WHERE published_at IS NULL "
                                     "AND publish_at IS NOT NULL AND publish_at <= ? ORDER BY publish_at, id LIMIT ?", (until, limit))]


def set_active(c, aid: int, active: bool, at: str):
    c.execute("UPDATE assignments SET active=?, updated_at=? WHERE id=?", (int(active), at, aid))


def has_work(c, aid: int) -> bool:
    """A submission row or a comment: what a deletion would lose (it archives instead)."""
    return row(c, "SELECT 1 FROM submissions WHERE assignment_id = ? UNION ALL SELECT 1 FROM work_comments WHERE assignment_id = ? "
                  "LIMIT 1", (aid, aid)) is not None


def handed_in(c, aid: int) -> bool:
    return row(c, "SELECT 1 FROM submissions WHERE assignment_id = ? AND submitted_at IS NOT NULL LIMIT 1", (aid,)) is not None


def ever_graded(c, aid: int) -> bool:
    return row(c, "SELECT 1 FROM submissions WHERE assignment_id = ? AND (score IS NOT NULL OR EXISTS (SELECT 1 FROM submission_revisions r "
                  "WHERE r.submission_id = submissions.id AND r.score IS NOT NULL)) LIMIT 1", (aid,)) is not None


def delete(c, aid: int):
    for sql in ("DELETE FROM assignment_targets WHERE assignment_id = ?", "DELETE FROM assignment_files WHERE assignment_id = ?",
                "DELETE FROM assignment_extensions WHERE assignment_id = ?", "DELETE FROM classwork_reminders WHERE assignment_id = ?",
                "DELETE FROM assignments WHERE id = ?"):
        c.execute(sql, (aid,))


def attach(c, table: str, key: str, oid: int, file_ids: list[int]):
    """Append files to an assignment (assignment_files) or a post (class_post_files), after those it holds."""
    last = row(c, f"SELECT COALESCE(MAX(position), -1) AS p FROM {table} WHERE {key} = ?", (oid,))["p"]  # nosec B608 (constant names)
    c.executemany(f"INSERT OR IGNORE INTO {table}({key}, file_id, position) VALUES(?,?,?)",  # nosec B608
                  [(oid, f, last + 1 + i) for i, f in enumerate(file_ids)])


def detach(c, table: str, key: str, oid: int, fid: int) -> bool:
    return c.execute(f"DELETE FROM {table} WHERE {key} = ? AND file_id = ?", (oid, fid)).rowcount > 0  # nosec B608 (constant names)


def own_materials(c, uid: int, ids: list[int]) -> list[dict]:
    """The teacher's own classwork files among ``ids`` (uploaded as a teacher's: never a student's work)."""
    marks = ",".join("?" * len(ids))
    return rows(c, f"SELECT id, filename, size, scan FROM files WHERE id IN ({marks}) AND owner_id = ? AND purpose = 'material'",  # nosec B608
                (*ids, uid))


def extension(c, aid: int, student_id: int | None, group_id: int | None):
    return row(c, "SELECT * FROM assignment_extensions WHERE assignment_id = ? AND student_id IS ? AND group_id IS ?", (aid, student_id, group_id))


def put_extension(c, aid: int, student_id: int | None, group_id: int | None, due: str, by: int, at: str):
    c.execute("DELETE FROM assignment_extensions WHERE assignment_id = ? AND student_id IS ? AND group_id IS ?", (aid, student_id, group_id))
    c.execute("INSERT INTO assignment_extensions(assignment_id, student_id, group_id, due_at, granted_by, granted_at) VALUES(?,?,?,?,?,?)",
              (aid, student_id, group_id, due, by, at))


def copy_sources(c, uid: int, code: str) -> list[dict]:
    """The teacher's own assignments of every offering of a course code, newest first (CW-42)."""
    return rows(c, "SELECT a.id, a.course_id, a.title, a.due_at, a.max_score, a.component, a.week, a.topic, a.created_at, a.active, "
                   "a.rubric IS NOT NULL AS has_rubric, co.code, co.name AS course, t.name AS term, "
                   "(SELECT COUNT(*) FROM assignment_files x WHERE x.assignment_id = a.id) AS files "
                   "FROM assignments a JOIN courses co ON co.id = a.course_id LEFT JOIN academic_terms t ON t.id = co.term_id "
                   "WHERE a.created_by = ? AND co.code = ? ORDER BY a.created_at DESC, a.id DESC LIMIT 200", (uid, code))


def targets(c, aid: int) -> list[dict]:
    return rows(c, "SELECT group_id, subgroup FROM assignment_targets WHERE assignment_id = ? ORDER BY group_id, subgroup", (aid,))


def assignment(c, aid: int, archived: bool = False):
    """An active assignment; an archived one too with ``archived`` (its teachers still read it and its work)."""
    return row(c, "SELECT a.*, co.name AS course, co.code AS course_code FROM assignments a JOIN courses co ON co.id = a.course_id "
                  "WHERE a.id = ? AND (a.active = 1 OR ?)", (aid, int(archived)))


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


def submission(c, sid: int, archived: bool = False):
    return row(c, SUBMISSION + "WHERE s.id = ? AND (a.active = 1 OR ?)", (sid, int(archived)))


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


def grade(c, sid: int, score: float, feedback: str | None, marks: str | None, reason: str | None, by: int, at: str):
    c.execute("UPDATE submissions SET score=?, feedback=?, rubric_marks=?, score_reason=?, graded_by=?, graded_at=? WHERE id=?",
              (score, feedback, marks, reason, by, at, sid))


def component_scores(c, course_id: int, component: str, uids: list[int], returned: bool = False) -> dict[int, list[float]]:
    """The scores of the students' graded assignments of one component (``returned``: of those returned only); an archived
    assignment's still count (archiving hides it from the students, it does not take back a score the journal holds)."""
    out: dict[int, list[float]] = {u: [] for u in uids}
    only = " AND s.returned_at IS NOT NULL" if returned else ""
    for i in range(0, len(uids), 500):
        part = uids[i:i + 500]
        for r in rows(c, "SELECT s.student_id, s.score FROM submissions s JOIN assignments a ON a.id = s.assignment_id "  # nosec B608
                         f"WHERE a.course_id = ? AND a.component = ? AND s.score IS NOT NULL{only} AND s.student_id IN ({','.join('?' * len(part))})",
                      (course_id, component, *part)):
            out[r["student_id"]].append(r["score"])
    return out


def open_work(c, aid: int, uid: int) -> int:
    """The submission row of a student's work, made without a version when there is none (a score given without one)."""
    c.execute("INSERT OR IGNORE INTO submissions(assignment_id, student_id, version_no) VALUES(?,?,0)", (aid, uid))
    return row(c, "SELECT id FROM submissions WHERE assignment_id = ? AND student_id = ?", (aid, uid))["id"]


def give_back(c, sids: list[int], by: int, at: str) -> list[dict]:
    """Return graded work not returned yet (SA-23: the expected state is in the WHERE, so a second return changes nothing)."""
    out: list[dict] = []
    for i in range(0, len(sids), 500):
        part = sids[i:i + 500]
        out += [dict(r) for r in c.execute(
            f"UPDATE submissions SET returned_at = ?, returned_by = ? WHERE id IN ({','.join('?' * len(part))}) "  # nosec B608
            "AND score IS NOT NULL AND returned_at IS NULL AND revision_at IS NULL RETURNING id, student_id, assignment_id, score",
            (at, by, *part)).fetchall()]
    return out


def revise(c, s: dict, note: str, due: str | None, by: int, at: str) -> bool:
    """Send a work back for revision: its graded state is kept in a revision row, the row is cleared for the next version."""
    done = c.execute("UPDATE submissions SET score = NULL, feedback = NULL, rubric_marks = NULL, score_reason = NULL, graded_by = NULL, "
                     "graded_at = NULL, returned_at = NULL, returned_by = NULL, revision_at = ?, revision_note = ?, revision_due = ? "
                     "WHERE id = ? AND revision_at IS NULL AND version_no = ?", (at, note, due, s["id"], s["version_no"])).rowcount
    if done:
        c.execute("INSERT INTO submission_revisions(submission_id, version_no, score, feedback, rubric_marks, score_reason, graded_by, "
                  "graded_at, returned_at, note, due_at, revised_by, revised_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (s["id"], s["version_no"], s["score"], s["feedback"], s["rubric_marks"], s["score_reason"], s["graded_by"], s["graded_at"],
                   s["returned_at"], note, due, by, at))
    return bool(done)


def revisions(c, sid: int) -> list[dict]:
    return rows(c, "SELECT version_no, score, feedback, rubric_marks, score_reason, graded_at, returned_at, note, due_at, revised_at "
                   "FROM submission_revisions "
                   "WHERE submission_id = ? ORDER BY id DESC", (sid,))


# ---------------------------------------------------------------- "My work" (CW-13)
def work_of(c, uid: int, day: str, course_id: int | None = None) -> list[dict]:
    """Every published assignment the student is in the audience of on ``day``, with their work and extensions: one query."""
    extra = " AND e.course_id = :course" if course_id else ""
    return rows(c, "SELECT a.id, a.course_id, a.title, a.due_at, a.max_score, a.late_rule, a.week, a.topic, co.name AS course, "  # nosec B608
                   "co.code AS course_code, s.id AS sub_id, s.assignment_id, s.submitted_at, s.late, s.version_no, s.score, s.feedback, "
                   "s.graded_at, s.graded_by, s.returned_at, s.revision_at, s.revision_note, s.revision_due, s.rubric_marks, s.score_reason, "
                   "(SELECT x.due_at FROM assignment_extensions x WHERE x.assignment_id = a.id AND x.student_id = u.id) AS student_due, "
                   "(SELECT x.due_at FROM assignment_extensions x WHERE x.assignment_id = a.id "
                   "AND x.group_id = COALESCE(e.group_id, u.group_id)) AS group_due "
                   "FROM enrollments e JOIN users u ON u.id = e.user_id JOIN courses co ON co.id = e.course_id "
                   "JOIN assignments a ON a.course_id = e.course_id AND a.active = 1 AND a.published_at IS NOT NULL "
                   "LEFT JOIN submissions s ON s.assignment_id = a.id AND s.student_id = u.id "
                   f"WHERE e.user_id = :uid AND {_audience('a.id')}{extra} ORDER BY a.due_at, a.id",
                {"uid": uid, "day": day, "course": course_id})


def returned_of_course(c, course_id: int) -> list[dict]:
    """The returned, not revised, scored work of a course's published active assignments, by student and return time."""
    return rows(c, "SELECT s.student_id, s.assignment_id, s.score, a.max_score FROM assignments a "
                   "JOIN submissions s ON s.assignment_id = a.id AND s.returned_at IS NOT NULL AND s.revision_at IS NULL AND s.score IS NOT NULL "
                   "WHERE a.course_id = ? AND a.active = 1 AND a.published_at IS NOT NULL AND a.max_score > 0 "
                   "ORDER BY s.student_id, s.returned_at, s.id", (course_id,))


def enrolled_courses(c, uid: int, day: str) -> list[dict]:
    """The courses the student is in the audience of on ``day`` (no assignment: the whole course)."""
    return rows(c, "SELECT co.id, co.name, co.code, co.credits FROM enrollments e JOIN users u ON u.id = e.user_id "  # nosec B608
                "JOIN courses co ON co.id = e.course_id "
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


def file_assignments(c, fid: int) -> list[dict]:
    """The assignments that hold a teacher's file, archived ones too (their teachers still read them)."""
    return rows(c, "SELECT a.id, a.course_id, a.published_at, a.active FROM assignment_files x JOIN assignments a ON a.id = x.assignment_id "
                   "WHERE x.file_id = ?", (fid,))


def file_posts(c, fid: int) -> list[dict]:
    return rows(c, "SELECT p.id, p.course_id FROM class_post_files x JOIN class_posts p ON p.id = x.post_id WHERE x.file_id = ?", (fid,))


def file_submissions(c, fid: int) -> list[dict]:
    """The submissions whose versions hold the file: its assignment, course and student (an archived assignment's too:
    its teachers still read the work)."""
    return rows(c, "SELECT DISTINCT s.id, s.assignment_id, s.student_id, a.course_id FROM submission_files x "
                   "JOIN submission_versions v ON v.id = x.version_id JOIN submissions s ON s.id = v.submission_id "
                   "JOIN assignments a ON a.id = s.assignment_id WHERE x.file_id = ?", (fid,))


def orphan_files(c, purpose: str, before: str, limit: int) -> list[dict]:
    """Classwork files older than ``before`` that no version, assignment or post holds (an upload never handed in or
    attached, or one taken off its assignment or post)."""
    return rows(c, "SELECT id, path FROM files f WHERE purpose = ? AND created_at < ? AND NOT EXISTS (SELECT 1 FROM submission_files x "
                   "WHERE x.file_id = f.id) AND NOT EXISTS (SELECT 1 FROM assignment_files x WHERE x.file_id = f.id) "
                   "AND NOT EXISTS (SELECT 1 FROM class_post_files x WHERE x.file_id = f.id) LIMIT ?", (purpose, before, limit))


def drop_file(c, fid: int):
    c.execute("DELETE FROM files WHERE id = ?", (fid,))


def path_used(c, path: str) -> bool:
    return row(c, "SELECT 1 FROM files WHERE path = ? LIMIT 1", (path,)) is not None


# ---------------------------------------------------------------- "My classes" (CW-22): a fixed number of queries
def _named(ids: list[int], prefix: str) -> tuple[str, dict]:
    """``:p0,:p1,…`` and their values, for an IN list beside named parameters."""
    return ",".join(f":{prefix}{i}" for i in range(len(ids))), {f"{prefix}{i}": v for i, v in enumerate(ids)}


def teacher_units(c, uid: int) -> list[dict]:
    """The teacher's active units of every course (a unit without a teacher is the course teacher's, as the journal's ``units_of``)."""
    return rows(c, "SELECT u.id, u.course_id, u.kind, u.subgroup FROM teaching_units u WHERE u.teacher_id = ? AND u.active = 1 "
                   "UNION ALL SELECT u.id, u.course_id, u.kind, u.subgroup FROM courses co JOIN teaching_units u ON u.course_id = co.id "
                   "WHERE co.teacher_id = ? AND u.teacher_id IS NULL AND u.active = 1", (uid, uid))


def lead_without_units(c, uid: int) -> list[int]:
    return [r["id"] for r in rows(c, "SELECT co.id FROM courses co WHERE co.teacher_id = ? AND NOT EXISTS (SELECT 1 FROM teaching_units u "
                                     "WHERE u.course_id = co.id AND u.active = 1)", (uid,))]


def courses(c, ids: list[int]) -> list[dict]:
    if not ids:
        return []
    marks, args = _named(ids, "c")
    return rows(c, f"SELECT id, name, code, teacher_id FROM courses WHERE id IN ({marks})", args)  # nosec B608


def students_of(c, course_ids: list[int], day: str) -> list[dict]:
    """``audience`` of many courses (no assignment: every student of each) with the course id."""
    if not course_ids:
        return []
    marks, args = _named(course_ids, "c")
    return rows(c, f"SELECT e.course_id, {STUDENT} FROM enrollments e JOIN users u ON u.id = e.user_id "  # nosec B608
                   f"WHERE e.course_id IN ({marks}) AND {_audience('NULL')} ORDER BY u.full_name, u.id", {**args, "day": day})


def assignments_of(c, course_ids: list[int]) -> list[dict]:
    """The active assignments of these courses (drafts too: the class page shows them to their teachers)."""
    if not course_ids:
        return []
    marks, args = _named(course_ids, "c")
    return rows(c, "SELECT id, course_id, title, due_at, max_score, component, late_rule, week, topic, published_at, publish_at, created_by "  # nosec B608
                   f"FROM assignments WHERE course_id IN ({marks}) AND active = 1 ORDER BY due_at, id", args)


def archived_of(c, course_id: int) -> list[dict]:
    return rows(c, "SELECT id, title, due_at, created_by FROM assignments WHERE course_id = ? AND active = 0 ORDER BY due_at, id", (course_id,))


def targets_of(c, aids: list[int], table: str = "assignment_targets", key: str = "assignment_id") -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {a: [] for a in aids}
    for i in range(0, len(aids), 500):
        part = aids[i:i + 500]
        for r in rows(c, f"SELECT {key} AS oid, group_id, subgroup FROM {table} WHERE {key} IN ({','.join('?' * len(part))})",  # nosec B608
                      tuple(part)):
            out[r["oid"]].append({"group_id": r["group_id"], "subgroup": r["subgroup"]})
    return out


def extensions_of(c, aids: list[int]) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {a: [] for a in aids}
    for i in range(0, len(aids), 500):
        part = aids[i:i + 500]
        for r in rows(c, "SELECT assignment_id, student_id, group_id, due_at, granted_at FROM assignment_extensions "  # nosec B608
                         f"WHERE assignment_id IN ({','.join('?' * len(part))})", tuple(part)):
            out[r["assignment_id"]].append(r)
    return out


def work_of_assignments(c, aids: list[int]) -> dict[tuple[int, int], dict]:
    """The submission rows of these assignments by (assignment, student): the state's columns only, never a text."""
    out: dict[tuple[int, int], dict] = {}
    for i in range(0, len(aids), 500):
        part = aids[i:i + 500]
        for r in rows(c, "SELECT id, assignment_id, student_id, submitted_at, late, version_no, score, returned_at, revision_at, revision_due "  # nosec B608
                         f"FROM submissions WHERE assignment_id IN ({','.join('?' * len(part))})", tuple(part)):
            out[(r["assignment_id"], r["student_id"])] = r
    return out


# ---------------------------------------------------------------- class posts (CW-24)
POST = "SELECT p.id, p.course_id, p.author_id, w.full_name AS author, p.body, p.created_at, p.edited_at FROM class_posts p JOIN users w ON w.id = p.author_id "
FEED = 50


def insert_post(c, course_id: int, author: int, body: str, at: str) -> int:
    return c.execute("INSERT INTO class_posts(course_id, author_id, body, created_at) VALUES(?,?,?,?)", (course_id, author, body, at)).lastrowid


def post(c, pid: int):
    return row(c, POST + "WHERE p.id = ?", (pid,))


def update_post(c, pid: int, body: str, at: str):
    c.execute("UPDATE class_posts SET body = ?, edited_at = ? WHERE id = ?", (body, at, pid))


def delete_post(c, pid: int):
    for sql in ("DELETE FROM class_post_targets WHERE post_id = ?", "DELETE FROM class_post_files WHERE post_id = ?",
                "DELETE FROM class_posts WHERE id = ?"):
        c.execute(sql, (pid,))


def posts_of(c, course_id: int, before: int | None) -> list[dict]:
    """The course's posts, newest first, a page of FEED (a teacher's feed)."""
    return rows(c, POST + "WHERE p.course_id = ? AND p.id < ? ORDER BY p.id DESC LIMIT ?", (course_id, before or 2 ** 62, FEED))


def student_posts(c, course_id: int, uid: int, day: str, before: int | None) -> list[dict]:
    """The posts of the course that are for the student today (the assignments' audience rule on the post's targets)."""
    return rows(c, POST + "WHERE p.course_id = :course AND p.id < :before AND EXISTS (SELECT 1 FROM enrollments e JOIN users u "  # nosec B608
                          "ON u.id = e.user_id WHERE e.course_id = p.course_id AND e.user_id = :uid AND "
                          f"{_audience('p.id', 'class_post_targets', 'post_id')}) ORDER BY p.id DESC LIMIT :n",
                {"course": course_id, "before": before or 2 ** 62, "uid": uid, "day": day, "n": FEED})


def post_readers(c, course_id: int, pid: int, day: str, uid: int | None = None) -> list[dict]:
    """The students a post is for today; one of them with ``uid``."""
    extra = " AND u.id = :uid" if uid else ""
    return rows(c, f"SELECT {STUDENT} FROM enrollments e JOIN users u ON u.id = e.user_id WHERE e.course_id = :course "  # nosec B608
                   f"AND {_audience(':pid', 'class_post_targets', 'post_id')}{extra} ORDER BY u.id",
                {"course": course_id, "pid": pid, "day": day, "uid": uid})


def post_files(c, pids: list[int]) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {p: [] for p in pids}
    if pids:
        for r in rows(c, "SELECT x.post_id, f.id, f.filename, f.size, f.scan FROM class_post_files x JOIN files f ON f.id = x.file_id "  # nosec B608
                         f"WHERE x.post_id IN ({','.join('?' * len(pids))}) ORDER BY x.post_id, x.position", tuple(pids)):
            out[r["post_id"]].append({k: r[k] for k in ("id", "filename", "size", "scan")})
    return out


# ---------------------------------------------------------------- reminders (CW-30, CW-32)
def reminder_assignments(c, lo: str, hi: str) -> list[dict]:
    """The published assignments of which some student's due time (the assignment's, an extension's or a revision's) lies
    in [lo, hi]: the reminder job's candidates, found by indexes only."""
    return rows(c, "SELECT a.id, a.course_id, a.title, a.due_at, a.late_rule, a.published_at, a.due_set_at, co.name AS course "
                   "FROM assignments a JOIN courses co ON co.id = a.course_id WHERE a.active = 1 AND a.published_at IS NOT NULL AND a.id IN ("
                   "SELECT id FROM assignments WHERE due_at BETWEEN :lo AND :hi "
                   "UNION SELECT assignment_id FROM assignment_extensions WHERE due_at BETWEEN :lo AND :hi "
                   "UNION SELECT assignment_id FROM submissions WHERE revision_due BETWEEN :lo AND :hi) ORDER BY a.id", {"lo": lo, "hi": hi})


def reminders_of(c, aids: list[int]) -> dict[tuple[int, int], dict[str, dict]]:
    """The reminder rows of these assignments: {(assignment, student): {tier: row}}."""
    out: dict[tuple[int, int], dict[str, dict]] = {}
    for i in range(0, len(aids), 500):
        part = aids[i:i + 500]
        for r in rows(c, "SELECT assignment_id, student_id, tier, due_at, sent_at FROM classwork_reminders "  # nosec B608
                         f"WHERE assignment_id IN ({','.join('?' * len(part))})", tuple(part)):
            out.setdefault((r["assignment_id"], r["student_id"]), {})[r["tier"]] = r
    return out


def manual_reminders(c, aid: int, uids: list[int]) -> dict[int, str]:
    """When the teacher's «Xatırlat» last reached each of these students for the assignment."""
    marks = ",".join("?" * len(uids))
    return {r["student_id"]: r["sent_at"] for r in rows(c, "SELECT student_id, sent_at FROM classwork_reminders WHERE assignment_id = ? "  # nosec B608
                                                           f"AND tier = 'manual' AND student_id IN ({marks})", (aid, *uids))}


def settle(c, items: list[tuple[int, int, str, str, str | None]]):
    """(assignment, student, tier, due time, sent_at): the tier sent (or passed unsent, sent_at None) for that due time;
    a row of an earlier due time is replaced."""
    c.executemany("INSERT INTO classwork_reminders(assignment_id, student_id, tier, due_at, sent_at) VALUES(?,?,?,?,?) "
                  "ON CONFLICT(assignment_id, student_id, tier) DO UPDATE SET due_at = excluded.due_at, sent_at = excluded.sent_at", items)


def teachers_to_review(c) -> list[dict]:
    """The active teachers (their primary role) of the courses that have work handed in and not graded yet: the digest's
    candidates (the partial index holds only such work)."""
    return rows(c, "WITH w AS (SELECT DISTINCT a.course_id FROM submissions s INDEXED BY idx_submissions_ungraded "
                   "JOIN assignments a ON a.id = s.assignment_id WHERE s.submitted_at IS NOT NULL AND s.score IS NULL "
                   "AND s.revision_at IS NULL AND a.active = 1 AND a.published_at IS NOT NULL) "
                   "SELECT u.id, u.role FROM users u WHERE u.status = 'active' AND u.role IN ('teacher', 'dept_head') AND u.id IN ("
                   "SELECT COALESCE(t.teacher_id, co.teacher_id) FROM teaching_units t JOIN courses co ON co.id = t.course_id "
                   "WHERE t.active = 1 AND t.course_id IN (SELECT course_id FROM w) "
                   "UNION SELECT co.teacher_id FROM courses co WHERE co.id IN (SELECT course_id FROM w)) ORDER BY u.id")


def told_today(c, uids: list[int], link: str, since: str) -> set[int]:
    """Who of ``uids`` already has a notification with ``link`` since ``since`` (the digest's once a day)."""
    out: set[int] = set()
    for i in range(0, len(uids), 500):
        part = uids[i:i + 500]
        out |= {r["user_id"] for r in rows(c, f"SELECT DISTINCT user_id FROM notifications WHERE user_id IN ({','.join('?' * len(part))}) "  # nosec B608
                                              "AND link = ? AND created_at >= ?", (*part, link, since))}
    return out


# ---------------------------------------------------------------- similarity hints (CW-43)
def queue_text(c, vid: int, sid: int, aid: int, student_id: int, at: str):
    """A new version is compared afresh: its submission's earlier text row and every flag it is in go."""
    c.execute("DELETE FROM submission_flags WHERE submission_id = ?", (sid,))
    c.execute("DELETE FROM submission_flags WHERE other_submission_id = ?", (sid,))
    c.execute("DELETE FROM submission_texts WHERE submission_id = ?", (sid,))
    c.execute("INSERT INTO submission_texts(version_id, submission_id, assignment_id, student_id, queued_at) VALUES(?,?,?,?,?)",
              (vid, sid, aid, student_id, at))


def queued_texts(c, limit: int) -> list[dict]:
    return rows(c, "SELECT version_id, submission_id, assignment_id, student_id FROM submission_texts INDEXED BY idx_submission_texts_queued "
                   "WHERE state = 'queued' ORDER BY queued_at LIMIT ?", (limit,))


def version_text(c, vid: int) -> str:
    r = row(c, "SELECT text FROM submission_versions WHERE id = ?", (vid,))
    return (r and r["text"]) or ""


def version_blobs(c, vid: int) -> list[dict]:
    return rows(c, "SELECT f.filename, f.sha256, f.path FROM submission_files x JOIN files f ON f.id = x.file_id WHERE x.version_id = ? "
                   "ORDER BY x.position", (vid,))


def assignment_blobs(c, aid: int) -> list[dict]:
    return rows(c, "SELECT f.filename, f.sha256, f.path FROM assignment_files x JOIN files f ON f.id = x.file_id WHERE x.assignment_id = ? "
                   "ORDER BY x.position", (aid,))


def related(c, a: dict) -> list[int]:
    """The assignment, the one it was copied from and those copied from it: the works compared with each other."""
    return [a["id"], *([a["copied_from"]] if a["copied_from"] else []),
            *(r["id"] for r in rows(c, "SELECT id FROM assignments WHERE copied_from = ?", (a["id"],)))]


def compared(c, aid: int) -> list[dict]:
    return rows(c, "SELECT version_id, submission_id, student_id, chars, terms, files FROM submission_texts "
                   "WHERE assignment_id = ? AND state = 'done'", (aid,))


def set_text(c, vid: int, chars: int, terms: str, files: str, at: str) -> bool:
    """False when the version is no longer the one to compare (a newer one came in meanwhile)."""
    return c.execute("UPDATE submission_texts SET state = 'done', chars = ?, terms = ?, files = ?, done_at = ? "
                     "WHERE version_id = ? AND state = 'queued'", (chars, terms, files, at, vid)).rowcount > 0


def drop_text(c, vid: int):
    c.execute("DELETE FROM submission_texts WHERE version_id = ?", (vid,))


def still_compared(c, vids: list[int]) -> set[int]:
    out: set[int] = set()
    for i in range(0, len(vids), 500):
        part = vids[i:i + 500]
        out |= {r["version_id"] for r in rows(c, f"SELECT version_id FROM submission_texts WHERE version_id IN ({','.join('?' * len(part))}) "  # nosec B608
                                                 "AND state = 'done'", tuple(part))}
    return out


def add_flags(c, aid: int, sid: int, flags: list[tuple[int, str, float]], at: str):
    c.executemany("INSERT OR IGNORE INTO submission_flags(assignment_id, submission_id, other_submission_id, kind, score, created_at) "
                  "VALUES(?,?,?,?,?,?)", [(aid, sid, other, kind, score, at) for other, kind, score in flags])


def flags_of(c, sid: int) -> list[dict]:
    """A work's flags, each with the other work's assignment, course and student."""
    cols = ("f.kind, f.score, s.id AS other_id, s.assignment_id, s.student_id, a.course_id, u.full_name FROM submission_flags f "
            "JOIN submissions s ON s.id = f.{} JOIN assignments a ON a.id = s.assignment_id JOIN users u ON u.id = s.student_id ")
    return rows(c, "SELECT " + cols.format("other_submission_id") + "WHERE f.submission_id = ? UNION ALL "
                   "SELECT " + cols.format("submission_id") + "WHERE f.other_submission_id = ? ORDER BY 1, 2 DESC, 3", (sid, sid))


def flagged_of(c, aid: int) -> set[int]:
    """The works of an assignment that are in a flag (the status page's mark): a flag is filed under the assignment of
    the work compared last, its other work may be this assignment's too or the one it was copied from."""
    return {r["sid"] for r in rows(c, "SELECT submission_id AS sid FROM submission_flags WHERE assignment_id = ? UNION "
                                      "SELECT f.other_submission_id FROM submissions s JOIN submission_flags f ON f.other_submission_id = s.id "
                                      "WHERE s.assignment_id = ?", (aid, aid))}


# ---------------------------------------------------------------- a department head's counts (CW-45)
def head_grants(c, uid: int) -> list[dict]:
    return rows(c, "SELECT scope_type, scope_id FROM role_grants WHERE user_id = ? AND role = 'dept_head'", (uid,))


def own_department(c, uid: int) -> int | None:
    r = row(c, "SELECT department_id FROM users WHERE id = ?", (uid,))
    return r["department_id"] if r else None


def departments_of(c, faculty_ids: list[int] | None) -> list[int]:
    """The departments of these faculties; every department with None."""
    if faculty_ids is None:
        return [r["id"] for r in rows(c, "SELECT id FROM departments")]
    marks, args = _named(faculty_ids, "f")
    return [r["id"] for r in rows(c, f"SELECT id FROM departments WHERE faculty_id IN ({marks})", args)] if faculty_ids else []  # nosec B608


def active_courses(c, department_ids: list[int], course_ids: list[int]) -> list[int]:
    out: set[int] = set()
    for col, ids in (("department_id", department_ids), ("id", course_ids)):
        for i in range(0, len(ids), 500):
            marks, args = _named(ids[i:i + 500], "x")
            out |= {r["id"] for r in rows(c, f"SELECT id FROM courses WHERE {col} IN ({marks}) AND active = 1", args)}  # nosec B608
    return sorted(out)


def unit_teachers(c, course_ids: list[int]) -> dict[int, list[str]]:
    """The names of each course's teachers: its head and its active units' teachers."""
    out: dict[int, list[str]] = {}
    if not course_ids:
        return out
    marks, args = _named(course_ids, "c")
    for r in rows(c, f"SELECT DISTINCT x.course_id, u.full_name FROM (SELECT id AS course_id, teacher_id FROM courses WHERE id IN ({marks}) "  # nosec B608
                     f"UNION SELECT course_id, teacher_id FROM teaching_units WHERE course_id IN ({marks}) AND active = 1) x "
                     "JOIN users u ON u.id = x.teacher_id ORDER BY u.full_name", args):
        out.setdefault(r["course_id"], []).append(r["full_name"])
    return out


def users_named(c, ids: list[int]) -> list[dict]:
    if not ids:
        return []
    marks, args = _named(ids, "u")
    return rows(c, f"SELECT id, full_name FROM users WHERE id IN ({marks})", args)  # nosec B608


# ---------------------------------------------------------------- retention (CW-50; SA-50)
def old_work_files(c, before: str, limit: int) -> list[dict]:
    """The files still kept of works handed in to assignments due before ``before`` (from the due-time index down)."""
    return rows(c, "SELECT DISTINCT f.id, f.path FROM assignments a JOIN submissions s ON s.assignment_id = a.id "
                   "JOIN submission_versions v ON v.submission_id = s.id JOIN submission_files x ON x.version_id = v.id "
                   "JOIN files f ON f.id = x.file_id WHERE a.due_at < ? AND COALESCE(f.scan, '') <> 'purged' LIMIT ?", (before, limit))


def purge_file(c, fid: int):
    """The file's row stays (its name, size and SHA-256 keep the version's receipt checkable); its bytes go."""
    c.execute("UPDATE files SET scan = 'purged' WHERE id = ?", (fid,))


def blob_kept(c, path: str) -> bool:
    """Whether another row still keeps these bytes (a blob is shared by its content)."""
    return row(c, "SELECT 1 FROM files WHERE path = ? AND COALESCE(scan, '') <> 'purged' LIMIT 1", (path,)) is not None


def count_students(c, course_ids: list[int], day: str) -> dict[int, int]:
    """How many students each course has on ``day`` (``audience`` of the whole course), counted in SQL."""
    out: dict[int, int] = {}
    for i in range(0, len(course_ids), 500):
        marks, args = _named(course_ids[i:i + 500], "c")
        out.update({r["course_id"]: r["n"] for r in rows(c, f"SELECT e.course_id, COUNT(*) AS n FROM enrollments e JOIN users u ON u.id = e.user_id "  # nosec B608
                                                            f"WHERE e.course_id IN ({marks}) AND {_audience('NULL')} GROUP BY e.course_id",
                                                         {**args, "day": day})})
    return out


def published_courses(c, course_ids: list[int]) -> set[int]:
    """The courses of these that have an active published assignment."""
    out: set[int] = set()
    for i in range(0, len(course_ids), 500):
        marks, args = _named(course_ids[i:i + 500], "c")
        out |= {r["course_id"] for r in rows(c, f"SELECT DISTINCT course_id FROM assignments WHERE course_id IN ({marks}) "  # nosec B608
                                                "AND active = 1 AND published_at IS NOT NULL", args)}
    return out


def person(c, uid: int):
    """A user's row as a session would carry it (the demo seed grades as the course's teacher)."""
    return row(c, "SELECT * FROM users WHERE id = ?", (uid,))


def purge_flags(c, before: str) -> int:
    """The similarity hints of assignments due before ``before``, in batches (store.purge commits each)."""
    return purge(c, "submission_flags", "assignment_id IN (SELECT id FROM assignments WHERE due_at < ?)", (before,))


# ---------------------------------------------------------------- who teaches whom, for messaging (Task 52, MSG-02)
def enrolments_of(c, student_id: int, day: str) -> list[dict]:
    """The student's enrolments in force on ``day`` (``audience`` of every course of theirs at once), with the course id."""
    return rows(c, f"SELECT e.course_id, {STUDENT} FROM enrollments e JOIN users u ON u.id = e.user_id "  # nosec B608
                   f"WHERE e.user_id = :sid AND {_audience('NULL')}", {"sid": student_id, "day": day})


def course_units(c, course_ids: list[int]) -> list[dict]:
    """The active units of these courses with the teacher who holds each (a unit without one is the course teacher's)."""
    if not course_ids:
        return []
    marks, args = _named(course_ids, "c")
    return rows(c, "SELECT u.id, u.course_id, COALESCE(u.teacher_id, co.teacher_id) AS teacher_id FROM teaching_units u "  # nosec B608
                   f"JOIN courses co ON co.id = u.course_id WHERE u.course_id IN ({marks}) AND u.active = 1", args)


def active_people(c, ids: list[int]) -> dict[int, dict]:
    """{id: (id, full_name, role)} of the active, non-student accounts among ``ids``."""
    if not ids:
        return {}
    marks, args = _named(sorted(set(ids)), "p")
    return {r["id"]: r for r in rows(c, f"SELECT id, full_name, role FROM users WHERE id IN ({marks}) "  # nosec B608
                                        "AND status = 'active' AND role <> 'student'", args)}
