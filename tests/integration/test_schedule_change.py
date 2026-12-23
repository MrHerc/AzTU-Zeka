"""A schedule-change request (the owner's decision of 2026-12-04): a group's monitor (starosta) files it on behalf of the
group, naming one lesson of the group's timetable, a reason and the wanted day and time; its one step is the group's
dean's office; its effect is none, so the answer says what the dean's office decided. The dean's office sets the monitor."""
from zeka.legacy import store

CHANGE = {"reason": "Qrup həmin saatda laboratoriyadadır", "day": "Cümə", "time": "09:00–10:20"}


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


def as_student(app_db, username):
    c = app_db.client()
    assert c.post("/api/auth/demo", {"role": "student", "user": username}).status == 200
    return c


def test_the_demo_monitor_files_a_change_and_the_deans_office_answers_with_its_decision(app_db):
    student, office = app_db.client("student"), app_db.client("office")
    assert "schedule_change" in [x["code"] for x in student.get("/api/services").json["types"]]
    mine = student.get("/api/timetable/my-group")
    assert mine.status == 200 and mine.json["monitor"] is True and mine.json["items"], mine.text
    lesson = mine.json["items"][0]
    assert {"id", "course", "kind", "weekday", "start", "end"} <= set(lesson)
    wrong = student.post("/api/requests", {"type_code": "schedule_change", "data": {**CHANGE, "lesson": 10 ** 9}})
    assert wrong.status == 400                                           # not a lesson of the group's timetable
    assert student.post("/api/requests", {"type_code": "schedule_change", "data": {**CHANGE, "lesson": [1]}}).status == 400
    r = student.post("/api/requests", {"type_code": "schedule_change", "data": {**CHANGE, "lesson": str(lesson["id"])}})   # as the form sends it
    assert r.status == 200, r.text
    rid = r.json["id"]
    assert q("SELECT 1 FROM notifications WHERE user_id=? AND link=?", (office.user["id"], f"/office/request/{rid}"))
    view = office.get(f"/api/requests/{rid}").json
    shown = {x["label"]: x["value"] for x in view["data_view"]}
    assert lesson["course"] in shown["Dərs"] and lesson["start"] in shown["Dərs"], shown
    assert view["lesson"]["term_id"] and view["lesson"]["unit_id"] == lesson["unit_id"]          # the builder's repair is named from it
    assert "lesson" not in app_db.client("admin").get(f"/api/requests/{rid}").json                  # a field of the form
    assert office.post(f"/api/requests/{rid}/action", {"action": "issue"}).status == 400           # the decision is written
    done = office.post(f"/api/requests/{rid}/action", {"action": "issue", "note": "Dərs cümə günü 09:00-a keçirildi"})
    assert done.status == 200 and done.json["status"] == "ready", done.text
    assert "Dərs cümə günü 09:00-a keçirildi" in done.json["answer"] and "Dekanlıq" in done.json["answer"]


def test_only_the_monitor_of_the_group_files_it(app_db):
    gid = q("SELECT group_id FROM users WHERE username='aysel'")[0]["group_id"]
    other = q("SELECT username FROM users WHERE role='student' AND group_id=? AND username<>'aysel' ORDER BY id LIMIT 1", (gid,))[0]["username"]
    peer = as_student(app_db, other)
    assert "schedule_change" not in [x["code"] for x in peer.get("/api/services").json["types"]]
    assert peer.get("/api/timetable/my-group").json["monitor"] is False
    lesson = peer.get("/api/timetable/my-group").json["items"][0]["id"]
    r = peer.post("/api/requests", {"type_code": "schedule_change", "data": {**CHANGE, "lesson": lesson}})
    assert r.status == 403 and "starosta" in r.json["error"], r.text


def test_the_deans_office_sets_the_monitor_of_its_faculty_s_group(app_db):
    office, teacher, head = app_db.client("office"), app_db.client("teacher"), app_db.client("dept_head")
    aysel = q("SELECT id, group_id FROM users WHERE username='aysel'")[0]
    gid = aysel["group_id"]
    listed = office.get(f"/api/groups/{gid}/students")
    assert listed.status == 200 and listed.json["monitor_id"] == aysel["id"] and len(listed.json["items"]) > 1
    for who in (teacher, head, app_db.client("student")):
        assert who.put(f"/api/groups/{gid}/monitor", {"student_id": aysel["id"]}).status == 403
    stranger = q("SELECT id FROM users WHERE role='student' AND group_id<>? ORDER BY id LIMIT 1", (gid,))[0]["id"]
    assert office.put(f"/api/groups/{gid}/monitor", {"student_id": stranger}).status == 400       # not of this group
    assert office.put(f"/api/groups/{gid}/monitor", {"student_id": "x"}).status == 400
    peer = next(x for x in listed.json["items"] if x["id"] != aysel["id"])
    assert office.put(f"/api/groups/{gid}/monitor", {"student_id": peer["id"]}).status == 200
    assert q("SELECT monitor_user_id FROM study_groups WHERE id=?", (gid,))[0]["monitor_user_id"] == peer["id"]
    assert q("SELECT 1 FROM audit WHERE action='group_monitor' AND detail LIKE ?", (f"{gid}%",))
    assert app_db.client("student").get("/api/timetable/my-group").json["monitor"] is False
    assert office.put(f"/api/groups/{gid}/monitor", {"student_id": None}).status == 200
    assert q("SELECT monitor_user_id FROM study_groups WHERE id=?", (gid,))[0]["monitor_user_id"] is None
    assert office.put(f"/api/groups/{gid}/monitor", {"student_id": aysel["id"]}).status == 200
    assert office.get("/api/groups/999999/students").status == 404


def test_the_request_names_the_lesson_in_the_readers_language_and_offers_only_a_path_that_works(app_db):
    # review of 2026-12-04, rows 1 and 5: the course name is translated like the rest of the label; a hand-written row is
    # changed in the timetable itself (runs leave it out), and without a published version no repair is offered at all
    from zeka.core.i18n import S
    student, office = app_db.client("student"), app_db.client("office")
    lesson = student.get("/api/timetable/my-group").json["items"][0]
    rid = student.post("/api/requests", {"type_code": "schedule_change", "data": {**CHANGE, "lesson": lesson["id"]}}).json["id"]
    english = S(lesson["course"], "en")
    assert english != lesson["course"]
    en = office.get(f"/api/requests/{rid}", lang="en").json
    assert english in en["lesson"]["label"] and lesson["course"] not in en["lesson"]["label"], en["lesson"]
    assert any(english in str(x["value"]) for x in student.get(f"/api/requests/{rid}", lang="en").json["data_view"])
    gid = q("SELECT group_id FROM users WHERE username='aysel'")[0]["group_id"]
    assert en["lesson"]["repair"] == "manual" and en["lesson"]["group_id"] == gid       # the demo's rows are hand-written
    c = store.connect()
    try:                                     # a builder's row of a term without a published version: nothing to repair from
        c.execute("UPDATE timetable SET meeting_key='1:0' WHERE id=?", (lesson["id"],))
        c.commit()
        assert office.get(f"/api/requests/{rid}").json["lesson"]["repair"] is None
    finally:
        c.execute("UPDATE timetable SET meeting_key=NULL WHERE id=?", (lesson["id"],))
        c.commit()
        c.close()


def test_the_monitor_list_follows_the_azerbaijani_alphabet(app_db):
    # review of 2026-12-04, row 7: «Aysel Məmmədova» before «Aysel Musayeva», «Aidə İsmayılova» before «Aidə Orucova»
    from zeka.modules.directory import domain
    gid = q("SELECT group_id FROM users WHERE username='aysel'")[0]["group_id"]
    names = [x["full_name"] for x in app_db.client("office").get(f"/api/groups/{gid}/students").json["items"]]
    assert names == sorted(names, key=domain.az_key) and len(names) > 1
    assert sorted(["Aysel Musayeva", "Aidə Orucova", "Aysel Məmmədova", "Aidə İsmayılova", "Aidə Ismayılova"], key=domain.az_key) == [
        "Aidə Ismayılova", "Aidə İsmayılova", "Aidə Orucova", "Aysel Məmmədova", "Aysel Musayeva"]
    assert sorted(["Alik Ağayev", "Ali Zeynalov"], key=domain.az_key) == ["Ali Zeynalov", "Alik Ağayev"]
