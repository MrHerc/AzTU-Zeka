"""The joint acceptance's screen findings on the demo (2026-12-22; tests/e2e/acceptance_pages.js, Playwright). Skipped
without node and Playwright, like test_merge_fixes_pages.py."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.integration.classfix import assignment, build_class, q, uid
from tests.integration.classfix import run as execute

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tests" / "e2e" / "acceptance_pages.js"
# a lab document's rubric of 5 points scaled to a maximum of 4 (DAY-1)
SCALED = {"criteria": [{"title": f"Meyar {i}", "levels": [{"title": "Tam", "points": p}, {"title": "Qismən", "points": p / 2}, {"title": "Yox", "points": 0}]}
                       for i, p in enumerate((1.6, 1.2, 1.2))]}


@pytest.fixture(scope="module")
def seen(app_db):
    node = shutil.which("node")
    if not node or subprocess.run([node, "-e", "require('playwright')"], capture_output=True, timeout=30).returncode:
        pytest.skip("node with Playwright is not installed")
    k = build_class(app_db, "ACC-2")
    work = assignment(k["lead"], k["course"], title="Laboratoriya", max_score=4, component="Laboratoriya / məşğələ", rubric=SCALED,
                      targets=[{"group_id": k["groups"][0]}])["id"]
    assert k["s1"].post(f"/api/assignments/{work}/submit", {"text": "Ölçmələr"}).status == 200
    given = {"work": work, "news": q("SELECT id FROM news WHERE status='published' AND important=1 ORDER BY id")[0]["id"],
             "docs": q("SELECT course_id FROM content_docs WHERE kind='lab_work'")[0]["course_id"]}
    execute("UPDATE courses SET teacher_id=? WHERE id=?", (uid("rauf"), given["docs"]))       # another teacher's course: the demo signs in one
    execute("INSERT INTO courses(code,name,term_id,credits,active) SELECT code, name, (SELECT id FROM academic_terms t WHERE t.id<>c.term_id ORDER BY id LIMIT 1), "
            "credits, 1 FROM courses c WHERE c.code='ELM-2105'")
    execute("INSERT INTO audit(ts,action,entity,detail) VALUES(?,?,?,?)", ("2026-12-22T00:10:00", "integrity_root_undelivered", "integrity_roots",
            "#1 genesis 2026-12-22: mail, sink; #3 daily 2026-12-21: sink"))
    group = execute("INSERT INTO study_groups(name,year,faculty_id,specialty_id) SELECT 'FRM-9', 2025, faculty_id, id FROM specialties ORDER BY id LIMIT 1")
    student = execute("INSERT INTO users(username,full_name,role,group_id,admission_year,status) VALUES('frm9','Formasız Tələbə','student',?,2025,'active')", (group,))
    given["formless"] = execute("INSERT INTO requests(type_code,student_id,data,status,step,created_at,updated_at,due_at) VALUES('enrollment_certificate',?,?,'in_progress',1,?,?,?)",
                                (student, '{"purpose": "Bank", "lang": "Azərbaycan dili"}', *["2026-11-19T09:00:00"] * 3))
    # an exam in draft and an open one that does not admit a student: 06:00Z is 10:00 on the university's clock
    exam = "INSERT INTO exams(course_id,title,opens_at,closes_at,duration_min,plan,status,secret,created_at) VALUES(?,?,'2026-12-01T06:00:00+00:00','2026-12-01T08:00:00+00:00',60,'[]',?,'x','x')"
    given["exams"] = execute("INSERT INTO courses(code,name,teacher_id,credits,department_id,term_id,active) SELECT 'NOTE-1','İmtahanlı fənn',?,5,department_id,term_id,1 "
                             "FROM courses WHERE id=1", (uid("rauf"),))       # its own course: an open exam closes the tutor to its students
    execute("INSERT INTO enrollments(user_id,course_id) VALUES(?,?)", (uid("s003"), given["exams"]))
    given["draft"] = execute(exam, (given["exams"], "Qaralama imtahan", "draft"))
    given["open"] = execute(exam, (given["exams"], "Açıq imtahan", "open"))
    execute("INSERT INTO exam_roster(exam_id,student_id,status,reason,added_at) VALUES(?,?,'excluded','not_admitted','x')", (given["open"], uid("s003")))
    run = subprocess.run([node, str(SCRIPT), app_db.url, json.dumps(given)], capture_output=True, text=True, timeout=900)
    assert run.stdout.strip(), run.stderr
    out = json.loads(run.stdout.strip().splitlines()[-1])
    assert "fatal" not in out, out["fatal"]
    return out


def got(seen, key):
    assert "error" not in seen[key], seen[key]
    return seen[key]


def test_the_sign_in_page_fits_a_phone_in_every_language(seen):
    s = got(seen, "LANG-3")
    assert len(s) == 6 and set(s.values()) == {0}, s


def test_the_phone_menu_takes_the_focus_and_closes_with_escape_and_back(seen):
    s = got(seen, "LANG-10")                                                              # DAY-7 too
    assert s["opened"] == {"open": True, "inert": True, "focus": "sb-close"}, s
    assert s["escaped"] == {"open": False, "inert": False, "focus": "bn-menu"}, s
    assert s["back"] == {"open": False, "inert": False, "hash": "#/student/courses"}, s
    assert s["turned"] == {"open": False, "inert": False}, s


def test_the_scope_picker_names_a_course_s_term(seen):
    s = got(seen, "RF-5")
    assert len(s) == 2 and len(set(s)) == 2, s


def test_the_page_hint_leaves_the_tutor_s_question_box_free(seen):
    s = got(seen, "DAY-6")
    assert s == {"before": [False, False], "hidden": "none"}, s


def test_a_page_guide_ends_with_its_page(seen):
    assert got(seen, "LANG-12") == {"card": False, "mask": False}


def test_every_page_guide_points_at_something_on_its_page(seen):
    s = got(seen, "STAFF-11")
    assert all(x["tours"] >= 5 and x["missing"] == [] for x in s.values()), s


def test_closing_search_and_the_radar_plan_gives_the_focus_back(seen):
    s = got(seen, "LANG-13")
    assert s["search"] == "search-btn" and s["plan"] in ("rd-make", "rd-make2"), s


def test_escape_in_a_shown_document_closes_its_dialog(seen):
    s = got(seen, "LANG-11")
    assert s["opener"] and not s["modal"] and s["focus"] == s["opener"], s


def test_a_page_of_another_role_opens_after_one_press(seen):
    assert got(seen, "STAFF-7") == {"role": "academic_office", "hash": "#/syllabi", "failed": False}


def test_a_score_from_a_scaled_rubric_is_saved(seen):
    assert got(seen, "DAY-1") == {"score": "3.4", "status": 200}


def test_a_student_reaches_the_ledger_and_reads_it_in_words(seen):
    assert got(seen, "DAY-12") == {"ledger": True, "legend": True, "raw": []}             # DAY-11, DAY-13 too


def test_the_office_opens_a_teacher_s_grid_in_view_and_in_the_third_person(seen):
    assert got(seen, "STAFF-13") == {"inView": True, "focus": True, "send": False, "own": False}


def test_saving_a_published_item_promises_no_notice(seen):
    asked = got(seen, "LANG-2")["asked"]
    assert "Yeni bildiriş göndərilmir" in asked and "bildiriş göndəriləcək" not in asked, asked


def test_the_department_head_s_first_crumb_opens(seen):
    s = got(seen, "LANG-4")
    assert not s["failed"] and s["hash"] != "#/teacher", s


def test_no_page_prints_a_stored_date_or_code(seen):
    s = got(seen, "LANG-7")                                                               # DAY-15, DAY-16, LANG-15 too
    assert not [k for k, v in s.items() if v["raw"] or v["code"]], s
    assert all(s[k]["shown"] for k in ("teacher /journal", "office /academic/integrity", "office /admin/directory", "student /student/attendance")), s


def test_cards_tiles_and_row_names_have_their_style(seen):
    s = got(seen, "STAFF-12")                                                             # STAFF-17 too
    assert s["pads"] and min(s["pads"]) > 0 and s["tiles"]["v"] >= 3 and s["tiles"]["v"] == s["tiles"]["l"] and s["names"] == ["none"], s


def test_russian_labels_fit_the_radar_table_the_menu_and_a_phone(seen):
    assert got(seen, "LANG-20") == {"out": 0, "menu": [], "cut": [], "names": {}}         # LANG-9 too


def test_the_audit_row_of_undelivered_roots_is_in_words(seen):
    s = got(seen, "LANG-15")
    assert s["az"] == ("Kök № 1 (Başlanğıc, 22.12.2026) çatdırılmayıb: E-poçt, Kənar fayl; "
                       "Kök № 3 (Gündəlik, 21.12.2026) çatdırılmayıb: Kənar fayl"), s
    assert not any(w in s[lang] for lang in ("en", "ru") for w in ("genesis", "daily", "sink", "2026-", "çatdırılmayıb")), s


def test_a_new_lab_document_proposes_the_next_free_number(seen):
    s = got(seen, "DAY-10")
    assert s["used"] and s["no"] == max(s["used"]) + 1, s


def test_the_administrator_s_journal_and_server_card_say_what_is_true(seen):
    s = got(seen, "STAFF-14")
    assert not s["lessons"] and not s["text"] and "Yoxdur" not in s["integrity"] and "Problem yoxdur" in s["integrity"], s


def test_a_refused_preview_names_what_the_registry_lacks(seen):
    s = got(seen, "FORM")
    for lang, words in (("az", "qrupun təhsil forması"), ("en", "the group's mode of study"), ("ru", "форма обучения группы")):
        assert words in s[lang], s


def test_the_exam_screens_ask_first_show_the_university_s_time_and_admit_by_exception(seen):
    s = got(seen, "NOTES")
    assert s["time"] == "01.12.2026 10:00 – 01.12.2026 12:00", s
    assert s["asked"] == ["İmtahan açılsın?", "İmtahan bağlansın?"] and s["status"] == ["draft", "open"], s
    assert s["admitted"] == {"before": 1, "after": 0, "roster": "exception"}, s
    assert "Müəllimin təhvil verdiyi" in s["office"] and "fakültənin dekanlığı bağlayır" in s["academic"], s
    assert s["crumb"] == "Əsas" and s["grades"][-2:] == ["İmtahan", "Cəm"], s
    assert s["hidden"] == {"az": 0, "en": 0, "ru": 0}, s
