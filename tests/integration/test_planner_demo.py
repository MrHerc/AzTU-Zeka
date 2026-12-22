"""Task 54, batch B5 (D-01, STA-43): what a fresh demo holds of the student planner, and that a fresh prod database holds
none of it while the routes work with a password sign-in and the assistant answers offline."""
import secrets

from tests.aifake import FakeLLM, configure
from zeka.core import config, ledger
from zeka.legacy import store
from zeka.modules.identity import domain as identity_domain
from zeka.modules.planner import domain, warnings

from .classfix import q, run, student, uid

API = "/api/planner"
TABLES = ("planner_blocks", "planner_skips", "planner_warnings", "planner_prefs")
PASSWORD = "dəniz kənarında gəzinti 2026"


def items(week: dict, kind: str) -> list[dict]:
    return [x for d in week["days"] for x in d["items"] if x["type"] == kind]


def test_a_fresh_demo_shows_each_flow_and_tells_nobody(app_db):
    assert not q("SELECT 1 FROM notifications WHERE kind IN ('risk','digest')") and not q("SELECT 1 FROM push_outbox")
    assert not q("SELECT 1 FROM outbox") and not q("SELECT 1 FROM planner_warnings WHERE notify_at IS NOT NULL")
    aysel = student(app_db, "aysel")
    blocks = q("SELECT * FROM planner_blocks ORDER BY id")
    assert len(blocks) == 2 and {b["student_id"] for b in blocks} == {uid("aysel")}
    week = aysel.get(f"{API}/week").json
    seen = items(week, "block") + items(aysel.get(f"{API}/week?offset=1").json, "block")
    assert len(seen) == 2 and not any(b["clash"] or b["done"] for b in seen) and all(b["title"] for b in seen)
    cards = {name: student(app_db, name).get(f"{API}/warnings").json["items"] for name in ("aysel", "s030", "s109", "fidan")}
    assert [(x["kind"], x["level"]) for x in cards["aysel"]] == [("work", "watch")]
    assert ("attendance", "watch") in [(x["kind"], x["level"]) for x in cards["s030"]]
    assert ("attendance", "out") in [(x["kind"], x["level"]) for x in cards["s109"]]
    assert student(app_db, "fidan").get(f"{API}/week").json["steps"], "the plan's steps"
    assert not q("SELECT 1 FROM planner_warnings WHERE level<>'ok' AND kind='attendance' AND notified_level IS NOT level")


def test_the_first_runs_of_the_jobs_tell_the_demo_nothing_new(app_db):
    c = store.connect()
    try:
        assert warnings.run(c) == "courses 0/0 · rows 0 · notices 0"        # the pointer stands at the ledger's head
        before = q("SELECT student_id, course_id, kind, level, facts FROM planner_warnings ORDER BY 1, 2, 3")
        warnings.sweep(c)
    finally:
        c.close()
    assert q("SELECT student_id, course_id, kind, level, facts FROM planner_warnings ORDER BY 1, 2, 3") == before
    assert not q("SELECT 1 FROM planner_warnings WHERE notify_at IS NOT NULL")


def test_a_fresh_prod_database_has_no_planner_row_and_the_routes_work(app_db, monkeypatch, tmp_path):
    key = tmp_path / "ledger.key"
    key.write_text(f"p1:{secrets.token_hex(32)}\n")
    key.chmod(0o600)
    monkeypatch.setattr(config, "MODE", "prod")
    monkeypatch.setenv(ledger.ENV, str(key))
    monkeypatch.setattr(identity_domain, "N", 2 ** 4)                        # scrypt's cost, same code path
    fake = FakeLLM()
    configure(monkeypatch, fake, local=True)                                 # a model is there: only the tenant's switch is off
    store.drain()
    for suffix in (".db", ".db-wal", ".db-shm"):
        store.DB_PATH.with_suffix(suffix).unlink(missing_ok=True)
    try:
        store.init()
        assert {t: q(f'SELECT COUNT(*) n FROM "{t}"')[0]["n"] for t in TABLES} == dict.fromkeys(TABLES, 0)  # nosec B608 - constant names
        run("INSERT INTO users(username,full_name,role,title,color,status,password_hash,must_change) "
            "VALUES('p.telebe','Prod Tələbə','student','','#333','active',?,0)", (identity_domain.hash_password(PASSWORD),))
        s = app_db.client()
        assert s.get(f"{API}/week").status == 401
        r = s.post("/api/auth/login", {"login": "p.telebe", "password": PASSWORD})
        assert r.status == 200, r.text
        week = s.get(f"{API}/week")
        assert week.status == 200 and len(week.json["days"]) == 7 and "DEMO" not in week.text
        for path in ("today", "deadlines", "warnings", "prefs"):
            assert s.get(f"{API}/{path}").status == 200, path
        assert s.put(f"{API}/prefs", {"digest": True, "mute": ["score"]}).json["mute"] == ["score"]
        assert s.post("/api/consent", {"ai": True}).status == 200
        a = s.post(f"{API}/ask", {"question": "Bu gün nə etməliyəm?"})
        assert a.status == 200 and fake.requests == [], "tenant.planner.model is off"
        c = store.connect()
        try:
            assert warnings.settings(c) == {"notices": True, "model": False}
        finally:
            c.close()
    finally:
        fake.close()
        store.drain()
        monkeypatch.delenv(ledger.ENV)
        ledger.load(store.DATA, False)


def test_the_retention_document_says_what_the_code_does():
    doc = (store.ROOT / "docs" / "privacy" / "data-inventory.md").read_text(encoding="utf-8")
    rows = {ln.split("`")[1]: ln for ln in doc.splitlines() if ln.startswith("| `planner_")}
    assert f"{domain.BLOCK_DAYS} gün" in rows["planner_blocks.student_id"] and f"{domain.SKIP_DAYS} gün" in rows["planner_skips.student_id"]
    assert f"{domain.OK_DAYS} gün" in rows["planner_warnings.student_id"] and len(rows) == 4
    assert {t.split(".")[0] for t in rows} == set(TABLES)
