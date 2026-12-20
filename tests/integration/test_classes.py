"""Task 50 (CW-22): «Siniflərim». A card per course and group the teacher's units reach, with today's students and the
counts of its published work (to check, missing, handed in late, graded and not returned) matching a hand count; the
class page, an assignment's status with who has not handed in, and the review queue across classes, oldest first. A
seminar teacher sees their own group only; the number of queries does not grow with the cards."""
import pytest

from tests.integration.classfix import assignment, build_class, due, enrol, q, run, teacher, uid, unit
from zeka.legacy import store


@pytest.fixture(scope="module")
def k(app_db):
    k = build_class(app_db, "CW-401")
    lead, ta = k["lead"], k["ta"]
    g1, _, _ = k["groups"]
    a1 = assignment(lead, k["course"], title="Keçmiş", due_at=due(-1))
    a2 = assignment(lead, k["course"], title="Gələcək", due_at=due(2))
    a3 = assignment(ta, k["course"], title="Seminar", due_at=due(4))
    assert [t["group_id"] for t in a3["targets"]] == [g1]
    k["s1"].post(f"/api/assignments/{a1['id']}/submit", {"text": "gec"})                       # ungraded, late
    late3 = k["s3"].post(f"/api/assignments/{a1['id']}/submit", {"text": "gec"}).json["id"]     # graded, not returned, late
    assert lead.post(f"/api/submissions/{late3}/grade", {"version_no": 1, "score": 1}).status == 200
    done = k["s1"].post(f"/api/assignments/{a2['id']}/submit", {"text": "vaxtında"}).json["id"]  # returned
    assert lead.post(f"/api/submissions/{done}/grade", {"version_no": 1, "score": 3}).status == 200
    assert lead.post(f"/api/submissions/{done}/return").status == 200
    k["s2"].post(f"/api/assignments/{a2['id']}/submit", {"text": "vaxtında"})                   # ungraded
    return {**k, "a1": a1["id"], "a2": a2["id"], "a3": a3["id"]}


def cards(client, course: int) -> dict:
    return {(c["group_id"], c["subgroup"]): c for c in client.get("/api/classes").json["cards"] if c["course_id"] == course}


COUNTS = ("students", "assignments", "ungraded", "missing", "late", "unreturned")


def test_the_cards_count_what_a_hand_count_gives(k):
    g1, g2, g3 = k["groups"]
    got = {g: {x: c[x] for x in COUNTS} for (g, _), c in cards(k["lead"], k["course"]).items()}
    assert got == {g1: {"students": 1, "assignments": 3, "ungraded": 1, "missing": 0, "late": 1, "unreturned": 0},
                   g2: {"students": 1, "assignments": 2, "ungraded": 1, "missing": 1, "late": 0, "unreturned": 0},
                   g3: {"students": 1, "assignments": 2, "ungraded": 0, "missing": 0, "late": 1, "unreturned": 1}}
    lead = cards(k["lead"], k["course"])
    assert lead[(g1, None)]["kinds"] == ["lecture"] and lead[(g1, None)]["next_due"] == due(2)
    assert lead[(g1, None)]["group"] == "İT-25-1" and lead[(g1, None)]["code"] == "CW-401"


def test_a_seminar_teacher_sees_the_card_of_their_own_group_only(k):
    g1 = k["groups"][0]
    mine = cards(k["ta"], k["course"])
    assert list(mine) == [(g1, None)] and mine[(g1, None)]["kinds"] == ["seminar"]
    assert {x: mine[(g1, None)][x] for x in COUNTS} == {"students": 1, "assignments": 3, "ungraded": 1, "missing": 0, "late": 1, "unreturned": 0}
    head = k["lead"].get("/api/classes").json
    assert head["to_review"] >= 2


def review_all(client) -> list[dict]:
    """Every page of a teacher's review queue (the demo's own course has works to check too, CW-53)."""
    out, page = [], 1
    while True:
        r = client.get(f"/api/classes/review?page={page}").json
        out += r["items"]
        if r["page"] >= r["pages"]:
            return out
        page += 1


def test_the_review_queue_is_the_teacher_s_own_ungraded_work_oldest_first(k):
    mine = [x for x in review_all(k["lead"]) if x["course_id"] == k["course"]]
    assert [(x["student_id"], x["assignment_id"]) for x in mine] == [(uid("aysel"), k["a1"]), (uid("s002"), k["a2"])]
    assert all(x["submitted_at"] for x in mine) and mine[0]["late"] == 1 and "text" not in mine[0]
    theirs = [x for x in review_all(k["ta"]) if x["course_id"] == k["course"]]
    assert [x["student_id"] for x in theirs] == [uid("aysel")]
    page = k["lead"].get("/api/classes/review?page=99").json
    assert page["page"] == page["pages"] and page["total"] >= 2
    assert k["lead"].get("/api/classes/review?page=x").status == 400
    assert q("SELECT 1 FROM audit WHERE action='read_class_list' AND detail LIKE '#review%'")


def test_the_class_page_lists_its_students_and_each_one_s_state(k):
    g1, g2, _ = k["groups"]
    page = k["lead"].get(f"/api/classes/{k['course']}/{g1}").json
    assert [s["id"] for s in page["students"]] == [uid("aysel")] and page["group"] == "İT-25-1"
    by = {a["id"]: a for a in page["assignments"]}
    me = str(uid("aysel"))
    assert {aid: by[aid]["cells"][me]["state"] for aid in (k["a1"], k["a2"], k["a3"])} == \
        {k["a1"]: "submitted", k["a2"]: "returned", k["a3"]: "assigned"}
    assert by[k["a1"]]["cells"][me]["late"] is True and by[k["a2"]]["cells"][me]["score"] == 3
    assert k["a3"] not in {a["id"] for a in k["lead"].get(f"/api/classes/{k['course']}/{g2}").json["assignments"]}, "another group's"
    assert k["ta"].get(f"/api/classes/{k['course']}/{g2}").status == 404
    assert k["tb"].get(f"/api/classes/{k['course']}/{g1}").status == 404
    assert k["ta"].get(f"/api/classes/{k['course']}/{g1}?subgroup=1").status == 404, "nobody in that subgroup"
    assert k["ta"].get(f"/api/classes/{k['course']}/987654").status == 404


def test_the_status_page_names_who_has_not_handed_in(k):
    g2 = k["groups"][1]
    st = k["lead"].get(f"/api/assignments/{k['a1']}/status").json
    rows = {r["student_id"]: r for r in st["rows"]}
    assert {u: rows[uid(u)]["state"] for u in ("aysel", "s002", "s003")} == {"aysel": "submitted", "s002": "missing", "s003": "graded"}
    assert st["counts"]["missing"] == 1 and rows[uid("aysel")]["late"] == 1 and rows[uid("s002")]["submission_id"] is None
    assert [r["student_id"] for r in k["lead"].get(f"/api/assignments/{k['a1']}/status?group={g2}").json["rows"]] == [uid("s002")]
    assert [r["student_id"] for r in k["ta"].get(f"/api/assignments/{k['a1']}/status").json["rows"]] == [uid("aysel")]
    assert k["s1"].get(f"/api/assignments/{k['a1']}/status").status == 403
    assert q("SELECT 1 FROM audit WHERE action='read_class_list' AND detail LIKE ?", (f"#A{k['a1']} %",)), "SA-04: one row per list"


def test_a_student_who_left_still_shows_with_their_work(k):
    today = store.now().date().isoformat()
    run("UPDATE enrollments SET end_date=? WHERE user_id=? AND course_id=?", (today, uid("s003"), k["course"]))
    try:
        rows = {r["student_id"]: r for r in k["lead"].get(f"/api/assignments/{k['a1']}/status").json["rows"]}
        assert rows[uid("s003")]["left"] is True and rows[uid("s003")]["score"] == 1
        assert uid("s003") not in {r["student_id"] for r in k["lead"].get(f"/api/assignments/{k['a2']}/status").json["rows"]}
    finally:
        run("UPDATE enrollments SET end_date=NULL WHERE user_id=? AND course_id=?", (uid("s003"), k["course"]))


def test_the_number_of_queries_does_not_grow_with_the_cards(app_db, k, monkeypatch):
    name = q("SELECT username FROM users WHERE role='teacher' AND status='active' AND id NOT IN (SELECT teacher_id FROM courses "
             "WHERE teacher_id IS NOT NULL) AND id NOT IN (SELECT teacher_id FROM teaching_units WHERE teacher_id IS NOT NULL) "
             "ORDER BY id LIMIT 1")[0]["username"]
    t, groups = teacher(app_db, name), k["groups"]

    def course(code: str, gs) -> int:
        stamp = store.iso(store.now())
        cid = run("INSERT INTO courses(code,name,teacher_id,credits,department_id,term_id,active,created_at,updated_at) "
                  "SELECT ?, ?, ?, 5, department_id, term_id, 1, ?, ? FROM courses WHERE id=1", (code, f"Say {code}", uid(name), stamp, stamp))
        unit(cid, "lecture", uid(name), list(gs))
        for s in ("aysel", "s002", "s003"):
            enrol(cid, s)
        return cid
    first = course("CW-Q0", groups[:1])
    statements: list[str] = []
    real = store.connect

    def traced():
        c = real()
        c.set_trace_callback(statements.append)
        return c
    monkeypatch.setattr(store, "connect", traced)

    def count() -> tuple[int, int]:
        statements.clear()
        got = t.get("/api/classes").json["cards"]
        return len(statements), len(got)
    count()
    before, n = count()
    assert n == 1
    for i in range(1, 5):
        cid = course(f"CW-Q{i}", groups)
        a = assignment(t, cid, title=f"Say {i}")
        k["s1"].post(f"/api/assignments/{a['id']}/submit", {"text": "x"})
    assignment(t, first, title="Birinci")
    after, n = count()
    assert n == 13 and after == before, (before, after)
