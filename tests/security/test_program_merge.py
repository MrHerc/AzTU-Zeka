"""The programs merged (Task 49 SA-37, Task 50 SA-63): a classwork score reaches the journal only through journal.service,
as a ledger event, and a submitted statement refuses it there with the journal's own code; classwork's notices carry no
score, feedback or teacher (SA-28); an administrator reaches no classwork, not with a grant written behind the
application either, and a unit's new teacher is audited and an integrity alert."""
import json
import re
from pathlib import Path

import pytest

from tests.integration.classfix import assignment, build_class, q, run, uid
from tests.security.test_grade_integrity import _drop, _no_guards
from zeka.legacy import store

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
    for bad in ("2.75", "2,75", "Üçüncü məsələ", "Yenidən baxıldı", teacher, "Birləşmə yoxlaması"):    # MRG-SEC-8: nor the work's title
        assert not [t for t in told if bad in t], bad
    code = q("SELECT code FROM courses WHERE id=?", (k["course"],))[0]["code"]
    assert all(code in n["title"] for n in q("SELECT title FROM notifications WHERE id>? AND user_id=? AND kind='grade'", (last, s1)))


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


def test_a_unit_s_new_groups_are_audited_and_an_integrity_alert(app_db, k):
    """MRG-SEC-2 (SA-63, N6): emptying a seminar's groups gives its teacher every group of the course ('a unit without
    groups covers every group'), and another group or the lecture's kind widens it too: each is in the audit and, in a
    term that has begun, an integrity alert, as a new teacher is."""
    admin, ta = app_db.client("admin"), k["ta"]
    unit = q("SELECT id FROM teaching_units WHERE course_id=? AND kind='seminar' AND teacher_id=?", (k["course"], uid("leyla")))[0]["id"]
    seen = lambda: q("SELECT id, detail, count FROM integrity_alerts WHERE rule='unit_scope_changed' AND course_id=? AND actor_id=?",  # noqa: E731
                     (k["course"], admin.user["id"]))
    assert not seen()
    assert ta.get(f"/api/submissions/{k['subs']['s3']}").status == 404, "s003 is in another group"
    try:
        assert admin.put(f"/api/directory/units/{unit}/groups", {"group_ids": []}).status == 200
        assert ta.get(f"/api/submissions/{k['subs']['s3']}").status == 200, "the widened unit reaches every group"
        assert q("SELECT 1 FROM audit WHERE user_id=? AND action='directory_update' AND detail=?", (admin.user["id"], f"{unit} · groups: []"))
        assert [a["detail"] for a in seen()] == [f"unit {unit} groups · {[k['groups'][0]]} → []"]
        assert admin.put(f"/api/directory/units/{unit}", {"kind": "lecture"}).status == 200
        assert sum(a["count"] for a in seen()) == 2, "a seminar made a lecture: the whole course (S1)"
    finally:
        assert admin.put(f"/api/directory/units/{unit}", {"kind": "seminar"}).status == 200
        assert admin.put(f"/api/directory/units/{unit}/groups", {"group_ids": [k["groups"][0]]}).status == 200
    assert ta.get(f"/api/submissions/{k['subs']['s3']}").status == 404


def test_a_seminar_teacher_s_classwork_lists_are_the_journal_s_students(app_db, k):
    """SA-37 (2): classwork's lists and queues reach the students the grade journal gives the teacher: every course's scope
    «Siniflərim» reads at once (classwork.service.scopes) is the journal's unit_scope, and a seminar teacher's status
    page and review queue hold only the students of journal.service.scope_students."""
    from zeka.modules.classwork import service as classwork
    from zeka.modules.journal import service as journal
    shape = lambda sc: sorted(((tuple(g), sub) for g, sub in sc or []), key=repr)          # noqa: E731
    c = store.connect()
    try:
        for name in ("leyla", "elcin", "rauf"):
            user = store.row(c, "SELECT * FROM users WHERE username=?", (name,))
            mine = classwork.scopes(c, user)
            assert k["course"] in mine, name
            for cid, sc in mine.items():
                assert shape(sc) == shape(journal.unit_scope(c, user, store.row(c, "SELECT * FROM courses WHERE id=?", (cid,)))), (name, cid)
        leyla = store.row(c, "SELECT * FROM users WHERE username='leyla'")
        allowed = journal.scope_students(c, leyla, k["course"])
        assert journal.scope_students(c, store.row(c, "SELECT * FROM users WHERE username='rauf'"), k["course"]) is None, "the lecture"
    finally:
        c.close()
    assert allowed == {uid("aysel")}
    ta = k["ta"]
    assert {r["student_id"] for r in ta.get(f"/api/assignments/{k['a']}/status").json["rows"]} == allowed
    assert {x["student_id"] for x in ta.get("/api/classes/review").json["items"]} <= allowed
    assert {s["student_id"] for s in ta.get(f"/api/assignments/{k['a']}/submissions").json} <= allowed


def test_a_classwork_score_changed_behind_the_application_is_found_by_the_check(app_db, k, capsys):
    """MRG-SEC-1: a work's score is a ledger event like the cell computed from it. A score changed in the database and
    taken into the component's total by the teacher's next grade (a draft event signed with the teacher's name) is a
    finding of the nightly check and of manage.py integrity-check."""
    import manage
    from zeka.modules.integrity import check
    lead, course, me = k["lead"], k["course"], uid("aysel")
    t1, t2 = (assignment(lead, course, title=t, component="Sərbəst iş 1")["id"] for t in ("T1", "T2"))
    assert lead.post(f"/api/assignments/{t1}/students/{me}/grade", {"version_no": 0, "score": 1}).status == 200
    sid = q("SELECT id FROM submissions WHERE assignment_id=? AND student_id=?", (t1, me))[0]["id"]
    assert q("SELECT kind, new, actor_id FROM grade_events WHERE ref=?", (f"submission#{sid}",)) == \
        [{"kind": "work", "new": '{"score":"1.00"}', "actor_id": lead.user["id"]}]

    def works() -> list[dict]:
        c = store.connect()
        try:
            return [f for f in check.run(c)["checks"]["state"]["findings"] if f.get("table") == "submissions"]
        finally:
            c.close()
    assert works() == []
    run("UPDATE submissions SET score=3 WHERE id=?", (sid,))                    # no trigger stops someone with the file
    try:
        assert lead.post(f"/api/assignments/{t2}/students/{me}/grade", {"version_no": 0, "score": 1}).status == 200
        assert q("SELECT score FROM grades WHERE user_id=? AND course_id=? AND component='Sərbəst iş 1'", (me, course)) == [{"score": 4.0}], \
            "the total took the changed score in"
        assert [(f["problem"], f["submission_id"], f["event_actor"]) for f in works()] == [("differs", sid, lead.user["id"])]
        capsys.readouterr()
        assert manage.main(["integrity-check"]) == 1
    finally:
        run("UPDATE submissions SET score=1 WHERE id=?", (sid,))
    assert works() == []


def test_the_ledger_s_start_holds_the_graded_works_of_an_upgraded_database(app_db, k, tmp_path):
    """MRG-SEC-1 on an upgrade: a database from before both programs (810d54e) holds graded works and no ledger; the
    genesis's baseline takes each of them in as a ``work`` event, so the first nightly check is clean, not a finding for
    every work graded before the upgrade."""
    import sqlite3

    from zeka.modules.integrity import check
    from zeka.modules.journal import service as journal
    src, path = store.connect(), tmp_path / "before-ledger.db"          # the works the tests above graded and returned
    dst = sqlite3.connect(path)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    try:
        c.execute("BEGIN IMMEDIATE")                # the ledger's tables as 810d54e had them: none, so empty here
        for g in store.rows(c, "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name IN ('grade_events', 'integrity_roots')"):
            c.execute(f'DROP TRIGGER "{g["name"]}"')
        c.execute("DELETE FROM grade_events")
        c.execute("DELETE FROM integrity_roots")
        c.commit()
        graded = store.rows(c, "SELECT id FROM submissions WHERE score IS NOT NULL OR returned_at IS NOT NULL")
        assert graded
        journal.ensure_baseline(c)
        c.commit()
        assert store.row(c, "SELECT COUNT(*) n FROM grade_events WHERE kind='work' AND actor_id IS NULL")["n"] == len(graded)
        assert [f for f in check.run(c)["checks"]["state"]["findings"] if f.get("table") == "submissions"] == []
    finally:
        c.close()


def test_a_classwork_grade_over_the_limit_leaves_its_alert(app_db, k, monkeypatch):
    """MRG-SEC-4: classwork opens its write first, so the journal's limit refuses inside it; the refusal's alert is written
    after the request rolled back, as the grade table's own is, and nothing of the grade stays."""
    from zeka.core import security
    lead, course, me = k["lead"], k["course"], uid("aysel")
    a = assignment(lead, course, title="Hədd", component="Sərbəst iş 1")["id"]
    alerts = lambda: q("SELECT detail FROM integrity_alerts WHERE rule='rate_limited' AND actor_id=? AND course_id=?",  # noqa: E731
                       (lead.user["id"], course))
    assert not alerts()
    monkeypatch.setattr(security.LIMITS["grade_draft"], "limit", 0)
    r = lead.post(f"/api/assignments/{a}/students/{me}/grade", {"version_no": 0, "score": 1})
    assert r.status == 429 and dict(r.headers).get("Retry-After"), r.text
    assert [x["detail"] for x in alerts()] == ["grade_draft · 1"]
    assert not q("SELECT 1 FROM submissions WHERE assignment_id=? AND score IS NOT NULL", (a,)), "the grade rolled back"


def test_a_published_score_changed_through_classwork_needs_the_teacher_s_reason(app_db, k, monkeypatch):
    """MRG-SEC-3: a regrade of a returned work whose total is published, and a revision of one, need the teacher's own
    reason by the journal's rule (ten meaningful characters); the ledger keeps it with the work's title. MRG-SEC-4: in
    prod the second factor it then asks is audited although classwork's write rolled back."""
    from zeka.core import config
    lead, course, me, sub = k["lead"], k["course"], uid("aysel"), k["subs"]["s1"]
    assert lead.post(f"/api/journal/courses/{course}/grades/publish").status == 200
    assert q("SELECT status FROM grades WHERE user_id=? AND course_id=? AND component='Sərbəst iş 2'", (me, course)) == [{"status": "published"}]
    before = q("SELECT MAX(seq) n FROM grade_events")[0]["n"]
    for body in ({}, {"reason": "səhv"}):
        r = lead.post(f"/api/submissions/{sub}/grade", {"version_no": 1, "score": 2, **body})
        assert r.status == 400 and "10" in r.json["error"], r.text
    assert lead.post(f"/api/submissions/{sub}/revision", {"version_no": 1, "note": "Düzəlt"}).status == 400, "the note is its reason"
    assert q("SELECT score FROM submissions WHERE id=?", (sub,)) == [{"score": 2.75}] and q("SELECT MAX(seq) n FROM grade_events")[0]["n"] == before

    run("UPDATE users SET totp_enabled_at=? WHERE id=?", (store.iso(store.now()), lead.user["id"]))
    monkeypatch.setattr(config, "MODE", "prod")
    try:
        r = lead.post(f"/api/submissions/{sub}/grade", {"version_no": 1, "score": 2, "reason": "Üçüncü məsələ yenidən yoxlandı"})
        assert r.status == 403 and r.json["code"] == "step_up_required", r.text
        assert q("SELECT 1 FROM audit WHERE user_id=? AND action='step_up_asked' AND detail=?",
                 (lead.user["id"], f"/api/journal/courses/{course}/grades")), "asked, though classwork's write rolled back"
    finally:
        monkeypatch.setattr(config, "MODE", "demo")
        run("UPDATE users SET totp_enabled_at=NULL WHERE id=?", (lead.user["id"],))
    r = lead.post(f"/api/submissions/{sub}/grade", {"version_no": 1, "score": 2, "reason": "Üçüncü məsələ yenidən yoxlandı"})
    assert r.status == 200, r.text
    change = q("SELECT reason FROM grade_events WHERE kind='change' AND user_id=? AND course_id=? ORDER BY seq DESC LIMIT 1", (me, course))
    assert change == [{"reason": "Üçüncü məsələ yenidən yoxlandı · Tapşırıq: Birləşmə yoxlaması"}]
    assert q("SELECT reason FROM grade_changes WHERE user_id=? AND course_id=? ORDER BY id DESC LIMIT 1", (me, course)) == change
