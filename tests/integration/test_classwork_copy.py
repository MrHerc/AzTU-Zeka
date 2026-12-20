"""Task 50 (CW-42, decision 23; SA-07): reusing an earlier assignment. The sources are the teacher's own assignments of the
same course code (another teacher's, another code: 404); the copy needs a confirmed due time; it is a draft with the
title, text, files and rubric, never a submission, a score, an extension or the source's targets."""
import json

import pytest

from tests.integration.classfix import assignment, build_class, due, q, run, upload, uid
from zeka.legacy import store

RUBRIC = {"criteria": [{"title": "Həll", "levels": [{"title": "Tam", "points": 3}, {"title": "Yox", "points": 0}]}]}


@pytest.fixture(scope="module")
def k(app_db):
    k = build_class(app_db, "CW-421")
    t = store.iso(store.now())
    # the next offering of the same course: the lead teaches it alone (no unit yet), it has a published plan with week 2
    k["next"] = run("INSERT INTO courses(code,name,teacher_id,credits,department_id,term_id,active,created_at,updated_at) "
                    "SELECT code, name, teacher_id, credits, department_id, term_id, 1, ?, ? FROM courses WHERE id=?", (t, t, k["course"]))
    run("INSERT INTO enrollments(user_id, course_id) VALUES(?, ?)", (uid("aysel"), k["next"]))
    run("INSERT INTO syllabus_versions(course_id, version, status, data, created_at) VALUES(?,1,'published',?,?)",
        (k["next"], json.dumps({"plan": [{"week": 2, "topic": "Yeni semestrin mövzusu"}]}), t))
    run("INSERT INTO syllabus_versions(course_id, version, status, data, created_at) VALUES(?,1,'published',?,?)",
        (k["course"], json.dumps({"plan": [{"week": 2, "topic": "Köhnə mövzu"}, {"week": 3, "topic": "Üçüncü"}]}), t))
    return k


def test_the_teacher_copies_their_own_earlier_assignment_as_a_draft(k):
    lead, s1 = k["lead"], k["s1"]
    fid = upload(lead, "sertler.pdf", b"%PDF-1.4\n" + b"y" * 200).json["id"]
    src = assignment(lead, k["course"], title="Köçürüləcək", max_score=3, rubric=RUBRIC, file_ids=[fid], week=2,
                     targets=[{"group_id": k["groups"][0]}])
    s1.post(f"/api/assignments/{src['id']}/submit", {"text": "köhnə cavab"})
    assert lead.post(f"/api/assignments/{src['id']}/extend", {"student_id": uid("aysel"), "due_at": due(9)}).status == 200
    items = lead.get(f"/api/courses/{k['next']}/assignments/sources").json["items"]
    mine = next(x for x in items if x["id"] == src["id"])
    assert mine["files"] == 1 and mine["has_rubric"] is True and mine["code"] == "CW-421"
    assert lead.post(f"/api/courses/{k['next']}/assignments/copy", {"source_id": src["id"]}).status == 400, "the due time is confirmed"
    r = lead.post(f"/api/courses/{k['next']}/assignments/copy", {"source_id": src["id"], "due_at": due(10)})
    assert r.status == 200, r.text
    a = r.json
    assert a["course_id"] == k["next"] and a["copied_from"] == src["id"] and a["published_at"] is None, "a draft (SA-07)"
    assert (a["title"], a["body"], a["max_score"], a["due_at"]) == (src["title"], src["body"], 3, due(10))
    assert a["rubric"] == src["rubric"] and [f["id"] for f in a["files"]] == [fid]
    assert (a["week"], a["topic"]) == (2, "Yeni semestrin mövzusu"), "the week this offering's plan has, its topic read from it"
    assert a["targets"] == [] and a["counts"]["submitted"] == 0
    assert not q("SELECT 1 FROM submissions WHERE assignment_id=?", (a["id"],))
    assert not q("SELECT 1 FROM assignment_extensions WHERE assignment_id=?", (a["id"],))
    assert s1.get(f"/api/assignments/{a['id']}").status == 404 and s1.get(f"/api/classwork/files/{fid}").status == 200, \
        "the draft is hidden; the file is still the source's"
    assert q("SELECT 1 FROM audit WHERE action='assignment_copy' AND detail LIKE ?", (f"#{k['next']} · #{src['id']} → #{a['id']}%",))


def test_a_week_the_new_plan_lacks_is_left_unlinked(k):
    src = assignment(k["lead"], k["course"], title="Üçüncü həftə", week=3)
    a = k["lead"].post(f"/api/courses/{k['next']}/assignments/copy", {"source_id": src["id"], "due_at": due(10)}).json
    assert (a["week"], a["topic"]) == (None, None)


def test_another_teacher_s_or_another_code_s_assignment_is_not_a_source(k):
    lead, ta = k["lead"], k["ta"]
    theirs = assignment(ta, k["course"], title="Leylanın")
    assert all(x["id"] != theirs["id"] for x in lead.get(f"/api/courses/{k['next']}/assignments/sources").json["items"])
    gone = lead.post(f"/api/courses/{k['next']}/assignments/copy", {"source_id": theirs["id"], "due_at": due(10)})
    assert gone.status == 404 and gone.json == lead.post(f"/api/courses/{k['next']}/assignments/copy",
                                                         {"source_id": 987654321, "due_at": due(10)}).json
    other = assignment(lead, 1, title="Başqa fənn")
    assert lead.post(f"/api/courses/{k['next']}/assignments/copy", {"source_id": other["id"], "due_at": due(10)}).status == 404
    assert ta.get(f"/api/courses/{k['next']}/assignments/sources").status == 404, "a course the teacher does not teach"
    assert k["s1"].get(f"/api/courses/{k['next']}/assignments/sources").status == 403
    for bad in ({"source_id": "1", "due_at": due(10)}, {"source_id": True, "due_at": due(10)}, {}):
        assert lead.post(f"/api/courses/{k['next']}/assignments/copy", bad).status == 404
