"""Grade statements after the integrity review (Task 49 review: INT-R1, INT-R3 to INT-R7).

The world of test_statements.py (course VD-101, group VD-1: vd.a, vd.b, vd.c; VD-2: vd.d), built anew for this module. The
tests build on each other in order: the first sheet closes; a lesson cancelled after the close moves no closed attendance,
a correction included (R4); a retake sheet takes only its own attempt's exam and records an absence (R1); a correction of
attempt 1's cell leaves the retake's final lock and rows in place (R3); a student enrolled after the close submits no
draft (R6); a correction replaces the transcript it outdates (R5); an import's overwrite is told to the student (R7)."""
import json

import pytest

from tests.integration.test_statements import ask, build_world, cell, final, order, put, q, run, submit
from zeka.legacy import store
from zeka.modules.integration import importer
from zeka.modules.integrity import check
from zeka.modules.journal import domain


@pytest.fixture(scope="module")
def world(app_db):
    return build_world(app_db)


def check_now() -> dict:
    c = store.connect()
    try:
        return check.run(c)
    finally:
        c.close()


def findings(result) -> list:
    """The check's findings, but for the attendance marks the world's fixture wrote by SQL (no ledger event, on purpose)."""
    return [(name, f) for name, part in result["checks"].items() for f in part["findings"]
            if not (name == "state" and f.get("table") == "attendance" and f["problem"] == "no_event")]


def latest(sid, uid):
    return q("SELECT * FROM grade_statement_rows WHERE statement_id=? AND user_id=? ORDER BY rev DESC LIMIT 1", (sid, uid))[0]


def apply(world, **kw):
    r = ask(world, **kw)
    assert r.status == 200, r.text
    kid = r.json["id"]
    assert world["office"].post(f"/api/journal/corrections/{kid}/approve").status == 200
    r = world["ao"].post(f"/api/journal/corrections/{kid}/approve")
    assert r.status == 200 and r.json["status"] == "applied", r.text
    return kid


def lock_of(world, name, comp):
    r = q("SELECT statement_id FROM grade_locks WHERE user_id=? AND course_id=? AND component=?", (world["ids"][name], world["course"], comp))
    return r[0]["statement_id"] if r else None


def test_a_cancelled_lesson_after_the_close_moves_a_correction_s_final_by_the_corrected_cell_only(app_db, world):
    """INT-R4: the attendance a closed statement froze is never read again from the lessons."""
    t = world["teacher"]
    assert put(world, [("vd.a", "İmtahan", 40), ("vd.b", "İmtahan", 30), ("vd.c", "İmtahan", 20)]).status == 200
    assert t.post(f"/api/journal/courses/{world['course']}/grades/publish").status == 200
    assert submit(world).status == 200
    world["sheet"] = q("SELECT id FROM grade_statements WHERE course_id=? AND group_id=?", (world["course"], world["ga"]))[0]["id"]
    assert world["office"].post(f"/api/journal/statements/{world['sheet']}/close").status == 200
    assert world["admin"].post(f"/api/lessons/{world['lessons'][5]}/cancel", {"reason": "Sınaq üçün ləğv"}).status == 200
    assert order(world).status == 200
    b = world["ids"]["vd.b"]
    before, row1 = final(world, "vd.b"), latest(world["sheet"], b)
    apply(world, name="vd.b", key="Kollokvium 1", new=1)
    row2 = latest(world["sheet"], b)
    assert row2["rev"] == 2 and row2["attendance"] == row1["attendance"], "the frozen attendance stays"
    assert final(world, "vd.b")["score"] == before["score"] + 1 == row2["total"]


def test_a_retake_sheet_counts_only_its_own_attempt_and_records_an_absence(app_db, world):
    """INT-R1: attempt 1's exam score is no result of the retake; a student who does not come is marked absent."""
    office, t, b = world["office"], world["teacher"], world["ids"]["vd.b"]
    before = final(world, "vd.b")
    r = office.post(f"/api/journal/statements/{world['sheet']}/retake", {"student_ids": [b, world["ids"]["vd.c"]]})
    assert r.status == 200 and r.json["statement"]["attempt_no"] == 2, r.text
    world["retake"] = r.json["statement"]["id"]
    assert put(world, [("vd.c", "İmtahan", 45)]).status == 200
    assert t.post(f"/api/journal/courses/{world['course']}/grades/publish").status == 200
    r = submit(world)
    assert r.status == 409 and [x["student_id"] for x in r.json["students"]] == [b], "no result of this attempt"
    assert submit(world, absent=["vd.c"]).status == 400, "a score of this attempt is no absence"
    assert submit(world, absent=["vd.b"]).status == 200
    r = office.post(f"/api/journal/statements/{world['retake']}/close")
    assert r.status == 200, r.text
    row_ = latest(world["retake"], b)
    assert (row_["exam"], row_["total"], row_["result"]) == (None, None, "absent")
    assert json.loads(row_["cells"])["İmtahan"] is None, "attempt 1's score is not this sheet's"
    assert final(world, "vd.b") == before, "the earlier result stays in force"
    doc = q("SELECT data FROM documents WHERE id=?", (r.json["statement"]["document_id"],))[0]
    mine = next(x for x in json.loads(doc["data"])["rows"] if x["student_no"] == "VD.B")
    assert (mine["points"], mine["status"]) == (None, "absent")
    assert latest(world["retake"], world["ids"]["vd.c"])["exam"] == 45.0
    assert findings(check_now()) == []


def test_a_correction_of_attempt_1_leaves_the_retake_s_final_lock_and_rows_in_place(app_db, world):
    """INT-R3: the final stays locked by the retake's statement; attempt 1's row keeps its own exam; both documents are
    replaced; the nightly check stays clean (vd.c passed the retake, vd.b did not come)."""
    first, retake = world["sheet"], world["retake"]
    c_, b = world["ids"]["vd.c"], world["ids"]["vd.b"]
    docs = {s: q("SELECT document_id FROM grade_statements WHERE id=?", (s,))[0]["document_id"] for s in (first, retake)}
    apply(world, name="vd.c", key="Kollokvium 2", new=2)
    assert lock_of(world, "vd.c", "final") == lock_of(world, "vd.c", "İmtahan") == retake and lock_of(world, "vd.c", "Kollokvium 2") == first
    one, two = latest(first, c_), latest(retake, c_)
    assert one["exam"] == 20.0 and one["result"] in domain.RETAKE_RESULTS, "attempt 1 stays failed"
    assert two["exam"] == 45.0 and two["rev"] == 2 and final(world, "vd.c")["score"] == two["total"]
    for sid, old in docs.items():
        new = q("SELECT superseded_doc FROM documents WHERE id=?", (old,))[0]["superseded_doc"]
        assert new and new == q("SELECT document_id FROM grade_statements WHERE id=?", (sid,))[0]["document_id"], sid
    apply(world, name="vd.b", key="Kollokvium 2", new=3)
    assert lock_of(world, "vd.b", "final") == retake and latest(retake, b)["result"] == "absent"
    assert final(world, "vd.b")["score"] == latest(first, b)["total"], "the attempt that gave a result"
    assert findings(check_now()) == []


def test_a_student_enrolled_after_the_close_submits_no_draft_on_a_later_sheet(app_db, world):
    """INT-R6: a late student's cells are all open on the later sheet, so every one of them is checked for a draft."""
    admin, office, t = world["admin"], world["office"], world["teacher"]
    world["ids"]["vd.e"] = admin.post("/api/directory/users", {"username": "vd.e", "full_name": "Vedomost vd.e", "role": "student",
                                                               "group_id": world["ga"], "student_no": "VD.E"}).json["id"]
    admin.post(f"/api/directory/courses/{world['course']}/enrollments", {"user_id": world["ids"]["vd.e"]})
    r = office.post(f"/api/journal/statements/{world['sheet']}/retake", {"student_ids": [world["ids"]["vd.e"]]})
    assert r.status == 200, r.text
    late = r.json["statement"]["id"]
    assert put(world, [("vd.e", "İmtahan", 45)]).status == 200
    assert t.post(f"/api/journal/courses/{world['course']}/grades/publish").status == 200
    assert put(world, [("vd.e", "Kollokvium 1", 7)]).status == 200
    r = submit(world)
    assert r.status == 409 and r.json["students"] == [{"student_id": world["ids"]["vd.e"], "full_name": "Vedomost vd.e", "problem": "draft"}]
    assert t.post(f"/api/journal/courses/{world['course']}/grades/publish").status == 200
    assert submit(world).status == 200
    assert office.post(f"/api/journal/statements/{late}/close").status == 200
    assert cell(world, "vd.e", "Kollokvium 1")["status"] == "published"
    assert final(world, "vd.e")["score"] == latest(late, world["ids"]["vd.e"])["total"]


def test_a_correction_replaces_the_transcript_it_outdates(app_db, world):
    """INT-R5 (E10, B3): /verify of the transcript issued before the correction says «əvəz olunub» with the new number."""
    a = world["ids"]["vd.a"]
    c = store.connect()
    try:
        old = store.issue_document(c, "request", a, "Transkript", {"type": "transcript", "student": "Vedomost vd.a"}, world["ao_id"], "TR")
        other = store.issue_document(c, "request", a, "Arayış", {"type": "enrollment_certificate"}, world["ao_id"], "AR")
        c.commit()
    finally:
        c.close()
    apply(world, name="vd.a", key="Kollokvium 2", new=5)
    now = q("SELECT superseded_doc FROM documents WHERE id=?", (old["id"],))[0]["superseded_doc"]
    assert now, "the old transcript is replaced"
    new = q("SELECT * FROM documents WHERE id=?", (now,))[0]
    assert (new["kind"], json.loads(new["data"])["type"]) == ("request", "transcript")
    line = next(x for t in json.loads(new["payload"])["transcript"] for x in t["courses"] if x["name"] == "Vedomost sınağı")
    assert line["score"] == final(world, "vd.a")["score"]
    page = app_db.client().get(f"/verify/{old['verify_code']}").text
    assert "Sənəd əvəz olunub" in page and new["reg_no"] in page
    assert "Sənəd etibarlıdır" in app_db.client().get(f"/verify/{new['verify_code']}").text
    assert q("SELECT superseded_doc FROM documents WHERE id=?", (other["id"],))[0]["superseded_doc"] is None, "a certificate stays"
    assert findings(check_now()) == []


def test_an_import_that_overwrites_a_published_score_tells_the_student(app_db, world):
    """INT-R7 (I-16): the student hears of it as of the table's own change."""
    d = world["ids"]["vd.d"]
    assert put(world, [("vd.d", "Kollokvium 1", 5)]).status == 200
    assert world["teacher"].post(f"/api/journal/courses/{world['course']}/grades/publish").status == 200
    run("DELETE FROM notifications WHERE user_id=? AND kind='grade_change'", (d,))
    for kind, src, rid in (("courses", "VD", world["course"]), ("users", "VDD", d)):
        run("INSERT INTO import_links(kind,source_system,source_id,row_id,source_hash,imported_at) VALUES(?,?,?,?,'-','x')", (kind, "kts", src, rid))
    c = store.connect()
    try:
        rep = importer.run(c, "grades", "kts", "vd.csv", b"courseSourcedId,userSourcedId,component,score,max\nVD,VDD,Kollokvium 1,8,10\n",
                           user_id=world["ao_id"], prefer_source=True, allow_overwrite=True, reason="Köhnə sistemdəki düzgün bal")
    finally:
        c.close()
    assert rep["written"] and cell(world, "vd.d", "Kollokvium 1")["score"] == 8.0, rep
    notes = q("SELECT * FROM notifications WHERE user_id=? AND kind='grade_change'", (d,))
    assert len(notes) == 1 and "VD-101" in notes[0]["title"] and "8" not in notes[0]["title"] + notes[0]["body"]
