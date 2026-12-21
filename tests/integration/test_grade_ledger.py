"""The grade ledger (Task 49, I-02, I-03; SA-06, SA-08, SA-11): every write of a score, a final grade, an attendance mark
or an opening balance is one ``grade_events`` row, chained by an HMAC with a key outside the database, append-only; the
ledger starts once in a database's life and a wiped ledger is never restarted.

Course LG-101 of the current term: the demo teacher's lecture for group LG-1 with two students and ten held lectures."""
import sqlite3
import threading
from datetime import timedelta

import pytest

from zeka.core import ledger
from zeka.core.web import HTTPError
from zeka.legacy import store
from zeka.modules.integration import importer
from zeka.modules.journal import repo as journal_repo
from zeka.modules.journal import service as journal

COMPONENT = "Kollokvium 1"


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


def chain_problems(c) -> list[int]:
    """The seq of every event whose link or MAC does not hold, and of every gap."""
    prev, bad = journal.GENESIS, []
    for n, r in enumerate(store.rows(c, "SELECT * FROM grade_events ORDER BY seq"), start=1):
        if r["seq"] != n or r["prev"] != prev or not ledger.verify(r["kid"], {k: r[k] for k in journal_repo.EVENT_COLS}, r["mac"]):
            bad.append(r["seq"])
        prev = r["mac"]
    return bad


def clean() -> bool:
    c = store.connect()
    try:
        return chain_problems(c) == []
    finally:
        c.close()


def events(since: int, kind: str | None = None) -> list[dict]:
    return q("SELECT * FROM grade_events WHERE seq>? AND (? IS NULL OR kind=?) ORDER BY seq", (since, kind, kind))


def head() -> int:
    return q("SELECT COALESCE(MAX(seq), 0) n FROM grade_events")[0]["n"]


@pytest.fixture(scope="module")
def world(app_db):
    admin, teacher = app_db.client("admin"), app_db.client("teacher")
    term = q("SELECT * FROM academic_terms WHERE active=1")[0]
    fid = admin.get("/api/directory/faculties").json["items"][0]["id"]
    grp = admin.post("/api/directory/groups", {"name": "LG-1", "year": 2025, "faculty_id": fid}).json["id"]
    course = admin.post("/api/directory/courses", {"code": "LG-101", "name": "Dəftər sınağı", "credits": 5, "term_id": term["id"],
                                                   "teacher_id": teacher.user["id"]}).json["id"]
    lec = admin.post("/api/directory/units", {"course_id": course, "kind": "lecture", "teacher_id": teacher.user["id"]}).json["id"]
    admin.put(f"/api/directory/units/{lec}/groups", {"group_ids": [grp]})
    students = []
    for name in ("lg.a", "lg.b"):
        sid = admin.post("/api/directory/users", {"username": name, "full_name": f"Dəftər {name}", "role": "student", "group_id": grp,
                                                  "student_no": name.upper()}).json["id"]
        admin.post(f"/api/directory/courses/{course}/enrollments", {"user_id": sid})
        students.append(sid)
    today = store.now().date()
    lessons = [run("INSERT INTO lessons(course_id,day,start,end,kind,unit_id,teacher_id,academic_hours,slot_day,slot_start) "
                   "VALUES(?,?,'00:00','00:30','Mühazirə',?,?,2,?,'00:00')", (course, (today - timedelta(days=k)).isoformat(), lec,
                                                                             teacher.user["id"], (today - timedelta(days=k)).isoformat()))
               for k in range(1, 11)]
    return {"course": course, "students": students, "lessons": lessons, "teacher": teacher.user["id"], "term": term}


def test_a_fresh_database_starts_its_ledger_with_one_genesis_and_a_baseline_of_every_record(db):
    c = db
    first = store.rows(c, "SELECT * FROM grade_events ORDER BY seq LIMIT 1")[0]
    assert first["kind"] == "genesis" and first["prev"] == journal.GENESIS and first["actor_role"] == "system"
    counts = store.J(first["new"])["counts"]
    # the demo's integrity flows run after the genesis (store.seed_integrity, Task 49 I-31): the finals they computed are events;
    # so do the classwork demo's scores (store.seed_classwork, Task 50): each new cell is a draft event
    later = {"final_grades": store.row(c, "SELECT COUNT(*) n FROM grade_events WHERE kind='final' AND old IS NULL")["n"],
             "grades": store.row(c, "SELECT COUNT(*) n FROM grade_events WHERE kind='draft' AND old IS NULL")["n"]}
    for table in journal_repo.STATE:
        assert counts[table] == store.row(c, f"SELECT COUNT(*) n FROM {table}")["n"] - later.get(table, 0), table   # nosec B608 - constants
    base = {r["component"]: r["n"] for r in store.rows(c, "SELECT component, COUNT(*) n FROM grade_events WHERE kind='baseline' "
                                                          "GROUP BY component")}
    assert base.get("final", 0) == counts["final_grades"] and base.get("opening", 0) == counts["attendance_opening"]
    assert sum(n for k, n in base.items() if k not in ("final", "opening", "attendance")) == counts["grades"]
    assert base["attendance"] == store.row(c, "SELECT COUNT(DISTINCT lesson_id) n FROM attendance")["n"], "one event per lesson"
    root = store.rows(c, "SELECT * FROM integrity_roots ORDER BY id")
    last = store.row(c, "SELECT seq, mac FROM grade_events WHERE kind IN ('genesis','baseline') ORDER BY seq DESC LIMIT 1")
    assert (root[0]["kind"], root[0]["seq"], root[0]["mac"]) == ("genesis", last["seq"], last["mac"])
    assert [r["kind"] for r in root[1:]] == ["close"], "then the demo's closed statement (its own root)"
    assert chain_problems(c) == []
    assert "ip" not in {r["name"] for r in store.rows(c, "PRAGMA table_info(grade_events)")}, "SA-11: no address in the chain"


def test_a_restart_never_writes_a_baseline_again(db):
    n = store.row(db, "SELECT COUNT(*) n FROM grade_events")["n"]
    db.execute("UPDATE grades SET score=score+1 WHERE rowid=(SELECT MIN(rowid) FROM grades)")     # behind the application's back
    db.commit()
    store.init()
    assert store.row(db, "SELECT COUNT(*) n FROM grade_events")["n"] == n, "the change stays without an event: the check finds it"


def _wipe(c):
    """Someone with the database file: drop the triggers, empty the ledger, put the triggers back."""
    guards = store.rows(c, "SELECT name, sql FROM sqlite_master WHERE type='trigger' AND tbl_name='grade_events'")
    c.execute("BEGIN IMMEDIATE")
    for g in guards:
        c.execute(f'DROP TRIGGER "{g["name"]}"')
    c.execute("DELETE FROM grade_events")
    for g in guards:
        c.execute(g["sql"])
    c.commit()


def test_a_wiped_ledger_is_never_restarted_every_write_is_refused_and_the_office_is_told(db):
    _wipe(db)
    store.init()
    assert store.row(db, "SELECT COUNT(*) n FROM grade_events")["n"] == 0, "no new genesis signs the state left behind"
    alert = store.rows(db, "SELECT * FROM integrity_alerts WHERE rule='ledger_missing'")
    assert len(alert) == 1 and alert[0]["severity"] == "critical"
    told = {r["user_id"] for r in store.rows(db, "SELECT user_id FROM notifications WHERE kind='integrity'")}
    office = {r["id"] for r in store.rows(db, "SELECT u.id FROM users u JOIN role_grants g ON g.user_id=u.id AND g.role='academic_office' "
                                              "AND g.scope_type IS NULL")}
    leaders = {r["id"] for r in store.rows(db, "SELECT id FROM users WHERE role='leader'")}
    admins = {r["id"] for r in store.rows(db, "SELECT id FROM users WHERE role='admin'")}
    assert office and leaders and office | leaders <= told and not told & admins, "critical: the office and leadership, never the admin"
    with pytest.raises(HTTPError) as refused:      # any writer: the chain has no head
        journal._events(db, [{"kind": "draft", "user_id": 1, "course_id": 1, "component": COMPONENT}])
    assert refused.value.status == 503
    db.rollback()


def test_the_ledger_the_change_journal_and_the_roots_are_append_only(db):
    for sql in ("UPDATE grade_events SET reason='x' WHERE seq=1", "DELETE FROM grade_events WHERE seq=(SELECT MAX(seq) FROM grade_events)",
                "INSERT INTO grade_changes(user_id,course_id,component,new_score,reason,changed_at) VALUES(1,1,'x',1,'r','t')",
                "DELETE FROM integrity_roots", "UPDATE integrity_roots SET mac='x'"):
        if sql.startswith("INSERT"):
            gid = db.execute(sql).lastrowid
            db.commit()
            for bad in (f"UPDATE grade_changes SET new_score=2 WHERE id={gid}", f"DELETE FROM grade_changes WHERE id={gid}"):
                with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                    db.execute(bad)
            continue
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute(sql)
    db.execute("UPDATE integrity_roots SET sent_at='2026-11-19T00:10:00'")       # filled in once
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute("UPDATE integrity_roots SET sent_at='2026-11-20T00:10:00'")
    last = store.row(db, "SELECT * FROM grade_events ORDER BY seq DESC LIMIT 1")
    with pytest.raises(sqlite3.IntegrityError):                                    # a second event on the same head: a fork
        db.execute("INSERT INTO grade_events(seq,at,kind,kid,prev,mac) VALUES(?,?,?,?,?,?)", (last["seq"] + 1, last["at"], "draft",
                                                                                              last["kid"], last["prev"], "f" * 64))
    db.rollback()


def test_two_writers_at_once_never_fork_or_break_the_chain(db):
    before = store.row(db, "SELECT COUNT(*) n FROM grade_events")["n"]
    errors = []

    def writer(who):
        c = store.connect()
        try:
            for i in range(200):
                journal._events(c, [{"kind": "draft", "by": who, "user_id": who, "course_id": 1, "component": COMPONENT,
                                     "new": journal._cell(i, "draft")}])
                c.commit()
        except Exception as ex:                                            # noqa: BLE001 - reported below
            errors.append(ex)
        finally:
            c.close()

    threads = [threading.Thread(target=writer, args=(n,)) for n in (1, 2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert store.row(db, "SELECT COUNT(*) n FROM grade_events")["n"] == before + 400
    assert chain_problems(db) == []


def test_each_grade_write_is_one_event_with_who_why_and_the_request_it_came_from(app_db, world):
    teacher = app_db.client("teacher")
    a, b = world["students"]
    url = f"/api/journal/courses/{world['course']}/grades"
    start = head()
    r = teacher.put(url, {"cells": [{"student_id": a, "component": COMPONENT, "score": 7.5}]})
    assert r.status == 200
    ev = events(start)
    assert [(e["kind"], e["user_id"], e["component"], e["old"], e["new"]) for e in ev] == \
        [("draft", a, COMPONENT, None, '{"score":"7.50","status":"draft"}')]
    e = ev[0]
    assert (e["actor_id"], e["actor_role"], len(e["session"])) == (world["teacher"], "teacher", 8)
    assert e["request_id"] == r.headers["X-Request-Id"] and len(e["request_id"]) == 32
    start = head()
    teacher.post(f"{url}/publish")
    assert [(x["kind"], x["new"]) for x in events(start, "publish")] == [("publish", '{"score":"7.50","status":"published"}')]
    start = head()
    r = teacher.put(url, {"cells": [{"student_id": a, "component": COMPONENT, "score": 9}], "reason": "Yoxlamada səhv tapıldı"})
    assert r.status == 200
    change = events(start, "change")
    assert [(x["old"], x["new"], x["reason"]) for x in change] == \
        [('{"score":"7.50","status":"published"}', '{"score":"9.00","status":"published"}', "Yoxlamada səhv tapıldı")]
    audit = q("SELECT * FROM audit WHERE request_id=?", (r.headers["X-Request-Id"],))
    assert audit and audit[0]["ip"] == "127.0.0.1" and audit[0]["role"] == "teacher" and audit[0]["session"] == change[0]["session"]
    assert clean()


def test_attendance_exam_excuse_opening_import_and_finals_are_events_too(app_db, world):
    teacher = app_db.client("teacher")
    a, b = world["students"]
    lid = world["lessons"][0]
    start = head()
    assert teacher.put(f"/api/journal/lessons/{lid}/attendance", {"marks": {str(a): "absent"}, "all_present": 1}).status == 200
    ev = events(start, "attendance")
    assert [(x["lesson_id"], x["old"], x["new"]) for x in ev] == [(lid, f'{{"{a}":null,"{b}":null}}', f'{{"{a}":"absent","{b}":"present"}}')]

    c = store.connect()
    try:
        start = head()
        assert journal.excuse(c, world["teacher"], 99, a, [lid]) == [lid]
        c.commit()
        x = events(start, "excuse")
        assert [(e["user_id"], e["lesson_id"], e["new"], e["ref"]) for e in x] == [(a, lid, f'{{"{a}":"excused"}}', "request#99")]
        start = head()
        journal.put_exam_score(c, world["teacher"], world["course"], b, 40.0, 7, 1, "imtahan #7")
        c.commit()
        x = events(start, "exam")
        assert [(e["user_id"], e["new"], e["ref"]) for e in x] == [(b, '{"attempt_no":1,"exam_id":7,"score":"40.00","status":"published"}',
                                                                    "exam#7:exam")]
        c.commit()
    finally:
        c.close()

    start = head()
    for kind, src, rid in (("courses", "LG", world["course"]), ("users", "LGA", a)):
        run("INSERT INTO import_links(kind,source_system,source_id,row_id,source_hash,imported_at) VALUES(?,?,?,?,'-','x')",
            (kind, "old-sis", src, rid))
    data = f"courseSourcedId,userSourcedId,component,score,max,asOf\nLG,LGA,{COMPONENT},6,10,2026-10-01\n".encode()
    c = store.connect()
    try:
        refused = importer.run(c, "grades", "old-sis", "g.csv", data, user_id=world["teacher"], prefer_source=True)
        assert refused["updated"] == 0 and refused["conflicts"], "a published score: only with --allow-overwrite (Task 49, V7)"
        report = importer.run(c, "grades", "old-sis", "g.csv", data, user_id=world["teacher"], prefer_source=True, allow_overwrite=True,
                              reason="Köhnə sistemdə düzəldilmiş qiymət")
    finally:
        c.close()
    assert report["errors"] == [] and report["updated"] == 1, report
    x = events(start, "import")
    assert [(e["user_id"], e["actor_id"], e["old"], e["new"]) for e in x] == \
        [(a, world["teacher"], '{"score":"9.00","status":"published"}', '{"score":"6.00","status":"published"}')]
    assert x[0]["reason"].startswith("import:g.csv:")
    assert [e["kind"] for e in events(start) if e["kind"] != "import"] in ([], ["final"]), "a final grade follows the score, if any"

    head_user = q("SELECT * FROM users WHERE role='dept_head' AND status='active' LIMIT 1")[0]
    run("UPDATE courses SET department_id=? WHERE id=?", (head_user["department_id"], world["course"]))
    oid = run("INSERT INTO attendance_opening(student_id,course_id,term_id,held_hours,unexcused_hours,excused_hours,as_of,created_at,"
              "updated_at) VALUES(?,?,?,10,2,0,'2026-09-30','t','t')", (b, world["course"], world["term"]["id"]))
    start = head()
    c = store.connect()
    try:
        status, _ = journal.correct_opening(c, head_user, oid, {"held_hours": 10, "unexcused_hours": 4, "excused_hours": 0,
                                                                "reason": "Köhnə jurnal yoxlandı"})
        assert status == "ok"
        c.commit()
    finally:
        c.close()
    x = events(start, "opening")
    assert [(e["user_id"], e["old"], e["new"], e["reason"]) for e in x] == [
        (b, '{"as_of":"2026-09-30","excused_hours":0,"held_hours":10,"unexcused_hours":2}',
         '{"as_of":"2026-09-30","excused_hours":0,"held_hours":10,"unexcused_hours":4}', "Köhnə jurnal yoxlandı")]
    assert clean()


def test_thirty_cells_and_thirty_marks_pass_the_write_lock_guard(app_db, world):
    """ZEKA_TX_GUARD is on for the suite: a save that writes 30 events in one request stays under its limits."""
    admin, teacher = app_db.client("admin"), app_db.client("teacher")
    course = world["course"]
    grp = q("SELECT group_id FROM teaching_unit_groups WHERE unit_id=(SELECT id FROM teaching_units WHERE course_id=? LIMIT 1)", (course,))
    gid = grp[0]["group_id"] if grp else None
    sids = list(world["students"])
    for i in range(28):
        sid = admin.post("/api/directory/users", {"username": f"lg.x{i}", "full_name": f"Dəftər X{i}", "role": "student", "group_id": gid,
                                                  "student_no": f"LGX{i}"}).json["id"]
        admin.post(f"/api/directory/courses/{course}/enrollments", {"user_id": sid})
        sids.append(sid)
    r = teacher.put(f"/api/journal/courses/{course}/grades", {"cells": [{"student_id": s, "component": "Kollokvium 2", "score": 5}
                                                                        for s in sids]})
    assert r.status == 200, r.text
    day = store.now().date().isoformat()
    unit = q("SELECT id FROM teaching_units WHERE course_id=? LIMIT 1", (course,))[0]["id"]
    lid = run("INSERT INTO lessons(course_id,day,start,end,kind,unit_id,teacher_id,academic_hours,slot_day,slot_start) "
              "VALUES(?,?,'00:00','00:30','Mühazirə',?,?,2,?,'00:00')", (course, day, unit, world["teacher"], day))
    start = head()
    r = teacher.put(f"/api/journal/lessons/{lid}/attendance", {"marks": {str(s): "late" for s in sids}})
    assert r.status == 200, r.text
    assert [len(store.J(e["new"])) for e in events(start, "attendance")] == [30]


@pytest.mark.parametrize("col", [*journal_repo.EVENT_COLS, "mac"])
def test_every_column_is_in_the_mac_a_change_of_any_breaks_the_chain_at_that_event(db, col):
    """SA-08: a column outside the MAC would change without a trace; the sequence number, the time and the key id too."""
    db.commit()
    target = store.row(db, "SELECT seq FROM grade_events ORDER BY seq LIMIT 1 OFFSET 2")["seq"]
    guards = store.rows(db, "SELECT name, sql FROM sqlite_master WHERE type='trigger' AND tbl_name='grade_events'")
    db.execute("BEGIN IMMEDIATE")
    for g in guards:
        db.execute(f'DROP TRIGGER "{g["name"]}"')
    value = {"seq": 10 ** 9, "lesson_id": 77, "course_id": 77, "user_id": 77, "actor_id": 77}.get(col, "x")
    db.execute(f'UPDATE grade_events SET "{col}"=? WHERE seq=?', (value, target))    # nosec B608 - a column name of the table
    for g in guards:
        db.execute(g["sql"])
    db.commit()
    bad = chain_problems(db)
    if col == "seq":                                    # a renumbered event leaves a gap where it was, and is caught where it went
        assert bad[0] == target + 1 and 10 ** 9 in bad, bad[:3]
    else:
        assert bad and bad[0] == target, (col, bad[:3])
