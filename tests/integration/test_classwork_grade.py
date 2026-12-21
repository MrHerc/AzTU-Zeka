"""Task 50 (CW-21; SA-21, SA-23): grading, returning and returning for revision. Every score reaches the journal through
journal.service only (write_cell for one, one save_grades for many); a refusal of the journal leaves nothing behind;
the student sees a score only once it is returned, and is told without the score; a revision clears the score, the
journal's total goes down and the old score stays in the revision row."""
import re
import threading
from pathlib import Path

import pytest

from tests.integration.classfix import assignment, build_class, due, q, run, student, uid
from zeka.core.i18n import E
from zeka.legacy import store
from zeka.modules.classwork import repo, service
from zeka.modules.journal import service as journal

COMPONENT = "Sərbəst iş 2"


@pytest.fixture(scope="module")
def k(app_db):
    return build_class(app_db, "CW-301")


def cell(course: int, user: str):
    got = q("SELECT score, status FROM grades WHERE user_id=? AND course_id=? AND component=?", (uid(user), course, COMPONENT))
    return got[0]["score"] if got else None


def notes(user: str, text: str, aid: int | None = None) -> list[dict]:
    """The user's notices whose title holds ``text`` (of the work of assignment ``aid``: a grade notice names the course's
    code only, MRG-SEC-8, so the link tells the works apart)."""
    return [r for r in q("SELECT kind, title, body, link FROM notifications WHERE user_id=? ORDER BY id", (uid(user),))
            if text in r["title"] and (aid is None or r["link"] == f"/student/work/{aid}")]


def test_no_classwork_sql_touches_the_grade_table():
    """Decision 18: classwork writes a score only through journal.service."""
    src = Path(repo.__file__).read_text(encoding="utf-8") + Path(service.__file__).read_text(encoding="utf-8")
    assert not re.search(r"(FROM|INTO|UPDATE|JOIN)\s+grades\b", src)
    assert "journal.write_cell(" in src and "journal.save_grades(" in src


def test_a_score_is_hidden_until_returned_and_the_return_is_told_without_it(k):
    lead, s1 = k["lead"], k["s1"]
    a = assignment(lead, k["course"], title="Qaytarma", max_score=3)
    sub = s1.post(f"/api/assignments/{a['id']}/submit", {"text": "cavab"}).json
    r = lead.post(f"/api/submissions/{sub['id']}/grade", {"version_no": 1, "score": 2.5, "feedback": "Yaxşı, amma qısa"})
    assert r.status == 200 and r.json["state"] == "graded"
    assert cell(k["course"], "aysel") == 2.5, "a draft in the journal at once"
    seen = s1.get(f"/api/assignments/{a['id']}").json
    assert seen["state"] == "submitted" and "score" not in seen["submission"] and "2.5" not in str(seen["submission"])
    assert lead.get(f"/api/assignments/{a['id']}/status").json["counts"]["graded"] == 1
    r = lead.post(f"/api/submissions/{sub['id']}/return")
    assert r.status == 200 and r.json["state"] == "returned"
    seen = s1.get(f"/api/assignments/{a['id']}").json
    assert seen["state"] == "returned" and seen["submission"]["score"] == 2.5 and seen["submission"]["feedback"] == "Yaxşı, amma qısa"
    told = notes("aysel", "fənnində işiniz qaytarıldı", a["id"])
    assert len(told) == 1 and told[0]["kind"] == "grade" and "2.5" not in told[0]["title"] + told[0]["body"]
    assert "Qaytarma" not in told[0]["title"] + told[0]["body"], "MRG-SEC-8: the course's code only, not the work's title"
    assert lead.post(f"/api/submissions/{sub['id']}/return").status == 200 and len(notes("aysel", "fənnində işiniz qaytarıldı", a["id"])) == 1, \
        "a second return changes nothing and tells nobody"
    assert lead.post(f"/api/submissions/{sub['id']}/grade", {"version_no": 1, "score": 3}).status == 200
    assert s1.get(f"/api/assignments/{a['id']}").json["submission"]["score"] == 3 and len(notes("aysel", "işinizin balı yeniləndi", a["id"])) == 1
    assert q("SELECT 1 FROM audit WHERE action='work_returned' AND detail LIKE ?", (f"#{a['id']} %",))


def test_an_ungraded_work_is_not_returned(k):
    a = assignment(k["lead"], k["course"], title="Qiymətsiz")
    sub = k["s1"].post(f"/api/assignments/{a['id']}/submit", {"text": "cavab"}).json
    assert k["lead"].post(f"/api/submissions/{sub['id']}/return").status == 409


def test_a_score_for_a_newer_version_than_the_teacher_saw_is_refused(k):
    """SA-21: the grade names the version; one handed in meanwhile makes it 409 and nothing is written."""
    lead, s1 = k["lead"], k["s1"]
    a = assignment(lead, k["course"], title="Versiya")
    sub = s1.post(f"/api/assignments/{a['id']}/submit", {"text": "v1"}).json
    assert s1.post(f"/api/assignments/{a['id']}/submit", {"text": "v2"}).json["version_no"] == 2
    r = lead.post(f"/api/submissions/{sub['id']}/grade", {"version_no": 1, "score": 2})
    assert r.status == 409 and q("SELECT score FROM submissions WHERE id=?", (sub["id"],))[0]["score"] is None
    assert lead.post(f"/api/submissions/{sub['id']}/grade", {"score": 2}).status == 400, "the version is required"
    assert lead.post(f"/api/submissions/{sub['id']}/grade", {"version_no": 2, "score": 2}).status == 200


@pytest.mark.parametrize("bad", [True, -1, 3.5, "2", None, 1e309])
def test_a_score_out_of_range_or_of_the_wrong_type_is_400(k, bad):
    a = assignment(k["lead"], k["course"], title="Yanlış bal", max_score=3)
    sub = k["s1"].post(f"/api/assignments/{a['id']}/submit", {"text": "x"}).json
    assert k["lead"].post(f"/api/submissions/{sub['id']}/grade", {"version_no": 1, "score": bad}).status == 400
    assert k["lead"].request("POST", f"/api/submissions/{sub['id']}/grade", raw=b'{"version_no": 1, "score": NaN}',
                             headers={"Content-Type": "application/json"}).status == 400


def test_a_score_without_a_submission_for_a_student_of_the_audience_only(k):
    lead, ta = k["lead"], k["ta"]
    a = assignment(lead, k["course"], title="Şifahi müdafiə")
    r = ta.post(f"/api/assignments/{a['id']}/students/{uid('aysel')}/grade", {"version_no": 0, "score": 2, "feedback": "Şifahi"})
    assert r.status == 200 and r.json["submitted_at"] is None and r.json["state"] == "graded"
    assert k["s1"].get(f"/api/assignments/{a['id']}").json["state"] == "assigned", "not returned: nothing shows"
    assert ta.post(f"/api/assignments/{a['id']}/students/{uid('s002')}/grade", {"version_no": 0, "score": 1}).status == 404, "another group"
    other = q("SELECT u.username FROM users u WHERE u.role='student' AND u.id NOT IN (SELECT user_id FROM enrollments WHERE course_id=?) "
              "ORDER BY u.id LIMIT 1", (k["course"],))[0]["username"]
    assert lead.post(f"/api/assignments/{a['id']}/students/{uid(other)}/grade", {"version_no": 0, "score": 1}).status == 404
    assert not q("SELECT 1 FROM grades WHERE user_id=? AND course_id=?", (uid(other), k["course"])), "SA-21: nothing reached the journal"
    assert lead.post(f"/api/assignments/{a['id']}/return", {}).json == {"returned": 1}
    mine = k["s1"].get(f"/api/assignments/{a['id']}").json
    assert mine["state"] == "returned" and mine["submission"]["score"] == 2


def test_a_revision_clears_the_score_lowers_the_journal_and_keeps_the_old_score(k):
    lead, s2, tb = k["lead"], k["s2"], k["tb"]
    first = assignment(lead, k["course"], title="Birinci hissə", max_score=2)
    a = assignment(lead, k["course"], title="Yenidən işlənəcək", max_score=3)
    for x in (first, a):
        sid = s2.post(f"/api/assignments/{x['id']}/submit", {"text": "ilk versiya"}).json["id"]
        assert tb.post(f"/api/submissions/{sid}/grade", {"version_no": 1, "score": 2, "feedback": "Köhnə rəy"}).status == 200
    assert cell(k["course"], "s002") == 4
    assert tb.post(f"/api/submissions/{sid}/return").status == 200
    assert tb.post(f"/api/submissions/{sid}/revision", {"version_no": 1}).status == 400, "a note is required"
    assert tb.post(f"/api/submissions/{sid}/revision", {"version_no": 1, "note": "Düzəlt", "due_at": due(-1)}).status == 400
    r = tb.post(f"/api/submissions/{sid}/revision", {"version_no": 1, "note": "Üçüncü məsələni yenidən həll edin", "due_at": due(4)})
    assert r.status == 200 and r.json["state"] == "revision" and r.json["score"] is None
    assert r.json["revisions"][0]["score"] == 2 and r.json["revisions"][0]["feedback"] == "Köhnə rəy", "the old score stays"
    assert cell(k["course"], "s002") == 2, "the component's total in the journal went down"
    told = notes("s002", "yenidən işləməyə qaytarıldı", a["id"])
    assert len(told) == 1 and "Üçüncü" not in told[0]["title"] + told[0]["body"], "SA-33: the note stays in the portal"
    mine = s2.get(f"/api/assignments/{a['id']}").json
    assert mine["state"] == "revision" and mine["submission"]["revision_note"] == "Üçüncü məsələni yenidən həll edin"
    assert "score" not in mine["submission"] and mine["due_at"] == due(4)
    assert tb.post(f"/api/submissions/{sid}/grade", {"version_no": 1, "score": 3}).status == 409, "waiting for the new version"
    assert tb.post(f"/api/submissions/{sid}/revision", {"version_no": 1, "note": "yenə"}).status == 409
    assert s2.post(f"/api/assignments/{a['id']}/submit", {"text": "ikinci versiya"}).json["version_no"] == 2
    assert tb.post(f"/api/submissions/{sid}/grade", {"version_no": 2, "score": 3}).status == 200
    assert cell(k["course"], "s002") == 5 and s2.get(f"/api/assignments/{a['id']}").json["state"] == "submitted", "not returned yet"
    exported = k["s2"].get("/api/me/export").json["tables"]["submission_revisions"]
    assert [x["score"] for x in exported if x["submission_id"] == sid] == [2], "returned before: the student's own"
    assert q("SELECT 1 FROM audit WHERE action='work_revision' AND detail LIKE ?", (f"#{sid} %",))


def test_the_revision_row_is_only_added():
    c = store.connect()
    try:
        with pytest.raises(Exception, match="append-only"):
            c.execute("UPDATE submission_revisions SET score = 0")
    finally:
        c.close()


def test_a_refusal_of_the_journal_is_the_answer_and_nothing_changes(k, monkeypatch):
    """SA-21: e.g. the integrity programme's closed statement; the score, the revision and the bulk score all roll back."""
    lead, s1 = k["lead"], k["s1"]
    a = assignment(lead, k["course"], title="Jurnal imtina edir", max_score=3)
    sid = s1.post(f"/api/assignments/{a['id']}/submit", {"text": "cavab"}).json["id"]
    assert lead.post(f"/api/submissions/{sid}/grade", {"version_no": 1, "score": 1}).status == 200
    before = cell(k["course"], "aysel")
    reason = E("Cədvəl dekanlıqda bağlanıb: bal dəyişmir")
    monkeypatch.setattr(journal, "write_cell", lambda *a, **kw: ("forbidden", reason))
    monkeypatch.setattr(journal, "save_grades", lambda *a, **kw: ("forbidden", reason))
    r = lead.post(f"/api/submissions/{sid}/grade", {"version_no": 1, "score": 3})
    assert r.status == 403 and r.json["error"] == reason["az"]
    assert q("SELECT score FROM submissions WHERE id=?", (sid,))[0]["score"] == 1 and cell(k["course"], "aysel") == before
    r = lead.post(f"/api/submissions/{sid}/revision", {"version_no": 1, "note": "Yenidən"})
    assert r.status == 403 and q("SELECT revision_at, score FROM submissions WHERE id=?", (sid,))[0] == {"revision_at": None, "score": 1}
    assert not q("SELECT 1 FROM submission_revisions WHERE submission_id=?", (sid,))
    r = lead.post(f"/api/assignments/{a['id']}/grades", {"grades": [{"student_id": uid("aysel"), "score": 2, "version_no": 1},
                                                                  {"student_id": uid("s002"), "score": 2, "version_no": 0}]})
    assert r.status == 403 and not q("SELECT 1 FROM submissions WHERE assignment_id=? AND student_id=?", (a["id"], uid("s002")))


def test_grading_after_the_component_left_the_scheme_is_a_400(k):
    a = assignment(k["lead"], k["course"], title="Sxemdən çıxır")
    sid = k["s1"].post(f"/api/assignments/{a['id']}/submit", {"text": "x"}).json["id"]
    run("UPDATE assignments SET component='Silinmiş komponent' WHERE id=?", (a["id"],))
    r = k["lead"].post(f"/api/assignments/{a['id']}/grades", {"grades": [{"student_id": uid("aysel"), "score": 1, "version_no": 1}]})
    assert r.status == 400 and "Silinmiş komponent" in r.json["error"] and q("SELECT score FROM submissions WHERE id=?", (sid,))[0]["score"] is None


@pytest.fixture(scope="module")
def big(app_db):
    """A course of 120 students (every demo student) with one handed-in work each, its teacher without units."""
    t = store.iso(store.now())
    cid = run("INSERT INTO courses(code,name,teacher_id,credits,department_id,term_id,active,created_at,updated_at) "
              "SELECT 'CW-120', 'Böyük axın', ?, 5, department_id, term_id, 1, ?, ? FROM courses WHERE id=1", (uid("rauf"), t, t))
    people = [r["id"] for r in q("SELECT id FROM users WHERE role='student' AND status='active' ORDER BY id LIMIT 120")]
    assert len(people) == 120
    for p in people:
        run("INSERT INTO enrollments(user_id,course_id) VALUES(?,?)", (p, cid))
    lead = app_db.client("teacher")
    a = assignment(lead, cid, title="Axın tapşırığı", max_score=3)
    for p in people:
        run("INSERT INTO submissions(assignment_id,student_id,submitted_at,late,version_no) VALUES(?,?,?,0,1)", (a["id"], p, t))
    return {"course": cid, "a": a["id"], "people": people, "lead": lead}


def test_one_of_120_scores_wrong_writes_none_and_120_right_ones_go_in_one_journal_call(big, monkeypatch):
    lead, aid, people = big["lead"], big["a"], big["people"]
    items = [{"student_id": p, "score": 2, "version_no": 1} for p in people]
    bad = items[:-1] + [{**items[-1], "score": 4}]
    assert lead.post(f"/api/assignments/{aid}/grades", {"grades": bad}).status == 400
    assert not q("SELECT 1 FROM submissions WHERE assignment_id=? AND score IS NOT NULL", (aid,))
    calls = []
    real = journal.save_grades
    monkeypatch.setattr(journal, "save_grades", lambda *a, **kw: calls.append(1) or real(*a, **kw))
    r = lead.post(f"/api/assignments/{aid}/grades", {"grades": items})
    assert r.status == 200 and r.json == {"graded": 120} and calls == [1], "one save_grades call, within the TX guard"
    assert q("SELECT COUNT(*) n FROM grades WHERE course_id=? AND component=? AND score=2", (big["course"], COMPONENT))[0]["n"] == 120


def test_two_returns_of_all_at_once_tell_each_student_once(app_db, big):
    """SA-23 and SA-40: 120 returns in one request within the TX guard; the notification goes out through the fan-out
    job, once per student, however many requests return them."""
    lead, aid = big["lead"], big["a"]
    if not q("SELECT 1 FROM submissions WHERE assignment_id=? AND score IS NOT NULL", (aid,)):
        lead.post(f"/api/assignments/{aid}/grades", {"grades": [{"student_id": p, "score": 2, "version_no": 1} for p in big["people"]]})
    out = []
    threads = [threading.Thread(target=lambda: out.append(app_db.client("teacher").post(f"/api/assignments/{aid}/return", {})))
               for _ in range(2)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert sorted(r.json["returned"] for r in out) == [0, 120]
    from zeka.modules.comms import service as comms
    c = store.connect()
    try:
        while q("SELECT 1 FROM notify_fanout"):
            comms.fanout(c)
    finally:
        c.close()
    got = q("SELECT user_id, COUNT(*) n FROM notifications WHERE kind='grade' AND link=? GROUP BY user_id", (f"/student/work/{aid}",))
    assert len(got) == 120 and {r["n"] for r in got} == {1}


def test_a_hand_in_and_a_grade_at_once_never_score_an_unseen_version(app_db, k):
    """SA-23: whichever comes first, the grade of version 1 never lands on version 2."""
    a = assignment(k["lead"], k["course"], title="Yarış")
    sid = k["s1"].post(f"/api/assignments/{a['id']}/submit", {"text": "v1"}).json["id"]
    s1, lead = student(app_db, "aysel"), app_db.client("teacher")
    out = {}
    jobs = [threading.Thread(target=lambda: out.__setitem__("grade", lead.post(f"/api/submissions/{sid}/grade", {"version_no": 1, "score": 2}))),
            threading.Thread(target=lambda: out.__setitem__("submit", s1.post(f"/api/assignments/{a['id']}/submit", {"text": "v2"})))]
    for th in jobs:
        th.start()
    for th in jobs:
        th.join()
    row = q("SELECT version_no, score FROM submissions WHERE id=?", (sid,))[0]
    statuses = {k_: v.status for k_, v in out.items()}
    assert sorted(statuses.values()) in ([200, 400], [200, 409]), statuses
    assert row in ({"version_no": 1, "score": 2.0}, {"version_no": 2, "score": None}), row


def test_a_revision_of_work_that_refuses_late_hand_ins_after_its_due_time_needs_a_new_one(k):
    """CW-R2, SEC-CW-3 (decision 15: the student hands in a new version): once the due time has passed, a return for
    revision of an assignment that refuses late work needs a new due time, so the student is never asked for a version
    they cannot hand in; a new due time is later than the one in force, and the grading page says so before the dialog."""
    lead, s1 = k["lead"], k["s1"]
    a = assignment(lead, k["course"], title="Gecikməni qəbul etmir", late_rule="refuse", max_score=2)
    sid = s1.post(f"/api/assignments/{a['id']}/submit", {"text": "vaxtında"}).json["id"]
    assert lead.post(f"/api/submissions/{sid}/grade", {"version_no": 1, "score": 2}).status == 200
    assert lead.post(f"/api/submissions/{sid}/return").status == 200
    assert lead.get(f"/api/submissions/{sid}").json["revision_needs_due"] is False
    run("UPDATE assignments SET due_at=? WHERE id=?", (due(-1), a["id"]))
    seen = lead.get(f"/api/submissions/{sid}").json
    assert seen["revision_needs_due"] is True and seen["revision_floor"] == due(-1)
    r = lead.post(f"/api/submissions/{sid}/revision", {"version_no": 1, "note": "Yenidən işlə"})
    assert r.status == 400 and "yeni son tarix" in r.json["error"]
    assert q("SELECT score, revision_at FROM submissions WHERE id=?", (sid,))[0] == {"score": 2, "revision_at": None}, "nothing changed"
    assert cell(k["course"], "aysel") is not None
    r = lead.post(f"/api/submissions/{sid}/revision", {"version_no": 1, "note": "Yenidən işlə", "due_at": due(2)})
    assert r.status == 200 and r.json["due_at"] == due(2)
    assert s1.post(f"/api/assignments/{a['id']}/submit", {"text": "ikinci versiya"}).status == 200, "the student hands in a new version"
    b = assignment(lead, k["course"], title="Yeni son tarix sonra olmalıdır", due_at=due(5))
    sid = s1.post(f"/api/assignments/{b['id']}/submit", {"text": "cavab"}).json["id"]
    assert lead.post(f"/api/submissions/{sid}/grade", {"version_no": 1, "score": 1}).status == 200
    r = lead.post(f"/api/submissions/{sid}/revision", {"version_no": 1, "note": "Düzəlt", "due_at": due(4)})
    assert r.status == 400, "it would take time away: the assignment's own due time is later"
    assert lead.post(f"/api/submissions/{sid}/revision", {"version_no": 1, "note": "Düzəlt"}).status == 200, "none needed before it"
