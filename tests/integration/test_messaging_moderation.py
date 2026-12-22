"""Messaging (Task 52, MSG-12..14): reports, the academic office's review, a teacher's moderation of a class conversation,
and an exam that closes messaging.

MSA-09  a student taking an exam reaches no messaging route (reading too) until it ends;
MSA-10  a report's copy holds the text before an edit, and what the message said when it was reported;
MSA-11  a moderator who is a party never sees the report (404, not in the list, not in the badge); a faculty's office only
        its faculty's students' reports; a report no office may review is an ops warning, a number only;
MSA-12  the copy only to the moderator who opens it with a reason, each reading audited, the second factor in prod, at
        most 30 an hour (then the university's office and the administrators are told, without the text);
MSA-13  no audit, event, job result, notification or outbox row holds the text;
MSA-14  a class conversation's copy names its third members «Üzv N», without their id or files; it is never rewritten;
MSA-16  an incident holds its conversation; only `manage.py messaging-extract` reads beyond the copy, audited;
MSA-17  the reported message's files to the reviewing moderator only, kept from every clean-up while it is reviewed;
MSA-18  a measure is a person's decision only (never a count of reports), at most 30 days, a student's only; a
        restricted student reads and reports; a teacher's silence is that class conversation's only;
MSA-19  the reporter is never named to the author.
"""
import json

import pytest

from zeka.core import config
from zeka.legacy import periodic, store
from zeka.modules.messaging import service as messaging

from .classfix import enrol, teacher
from .msgfix import API, build_class, channel, conv, q, run, send, sent, student, uid, upload, view, without_demo

MARK = "Qwyzblot"
REASON = "Şikayətin əsaslı olub-olmadığını yoxlamaq üçün"


@pytest.fixture(scope="module")
def k(app_db):
    without_demo()
    k = build_class(app_db, "MSG-701")
    enrol(k["course"], "s004", group=k["groups"][0])
    k["s4"] = student(app_db, "s004")
    k["mod"] = app_db.client("office")                       # nigar: the dean's office with a university-wide academic office grant
    assert k["mod"].post("/api/me/role", {"role": "academic_office"}).status == 200
    k["tedris"] = app_db.client("academic_office")        # tedris: the academic office by its primary role
    k["admin"] = app_db.client("admin")
    k["chat"] = channel(k["ta"], k["course"], (k["groups"][0], None))
    return k


def job(fn, *args):
    c = store.connect()
    try:
        out = fn(c, *args)
        c.commit()
        return out
    finally:
        c.close()


def report(client, mid: int, reason="abuse", **kw):
    return client.post(f"{API}/messages/{mid}/report", {"reason": reason, **kw})


def opened(mod, rid: int, reason=REASON):
    r = mod.post(f"{API}/reports/{rid}/open", {"reason": reason})
    assert r.status == 200, r.text
    return r.json


def notes(who: int, kind="moderation") -> list[dict]:
    return q("SELECT title, body, link FROM notifications WHERE user_id=? AND kind=? ORDER BY id", (who, kind))


# ---------------------------------------------------------------- MSG-12
def test_a_member_reports_another_s_message_once_and_its_copy_is_frozen(k):
    s1, lead, mod = k["s1"], k["lead"], k["mod"]
    cid = conv(s1, lead.user["id"])
    sent(s1, cid, "Salam müəllim")
    bad = sent(lead, cid, f"{MARK} ilk mətn")
    assert lead.put(f"{API}/messages/{bad['id']}", {"text": f"{MARK} dəyişdirilmiş"}).status == 200
    told = len(notes(k["tedris"].user["id"]))
    assert report(k["s3"], bad["id"]).status == 404                                 # not a member: as no such message
    assert report(lead, bad["id"]).status == 400                                    # one's own
    assert report(s1, bad["id"], reason="nə").status == 400
    r = report(s1, bad["id"], note="Təhqir edir")
    assert r.status == 201 and set(r.json) == {"id", "status"}
    rid = r.json["id"]
    again = report(s1, bad["id"])
    assert again.status == 200 and again.json["id"] == rid                         # a repeat is the report there is
    assert len(notes(k["tedris"].user["id"])) == told + 1                           # the office is told once, without a text
    assert lead.delete(f"{API}/messages/{bad['id']}").status == 200
    copy = opened(mod, rid)["copy"]
    mine = next(x for x in copy if x["reported"])
    assert mine["text"] == f"{MARK} dəyişdirilmiş" and mine["before_edit"] == [f"{MARK} ilk mətn"] and not mine["deleted"]
    assert mine["party"] == "author" and mine["who"] == lead.user["full_name"]
    assert [x["party"] for x in copy] == ["reporter", "author"]
    k["direct"], k["direct_report"], k["bad"] = cid, rid, bad["id"]


def test_a_deleted_message_is_reported_while_its_text_is_kept(k):
    s2, lead = k["s2"], k["lead"]
    cid = conv(s2, lead.user["id"])
    bad = sent(lead, cid, f"{MARK} silinəcək")
    assert lead.delete(f"{API}/messages/{bad['id']}").status == 200
    r = report(s2, bad["id"], reason="threat")
    assert r.status == 201
    copy = opened(k["mod"], r.json["id"])["copy"]
    assert copy[-1]["deleted"] and copy[-1]["text"] == f"{MARK} silinəcək"
    run("UPDATE conversation_messages SET text='' WHERE id=?", (bad["id"],))         # the purge took the text
    assert report(k["s2"], bad["id"], reason="spam").status == 200                  # the report there is


def test_the_eleventh_report_in_an_hour_is_refused(app_db, k, rate_limits):
    s4, ta = k["s4"], k["ta"]
    ids = [sent(ta, k["chat"], f"Elan {i}")["id"] for i in range(11)]
    got = [report(s4, m, reason="spam").status for m in ids]
    assert got == [201] * 10 + [429]


# ---------------------------------------------------------------- MSG-13: the queue and the review
def test_the_queue_says_no_text_no_copy_and_no_person(k):
    mod, rid = k["mod"], k["direct_report"]
    items = mod.get(f"{API}/reports").json["items"]
    assert rid in [x["id"] for x in items]
    dump = json.dumps(items, ensure_ascii=False)
    assert MARK not in dump and "Təhqir edir" not in dump
    for x in items:
        assert not {"copy", "snapshot", "note", "reporter_id", "author_id", "message_id", "conversation_id", "parties"} & set(x)
    one = mod.get(f"{API}/reports/{rid}").json
    assert "copy" not in one and "note" not in one and one["status"] == "reviewing" and one["mine"] is True
    for who in (k["s1"], k["lead"], k["admin"]):
        assert who.get(f"{API}/reports").status == 403
        assert who.post(f"{API}/reports/{rid}/open", {"reason": REASON}).status == 403


def test_opening_needs_a_reason_and_every_reading_is_audited(k):
    s3, lead, mod = k["s3"], k["lead"], k["tedris"]
    cid = conv(s3, lead.user["id"])
    rid = report(s3, sent(lead, cid, f"{MARK} üçüncü")["id"]).json["id"]
    audits = lambda: q("SELECT user_id, detail FROM audit WHERE action='messaging_review' AND detail LIKE ?", (f"#{rid} %",))  # noqa: E731
    for bad in ({}, {"reason": "qısa"}, {"reason": 5}):
        assert mod.post(f"{API}/reports/{rid}/open", bad).status == 400
    assert audits() == []
    opened(mod, rid)
    opened(mod, rid)
    rows = audits()
    assert len(rows) == 2 and all(r["user_id"] == mod.user["id"] and r["detail"] == f"#{rid} · {REASON}" for r in rows)
    assert k["mod"].post(f"{API}/reports/{rid}/open", {"reason": REASON}).status == 409       # another's review
    assert k["mod"].post(f"{API}/reports/{rid}/decide", {"outcome": "warning"}).status == 409


def test_a_decision_tells_the_reporter_and_only_a_measure_the_author(k):
    s1, lead, mod, rid = k["s1"], k["lead"], k["mod"], k["direct_report"]
    assert mod.post(f"{API}/reports/{rid}/decide", {"outcome": "restrict", "days": 7}).status == 400   # a teacher: never
    assert mod.post(f"{API}/reports/{rid}/decide", {"outcome": "banish"}).status == 400
    before = len(notes(lead.user["id"]))
    r = mod.post(f"{API}/reports/{rid}/decide", {"outcome": "unfounded"})
    assert r.status == 200 and r.json["status"] == "closed" and r.json["outcome"] == "unfounded"
    assert mod.post(f"{API}/reports/{rid}/decide", {"outcome": "warning"}).status == 409
    assert mod.post(f"{API}/reports/{rid}/open", {"reason": REASON}).status == 409
    assert json.loads(notes(s1.user["id"])[-1]["title"])["az"] == "Şikayətinizə baxıldı"
    assert len(notes(lead.user["id"])) == before                                    # unfounded: the author hears nothing
    assert rid not in [x["id"] for x in mod.get(f"{API}/reports").json["items"]]
    assert rid in [x["id"] for x in mod.get(f"{API}/reports?status=closed").json["items"]]


def test_a_restricted_student_reads_and_reports_but_does_not_write(k):
    s4, s1, ta, mod = k["s4"], k["s1"], k["ta"], k["mod"]
    bad = sent(s4, k["chat"], f"{MARK} təhqir")
    rid = report(s1, bad["id"]).json["id"]
    assert send(s4, k["chat"], "Hələ yazıram").status == 201                       # MSA-18: a report decides nothing
    opened(mod, rid)
    assert mod.post(f"{API}/reports/{rid}/decide", {"outcome": "restrict", "days": 14}).status == 400
    assert mod.post(f"{API}/reports/{rid}/decide", {"outcome": "restrict", "days": 7, "note": "Təkrarlanmasın"}).status == 200
    w = send(s4, k["chat"], "Yaza bilərəmmi?")
    assert w.status == 403 and w.json["code"] == "restricted"
    page = view(s4, k["chat"]).json
    assert page["can_write"] is False and page["why"] == "restricted" and page["messages"]
    assert report(s4, sent(ta, k["chat"], "Müəllimin mesajı")["id"], reason="other").status == 201
    tell = notes(s4.user["id"])[-1]
    assert "məhdudlaşdırılıb" in json.loads(tell["title"])["az"]
    text = json.dumps(notes(s4.user["id"]), ensure_ascii=False)
    assert s1.user["full_name"] not in text and MARK not in text and str(bad["id"]) not in text      # MSA-19
    run("DELETE FROM messaging_restrictions WHERE user_id=?", (s4.user["id"],))


def test_a_party_never_reviews_and_a_faculty_s_office_sees_its_own_students_only(app_db, k):
    mod, tedris = k["mod"], k["tedris"]
    # nigar (the dean's office) writes to a teacher of her faculty, and reports him: in her academic office role it is not hers
    lead = k["lead"]
    office = app_db.client("office")
    cid = conv(office, lead.user["id"])
    rid = report(office, sent(lead, cid, f"{MARK} heyət")["id"]).json["id"]
    assert mod.get(f"{API}/reports/{rid}").status == 404
    assert rid not in [x["id"] for x in mod.get(f"{API}/reports").json["items"]]
    assert tedris.get(f"{API}/reports/{rid}").status == 200
    badge = mod.get("/api/badges").json["reports"]
    assert badge == sum(1 for x in mod.get(f"{API}/reports").json["items"] if x["status"] == "open")
    # a class conversation's teacher with the office's grant: a party of its reports
    run("INSERT INTO role_grants(user_id, role, granted_at) VALUES(?, 'academic_office', ?)", (k["ta"].user["id"], store.iso(store.now())))
    ta_mod = teacher(app_db, "leyla")
    assert ta_mod.post("/api/me/role", {"role": "academic_office"}).status == 200
    crid = report(k["s1"], sent(k["s4"], k["chat"], "Sinifdə")["id"]).json["id"]
    assert ta_mod.get(f"{API}/reports/{crid}").status == 404
    assert tedris.get(f"{API}/reports/{crid}").status == 200
    # a faculty's office: its faculty's students' reports, never one between members of staff
    t = store.iso(store.now())
    fac = run("INSERT INTO faculties(code, name, active, created_at, updated_at) VALUES('SNQ', 'Sınaq fakültəsi', 1, ?, ?)", (t, t))
    kaf = uid("kafedra")
    run("INSERT INTO role_grants(user_id, role, scope_type, scope_id, granted_at) VALUES(?, 'academic_office', 'faculty', ?, ?)",
        (kaf, fac, store.iso(store.now())))
    dept = app_db.client("dept_head")
    assert dept.post("/api/me/role", {"role": "academic_office"}).status == 200
    assert dept.get(f"{API}/reports/{crid}").status == 404
    run("UPDATE role_grants SET scope_id=1 WHERE user_id=? AND role='academic_office'", (kaf,))
    assert dept.get(f"{API}/reports/{crid}").status == 200
    assert dept.get(f"{API}/reports/{rid}").status == 404                            # staff with staff: the university's office only
    run("DELETE FROM role_grants WHERE role='academic_office' AND user_id IN (?, ?)", (kaf, k["ta"].user["id"]))


def test_a_report_no_office_may_review_is_an_ops_warning_with_a_number(k, monkeypatch):
    assert job(messaging.unseen) == 0
    monkeypatch.setattr(messaging.repo, "moderators", lambda c: [])
    waiting = len(job(lambda c: messaging.repo.reports(c, ("open", "reviewing"))))
    assert waiting and job(messaging.unseen) == waiting
    assert "reports" in job(periodic.ops_check)
    title = q("SELECT title FROM notifications WHERE kind='ops' ORDER BY id DESC LIMIT 1")[0]["title"]
    assert str(waiting) in title and MARK not in title


# ---------------------------------------------------------------- MSA-12: limits and the second factor
def test_the_thirty_first_reading_in_an_hour_is_refused_and_told_without_the_text(app_db, k, rate_limits):
    mod, s2, lead = k["mod"], k["s2"], k["lead"]
    cid = conv(s2, lead.user["id"])
    rid = report(s2, sent(lead, cid, f"{MARK} həd")["id"]).json["id"]
    for _ in range(30):
        opened(mod, rid)
    r = mod.post(f"{API}/reports/{rid}/open", {"reason": REASON})
    assert r.status == 429
    admin = uid("admin")
    alert = notes(admin, "security")
    assert alert and "həddi" in json.loads(alert[-1]["title"])["az"] and MARK not in alert[-1]["title"]
    assert len(q("SELECT 1 FROM audit WHERE action='messaging_review' AND detail LIKE ?", (f"#{rid} %",))) == 30


def test_in_prod_opening_and_an_incident_ask_the_second_factor(k, monkeypatch):
    mod = k["mod"]
    s3, lead = k["s3"], k["lead"]
    cid = conv(s3, lead.user["id"])
    rid = report(s3, sent(lead, cid, "Prod")["id"]).json["id"]
    run("UPDATE users SET totp_enabled_at=? WHERE id=?", (store.iso(store.now()), mod.user["id"]))
    monkeypatch.setattr(config, "MODE", "prod")
    try:
        for path in ("open", "incident"):
            r = mod.post(f"{API}/reports/{rid}/{path}", {"reason": REASON})
            assert r.status == 403 and r.json["code"] == "step_up_required", (path, r.text)
    finally:
        monkeypatch.setattr(config, "MODE", "demo")
        run("UPDATE users SET totp_enabled_at=NULL WHERE id=?", (mod.user["id"],))


# ---------------------------------------------------------------- MSA-14, MSA-17
def test_a_class_copy_names_third_members_by_number_and_is_never_rewritten(app_db, k):
    s1, s4, mod = k["s1"], k["s4"], k["mod"]
    enrol(k["course"], "s006", group=k["groups"][0])
    s5 = student(app_db, "s006")
    sent(s5, k["chat"], "Üçüncü şəxsin sözü")
    f1 = upload(s4, "sübut.pdf", b"%PDF-1.4\n" + b"2" * 300).json["id"]
    bad = sent(s4, k["chat"], f"{MARK} faylla", file_ids=[f1])
    f2 = upload(s5, "kənar.pdf", b"%PDF-1.4\n" + b"3" * 300).json["id"]
    other = sent(s5, k["chat"], "Sonrakı fayl", file_ids=[f2])
    rid = report(s1, bad["id"]).json["id"]
    assert mod.get(f"{API}/reports/{rid}/files/{f1}").status == 404                 # not opened yet
    copy = opened(mod, rid)["copy"]
    dump = json.dumps(copy, ensure_ascii=False)
    assert s5.user["full_name"] not in dump and "kənar.pdf" not in dump and not [x for x in copy if {"id", "author_id"} & set(x)]
    third = [x for x in copy if x["party"] == "member"]
    assert third and third[0]["who"].startswith("Üzv") and third[0]["files"] == []
    assert next(x for x in copy if x["reported"])["files"][0]["filename"] == "sübut.pdf"
    assert mod.get(f"{API}/reports/{rid}/files/{f1}").status == 200
    assert mod.get(f"{API}/reports/{rid}/files/{f2}").status == 404                 # a message around it: not the reported one
    assert s4.delete(f"{API}/messages/{bad['id']}").status == 200
    old = store.iso(store.now().replace(year=2020))
    run("UPDATE conversation_messages SET deleted_at=? WHERE id=?", (old, bad["id"]))
    run("UPDATE files SET created_at=? WHERE id=?", (old, f1))
    job(messaging.purge, 730)
    assert q("SELECT 1 FROM files WHERE id=?", (f1,)) and q("SELECT text FROM conversation_messages WHERE id=?", (bad["id"],))[0]["text"]
    c = store.connect()
    try:
        with pytest.raises(Exception, match="never rewritten"):
            c.execute("UPDATE message_reports SET snapshot='[]' WHERE id=?", (rid,))
        with pytest.raises(Exception, match="keeps what was reported"):
            c.execute("UPDATE message_reports SET reporter_id=1 WHERE id=?", (rid,))
        with pytest.raises(Exception, match="never deleted"):
            c.execute("DELETE FROM message_reports WHERE id=?", (rid,))
    finally:
        c.rollback()
        c.close()
    assert mod.post(f"{API}/reports/{rid}/decide", {"outcome": "warning"}).status == 200
    assert mod.get(f"{API}/reports/{rid}/files/{f1}").status == 404                 # closed
    c = store.connect()
    try:
        with pytest.raises(Exception, match="decision never changes"):
            c.execute("UPDATE message_reports SET outcome='unfounded' WHERE id=?", (rid,))
    finally:
        c.rollback()
        c.close()
    assert "xəbərdarlıq" in json.loads(notes(s4.user["id"])[-1]["title"])["az"]
    job(messaging.purge, 730)                                                       # closed: the deleted text and its file go
    assert q("SELECT text FROM conversation_messages WHERE id=?", (bad["id"],))[0]["text"] == "" and not q("SELECT 1 FROM files WHERE id=?", (f1,))
    assert other["id"] != bad["id"]


# ---------------------------------------------------------------- MSA-16: an incident
def test_an_incident_holds_its_conversation_and_only_the_command_reads_beyond_the_copy(app_db, k, tmp_path):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("manage", Path(__file__).resolve().parents[2] / "backend" / "manage.py")
    manage = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(manage)
    s3, lead, mod = k["s3"], k["lead"], k["mod"]
    cid = conv(s3, lead.user["id"])
    early = sent(lead, cid, f"{MARK} çox köhnə hədə")
    rid = report(s3, sent(lead, cid, f"{MARK} hədə")["id"], reason="threat").json["id"]
    out = tmp_path / "extract.json"
    assert manage.main(["messaging-extract", "--report", str(rid), "--by", "tedris", "--reason", "Akademik ofisin rəhbərinin icazəsi",
                        "--out", str(out)]) == 2
    assert not out.exists() and not q("SELECT 1 FROM audit WHERE action='messaging_extract'")
    opened(mod, rid)
    assert mod.post(f"{API}/reports/{rid}/incident", {"note": "Təhlükəsizlik xidmətinə"}).status == 200
    assert manage.main(["messaging-extract", "--report", str(rid), "--by", "aysel", "--reason", "Akademik ofisin rəhbərinin icazəsi",
                        "--out", str(out)]) == 2                                    # a student never orders it
    assert manage.main(["messaging-extract", "--report", str(rid), "--by", "tedris", "--reason", "Akademik ofisin rəhbərinin icazəsi",
                        "--out", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert {m["who"] for m in data["messages"]} <= {"reporter", "author"} and any(m["id"] == early["id"] for m in data["messages"])
    row = q("SELECT user_id, detail FROM audit WHERE action='messaging_extract'")[-1]
    assert row["user_id"] == uid("tedris") and row["detail"].startswith(f"#{rid} · ") and MARK not in row["detail"]
    old = store.iso(store.now().replace(year=2020))
    run("UPDATE conversation_messages SET created_at=? WHERE id=?", (old, early["id"]))
    job(messaging.purge, 90)
    assert q("SELECT 1 FROM conversation_messages WHERE id=?", (early["id"],))       # held
    c = store.connect()
    try:                                                                            # the hold ends (behind the application)
        c.execute("BEGIN IMMEDIATE")
        guard = c.execute("SELECT sql FROM sqlite_master WHERE name='message_reports_decided'").fetchone()[0]
        c.execute("DROP TRIGGER message_reports_decided")
        c.execute("UPDATE message_reports SET hold_until=? WHERE id=?", (old, rid))
        c.execute(guard)
        c.commit()
    finally:
        c.close()
    job(messaging.purge, 90)
    assert not q("SELECT 1 FROM conversation_messages WHERE id=?", (early["id"],))
    assert q("SELECT snapshot FROM message_reports WHERE id=?", (rid,))[0]["snapshot"] is None


# ---------------------------------------------------------------- MSA-13: no text anywhere else
def test_no_log_event_job_result_or_notice_holds_a_message_s_text(k):
    results = [job(messaging.notify_channels), job(messaging.digest), job(messaging.purge, 730), job(periodic.ops_check)]
    assert not [r for r in results if MARK in r]
    like = f"%{MARK}%"
    for table, cols in (("audit", ("detail",)), ("events", ("endpoint",)), ("job_runs", ("result",)), ("notifications", ("title", "body")),
                        ("outbox", ("params",)), ("push_outbox", ("payload",))):
        have = {x["name"] for x in q(f'PRAGMA table_info("{table}")')}
        for col in cols:
            if col in have:
                assert q(f'SELECT COUNT(*) n FROM "{table}" WHERE "{col}" LIKE ?', (like,))[0]["n"] == 0, (table, col)  # nosec B608


# ---------------------------------------------------------------- MSG-14: a teacher's moderation
def test_a_class_teacher_hides_a_student_s_message_and_silences_a_student_for_a_week(app_db, k):
    s1, s4, ta, lead = k["s1"], k["s4"], k["ta"], k["lead"]
    m = sent(s4, k["chat"], f"{MARK} yersiz")
    assert s1.post(f"{API}/messages/{m['id']}/hide", {}).status == 403             # a student is no moderator
    assert lead.post(f"{API}/messages/{sent(ta, k['chat'], 'Müəllim')['id']}/hide", {}).status == 403   # nor of a teacher
    assert ta.post(f"{API}/messages/{k['bad']}/hide", {}).status == 404             # a direct conversation: not theirs
    r = ta.post(f"{API}/messages/{m['id']}/hide", {})
    assert r.status == 200 and r.json["hidden"]
    seen = {x["id"]: x for x in view(s1, k["chat"]).json["messages"]}[m["id"]]
    own = {x["id"]: x for x in view(s4, k["chat"]).json["messages"]}[m["id"]]
    assert seen["hidden"] and seen["text"] is None and own["text"] == f"{MARK} yersiz"
    sid = s4.user["id"]
    for bad in ({"user_id": sid, "days": 30}, {"user_id": sid, "days": True}, {"user_id": "x", "days": 7}):
        assert ta.post(f"{API}/conversations/{k['chat']}/silence", bad).status in (400, 404), bad
    assert ta.post(f"{API}/conversations/{k['chat']}/silence", {"user_id": k["s2"].user["id"], "days": 7}).status == 404   # not here
    r = ta.post(f"{API}/conversations/{k['chat']}/silence", {"user_id": sid, "days": 7})
    assert r.status == 200 and r.json["silenced_until"]
    w = send(s4, k["chat"], "Mən də deyim")
    assert w.status == 403 and w.json["code"] == "silenced"
    assert view(s4, k["chat"]).status == 200
    one = conv(s4, ta.user["id"])
    assert send(s4, one, "Müəllim, bağışlayın").status == 201                       # writes to the teacher directly
    members = {x["id"]: x for x in ta.get(f"{API}/conversations/{k['chat']}/members").json["items"]}
    assert members[sid]["silenced_until"] and "silenced_until" not in {x["id"]: x for x in
                                                                        s1.get(f"{API}/conversations/{k['chat']}/members").json["items"]}[sid]
    assert ta.post(f"{API}/conversations/{k['chat']}/silence", {"user_id": sid, "days": 0}).status == 200
    assert send(s4, k["chat"], "Yenə buradayam").status == 201


def test_every_earlier_text_reaches_the_copy_and_a_deleted_file_is_reported(k):
    """SEC-MSG-1: benign, then an insult the other side reads, then benign again leaves the insult in the copy; a message
    is edited MAX_EDITS times at most. SEC-MSG-2: a deleted message of a file only is reported within the window."""
    s3, lead, mod = k["s3"], k["lead"], k["mod"]
    cid = conv(s3, lead.user["id"])
    m = sent(s3, cid, "Salam müəllim")
    for text in (f"{MARK} təhqir", "Salam müəllim!"):
        assert s3.put(f"{API}/messages/{m['id']}", {"text": text}).status == 200
    rid = report(lead, m["id"]).json["id"]
    mine = next(x for x in opened(mod, rid)["copy"] if x["reported"])
    assert mine["before_edit"] == ["Salam müəllim", f"{MARK} təhqir"] and mine["text"] == "Salam müəllim!"
    for i in range(8):
        assert s3.put(f"{API}/messages/{m['id']}", {"text": f"Variant {i}"}).status == 200
    r = s3.put(f"{API}/messages/{m['id']}", {"text": "On birinci"})
    assert r.status == 403 and r.json["code"] == "edit_limit", r.text
    fid = upload(s3, "fayl.pdf", b"%PDF-1.4\n" + b"3" * 100).json["id"]
    f = sent(s3, cid, "", file_ids=[fid])
    assert s3.delete(f"{API}/messages/{f['id']}").status == 200
    r = report(lead, f["id"])
    assert r.status == 201, r.text


# ---------------------------------------------------------------- MSA-09: an exam closes messaging
def test_a_student_taking_an_exam_reaches_nothing_of_messaging(k):
    s1 = k["s1"]
    own = sent(s1, k["direct"], "İmtahandan əvvəl")["id"]
    refused = q("SELECT COUNT(*) n FROM audit WHERE action='refused'")[0]["n"]
    t = store.iso(store.now())
    aid = run("INSERT INTO exam_attempts(exam_id, student_id, started_at, deadline_at, auto, status) VALUES(999999, ?, ?, ?, 0, 'in_progress')",
              (s1.user["id"], t, t))
    try:
        for r in (s1.get(f"{API}/conversations"), view(s1, k["direct"]), send(s1, k["direct"], "İmtahandayam"),
                  s1.get(f"{API}/search?q=salam"), s1.get(f"{API}/people?q=ra"), report(s1, k["bad"]),
                  upload(s1, "x.pdf", b"%PDF-1.4\n1"), s1.put(f"{API}/messages/{own}", {"text": "Dəyişdi"}),
                  s1.delete(f"{API}/messages/{own}"), s1.delete(f"{API}/messages/{10 ** 9}")):
            assert r.status == 403 and r.json["code"] == "exam", r.text
        assert q("SELECT COUNT(*) n FROM audit WHERE action='refused'")[0]["n"] == refused      # MSG-R6: a reasoned refusal, no trace
    finally:
        run("DELETE FROM exam_attempts WHERE id=?", (aid,))
    assert view(s1, k["direct"]).status == 200
