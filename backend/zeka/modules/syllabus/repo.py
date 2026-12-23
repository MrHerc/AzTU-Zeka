"""SQL of the syllabus module (tasks/todo.md, Task 23)."""
from __future__ import annotations

from ...legacy.store import row, rows

META = "v.id, v.course_id, v.version, v.status, v.created_at, v.note, v.decided_at, v.source, u.full_name author"


def course(c, cid: int):
    return row(c, "SELECT * FROM courses WHERE id=?", (cid,))


def lock(c):
    """Take the write lock before a step reads the state it checks (as the exam's ``repo.lock``): two steps at once on
    one course see each other's result. sqlite3 opens a transaction only at the first write."""
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")


def course_scope(c, cid: int):
    """What a role's scope is matched against (``builder.covers``): the course, its department and the faculty."""
    return row(c, "SELECT co.id course_id, co.department_id, d.faculty_id, co.teacher_id FROM courses co "
                  "LEFT JOIN departments d ON d.id=co.department_id WHERE co.id=?", (cid,))


def teaches(c, uid: int, cid: int) -> bool:
    """The course's head or the teacher of one of its active teaching units (Task 13)."""
    return row(c, "SELECT 1 FROM courses WHERE id=? AND teacher_id=? UNION ALL SELECT 1 FROM teaching_units WHERE course_id=? "
                  "AND teacher_id=? AND active=1 LIMIT 1", (cid, uid, cid, uid)) is not None


def unit_teachers(c, cid: int) -> list[int]:
    return [r["teacher_id"] for r in rows(c, "SELECT DISTINCT teacher_id FROM teaching_units WHERE course_id=? AND active=1 "
                                             "AND teacher_id IS NOT NULL", (cid,))]


def units(c, cid: int) -> list[dict]:
    return rows(c, "SELECT kind, hours, students FROM teaching_units WHERE course_id=? AND active=1", (cid,))


def versions(c, cid: int, limit: int) -> list[dict]:
    return rows(c, f"SELECT {META} FROM syllabus_versions v LEFT JOIN users u ON u.id=v.author_id "  # nosec B608 (constant columns)
                   "WHERE v.course_id=? ORDER BY v.version DESC LIMIT ?", (cid, limit))


def version_count(c, cid: int) -> int:
    return row(c, "SELECT COUNT(*) n FROM syllabus_versions WHERE course_id=?", (cid,))["n"]


def newer_decided(c, cid: int, version: int) -> bool:
    """A later version of the course was submitted, approved or published: this one is no longer decided on (S1)."""
    return row(c, "SELECT 1 FROM syllabus_versions WHERE course_id=? AND version>? AND status IN ('submitted','approved','published') "
                  "LIMIT 1", (cid, version)) is not None


def version(c, cid: int, vid: int):
    return row(c, "SELECT * FROM syllabus_versions WHERE course_id=? AND id=?", (cid, vid))


def version_by_id(c, vid: int):
    """A version by its id alone (Task 53: the syllabus a teaching document was written against)."""
    return row(c, "SELECT id, course_id, version, status, data FROM syllabus_versions WHERE id=?", (vid,))


def latest(c, cid: int):
    return row(c, "SELECT * FROM syllabus_versions WHERE course_id=? ORDER BY version DESC LIMIT 1", (cid,))


def published(c, cid: int):
    return row(c, "SELECT * FROM syllabus_versions WHERE course_id=? AND status='published' ORDER BY version DESC LIMIT 1", (cid,))


def waiting(c, cid: int):
    """The course's version waiting for a decision (submitted or approved): at most one, since a submission withdraws
    the earlier ones (S1, 0254); a newer draft does not hide it (SYL-W2)."""
    return row(c, "SELECT * FROM syllabus_versions WHERE course_id=? AND status IN ('submitted','approved') ORDER BY version DESC LIMIT 1", (cid,))


def published_of(c, cids: list[int]) -> dict[int, dict]:
    """{course id: its latest published version} for these courses, a read per 500 (the coverage report of a programme)."""
    out: dict[int, dict] = {}
    for k in range(0, len(cids), 500):
        part = cids[k:k + 500]
        for r in rows(c, f"SELECT * FROM syllabus_versions WHERE course_id IN ({_marks(len(part))}) AND status='published' "  # nosec B608
                         "ORDER BY course_id, version", tuple(part)):
            out[r["course_id"]] = r                      # the last of a course is its latest
    return out


def add_version(c, cid: int, data: str, author: int, at: str, source: str | None = None) -> int:
    """The next version number in the same statement: two saves at once cannot take one number."""
    return c.execute("INSERT INTO syllabus_versions(course_id,version,status,data,author_id,created_at,source) "
                     "SELECT ?, COALESCE(MAX(version), 0) + 1, 'draft', ?, ?, ?, ? FROM syllabus_versions WHERE course_id=?",
                     (cid, data, author, at, source, cid)).lastrowid


# ---------------------------------------------------------------- the course registry (prerequisites, copies)
def _marks(n: int) -> str:
    return ",".join("?" * n)


def registry_names(c, codes: list[str]) -> dict[str, str]:
    """{code: name} of the registry's courses with these codes (the latest offering's name)."""
    out: dict[str, str] = {}
    for k in range(0, len(codes), 500):
        part = codes[k:k + 500]
        out |= {r["code"]: r["name"] for r in rows(c, f"SELECT code, name FROM courses WHERE code IN ({_marks(len(part))}) "  # nosec B608
                                                      "ORDER BY id", tuple(part))}
    return out


REGISTRY_READ = 200      # rows one arm reads at most: two typed letters can start hundreds of offerings


def registry_search(c, prefixes: list[str], other_than: str, limit: int) -> list[dict]:
    """Active registry courses whose code or name starts with one of ``prefixes``, one per code (its latest offering's
    name) in code order, code and name only. One index range per arm (0231, 0232), each read in code order with its own
    limit, so no arm crowds another out (WF27F-1): ``LIKE '%q%'`` reads the whole registry, and an OR or a GROUP BY lets
    the planner choose a scan of the code index. A name arm sorts its range (the name index pinned: never that scan).
    shortcut: a code with more than REGISTRY_READ active offerings in one arm can show an older name; raise it then."""
    if not prefixes:
        return []
    end = "\U0010ffff"                                   # above every character: [p, p + end) is what starts with p
    arms = " UNION ALL ".join(f"SELECT * FROM (SELECT code, name, id FROM courses{pin} WHERE active=1 AND {col}>=? AND {col}<? "
                              "ORDER BY code LIMIT ?)"
                              for _ in prefixes for col, pin in (("code", ""), ("name", " INDEXED BY idx_courses_name")))
    found = rows(c, arms, tuple(x for p in prefixes for x in (p, p + end, REGISTRY_READ, p, p + end, REGISTRY_READ)))  # nosec B608 (placeholders)
    latest: dict[str, dict] = {}
    for r in found:
        if r["code"] != other_than and (r["code"] not in latest or r["id"] > latest[r["code"]]["id"]):
            latest[r["code"]] = r
    return [{"code": k, "name": latest[k]["name"]} for k in sorted(latest)[:limit]]


def registry_match(c, texts: list[str]) -> dict[str, str]:
    """{text: code} for free-text prerequisites that name a registry course exactly, by its code or its name."""
    if not texts:
        return {}
    found = rows(c, f"SELECT code, name FROM courses WHERE code IN ({_marks(len(texts))}) OR name IN ({_marks(len(texts))}) "  # nosec B608
                    "ORDER BY id", (*texts, *texts))
    return {r["name"]: r["code"] for r in found} | {r["code"]: r["code"] for r in found}


def earlier_published(c, cid: int, code: str, start: str) -> dict | None:
    """The latest published version of the same course (its code) in the latest term that starts before ``start``: what a
    batch draft is copied from (C5). Only this rule chooses it: nothing a request or the queue holds."""
    return row(c, "SELECT co.id course_id, co.code, co.name, t.name term, v.id version_id, v.version FROM syllabus_versions v "
                  "JOIN courses co ON co.id=v.course_id JOIN academic_terms t ON t.id=co.term_id WHERE v.status='published' "
                  "AND co.code=? AND co.id<>? AND t.teaching_start<? "
                  "AND v.version=(SELECT MAX(x.version) FROM syllabus_versions x WHERE x.course_id=co.id AND x.status='published') "
                  "ORDER BY t.teaching_start DESC, co.id DESC LIMIT 1", (code, cid, start))


def term_start(c, term_id: int | None) -> str | None:
    t = row(c, "SELECT teaching_start FROM academic_terms WHERE id=?", (term_id,)) if term_id else None
    return t["teaching_start"] if t else None


def copy_sources(c, cid: int, code: str, uid: int) -> list[dict]:
    """The latest published version of every other course with this code, or that this user heads or teaches a unit of
    (``mine``)."""
    mine = "(co.teacher_id=? OR co.id IN (SELECT course_id FROM teaching_units WHERE teacher_id=? AND active=1))"
    return rows(c, f"SELECT co.id course_id, co.code, co.name, t.name term, t.teaching_start, v.id version_id, v.version, v.decided_at, "  # nosec B608
                   f"{mine} mine FROM syllabus_versions v JOIN courses co ON co.id=v.course_id LEFT JOIN academic_terms t ON t.id=co.term_id "
                   f"WHERE v.status='published' AND co.id<>? AND (co.code=? OR {mine}) "
                   "AND v.version=(SELECT MAX(x.version) FROM syllabus_versions x WHERE x.course_id=co.id AND x.status='published') "
                   "ORDER BY t.teaching_start DESC, co.code, co.id", (uid, uid, cid, code, uid, uid))


def authored(c, code: str, uid: int, other: int) -> list[int]:
    """The other courses of this code the user heads."""
    return [r["id"] for r in rows(c, "SELECT id FROM courses WHERE code=? AND teacher_id=? AND id<>?", (code, uid, other))]


def replace_map(c, cid: int, pairs: list[tuple[str, int]], by: int, at: str):
    """The course's outcome map becomes ``pairs`` (outcome, item id): a copy brings its source's tags."""
    c.execute("DELETE FROM outcome_items WHERE course_id=?", (cid,))
    c.executemany("INSERT OR IGNORE INTO outcome_items(course_id,outcome,item_id,mapped_by,mapped_at) VALUES(?,?,?,?,?)",
                  [(cid, o, i, by, at) for o, i in pairs])


def live_map(c, cid: int) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for r in rows(c, "SELECT outcome, item_id FROM outcome_items WHERE course_id=? ORDER BY outcome, item_id", (cid,)):
        out.setdefault(r["outcome"], []).append(r["item_id"])
    return out


# ---------------------------------------------------------------- the overview of a term
def terms(c) -> list[dict]:
    return rows(c, "SELECT id, code, name FROM academic_terms ORDER BY teaching_start DESC, id DESC")


# What a batch draft of a course could start from, as one value (Q-1): its newest material, the newest syllabus of its
# code published in an earlier term (C5) and its head teacher (a new head must be told). A course told it needs content
# waits while this is unchanged. The description is not in it: no route or import writes one (only the demo seed).
# CROSS JOIN keeps the code's few courses outside: the planner would otherwise walk every published version.
CONTENT_MARK = ("(IFNULL((SELECT MAX(m.id) FROM materials m WHERE m.course_id=co.id), 0) || ':' || "
                "IFNULL((SELECT MAX(v.id) FROM courses x CROSS JOIN syllabus_versions v JOIN academic_terms t ON t.id=x.term_id "
                "WHERE x.code=co.code AND x.id<>co.id AND v.course_id=x.id AND v.status='published' "
                "AND t.teaching_start<(SELECT s.teaching_start FROM academic_terms s WHERE s.id=co.term_id)), 0) || ':' || IFNULL(co.teacher_id, 0))")


def term_courses(c, term_id: int) -> list[dict]:
    """Every active course of a term with its department, head and the state of its syllabus (indexed lookups per course);
    ``told``/``mark``: the content its head was told the course needs and what there is now (Q-1)."""
    # the waiting version (submitted or approved) first, then the latest: a newer draft does not hide a version that
    # waits for a decision, nor its waiting days (SYL-W2, C7)
    first = "ORDER BY v.status IN ('submitted','approved') DESC, v.version DESC LIMIT 1"
    return rows(c, "SELECT co.id, co.id course_id, co.code, co.name, co.department_id, d.faculty_id, d.name department, co.teacher_id, "  # nosec B608
                   f"u.full_name teacher, (SELECT v.status FROM syllabus_versions v WHERE v.course_id=co.id {first}) status, "
                   f"(SELECT v.decided_at FROM syllabus_versions v WHERE v.course_id=co.id {first}) decided_at, "
                   "(SELECT MAX(v.version) FROM syllabus_versions v WHERE v.course_id=co.id) latest, "
                   "(SELECT MAX(v.version) FROM syllabus_versions v WHERE v.course_id=co.id AND v.status='published') published, "
                   f"w.mark told, CASE WHEN w.mark IS NOT NULL THEN {CONTENT_MARK} END mark "     # only a course told it needs content
                   "FROM courses co LEFT JOIN departments d ON d.id=co.department_id LEFT JOIN users u ON u.id=co.teacher_id "
                   "LEFT JOIN syllabus_draft_waits w ON w.course_id=co.id "
                   "WHERE co.term_id=? AND co.active=1 ORDER BY co.code, co.id", (term_id,))


def legacy(c, cid: int):
    """A syllabus saved before Task 23 (one row per course, the assistant's shape)."""
    return row(c, "SELECT data FROM syllabi WHERE course_id=?", (cid,))


# ---------------------------------------------------------------- approval and publication (Task 25)
SEALS = ("protocol_no", "protocol_date", "verify_code", "digest")      # what a step writes once with its status (0251, 0252)


def set_status(c, vid: int, was: str, status: str, note: str, by: int, at: str, **seal) -> bool:
    """The step's new status, only from the status it was read in (K10): False when another step changed it first.
    ``seal``: what the step writes with it in the same statement (an approval its protocol, a publication its code and
    digest), of ``SEALS`` only. A code taken by another version raises sqlite3.IntegrityError (the caller draws again)."""
    cols = [k for k in SEALS if k in seal]
    return c.execute(f"UPDATE syllabus_versions SET status=?, note=?, decided_by=?, decided_at=?{''.join(f', {k}=?' for k in cols)} "  # nosec B608 (SEALS)
                     "WHERE id=? AND status=?", (status, note or None, by, at, *(seal[k] for k in cols), vid, was)).rowcount == 1


def withdraw(c, cid: int, version: int) -> list[int]:
    """The course's earlier submitted and approved versions become ``withdrawn`` (a new submission replaces them)."""
    return [r[0] for r in c.execute("UPDATE syllabus_versions SET status='withdrawn' WHERE course_id=? AND version<? "
                                    "AND status IN ('submitted','approved') RETURNING id", (cid, version)).fetchall()]


def superseded(c) -> list[dict]:
    """The latest submitted, approved or published version of each course that still has an earlier submitted or approved
    one (written before a submission withdrew them, SYL-R3), with who wrote it and when it was submitted. From the waiting
    versions (the status index): few, whatever the number of publications."""
    return rows(c, "SELECT n.id, n.course_id, n.version, COALESCE(n.author_id, co.teacher_id) by_id, "
                   "COALESCE((SELECT MIN(s.at) FROM syllabus_steps s WHERE s.version_id=n.id AND s.action='submit'), n.decided_at, n.created_at) at "
                   "FROM (SELECT DISTINCT course_id FROM syllabus_versions WHERE status IN ('submitted','approved')) w "
                   "JOIN syllabus_versions n ON n.id=(SELECT x.id FROM syllabus_versions x WHERE x.course_id=w.course_id "
                   "AND x.status IN ('submitted','approved','published') ORDER BY x.version DESC LIMIT 1) "
                   "JOIN courses co ON co.id=n.course_id WHERE EXISTS (SELECT 1 FROM syllabus_versions o WHERE o.course_id=n.course_id "
                   "AND o.version<n.version AND o.status IN ('submitted','approved')) ORDER BY n.course_id")


def add_step(c, vid: int, action: str, by: int, note: str, at: str):
    c.execute("INSERT INTO syllabus_steps(version_id,action,user_id,note,at) VALUES(?,?,?,?,?)", (vid, action, by, note or None, at))


def steps(c, vid: int) -> list[dict]:
    return rows(c, "SELECT s.action, s.note, s.at, u.full_name who FROM syllabus_steps s LEFT JOIN users u ON u.id=s.user_id "
                   "WHERE s.version_id=? ORDER BY s.id", (vid,))


def sealed_steps(c, vid: int) -> list[list]:
    """[action, user id, time] of a version's submission and approval, in order: what its digest seals (SA-4)."""
    return [[r["action"], r["user_id"], r["at"]] for r in rows(c, "SELECT action, user_id, at FROM syllabus_steps WHERE version_id=? "
                                                                 "AND action IN ('submit','approve') ORDER BY id", (vid,))]


def unsealed(c) -> list[dict]:
    """Published versions without a digest: published before 0251, sealed once by store.init()."""
    return rows(c, "SELECT * FROM syllabus_versions WHERE status='published' AND digest IS NULL ORDER BY id")


def seal(c, vid: int, digest: str):
    c.execute("UPDATE syllabus_versions SET digest=? WHERE id=? AND digest IS NULL", (digest, vid))


def publish_step(c, vid: int) -> list | None:
    """[user id, time] of the publication: the day the public check shows."""
    r = row(c, "SELECT user_id, at FROM syllabus_steps WHERE version_id=? AND action='publish' ORDER BY id LIMIT 1", (vid,))
    return [r["user_id"], r["at"]] if r else None


def published_all(c) -> list[dict]:
    return rows(c, "SELECT * FROM syllabus_versions WHERE status='published' ORDER BY id")


def set_seal(c, vid: int, seal: str):
    c.execute("UPDATE syllabus_versions SET seal=? WHERE id=?", (seal, vid))


def by_code(c, code: str):
    """A published version by its verification code (the partial unique index), with its course's code, name and term,
    and the time of its publication as the append-only chain holds it (the printed page reads the same step)."""
    return row(c, "SELECT v.*, co.code, co.name, t.name term, (SELECT s.at FROM syllabus_steps s WHERE s.version_id=v.id "
                  "AND s.action='publish' ORDER BY s.id LIMIT 1) published_at FROM syllabus_versions v JOIN courses co ON co.id=v.course_id "
                  "LEFT JOIN academic_terms t ON t.id=co.term_id WHERE v.verify_code=? AND v.status='published'", (code,))


def newer_published(c, cid: int, version: int):
    """The latest published version of the course after ``version``: a printed or verified one it replaced."""
    return row(c, "SELECT version FROM syllabus_versions WHERE course_id=? AND status='published' AND version>? "
                  "ORDER BY version DESC LIMIT 1", (cid, version))


def print_header(c, cid: int) -> dict:
    """What the printed syllabus's header names from the database (C10): the faculty, the department, the term and the
    specialties whose groups the course's active units teach (none: no line)."""
    head = row(c, "SELECT f.name faculty, d.name department, t.name term FROM courses co LEFT JOIN departments d ON d.id=co.department_id "
                  "LEFT JOIN faculties f ON f.id=d.faculty_id LEFT JOIN academic_terms t ON t.id=co.term_id WHERE co.id=?", (cid,)) or {}
    return head | {"specialties": rows(c, "SELECT DISTINCT s.code, s.name FROM teaching_units u JOIN teaching_unit_groups ug ON ug.unit_id=u.id "
                                          "JOIN study_groups g ON g.id=ug.group_id JOIN specialties s ON s.id=g.specialty_id "
                                          "WHERE u.course_id=? AND u.active=1 ORDER BY s.code", (cid,))}


def warn_once(c, vid: int, day: str) -> bool:
    """True the first time today a version's failed integrity check is seen (one audit row a day, whoever reads it)."""
    return c.execute("INSERT OR IGNORE INTO reminders_sent(kind,obj_id,threshold,sent_at) VALUES('syllabus_integrity',?,?,?)",
                     (vid, day, day)).rowcount == 1


# ---------------------------------------------------------------- section notes (S4, SA-9)
NOTE = "n.id, n.version_id, v.version, n.section, n.item, n.text, n.author_role, n.created_at, n.resolved_at, u.full_name author, r.full_name resolver"


def notes(c, cid: int) -> list[dict]:
    """A course's notes, open ones first (the index on course and resolution), each with its version and people's names."""
    return rows(c, f"SELECT {NOTE} FROM syllabus_notes n JOIN syllabus_versions v ON v.id=n.version_id LEFT JOIN users u ON u.id=n.author_id "  # nosec B608
                   "LEFT JOIN users r ON r.id=n.resolved_by WHERE n.course_id=? ORDER BY n.resolved_at IS NOT NULL, n.id DESC", (cid,))


def open_notes(c, cid: int) -> int:
    return row(c, "SELECT COUNT(*) n FROM syllabus_notes WHERE course_id=? AND resolved_at IS NULL", (cid,))["n"]


def add_note(c, cid: int, vid: int, section: str, item: str | None, by: int, role: str, text: str, at: str) -> int:
    return c.execute("INSERT INTO syllabus_notes(course_id,version_id,section,item,author_id,author_role,text,created_at) VALUES(?,?,?,?,?,?,?,?)",
                     (cid, vid, section, item, by, role, text, at)).lastrowid


def note(c, cid: int, nid: int):
    return row(c, "SELECT * FROM syllabus_notes WHERE id=? AND course_id=?", (nid, cid))


def resolve_note(c, cid: int, nid: int, by: int, at: str) -> bool:
    """Once: False when it was resolved already."""
    return c.execute("UPDATE syllabus_notes SET resolved_by=?, resolved_at=? WHERE id=? AND course_id=? AND resolved_at IS NULL",
                     (by, at, nid, cid)).rowcount == 1


def unread_note_notice(c, uid: int, link: str) -> bool:
    """The head teacher has an unread note notification for this course already (SA-9: one, however many notes)."""
    return row(c, "SELECT 1 FROM notifications WHERE user_id=? AND read_at IS NULL AND kind='syllabus' AND link=? LIMIT 1", (uid, link)) is not None


def publish_course(c, cid: int, grading: str, limit: float, modes: str, locked: int):
    """What a published syllabus configures on its course (Task 25)."""
    c.execute("UPDATE courses SET grading=?, attendance_limit=?, tutor_modes=?, tutor_locked=? WHERE id=?", (grading, limit, modes, locked, cid))


def pending(c, statuses: tuple[str, ...]) -> list[dict]:
    """The versions waiting in these statuses, without their data: the queue reads the data of one page only (AR-11)."""
    return rows(c, "SELECT v.id, v.course_id, v.version, v.status, v.created_at, v.decided_at, v.author_id, co.code, co.name, "  # nosec B608
                   "co.teacher_id, co.department_id, co.term_id, co.grading, co.attendance_limit, "
                   "d.faculty_id, u.full_name author FROM syllabus_versions v JOIN courses co ON co.id=v.course_id "
                   "LEFT JOIN departments d ON d.id=co.department_id LEFT JOIN users u ON u.id=v.author_id "
                   f"WHERE v.status IN ({_marks(len(statuses))}) ORDER BY v.created_at, v.id", statuses)


def decided(c, cids: list[int]) -> list[dict]:
    """The decided versions of these courses, without data: a queue page's published versions, the returns its
    resubmissions answer and whether a later version replaced one. ``approved``: a withdrawn version was approved first."""
    if not cids:
        return []
    return rows(c, "SELECT v.id, v.course_id, v.version, v.status, v.note, v.status='withdrawn' AND EXISTS (SELECT 1 FROM syllabus_steps s "  # nosec B608
                   "WHERE s.version_id=v.id AND s.action='approve') approved FROM syllabus_versions v "
                   f"WHERE v.course_id IN ({_marks(len(cids))}) AND v.status IN ('submitted','returned','approved','published','withdrawn')",
                tuple(cids))


def data_of(c, ids: list[int]) -> dict[int, str]:
    if not ids:
        return {}
    return {r["id"]: r["data"] for r in rows(c, f"SELECT id, data FROM syllabus_versions WHERE id IN ({_marks(len(ids))})", tuple(ids))}  # nosec B608


def units_of(c, cids: list[int]) -> list[dict]:
    if not cids:
        return []
    return rows(c, f"SELECT course_id, kind, hours, students FROM teaching_units WHERE course_id IN ({_marks(len(cids))}) AND active=1",  # nosec B608
                tuple(cids))


def enrolled(c, cid: int, uid: int) -> bool:
    return row(c, "SELECT 1 FROM enrollments WHERE course_id=? AND user_id=?", (cid, uid)) is not None


def students(c, cid: int) -> list[int]:
    return [r["user_id"] for r in rows(c, "SELECT user_id FROM enrollments WHERE course_id=?", (cid,))]


def active_students(c, cid: int, today: str) -> list[int]:
    """The course's students now: an enrolment not ended before today and an active account (C6, SA-8)."""
    return [r["user_id"] for r in rows(c, "SELECT e.user_id FROM enrollments e JOIN users u ON u.id=e.user_id WHERE e.course_id=? "
                                          "AND (e.end_date IS NULL OR e.end_date>=?) AND u.status='active'", (cid, today))]


# ---------------------------------------------------------------- frameworks and the outcome map (Task 24)
FW = "id, key, version, title, source_url, sha256, size, counts, links, builtin, imported_at"
ITEM = "i.id, i.code, i.kind, i.parent, i.title, i.text"


def frameworks(c) -> list[dict]:
    return rows(c, f"SELECT {FW} FROM frameworks")                    # nosec B608 (constant columns); a row per version


def framework(c, fid: int):
    return row(c, f"SELECT {FW} FROM frameworks WHERE id=?", (fid,))  # nosec B608


def framework_version(c, key: str, version: str):
    return row(c, f"SELECT {FW} FROM frameworks WHERE key=? AND version=?", (key, version))  # nosec B608


def add_framework(c, key: str, version: str, title: str, url: str | None, sha: str, size: int, counts: str, links: int, at: str) -> int:
    return c.execute("INSERT INTO frameworks(key,version,title,source_url,sha256,size,counts,links,builtin,imported_at) "
                     "VALUES(?,?,?,?,?,?,?,?,0,?)", (key, version, title, url, sha, size, counts, links, at)).lastrowid


def add_items(c, fid: int, items: list[dict]) -> dict[str, int]:
    c.executemany("INSERT INTO framework_items(framework_id,code,kind,parent,title,text) VALUES(?,?,?,?,?,?)",
                  [(fid, i["code"], i["kind"], i["parent"], i["title"], i["text"]) for i in items])
    return {r["code"]: r["id"] for r in rows(c, "SELECT id, code FROM framework_items WHERE framework_id=?", (fid,))}


def add_links(c, pairs: list[tuple[int, int]]):
    c.executemany("INSERT OR IGNORE INTO framework_links(source_id,dest_id) VALUES(?,?)", pairs)


def put_builtin(c, key: str, version: str, title: str, url: str | None, counts: str, at: str) -> int:
    """A built-in framework's row; written only when something changed (every start calls it)."""
    c.execute("INSERT INTO frameworks(key,version,title,source_url,counts,builtin,imported_at) VALUES(?,?,?,?,?,1,?) "
              "ON CONFLICT(key, version) DO UPDATE SET title=excluded.title, source_url=excluded.source_url, counts=excluded.counts "
              "WHERE title IS NOT excluded.title OR source_url IS NOT excluded.source_url OR counts IS NOT excluded.counts",
              (key, version, title, url, counts, at))
    return row(c, "SELECT id FROM frameworks WHERE key=? AND version=?", (key, version))["id"]


def put_item(c, fid: int, code: str, kind: str, parent: str | None, title: str, text: str):
    c.execute("INSERT INTO framework_items(framework_id,code,kind,parent,title,text) VALUES(?,?,?,?,?,?) "
              "ON CONFLICT(framework_id, code) DO UPDATE SET kind=excluded.kind, parent=excluded.parent, title=excluded.title, "
              "text=excluded.text WHERE kind IS NOT excluded.kind OR parent IS NOT excluded.parent OR title IS NOT excluded.title "
              "OR text IS NOT excluded.text", (fid, code, kind, parent, title, text))


def kind_counts(c, fid: int) -> dict[str, int]:
    return {r["kind"]: r["n"] for r in rows(c, "SELECT kind, COUNT(*) n FROM framework_items WHERE framework_id=? GROUP BY kind ORDER BY kind", (fid,))}


def link_count(c, fid: int) -> int:
    return row(c, "SELECT COUNT(*) n FROM framework_items i JOIN framework_links l ON l.source_id=i.id WHERE i.framework_id=?", (fid,))["n"]


def item(c, fid: int, code: str):
    return row(c, "SELECT id, kind FROM framework_items WHERE framework_id=? AND code=?", (fid, code))


def search_items(c, fid: int, kind: str | None, like: str | None, role_id: int | None, limit: int, offset: int,
                 written: bool = False) -> list[dict]:
    """A page of a framework's items in (kind, code) order, or with ``written`` in the order they were written (a built-in
    framework: Bloom's levels low to high, D6); ``role_id``: the items that work role links to."""
    sql = f"SELECT {ITEM} FROM framework_items i"                      # nosec B608 (constant fragments)
    args: list[object] = []
    if role_id:
        sql += " JOIN framework_links l ON l.dest_id=i.id AND l.source_id=?"
        args.append(role_id)
    sql += " WHERE i.framework_id=?"
    args.append(fid)
    if kind:
        sql += " AND i.kind=?"
        args.append(kind)
    if like:
        sql += " AND (i.code LIKE ? ESCAPE '\\' OR i.title LIKE ? ESCAPE '\\' OR i.text LIKE ? ESCAPE '\\')"
        args += [like, like, like]
    return rows(c, sql + (" ORDER BY i.kind, i.id" if written else " ORDER BY i.kind, i.code") + " LIMIT ? OFFSET ?", (*args, limit, offset))


def items_by_ids(c, ids: list[int]) -> list[dict]:
    if not ids:
        return []
    return rows(c, f"SELECT id, kind FROM framework_items WHERE id IN ({','.join('?' * len(ids))})", tuple(ids))  # nosec B608 (placeholders)


def items_of_kind(c, fid: int, kind: str) -> list[dict]:
    return rows(c, "SELECT id, code, parent, title, text FROM framework_items WHERE framework_id=? AND kind=? ORDER BY code", (fid, kind))


def role_statements(c, fid: int, kinds: tuple[str, ...]) -> list[dict]:
    """Every work role's linked statements of these kinds: (role_id, id, code, kind, text)."""
    return rows(c, "SELECT l.source_id role_id, i.id, i.code, i.kind, i.text FROM framework_items r "  # nosec B608 (placeholders)
                   "JOIN framework_links l ON l.source_id=r.id JOIN framework_items i ON i.id=l.dest_id "
                   f"WHERE r.framework_id=? AND r.kind='work_role' AND i.kind IN ({','.join('?' * len(kinds))}) "
                   "ORDER BY l.source_id, i.kind, i.code", (fid, *kinds))


def outcome_item_ids(c, cid: int, oid: str) -> list[int]:
    return [r["item_id"] for r in rows(c, "SELECT item_id FROM outcome_items WHERE course_id=? AND outcome=?", (cid, oid))]


def map_item(c, cid: int, oid: str, iid: int, by: int, at: str):
    c.execute("INSERT OR IGNORE INTO outcome_items(course_id,outcome,item_id,mapped_by,mapped_at) VALUES(?,?,?,?,?)", (cid, oid, iid, by, at))


def unmap_item(c, cid: int, oid: str, iid: int):
    c.execute("DELETE FROM outcome_items WHERE course_id=? AND outcome=? AND item_id=?", (cid, oid, iid))


def unmap_gone(c, cid: int, keep: list[str]) -> int:
    """The tags of the outcomes a saved version no longer has (BR-F2): a later outcome given that code starts empty."""
    return c.execute(f"DELETE FROM outcome_items WHERE course_id=? AND outcome NOT IN ({','.join('?' * len(keep))})",  # nosec B608
                     (cid, *keep)).rowcount


def freeze_tags(c, vid: int, cid: int):
    """A submitted version keeps the course's outcome map as it is now (SEC-FW-1): {outcome: [item id …]}."""
    c.execute("UPDATE syllabus_versions SET tags=COALESCE((SELECT json_group_object(outcome, json(ids)) FROM ("
              "SELECT outcome, json_group_array(item_id) ids FROM (SELECT outcome, item_id FROM outcome_items WHERE course_id=? "
              "ORDER BY outcome, item_id) GROUP BY outcome)), '{}') WHERE id=?", (cid, vid))


def items_full(c, ids: list[int]) -> list[dict]:
    """Items with their framework, for a version's own map."""
    out: list[dict] = []
    for k in range(0, len(ids), 500):
        part = ids[k:k + 500]
        out += rows(c, f"SELECT {ITEM}, f.id framework_id, f.key, f.version, f.builtin FROM framework_items i "  # nosec B608 (placeholders)
                       f"JOIN frameworks f ON f.id=i.framework_id WHERE i.id IN ({','.join('?' * len(part))})", tuple(part))
    return out


def course_items(c, cid: int) -> list[dict]:
    return rows(c, f"SELECT o.outcome, o.mapped_at, {ITEM}, f.id framework_id, f.key, f.version, f.builtin FROM outcome_items o "  # nosec B608
                   "JOIN framework_items i ON i.id=o.item_id JOIN frameworks f ON f.id=i.framework_id "
                   "WHERE o.course_id=? ORDER BY o.outcome, f.key, f.version, i.kind, i.code", (cid,))


def maps_for_courses(c, cids: list[int], fid: int) -> list[dict]:
    out: list[dict] = []
    for k in range(0, len(cids), 500):
        part = cids[k:k + 500]
        out += rows(c, "SELECT o.course_id, o.outcome, o.item_id FROM outcome_items o JOIN framework_items i ON i.id=o.item_id "  # nosec B608
                       f"WHERE o.course_id IN ({','.join('?' * len(part))}) AND i.framework_id=?", (*part, fid))
    return out


def specialties(c) -> list[dict]:
    return rows(c, "SELECT id, code, name, faculty_id, department_id FROM specialties WHERE active=1 ORDER BY code")


def specialty(c, sid: int):
    return row(c, "SELECT id, code, name, faculty_id, department_id FROM specialties WHERE id=?", (sid,))


def programme_courses(c, sid: int) -> list[dict]:
    """A programme's courses: those with an active teaching unit for one of the programme's groups (Forma №3, Task 16)."""
    return rows(c, "SELECT DISTINCT co.id, co.code, co.name FROM study_groups g JOIN teaching_unit_groups ug ON ug.group_id=g.id "
                   "JOIN teaching_units u ON u.id=ug.unit_id AND u.active=1 JOIN courses co ON co.id=u.course_id "
                   "WHERE g.specialty_id=? ORDER BY co.code, co.id", (sid,))


def user(c, uid: int):
    return row(c, "SELECT * FROM users WHERE id=?", (uid,))


def unread_notice(c, user_id: int, link: str) -> bool:
    """The user has an unread syllabus notification leading to ``link`` (idx_notif_user)."""
    return bool(row(c, "SELECT 1 FROM notifications WHERE user_id=? AND read_at IS NULL AND kind='syllabus' AND link=? LIMIT 1",
                    (user_id, link)))


def contents(c, cids: list[int]) -> list[dict]:
    """Of these courses, the ``mark`` of what a batch draft could start from, the mark its head was last told it needs
    content with (``told``), the registry's ``description`` and whether a syllabus saved before Task 23 is there (``legacy``)."""
    if not cids:
        return []
    return rows(c, f"SELECT co.id, co.description, {CONTENT_MARK} mark, w.mark told, "  # nosec B608
                   "EXISTS(SELECT 1 FROM syllabi s WHERE s.course_id=co.id) legacy "
                   f"FROM courses co LEFT JOIN syllabus_draft_waits w ON w.course_id=co.id WHERE co.id IN ({_marks(len(cids))}) ORDER BY co.id", tuple(cids))


def wait_for_content(c, cid: int, mark: str):
    c.execute("INSERT INTO syllabus_draft_waits(course_id, mark) VALUES(?,?) ON CONFLICT(course_id) DO UPDATE SET mark=excluded.mark", (cid, mark))


def draftless(c, cids: list[int]) -> list[int]:
    """Of these courses, the active ones with a head teacher and no syllabus version yet."""
    if not cids:
        return []
    return [r["id"] for r in rows(c, f"SELECT co.id FROM courses co WHERE co.id IN ({_marks(len(cids))}) AND co.active=1 "  # nosec B608
                                      "AND co.teacher_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM syllabus_versions v WHERE v.course_id=co.id)",
                                   tuple(cids))]
