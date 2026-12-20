"""Browser regression tests for the integrity review's screen findings (Task 49 review: A11Y-1, A11Y-2, WALK-INT-1,
WALK-INT-5, WALK-INT-6). One node run (tests/e2e/integrity_ui.js, Playwright) sees every scenario on the demo: the summer school's
closed statement (docs/DEMO.md §10), a nightly check's run, a draft exam of the demo teacher's course. Skipped without
node and Playwright, like test_exam_page.py."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from zeka.legacy import store

SCRIPT = Path(__file__).resolve().parents[1] / "e2e" / "integrity_ui.js"


def _playwright() -> bool:
    node = shutil.which("node")
    return bool(node) and subprocess.run([node, "-e", "require('playwright')"], capture_output=True, timeout=30).returncode == 0


pytestmark = pytest.mark.skipif(not _playwright(), reason="node with Playwright is not installed")


@pytest.fixture(scope="module")
def seen(app_db):
    from zeka.modules.integrity import check
    from zeka.modules.integrity import service as integrity
    teacher = app_db.client("teacher")
    course = teacher.get("/api/courses").json[0]["id"]
    c = store.connect()
    try:
        summer = store.row(c, "SELECT co.id, co.term_id FROM courses co JOIN academic_terms t ON t.id=co.term_id WHERE t.code LIKE '%-S'")
        for i in range(3):
            c.execute("INSERT INTO questions(course_id,qtype,text,options,answer,unit,explanation,difficulty,topic,status,purpose,created_at) "
                      "VALUES(?,'numeric',?,'[]',?,'','izah','Asan','Om','approved','exam','x')", (course, f"səhifə sualı {i}", str(i)))
        integrity.record_check(c, check.run(c))
        c.commit()
    finally:
        c.close()
    exam = teacher.post(f"/api/courses/{course}/exams", {"title": "Səhifə imtahanı", "day": store.now().date().isoformat(), "start": "00:01",
                                                         "end": "23:59", "duration_min": 60, "plan": [{"count": 3}]})
    assert exam.status == 200, exam.text
    more = {"summer": summer["term_id"], "summer_course": summer["id"], "course": course, "exam": exam.json["id"]}
    run = subprocess.run([shutil.which("node"), str(SCRIPT), app_db.url, json.dumps(more)], capture_output=True, text=True, timeout=300)
    assert run.stdout.strip(), run.stderr
    out = json.loads(run.stdout.strip().splitlines()[-1])
    assert "fatal" not in out, out["fatal"]
    return out


def got(seen, key):
    assert "error" not in seen[key], seen[key]
    return seen[key]


def test_a_dialog_opened_from_a_dialog_keeps_the_focus_and_gives_it_back_to_the_first_opener(seen):
    s = got(seen, "A11Y-1")
    assert s["dialogs"] == 1 and s["held"], "the retake sheet's dialog holds the focus"
    assert s["back"]["connected"] and s["back"]["st"], "Escape: back on the «Aç» button that opened the statement"


def test_a_passed_check_and_a_sent_root_are_read_in_words(seen):
    s = got(seen, "A11Y-2")
    assert s["runs"], "a run with passed checks is on the page"
    assert all(s["runs"]) and all(s["roots"]), s


def test_a_grade_table_with_locked_cells_never_widens_the_phone_page(seen):
    s = got(seen, "WALK-INT-1")
    assert s["hidden"] and s["scroll"] <= s["client"], s


def test_a_click_after_the_exam_tab_re_renders_sends_one_request(seen):
    s = got(seen, "WALK-INT-6")
    assert s["posts"] == ["open", "close"] and s["modals"] == 1, s


def test_the_reason_typed_for_a_second_factor_reset_goes_on_to_the_request(seen):
    assert got(seen, "WALK-INT-5")["reason"] == "Müəllim telefonunu itirib, ərizə yazıb"
