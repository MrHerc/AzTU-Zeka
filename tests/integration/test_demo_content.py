"""Task 53 (C-40, F8): the demo's teaching documents. A fresh demo gives another demo teacher (Səbinə) a published lab work,
a lecture-notes draft and a submitted lab work, the department head that one in his queue and the demo student the
published one, from a syllabus published with the scheme the course already has. The seed tells nobody, changes no grade
row, quotes the material word for word; the published text and the syllabus's seal hold. ELM-2105 stays without a syllabus."""
import json

import pytest

from tests.integration.contentfix import COURSE, misquoted, q
from zeka.core import tenant
from zeka.legacy import store
from zeka.modules.ai import service as ai
from zeka.modules.content import domain, service
from zeka.modules.syllabus import service as syllabus

SPEC = store._load("teaching-docs.json")
API = "/api/teaching-docs"


@pytest.fixture(scope="module")
def cid(app_db):
    return q("SELECT id FROM courses WHERE code=?", (SPEC["course"],))[0]["id"]


def teacher(app_db):
    s = app_db.client()
    r = s.post("/api/auth/demo", {"role": "teacher", "user": "sebine"})
    assert r.status == 200 and r.json["user"]["username"] == "sebine", r.text
    return s


def test_the_teacher_the_head_and_the_student_see_filled_screens(app_db, cid):
    t = teacher(app_db)
    mine = next(x for x in t.get(f"{API}/courses").json["items"] if x["id"] == cid)
    assert mine["syllabus"] and mine["docs"] == 3 and mine["published"] == 1, mine
    docs = {d["status"]: d for d in t.get(f"{API}/courses/{cid}").json["docs"]}
    assert set(docs) == {"published", "submitted", None}, docs
    draft = t.get(f"{API}/{docs[None]['id']}").json
    found = {x["id"] for x in draft["checks"] if x["level"] == "block"}
    assert found == {"gap", "marked", "empty"}, draft["checks"]
    for s in ("published", "submitted"):
        view = t.get(f"{API}/{docs[s]['id']}").json
        assert view["checks"] == [], (s, view["checks"])
        assert misquoted(view["sections"]) == []

    head = app_db.client("dept_head")
    queue = head.get(f"{API}/queue").json
    assert [x["title"] for x in queue["items"]] == [docs["submitted"]["title"]], queue
    assert head.get(f"/teaching-doc/{docs['submitted']['id']}").status == 200

    s = app_db.client("student")
    page = s.get(f"/teaching-doc/{docs['published']['id']}")
    assert page.status == 200 and "Sərbəst düşmə təcilinin təyini" in page.text and "protokol № 2" in page.text
    assert all(s.get(f"/teaching-doc/{docs[k]['id']}").status == 404 for k in (None, "submitted"))
    assert q("SELECT m.title FROM materials m JOIN content_docs d ON d.material_id=m.id WHERE m.course_id=?", (cid,)) == [
        {"title": docs["published"]["title"]}], "the tutor reads the published document"


def test_the_syllabus_keeps_the_course_scheme_and_its_seal(app_db, cid):
    c = store.connect()
    try:
        rules, co = tenant.load(c), store.row(c, "SELECT * FROM courses WHERE id=?", (cid,))
        v = store.row(c, "SELECT * FROM syllabus_versions WHERE course_id=?", (cid,))
        checks = syllabus.gate(c, co, v)
        assert v["status"] == "published" and checks["items"] == [], checks["items"]
        assert syllabus.intact(c, co, v) and v["verify_code"]
        scheme = json.loads(co["grading"])
        assert scheme["components"] == rules["grading"]["components"] and scheme["exam"] == rules["grading"]["exam"]
        assert json.loads(co["tutor_modes"]) == ["socratic", "explain", "practice"] and not co["tutor_locked"]
        assert service.integrity(c) == 0
    finally:
        c.close()
    assert app_db.client().get(f"/verify/syllabus/{v['verify_code']}").status == 200
    assert q("SELECT id FROM syllabus_versions WHERE course_id=?", (COURSE,)) == [], "docs/DEMO.md §9: ELM-2105 has none"


def test_the_seed_tells_nobody_and_audits_nothing(app_db):
    assert q("SELECT id FROM notifications WHERE kind IN ('content', 'syllabus')") == []
    assert q("SELECT id FROM outbox WHERE kind IN ('content', 'syllabus')") == []
    assert q("SELECT id FROM audit WHERE action LIKE 'content%' OR action LIKE 'syllabus%'") == []


def test_every_seeded_block_is_one_the_editor_would_accept(app_db):
    """The file is checked as a client's body is: a save of a seeded document changes nothing."""
    for r in q("SELECT work FROM content_docs"):
        work = json.loads(r["work"])
        assert domain.merge(work["sections"], work, ai.HIDDEN, ai.LATEX_OK) == work


def test_the_demo_login_takes_a_teacher_by_name_and_only_a_teacher(app_db):
    for name in ("aysel", "admin", "kafedra", "yoxdur"):
        assert app_db.client().post("/api/auth/demo", {"role": "teacher", "user": name}).status == 404, name


def test_a_reset_seeds_the_documents_again(app_db):
    assert app_db.client("admin").post("/api/admin/reset").status == 200
    assert q("SELECT COUNT(*) n FROM content_docs")[0]["n"] == 3
    assert q("SELECT COUNT(*) n FROM syllabus_versions WHERE status='published'")[0]["n"] == 1
