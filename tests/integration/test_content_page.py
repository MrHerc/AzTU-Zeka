"""Task 53, batch D (C-30..C-33, C-35; SA-C22, SA-C24): the teaching documents' screens in a browser (tests/e2e/content.js).
A lab work from the material: a marked block edited and another confirmed, a block moved by the keyboard, the text there
after a reload; two windows: the 409 choice, one's own text kept as a version, the comparison; a text kept without a
connection in the tab only, gone after a save and after signing out, never offered to another teacher; the review (note,
return, resolve, the comparison with the earlier submission, approval), the publication, the assignment, the student's
page; no sideways scroll at 390 px; no script from a text. The static rules are checked without a browser."""
import json
import re
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path
from urllib.request import HTTPCookieProcessor

import pytest

from tests.integration.contentfix import COURSE, SYLLABUS, login, publish_syllabus
from zeka.legacy import store

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tests" / "e2e" / "content.js"
JS = ROOT / "frontend" / "js"
PAGES = ("teaching-docs.js", "teaching-doc-view.js", "teaching-doc-editor.js", "teaching-docs-review.js")


def test_a_typed_text_reaches_the_page_only_through_the_template_mdlite_and_tex():
    """SA-C22: raw() takes the output of tex() alone, no markup is built by hand, a figure is only an own route by number."""
    for name in PAGES:
        src = (JS / name).read_text(encoding="utf-8")
        assert "innerHTML" not in src and not re.search(r"(?<!\w)md\(", src), name
        assert all(".__html" in line for line in src.splitlines() if "insertAdjacentHTML" in line), name
        assert set(re.findall(r"(?<!\w)raw\(([^)]*)\)", src)) <= {"m"}, name                         # view.js: const m = tex(src, true)
        for url in re.findall(r'src="(/api/teaching-docs/files/[^"]*)"', src):
            assert "Number(" in url, (name, url)
    assert "const m = tex(src, true);" in (JS / "teaching-doc-view.js").read_text(encoding="utf-8")


def test_the_unsaved_text_stays_in_the_tab_under_its_user_and_goes_with_signing_out():
    """SA-C24: sessionStorage only, the key holds the user, the document and the revision, signing out drops every key."""
    for name in PAGES:
        src = (JS / name).read_text(encoding="utf-8")
        assert not re.search(r"localStorage|indexedDB|caches\.", src), name
        assert name == "teaching-doc-editor.js" or "sessionStorage" not in src, name
    src = (JS / "teaching-doc-editor.js").read_text(encoding="utf-8")
    assert "keep = `${PRE}${uid}:${did}:`" in src and "s.setItem(keep + rev," in src
    out = next(line for line in src.splitlines() if '"zeka:logout"' in line)
    assert "page.stop()" in out and "forget(PRE)" in out


def test_the_menus_lead_to_the_documents():
    src = (JS / "shell.js").read_text(encoding="utf-8")
    nav = src.split("const NAV = {", 1)[1].split("\n};", 1)[0]
    parts = re.split(r"\n  (\w+): ", "\n" + nav.strip("\n"))
    roles = dict(zip(parts[1::2], parts[2::2], strict=True))
    assert '["file", t("Tədris materialları"), "/teacher/docs"]' in roles["teacher"]
    assert '["file", t("Materialların təsdiqi"), "/dept/docs"]' in roles["dept_head"]
    assert not [r for r, text in roles.items() if r not in ("teacher", "dept_head") and ("/teacher/docs" in text or "/dept/docs" in text)]
    assert '"/teacher/docs?new=lab_work"' in src and 'content: ["file"' in src


def _playwright() -> bool:
    node = shutil.which("node")
    return bool(node) and subprocess.run([node, "-e", "require('playwright')"], capture_output=True, timeout=30, cwd=SCRIPT.parent).returncode == 0


browser = pytest.mark.skipif(not _playwright(), reason="node with Playwright is not installed")


@pytest.fixture(scope="module")
def seen(app_db):
    publish_syllabus(COURSE)
    lead = login(app_db, "teacher", "rauf")
    old = lead.post(f"/api/teaching-docs/courses/{COURSE}/docs", {"kind": "lab_work", "weeks": [4], "lab_no": 9}).json["doc"]["id"]
    publish_syllabus(COURSE, {**SYLLABUS, "aim": "Yeni nəşr"})
    r = app_db.client("admin").post("/api/directory/courses", {"code": "ELM-2105", "name": "Elektrik dövrələrinin nəzəriyyəsi", "credits": 6,
                                                               "teacher_id": lead.user["id"]})
    assert r.status in (200, 201), r.text
    publish_syllabus(r.json["id"])
    bare = next(x["id"] for x in lead.get("/api/teaching-docs/courses").json["items"] if not x["syllabus"])
    jar = next(h.cookiejar for h in login(app_db, "teacher", "leyla").opener.handlers if isinstance(h, HTTPCookieProcessor))
    n0 = len(app_db.errors)
    out = subprocess.run([shutil.which("node"), str(SCRIPT), app_db.url, json.dumps({
        "old": old, "next": r.json["id"], "bare": bare, "course": COURSE, "word": "gərginlik", "other": next(k.value for k in jar if k.name == "zeka_sid"), "due": (store.now() + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M")})],
        capture_output=True, text=True, encoding="utf-8", timeout=900)
    assert not app_db.errors[n0:], "the server logged an exception during the browser run:\n" + "\n".join(app_db.errors[n0:])
    assert out.stdout.strip(), out.stderr
    res = json.loads(out.stdout.strip().splitlines()[-1])
    assert "fatal" not in res, (res["fatal"], res)
    assert not res["errors"], res["errors"]
    return res


@browser
def test_the_dialog_asks_only_what_the_kind_needs(seen):
    assert seen["nav"] == "page"
    assert seen["kind_fields"] == ["lab_work:false", "lecture_notes guide:true", "guide:true"]
    assert seen["refused"]


@browser
def test_a_mark_changes_when_the_teacher_edits_or_confirms(seen):
    assert "Materialdan" in seen["marks"] and "Yoxlanmayıb" in seen["marks"] and seen["cite"] == 1
    assert seen["edited"] and seen["quoted"] and seen["confirmed"]
    assert seen["math"] == 1 and seen["rows"] == 6
    assert re.search(r"\d+ / \d+$", seen["moved"]) and seen["moved_focus"] == "b-up"                 # read out, the focus kept
    assert seen["after_reload"].startswith("Müəllimin düzəltdiyi mətn.") and seen["after_reload_blocks"] >= 3


@browser
def test_another_window_s_save_is_a_choice(seen):
    assert seen["stale"] == "Sənədi başqası dəyişib"
    assert seen["other_kept"] == "İkinci pəncərənin mətni"                                          # the working copy is the other window's
    assert seen["diff"] and seen["diff_marks"] >= 2
    assert seen["focus_back"] == ["compare", "compare"], "ACC-C-1: closing a dialog gives the focus back"


@browser
def test_a_text_without_a_connection_waits_in_the_tab_only(seen):
    assert seen["offline"].startswith("Saxlanılmayıb") and len(seen["offline_keys"]) == 1 and seen["offline_local"] == 0
    assert re.fullmatch(rf"zeka-doc:\d+:{seen['id']}:\d+", seen["offline_keys"][0])
    assert seen["restored_saved"] and seen["restored"]
    assert seen["before_logout"] == 1 and seen["after_logout"] == [] and seen["other_offer"] == 0


@browser
def test_the_review_and_the_publication(seen):
    assert seen["left"] == [] and seen["submitted"] and seen["read_marks"]
    assert "Nəzəri hissəni qısaldın" in seen["note"] and seen["return_needs"]
    assert seen["returned"] == "Nəzəri hissə uzundur" and seen["resolved"]
    assert "Nəzəri" in seen["head_diff"] and seen["approved"] and seen["published"]
    assert seen["official"] == 1 and seen["student_page"] == [200, True] and seen["student_draft"] == 404
    assert seen["assignment"] and seen["assignment_link"] == "Lab işini aç"


@browser
def test_a_phone_never_scrolls_sideways_and_the_sheet_opens(seen):
    assert set(seen["wide"].values()) == {0}, seen["wide"]
    assert seen["phone_blocks"] and seen["sheet"] and seen["sheet_shut"]


@browser
def test_no_text_runs(seen):
    assert "<img" not in seen["preview"] and "href" not in seen["preview"] and "<strong>qalın</strong>" in seen["preview"]
    assert seen["xss"] == [True, True, True, True]


@browser
def test_a_refused_save_moves_nobody(seen):
    """LA-01: the words typed in another section went into the refused formula."""
    assert seen["refused_stay"] == [True, "text", True] and seen["refused_text"]
    assert seen["refused_place"] == [True, "tex", "true", True] and seen["refused_gone"] == 0


@browser
def test_the_focus_stays_through_an_autosave(seen):
    """LA-02; COR-14: the title page is saved over the one the form was opened with."""
    assert seen["focus_kept"] == "td-print" and seen["meta"] == "Bakı"


@browser
def test_the_page_waits_for_a_draft_and_a_deleted_section_comes_back(seen):
    """COR-13, COR-2."""
    assert seen["busy"] == [True, False] and seen["draft_focus"] == "td-fill", seen["draft_focus"]
    assert seen["back"] and seen["back_focus"] == "td-title"


@browser
def test_a_refused_step_keeps_its_dialog_and_an_unchanged_text_is_not_sent(seen):
    """LA-07, WALK-C-12."""
    assert seen["kept_dialog"] == ["Bir az sonra yenidən cəhd edin", "Birinci nəşr", "tn-note"]
    assert seen["unchanged"][0] is True and seen["unchanged"][1].startswith("Mətn dərc olunmuş versiya ilə eynidir")


@browser
def test_a_newer_syllabus_a_copy_and_a_course_without_one(seen):
    """COR-11, COR-5, WALK-C-13."""
    assert seen["adopted"] and len(seen["copy_weeks"]) == 1 and seen["copy"] == [[3], 7]
    assert seen["bare"][:2] == [True, 1] and "Əvvəlcə fənnin sillabusu dərc olunmalıdır" in seen["bare"][2]


@browser
def test_the_document_s_words_are_azerbaijani_and_no_bar_hides_the_focus(seen):
    """LA-06, LA-03."""
    assert seen["english"] == "Add a section" and seen["document_words"] == ["Tam", "Yoxdur"]
    assert seen["hidden"] == []
