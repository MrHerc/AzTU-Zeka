"""The syllabus assistant's offline draft (2026-12-04): one Bloom verb per outcome, no template phrase, each topic once,
every outcome taught and assessed outside the exam, empty slots instead of filler for a course without materials."""
import re

from zeka.legacy import r_academy, store

BANNED = ("əsas anlayışları", "anlayışlarını izah edir", "müvafiq", "müxtəlif", "öyrənilmiş biliklər əsasında", "öyrənilmiş üsullarla",
          "fənni üzrə", "bilməlidir", "öyrənəcək", "tanış olur", "mənimsəyir", "ətraflı", "hərtərəfli", "müasir", "səmərəli", "lazımi",
          "geniş", "effektiv", "xüsusi", "və s.", "ümumi təsəvvür", "mühüm rol oynayır", "Fənn nəzəri biliklərin", "AI tutor",
          "Test studiyası", "(davamı)", "müəllim dolduracaq", "10%", "2 iş günü", "aşkar edildikdə", "[Əsas dərslik")
ALL_VERBS = [v for vs in r_academy.VERBS.values() for v in vs]


def _texts(d):
    yield d["description"]
    for o in d["outcomes"]:
        yield o["text"]
    for p in d["plan"]:
        yield p["topic"]
        yield p["activity"]
    for x in d["literature"]:
        yield x["title"]


def test_elm_2105_draft_follows_the_rules(app_db):
    d = app_db.client("teacher").post("/api/syllabi/1/draft").json["data"]
    texts = list(_texts(d))
    for b in BANNED:
        # "effektiv qiymət" is a lecture's own term (r.m.s. value), not the filler adjective
        assert not [t for t in texts if b in t.replace("Effektiv qiymət", "").replace("effektiv qiymət", "")], b
    assert 5 <= len(d["outcomes"]) <= 6
    for o in d["outcomes"]:
        assert sum(1 for v in ALL_VERBS if re.search(rf"\b{v}$", o["text"])) == 1, o["text"]
        assert o["text"].endswith(r_academy.VERBS[o["bloom"]]), o
    levels = [o["bloom"] for o in d["outcomes"]]
    assert {"understand", "apply", "analyze"} <= set(levels) and {"evaluate", "create"} & set(levels)
    assert max(levels.count(x) for x in levels) <= 2
    assert len({o["text"] for o in d["outcomes"]}) == len(d["outcomes"])
    topics = [p["topic"] for p in d["plan"]]
    assert len(set(topics)) == len(topics) and not any(re.match(r"(Nümunə|Giriş|Tipik səhvlər|Əsas anlayışlar$)", t.split(": ")[-1]) for t in topics)
    taught = {i for p in d["plan"] for i in p["outcomes"]}
    assessed = {i for a in d["assessment"] if a["kind"] != "exam" for i in a["outcomes"]}
    assert all(o["id"] in taught and o["id"] in assessed for o in d["outcomes"])
    colloq = [p for p in d["plan"] if p["topic"].startswith("Kollokvium")]
    assert [p["week"] for p in colloq] == [5, 10] and not any(p["outcomes"] for p in colloq)
    assert all(x["kind"] == "extra" for x in d["literature"]) and d["rules"]["late_policy"] == ""
    assert d["workload"]["independent"] == 90


def test_a_course_without_materials_gets_empty_slots_not_filler(app_db):
    teacher, admin = app_db.client("teacher"), app_db.client("admin")
    cid = admin.post("/api/directory/courses", {"code": "CC-SA1", "name": "Materialsız fənn", "credits": 3,
                                                "teacher_id": teacher.user["id"]}).json["id"]
    d = teacher.post(f"/api/syllabi/{cid}/draft").json["data"]
    assert d["outcomes"] == [] or all("Materialsız fənn" not in o["text"] for o in d["outcomes"])
    assert all(p["topic"] in ("", "Təkrar və yekun sual-cavab") or p["topic"].startswith("Kollokvium") for p in d["plan"])
    assert not any(b in t for t in _texts(d) for b in BANNED)


def test_every_seeded_course_draft_uses_its_own_data(app_db):
    """Each course with lectures: no banned phrase, no "Mövzu N." prefix, no parenthesised object, no invented frame,
    no problem-solving week given as a lecture, a colloquium assesses every outcome taught before it."""
    from zeka.modules.syllabus import service
    c = store.connect()
    courses = c.execute("SELECT DISTINCT c.id, c.teacher_id FROM courses c JOIN materials m ON m.course_id=c.id").fetchall()
    assert len(courses) >= 4
    for cid, tid in courses:
        d = service.draft(c, {"role": "teacher", "id": tid}, cid)
        texts = list(_texts(d))
        for b in BANNED + ("qanunauyğunluq", "həllərin düzgünlüyü", "həll üsulu", "laboratoriya işinin gedişi", "mövzusunun qanun"):
            assert not [t for t in texts if b in t.replace("Effektiv qiymət", "").replace("effektiv qiymət", "")], (cid, b)
        assert not [t for t in texts if re.search(r"\bMövzu \d", t)], cid
        assert not [o for o in d["outcomes"] if "(" in o["text"].split("düstur")[0] and "=" not in o["text"]], cid
        assert len({o["text"] for o in d["outcomes"]}) == len(d["outcomes"])
        assert not [p for p in d["plan"] if "məsələ həlli" in p["topic"] and "Mühazirə" in p["activity"]], cid
        assert not [p for p in d["plan"] if not p["topic"] and p["outcomes"]], cid
        weeks = {o["id"]: [p["week"] for p in d["plan"] if o["id"] in p["outcomes"]] for o in d["outcomes"]}
        colloq = sorted(p["week"] for p in d["plan"] if p["topic"].startswith("Kollokvium"))
        for a in d["assessment"]:
            if a["name"].startswith("Kollokvium") and colloq:
                k = int(a["name"].split()[-1]) - 1
                lo, hi = (colloq[k - 1] if k else 0), colloq[k]
                assert {i for i, ws in weeks.items() if any(lo < w < hi for w in ws)} <= set(a["outcomes"]), (cid, a)
    c.close()


def test_a_prerequisite_names_the_registry_course_it_starts(app_db):
    from zeka.modules.syllabus import service
    c = store.connect()
    got = service._prereq(c, {"code": "X-1", "prereq": "Fizika I, Yoxdur fənn"})
    c.close()
    assert got[0] == {"code": "FİZ-1103"} and got[1] == "Yoxdur fənn"
