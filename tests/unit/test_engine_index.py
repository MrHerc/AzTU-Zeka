"""engine.py — BM25 index, markdown chunking, glossary extraction, document text extraction."""
import io
import zipfile

import pytest

from zeka.legacy import engine


# ---------------------------------------------------------------- BM25
@pytest.fixture
def index():
    ix = engine.BM25()
    ix.add(1, "Om qanunu: cərəyan gərginliklə düz, müqavimətlə tərs mütənasibdir.", {"course_id": 1, "heading": "Om qanunu"}, boost="Om qanunu")
    ix.add(2, "Kirxhofun birinci qanunu: düyünə daxil olan cərəyanların cəmi çıxanların cəminə bərabərdir.", {"course_id": 1, "heading": "Kirxhof"}, boost="Kirxhof")
    ix.add(3, "range() funksiyası ardıcıl tam ədədlər verir.", {"course_id": 2, "heading": "Dövrlər"}, boost="Dövrlər")
    return ix


def test_search_ranks_the_matching_passage_first(index):
    hits = index.search("Kirxhof qanunu düyün", k=3)
    assert hits[0]["id"] == 2 and hits[0]["heading"] == "Kirxhof"
    assert all(h["score"] > 0 for h in hits)
    assert [h["id"] for h in hits] == [2, 1]           # doc 3 shares no term


def test_search_results_carry_meta_and_rounded_scores(index):
    h = index.search("range funksiyası", k=1)[0]
    assert h["id"] == 3 and h["course_id"] == 2
    assert h["score"] == round(h["score"], 3)


def test_search_where_filter_and_k_limit(index):
    assert [h["id"] for h in index.search("qanunu", k=5, where=lambda m: m["course_id"] == 1)] == [1, 2] or \
           [h["id"] for h in index.search("qanunu", k=5, where=lambda m: m["course_id"] == 1)] == [2, 1]
    assert index.search("qanunu", k=1).__len__() == 1
    assert index.search("qanunu", where=lambda m: m["course_id"] == 99) == []


def test_search_empty_query_or_only_stop_words(index):
    assert index.search("") == []
    assert index.search("və bu bir") == []
    assert engine.BM25().search("om") == []


def test_heading_boost_counts_double():
    ix = engine.BM25()
    ix.add("a", "cərəyan gərginlik", boost="")
    ix.add("b", "cərəyan gərginlik", boost="Kirxhof")
    assert ix.search("Kirxhof")[0]["id"] == "b"
    assert ix.docs["b"][0][engine.stem("kirxhof")] == 2


def test_add_same_id_replaces_without_double_counting(index):
    n, total = len(index.docs), index.total_len
    index.add(1, "Om qanunu: cərəyan gərginliklə düz, müqavimətlə tərs mütənasibdir.", {"course_id": 1}, boost="Om qanunu")
    assert len(index.docs) == n and index.total_len == total
    assert index.df[engine.stem("om")] == 1


def test_remove(index):
    index.remove(2)
    index.remove(999)                                   # unknown id is a no-op
    assert 2 not in index.docs and index.search("Kirxhof") == []
    assert index.df[engine.stem("kirxhof")] == 0


# ---------------------------------------------------------------- chunking
def test_chunk_markdown_splits_on_h2_and_names_the_preamble():
    md = "# Mövzu\n\nGiriş mətni.\n\n## A bölməsi\n\nA mətni.\n\n## B bölməsi\n\nB mətni.\n"
    assert engine.chunk_markdown(md) == [("Giriş", "Giriş mətni."), ("A bölməsi", "A mətni."), ("B bölməsi", "B mətni.")]


def test_chunk_markdown_skips_empty_sections_and_only_the_first_h1():
    md = "## Boş\n\n   \n## Dolu\n\n# Sənədin adı\n\nmətn\n\n# ikinci H1 mətndə qalır"
    assert engine.chunk_markdown(md) == [("Dolu", "mətn\n\n# ikinci H1 mətndə qalır")]
    assert engine.chunk_markdown("") == []


def test_chunk_markdown_splits_long_sections_by_paragraph():
    paras = [f"Paraqraf {i} " + "söz " * 60 for i in range(6)]
    md = "## Uzun\n\n" + "\n\n".join(paras)
    parts = engine.chunk_markdown(md, max_chars=700)
    assert len(parts) >= 3
    assert [h for h, _ in parts] == [f"Uzun ({i})" for i in range(1, len(parts) + 1)]
    assert all(len(body) <= 700 + 320 for _, body in parts)           # one paragraph may overshoot
    assert "".join(p.strip() for p in paras).replace(" ", "") == "".join(b for _, b in parts).replace(" ", "").replace("\n", "")


def test_chunk_markdown_short_section_is_not_numbered():
    assert engine.chunk_markdown("## X\n\n" + "a" * 50, max_chars=100) == [("X", "a" * 50)]


# ---------------------------------------------------------------- glossary
def test_glossary_bold_and_capitalised_patterns():
    md = ("- **Transformator** — dəyişən cərəyanın gərginliyini çevirən qurğudur.\n"
          "Generator — mexaniki enerjini elektrik enerjisinə çevirən maşındır.\n"
          "- **Qısa** — qısa.\n"                 # definition too short
          "kiçik hərf — bu tərif pattern-ə uyğun deyil, çünki termin kiçik hərflə başlayır.\n")
    assert engine.glossary(md) == [
        ("Transformator", "dəyişən cərəyanın gərginliyini çevirən qurğudur."),
        ("Generator", "mexaniki enerjini elektrik enerjisinə çevirən maşındır."),
    ]


def test_glossary_on_real_material_finds_terms():
    text = (engine.ROOT / "content" / "materials" / "elm-1-om-qanunu.md").read_text(encoding="utf-8") if (engine.ROOT / "content").exists() else None
    if text is None:
        from pathlib import Path
        text = (Path(__file__).resolve().parents[2] / "content" / "materials" / "elm-1-om-qanunu.md").read_text(encoding="utf-8")
    gl = dict(engine.glossary(text))
    assert len(gl) >= 4 and all(len(d) >= 12 for d in gl.values())


# ---------------------------------------------------------------- extraction
def _docx(paragraphs):
    """Minimal .docx: [(style or None, text), ...]"""
    body = ""
    for style, text in paragraphs:
        ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
        body += f"<w:p>{ppr}<w:r><w:t>{text}</w:t></w:r></w:p>"
    xml = ('<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f"<w:body>{body}</w:body></w:document>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def _pptx(slides):
    ns = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i, paras in enumerate(slides, 1):
            ps = "".join(f"<a:p><a:r><a:t>{t}</a:t></a:r></a:p>" for t in paras)
            z.writestr(f"ppt/slides/slide{i}.xml", f'<p:sld {ns}><p:cSld><p:spTree><p:sp><p:txBody>{ps}</p:txBody></p:sp></p:spTree></p:cSld></p:sld>')
    return buf.getvalue()


def test_extract_text_markdown_and_txt_with_bom_and_legacy_encoding():
    assert engine.extract_text("a.md", "﻿# Salam\n".encode()) == "# Salam\n"
    assert engine.extract_text("a.txt", "Güç ölçüsü, ağır iş".encode("cp1254")) == "Güç ölçüsü, ağır iş"   # not valid UTF-8


def test_extract_text_docx_maps_styles_to_headings():
    data = _docx([("Title", "Elektrik dövrələri"), (None, "Giriş mətni."), ("Heading1", "Om qanunu"), (None, "I = U / R"),
                  ("Heading2", "Alt başlıq"), (None, "   "), (None, "Son")])
    text = engine.extract_text("lecture.docx", data)
    lines = [ln for ln in text.splitlines() if ln]
    assert lines == ["# Elektrik dövrələri", "Giriş mətni.", "## Om qanunu", "I = U / R", "## Alt başlıq", "Son"]


def test_extract_text_pptx_orders_slides_numerically():
    slides = [["Birinci slayd", "mətn 1"], ["İkinci", "mətn 2"]] + [[f"Slayd {i}"] for i in range(3, 12)]
    text = engine.extract_text("deck.pptx", _pptx(slides))
    assert text.startswith("## Slayd 1: Birinci slayd\nmətn 1\n")
    assert text.index("## Slayd 9:") < text.index("## Slayd 10:") < text.index("## Slayd 11:")


def test_extract_text_rejects_unknown_types_and_unreadable_pdfs():
    with pytest.raises(ValueError):
        engine.extract_text("x.pdf", b"%PDF")
    with pytest.raises(zipfile.BadZipFile):
        engine.extract_text("x.docx", b"not a zip")


# ---------------------------------------------------------------- Task 51 (T-10): where a section is
def test_chunk_doc_gives_page_section_path_and_anchor():
    md = "# Elektrik\n\n## Slayd 7: Om qanunu\n\nI = U / R.\n\n## Səhifə 12\n\nMətn.\n\n## Paralel\n\n### Alt bölmə\n\nAbzas."
    parts = engine.chunk_doc(md)
    assert [(p["heading"], p["page"], p["section"]) for p in parts] == [
        ("Slayd 7: Om qanunu", 7, "Elektrik › Slayd 7: Om qanunu"), ("Səhifə 12", 12, "Elektrik › Səhifə 12"),
        ("Paralel", None, "Elektrik › Paralel › Alt bölmə")]
    assert [p["anchor"] for p in parts] == ["slayd-7-om-qanunu", "sehife-12", "paralel"]
    assert engine.chunk_markdown(md) == [(p["heading"], p["text"]) for p in parts]


def test_a_long_section_is_cut_at_sentence_ends_and_each_part_repeats_the_last_sentence():
    sents = [f"Cümlə nömrə {i} burada bitir." for i in range(60)]
    parts = engine.chunk_doc("## Uzun\n\n### Alt\n\n" + " ".join(sents), max_chars=300)
    assert len(parts) > 4 and all(len(p["text"]) <= 300 + 40 for p in parts)
    assert parts[0]["text"].startswith("### Alt\n\n"), "a ### line stays with its text"
    for a, b in zip(parts, parts[1:], strict=False):
        assert b["text"].startswith(a["text"].rsplit(". ", 1)[-1]), "the next part opens with the last sentence before it"
        assert b["section"] == "Uzun › Alt"
    joined = " ".join(p["text"] for p in parts)
    assert all(s in joined for s in sents), "no sentence is lost"
    assert [p["heading"] for p in parts] == [f"Uzun ({i})" for i in range(1, len(parts) + 1)]


def test_anchors_are_made_here_never_taken_from_the_file():
    """SA-T11: a heading becomes [a-z0-9-]{1,80}, unique within its material."""
    import re
    hostile = ['"]<img src=x onerror=1>', "x" * 300, "Закон Ома", "Om qanunu", "Om qanunu", "#!/../", ""]
    taken: set = set()
    got = [engine.anchor_for(h, taken) for h in hostile]
    assert all(re.fullmatch(r"[a-z0-9-]{1,80}", a) for a in got) and len(set(got)) == len(got)
    assert got[3:5] == ["om-qanunu", "om-qanunu-2"]


# ---------------------------------------------------------------- Task 51 (T-11): hybrid retrieval
def _course_index():
    ix = engine.BM25()
    docs = [
        (1, 1, "m1", "Om qanunu", "Om qanunu: dövrə hissəsindəki cərəyan gərginliklə düz, müqavimətlə tərs mütənasibdir. I = U / R."),
        (2, 1, "m1", "Nümunə: Om qanununun tətbiqi", "Gərginlik 12 V, müqavimət 4 Ω olduqda cərəyan 3 A olur."),
        (3, 1, "m2", "Kirxhofun birinci qanunu", "Düyünə daxil olan cərəyanların cəmi düyündən çıxan cərəyanların cəminə bərabərdir."),
        (4, 1, "m2", "Paralel birləşmə", "Paralel birləşmədə ekvivalent müqavimətin tərs qiyməti müqavimətlərin tərs qiymətlərinin cəminə bərabərdir."),
        (5, 1, "m3", "Kondensator", "Kondensatorun elektrik tutumu yükün gərginliyə nisbətidir: C = q / U."),
        (6, 2, "m9", "Om qanunu", "Başqa fənnin mətni: Om qanunu burada da yazılıb, cərəyan və gərginlik."),
    ]
    for i, course, mid, head, text in docs:
        ix.add(i, text, {"course_id": course, "material_id": mid, "heading": head, "material": mid, "text": text, "section": head}, head)
    return ix


def _ids(ix, q, course=1, extra=None):
    return [h["id"] for h in engine.retrieve(ix, q, 4, where=lambda m: m["course_id"] == course, extra=extra)]


@pytest.mark.parametrize("q", ["Om qanunu nədir?", "What is Ohm's law?", "Что такое закон Ома?", "Что гласит закон Ома?",
                               "Zəhmət olmasa, Om qanununu izah edə bilərsənmi?",
                               "Om qanunu nədir? Mənim adım [AD], qrupum [AD], nömrəm 230145, poçtum ali@mail.az, tel. +994 50 123 45 67"])
def test_a_question_in_three_languages_finds_the_azerbaijani_section(q):
    assert _ids(_course_index(), q)[0] == 1


def test_synonyms_and_terms_expand_the_question():
    ix = _course_index()
    assert _ids(ix, "Kondensatorun tutumu necə hesablanır?")[0] == 5
    assert _ids(ix, "What is the capacitance of a capacitor?")[0] == 5
    assert _ids(ix, "Эквивалентное сопротивление при параллельном соединении")[0] == 4


@pytest.mark.parametrize("q", ["Futbol çempionatını kim qazandı?", "Who won the football world cup?", "Кто выиграл чемпионат мира?",
                               "Kvant xromodinamikasında qluonlar", "Transformator nədir?", "", "və bu bir"])
def test_no_section_holds_the_question_answers_no_source(q):
    """F14: the threshold is the share of the question's weight a section holds, not an absolute BM25 score."""
    assert _ids(_course_index(), q) == []


def test_a_concept_question_cites_the_concept_before_the_worked_example():
    ix = _course_index()
    assert _ids(ix, "Om qanunu")[0] == 1
    assert 2 in _ids(ix, "12 V və 4 Ω olan dövrədə cərəyan nə qədərdir?")


def test_at_most_two_sections_of_one_material():
    ix = engine.BM25()
    for i in range(6):
        ix.add(i, f"Om qanunu cərəyan gərginlik müqavimət {i}", {"course_id": 1, "material_id": "same", "heading": "Om", "text": ""})
    assert len(engine.retrieve(ix, "Om qanunu cərəyan", 4, where=lambda m: m["course_id"] == 1)) == 2


def test_a_stem_shared_by_two_words_is_not_one_term():
    """'transformator' and 'transient' share 'trans': the term list matches the word, not five letters."""
    assert not engine._same(("transformator",), ("transient",)) and engine._same(("kondensatorun",), ("kondensator",))
    assert not engine._same(("state",), ("statement",)) and engine._same(("тока",), ("ток",))


def test_the_course_filter_holds_in_every_stage():
    """SA-T13: two courses with the same words and the same course terms; no hit ever comes from the other course."""
    import random
    ix = _course_index()
    extra = engine.Groups([["şimşək", "cərəyan"]])
    words = ["Om", "qanunu", "cərəyan", "gərginlik", "Ohm's", "law", "закон", "Ома", "şimşək", "müqavimət", "nədir", "paralel"]
    rng = random.Random(51)
    for _ in range(200):
        q = " ".join(rng.choice(words) for _ in range(rng.randint(1, 5)))
        assert all(h["course_id"] == 1 for h in engine.retrieve(ix, q, 4, where=lambda m: m["course_id"] == 1, extra=extra))
        assert all(h["course_id"] == 2 for h in engine.retrieve(ix, q, 4, where=lambda m: m["course_id"] == 2))


def test_course_terms_are_literal_phrases_and_widen_only_their_course():
    import time
    ix = _course_index()
    lines, bad = engine.clean_terms("xyzvolt = gərginlik\n(a+)+$ = cərəyan, ((((a*)*)*)*)\n")
    assert bad is None
    extra = engine.Groups(engine.parse_terms(lines))
    assert _ids(ix, "xyzvolt nədir?") == [] and _ids(ix, "xyzvolt nədir?", extra=extra)
    t = time.perf_counter()
    assert _ids(ix, "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa!", extra=extra) == []
    assert time.perf_counter() - t < 0.05, "a term is never a pattern"
    assert _ids(ix, "xyzvolt nədir?", course=2, extra=None) == []


def test_the_expanded_question_searches_at_most_64_stems(monkeypatch):
    seen = {}
    real = engine.BM25.search_weighted

    def spy(self, q, k=5, where=None):
        seen["n"] = len(q)
        return real(self, q, k, where)
    monkeypatch.setattr(engine.BM25, "search_weighted", spy)
    engine.retrieve(_course_index(), " ".join(["Om qanunu cərəyan gərginlik müqavimət tutum kondensator tezlik törəmə inteqral"] * 3) +
                    " limit funksiya dövr siyahı lüğət sürət təcil qüvvə kütlə enerji güc faza amplituda rezonans", 4)
    assert 0 < seen["n"] <= engine.MAX_QUERY_TERMS


def test_postings_follow_adds_and_removes(index):
    index.remove(2)
    assert all(2 not in ids for ids in index.post.values())
    index.add(9, "Kirxhof", {"course_id": 1})
    assert index.post[engine.stem("kirxhof")] == {9}
    assert index.search("Kirxhof")[0]["id"] == 9


def test_the_term_list_has_three_languages_and_three_hundred_terms():
    import json
    data = json.loads((engine.CONTENT / "terms-xl.json").read_text(encoding="utf-8"))["terms"]
    assert len(data) >= 300 and all(t["az"] and t["en"] and t["ru"] for t in data)
    assert len(engine.lexicon().alts) >= 300
