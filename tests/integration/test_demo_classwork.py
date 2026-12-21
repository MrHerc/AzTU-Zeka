"""Task 50 (CW-53): the demo's classwork. A fresh demo database gives the demo student every state in «İşlərim»
(to do, revision, missing, handed in, returned), the demo teacher non-zero counters in «Siniflərim», a draft only its
teacher sees, a post, journal drafts of the scores and a similarity hint; the seed is deterministic (random.Random(42),
times from today) and prod seeds none of it (tests/integration/test_modes.py)."""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from zeka.legacy import store

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def demo(app_db):
    c = store.connect()
    try:
        cid = store.row(c, "SELECT id FROM courses WHERE code='ELM-2105'")["id"]
    finally:
        c.close()
    return {"student": app_db.client("student"), "teacher": app_db.client("teacher"), "course": cid}


def test_the_demo_student_has_work_in_every_state(demo):
    w = demo["student"].get("/api/me/work").json
    assert {x["state"] for x in w["items"]} >= {"assigned", "revision", "missing", "submitted", "returned"}, w["items"]
    assert all(w["counts"][k] for k in ("todo", "missing", "submitted", "returned")), w["counts"]
    back = next(x for x in w["items"] if x["state"] == "returned")
    assert back["submission"]["score"] is not None and back["submission"]["feedback"]
    sent = next(x for x in w["items"] if x["state"] == "submitted")
    assert "score" not in sent["submission"] and "rubric_marks" not in sent["submission"], "graded, not returned: hidden (SA-06)"
    soon = demo["student"].get("/api/me/work?days=7").json["items"]
    assert any(x["state"] == "assigned" for x in soon), "a deadline this week for the home page"
    titles = {x["title"] for x in w["items"]}
    assert "Kurs layihəsinin planı" not in titles, "the scheduled draft is not the student's yet"
    feed = demo["student"].get(f"/api/courses/{demo['course']}/posts").json
    assert feed["items"] and "Laboratoriya işi 2" in feed["items"][0]["body"]


def test_the_demo_teacher_has_classes_with_counters_a_draft_and_a_hint(demo):
    teacher, cid = demo["teacher"], demo["course"]
    cards = [x for x in teacher.get("/api/classes").json["cards"] if x["course_id"] == cid]
    assert cards and all(sum(x[k] for k in ("ungraded", "missing", "late", "unreturned")) for x in cards), cards
    assert all(sum(x[k] for x in cards) for k in ("ungraded", "missing", "late", "unreturned"))
    mine = teacher.get(f"/api/courses/{cid}/assignments").json
    assert any(a["published_at"] is None and a["publish_at"] for a in mine), "a scheduled draft"
    rubric = next(a for a in mine if a["rubric"])
    assert json.loads(rubric["rubric"])["criteria"]
    assert teacher.put(f"/api/assignments/{rubric['id']}", {"title": rubric["title"], "due_at": rubric["due_at"]}).status == 200, \
        "CW-R7: the seeded rubric, graded, is the one an edit sends back"
    c = store.connect()
    try:
        flagged = store.row(c, "SELECT submission_id FROM submission_flags LIMIT 1")
        drafts = store.row(c, "SELECT COUNT(*) n FROM grades WHERE course_id=? AND component IN ('Sərbəst iş 2', 'Kollokvium 1')", (cid,))["n"]
        queued = store.row(c, "SELECT COUNT(*) n FROM submission_texts WHERE state='queued'")["n"]
    finally:
        c.close()
    assert flagged and drafts and queued == 0, (flagged, drafts, queued)
    hint = teacher.get(f"/api/submissions/{flagged['submission_id']}").json["flags"]
    assert hint and hint[0]["kind"] == "text" and hint[0]["other"]
    status = teacher.get(f"/api/assignments/{rubric['id']}/status").json
    work = [r for r in status["rows"] if r["submission_id"]]
    assert work and all(v["receipt_ok"] is not False for r in work[:5] for v in teacher.get(f"/api/submissions/{r['submission_id']}").json["versions"]), \
        "every seeded version's receipt holds"


SEED = """
import json, sys
from datetime import datetime
sys.path.insert(0, sys.argv[1])
from zeka.core import clock
from zeka.legacy import store
from datetime import timezone
clock.now = lambda: datetime(2026, 11, 19, 6, 0, tzinfo=timezone.utc)
store.init()
c = store.connect()
out = {t: [list(r) for r in c.execute(f'SELECT * FROM "{t}" ORDER BY 1')] for t in
       ("assignments", "submissions", "submission_versions", "submission_revisions", "submission_flags", "class_posts")}
print(json.dumps(out, ensure_ascii=False, default=str))
"""


def test_the_seed_is_deterministic(tmp_path):
    digests = []
    for n in (1, 2):
        env = {**{k: v for k, v in os.environ.items() if not k.startswith("ZEKA_")}, "ZEKA_DATA": str(tmp_path / f"d{n}"),
               "PYTHONIOENCODING": "utf-8", "ZEKA_JOBS": "0"}
        run = subprocess.run([sys.executable, "-c", SEED, str(ROOT / "backend")], env=env, capture_output=True, text=True,
                             encoding="utf-8", timeout=300)
        assert run.returncode == 0, run.stderr[-2000:]
        rows = json.loads(run.stdout)
        assert rows["assignments"] and rows["submissions"] and rows["submission_revisions"] and rows["submission_flags"]
        digests.append(hashlib.sha256(run.stdout.encode("utf-8")).hexdigest())
    assert digests[0] == digests[1]
