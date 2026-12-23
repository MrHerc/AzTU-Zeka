"""The joint acceptance's findings of a real deployment (2026-12-22): a new prod database, a university of another faculty
imported in the runbook's order (STAFF-6), official documents that state the registry's facts or are refused (STAFF-1), no
published demo rule (STAFF-4), and every page of every role's menu (STAFF-2, 3, 10, 14; tests/e2e/acceptance_prod.js)."""
import base64
import json
import secrets
import shutil
import subprocess
import types
from http.cookiejar import CookieJar
from pathlib import Path

import pytest

from zeka.core import config, ledger
from zeka.legacy import store
from zeka.modules.identity import domain
from zeka.modules.identity import service as identity

ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "dəniz kənarında gəzinti 2026"
NOW = 1_900_100_005.0
# docs/runbooks/faculty-onboarding.md §2, in its order; a unit is named by its source id in one file and by its code in another
FILES = (
    ("orgs", "sourcedId,name,type,identifier,parentSourcedId\nF1,Mexanika fakültəsi,faculty,MF,\nD1,Maşınqayırma kafedrası,department,MK,F1\n"),
    ("terms", "sourcedId,title,identifier,startDate,endDate,examStartDate,examEndDate\n"
              "T1,2026/2027 payız semestri,2026-P,2026-09-15,2026-12-26,2027-01-05,2027-01-25\n"),
    ("specialties", "sourcedId,identifier,name,degree,faculty,department\nS1,MM,Maşınqayırma mühəndisliyi,bachelor,MF,D1\n"),
    ("groups", "sourcedId,name,year,specialty\nG1,MM-24-1,2024,S1\n"),
    ("users", "sourcedId,username,givenName,familyName,role,departmentId,group,identifier\n"
              "U1,m.quliyev,Murad,Quliyev,teacher,MK,,\nU2,a.kerimova,Aygün,Kərimova,student,,MM-24-1,2400001\n"),
    ("courses", "sourcedId,title,courseCode,orgSourcedId,termSourcedId,credits,teacherSourcedId\nC1,Nəzəri mexanika,MM-101,MK,T1,5,U1\n"),
    ("classes", "sourcedId,courseSourcedId,kind,groups\nK1,C1,lecture,MM-24-1\n"),
    ("enrollments", "sourcedId,classSourcedId,userSourcedId,role\nE1,K1,U2,student\n"),
)
STAFF = {"admin": "adm", "leader": "leader", "office": "dean", "academic_office": "registrar", "dept_head": "head"}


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


@pytest.fixture(scope="module")
def prod(app_db, tmp_path_factory):
    with pytest.MonkeyPatch.context() as mp:
        key = tmp_path_factory.mktemp("key") / "ledger.key"
        key.write_text(f"p1:{secrets.token_hex(32)}\n")
        key.chmod(0o600)
        mp.setenv(ledger.ENV, str(key))
        mp.setattr(config, "MODE", "prod")
        mp.setattr(domain, "N", 2 ** 4)                  # scrypt's cost, same code path
        mp.setattr(identity, "time", types.SimpleNamespace(time=lambda: NOW))
        store.drain()
        for suffix in (".db", ".db-wal", ".db-shm"):
            store.DB_PATH.with_suffix(suffix).unlink(missing_ok=True)
        store.init()
        published = q("SELECT COUNT(*) n FROM campus_kb WHERE status='published'")[0]["n"], q("SELECT COUNT(*) n FROM campus_kb")[0]["n"]
        for role, name in STAFF.items():
            run("INSERT INTO users(username,full_name,role,synthetic,status,password_hash,must_change) VALUES(?,?,?,0,'active',?,0)",
                (name, f"{name} person", role, domain.hash_password(PASSWORD)))
        who = {"admin": signed(app_db, "adm")}
        loaded = {}
        for kind, text in FILES:
            r = who["admin"].post("/api/admin/import", {"kind": kind, "source": "old-sis", "filename": f"{kind}.csv", "dry_run": False, "prefer_source": False,
                                                        "content_b64": base64.b64encode(text.encode()).decode()})
            assert r.status == 200 and not r.json.get("errors"), (kind, r.text, app_db.errors[-1:])
            loaded[kind] = r.json
        fac, dep = q("SELECT id FROM faculties")[0]["id"], q("SELECT id FROM departments")[0]["id"]
        run("INSERT INTO role_grants(user_id,role,scope_type,scope_id,granted_at) SELECT id,'office','faculty',?,'2026-11-19' FROM users WHERE username='dean'", (fac,))
        run("UPDATE users SET department_id=? WHERE username='head'", (dep,))
        run("UPDATE users SET password_hash=?, must_change=0, status='active' WHERE username IN ('m.quliyev','a.kerimova')", (domain.hash_password(PASSWORD),))
        for role, name in {**STAFF, "teacher": "m.quliyev", "student": "a.kerimova"}.items():
            if role not in who:
                who[role] = signed(app_db, name)
        yield {"who": who, "loaded": loaded, "published": published}
    ledger.load(store.DATA, False)


def signed(app_db, name):
    client = app_db.client()
    r = client.post("/api/auth/login", {"login": name, "password": PASSWORD})
    assert r.status == 200, (name, r.text)
    if r.json["user"].get("scope") == "mfa_enroll":
        code = domain.hotp(domain.totp_key(client.post("/api/auth/mfa/enroll").json["secret"]), int(NOW) // 30)
        assert client.post("/api/auth/mfa/confirm", {"code": code}).status == 200, name
    client.user = r.json["user"]
    return client


def test_the_runbook_s_import_order_loads_a_whole_faculty(prod):
    """STAFF-6: courses before their teachers and students before their groups were refused, and groups had no import."""
    assert list(prod["loaded"]) == [k for k, _ in FILES]
    g = q("SELECT g.name, g.year, s.name spec, f.name fac FROM study_groups g JOIN specialties s ON s.id=g.specialty_id JOIN faculties f ON f.id=g.faculty_id")
    assert g == [{"name": "MM-24-1", "year": 2024, "spec": "Maşınqayırma mühəndisliyi", "fac": "Mexanika fakültəsi"}]
    course = q("SELECT c.name, u.username, d.code FROM courses c JOIN users u ON u.id=c.teacher_id JOIN departments d ON d.id=c.department_id")
    assert course == [{"name": "Nəzəri mexanika", "username": "m.quliyev", "code": "MK"}]
    text = (ROOT / "docs" / "runbooks" / "faculty-onboarding.md").read_text(encoding="utf-8")
    at = [text.index(f"(`{k}`)") for k, _ in FILES]
    assert at == sorted(at), "the runbook names the kinds in the order that loads"


def test_a_new_real_database_publishes_no_demo_rule(prod):
    """STAFF-4: the campus assistant answered from 17 rules of «Tələbə bələdçisi (demo)»."""
    assert prod["published"] == (0, 17)


def test_an_earlier_real_database_unpublishes_only_the_samples_nobody_saved(prod):
    """RB-3: one made before the fix kept 17 published samples and the demo's faculty and specialty."""
    seed = json.loads((ROOT / "content" / "seed.json").read_text(encoding="utf-8"))
    c = store.connect()
    try:
        c.execute("UPDATE campus_kb SET status='published'")
        store.set_setting(c, "faculty", seed["faculty"])
        store.set_setting(c, "specialty", {**seed["specialty"], "name": "Universitetin öz ixtisası"})
        own = c.execute("INSERT INTO campus_kb(heading,text,source,status) VALUES('Öz qaydamız','Mətn','Universitet nizamnaməsi','published')").lastrowid
        c.commit()
    finally:
        c.close()
    saved, admin = q("SELECT id FROM campus_kb WHERE source LIKE '%(demo)%' ORDER BY id")[0]["id"], prod["who"]["academic_office"]
    a = admin.get(f"/api/kb/{saved}").json
    a = a.get("article", a)
    r = admin.put(f"/api/kb/{saved}", {k: a[k] for k in ("heading", "text", "request", "action_label", "source", "source_ref", "review_at")} | {"status": "published"})
    assert r.status == 200, r.text
    try:
        for _ in range(2):
            store.init()
            assert {x["id"] for x in q("SELECT id FROM campus_kb WHERE status='published'")} == {saved, own}
        assert not q("SELECT 1 FROM settings WHERE key='faculty'") and q("SELECT 1 FROM settings WHERE key='specialty'")
    finally:
        run("DELETE FROM campus_kb WHERE id=?", (own,))
        run("UPDATE campus_kb SET status='draft'")
        run("DELETE FROM settings WHERE key='specialty'")


def issue(prod, kind: str, data: dict):
    s, office = prod["who"]["student"], prod["who"]["academic_office"]
    r = s.post("/api/requests", {"type_code": kind, "data": data})
    assert r.status == 200, r.text
    rid = r.json["id"]
    assert office.post(f"/api/requests/{rid}/action", {"action": "approve"}).status == 200
    return rid, office.post(f"/api/requests/{rid}/action", {"action": "issue"})


def certificate(rid: int) -> str:
    return json.dumps(json.loads(q("SELECT payload FROM documents WHERE request_id=?", (rid,))[0]["payload"]), ensure_ascii=False)


def test_a_document_states_the_registry_s_facts_or_is_refused_by_name(prod):
    """STAFF-1: every certificate named the demo's faculty and specialty, the group's year as the course year and 2025."""
    office = prod["who"]["academic_office"]
    run("UPDATE request_types SET enabled=1 WHERE code IN ('enrollment_certificate','transcript','academic_leave')")
    base = {"copies": "1", "delivery": "Elektron (QR kodlu PDF)", "org": "Bank"}
    # the import stated no form of study: neither the issue nor the preview guesses «əyani»
    group = q("SELECT id, study_form FROM study_groups")[0]
    rid, r = issue(prod, "enrollment_certificate", {**base, "purpose": "Bank", "lang": "Azərbaycan dili"})
    for no in (r, office.get(f"/api/requests/{rid}/preview")):
        assert group["study_form"] is None and (no.status, no.json["code"]) == (409, "registry_incomplete") and "qrupun təhsil forması" in no.json["error"], no.text
    assert office.put(f"/api/directory/groups/{group['id']}", {"study_form": "extramural"}).json["study_form"] == "extramural"
    page = office.get(f"/api/requests/{rid}/preview")
    assert page.status == 200 and "Təhsil forması: qiyabi;" in page.text and "əyani" not in page.text
    assert office.post(f"/api/requests/{rid}/action", {"action": "issue"}).status == 200
    assert office.put(f"/api/directory/groups/{group['id']}", {"study_form": "full"}).status == 200
    did = q("SELECT id FROM documents WHERE request_id=?", (rid,))[0]["id"]
    assert "Təhsil forması: qiyabi;" in prod["who"]["student"].get(f"/doc/{did}").text, "an issued document keeps the form it was issued with"
    for purpose in ("İş yeri", "Bank"):
        rid, r = issue(prod, "enrollment_certificate", {**base, "purpose": purpose, "lang": "Azərbaycan dili"})
        assert r.status == 200, r.text
        text = certificate(rid)
        assert "Mexanika fakültəsi" in text and "Maşınqayırma mühəndisliyi" in text, text
        assert "İnformasiya texnologiyaları" not in text and "Kompüter mühəndisliyi" not in text, text
    # the English names, and the length of study a military certificate states, are asked for by name
    for purpose, lang, field in (("İş yeri", "İngilis dili", "ingiliscə adı"), ("Hərbi komissarlıq", "Azərbaycan dili", "təhsil müddəti")):
        rid, r = issue(prod, "enrollment_certificate", {**base, "purpose": purpose, "lang": lang})
        assert (r.status, r.json["code"]) == (409, "registry_incomplete") and field in r.json["error"], r.text
        assert not q("SELECT 1 FROM documents WHERE request_id=?", (rid,))
    run("UPDATE faculties SET name_en='Faculty of Mechanics'")
    run("UPDATE specialties SET name_en='Mechanical engineering', years=4")
    r = office.post(f"/api/requests/{rid}/action", {"action": "issue"})
    assert r.status == 200, r.text


def test_every_page_of_every_role_opens_and_says_nothing_of_a_demo(prod, app_db):
    """STAFF-2, 3, 10, 14: /admin never opened, and «demo», «sintetik», «pilot» stood on many screens."""
    node = shutil.which("node")
    if not node or subprocess.run([node, "-e", "require('playwright')"], capture_output=True, timeout=30).returncode:
        pytest.skip("node with Playwright is not installed")
    run("UPDATE request_types SET enabled=0")                       # as on the first day: no e-service is open yet
    cookies = {}
    for role, client in prod["who"].items():
        jar = next(h.cookiejar for h in client.opener.handlers if isinstance(getattr(h, "cookiejar", None), CookieJar))
        cookies[role] = next(x.value for x in jar if x.name == "zeka_sid")
    done = subprocess.run([node, str(ROOT / "tests" / "e2e" / "acceptance_prod.js"), app_db.url, json.dumps(cookies)],
                          capture_output=True, text=True, timeout=600)
    assert done.stdout.strip(), done.stderr
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    assert "fatal" not in seen, seen["fatal"]
    helped = seen.pop("help")
    assert helped["steps"] > 3 and helped["wide"] == 0, helped
    assert set(seen) == set(prod["who"]) and all(len(v) >= 5 for v in seen.values()), {k: len(v) for k, v in seen.items()}
    for x in (x for pages in seen.values() for x in pages if x["path"] == "/admin/kb"):
        x["words"] = [w for w in x["words"] if "(demo)" not in w]      # the drafts' own source, which the office replaces before it publishes
    bad = [(role, x["path"], x["failed"], x["words"], x["services"], x["errors"]) for role, pages in seen.items() for x in pages
           if x["failed"] or x["words"] or x["services"] or x["errors"]]
    assert not bad, "\n".join(map(str, bad))
