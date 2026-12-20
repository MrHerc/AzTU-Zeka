"""The printed syllabus and its public verification (the syllabus program, batch 2: S11, S14, S15; SA-3, SA-5, SA-6, SA-7).
A published version prints its QR (the deployment's address, never the request's Host), its verification code and the
start of its digest; any other version says what it is and prints none. The header names what the database holds, the
approval block who prepared, approved (with the department meeting's protocol) and published it, with dd.mm.yyyy dates.
/verify/syllabus/{code} shows metadata only, says whether the version is in force or replaced, and is rate-limited. The
pages' stamp is the demo's in the demo and the truth in prod (no electronic signature yet), never «DEMO» there."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.sylhelp import aligned
from zeka.legacy import r_academy, store
from zeka.modules.syllabus import repo as syllabus_repo

XSS = '"><img src=x onerror=alert(1)>'
DMY = re.compile(r"\b\d{2}\.\d{2}\.\d{4}\b")


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


def run(sql, args=()):
    c = store.connect()
    try:
        cur = c.execute(sql, args)
        c.commit()
        return cur.lastrowid
    finally:
        c.close()


@pytest.fixture(scope="module")
def actors(app_db):
    admin, teacher = app_db.client("admin"), app_db.client("teacher")
    term = q("SELECT id FROM academic_terms WHERE active=1")[0]["id"]
    dep = q("SELECT department_id FROM users WHERE username='kafedra'")[0]["department_id"]
    return {"admin": admin, "teacher": teacher, "head": app_db.client("dept_head"), "registrar": app_db.client("academic_office"),
            "office": app_db.client("office"), "leader": app_db.client("leader"), "student": app_db.client("student"),
            "term": term, "department": dep, "app": app_db}


def course(actors, code, name=None, teacher=None, department=None):
    return actors["admin"].post("/api/directory/courses", {"code": code, "name": name or f"Çap sınağı {code}", "credits": 5,
                                                           "term_id": actors["term"], "teacher_id": teacher or actors["teacher"].user["id"],
                                                           "department_id": department or actors["department"]}).json["id"]


def save(actors, cid, change=None):
    t = actors["teacher"]
    d = t.post(f"/api/syllabi/{cid}/draft").json["data"]
    d["aim"] = "Elektrik dövrələrinin təhlili üzrə bacarıq formalaşdırmaq"
    d["outcomes"] = [{"id": "N1", "text": "Gizli nəticə mətni: dövrəni təhlil edir", "bloom": "analyze"}]
    aligned(d)
    if change:
        change(d)
    r = t.put(f"/api/syllabi/{cid}", {"data": d})
    assert r.status == 200, r.text
    return r.json["latest"]["id"]


def publish(actors, cid, vid, protocol=True, change=None):
    base = f"/api/syllabi/{cid}/versions/{vid}"
    assert actors["teacher"].post(f"{base}/submit").status == 200
    body = {"protocol_no": "12", "protocol_date": "2026-11-18"} if protocol else {}
    assert actors["head"].post(f"{base}/approve", body).status == 200
    r = actors["registrar"].post(f"{base}/publish", {"override": True, "note": "Kafedranın qərarı"})
    assert r.status == 200, r.text
    return q("SELECT * FROM syllabus_versions WHERE id=?", (vid,))[0]


@pytest.fixture(scope="module")
def published(actors):
    cid = course(actors, "PR-101")
    v1 = publish(actors, cid, save(actors, cid))
    run("INSERT INTO enrollments(user_id, course_id) VALUES(?,?)", (actors["student"].user["id"], cid))
    return {"course": cid, "v1": v1}


# ---------------------------------------------------------------- S11, S14: the printed page
def test_a_published_version_prints_its_qr_code_and_digest_with_the_deployment_s_address(actors, published):
    from zeka.legacy import common
    cid, v = published["course"], published["v1"]
    assert re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{12}", v["verify_code"]) and len(v["digest"]) == 64
    page = actors["office"].get(f"/syllabus/{cid}", headers={"Host": "evil.example"})
    assert page.status == 200
    text = page.text
    assert "<svg" in text and v["verify_code"] in text and f"SHA-256: {v['digest'][:16]}…" in text
    assert f"{common.BASE_URL['value']}/verify/syllabus/{v['verify_code']}" in text and "evil.example" not in text
    assert '<meta name="viewport"' in text and "🖨" not in text and "Çap et / PDF kimi saxla" in text


def test_the_header_names_what_the_database_holds(actors, published):
    page = actors["teacher"].get(f"/syllabus/{published['course']}").text
    head = q("SELECT f.name faculty, d.name department, t.name term FROM courses co JOIN departments d ON d.id=co.department_id "
             "JOIN faculties f ON f.id=d.faculty_id JOIN academic_terms t ON t.id=co.term_id WHERE co.id=?", (published["course"],))[0]
    for label, value in (("Fakültə", head["faculty"]), ("Kafedra", head["department"]), ("Semestr", head["term"])):
        assert f"<th>{label}</th><td>{value}</td>" in page, label
    assert "<th>Kredit</th><td>5</td>" in page and "Kredit (AKTS)" not in page
    assert "<th>İxtisas</th>" not in page, "no unit teaches a specialty's group: no line (C10)"
    assert "AZƏRBAYCAN TEXNİKİ UNİVERSİTETİ" in page and "TEXNIKI" not in page
    assert "<h3>Fənnin məqsədi</h3><p>Elektrik dövrələrinin təhlili üzrə bacarıq formalaşdırmaq</p>" in page


def test_the_approval_block_names_who_prepared_approved_and_published_with_the_protocol(actors, published):
    page = actors["teacher"].get(f"/syllabus/{published['course']}").text
    block = page.split("<h3>Təsdiq</h3>")[1].split("</table>")[0]
    names = [actors[k].user["full_name"] for k in ("teacher", "head", "registrar")]
    assert all(n in block for n in names), (names, block)
    assert ["Hazırlayan", "Kafedra müdiri", "Dərc edən"] == re.findall(r"<th>(Hazırlayan|Kafedra müdiri|Dərc edən)</th>", block)
    assert "kafedra iclasının protokolu № 12, 18.11.2026" in block
    assert len(DMY.findall(block)) == 4 and not re.search(r"\d{4}-\d{2}-\d{2}", block)


def test_an_approval_without_a_protocol_still_works_and_prints_none(actors):
    cid = course(actors, "PR-102")
    v = publish(actors, cid, save(actors, cid), protocol=False)
    assert v["protocol_no"] is None and v["protocol_date"] is None
    block = actors["teacher"].get(f"/syllabus/{cid}").text.split("<h3>Təsdiq</h3>")[1]
    assert "protokolu" not in block.split("</table>")[0]


@pytest.mark.parametrize("body, error", [
    ({"protocol_no": "12", "protocol_date": "2026-11-20"}, "Protokolun tarixi bu gündən sonra ola bilməz"),
    ({"protocol_no": "12", "protocol_date": "18.11.2026"}, "Protokolun tarixi düzgün deyil"),
    ({"protocol_no": "12", "protocol_date": "2026-02-30"}, "Protokolun tarixi düzgün deyil"),
    ({"protocol_no": "12"}, "Protokolun nömrəsini və tarixini birlikdə yazın"),
    ({"protocol_date": "2026-11-18"}, "Protokolun nömrəsini və tarixini birlikdə yazın"),
    ({"protocol_no": "x" * 41, "protocol_date": "2026-11-18"}, "Protokolun nömrəsi ən çox 40 simvoldur"),
    ({"protocol_no": ["12"], "protocol_date": "2026-11-18"}, "Protokolun nömrəsi və tarixi mətn olmalıdır"),
    ({"protocol_no": "12", "protocol_date": 20261118}, "Protokolun nömrəsi və tarixi mətn olmalıdır")])
def test_a_wrong_protocol_is_400_and_the_version_stays_submitted(actors, body, error):
    cid = actors.setdefault("protocol_course", course(actors, "PR-103"))
    vid = save(actors, cid)
    assert actors["teacher"].post(f"/api/syllabi/{cid}/versions/{vid}/submit").status == 200
    r = actors["head"].post(f"/api/syllabi/{cid}/versions/{vid}/approve", body)
    assert r.status == 400 and r.json["error"] == error, r.text
    assert q("SELECT status, protocol_no FROM syllabus_versions WHERE id=?", (vid,)) == [{"status": "submitted", "protocol_no": None}]


def test_a_draft_prints_no_qr_and_says_so(actors, published):
    vid = save(actors, published["course"], lambda d: d.update(description="Növbəti qaralama"))
    r = actors["teacher"].get(f"/syllabus/{published['course']}?v={vid}")
    page = r.text
    assert r.headers.get("Cache-Control") == "no-store", "an unpublished version is never cached (SA-7)"
    assert "<svg" not in page and "Doğrulama kodu" not in page and "QARALAMA — dərc olunmayıb" in page
    assert "<h3>Təsdiq</h3>" not in page, "a draft has no approval block"
    assert actors["student"].get(f"/syllabus/{published['course']}?v={vid}").text.count("Növbəti qaralama") == 0
    assert q("SELECT verify_code, digest FROM syllabus_versions WHERE id=?", (vid,)) == [{"verify_code": None, "digest": None}]


def test_a_student_reads_only_the_published_version_and_never_a_draft_only_course(actors, published):
    student = actors["student"]
    assert student.get(f"/syllabus/{published['course']}").status == 200
    cid = course(actors, "PR-104")
    save(actors, cid)
    run("INSERT INTO enrollments(user_id, course_id) VALUES(?,?)", (student.user["id"], cid))
    assert student.get(f"/syllabus/{cid}").status == 404


def test_the_dean_s_office_opens_the_page_and_gets_no_one_time_link(actors, published):
    assert actors["office"].get(f"/syllabus/{published['course']}").status == 200
    assert actors["office"].post(f"/api/syllabus/{published['course']}/link").status == 403


def test_a_withdrawn_and_a_replaced_version_say_what_they_are(actors):
    cid = course(actors, "PR-105")
    v1 = publish(actors, cid, save(actors, cid))
    v2 = save(actors, cid, lambda d: d.update(description="Əvəzlənəcək"))
    assert actors["teacher"].post(f"/api/syllabi/{cid}/versions/{v2}/submit").status == 200
    v3 = save(actors, cid, lambda d: d.update(description="Qüvvədə olan"))
    publish(actors, cid, v3)
    withdrawn = actors["teacher"].get(f"/syllabus/{cid}?v={v2}").text
    assert "GERİ GÖTÜRÜLÜB" in withdrawn and "<svg" not in withdrawn
    old = actors["teacher"].get(f"/syllabus/{cid}?v={v1['id']}").text
    assert "ƏVƏZLƏNİB: qüvvədə olan versiya 3" in old and v1["verify_code"] in old
    assert "ƏVƏZLƏNİB" not in actors["teacher"].get(f"/syllabus/{cid}").text


def test_a_course_without_a_version_prints_its_draft_for_the_head_only_and_runs_no_assistant(actors, monkeypatch):
    # SA-5: a reader's GET ran the assistant and showed its invented text under the university's name
    other = q("SELECT id FROM users WHERE role='teacher' AND id<>? AND status='active' ORDER BY id LIMIT 1", (actors["teacher"].user["id"],))[0]["id"]
    unit = course(actors, "PR-106", teacher=other)
    actors["admin"].post("/api/directory/units", {"course_id": unit, "kind": "lab", "teacher_id": actors["teacher"].user["id"]})
    calls = []
    real = r_academy.build_syllabus
    monkeypatch.setattr(r_academy, "build_syllabus", lambda *a, **k: calls.append(a) or real(*a, **k))
    for who in ("leader", "office", "head", "teacher"):
        r = actors[who].get(f"/syllabus/{unit}")
        assert r.status == 404 and "Sillabus hələ hazırlanmayıb" in r.text, (who, r.status)
    assert calls == []
    mine = course(actors, "PR-107")
    page = actors["teacher"].get(f"/syllabus/{mine}")
    assert page.status == 200 and "QARALAMA — saxlanmayıb" in page.text and "Saxlanmamış ilk layihə" in page.text
    assert "<svg" not in page.text and 'class="doc-head"' not in page.text and "<h3>Təsdiq</h3>" not in page.text
    assert len(calls) == 1


def test_a_section_with_no_text_prints_no_empty_heading_and_the_text_columns_are_the_wide_ones(actors):
    # the walk of 2026-12 (S17): an empty «Fənnin təsviri» heading, and four equal columns that squeezed the outcome's text
    cid = course(actors, "PR-109")

    def bare(d):
        d["description"] = ""
    vid = save(actors, cid, bare)
    page = actors["teacher"].get(f"/syllabus/{cid}?v={vid}").text
    assert "<h3>Fənnin məqsədi</h3>" in page and "<h3>Fənnin təsviri</h3>" not in page
    assert all(f'<table class="grades {k}">' in page for k in ("outcomes", "plan", "assess"))
    css = (Path(__file__).resolve().parents[2] / "frontend" / "css" / "doc.css").read_text(encoding="utf-8")
    assert ".syllabus .outcomes th:nth-child(2) { width: 46%; }" in css and ".syllabus .outcomes th:nth-child(3) { width: 20%; }" in css  # SYL-W5


def test_every_printed_value_is_escaped(actors):
    far = run("INSERT INTO departments(faculty_id,code,name,active,created_at,updated_at) VALUES(1,'PRX',?,1,'2026-11-01','2026-11-01')", (XSS,))
    run("INSERT INTO role_grants(user_id,role,scope_type,scope_id,granted_at) SELECT id,'dept_head','department',?,'2026-11-01' "
        "FROM users WHERE username='kafedra'", (far,))
    cid = course(actors, "PR-108", name=XSS, department=far)

    def evil(d):
        d["aim"] = XSS
        d["description"] = XSS
        d["outcomes"][0]["text"] = XSS + " təhlil edir"
        d["plan"][0]["topic"] = XSS
        d["plan"][0]["activity"] = XSS
        d["assessment"][1]["name"] = XSS
        d["rules"]["late_policy"] = XSS
        d["rules"]["ai_note"] = XSS
        d["literature"] = [{"title": XSS, "kind": "main"}]
    vid = save(actors, cid, evil)
    base = f"/api/syllabi/{cid}/versions/{vid}"
    assert actors["teacher"].post(f"{base}/submit").status == 200
    assert actors["head"].post(f"{base}/approve", {"protocol_no": XSS, "protocol_date": "2026-11-18"}).status == 200
    page = actors["teacher"].get(f"/syllabus/{cid}").text
    assert "<img src=x" not in page and page.count("&lt;img src=x onerror=alert(1)&gt;") >= 11


# ---------------------------------------------------------------- SA-6: the public verification page
def test_the_verification_shows_metadata_only_and_says_the_version_is_in_force(actors, published, anon):
    v = published["v1"]
    before = {t: q(f"SELECT COUNT(*) n FROM {t}")[0]["n"] for t in ("audit", "events")}  # nosec B608 - constant names
    r = anon.get(f"/verify/syllabus/{v['verify_code'].lower()}", headers={"Host": "evil.example"})
    assert r.status == 200 and "Sillabus qüvvədədir" in r.text
    assert "PR-101" in r.text and v["digest"][:16] in r.text and "19.11.2026" in r.text and "18.11.2026" not in r.text, "no protocol"
    assert r.headers.get("X-Robots-Tag") == "noindex, nofollow" and r.headers.get("Cache-Control") == "no-store"
    people = [actors[k].user["full_name"] for k in ("teacher", "head", "registrar")]
    hidden = people + ["Gizli nəticə mətni", "Elektrik dövrələrinin", "Kafedranın qərarı", "evil.example",
                       q("SELECT name FROM departments WHERE id=?", (actors["department"],))[0]["name"]]
    assert not [x for x in hidden if x in r.text], [x for x in hidden if x in r.text]
    assert {t: q(f"SELECT COUNT(*) n FROM {t}")[0]["n"] for t in before} == before, "a valid check writes nothing"  # nosec B608


def test_an_unknown_or_malformed_code_is_the_same_404_and_a_malformed_one_reads_nothing(anon, monkeypatch):
    seen = []
    real = syllabus_repo.by_code
    monkeypatch.setattr(syllabus_repo, "by_code", lambda c, code: seen.append(code) or real(c, code))
    unknown = anon.get("/verify/syllabus/ABCDEFGHJKMN")
    assert unknown.status == 404 and "Sillabus tapılmadı" in unknown.text and seen == ["ABCDEFGHJKMN"]
    for bad in ("abc", "ABCDEFGHJKMNP", "ABCDEFGHJK-N", "%27%20OR%201%3D1"):
        r = anon.get(f"/verify/syllabus/{bad}")
        assert r.status == 404 and r.text == unknown.text, bad
    assert seen == ["ABCDEFGHJKMN"], "a malformed code never reaches the database"
    # LA-3 (WCAG 3.1.1): the page says the language it is written in
    assert '<html lang="az">' in unknown.text
    for lang in ("en", "ru"):
        r = anon.get(f"/verify/syllabus/ABCDEFGHJKMN?lang={lang}")
        assert f'<html lang="{lang}">' in r.text and "Sillabus tapılmadı" not in r.text, lang


def test_an_old_code_says_replaced_after_a_new_publication(actors, published, anon):
    cid, v1 = published["course"], published["v1"]
    v2 = publish(actors, cid, save(actors, cid, lambda d: d.update(description="Yeni dərc")))
    old, new = anon.get(f"/verify/syllabus/{v1['verify_code']}").text, anon.get(f"/verify/syllabus/{v2['verify_code']}").text
    assert "Sillabus əvəzlənib" in old and f"qüvvədə olan versiya {v2['version']}" in old and "Sillabus qüvvədədir" not in old
    assert "Sillabus qüvvədədir" in new and v2["verify_code"] != v1["verify_code"]


def test_only_a_published_version_has_a_code(actors, published):
    assert q("SELECT COUNT(*) n FROM syllabus_versions WHERE status<>'published' AND (verify_code IS NOT NULL OR digest IS NOT NULL)")[0]["n"] == 0
    assert q("SELECT COUNT(*) n FROM syllabus_versions WHERE status='published' AND (verify_code IS NULL OR digest IS NULL) "
             "AND id IN (SELECT version_id FROM syllabus_steps WHERE action='publish')")[0]["n"] == 0
    st = actors["teacher"].get(f"/api/syllabi/{published['course']}").json
    assert st["published"]["verify_code"] and st["latest"]["verify_code"] in (None, st["published"]["verify_code"])


def test_a_code_another_version_holds_is_drawn_again(actors, published, monkeypatch):
    from zeka.modules.syllabus import service
    taken = published["v1"]["verify_code"]
    draws = iter([taken, "ZZZZZZZZZZZZ"])
    monkeypatch.setattr(service, "_new_code", lambda: next(draws))
    cid = course(actors, "PR-109")
    assert publish(actors, cid, save(actors, cid))["verify_code"] == "ZZZZZZZZZZZZ"


def test_the_61st_check_in_a_minute_is_refused(published, anon, rate_limits):
    code = published["v1"]["verify_code"]
    got = [anon.get(f"/verify/syllabus/{code}").status for _ in range(61)]
    assert got[:60] == [200] * 60 and got[60] == 429, got


def _playwright() -> bool:
    node = shutil.which("node")
    return bool(node) and subprocess.run([node, "-e", "require('playwright')"], capture_output=True, timeout=30,
                                         cwd=Path(__file__).resolve().parents[1] / "e2e").returncode == 0


@pytest.mark.skipif(not _playwright(), reason="node with Playwright is not installed")
def test_the_page_and_the_check_fit_a_phone_without_sideways_scrolling(app_db, actors, published):
    # K6: the printed page had no viewport and a fixed 794 px sheet; the check page is read from a phone's camera
    script = Path(__file__).resolve().parents[1] / "e2e" / "syllabus_print.js"
    levels = course(actors, "PR-110")                    # SYL-W5: every Bloom level, «Qiymətləndirmə» the longest
    save(actors, levels, lambda d: d["outcomes"].extend({"id": f"N{i}", "text": f"Nəticə {i}: dövrəni təhlil edir və hesablayır",
                                                         "bloom": b} for i, b in enumerate(("remember", "understand", "apply", "evaluate", "create"), 2)))
    r = subprocess.run([shutil.which("node"), str(script), app_db.url, str(published["course"]), published["v1"]["verify_code"], str(levels)],
                       capture_output=True, text=True, timeout=240)
    assert r.stdout.strip(), r.stderr
    seen = json.loads(r.stdout.strip().splitlines()[-1])
    assert "fatal" not in seen, seen["fatal"]
    for key, s in seen.items():
        if key.startswith("bloom@"):
            continue
        assert "error" not in s and s["status"] == 200 and not s["errors"], (key, s)
        assert s["scrollWidth"] <= s["width"], (key, s)
    assert seen["print@390"]["svg"] and seen["print@1280"]["svg"]
    bloom = {k: v for k, v in seen.items() if k.startswith("bloom@")}
    assert len(bloom) == 5 and all(v == {"split": []} for v in bloom.values()), bloom   # SYL-W5: a Bloom level is never split


# ---------------------------------------------------------------- S15: the stamp and the capitals of every official page
@pytest.fixture(scope="module")
def documents(app_db, registrar):
    student = app_db.client("student")
    teacher = app_db.client("teacher")
    c = store.connect()
    try:                                # an AI Academy certificate (its own layout, docs.py's third stamp)
        out = {"certificate": store.issue_document(c, "certificate", teacher.user["id"], "Sertifikat: Sınaq", {"program": "Sınaq",
                                                   "track": "probe", "modules": 3, "hours": "2"}, teacher.user["id"], "SRT")}
        c.commit()
    finally:
        c.close()
    for kind, data in (("enrollment_certificate", {"purpose": "Bank", "lang": "Azərbaycan dili", "copies": "1", "delivery": "Elektron (QR kodlu PDF)"}),
                       ("transcript", {"purpose": "Magistraturaya qəbul", "lang": "Azərbaycan dili", "scope": "Bütün semestrlər",
                                       "delivery": "Elektron (QR kodlu PDF)"})):
        rid = student.post("/api/requests", {"type_code": kind, "data": data}).json["id"]
        registrar.post(f"/api/requests/{rid}/action", {"action": "approve"})
        out[kind] = registrar.post(f"/api/requests/{rid}/action", {"action": "issue"}).json["document"]
    return out


def test_an_official_page_writes_the_university_in_azerbaijani_capitals(app_db, documents):
    page = app_db.client("office").get(f"/doc/{documents['enrollment_certificate']['id']}").text
    assert "AZƏRBAYCAN TEXNİKİ UNİVERSİTETİ" in page and "TEXNIKI" not in page
    assert "DEMO — hüquqi qüvvəsi yoxdur" in page and '<div class="watermark">DEMO</div>' in page, "the demo stays a demo"


def test_in_prod_no_official_page_says_demo(app_db, actors, published, documents, monkeypatch):
    from zeka.core import config
    office, anon = app_db.client("office"), app_db.client()         # signed in before: prod has no demo login
    monkeypatch.setattr(config, "MODE", "prod")
    teacher = actors["teacher"]
    pages = {"certificate": office.get(f"/doc/{documents['enrollment_certificate']['id']}"),
             "academy": teacher.get(f"/doc/{documents['certificate']['id']}"),
             "transcript": office.get(f"/doc/{documents['transcript']['id']}"),
             "verify": anon.get(f"/verify/{documents['transcript']['verify_code']}"),
             "syllabus": actors["teacher"].get(f"/syllabus/{published['course']}"),
             "syllabus_verify": anon.get(f"/verify/syllabus/{published['v1']['verify_code']}")}
    for name, r in pages.items():
        assert r.status == 200, (name, r.status)
        assert "DEMO" not in r.text and "ASAN İmza / SİMA ilə imzalanacaq" not in r.text, name
    for name in ("certificate", "academy", "transcript", "syllabus"):
        assert "Elektron imza ilə təsdiqlənməyib" in pages[name].text, name
    assert "AZƏRBAYCAN TEXNİKİ UNİVERSİTETİ" in pages["syllabus"].text
