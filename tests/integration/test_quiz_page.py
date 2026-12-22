"""The test page in a browser after the races audit (2026-12-22; C2, C3, S1, S4): one node run (tests/e2e/quiz.js,
Playwright, fake clock) sees every scenario; each test below asserts one. Skipped without node and Playwright."""
import json
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest

from zeka.legacy import store

from .staff_accounts import q, run
from .test_clubs_page import _playwright

SCRIPT = Path(__file__).resolve().parents[1] / "e2e" / "quiz.js"
pytestmark = pytest.mark.skipif(not _playwright(), reason="node with Playwright is not installed")


@pytest.fixture(scope="module")
def seen(app_db):
    uid = app_db.client("student").user["id"]
    src = q("SELECT q.* FROM quizzes q JOIN enrollments e ON e.course_id=q.course_id WHERE e.user_id=? AND q.published=1 ORDER BY q.id LIMIT 1", (uid,))[0]
    right = {i: json.loads(q("SELECT answer FROM questions WHERE id=?", (i,))[0]["answer"]) for i in json.loads(src["question_ids"])}
    given = {"right": {}}
    for name in ("opened", "shared", "reopened", "offline"):       # each scenario its own test: one attempt, 15 minutes
        given[name] = run("INSERT INTO quizzes(course_id,title,kind,question_ids,time_limit,attempts,published,created_at) VALUES(?,?,?,?,15,1,1,?)",
                          (src["course_id"], f"Səhifə sınağı: {name}", "practice", src["question_ids"], src["created_at"]))
        given["right"][given[name]] = right
    run("INSERT INTO attempts(quiz_id,user_id,answers,details,score,max_score,started_at) VALUES(?,?,?,'[]',0,?,?)",
        (given["reopened"], uid, json.dumps(right), len(right), store.iso(store.now() - timedelta(minutes=16))))
    node = subprocess.run([shutil.which("node"), str(SCRIPT), app_db.url, json.dumps(given)], capture_output=True, text=True, encoding="utf-8", timeout=180)
    assert node.stdout.strip(), node.stderr
    out = json.loads(node.stdout.strip().splitlines()[-1])
    assert "fatal" not in out, out["fatal"]
    return {**out, "full": f"{len(right)} / {len(right)}"}


def got(seen, key):
    assert "error" not in seen[key], seen[key]
    return seen[key]


def test_opening_the_page_uses_no_attempt(seen):
    assert got(seen, "opened") == {"before": 0, "after": 1}


def test_an_empty_page_that_ends_first_does_not_lose_the_other_s_answers(seen):
    s = got(seen, "shared")
    assert (s["phone"], s["laptop"]) == (seen["full"], seen["full"]) and s["kept"]


def test_no_answer_stays_in_the_browser(seen):
    assert got(seen, "shared")["stored"] == [], "a shared computer's next student could read them"


def test_a_page_reopened_just_after_the_end_sends_the_kept_answers(seen):
    assert got(seen, "reopened")["shown"] == seen["full"]


def test_answers_wait_for_the_connection(seen):
    assert got(seen, "offline") == {"waits": True, "shown": seen["full"]}
