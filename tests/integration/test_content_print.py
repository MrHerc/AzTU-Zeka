"""Task 53, batch C (C-25): the official look of a teaching document, ``/teaching-doc/{id}``.

Who reads which text (SA-C03, SA-C10, SA-C16): a student only the live version of a course they study, never by
``?v=``, never a draft or a retracted one, never from an exam session; staff a version, a teacher the working copy. The
page (D-33..D-37, F12, F17): the title page, the contents, numbered sections, tables, figures and formulas, ``[n]``
citations each in the reference list, the figures' sources, the disclosure only when a model or the engine wrote, the
stamp of what the version is, «DEMO» never in prod. Every value a person typed is escaped (SA-C21), read here by the
page's structure, not by its text. In a browser (``tests/e2e/content_print.js``): MathML formulas, no sideways scroll
on a phone, A4 print with no table cut."""
import html.parser
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.integration.contentfix import COURSE, SYLLABUS, chunks_of, login, material, publish_syllabus, q, run, titled
from tests.integration.test_content_docs import png, upload
from tests.integration.test_content_flow import PROTOCOL, fresh, new_doc, ready, step, submitted, version
from zeka.legacy import store
from zeka.modules.identity import domain as identity

API = "/api/teaching-docs"
XSS = '<script>alert(1)</script><img src=x onerror=alert(1)><a href="javascript:alert(1)">x</a>'
SCRIPTS = {'<script src="/static/js/print.js">', '<script type="module" src="/static/js/doc-math.js">'}


@pytest.fixture(scope="module")
def head(app_db):
    publish_syllabus(COURSE)
    return login(app_db, "teacher", "rauf")


@pytest.fixture(scope="module")
def kafedra(app_db):
    return app_db.client("dept_head")


@pytest.fixture(scope="module")
def aysel(app_db):
    return app_db.client("student")


@pytest.fixture(scope="module")
def outsider(app_db):
    """A student whose enrolment in the course ended (the course's other students are its own)."""
    name = q("SELECT u.username FROM users u JOIN enrollments e ON e.user_id=u.id AND e.course_id=? WHERE u.role='student' "
             "AND u.username<>'aysel' ORDER BY u.id DESC LIMIT 1", (COURSE,))[0]["username"]
    run("UPDATE enrollments SET end_date='2026-09-01' WHERE course_id=? AND user_id=(SELECT id FROM users WHERE username=?)", (COURSE, name))
    return login(app_db, "student", name)


class Page(html.parser.HTMLParser):
    """The served page's elements and attributes, as a browser builds them."""

    def __init__(self, text: str):
        super().__init__()
        self.tags: list[tuple[str, dict]] = []
        self.data: list[str] = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data):
        self.data.append(data)

    @property
    def text(self) -> str:
        return " ".join(" ".join(self.data).split())


def safe(text: str):
    """SA-C21 by structure: only the page's own two scripts, no handler attribute, no script address, an image only from
    the figures route or the page's own static files, no embedded frame or object."""
    page = Page(text)
    scripts = {m.group(0) for m in re.finditer(r"<script[^>]*>", text)}
    assert scripts == SCRIPTS, scripts
    for tag, attrs in page.tags:
        assert tag not in ("iframe", "object", "embed", "svg", "form"), tag
        assert not [k for k in attrs if k.startswith("on")], (tag, attrs)
        assert not [v for k, v in attrs.items() if k in ("href", "src", "action", "formaction", "data", "srcset") and v
                    and "javascript:" in v.replace(" ", "").lower()], (tag, attrs)       # an alt or a data-tex is text
        if tag == "img":
            assert re.fullmatch(r"/api/teaching-docs/files/\d+|/static/img/brand/icon\.png", attrs["src"]), attrs
        if tag == "a":
            assert attrs.get("href", "").startswith("#s-"), attrs                  # only the contents' own links
        assert "style" not in attrs and ("class" not in attrs or not any(x in attrs["class"] for x in ("<", '"'))), attrs
    return page


def rich(head, kafedra, payload: str = "") -> tuple[int, int, dict]:
    """A published lab work holding every kind of block and title page field, ``payload`` in each that a person types."""
    mid = material(COURSE, "Om qanunu: mühazirə", "# Om qanunu: mühazirə\n\n## Om qanunu\n\nOm qanunu dövrə hissəsində cərəyan şiddətinin "
                   "gərginliklə düz, müqavimətlə tərs mütənasib olduğunu göstərir. Bu qanun I = U / R düsturu ilə yazılır.\n", head.user["id"])
    up = upload(head, png())
    assert up.status == 201, up.text
    fid = up.json["id"]
    doc = ready(head, title=f"Om qanununun yoxlanılması {payload}".strip()[:200])
    did = doc["doc"]["id"]
    s = doc["sections"]
    theory = next(x for x in s if x["key"] == "theory")
    theory["title"] = f"Qısa nəzəri məlumat {payload}".strip()[:200]
    theory["blocks"] += [
        {"type": "text", "text": f"**Qalın** və *maili* mətn.\n- birinci\n- ikinci\n\n{payload}"},
        {"type": "formula", "tex": "U = I \\cdot R", "caption": f"Om qanunu {payload}"},
        {"type": "table", "caption": f"Müqavimətlər {payload}", "header": True, "rows": [["R, Om", "I, A"], ["10", f"0,5 {payload}"]]},
        {"type": "figure", "file_id": fid, "caption": f"Dövrənin sxemi {payload}", "alt": f"Sxem {payload}", "rights": "third",
         "credit": f"Müəllif {payload}", "source": f"Kitab {payload}", "licence": f"CC BY 4.0 {payload}", "permission": True}]
    questions = next(x for x in s if x["key"] == "questions")
    questions["blocks"] = [{"type": "questions", "items": [{"text": f"Om qanunu necə yazılır? {payload}", "answer": ""}]}]
    assessment = next(x for x in s if x["key"] == "assessment")
    rubric = next(b for b in assessment["blocks"] if b["type"] == "rubric")
    rubric["criteria"][0]["title"] = f"Ölçmələr {payload}".strip()[:200]
    rubric["criteria"][0]["levels"][0]["title"] = f"Tam {payload}".strip()[:200]
    r = head.put(f"{API}/{did}", {"rev": doc["rev"], "sections": s})
    assert r.status == 200, r.text
    r = head.post(f"{API}/{did}/sections/{theory['id']}/quote", {"rev": r.json["rev"], "chunk_id": chunks_of(mid)[-1]})
    assert r.status == 200, r.text
    rev = r.json["rev"]
    for x in r.json["sections"]:
        for b in x["blocks"]:
            if b["origin"] == "material" and not b["checked"]:
                rev = head.post(f"{API}/{did}/blocks/{b['id']}/confirm", {"rev": rev}).json["rev"]
    reviewer = f"Rəyçi {payload}".strip()[:120]
    r = titled(head, did, {"title": fresh(head, did)["doc"]["title"], "authors": [head.user["id"]], "city": f"Bakı {payload}"[:80],
                                       "year": 2026, "reviewers": [{"name": reviewer, "degree": f"t.e.n., dosent {payload}"[:120],
                                                                    "place": f"AzTU {payload}"[:120]}]})
    assert r.status == 200, r.text
    vid = submitted(head, did)
    r = step(kafedra, did, vid, "approve", PROTOCOL)
    assert r.status == 200, r.text
    assert step(head, did, vid, "publish").status == 200
    return did, vid, fresh(head, did)


# ---------------------------------------------------------------- who reads which text (SA-C03)
def test_a_student_reads_only_the_live_version(head, kafedra, aysel, outsider):
    doc = ready(head)
    did = doc["doc"]["id"]
    missing = aysel.get("/teaching-doc/99999999")
    draft = aysel.get(f"/teaching-doc/{did}")
    assert draft.status == 404 and draft.body == missing.body
    assert "LAYİHƏ" in head.get(f"/teaching-doc/{did}").text                    # the teacher's working copy is a draft
    vid = submitted(head, did)
    assert aysel.get(f"/teaching-doc/{did}").status == 404
    assert "LAYİHƏ" in kafedra.get(f"/teaching-doc/{did}").text
    assert step(kafedra, did, vid, "approve", PROTOCOL).status == 200
    assert step(head, did, vid, "publish").status == 200
    page = aysel.get(f"/teaching-doc/{did}")
    assert page.status == 200 and page.headers["Content-Type"].startswith("text/html")
    assert "LAYİHƏ" not in page.text and doc["doc"]["title"] in page.text
    assert aysel.get(f"/teaching-doc/{did}?v={vid}").body == missing.body             # ?v= is the staff's
    assert outsider.get(f"/teaching-doc/{did}").body == missing.body                 # not enrolled: the same 404
    # a newer publication replaces it; the older one prints as replaced to the staff
    doc = fresh(head, did)
    s = doc["sections"]
    s[0]["blocks"].append({"type": "text", "text": "İkinci nəşr."})
    assert head.put(f"{API}/{did}", {"rev": doc["rev"], "sections": s}).status == 200
    v2 = submitted(head, did)
    assert step(kafedra, did, v2, "approve", PROTOCOL).status == 200
    assert step(head, did, v2, "publish").status == 200
    assert "ƏVƏZLƏNİB" in head.get(f"/teaching-doc/{did}?v={vid}").text
    assert "İkinci nəşr." in aysel.get(f"/teaching-doc/{did}").text
    assert step(head, did, v2, "retract", {"note": "Yenidən baxılır"}).status == 200
    assert aysel.get(f"/teaching-doc/{did}").body == missing.body                    # nothing published now, the older one neither
    assert "GERİ GÖTÜRÜLÜB" in kafedra.get(f"/teaching-doc/{did}?v={v2}").text
    saved = version(head, did)
    assert kafedra.get(f"/teaching-doc/{did}?v={saved}").status == 404              # SA-C04: a saved version is the teacher's


def test_a_student_reaches_no_other_path_of_the_module(head, kafedra, aysel):
    did, vid, doc = rich(head, kafedra)
    other = did + 10 ** 6
    for path in ("", "/notes", f"/versions/{vid}", f"/compare?a={vid}", "/sources?q=Om"):
        got, none = aysel.get(f"{API}/{did}{path}"), aysel.get(f"{API}/{other}{path}")
        assert got.status in (403, 404) and (got.status, got.body) == (none.status, none.body), path
    for path, body in ((f"/versions/{vid}/retract", {"note": "Tələbə"}), ("/notes", {"version": vid, "section": "x", "text": "x"}),
                       ("/questions", {}), ("/assignment", {})):
        got, none = aysel.post(f"{API}/{did}{path}", body), aysel.post(f"{API}/{other}{path}", body)
        assert got.status in (403, 404) and (got.status, got.body) == (none.status, none.body), path
    assert aysel.get(f"{API}/queue").status == 403


def test_an_exam_session_reaches_no_teaching_document(app_db, head, kafedra, aysel):
    did, _, _ = rich(head, kafedra)
    sid = identity.new_session_id()
    t = store.iso(store.now())
    run("INSERT INTO sessions(id_hash,user_id,created_at,last_seen,scope) VALUES(?,?,?,?,'exam:1')", (identity.session_hash(sid), aysel.user["id"], t, t))
    exam = app_db.client()
    for path in (f"/teaching-doc/{did}", f"{API}/assignment/1"):
        assert exam.get(path, headers={"Cookie": f"zeka_sid={sid}"}).status == 403, path


# ---------------------------------------------------------------- the page (D-33..D-37, SA-C10, SA-C21)
def test_every_value_a_person_typed_is_escaped(head, kafedra, aysel):
    did, vid, _ = rich(head, kafedra, XSS)
    for client, path in ((aysel, f"/teaching-doc/{did}"), (kafedra, f"/teaching-doc/{did}?v={vid}"), (head, f"/teaching-doc/{did}")):
        r = client.get(path)
        assert r.status == 200, r.text
        page = safe(r.text)
        assert page.text.count("<script>alert(1)</script>") >= 10, "every field shows the typed text as text"


def test_the_title_page_contents_numbering_references_and_sources(head, kafedra, aysel):
    did, vid, doc = rich(head, kafedra)
    r = aysel.get(f"/teaching-doc/{did}")
    text, page = r.text, Page(r.text)
    for label in ("AZƏRBAYCAN RESPUBLİKASI ELM VƏ TƏHSİL NAZİRLİYİ", "AZƏRBAYCAN TEXNİKİ UNİVERSİTETİ", "Laboratoriya işi № 1",
                  "Rəyçilər", "Müəllif", "protokol № 4, 18.11.2026", "Bakı — 2026", "Mündəricat", "Cədvəl 1. Müqavimətlər",
                  "Şəkil 1. Dövrənin sxemi", "(1)", "Şəkillərin mənbələri", "CC BY 4.0", "İcazə ilə istifadə olunur", "ELM-2105"):
        assert label in page.text, label
    links = [a["href"] for tag, a in page.tags if tag == "a"]
    assert links == [f"#s-{s['id']}" for s in doc["sections"]] and all(f'id="{h[1:]}"' in text for h in links)
    assert re.search(r'<h2>1\. İşin məqsədi</h2>', text) and re.search(r"<h2>10\. Qiymətləndirmə</h2>", text)
    assert 'data-tex="U = I \\cdot R"' in text
    # D-34: the syllabus's main and additional literature as written, then the cited material; each [n] in the list
    items = re.findall(r'<li id="ref-(\d+)">([^<]*)</li>', text)
    assert [int(n) for n, _ in items] == list(range(1, len(items) + 1))
    assert [t for _, t in items[:2]] == [x["title"] for x in SYLLABUS["literature"]] and items[2][1] == "Om qanunu: mühazirə"
    cited = {int(n) for n in re.findall(r"\[(\d+)\]", page.text)}
    assert cited == {3} and cited <= {int(n) for n, _ in items}
    assert "SHA-256:" in page.text and "versiya" in page.text and "dərc tarixi" in page.text


def test_the_disclosure_is_printed_only_when_a_machine_wrote(head, kafedra, aysel):
    """F17, SA-C13: the offline assistant's line after a quote; the model's line when a model wrote (sticky); none else."""
    plain = ready(head)
    did = plain["doc"]["id"]
    vid = submitted(head, did)
    assert step(kafedra, did, vid, "approve", PROTOCOL).status == 200
    assert step(head, did, vid, "publish").status == 200
    assert "süni intellekt" not in aysel.get(f"/teaching-doc/{did}").text
    did, _, _ = rich(head, kafedra)
    text = aysel.get(f"/teaching-doc/{did}").text
    assert "avtomatik köməkçi kurs materiallarından çıxarışlar təklif edib" in text and "generativ" not in text
    llm = ready(head)
    run("UPDATE content_docs SET llm=1, assisted=1 WHERE id=?", (llm["doc"]["id"],))       # as a model's block leaves it
    vid = submitted(head, llm["doc"]["id"])
    assert "generativ süni intellekt modelindən istifadə olunub" in kafedra.get(f"/teaching-doc/{llm['doc']['id']}?v={vid}").text


def test_an_approved_version_prints_its_own_title_page(head, kafedra):
    """SA-C10: a title page changed after the submission never reaches the version's print."""
    did, vid, doc = rich(head, kafedra)
    old = doc["doc"]["title"]
    r = titled(head, did, {"title": "Tamam başqa ad", "authors": [head.user["id"]], "reviewers": []})
    assert r.status == 200, r.text
    text = kafedra.get(f"/teaching-doc/{did}?v={vid}").text
    assert old in text and "Tamam başqa ad" not in text and "Rəyçi" in text
    assert "Tamam başqa ad" in head.get(f"/teaching-doc/{did}").text                 # the working copy's preview


def test_a_returned_version_prints_no_approval(head, kafedra):
    """COR-9: the department head approved it, then returned it: neither the head's name nor the protocol stands."""
    for seal, line in (({}, "Kafedra müdiri təsdiqləyib"), (PROTOCOL, "Kafedranın iclasında bəyənilib")):
        did = ready(head)["doc"]["id"]
        vid = submitted(head, did)
        assert step(kafedra, did, vid, "approve", seal).status == 200
        path = f"/teaching-doc/{did}?v={vid}"
        assert line in kafedra.get(path).text
        assert step(kafedra, did, vid, "return", {"note": "Yenidən baxın"}).status == 200
        assert line not in kafedra.get(path).text and line not in head.get(path).text


def test_points_are_printed_as_azerbaijani_writes_them(head):
    """LA-10."""
    assert "1,5 bal" in (page := head.get(f"/teaching-doc/{new_doc(head)['doc']['id']}").text) and "1.5 bal" not in page


def test_prod_prints_no_demo(head, kafedra, aysel, monkeypatch):
    from zeka.core import config
    from zeka.modules.content import printing
    did, _, _ = rich(head, kafedra)
    assert "DEMO" in aysel.get(f"/teaching-doc/{did}").text
    monkeypatch.setattr(config, "prod", lambda: True)
    c = store.connect()
    try:
        user = store.row(c, "SELECT * FROM users WHERE id=?", (aysel.user["id"],))
        text = printing.page(c, user, did, None)
    finally:
        c.close()
    assert "DEMO" not in text and "Elektron imza ilə təsdiqlənməyib" in text


def test_a_print_reads_and_writes_nothing(head, kafedra, aysel):
    did, vid, _ = rich(head, kafedra)
    tables = ("content_docs", "content_versions", "content_steps", "audit", "events", "notifications")
    count = lambda: [q(f"SELECT COUNT(*) n, COALESCE(MAX(rowid), 0) m FROM {t}")[0] for t in tables]  # noqa: E731
    before = count()
    for client, path in ((aysel, f"/teaching-doc/{did}"), (head, f"/teaching-doc/{did}?v={vid}"), (kafedra, f"/teaching-doc/{did}")):
        assert client.get(path).status == 200
    assert count() == before


# ---------------------------------------------------------------- in a browser (F12): MathML, a phone, A4
def _playwright() -> bool:
    node = shutil.which("node")
    return bool(node) and subprocess.run([node, "-e", "require('playwright')"], capture_output=True, timeout=30,
                                         cwd=Path(__file__).resolve().parents[1] / "e2e").returncode == 0


def test_a_title_page_names_its_year(head):
    """Nobody typed a year: the title page takes the text's own."""
    page = Page(head.get(f"/teaching-doc/{ready(head)['doc']['id']}").text)
    assert "Bakı — 2026" in page.text and "Müəlliflər" not in page.text                # and one author is one


@pytest.mark.skipif(not _playwright(), reason="node with Playwright is not installed")
def test_the_page_in_a_browser(app_db, head, kafedra):
    did, _, _ = rich(head, kafedra)
    doc = fresh(head, did)
    s = doc["sections"]
    wide = next(x for x in s if x["key"] == "tables")
    wide["blocks"].append({"type": "table", "caption": "Geniş cədvəl", "header": True,
                           "rows": [[f"Sütun {j} uzun başlıq mətni" for j in range(12)]] + [[f"{i * j} qiymət" for j in range(12)] for i in range(29)]})
    assert head.put(f"{API}/{did}", {"rev": doc["rev"], "sections": s}).status == 200
    script = Path(__file__).resolve().parents[1] / "e2e" / "content_print.js"
    r = subprocess.run([shutil.which("node"), str(script), app_db.url, str(did)], capture_output=True, text=True, timeout=240)
    assert r.stdout.strip(), r.stderr
    seen = json.loads(r.stdout.strip().splitlines()[-1])
    assert "fatal" not in seen, seen["fatal"]
    for key, x in seen.items():
        assert "error" not in x and x["status"] == 200 and not x["errors"], (key, x)
        assert x["math"] >= 1 and x["tex_left"] == 0, (key, x)                       # every formula drawn as MathML
        assert x["scrollWidth"] <= x["width"], (key, x)
        assert not x["overflow"], (key, x)                                           # no table wider than its page
    assert all(seen["print"]["avoid"]), seen["print"]                               # a table is never split across pages
    assert seen["print"]["cover"] <= 257 / 25.4 * 96 and seen["print"]["foot"] <= 30, seen["print"]      # one page, the city at its foot
