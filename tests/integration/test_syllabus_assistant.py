"""The syllabus assistant's offline draft (2026-12-04, the syllabus program's S13): one Bloom verb per outcome, built on
a lecture's title, never on a formula or a glossary term; each topic once; a colloquium is an activity of a teaching week
that keeps its topic (C13); the lab report is taught in the weeks that hold a lab work; every outcome taught and assessed
outside the exam; empty slots instead of filler for a course without materials; the course's verified references as
extra literature."""
import re

from zeka.legacy import refs, store, syllabus_gen
from zeka.modules.syllabus import domain, service

BANNED = ("əsas anlayışları", "anlayışlarını izah edir", "müvafiq", "müxtəlif", "öyrənilmiş biliklər əsasında", "öyrənilmiş üsullarla",
          "fənni üzrə", "bilməlidir", "öyrənəcək", "tanış olur", "mənimsəyir", "ətraflı", "hərtərəfli", "müasir", "səmərəli", "lazımi",
          "geniş", "effektiv", "xüsusi", "və s.", "ümumi təsəvvür", "mühüm rol oynayır", "Fənn nəzəri biliklərin", "AI tutor",
          "Test studiyası", "(davamı)", "müəllim dolduracaq", "10%", "2 iş günü", "aşkar edildikdə", "[Əsas dərslik")
FRAMED = ("düsturunu", "düsturundan", "düsturu ilə", "terminlərini", "terminlərinin", "terminini", "termininin", "terminlərindən")
ALL_VERBS = [v for vs in domain.VERBS.values() for v in vs]
GOLDEN = ("ELM-2105", "KOMP-1102", "İNG-1105")


def _texts(d):
    yield d["description"]
    for o in d["outcomes"]:
        yield o["text"]
    for p in d["plan"]:
        yield p["topic"]
        yield p["activity"]
    for x in d["literature"]:
        yield x["title"]


def _draft(code: str) -> tuple[dict, int]:
    """The assistant's draft of the course with this code, as its head teacher asks for it."""
    c = store.connect()
    try:
        cid, tid = c.execute("SELECT id, teacher_id FROM courses WHERE code=?", (code,)).fetchone()
        return service.draft(c, {"role": "teacher", "id": tid}, cid), cid
    finally:
        c.close()


def _colloquia(d) -> list[dict]:
    return [p for p in d["plan"] if "Kollokvium" in p["activity"]]


def _lab_report(d) -> list[str]:
    return [o["id"] for o in d["outcomes"] if o["text"] == syllabus_gen.LAB_REPORT]


def _teaching(d) -> list[dict]:
    """Every week but the last (the review): a colloquium's week teaches too (C13)."""
    return d["plan"][:-1]


def test_elm_2105_draft_follows_the_rules(app_db):
    d = app_db.client("teacher").post("/api/syllabi/1/draft").json["data"]
    texts = list(_texts(d))
    for b in BANNED:
        # "effektiv qiymət" is a lecture's own term (r.m.s. value), not the filler adjective
        assert not [t for t in texts if b in t.replace("Effektiv qiymət", "").replace("effektiv qiymət", "")], b
    assert 5 <= len(d["outcomes"]) <= 6
    for o in d["outcomes"]:
        assert sum(1 for v in ALL_VERBS if re.search(rf"\b{v}$", o["text"])) == 1, o["text"]
        assert o["text"].endswith(domain.VERBS[o["bloom"]]), o
    levels = [o["bloom"] for o in d["outcomes"]]
    assert {"understand", "apply", "analyze"} <= set(levels) and {"evaluate", "create"} & set(levels)
    assert max(levels.count(x) for x in levels) <= 2
    assert len({o["text"] for o in d["outcomes"]}) == len(d["outcomes"])
    topics = [p["topic"] for p in d["plan"]]
    assert len(set(topics)) == len(topics) and not any(re.match(r"(Nümunə|Giriş|Tipik səhvlər|Əsas anlayışlar$)", t.split(": ")[-1]) for t in topics)
    taught = {i for p in d["plan"] for i in p["outcomes"]}
    assessed = {i for a in d["assessment"] if a["kind"] != "exam" for i in a["outcomes"]}
    assert all(o["id"] in taught and o["id"] in assessed for o in d["outcomes"])
    colloq = _colloquia(d)
    assert [p["week"] for p in colloq] == [5, 10] and all(p["outcomes"] and not p["topic"].startswith("Kollokvium") for p in colloq)
    assert all(x["kind"] == "extra" for x in d["literature"]) and d["rules"]["late_policy"] == ""
    assert d["workload"]["independent"] == 90


def test_a_course_without_materials_gets_empty_slots_not_filler(app_db):
    teacher, admin = app_db.client("teacher"), app_db.client("admin")
    cid = admin.post("/api/directory/courses", {"code": "CC-SA1", "name": "Materialsız fənn", "credits": 3,
                                                "teacher_id": teacher.user["id"]}).json["id"]
    d = teacher.post(f"/api/syllabi/{cid}/draft").json["data"]
    assert d["outcomes"] == [] or all("Materialsız fənn" not in o["text"] for o in d["outcomes"])
    assert all(p["topic"] in (domain.NO_TOPIC, syllabus_gen.REVIEW) for p in d["plan"])
    assert not any(b in t for t in _texts(d) for b in BANNED)


def test_every_seeded_course_draft_uses_its_own_data(app_db):
    """Each course with lectures: no banned phrase, no "Mövzu N." prefix, no parenthesised object, no invented frame,
    no problem-solving week given as a new lecture, a colloquium assesses every lecture outcome taught since the previous
    colloquium's week (that week's own topic included), the lab report by the lab component."""
    c = store.connect()
    courses = c.execute("SELECT DISTINCT c.id, c.teacher_id FROM courses c JOIN materials m ON m.course_id=c.id").fetchall()
    assert len(courses) >= 4
    for cid, tid in courses:
        d = service.draft(c, {"role": "teacher", "id": tid}, cid)
        texts = list(_texts(d))
        for b in BANNED + ("qanunauyğunluq", "həllərin düzgünlüyü", "həll üsulu", "laboratoriya işinin gedişi", "mövzusunun qanun"):
            assert not [t for t in texts if b in t.replace("Effektiv qiymət", "").replace("effektiv qiymət", "")], (cid, b)
        assert not [t for t in texts if re.search(r"\bMövzu \d", t)], cid
        assert not [o for o in d["outcomes"] if "(" in o["text"]], cid
        assert len({o["text"] for o in d["outcomes"]}) == len(d["outcomes"])
        # a problem-solving week's sessions say what they do: never a bare "Mühazirə" (a new lecture topic)
        assert not [p for p in d["plan"] if p["topic"].endswith("məsələ həlli") and "Mühazirə" in p["activity"].split(". ")], cid
        assert not [p for p in d["plan"] if not p["topic"] and p["outcomes"]], cid
        lab = _lab_report(d)
        weeks = {o["id"]: [p["week"] for p in d["plan"] if o["id"] in p["outcomes"]] for o in d["outcomes"] if o["id"] not in lab}
        colloq = [p["week"] for p in _colloquia(d)]
        for a in d["assessment"]:
            if a["name"].startswith("Kollokvium") and colloq:
                k = int(a["name"].split()[-1]) - 1
                lo, hi = (colloq[k - 1] if k else 0), colloq[k]
                assert {i for i, ws in weeks.items() if any(lo <= w < hi for w in ws)} <= set(a["outcomes"]), (cid, a)
            if a["name"].startswith("Laboratoriya"):
                assert set(lab) <= set(a["outcomes"]), (cid, a)
            elif lab:
                assert not set(lab) & set(a["outcomes"]), (cid, a)
    c.close()


def test_a_prerequisite_names_the_registry_course_it_starts(app_db):
    c = store.connect()
    got = service._prereq(c, {"code": "X-1", "prereq": "Fizika I, Yoxdur fənn"})
    c.close()
    assert got[0] == {"code": "FİZ-1103"} and got[1] == "Yoxdur fənn"


def test_drafts_have_every_week_and_no_template_frame(app_db):
    """2026-12-04 review: no holes in the 15 weeks (a week without a source topic says so), no bare "mövzusunu <verb>"
    above understanding, no invented pairing of two terms, no generic closing outcome, no formula frame, no lecture titles
    passed off as literature, the course's own references as extra literature, no fact sentence glued to the
    description, an English course's titles cited, the independent works spread over the lecture outcomes, and a
    practice component with seminar hours assesses outcomes."""
    c = store.connect()
    courses = c.execute("SELECT DISTINCT c.id, c.teacher_id, c.code FROM courses c JOIN materials m ON m.course_id=c.id").fetchall()
    for cid, tid, code in courses:
        d = service.draft(c, {"role": "teacher", "id": tid}, cid)
        weeks = [p["week"] for p in d["plan"]]
        assert weeks == list(range(1, len(weeks) + 1)) and len(weeks) == d["workload"].get("weeks", len(weeks)), (code, weeks)
        # a week with no topic: no outcome, and no activity but its colloquium (the scheme's, not filler)
        assert not [p for p in d["plan"] if p["topic"] == domain.NO_TOPIC and (p["outcomes"] or re.sub(r"Kollokvium \d+: [^.]*", "", p["activity"]))], code
        texts = [o["text"] for o in d["outcomes"]]
        for bad in ("mövzusunu təhlil edir", "mövzusunu qiymətləndirir", "mövzusunu strukturlaşdırır", "mövzusunu tətbiq edir", "arasındakı əlaqəni",
                    "arasındakı asılılığı", "tətbiq şərtlərini", "mühazirələrin düsturlarından", "düstur", "termin"):
            assert not [t for t in texts if bad in t], (code, bad)
        assert [x["title"] for x in d["literature"]] == [syllabus_gen._reference(r) for r in refs.for_course(code)], code
        assert all(x["kind"] == "extra" and "https://" in x["title"] for x in d["literature"]), code
        assert "Mühazirələr:" not in d["description"] and "kredit" not in d["description"], code
        lecture = [o["id"] for o in d["outcomes"] if o["id"] not in _lab_report(d)]
        works = [a["outcomes"] for a in d["assessment"] if a["name"].startswith("Sərbəst iş")]
        if len(works) > 1 and len(lecture) > 1:
            assert works[0] != works[1] and set().union(*works) == set(lecture), (code, works)
        if d["workload"].get("seminar") and len(d["outcomes"]) > 1:
            assert [a for a in d["assessment"] if "məşğələ" in a["name"] and a["outcomes"]], code
        if code.startswith("İNG"):
            assert not [p for p in d["plan"] if " üzrə " in p["activity"]], code
            assert not [t for t in texts if "proqram kodu" in t]
            assert all(t.startswith("«") for t in texts), texts
    c.close()


# ---------------------------------------------------------------- S13: golden drafts
def test_golden_outcomes_are_built_on_titles_with_one_verb_each(app_db):
    """No formula or glossary-term frame; exactly one verb of ``VERBS`` per outcome, so the checks find no double and no
    unmeasurable verb, and the verb is of the outcome's own level."""
    for code in GOLDEN:
        d, _ = _draft(code)
        assert d["outcomes"], code
        for o in d["outcomes"]:
            assert not [w for w in FRAMED if w in o["text"]], (code, o["text"])
            assert list(domain.verbs_of(o["text"]).values()) == [o["bloom"]], (code, o)
        found = {x["id"] for x in domain.checks(d, {})["items"]}
        assert not found & {"verb_double", "verb_unmeasurable", "verb_level"}, (code, found)


def test_golden_lab_report_is_taught_in_the_lab_weeks(app_db):
    for code in ("ELM-2105", "KOMP-1102"):
        d, _ = _draft(code)
        labs = {p["week"] for p in d["plan"] if "Laboratoriya işi" in p["activity"]}
        lab = _lab_report(d)
        assert len(lab) == 1 and labs, code
        taught = {p["week"] for p in d["plan"] if lab[0] in p["outcomes"]}
        assert taught and taught <= labs, (code, taught, labs)
        assert lab[0] not in next(a for a in d["assessment"] if a["kind"] == "exam")["outcomes"], code
    d, _ = _draft("İNG-1105")       # seminars only: no lab work, no lab report
    assert not _lab_report(d) and not [p for p in d["plan"] if "Laboratoriya işi" in p["activity"]]


def test_golden_weeks_colloquia_and_activities(app_db):
    """C13: a colloquium's week keeps its own topic and holds the colloquium as an activity; every teaching week of a
    course with lectures for it has a topic of its own (no "Mühazirə N" prefix, never under the lecture's title); the
    activities come from the week's own hours and text, so they differ; a week with no source keeps the placeholder."""
    for code in GOLDEN:
        d, cid = _draft(code)
        teach = _teaching(d)
        assert d["plan"][-1]["topic"] == syllabus_gen.REVIEW and len(teach) == 14, code
        colloq = _colloquia(d)
        assert [p["week"] for p in colloq] == [5, 10], code
        for p in colloq:
            assert not domain._fold(p["topic"]).startswith("kollokvium"), (code, p)
        for p in teach:
            assert not re.match(r"(Mühazirə|Mövzu|Lecture|Unit|Topic)\s*\d", p["topic"]), (code, p["topic"])
        c = store.connect()
        heads = [syllabus_gen._title(t) for (t,) in c.execute("SELECT title FROM materials WHERE course_id=?", (cid,)).fetchall()]
        c.close()
        assert not [p for p in teach if any(p["topic"].startswith(h + ":") for h in heads)], code
        with_topic = [p for p in teach if p["topic"] != domain.NO_TOPIC]
        assert len({re.sub(r"\d+", "#", p["activity"]) for p in with_topic}) > 1, (code, [p["activity"] for p in with_topic])
        empty = [p for p in teach if p["topic"] == domain.NO_TOPIC]
        assert all(not p["outcomes"] for p in empty), code
        assert ("placeholder" in {x["id"] for x in domain.checks(d, {})["items"]}) == bool(empty), code
    d, _ = _draft("ELM-2105")
    assert all(p["topic"] != domain.NO_TOPIC for p in _teaching(d)), "every teaching week of ELM-2105 has a source"


def test_golden_elm_2105_draft_has_no_block_without_help(app_db):
    """The assistant's ELM-2105 draft, saved as it comes (no ``sylhelp.aligned``): today's rules and the checks of a
    submission find nothing that blocks it (C2), and Kirxhof keeps its capital."""
    teacher = app_db.client("teacher")
    d = teacher.post("/api/syllabi/1/draft").json["data"]
    texts = list(_texts(d))
    assert not [t for t in texts if "kirxhof" in t] and [t for t in texts if "Kirxhof" in t]
    assert "Fənnin həcmi" not in d["description"] and d["literature"], d
    assert teacher.put("/api/syllabi/1", {"data": d}).status == 200
    c = store.connect()
    try:
        from zeka.modules.syllabus import repo
        got = service.gate(c, repo.course(c, 1), repo.latest(c, 1))
    finally:
        c.close()
    assert got["blocked"] is False, [x for x in got["items"] if x["level"] == "block"]


def test_an_empty_course_gets_nothing_invented(app_db):
    """ELM-2206 (next term): no materials, no description, no references: no outcome, a placeholder in every teaching
    week, the colloquia kept in their weeks (the scheme's), no literature; the old placeholder text stays a block."""
    d, _ = _draft("ELM-2206")
    assert d["outcomes"] == [] and d["literature"] == [] and d["description"] == ""
    assert all(p["topic"] == domain.NO_TOPIC and not p["outcomes"] for p in _teaching(d))
    assert [p["week"] for p in _colloquia(d)] == [5, 10]
    assert all(not a["outcomes"] for a in d["assessment"])
    assert "Mühazirə materiallarında bu həftənin mövzusu yoxdur" in domain.PLACEHOLDERS


def test_initial_binds_the_lab_report_to_lab_weeks_and_its_assessment_to_the_lab():
    """``domain.initial`` alone: an outcome with ``lec`` "lab" is taught in the weeks marked ``lab`` (not the last
    lecture's), a colloquium week teaches its lecture (C13) and the colloquium assesses from the previous one's week on;
    the lab report is assessed by the lab component only."""
    from zeka.core import tenant
    grading = {"components": [{"name": "Davamiyyət", "max": 10, "attendance": True}, {"name": "Laboratoriya / məşğələ", "max": 10},
                              {"name": "Kollokvium 1", "max": 15}, {"name": "Kollokvium 2", "max": 15}],
               "exam": {"name": "İmtahan", "max": 50, "min": 0}}
    rules = {"grading": grading, "attendance": tenant.DEFAULTS["attendance"]}
    gen = {"outcomes": [{"text": "Om qanunu üzrə məsələləri həll edir", "bloom": "apply", "lec": 0},
                        {"text": "Kirxhof qanunları üzrə kəmiyyətləri hesablayır", "bloom": "apply", "lec": 1},
                        {"text": syllabus_gen.LAB_REPORT, "bloom": "create", "lec": "lab"}],
           "plan": [{"week": 1, "topic": "Om qanunu", "activity": "Mühazirə", "lec": 0},
                    {"week": 2, "topic": "Elektrik gücü", "activity": "Mühazirə. Laboratoriya işi № 1", "lec": 0, "lab": True},
                    {"week": 3, "topic": "Kirxhofun birinci qanunu", "activity": "Mühazirə. Kollokvium 1: 1–2-ci həftələrdə keçilmiş mövzular",
                     "lec": 1, "colloq": "Kollokvium 1"},
                    {"week": 4, "topic": "Kirxhofun ikinci qanunu", "activity": "Mühazirə. Laboratoriya işi № 2. Kollokvium 2: 3-cü həftədə keçilmiş mövzu",
                     "lec": 1, "lab": True, "colloq": "Kollokvium 2"},
                    {"week": 5, "topic": syllabus_gen.REVIEW, "activity": "", "lec": None}],
           "workload": {"hours": {"lecture": 30.0, "lab": 15.0}}}
    d = domain.initial(gen, rules, {}, [])
    on = {p["week"]: p["outcomes"] for p in d["plan"]}
    assert on == {1: ["N1"], 2: ["N1", "N3"], 3: ["N2"], 4: ["N2", "N3"], 5: []}, on
    by = {a["name"]: a["outcomes"] for a in d["assessment"]}
    assert by["Kollokvium 1"] == ["N1"] and by["Kollokvium 2"] == ["N2"], by
    assert "N3" in by["Laboratoriya / məşğələ"] and "N3" not in by["İmtahan"], by
    assert not [n for n in domain.checks(d, {})["notes"] if "Kollokvium" in n["az"]], "the colloquia are in their weeks' activities"
    assert all(set(p) == {"week", "topic", "outcomes", "activity"} for p in d["plan"])
