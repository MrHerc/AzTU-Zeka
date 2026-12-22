"""Browser regression tests for the final checks' screen findings on the merged branch (F1/SEC-MRG-B's reason dialog,
F2, F3, F6; tests/e2e/merge_fixes.js, Playwright) and F7 (the portal's own dialog, never the browser's). Skipped without
node and Playwright, like test_integrity_pages.py."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from zeka.legacy import store

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tests" / "e2e" / "merge_fixes.js"


def _playwright() -> bool:
    node = shutil.which("node")
    return bool(node) and subprocess.run([node, "-e", "require('playwright')"], capture_output=True, timeout=30).returncode == 0


@pytest.fixture(scope="module")
def seen(app_db):
    if not _playwright():
        pytest.skip("node with Playwright is not installed")
    student = app_db.client("student")
    c = store.connect()
    try:                                            # a hand-in's notice as classwork writes it: its receipt is one long word
        store.notify(c, [student.user["id"]], "assignment", "İş qəbul edildi: Hesabat", "Versiya 1 · qəbz " + "0123456789abcdef" * 4,
                     "/student/work/1", email=False, push=False)
        c.commit()
    finally:
        c.close()
    run = subprocess.run([shutil.which("node"), str(SCRIPT), app_db.url], capture_output=True, text=True, timeout=300)
    assert run.stdout.strip(), run.stderr
    out = json.loads(run.stdout.strip().splitlines()[-1])
    assert "fatal" not in out, out["fatal"]
    return out


def got(seen, key):
    assert "error" not in seen[key], seen[key]
    return seen[key]


def test_a_receipt_s_hash_in_a_notification_never_widens_the_phone_page(seen):
    s = got(seen, "F2")
    assert s["hash"] and s["scroll"] <= s["client"], s


def test_the_knowledge_base_table_scrolls_in_its_own_region_at_phone_width(seen):
    s = got(seen, "F3")
    assert s["region"] and s["scroll"] <= s["client"], s


def test_enter_in_the_new_password_form_sends_it(seen):
    assert got(seen, "F6")["sent"] == 1


def test_a_refusal_for_want_of_a_reason_asks_it_and_sends_the_act_again(seen):
    s = got(seen, "REASON")
    assert s["asked"] and s["answer"] == {"ok": True}, s
    assert s["bodies"] == [{}, {"reason": "Jurnaldakı bal tapşırıqla əvəz olunur"}], s


def test_a_session_ended_elsewhere_opens_the_sign_in_page_once(seen):
    s = got(seen, "ENDED")
    assert s["hash"] == "#/login" and s["login"] == 1 and s["shell"] == 0, s
    assert s["requests"] < 12, s


def test_closing_a_statement_or_a_term_asks_in_the_portal_s_dialog():
    """F7: window.confirm is not themed, and automation or an embedded browser dismisses it silently."""
    src = (ROOT / "frontend" / "js" / "records.js").read_text(encoding="utf-8")
    assert "confirm(" not in src.replace("confirmBox(", ""), "records.js asks through confirmBox only"
