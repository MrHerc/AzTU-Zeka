"""Messaging (Task 52): the security amendments of batch B1 (docs/plans/messaging/security-amendments.md).

MSA-01  an id outside the caller's reach answers byte for byte like one that does not exist, whatever the body;
MSA-02  the administrator, the leadership and the academic office reach no message route, no route is an exam page's
        (an exam session reaches none: tests/security/test_exam_scope.py walks every route);
MSA-06  the write rules hold for two requests at once (the write lock);
MSA-07  only a reach for another's object (404) or a role's refusal is traced; an everyday refusal is not;
MSA-50  no read writes; a read mark that does not move writes nothing; an empty poll is a few indexed statements;
MSA-51  the poll limit is counted in memory; the people list says a name and a course or group only;
MSG-08  the message limits (rate_hits, shared by the workers); MSG-09 the badge in a fixed number of statements.
"""
import json
import threading
from pathlib import Path

import pytest

from tests.integration.msgfix import API, build_class, conv, run, send, sent, start, student, uid, upload, view, without_demo
from tests.security.test_grade_integrity import traced
from zeka.legacy import common, store

MATRIX = json.loads((Path(__file__).parent / "matrix.json").read_text(encoding="utf-8"))
ROUTES = sorted(k for k in MATRIX if " /api/messaging/" in k and " /api/messaging/reports" not in k)
REPORTS = sorted(k for k in MATRIX if " /api/messaging/reports" in k)       # the academic office's only (MSA-02, B2)
TABLES = ("conversation_messages", "conversation_members", "conversation_targets", "conversations", "channel_reads", "message_terms",
          "message_files")


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


@pytest.fixture(scope="module")
def k(app_db):
    without_demo()
    k = build_class(app_db, "MSG-501")
    k["cid"] = conv(k["s1"], k["lead"].user["id"])
    k["mid"] = sent(k["s1"], k["cid"], "Şəxsi sual")["id"]
    k["fid"] = upload(k["s1"], "şəxsi.pdf", b"%PDF-1.4\n" + b"1" * 500).json["id"]
    sent(k["s1"], k["cid"], "Fayl", file_ids=[k["fid"]])
    return k


@pytest.fixture
def statements(monkeypatch):
    """Every SQL statement the requests run (the write-lock guard's trace callback sees each one)."""
    ran: list[str] = []
    real = common._note_write
    monkeypatch.setattr(common, "_note_write", lambda req, sql: ran.append(sql) or real(req, sql))
    return ran


def call(client, key: str, ident: int, body=None):
    method, path = key.split(" ", 1)
    path = path.replace("{id:int}", str(ident))
    if method == "GET":
        return client.get(path + ("?q=xx" if path.endswith(("/search", "/people")) else ""))
    if method == "DELETE":
        return client.delete(path)
    return client.request(method, path, body if body is not None else {})


def scans(sql: str) -> list[str]:
    """What a statement on the messaging tables walks whole (EXPLAIN QUERY PLAN: any SCAN, an index's too, as
    tools/queryplan.py counts them; a plan names a table by its alias). The trace gives the statement with its values."""
    c = store.connect()
    try:
        plan = [str(p[-1]) for p in c.execute("EXPLAIN QUERY PLAN " + sql).fetchall()]
    finally:
        c.close()
    return [p for p in plan if p.startswith("SCAN ")]


# ---------------------------------------------------------------- MSA-02
def test_the_matrix_keeps_messaging_to_the_inbox_roles():
    assert len(ROUTES) >= 16
    for key in ROUTES:
        entry = MATRIX[key]
        assert isinstance(entry["access"], list) and not {"admin", "leader", "academic_office", "proctor"} & set(entry["access"]), key
        assert "scope" not in entry and not entry["slow"] and not entry["demo"] and entry["audit_read"] is None, key


@pytest.mark.parametrize("role", ["admin", "leader", "academic_office"])
def test_the_administrator_the_leadership_and_the_academic_office_reach_nothing(app_db, k, role):
    if role == "academic_office":
        who = app_db.client("office")
        assert who.post("/api/me/role", {"role": "academic_office"}).status == 200
    else:
        who = app_db.client(role)
    for key in ROUTES:
        assert call(who, key, k["cid"]).status == 403, key


# ---------------------------------------------------------------- MSA-01
def strip(r) -> tuple:
    return r.status, r.body, {h: v for h, v in r.headers.items() if h not in ("Date", "X-Request-Id")}


@pytest.mark.parametrize("key", [x for x in ROUTES if "{id:int}" in x])
def test_an_id_out_of_reach_answers_as_one_that_does_not_exist(k, key):
    s3 = k["s3"]                                   # neither a member of aysel's conversation nor in its course's classes
    ident = k["fid"] if "/files/" in key else k["mid"] if "/messages/{id" in key else k["cid"]
    bodies = [{}, {"text": "Salam", "muted": True, "state": "paused", "up_to": 1}] if key.split()[0] in ("POST", "PUT") else [None]
    for body in bodies:
        theirs, none = strip(call(s3, key, ident, body)), strip(call(s3, key, 10 ** 9, body))
        assert theirs == none, (key, body, theirs, none)
        assert theirs[0] in (403, 404), key


# ---------------------------------------------------------------- MSA-06
def parallel(*calls):
    out: list = [None] * len(calls)

    def go(i, fn):
        out[i] = fn()
    threads = [threading.Thread(target=go, args=(i, fn)) for i, fn in enumerate(calls)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def test_two_requests_at_once_never_pass_the_rules(app_db, k):
    a, b = student(app_db, "s004"), student(app_db, "s004")
    lead = k["lead"]
    both = parallel(lambda: start(a, uid("rauf")), lambda: start(lead, uid("s004")))
    assert sorted(r.status for r in both) == [200, 201] and both[0].json["id"] == both[1].json["id"]
    cid = both[0].json["id"]
    sent(lead, cid, "Yazın")
    for i in range(4):
        sent(a, cid, f"Sual {i}")
    last = parallel(lambda: send(a, cid, "Beşinci"), lambda: send(b, cid, "Altıncı"))
    assert sorted(r.status for r in last) == [201, 403]
    assert q("SELECT COUNT(*) n FROM conversations WHERE kind='direct' AND a_user_id=? AND b_user_id=?",
             tuple(sorted((uid("rauf"), uid("s004")))))[0]["n"] == 1


# ---------------------------------------------------------------- MSA-07
def test_a_reach_for_another_s_object_is_traced_and_an_everyday_refusal_is_not(app_db, k):
    s3 = k["s3"]
    traced(s3, send(s3, k["cid"], "Burada nə var?"), 404)
    traced(s3, s3.put(f"{API}/messages/{k['mid']}", {"text": "x"}), 404)
    before = q("SELECT COUNT(*) n FROM audit WHERE action='refused'")[0]["n"]
    s2, lead = k["s2"], k["lead"]
    cid = conv(s2, lead.user["id"])
    sent(lead, cid, "Suallarınızı yazın")
    assert send(s2, cid, "").status == 400
    not_author = lead.put(f"{API}/messages/{k['mid']}", {"text": "x"})
    assert not_author.status == 403 and not_author.json["code"] == "not_author"
    for i in range(5):
        sent(s2, cid, f"Sual {i}")
    wait = send(s2, cid, "Altıncı")
    assert wait.status == 403 and wait.json["code"] == "wait_reply"
    assert q("SELECT COUNT(*) n FROM audit WHERE action='refused'")[0]["n"] == before
    for i in range(20):
        sent(lead if i % 2 == 0 else s2, cid, f"Adi mesaj {i}")
    assert not q("SELECT 1 FROM audit WHERE entity='messaging' AND action<>'refused'")


# ---------------------------------------------------------------- MSA-50
def test_no_read_writes_and_an_unmoved_read_mark_writes_nothing(k, statements):
    s1, lead, cid = k["s1"], k["lead"], k["cid"]
    lead.post(f"{API}/conversations/{cid}/read", {})
    for key in [x for x in ROUTES if x.startswith("GET ")]:
        statements.clear()
        call(s1, key, k["fid"] if "/files/" in key else cid)
        writes = [x for x in statements if x.lstrip()[:7].upper().startswith(("INSERT", "UPDATE", "DELETE", "REPLACE"))
                  and "sessions" not in x]
        assert writes == [], (key, writes)
    events = q("SELECT COUNT(*) n FROM events")[0]["n"]
    assert lead.post(f"{API}/conversations/{cid}/read", {}).status == 200
    assert q("SELECT COUNT(*) n FROM events")[0]["n"] == events


def test_an_empty_poll_is_a_few_statements_on_the_indexes(app_db, k, statements):
    s1, cid = k["s1"], k["cid"]
    last = view(s1, cid).json["last_id"]
    statements.clear()
    r = view(s1, cid, after=last)
    assert r.status == 200 and r.json["messages"] == []
    mine = [x for x in statements if any(t in x for t in TABLES)]
    assert 1 <= len(mine) <= 3, mine
    assert [s for s in mine if scans(s)] == []


def test_the_lists_the_search_and_the_badge_use_the_indexes(app_db, k, statements):
    statements.clear()
    for client in (k["s1"], k["lead"]):
        client.get(f"{API}/conversations")
        client.get(f"{API}/search?q=sual")
        client.get("/api/badges")
        view(client, k["cid"])
    found = {s: scans(s) for s in {x for x in statements if any(t in x for t in TABLES) and x.lstrip().upper().startswith("SELECT")}}
    assert found and {s: p for s, p in found.items() if p} == {}


# ---------------------------------------------------------------- MSA-51
def test_the_poll_limit_is_counted_in_memory(k, rate_limits):
    s1, cid = k["s1"], k["cid"]
    answers = [view(s1, cid, after=0).status for _ in range(121)]
    assert answers[:120] == [200] * 120 and answers[120] == 429
    assert not q("SELECT 1 FROM rate_hits WHERE name LIKE 'msg_%'")


def test_the_people_list_says_a_name_and_a_course_or_group_only(k):
    for client, term in ((k["s1"], "rauf"), (k["lead"], "ay")):
        items = client.get(f"{API}/people?q={term}").json["items"]
        assert items and len(items) <= 20
        assert all(set(x) == {"id", "full_name", "role", "group", "courses"} for x in items)
    assert k["s1"].get(f"{API}/people?q=a").status == 400


def test_a_student_finds_no_other_student(k):
    found = k["s1"].get(f"{API}/people?q=s0").json["items"] + k["s1"].get(f"{API}/people?q=ay").json["items"]
    assert found == [] or all(x["role"] != "student" for x in found)


# ---------------------------------------------------------------- MSG-08
def test_the_thirty_first_message_in_a_minute_is_refused_and_counted_for_every_worker(app_db, k, rate_limits):
    lead, cid = k["lead"], k["cid"]
    statuses = [send(lead, cid, f"Mesaj {i}").status for i in range(31)]
    assert statuses[:30] == [201] * 30 and statuses[30] == 429
    assert q("SELECT COUNT(*) n FROM rate_hits WHERE name='msg_send' AND key=?", (f"u{lead.user['id']}",))[0]["n"] == 30
    assert not q("SELECT 1 FROM audit WHERE action='refused' AND detail LIKE '%→ 429%' AND user_id=?", (lead.user["id"],))


def test_new_conversations_have_an_hourly_limit(app_db, k, rate_limits, monkeypatch):
    monkeypatch.setattr(rate_limits["msg_start"], "limit", 1)
    lead = k["lead"]
    assert start(lead, uid("s007")).status == 201
    assert start(lead, uid("s006")).status == 429
    assert start(lead, uid("s007")).status == 200                  # the one there is is no new one


# ---------------------------------------------------------------- MSG-09
def test_the_badge_takes_a_fixed_number_of_statements_and_leaves_muted_ones_out(app_db, k, statements):
    lead = k["lead"]

    def badge() -> tuple[int, int]:
        statements.clear()
        n = lead.get("/api/badges").json["messages"]
        return n, len(statements)

    def many(n: int, first: int):
        c = store.connect()
        try:
            t = store.iso(store.now())
            for i in range(first, first + n):
                cid = c.execute("INSERT INTO conversations(kind,a_user_id,b_user_id,opened_by,created_at,last_at,last_id) "
                                "VALUES('direct',?,?,?,?,?,1)", (lead.user["id"], 10 ** 6 + i, lead.user["id"], t, t)).lastrowid
                c.executemany("INSERT INTO conversation_members(conversation_id,user_id,unread,last_at) VALUES(?,?,?,?)",
                              [(cid, lead.user["id"], 1, t), (cid, 10 ** 6 + i, 0, t)])
            c.commit()
        finally:
            c.close()
    base, _ = badge()
    try:
        many(5, 0)
        five, at_five = badge()
        many(495, 5)
        five_hundred, at_500 = badge()
        assert (five - base, five_hundred - base) == (5, 500) and at_five == at_500
    finally:
        run("DELETE FROM conversation_members WHERE conversation_id IN (SELECT id FROM conversations WHERE b_user_id>=?)", (10 ** 6,))
        run("DELETE FROM conversations WHERE b_user_id>=?", (10 ** 6,))
    sent(k["s1"], k["cid"], "Yeni sual")
    before, _ = badge()
    assert before >= 1
    lead.put(f"{API}/conversations/{k['cid']}/mute", {"muted": True})
    assert badge()[0] < before
    lead.put(f"{API}/conversations/{k['cid']}/mute", {"muted": False})


# ---------------------------------------------------------------- B2: the reports (MSA-02, MSA-01, MSA-12)
def test_the_reports_are_the_academic_office_s_and_reading_one_asks_the_second_factor():
    assert len(REPORTS) == 6
    for key in REPORTS:
        entry = MATRIX[key]
        assert entry["access"] == ["academic_office"] and entry["perm"] == "messaging.moderate" and entry["audit_read"] is None, key
        assert bool(entry.get("stepup")) == key.endswith(("/open", "/incident")), key
    assert MATRIX["GET /api/admin/messaging"]["access"] == ["admin"]


@pytest.mark.parametrize("key", [x for x in REPORTS if "{id:int}" in x])
def test_a_report_out_of_reach_answers_as_one_that_does_not_exist(app_db, k, key):
    office = app_db.client("office")                            # nigar writes as the dean's office and reports a teacher
    cid = conv(office, k["lead"].user["id"])
    mid = sent(k["lead"], cid, f"Heyət yazışması {key}")["id"]
    rid = office.post(f"{API}/messages/{mid}/report", {"reason": "other"}).json["id"]
    mod = app_db.client("office")
    assert mod.post("/api/me/role", {"role": "academic_office"}).status == 200      # her academic office role: a party (MSA-11)
    method = key.split()[0]
    bodies = [{}, {"reason": "Yoxlamaq üçün səbəb", "outcome": "warning"}] if method == "POST" else [None]
    for body in bodies:
        theirs = strip(call(mod, key.replace("{fid:int}", "1"), rid, body))
        none = strip(call(mod, key.replace("{fid:int}", "1"), 10 ** 9, body))
        assert theirs == none and theirs[0] == 404, (key, body, theirs, none)
    assert app_db.client("academic_office").get(f"{API}/reports/{rid}").status == 200


def test_the_queue_and_its_badge_use_the_indexes(app_db, k, statements):
    s2 = student(app_db, "s002")
    cid = conv(s2, k["lead"].user["id"])
    rid = s2.post(f"{API}/messages/{sent(k['lead'], cid, 'İndeks')['id']}/report", {"reason": "spam"}).json["id"]
    mod = app_db.client("academic_office")
    statements.clear()
    mod.get(f"{API}/reports")
    mod.get(f"{API}/reports?status=closed")
    mod.get(f"{API}/reports/{rid}")
    mod.get("/api/badges")
    mine = {x for x in statements if any(t in x for t in ("message_reports", "role_grants", "messaging_restrictions"))
            and x.lstrip().upper().startswith("SELECT")}
    assert mine and {s: scans(s) for s in mine if scans(s)} == {}
