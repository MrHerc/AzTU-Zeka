"""The tutor's sources (Task 51, batch B: T-10..T-13; SA-T10..SA-T13): a citation knows its page, section path and
anchor; a section written before 0510 keeps its id; another course's section and a missing one answer the same 404; a
replaced material's citation stays in the history by its title; the course head's own terms widen the search; a PDF is
a material read page by page, and a hostile one is refused in time."""
import base64
import io
import re
import zipfile

import pytest

from tests.fixtures import make_fixtures as mk
from zeka.legacy import engine, store

try:
    import resource
except ImportError:                                   # Windows: the child process has only its time limit there
    resource = None  # type: ignore[assignment]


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


def pptx(slides) -> bytes:
    ns = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for i, paras in enumerate(slides, 1):
            ps = "".join(f"<a:p><a:r><a:t>{t}</a:t></a:r></a:p>" for t in paras)
            z.writestr(f"ppt/slides/slide{i}.xml", f'<p:sld {ns}><p:cSld><p:spTree><p:sp><p:txBody>{ps}</p:txBody></p:sp></p:spTree></p:cSld></p:sld>')
    return b.getvalue()


def docx(paras) -> bytes:
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paras)
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                                        f"<w:body>{body}</w:body></w:document>")
    return b.getvalue()


DECK = pptx([["Giriş", "Bu kursda yarımkeçirici cihazları öyrənirik."],
             ["Diod", "Diod cərəyanı yalnız bir istiqamətdə keçirən yarımkeçirici cihazdır."],
             ["Tiristor", "Tiristor — dörd qatlı yarımkeçirici açardır, idarəedici elektrodla açılır və cərəyan kəsilənə qədər açıq qalır."]])


def upload(teacher, course, data, name, lang=None, **kw):
    return teacher.post(f"/api/courses/{course}/materials", {"filename": name, "content_b64": base64.b64encode(data).decode(), **kw}, lang=lang)


def ask(client, course, msg, mode="explain", **kw):
    r = client.post(f"/api/tutor/{course}/ask", {"message": msg, "mode": mode}, **kw)
    assert r.status == 200, r.text
    return r.json["answer"]


@pytest.fixture(scope="module")
def course(app_db):
    teacher, student = app_db.client("teacher"), app_db.client("student")
    return q("SELECT c.id FROM courses c JOIN enrollments e ON e.course_id=c.id WHERE c.teacher_id=? AND e.user_id=? ORDER BY c.id LIMIT 1",
             (teacher.user["id"], student.user["id"]))[0]["id"]


@pytest.fixture(scope="module")
def other(app_db):
    """A course the demo student is not enrolled in, with one material."""
    teacher, admin = app_db.client("teacher"), app_db.client("admin")
    cid = admin.post("/api/directory/courses", {"code": "TS-51", "name": "Başqa fənn", "credits": 3, "teacher_id": teacher.user["id"]}).json["id"]
    assert upload(teacher, cid, DECK, "deck.pptx").status == 200
    return cid


def same(a, b):
    """SA-T10: a refusal says nothing about what exists: status, type and body byte for byte."""
    assert (a.status, a.headers.get("Content-Type"), a.body) == (b.status, b.headers.get("Content-Type"), b.body)


# ---------------------------------------------------------------- T-10: places
def test_a_slide_deck_cites_its_slide_and_the_source_opens_there(app_db, course):
    teacher, student = app_db.client("teacher"), app_db.client("student")
    r = upload(teacher, course, DECK, "yarimkecirici.pptx")
    assert r.status == 200, r.text
    rows = q("SELECT id, page, section, anchor FROM chunks WHERE material_id=? ORDER BY seq", (r.json["id"],))
    assert [x["page"] for x in rows] == [1, 2, 3]
    assert all(re.fullmatch(r"[a-z0-9-]{1,80}", x["anchor"]) for x in rows) and len({x["anchor"] for x in rows}) == 3
    a = ask(student, course, "Tiristor necə açılır?")
    cite = a["cites"][0]
    assert cite["loc"] == {"material_id": r.json["id"], "page": 3, "section": rows[2]["section"], "anchor": rows[2]["anchor"]}
    src = student.get(f"/api/source/chunk/{cite['id']}").json
    assert (src["page"], src["anchor"], src["material_id"]) == (3, rows[2]["anchor"], r.json["id"])
    m = student.get(f"/api/materials/{r.json['id']}").json
    assert [c["anchor"] for c in m["chunks"]] == [x["anchor"] for x in rows], "the material page carries the anchors to scroll to"


def test_sections_written_before_0510_get_their_place_and_keep_their_ids(app_db, course):
    before = q("SELECT id, material_id, heading FROM chunks ORDER BY id")
    run("UPDATE chunks SET page=NULL, section=NULL, anchor=NULL")
    c = store.connect()
    try:
        store.fill_chunk_locs(c)
        c.commit()
    finally:
        c.close()
    after = q("SELECT id, material_id, heading, page, section, anchor FROM chunks ORDER BY id")
    assert [(x["id"], x["material_id"], x["heading"]) for x in after] == [(x["id"], x["material_id"], x["heading"]) for x in before]
    assert all(x["anchor"] and re.fullmatch(r"[a-z0-9-]{1,80}", x["anchor"]) and x["section"] for x in after)
    per: dict = {}
    for x in after:
        per.setdefault(x["material_id"], []).append(x["anchor"])
    assert all(len(v) == len(set(v)) for v in per.values()), "an anchor is unique within its material"
    assert {x["page"] for x in after if x["heading"].startswith("Slayd 3:")} == {3}
    assert q("SELECT COUNT(*) n FROM chunks WHERE anchor IS NULL")[0]["n"] == 0


# ---------------------------------------------------------------- SA-T10: the same 404
def test_another_courses_section_and_a_missing_one_answer_the_same_404(app_db, other):
    student = app_db.client("student")
    theirs = q("SELECT id FROM chunks WHERE course_id=? LIMIT 1", (other,))[0]["id"]
    missing = q("SELECT MAX(id) + 1000 n FROM chunks")[0]["n"]
    a, b = student.get(f"/api/source/chunk/{theirs}"), student.get(f"/api/source/chunk/{missing}")
    assert a.status == 404
    same(a, b)
    same(student.get(f"/api/source/chunk/{theirs}", lang="en"), student.get(f"/api/source/chunk/{missing}", lang="en"))


@pytest.mark.parametrize("method, path, body", [("GET", "history", None), ("POST", "ask", {"message": "Diod nədir?"}),
                                                ("POST", "clear", {}), ("POST", "forward", {"question": "Diod nədir?"})])
def test_another_courses_tutor_answers_like_a_missing_course(app_db, other, method, path, body):
    student = app_db.client("student")
    a = student.request(method, f"/api/tutor/{other}/{path}", body)
    b = student.request(method, f"/api/tutor/{other + 100000}/{path}", body)
    assert a.status == 404
    same(a, b)


def test_a_replaced_material_keeps_its_citation_in_the_history_by_title(app_db, course):
    teacher, student = app_db.client("teacher"), app_db.client("student")
    v1 = upload(teacher, course, docx(["# Varikaplar", "Varikap — tutumu tətbiq olunan gərginlikdən asılı olan yarımkeçirici dioddur."]),
                "varikap.docx", title="Varikaplar")
    assert v1.status == 200
    student.post(f"/api/tutor/{course}/clear")
    a = ask(student, course, "Varikap nədir?")
    old = a["cites"][0]
    assert old["material"] == "Varikaplar" and "gone" not in old
    stored = q("SELECT cites FROM messages WHERE id=?", (a["id"],))[0]["cites"]
    assert '"material": "Varikaplar"' in stored, "the message keeps the cited section's title"
    v2 = upload(teacher, course, docx(["# Varikaplar (2-ci nəşr)", "Varikap — tutumu gərginliklə idarə olunan dioddur, rezonans konturlarında işlənir."]),
                "varikap-2.docx", title="Varikaplar (2-ci nəşr)", replaces=v1.json["id"])
    assert v2.status == 200
    hist = student.get(f"/api/tutor/{course}/history").json["messages"]
    gone = next(m for m in hist if m["id"] == a["id"])["cites"]
    assert gone == [{"n": 1, "id": old["id"], "kind": "chunk", "material": "Varikaplar", "heading": old["heading"], "snippet": "", "gone": True}]
    missing = q("SELECT MAX(id) + 1000 n FROM chunks")[0]["n"]
    same(student.get(f"/api/source/chunk/{old['id']}"), student.get(f"/api/source/chunk/{missing}"))


# ---------------------------------------------------------------- T-11: honest "no source"
def test_a_question_no_material_holds_gets_no_source_and_no_citation(app_db, course):
    a = ask(app_db.client("student"), course, "Futbol çempionatını kim qazandı?")
    assert a["meta"].get("no_source") is True and a["cites"] == []


def test_a_question_in_english_or_russian_finds_the_azerbaijani_material(app_db, course):
    student = app_db.client("student")
    for msg in ("What is a diode?", "Что такое диод?"):
        a = ask(student, course, msg)
        assert a["cites"] and a["cites"][0]["heading"].startswith("Slayd 2"), msg


# ---------------------------------------------------------------- T-12: the course head's terms
def test_the_course_heads_terms_widen_the_search_for_every_worker(app_db, course):
    teacher, student = app_db.client("teacher"), app_db.client("student")
    assert ask(student, course, "Şirlaq nədir?")["meta"].get("no_source") is True
    seq = q("SELECT COALESCE(MAX(seq), 0) n FROM index_changes")[0]["n"]
    r = teacher.put(f"/api/courses/{course}/tutor", {"modes": ["socratic", "explain"], "terms": "şirlaq = tiristor, SCR"})
    assert r.status == 200, r.text
    assert q("SELECT name, doc_id FROM index_changes WHERE seq>?", (seq,)) == [{"name": "tutor_terms", "doc_id": course}]
    a = ask(student, course, "Şirlaq nədir?")
    assert a["cites"] and a["cites"][0]["heading"].startswith("Slayd 3"), "a synonym the head wrote finds the section"
    engine.INDEX["tutor_terms"].remove(course)                       # another worker: it reads the lines from the change log
    engine.INDEX_SEQ[0] = seq
    assert ask(student, course, "Şirlaq nədir?")["cites"]
    assert teacher.put(f"/api/courses/{course}/tutor", {"modes": ["socratic", "explain"]}).status == 200
    assert q("SELECT tutor_terms FROM courses WHERE id=?", (course,))[0]["tutor_terms"] == "şirlaq = tiristor, SCR", \
        "a save without the field keeps the lines"


def test_the_terms_of_one_course_never_widen_another(app_db, course, other):
    from zeka.legacy.common import search_chunks
    assert search_chunks(course, "Şirlaq nədir?") and search_chunks(other, "Şirlaq nədir?") == []


@pytest.mark.parametrize("terms, lang", [("yalnız söz", "az"), ("a = b\n= c", "en"), ("\n".join(f"t{i} = s" for i in range(201)), "ru"),
                                         ("a = " + "b" * 130, "en")])
def test_wrong_term_lines_are_a_translated_400(app_db, course, terms, lang):
    r = app_db.client("teacher").put(f"/api/courses/{course}/tutor", {"modes": ["socratic"], "terms": terms}, lang=lang)
    assert r.status == 400
    if lang != "az":
        assert not re.search(r"[əğışçöü]", r.json["error"]), r.json["error"]


def test_only_the_course_head_sets_the_terms(app_db, other):
    assert app_db.client("student").put(f"/api/courses/{other}/tutor", {"terms": "a = b"}).status == 403


# ---------------------------------------------------------------- T-13: PDF
def test_a_pdf_material_is_read_page_by_page(app_db, course):
    teacher, student = app_db.client("teacher"), app_db.client("student")
    r = upload(teacher, course, mk.material_pdf(), "transformator.pdf")
    assert r.status == 200, r.text
    rows = q("SELECT page, section, text FROM chunks WHERE material_id=? ORDER BY seq", (r.json["id"],))
    assert [x["page"] for x in rows] == [1, 2, 3] and rows[0]["section"] == "transformator › Səhifə 1"
    assert [x["text"] for x in rows] == mk.PDF_PAGES
    a = ask(student, course, "Transformatorun birinci dolağı nəyə qoşulur?")
    assert a["cites"][0]["loc"]["page"] == 2
    f = student.get(f"/api/materials/{r.json['id']}/file")
    assert f.status == 200 and f.body == mk.material_pdf() and "attachment" in f.headers["Content-Disposition"]


@pytest.mark.parametrize("name", sorted(mk.hostile_pdfs()))
def test_a_hostile_or_unreadable_pdf_is_a_translated_400_and_the_server_stays_well(app_db, course, name):
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss if resource else 0
    r = upload(app_db.client("teacher"), course, mk.hostile_pdfs()[name], f"{name}.pdf", lang="en")
    assert r.status == 400 and not re.search(r"[əğışçöü]", r.json["error"]), r.text
    assert app_db.client().get("/healthz").status == 200
    if resource:
        assert resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - peak < 64 * 1024, "the server's own memory did not grow (KiB)"
