"""Task 50 (CW-12; SA-08, SA-33, SA-40, SA-04): the private comment thread of a student's work. A student reads and writes
their own thread only, whatever ?student= says; a teacher the thread of a student their scope covers; another teacher
of the course, nothing. Each comment tells the other side, without its text: the student, or the teachers who cover the
student. A teacher's reading of a thread is audited; the length and the pace have limits."""
import json

import pytest

from tests.integration.classfix import assignment, build_class, q, uid
from zeka.core import security


@pytest.fixture(scope="module")
def k(app_db):
    k = build_class(app_db, "CW-202")
    k["a"] = assignment(k["lead"], k["course"])["id"]
    return k


def notes(username: str, kind: str = "comment") -> list[dict]:
    return q("SELECT title, body, link FROM notifications WHERE user_id=? AND kind=? ORDER BY id", (uid(username), kind))


def test_a_student_writes_their_own_thread_and_the_teachers_who_cover_them_hear_of_it(k):
    s1, a = k["s1"], k["a"]
    before = {n: len(notes(n)) for n in ("rauf", "leyla", "elcin")}
    r = s1.post(f"/api/assignments/{a}/comments", {"body": "Üçüncü məsələdə şərt aydın deyil, gizli mətn"})
    assert r.status == 200 and r.json["author_id"] == uid("aysel")
    told = {n: len(notes(n)) - before[n] for n in before}
    assert told == {"rauf": 1, "leyla": 1, "elcin": 0}, "the lecturer and aysel's seminar teacher, not the other group's"
    note = notes("leyla")[-1]
    assert "gizli mətn" not in json.dumps(note, ensure_ascii=False) and note["link"].startswith("/teacher/")
    assert not q("SELECT 1 FROM outbox WHERE params LIKE '%gizli mətn%'"), "never by e-mail either (SA-33)"


def test_a_teacher_answers_in_the_student_s_thread_and_the_student_hears_of_it(k):
    ta, a, me = k["ta"], k["a"], uid("aysel")
    before = len(notes("aysel"))
    assert ta.post(f"/api/assignments/{a}/comments?student={me}", {"body": "Şərti yenilədim, gizli cavab"}).status == 200
    assert len(notes("aysel")) == before + 1
    note = notes("aysel")[-1]
    assert "gizli cavab" not in json.dumps(note, ensure_ascii=False) and note["link"] == f"/student/work/{a}"
    thread = ta.get(f"/api/assignments/{a}/comments?student={me}").json
    assert [c["body"] for c in thread["comments"]][-2:] == ["Üçüncü məsələdə şərt aydın deyil, gizli mətn", "Şərti yenilədim, gizli cavab"]
    assert q("SELECT 1 FROM audit WHERE action='read_thread' AND user_id=?", (uid("leyla"),)), "a teacher's reading is audited (SA-04)"


def test_a_student_never_reads_another_s_thread(k):
    """SA-08: ?student= of a student is ignored."""
    s2, a, me = k["s2"], k["a"], uid("aysel")
    mine = s2.get(f"/api/assignments/{a}/comments?student={me}").json
    assert mine["student_id"] == uid("s002") and all("gizli" not in c["body"] for c in mine["comments"])
    assert s2.post(f"/api/assignments/{a}/comments?student={me}", {"body": "Mənim sualım"}).json["author_id"] == uid("s002")
    assert len(k["s1"].get(f"/api/assignments/{a}/comments").json["comments"]) == 2, "aysel's thread did not change"


def test_another_teacher_of_the_course_reaches_no_thread(k):
    tb, a, me = k["tb"], k["a"], uid("aysel")
    assert tb.get(f"/api/assignments/{a}/comments?student={me}").status == 404
    assert tb.post(f"/api/assignments/{a}/comments?student={me}", {"body": "x"}).status == 404
    assert tb.get(f"/api/assignments/{a}/comments").status == 404, "a teacher names the student"


@pytest.mark.parametrize("body", [{"body": ""}, {"body": "   "}, {"body": "x" * 2001}, {"body": 5}, {"body": ["x"]}, {}])
def test_a_comment_is_one_to_two_thousand_characters(k, body):
    assert k["s1"].post(f"/api/assignments/{k['a']}/comments", body).status == 400


def test_comments_have_a_pace(k, rate_limits, monkeypatch):
    monkeypatch.setattr(security.LIMITS["cw_comment"], "limit", 2)
    got = [k["s3"].post(f"/api/assignments/{k['a']}/comments", {"body": f"sual {i}"}).status for i in range(3)]
    assert got == [200, 200, 429]
