"""Run modes (tasks/todo.md, Task 5): demo routes do not exist in prod, prod never seeds people nor deletes data."""
import json
import os
import secrets
import subprocess
import time
import sys
from pathlib import Path

import pytest

import manage
from zeka.core import config, ledger, migrate, security
from zeka.legacy import store

ROOT = Path(__file__).resolve().parents[2]
DEMO_ONLY = [("POST", "/api/auth/demo"), ("GET", "/demo/login"), ("GET", "/api/demo/storyline"), ("POST", "/api/admin/reset")]


@pytest.fixture
def prod(monkeypatch, tmp_path):
    """Prod mode with the grade ledger's key it needs (Task 49): outside the data directory, the owner's only."""
    monkeypatch.setattr(config, "MODE", "prod")
    key = tmp_path / "ledger.key"
    key.write_text(f"p1:{secrets.token_hex(32)}\n")
    key.chmod(0o600)
    monkeypatch.setenv(ledger.ENV, str(key))
    yield
    monkeypatch.delenv(ledger.ENV)
    ledger.load(store.DATA, False)


@pytest.mark.parametrize("method, path", DEMO_ONLY)
def test_demo_routes_do_not_exist_in_prod(anon, prod, method, path):
    r = anon.request(method, path, {} if method == "POST" else None)
    assert r.status == 404, (path, r.status)


@pytest.mark.parametrize("method, path", DEMO_ONLY)
def test_demo_routes_exist_in_demo(anon, method, path):
    assert anon.request(method, path, {} if method == "POST" else None).status != 404


def test_bootstrap_reports_the_mode(anon, prod):
    assert anon.get("/api/bootstrap").json["app"]["mode"] == "prod"


def test_empty_prod_database_has_the_catalogue_and_no_people(prod):
    store.drain()                               # the requests before this test left kept connections: Windows removes no open file
    store.DB_PATH.unlink(missing_ok=True)
    for p in (store.DB_PATH.with_suffix(".db-wal"), store.DB_PATH.with_suffix(".db-shm")):
        p.unlink(missing_ok=True)
    store.init()
    c = store.connect()
    try:
        assert store.row(c, "SELECT COUNT(*) n FROM users")["n"] == 0
        assert store.setting(c, "university")["short"] == "AzTU"
        assert store.row(c, "SELECT COUNT(*) n FROM request_types")["n"] == 14
        assert store.row(c, "SELECT COUNT(*) n FROM courses")["n"] == 0
        for t in ("assignments", "submissions", "submission_versions", "class_posts", "submission_flags",     # Task 50 (SA-60)
                  "syllabus_versions", "content_docs", "content_versions", "materials"):                           # Task 53 (SA-C45)
            assert store.row(c, f'SELECT COUNT(*) n FROM "{t}"')["n"] == 0, t  # nosec B608
    finally:
        c.close()
    assert manage.main(["create-admin", "--username", "it.admin", "--name", "İT Mərkəzi Admin"]) == 0
    assert manage.main(["create-admin", "--username", "it.admin", "--name", "Again"]) == 2
    c = store.connect()
    try:
        assert [(u["username"], u["role"], u["synthetic"]) for u in store.rows(c, "SELECT * FROM users")] == [("it.admin", "admin", 0)]
    finally:
        c.close()
    store.init(reset=False)                    # a restart keeps the account and seeds nothing


def test_prod_never_deletes_the_database(prod):
    with pytest.raises(migrate.MigrationError, match="never deletes"):
        store.init(reset=True)


def test_create_admin_is_refused_in_demo(capsys):
    assert manage.main(["create-admin", "--username", "x.admin", "--name", "Someone"]) == 2
    assert "ZEKA_MODE=prod" in capsys.readouterr().err


def _run(env, *args):
    # Windows: without the real SYSTEMROOT OpenSSL 3.5 (Python 3.14) finds no source of random numbers and TLS fails
    base = {"PATH": "/usr/bin:/bin", "PYTHONIOENCODING": "utf-8", "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
    p = subprocess.run([sys.executable, str(ROOT / "backend" / "run.py"), *args], env={**base, **env}, capture_output=True, timeout=120)
    return p.returncode, p.stderr.decode("utf-8", "replace")


@pytest.mark.slow
@pytest.mark.parametrize("env, args, needle", [
    ({}, ("--host", "0.0.0.0"), "demo rejimi şəbəkəyə açılmır"),
    ({"ZEKA_MODE": "prod", "PUBLIC_URL": "https://zeka.example.az"}, (), "ZEKA_PROXY_HOPS=0"),
    ({"ZEKA_MODE": "prod"}, ("--reset",), "--reset qadağandır"),
    ({"ZEKA_MODE": "prod", "ZEKA_PROXY_HOPS": "1"}, ("--host", "0.0.0.0"), "PUBLIC_URL təyin edin"),
    ({"ZEKA_MODE": "staging"}, (), "yalnız demo və ya prod"),
])
def test_unsafe_start_up_is_refused(env, args, needle):
    code, err = _run(env, *args)
    assert code == 2 and needle in err, err[-400:]


def test_the_access_log_is_one_json_object_per_request_and_a_path_cannot_forge_a_line(anon, monkeypatch, capsys):
    monkeypatch.setattr(security.CFG, "access_log", True)
    capsys.readouterr()
    anon.get('/api/no-such%0a{"ip":%20"6.6.6.6",%20"status":%20200}?k=secret-key')
    out = ""
    for _ in range(200):                     # the server thread writes the line after the response has been sent
        out += capsys.readouterr().out
        if "/api/no-such" in out:
            break
        time.sleep(0.01)
    lines = [ln for ln in out.splitlines() if ln.strip()]
    entries = [json.loads(ln) for ln in lines]
    forged = [e for e in entries if e["path"].startswith("/api/no-such")]
    assert len(forged) == 1 and forged[0]["status"] == 404 and forged[0]["ip"] == "127.0.0.1"
    assert "\n" in forged[0]["path"] and "secret-key" not in "".join(lines)        # no query string in the log
    assert {"time", "method", "ms", "worker"} <= set(forged[0])


@pytest.mark.slow
@pytest.mark.parametrize("problem", ["none", "short", "inside", "demo", "open"])
def test_prod_never_starts_without_a_usable_grade_ledger_key(tmp_path, problem):
    """Task 49 (I-01, SA-08, SA-34): the key is set, outside ZEKA_DATA, readable by its owner only, 32 random bytes or more,
    and never a demo key; otherwise the server does not start and says why (never the key itself)."""
    import os
    import secrets
    data = tmp_path / "data"
    data.mkdir()
    key = (data if problem == "inside" else tmp_path) / "ledger.key"
    value = secrets.token_hex(16 if problem == "short" else 32)
    key.write_text(("# zeka demo integrity key: never valid in prod\n" if problem == "demo" else "") + f"k1:{value}\n")
    key.chmod(0o644 if problem == "open" else 0o600)
    env = {"ZEKA_MODE": "prod", "ZEKA_DATA": str(data), **({} if problem == "none" else {"ZEKA_INTEGRITY_KEY_FILE": str(key)})}
    if problem == "open" and os.name != "posix":
        pytest.skip("file modes")
    code, err = _run(env, "--port", "0")
    assert code != 0 and "Qiymət dəftərinin açarı" in err and value not in err, err[-400:]
    assert not (data / "campus.db").exists(), "refused before the database is touched"
