"""Task 50 (CW-41, decision 22): an assignment linked to a week of the course's published syllabus, read only through
syllabus.service.published_for. No published plan: the link is empty and the assignment is still set; a week outside the
plan is refused; the topic's text is copied, so a later syllabus leaves an old assignment's topic as it was."""
import json
import re
from pathlib import Path

import pytest

from tests.integration.classfix import assignment, build_class, due, run
from zeka.legacy import store
from zeka.modules.classwork import service


def publish_plan(course: int, version: int, plan: list[dict]):
    run("INSERT INTO syllabus_versions(course_id, version, status, data, created_at) VALUES(?,?,?,?,?)",
        (course, version, "published", json.dumps({"plan": plan}), store.iso(store.now())))


@pytest.fixture(scope="module")
def k(app_db):
    return build_class(app_db, "CW-411")


def test_without_a_published_plan_the_link_is_empty_and_the_assignment_is_set(k):
    lead = k["lead"]
    assert lead.get(f"/api/courses/{k['course']}/weeks").json == {"weeks": [], "published": False}
    r = lead.post(f"/api/courses/{k['course']}/assignments", {"title": "Həftəsiz", "body": "x", "due_at": due(3), "max_score": 2,
                                                              "component": "Sərbəst iş 2", "week": 1})
    assert r.status == 400, "no plan: no week to link"
    a = assignment(lead, k["course"], title="Həftəsiz")
    assert a["week"] is None and a["topic"] is None
    assert k["s1"].get(f"/api/courses/{k['course']}/weeks").status == 403


def test_a_week_of_the_plan_copies_its_topic_and_keeps_it_when_the_plan_changes(k):
    lead, ta = k["lead"], k["ta"]
    publish_plan(k["course"], 1, [{"week": 1, "topic": "Om qanunu"}, {"week": 2, "topic": "Kirxhof qanunları"}])
    assert [w["week"] for w in lead.get(f"/api/courses/{k['course']}/weeks").json["weeks"]] == [1, 2]
    assert ta.get(f"/api/courses/{k['course']}/weeks").json["published"] is True, "a seminar teacher of the course reads it too"
    for bad in (3, 0, "2", True, 1.5):
        r = lead.post(f"/api/courses/{k['course']}/assignments", {"title": "Plandan kənar", "body": "x", "due_at": due(3), "max_score": 2,
                                                                  "component": "Sərbəst iş 2", "week": bad})
        assert r.status == 400, bad
    a = assignment(lead, k["course"], title="İkinci həftə", week=2)
    assert (a["week"], a["topic"]) == (2, "Kirxhof qanunları")
    seen = k["s1"].get(f"/api/assignments/{a['id']}").json
    assert (seen["week"], seen["topic"]) == (2, "Kirxhof qanunları")
    publish_plan(k["course"], 2, [{"week": 1, "topic": "Om qanunu"}, {"week": 2, "topic": "Dövrələrin təhlili"}])
    assert lead.put(f"/api/assignments/{a['id']}", {"title": "İkinci həftə (yeni ad)"}).json["topic"] == "Kirxhof qanunları"
    assert lead.put(f"/api/assignments/{a['id']}", {"week": 2}).json["topic"] == "Kirxhof qanunları", "the same week keeps its text"
    assert lead.put(f"/api/assignments/{a['id']}", {"week": 1}).json["topic"] == "Om qanunu"
    assert lead.put(f"/api/assignments/{a['id']}", {"week": 2}).json["topic"] == "Dövrələrin təhlili"
    out = lead.put(f"/api/assignments/{a['id']}", {"week": None}).json
    assert (out["week"], out["topic"]) == (None, None)
    assert lead.put(f"/api/assignments/{a['id']}", {"week": 9}).status == 400


def test_classwork_reads_the_syllabus_through_its_service_only():
    src = Path(service.__file__).read_text(encoding="utf-8")
    assert "syllabus.published_for(" in src
    for f in Path(service.__file__).parent.glob("*.py"):
        assert not re.search(r"syllabus(\.| import )repo|syllabus_versions", f.read_text(encoding="utf-8")), f
