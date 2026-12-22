"""Helpers of the teaching documents' tests (Task 53): a published syllabus written behind the application (the demo has
none, F8), a version moved along the chain the way batch C's steps will, rows read and written directly."""
import json
import secrets

from zeka.legacy import store

COURSE = 1                     # ELM-2105, the demo teacher's (rauf) course in the department the demo head (kafedra) covers
OTHER = 2                      # KOMP-1102: another teacher (leyla), another department
SYLLABUS = {
    "aim": "Elektrik dövrələrinin əsas qanunlarını öyrətmək.", "description": "",
    "outcomes": [{"id": "N1", "text": "Om qanununu sadə dövrələrin hesablanmasına tətbiq edir", "bloom": "apply"},
                 {"id": "N2", "text": "Kirxhof qanunları ilə budaqlanmış dövrələri təhlil edir", "bloom": "analyze"},
                 {"id": "N3", "text": "RC dövrəsində keçid prosesini izah edir", "bloom": "understand"}],
    "plan": [{"week": 1, "topic": "Əsas anlayışlar və Om qanunu", "outcomes": ["N1"], "activity": "Laboratoriya işi № 1"},
             {"week": 2, "topic": "Kirxhof qanunları", "outcomes": ["N2"], "activity": "Seminar"},
             {"week": 3, "topic": "RC dövrələri və keçid prosesləri", "outcomes": ["N3"], "activity": "Laboratoriya işi № 2"},
             {"week": 4, "topic": "Sinusoidal cərəyan dövrələri", "outcomes": ["N1", "N2"], "activity": ""}],
    "assessment": [{"name": "Davamiyyət", "kind": "attendance", "weight": 10, "outcomes": []},
                   {"name": "Laboratoriya", "kind": "component", "weight": 40, "outcomes": ["N1", "N2", "N3"]},
                   {"name": "İmtahan", "kind": "exam", "weight": 50, "outcomes": ["N1", "N2", "N3"]}],
    "rules": {"attendance_limit": 25, "late_policy": "", "ai_policy": "allowed", "ai_note": ""},
    "prerequisites": [], "literature": [{"title": "Əliyev R. Elektrik dövrələrinin nəzəriyyəsi. Bakı: AzTU, 2020.", "kind": "main"},
                                        {"title": "Hayt W., Kemmerly J. Engineering Circuit Analysis. McGraw-Hill, 2018.", "kind": "extra"}]}


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


def run(sql, args=()):
    c = store.connect()
    try:
        cur = c.execute(sql, args)
        c.commit()
        return cur.lastrowid
    finally:
        c.close()


def publish_syllabus(cid: int = COURSE, data: dict | None = None) -> int:
    """A published syllabus version of the course, as the syllabus's own chain would leave it (its id)."""
    n = q("SELECT COALESCE(MAX(version), 0) + 1 n FROM syllabus_versions WHERE course_id=?", (cid,))[0]["n"]
    return run("INSERT INTO syllabus_versions(course_id, version, status, data, author_id, created_at, verify_code) "
               "VALUES(?,?,'published',?,?,?,?)", (cid, n, json.dumps(data or SYLLABUS, ensure_ascii=False),
                                                     q("SELECT teacher_id FROM courses WHERE id=?", (cid,))[0]["teacher_id"],
                                                     store.iso(store.now()), secrets.token_hex(6).upper()))


def unpublish_syllabi(cid: int):
    """Drop a course's syllabus versions (their guards lifted for the test, as sylhelp.tamper does)."""
    c = store.connect()
    try:
        guards = store.rows(c, "SELECT name, sql FROM sqlite_master WHERE type='trigger' AND tbl_name='syllabus_versions'")
        c.execute("BEGIN IMMEDIATE")
        for g in guards:
            c.execute(f'DROP TRIGGER "{g["name"]}"')
        c.execute("DELETE FROM syllabus_versions WHERE course_id=?", (cid,))
        for g in guards:
            c.execute(g["sql"])
        c.commit()
    finally:
        c.close()


def move(vid: int, *statuses: str):
    """A version along the chain (saved → submitted → approved → published …), as batch C's steps write it."""
    for s in statuses:
        run("UPDATE content_versions SET status=? WHERE id=?", (s, vid))


def login(app_db, role: str, username: str):
    """A session of one of the demo's other teachers (classfix's way: the demo login signs in one per role)."""
    from tests.integration import classfix
    return classfix.teacher(app_db, username) if role == "teacher" else classfix.student(app_db, username)
