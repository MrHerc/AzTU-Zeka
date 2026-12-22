"""Task 52 (UI-02, UI-03, UI-05, UI-06; MSA-30, MSA-31): messages and office hours in a browser (tests/e2e/messaging.js).
The student writes from «Yeni mesaj» with a file and a hostile text; the teacher with the conversation open sees the next
message within 10 s and answers; «Oxundu» shows; a hidden tab polls nothing; the badge rises within 30 s; a draft is not
kept anywhere after signing out. The class chat from «Siniflərim»: an @ mention, the teacher hides it, its author sees
the note and another student «Müəllim gizlətdi». A report: «Aç» is closed without a reason and the decided report
leaves the queue. Office hours: three seats, a booking, a closed day whose reason the student reads. 390 px: no
sideways scroll. The static rules of the pages are checked without a browser."""
import json
import re
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest

from tests.integration.classfix import q
from zeka.legacy import store

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tests" / "e2e" / "messaging.js"
JS = ROOT / "frontend" / "js"


def test_the_pages_keep_nothing_in_the_browser_and_render_text_only_through_mdlite():
    """MSA-30: no browser storage in the messaging pages, no fetch handler or cache in the service worker; MSA-31: no
    raw() or md() there, markup only from html templates and mdLite, files only by messaging's own routes."""
    for name in ("inbox.js", "office-hours.js", "mdlite.js"):
        src = (JS / name).read_text(encoding="utf-8")
        assert not re.search(r"localStorage|sessionStorage|indexedDB|caches\.", src), name
        assert not re.search(r"\b(raw|md)\(", src) and "innerHTML" not in src, name
    inbox = (JS / "inbox.js").read_text(encoding="utf-8")
    assert "mdLite(m.text)" in inbox and "/api/files" not in inbox.replace("/api/messaging/files", "")
    assert all(".__html" in line for line in inbox.splitlines() if "insertAdjacentHTML" in line)
    sw = (ROOT / "frontend" / "sw.js").read_text(encoding="utf-8")
    assert not re.search(r"addEventListener\(\s*[\"']fetch|caches\.", sw)
    assert 'role="log" aria-live="polite"' in inbox and 'tabindex="0"' in inbox


def test_screen_reader_names_and_the_live_log():
    """A11Y-1: a redraw of the log silences its live region first; A11Y-2: a conversation's link has no aria-label (its
    content names it, «Susdurulub» and the unread count too); A11Y-3: an online slot's name says «onlayn» (label in name)."""
    inbox = (JS / "inbox.js").read_text(encoding="utf-8")
    redraw = inbox.split("const redrawLog", 1)[1].split("};", 1)[0]
    assert redraw.index('setAttribute("aria-live", "off")') < redraw.index("mount(log") < redraw.index('setAttribute("aria-live", "polite")')
    item = inbox.split("function listItem", 1)[1].split("\n}", 1)[0]
    assert "aria-label" not in item and 't("{n} oxunmamış"' in item and 't("Susdurulub")}</span>' in item
    oh = (JS / "office-hours.js").read_text(encoding="utf-8")
    slot = next(line for line in oh.splitlines() if 'data-slot=' in line)
    assert 's.online ? `, ${t("onlayn")}`' in slot


def _roles(src: str, table: str) -> dict[str, str]:
    """Each role's entries of a shell.js table (NAV or BOTTOM), as text."""
    body = src.split(f"const {table} = {{", 1)[1].split("\n};", 1)[0]
    parts = re.split(r"\n  (\w+): ", "\n" + body.strip("\n"))
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def test_the_menus_lead_the_inbox_roles_to_messages_and_the_academic_office_to_the_reports():
    """UI-04: «Mesajlar» with its badge in the menu and the phone's bar of a student, a teacher, a department head and a
    dean's office; «Mesaj şikayətləri» with its badge for the academic office; nothing for the leadership or the admin."""
    src = (JS / "shell.js").read_text(encoding="utf-8")
    nav, bottom = _roles(src, "NAV"), _roles(src, "BOTTOM")
    entry = '["message", t("Mesajlar"), "/messages", "messages"]'
    for role in ("student", "teacher", "dept_head", "office"):
        assert entry in nav[role] and entry in bottom[role], role
    assert '["alert", t("Mesaj şikayətləri"), "/staff/messages/reports", "reports"]' in nav["academic_office"]
    assert "/messages" not in nav["academic_office"].replace("/staff/messages/reports", "")
    for role in ("leader", "admin", "proctor"):
        assert "/messages" not in nav[role] and "/messages" not in bottom.get(role, ""), role
    assert 'data-badge="${b}"' in src.split("const BOTTOM", 1)[1], "the phone's bar shows the badge too"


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
    day = store.now().date() + timedelta(days=1)
    while day.isoweekday() == 7:
        day += timedelta(days=1)
    n0 = len(app_db.errors)
    out = subprocess.run([shutil.which("node"), str(SCRIPT), app_db.url, json.dumps({
        "teacher_id": teacher.user["id"], "teacher_name": teacher.user["full_name"].split()[0], "course": course, "group": group,
        "other": other, "day": day.isoformat()})], capture_output=True, text=True, timeout=900)
    assert not app_db.errors[n0:], "the server logged an exception during the browser run:\n" + "\n".join(app_db.errors[n0:])
    assert out.stdout.strip(), out.stderr
    res = json.loads(out.stdout.strip().splitlines()[-1])
    assert "fatal" not in res, res["fatal"]
    assert not res["errors"], res["errors"]
    return res


def got(seen, key):
    assert "error" not in seen[key], seen[key]["error"]
    return seen[key]


@browser
def test_a_student_and_a_teacher_write_and_read_within_seconds(seen):
    d = got(seen, "direct")
    assert d["fileUp"] and d["teacherSaw"] and d["teacherMs"] <= 10000, d
    assert d["seen"] and d["studentSaw"] and not d["seenAfterAnswer"], "«Oxundu» under the student's message, then the answer"
    assert d["seenInView"], "WALK-MSG-1: «Oxundu» in view, not under the fold"
    assert d["listNames"] and not any(d["listNames"]), "A11Y-2: a conversation's name is its content (muted, unread)"
    assert d["badge"] and d["badgeMs"] <= 32000, d


@browser
def test_a_hidden_tab_polls_nothing(seen):
    d = got(seen, "direct")
    assert d["visiblePolls"] >= 1 and d["hiddenPolls"] == 0 and d["resumed"], d


@browser
def test_text_links_and_file_names_stay_text(seen):
    d = got(seen, "direct")
    assert d["scripts"] == [True, True] and d["imgAsText"] and d["javascriptLinks"] == 0 and d["csp"] == []
    assert d["link"] == {"rel": "noopener noreferrer nofollow", "target": "_blank", "text": "https://aztu.edu.az/kurs?a=1",
                         "href": "https://aztu.edu.az/kurs?a=1"}
    f = d["file"]
    assert f["download"] and f["href"].startswith("/api/messaging/files/") and f["unchecked"] and not f["svg"], f
    assert "svg" in f["text"], f


@browser
def test_a_phone_shows_the_list_or_the_conversation_full_screen(seen):
    d = got(seen, "direct")
    assert d["phoneList"] == {"wide": 0, "main": "none"}, d["phoneList"]
    assert d["phoneConv"] == {"wide": 0, "side": "none", "back": True}, d["phoneConv"]


@browser
def test_a_draft_is_kept_nowhere_after_signing_out(seen):
    d = got(seen, "direct")
    clean = {"dom": False, "local": False, "session": False, "caches": 0, "idb": 0}
    assert d["afterLogout"] == clean and d["nextAccount"] == clean, d


@browser
def test_the_class_chat_mentions_and_the_teacher_hides(seen):
    c = got(seen, "channel")
    assert c.get("ticked", 1) == 1 and c["tools"] == {"state": True, "members": True}
    assert c["mentionList"] and c["mentionA11y"] == "dm-opt-0" and "@" in c["mentionText"] and len(c["mentions"]) == 1, c
    assert c["teacherSaw"] and c["teacherSees"] and c["authorNote"], c
    assert c["otherSees"] == {"hidden": True, "text": False}, c


@browser
def test_the_queue_opens_a_copy_only_with_a_reason_and_drops_a_decided_report(seen):
    m = got(seen, "moderation")
    assert m["reported"] == 201 and m["listText"] is False
    assert m["closedWithout"] and m["closedShort"] and m["openWith"] and m["copy"] and m["left"], m


@browser
def test_office_hours_seats_a_booking_and_a_closed_day_with_its_reason(seen):
    o = got(seen, "office")
    assert o["added"] == 200 and "3" in o["seats"] and o["booked"] and o["closed"], o
    assert o["reason"] == {"teacher": True, "reason": True}, o
    assert o["cancelButtons"] == ["Ləğv et", "Görüşü ləğv et"], o      # acceptance walk: not «Ləğv et» twice
