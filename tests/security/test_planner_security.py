"""The student's planner (Task 54): the security amendments of batch B1 (docs/plans/student/security-amendments.md).

STA-01  an item or a block that is not the student's answers byte for byte like one that does not exist;
STA-02  a body's extra key (``student_id``, ``id``) is a 400 and writes nothing for anybody;
STA-03  the write limit (shared by the workers), the cap of «Lazım deyil» rows, two writes at once;
STA-04  a planner write leaves no audit row and muting has no handler of its own;
STA-05  only a reach for what is not the student's (404) is traced, an everyday refusal is not;
STA-15  only a student reaches a planner route (an exam session reaches none: tests/security/test_exam_scope.py);
STA-45  no planner route takes or gives a file;
PL-09   no read writes.
"""
import json
import threading
from datetime import timedelta
from pathlib import Path

import pytest

from tests.integration.classfix import assignment, build_class, due, q, run, uid
from tests.integration.test_planner_week import exam_row, plan_row, roster
from tests.security.test_grade_integrity import traced
from zeka.legacy import common, store

MATRIX = json.loads((Path(__file__).parent / "matrix.json").read_text(encoding="utf-8"))
ROUTES = sorted(k for k in MATRIX if " /api/planner/" in k)
API = "/api/planner"
DAY = "2026-11-20"
CASES = ["other group's work", "draft work", "missing work", "archived work", "work for another group of the course",
         "other student's plan", "missing plan step", "exam not on the roster", "draft exam", "missing exam"]


@pytest.fixture(scope="module")
def k(app_db):
    k = build_class(app_db, "PL-SEC")
    _, g2, g3 = k["groups"]
    soon = store.now().replace(hour=9, minute=0, second=0) + timedelta(days=5)
    k["mine"] = assignment(k["lead"], k["course"], title="Mənim işim", due_at=due(4))["id"]
    archived = assignment(k["lead"], k["course"], title="Arxiv", due_at=due(4))["id"]
    run("UPDATE assignments SET active=0 WHERE id=?", (archived,))
    retake = exam_row(k["course"], "Təkrar", soon, attempt_no=2)
    roster(retake, "s002", "eligible")
    k["foreign"] = {
        "other group's work": ("work", str(assignment(k["lead"], k["course"], title="Yad", due_at=due(4), targets=[{"group_id": g2}])["id"])),
        "draft work": ("work", str(assignment(k["lead"], k["course"], title="Qaralama", draft=True, due_at=due(4))["id"])),
        "missing work": ("work", "999999"),
        "archived work": ("work", str(archived)),
        "work for another group of the course": ("work", str(assignment(k["lead"], k["course"], title="Başqasına", due_at=due(4),
                                                                       targets=[{"group_id": g3}])["id"])),
        "other student's plan": ("step", f"plan:{plan_row(k['course'], 's002', [{'kind': 'read', 'title': 'x', 'link': '/x'}])}:0"),
        "missing plan step": ("step", f"plan:{plan_row(k['course'], 'aysel', [{'kind': 'read', 'title': 'x', 'link': '/x'}])}:7"),
        "exam not on the roster": ("exam", str(retake)),
        "draft exam": ("exam", str(exam_row(k["course"], "Qaralama", soon, "draft"))),
        "missing exam": ("exam", "999999"),
    }
    return k


def clean():
    for t in ("planner_blocks", "planner_skips", "planner_prefs"):
        run(f"DELETE FROM {t}")  # nosec B608 - constant names


def call(client, key: str, ident: int = 1, body=None):
    method, path = key.split(" ", 1)
    path = path.replace("{id:int}", str(ident))
    if method == "GET":
        return client.get(path)
    return client.request(method, path, body if body is not None else {})


@pytest.fixture
def statements(monkeypatch):
    ran: list[str] = []
    real = common._note_write
    monkeypatch.setattr(common, "_note_write", lambda req, sql: ran.append(sql) or real(req, sql))
    return ran


# ---------------------------------------------------------------- STA-15, STA-45
def test_the_matrix_keeps_the_planner_to_students_and_no_file():
    assert len(ROUTES) == 11                       # B1: 10; B2 adds GET /api/planner/warnings
    for key in ROUTES:
        assert MATRIX[key]["access"] == ["student"] and not MATRIX[key]["demo"] and not MATRIX[key].get("upload"), key


@pytest.mark.parametrize("role", ["teacher", "office", "leader", "admin"])
def test_no_other_role_reaches_a_planner_route(app_db, k, role):
    c = app_db.client(role)
    for key in ROUTES:
        r = call(c, key, 1, {"kind": "work", "ref": str(k["mine"]), "day": DAY, "start": "20:00"})
        assert r.status == 403, (role, key, r.status)
    assert not q("SELECT 1 FROM planner_blocks WHERE student_id=?", (c.user["id"],))


def test_a_department_head_reaches_none_either(k, department_head):
    c = department_head(k["course"])
    assert all(call(c, key).status == 403 for key in ROUTES)


# ---------------------------------------------------------------- STA-01
@pytest.mark.parametrize("case", CASES)
def test_an_item_out_of_reach_answers_as_one_that_does_not_exist(k, case):
    clean()
    kind, ref = k["foreign"][case]
    base = k["s1"].post(f"{API}/blocks", {"kind": "work", "ref": "999998", "day": DAY, "start": "20:00"})
    assert base.status == 404
    r = k["s1"].post(f"{API}/blocks", {"kind": kind, "ref": ref, "day": DAY, "start": "20:00"})
    assert (r.status, r.body) == (base.status, base.body), (case, r.text)
    s = k["s1"].put(f"{API}/skips", {"kind": kind, "ref": ref})
    assert (s.status, s.body) == (base.status, base.body), (case, s.text)
    assert not q("SELECT 1 FROM planner_blocks") and not q("SELECT 1 FROM planner_skips")


def test_another_student_s_block_answers_as_one_that_does_not_exist(k):
    clean()
    other = k["s2"].post(f"{API}/blocks", {"kind": "work", "ref": str(k["mine"]), "day": DAY, "start": "20:00"})
    assert other.status == 201, other.text
    bid = other.json["id"]
    for method, body in (("PUT", {"day": DAY, "start": "19:00"}), ("DELETE", None)):
        a = k["s1"].request(method, f"{API}/blocks/{bid}", body)
        b = k["s1"].request(method, f"{API}/blocks/{10 ** 9}", body)
        assert (a.status, a.body) == (b.status, b.body) and a.status == 404, (method, a.text)
    assert q("SELECT day, start FROM planner_blocks WHERE id=?", (bid,)) == [{"day": DAY, "start": "20:00"}]


# ---------------------------------------------------------------- STA-02
@pytest.mark.parametrize("path,method,body", [
    ("/blocks", "POST", {"kind": "work", "ref": None, "day": DAY, "start": "21:00", "student_id": None}),
    ("/blocks/{bid}", "PUT", {"day": DAY, "start": "19:00", "student_id": None}),
    ("/blocks/{bid}", "PUT", {"day": DAY, "start": "19:00", "id": 1}),
    ("/skips", "PUT", {"kind": "work", "ref": None, "student_id": None}),
    ("/skips", "DELETE", {"kind": "work", "ref": None, "student_id": None}),
    ("/prefs", "PUT", {"daily_max": 1, "student_id": None}),
])
def test_an_extra_key_is_refused_and_writes_nothing(k, path, method, body):
    clean()
    mine = k["s1"].post(f"{API}/blocks", {"kind": "work", "ref": str(k["mine"]), "day": DAY, "start": "20:00"}).json
    other = uid("s002")
    body = {key: (str(k["mine"]) if key == "ref" else other if key == "student_id" else v) for key, v in body.items()}
    before = q("SELECT * FROM planner_blocks"), q("SELECT * FROM planner_skips"), q("SELECT * FROM planner_prefs")
    r = k["s1"].request(method, API + path.replace("{bid}", str(mine["id"])), body)
    assert r.status == 400, r.text
    assert (q("SELECT * FROM planner_blocks"), q("SELECT * FROM planner_skips"), q("SELECT * FROM planner_prefs")) == before
    assert not q("SELECT 1 FROM planner_blocks WHERE student_id=?", (other,))


# ---------------------------------------------------------------- STA-03
def test_the_sixty_first_write_in_a_minute_is_refused(k, rate_limits):
    clean()
    for i in range(60):
        assert k["s1"].put(f"{API}/prefs", {"daily_max": i % 6}).status == 200, i
    assert k["s1"].put(f"{API}/prefs", {"daily_max": 2}).status == 429
    assert q("SELECT COUNT(*) n FROM rate_hits WHERE name='planner_write' AND key=?", (f"u{k['s1'].user['id']}",))[0]["n"] == 60


def test_at_most_two_hundred_items_are_turned_off(k):
    clean()
    t = store.iso(store.now())
    c = store.connect()
    try:
        c.executemany("INSERT INTO planner_skips(student_id,kind,ref,created_at) VALUES(?,?,?,?)",
                      [(k["s1"].user["id"], "work", str(900000 + i), t) for i in range(200)])
        c.commit()
    finally:
        c.close()
    r = k["s1"].put(f"{API}/skips", {"kind": "work", "ref": str(k["mine"])})
    assert r.status == 409 and "200" in r.json["error"]
    run("DELETE FROM planner_skips WHERE ref=?", ("900000",))
    assert k["s1"].put(f"{API}/skips", {"kind": "work", "ref": str(k["mine"])}).status == 200
    clean()


def test_two_writes_at_once_never_pass_the_rules(app_db, k):
    clean()
    other = assignment(k["lead"], k["course"], title="İkinci iş", due_at=due(4))["id"]
    out: list = []

    def go(ref):
        out.append(k["s1"].post(f"{API}/blocks", {"kind": "work", "ref": str(ref), "day": DAY, "start": "20:00"}).status)

    for refs in ((k["mine"], other), (k["mine"], k["mine"])):
        clean()
        out.clear()
        ts = [threading.Thread(target=go, args=(r,)) for r in refs]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        assert sorted(out) == ([201, 409] if refs[0] != refs[1] else [200, 201]), out
        assert q("SELECT COUNT(*) n FROM planner_blocks WHERE day=? AND start='20:00'", (DAY,))[0]["n"] == 1


# ---------------------------------------------------------------- STA-04, STA-05
def test_planner_writes_leave_no_audit_and_muting_has_no_handler_of_its_own(k):
    clean()
    audit = q("SELECT COUNT(*) n FROM audit")[0]["n"]
    events = q("SELECT COALESCE(MAX(id), 0) m FROM events")[0]["m"]
    s = k["s1"]
    b = s.post(f"{API}/blocks", {"kind": "work", "ref": str(k["mine"]), "day": DAY, "start": "20:00"}).json
    assert s.put(f"{API}/blocks/{b['id']}", {"day": DAY, "start": "19:00"}).status == 200
    assert s.put(f"{API}/skips", {"kind": "work", "ref": str(k["mine"])}).status == 200
    for body in ({"mute": ["attendance"]}, {"daily_max": 2}, {"mute": ["score"]}):
        assert s.put(f"{API}/prefs", body).status == 200
    assert q("SELECT COUNT(*) n FROM audit")[0]["n"] == audit
    acts = [r["action"] for r in q("SELECT action FROM events WHERE id>? AND user_id=? ORDER BY id", (events, s.user["id"]))]
    assert len(acts) == 6 and acts[-3:] == [acts[-1]] * 3 and "mute" not in acts[-1], acts


def test_a_reach_for_another_s_block_is_traced_and_an_everyday_refusal_is_not(app_db, k):
    clean()
    other = k["s2"].post(f"{API}/blocks", {"kind": "work", "ref": str(k["mine"]), "day": DAY, "start": "20:00"}).json
    traced(k["s1"], k["s1"].put(f"{API}/blocks/{other['id']}", {"day": DAY, "start": "19:00"}), 404)
    traced(k["s1"], k["s1"].post(f"{API}/blocks", {"kind": "work", "ref": k["foreign"]["other group's work"][1], "day": DAY,
                                                   "start": "19:00"}), 404)
    mine = k["s1"].post(f"{API}/blocks", {"kind": "work", "ref": str(k["mine"]), "day": DAY, "start": "18:00"}).json
    run("INSERT INTO lessons(course_id,day,start,end,kind,room,status) VALUES(?,?,?,?,'lecture','A-1','scheduled')",
        (k["course"], "2026-11-21", "15:00", "16:20"))
    for body, status in (({"day": "2026-11-19", "start": "08:00"}, 400), ({"day": "2026-11-21", "start": "15:30"}, 409),
                         ({"day": DAY, "start": "18:00", "end": "20:00"}, 400)):
        r = k["s1"].put(f"{API}/blocks/{mine['id']}", body)
        assert r.status == status, r.text
        assert not q("SELECT 1 FROM audit WHERE request_id=?", (r.headers["X-Request-Id"],))


# ---------------------------------------------------------------- PL-09
def test_no_read_writes(k, statements):
    clean()
    assert k["s1"].post(f"{API}/blocks", {"kind": "work", "ref": str(k["mine"]), "day": DAY, "start": "20:00"}).status == 201
    plans = q("SELECT id, plan, updated_at FROM interventions WHERE student_id=? ORDER BY id", (k["s1"].user["id"],))
    for key in [x for x in ROUTES if x.startswith("GET ")]:
        statements.clear()
        assert call(k["s1"], key).status == 200, key
        writes = [x for x in statements if x.lstrip()[:7].upper().startswith(("INSERT", "UPDATE", "DELETE", "REPLACE")) and "sessions" not in x]
        assert writes == [], (key, writes)
    assert q("SELECT id, plan, updated_at FROM interventions WHERE student_id=? ORDER BY id", (k["s1"].user["id"],)) == plans
