"""Joint acceptance (2026-12-22): how a number, a date and a page's name are written (DAY-8, STAFF-15, LANG-6, LANG-16)."""
import re
from datetime import timedelta
from pathlib import Path

import pytest

from tests.integration.classfix import q, run
from zeka.core import i18n
from zeka.legacy import periodic, store
from zeka.modules.planner import service as planner

JS = Path(__file__).resolve().parents[2] / "frontend" / "js"


@pytest.mark.parametrize("lang, shown", (("az", "12,5"), ("en", "12.5"), ("ru", "12,5")))
def test_a_warning_s_numbers_follow_the_language(lang, shown):
    """DAY-8: the badge and the planner printed 12.5 beside the grades page's 12,5."""
    facts = {"planned_hours": 50, "missed_hours": 12.5, "limit_percent": 25, "allowed_hours": 12.5}
    text = " ".join(i18n.localize({"x": x}, lang)["x"] for x in planner._att_lines(facts, "out", False))
    assert text.count(shown) == 2, text


def test_an_overdue_request_s_notice_carries_a_readable_date(app_db):
    """STAFF-15: the body was «2026-11-18 09:05»."""
    due = (store.now() - timedelta(days=1)).replace(hour=9, minute=5)
    me = q("SELECT id FROM users WHERE username='aysel'")[0]["id"]
    rid = run("INSERT INTO requests(type_code,student_id,data,status,step,created_at,due_at) VALUES('transcript',?,'{}','submitted',0,?,?)",
              (me, store.iso(due), store.iso(due)))
    c = store.connect()
    try:
        periodic.reminders_sla(c)
        c.commit()
    finally:
        c.close()
    told = q("SELECT body FROM notifications WHERE link=? AND title LIKE '%müddəti keçdi%'", (f"/office/request/{rid}",))
    assert told and "18.11.2026" in told[0]["body"] and "09:05" in told[0]["body"] and "2026-11-18" not in told[0]["body"], told


def test_a_menu_item_is_named_as_its_page():
    """LANG-6, LANG-16: «Davamiyyət» opened «Elektron jurnal»; the teacher's badge of questions led to a page without them."""
    nav = (JS / "shell.js").read_text(encoding="utf-8")
    names = {link: name for name, link in re.findall(r't\("([^"]+)"\), "(/[^"]+)"', nav)}
    assert names["/teacher/questions"] == "Tələbə sualları" and re.search(r'"/teacher/questions", "questions"', nav)
    assert not re.search(r'"/qa", "questions"', nav) and '"Davamiyyət"), "/journal"' not in nav
    offices = {name for name, link in re.findall(r't\("([^"]+)"\), "(/[^"]+)"', nav) if link == "/office"}
    assert offices == {"Müraciətlər", "Yeni müraciətlər"}, offices       # the menu's name, and a quick action's
