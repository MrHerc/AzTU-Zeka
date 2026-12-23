"""Two requests at the same moment, the campus half: community, directory, assistant, comms, identity, Q&A, tenant and the
legacy profile, academy and admin routes (the audit of 2026-12-22). Each round sends both requests together and checks
what must hold in every order the server can answer them; nothing waits, and no round depends on which one came first.
A 500 fails the test by itself (conftest)."""
import json
import secrets
import time

import pytest

from zeka.core import ledger
from zeka.core.web import HTTPError
from zeka.legacy import store
from zeka.modules.directory import routes as directory_routes
from zeka.modules.directory import service as directory
from zeka.modules.identity import domain, requests
from zeka.modules.identity import service as identity
from zeka.modules.integration import importer, tables

from ..conftest import ApiClient
from .pushfake import Browser
from .racing import at_once
from .staff_accounts import GOOD, q, run

SENTENCE = "Son aktiv administratorun hesabı deaktiv edilmir və administrator rolu ondan alınmır: əvvəlcə başqa administrator təyin edin"
REASON = "Müəllim parolunu unudub, ərizə ilə müraciət etdi"


def sign(app, uid: int, role: str | None = None) -> ApiClient:
    """A session of any account (the row a sign-in writes), acting in ``role``."""
    sid, t = domain.new_session_id(), store.iso(store.now())
    run("INSERT INTO sessions(id_hash,user_id,created_at,last_seen,scope,ip,agent,role) VALUES(?,?,?,?,'full','127.0.0.1','races',?)",
        (domain.session_hash(sid), uid, t, t, role))
    c = ApiClient(app.url)
    c.opener.addheaders = [("Cookie", f"zeka_sid={sid}")]
    return c


def statuses(*calls) -> list[int]:
    return sorted(r.status for r in at_once(*calls))


def twice(call) -> list[int]:
    return statuses(call, call)


def count(sql: str, args=()) -> int:
    return q(f"SELECT COUNT(*) n FROM {sql}", args)[0]["n"]


def students(n: int) -> list[int]:
    return [r["id"] for r in q("SELECT id FROM users WHERE role='student' AND synthetic=1 AND status='active' ORDER BY id LIMIT ?", (n,))]


@pytest.fixture(scope="module")
def club(student, office) -> int:
    cid = student.post("/api/clubs", {"name": "Yarış klubu", "description": "Klubun təsviri: iki sorğu bir anda"}).json["id"]
    assert office.post(f"/api/clubs/{cid}/decide", {"approve": True}).status == 200
    return cid


def club_message(cid: int, author: int) -> int:
    chat = q("SELECT id FROM club_channels WHERE club_id=? AND kind='chat'", (cid,))[0]["id"]
    return run("INSERT INTO club_messages(channel_id,author_id,text,created_at) VALUES(?,?,'mesaj',?)", (chat, author, store.iso(store.now())))


@pytest.fixture
def administrators(app_db):
    """make(kind) -> two administrators' ids, the only active ones: by the primary role, or by a grant."""
    others = [r["id"] for r in q("SELECT id FROM users WHERE role='admin' AND status='active'")]

    def make(role: str = "admin") -> list[int]:
        run("UPDATE users SET status='disabled' WHERE role='admin'")
        run("DELETE FROM role_grants WHERE role='admin'")
        return [run("INSERT INTO users(username,full_name,role,status) VALUES(?,'Yarış Admini',?,'active')", (f"adm.{secrets.token_hex(4)}", role))
                for _ in range(2)]
    yield make
    run("DELETE FROM role_grants WHERE role='admin'")
    run("UPDATE users SET status='disabled' WHERE role='admin'")
    for uid in others:
        run("UPDATE users SET status='active', role='admin' WHERE id=?", (uid,))


def active_admins() -> list[int]:
    c = store.connect()
    try:
        return identity.repo.active_admins(c)
    finally:
        c.close()


# ---------------------------------------------------------------- clubs
def test_a_club_joined_twice_has_one_member_row(app_db, club):
    for uid in students(15):
        s = sign(app_db, uid)
        assert twice(lambda s=s: s.post(f"/api/clubs/{club}/join")) == [200, 200]
        assert count("club_members WHERE club_id=? AND user_id=?", (club, uid)) == 1


def test_a_member_who_left_is_not_let_in_by_an_approval_at_the_same_moment(app_db, student, club):
    for uid in students(50)[15:]:
        s = sign(app_db, uid)
        s.post(f"/api/clubs/{club}/join")
        approved, left = at_once(lambda uid=uid: student.post(f"/api/clubs/{club}/members/{uid}/approve"), lambda s=s: s.post(f"/api/clubs/{club}/leave"))
        # approved, then left; or left, then nothing to approve: never a member after a leave that was answered 200
        assert left.status == 200 and approved.status in (200, 400), approved.text
        assert q("SELECT status FROM club_members WHERE club_id=? AND user_id=?", (club, uid))[0]["status"] == "left"


def test_a_club_approved_twice_has_one_pair_of_channels(office, club):
    for _ in range(12):
        k = run("INSERT INTO clubs(name,description,leader_id,status,created_at) SELECT 'K',description,leader_id,'pending',created_at FROM clubs WHERE id=?", (club,))
        assert twice(lambda k=k: office.post(f"/api/clubs/{k}/decide", {"approve": True})) == [200, 404]
        assert count("club_channels WHERE club_id=?", (k,)) == 2


def test_a_club_message_reported_twice_by_one_person_is_one_report(student, admin, club):
    for _ in range(12):
        mid = club_message(club, admin.user["id"])
        a, b = at_once(*[lambda mid=mid: student.post(f"/api/club-messages/{mid}/report", {"reason": "Təkrar reklam"})] * 2)
        assert (a.status, b.status) == (200, 200) and a.json["id"] == b.json["id"]
        assert count("club_reports WHERE message_id=?", (mid,)) == 1


def test_two_moderators_do_not_both_decide_a_club_report(student, office, admin, club):
    for _ in range(12):
        mid = club_message(club, admin.user["id"])
        pid = student.post(f"/api/club-messages/{mid}/report", {"reason": "Təkrar reklam"}).json["id"]
        hide, keep = at_once(lambda pid=pid: office.post(f"/api/community/reports/{pid}/resolve", {"action": "hide"}),
                             lambda pid=pid: admin.post(f"/api/community/reports/{pid}/resolve", {"action": "keep"}))
        assert sorted((hide.status, keep.status)) == [200, 404]
        won = "hide" if hide.status == 200 else "keep"
        assert q("SELECT outcome, resolved_by FROM club_reports WHERE id=?", (pid,)) == \
            [{"outcome": won, "resolved_by": (office if won == "hide" else admin).user["id"]}]
        assert q("SELECT hidden FROM club_messages WHERE id=?", (mid,))[0]["hidden"] == (won == "hide")


def test_a_club_message_hidden_twice_is_one_act(office, admin, club):
    for _ in range(12):
        mid = club_message(club, admin.user["id"])
        assert twice(lambda mid=mid: office.post(f"/api/club-messages/{mid}/hide")) == [200, 200]
        assert count("audit WHERE action='club_message_hide' AND detail LIKE ?", (f"#{mid} club%",)) == 1


# ---------------------------------------------------------------- directory
def test_an_enrolment_added_twice_is_one_row_and_a_409(admin):
    course = q("SELECT id FROM courses WHERE active=1 ORDER BY id DESC LIMIT 1")[0]["id"]
    for uid in [u for u in students(40) if not count("enrollments WHERE course_id=? AND user_id=?", (course, u))][:15]:
        assert twice(lambda uid=uid: admin.post(f"/api/directory/courses/{course}/enrollments", {"user_id": uid})) == [200, 409]
        assert count("enrollments WHERE course_id=? AND user_id=?", (course, uid)) == 1


# entity: (table and column, the two rows of round i with one value). study_groups.name has no unique index and
# users.student_no only a trigger, so the check under the write lock answers here; the two accounts differ in username
ONE_VALUE = {
    "faculties": ("faculties WHERE code=?", lambda i, k: {"code": f"R{i}", "name": f"Fakültə {i}"}),
    "groups": ("study_groups WHERE name=?", lambda i, k: {"name": f"R{i}", "year": 2025, "faculty_id": 1}),
    "users": ("users WHERE student_no=?", lambda i, k: {"username": f"sn.{i}.{k}", "full_name": "Yarış Tələbəsi", "role": "student", "student_no": f"R{i}"}),
}


@pytest.mark.parametrize("entity", ONE_VALUE)
def test_a_code_a_group_name_and_a_student_number_belong_to_one_row(admin, entity):
    where, body = ONE_VALUE[entity]
    for i in range(12):
        a, b = body(i, "a"), body(i, "b")
        assert statuses(lambda a=a: admin.post(f"/api/directory/{entity}", a), lambda b=b: admin.post(f"/api/directory/{entity}", b)) == [200, 409]
        assert count(where, (f"R{i}",)) == 1


def test_an_import_does_not_double_a_number_given_by_hand_meanwhile(admin, monkeypatch):
    """The importer checks its file before it takes the write lock; the database refuses the number it then finds taken."""
    checked = importer._uniques

    def then_by_hand(*args):
        checked(*args)
        assert admin.post("/api/directory/users", {"username": "by.hand", "full_name": "Əl ilə", "role": "student", "student_no": "DUP-1"}).status == 200

    monkeypatch.setattr(importer, "_uniques", then_by_hand)
    c = store.connect()
    try:
        with pytest.raises(tables.TableError):
            importer.run(c, "users", "races", "u.csv", b"sourcedId,username,givenName,familyName,role,identifier\nS-1,from.file,Ad,Soyad,student,DUP-1\n")
    finally:
        c.close()
    assert [r["username"] for r in q("SELECT username FROM users WHERE student_no='DUP-1'")] == ["by.hand"]


def test_two_rows_never_take_one_code_by_an_edit(admin):
    a, b = (admin.post("/api/directory/faculties", {"code": f"PU{k}", "name": f"Fakültə {k}"}).json["id"] for k in range(2))
    for i in range(12):
        change = lambda fid, code=f"SAME{i}": lambda: admin.put(f"/api/directory/faculties/{fid}", {"code": code})       # noqa: E731
        assert statuses(change(a), change(b)) == [200, 409]


def test_a_student_s_new_address_does_not_wait_for_its_own_request(admin):
    """The edit holds the write lock when it counts the administrator's acts on students: the limiter counts in it."""
    uid = q("SELECT id FROM users WHERE username='murad'")[0]["id"]
    before, r = count("rate_hits WHERE name='student_access'"), admin.put(f"/api/directory/users/{uid}", {"email": "murad.yeni@aztu.edu.az"})
    assert r.status == 200 and r.json["email"] == "murad.yeni@aztu.edu.az"
    assert count("rate_hits WHERE name='student_access'") == before + 1


# ---------------------------------------------------------------- the last administrator
def test_two_administrators_do_not_deactivate_each_other(app_db, administrators):
    a, b = administrators()
    for _ in range(12):
        run("UPDATE users SET status='active' WHERE id IN (?,?)", (a, b))
        A, B = sign(app_db, a), sign(app_db, b)
        got = statuses(lambda: A.post(f"/api/directory/users/{b}/deactivate"), lambda: B.post(f"/api/directory/users/{a}/deactivate"))    # noqa: B023
        assert got[0] == 200 and got[1] in (401, 409) and len(active_admins()) == 1, got


def test_two_administrators_do_not_demote_each_other(app_db, administrators):
    a, b = administrators()
    for _ in range(12):
        run("UPDATE users SET role='admin' WHERE id IN (?,?)", (a, b))
        A, B = sign(app_db, a), sign(app_db, b)
        got = statuses(lambda: A.put(f"/api/directory/users/{b}", {"role": "leader"}), lambda: B.put(f"/api/directory/users/{a}", {"role": "leader"}))    # noqa: B023
        assert got[0] == 200 and got[1] in (401, 403, 409) and len(active_admins()) == 1, got


def test_two_administrators_by_grant_do_not_take_each_other_s_role(app_db, administrators):
    a, b = administrators("leader")
    t = store.iso(store.now())
    for _ in range(12):
        run("DELETE FROM role_grants WHERE role='admin'")
        ga, gb = (run("INSERT INTO role_grants(user_id,role,granted_at) VALUES(?,'admin',?)", (x, t)) for x in (a, b))
        A, B = sign(app_db, a, "admin"), sign(app_db, b, "admin")
        got = statuses(lambda: A.delete(f"/api/admin/users/{b}/roles/{gb}"), lambda: B.delete(f"/api/admin/users/{a}/roles/{ga}"))    # noqa: B023
        assert got[0] == 200 and got[1] in (401, 403, 409) and len(active_admins()) == 1, got
    last = active_admins()[0]                                  # nor does the last one hand in their own grant
    gid = q("SELECT id FROM role_grants WHERE user_id=? AND role='admin'", (last,))[0]["id"]
    r = sign(app_db, last, "admin").delete(f"/api/admin/users/{last}/roles/{gid}")
    assert (r.status, r.json["error"]) == (409, SENTENCE) and active_admins() == [last]


def test_the_last_administrator_has_an_answer_of_its_own(app_db, administrators):
    a, b = administrators()
    run("UPDATE users SET status='disabled' WHERE id=?", (b,))
    c = store.connect()
    try:
        assert directory.set_active(c, {"id": b, "role": "admin"}, "users", a, False) == "last_admin"
        assert directory.update(c, {"id": b, "role": "admin"}, "users", a, {"role": "leader"}) == ("last_admin", None)
        assert directory.set_active(c, {"id": a, "role": "admin"}, "users", a, False) == "self"
    finally:
        c.rollback()
        c.close()
    with pytest.raises(HTTPError) as own:
        directory_routes._answer("last_admin")
    assert own.value.status == 409 and own.value.message == SENTENCE


def test_two_erasures_at_once_leave_an_administrator(app_db, registrar, administrators):
    for _ in range(6):
        ids = administrators()
        rids = [run("INSERT INTO privacy_requests(user_id,kind,reason,status,created_at) VALUES(?,'erase','','pending',?)",
                    (x, store.iso(store.now()))) for x in ids]
        approve = [lambda rid=rid: registrar.post(f"/api/privacy/requests/{rid}/decide", {"approve": True}) for rid in rids]
        assert statuses(*approve) == [200, 409]
        assert len(active_admins()) == 1 and count("privacy_requests WHERE status='pending' AND user_id IN (?,?)", ids) == 1


# ---------------------------------------------------------------- identity
def test_a_code_confirmed_twice_gives_one_set_of_recovery_codes(app_db, monkeypatch):
    monkeypatch.setattr(domain, "N", 2 ** 4)                    # a cheap scrypt for the test passwords
    hashed = domain.hash_password(GOOD)
    for uid in students(8):
        run("UPDATE users SET password_hash=? WHERE id=?", (hashed, uid))
        a, b = sign(app_db, uid), sign(app_db, uid)             # two browsers: a confirmed factor renews the session it was sent in
        secret = a.post("/api/auth/mfa/enroll", {"password": GOOD}).json["secret"]
        code = domain.hotp(domain.totp_key(secret), int(time.time()) // 30)
        got = at_once(*[lambda s=s, code=code: s.post("/api/auth/mfa/confirm", {"code": code}) for s in (a, b)])
        assert sorted(r.status for r in got) == [200, 409]
        shown = next(r.json["recovery_codes"] for r in got if r.status == 200)
        kept = {r["code_hash"] for r in q("SELECT code_hash FROM recovery_codes WHERE user_id=?", (uid,))}
        assert kept == {domain.recovery_hash(x) for x in shown}, "every code the person was shown works, and no other"


def test_a_confirmed_second_factor_is_not_replaced_by_an_enrolment_under_way(app_db):
    for uid in students(20)[16:]:
        run("UPDATE users SET password_hash=? WHERE id=?", (domain.hash_password(GOOD), uid))
        a, b = sign(app_db, uid), sign(app_db, uid)
        secret = a.post("/api/auth/mfa/enroll", {"password": GOOD}).json["secret"]
        code = domain.hotp(domain.totp_key(secret), int(time.time()) // 30)
        confirmed, again = at_once(lambda: a.post("/api/auth/mfa/confirm", {"code": code}),                # noqa: B023
                                   lambda: b.post("/api/auth/mfa/enroll", {"password": GOOD}))              # noqa: B023
        u = q("SELECT totp_secret, totp_enabled_at FROM users WHERE id=?", (uid,))[0]
        u["totp_secret"] = ledger.unseal(u["totp_secret"], f"totp:{uid}")
        if confirmed.status == 200:
            assert u["totp_enabled_at"] and u["totp_secret"] == secret, "the factor the person was told is on stays on"
        else:                                                   # the new secret came first: the old code confirms nothing
            assert confirmed.status in (401, 409) and again.status == 200 and not u["totp_enabled_at"] and u["totp_secret"] == again.json["secret"]


def test_a_request_to_the_second_administrator_is_asked_once(admin):
    run("INSERT INTO users(username,full_name,role,status) VALUES('adm.second','İkinci Admin','admin','active')")
    try:
        for r in q("SELECT id FROM users WHERE role='teacher' ORDER BY id LIMIT 12"):
            body = {"kind": "temp_password", "user_id": r["id"], "payload": {}, "reason": REASON}
            assert twice(lambda body=body: admin.post("/api/admin/requests", body)) == [200, 409]
            assert count("admin_requests WHERE user_id=? AND status='pending'", (r["id"],)) == 1
    finally:
        run("UPDATE admin_requests SET status='cancelled' WHERE status='pending'")
        run("UPDATE users SET status='disabled' WHERE username='adm.second'")


def test_an_approved_temporary_password_is_hashed_before_the_write_lock(admin, monkeypatch):
    second = run("INSERT INTO users(username,full_name,role,status) VALUES('adm.third','Üçüncü Admin','admin','active')")
    teacher = q("SELECT id FROM users WHERE role='teacher' ORDER BY id LIMIT 1")[0]["id"]
    c = store.connect()
    try:
        rid = admin.post("/api/admin/requests", {"kind": "temp_password", "user_id": teacher, "payload": {}, "reason": REASON}).json["id"]
        locked, real = [], domain.hash_password
        monkeypatch.setattr(domain, "hash_password", lambda p: locked.append(c.in_transaction) or real(p))
        status, out = requests.decide(c, {"id": second, "role": "admin"}, rid, True, "")
        assert status == "ok" and out["result"] == "shown" and locked == [False]
        assert domain.verify(out["password"], c.execute("SELECT password_hash FROM users WHERE id=?", (teacher,)).fetchone()[0])
    finally:
        c.rollback()
        c.close()
        run("UPDATE admin_requests SET status='cancelled' WHERE status='pending'")
        run("UPDATE users SET status='disabled' WHERE id=?", (second,))


def test_a_temporary_password_given_directly_is_hashed_before_the_write_lock(admin, monkeypatch):
    """The guard's alert (many students' accounts in an hour) writes before the password is made."""
    monkeypatch.setattr(identity.LIMITS["student_access"], "limit", 0)
    held, real, guard = [], identity.new_temporary, identity.student_guard
    monkeypatch.setattr(identity, "student_guard", lambda c, *a: (guard(c, *a), held.append(c.in_transaction))[0])
    monkeypatch.setattr(identity, "new_temporary", lambda: (held.append("hash"), real())[1])
    r = admin.post(f"/api/admin/users/{students(60)[-1]}/temp-password", {})         # an account no other test signs in with
    assert r.status == 200 and held == ["hash", True], "hashed once, before the alert took the lock"


def test_an_erasure_is_asked_once(app_db):
    for uid in students(12):
        s = sign(app_db, uid)
        assert twice(lambda s=s: s.post("/api/me/erase", {"reason": "x"})) == [200, 409]
        assert count("privacy_requests WHERE user_id=? AND status='pending'", (uid,)) == 1


# ---------------------------------------------------------------- campus assistant, push
def test_a_knowledge_base_article_edited_twice_keeps_its_versions(admin):
    fields = ("heading", "text", "request", "action_label", "source", "source_ref", "review_at")
    fresh = q("SELECT k.id FROM campus_kb k WHERE NOT EXISTS (SELECT 1 FROM campus_kb_versions v WHERE v.kb_id=k.id) ORDER BY k.id LIMIT 16")
    assert len(fresh) >= 8                                     # the first edit of a seeded article also writes its first version
    for k in (r["id"] for r in fresh):
        a = admin.get(f"/api/kb/{k}").json["article"]
        body = {**{f: a[f] for f in fields}, "status": "published"}
        assert twice(lambda k=k, body=body: admin.put(f"/api/kb/{k}", body)) == [200, 200]
        seen = [r["version"] for r in q("SELECT version FROM campus_kb_versions WHERE kb_id=? ORDER BY version", (k,))]
        assert len(seen) == len(set(seen)) >= 2


def test_an_answer_handed_to_a_person_twice_is_one_ticket(student):
    for _ in range(10):
        mid = student.post("/api/campus/ask", {"message": "Mars planetində hava necədir bu gün?"}).json["answer"]["id"]
        before = count("support_tickets")
        a, b = at_once(*[lambda mid=mid: student.post("/api/campus/handoff", {"message_id": mid})] * 2)
        assert a.status == b.status == 200 and a.json["ticket_id"] == b.json["ticket_id"] and count("support_tickets") == before + 1


def test_a_browser_subscribed_twice_is_one_subscription(student):
    for _ in range(12):
        body = Browser().json()
        assert twice(lambda body=body: student.post("/api/push/subscribe", body)) == [200, 200]
        assert count("push_subscriptions WHERE endpoint=?", (body["endpoint"],)) == 1


# ---------------------------------------------------------------- office hours, Q&A
def test_an_office_hours_range_added_twice_is_one_range(teacher):
    mine = teacher.user["id"]
    for _ in range(12):
        run("DELETE FROM office_hours WHERE teacher_id=?", (mine,))
        assert twice(lambda: teacher.post("/api/office-hours", {"weekday": 3, "start": "14:00", "end": "15:00", "slot_min": 15, "place": "EK-305"})) == [200, 400]
        assert count("office_hours WHERE teacher_id=?", (mine,)) == 1


def accepted_topic(student, teacher, title: str) -> tuple[int, int]:
    tid = student.post("/api/courses/1/qa", {"title": title, "text": "Dövrədə EHQ-nin işarəsini necə seçirik? Nəticəm mənfi çıxır.",
                                             "tag": "", "anonymous": False}).json["id"]
    rid = teacher.post(f"/api/qa/topics/{tid}/replies", {"text": "Konturu bir istiqamətdə gəzib işarələri ona görə seçin."}).json["replies"][-1]["id"]
    assert teacher.post(f"/api/qa/replies/{rid}/accept").status == 200
    return tid, rid


def faq_chunks(title: str) -> int:
    return count("chunks WHERE heading=?", (title,))


def test_a_topic_put_in_the_faq_twice_is_one_chunk_and_leaves_with_it(student, teacher):
    for i in range(25):
        title = f"Kirxhof sualı {i}"
        tid, _ = accepted_topic(student, teacher, title)
        assert twice(lambda tid=tid: teacher.post(f"/api/qa/topics/{tid}/faq", {"on": True})) == [200, 200]
        assert faq_chunks(title) == 1
        assert teacher.post(f"/api/qa/topics/{tid}/faq", {"on": False}).status == 200 and faq_chunks(title) == 0


def test_two_answers_accepted_at_once_leave_one_faq_chunk(student, teacher):
    for i in range(12):
        title = f"Qəbul edilən cavab {i}"
        tid, _ = accepted_topic(student, teacher, title)
        rids = [teacher.post(f"/api/qa/topics/{tid}/replies", {"text": f"Başqa izah, variant {k}: cərəyanın istiqamətini seçin."}).json["replies"][-1]["id"]
                for k in "ab"]
        assert teacher.post(f"/api/qa/topics/{tid}/faq", {"on": True}).status == 200
        assert statuses(*[lambda rid=rid: teacher.post(f"/api/qa/replies/{rid}/accept") for rid in rids]) == [200, 200]
        assert faq_chunks(title) == 1
        assert teacher.post(f"/api/qa/topics/{tid}/faq", {"on": False}).status == 200 and faq_chunks(title) == 0


def test_two_moderators_do_not_both_decide_a_question_s_report(student, teacher, office, admin):
    tid, _ = accepted_topic(student, teacher, "Moderatorlar üçün mövzu")
    for _ in range(12):
        run("UPDATE teacher_questions SET hidden=0 WHERE id=?", (tid,))
        pid = student.post("/api/qa/reports", {"topic_id": tid, "reason": "Təkrar mövzu"}).json["id"]
        hide, keep = at_once(lambda pid=pid: office.post(f"/api/qa/reports/{pid}/resolve", {"action": "hide"}),
                             lambda pid=pid: admin.post(f"/api/qa/reports/{pid}/resolve", {"action": "keep"}))
        assert sorted((hide.status, keep.status)) == [200, 404]
        assert count("audit WHERE action='qa_moderate' AND detail LIKE ?", (f"#{pid} %",)) == 1
        assert bool(q("SELECT hidden FROM teacher_questions WHERE id=?", (tid,))[0]["hidden"]) == (hide.status == 200)


# ---------------------------------------------------------------- one JSON value, two changes
def test_two_settings_sections_saved_at_once_are_both_kept(admin):
    before = admin.get("/api/admin/settings").json
    for i in range(25):
        messaging, syllabus = {**before["messaging"], "enabled": bool(i % 2)}, {**before["syllabus"], "min_outcomes": 3 + i % 2}
        assert statuses(lambda v=messaging: admin.put("/api/admin/settings/messaging", {"value": v}),
                        lambda v=syllabus: admin.put("/api/admin/settings/syllabus", {"value": v})) == [200, 200]
        now = admin.get("/api/admin/settings").json
        assert now["messaging"]["enabled"] == bool(i % 2) and now["syllabus"]["min_outcomes"] == 3 + i % 2


def test_the_ai_limit_and_the_retention_periods_share_a_row_and_are_both_kept(admin):
    periods = admin.get("/api/admin/settings").json["retention"]
    for i in range(25):
        assert statuses(lambda n=60 + i: admin.put("/api/admin/settings", {"daily_messages": n}),
                        lambda n=200 + i: admin.put("/api/admin/settings/retention", {"value": {**periods, "logs_days": n}})) == [200, 200]
        limits = json.loads(q("SELECT value FROM settings WHERE key='limits'")[0]["value"])
        assert (limits["daily_messages"], limits["log_retention_days"]) == (60 + i, 200 + i)


def test_two_ai_limits_saved_at_once_are_both_kept(admin):
    for i in range(25):
        assert statuses(lambda n=40 + i: admin.put("/api/admin/ai", {"course_daily": n}),
                        lambda n=200 + i: admin.put("/api/admin/ai", {"teacher_daily": n})) == [200, 200]
        now = json.loads(q("SELECT value FROM settings WHERE key='ai'")[0]["value"])
        assert (now["course_daily"], now["teacher_daily"]) == (40 + i, 200 + i)


def test_a_person_s_preferences_saved_from_three_screens_are_all_kept(teacher):
    track = q("SELECT key FROM academy_tracks LIMIT 1")[0]["key"]
    for i in range(25):
        theme, mark = ("light", "dark")[i % 2], 1 + i % 5
        got = at_once(lambda v=theme: teacher.put("/api/me/prefs", {"theme": v}),
                      lambda v=bool(i % 2): teacher.put("/api/me/notifications", {"email": {"news": v}}),
                      lambda v=mark: teacher.put("/api/academy/assessment", {"values": {track: v}}))
        assert [r.status for r in got] == [200, 200, 200], [r.text[:200] for r in got]
        p = json.loads(q("SELECT prefs FROM users WHERE id=?", (teacher.user["id"],))[0]["prefs"])
        assert (p["theme"], p["email"]["news"], p["self_assessment"]) == (theme, bool(i % 2), {track: mark})


def test_two_of_a_person_s_own_preferences_are_both_kept(student):
    for i in range(15):
        theme, bar = (("light", "open"), ("dark", "collapsed"))[i % 2]
        assert statuses(lambda v=theme: student.put("/api/me/prefs", {"theme": v}), lambda v=bar: student.put("/api/me/prefs", {"sidebar": v})) == [200, 200]
        p = json.loads(q("SELECT prefs FROM users WHERE id=?", (student.user["id"],))[0]["prefs"])
        assert (p["theme"], p["sidebar"]) == (theme, bar)
