"""What the syllabus program's screens read from the API (batch 4: S12, S16, E8): the editor's own placeholder check, a
version's steps on the read screen, one course's waiting version for the read screen's «Qərar ver», the term's teaching
weeks for «Cədvəlim» and the published AI policy's lock for the tutor settings. Each test makes its own course."""
import itertools

import pytest

from tests.sylhelp import aligned
from zeka.core import tenant
from zeka.legacy import store
from zeka.modules.syllabus import domain

CODES = (f"SCR-{n}" for n in itertools.count(101))


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


@pytest.fixture(scope="module")
def w(app_db):
    term = q("SELECT id FROM academic_terms WHERE active=1")[0]["id"]
    dep = q("SELECT department_id FROM users WHERE username='kafedra'")[0]["department_id"]
    return {"admin": app_db.client("admin"), "teacher": app_db.client("teacher"), "head": app_db.client("dept_head"),
            "registrar": app_db.client("academic_office"), "office": app_db.client("office"), "term": term, "department": dep}


def course(w):
    r = w["admin"].post("/api/directory/courses", {"code": next(CODES), "name": "Ekran sınağı", "credits": 5, "term_id": w["term"],
                                                    "teacher_id": w["teacher"].user["id"], "department_id": w["department"]})
    assert r.status == 200, r.text
    return r.json["id"]


def saved(w, cid, ai="limited"):
    d = w["teacher"].post(f"/api/syllabi/{cid}/draft").json["data"]
    d["outcomes"] = [{"id": "N1", "text": "Dövrənin parametrlərini hesablayır", "bloom": "apply"}]
    d["rules"]["ai_policy"] = ai
    r = w["teacher"].put(f"/api/syllabi/{cid}", {"data": aligned(d)})
    assert r.status == 200, r.text
    return r.json["latest"]["id"]


def step(w, who, cid, vid, action, **body):
    r = w[who].post(f"/api/syllabi/{cid}/versions/{vid}/{action}", body)
    assert r.status == 200, r.text
    return r.json


def test_the_state_names_the_placeholder_topics_the_editor_checks_while_it_is_edited(w):
    st = w["teacher"].get(f"/api/syllabi/{course(w)}").json
    assert st["placeholders"] == sorted(domain.PLACEHOLDERS) and domain.NO_TOPIC in st["placeholders"]


def test_a_version_lists_its_steps_with_who_and_when(w):
    cid = course(w)
    vid = saved(w, cid)
    assert w["head"].get(f"/api/syllabi/{cid}/versions/{vid}").json["steps"] == []
    step(w, "teacher", cid, vid, "submit")
    step(w, "head", cid, vid, "approve", protocol_no="3", protocol_date="2026-11-18")
    v = w["office"].get(f"/api/syllabi/{cid}/versions/{vid}").json
    assert [x["action"] for x in v["steps"]] == ["submit", "approve"] and all(x["who"] and x["at"] for x in v["steps"])
    assert (v["protocol_no"], v["protocol_date"]) == ("3", "2026-11-18")


def test_the_queue_gives_one_course_s_waiting_version_for_the_read_screen(w):
    one, other = course(w), course(w)
    first, second = saved(w, one), saved(w, other)
    step(w, "teacher", one, first, "submit")
    step(w, "teacher", other, second, "submit")
    items = w["head"].get(f"/api/syllabi/queue?course={one}").json["items"]
    assert [x["id"] for x in items] == [first] and items[0]["actions"] == ["approve", "return"]
    assert w["registrar"].get(f"/api/syllabi/queue?course={one}").json["items"] == []     # not approved yet: not the office's
    assert len(w["head"].get("/api/syllabi/queue").json["items"]) >= 2                    # without it, the whole queue


def test_my_timetable_names_the_term_s_teaching_weeks(w):
    cid = q("SELECT id FROM courses WHERE code='ELM-2105'")[0]["id"]
    c = store.connect()
    try:
        weeks = tenant.load(c)["timetable"]["weeks_expected"]
    finally:
        c.close()
    mine = w["teacher"].get(f"/api/timetable/courses/{cid}/mine").json
    assert mine["term"]["weeks_expected"] == weeks == 15
    assert max(x["week"] for x in mine["weeks"]) <= weeks           # the demo term is 15 teaching weeks: no «week 16»


def test_the_tutor_settings_know_a_forbidding_policy_locks_the_tutor(w):
    cid = course(w)
    before = w["teacher"].get(f"/api/courses/{cid}").json
    assert before["tutor_allowed"] is None and before["tutor_policy_locked"] is False
    vid = saved(w, cid, ai="forbidden")
    step(w, "teacher", cid, vid, "submit")
    step(w, "head", cid, vid, "approve")
    step(w, "registrar", cid, vid, "publish", override=True, note="Kafedranın qərarı")
    after = w["teacher"].get(f"/api/courses/{cid}").json
    assert after["tutor_allowed"] == ["socratic"] and after["tutor_policy_locked"] is True
