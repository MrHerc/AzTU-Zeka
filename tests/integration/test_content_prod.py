"""The teaching documents in prod (Task 53, C-43; SA-C45, SA-C31): password sessions only and no demo route. The teacher
drafts a lab work from the material, writes what only they can, confirms and submits; the department head returns it with a
note and then approves the correction with the meeting's protocol; the teacher publishes, sets the assignment, takes the
questions; the enrolled student reads and prints; no answer says «DEMO». A model is configured, but nothing opens it
(ZEKA_EXTERNAL_LLM is off at launch): the provider raises if anything calls it. The empty prod database (no document, no
syllabus) is ``test_modes.py``'s."""
import json
import types
from datetime import timedelta
from pathlib import Path

import pytest

from tests.integration.contentfix import material, publish_syllabus, q, run
from zeka.core import config, security
from zeka.legacy import store
from zeka.modules.ai import provider
from zeka.modules.comms import domain as comms
from zeka.modules.identity import domain
from zeka.modules.identity import service as identity
from zeka.modules.journal import service as journal

API = "/api/teaching-docs"
PASSWORD = "dəniz kənarında gəzinti 2026"
HOSTILE = {"Sec-Fetch-Site": "cross-site"}
NOW = 1_900_200_005.0             # the identity service's clock: each staff member's authenticator code is computed for it
TEXT = """## Nəzəri məlumat

Om qanunu dövrədə cərəyan şiddəti ilə gərginlik arasındakı asılılığı müəyyən edir: cərəyan şiddəti gərginliklə düz,
müqavimətlə tərs mütənasibdir. Gərginlik voltla, cərəyan amperlə, müqavimət omla ölçülür.

## İşin gedişi

1. Dövrəni sxem üzrə yığın.
2. Gərginliyi dəyişərək cərəyanı ölçün.
"""


@pytest.fixture(scope="module")
def prod(app_db):
    """The staff and the student get passwords, then the server runs as prod; staff enrol their second factor at sign-in."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(domain, "N", 2 ** 4)                  # scrypt's cost, same code path
        mp.setattr(identity, "time", types.SimpleNamespace(time=lambda: NOW))
        admin = app_db.client("admin")                   # the course is the administrator's, made before the switch
        term = q("SELECT id FROM academic_terms WHERE active=1")[0]["id"]
        dep = q("SELECT department_id FROM users WHERE username='kafedra'")[0]["department_id"]
        ids = {u["username"]: u["id"] for u in q("SELECT id, username FROM users WHERE username IN ('rauf','kafedra','aysel')")}
        run("UPDATE users SET password_hash=?, must_change=0, failed_count=0, locked_until=NULL, totp_secret=NULL, totp_last=NULL, "
            "totp_enabled_at=NULL WHERE username IN ('rauf','kafedra','aysel')", (domain.hash_password(PASSWORD),))
        cid = admin.post("/api/directory/courses", {"code": "PD-153", "name": "Prod sınağı", "credits": 5, "term_id": term,
                                                    "teacher_id": ids["rauf"], "department_id": dep}).json["id"]
        run("INSERT INTO enrollments(user_id, course_id) VALUES(?,?)", (ids["aysel"], cid))
        publish_syllabus(cid)
        material(cid, "Om qanunu", TEXT, ids["rauf"])

        def closed(*a, **kw):
            raise AssertionError("a model was called in prod with the external AI off")
        for k, v in {"PROVIDER": "openai", "BASE_URL": "https://llm.example.az/v1", "API_KEY": "none", "MODEL": "test"}.items():
            mp.setenv(f"AZTU_LLM_{k}", v)
        mp.delenv("ZEKA_EXTERNAL_LLM", raising=False)
        mp.delenv("ZEKA_LLM_LOCAL", raising=False)
        mp.setattr(provider, "chat", closed)
        mp.setattr(provider, "_send", closed)
        mp.setattr(config, "MODE", "prod")
        actors = {}
        for key, name in (("teacher", "rauf"), ("head", "kafedra"), ("student", "aysel")):
            client = app_db.client()
            r = client.post("/api/auth/login", {"login": name, "password": PASSWORD})
            assert r.status == 200, (name, r.text)
            if r.json["user"].get("scope") == "mfa_enroll":
                secret = client.post("/api/auth/mfa/enroll").json["secret"]
                code = domain.hotp(domain.totp_key(secret), int(NOW) // 30)
                assert client.post("/api/auth/mfa/confirm", {"code": code}).status == 200, name
            actors[key] = client
        yield {**actors, "course": cid, "anon": app_db.client()}


def ok(r, what):
    assert r.status in (200, 201), (what, r.status, r.text[:300])
    assert "DEMO" not in r.text, what
    return r


def filled(t, did: int, text: str) -> dict:
    """What the draft leaves to the teacher: their text for each gap, then every machine's block confirmed."""
    doc = ok(t.get(f"{API}/{did}"), "read").json
    for s in doc["sections"]:
        s["blocks"] = [b for b in s["blocks"] if b["type"] != "gap"]
        if not any(b["type"] != "outcomes" for b in s["blocks"]):
            s["blocks"].append({"type": "text", "text": f"{s['title']}: {text}"})
    doc = ok(t.put(f"{API}/{did}", {"rev": doc["rev"], "sections": doc["sections"]}), "save").json
    rev = doc["rev"]
    for b in [b for s in doc["sections"] for b in s["blocks"] if b["origin"] in ("template", "material", "ai") and not b["checked"]]:
        if b["type"] != "outcomes":
            r = t.post(f"{API}/{did}/blocks/{b['id']}/confirm", {"rev": rev})
            assert r.status == 200, (r.text, b)
            rev = r.json["rev"]
    doc = ok(t.get(f"{API}/{did}"), "read").json
    assert [x for x in doc["checks"] if x["level"] == "block"] == [], doc["checks"]
    return doc


def test_the_whole_flow_runs_on_password_sessions_offline_and_no_answer_says_demo(prod):
    t, h, s, cid = prod["teacher"], prod["head"], prod["student"], prod["course"]
    assert prod["anon"].post("/api/auth/demo", {"role": "teacher"}).status == 404
    doc = ok(t.post(f"{API}/courses/{cid}/docs", {"kind": "lab_work", "weeks": [1], "lab_no": 1}), "create").json
    did = doc["doc"]["id"]
    assert doc["model"] is False, "«AI ilə yaz» is not offered while the deployment has no model open"
    drafted = ok(t.post(f"{API}/{did}/draft", {"rev": doc["rev"]}), "offline draft").json
    blocks = [b for x in drafted["sections"] for b in x["blocks"]]
    assert any(b["origin"] == "material" and b["cite"] for b in blocks) and not any(b["origin"] == "ai" for b in blocks)
    first = next(x for x in drafted["sections"] if x["key"] == "theory")
    one = ok(t.post(f"{API}/{did}/sections/{first['id']}/assist", {"rev": drafted["rev"]}), "assist without a model").json
    assert one["engine"] == "offline", "the section comes from the material, not from a model"
    doc = filled(t, did, "müəllimin mətni.")

    def take(client, vid, action, body=None):
        return ok(client.post(f"{API}/{did}/versions/{vid}/{action}", body or {}), action).json

    vid = ok(t.post(f"{API}/{did}/versions"), "version").json["version"]["id"]
    vid = next(v["id"] for v in take(t, vid, "submit")["versions"] if v["status"] == "submitted")
    assert did in [x["doc_id"] for x in ok(h.get(f"{API}/queue"), "queue").json["items"]]
    ok(h.post(f"{API}/{did}/notes", {"version": vid, "section": first["id"], "text": "Vahidləri yazın"}), "note")
    take(h, vid, "return", {"note": "Qeydə baxın"})
    nid = ok(t.get(f"{API}/{did}/notes"), "notes").json["items"][0]["id"]
    ok(t.post(f"{API}/{did}/notes/{nid}/resolve"), "resolve")
    doc = filled(t, did, "vahidlər yazıldı.")
    first = next(x for x in doc["sections"] if x["key"] == "theory")
    first["blocks"].append({"type": "text", "text": "Vahidlər: volt, amper, om."})
    ok(t.put(f"{API}/{did}", {"rev": doc["rev"], "sections": doc["sections"]}), "correction")
    vid = ok(t.post(f"{API}/{did}/versions"), "version").json["version"]["id"]
    vid = next(v["id"] for v in take(t, vid, "submit")["versions"] if v["status"] == "submitted")
    assert h.post(f"{API}/{did}/versions/{vid}/approve", {}, headers=HOSTILE).status == 403
    take(h, vid, "approve", {"protocol_no": "7", "protocol_date": "2026-11-18"})
    assert s.get(f"/teaching-doc/{did}").status == 404, "approved, not published"
    take(t, vid, "publish")
    page = ok(s.get(f"/teaching-doc/{did}"), "print").text
    assert "Vahidlər: volt, amper, om." in page and "protokol № 7" in page
    ok(s.get(f"/api/courses/{cid}"), "the student's course")
    c = store.connect()
    try:
        co = store.row(c, "SELECT * FROM courses WHERE id=?", (cid,))
        comp, most = next((x["key"], x["max"]) for x in journal.columns(c, co) if x["kind"] == "component")
    finally:
        c.close()
    due = store.iso(store.now() + timedelta(days=9))[:16]
    a = ok(t.post(f"{API}/{did}/assignment", {"due_at": due, "component": comp, "max_score": min(5, most)}), "assignment").json["assignment"]
    ok(t.post(f"/api/assignments/{a['id']}/publish"), "assignment published")
    assert ok(s.get(f"{API}/assignment/{a['id']}"), "the student's link").json["doc_id"] == did
    ok(t.post(f"{API}/{did}/questions", {"count": 2}), "questions")
    take(t, vid, "retract", {"note": "Yeni nəşr hazırlanır"})
    assert s.get(f"/teaching-doc/{did}").status == 404
    assert q("SELECT llm FROM content_docs WHERE id=?", (did,)) == [{"llm": 0}], "no model wrote a word"


def test_the_limits_and_the_notice_kind_exist_in_prod_and_no_route_is_the_demo_s(prod):
    assert "content" in comms.KINDS
    assert {"content_save", "content_new", "content_draft", "content_assist", "content_assist_hour", "content_note", "content_step",
            "content_upload_mb", "content_read"} <= set(security.LIMITS)
    matrix = json.loads((Path(__file__).parents[1] / "security" / "matrix.json").read_text(encoding="utf-8"))
    routes = {k: v["demo"] for k, v in matrix.items() if "/teaching-doc" in k}
    assert len(routes) > 25 and not any(routes.values()), routes
