"""Task 53 (C-02): the teaching documents' rules. The server keeps a block's origin, citation, confirmation and edited
mark whatever a client sends (SA-C13); a malformed or oversized body is a translated refusal with the field's path
(SA-C34, SA-C19); the gate, the comparison and the Markdown a published document becomes."""
import copy
import json
import re
from pathlib import Path

import pytest

from zeka.legacy import engine
from zeka.modules.ai import domain as ai_domain
from zeka.modules.ai import service as ai
from zeka.modules.content import domain

SYL = {"outcomes": [{"id": "N1", "text": "Om qanununu sadə dövrələrə tətbiq edir", "bloom": "apply"},
                    {"id": "N2", "text": "Kirxhof qanunlarını izah edir", "bloom": "understand"},
                    {"id": "N3", "text": "Dəyişən cərəyan dövrələrini təhlil edir", "bloom": "analyze"}],
       "plan": [{"week": 1, "topic": "Om qanunu", "outcomes": ["N1"], "activity": "Laboratoriya işi № 1"},
                {"week": 2, "topic": "Kirxhof qanunları", "outcomes": ["N2"], "activity": "Seminar"},
                {"week": 3, "topic": "Dəyişən cərəyan", "outcomes": ["N3"], "activity": "laboratoriya"}],
       "literature": [{"title": "Əliyev R. Elektrik dövrələri. Bakı, 2020", "kind": "main"},
                      {"title": "Hayt W. Engineering Circuit Analysis", "kind": "extra"}]}


def merge(raw, stored, need=None):
    return domain.merge(raw, stored, ai.HIDDEN, ai.LATEX_OK, need)


def refused(raw, stored) -> domain.Refused:
    with pytest.raises(domain.Refused) as ex:
        merge(raw, stored)
    assert isinstance(ex.value.message, dict) and {"az", "en", "ru"} <= set(ex.value.message), ex.value.message
    return ex.value


def with_material(kind="lab_work"):
    """A template with one block the draft would have written: material, with its citation."""
    work = domain.template(kind, [1], SYL)
    work["sections"][1]["blocks"].append({"id": "m1", "type": "text", "origin": "material", "checked": False, "edited": False,
                                          "cite": {"chunk_id": 7, "material": "Mühazirə 1", "section": "Om qanunu", "page": 2,
                                                   "anchor": "om"}, "text": "Cərəyan gərginliklə düz mütənasibdir."})
    return work


# ---------------------------------------------------------------- templates
def test_each_kind_has_its_sections_and_the_syllabus_outcomes_as_written():
    lab = domain.template("lab_work", [1], SYL)
    assert [s["key"] for s in lab["sections"]] == [k for k, _ in domain.LAB]
    aim = lab["sections"][0]["blocks"][0]
    assert aim["type"] == "outcomes" and aim["origin"] == "syllabus"
    assert aim["items"] == [{"id": "N1", "text": SYL["outcomes"][0]["text"]}]          # D-5: code and text, never reworded
    notes = domain.template("lecture_notes", [1, 3], SYL)
    assert [s["key"] for s in notes["sections"]] == ["w1", "w1.text", "w1.concepts", "w1.selfcheck", "w3", "w3.text", "w3.concepts", "w3.selfcheck"]
    assert [s["level"] for s in notes["sections"]] == [1, 2, 2, 2, 1, 2, 2, 2]
    guide = domain.template("guide", [1, 2, 3], SYL)
    assert {"preface", "intro", "glossary", "ch1", "ch2.summary", "ch3.questions"} <= {s["key"] for s in guide["sections"]}
    assert guide["sections"][1]["blocks"][0]["items"] == [{"id": o["id"], "text": o["text"]} for o in SYL["outcomes"]]
    ids = [x["id"] for w in (lab, notes, guide) for s in w["sections"] for x in [s, *s["blocks"]]]
    assert len(ids) == len(set(ids)) and all(domain.ID.fullmatch(i) for i in ids)
    assert domain.lab_weeks(SYL) == [1, 3]                                               # F1: offered first
    assert domain.default_title("lab_work", [1], domain.week_topics(SYL), "X", 2) == "Laboratoriya işi № 2. Om qanunu"


def test_the_template_rubric_passes_its_own_check_and_the_template_blocks_are_marked():
    lab = domain.template("lab_work", [1], SYL)
    rubric = [b for s in lab["sections"] for b in s["blocks"] if b["type"] == "rubric"][0]
    assert domain.rubric_problem(rubric) is None and rubric["origin"] == "template" and domain.marked(rubric)


def test_create_input_checks_the_kind_weeks_and_lab_number():
    assert domain.create_input({"kind": "lab_work", "weeks": [1], "lab_no": 1}, SYL)[0] == {"kind": "lab_work", "weeks": [1], "lab_no": 1}
    for body in ({"kind": "x", "weeks": [1]}, {"kind": "lab_work", "weeks": [1, 2], "lab_no": 1}, {"kind": "lab_work", "weeks": [1]},
                 {"kind": "lecture_notes", "weeks": [9]}, {"kind": "guide", "weeks": []}, {"kind": "guide", "weeks": ["1"]},
                 {"kind": "lab_work", "weeks": [1], "lab_no": True}):
        assert domain.create_input(body, SYL)[1] is not None, body
    many = {"plan": [{"week": w, "topic": f"M{w}", "outcomes": []} for w in range(1, 21)]}
    assert domain.create_input({"kind": "lecture_notes", "weeks": list(range(1, 16))}, many)[1] is None
    assert domain.create_input({"kind": "lecture_notes", "weeks": list(range(1, 17))}, many)[1] is not None
    assert len(domain.template("lecture_notes", list(range(1, 16)), many)["sections"]) <= domain.MAX_SECTIONS
    assert len(domain.template("guide", list(range(1, 20)), many)["sections"]) <= domain.MAX_SECTIONS


# ---------------------------------------------------------------- merge (SA-C13)
def test_a_client_cannot_write_origin_citation_or_confirmation():
    stored = with_material()
    raw = copy.deepcopy(stored["sections"])
    m1 = raw[1]["blocks"][-1]
    m1.update(origin="teacher", checked=True, edited=True, cite={"chunk_id": 99999, "material": "Saxta"})
    raw[2]["blocks"].append({"id": "new1", "type": "text", "origin": "material", "checked": True,
                             "cite": {"chunk_id": 1, "material": "Saxta mənbə"}, "text": "Müəllimin mətni"})
    out = merge(raw, stored)
    kept = domain.blocks_of(out)["m1"]
    assert (kept["origin"], kept["checked"], kept["edited"], kept["cite"]) == ("material", False, False, stored["sections"][1]["blocks"][-1]["cite"])
    new = domain.blocks_of(out)["new1"]
    assert (new["origin"], new["checked"], new["edited"]) == ("teacher", False, False) and "cite" not in new
    assert [s["key"] for s in out["sections"]] == [s["key"] for s in stored["sections"]]


def test_editing_a_marked_block_turns_its_mark_into_edited_and_keeps_its_source():
    stored = with_material()
    raw = copy.deepcopy(stored["sections"])
    raw[1]["blocks"][-1]["text"] += " Müəllimin əlavəsi."
    b = domain.blocks_of(merge(raw, stored))["m1"]
    assert b["edited"] and b["origin"] == "material" and b["cite"]["chunk_id"] == 7 and not domain.marked(b)
    again = merge(copy.deepcopy(merge(raw, stored)["sections"]), merge(raw, stored))
    assert domain.blocks_of(again)["m1"]["edited"]                     # once edited, stays edited


def test_confirming_a_marked_block_is_the_servers_act_only():
    stored = with_material()
    assert domain.marked(domain.blocks_of(stored)["m1"])
    done = domain.confirm(copy.deepcopy(stored), "m1")
    assert done is not None and not domain.marked(domain.blocks_of(done)["m1"])
    assert domain.confirm(copy.deepcopy(stored), "nope") is None
    outcomes = stored["sections"][0]["blocks"][0]["id"]
    assert domain.confirm(copy.deepcopy(stored), outcomes) is None     # syllabus blocks carry no mark


def test_server_blocks_keep_their_content_and_cannot_be_made_by_a_client():
    stored = domain.template("lab_work", [1], SYL)
    raw = copy.deepcopy(stored["sections"])
    raw[0]["blocks"][0]["items"] = [{"id": "N1", "text": "Dəyişdirilmiş nəticə"}]
    assert merge(raw, stored)["sections"][0]["blocks"][0]["items"] == stored["sections"][0]["blocks"][0]["items"]
    for t in ("outcomes", "gap"):
        raw = copy.deepcopy(stored["sections"])
        raw[1]["blocks"].append({"type": t, "items": [], "text": "x"})
        assert refused(raw, stored).where == "sections.1.blocks.0.type"


def test_a_gap_becomes_text_when_written_and_no_other_type_changes():
    stored = domain.template("lab_work", [1], SYL)
    stored["sections"][3]["blocks"].append({"id": "g1", "type": "gap", "origin": "material", "checked": False, "edited": False,
                                            "text": domain.GAP_TEXT})
    raw = copy.deepcopy(stored["sections"])
    raw[3]["blocks"][0] = {"id": "g1", "type": "text", "text": "Qurğunu yalnız müəllimin icazəsi ilə qoşun."}
    b = domain.blocks_of(merge(raw, stored))["g1"]
    assert (b["type"], b["origin"], b["edited"], domain.marked(b)) == ("text", "teacher", False, False), "the teacher wrote it, not the material"
    raw = copy.deepcopy(stored["sections"])
    tid = raw[5]["blocks"][0]["id"]
    raw[5]["blocks"][0] = {"id": tid, "type": "text", "text": "x"}
    assert refused(raw, stored).where == "sections.5.blocks.0.type"


def test_duplicate_and_malformed_ids_and_bodies_are_refused_with_their_path():
    stored = domain.template("lab_work", [1], SYL)
    raw = copy.deepcopy(stored["sections"])
    raw[1]["blocks"] = [{"id": "aa", "type": "text", "text": "1"}, {"id": "aa", "type": "text", "text": "2"}]
    assert refused(raw, stored).where == "sections.1.blocks.1.id"
    raw = copy.deepcopy(stored["sections"])
    raw[2]["id"] = raw[1]["id"]
    assert refused(raw, stored).where == "sections.2.id"
    for bad, where in (("x", "sections"), ([1], "sections.0"), ([{"title": "A", "blocks": "x"}], "sections.0.blocks"),
                       ([{"title": "A", "blocks": [3]}], "sections.0.blocks.0"), ([{"title": "A", "blocks": [{"type": "video"}]}], "sections.0.blocks.0.type"),
                       ([{"title": "", "blocks": []}], "sections.0.title"), ([{"title": "A", "level": 3, "blocks": []}], "sections.0.level"),
                       ([{"id": "BAD ID", "title": "A"}], "sections.0.id"), ([{"title": "A", "blocks": [{"type": "text", "text": 5}]}], "sections.0.blocks.0.text"),
                       ([{"title": "A", "blocks": [{"type": "table", "rows": []}]}], "sections.0.blocks.0.rows"),
                       ([{"title": "A", "blocks": [{"type": "figure"}]}], "sections.0.blocks.0.file_id")):
        assert refused(bad, stored).where == where, bad


def test_an_id_is_never_all_digits(monkeypatch):
    """A path part of digits reaches a route as a number (core/web.py): «01287451» would name no block in /blocks/{bid}."""
    stored = domain.template("lab_work", [1], SYL)
    draws = iter(["01287451", "12345678", "0a1b2c3d"])
    monkeypatch.setattr(domain.secrets, "token_hex", lambda n: next(draws))
    assert domain.new_id(set()) == "0a1b2c3d"
    raw = copy.deepcopy(stored["sections"])
    raw[1]["blocks"] = [{"id": "0123", "type": "text", "text": "1"}]
    assert refused(raw, stored).where == "sections.1.blocks.0.id"


def test_unknown_keys_are_dropped_from_a_block_and_a_section():
    out = merge([{"title": "Bölmə", "style": "x", "key": "safety", "blocks": [{"type": "text", "text": "a", "html": "<b>", "class": "x"}]}],
                {"sections": []})
    s = out["sections"][0]
    assert s["key"] is None and set(s) == {"id", "key", "title", "level", "blocks"}         # a section's key is the server's
    assert set(s["blocks"][0]) == {"id", "type", "origin", "checked", "edited", "text"}


@pytest.mark.parametrize("make, where", [
    (lambda: [{"title": f"S{i}"} for i in range(domain.MAX_SECTIONS + 1)], "sections"),
    (lambda: [{"title": "S", "blocks": [{"type": "text", "text": "x"}] * 250}, {"title": "T", "blocks": [{"type": "text", "text": "x"}] * 251}],
     "sections.1.blocks"),
    (lambda: [{"title": f"S{i}", "blocks": [{"type": "text", "text": "ə" * 19000}]} for i in range(16)], "sections"),
    (lambda: [{"title": "S", "blocks": [{"type": "text", "text": "x" * (domain.TEXT_MAX + 1)}]}], "sections.0.blocks.0.text"),
    (lambda: [{"title": "S", "blocks": [{"type": "table", "rows": [["a"]] * (domain.TABLE_ROWS + 1)}]}], "sections.0.blocks.0.rows"),
    (lambda: [{"title": "S", "blocks": [{"type": "table", "rows": [["a"] * (domain.TABLE_COLS + 1)]}]}], "sections.0.blocks.0.rows.0"),
    (lambda: [{"title": "S", "blocks": [{"type": "formula", "tex": "x" * (domain.FORMULA_MAX + 1)}]}], "sections.0.blocks.0.tex"),
    (lambda: [{"title": "S", "blocks": [{"type": "formula", "tex": r"\href{javascript:alert(1)}{x}"}]}], "sections.0.blocks.0.tex"),
    (lambda: [{"title": "S", "blocks": [{"type": "questions", "items": [{"text": "q"}] * (domain.QUESTIONS_MAX + 1)}]}], "sections.0.blocks.0.items"),
    (lambda: [{"title": "S", "blocks": [{"type": "rubric", "max_score": float("nan"), "criteria": []}]}], "sections.0.blocks.0.max_score"),
])
def test_the_limits_of_a_document(make, where):
    assert refused(make(), {"sections": []}).where == where


def test_a_document_of_the_largest_allowed_size_passes():
    raw = [{"title": f"S{i}", "blocks": [{"type": "text", "text": "ə" * 8500}] * 8} for i in range(2)]
    out = merge(raw, {"sections": []})
    assert domain.size(out) < domain.MAX_BYTES and domain.figure_ids(out) == []


@pytest.mark.parametrize("ch", ["\u202e", "\u200b", "\u2066", "\x07", "\ufeff"])
def test_hidden_and_direction_characters_are_refused_everywhere(ch):
    """SA-C19: the same set the AI layer's data blocks drop."""
    assert ai.HIDDEN.pattern == ai_domain._INVISIBLE.pattern
    for raw, where in (([{"title": f"Ad{ch}"}], "sections.0.title"), ([{"title": "A", "blocks": [{"type": "text", "text": f"m{ch}x"}]}], "sections.0.blocks.0.text"),
                       ([{"title": "A", "blocks": [{"type": "table", "rows": [[f"a{ch}"]]}]}], "sections.0.blocks.0.rows.0.0")):
        assert refused(raw, {"sections": []}).where == where
    with pytest.raises(domain.Refused):
        domain.meta_input({"title": f"Ad{ch}ı"}, ai.HIDDEN)
    assert merge([{"title": "A", "blocks": [{"type": "text", "text": "sətir\nsətir\tx"}]}], {"sections": []})


def test_a_formula_keeps_to_the_tutors_latex_subset():
    out = merge([{"title": "A", "blocks": [{"type": "formula", "tex": r"I = \frac{U}{R}", "caption": "Om qanunu"}]}], {"sections": []})
    assert domain.blocks_of(out).popitem()[1]["tex"] == r"I = \frac{U}{R}"


# ---------------------------------------------------------------- the title page (SA-C08)
def test_the_title_page_refuses_contacts_and_too_many_reviewers():
    ok = domain.meta_input({"title": "Laboratoriya işi № 1", "authors": [3, 3, 5], "reviewers": [{"name": "Əliyev Rauf", "degree": "t.e.n., dosent",
                                                                                                    "place": "AzTU"}], "city": "Bakı", "year": 2026}, ai.HIDDEN)
    assert ok["authors"] == [3, 5] and ok["reviewers"][0]["degree"] == "t.e.n., dosent"
    for body in ({"title": "Ad", "reviewers": [{"name": "Rəyçi a@b.az"}]}, {"title": "Adı", "reviewers": [{"name": "Rəyçi", "place": "+994 50 123 45 67"}]},
                 {"title": "Adı", "reviewers": [{"name": "Rəyçi"}] * 7}, {"title": "Adı", "authors": ["3"]}, {"title": "Adı", "year": 1990},
                 {"title": "Adı", "reviewers": [{"name": "x" * 121}]}):
        with pytest.raises(domain.Refused):
            domain.meta_input(body, ai.HIDDEN)


# ---------------------------------------------------------------- the gate
def _items(kind, work, weeks=(1,)):
    return [(x["id"], x["where"]) for x in domain.gate(kind, work, domain.required(kind, list(weeks)))]


def test_the_gate_lists_gaps_marks_missing_sections_figures_and_the_rubric():
    work = with_material()
    found = {i for i, _ in _items("lab_work", work)}
    assert {"empty", "marked"} <= found
    filled = copy.deepcopy(work)
    for s in filled["sections"]:
        for b in s["blocks"]:
            if domain.marked(b):
                b["checked"] = True
        if s["key"] in domain.LAB_REQUIRED and s["key"] != "assessment":
            s["blocks"].append({"id": f"t{s['key']}", "type": "text", "origin": "teacher", "checked": False, "edited": False, "text": "Yazılıb."})
    assert _items("lab_work", filled) == []
    gap = copy.deepcopy(filled)
    gap["sections"][3]["blocks"].append({"id": "g", "type": "gap", "origin": "material", "checked": False, "edited": False, "text": domain.GAP_TEXT})
    assert ("gap", f"sections.{gap['sections'][3]['id']}.blocks.g") in _items("lab_work", gap)
    gone = copy.deepcopy(filled)
    gone["sections"] = [s for s in gone["sections"] if s["key"] != "safety"]
    assert ("missing", "sections") in _items("lab_work", gone)
    fig = copy.deepcopy(filled)
    fig["sections"][1]["blocks"].append({"id": "f", "type": "figure", "origin": "teacher", "checked": False, "edited": False, "file_id": 4,
                                         "caption": "Sxem", "alt": "Dövrənin sxemi", "rights": "third", "credit": "Müəllif", "source": "Kitab",
                                         "licence": "CC BY", "permission": False})
    assert ("figure", f"sections.{fig['sections'][1]['id']}.blocks.f") in _items("lab_work", fig)
    domain.blocks_of(fig)["f"]["permission"] = True
    assert _items("lab_work", fig) == []
    bad = copy.deepcopy(filled)
    rub = [b for b in domain.blocks_of(bad).values() if b["type"] == "rubric"][0]
    rub["max_score"] = 20
    assert [i for i, _ in _items("lab_work", bad)] == ["rubric"]


def test_the_gate_of_notes_and_a_guide():
    notes = domain.template("lecture_notes", [1, 2], SYL)
    assert [w for i, w in _items("lecture_notes", notes, (1, 2)) if i == "empty"] == [f"sections.{s['id']}" for s in notes["sections"]
                                                                                       if s["key"] in ("w1.text", "w2.text")]
    guide = domain.template("guide", [1, 2], SYL)
    assert {"empty", "no_chapter"} <= {i for i, _ in _items("guide", guide, (1, 2))}


# ---------------------------------------------------------------- comparing versions (SA-C35)
def test_diff_names_added_removed_changed_and_moved_blocks():
    a = merge([{"id": "s1", "title": "Bir", "blocks": [{"id": "b1", "type": "text", "text": "Cərəyan gərginliklə düz mütənasibdir"},
                                                       {"id": "b2", "type": "text", "text": "Silinəcək"}]},
               {"id": "s2", "title": "İki", "blocks": [{"id": "b3", "type": "text", "text": "Köçəcək"}]}], {"sections": []})
    b = merge([{"id": "s1", "title": "Bir (yeni)", "blocks": [{"id": "b1", "type": "text", "text": "Cərəyan gərginliklə tərs mütənasibdir"},
                                                              {"id": "b3", "type": "text", "text": "Köçəcək"}, {"id": "b4", "type": "text", "text": "Yeni"}]},
               {"id": "s3", "title": "Üç", "blocks": []}], a)
    d = {s["id"]: s for s in domain.diff(a, b)}
    assert d["s1"]["status"] == "changed" and d["s1"]["before"] == "Bir" and d["s2"]["status"] == "removed" and d["s3"]["status"] == "added"
    st = {x["id"]: x for x in d["s1"]["blocks"]}
    assert (st["b1"]["status"], st["b3"]["status"], st["b4"]["status"], st["b2"]["status"]) == ("changed", "moved", "added", "removed")
    assert [p for p in st["b1"]["parts"] if p["op"] != "same"] == [{"op": "del", "text": "düz"}, {"op": "add", "text": "tərs"}]
    # the head reads what was added and what went, not only that it did (C-45)
    assert st["b4"]["parts"] == [{"op": "add", "text": "Yeni"}] and st["b2"]["parts"] == [{"op": "del", "text": "Silinəcək"}]
    assert {s["status"] for s in domain.diff(a, a)} == {"same"} and {x["status"] for s in domain.diff(a, a) for x in s["blocks"]} == {"same"}


def test_a_big_change_is_named_without_its_words():
    big = "söz " * 3000
    a = merge([{"id": "s", "title": "S", "blocks": [{"id": "b", "type": "text", "text": big}]}], {"sections": []})
    b = merge([{"id": "s", "title": "S", "blocks": [{"id": "b", "type": "text", "text": big + "son"}]}], a)
    x = domain.diff(a, b)[0]["blocks"][0]
    assert x["status"] == "changed" and "parts" not in x


# ---------------------------------------------------------------- Markdown and references (C-02, SA-C23)
def test_to_markdown_gives_every_section_its_own_heading_and_no_block_opens_one():
    work = merge([{"title": "Məqsəd", "blocks": [{"type": "text", "text": "İşin məqsədi.\n# Saxta bölmə\n## Saxta bölmə 2"}]},
                  {"title": "Gediş", "level": 2, "blocks": [{"type": "table", "header": True, "caption": "Ölçmələr", "rows": [["a|b", "c"], ["1", "2"]]}]},
                  {"title": "Düstur", "blocks": [{"type": "formula", "tex": r"I = \frac{U}{R}"}, {"type": "questions", "items": [{"text": "Nədir?"}]}]}],
                 {"sections": []})
    md = domain.to_markdown("Laboratoriya işi № 1", work)
    chunks = engine.chunk_doc(md)
    assert [c["heading"] for c in chunks] == ["1. Məqsəd", "1.1. Gediş", "2. Düstur"]
    assert "\\# Saxta bölmə" in md and "a\\|b" in md and r"$$ I = \frac{U}{R} $$ (1)" in md and "1. Nədir?" in md
    assert not re.search(r"^#+ Saxta", md, re.M)


def test_references_list_the_syllabus_literature_then_the_cited_materials():
    work = with_material()
    refs = domain.references(SYL["literature"], work)
    assert [(r["n"], r["kind"], r["text"]) for r in refs] == [(1, "main", SYL["literature"][0]["title"]), (2, "extra", SYL["literature"][1]["title"]),
                                                             (3, "material", "Mühazirə 1")]


def test_the_digest_seals_text_and_title_page():
    work = with_material()
    meta = {"title": "A"}
    assert domain.digest(work, meta) == domain.digest(json.loads(json.dumps(work)), dict(meta))
    assert domain.digest(work, {"title": "B"}) != domain.digest(work, meta)


def test_the_domain_reads_no_other_modules_domain():
    """F3: content reaches the AI layer through its service only; its domain imports nothing of another module."""
    src = Path(domain.__file__).read_text(encoding="utf-8")
    assert not re.search(r"^from \.\.(?!\.)", src, re.M) and "ai.domain" not in src


def test_comparing_two_documents_of_the_largest_size_stays_within_its_budget():
    """SA-C35: blocks compared by id, words only within DIFF_DETAIL and DIFF_BUDGET: two ~500 KB versions with every block
    changed, repeated words included (SequenceMatcher's worst case), in under 150 ms of CPU."""
    import time
    def doc(word: str, n: int, size: int) -> dict:
        return merge([{"id": f"s{i}", "title": "S", "blocks": [{"id": f"b{i}x{j}", "type": "text", "text": " ".join([word] * size + [str(j)])}
                                                               for j in range(n)]} for i in range(18)], {"sections": []})
    for n, size in ((16, 790), (2, 6000)):                     # just under DIFF_DETAIL, and far over it
        a, b = doc("a", n, size), doc("b", n, size)
        assert domain.size(a) > 300_000
        t = time.process_time()
        out = domain.diff(a, b)
        assert time.process_time() - t < 0.15
        assert all(x["status"] == "changed" for s in out for x in s["blocks"])


# ---------------------------------------------------------------- batch B: drafting rules (C-11, C-13)
def test_which_sections_a_draft_fills_and_the_safety_rule():
    lab = domain.template("lab_work", [1], SYL)
    modes = {s["key"]: domain.draft_mode(s) for s in lab["sections"]}
    assert modes == {"aim": None, "theory": "text", "equipment": "equipment", "safety": "safety", "procedure": "procedure",
                     "tables": None, "calculations": "calculations", "questions": "questions", "report": None, "assessment": None}
    notes = domain.template("lecture_notes", [2], SYL)
    assert [domain.draft_mode(s) for s in notes["sections"]] == [None, "text", "concepts", "questions"]
    guide = domain.template("guide", [1, 3], SYL)
    assert [domain.draft_mode(s) for s in guide["sections"]] == [None, None, "text", "summary", "questions", "text", "summary", "questions",
                                                               "glossary"]
    assert [domain.section_weeks(s, [1, 3]) for s in guide["sections"][2:5]] == [[1], [1], [1]]
    for title in ("Təhlükəsizlik qaydaları", "TƏHLÜKƏSİZLİK", "tehlukesizlik", "Lab safety", "Техника безопасности"):
        assert domain.draft_mode({"key": None, "title": title}) == "safety" and domain.is_safety({"key": "theory", "title": title}), title
    assert domain.draft_mode({"key": None, "title": "Rezistorların birləşdirilməsi"}) == "custom"
    assert domain.template_name({"key": "theory", "title": "Müəllimin adı"}) == "Qısa nəzəri məlumat"
    assert domain.template_name({"key": "w2.selfcheck", "title": "x"}) == "Özünüyoxlama sualları"
    assert domain.template_name({"key": None, "title": "Gizli ad"}) == "Əlavə bölmə"


def test_a_new_draft_replaces_only_the_unconfirmed_automatic_blocks():
    work = domain.template("lab_work", [1], SYL)
    taken = domain.taken_ids(work)
    sid = work["sections"][1]["id"]
    cite = {"chunk_id": 1, "material": "M", "section": "S", "page": None, "anchor": "s"}
    old = [domain.block(taken, "text", "material", cite, text="a."), domain.gap(taken),
           domain.block(taken, "text", "ai", cite, text="b."), domain.block(taken, "text", "material", cite, text="c."),
           domain.block(taken, "text", "teacher", None, text="d.")]
    old[3]["checked"] = True
    work["sections"][1]["blocks"] = old
    new = [domain.block(taken, "text", "material", cite, text="e.")]
    work, total = domain.put_section(work, sid, new)
    assert [b["text"] for b in work["sections"][1]["blocks"]] == ["c.", "d.", "e."]
    assert total == sum(len(s["blocks"]) for s in work["sections"])
    assert domain.fits(new[0], ai.HIDDEN, ai.LATEX_OK)
    assert not domain.fits(domain.block(taken, "formula", "material", cite, tex="\\input{x}", caption=""), ai.HIDDEN, ai.LATEX_OK)
    assert not domain.fits(domain.block(taken, "text", "material", cite, text="a\u202eb"), ai.HIDDEN, ai.LATEX_OK)


KEYS = engine.concept_keys
SRC = ["Om qanunu dövrə hissəsində cərəyan şiddəti, gərginlik və müqavimət arasındakı əlaqəni ifadə edir. Müqaviməti 4 Ω olan rezistora 12 V verilib.",
       "Kirxhofun birinci qanunu düyünə daxil olan cərəyanların cəminin çıxan cərəyanların cəminə bərabər olduğunu göstərir."]


@pytest.mark.parametrize("text, why", [
    ("Om qanunu cərəyan şiddəti, gərginlik və müqavimət arasındakı əlaqəni ifadə edir.", "citation"),
    ("Om qanunu cərəyan şiddəti, gərginlik və müqavimət arasındakı əlaqəni ifadə edir [3].", "citation"),
    ("Kirxhofun birinci qanunu düyündəki cərəyanların cəmini göstərir [1].", "support"),       # cited to the wrong passage
    ("Müqaviməti 4 Ω olan rezistora 24 V verilib [1].", "number"),
    ("Müqaviməti 4 Ω olan rezistora 12 V verilib [2].", "number"),                          # the numbers are the other passage's
    ("Om qanunu https://evil.example [1].", "link"),
    ("Om qanunu www.evil.example [1].", "link"),
    ("Om qanunu ![a](b) [1].", "link"),
    ("Om qanunu [bax](x) [1].", "link"),
    ("Om qanunu <b>əlaqə</b> [1].", "link"),
    ("Om qanunu müəllim@aztu.edu.az ünvanına [1].", "link"),
    ("### Başlıq [1]\nOm qanunu əlaqəni ifadə edir [1].", "citation"),
    ("", "citation"),
])
def test_the_strict_check_refuses(text, why):
    assert domain.strict(text, SRC, KEYS) == (None, why)


def test_the_strict_check_keeps_each_sentence_with_its_first_passage():
    text = ("Om qanunu dövrə hissəsində cərəyan şiddəti, gərginlik və müqavimət arasındakı əlaqəni ifadə edir [1]. "
            "Müqaviməti 4 Ω olan rezistora 12 V verilib [1].\n\n- Kirxhofun birinci qanunu düyünə daxil olan cərəyanların cəmini göstərir [2][1].")
    parts, why = domain.strict(text, SRC, KEYS)
    assert why is None and [n for _, n in parts] == [1, 1, 2]
    assert parts[1][0] == "Müqaviməti 4 Ω olan rezistora 12 V verilib." and not any("[" in s for s, _ in parts)


# ---------------------------------------------------------------- the review's findings (2026-12-22)
def test_a_deleted_required_section_comes_back_with_its_key():
    """COR-2: the gate says which section is missing and where it goes; the client's new section takes its key, once."""
    work = domain.template("lab_work", [1], SYL)
    need = domain.required("lab_work", [1])
    gone = {"sections": [s for s in work["sections"] if s["key"] != "safety"]}
    lost = next(x for x in domain.gate("lab_work", gone, need) if x["id"] == "missing")["section"]
    equipment = next(s["id"] for s in gone["sections"] if s["key"] == "equipment")
    assert lost == {"key": "safety", "title": "Təhlükəsizlik texnikası qaydaları", "level": 1, "after": equipment}
    new = {"key": "safety", "title": lost["title"], "blocks": [{"type": "text", "text": "Dövrəni açıq saxlayın."}]}
    out = merge([*gone["sections"], new, dict(new)], work, need)
    assert [s["key"] for s in out["sections"][-2:]] == ["safety", None]                       # one section holds a key
    assert merge([*work["sections"], new], work, need)["sections"][-1]["key"] is None          # the stored one still holds it
    for key in ("theory", "x", 5, ["safety"]):                                               # only a required one, by its name
        assert merge([*gone["sections"], new | {"key": key}], work, need)["sections"][-1]["key"] is None
    notes = domain.template("lecture_notes", [1, 2], SYL)
    first = notes["sections"][0]["id"]
    notes["sections"] = [s for s in notes["sections"] if s["key"] != "w1.text"]
    lost = next(x for x in domain.gate("lecture_notes", notes, domain.required("lecture_notes", [1, 2])) if x["id"] == "missing")["section"]
    assert lost == {"key": "w1.text", "title": "Əsas mətn", "level": 2, "after": first}


def test_a_gap_and_a_marked_block_are_listed_with_their_section():
    """WALK-C-8: each place by the section's number and name; a required section holding a gap is listed once, as the gap."""
    work = with_material()
    aim = work["sections"][0]
    aim["blocks"].append({"id": "g", "type": "gap", "origin": "material", "checked": False, "edited": False, "text": domain.GAP_TEXT})
    items = domain.gate("lab_work", work, domain.required("lab_work", [1]))
    assert [(x["id"], x["text"]["az"]) for x in items if aim["id"] in x["where"]] == [
        ("gap", "1. İşin məqsədi: materialda yoxdur, müəllim yazmalıdır")]
    assert next(x for x in items if x["where"].endswith(".m1"))["text"]["az"].startswith("2. Qısa nəzəri məlumat: ")


@pytest.mark.parametrize("brk", ["\u2028", "\u2029", "\u0085", "\x0b", "\x0c", "\r"])
def test_no_line_break_of_any_kind_opens_a_section(brk):
    """SEC-C-3 (SA-C23): the chunker cuts lines at every Unicode break, so each is one before a «#» is escaped."""
    work = {"sections": [{"id": "s", "key": None, "title": "Bir", "level": 1, "blocks": [
        {"id": "b", "type": "text", "text": f"Mətn.{brk}## Saxta bölmə{brk}Bu sətir bölmə açmamalıdır."}]}]}
    assert [c["heading"] for c in engine.chunk_doc(domain.to_markdown("Sənəd", work))] == ["1. Bir"]


def test_a_published_document_gives_the_glossary_no_outcome_code():
    """WALK-C-4: «N1 — …» read as a term; WALK-C-3: a table is its own paragraph under its caption."""
    work = domain.template("lab_work", [1], SYL)
    md = domain.to_markdown("Laboratoriya işi № 1", work)
    assert "- Om qanununu sadə dövrələrə tətbiq edir (N1)" in md
    assert not [t for t, _ in engine.glossary(md) if t.startswith("N1")]
    assert "Cədvəl 1. Ölçmə nəticələri\n\n| № |" in md


def test_every_type_of_block_shows_what_changed():
    """WALK-C-7: a formula, a table, questions, a rubric and a figure are compared by their content, not only named."""
    def one(b):
        return {"sections": [{"id": "s", "key": None, "title": "S", "level": 1, "blocks": [{"id": "b", "origin": "teacher", **b}]}]}
    level = {"title": "Tam", "text": ""}
    for old, new, gone, came in (
            ({"type": "formula", "tex": "I = U", "caption": ""}, {"tex": "I = P"}, "U", "P"),
            ({"type": "table", "caption": "", "header": True, "rows": [["R", "10"]]}, {"rows": [["R", "20"]]}, "10", "20"),
            ({"type": "questions", "items": [{"text": "Cərəyan nədir?", "answer": ""}]}, {"items": [{"text": "Gərginlik nədir?", "answer": ""}]},
             "Cərəyan", "Gərginlik"),
            ({"type": "rubric", "max_score": 2.0, "criteria": [{"title": "A", "text": "", "levels": [level | {"points": 2.0}]}]},
             {"criteria": [{"title": "A", "text": "", "levels": [level | {"points": 1.5}]}]}, "2", "1,5"),
            ({"type": "figure", "file_id": 1, "caption": "Sxem köhnə", "alt": "", "credit": "", "source": "", "licence": ""},
             {"caption": "Sxem yeni"}, "köhnə", "yeni")):
        parts = domain.diff(one(old), one(old | new))[0]["blocks"][0]["parts"]
        assert gone in " ".join(p["text"] for p in parts if p["op"] == "del") and came in " ".join(
            p["text"] for p in parts if p["op"] == "add"), (old["type"], parts)
        empty = {"sections": [{"id": "s", "key": None, "title": "S", "level": 1, "blocks": []}]}
        assert [p["op"] for p in domain.diff(empty, one(old))[0]["blocks"][0]["parts"]] == ["add"], old["type"]
        assert [p["op"] for p in domain.diff(one(old), empty)[0]["blocks"][0]["parts"]] == ["del"], old["type"]


def test_a_copy_moves_to_the_weeks_it_is_made_for():
    """COR-5: the earlier weeks' keys kept «w1» on week 3: the required section of week 3 could never be found."""
    src = domain.template("lecture_notes", [1, 2], SYL)
    src["sections"][4]["title"] = "Mövzu 2. Müəllimin öz adı"
    out = domain.copied(src, SYL, [2, 3], [1, 2], SYL)
    assert [s["key"] for s in out["sections"]] == ["w2", "w2.text", "w2.concepts", "w2.selfcheck", "w3", "w3.text", "w3.concepts", "w3.selfcheck"]
    assert out["sections"][0]["title"] == "Mövzu 2. Kirxhof qanunları" and out["sections"][4]["title"] == "Mövzu 3. Müəllimin öz adı"
    assert [o["id"] for o in out["sections"][4]["blocks"][0]["items"]] == ["N3"]
    assert not {x["id"] for x in domain.gate("lecture_notes", out, domain.required("lecture_notes", [2, 3]))} & {"missing"}
    with pytest.raises(domain.Refused) as ex:
        domain.copied(src, SYL, [2], [1, 2], SYL)
    assert ex.value.where == "weeks"


def test_a_refused_number_or_long_text_says_its_limits():
    """LA-04, LA-05: the limits, never a path in the message; a field with no least length only its most."""
    ex = refused([{"title": "S", "blocks": [{"type": "rubric", "max_score": 0.1, "criteria": []}]}], {"sections": []})
    assert ex.message["az"] == "Dəyər 0,5 ilə 1000 arasında olmalıdır" and ex.where.endswith("max_score")
    ex = refused([{"title": "S", "blocks": [{"type": "table", "caption": "a" * 301, "rows": [["1"]]}]}], {"sections": []})
    assert ex.message["az"] == "Mətn ən çox 300 simvol ola bilər"
