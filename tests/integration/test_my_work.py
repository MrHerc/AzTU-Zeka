"""Task 50 (CW-13; SA-06, SA-07): "My work". Every published assignment of the student's courses that is for them today, in
the state classwork.domain gives it (one example of each), filtered by tab, course and dates; graded tests and exams
listed for reading; a draft or another group's assignment nowhere; a fixed number of queries whatever the count of
courses and assignments; the menu's badge counts what is still to hand in."""
import pytest

from tests.integration.classfix import assignment, build_class, due, q, run, uid
from zeka.legacy import store
from zeka.modules.classwork import domain


@pytest.fixture(scope="module")
def k(app_db):
    k = build_class(app_db, "CW-303")
    lead, s1, cid = k["lead"], k["s1"], k["course"]
    made = {}
    for name, extra in (("assigned", {}), ("missing", {"due_at": due(-1)}), ("submitted", {}), ("graded", {}), ("returned", {}),
                        ("revision", {}), ("late", {"due_at": due(-1)})):
        made[name] = assignment(lead, cid, title=f"İş: {name}", **extra)["id"]
    subs = {n: s1.post(f"/api/assignments/{made[n]}/submit", {"text": n}).json["id"] for n in ("submitted", "graded", "returned", "revision", "late")}
    for n in ("graded", "returned"):
        assert lead.post(f"/api/submissions/{subs[n]}/grade", {"version_no": 1, "score": 2}).status == 200
    run("UPDATE submissions SET returned_at=graded_at, returned_by=graded_by WHERE id=?", (subs["returned"],))
    run("UPDATE submissions SET revision_at=?, revision_note='Yenidən' WHERE id=?", (store.iso(store.now()), subs["revision"]))
    return {**k, "made": made}


def mine(s, **query) -> dict:
    qs = "&".join(f"{a}={b}" for a, b in query.items())
    r = s.get("/api/me/work" + (f"?{qs}" if qs else ""))
    assert r.status == 200, r.text
    return r.json


def test_each_state_is_the_one_the_domain_gives(k):
    items = {x["id"]: x for x in mine(k["s1"], course=k["course"])["items"]}
    want = {"assigned": ("assigned", "todo"), "missing": ("missing", "missing"), "submitted": ("submitted", "submitted"),
            "graded": ("submitted", "submitted"), "returned": ("returned", "returned"), "revision": ("revision", "todo"),
            "late": ("submitted", "submitted")}
    t_now = store.iso(store.now())
    for name, aid in k["made"].items():
        x = items[aid]
        assert (x["state"], x["tab"]) == want[name], name
        sub = q("SELECT * FROM submissions WHERE assignment_id=? AND student_id=?", (aid, uid("aysel")))
        assert x["state"] == domain.student_state(sub[0] if sub else None, x["due_at"], t_now), name
    assert items[k["made"]["late"]]["submission"]["late"] == 1 and items[k["made"]["returned"]]["submission"]["score"] == 2
    assert "score" not in items[k["made"]["graded"]]["submission"], "a score not returned is not there (SA-06)"


def test_the_tabs_count_and_filter(k):
    all_ = mine(k["s1"], course=k["course"])
    assert all_["counts"] == {"todo": 2, "missing": 1, "submitted": 3, "returned": 1}
    for tab, n in all_["counts"].items():
        got = mine(k["s1"], course=k["course"], status=tab)
        assert len(got["items"]) == n and {x["tab"] for x in got["items"]} == {tab} and got["counts"] == all_["counts"]
    today = store.now().date().isoformat()
    soon = mine(k["s1"], course=k["course"], **{"from": today, "to": due(4)[:10]})
    assert {x["id"] for x in mine(k["s1"], course=k["course"], days=4)["items"]} == {x["id"] for x in soon["items"]}, "?days=4: today on"
    assert k["made"]["missing"] not in {x["id"] for x in soon["items"]} and k["made"]["assigned"] in {x["id"] for x in soon["items"]}
    assert {c["id"] for c in all_["courses"]} >= {k["course"]}


def test_a_draft_and_another_group_s_assignment_are_nowhere(k):
    """SA-07: a draft (no publication time yet) reads as missing on every student route; and so does another group's."""
    s1, s2 = k["s1"], k["s2"]
    draft = assignment(k["lead"], k["course"], title="Qaralama")["id"]
    run("UPDATE assignments SET published_at=NULL WHERE id=?", (draft,))
    other = assignment(k["tb"], k["course"], title="İT-25-2 üçün")["id"]
    for aid in (draft, other):
        assert aid not in {x["id"] for x in mine(s1)["items"]}
        assert aid not in {x["id"] for x in s1.get(f"/api/courses/{k['course']}/assignments").json}
        assert s1.get(f"/api/assignments/{aid}").status == 404
        assert s1.post(f"/api/assignments/{aid}/submit", {"text": "x"}).status == 404
        assert s1.get(f"/api/assignments/{aid}/comments").status == 404
    assert other in {x["id"] for x in mine(s2)["items"]}
    assert k["lead"].get(f"/api/assignments/{draft}").status == 200, "its teacher sees the draft"


def test_the_number_of_queries_does_not_grow_with_courses_and_assignments(app_db, k, monkeypatch):
    s1 = k["s1"]
    statements: list[str] = []
    real = store.connect

    def traced():
        c = real()
        c.set_trace_callback(statements.append)
        return c
    monkeypatch.setattr(store, "connect", traced)

    def count() -> int:
        statements.clear()
        mine(s1)
        return len(statements)
    before = count()
    courses = [r["course_id"] for r in q("SELECT course_id FROM enrollments WHERE user_id=?", (uid("aysel"),))]
    assert len(courses) >= 6
    t = store.iso(store.now())
    for i in range(40):
        run("INSERT INTO assignments(course_id,title,body,due_at,max_score,component,late_rule,created_by,created_at,updated_at,published_at) "
            "VALUES(?,?,'x',?,3,'Sərbəst iş 2','mark',?,?,?,?)", (courses[i % 6], f"Sayğac {i}", due(i % 9 - 3), uid("rauf"), t, t, t))
    assert len(mine(s1)["items"]) >= 40 + 7
    assert count() == before


def test_bad_filters_are_400(k):
    for qs in ("status=all", "from=2026-1-1", "to=sabah", "course=abc", "days=x"):
        assert k["s1"].get(f"/api/me/work?{qs}").status == 400, qs
    assert k["lead"].get("/api/me/work").status == 403


def test_graded_tests_and_exams_are_listed_to_read(k):
    w = mine(k["s1"])
    assert all({"id", "title", "course", "done"} <= set(x) for x in w["tests"])
    assert all({"opens_at", "closes_at", "title", "course"} <= set(x) for x in w["exams"])


def test_the_badge_counts_what_is_still_to_hand_in(k):
    w = mine(k["s1"])
    assert k["s1"].get("/api/badges").json["work"] == w["counts"]["todo"]


def test_the_work_is_ordered_by_the_student_s_own_due_time(k):
    """WALK-4: an extension moves a work after one due sooner, in «İşlərim», the week's card and the course's list."""
    lead, s1, cid = k["lead"], k["s1"], k["course"]
    early = assignment(lead, cid, title="Uzadılan iş", due_at=due(1))["id"]
    later = assignment(lead, cid, title="Daha tez bitən iş", due_at=due(2))["id"]
    assert k["ta"].post(f"/api/assignments/{early}/extend", {"student_id": uid("aysel"), "due_at": due(4)}).status == 200
    for items in (mine(s1)["items"], mine(s1, days=7)["items"], s1.get(f"/api/courses/{cid}/assignments").json):
        ids = [x["id"] for x in items]
        assert ids.index(later) < ids.index(early), "the extended one comes after"
        assert [x["due_at"] for x in items] == sorted(x["due_at"] for x in items)
