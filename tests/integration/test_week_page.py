"""Task 54 (U-01 to U-08; STA-14, STA-21, STA-34, STA-44): «Mənim həftəm» and the home page's «Bu gün» card in a browser
(tests/e2e/week.js). The whole walk in az, en and ru: a suggestion accepted, moved (a refusal told in the form), deleted,
turned off and on again; the deadline list; a warning with its numbers, its one step and its muting; the assistant; the
calendar feed. 390 px: no sideways scroll. The pages' static rules are checked without a browser."""
import json
import os
import re
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest

from tests.integration.classfix import assignment, due, q, run, student, uid
from tests.integration.test_planner_week import exam_row, roster
from zeka.legacy import store

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tests" / "e2e" / "week.js"
JS = ROOT / "frontend" / "js"
LANGS = ("az", "en", "ru")
TITLE, LATE, HOSTILE = "Həftənin hesabatı", "Gecikmiş hesabat", "<img src=x onerror=window.__x=1>"


def label(text: str, lang: str) -> str:
    return text if lang == "az" else json.loads((ROOT / "frontend" / "locales" / f"{lang}.json").read_text(encoding="utf-8"))[text]


# ---------------------------------------------------------------- static rules
def test_the_page_keeps_nothing_and_shows_every_word_as_text():
    """STA-44: no browser storage; STA-34: no raw markup, Markdown or innerHTML, so neither a model's nor a teacher's text
    is markup; STA-14: every link is a hash route; WCAG 2.5.7: nothing is dragged."""
    src = (JS / "week.js").read_text(encoding="utf-8")
    assert not re.search(r"Storage|indexedDB|caches\.|document\.cookie", src)
    assert not re.search(r"\b(raw|md|mdLite)\(|innerHTML|insertAdjacentHTML", src)
    links = re.findall(r'href="([^"]*)"', src)
    assert links and all(x.startswith("#") for x in links), [x for x in links if not x.startswith("#")]
    assert not re.search(r"draggable|dragstart|location\.href|window\.open", src)
    assert re.search(r'id="wk-answer" aria-live="polite"', src) and src.count('role="alert"') == 2


def test_the_home_page_draws_the_day_once():
    """U-04: the day comes from the planner; the server's second list of today's classes and the old deadline card are gone."""
    home = (JS / "student.js").read_text(encoding="utf-8")
    assert "todayCard(day, warn)" in home and "work-week" not in home and "d.today.map" not in home
    assert "weekDeadlinesCard" not in (JS / "work.js").read_text(encoding="utf-8")


def test_the_menu_leads_to_the_week_with_its_badge():
    src = (JS / "shell.js").read_text(encoding="utf-8")
    assert '["list", t("Mənim həftəm"), "/student/week", "week"]' in src and '["calendar", t("Həftəm"), "/student/week", "week"]' in src


# ---------------------------------------------------------------- the browser
def _playwright() -> bool:
    node = shutil.which("node")
    return bool(node) and subprocess.run([node, "-e", "require('playwright')"], capture_output=True, timeout=30, cwd=SCRIPT.parent).returncode == 0


browser = pytest.mark.skipif(not _playwright(), reason="node with Playwright is not installed")


@pytest.fixture(scope="module")
def seen(app_db):
    teacher, s = app_db.client("teacher"), student(app_db, "aysel")
    course = q("SELECT id FROM courses WHERE code='ELM-2105'")[0]["id"]
    work = assignment(teacher, course, title=TITLE, max_score=5, due_at=due(2)[:11] + "09:00")["id"]
    late = assignment(teacher, course, title=LATE, due_at=due(2))["id"]
    run("UPDATE assignments SET due_at=? WHERE id=?", ((store.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"), late))
    assignment(teacher, course, title=HOSTILE, due_at=due(1)[:11] + "20:00")
    out_exam = exam_row(course, "Buraxılmadığım imtahan", store.now() + timedelta(days=1))
    roster(out_exam, "aysel", "excluded")
    t = store.iso(store.now())
    run("DELETE FROM planner_warnings WHERE student_id=?", (uid("aysel"),))
    run("INSERT INTO planner_warnings(student_id,course_id,kind,level,facts,first_at,updated_at,level_since) VALUES(?,?,?,?,?,?,?,?)",
        (uid("aysel"), course, "attendance", "critical", json.dumps({"planned_hours": 60, "missed_hours": 14, "unexcused_hours": 12, "excused_hours": 2,
                                                                    "allowed_hours": 15, "limit_percent": 25, "per_lesson": 2, "left": 0}), t, t, t))
    other = next(x["id"] for x in s.get("/api/planner/deadlines").json["courses"] if x["id"] != course)
    n0 = len(app_db.errors)
    out = subprocess.run([shutil.which("node"), str(SCRIPT), app_db.url, json.dumps({
        "work": work, "late": late, "title": TITLE, "late_title": LATE, "other": other, "shots": os.environ.get("WEEK_SHOTS", "")})],
        capture_output=True, text=True, timeout=900)
    assert not app_db.errors[n0:], "the server logged an exception during the browser run:\n" + "\n".join(app_db.errors[n0:])
    assert out.stdout.strip(), out.stderr
    res = json.loads(out.stdout.strip().splitlines()[-1])
    assert "fatal" not in res, res["fatal"]
    assert not res["errors"], res["errors"]
    return res


def got(seen, key):
    assert "error" not in seen[key], (seen[key]["error"], seen[key])
    return seen[key]


@browser
@pytest.mark.parametrize("lang", LANGS)
def test_a_suggestion_is_accepted_moved_deleted_turned_off_and_back(seen, lang):
    w = got(seen, lang)
    assert w["nav"] == ["/student/week"] and w["days"] == 7 and w["columns"] == 7 and w["next"] == 0, w
    assert w["word"] == label("təklif", lang) and w["dashed"] == "dashed" and w["excluded"] >= 1
    assert w["split"] == [], "LA-11: a long word breaks with a hyphen or not at all"
    assert w["hours"] and all("≈\u00a0" in x and "≈ " not in x for x in w["hours"]), "«≈» stays on the line of its number"
    assert w["suggested"] >= 1 and w["blocks0"] == 0 and w["accepted"] and w["acceptFocus"], w
    assert w["dayOptions"] == 15 and w["refused"] and w["stillOpen"] and w["moved"], "a refusal is told in the form, which stays open"
    assert lang != "az" or w["refused"] == "Blok son vaxtdan sonra ola bilməz"
    assert w["deleted"] and w["skipped"] and w["skipFocus"] and w["restored"] and w["other"], w


@browser
@pytest.mark.parametrize("lang", LANGS)
def test_the_deadlines_are_one_list_with_a_status_in_words(seen, lang):
    w = got(seen, lang)
    assert w["listed"] == [True, True] and w["all"] and w["filtered"] and w["filterFocus"] == "wk-open" and w["rowLeads"], w
    assert label("Vaxtı keçib", lang) in w["lateState"] and label("hələ qəbul olunur", lang) in w["lateState"] and w["noScore"]


@browser
@pytest.mark.parametrize("lang", LANGS)
def test_a_warning_says_its_numbers_and_one_step_and_is_muted(seen, lang):
    w = got(seen, lang)
    assert w["level"] == label("Kritik", lang) and w["source"] == "#/student/attendance" and set(w["steps"]) == {1}, w
    assert "60" in w["warning"] and "25%" in w["warning"] and label("Necə hesablanıb", lang) in w["warning"]
    assert w["step"].startswith("/messages?to=") and w["stepLeads"] and w["stepBack"], w
    assert w["heading"] == label("Erkən xəbərdarlıqlar", lang)
    assert w["badge"] == "1" and w["muted"] and w["muteFocus"] and w["badgeGone"] and w["unmuted"], w
    assert label("Davamiyyət", lang) in w["mutedLine"] and label("Aç", lang) in w["mutedLine"]


@browser
@pytest.mark.parametrize("lang", LANGS)
def test_a_ready_question_is_answered_and_its_number_leads_to_the_row(seen, lang):
    w = got(seen, lang)
    assert w["live"] == "polite" and LATE in w["answer"] and "[1]" in w["answer"] and w["refLeads"], w
    assert w["refNames"] and all(name == f"{shown} {label('Aç', lang)}" for shown, name in w["refNames"]), w["refNames"]     # WCAG 2.5.3
    assert w["kept"] == "" and w["unknown"] == ["#/student/tutor", "#/student/campus"] and w["today"], w


@browser
@pytest.mark.parametrize("lang", LANGS)
def test_the_feed_is_shown_once_and_its_extras_are_explained(seen, lang):
    """STA-21: turning the extras on names who sees them, with «Yenilə» beside; off again, the feed is what it was;
    STA-44: the address is gone after a reload."""
    w = got(seen, lang)
    assert label("Bu ünvanı bilən hər kəs son vaxtları da görəcək; əmin deyilsinizsə, ünvanı yeniləyin.", lang) in w["shared"]
    assert label("Yenilə", lang) in w["shared"] and w["fullHolds"] and w["same"], w
    assert w["stopped"] == label("Təqvim xidmətinin artıq götürdüyü hadisələr onun özündə qala bilər.", lang)
    assert w["region"] == ["polite", "", False] and w["regionStays"], "LA-10: the region is there first, its text changes"
    assert w["offNote"] == [False, ""], "WALK-STU-6: without an address there is nothing to renew"
    assert w["renewed"] == [404, "string"], "«Yenilə» ends the old address"
    assert w["kept2"] == {"page": False, "local": False, "session": False} and w["hiddenAfter"] and w["off"], w


@browser
@pytest.mark.parametrize("lang", LANGS)
def test_the_settings_refuse_no_day_and_zero_blocks_ends_the_suggestions(seen, lang):
    w = got(seen, lang)
    assert label("Gündə təklif olunan blokların ən çox sayı", lang) in w["maxLabel"]
    assert w["noDay"] and w["none"] and w["back"], w
    assert w["hostileText"] and w["safe"] == {"ran": False, "csp": []}, w


@browser
def test_the_home_page_shows_each_class_and_deadline_once_and_its_guide_works(seen):
    h = got(seen, "home")
    assert h["once"] and h["lessons"] and HOSTILE in h["now"] and not h["absences"], h
    assert 1 <= h["warnButtons"] <= 3 and "Bu gün" in h["tour"] and len(h["tour"]) == 4, h


@browser
@pytest.mark.parametrize("view", ["390/light", "390/dark"])
def test_a_phone_never_scrolls_sideways_and_marks_the_week(seen, view):
    v = got(seen, view)
    assert [v[k] for k in ("home", "week", "deadlines", "warnings", "exportWide")] == [0] * 5 and v["columns"] == 1, v
    assert v["bar"] == [["/student/week", "Həftəm"]], v
    assert v["clear"] and v["asked"], "the page tour's hint leaves the assistant's form reachable"


@browser
def test_a_model_s_answer_stays_text_with_its_rows_under_it(seen):
    m = got(seen, "model")
    assert m["text"] and m["nodes"] == 0 and m["rows"] == ["Serverin sətri"] and m["engine"] and not m["ran"], m
    assert m["refName"] == "[1] Serverin sətri", "a model's number names the server's row, after the visible number"
    assert m["refusal"] == "Çox sayda sorğu <b>x</b>"
