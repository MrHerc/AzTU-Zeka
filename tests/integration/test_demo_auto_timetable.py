"""The demo's automatic semester timetable (the owner, 2026-12-04).

The demo seeds the term after the current one (spring 2027 on the suite's today) with courses and teaching units only:
a stream's lecture, a group's seminar, a lab per subgroup, their room needs, the groups' shifts and five teachers'
availability approved by the dean's office; no hand-written row. The live demo is followed through the API: the demo
teacher sends his grid and the dean's office approves it, the academic office presses «Hesabla» (a solve run worked by
the job runner, as on the server), and the draft places every unit by the rules; then it is published with no settings
step (the demo university confirmed its dates, bell and pattern), and the current term's 15 hand-written rows stay as
they were."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import pytest

from zeka.core import jobs
from zeka.legacy import periodic, store                      # noqa: F401  periodic registers timetable.work
from zeka.modules.directory import service as directory
from zeka.modules.timetable import builder, domain, repo, solver

S = {}                                                       # what the steps of the flow pass on


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


def run_jobs(limit=20):
    """Cycles of the job runner, 31 s apart, until no run of the builder is active; the number of cycles."""
    c = store.connect()
    try:
        t = datetime(2027, 1, 1, tzinfo=timezone.utc) + timedelta(days=q("SELECT COUNT(*) n FROM job_runs")[0]["n"])
        for i in range(limit):
            if not q("SELECT 1 FROM tt_runs WHERE status IN ('queued','running')"):
                return i
            jobs.run_due(c, "demo-test", now=t + timedelta(seconds=31 * i), names=["timetable.work"])
        raise AssertionError(q("SELECT id, kind, status, error, progress FROM tt_runs WHERE status IN ('queued','running')"))
    finally:
        c.close()


@pytest.fixture(scope="module")
def ao(app_db):
    return app_db.client("academic_office")                  # tedris: the university-wide academic office


def test_the_next_term_is_seeded_for_the_builder_and_the_current_term_stays(app_db, ao):
    autumn, spring = q("SELECT * FROM academic_terms WHERE code NOT LIKE '%-S' ORDER BY teaching_start")     # not the summer school (Task 49)
    assert (spring["code"], spring["teaching_start"], spring["teaching_end"]) == ("2027-Y", "2027-02-15", "2027-05-30")
    assert domain.term_weeks(spring) == 15 and autumn["code"] == "2026-P"
    c = store.connect()
    try:
        assert directory.current_term(c)["id"] == autumn["id"]                    # the current term is still the default
    finally:
        c.close()
    units = q("SELECT u.*, co.code FROM teaching_units u JOIN courses co ON co.id=u.course_id WHERE co.term_id=?", (spring["id"],))
    kinds = defaultdict(int)
    for u in units:
        kinds[u["kind"]] += 1
    assert dict(kinds) == {"lecture": 10, "seminar": 12, "lab": 24} and all(u["teacher_id"] and u["hours"] for u in units)
    assert not q("SELECT 1 FROM timetable t JOIN courses co ON co.id=t.course_id WHERE co.term_id=?", (spring["id"],))
    assert not q("SELECT 1 FROM enrollments e JOIN courses co ON co.id=e.course_id WHERE co.term_id=?", (spring["id"],))
    assert len(q("SELECT * FROM timetable t JOIN courses co ON co.id=t.course_id WHERE co.term_id=? AND t.active=1", (autumn["id"],))) == 15
    shifts = {r["name"]: r["shift"] for r in q("SELECT g.name, s.shift FROM tt_group_terms s JOIN study_groups g ON g.id=s.group_id "
                                               "WHERE s.term_id=?", (spring["id"],))}
    assert shifts == {"İT-25-1": "morning", "İT-25-2": "morning", "KM-25-1": "afternoon"}
    board = {x["full_name"]: x for x in ao.get(f"/api/timetable/build/{spring['id']}/teachers").json["items"]}
    rauf = next(x for x in board.values() if x["full_name"] == "Rauf Əliyev")
    assert not rauf["confirmed_at"] and not rauf["approved_at"] and rauf["cells"] == 0      # left for the live demo
    assert sum(1 for x in board.values() if x["approved_at"] and not x["waiting"]) == 5
    ready = ao.get(f"/api/timetable/build/{spring['id']}/readiness").json
    assert not ready["run_blocked"], ready
    lines = {x["code"]: x for x in ready["lines"]}
    assert "manual_rows" not in lines and lines["rooms"]["level"] == "ok" and lines["group_shifts"]["level"] == "ok"
    assert lines["availability"]["samples"] == [rauf["id"]]
    assert {lines[k]["level"] for k in ("term_dates", "lesson_times", "pattern")} == {"ok"}     # confirmed by the seed: no «Dayandırır»
    S.update(term=spring, autumn=autumn, rauf=rauf["id"],
             hand=q("SELECT t.* FROM timetable t JOIN courses co ON co.id=t.course_id WHERE co.term_id=? ORDER BY t.id", (autumn["id"],)))


def test_the_demo_teacher_sends_his_grid_and_the_deans_office_approves_it(app_db):
    tid, me = S["term"]["id"], S["rauf"]
    path = f"/api/timetable/build/{tid}/teachers/{me}/availability"
    teacher, dean = app_db.client("teacher"), app_db.client("office")
    grid = teacher.get(path).json
    assert grid["editable"] and not grid["status"]["confirmed_at"]
    S["busy"] = {(2, 1), (2, 2), (4, 6), (4, 7)}
    saved = teacher.put(path, {"cells": [{"weekday": d, "period": p, "level": "unavailable"} for d, p in sorted(S["busy"])]})
    assert saved.status == 200 and saved.json["status"] == "saved", saved.text
    assert teacher.post(path + "/confirm", {}).status == 200
    waiting = dean.get(path).json
    assert waiting["status"]["waiting"]
    assert dean.post(path + "/decide", {"approve": True, "stamp": waiting["stamp"]}).status == 200
    assert dean.get(path).json["status"]["approved_at"]


def test_hesabla_places_every_unit_by_the_rules(ao):
    tid = S["term"]["id"]
    started = ao.post(f"/api/timetable/build/{tid}/runs", {"kind": "solve"})           # «Hesabla»: the default budget
    assert started.status == 200 and started.json["iter_budget"] == 50000, started.text
    assert run_jobs() <= 2                                                 # the snapshot and the search: one cycle, two at most
    run = ao.get(f"/api/timetable/runs/{started.json['id']}").json
    assert run["status"] == "done" and run["version_id"], run
    p = run["progress"]
    assert p["placed"] == p["meetings"] == 46 and p["unplaced"] == p["excluded"] == p["hard"] == 0, p
    assert not run["report"]["kept_manual"] and not run["report"]["excluded"]
    c = store.connect()
    try:
        problem = builder._unz(repo.run(c, run["id"], blobs=True)["input"])
        pls = [builder._as_meeting(x) for x in repo.placements(c, run["version_id"])]
    finally:
        c.close()
    model = solver.prepare(problem)
    assert domain.check(problem, pls) == []                                # the independent checker: no hard violation
    meetings = {m["key"]: m for m in model.meetings}
    assert sorted(x["key"] for x in pls) == sorted(meetings)              # every meeting of every unit is placed, once
    rooms = {r["id"]: r for r in problem["rooms"]}
    groups = {g["id"]: g for g in problem["groups"]}
    shifts = {"morning": {1, 2, 3, 4}, "afternoon": {5, 6, 7}}
    days: dict[tuple, set] = defaultdict(set)
    for x in pls:
        m, room = meetings[x["key"]], rooms[x["room_id"]]
        students = sum(groups[g]["size"] for g in m["groups"])
        assert room["capacity"] >= m["need"] and room["kind"] in m["kinds"], (m, room)
        if m["kind"] == "lecture":                                           # a stream's lecture: a hall for all its students
            assert room["kind"] == "lecture_hall" and 60 <= room["capacity"] <= 120 and room["capacity"] >= students
        elif m["kind"] == "seminar":                                         # a group's seminar: a room that holds the group
            assert room["kind"] in ("classroom", "lecture_hall") and room["capacity"] >= students and m["need"] == students
        else:                                                                # a subgroup's lab: a lab of its kind
            assert room["kind"] in ("lab", "computer_lab") and m["subgroup"] in (1, 2)
        for g in m["groups"]:
            assert set(range(x["period"], x["period"] + x["duration"])) <= shifts[groups[g]["shift"]]
            days[(g, m["course_id"], m["kind"])].add(x["weekday"])
        if m["teacher_id"] == S["rauf"]:
            assert (x["weekday"], x["period"]) not in S["busy"]             # the grid the dean's office approved
    pairs = [(g, co) for g, co, kind in days if kind == "lecture" and (g, co, "seminar") in days]
    assert pairs and all(not days[(g, co, "lecture")] & days[(g, co, "seminar")] for g, co in pairs)
    S["vid"] = run["version_id"]
    for k, v_ in (("group_id", next(iter(groups))), ("teacher_id", S["rauf"]), ("room_id", pls[0]["room_id"])):
        grid = ao.get(f"/api/timetable/versions/{S['vid']}/grid?{k}={v_}")                # the draft per group, teacher and room
        assert grid.status == 200 and grid.json["items"], (k, grid.text)


def test_the_draft_is_published_for_its_term_only(app_db, ao):
    vid, term = S["vid"], S["term"]
    body = {"effective_from": term["teaching_start"], "accept_unplaced": 0, "override_reason": "Yaz semestrinin cədvəli"}
    queued = ao.post(f"/api/timetable/versions/{vid}/publish", body)                 # «Dərc et»
    assert queued.status == 200, queued.text
    run_jobs()
    assert q("SELECT status FROM tt_runs WHERE id=?", (queued.json["id"],))[0]["status"] == "done"
    assert q("SELECT status FROM tt_versions WHERE id=?", (vid,))[0]["status"] == "published"
    rows_ = q("SELECT t.*, co.term_id FROM timetable t JOIN courses co ON co.id=t.course_id WHERE t.version_id=? AND t.active=1", (vid,))
    assert len(rows_) == 46 and {r["term_id"] for r in rows_} == {term["id"]}
    days = q("SELECT MIN(l.day) a, MAX(l.day) b, COUNT(*) n FROM lessons l JOIN timetable t ON t.id=l.timetable_id WHERE t.version_id=?", (vid,))[0]
    assert days["n"] and term["teaching_start"] <= days["a"] and days["b"] <= term["teaching_end"]
    hand = q("SELECT t.* FROM timetable t JOIN courses co ON co.id=t.course_id WHERE co.term_id=? ORDER BY t.id", (S["autumn"]["id"],))
    assert hand == S["hand"]                                                   # the current term's 15 hand-written rows
    cards = {x["code"]: x for x in app_db.client("teacher").get("/api/courses").json}
    assert cards["ELM-2105"]["next"] and cards["ELM-2206"]["next"] is None    # the spring rows hold no lesson this week
    c = store.connect()
    try:
        assert directory.current_term(c)["id"] == S["autumn"]["id"]
    finally:
        c.close()
