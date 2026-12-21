"""SA-24: the integrity program's own screens show what a person typed (an alert's detail and note, a reason, an order's
subject, an administrator's request and its note) through the escaping ``html`` template only: none of them calls
``raw()``, the one way to put unescaped markup on a page. Each of their tables' scroll boxes takes the keyboard's focus and
has a name (WCAG 2.1.1: a read-only role finds nothing else to focus in it), as CLAUDE.md asks of a table that scrolls."""
import re
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[2] / "frontend" / "js"
CALL = re.compile(r"(?<![\w.$])raw\s*\(")
COMMENT = re.compile(r"(^|\s)//.*$")
WRAP = re.compile(r'<div class="table-wrap"[^>]*>')
FOCUSABLE = re.compile(r'tabindex="0" role="region" aria-label="\$\{t\(')


@pytest.mark.parametrize("name", ["integrity.js", "records.js", "admin-requests.js"])
def test_the_integrity_screens_never_call_raw(name):
    code = "\n".join(COMMENT.sub("", line) for line in (JS / name).read_text(encoding="utf-8").splitlines())
    assert not CALL.search(code), f"{name}: a person's text must go through html``, never raw()"


def test_the_check_sees_a_raw_call():
    assert CALL.search("x = html`${raw(y)}`") and not CALL.search("redraw(1); draw(); el.raw2(1)")


@pytest.mark.parametrize("name", ["journal.js", "integrity.js", "records.js", "admin-requests.js"])
def test_every_table_scroll_box_of_the_integrity_screens_takes_the_focus_and_has_a_name(name):
    boxes = WRAP.findall((JS / name).read_text(encoding="utf-8"))
    assert boxes and [b for b in boxes if not FOCUSABLE.search(b)] == [], f"{name}: a .table-wrap without tabindex, role and name"
