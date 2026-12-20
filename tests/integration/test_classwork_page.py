"""Task 50 (CW-13; SA-15, SA-19, SA-42): "My work" in a browser (tests/e2e/classwork.js), at 1280 and 390 px in the light
and the dark theme: the menu entry, this week's deadlines on the home page and the schedule, the list, two files
uploaded and handed in with their "not scanned" label, no horizontal scroll on a phone; a title with markup stays text;
a classwork file is neither a service worker nor a page in a frame. The static rules of work.js are checked without a
browser."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.integration.classfix import assignment, due, q, student, upload

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tests" / "e2e" / "classwork.js"
WORK = ROOT / "frontend" / "js" / "work.js"
TITLE = "Om qanunu: laboratoriya hesabatı"
VIEWS = ("1280/light", "1280/dark", "390/light", "390/dark")


def test_work_js_puts_no_user_text_into_raw_markup():
    """SA-42: raw() never takes user text; no Markdown for user text; the upload is the raw route, one file at a time."""
    src = WORK.read_text(encoding="utf-8")
    assert not re.search(r"\b(raw|md)\(", src) and "innerHTML" not in src
    assert "/api/classwork/files?name=${encodeURIComponent(file.name)}" in src and "application/octet-stream" in src
    assert "/api/files" not in src.replace("/api/classwork/files", "")


def _playwright() -> bool:
    node = shutil.which("node")
    return bool(node) and subprocess.run([node, "-e", "require('playwright')"], capture_output=True, timeout=30, cwd=SCRIPT.parent).returncode == 0


browser = pytest.mark.skipif(not _playwright(), reason="node with Playwright is not installed")


@pytest.fixture(scope="module")
def seen(app_db):
    teacher, s = app_db.client("teacher"), student(app_db, "aysel")
    course = q("SELECT id FROM courses WHERE code='ELM-2105'")[0]["id"]
    assignment(teacher, course, title=TITLE, due_at=due(1)[:11] + "18:00")             # stays open: the home card and the schedule
    work = assignment(teacher, course, title="Kirxhof qanunları: hesabat", due_at=due(2))["id"]      # handed in by the browser
    xss = assignment(teacher, course, title="<img src=x onerror=window.__pwned=1>", body="[x](javascript:window.__pwned=1)")["id"]
    assert s.post(f"/api/assignments/{xss}/comments", {"body": "<img src=x onerror=window.__pwned=1>"}).status == 200
    f = upload(s, "sinaq.txt", b"<html><body><script>window.top.__pwned=1</script>salam</body></html>").json["id"]
    n0 = len(app_db.errors)
    out = subprocess.run([shutil.which("node"), str(SCRIPT), app_db.url, json.dumps({"work": work, "xss": xss, "file": f, "title": TITLE})],
                         capture_output=True, text=True, timeout=600)
    assert not app_db.errors[n0:], "the server logged an exception during the browser run:\n" + "\n".join(app_db.errors[n0:])
    assert out.stdout.strip(), out.stderr
    res = json.loads(out.stdout.strip().splitlines()[-1])
    assert "fatal" not in res, res["fatal"]
    return {**res, "work": work}


def got(seen, key):
    assert "error" not in seen[key], seen[key]["error"]
    return seen[key]


@browser
@pytest.mark.parametrize("view", VIEWS)
def test_my_work_is_in_the_menu_on_the_home_page_and_the_schedule(seen, view):
    v = got(seen, view)
    assert v["menu"] and v["homeCard"] and v["schedule"] and v["listed"], v
    if view.startswith("390"):
        assert v["bottom"] and not (v["homeWide"] or v["listWide"] or v["pageWide"]), "no horizontal scroll on a phone"


@browser
@pytest.mark.parametrize("view", ["1280/light", "390/dark"])
def test_two_files_are_uploaded_labelled_and_handed_in(seen, view):
    v = got(seen, view)
    assert v["uploaded"] and v["uploadStatuses"] == [200, 200], v
    assert v["labels"] == ["yoxlanılmayıb", "yoxlanılmayıb"] and v["warned"] == [False, True], "SA-19: code is opened by a program"
    assert v["handedIn"] and re.fullmatch(r"Versiya \d+", v["version"])
    assert v["kept"] == (0 if view == "1280/light" else 2), "a new version starts from the files of the last one"
    assert v["liveDone"] == "Yükləndi: kod.py", "CW-LA-02: a finished upload is said, not cleared"
    assert v["liveRefused"].startswith("kitab.docm: ") and "Makros" in v["liveRefused"], "a refused one is said with its reason"
    assert v["commentShown"] and v["commentFocus"] == "th-body" and v["threadKept"], \
        "CW-LA-01: a comment sent keeps the focus in its field and the thread's live region in place"


@browser
def test_markup_stays_text_and_a_file_never_runs_in_the_portal(seen):
    s = got(seen, "safety")
    markup = "<img src=x onerror=window.__pwned=1>"
    assert s["xssText"] and s["xssPage"] == {"title": markup, "imgs": 0, "ran": False, "comment": markup}
    assert s["worker"] == "refused", "SA-15: an octet-stream answer is never a service worker"
    assert s["frame"]["ran"] is False and s["frame"]["doc"] in (None, "", "blocked"), s["frame"]


@browser
def test_the_browser_run_had_no_error(seen):
    assert seen["errors"] == []
