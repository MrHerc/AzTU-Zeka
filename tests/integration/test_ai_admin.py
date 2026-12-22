"""The administrator's AI page (Task 51, T-04; SA-T02, SA-T06, SA-T43): the provider as the operator set it, never its
key or address (the host only); the settings, saved checked and audited with the old and the new value; whether a
model is in use now and why not; this month's use per provider and course, no person; «Bağlantını yoxla» through the
adapter, limited and counted, a failure named by its kind only."""
import json

import pytest

from tests.aifake import FakeLLM, close_ai, configure, open_ai
from zeka.core import config
from zeka.legacy import store
from zeka.modules.ai import provider
from zeka.modules.ai import service as ai

KEY = "sirr-açar-Q7W2"


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


@pytest.fixture
def fake(monkeypatch):
    f = FakeLLM()
    configure(monkeypatch, f, local=False, key=KEY)
    yield f
    f.close()
    close_ai()


def test_the_page_never_shows_the_key_the_address_or_a_person(admin, fake):
    open_ai()
    student = admin.__class__(admin.base)
    assert student.login("student")
    cid = student.get("/api/courses").json[0]["id"]
    assert student.post("/api/consent", {"ai": True}).status == 200
    assert student.post(f"/api/tutor/{cid}/ask", {"message": "Om qanunu nədir?", "mode": "explain"}).status == 200
    r = admin.get("/api/admin/ai")
    assert r.status == 200
    text = r.text
    for secret in (KEY, fake.url, "/v1", "http://", "https://", "api_key", "base_url"):
        assert secret not in text, secret
    d = r.json
    assert d["provider"]["host"] == "127.0.0.1" and d["provider"]["model"] == "fake-model" and d["provider"]["name"] == "openai"
    assert not d["provider"]["local"] and d["provider"]["operator_open"]
    assert d["effective"] is True and d["reason"] is None
    assert d["usage"]["questions"]["tutor"] >= 1 and "user_id" not in text and student.user["full_name"] not in text
    assert {"course_id", "code", "questions", "calls", "tokens", "cost"} <= set(d["usage"]["courses"][0])
    st = admin.get("/api/admin/status").json
    assert st["llm"]["host"] == "127.0.0.1" and "base_url" not in st["llm"] and KEY not in json.dumps(st)


@pytest.mark.parametrize("role", ["student", "teacher", "office", "leader"])
def test_only_the_administrator_reads_and_changes_it(app_db, role):
    who = app_db.client(role)
    assert who.get("/api/admin/ai").status == 403
    assert who.put("/api/admin/ai", {"course_daily": 40}).status == 403
    assert who.post("/api/admin/test-llm", {}).status == 403


def test_a_change_is_checked_and_audited_with_the_old_and_the_new_value(admin, fake):
    before = admin.get("/api/admin/ai").json["settings"]
    assert before["llm_enabled"] is False and before["monthly_budget"] == 0 and before["course_daily"] == 30
    r = admin.put("/api/admin/ai", {"course_daily": 40, "teacher_daily": 50})
    assert r.status == 200 and r.json["settings"]["course_daily"] == 40 and r.json["reason"] == "switch"
    entry = q("SELECT detail FROM audit WHERE action='ai_settings' ORDER BY id DESC LIMIT 1")[0]["detail"]
    assert json.loads(entry) == {"course_daily": [30, 40], "teacher_daily": [100, 50]}
    n = q("SELECT COUNT(*) n FROM audit WHERE action='ai_settings'")[0]["n"]
    for bad in ({"course_daily": 4}, {"course_daily": "40"}, {"max_tokens": 5000}, {"monthly_budget": -1}, {"llm_enabled": "yes"},
                {"price_in": 1e9}, {"daily_share": 0}):
        r = admin.put("/api/admin/ai", bad)
        assert r.status == 400, (bad, r.text)
        assert admin.put("/api/admin/ai", bad, lang="en").json["error"] != r.json["error"], bad
        assert next(iter(bad)) not in r.json["error"], "WALK-T10: the field as the screen names it, never its key"
    assert "Bir fənn üzrə tələbənin gündəlik sualı" in admin.put("/api/admin/ai", {"course_daily": 4}).json["error"]
    # SA-T04 a: an external provider with no price would never fill the budget
    r = admin.put("/api/admin/ai", {"llm_enabled": True, "monthly_budget": 20.0})
    assert r.status == 400 and "qiymət" in r.json["error"]
    assert q("SELECT COUNT(*) n FROM audit WHERE action='ai_settings'")[0]["n"] == n, "a refused change is not saved"
    r = admin.put("/api/admin/ai", {"llm_enabled": True, "monthly_budget": 20.0, "price_in": 2.5, "price_out": 10})
    assert r.status == 200 and r.json["effective"] is True
    assert admin.put("/api/admin/ai", {}).status == 200
    assert q("SELECT COUNT(*) n FROM audit WHERE action='ai_settings'")[0]["n"] == n + 1, "nothing changed: nothing audited"


def test_the_switch_without_the_operator_s_says_why_it_is_not_in_use(app_db, fake, monkeypatch):
    """SA-T06: in prod without ZEKA_EXTERNAL_LLM the administrator's switch alone opens nothing, and the page says so."""
    open_ai()
    monkeypatch.setattr(config, "MODE", "prod")
    monkeypatch.delenv("ZEKA_EXTERNAL_LLM", raising=False)
    c = store.connect()
    try:
        v = ai.admin_view(c)
    finally:
        c.close()
    assert v["settings"]["llm_enabled"] and v["effective"] is False and v["reason"] == "operator_off" and v["reason_text"]


def test_the_connection_test_goes_through_the_adapter_is_limited_and_names_the_kind_only(admin, fake, rate_limits):
    fake.reply.update(status=500, text=f"upstream said {KEY} at {fake.url}")
    r = admin.post("/api/admin/test-llm", {})
    assert r.status == 200 and r.json["ok"] is False and KEY not in r.text and fake.url not in r.text and r.json["message"].endswith("xidmət xəta qaytardı")   # the kind, in words (LANG-T3)
    assert len(fake.requests) == 1 and "user" not in fake.requests[0]["body"]
    fake.reply.update(status=200, text="Hazıram")
    r = admin.post("/api/admin/test-llm", {})
    assert r.json["ok"] is True and "Hazıram" in r.json["message"]
    day = store.now().date().isoformat()
    row = q("SELECT SUM(questions) n FROM ai_usage WHERE day=? AND user_id=? AND channel='test' AND provider<>''", (day, admin.user["id"]))[0]
    assert row["n"] == 2, "every test call is counted"
    codes = [admin.post("/api/admin/test-llm", {}).status for _ in range(4)]
    assert codes == [200, 200, 200, 429], codes
    assert len(fake.requests) == 5


def test_a_local_model_on_a_public_address_is_never_called_and_the_administrators_hear_once(app_db, monkeypatch):
    """SA-T02: ZEKA_LLM_LOCAL=1 is checked, not believed: a public address closes the model; ops.check says so once a day."""
    from zeka.legacy import periodic
    f = FakeLLM()
    try:
        configure(monkeypatch, f, local=True)
        monkeypatch.setattr(provider, "resolve", lambda host, port: ["8.8.8.8"])
        provider._LOCAL_CACHE.clear()
        open_ai()
        t = app_db.client("teacher")
        cid = t.get("/api/courses").json[0]["id"]
        r = t.post(f"/api/tutor/{cid}/ask", {"message": "Paralel birləşmədə ekvivalent müqavimət necə tapılır?", "mode": "explain"})
        assert r.status == 200 and r.json["answer"]["meta"].get("engine") != "llm" and f.requests == []
        assert app_db.client("admin").get("/api/admin/ai").json["reason"] == "local_address"
        before = q("SELECT COUNT(*) n FROM notifications WHERE kind='ops'")[0]["n"]
        c = store.connect()
        try:
            assert "ai_local" in periodic.ops_check(c)
            periodic.ops_check(c)
            c.commit()
        finally:
            c.close()
        admins = q("SELECT COUNT(*) n FROM users WHERE role='admin' AND status='active'")[0]["n"]
        new = q("SELECT title FROM notifications WHERE kind='ops' ORDER BY id")[before:]
        assert len([n for n in new if "ZEKA_LLM_LOCAL" in n["title"]]) == admins, new
    finally:
        f.close()
        close_ai()


def test_prod_audits_the_ai_mode_it_starts_in_once_per_change(app_db, monkeypatch):
    f = FakeLLM()
    try:
        configure(monkeypatch, f, local=True)
        monkeypatch.setattr(config, "MODE", "prod")
        c = store.connect()
        try:
            ai.audit_mode(c)
            ai.audit_mode(c)
            c.commit()
            rows = store.rows(c, "SELECT detail FROM audit WHERE action='ai_mode'")
        finally:
            c.close()
        assert [r["detail"] for r in rows][-1:] == ["local:openai:127.0.0.1"] and len(rows) == 1
    finally:
        f.close()


def test_a_failed_connection_test_names_its_kind_in_the_page_s_language(admin, fake, monkeypatch):
    """LANG-T3: the kind only (SA-T06), in words of each language, never the adapter's English code."""
    def broken(*a, **k):
        def chat(*a, **k):
            raise provider.ProviderError("timeout")
        return chat
    monkeypatch.setattr(ai, "sender", broken)
    said = {lang: admin.post("/api/admin/test-llm", {}, lang=lang).json["message"] for lang in ("az", "en", "ru")}
    assert said["az"] == "Bağlantı alınmadı: vaxt bitdi", said
    assert all("timeout" not in m for m in said.values()) and len(set(said.values())) == 3, said
    assert "vaxt bitdi" not in said["en"] + said["ru"], said


def test_the_teacher_s_tutor_tab_shows_the_limits_the_administrator_set(admin, teacher, student, fake):
    """WALK-T11: the guardrail line reads the course's and the day's limits, never a fixed 50; a student is not told."""
    assert admin.put("/api/admin/ai", {"course_daily": 40}).status == 200
    assert teacher.get("/api/courses/1").json["tutor_limits"] == {"course": 40, "day": 50}
    assert "tutor_limits" not in student.get("/api/courses/1").json
