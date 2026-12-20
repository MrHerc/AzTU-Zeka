"""The programs merged (Task 49 SA-37, Task 50 SA-63): a classwork score reaches the journal only through journal.service,
as a ledger event, and a submitted statement refuses it there with the journal's own code; classwork's notices carry no
score, feedback or teacher (SA-28); an administrator reaches no classwork, not with a grant written behind the
application either, and a unit's new teacher is audited and an integrity alert."""
import json
import re
from pathlib import Path

import pytest

from tests.integration.classfix import assignment, build_class, q, uid
from tests.security.test_grade_integrity import _drop, _no_guards

MATRIX = json.loads((Path(__file__).parent / "matrix.json").read_text(encoding="utf-8"))
CLASSWORK = [k for k in MATRIX if any(p in k for p in ("/assignments", "/submissions", "/classwork/", "/api/me/work", "/api/classes", "/posts"))]


@pytest.fixture(scope="module")
def k(app_db):
    k = build_class(app_db, "CW-MRG")
    a = assignment(k["lead"], k["course"], title="Birləşmə yoxlaması")["id"]
    subs = {}
    for who in ("s1", "s3"):
        r = k[who].post(f"/api/assignments/{a}/submit", {"text": "Həll: R = U / I"})
        assert r.status == 200, r.text
        subs[who] = r.json["id"]
    return {**k, "a": a, "subs": subs}


def events(student: int, course: int) -> list[dict]:
    return q("SELECT kind, actor_id, component FROM grade_events WHERE user_id=? AND course_id=? ORDER BY seq", (student, course))


def test_a_classwork_score_is_a_ledger_event_and_a_submitted_statement_refuses_it(k):
    lead, course, s1, s3 = k["lead"], k["course"], uid("aysel"), uid("s003")
    r = lead.post(f"/api/submissions/{k['subs']['s1']}/grade", {"version_no": 1, "score": 2.5, "feedback": "Yaxşıdır"})
    assert r.status == 200, r.text
    assert events(s1, course)[-1] == {"kind": "draft", "actor_id": lead.user["id"], "component": "Sərbəst iş 2"}
    g3 = k["groups"][2]
    r = lead.post(f"/api/journal/courses/{course}/groups/{g3}/submit", {"absent": [s3]})
    assert r.status == 200, r.text
    before = events(s3, course)
    r = lead.post(f"/api/submissions/{k['subs']['s3']}/grade", {"version_no": 1, "score": 2})
    assert r.status == 403 and r.json.get("code"), r.text                     # the journal's refusal, with its code
    assert events(s3, course) == before, "nothing reached the ledger"
    assert q("SELECT score, graded_at FROM submissions WHERE id=?", (k["subs"]["s3"],)) == [{"score": None, "graded_at": None}], \
        "classwork's own row rolled back with it"
    assert not q("SELECT 1 FROM grades WHERE user_id=? AND course_id=? AND component='Sərbəst iş 2'", (s3, course))


def test_a_returned_score_tells_the_student_no_score_feedback_or_teacher(k):
    """SA-28 on classwork: the notice, its e-mail and its push name the work and the course, never what was given or by whom."""
    lead, s1 = k["lead"], uid("aysel")
    last = q("SELECT COALESCE(MAX(id), 0) n FROM notifications")[0]["n"]
    mails = q("SELECT COALESCE(MAX(id), 0) n FROM outbox")[0]["n"]
    pushes = q("SELECT COALESCE(MAX(id), 0) n FROM push_outbox")[0]["n"]
    assert lead.post(f"/api/submissions/{k['subs']['s1']}/grade",
                     {"version_no": 1, "score": 2.75, "feedback": "Üçüncü məsələ səhvdir", "reason": "Yenidən baxıldı"}).status == 200
    assert lead.post(f"/api/submissions/{k['subs']['s1']}/return").status == 200
    told = [json.dumps(r, ensure_ascii=False) for r in
            q("SELECT * FROM notifications WHERE id>? AND user_id=?", (last, s1)) + q("SELECT * FROM outbox WHERE id>?", (mails,))
            + q("SELECT * FROM push_outbox WHERE id>?", (pushes,))]
    assert q("SELECT 1 FROM notifications WHERE id>? AND user_id=? AND kind='grade'", (last, s1)), "the student is told"
    teacher = q("SELECT full_name FROM users WHERE id=?", (lead.user["id"],))[0]["full_name"]
    for bad in ("2.75", "2,75", "Üçüncü məsələ", "Yenidən baxıldı", teacher):
        assert not [t for t in told if bad in t], bad


def test_an_administrator_reaches_no_classwork_even_with_a_teacher_grant(app_db, k):
    """SA-63: the administrator cannot take a teacher's role (SA-02), and an old grant written behind the triggers does not
    act: every classwork route answers 403 in either role, for an existing id and a missing one alike."""
    admin = app_db.client("admin")
    me = admin.user["id"]
    assert admin.post(f"/api/admin/users/{me}/roles", {"role": "teacher"}).status in (403, 409)      # not to oneself, nor to an admin
    assert not q("SELECT 1 FROM role_grants WHERE user_id=? AND role='teacher'", (me,))
    gid = _no_guards("INSERT INTO role_grants(user_id, role, granted_at) VALUES(?, 'teacher', 'x')", (me,))
    try:
        for role in ("admin", "teacher"):
            if role == "teacher":
                assert admin.post("/api/me/role", {"role": "teacher"}).status == 200
            for key in CLASSWORK:
                method, path = key.split(" ", 1)
                for oid in (k["a"], 987654):
                    p = re.sub(r"\{\w+:int\}", str(oid if "/courses/" not in path and "/classes/" not in path else k["course"]), path)
                    r = admin.request(method, p, {} if method in ("POST", "PUT") else None)
                    assert r.status == 403, (role, key, r.status)
    finally:
        _drop(gid)


def test_a_unit_s_new_teacher_is_audited_and_an_integrity_alert(app_db, k):
    """SA-63: classwork's reach follows the units only; who changes a unit's teacher is in the audit and, in a term that
    has begun, an integrity alert (Task 49's rule)."""
    admin = app_db.client("admin")
    unit = q("SELECT id FROM teaching_units WHERE course_id=? AND kind='seminar' AND teacher_id=?", (k["course"], uid("leyla")))[0]["id"]
    assert admin.put(f"/api/directory/units/{unit}", {"teacher_id": uid("elcin")}).status == 200
    try:
        assert q("SELECT 1 FROM audit WHERE user_id=? AND action='directory_update' AND detail LIKE ?", (admin.user["id"], f"{unit}%"))
        assert q("SELECT 1 FROM integrity_alerts WHERE rule='teacher_reassigned' AND course_id=? AND actor_id=?", (k["course"], admin.user["id"]))
        assert k["ta"].get(f"/api/assignments/{k['a']}/submissions").status == 404, "the old seminar teacher reaches nothing now"
    finally:
        assert admin.put(f"/api/directory/units/{unit}", {"teacher_id": uid("leyla")}).status == 200
