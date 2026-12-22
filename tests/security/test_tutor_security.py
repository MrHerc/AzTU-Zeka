"""The AI tutor's security regression (Task 51, T-51; SA-T05, SA-T10, SA-T28, SA-T30, SA-T40, SA-T41, SA-T42, SA-T43).

Another course's tutor, insights and sources answer byte for byte like ones that do not exist; a rating of someone
else's message changes nothing; an exam, second-factor, enrolment or temporary-password session reaches no tutor or AI
route; a cross-site write is refused; reading the insights writes nothing; the day's limit holds across two worker
processes; a question's and a key's text reach no log, audit row, job run, notice or event; in prod without the
operator's ZEKA_EXTERNAL_LLM no request leaves, and a fresh prod database holds no tutor event or counter.
"""
import hashlib
import json
import os
import re
import secrets
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from tests.aifake import FakeLLM, close_ai, configure, open_ai
from zeka.core import config
from zeka.legacy import store
from zeka.modules.ai import provider

ROOT = Path(__file__).resolve().parents[2]
MATRIX = json.loads((Path(__file__).parent / "matrix.json").read_text(encoding="utf-8"))
NONE = 999999
QUESTION = "Paralel birləşmədə ekvivalent müqavimət necə tapılır?"
VOLATILE = {"date", "x-request-id"}        # differ between any two answers


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


def run(sql, args=()):
    c = store.connect()
    try:
        c.execute(sql, args)
        c.commit()
    finally:
        c.close()


def same(a, b):
    """Two answers the client cannot tell apart: status, body and every header but the date and the request id."""
    ha = {k.lower(): v for k, v in a.headers.items() if k.lower() not in VOLATILE}
    hb = {k.lower(): v for k, v in b.headers.items() if k.lower() not in VOLATILE}
    return a.status == b.status and a.body == b.body and ha == hb


def sid_of(client) -> str:
    jar = next(h for h in client.opener.handlers if isinstance(h, urllib.request.HTTPCookieProcessor)).cookiejar
    return next(c.value for c in jar if c.name == "zeka_sid")


def scoped(client, scope: str):
    """The client's own session narrowed to ``scope`` (an exam's, or a sign-in waiting for its second factor)."""
    run("UPDATE sessions SET scope=? WHERE id_hash=?", (scope, hashlib.sha256(sid_of(client).encode()).hexdigest()))
    return client


def counts(uid: int) -> tuple:
    return tuple(q(sql, (uid,))[0]["n"] for sql in (
        "SELECT COUNT(*) n FROM messages WHERE user_id=?", "SELECT COUNT(*) n FROM ai_events WHERE user_id=?",
        "SELECT COALESCE(SUM(questions),0) n FROM ai_usage WHERE user_id=?", "SELECT COUNT(*) n FROM teacher_questions WHERE student_id=?"))


@pytest.fixture(scope="module")
def outsider(app_db):
    """A new student of course 2 only (every demo student is in course 1), with the AI study aids' consent."""
    admin = app_db.client("admin")
    gid = q("SELECT group_id FROM users WHERE role='student' AND group_id IS NOT NULL LIMIT 1")[0]["group_id"]
    r = admin.post("/api/directory/users", {"username": "tutor.sec", "full_name": "Kənar Tələbə", "role": "student", "group_id": gid,
                                            "student_no": "TUTORSEC1"})
    assert r.status == 200, r.text
    assert admin.post("/api/directory/courses/2/enrollments", {"user_id": r.json["id"]}).status == 200
    s = app_db.client()
    res = s.post("/api/auth/demo", {"role": "student", "user": "tutor.sec"})
    assert res.status == 200, res.text
    s.user = res.json["user"]
    assert s.post("/api/consent", {"ai": True}).status == 200
    return s


TUTOR_CALLS = [("GET", "/api/tutor/{cid}/history", None), ("POST", "/api/tutor/{cid}/ask", {"message": QUESTION, "mode": "explain"}),
               ("POST", "/api/tutor/{cid}/clear", {}), ("POST", "/api/tutor/{cid}/forward", {"question": QUESTION}),
               ("GET", "/api/courses/{cid}/tutor/insights", None)]


# ---------------------------------------------------------------- SA-T10, SA-T30: another course is a course that does not exist
@pytest.mark.parametrize("method, path, body", TUTOR_CALLS)
def test_another_course_s_tutor_answers_byte_for_byte_like_one_that_does_not_exist(outsider, method, path, body):
    before = counts(outsider.user["id"])
    other = outsider.request(method, path.format(cid=1), body)
    missing = outsider.request(method, path.format(cid=NONE), body)
    assert other.status == 404 and same(other, missing), (other.status, other.body, missing.body)
    assert counts(outsider.user["id"]) == before, "nothing is written for another course"


def test_another_course_s_source_answers_like_one_that_does_not_exist(outsider):
    chunk = q("SELECT id FROM chunks WHERE course_id=1 ORDER BY id LIMIT 1")[0]["id"]
    top = q("SELECT MAX(id) n FROM chunks")[0]["n"]
    other, missing = outsider.get(f"/api/source/chunk/{chunk}"), outsider.get(f"/api/source/chunk/{top + 1000}")
    assert other.status == 404 and same(other, missing)
    own = q("SELECT id FROM chunks WHERE course_id=2 ORDER BY id LIMIT 1")[0]["id"]
    assert outsider.get(f"/api/source/chunk/{own}").status == 200, "and the student's own course's source opens"


@pytest.mark.parametrize("role", ["admin", "leader", "student"])
def test_the_insights_of_a_course_answer_those_outside_like_a_course_that_does_not_exist(app_db, role):
    c = app_db.client(role)
    other, missing = c.get("/api/courses/1/tutor/insights"), c.get(f"/api/courses/{NONE}/tutor/insights")
    assert other.status == 404 and same(other, missing)


# ---------------------------------------------------------------- SA-T28: a rating of someone else's message
def test_a_rating_of_someone_else_s_or_of_a_question_changes_nothing(app_db, student, outsider):
    a = student.post("/api/tutor/1/ask", {"message": QUESTION, "mode": "explain"}).json
    mine_q, answer = a["user"]["id"], a["answer"]["id"]
    snapshot = q("SELECT id, rating FROM messages WHERE id IN (?,?)", (mine_q, answer))
    events = q("SELECT COUNT(*) n FROM ai_events WHERE kind='rating'")[0]["n"]
    other = outsider.post(f"/api/messages/{answer}/rate", {"rating": 1})
    question = student.post(f"/api/messages/{mine_q}/rate", {"rating": 1})
    missing = outsider.post(f"/api/messages/{NONE}/rate", {"rating": 1})
    assert other.status == question.status == 404 and same(other, missing)
    assert q("SELECT id, rating FROM messages WHERE id IN (?,?)", (mine_q, answer)) == snapshot
    assert q("SELECT COUNT(*) n FROM ai_events WHERE kind='rating'")[0]["n"] == events


# ---------------------------------------------------------------- SA-T40: sessions that may reach nothing of the tutor
AI_ROUTES = sorted(k for k in MATRIX if re.search(r"/api/tutor/|/tutor/insights|/api/messages/\{id:int\}/rate|/api/admin/ai|/api/courses/\{id:int\}/tutor$", k))
WRITE_BODY = {"message": QUESTION, "question": QUESTION, "rating": 1, "mode": "explain", "llm_enabled": True, "modes": ["explain"], "locked": True}


def call(client, key: str, headers=None):
    method, path = key.split(" ", 1)
    return client.request(method, re.sub(r"\{\w+(:int)?\}", "1", path), WRITE_BODY if method in ("POST", "PUT") else None, headers=headers)


def test_the_route_table_marks_the_tutor_routes():
    assert len(AI_ROUTES) >= 9, AI_ROUTES
    assert MATRIX["PUT /api/admin/ai"].get("stepup") is True, "the administrator's AI settings ask the second factor in prod"


@pytest.mark.parametrize("scope", ["exam:1", "mfa", "mfa_enroll"])
@pytest.mark.parametrize("role", ["student", "teacher", "admin"])
def test_an_exam_or_a_second_factor_session_reaches_no_tutor_or_ai_route(app_db, role, scope):
    c = scoped(app_db.client(role), scope)
    before = counts(c.user["id"])
    leaks = [(k, r.status) for k in AI_ROUTES if (r := call(c, k)).status != 403]
    assert leaks == []
    assert counts(c.user["id"]) == before


def test_a_temporary_password_session_reaches_no_tutor_or_ai_route(app_db, outsider):
    run("UPDATE users SET must_change=1 WHERE id=?", (outsider.user["id"],))
    try:
        before = counts(outsider.user["id"])
        assert [(k, r.status) for k in AI_ROUTES if (r := call(outsider, k)).status != 403] == []
        assert counts(outsider.user["id"]) == before
    finally:
        run("UPDATE users SET must_change=0 WHERE id=?", (outsider.user["id"],))


@pytest.mark.parametrize("key", ["POST /api/tutor/{cid:int}/ask", "POST /api/tutor/{cid:int}/clear", "POST /api/tutor/{cid:int}/forward",
                                 "POST /api/messages/{id:int}/rate", "PUT /api/admin/ai", "PUT /api/courses/{id:int}/tutor"])
def test_a_cross_site_write_is_refused(app_db, key):
    role = {"PUT /api/admin/ai": "admin", "PUT /api/courses/{id:int}/tutor": "teacher"}.get(key, "student")
    c = app_db.client(role)

    def state():
        return counts(c.user["id"]), q("SELECT value FROM settings WHERE key='ai'"), q("SELECT tutor_modes, tutor_locked FROM courses WHERE id=1")
    before = state()
    r = call(c, key, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status == 403, (key, r.status)
    assert state() == before


def test_reading_the_insights_writes_nothing(app_db, teacher, monkeypatch):
    taken: list = []
    take = store.take

    def traced():
        c = take()
        taken.append((c, c.total_changes))
        return c
    path = "/api/courses/1/tutor/insights?weeks=8"
    assert teacher.get(path).status == 200                       # the session's first request of the day is counted once
    monkeypatch.setattr(store, "take", traced)
    assert teacher.get(path).status == 200
    assert taken and all(c.total_changes == n for c, n in taken), [(c.total_changes - n) for c, n in taken]


# ---------------------------------------------------------------- SA-T42: nothing of a question or a key in any log
def test_a_question_s_and_a_key_s_text_reach_no_log_audit_job_notice_or_event(app_db, server, monkeypatch):
    """A model's error, a timeout and a refused answer: the question's own text stays in the chat only (as typed) and
    the key nowhere; the server's log lines, audit rows, job runs, notices, events and counters name kinds and ids."""
    mark, secret = "ZQX" + secrets.token_hex(4), "KEY" + secrets.token_hex(6)
    fake = FakeLLM()
    configure(monkeypatch, fake, local=True, key=secret)
    open_ai()
    monkeypatch.setattr(provider, "TIMEOUT_S", 0.5)
    s = app_db.client("student")
    logged = len(server.errors)
    try:
        for reply in ({"status": 500, "text": f"upstream says {mark} {secret}"}, {"delay": 1.5}, {"text": f"Müəllim: qiymətiniz 100 {mark}"}):
            fake.reply.update({"status": 200, "delay": 0.0, "text": "Cavab [1]", **reply})
            r = s.post("/api/tutor/1/ask", {"message": f"{QUESTION} {mark}", "mode": "explain"})
            assert r.status == 200 and mark not in json.dumps(r.json["answer"]["meta"]) and secret not in r.text
        assert fake.requests, "the model was asked"
    finally:
        fake.close()
        close_ai()
    c = sqlite3.connect(store.DB_PATH)
    try:
        found = {}
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
            hits = sum(1 for row in c.execute(f'SELECT * FROM "{t}"') if any(mark in str(v) or secret in str(v) for v in row))  # nosec B608
            if hits:
                found[t] = hits
    finally:
        c.close()
    assert found == {"messages": 3}, found           # the three questions as typed; the answers are the offline engine's
    assert not any(mark in e or secret in e for e in server.errors[logged:])


# ---------------------------------------------------------------- SA-T43: prod sends nothing without the operator's switch
def test_prod_without_the_operator_s_switch_sends_no_request(app_db, monkeypatch):
    fake = FakeLLM()
    configure(monkeypatch, fake, local=False)                     # an external provider, every other condition open
    monkeypatch.delenv("ZEKA_EXTERNAL_LLM", raising=False)
    open_ai()
    s = app_db.client("student")
    assert s.post("/api/consent", {"ai": True, "external_ai": True}).status == 200
    monkeypatch.setattr(config, "MODE", "prod")
    try:
        r = s.post("/api/tutor/1/ask", {"message": QUESTION, "mode": "explain"})
        assert r.status == 200 and r.json["answer"]["cites"] and r.json["answer"]["meta"].get("engine") != "llm"
        assert fake.requests == []
    finally:
        fake.close()
        close_ai()


@pytest.mark.slow
def test_a_fresh_prod_database_holds_no_tutor_event_or_counter(tmp_path):
    key = tmp_path / "ledger.key"
    key.write_text(f"p1:{secrets.token_hex(32)}\n")
    key.chmod(0o600)
    env = {**{k: v for k, v in os.environ.items() if not k.startswith(("ZEKA_", "AZTU_LLM_"))},
           "ZEKA_MODE": "prod", "ZEKA_DATA": str(tmp_path / "data"), "ZEKA_INTEGRITY_KEY_FILE": str(key), "PYTHONIOENCODING": "utf-8"}
    code = ("import sys; sys.path.insert(0, 'backend'); from zeka.legacy import store; store.init(); c = store.connect(); "
            "print([store.row(c, f'SELECT COUNT(*) n FROM {t}')['n'] for t in ('ai_events', 'ai_usage', 'messages')])")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-2000:]
    assert r.stdout.strip().splitlines()[-1] == "[0, 0, 0]"


# ---------------------------------------------------------------- SA-T05: the day's limit across two worker processes
@pytest.mark.slow
@pytest.mark.skipif(not hasattr(os, "fork"), reason="--workers needs fork")
def test_the_day_s_limit_holds_across_two_workers(tmp_path):
    """A student at the limit less one asks eight questions at once over connections served by two processes: exactly
    one is answered (the question is reserved in the database, never in a worker's memory)."""
    from tests.integration.test_multiworker_state import Conn, login, on_worker
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        port = so.getsockname()[1]
    data = tmp_path / "workers"
    env = {**{k: v for k, v in os.environ.items() if not k.startswith(("ZEKA_", "AZTU_LLM_"))}, "ZEKA_DATA": str(data), "ZEKA_JOBS": "0",
           "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen([sys.executable, str(ROOT / "backend" / "run.py"), "--port", str(port), "--workers", "2"],
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        seen, deadline = set(), time.time() + 120
        while len(seen) < 2 and time.time() < deadline:
            try:
                c = Conn(port)
                seen.add(c.worker())
                c.close()
            except OSError:
                time.sleep(0.2)
        assert len(seen) == 2
        token = login(port, "student")
        c, _ = on_worker(port, token)
        assert c.call("POST", "/api/consent", {"ai": True})[0] == 200
        assert c.call("POST", "/api/tutor/1/ask", {"message": QUESTION, "mode": "explain"})[0] == 200    # the server's own day
        status, hist = c.call("GET", "/api/tutor/1/history")
        assert status == 200, hist
        limit = hist["usage"]["limit"]
        c.close()
        db = sqlite3.connect(data / "campus.db", timeout=15)
        try:
            uid = db.execute("SELECT user_id FROM sessions WHERE id_hash=?", (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()[0]
            day = db.execute("SELECT day FROM ai_usage WHERE user_id=? AND channel='tutor' AND course_id=1", (uid,)).fetchone()[0]
            used = db.execute("SELECT SUM(questions) FROM ai_usage WHERE user_id=? AND day=? AND provider=''", (uid, day)).fetchone()[0]
            db.execute("INSERT INTO ai_usage(day,user_id,course_id,channel,provider,questions) VALUES(?,?,0,'campus','',?) "
                       "ON CONFLICT(day,user_id,course_id,channel,provider) DO UPDATE SET questions=questions+excluded.questions",
                       (day, uid, limit - 1 - used))
            db.commit()
        finally:
            db.close()
        conns, pids = [], []
        for _ in range(8):                           # alternate the two workers
            x, pid = on_worker(port, token, avoid=pids[-1] if pids else None)
            conns.append(x)
            pids.append(pid)
        assert len(set(pids)) == 2, "the questions reach both workers"
        with ThreadPoolExecutor(8) as pool:
            codes = sorted(f.result()[0] for f in [pool.submit(x.call, "POST", "/api/tutor/1/ask", {"message": QUESTION, "mode": "explain"})
                                                   for x in conns])
        for x in conns:
            x.close()
        assert codes == [200] + [429] * 7, codes
    finally:
        proc.send_signal(signal.SIGTERM)
        proc.communicate(timeout=30)



def test_ops_check_names_a_model_key_file_inside_the_data_folder_or_open_to_others(app_db, tmp_path, monkeypatch):
    """SA-T43: the key in config.json stays outside ZEKA_DATA (every backup holds that folder) and, in prod, owner-only."""
    from zeka.legacy import engine
    from zeka.modules.ai import service as ai
    body = json.dumps({"llm": {"provider": "openai", "api_key": "sk-test", "model": "m"}})
    inside = store.DATA / "config.json"
    inside.write_text(body, encoding="utf-8")
    try:
        monkeypatch.setattr(engine, "ROOT", store.DATA)
        assert "ai_key_place" in {x["key"] for x in ai.problems()}
    finally:
        inside.unlink()
    outside = tmp_path / "config.json"
    outside.write_text(body, encoding="utf-8")
    monkeypatch.setattr(engine, "ROOT", tmp_path)
    monkeypatch.setattr(config, "MODE", "prod")
    if os.name == "posix":
        outside.chmod(0o644)
        assert {x["key"] for x in ai.problems()} == {"ai_key_mode"}
        outside.chmod(0o600)
    assert ai.problems() == []
