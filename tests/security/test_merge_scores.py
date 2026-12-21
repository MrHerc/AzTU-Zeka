"""The final checks' findings on classwork's scores in the grade journal (SEC-MRG-A..D, F1, F4, F5): a published cell
holds the returned works only, whoever publishes; classwork moves a published cell only when a returned score moves,
and a value it did not write changes with the teacher's reason only; the nightly check binds a work to its student,
course and component."""
import pytest

from tests.integration.classfix import assignment, build_class, q, run, uid
from zeka.legacy import store

COMP = "Sərbəst iş 1"


@pytest.fixture(scope="module")
def k(app_db):
    return build_class(app_db, "CW-MRG2")


def cell(student: int, course: int) -> dict | None:
    got = q("SELECT score, status FROM grades WHERE user_id=? AND course_id=? AND component=?", (student, course, COMP))
    return got[0] if got else None


def shown(client, course: int) -> list:
    """The scores the student reads of the course on «Qiymətlərim»."""
    return [i["score"] for x in client.get("/api/grades").json["courses"] if x["id"] == course for i in x["items"]]


def test_publishing_the_journal_never_shows_a_work_not_returned(k):
    """SEC-MRG-A: the seminar teacher grades without returning; the lead teacher's «Dərc et» publishes the returned works'
    total (none yet), never the draft's; the return then shows the score with the fixed reason, no typed one."""
    lead, ta, me, course = k["lead"], k["ta"], uid("aysel"), k["course"]
    a = assignment(lead, course, title="Sərbəst iş", component=COMP)["id"]
    sid = k["s1"].post(f"/api/assignments/{a}/submit", {"text": "Həll"}).json["id"]
    assert ta.post(f"/api/submissions/{sid}/grade", {"version_no": 1, "score": 2.5}).status == 200
    assert cell(me, course) == {"score": 2.5, "status": "draft"}, "the teacher's own view holds it"
    r = lead.post(f"/api/journal/courses/{course}/grades/publish")
    assert r.status == 200, r.text
    assert cell(me, course) == {"score": None, "status": "published"}
    assert 2.5 not in shown(k["s1"], course)
    assert ta.post(f"/api/submissions/{sid}/return").status == 200
    assert cell(me, course) == {"score": 2.5, "status": "published"} and 2.5 in shown(k["s1"], course)
    assert q("SELECT old_score, new_score, reason FROM grade_changes WHERE user_id=? AND course_id=? ORDER BY id DESC LIMIT 1",
             (me, course)) == [{"old_score": None, "new_score": 2.5, "reason": "Tapşırıq: Sərbəst iş"}]


def test_a_return_over_a_score_typed_in_the_journal_needs_the_teacher_s_reason(k):
    """SEC-MRG-B, SEC-MRG-C, F1: the lead teacher types 4 over the published 2.5. Grading another work (not returned)
    needs no reason and leaves the 4 (F1, C); returning it would replace a value classwork did not write, so it asks the
    reason (code reason_required: the page's dialog asks it) and writes nothing until it has one."""
    lead, ta, me, course = k["lead"], k["ta"], uid("aysel"), k["course"]
    r = lead.put(f"/api/journal/courses/{course}/grades", {"cells": [{"student_id": me, "component": COMP, "score": 4}],
                                                            "reason": "Kollokviumda əlavə cavab verdi"})
    assert r.status == 200, r.text
    a = assignment(lead, course, title="Lab", component=COMP)["id"]
    sid = k["s1"].post(f"/api/assignments/{a}/submit", {"text": "Lab"}).json["id"]
    r = ta.post(f"/api/submissions/{sid}/grade", {"version_no": 1, "score": 1})
    assert r.status == 200, r.text
    assert cell(me, course) == {"score": 4.0, "status": "published"}, "a work not returned moves no published total"
    before = q("SELECT MAX(id) n FROM grade_changes")[0]["n"]
    r = ta.post(f"/api/submissions/{sid}/return", {})
    assert r.status == 400 and r.json.get("code") == "reason_required", r.text
    assert cell(me, course) == {"score": 4.0, "status": "published"} and q("SELECT MAX(id) n FROM grade_changes")[0]["n"] == before
    assert q("SELECT returned_at FROM submissions WHERE id=?", (sid,)) == [{"returned_at": None}], "the return rolled back"
    r = ta.post(f"/api/assignments/{a}/return", {"reason": "Laboratoriya işi jurnala köçürülür"})
    assert r.status == 200 and r.json["returned"] == 1, r.text
    assert cell(me, course) == {"score": 3.5, "status": "published"}
    assert q("SELECT old_score, new_score, reason FROM grade_changes WHERE user_id=? AND course_id=? ORDER BY id DESC LIMIT 1",
             (me, course)) == [{"old_score": 4.0, "new_score": 3.5, "reason": "Laboratoriya işi jurnala köçürülür · Tapşırıq: Lab"}]


def test_a_work_moved_to_another_student_or_component_behind_the_application_is_found(app_db, k):
    """SEC-MRG-D: a work's ledger event names its student, course and component; a row moved to another student (or its
    assignment to another component) behind the application is a finding, though its score is as the ledger holds it."""
    from zeka.modules.integrity import check
    lead, course = k["lead"], k["course"]
    a = assignment(lead, course, title="Köçürmə", component="Kollokvium 1")["id"]
    s2, s3 = uid("s002"), uid("s003")
    for who, score in ((s2, 3), (s3, 0)):
        assert lead.post(f"/api/assignments/{a}/students/{who}/grade", {"version_no": 0, "score": score}).status == 200
    ids = {r["student_id"]: r["id"] for r in q("SELECT id, student_id FROM submissions WHERE assignment_id=?", (a,))}

    def works() -> set:
        c = store.connect()
        try:
            return {(f["problem"], f["submission_id"]) for f in check.run(c)["checks"]["state"]["findings"] if f.get("table") == "submissions"}
        finally:
            c.close()

    def owners(x: int, y: int) -> None:                 # (assignment, student) is unique: through a free id
        run("UPDATE submissions SET student_id=-1 WHERE id=?", (ids[s2],))
        run("UPDATE submissions SET student_id=? WHERE id=?", (y, ids[s3]))
        run("UPDATE submissions SET student_id=? WHERE id=?", (x, ids[s2]))
    assert works() == set()
    owners(s3, s2)
    try:
        assert works() == {("differs", ids[s2]), ("differs", ids[s3])}
    finally:
        owners(s2, s3)
    assert works() == set()
    run("UPDATE assignments SET component='Kollokvium 2' WHERE id=?", (a,))
    try:
        assert works() == {("differs", ids[s2]), ("differs", ids[s3])}, "a component changed behind the application"
    finally:
        run("UPDATE assignments SET component='Kollokvium 1' WHERE id=?", (a,))


def test_a_prerequisite_s_name_is_translated_and_a_due_notice_names_the_course_s_code(app_db, k):
    """F4: a registry course's name is translated as it is on every other page (the syllabus around it is not). F5: a due
    time's notice names the course by its code, as the other notices of classwork do, never half in Azerbaijani."""
    teacher = app_db.client("teacher", lang="en")
    cid = teacher.get("/api/courses").json[0]["id"]
    got = teacher.get(f"/api/syllabi/{cid}").json
    if not got.get("latest"):                           # the editor's first draft, not saved yet
        got = {"latest": teacher.post(f"/api/syllabi/{cid}/draft").json}
    names = [x["name"] for v in (got.get("latest"), got.get("published")) if v for x in v["data"].get("prerequisites", [])
             if isinstance(x, dict) and x.get("name")]
    assert names and not [n for n in names if set(n) & set("əğıöüçşİ")], names
    run("UPDATE courses SET name='Fizika I: Mexanika' WHERE id=?", (k["course"],))     # a name the catalogue knows
    last = q("SELECT COALESCE(MAX(id), 0) n FROM notifications")[0]["n"]
    assert assignment(k["lead"], k["course"], title="Bildiriş", component="Sərbəst iş 2")["id"]
    told = [n["body"] for n in app_db.client("student", lang="en").get("/api/notifications").json["items"] if n["id"] > last]
    assert told and all(b.startswith("CW-MRG2 · due ") for b in told), told      # the course's code, as the other notices
