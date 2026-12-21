"""Task 52 (SC-03): the demo's conversations and office hours. A fresh demo database gives the demo student two direct
conversations and a class conversation, the demo teacher one unread message, the department head a conversation with
a member of staff and two teachers office hours; the seed makes no notice, e-mail or push, finds its messages by search
and is deterministic (times from the seed's clock); prod seeds none of it (tests/integration/test_modes.py)."""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from zeka.legacy import store

ROOT = Path(__file__).resolve().parents[2]
TABLES = ("conversations", "conversation_members", "conversation_targets", "channel_reads", "conversation_messages",
          "message_terms", "office_hours")


def test_the_demo_student_has_two_conversations_and_a_class_conversation(app_db):
    s = app_db.client("student")
    box = s.get("/api/messaging/conversations").json
    assert len(box["items"]) == 2 and len(box["channels"]) == 1, box
    assert {x["other"]["full_name"] for x in box["items"]} == {"Rauf Əliyev", "Leyla Həsənova"}
    assert all(x["unread"] == 0 for x in box["items"]) and box["channels"][0]["unread"], "the class conversation has news"
    ch = s.get(f"/api/messaging/conversations/{box['channels'][0]['id']}").json
    assert ch["can_write"] and len(ch["messages"]) == 4 and ch["messages"][-1]["mentions"], ch
    rauf = next(x for x in box["items"] if x["other"]["full_name"] == "Rauf Əliyev")
    page = s.get(f"/api/messaging/conversations/{rauf['id']}").json
    assert page["can_write"] and page["read_up_to"] < page["last_id"], "the teacher has not read the last one yet"
    found = s.get("/api/messaging/search?q=Kirxhof").json
    assert found["items"], "the seeded messages are found by search"
    assert s.get("/api/badges").json["messages"] == 1


def test_the_demo_teacher_has_one_unread_and_staff_a_conversation(app_db):
    t = app_db.client("teacher")
    assert t.get("/api/badges").json["messages"] == 1
    box = t.get("/api/messaging/conversations").json
    assert sum(x["unread"] for x in box["items"]) == 1 and len(box["items"]) == 2 and len(box["channels"]) == 1, box
    head = app_db.client("dept_head").get("/api/messaging/conversations").json
    assert len(head["items"]) == 1 and head["items"][0]["unread"] == 0, head
    hours = t.get("/api/office-hours").json
    assert hours and hours[0]["capacity"] == 2, hours


def test_the_seed_makes_no_notice_mail_or_push(app_db):
    c = store.connect()
    try:
        n = {k: store.row(c, sql)["n"] for k, sql in (
            ("notifications", "SELECT COUNT(*) n FROM notifications WHERE kind IN ('dm', 'channel', 'moderation', 'schedule')"),
            ("outbox", "SELECT COUNT(*) n FROM outbox WHERE kind IN ('dm', 'channel', 'schedule')"),
            ("push", "SELECT COUNT(*) n FROM push_outbox WHERE kind IN ('dm', 'channel', 'schedule')"),
            ("notices", "SELECT COUNT(*) n FROM channel_notices"),
            ("notified", "SELECT COUNT(*) n FROM conversation_members WHERE notified_id > 0"),
            ("bookings", "SELECT COUNT(*) n FROM office_bookings"))}
    finally:
        c.close()
    assert not any(n.values()), n


SEED = """
import json, sys
from datetime import datetime, timezone
sys.path.insert(0, sys.argv[1])
from zeka.core import clock
from zeka.legacy import store
clock.now = lambda: datetime(2026, 11, 19, 6, 0, tzinfo=timezone.utc)
store.init()
c = store.connect()
print(json.dumps({t: [list(r) for r in c.execute(f'SELECT * FROM "{t}" ORDER BY 1, 2, 3')] for t in sys.argv[2:]}, ensure_ascii=False, default=str))
"""


def test_the_seed_is_deterministic(tmp_path):
    digests = []
    for n in (1, 2):
        env = {**{k: v for k, v in os.environ.items() if not k.startswith("ZEKA_")}, "ZEKA_DATA": str(tmp_path / f"d{n}"),
               "PYTHONIOENCODING": "utf-8", "ZEKA_JOBS": "0"}
        run = subprocess.run([sys.executable, "-c", SEED, str(ROOT / "backend"), *TABLES], env=env, capture_output=True, text=True,
                             encoding="utf-8", timeout=300)
        assert run.returncode == 0, run.stderr[-2000:]
        rows = json.loads(run.stdout)
        assert all(rows[t] for t in TABLES), {t: len(rows[t]) for t in TABLES}
        digests.append(hashlib.sha256(run.stdout.encode("utf-8")).hexdigest())
    assert digests[0] == digests[1]
