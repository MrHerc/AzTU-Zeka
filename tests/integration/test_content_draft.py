"""Task 53, batch B (C-10, C-11): a teaching document drafted from the course's own materials, offline.

The source set is the course's current, uploaded materials: never another course's, the FAQ, a replaced version or a
document's own material (D-8, F6, SA-C29), in the panel's search, its «Əlavə et» and a draft alike. Every sentence a
draft writes is the material's, as written, under the citation of the section it came from; a topic the materials do
not hold is a gap; the safety section takes only a material's safety passage (D-17, SA-C14); a block the teacher
wrote, edited or confirmed stays (C-11); hidden characters never come through (SA-C19)."""
import json
import copy
import urllib.parse

import pytest

from tests.integration.contentfix import (COURSE, OTHER, SYLLABUS, chunks_of, drop_material, login, material, misquoted, publish_syllabus,
                                          q, run)
from tests.security.test_grade_integrity import traced
from zeka.modules.qa import service as qa

API = "/api/teaching-docs"
ABSENT_WEEK = {"week": 5, "topic": "Tranzistor gücləndiriciləri", "outcomes": ["N4"], "activity": ""}
WITH_ABSENT = {**SYLLABUS, "plan": [*SYLLABUS["plan"], ABSENT_WEEK],
               "outcomes": [*SYLLABUS["outcomes"], {"id": "N4", "text": "Gücləndirici sxemlərin iş rejimini təsvir edir", "bloom": "understand"}]}


@pytest.fixture(scope="module")
def head(app_db):
    return login(app_db, "teacher", "rauf")


@pytest.fixture(scope="module")
def syllabus(app_db):
    publish_syllabus(OTHER)
    return publish_syllabus(COURSE, WITH_ABSENT)


def new_doc(client, kind="lab_work", weeks=(1,), lab_no=1):
    r = client.post(f"{API}/courses/{COURSE}/docs", {"kind": kind, "weeks": list(weeks), "lab_no": lab_no})
    assert r.status == 201, r.text
    return r.json


def draft(client, doc, section=None, rev=None):
    body = {"rev": doc["rev"] if rev is None else rev}
    if section:
        body["section"] = section
    return client.post(f"{API}/{doc['doc']['id']}/draft", body)


def sec(doc, key):
    return next(s for s in doc["sections"] if s.get("key") == key)


def cited(sections) -> set[int]:
    return {b["cite"]["chunk_id"] for s in sections for b in s["blocks"] if b.get("cite")}


# ---------------------------------------------------------------- C-10: the source set
@pytest.fixture(scope="module")
def outsiders(app_db, head, syllabus):
    """A section of each kind a draft never takes, all on the lab work's own topic (Om qanunu)."""
    text = "# {t}\n\n## Om qanunu\nOm qanunu dövrə hissəsində cərəyan şiddəti, gərginlik və müqavimət arasındakı əlaqəni ifadə edir; {t} bunu belə yazır.\n"
    uid = head.user["id"]
    faq = material(COURSE, "Fənnin FAQ-ı", text.format(t="FAQ"), uid, filename=qa.FAQ_FILE)
    docm = material(COURSE, "Dərc olunmuş tədris sənədi", text.format(t="Sənəd"), uid, doc_id=10 ** 6)
    other = material(OTHER, "Başqa fənnin qeydləri", text.format(t="Başqa fənn"), uid)
    old = material(COURSE, "Köhnə konspekt", text.format(t="Köhnə konspekt"), uid)
    old_chunks = chunks_of(old)
    new = material(COURSE, "Yeni konspekt", "# Yeni konspekt\n\n## Qeyd\nBu versiya başqa məsələlərdən danışır və heç bir qanunu təkrar etmir.\n", uid)
    run("UPDATE materials SET replaces_id=? WHERE id=?", (old, new))     # the old one stays as a row, its sections too
    out = {"faq": chunks_of(faq), "doc": chunks_of(docm), "other": chunks_of(other), "replaced": old_chunks}
    yield out
    run("UPDATE materials SET replaces_id=NULL WHERE id=?", (new,))
    for m in (faq, docm, other, old, new):
        drop_material(m)


def test_the_panel_and_a_draft_never_take_another_course_the_faq_a_replaced_or_a_document_s_material(head, outsiders):
    doc = new_doc(head)
    found = head.get(f"{API}/{doc['doc']['id']}/sources?q=Om+qanunu").json["items"]
    assert found and all(x["chunk_id"] for x in found)
    bad = {i for ids in outsiders.values() for i in ids}
    assert not bad & {x["chunk_id"] for x in found}, found
    assert {x["material"] for x in found} <= {r["title"] for r in q("SELECT title FROM materials WHERE course_id=? AND doc_id IS NULL", (COURSE,))}
    out = draft(head, doc).json
    assert not bad & cited(out["sections"])
    theory = sec(out, "theory")["id"]
    for kind, ids in outsiders.items():                     # «Əlavə et» reads the section again: each is the missing one's 404
        r = head.post(f"{API}/{doc['doc']['id']}/sections/{theory}/quote", {"rev": out["rev"], "chunk_id": ids[0]})
        assert r.status == 404 and r.body == head.post(f"{API}/{doc['doc']['id']}/sections/{theory}/quote",
                                                        {"rev": out["rev"], "chunk_id": 10 ** 9}).body, kind
    traced(head, r, 404)


def test_quote_adds_the_section_as_a_marked_cited_block(head, syllabus):
    doc = new_doc(head)
    did = doc["doc"]["id"]
    hit = head.get(f"{API}/{did}/sources?q=Kirxhofun+birinci+qanunu").json["items"][0]
    assert hit["material"].startswith("Mühazirə 2") and hit["flag"] is None and len(hit["text"]) <= 600
    theory = sec(doc, "theory")["id"]
    r = head.post(f"{API}/{did}/sections/{theory}/quote", {"rev": doc["rev"], "chunk_id": hit["chunk_id"]})
    assert r.status == 200, r.text
    added = sec(r.json, "theory")["blocks"]
    assert added and all(b["origin"] == "material" and b["cite"]["chunk_id"] == hit["chunk_id"] and not b["checked"] for b in added)
    assert not misquoted(r.json["sections"])
    assert any(c["id"] == "marked" for c in head.get(f"{API}/{did}").json["checks"])
    for body in ({"rev": r.json["rev"]}, {"rev": r.json["rev"], "chunk_id": "x"}, {"rev": doc["rev"], "chunk_id": hit["chunk_id"]}):
        assert head.post(f"{API}/{did}/sections/{theory}/quote", body).status in (400, 404, 409), body
    assert head.post(f"{API}/{did}/sections/nosuch/quote", {"rev": r.json["rev"], "chunk_id": hit["chunk_id"]}).status == 404
    assert q("SELECT assisted FROM content_docs WHERE id=?", (did,))[0]["assisted"] == 1
    for bad in ("", "x", "a" * 201, "Om\u200bqanunu"):
        assert head.get(f"{API}/{did}/sources?q={urllib.parse.quote(bad)}").status == 400, bad


# ---------------------------------------------------------------- C-11: the offline draft
def test_every_sentence_of_a_draft_is_the_material_s_as_written_under_its_citation(head, syllabus):
    for kind, weeks in (("lab_work", [1]), ("lecture_notes", [3, 4]), ("guide", [1, 2])):
        doc = new_doc(head, kind=kind, weeks=weeks)
        r = draft(head, doc)
        assert r.status == 200, r.text
        out = r.json
        blocks = [b for s in out["sections"] for b in s["blocks"]]
        assert any(b["origin"] == "material" and b["type"] == "text" for b in blocks), kind
        assert not misquoted(out["sections"]), kind
        assert all(b.get("cite") for b in blocks if b["origin"] == "material" and b["type"] != "gap")
        assert out["engine"] == "offline" and out["rev"] == doc["rev"] + 1 and out["report"]
        mine = [s for s in out["sections"] if s["blocks"] and s["blocks"][0]["type"] == "outcomes"]
        assert all(s["blocks"][0] == sec(doc, s["key"])["blocks"][0] for s in mine), "the syllabus outcomes stay as published"
        v = q("SELECT data FROM content_versions WHERE doc_id=? ORDER BY version", (doc["doc"]["id"],))
        assert json.loads(v[0]["data"])["sections"] == doc["sections"], "the working copy is kept before a draft replaces it"
        assert q("SELECT assisted, llm FROM content_docs WHERE id=?", (doc["doc"]["id"],))[0] == {"assisted": 1, "llm": 0}


def test_a_topic_no_material_holds_is_a_gap_and_the_template_only(head, syllabus):
    doc = new_doc(head, kind="lecture_notes", weeks=[5])
    out = draft(head, doc).json
    drafted = {r["section"] for r in out["report"]}
    blocks = [b for s in out["sections"] if s["id"] in drafted for b in s["blocks"]]
    assert blocks and all(b["type"] == "gap" for b in blocks), blocks
    assert all(r["gap"] for r in out["report"])
    assert any(c["id"] == "gap" for c in head.get(f"{API}/{doc['doc']['id']}").json["checks"]), "a gap stops a submission"


def test_a_safety_section_takes_only_a_material_s_safety_passage(head, syllabus):
    doc = new_doc(head)
    safety = sec(doc, "safety")["id"]
    assert [b["type"] for b in sec(draft(head, doc, safety).json, "safety")["blocks"]] == ["gap"]
    mid = material(COURSE, "Laboratoriyada iş qaydaları", "# Laboratoriyada iş qaydaları\n\n## Texnika təhlükəsizliyi\nDövrəni yalnız müəllimin "
                   "icazəsi ilə qoşun. Ölçmədən əvvəl qurğunun gərginlikdən ayrıldığını yoxlayın.\n\n## Om qanunu haqqında\nOm qanunu dövrə "
                   "hissəsində cərəyan şiddəti, gərginlik və müqavimət arasındakı əlaqəni göstərir.\n", head.user["id"])
    try:
        doc = head.get(f"{API}/{doc['doc']['id']}").json
        out = draft(head, doc, safety).json
        blocks = sec(out, "safety")["blocks"]
        assert [b["type"] for b in blocks] == ["text"] and blocks[0]["cite"]["section"].endswith("Texnika təhlükəsizliyi"), blocks
        assert "Om qanunu" not in blocks[0]["text"] and not misquoted(out["sections"])
        # a section the teacher adds and names after safety is the same: only the safety passage, never the topic's
        sections = copy.deepcopy(out["sections"]) + [{"title": "Təhlükəsizlik qaydaları (əlavə)", "level": 1, "blocks": []}]
        saved = head.put(f"{API}/{doc['doc']['id']}", {"rev": out["rev"], "sections": sections}).json
        extra = saved["sections"][-1]
        out = draft(head, {"doc": doc["doc"], "rev": saved["rev"]}, extra["id"]).json
        assert [b["cite"]["section"] for b in out["sections"][-1]["blocks"]] == [blocks[0]["cite"]["section"]]
    finally:
        drop_material(mid)


def test_a_teacher_s_edited_or_confirmed_block_stays_and_a_new_draft_goes_below_it(head, syllabus):
    doc = new_doc(head)
    first = draft(head, doc).json
    theory = sec(first, "theory")
    sections = copy.deepcopy(first["sections"])
    t = next(s for s in sections if s["key"] == "theory")
    t["blocks"][0]["text"] = "Müəllimin öz cümləsi."
    t["blocks"].insert(0, {"type": "text", "text": "Müəllimin yeni bloku."})
    saved = head.put(f"{API}/{doc['doc']['id']}", {"rev": first["rev"], "sections": sections}).json
    kept = sec(saved, "theory")["blocks"]
    confirmed = kept[2]["id"]
    saved = head.post(f"{API}/{doc['doc']['id']}/blocks/{confirmed}/confirm", {"rev": saved["rev"]}).json
    again = draft(head, {"doc": doc["doc"], "rev": saved["rev"]}, theory["id"]).json
    blocks = sec(again, "theory")["blocks"]
    assert [b["id"] for b in blocks[:3]] == [kept[0]["id"], kept[1]["id"], confirmed], "kept blocks stay first, in their order"
    assert blocks[0]["origin"] == "teacher" and blocks[1]["edited"] and blocks[1]["text"] == "Müəllimin öz cümləsi."
    assert not {b["id"] for b in blocks[3:]} & {b["id"] for b in theory["blocks"]}, "unconfirmed blocks of the last draft are replaced"
    assert len(blocks) - 3 == len(theory["blocks"]), "the same material gives the same draft, once"
    assert sec(again, "assessment") == sec(first, "assessment"), "the template's rubric is never redrafted"


def test_a_draft_refuses_a_stale_revision_a_section_it_does_not_fill_and_a_reader(head, syllabus, app_db):
    doc = new_doc(head)
    before = q("SELECT work, rev FROM content_docs WHERE id=?", (doc["doc"]["id"],))
    r = draft(head, doc, rev=doc["rev"] + 5)
    assert r.status == 409 and r.json["code"] == "stale"
    for key in ("aim", "assessment", "report", "tables"):
        r = draft(head, doc, sec(doc, key)["id"])
        assert r.status == 409 and r.json["code"] == "not_drafted", key
        assert head.post(f"{API}/{doc['doc']['id']}/sections/{sec(doc, key)['id']}/assist", {"rev": doc["rev"]}).json["code"] == "not_drafted"
    assert draft(head, doc, "nosuch").status == 404
    assert draft(head, doc, 5).status == 404
    assert q("SELECT work, rev FROM content_docs WHERE id=?", (doc["doc"]["id"],)) == before
    stranger = login(app_db, "teacher", "leyla")
    assert stranger.post(f"{API}/{doc['doc']['id']}/draft", {"rev": doc["rev"]}).status == 404
    assert app_db.client("dept_head").post(f"{API}/{doc['doc']['id']}/draft", {"rev": doc["rev"]}).status == 403
    assert stranger.get(f"{API}/{doc['doc']['id']}/sources?q=Om").status == 404


def test_hidden_characters_of_a_material_never_reach_a_draft(head, syllabus):
    mid = material(COURSE, "Gizli simvollu qeyd", "# Gizli simvollu qeyd\n\n## Om qanunu\nOm qanunu\u200b dövrə hissəsində cərəyan şiddəti\u202e, "
                   "gərginlik və müqavimət arasındakı əlaqəni ifadə edir.\n", head.user["id"])
    try:
        doc = new_doc(head)
        hit = next(x for x in head.get(f"{API}/{doc['doc']['id']}/sources?q=Om+qanunu").json["items"] if x["material"] == "Gizli simvollu qeyd")
        out = head.post(f"{API}/{doc['doc']['id']}/sections/{sec(doc, 'theory')['id']}/quote", {"rev": doc["rev"], "chunk_id": hit["chunk_id"]}).json
        text = " ".join(b.get("text", "") for s in out["sections"] for b in s["blocks"])
        assert "\u200b" not in text and "\u202e" not in text and "Om qanunu dövrə" in text
        assert head.put(f"{API}/{doc['doc']['id']}", {"rev": out["rev"], "sections": out["sections"]}).status == 200, "a clean copy saves"
    finally:
        drop_material(mid)


# ---------------------------------------------------------------- the browser walk's findings (2026-12-22)
def test_a_draft_quotes_a_section_from_its_start_and_in_order(head, syllabus):
    """WALK-C-1: the sentences nearest the topic's words were picked: the note on a law came without the law."""
    mid = material(COURSE, "Kirxhof mühazirəsi", "# Kirxhof mühazirəsi\n\n## Kirxhof qanunları\nHər düyündə cərəyanların cəbri cəmi sıfırdır. "
                   "Hər qapalı konturda gərginliklərin cəbri cəmi EHQ-lərin cəminə bərabərdir. Bu iki ifadə Kirxhof qanunları adlanır. "
                   "Kirxhof qanunları budaqlanmış dövrələrin təhlilində istifadə olunur.\n", head.user["id"])
    try:
        doc = new_doc(head, kind="lecture_notes", weeks=[2])
        out = draft(head, doc, sec(doc, "w2.text")["id"]).json
        text = next(b["text"] for b in sec(out, "w2.text")["blocks"] if b["type"] == "text" and b["cite"]["material"] == "Kirxhof mühazirəsi")
        assert text.startswith("Hər düyündə cərəyanların cəbri cəmi sıfırdır. Hər qapalı konturda"), text
    finally:
        drop_material(mid)


@pytest.mark.parametrize(("plain", "tex"), [
    ("u_C(t) = U · (1 − e^(−t/τ))", "u_C(t) = U · (1 − e^{−t/τ})"), ("x_(n+1) = f(x_(n))", "x_{n+1} = f(x_{n})"),
    ("a^((b+c)/d) + (e)", "a^{(b+c)/d} + (e)"), ("a^(b", "a^(b"), ("I = U / R", "I = U / R")])
def test_a_power_in_round_brackets_is_one_group(plain, tex):
    """WALK-C-6: «e^(−t/τ)» was drawn with only its bracket raised."""
    from zeka.modules.content import draft as module
    assert module._braced(plain) == tex


def test_a_guide_s_glossary_has_the_terms_of_every_week(head):
    """WALK-C-9: the first weeks' sections filled the search and only two lists of terms were read."""
    from tests.integration.contentfix import publish_syllabus as publish
    names = ("diod", "tranzistor", "triqqer", "sayğac", "dekoder", "multipleksor", "registr", "komparator", "oscillator", "rezonator",
             "stabilizator", "modulyator", "detektor", "invertor", "transformator")
    plan = [{"week": i, "topic": f"{n.capitalize()} qurğuları", "outcomes": ["N1"], "activity": ""} for i, n in enumerate(names, 1)]
    mids = [material(COURSE, f"Mühazirə {n}", f"# Mühazirə {n}\n\n## {n.capitalize()} qurğuları\n{n.capitalize()} qurğuları sxemlərdə tətbiq olunur.\n\n"
                     f"## Əsas anlayışlar\n**{n.capitalize()}** — elektrik siqnalını emal edən {n} elementidir.\n", head.user["id"]) for n in names]
    try:
        publish(COURSE, {**SYLLABUS, "plan": plan})
        doc = new_doc(head, kind="guide", weeks=list(range(1, 16)))
        out = draft(head, doc, sec(doc, "glossary")["id"]).json
        text = "\n".join(b.get("text", "") for b in sec(out, "glossary")["blocks"])
        assert [n for n in names if f"{n.capitalize()} — " not in text] == []
    finally:
        publish(COURSE, WITH_ABSENT)
        for m in mids:
            drop_material(m)


def test_the_sources_panel_shows_text_not_markdown(head, syllabus):
    """WALK-C-11."""
    mid = material(COURSE, "Nişanlı qeydlər", "# Nişanlı qeydlər\n\n## Keçid prosesi\n**Keçid prosesi** — `RC` dövrəsində rejimin dəyişməsidir.\n\n"
                   "> u = U\n", head.user["id"])
    try:
        items = head.get(f"{API}/{new_doc(head)['doc']['id']}/sources?q={urllib.parse.quote('keçid prosesi')}").json["items"]
        text = next(x["text"] for x in items if x["material"] == "Nişanlı qeydlər")
        assert text.startswith("Keçid prosesi — RC dövrəsində") and not set("*`>") & set(text), text
    finally:
        drop_material(mid)
