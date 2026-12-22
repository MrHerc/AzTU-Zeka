"""The integrity check (Task 49, I-24; SA-07, SA-09, SA-10, SA-12, SA-35): each of its seven checks passes a database the
application wrote and catches a change made behind its back, on a copy of the test database (the live one stays clean
for the next test); the command reads only, the job waits while an exam is open, exam-verify compares the journal.

The world, all written through the application: course IC-101 (group IC-1: ic.a, ic.b, ic.c) with two lessons marked,
an opening balance, published scores and its statement closed by the dean's office (a QR document, locks, frozen rows);
course IC-102, whose online exam ic.a and ic.b sat and the teacher released; a transcript of the demo student."""
import json
import os
import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest

import manage
from zeka.core import backup, clock, jobs, ledger
from zeka.legacy import periodic, store
from zeka.modules.exam import service as exam
from zeka.modules.integrity import check, export
from zeka.modules.integrity import service as integrity
from zeka.modules.journal import service as journal

KEYS = ["Sərbəst iş 1", "Sərbəst iş 2", "Laboratoriya / məşğələ", "Kollokvium 1", "Kollokvium 2", "İmtahan"]


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


def run_sql(sql, args=()):
    c = store.connect()
    try:
        cur = c.execute(sql, args)
        c.commit()
        return cur.lastrowid
    finally:
        c.close()


@pytest.fixture(scope="module")
def world(app_db):
    admin, teacher, office = app_db.client("admin"), app_db.client("teacher"), app_db.client("office")
    term = q("SELECT * FROM academic_terms WHERE active=1")[0]
    fac = q("SELECT scope_id FROM role_grants WHERE user_id=? AND role='office' AND scope_type='faculty' LIMIT 1", (office.user["id"],))[0]["scope_id"]
    dep = q("SELECT id FROM departments WHERE faculty_id=? LIMIT 1", (fac,))[0]["id"]
    grp = admin.post("/api/directory/groups", {"name": "IC-1", "year": 2025, "faculty_id": fac}).json["id"]
    ids, courses = {}, {}
    for code in ("IC-101", "IC-102"):
        courses[code] = admin.post("/api/directory/courses", {"code": code, "name": f"Yoxlama {code}", "credits": 5, "term_id": term["id"],
                                                              "teacher_id": teacher.user["id"], "department_id": dep}).json["id"]
    lec = admin.post("/api/directory/units", {"course_id": courses["IC-101"], "kind": "lecture", "teacher_id": teacher.user["id"]}).json["id"]
    admin.put(f"/api/directory/units/{lec}/groups", {"group_ids": [grp]})
    for n in ("ic.a", "ic.b", "ic.c"):
        ids[n] = admin.post("/api/directory/users", {"username": n, "full_name": f"Yoxlama {n}", "role": "student", "group_id": grp,
                                                     "student_no": n.upper()}).json["id"]
        for code in ("IC-101", "IC-102") if n != "ic.c" else ("IC-101",):
            admin.post(f"/api/directory/courses/{courses[code]}/enrollments", {"user_id": ids[n]})
    cid = courses["IC-101"]
    lessons = []
    for k in (0, 1):                                       # today's and yesterday's: within the teacher's 48 hours
        d = (store.now().date() - timedelta(days=k)).isoformat()
        lessons.append(run_sql("INSERT INTO lessons(course_id,day,start,end,kind,unit_id,teacher_id,academic_hours,slot_day,slot_start) "
                               "VALUES(?,?,'00:00','00:30','Mühazirə',?,?,2,?,'00:00')", (cid, d, lec, teacher.user["id"], d)))
    for lid in lessons:
        r = teacher.put(f"/api/journal/lessons/{lid}/attendance", {"marks": {str(ids["ic.b"]): "absent"}, "all_present": 2})
        assert r.status == 200, r.text
    c = store.connect()
    try:
        journal.import_opening(c, None, {"student_id": ids["ic.c"], "course_id": cid, "term_id": term["id"], "held_hours": 4,
                                         "unexcused_hours": 0, "excused_hours": 0, "as_of": (store.now().date() - timedelta(days=30)).isoformat()},
                               admin.user["id"], "köhnə sistemdən", store.iso(store.now()))
        c.commit()
    finally:
        c.close()
    cells = [{"student_id": ids[n], "component": k, "score": 3 if k != "İmtahan" else 30} for n in ("ic.a", "ic.b", "ic.c") for k in KEYS]
    assert teacher.put(f"/api/journal/courses/{cid}/grades", {"cells": cells}).status == 200
    assert teacher.post(f"/api/journal/courses/{cid}/grades/publish").status == 200
    assert teacher.post(f"/api/journal/courses/{cid}/groups/{grp}/submit", {"absent": []}).status == 200
    sheet = q("SELECT id FROM grade_statements WHERE course_id=?", (cid,))[0]["id"]
    r = office.post(f"/api/journal/statements/{sheet}/close")
    assert r.status == 200, r.text
    # the online exam of IC-102 (as tests/integration/test_exam_verify.py sits one)
    e_cid = courses["IC-102"]
    for i in range(4):
        run_sql("INSERT INTO questions(course_id,qtype,text,options,answer,unit,explanation,difficulty,topic,status,purpose,created_at) "
                "VALUES(?,'numeric',?,'[]',?,'','izah','Asan','Om','approved','exam','x')", (e_cid, f"yoxlama sualı {i}", str(i)))
    eid = teacher.post(f"/api/courses/{e_cid}/exams", {"title": "Yoxlama imtahanı", "day": store.now().date().isoformat(), "start": "00:01",
                                                       "end": "23:59", "duration_min": 60, "plan": [{"count": 3}]}).json["id"]
    assert teacher.post(f"/api/exams/{eid}/open").status == 200
    for n in ("ic.a", "ic.b"):
        s = app_db.client()
        assert s.post("/api/auth/demo", {"role": "student", "user": n}).status == 200
        assert s.post(f"/api/exams/{eid}/enter").status == 200
        for x in s.post(f"/api/exams/{eid}/start").json["questions"]:
            assert s.put(f"/api/exams/{eid}/answers/{x['id']}", {"value": "1"}).status == 200
        assert s.post(f"/api/exams/{eid}/submit").status == 200
    assert teacher.post(f"/api/exams/{eid}/close").status == 200
    assert teacher.post(f"/api/exams/{eid}/release").status == 200
    demo = app_db.client("student").user["id"]
    c = store.connect()
    try:
        doc = store.issue_document(c, "request", demo, "Transkript", {"type": "transcript"}, admin.user["id"], "TR")   # as r_services issues it
        c.commit()
    finally:
        c.close()
    return {"course": cid, "exam_course": e_cid, "exam": eid, "ids": ids, "sheet": sheet, "lessons": lessons, "transcript": doc["id"],
            "demo": demo, "teacher": teacher, "admin": admin}


@pytest.fixture
def copy(world, tmp_path):
    """A copy of the database as it is now: each tamper test changes only its copy."""
    src, path = store.connect(), tmp_path / "copy.db"
    dst = sqlite3.connect(path)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    c = sqlite3.connect(path, timeout=15)
    c.row_factory = sqlite3.Row
    yield c
    c.close()


def behind(c, sql, args=(), tables=()):
    """Someone with the database file: the tables' triggers dropped, the change, the triggers made again (same text)."""
    guards = [r for r in store.rows(c, "SELECT name, sql FROM sqlite_master WHERE type='trigger'") if not tables or
              store.row(c, "SELECT tbl_name FROM sqlite_master WHERE name=?", (r["name"],))["tbl_name"] in tables]
    for g in guards:
        c.execute(f'DROP TRIGGER "{g["name"]}"')
    c.execute(sql, args)
    for g in guards:
        c.execute(g["sql"])
    c.commit()


def found(result, name) -> list[dict]:
    return result["checks"][name]["findings"]


def problems(result, name) -> set[str]:
    return {f["problem"] for f in found(result, name)}


def live():
    c = store.connect()
    try:
        return check.run(c)
    finally:
        c.close()


# ---------------------------------------------------------------- clean
def test_a_database_the_application_wrote_passes_every_check(app_db, world):
    kinds = {r["kind"] for r in q("SELECT DISTINCT kind FROM grade_events")}
    assert {"genesis", "baseline", "draft", "publish", "attendance", "import", "final", "submit", "close", "exam", "scheme"} <= kinds, kinds
    r = live()
    assert r["status"] == "clean", json.dumps({k: v["findings"][:3] for k, v in r["checks"].items()}, ensure_ascii=False)
    assert {k: v["status"] for k, v in r["checks"].items()} == {"chain": "ok", "roots": "ok", "state": "ok", "finals": "ok", "exams": "ok",
                                                                "documents": "ok", "backup": "skipped"}
    assert r["head_seq"] == q("SELECT MAX(seq) n FROM grade_events")[0]["n"]


def test_the_pinned_guards_are_the_ones_a_fresh_database_has(app_db, world):
    c = store.connect()
    try:
        triggers, tables = check.schema_digest(c)
    finally:
        c.close()
    assert triggers == check.TRIGGERS and tables == check.TABLES, "a migration changed a guard: update check.TRIGGERS/TABLES on purpose"


# ---------------------------------------------------------------- 1. the chain
@pytest.mark.parametrize("what", ["changed", "removed", "key"])
def test_an_event_changed_or_removed_breaks_the_chain_at_its_place(world, copy, what):
    seq = copy.execute("SELECT seq FROM grade_events WHERE kind='publish' LIMIT 1").fetchone()[0]
    sql = {"changed": "UPDATE grade_events SET reason='saxta' WHERE seq=?", "removed": "DELETE FROM grade_events WHERE seq=?",
           "key": "UPDATE grade_events SET kid='zz' WHERE seq=?"}[what]
    behind(copy, sql, (seq,), ("grade_events",))
    r = check.run(copy)
    want = {"changed": {"mac"}, "removed": {"gap", "link"}, "key": {"unknown_key"}}[what]
    assert want <= problems(r, "chain") and r["status"] == "findings"
    assert min(f.get("seq", 0) for f in found(r, "chain")) == seq


@pytest.mark.parametrize("how", ["emptied", "dropped", "extra", "table"])
def test_a_guard_emptied_under_its_own_name_dropped_or_added_is_found(world, copy, how):
    if how == "emptied":
        copy.execute("DROP TRIGGER grades_locked_update")
        copy.execute("CREATE TRIGGER grades_locked_update BEFORE UPDATE ON grades WHEN 0 BEGIN SELECT RAISE(ABORT, 'statement_closed'); END")
        want = ("trigger_changed", "grades_locked_update")
    elif how == "dropped":
        copy.execute("DROP TRIGGER grade_events_no_delete")
        want = ("trigger_missing", "grade_events_no_delete")
    elif how == "extra":
        copy.execute("CREATE TRIGGER grades_quiet AFTER INSERT ON grades BEGIN SELECT 1; END")
        want = ("trigger_extra", "grades_quiet")
    else:
        copy.execute("ALTER TABLE grade_events ADD COLUMN note TEXT")
        want = ("table_changed", "grade_events")
    copy.commit()
    assert want in {(f["problem"], f["name"]) for f in found(check.run(copy), "chain")}


# ---------------------------------------------------------------- 2. the roots
def test_a_root_row_changed_or_a_root_not_in_the_chain_is_found(world, copy):
    rid = copy.execute("SELECT id FROM integrity_roots ORDER BY id LIMIT 1").fetchone()[0]
    behind(copy, "UPDATE integrity_roots SET mac=? WHERE id=?", ("f" * 64, rid), ("integrity_roots",))
    r = check.run(copy, root="0" * 64)
    assert {"anchor_differs", "root_not_in_chain"} <= problems(r, "roots")
    good = copy.execute("SELECT mac FROM grade_events ORDER BY seq DESC LIMIT 3").fetchall()[-1][0]
    assert "root_not_in_chain" not in problems(check.run(copy, root=good.upper()), "roots"), "any event's MAC is a root"


def test_the_tail_cut_between_two_daily_roots_is_caught_by_the_audit_export_s_head(world, copy, tmp_path, monkeypatch):
    """SA-07: three events, the export writes the head outside, someone removes the three events and puts the score back."""
    sink = tmp_path / "audit-sink"
    sink.mkdir(mode=0o700)
    monkeypatch.setenv("ZEKA_AUDIT_SINK", str(sink))
    uid, cid = world["ids"]["ic.a"], world["exam_course"]
    old = copy.execute("SELECT * FROM grades WHERE user_id=? AND course_id=? AND component='Kollokvium 1'", (uid, cid)).fetchone()
    assert old is None
    for v in (4, 5, 6):                                        # three drafts of an open course, through the service
        assert journal.save_grades(copy, {"id": world["teacher"].user["id"], "role": "teacher"}, cid,
                                   {"cells": [{"student_id": uid, "component": "Kollokvium 1", "score": v}]}, answer=False)[0] == "ok"
        copy.commit()
    assert export.run(copy).startswith("audit")
    head = copy.execute("SELECT MAX(seq) FROM grade_events").fetchone()[0]
    assert check.run(copy)["checks"]["roots"]["status"] == "ok"
    behind(copy, "DELETE FROM grade_events WHERE seq>?", (head - 3,), ("grade_events",))
    behind(copy, "DELETE FROM grades WHERE user_id=? AND course_id=? AND component='Kollokvium 1'", (uid, cid), ("grades",))
    r = check.run(copy)
    assert r["checks"]["chain"]["status"] == "ok" and r["checks"]["state"]["status"] == "ok", "the cut is consistent in the database"
    tail = [f for f in found(r, "roots") if f["problem"] == "beyond_head"]
    assert tail and tail[0]["source"].startswith("audit.jsonl") and tail[0]["seq"] == head


def test_the_outside_roots_file_is_chained_and_a_changed_line_is_found(world, copy, tmp_path, monkeypatch):
    sink = tmp_path / "roots-sink"
    sink.mkdir(mode=0o700)
    monkeypatch.setenv("ZEKA_INTEGRITY_SINK", str(sink))
    head = copy.execute("SELECT seq, mac FROM grade_events ORDER BY seq DESC LIMIT 1").fetchone()
    made = [integrity.anchor(copy, "close", head["seq"], head["mac"]) for _ in range(3)]
    assert not (sink / "roots.jsonl").exists(), "a root goes outside only once its act committed (Task 49 review)"
    copy.commit()
    assert integrity.sink_roots(copy, made) == 3
    assert check.run(copy)["checks"]["roots"]["status"] == "ok"
    lines = (sink / "roots.jsonl").read_text().splitlines()
    assert len(lines) == 3 and b"\r" not in (sink / "roots.jsonl").read_bytes()
    if os.name == "posix":                                      # Windows keeps no mode bits: the folder's own rights hold there
        assert (sink / "roots.jsonl").stat().st_mode & 0o777 == 0o600
    entry = json.loads(lines[1])
    entry["mac"] = "e" * 64
    (sink / "roots.jsonl").write_text("\n".join([lines[0], json.dumps(entry, sort_keys=True, separators=(",", ":")), lines[2]]) + "\n")
    assert {"anchor_differs", "sink_link"} <= problems(check.run(copy), "roots")
    (sink / "roots.jsonl").write_text("")
    assert "sink_missing" in problems(check.run(copy), "roots"), "the file the roots went to was emptied"


# ---------------------------------------------------------------- 3. the records against the replayed ledger
@pytest.mark.parametrize("what,table", [("grade", "grades"), ("new", "grades"), ("gone", "grades"), ("mark", "attendance"),
                                        ("opening", "attendance_opening"), ("final", "final_grades")])
def test_a_record_changed_added_or_removed_without_its_event_is_named(world, copy, what, table):
    a, cid = world["ids"]["ic.a"], world["course"]
    sql, args = {
        "grade": ("UPDATE grades SET score=4.5 WHERE user_id=? AND course_id=? AND component='Kollokvium 2'", (a, cid)),
        "new": ("INSERT INTO grades(user_id,course_id,component,score,max,updated_at,status,source) VALUES(?,?,'Gizli',9,10,'x','published','zeka')",
                (a, cid)),
        "gone": ("DELETE FROM grades WHERE user_id=? AND course_id=? AND component='Sərbəst iş 1'", (a, cid)),
        "mark": ("UPDATE attendance SET status='present' WHERE user_id=? AND lesson_id=?", (world["ids"]["ic.b"], world["lessons"][0])),
        "opening": ("UPDATE attendance_opening SET unexcused_hours=2 WHERE student_id=?", (world["ids"]["ic.c"],)),
        "final": ("UPDATE final_grades SET score=99, letter='A', passed=1 WHERE user_id=? AND course_id=?", (a, cid)),
    }[what]
    behind(copy, sql, args, (table,))
    r = check.run(copy)
    hit = [f for f in found(r, "state") if f["table"] == table]
    want = {"grade": "differs", "new": "no_event", "gone": "row_missing", "mark": "differs", "opening": "differs", "final": "differs"}[what]
    assert hit and hit[0]["problem"] == want, found(r, "state")
    if want == "differs":
        assert hit[0]["event_seq"] and hit[0]["event_at"], "the last write the ledger knows: who and when"
    assert r["checks"]["chain"]["status"] == "ok", "nothing in the chain itself changed"


def test_a_removed_lock_of_a_closed_statement_is_found(world, copy):
    behind(copy, "DELETE FROM grade_locks WHERE user_id=? AND course_id=? AND component='final'", (world["ids"]["ic.a"], world["course"]),
           ("grade_locks",))
    hit = [f for f in found(check.run(copy), "state") if f["problem"] == "lock_missing"]
    assert hit == [{"problem": "lock_missing", "user_id": world["ids"]["ic.a"], "course_id": world["course"], "component": "final",
                    "statement_id": world["sheet"]}]


def test_a_closed_statement_set_back_to_open_with_its_locks_removed_is_found(world, copy):
    """SEC-INT-1 (SA-09, SA-10): the statement's state and its locks are replayed from the ledger's own events, so the
    reopening is found even with every trigger made again byte for byte; a lock with no event is found too."""
    sid = world["sheet"]
    behind(copy, "UPDATE grade_statements SET status='open', closed_at=NULL, closed_by=NULL, submitted_at=NULL, submitted_by=NULL "
                 "WHERE id=?", (sid,), ("grade_statements",))
    behind(copy, "DELETE FROM grade_locks WHERE statement_id=?", (sid,), ("grade_locks",))
    behind(copy, "INSERT INTO grade_locks(user_id,course_id,component,statement_id,locked_at) VALUES(?,?,'İmtahan',?,'x')",
           (world["ids"]["ic.a"], world["exam_course"], sid), ("grade_locks",))
    r = check.run(copy)
    state = found(r, "state")
    assert r["status"] == "findings" and r["checks"]["chain"]["status"] == "ok"
    reopened = [f for f in state if f["problem"] == "statement_reopened"]
    assert len(reopened) == 1 and reopened[0]["statement_id"] == sid and reopened[0]["event_seq"], "the close event: who and when"
    assert len([f for f in state if f["problem"] == "lock_missing" and f["statement_id"] == sid]) == 3 * (len(KEYS) + 2)
    assert [f["component"] for f in state if f["problem"] == "lock_unknown"] == ["İmtahan"]


def test_a_closed_term_reopened_or_a_term_closed_without_its_event_is_found(world, copy):
    """SEC-INT-1: academic_terms.closed_at against the ledger's ``term_close`` events."""
    from zeka.modules.journal import statements
    office = store.row(copy, "SELECT u.* FROM users u JOIN role_grants g ON g.user_id=u.id WHERE g.role='academic_office' AND g.scope_id IS NULL "
                             "LIMIT 1")
    office = {**office, "role": "academic_office"}
    term = store.row(copy, "SELECT id FROM academic_terms WHERE teaching_start>(SELECT teaching_start FROM academic_terms WHERE active=1) "
                           "ORDER BY teaching_start LIMIT 1")["id"]
    assert statements.close_term(copy, office, term)[0] == "ok"
    copy.commit()
    assert not [f for f in found(check.run(copy), "state") if f["problem"].startswith("term")]
    behind(copy, "UPDATE academic_terms SET closed_at=NULL, closed_by=NULL WHERE id=?", (term,), ("academic_terms",))
    other = store.row(copy, "SELECT id FROM academic_terms WHERE closed_at IS NULL AND id<>? LIMIT 1", (term,))["id"]
    behind(copy, "UPDATE academic_terms SET closed_at='2026-01-01T00:00:00' WHERE id=?", (other,), ("academic_terms",))
    hit = {(f["problem"], f["term_id"]) for f in found(check.run(copy), "state") if f["problem"].startswith("term")}
    assert hit == {("term_reopened", term), ("term_close_unknown", other)}


# ---------------------------------------------------------------- 4. the final grades
def test_a_closed_final_differing_from_its_frozen_row_and_an_open_one_from_its_scheme_are_found(world, copy):
    behind(copy, "UPDATE grade_statement_rows SET total=99 WHERE statement_id=? AND user_id=?", (world["sheet"], world["ids"]["ic.a"]),
           ("grade_statement_rows",))
    r = check.run(copy)
    assert {"closed_differs"} <= problems(r, "finals") and r["checks"]["state"]["status"] == "ok"
    snap = copy.execute("SELECT term_id, scheme FROM grading_snapshots WHERE course_id=?", (world["exam_course"],)).fetchone()
    scheme = json.loads(snap["scheme"])
    scheme["grading"]["components"] = scheme["grading"]["components"][1:]          # one component quietly left out
    copy.execute("UPDATE grading_snapshots SET scheme=? WHERE term_id=? AND course_id=?", (json.dumps(scheme), snap["term_id"], world["exam_course"]))
    copy.commit()
    assert any(f["course_id"] == world["exam_course"] for f in found(check.run(copy), "finals"))


# ---------------------------------------------------------------- 5. the exams' own chains
def test_an_online_exam_score_changed_in_the_journal_differs_from_the_exam_s_chain(world, copy, capsys):
    cell = copy.execute("SELECT score FROM grades WHERE user_id=? AND course_id=? AND exam_id=?",
                        (world["ids"]["ic.a"], world["exam_course"], world["exam"])).fetchone()
    assert cell is not None
    behind(copy, "UPDATE grades SET score=score+5 WHERE user_id=? AND course_id=? AND exam_id=?",
           (world["ids"]["ic.a"], world["exam_course"], world["exam"]), ("grades",))
    hit = found(check.run(copy), "exams")
    assert hit and hit[0]["problem"] == "journal_differs" and hit[0]["user_id"] == world["ids"]["ic.a"] and hit[0]["exam"] == cell["score"]
    v = exam.verify(copy, world["exam"])
    assert [p["problem"] for p in v["problems"]] == ["journal_differs"], v["problems"]


def test_exam_verify_compares_the_journal_and_fails_on_a_changed_cell(world, monkeypatch, tmp_path, copy, capsys):
    assert manage.main(["exam-verify", str(world["exam"])]) == 0
    behind(copy, "UPDATE grades SET score=score+1 WHERE course_id=? AND exam_id=?", (world["exam_course"], world["exam"]), ("grades",))
    copy.close()
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "copy.db")
    capsys.readouterr()
    assert manage.main(["exam-verify", str(world["exam"])]) == 1
    assert "JOURNAL student" in capsys.readouterr().out


# ---------------------------------------------------------------- 6. the QR documents
def test_a_changed_document_or_a_statement_or_transcript_no_longer_matching_is_found(world, copy):
    doc = copy.execute("SELECT document_id FROM grade_statements WHERE id=?", (world["sheet"],)).fetchone()[0]
    copy.execute("UPDATE documents SET payload=replace(payload, 'IC-101', 'IC-999') WHERE id=?", (doc,))
    copy.commit()
    assert "payload_changed" in problems(check.run(copy), "documents")
    behind(copy, "UPDATE final_grades SET score=score+1 WHERE user_id=? AND course_id IS NULL", (world["demo"],), ("final_grades",))
    assert "transcript_differs" in problems(check.run(copy), "documents")


def test_a_statement_row_changed_after_its_document_is_found(world, copy):
    behind(copy, "UPDATE grade_statement_rows SET letter='A' WHERE statement_id=? AND user_id=?", (world["sheet"], world["ids"]["ic.b"]),
           ("grade_statement_rows",))
    hit = [f for f in found(check.run(copy), "documents") if f["problem"] == "statement_differs"]
    assert hit and hit[0]["student_no"] == "IC.B"


# ---------------------------------------------------------------- 7. the latest backup
@pytest.fixture
def backed_up(world, tmp_path, monkeypatch):
    key = tmp_path / "backup.key"
    key.write_text("k" * 10 + "Qm9vay1rZXktZm9yLXRlc3RzLW9ubHktMjAyNg==\n")
    key.chmod(0o600)
    dest = tmp_path / "backups"
    backup.create(store.DB_PATH, store.UPLOADS, dest, str(key))
    monkeypatch.setenv("BACKUP_DIR", str(dest))
    monkeypatch.setenv("BACKUP_KEY_FILE", str(key))
    return dest


def test_the_latest_backup_is_a_prefix_of_the_live_chain_and_holds_the_same_closed_rows(world, backed_up, copy, monkeypatch):
    r = check.run(copy)
    assert r["checks"]["backup"]["status"] == "ok" and r["checks"]["backup"]["note"].startswith("zeka-")
    seen = []
    real = store.connect_ro

    def spy(path=None, immutable=False):
        c = real(path, immutable)
        seen.append((Path(path).parent, c))
        return c
    monkeypatch.setattr(store, "connect_ro", spy)
    behind(copy, "DELETE FROM grade_events WHERE seq>(SELECT MAX(seq)-2 FROM grade_events)", (), ("grade_events",))
    behind(copy, "UPDATE grade_statement_rows SET total=1 WHERE statement_id=?", (world["sheet"],), ("grade_statement_rows",))
    assert {"backup_ahead", "statement_row_differs"} <= problems(check.run(copy), "backup")
    folder, conn = seen[-1]
    assert not folder.exists(), "SA-35: the decrypted copy is removed"
    assert store.DATA.resolve() not in folder.resolve().parents


def test_where_the_backup_key_is_not_the_nightly_check_skips_and_the_backup_job_compares(world, backed_up, copy, tmp_path, monkeypatch,
                                                                                         capsys):
    """Task 49 review: the web container never holds the backup key (infra/compose.yml): its nightly check skips check 7
    with a note (no false critical alert); the backup job, which holds it, compares the newest set with the live ledger
    before it makes the next, and a set that is no longer a prefix is a critical alert."""
    key = os.environ["BACKUP_KEY_FILE"]
    monkeypatch.setenv("BACKUP_KEY_FILE", str(tmp_path / "not-here.key"))
    part = check.run(copy)["checks"]["backup"]
    assert (part["status"], part["note"]) == ("skipped", "BACKUP_KEY_FILE is not readable here")
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "copy.db")
    assert manage.compare_previous_backup(backed_up, key) == 0 and "backup vs live: ok" in capsys.readouterr().out
    behind(copy, "DELETE FROM grade_events WHERE seq>(SELECT MAX(seq)-2 FROM grade_events)", (), ("grade_events",))
    assert manage.compare_previous_backup(backed_up, key) == 6
    assert copy.execute("SELECT severity FROM integrity_alerts WHERE rule='check_backup'").fetchone()[0] == "critical"


def test_two_writers_never_append_the_same_root_outside(world, copy, tmp_path, monkeypatch):
    """Task 49 review: a root goes outside after its commit, claimed under the write lock: a request's after(), the job
    runner and another worker never write it twice (a second line would break the file's chain)."""
    sink = tmp_path / "roots-two"
    sink.mkdir(mode=0o700)
    monkeypatch.setenv("ZEKA_INTEGRITY_SINK", str(sink))
    head = copy.execute("SELECT seq, mac FROM grade_events ORDER BY seq DESC LIMIT 1").fetchone()
    rid = integrity.anchor(copy, "close", head["seq"], head["mac"])
    copy.commit()
    other = sqlite3.connect(tmp_path / "copy.db", timeout=15)
    other.row_factory = sqlite3.Row
    try:
        assert integrity.sink_roots(copy, [rid]) == 1 and integrity.sink_roots(other, [rid]) == 0
    finally:
        other.close()
    assert len((sink / "roots.jsonl").read_text().splitlines()) == 1


def test_a_comparison_that_fails_never_stops_the_day_s_backup(world, backed_up, tmp_path, monkeypatch):
    def broken(dest, key):
        raise OSError("disk")
    monkeypatch.setattr(manage, "compare_previous_backup", broken)
    dest = tmp_path / "next"
    assert manage.run_backup(dest, os.environ["BACKUP_KEY_FILE"], "") == 6, "reported"
    assert len(backup.sets(dest)) == 1, "and the backup is made"


def test_the_decrypted_backup_is_read_only_and_removed_even_when_the_check_fails(world, backed_up, copy, monkeypatch):
    made = []
    real = backup.decrypt_db

    def failing(enc, folder, key_file):
        made.append(folder)
        db = real(enc, folder, key_file)
        b = store.connect_ro(db, immutable=True)
        try:
            with pytest.raises(sqlite3.OperationalError):
                b.execute("DELETE FROM grade_events")
        finally:
            b.close()
        raise backup.BackupError("broken on purpose")
    monkeypatch.setattr(backup, "decrypt_db", failing)
    r = check.run(copy)
    assert "check_error" in problems(r, "backup") and made and not made[0].exists()


# ---------------------------------------------------------------- the command and the job
def test_the_command_reads_only_and_exits_0_clean_1_on_a_finding_2_without_database_or_key(world, copy, tmp_path, monkeypatch, capsys):
    assert manage.main(["integrity-check"]) == 0
    out = capsys.readouterr().out
    assert "CLEAN" in out and "backup     skipped" in out
    assert manage.main(["integrity-check", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "clean"
    behind(copy, "UPDATE grades SET score=1 WHERE user_id=? AND course_id=? AND component='Kollokvium 1'", (world["ids"]["ic.c"], world["course"]),
           ("grades",))
    copy.close()
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "copy.db")
    assert manage.main(["integrity-check"]) == 1
    assert "state      findings" in capsys.readouterr().out
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "none.db")
    assert manage.main(["integrity-check"]) == 2 and not (tmp_path / "none.db").exists()
    keyless = tmp_path / "keyless"
    keyless.mkdir()
    monkeypatch.setattr(store, "DATA", keyless)
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "copy.db")
    assert manage.main(["integrity-check"]) == 2, "a demo database without its key: nothing to verify with, never a new key"
    assert not (keyless / ledger.DEMO_NAME).exists()
    ro = store.connect_ro(tmp_path / "copy.db")
    try:
        with pytest.raises(sqlite3.OperationalError):
            ro.execute("INSERT INTO audit(ts, action) VALUES('x', 'y')")
    finally:
        ro.close()


def test_the_job_waits_while_an_exam_is_open_then_records_the_check_and_alerts_its_findings(world, copy, monkeypatch):
    job = jobs.REGISTRY["integrity.check"]
    assert job.at is not None and (job.at.hour, job.at.minute) == (3, 0)
    monkeypatch.setitem(jobs.REGISTRY, "integrity.check", job)
    copy.execute("UPDATE exams SET status='open' WHERE id=?", (world["exam"],))
    copy.commit()
    t0 = store.now()
    now = clock.now()
    assert jobs.run_due(copy, "t", now, names=["integrity.check"]) == [("integrity.check", "waiting")]
    assert jobs.run_due(copy, "t", now + timedelta(minutes=10), names=["integrity.check"]) == [], "tried again after 30 minutes"
    copy.execute("UPDATE exams SET status='released' WHERE id=?", (world["exam"],))
    copy.commit()
    assert jobs.run_due(copy, "t", now + timedelta(minutes=31), names=["integrity.check"]) == [("integrity.check", "ok")]
    rec = copy.execute("SELECT * FROM integrity_checks ORDER BY id DESC LIMIT 1").fetchone()
    assert rec["status"] == "clean" and json.loads(rec["summary"])["chain"]["status"] == "ok" and rec["head_seq"]
    behind(copy, "UPDATE attendance SET status='absent' WHERE lesson_id=? AND user_id=?", (world["lessons"][1], world["ids"]["ic.a"]),
           ("attendance",))
    out = periodic.integrity_check(copy)
    copy.commit()
    assert "findings" in out and "state 1" in out, out
    alert = copy.execute("SELECT * FROM integrity_alerts WHERE rule='check_state' ORDER BY id DESC LIMIT 1").fetchone()
    assert alert and alert["severity"] == "critical" and alert["first_at"] >= store.iso(t0)
    runs = [dict(r) for r in copy.execute("SELECT status FROM integrity_checks ORDER BY id")]
    assert [r["status"] for r in runs][-2:] == ["clean", "findings"]
    with pytest.raises(sqlite3.IntegrityError):
        copy.execute("DELETE FROM integrity_checks")


def test_the_routes_show_the_runs_and_the_roots_to_the_office_leadership_and_the_administrator(app_db, world, registrar, leader, admin, teacher):
    c = store.connect()
    try:
        rid = integrity.record_check(c, check.run(c))
        c.commit()
    finally:
        c.close()
    r = registrar.get("/api/integrity/runs")
    assert r.status == 200 and r.json["items"][0]["id"] == rid and r.json["items"][0]["summary"]["chain"]["status"] == "ok"
    one = registrar.get(f"/api/integrity/runs/{rid}").json
    assert one["status"] == "clean" and "checks" in one["findings"]
    assert registrar.get("/api/integrity/runs/999999").status == 404
    roots = admin.get("/api/integrity/roots").json["items"]
    assert roots and {"day", "kind", "seq", "mac", "sent_at", "sink_at"} <= set(roots[0])
    assert leader.get("/api/integrity/runs").status == 200 and teacher.get("/api/integrity/roots").status == 403


def test_a_check_that_cannot_finish_is_one_open_alert_and_the_job_s_failure(world, copy, monkeypatch):
    def broken(c, **kw):
        raise RuntimeError("the ledger's key cannot be read")
    monkeypatch.setattr(check, "run", broken)
    for _ in range(2):
        with pytest.raises(RuntimeError):
            periodic.integrity_check(copy)
        copy.rollback()
    got = [dict(r) for r in copy.execute("SELECT * FROM integrity_alerts WHERE rule='check_failed'")]
    assert len(got) == 1 and got[0]["severity"] == "high" and "RuntimeError" in got[0]["detail"], "one alert for a run of failures"
    copy.execute("UPDATE integrity_alerts SET ack_by=1, ack_at='2026-11-19T10:00:00', ack_note='Açar yenidən quraşdırıldı' WHERE rule='check_failed'")
    copy.commit()
    with pytest.raises(RuntimeError):
        periodic.integrity_check(copy)
    assert copy.execute("SELECT COUNT(*) FROM integrity_alerts WHERE rule='check_failed'").fetchone()[0] == 2, "a new failure after the ack"
