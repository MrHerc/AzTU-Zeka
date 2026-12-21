"""Task 50 (CW-23; SA-19, SA-42): «Siniflərim» in a browser (tests/e2e/classes.js). The teacher opens a class from its card
and sets an assignment in the form (a file, the class as its target, a title with markup that stays text); the dialog
gives the focus back to its button; two students hand in; the teacher scores both with J/K and Ctrl+Enter only and
returns them with «Hamısını qaytar»; the student sees the score; «Xatırlat» reminds one ticked student (CW-32). Every
screen at 1280 and 390 px, light and dark: no horizontal scroll, the 120-student status page included, and every
scrolling table a named, focusable region. CR-ACC-1: a returned work whose title, rubric, text, feedback and comments
are spelled like catalogue keys reads as typed on the grading page in az, en and ru at 1440x900 and 390x844, the page's
labels in the reader's language, every part's box inside the window; CR-ACC-2: a gone class's page gives the server's
404 message in the reader's language. The static rules of classes.js are checked
without a browser."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.integration.classfix import assignment, build_class, due, q, student, typed_work

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tests" / "e2e" / "classes.js"
SOURCE = ROOT / "frontend" / "js" / "classes.js"
VIEWS = ("1280/light", "1280/dark", "390/light", "390/dark")
TYPED = [f"typed/{lang}/{size}" for lang in ("az", "en", "ru") for size in (1440, 390)]


def test_classes_js_puts_no_user_text_into_raw_markup():
    """SA-42: no raw() or Markdown for user text; files go up by the raw route; every table region is named and focusable."""
    src = SOURCE.read_text(encoding="utf-8")
    assert not re.search(r"\b(raw|md)\(", src) and "innerHTML" not in src
    assert "sendFile(" in src and "/api/files" not in src.replace("/api/classwork/files", "")
    assert 'class="table-wrap cls-wrap" tabindex="0" role="region" aria-label="${label}"' in src


def _playwright() -> bool:
    node = shutil.which("node")
    return bool(node) and subprocess.run([node, "-e", "require('playwright')"], capture_output=True, timeout=30, cwd=SCRIPT.parent).returncode == 0


browser = pytest.mark.skipif(not _playwright(), reason="node with Playwright is not installed")


@pytest.fixture(scope="module")
def seen(app_db):
    teacher = app_db.client("teacher")
    course = q("SELECT id FROM courses WHERE code='ELM-2105'")[0]["id"]
    group = q("SELECT group_id FROM users WHERE username='aysel'")[0]["group_id"]
    other = q("SELECT u.username FROM users u JOIN enrollments e ON e.user_id=u.id WHERE e.course_id=? AND u.group_id=? "
              "AND u.role='student' AND u.username<>'aysel' AND e.group_id IS NULL ORDER BY u.id LIMIT 1", (course, group))[0]["username"]
    big = assignment(teacher, course, title="Bütün axın üçün hesabat", due_at=due(4))
    assert big["targets"] == [] and big["students"] >= 100, big["students"]
    narrow = assignment(teacher, course, title="Bir qrup üçün", due_at=due(4), targets=[{"group_id": group}])
    other_group = q("SELECT DISTINCT COALESCE(e.group_id, u.group_id) g FROM enrollments e JOIN users u ON u.id=e.user_id "
                    "WHERE e.course_id=? AND u.role='student' AND COALESCE(e.group_id, u.group_id)<>? LIMIT 1", (course, group))[0]["g"]
    s = student(app_db, "aysel")
    typed = {"id": typed_work(teacher, s, course, group), "student": s.user["id"]}
    n0 = len(app_db.errors)
    out = subprocess.run([shutil.which("node"), str(SCRIPT), app_db.url, json.dumps({"course": course, "group": group, "students": ["aysel", other],
                                                                                      "big": big["id"], "component": "Sərbəst iş 2",
                                                                                      "narrow": narrow["id"], "otherGroup": other_group,
                                                                                      "typed": typed})],
                         capture_output=True, text=True, timeout=900)
    assert not app_db.errors[n0:], "the server logged an exception during the browser run:\n" + "\n".join(app_db.errors[n0:])
    assert out.stdout.strip(), out.stderr
    res = json.loads(out.stdout.strip().splitlines()[-1])
    assert "fatal" not in res, res["fatal"]
    return {**res, "students": big["students"]}


def got(seen, key):
    assert "error" not in seen[key], seen[key]["error"]
    return seen[key]


@browser
def test_a_teacher_sets_grades_and_returns_work_by_keyboard(seen):
    f = got(seen, "flow")
    assert f["card"] is True and f["focusBack"] == "cl-new", "the closed dialog gives the focus back to its button"
    assert f["targetChecked"] == 1 and f["uploaded"] and f["fileOnPage"] == 1
    assert f["titleText"] == "<b>Om</b> qanunu & <img src=x onerror=window.__pwned=1>" and not f["pwned"], "SA-42: markup stays text"
    assert f["handed"] == [200, 200] and f["submittedRows"] == 2 and f["startsAtFirstSubmitted"]
    assert f["graded"] == [True, True], "J/K and Ctrl+Enter scored both"
    assert f["returned"] and f["studentSees"] == "2,50" and f["studentTitle"] == f["titleText"]
    assert f["warning"] == {"label": True, "antivirus": True}, "SA-19: a student's code file is labelled and warned about"
    a = q("SELECT COUNT(*) n FROM submissions WHERE assignment_id=? AND score=2.5 AND returned_at IS NOT NULL", (f["aid"],))[0]["n"]
    assert a == 2
    assert f["remindListed"] == f["remindTicked"] >= 100 and f["remindToast"].startswith("1 tələbəyə xatırlatma göndərildi")
    assert f["remindAgainTicked"] == f["remindListed"] - 1, "the one reminded starts unticked (12 hours)"
    assert f["remindFocusBack"] == "as-remind", "the closed dialog gives the focus back to its button"
    assert f["remindSentFocus"] == "as-remind", "CW-LA-01: after the send too, though the page is drawn again"
    assert f["commentFocus"], "CW-LA-01: a private comment sent leaves the focus in its field"
    assert f["startFocus"] and not f["pageWideKey"], "CW-LA-07: J/K are the grading area's keys, not the whole page's"
    assert f["publishAtHidden"], "CW-WALK-1: a hidden field is not shown"
    assert f["actionsFirst"], "CW-WALK-7: «Xatırlat» comes before the list"
    assert f["noStudents"] == {"none": True, "all": False, "extend": False}, "CW-WALK-6"


@browser
@pytest.mark.parametrize("view", VIEWS)
def test_every_screen_fits_a_phone_and_names_its_scrolling_tables(seen, view):
    v = got(seen, view)
    for name, page in v.items():
        assert not page["wide"], (name, "a horizontal scroll")
        assert all(r["tab"] == "0" and r["role"] == "region" and r["name"] for r in page["regions"]), (name, page["regions"])
    assert v["status"]["rows"] == seen["students"] >= 100, "the whole stream's list"
    if view.startswith("390"):
        assert v["status"]["regions"], "the 120-student table scrolls inside its region on a phone"


def label(text: str, lang: str) -> str:
    """The page's own label as the interface catalogue gives it."""
    return text if lang == "az" else json.loads((ROOT / "frontend" / "locales" / f"{lang}.json").read_text(encoding="utf-8"))[text]


@browser
@pytest.mark.parametrize("view", TYPED)
def test_the_grading_page_reads_the_typed_rubric_work_and_comments_as_written(seen, view):
    """CR-ACC-1: the levels the teacher typed («Tam / Qismən / Yoxdur») are the ones offered in en and ru as well."""
    v, lang = got(seen, view), view.split("/")[1]
    assert v["statusTitle"] == "Referat" and "Referat" in v["subtitle"]
    assert v["statusCriteria"] == ["Tam", "Referat"] and v["matrixTitle"] == "Referat", "a table header shows typed text as written"
    assert v["criteria"] == ["Tam", "Referat"] and v["levels"] == [["Tam", "Qismən", "Yoxdur"], ["Yaxşı", "Yoxdur"]] and v["checked"] == [1, 1]
    assert v["text"] == "Tam" and v["feedback"] == "Əla" and v["comments"] == ["Bəli", "Əla"]
    assert v["state"] == label("Qaytarılıb", lang) and v["feedbackLabel"] == label("Rəy", lang), "the page's labels are the reader's"
    vw = v["vw"]
    assert not v["scrolls"], "no horizontal scroll"
    assert all(b["width"] > 0 and b["height"] > 0 and b["left"] >= -0.5 and b["right"] <= vw + 0.5 for b in [*v["boxes"].values(), *v["levelBoxes"]]), v


@browser
@pytest.mark.parametrize("view", TYPED)
def test_a_gone_class_s_page_says_so_in_the_reader_s_language(seen, view):
    """CR-ACC-2: the server's 404 message is the reader's language too, next to the page's own title and way back."""
    g, lang = got(seen, view)["gone"], view.split("/")[1]
    message = {"az": "Sinif tapılmadı", "en": "Class not found", "ru": "Класс не найден"}[lang]
    assert (g["title"], g["message"], g["back"]) == (label("Tapılmadı", lang), message, label("Geri qayıt", lang))
    vw = g["vw"]
    assert not g["scrolls"] and all(b["width"] > 0 and b["height"] > 0 and b["left"] >= -0.5 and b["right"] <= vw + 0.5 for b in g["boxes"].values()), g


@browser
def test_no_page_error(seen):
    assert seen["errors"] == [], seen["errors"]


def test_the_components_are_named_in_the_reader_s_language(app_db):
    """WALK-2: a class page and a status page name each component as the grade journal does (its key stays the value a
    form sends back), so English and Russian readers never see the Azerbaijani key."""
    k = build_class(app_db, "CW-604")
    a = assignment(k["lead"], k["course"], title="Komponentin adı")
    for path in (f"/api/classes/{k['course']}/{k['groups'][0]}", f"/api/assignments/{a['id']}/status"):
        en = {x["key"]: x["name"] for x in k["lead"].get(path, lang="en").json["components"]}
        ru = {x["key"]: x["name"] for x in k["lead"].get(path, lang="ru").json["components"]}
        assert en["Sərbəst iş 2"] == "Independent work 2" and ru["Sərbəst iş 2"] == "Самостоятельная работа 2", path
