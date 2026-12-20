"""Task 50 (CW-20; SA-08, SA-22): editing an assignment by decision 16, its targets within the teacher's own units, the
teacher's files, archiving instead of deleting work, and extensions for a student or a group. Every change is audited."""
import json

import pytest

from tests.integration.classfix import assignment, build_class, due, enrol, q, run, student, uid, upload
from tests.integration.test_classwork_files import answer, opened, sid
from zeka.legacy import store
from zeka.modules.comms import domain as push


@pytest.fixture(scope="module")
def k(app_db):
    return build_class(app_db, "CW-201")


def audits(action: str, aid: int) -> list[str]:
    return [r["detail"] for r in q("SELECT detail FROM audit WHERE action=? AND detail LIKE ?", (action, f"#{aid} %"))]


def told(user: str, text: str) -> int:
    return sum(text in r["title"] for r in q("SELECT title FROM notifications WHERE user_id=?", (uid(user),)))


def test_a_due_time_moves_later_any_time_and_earlier_only_before_work_and_with_a_day_s_notice(k):
    lead = k["lead"]
    a = assignment(lead, k["course"], title="Qısaltma", due_at=due(5))
    r = lead.put(f"/api/assignments/{a['id']}", {"due_at": due(0.5)})
    assert r.status == 409, "less than 24 hours left"
    r = lead.put(f"/api/assignments/{a['id']}", {"due_at": due(2)})
    assert r.status == 200 and r.json["due_at"] == due(2)
    assert any("due_at: " in d for d in audits("assignment_edit", a["id"])), "SA-22: the old and the new due time"
    assert k["s1"].post(f"/api/assignments/{a['id']}/submit", {"text": "cavab"}).status == 200
    assert lead.put(f"/api/assignments/{a['id']}", {"due_at": due(1.5)}).status == 409, "somebody handed in"
    before = told("s002", "Son tarix dəyişdi")
    r = lead.put(f"/api/assignments/{a['id']}", {"due_at": due(9), "title": "Qısaltma (yeni)", "body": "Yeni mətn."})
    assert r.status == 200 and r.json["title"] == "Qısaltma (yeni)"
    assert told("s002", "Son tarix dəyişdi") == before + 1, "a later due time is told to its students"


def test_the_maximum_and_the_component_stay_once_a_score_is_given_and_refuse_only_before_work(k):
    lead = k["lead"]
    a = assignment(lead, k["course"], title="Bal sabitdir")
    assert lead.put(f"/api/assignments/{a['id']}", {"max_score": 4}).status == 200
    sub = k["s1"].post(f"/api/assignments/{a['id']}/submit", {"text": "cavab"}).json
    r = lead.put(f"/api/assignments/{a['id']}", {"late_rule": "refuse"})
    assert r.status == 409, "SA-22: refusing late work after a submission"
    assert lead.put(f"/api/assignments/{a['id']}", {"max_score": 5}).status == 200, "no score yet"
    assert lead.post(f"/api/submissions/{sub['id']}/grade", {"version_no": 1, "score": 3}).status == 200
    assert lead.put(f"/api/assignments/{a['id']}", {"max_score": 4}).status == 409
    assert lead.put(f"/api/assignments/{a['id']}", {"component": "Sərbəst iş 1"}).status == 409
    assert lead.put(f"/api/assignments/{a['id']}", {"title": "Bal sabitdir: ad dəyişir"}).status == 200


def test_targets_stay_within_the_teacher_s_own_units(k):
    ta, lead = k["ta"], k["lead"]
    g1, g2, g3 = k["groups"]
    r = ta.post(f"/api/courses/{k['course']}/assignments", {"title": "Başqa qrupa", "body": "x", "due_at": due(3), "max_score": 2,
                                                            "component": "Sərbəst iş 2", "targets": [{"group_id": g2}]})
    assert r.status == 400, "a seminar teacher aims only at their own group"
    assert ta.post(f"/api/courses/{k['course']}/assignments", {"title": "Hamıya", "body": "x", "due_at": due(3), "max_score": 2,
                                                               "component": "Sərbəst iş 2", "targets": []}).status == 400
    a = assignment(lead, k["course"], title="İki qrupa", targets=[{"group_id": g1}, {"group_id": g2}])
    assert a["students"] == 2 and k["s3"].get(f"/api/assignments/{a['id']}").status == 404
    assert lead.put(f"/api/assignments/{a['id']}", {"targets": [{"group_id": g1}, {"group_id": g2}, {"group_id": g3}]}).json["students"] == 3
    assert k["s2"].post(f"/api/assignments/{a['id']}/submit", {"text": "ikinci qrup"}).status == 200
    assert lead.put(f"/api/assignments/{a['id']}", {"targets": [{"group_id": g1}]}).status == 409, "s002 handed in"
    assert [t["group_id"] for t in lead.get(f"/api/assignments/{a['id']}").json["targets"]] == [g1, g2, g3], "nothing changed"
    assert lead.put(f"/api/assignments/{a['id']}", {"targets": [{"group_id": g1}, {"group_id": g2}]}).status == 200
    assert lead.put(f"/api/assignments/{a['id']}", {"targets": [{"group_id": 987654}]}).status == 400


def test_only_the_author_and_the_course_s_lead_edit(k):
    a = assignment(k["ta"], k["course"], title="Seminar işi")
    assert k["ta"].get(f"/api/assignments/{a['id']}").json["can_edit"] is True
    r = k["tb"].put(f"/api/assignments/{a['id']}", {"title": "Başqasının"})
    assert r.status == 403, "a colleague of the course reads it (none of its students is theirs) and does not change it"
    assert k["tb"].get(f"/api/assignments/{a['id']}").json["students"] == 0
    b = assignment(k["lead"], k["course"], title="Mühazirəçinin işi")
    assert k["ta"].put(f"/api/assignments/{b['id']}", {"title": "Dəyişdim"}).status == 403
    assert k["ta"].delete(f"/api/assignments/{b['id']}").status == 403
    assert k["lead"].put(f"/api/assignments/{a['id']}", {"title": "Rəhbər dəyişdi"}).status == 200, "the course's lead"


def test_an_assignment_with_work_is_archived_not_deleted(k):
    lead, s1 = k["lead"], k["s1"]
    empty = assignment(lead, k["course"], title="Boş")
    assert lead.delete(f"/api/assignments/{empty['id']}").json == {"deleted": True}
    assert not q("SELECT 1 FROM assignments WHERE id=?", (empty["id"],))
    a = assignment(lead, k["course"], title="İşli")
    sid = s1.post(f"/api/assignments/{a['id']}/submit", {"text": "işim"}).json["id"]
    assert lead.delete(f"/api/assignments/{a['id']}").json == {"archived": True}
    assert s1.get(f"/api/assignments/{a['id']}").status == 404
    assert a["id"] not in {x["id"] for x in s1.get("/api/me/work").json["items"]}
    assert s1.post(f"/api/assignments/{a['id']}/submit", {"text": "yenə"}).status == 404
    view = lead.get(f"/api/assignments/{a['id']}").json
    assert view["archived"] is True and lead.get(f"/api/submissions/{sid}").json["versions"][0]["text"] == "işim", "the work is read"
    assert lead.put(f"/api/assignments/{a['id']}", {"title": "Arxivdə"}).status == 404
    assert audits("assignment_archive", a["id"])
    assert lead.post(f"/api/assignments/{a['id']}/restore", {}).status == 200
    assert s1.get(f"/api/assignments/{a['id']}").status == 200 and audits("assignment_restore", a["id"])


def test_a_comment_alone_also_keeps_an_assignment(k):
    a = assignment(k["lead"], k["course"], title="Sualı var")
    assert k["s1"].post(f"/api/assignments/{a['id']}/comments", {"body": "Sualım var"}).status == 200
    assert k["lead"].delete(f"/api/assignments/{a['id']}").json == {"archived": True}


def test_an_extension_for_a_student_or_a_group_is_told_and_never_shortens(k):
    lead, ta = k["lead"], k["ta"]
    g1, g2, _ = k["groups"]
    a = assignment(lead, k["course"], title="Uzadılır", due_at=due(2))
    before = told("aysel", "Son tarix uzadıldı")
    r = ta.post(f"/api/assignments/{a['id']}/extend", {"student_id": uid("aysel"), "due_at": due(4)})
    assert r.status == 200, "a seminar teacher extends for their own student"
    assert told("aysel", "Son tarix uzadıldı") == before + 1 and told("s002", "Son tarix uzadıldı") == 0
    mine = {x["id"]: x for x in k["s1"].get("/api/me/work").json["items"]}[a["id"]]
    assert mine["due_at"] == due(4) and mine["assigned_due_at"] == due(2)
    assert ta.post(f"/api/assignments/{a['id']}/extend", {"student_id": uid("aysel"), "due_at": due(3)}).status == 400, "only later"
    assert ta.post(f"/api/assignments/{a['id']}/extend", {"student_id": uid("s002"), "due_at": due(5)}).status == 404, "SA-22: not theirs"
    assert ta.post(f"/api/assignments/{a['id']}/extend", {"group_id": g2, "due_at": due(5)}).status == 404
    assert ta.post(f"/api/assignments/{a['id']}/extend", {"group_id": g1, "student_id": uid("aysel"), "due_at": due(5)}).status == 400
    r = lead.post(f"/api/assignments/{a['id']}/extend", {"group_id": g2, "due_at": due(6)})
    assert r.status == 200 and told("s002", "Son tarix uzadıldı") == 1
    assert {x["id"]: x for x in k["s2"].get("/api/me/work").json["items"]}[a["id"]]["due_at"] == due(6)
    assert len(audits("assignment_extend", a["id"])) == 2
    assert lead.put(f"/api/assignments/{a['id']}", {"due_at": due(7)}).status == 200
    assert {x["id"]: x for x in k["s1"].get("/api/me/work").json["items"]}[a["id"]]["due_at"] == due(7), \
        "an extension never takes time away when the assignment moves later"


def test_an_extended_student_is_not_late(k):
    a = assignment(k["lead"], k["course"], title="Keçmiş", due_at=due(-1), late_rule="refuse")
    assert k["s1"].post(f"/api/assignments/{a['id']}/submit", {"text": "gec"}).status == 409
    assert k["ta"].post(f"/api/assignments/{a['id']}/extend", {"student_id": uid("aysel"), "due_at": due(1)}).status == 200
    r = k["s1"].post(f"/api/assignments/{a['id']}/submit", {"text": "vaxtında"})
    assert r.status == 200 and r.json["late"] == 0


def test_the_teacher_s_files_go_to_the_students_it_is_for_checked_at_each_download(app_db, k, pdf_bytes):
    """SA-08: a teacher's file reaches the assignment's audience today, never another group or an ended enrolment."""
    lead, ta = k["lead"], k["ta"]
    s = opened(app_db, {"Cookie": f"zeka_sid={sid(lead)}"}, length=10 * 2 ** 20 + 1)
    status, _, body = answer(s)
    s.close()
    assert status == 413 and "10 MB" in body.decode(), "a teacher's file stays at the material limit (decision 11), refused before its body"
    f = upload(ta, "şərt.pdf", pdf_bytes)
    assert f.status == 200, f.text
    fid = f.json["id"]
    assert q("SELECT purpose FROM files WHERE id=?", (fid,))[0]["purpose"] == "material"
    assert k["s1"].post(f"/api/assignments/{assignment(lead, k['course'])['id']}/submit", {"text": "x", "file_ids": [fid]}).status == 400, \
        "a teacher's file is never a student's work"
    r = ta.post(f"/api/courses/{k['course']}/assignments", {"title": "Fayllı", "body": "Şərtə baxın.", "due_at": due(3), "max_score": 2,
                                                            "component": "Sərbəst iş 2", "file_ids": [fid]})
    assert r.status == 200 and [x["id"] for x in r.json["files"]] == [fid]
    aid = r.json["id"]
    assert k["s1"].get(f"/api/classwork/files/{fid}").status == 200
    assert k["s2"].get(f"/api/classwork/files/{fid}").status == 404, "another group"
    assert lead.get(f"/api/classwork/files/{fid}").status == 200, "a teacher of the course"
    other = upload(lead, "başqa.pdf", pdf_bytes).json["id"]
    assert ta.post(f"/api/assignments/{aid}/files", {"file_ids": [other]}).status == 400, "someone else's file"
    mine = upload(ta, "əlavə.pdf", pdf_bytes).json["id"]
    assert [x["id"] for x in ta.post(f"/api/assignments/{aid}/files", {"file_ids": [mine]}).json["files"]] == [fid, mine]
    assert [x["id"] for x in ta.delete(f"/api/assignments/{aid}/files/{mine}").json["files"]] == [fid]
    assert k["s1"].get(f"/api/classwork/files/{mine}").status == 404, "taken off: no longer the student's"
    assert ta.delete(f"/api/assignments/{aid}/files/{mine}").status == 404
    today = store.now().date().isoformat()
    run("UPDATE enrollments SET end_date=? WHERE user_id=? AND course_id=?", (today, uid("aysel"), k["course"]))
    try:
        assert student(app_db, "aysel").get(f"/api/classwork/files/{fid}").status == 404, "the enrolment ended today"
    finally:
        run("UPDATE enrollments SET end_date=NULL WHERE user_id=? AND course_id=?", (uid("aysel"), k["course"]))


def test_a_new_assignment_is_told_to_its_students_only(app_db, k):
    enrol(k["course"], "s004", group=k["groups"][0])
    try:
        assignment(k["ta"], k["course"], title="Xəbər verilir")
        assert told("s004", "Yeni tapşırıq: Xəbər verilir") == 1 and told("s002", "Yeni tapşırıq: Xəbər verilir") == 0
    finally:
        run("DELETE FROM enrollments WHERE user_id=? AND course_id=?", (uid("s004"), k["course"]))


def test_setting_assignments_is_rate_limited(k, rate_limits):
    """SA-40: 30 new assignments an hour per teacher; a refused one does not count."""
    t = k["tb"]
    assert t.post(f"/api/courses/{k['course']}/assignments", {"title": "x"}).status == 400
    codes = [t.post(f"/api/courses/{k['course']}/assignments", {"title": f"Hədd {i}", "body": "x", "due_at": due(3), "max_score": 1,
                                                                "component": "Sərbəst iş 2"}).status for i in range(31)]
    assert codes == [200] * 30 + [429]


def _graded_and_sent_back(k, title: str, revision_due: str, **kw) -> tuple[dict, int]:
    """An assignment whose work aysel handed in and the lead sent back for revision with ``revision_due``."""
    a = assignment(k["lead"], k["course"], title=title, due_at=due(1), **kw)
    work = k["s1"].post(f"/api/assignments/{a['id']}/submit", {"text": "v1"}).json["id"]
    assert k["lead"].post(f"/api/submissions/{work}/grade", {"version_no": 1, "score": 1}).status == 200
    assert k["lead"].post(f"/api/submissions/{work}/revision", {"version_no": 1, "note": "Düzəlt", "due_at": revision_due}).status == 200
    return a, work


def test_an_extension_counts_for_a_work_sent_back_and_starts_from_the_due_time_in_force(k):
    """CW-R3: a student's extension is judged against their own due time in force (a revision's and their group's
    included); whom it moves is told the date that is now theirs, and the audit names the time it replaced."""
    lead, ta, s1 = k["lead"], k["ta"], k["s1"]
    a, work = _graded_and_sent_back(k, "Yenidən, sonra uzatma", due(2), late_rule="refuse")
    run("UPDATE assignments SET due_at=? WHERE id=?", (due(-2), a["id"]))
    run("UPDATE submissions SET revision_due=? WHERE id=?", (due(-1), work))        # the revision's due time has passed
    assert s1.post(f"/api/assignments/{a['id']}/submit", {"text": "v2"}).status == 409
    before = told("aysel", "Son tarix uzadıldı: Yenidən, sonra uzatma")
    assert ta.post(f"/api/assignments/{a['id']}/extend", {"student_id": uid("aysel"), "due_at": due(2)}).status == 200
    assert told("aysel", "Son tarix uzadıldı: Yenidən, sonra uzatma") == before + 1
    assert s1.get(f"/api/assignments/{a['id']}").json["due_at"] == due(2), "the date she was told is the one in force"
    assert s1.post(f"/api/assignments/{a['id']}/submit", {"text": "v2"}).status == 200
    g1 = k["groups"][0]
    b = assignment(lead, k["course"], title="Qrup, sonra tələbə", due_at=due(1))
    assert lead.post(f"/api/assignments/{b['id']}/extend", {"group_id": g1, "due_at": due(6)}).status == 200
    r = ta.post(f"/api/assignments/{b['id']}/extend", {"student_id": uid("aysel"), "due_at": due(4)})
    assert r.status == 400, "her group's extension is later: this one would change nothing"
    assert ta.post(f"/api/assignments/{b['id']}/extend", {"student_id": uid("aysel"), "due_at": due(7)}).status == 200
    assert any(d.endswith(f"student #{uid('aysel')} · {due(6)} → {due(7)}") for d in audits("assignment_extend", b["id"])), \
        "SA-22: the old value is the one that was in force"


def test_a_later_due_time_counts_for_a_work_sent_back_and_is_told_as_theirs(k):
    """CW-R3: an edit that moves the due time tells each student the due time that is theirs now, and nobody whose own
    (a later revision's) does not move."""
    lead, s1 = k["lead"], k["s1"]
    a, _ = _graded_and_sent_back(k, "Yenidən, sonra redaktə", due(2))
    before = told("aysel", "Son tarix dəyişdi: Yenidən, sonra redaktə")
    assert lead.put(f"/api/assignments/{a['id']}", {"due_at": due(8)}).status == 200
    assert s1.get(f"/api/assignments/{a['id']}").json["due_at"] == due(8), "a revision's due time never takes time away"
    assert told("aysel", "Son tarix dəyişdi: Yenidən, sonra redaktə") == before + 1
    b, _ = _graded_and_sent_back(k, "Uzun yenidən işləmə", due(9))
    before = told("aysel", "Son tarix dəyişdi: Uzun yenidən işləmə")
    assert lead.put(f"/api/assignments/{b['id']}", {"due_at": due(5)}).status == 200
    assert s1.get(f"/api/assignments/{b['id']}").json["due_at"] == due(9)
    assert told("aysel", "Son tarix dəyişdi: Uzun yenidən işləmə") == before, "her own due time did not move"
    assert told("s002", "Son tarix dəyişdi: Uzun yenidən işləmə") == 1


def test_students_a_new_target_adds_are_told_of_the_assignment(k):
    """CW-R5: «Yeni tapşırıq» reaches the students an edit adds to the targets, once, and not «Son tarix dəyişdi» too."""
    g1, g2, _ = k["groups"]
    a = assignment(k["lead"], k["course"], title="Sonra genişlənir", targets=[{"group_id": g1}])
    assert told("s002", "Yeni tapşırıq: Sonra genişlənir") == 0
    r = k["lead"].put(f"/api/assignments/{a['id']}", {"targets": [{"group_id": g1}, {"group_id": g2}], "due_at": due(5)})
    assert r.status == 200 and r.json["students"] == 2
    assert told("s002", "Yeni tapşırıq: Sonra genişlənir") == 1 and told("s002", "Son tarix dəyişdi: Sonra genişlənir") == 0
    assert told("aysel", "Yeni tapşırıq: Sonra genişlənir") == 1 and told("aysel", "Son tarix dəyişdi: Sonra genişlənir") == 1
    draft = assignment(k["lead"], k["course"], title="Qaralama genişlənir", targets=[{"group_id": g1}], draft=True)
    assert k["lead"].put(f"/api/assignments/{draft['id']}", {"targets": [{"group_id": g1}, {"group_id": g2}]}).status == 200
    assert told("s002", "Qaralama genişlənir") == 0, "SA-07: a draft tells nobody"


def test_an_extension_after_a_late_hand_in_clears_the_late_mark(k):
    """CW-R6, SA-22: late is read from the due time in force, wherever it is shown; the version keeps its own mark."""
    lead, ta, s1, s2 = k["lead"], k["ta"], k["s1"], k["s2"]
    a = assignment(lead, k["course"], title="Gec, sonra uzadılır", due_at=due(-1))
    assert s1.post(f"/api/assignments/{a['id']}/submit", {"text": "gec"}).json["late"] == 1
    assert s2.post(f"/api/assignments/{a['id']}/submit", {"text": "gec"}).json["late"] == 1
    assert ta.post(f"/api/assignments/{a['id']}/extend", {"student_id": uid("aysel"), "due_at": due(2)}).status == 200
    rows = {r["student_id"]: r for r in lead.get(f"/api/assignments/{a['id']}/status").json["rows"]}
    assert rows[uid("aysel")]["late"] == 0 and rows[uid("aysel")]["due_at"] == due(2) and rows[uid("s002")]["late"] == 1
    mine = s1.get(f"/api/assignments/{a['id']}").json
    assert mine["submission"]["late"] == 0 and mine["versions"][0]["late"] == 1, "the version keeps the mark it was handed in with"
    assert {x["id"]: x for x in s1.get("/api/me/work").json["items"]}[a["id"]]["submission"]["late"] == 0
    cells = lead.get(f"/api/classes/{k['course']}/{k['groups'][0]}").json["assignments"]
    assert next(x for x in cells if x["id"] == a["id"])["cells"][str(uid("aysel"))]["late"] is False
    sub = lead.get(f"/api/assignments/{a['id']}/submissions").json
    assert {x["student_id"]: x["late"] for x in sub} == {uid("aysel"): 0, uid("s002"): 1}
    assert lead.put(f"/api/assignments/{a['id']}", {"due_at": due(3)}).status == 200
    rows = {r["student_id"]: r for r in lead.get(f"/api/assignments/{a['id']}/status").json["rows"]}
    assert rows[uid("s002")]["late"] == 0, "the whole assignment moved past the hand-in"


def test_a_stored_rubric_with_whole_points_stays_editable_once_graded(k):
    """CW-R7: a rubric stored with whole points (the demo's seed, a copy of it) is the same rubric as the one a teacher
    sends back, so a graded assignment's title and due time still change; a real change of it stays refused."""
    lead = k["lead"]
    rubric = {"criteria": [{"title": "Həll", "levels": [{"title": "Tam", "points": 2}, {"title": "Yox", "points": 0}]},
                           {"title": "Yazı", "levels": [{"title": "Aydın", "points": 1}, {"title": "Yox", "points": 0}]}]}
    a = assignment(lead, k["course"], title="Tam ədədli rubrika", max_score=3, rubric=rubric)
    run("UPDATE assignments SET rubric=? WHERE id=?", ('{"criteria":[{"title":"Həll","levels":[{"title":"Tam","points":2},{"title":"Yox",'
                                                       '"points":0}]},{"title":"Yazı","levels":[{"title":"Aydın","points":1},'
                                                       '{"title":"Yox","points":0}]}]}', a["id"]))
    work = k["s1"].post(f"/api/assignments/{a['id']}/submit", {"text": "cavab"}).json["id"]
    assert lead.post(f"/api/submissions/{work}/grade", {"version_no": 1, "rubric_marks": [0, 0]}).status == 200
    assert lead.put(f"/api/assignments/{a['id']}", {"title": "Tam ədədli rubrika (yeni ad)"}).status == 200
    assert lead.put(f"/api/assignments/{a['id']}", {"due_at": due(6)}).status == 200
    assert not any(d.endswith("rubric") or " · rubric" in d for d in audits("assignment_edit", a["id"]))
    copied = lead.post(f"/api/courses/{k['course']}/assignments/copy", {"source_id": a["id"], "due_at": due(4)}).json
    assert '"points":2.0' in q("SELECT rubric FROM assignments WHERE id=?", (copied["id"],))[0]["rubric"], "a copy stores it as a new one"
    rubric["criteria"][1]["levels"][0]["points"] = 0.5
    rubric["criteria"][0]["levels"][0]["points"] = 2.5
    assert lead.put(f"/api/assignments/{a['id']}", {"rubric": rubric}).status == 409


def test_an_archived_assignment_s_files_and_threads_stay_with_its_teachers(k, pdf_bytes):
    """CW-R4, SEC-CW-5: archiving keeps the work readable to the teachers who cover it: its files, the assignment's own
    files and the private threads; a thread is written only while the assignment is active, and its students no longer
    reach the assignment's files."""
    lead, ta, s1 = k["lead"], k["ta"], k["s1"]
    material = upload(lead, "şərt.pdf", pdf_bytes).json["id"]
    a = assignment(lead, k["course"], title="Arxivdə oxunur", file_ids=[material])
    work = upload(s1, "hesabat.pdf", pdf_bytes).json["id"]
    assert s1.post(f"/api/assignments/{a['id']}/submit", {"text": "iş", "file_ids": [work]}).status == 200
    assert s1.post(f"/api/assignments/{a['id']}/comments", {"body": "Sualım var"}).status == 200
    assert lead.delete(f"/api/assignments/{a['id']}").json == {"archived": True}
    assert lead.get(f"/api/classwork/files/{work}").status == 200 and ta.get(f"/api/classwork/files/{work}").status == 200
    assert lead.get(f"/api/classwork/files/{material}").status == 200 and ta.get(f"/api/classwork/files/{material}").status == 200
    assert k["tb"].get(f"/api/classwork/files/{work}").status == 404, "a teacher who does not cover the student"
    thread = lead.get(f"/api/assignments/{a['id']}/comments?student={uid('aysel')}")
    assert thread.status == 200 and [x["body"] for x in thread.json["comments"]] == ["Sualım var"]
    assert lead.post(f"/api/assignments/{a['id']}/comments?student={uid('aysel')}", {"body": "Cavab"}).status == 404, "written while active only"
    assert s1.get(f"/api/assignments/{a['id']}/comments").status == 404
    assert s1.get(f"/api/classwork/files/{material}").status == 404, "the students no longer reach it"
    assert s1.get(f"/api/classwork/files/{work}").status == 200, "a student's own file stays theirs"


def test_a_deleted_assignment_takes_what_its_students_were_told_with_it(app_db, k):
    """WALK-5: «Yeni tapşırıq» and its pushes not sent yet go with a deleted assignment, so no notification leads to a
    missing page, or to another assignment that takes the id."""
    lead = k["lead"]
    a = assignment(lead, k["course"], title="Silinəcək tapşırıq")
    assert told("aysel", "Yeni tapşırıq: Silinəcək tapşırıq") == 1
    link = f"/student/work/{a['id']}"
    other = q("SELECT COUNT(*) n FROM notifications WHERE link<>?", (link,))[0]["n"]
    run("INSERT INTO push_outbox(subscription_id,user_id,kind,payload,topic,next_at,expires_at,created_at) VALUES(1,?,?,?,?,?,?,?)",
        (uid("aysel"), "assignment", "{}", push.topic("assignment", link),
         store.iso(store.now()), store.iso(store.now()), store.iso(store.now())))
    mail = run("INSERT INTO outbox(user_id,address,kind,template,params,lang,next_at,created_at) VALUES(?,?,?,?,?,?,?,?)",
               (uid("aysel"), "aysel@aztu.test", "assignment", "notification", json.dumps({"title": "x", "body": "y", "link": link}), "az",
                store.iso(store.now()), store.iso(store.now())))
    other_mail = run("INSERT INTO outbox(user_id,address,kind,template,params,lang,next_at,created_at) VALUES(?,?,?,?,?,?,?,?)",
                     (uid("aysel"), "aysel@aztu.test", "assignment", "notification", json.dumps({"title": "x", "body": "y", "link": link + "0"}),
                      "az", store.iso(store.now()), store.iso(store.now())))
    assert lead.delete(f"/api/assignments/{a['id']}").json == {"deleted": True}
    assert not q("SELECT 1 FROM outbox WHERE id=?", (mail,)) and q("SELECT 1 FROM outbox WHERE id=?", (other_mail,)), "its e-mail not sent yet"
    run("DELETE FROM outbox WHERE id=?", (other_mail,))
    assert not q("SELECT 1 FROM notifications WHERE link=?", (link,)) and told("aysel", "Silinəcək tapşırıq") == 0
    assert q("SELECT COUNT(*) n FROM notifications WHERE link<>?", (link,))[0]["n"] == other, "nothing else"
    assert not q("SELECT 1 FROM push_outbox WHERE user_id=? AND kind='assignment' AND payload='{}'", (uid("aysel"),))
