"""The syllabus approval in a real browser (tests/e2e/syllabus.js): the demo's department head and academic office from the
login page, the coverage report's "Bax", the editor's fields at 1280 and 390 px with the warnings, the picker, and the
reviewer's window through return, resubmission, approval and publication (the acceptance walk and audit of 2026-11-23);
then the review's findings: the user menu, the reviewer's window at 390 px, the bottom bar of the academic office.
The syllabus program's batch 4 (S12, S16, SA-15): the checklist (a block disables the submission, a line focuses its field),
a refused save's field, «Cədvəlim» by teaching week, the overview's row to the read screen, a section note written by the
dean's office and resolved by the teacher, the decision window's confirmation, protocol and values before and after, and
markup typed into the syllabus, a note, a return and a protocol that never runs.
A NICE sample is imported for the coverage report. Skipped without node and Playwright, like test_tt_pages.py."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import manage
from zeka.legacy import store

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tests" / "e2e" / "syllabus.js"
SAMPLE = ROOT / "tests" / "fixtures" / "nice_sample.json"


def _playwright() -> bool:
    node = shutil.which("node")
    return bool(node) and subprocess.run([node, "-e", "require('playwright')"], capture_output=True, timeout=30,
                                         cwd=SCRIPT.parent).returncode == 0


pytestmark = pytest.mark.skipif(not _playwright(), reason="node with Playwright is not installed")


@pytest.fixture(scope="module")
def seen(app_db):
    assert manage.main(["import-framework", "--file", str(SAMPLE)]) == 0
    c = store.connect()
    try:
        cid = store.row(c, "SELECT id FROM courses WHERE code='ELM-2105'")["id"]
        term = store.row(c, "SELECT id FROM academic_terms WHERE active=1")["id"]
        dep = store.row(c, "SELECT department_id FROM users WHERE username='kafedra'")["department_id"]
    finally:
        c.close()
    teacher = app_db.client("teacher")
    bare = app_db.client("admin").post("/api/directory/courses", {"code": "E2E-101", "name": "Materialsız fənn", "credits": 5, "term_id": term,
                                                                   "teacher_id": teacher.user["id"], "department_id": dep}).json["id"]
    r = subprocess.run([shutil.which("node"), str(SCRIPT), app_db.url, str(cid), str(bare)], capture_output=True, text=True, timeout=300)
    assert r.stdout.strip(), r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert "fatal" not in out, out["fatal"]
    return out


def got(seen, key):
    assert "error" not in seen[key], seen[key]["error"]
    assert not seen[key].get("errors"), seen[key]["errors"]
    return seen[key]


def test_the_login_page_offers_the_department_head_and_the_academic_office(seen):
    # walk D1: no demo role reached the department head's or the academic office's step
    s = got(seen, "login")
    assert {"dept_head", "academic_office"} <= set(s["cards"]) and s["role"] == "dept_head", s


def test_a_coverage_rows_button_opens_its_card_and_signs_nobody_in(seen):
    # walk D2: the login page's [data-role] handler stayed on #root and posted the work role's code to /api/auth/demo
    s = got(seen, "coverage")
    assert s["demoPosts"] == 0 and not s["toasts"], s
    assert s["card"], s
    # S9, S16: the courses of the programme and those whose outcomes this reader sees are two counts
    assert re.search(r"Fənlər: \d+, nəticələri sizə görünən: \d+\.", s["counts"]), s["counts"]


def test_a_course_without_material_says_so_and_the_teacher_writes_the_first_outcome(seen):
    # S12: the empty state names the missing material; the draft invents no outcome: an empty N1, focused, and a toast
    s = got(seen, "empty")
    assert "mühazirə materialı yüklənməyib" in s["text"], s
    # the acceptance re-check of 2026-12-20: a course with no Forma №3 import was told the draft sets up Forma №3's hours
    assert "Forma №3" not in s["text"] and "planın həftələrini və qiymətləndirməni qurur" in s["text"], s
    assert s["made"].startswith("Materiallarda nəticə qurmaq üçün mövzu tapılmadı") and s["focused"] == "outcomes.0.text" and s["n1"] == "", s
    assert s["again"] == "Layihəni yenidən hazırla", s


def test_the_editors_outcome_and_week_fields_are_readable_and_warn(seen):
    # walk D3: the outcome field was 100 px at 1280 and 48 at 390, a week's topic 51 px; plus the warnings (no block)
    s = got(seen, "editor")
    for width, low in (("1280", 500), ("390", 250)):
        for field in ("outcome", "topic", "activity"):
            assert s["seen"][width][field]["tag"] == "TEXTAREA" and s["seen"][width][field]["width"] >= low, (width, field, s["seen"])
        assert s["seen"][width]["pageScroll"] <= 0, s["seen"]
        # F4: rows=2 cut the text of 5 fields of 6 at 390 px; the check skipped every textarea
        assert not s["seen"][width]["cut"] and s["seen"][width]["outcome"]["fits"], (width, s["seen"][width])
    # S12: the tour's hint covered the field being typed into on a phone; on a desktop it stays
    assert s["seen"]["390"]["hint"] == "flex/none" and s["seen"]["1280"]["hint"] == "flex/flex", s["seen"]
    lines = s["first"]
    assert "N2: həftəlik planın heç bir həftəsində tədris olunmur" in lines, lines          # SYL-T1 (mutant M13: untaught: [])
    assert "N1: həftəlik planın heç bir həftəsində tədris olunmur" not in lines, lines
    assert {"N1: heç bir qiymətləndirmə komponentində yoxlanmır", "N2: heç bir qiymətləndirmə komponentində yoxlanmır"} <= set(lines), lines
    # SYL-T4: N1 (apply) is tagged evaluate, apply and a NICE item: only the Bloom tag of another level is named (M14, M15),
    # by the level's own key, never the assessment section's «Qiymətləndirmə» (SYL-W8)
    assert "N1: Bloom səviyyəsi «Tətbiq etmək», Bloom bəndi isə «Qiymətləndirmək»" in lines, lines
    # the checklist follows the editor: N2 is assessed once a component names it, N1 still is not
    assert "N1: heç bir qiymətləndirmə komponentində yoxlanmır" in s["after"], s["after"]
    assert "N2: heç bir qiymətləndirmə komponentində yoxlanmır" not in s["after"], s["after"]
    assert s["assessBoxes"] > 0 and not s["ran"]


def test_a_blocked_draft_cannot_be_submitted_and_the_checklist_and_a_refusal_lead_to_the_field(seen):
    # S12: «Təsdiqə göndər» is disabled and says why; a line of the checklist focuses its field; a weight the server refuses
    # (400 with ``where``) is marked aria-invalid, gets the focus and says why beside it
    s = got(seen, "checklist")
    assert s["submit"]["disabled"] and "blokları düzəldin" in s["submit"]["why"], s["submit"]
    assert s["line"]["where"].startswith("outcomes.") and s["focused"].startswith(s["line"]["where"]), s
    assert s["marked"]["invalid"] == ["assessment.0.weight"] and s["marked"]["active"] == "assessment.0.weight", s["marked"]
    assert s["marked"]["said"] == s["refused"] and "0,5–100" in s["refused"], s
    # «Bundan davam et» from a version without N3 says that N3's framework item will be dropped
    assert "N3: 1 bənd" in s["lose"] and "Çərçivə bəndləri itəcək" in s["lose"], s["lose"]
    assert not s["ran"]


def test_the_editor_shows_the_returned_versions_note(seen):
    # S12: the banner names the returned version and its note as written (SA-15)
    s = got(seen, "banner")
    assert "Versiya" in s["text"] and "geri qaytarılıb" in s["text"], s
    assert 'Ədəbiyyatı tamamlayın "><img src=x onerror=window.__x=1>' in s["text"] and not s["ran"], s


def test_the_syllabus_shows_my_timetable_and_each_weeks_lesson_dates(seen):
    # the owner's decision of 2026-12-04: the approved hours and the course's lessons; the weekly plan is tied to the dates
    s = got(seen, "editor")
    assert "Cədvəlim" in s["mine"] and "dərsi var" in s["mine"], s["mine"]
    assert s["weekDates"] > 0
    # review of 2026-12-04, row 6: a lesson in a week the plan has no row for is shown too, while the plan is shorter than
    # the term; the weeks are teaching weeks (7-day blocks from a Tuesday start): 28.12 is week 15, never a «week 16» (S9, S12)
    n = int(re.search(r"(\d+) dərsi var", s["mine"]).group(1))
    assert s["dated"] == n, (s["dated"], n)
    assert "Bazar ertəsi 28.12.2026" in s["mine"] and "Həftə 15" in s["mine"] and "Həftə 16" not in s["mine"], s["mine"]


def test_the_picker_resets_its_search_and_lists_bloom_by_level(seen):
    # walk D6
    s = got(seen, "picker")
    assert s["q"] == "" and s["codes"] == ["remember", "understand", "apply", "analyze", "evaluate", "create"], s


def test_a_course_with_no_syllabus_shows_a_reviewer_its_lessons_and_no_week_to_add(seen):
    # the walk of 2026-12 (S17): all 15 weeks were listed as «no row in the weekly plan: add the weeks»
    s = got(seen, "unwritten")
    assert s["warn"] == 0 and "həftə əlavə edin" not in s["mine"] and "həftəlik planda" not in s["mine"], s
    assert re.search(r"Semestrdə bu fənnin \d+ dərsi var\.", s["mine"]) and not s["errors"], s


def test_the_reviewer_reads_everything_approved_and_the_toast_names_the_step(seen):
    # walk D4 and D7
    s = got(seen, "review")
    for part in ("BLOOM", "evaluate", "Elektrik dövrələrinin nəzəriyyəsi, dərslik", "Mühazirə, sonra kiçik qruplarda məsələ həlli",
                 "Prerekvizitlər", "Gecikmiş işlər", "Fənnin təsviri", "Çap görünüşü", "Bloom bəndi fərqlidir", "Yoxlama siyahısı"):
        assert part in s["text"], part
    assert s["print"].startswith("/syllabus/") and "v=" in s["print"]
    assert s["returned"] == "Sillabus geri qaytarıldı" and not s["ran"]


def test_a_resubmission_shows_its_difference_from_the_returned_version(seen):
    # walk D5: the queue said «ilk dərc» and listed nothing
    s = got(seen, "resubmit")
    assert "Geri qaytarılmış versiyadan fərq: 1" in s["row"], s["row"]
    assert "Geri qaytarılmış versiyadan fərq (versiya" in s["text"] and "Ədəbiyyatı tamamlayın" in s["text"]
    assert s["approved"] == "Sillabus təsdiqləndi"


def test_the_decision_window_shows_each_value_before_and_after_and_the_protocol_as_written(seen):
    # S16: the added source is shown as it is now (none before); SA-15: markup in a return note, a source and a protocol
    # number is text on the window and the read screen, never run
    s = got(seen, "resubmit")
    added = [d for d in s["diff"] if "Elektrotexnikanın nəzəri əsasları" in d]
    assert added and "Əvvəl: —" in added[0] and '"><img src=x onerror=window.__x=1>' in added[0], s["diff"]
    assert s["protocol"] and not s["ran"], s


def test_a_ticked_permission_without_a_reason_says_so_and_publication_is_named(seen):
    # walk D7
    s = got(seen, "publish")
    assert s["first"] and not s["ran"], s                       # S16, SYL-W1: scores exist, the permission is on the first screen
    # SYL-W1, LA-2: refused for want of the permission, the box is in view and its checkbox has the focus, in the dialog
    assert s["okFocus"] == {"id": "sv-ok", "tag": "INPUT", "resolve": "", "inModal": True, "inView": True}, s
    assert s["tells"] == "", s                                  # SYL-W7: a first publication tells no student (C6)
    assert "xüsusi icazəsi" in s["blocked"] and s["noReason"] == "Xüsusi icazənin səbəbini şərhdə yazın" and s["done"] == "Sillabus dərc olundu", s


def test_the_tutor_settings_disable_the_modes_the_published_ai_policy_forbids(seen):
    # E8: the published syllabus's policy is «limited»: the explaining mode is disabled and says why, the others are not
    s = got(seen, "tutor")
    assert s["modes"] == {"socratic": False, "explain": True, "practice": False}, s
    assert s["why"] == ["Sillabusun AI siyasəti icazə vermir"], s


def test_the_dean_s_office_writes_a_note_from_the_overview_and_the_teacher_resolves_it(seen):
    # S16: the overview's row opens the read screen; a note on a section reaches the editor as written (SA-15), the head
    # teacher resolves it and the counter falls; the department head's navigation has the overview
    s = got(seen, "notes")
    assert s["hash"].startswith("#/syllabi/course/") and s["wrote"].startswith("Şərh yazıldı") and s["officeCount"] == "1", s
    assert 'N2 ölçülə bilən deyil "><img src=x onerror=window.__x=1>' in s["seen"] and s["before"] == "1", s["seen"]
    assert s["landed"]["tag"] == "H2" and not s["landed"]["resolve"], s   # LA-1: a second Enter resolves nothing
    assert s["resolved"] == "Şərh həll olundu" and s["after"] == "0", s
    assert s["nav"] == 1 and not s["ran"], s


def test_the_note_form_s_example_is_a_whole_hint_read_with_its_field_in_every_language(seen):
    # Q-2 (the acceptance of 2026-12-20): the «Bənd» field's example was a placeholder cut at 1440 px (ru: «Например:»)
    from zeka.core import i18n
    s = got(seen, "readLayout")
    assert set(s) == {f"{lg}@{w}" for lg in ("az", "en", "ru") for w in (1440, 390)}, s
    for key, x in s.items():
        lang = key.split("@")[0]
        assert x["hint"] == i18n.S("Məsələn: N2, həftə 3", lang) and x["lang"] == lang, (key, x)
        assert x["whole"] and x["placeholder"] == "" and x["pageScroll"] <= 0 and not x["errors"], (key, x)
    assert len({x["hint"] for x in s.values()}) == 3, "each language its own text"


def test_the_note_form_s_fields_line_up_and_no_line_of_the_read_screen_starts_with_a_separator(seen):
    # Q-4 and Q-5 (the acceptance of 2026-12-20), in each language at 1440 and 390 px; the fields beside each other line up,
    # else «Bənd» is under «Bölmə»
    from zeka.core import i18n
    for key, x in got(seen, "readLayout").items():
        lang = key.split("@")[0]
        if x["item"]["top"] < x["sec"]["bottom"]:
            assert abs(x["sec"]["top"] - x["item"]["top"]) <= 1, ("«Bölmə» and «Bənd» line up", key, x["sec"], x["item"])
        else:
            assert x["item"]["top"] >= x["sec"]["bottom"], ("«Bənd» on its own line", key, x["sec"], x["item"])
        assert abs(x["hintBox"]["left"] - x["item"]["left"]) <= 1 and x["hintBox"]["top"] >= x["item"]["bottom"], ("the hint under its field", key, x)
        assert i18n.S("Doğrulama kodu: {code}", lang, code="") in x["meta"], ("the published version's line has its code", key, x["meta"])
        assert x["starts"] == [], (key, x["starts"])


def test_the_note_form_never_squeezes_the_item_field_at_any_width(seen):
    # the Q-4 fix's grid could not wrap: from 984 to 1112 px (ru; en 984-1016) the «Bənd» input was 26 px, stuck 7 px out of
    # the «Rəy şərhləri» card and the page scrolled sideways (1024x768 among them); the card's badge passed its edge at ru 984-1024
    for lang in ("az", "en", "ru"):
        sweep = got(seen, "readLayout")[f"{lang}@1440"]["sweep"]
        assert sweep["bad"] == [], (lang, sweep["bad"][:5])
        assert sweep["beside"] > 0, (lang, "the two fields share a line on some screen")


def test_the_editor_never_scrolls_sideways_or_squeezes_a_field_at_any_width(seen):
    # the acceptance re-check of 2026-12-20: the editor scrolled sideways at az 984-1072 and ru 984-1152 px (1024x768: 17 and
    # 44 px), the «Ədəbiyyat» header's «Əlavə et» and the workload's hours past the side column's cards
    s = got(seen, "editorLayout")
    for lang in ("az", "en", "ru"):
        assert not s[lang]["errors"], (lang, s[lang]["errors"])
        assert s[lang]["badge"] == 1, (lang, "the literature's open note shows in its header")
        assert s[lang]["bad"] == [], (lang, s[lang]["bad"][:5])


def test_a_version_s_or_a_note_s_row_never_squeezes_its_text(seen):
    # Q-6 (the acceptance of 2026-12-20): «.grow» alone has a basis of 0, so a version's row squeezed its text column to 5-28 px
    # for 59-66 px of text instead of wrapping its badge and buttons under it: the date ran under «Dərc olunub», «·» stood on
    # its own line (the editor at 1440, 1024 and 390 px, the read screen at 984-1272 px, a note at 984-1064 px), az/en/ru
    read, editor = got(seen, "readLayout"), got(seen, "editorLayout")
    for key, x in read.items():
        assert x["rows"] >= 4 and x["squeezed"] == [], (key, x["rows"], x["squeezed"])   # the read screen at 1440 and 390 px
    for lang in ("az", "en", "ru"):
        assert [b for x in (read[f"{lang}@1440"]["sweep"], editor[lang]) for b in x["bad"] if b["squeezed"]] == [], lang
        x = editor[lang]
        assert x["rows"] >= 4 and len(x["dated"]) >= 3, (lang, x["rows"], x["dated"])
        # the editor's «date · author» keeps its separator to the date, as the read screen does (Q-5's SEP)
        assert all("\u00a0· " in d and " ·" not in d for d in x["dated"]), (lang, x["dated"])
        # Q-6's recheck: a prerequisite search's result rows («code · name» beside «Əlavə et») are in the sweep above and keep
        # «·» to the code; at 984-1160 px their column was 58-94 px for 118 px of text and «·» stood alone
        assert len(x["found"]) >= 2, (lang, x["found"])
        assert all("\u00a0· " in d and " ·" not in d for d in x["found"]), (lang, x["found"])


def test_the_reviewers_window_fits_a_phone(seen):
    # F2: at 390 px the window was 431 px wide; its close button, the comment box and «Təsdiqlə» were cut off
    s = got(seen, "narrow")
    assert s["view"] == 390 and s["modal"] <= 390 and max(s["close"], s["note"], s["buttons"]) <= 390, s
    # S16: a refusal of the gate (409 with items) lists what to fix in the window
    assert s["gated"] == "Sillabusda düzəldilməli problemlər var" and not s["gate"]["hidden"], s
    assert "İmtahanın çəkisi universitetin qaydasına görə 40 olmalıdır" in s["gate"]["text"] and "Blok" in s["gate"]["text"], s
    # LA-2: the refusal keeps the focus in the dialog: the gate's list, a slow 400 of an approval its protocol's number
    assert s["gateFocus"]["id"] == "sv-gate" and s["gateFocus"]["inModal"], s
    assert s["badFocus"]["id"] == "sv-pno" and s["badFocus"]["inModal"], s


def test_the_read_screen_decides_the_version_waiting_under_a_newer_draft(seen):
    # SYL-R2, SYL-W2: the waiting version opens by default with «Qərar ver», and the window decides it
    s = got(seen, "pending")
    assert s["draft"] > s["waiting"] and s["shown"] == s["waiting"] and s["offered"], s
    assert s["approved"] == "Sillabus təsdiqləndi" and s["returned"] == "Sillabus geri qaytarıldı", s
    # SYL-W7: over a published version the office's window says a comment tells the enrolled students, and the field names it
    assert "tələbələrə «Fənnin sillabusu yeniləndi» bildirişi göndərilir" in s["tells"] and s["described"] == "sv-tells", s


def test_the_user_menu_fits_the_screen_and_has_one_switcher_per_kind(seen):
    # F1: with 7 demo roles and the second switcher the menu was 785 px: «Çıxış» at y=818 of 720 could not be clicked,
    # and the tour hint covered the menu; F5: the head's «Rolu dəyiş» listed only its own role; SYL-T3 (mutant M19):
    # the demo's own-role switcher, shown in the demo too, was checked nowhere
    s = got(seen, "menu")
    for key, m in s.items():
        assert m["reachable"] and m["logout"] == "login" and not m["errors"], (key, m)
    office, head = s["office@1280"], s["dept_head@1280"]
    assert office["roleTo"] == ["office", "academic_office"] and office["labels"] == ["Demo: rolu dəyiş", "Bu istifadəçinin rolları"], office
    assert head["roleTo"] == [] and head["labels"] == ["Demo: rolu dəyiş"], head


def test_the_academic_offices_bottom_bar_is_its_own(seen):
    # F9: it borrowed the dean's office's bar (the registry and support desk pages of another role) and had no syllabus
    assert got(seen, "bottom")["paths"] == ["/office", "/syllabi", "/admin/timetable", "/journal"]
