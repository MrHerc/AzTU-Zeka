"""Task 50 (CW-40, decision 19; SA-06, SA-21, SA-22): an assignment's rubric over HTTP. Its highest levels add up to the
maximum; the levels chosen give the score, a different one needs a reason; the rubric no longer changes once a score is
given; the student reads the rubric at once and the levels chosen only once the work is returned."""
import pytest

from tests.integration.classfix import assignment, build_class, q

RUBRIC = {"criteria": [{"title": "Həll", "levels": [{"title": "Tam", "points": 2}, {"title": "Qismən", "points": 1}, {"title": "Yox", "points": 0}]},
                       {"title": "Təqdimat", "levels": [{"title": "Aydın", "points": 1}, {"title": "Qarışıq", "points": 0}]}]}


@pytest.fixture(scope="module")
def k(app_db):
    return build_class(app_db, "CW-401")


def test_a_rubric_must_add_up_to_the_maximum(k):
    r = k["lead"].post(f"/api/courses/{k['course']}/assignments", {"title": "Rubrikalı", "body": "Həll edin", "due_at": "2030-01-10T10:00",
                                                                    "max_score": 4, "component": "Sərbəst iş 2", "rubric": RUBRIC})
    assert r.status == 400 and "3" in r.json["error"]
    a = assignment(k["lead"], k["course"], title="Rubrikalı", max_score=3, rubric=RUBRIC)
    assert a["rubric"]["criteria"][0]["title"] == "Həll"
    assert k["lead"].put(f"/api/assignments/{a['id']}", {"max_score": 2}).status == 400, "a new maximum the rubric does not add up to"
    assert k["lead"].put(f"/api/assignments/{a['id']}", {"rubric": None}).json["rubric"] is None, "removed before any score"
    assert k["lead"].put(f"/api/assignments/{a['id']}", {"rubric": RUBRIC}).json["rubric"]["criteria"][1]["title"] == "Təqdimat"


def test_levels_give_the_score_an_override_needs_a_reason_and_the_rubric_freezes(k):
    lead, s1, s2 = k["lead"], k["s1"], k["s2"]
    a = assignment(lead, k["course"], title="Rubrika ilə qiymət", max_score=3, rubric=RUBRIC)
    seen = s1.get(f"/api/assignments/{a['id']}").json
    assert seen["rubric"]["criteria"][0]["levels"][1]["title"] == "Qismən", "the student reads the rubric at once"
    sub = s1.post(f"/api/assignments/{a['id']}/submit", {"text": "cavab"}).json
    r = lead.post(f"/api/submissions/{sub['id']}/grade", {"version_no": 1, "rubric_marks": [1, 1], "score": 2.5})
    assert r.status == 400, "a score other than the levels' sum without a reason"
    assert lead.post(f"/api/submissions/{sub['id']}/grade", {"version_no": 1, "rubric_marks": [3, 0]}).status == 400
    r = lead.post(f"/api/submissions/{sub['id']}/grade", {"version_no": 1, "rubric_marks": [1, 1], "feedback": "Yarımçıq"})
    assert r.status == 200 and r.json["score"] == 1 and r.json["rubric_marks"] == [1, 1] and r.json["score_reason"] is None
    r = lead.post(f"/api/submissions/{sub['id']}/grade", {"version_no": 1, "rubric_marks": [1, 1], "score": 1.5, "score_reason": "Əlavə izah"})
    assert r.status == 200 and r.json["score"] == 1.5 and r.json["score_reason"] == "Əlavə izah"
    assert q("SELECT 1 FROM audit WHERE action='assignment_graded' AND detail LIKE ?", (f"#{sub['id']} %reason: Əlavə izah",))
    hidden = s1.get(f"/api/assignments/{a['id']}").json["submission"]
    assert "rubric_marks" not in hidden and "score_reason" not in hidden and "Əlavə izah" not in str(hidden), "SA-06"
    mine = s1.get("/api/me/work").json["items"]
    assert not any("rubric_marks" in (x["submission"] or {}) for x in mine if x["id"] == a["id"])
    r = lead.put(f"/api/assignments/{a['id']}", {"rubric": {"criteria": [{"title": "Bir", "levels": [{"title": "x", "points": 3}]}]}})
    assert r.status == 409, "frozen after the first score"
    assert lead.put(f"/api/assignments/{a['id']}", {"rubric": RUBRIC, "title": "Rubrika ilə qiymət (yeni ad)"}).status == 200, "the same rubric sent back"
    assert lead.post(f"/api/submissions/{sub['id']}/return").status == 200
    back = s1.get(f"/api/assignments/{a['id']}").json["submission"]
    assert back["rubric_marks"] == [1, 1] and back["score"] == 1.5 and back["score_reason"] == "Əlavə izah"
    # a revision keeps the levels in its row and clears them from the work
    r = lead.post(f"/api/submissions/{sub['id']}/revision", {"version_no": 1, "note": "Təqdimatı düzəldin"})
    assert r.status == 200 and r.json["rubric_marks"] is None and r.json["revisions"][0]["rubric_marks"] == [1, 1]
    # many at once, by levels
    sub2 = s2.post(f"/api/assignments/{a['id']}/submit", {"text": "cavab 2"}).json
    r = lead.post(f"/api/assignments/{a['id']}/grades", {"grades": [{"student_id": k["s2"].user["id"], "version_no": 1, "rubric_marks": [0, 0]}]})
    assert r.status == 200 and q("SELECT score, rubric_marks FROM submissions WHERE id=?", (sub2["id"],))[0] == {"score": 3.0, "rubric_marks": "[0, 0]"}
    r = lead.post(f"/api/assignments/{a['id']}/grades", {"grades": [{"student_id": k["s2"].user["id"], "version_no": 1, "score": 1}]})
    assert r.status == 400, "a bulk score without levels needs a reason too"


def test_a_rubric_too_large_is_refused(k):
    huge = {"criteria": [{"title": f"M{i}", "levels": [{"title": f"L{j}", "points": 0.5 if j == 0 else 0, "text": "x" * 900} for j in range(6)]}
                         for i in range(8)]}
    r = k["lead"].post(f"/api/courses/{k['course']}/assignments", {"title": "Böyük", "body": "x", "due_at": "2030-01-10T10:00", "max_score": 4,
                                                                    "component": "Sərbəst iş 2", "rubric": huge})
    assert r.status == 400
