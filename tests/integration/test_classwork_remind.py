"""Task 50 (CW-32; decision 24; SA-02, SA-22, SA-33, SA-40): the teacher's «Xatırlat» and daily digest.

«Xatırlat» sends a fixed text to the chosen students who still owe the work and may still hand it in: one who handed it
in, or whose late work is refused past the due time, is skipped, and the answer says how many went and why the others
did not; the same student hears it at most once in 12 hours, whoever presses; a student outside the teacher's scope makes
the whole request 404; every press is audited, and five presses an hour per assignment is the limit. The digest tells
each teacher once a day, from 08:00, how many works their classes hold to check, in the portal only, and nothing when
there are none; a submission itself never notifies a teacher."""
import json
from datetime import datetime, timedelta

import pytest

from tests.integration.test_classes import review_all
from tests.integration.classfix import assignment, build_class, q, run, uid
from zeka.legacy import store
from zeka.modules.classwork import service as classwork


@pytest.fixture(scope="module")
def k(app_db):
    k = build_class(app_db, "CW-801")
    k["whole"] = assignment(k["lead"], k["course"], title="Bütün axının işi")["id"]
    k["seminar"] = assignment(k["ta"], k["course"], title="Seminarın işi")["id"]
    return k


def reminded(aid: int) -> list[str]:
    return sorted(r["username"] for r in q("SELECT u.username FROM notifications n JOIN users u ON u.id = n.user_id WHERE n.kind = 'deadline' "
                                           "AND n.link = ? AND n.title LIKE '%xatırladır%'", (f"/student/work/{aid}",)))


def press(client, aid: int, *names: str):
    return client.post(f"/api/assignments/{aid}/remind", {"student_ids": [uid(n) for n in names]})


def test_a_submission_notifies_no_teacher(k):
    mark = q("SELECT MAX(id) m FROM notifications")[0]["m"]
    for s in ("s1", "s3"):
        assert k[s].post(f"/api/assignments/{k['whole']}/submit", {"text": "Hazırdır"}).status == 200
    assert k["s1"].post(f"/api/assignments/{k['seminar']}/submit", {"text": "Hazırdır"}).status == 200
    teachers = [uid(n) for n in ("rauf", "leyla", "elcin")]
    assert not q("SELECT 1 FROM notifications WHERE user_id IN (?,?,?) AND id > ?", (*teachers, mark)), \
        "decision 24: no push or notification per submission"


def test_the_one_who_handed_in_is_skipped_and_the_answer_says_so(k):
    r = press(k["lead"], k["whole"], "aysel", "s002", "s003")
    assert r.status == 200 and r.json == {"sent": 1, "skipped": {"handed_in": 2, "closed": 0, "recent": 0}}
    assert reminded(k["whole"]) == ["s002"]
    note = q("SELECT title, body FROM notifications WHERE user_id=? AND title LIKE '%xatırladır%' ORDER BY id DESC LIMIT 1", (uid("s002"),))[0]
    assert "Bütün axının işi" in note["title"] and "son tarix" in note["body"], "a fixed text: the title and the due time (SA-33)"
    assert not q("SELECT 1 FROM outbox WHERE user_id=? AND kind='deadline'", (uid("s002"),)), "in the portal and by push only"
    a = q("SELECT detail FROM audit WHERE action='assignment_remind' ORDER BY id DESC LIMIT 1")[0]
    assert a["detail"].startswith(f"#{k['whole']} · 1 · handed_in 2"), "SA-22: who pressed, how many went"
    row = next(x for x in k["lead"].get(f"/api/assignments/{k['whole']}/status").json["rows"] if x["student_id"] == uid("s002"))
    assert row["reminded_at"] and row["reminded_recently"] is True, "the status page shows it"


def test_the_same_student_hears_it_once_in_twelve_hours_whoever_presses(k):
    r = press(k["tb"], k["whole"], "s002")
    assert r.json == {"sent": 0, "skipped": {"handed_in": 0, "closed": 0, "recent": 1}}, "another teacher of the student, within 12 hours"
    run("UPDATE classwork_reminders SET sent_at=? WHERE tier='manual' AND student_id=?",
        (store.iso(store.now() - timedelta(hours=12, minutes=1)), uid("s002")))
    assert press(k["tb"], k["whole"], "s002").json["sent"] == 1
    assert reminded(k["whole"]) == ["s002", "s002"]


def test_a_student_outside_the_teacher_s_scope_makes_the_whole_request_404(k):
    n = len(reminded(k["whole"]))
    assert press(k["ta"], k["whole"], "s002").status == 404, "another group's student"
    assert press(k["ta"], k["whole"], "aysel", "s002").status == 404, "the whole request, not a part of it"
    other = q("SELECT username FROM users WHERE role='student' AND id NOT IN (SELECT user_id FROM enrollments WHERE course_id=?) LIMIT 1",
              (k["course"],))[0]["username"]
    assert press(k["lead"], k["whole"], other).status == 404, "not of the assignment's audience"
    assert k["s1"].post(f"/api/assignments/{k['whole']}/remind", {"student_ids": [uid("s002")]}).status == 403
    assert len(reminded(k["whole"])) == n
    for body in ({}, {"student_ids": []}, {"student_ids": "x"}, {"student_ids": [True]}, {"student_ids": list(range(1, 502))}):
        assert k["lead"].post(f"/api/assignments/{k['whole']}/remind", body).status == 400, body


def test_late_work_refused_past_its_due_time_is_not_reminded(k):
    aid = assignment(k["lead"], k["course"], title="Gecikmə qəbul olunmur", late_rule="refuse")["id"]
    run("UPDATE assignments SET due_at=? WHERE id=?", ((store.now() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"), aid))
    assert press(k["lead"], aid, "s002").json == {"sent": 0, "skipped": {"handed_in": 0, "closed": 1, "recent": 0}}


def test_five_presses_an_hour_per_assignment(k, rate_limits):
    assert press(k["lead"], k["whole"], "s003").status == 200
    assert k["lead"].post(f"/api/assignments/{k['whole']}/remind", {"student_ids": "x"}).status == 400, "an invalid one does not count"
    codes = [press(k["lead"], k["whole"], "s003").status for _ in range(5)]
    assert codes == [200] * 4 + [429]
    assert press(k["lead"], k["seminar"], "aysel").status == 200, "another assignment has its own count"


def test_the_daily_digest_tells_each_teacher_once_from_eight_with_their_own_count(k):
    def digest(at: datetime) -> str:
        c = store.connect()
        try:
            return classwork.digest(c, at)
        finally:
            c.close()

    def got(name: str) -> list[str]:
        return [json.loads(r["title"])["az"] for r in q("SELECT title FROM notifications WHERE user_id=? AND link='/teacher/review' ORDER BY id",
                                                        (uid(name),))]

    today = datetime.combine(store.now().date(), datetime.min.time())
    assert digest(today.replace(hour=7, minute=59)) == "not yet"
    digest(today.replace(hour=9))
    demo = k["lead"].get("/api/classes/review").json["total"] - 3          # the demo's own course's works to check (CW-53)
    assert demo == sum(1 for x in review_all(k["lead"]) if x["course_id"] != k["course"])
    assert got("rauf") == [f"Yoxlanılmamış işlər: {3 + demo}"], "the lecture: two works of the whole course and the seminar's one"
    assert got("leyla") == ["Yoxlanılmamış işlər: 2"], "the seminar: her group's works only"
    assert got("elcin") == [], "nothing to check, nothing sent"
    c = store.connect()
    try:
        for name, who in (("rauf", "lead"), ("leyla", "ta")):
            assert classwork.to_check(c, {"id": uid(name), "role": "teacher"}) == k[who].get("/api/classes/review").json["total"]
    finally:
        c.close()
    digest(today.replace(hour=10))
    assert len(got("rauf")) == 1 and len(got("leyla")) == 1, "once a day"
    assert not q("SELECT 1 FROM outbox WHERE kind='assignment'") and not q("SELECT 1 FROM push_outbox WHERE kind='assignment'"), \
        "in the portal only"
    sub = q("SELECT id FROM submissions WHERE assignment_id=? AND student_id=?", (k["whole"], uid("aysel")))[0]["id"]
    assert k["lead"].post(f"/api/submissions/{sub}/grade", {"score": 1, "version_no": 1}).status == 200
    digest(today.replace(hour=9) + timedelta(days=1))
    assert got("rauf")[-1] == f"Yoxlanılmamış işlər: {2 + demo}" and got("leyla")[-1] == "Yoxlanılmamış işlər: 1", "the next day, the new counts"
