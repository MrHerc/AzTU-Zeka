"""Handler gate, slow routes and worker processes (tasks/todo.md, Task 6). Throughput itself: tools/loadtest.py."""
import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import loadtest
from zeka.core import web
from zeka.legacy import store

ROOT = Path(__file__).resolve().parents[2]


def test_the_gate_does_not_leak_after_a_thousand_failing_requests(anon, student):
    for i in range(1000):                       # 401 raised inside the gate, in before()
        assert anon.get("/api/me").status == 401, i
    assert web.GATE._value == web.HANDLERS and web.SLOW._value == web.SLOW_HANDLERS
    assert student.get("/api/student/home").status == 200


def test_a_full_queue_answers_503_with_retry_after(student, monkeypatch):
    monkeypatch.setattr(web, "QUEUE_WAIT", 0.2)
    taken = [web.GATE.acquire(timeout=5) for _ in range(web.HANDLERS)]
    try:
        r = student.get("/api/student/home")
    finally:
        for _ in taken:
            web.GATE.release()
    assert r.status == 503 and r.headers.get("Retry-After") == "5"
    assert student.get("/api/student/home").status == 200


def test_slow_handlers_do_not_take_the_fast_slots(admin, student, monkeypatch):
    from zeka.modules.ai import provider, service as ai
    monkeypatch.setattr(ai, "config", lambda: {"enabled": True, "local": False, "provider": "openai", "model": "fake", "api_key": "x",
                                               "base_url": "https://x"})
    monkeypatch.setattr(provider, "chat", lambda *a, **k: time.sleep(2) or {"text": "ok", "tokens_in": 1, "tokens_out": 1})
    with ThreadPoolExecutor(4) as slow:
        pending = [slow.submit(admin.post, "/api/admin/test-llm", {}) for _ in range(4)]
        time.sleep(0.3)                          # all four are inside the slow handler now
        assert web.SLOW._value == 0 and web.GATE._value == web.HANDLERS
        lat = []
        for _ in range(30):
            t = time.perf_counter()
            assert student.get("/api/student/home").status == 200
            lat.append(time.perf_counter() - t)
        assert all(not f.done() for f in pending)          # the fast requests finished while the slow ones were running
        assert sorted(lat)[int(0.95 * len(lat))] <= 0.5
        assert all(f.result().status == 200 for f in pending)


def _get(port, path="/healthz"):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("GET", path)
        r = conn.getresponse()
        return r.status, json.loads(r.read() or b"{}")
    finally:
        conn.close()


@pytest.mark.slow
@pytest.mark.skipif(not hasattr(os, "fork"), reason="--workers needs fork")
def test_workers_share_the_port_and_a_killed_worker_comes_back(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "ZEKA_DATA": str(tmp_path), "PYTHONIOENCODING": "utf-8"}
    env.pop("ZEKA_MODE", None)
    proc = subprocess.Popen([sys.executable, str(ROOT / "backend" / "run.py"), "--port", str(port), "--workers", "2"],
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        pids, deadline = set(), time.time() + 90
        while len(pids) < 2 and time.time() < deadline:
            try:
                pids.add(_get(port)[1]["worker"])
            except OSError:
                time.sleep(0.2)
        assert len(pids) == 2, "two workers answer on one port"
        victim = min(pids)
        os.kill(victim, signal.SIGKILL)
        time.sleep(0.2)
        seen, t0 = set(), time.time()
        while time.time() - t0 < 10:
            status, body = _get(port)                        # the remaining worker answers every request meanwhile
            assert status == 200
            seen.add(body["worker"])
            if seen - pids:
                break
        assert seen - pids and victim not in seen, "a new worker replaced the killed one"
        assert time.time() - t0 < 3, "replaced within about two seconds on the demo database"
    finally:
        proc.send_signal(signal.SIGTERM)
        err = proc.communicate(timeout=30)[1].decode("utf-8", "replace")
    assert proc.returncode == 0, err[-500:]


def _at_once(*calls):
    """Run the calls at the same moment, each in its own thread; their results in order."""
    gate = threading.Barrier(len(calls))

    def go(f):
        gate.wait()
        return f()
    with ThreadPoolExecutor(len(calls)) as pool:
        return [x.result() for x in [pool.submit(go, f) for f in calls]]


def test_two_clicks_at_once_never_end_in_an_error(app_db, student, teacher):
    """Both requests read «not saved» and the second INSERT hit the primary key: a 500 (found by the load tool in CI)."""
    news = student.get("/api/news").json["items"][0]["id"]
    tools = teacher.get("/api/tools").json
    course, tool = tools["courses"][0]["id"], tools["tools"][0]["key"]
    for path, who, body in ((f"/api/news/{news}/save", student, {}), (f"/api/courses/{course}/tools", teacher, {"tool_key": tool})):
        for _ in range(40):
            got = _at_once(*[lambda who=who, path=path, body=body: who.post(path, body).status] * 2)
            assert got == [200, 200], (path, got)


def test_two_people_never_both_take_the_last_place(app_db):
    c = store.connect()
    try:
        names = [r["username"] for r in c.execute("SELECT username FROM users WHERE role='student' ORDER BY id LIMIT 4")]
        people = [app_db.client() for _ in names]
        for p, name in zip(people, names, strict=True):
            assert p.post("/api/auth/demo", {"role": "student", "user": name}).status == 200
        n = c.execute("INSERT INTO news(kind,title,summary,body,audience,published_at,event_start,event_end,capacity,registration,status,author_id) "
                      "SELECT kind,'Bir yer',summary,body,'all',published_at,'2099-01-01T10:00:00','2099-01-01T11:00:00',1,1,'published',author_id "
                      "FROM news LIMIT 1").lastrowid
        c.commit()
        for _ in range(25):
            got = _at_once(*[lambda p=p: p.post(f"/api/news/{n}/rsvp").status for p in people])
            assert sorted(got) == [200, 409, 409, 409], got
            c.execute("DELETE FROM news_rsvp WHERE news_id=?", (n,))
            c.commit()
    finally:
        c.close()


@pytest.mark.slow
def test_the_load_tool_runs(capsys):
    # Task 42: --fail-on-errors also fails on a 4xx here; the script once saved a teachers-only news item (404)
    assert loadtest.main(["--scenario", "mixed", "--users", "8", "--seconds", "2", "--dataset", "demo", "--clients", "2", "--fail-on-errors"]) == 0
    out = capsys.readouterr().out
    assert '"5xx": 0' in out and '"4xx": 0' in out and '"errors_by_route": {}' in out


def test_the_load_tool_saves_only_news_a_student_may_open(app_db, student, monkeypatch):
    """Task 42: the script once saved the teachers-only news item; the server answered 404, the 4xx of the mixed test.
    Two seconds of load seldom pick that one item, so the selection itself is checked."""
    monkeypatch.setattr(loadtest, "SESSIONS", 1)
    news = loadtest.sessions(app_db.port, store.DATA)[1]
    c = store.connect()
    try:
        hidden = [r["id"] for r in c.execute("SELECT id FROM news WHERE status='published' AND audience='teachers'")]
    finally:
        c.close()
    assert hidden and news and not set(hidden) & set(news), (hidden, news)
    assert {n: student.get(f"/api/news/{n}").status for n in news} == dict.fromkeys(news, 200)


ONE = dict.fromkeys("swt", ["zeka_sid=x"])        # every session pool of the read mix: one fake session


def test_the_load_tool_reopens_a_keep_alive_connection_the_server_closed():
    """Task 42: the server closes a keep-alive connection idle for 30 s; a browser sends the next request again on a new
    one, and so does the tool, without counting an error. This server closes every connection after one answer."""
    import http.server

    class OneAnswer(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")
            self.close_connection = True         # no "Connection: close": the client believes it may reuse the connection

        def log_message(self, *_a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), OneAnswer)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        out = loadtest.client((srv.server_address[1], 2, 0.5, loadtest.READ, ONE, [1], 0, 0))
    finally:
        srv.shutdown()
        srv.server_close()
    assert len(out) > 10 and {r[1] for r in out} == {200}, {r[1] for r in out}
    assert sum(1 for r in out if r[3]) == len(out) - 2, "every request after a user's first went again on a new connection"


def test_a_closed_keep_alive_connection_on_windows_is_reopened_too(monkeypatch):
    """Windows reports the send on a connection the server closed as ConnectionAbortedError (WinError 10053), not as a
    reset or a broken pipe (CI, windows-latest)."""
    def call(conn, method, path, body, headers):
        if getattr(conn, "answered", False):
            raise ConnectionAbortedError(10053, "An established connection was aborted by the software in your host machine")
        conn.answered = True
        return 200
    monkeypatch.setattr(loadtest, "call", call)
    out = loadtest.client((1, 1, 0.2, loadtest.READ, ONE, [1], 0, 0))
    assert len(out) > 2 and {r[1] for r in out} == {200} and all(r[3] for r in out[1:])


def test_the_load_tool_counts_a_request_never_answered_and_does_not_send_it_again(monkeypatch):
    """Task 42: only a reused connection closed before any answer is sent again, as a browser does. A request the server
    did not answer within the client's timeout is a connection error, sent once (POST /api/news/{id}/save toggles).
    This server holds every connection's second request past the timeout."""
    import http.server
    received = [0]

    class SecondHangs(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        served = 0                               # per connection: one handler object serves a keep-alive connection

        def do_GET(self):
            received[0] += 1
            self.served += 1
            if self.served == 2:
                time.sleep(1.5)
            try:
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")
            except OSError:                      # the client gave up and closed the connection
                pass

        def log_message(self, *_a):
            pass

    monkeypatch.setattr(loadtest, "TIMEOUT", 0.5)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SecondHangs)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        out = loadtest.client((srv.server_address[1], 1, 1.2, loadtest.READ, ONE, [1], 0, 0))
    finally:
        srv.shutdown()
        srv.server_close()
    assert [r[1] for r in out][:2] == [200, 0] and not any(r[3] for r in out), out
    assert received[0] == len(out), "a request that timed out was sent again"


def test_a_slow_request_body_never_holds_a_handler_slot(app_db, monkeypatch):
    monkeypatch.setattr(web, "QUEUE_WAIT", 1.0)
    token = re.search(r"zeka_sid=([^;]+)", app_db.client().post("/api/auth/demo", {"role": "student"}).headers["Set-Cookie"]).group(1)
    stalled = []
    for _ in range(web.HANDLERS + 1):           # more half-sent uploads than there are slots
        s = socket.create_connection(("127.0.0.1", app_db.port))
        s.sendall(b"PUT /api/me/prefs HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
                  b"Cookie: zeka_sid=" + token.encode() + b"\r\nContent-Length: 50\r\n\r\n{")
        stalled.append(s)
    try:
        time.sleep(0.3)
        assert web.GATE._value == web.HANDLERS
        t = time.perf_counter()
        assert app_db.client("student").get("/api/student/home").status == 200
        assert time.perf_counter() - t < 0.9
    finally:
        for s in stalled:
            s.close()


def test_drain_waits_until_every_started_answer_is_written(app_db):
    from zeka.legacy import api

    started = threading.Event()

    def slow(req):
        started.set()
        time.sleep(0.5)
        return {"ok": True}

    slow.demo_only, slow.slow = False, False
    api.R.add("GET", "/api/test-drain", slow, None, False)
    try:
        with ThreadPoolExecutor(1) as pool:
            fut = pool.submit(app_db.client().get, "/api/test-drain")
            assert started.wait(5)
            t = time.perf_counter()
            assert web.drain(timeout=5)
            assert time.perf_counter() - t >= 0.3
            assert fut.result(timeout=5).status == 200
    finally:
        web._STOPPING[0] = False
        api.R.routes.pop()


def test_the_pdf_preview_runs_under_the_slow_slots():
    from zeka.legacy import api
    assert api.R.match("GET", "/api/files/1/preview")[0].slow


def test_a_pdf_material_upload_runs_under_the_slow_slots_and_leaves_reads_fast(teacher, student, monkeypatch):
    """SEC-T-2: a PDF's extraction may take its 15 s limit; two uploads at once must not fill the normal slots."""
    import base64

    from zeka.legacy import pdftext
    monkeypatch.setattr(pdftext, "material_pages", lambda raw, timeout=15: time.sleep(1.5) or (None, "unreadable"))
    cid = teacher.get("/api/courses").json[0]["id"]
    body = {"filename": "uzun.pdf", "content_b64": base64.b64encode(b"%PDF-1.4 x").decode()}
    with ThreadPoolExecutor(2) as pool:
        pending = [pool.submit(teacher.post, f"/api/courses/{cid}/materials", body) for _ in range(web.HANDLERS)]
        time.sleep(0.3)
        assert web.GATE._value == web.HANDLERS
        t = time.perf_counter()
        assert student.get("/api/courses").status == 200
        assert time.perf_counter() - t < 0.5 and all(not f.done() for f in pending)
        assert all(f.result().status == 400 for f in pending)


def test_tutor_answers_waiting_on_the_llm_leave_reads_and_writes_fast(teacher, student, monkeypatch):
    from tests.aifake import close_ai, open_ai
    from zeka.legacy import r_learning, tutor
    from zeka.modules.ai import service as ai
    from zeka.modules.identity import privacy
    cid = teacher.get("/api/courses").json[0]["id"]
    monkeypatch.setattr(ai, "config", lambda: {"enabled": True, "local": False, "provider": "openai", "model": "fake", "api_key": "x",
                                               "base_url": "https://x", "vendor": "Nümunə AI MMC", "country": "Almaniya"})     # named: review F2
    open_ai()                                    # the administrator's switch and budget (Task 51)
    # Task 40: the external AI needs a consent to the version the page showed (Checkpoint F, SF-F9)
    assert teacher.post("/api/consent", {"ai": True, "external": True, "versions": {"external_ai": privacy.version("external_ai")}}).status == 200
    hit = {"id": 1, "score": 5.0, "coverage": 1.0, "heading": "Om qanunu", "material": "Mühazirə", "text": "Om qanunu"}
    monkeypatch.setattr(r_learning, "search_chunks", lambda course_id, q: [dict(hit)])
    monkeypatch.setattr(tutor, "llm_tutor", lambda *a, **k: time.sleep(1.5) or {"text": "ok", "cites": [], "meta": {"mode": "explain"}})
    with ThreadPoolExecutor(4) as pool:
        pending = [pool.submit(teacher.post, f"/api/tutor/{cid}/ask", {"message": "Om qanunu nədir?"}) for _ in range(4)]
        time.sleep(0.3)
        assert web.SLOW._value == 0 and web.GATE._value == web.HANDLERS
        lat = []
        for i in range(15):
            t = time.perf_counter()
            assert student.put("/api/me/prefs", {"theme": "dark" if i % 2 else "light"}).status == 200
            assert student.get("/api/student/home").status == 200
            lat.append(time.perf_counter() - t)
        assert all(not f.done() for f in pending)
        assert sorted(lat)[int(0.95 * len(lat))] <= 0.5
        assert all(f.result().status == 200 for f in pending)
    close_ai()


@pytest.mark.slow
@pytest.mark.skipif(not hasattr(os, "fork"), reason="--workers needs fork")
def test_the_supervisor_gives_up_when_workers_cannot_start():
    code = ("import sys, types\nsys.path.insert(0, 'backend')\nimport run\n"
            "def boom(args, log):\n    raise RuntimeError('cannot bind the port')\n"
            "run.worker = boom\nrun.supervise(types.SimpleNamespace(workers=1), lambda m: None)\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith("ZEKA_")}
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**env, "PYTHONIOENCODING": "utf-8"},
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 1 and "cannot bind the port" in r.stderr and "başlaya bilmir" in r.stderr, r.stderr[-600:]
